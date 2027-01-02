"""Local speech recognition for video uploads."""

from __future__ import annotations

import importlib.util
import json
import logging
import shutil
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass
from itertools import chain
from pathlib import Path

import numpy as np

from .config import MODEL_DIR, setting
from .models import Word
from .pcm import open_pcm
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
    name = asr_model_name()
    default_revision = "536b0662742c02347bc0e980a01041f333bce120" if name == "small" else None
    model = WhisperModel(
        name, device=device, compute_type=compute,
        revision=setting("WHISPER_REVISION", default_revision),
        download_root=str(MODEL_DIR / "hub"),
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


AUTO_REVISION = 2
_CHUNK_SECONDS = 600
_CONTEXT_SECONDS = 2


@dataclass(frozen=True)
class _RestoredWindow:
    words: list[Word]
    devices: list[str]
    language: str | None
    end: float


def _restore_window(path: Path, end: float) -> _RestoredWindow | None:
    try:
        row = json.loads(path.read_bytes())
        device = row["device"]
        devices = row.get("devices", [device])
        if not isinstance(row["words"], list) or not isinstance(devices, list) or not devices:
            return None
        if device not in ("cpu", "cuda") or any(d not in ("cpu", "cuda") for d in devices):
            return None
        words = [Word.model_validate(w) for w in row["words"]]
        return _RestoredWindow(words, devices, row.get("language"), end)
    except (FileNotFoundError, KeyError, ValueError, TypeError):
        # A successful decode atomically replaces a missing or damaged window.
        return None


def _audio_windows(wav_path: str, checkpoint: Path | None = None):
    """Restore completed windows before seeking and converting any PCM."""
    with open_pcm(wav_path) as wav:
        rate = wav.getframerate()
        if (rate, wav.getnchannels(), wav.getsampwidth()) != (16000, 1, 2):
            raise ValueError("Expected 16 kHz mono PCM16 analysis audio.")
        total = wav.getnframes()
        step = rate * _CHUNK_SECONDS
        context = rate * _CONTEXT_SECONDS
        count = (total + step - 1) // step
        for index, start in enumerate(range(0, total, step), 1):
            if checkpoint:
                restored = _restore_window(checkpoint / f"{index}.json", min(total, start + step) / rate)
                if restored is not None:
                    yield restored
                    continue
            left = max(0, start - context)
            right = min(total, start + step + context)
            wav.setpos(left)
            pcm = wav.readframes(right - left)
            samples = np.multiply(np.frombuffer(pcm, dtype="<i2"), 1.0 / 32768.0, dtype=np.float32)
            del pcm
            yield samples, left / rate, start / rate, (start + step) / rate, count


class AnalysisStopped(Exception):
    """Stop at a processing boundary without publishing a partial window."""


def atomic_json(path: Path, value: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)


def _prepare_checkpoint(folder: Path, wav: Path, hint: str) -> None:
    # The analysis file name includes the source digest and audio-clock version.
    manifest = {"version": 1, "audio": wav.name, "bytes": wav.stat().st_size,
                "model": asr_model_name(), "hint": hint, "window": _CHUNK_SECONDS,
                "context": _CONTEXT_SECONDS}
    if hint == "auto":
        manifest["auto_revision"] = AUTO_REVISION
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


def _prefetch(windows):
    """Overlap a single bounded PCM read/conversion with beam-5 decoding."""
    source = iter(windows)
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="bancut-pcm") as pool:
        future = pool.submit(next, source, None)
        while (item := future.result()) is not None:
            future = pool.submit(next, source, None)
            yield item


def _missing_tail(samples, segments, info, on_device, check_stop):
    """Retry a trailing language switch only when VAD found substantially more speech.

    Speech duration after removing silences is a lower bound for the last speech
    timestamp. Never replace, retime or overlap an already decoded word.
    """
    language = getattr(info, "language", None)
    if language not in ("ru", "en"):
        return None
    last = max((w.end for seg in segments for w in (seg.words or [])), default=0)
    if not last or getattr(info, "duration_after_vad", 0) < last + 4:
        return None
    if check_stop:
        check_stop()
    first_sample = int(np.ceil(last * 16000))
    extra, detected, device = _recognize(samples[first_sample:], on_device=on_device, language=None,
                                          word_timestamps=True, vad_filter=True, beam_size=5)
    if (getattr(detected, "language", None) != ("en" if language == "ru" else "ru")
            or getattr(detected, "language_probability", 0) < .85):
        return None
    return first_sample / 16000, extra, device


