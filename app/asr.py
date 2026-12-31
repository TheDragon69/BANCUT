"""Local speech recognition for video uploads and render checks."""

from __future__ import annotations

import importlib.util
import logging
import re
import sys
import threading
import wave
from pathlib import Path

import numpy as np

from .config import CACHE_DIR, setting
from .models import Word
from .transcripts import cues_from_words

_TOKEN_RE = re.compile(r"[A-Za-zА-Яа-яЁё0-9]+(?:['’][A-Za-zА-Яа-яЁё]+)?")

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
    """Share one model across transcription windows and back-ASR checks."""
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


def transcribe(wav_path: str, language_hint: str = "auto", progress_cb=None) -> dict:
    """Transcribe a 16 kHz mono WAV with word timestamps. Raises RuntimeError when unavailable."""
    model_name = asr_model_name()
    language = None if language_hint in ("auto", "", None) else language_hint
    try:  # pragma: no cover - requires large model download
        words: list[Word] = []
        detected_language = language
        devices = []
        for index, (samples, offset, start, end, total) in enumerate(_audio_windows(wav_path), 1):
            def report(device):
                if progress_cb:
                    progress_cb(device, index, total)

            segments, info, device = _recognize(
                samples, on_device=report, word_timestamps=True, vad_filter=True, language=language, beam_size=5,
            )
            if device not in devices:
                devices.append(device)
            for seg in segments:
                for w in (seg.words or []):
                    word = (w.word or "").strip()
                    first, last = offset + w.start, offset + w.end
                    # Each word belongs to the window containing its midpoint.
                    if word and start <= (first + last) / 2 < end:
                        detected_language = detected_language or getattr(info, "language", None)
                        words.append(Word(word=word, start=round(first, 3), end=round(last, 3),
                                          speaker=getattr(seg, "speaker", None)))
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
    except Exception as exc:
        raise RuntimeError(f"ASR failed: {exc}") from exc


def back_transcribe(wav_path: str, language: str | None = None) -> str:
    """Transcribe a short synthesized span for the back-ASR intelligibility check."""
    try:
        from faster_whisper import WhisperModel  # noqa: F401
    except Exception as exc:  # pragma: no cover - optional dependency
        raise RuntimeError("ASR backend is not installed.") from exc
    try:  # pragma: no cover - requires model download
        segments, _info, _device = _recognize(
            wav_path,
            word_timestamps=False,
            vad_filter=False,
            beam_size=5,
            language=language if language in ("ru", "en") else None,
        )
        return " ".join((seg.text or "").strip() for seg in segments).strip()
    except Exception as exc:
        raise RuntimeError(f"Back-ASR failed: {exc}") from exc


def normalize_words(text: str) -> list[str]:
    return [m.group(0).lower().replace("’", "'").replace("ё", "е") for m in _TOKEN_RE.finditer(text or "")]


def word_recall(expected: str, recognized: str) -> float:
    """Fraction of expected words that the recognizer heard, as a multiset overlap (0..1)."""
    want = normalize_words(expected)
    if not want:
        return 1.0
    got: dict[str, int] = {}
    for token in normalize_words(recognized):
        got[token] = got.get(token, 0) + 1
    hits = 0
    for token in want:
        if got.get(token, 0) > 0:
            got[token] -= 1
            hits += 1
    return round(hits / len(want), 4)
