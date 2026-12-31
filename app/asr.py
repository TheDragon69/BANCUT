"""Local speech recognition for video uploads."""

from __future__ import annotations

import importlib.util
import logging
import shutil
import json
import sys
import threading
import wave
from pathlib import Path

import numpy as np

from .config import CACHE_DIR, setting
from .models import Word
from .transcripts import cues_from_words

_model_lock = threading.Lock()
_model = None
_log = logging.getLogger(__name__)


def asr_available() -> bool:
    return importlib.util.find_spec("faster_whisper") is not None


def asr_model_name() -> str:
    return setting("WHISPER_MODEL", "small")


def _device_setting() -> str:
    device = setting("WHISPER_DEVICE", "auto").strip().lower()
    if device not in ("auto", "cpu", "cuda"):
        raise ValueError("BANCUT_WHISPER_DEVICE must be auto, cuda or cpu.")
    return device


def _cuda_available() -> bool:
    import ctranslate2

    try:
        return ctranslate2.get_cuda_device_count() > 0
    except (RuntimeError, ValueError, OSError) as exc:
        _log.warning("CUDA detection failed, using CPU: %s", exc)
        return False


def _gpu_error(exc: Exception) -> bool:
    # A model download or invalid media can also fail here. Retrying those on
    # CPU wastes time and would disable acceleration for later jobs.
    message = str(exc).lower()
    return any(s in message for s in ("cuda", "cublas", "cudnn", "gpu", "out of memory", "float16"))


def _load_model(device: str):
    from faster_whisper import WhisperModel

    compute = "int8"
    if device == "cuda":
        import ctranslate2

        if sys.platform == "win32":
            # CTranslate2 looks up cuBLAS by name at inference time. Preload the
            # environment's wheel with its sibling DLLs, without changing PATH.
            import ctypes

            dll = Path(sys.prefix) / "Lib/site-packages/nvidia/cublas/bin/cublas64_12.dll"
            if dll.is_file():
                try:
                    ctypes.WinDLL(str(dll))
                except OSError as exc:
                    raise RuntimeError(f"Cannot load cuBLAS: {exc}") from exc
        supported = ctranslate2.get_supported_compute_types("cuda")
        compute = "float16" if "float16" in supported else "auto"
    model = WhisperModel(
        asr_model_name(), device=device, compute_type=compute,
        download_root=str(CACHE_DIR / "huggingface" / "hub"),
    )
    _log.info("Whisper loaded on %s (%s)", model.model.device, model.model.compute_type)
    return model


def _get_model():
    """Share one model across transcription windows."""
    global _model
    with _model_lock:
        if _model is None:
            device = _device_setting()
            if device == "auto" and _cuda_available():
                try:
                    _model = _load_model("cuda")
                except (RuntimeError, ValueError, OSError) as exc:
                    if not _gpu_error(exc):
                        raise
                    _log.warning("Whisper GPU setup failed, using CPU: %s", exc)
            if _model is None:
                _model = _load_model("cpu" if device == "auto" else device)
        return _model


def _recognize(audio, on_device=None, **options):
    """Finish one window before publishing words. CUDA errors can be lazy."""
    global _model
    model = _get_model()
    while True:
        device = model.model.device
        if on_device:
            on_device(device)
        try:
            segments, info = model.transcribe(audio, **options)
            return list(segments), info, device
        except (RuntimeError, ValueError, OSError) as exc:
            if device != "cuda" or _device_setting() != "auto" or not _gpu_error(exc):
                raise
            with _model_lock:
                # Another worker may already have switched to CPU.
                if _model is model:
                    _log.warning("Whisper GPU inference failed, retrying on CPU: %s", exc)
                    _model = _load_model("cpu")
                model = _model


_CHUNK_SECONDS = 600
_CONTEXT_SECONDS = 2