def _decode_windows(windows, options, check_stop, report, metrics):
    """Keep short clips, CPU jobs and fully restored runs on the serial path."""
    from . import asr_batch

    size = setting("WHISPER_BATCH_SIZE", "auto").strip().lower()
    if size == "auto":
        width = 6 if asr_model_name() in {"tiny", "base", "small"} else 1
    elif size in {"1", "2", "3", "4", "5", "6", "7", "8"}:
        width = int(size)
    else:
        raise ValueError("BANCUT_WHISPER_BATCH_SIZE must be auto or 1 to 8.")
    remaining = enumerate(windows, 1)
    for index, window in remaining:
        if check_stop:
            check_stop()
        if not isinstance(window, _RestoredWindow) and width > 1:
            total = window[-1]
            if total > index and (size != "auto" or (total - index) * _CHUNK_SECONDS >= 600):
                model = _get_model()
                if model.model.device == "cuda" and hasattr(model.model, "generate"):
                    width = min(width, total - index + 1)
                    if metrics is not None:
                        metrics["batch_size"] = width

                    def advance(done):
                        # The callback uses one-based window numbers. The next
                        # stage reports completion of the final window.
                        report("cuda", min(index + float(done), total), total)

                    advance(0)
                    items = chain([(index, window)], remaining)
                    yield from asr_batch.decode(model, items, width, options, check_stop, advance)
                    return
                width = 1
        yield index, window, None


def transcribe(wav_path: str, language_hint: str = "auto", progress_cb=None, *,
               checkpoint: Path | None = None, check_stop=None, metrics=None) -> dict:
    """Transcribe a 16 kHz mono WAV with word timestamps. Raises RuntimeError when unavailable."""
    model_name = asr_model_name()
    language = None if language_hint in ("auto", "", None) else language_hint
    try:  # pragma: no cover - requires large model download
        completed: dict[int, _RestoredWindow] = {}
        devices = []
        started = time.monotonic()
        seconds = 0.0
        attempts = fallbacks = restored_windows = tail_retries = 0
        if checkpoint:
            _prepare_checkpoint(checkpoint, Path(wav_path), language_hint)
        options = dict(word_timestamps=True, vad_filter=True, language=language, beam_size=5)
        last_progress = None

        def progress(device, index, total):
            nonlocal last_progress
            if last_progress:
                index = max(index, last_progress[1])
            if progress_cb and last_progress != (device, index):
                progress_cb(device, index, total)
                last_progress = (device, index)

        windows = _prefetch(_audio_windows(wav_path, checkpoint))
        decoded = _decode_windows(windows, options, check_stop, progress, metrics)
        before = time.monotonic()
        with closing(windows), closing(decoded):
            for index, window, result in decoded:
                if check_stop:
                    check_stop()
                if isinstance(window, _RestoredWindow):
                    restored_windows += 1
                    seconds = max(seconds, window.end)
                    completed[index] = window
                    continue

                samples, offset, start, end, total = window
                seconds = max(seconds, offset + len(samples) / 16000)
                previous_device = None

                def report(device):
                    nonlocal previous_device, fallbacks, attempts
                    attempts += 1
                    fallbacks += int(previous_device == "cuda" and device == "cpu")
                    previous_device = device
                    progress(device, len(completed) + 1, total)

                if result is not None:
                    report(result[2])
                segments, info, device = result or _recognize(samples, on_device=report, **options)
                parts = [(0.0, segments, device)]
                if language is None:
                    tail = _missing_tail(samples, segments, info, report, check_stop)
                    if tail:
                        parts.append(tail)
                        tail_retries += 1
                words = []
                for shift, rows, _ in parts:
                    for seg in rows:
                        for w in (seg.words or []):
                            word = (w.word or "").strip()
                            first, last = offset + shift + w.start, offset + shift + w.end
                            # Each word belongs to the window containing its midpoint.
                            if word and start <= (first + last) / 2 < end:
                                words.append(Word(word=word, start=round(first, 3), end=round(last, 3),
                                                  speaker=getattr(seg, "speaker", None)))
                used = [part[2] for part in parts]
                detected = getattr(info, "language", None) if words else None
                completed[index] = _RestoredWindow(words, used, detected, end)
                if checkpoint:
                    atomic_json(checkpoint / f"{index}.json", {
                        "words": [w.model_dump() for w in words],
                        "device": device, "devices": used, "language": detected,
                    })
                if check_stop:
                    check_stop()
        decode = time.monotonic() - before
        words = []
        detected_language = language
        for index in sorted(completed):
            section = completed[index]
            words.extend(section.words)
            detected_language = detected_language or section.language
            for used in section.devices:
                if used not in devices:
                    devices.append(used)
        if metrics is not None:
            metrics.update(beam=5, attempts=attempts, gpu_retries=fallbacks, recovered_tails=tail_retries,
                           restored_windows=restored_windows,
                           decode_s=round(decode, 3),
                           rtf=round((time.monotonic() - started) / seconds, 5) if seconds else None)
        cues, words = cues_from_words(words)
        return {
            "source": "asr",
            "engine": "faster-whisper",
            "auto_revision": AUTO_REVISION if language is None else None,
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
