"""Content-hash caches. Expensive artefacts are keyed by everything that affects them."""

from __future__ import annotations

import hashlib
import json
import threading
from pathlib import Path

from . import config

_stats_lock = threading.Lock()
_stats = {"tts_hits": 0, "tts_misses": 0, "tts_synthesized": 0}


def content_hash(data: bytes | str) -> str:
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def stable_key(payload: dict) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def file_hash(path: str | Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            block = fh.read(chunk)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def tts_key(provider: str, voice: str, language: str, text: str, rate_pct: int, pitch: int = 0, style: str = "", seed: int = 0) -> str:
    return stable_key(
        {
            "kind": "tts",
            "v": 2,
            "provider": provider,
            "voice": voice,
            "language": language,
            "text": text,
            "rate_pct": int(rate_pct),
            "pitch": int(pitch),
            "style": style,
            "seed": int(seed),
        }
    )


def tts_path(key: str) -> Path:
    return config.TTS_CACHE_DIR / f"{key}.wav"


def record_tts(hit: bool, synthesized: bool = False) -> None:
    with _stats_lock:
        if hit:
            _stats["tts_hits"] += 1
        else:
            _stats["tts_misses"] += 1
        if synthesized:
            _stats["tts_synthesized"] += 1


def stats() -> dict:
    tts_files = list(config.TTS_CACHE_DIR.glob("*.wav"))
    with _stats_lock:
        counters = dict(_stats)
    return {
        "tts_entries": len(tts_files),
        "tts_bytes": sum(p.stat().st_size for p in tts_files),
        "asr_entries": len(list(config.ASR_CACHE_DIR.glob("*.json"))),
        "detect_entries": len(list(config.DETECT_CACHE_DIR.glob("*.json"))),
        "audio_entries": len(list(config.AUDIO_CACHE_DIR.glob("*.wav"))),
        **counters,
    }