def _audio_windows(wav_path: str):
    """Read the analysis WAV with context on both sides of each owned interval."""
    with wave.open(wav_path, "rb") as wav:
        rate = wav.getframerate()
        if (rate, wav.getnchannels(), wav.getsampwidth()) != (16000, 1, 2):
            raise ValueError("Expected 16 kHz mono PCM16 analysis audio.")
        total = wav.getnframes()
        step = rate * _CHUNK_SECONDS
        context = rate * _CONTEXT_SECONDS
        for start in range(0, total, step):
            left = max(0, start - context)
            right = min(total, start + step + context)
            wav.setpos(left)
            pcm = wav.readframes(right - left)
            samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32)
            samples *= 1.0 / 32768.0
            del pcm
            yield samples, left / rate, start / rate, (start + step) / rate, (total + step - 1) // step


class AnalysisStopped(Exception):
    """Stop only between complete ASR windows."""


def atomic_json(path: Path, value: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)


def _prepare_checkpoint(folder: Path, wav: Path, hint: str) -> None:
    # The analysis file name includes the source digest and audio-clock version.
    manifest = {"version": 1, "audio": wav.name, "bytes": wav.stat().st_size,
                "model": asr_model_name(), "hint": hint, "window": _CHUNK_SECONDS,
                "context": _CONTEXT_SECONDS}
    path = folder / "manifest.json"
    try:
        if json.loads(path.read_bytes()) == manifest:
            return
    except (FileNotFoundError, ValueError):
        pass
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir()
    atomic_json(path, manifest)


def transcribe(wav_path: str, language_hint: str = "auto", progress_cb=None, *,
               checkpoint: Path | None = None, check_stop=None) -> dict:
    """Transcribe a 16 kHz mono WAV with word timestamps. Raises RuntimeError when unavailable."""
    model_name = asr_model_name()
    language = None if language_hint in ("auto", "", None) else language_hint
    try:  # pragma: no cover - requires large model download
        words: list[Word] = []
        detected_language = language
        devices = []
        if checkpoint:
            _prepare_checkpoint(checkpoint, Path(wav_path), language_hint)
        for index, (samples, offset, start, end, total) in enumerate(_audio_windows(wav_path), 1):
            if check_stop:
                check_stop()
            saved = checkpoint / f"{index}.json" if checkpoint else None
            if saved and saved.exists():
                try:
                    row = json.loads(saved.read_bytes())
                    restored = [Word.model_validate(w) for w in row["words"]]
                    device = row["device"]
                    if device not in ("cpu", "cuda"):
                        raise ValueError("Invalid checkpoint device")
                except (KeyError, ValueError, TypeError):
                    saved.unlink()
                else:
                    if device not in devices:
                        devices.append(device)
                    words.extend(restored)
                    detected_language = detected_language or row.get("language")
                    continue

            def report(device):
                if progress_cb:
                    progress_cb(device, index, total)

            segments, info, device = _recognize(
                samples, on_device=report, word_timestamps=True, vad_filter=True, language=language, beam_size=5,
            )
            if device not in devices:
                devices.append(device)
            first_word = len(words)
            for seg in segments:
                for w in (seg.words or []):
                    word = (w.word or "").strip()
                    first, last = offset + w.start, offset + w.end
                    # Each word belongs to the window containing its midpoint.
                    if word and start <= (first + last) / 2 < end:
                        detected_language = detected_language or getattr(info, "language", None)
                        words.append(Word(word=word, start=round(first, 3), end=round(last, 3),
                                          speaker=getattr(seg, "speaker", None)))
            if saved:
                atomic_json(saved, {"words": [w.model_dump() for w in words[first_word:]],
                                    "device": device, "language": detected_language})
            if check_stop:
                check_stop()
        cues, words = cues_from_words(words)
        return {
            "source": "asr",
            "engine": "faster-whisper",
            "model": model_name,
            "devices": devices,
            "language": detected_language,
            "cues": [c.model_dump() for c in cues],
            "words": [w.model_dump() for w in words],
        }
    except AnalysisStopped:
        raise
    except Exception as exc:
        raise RuntimeError(f"ASR failed: {exc}") from exc
