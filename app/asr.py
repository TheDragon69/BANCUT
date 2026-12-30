"""Local speech recognition for video uploads and render checks."""

from __future__ import annotations

import importlib.util
import re
import threading
import wave

import numpy as np

from .config import CACHE_DIR, setting
from .models import Cue, Word
from .transcripts import cues_from_words

_TOKEN_RE = re.compile(r"[A-Za-zА-Яа-яЁё0-9]+(?:['’][A-Za-zА-Яа-яЁё]+)?")

_model_lock = threading.Lock()
_model = None


def asr_available() -> bool:
    return importlib.util.find_spec("faster_whisper") is not None


def asr_model_name() -> str:
    return setting("WHISPER_MODEL", "small")


def _get_model():
    """Load the Whisper model once per process so back-ASR across spans does not reload weights."""
    global _model
    with _model_lock:
        if _model is None:
            from faster_whisper import WhisperModel

            _model = WhisperModel(
                asr_model_name(), device=setting("WHISPER_DEVICE", "cpu"), compute_type="int8",
                download_root=str(CACHE_DIR / "huggingface" / "hub"),
            )
        return _model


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
            samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
            yield samples, left / rate, start / rate, (start + step) / rate


def transcribe(wav_path: str, language_hint: str = "auto") -> dict:
    """Transcribe a 16 kHz mono WAV with word timestamps. Raises RuntimeError when unavailable."""
    model_name = asr_model_name()
    language = None if language_hint in ("auto", "", None) else language_hint
    try:  # pragma: no cover - requires large model download
        model = _get_model()
        words: list[Word] = []
        detected_language = language
        for samples, offset, start, end in _audio_windows(wav_path):
            segments, info = model.transcribe(
                samples, word_timestamps=True, vad_filter=True, language=language, beam_size=5,
            )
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
        model = _get_model()
        segments, _info = model.transcribe(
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
