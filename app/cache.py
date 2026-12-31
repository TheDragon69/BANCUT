"""Content-hash caches. Expensive artefacts are keyed by everything that affects them."""

from __future__ import annotations

import hashlib
import json
import re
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


# Register before looking up an entry, including hits, retries and failed jobs.
# The same lock prevents a concurrent job from claiming a file mid-eviction.
_ownership_lock = threading.Lock()


def track(folder: Path, *paths: Path) -> None:
    with _ownership_lock, (folder / "cache-files.txt").open("a", encoding="utf-8") as manifest:
        for path in paths:
            manifest.write(path.relative_to(config.CACHE_DIR).as_posix() + "\n")


def evict_project(folder: Path, remaining: list[Path], legacy_keep: set[str]) -> None:
    with _ownership_lock:
        def entries(directory: Path) -> set[str]:
            manifest = directory / "cache-files.txt"
            return set(manifest.read_text(encoding="utf-8").splitlines()) if manifest.exists() else set()

        keep = set(legacy_keep)
        for directory in remaining:
            keep.update(entries(directory))
        owned = entries(folder)
        legacy = "v1" not in owned
        # Never construct a deletion path from manifest contents. Older versions
        # had no ownership log, so reclaim unclaimed content keys on legacy deletion.
        for bucket in (config.AUDIO_CACHE_DIR, config.ASR_CACHE_DIR, config.DETECT_CACHE_DIR, config.TTS_CACHE_DIR):
            if bucket.resolve() != bucket:
                raise OSError("Redirected cache directory")
            for path in bucket.iterdir():
                key = path.relative_to(config.CACHE_DIR).as_posix()
                if key in keep:
                    continue
                if key in owned or (legacy and re.fullmatch(r"[a-f0-9]{24,64}(?:\.peaks)?\.(?:wav|json)", path.name)):
                    path.unlink(missing_ok=True)
        if not remaining:
            reset_stats()


def record_tts(hit: bool, synthesized: bool = False) -> None:
    with _stats_lock:
        if hit:
            _stats["tts_hits"] += 1
        else:
            _stats["tts_misses"] += 1
        if synthesized:
            _stats["tts_synthesized"] += 1


def reset_stats() -> None:
    with _stats_lock:
        for key in _stats:
            _stats[key] = 0


def stats() -> dict:
    sizes = []
    for path in config.TTS_CACHE_DIR.glob("*.wav"):
        try:
            sizes.append(path.stat().st_size)
        except FileNotFoundError:
            continue  # Concurrent cleanup or completed temporary take.
    with _stats_lock:
        counters = dict(_stats)
    return {
        "tts_entries": len(sizes),
        "tts_bytes": sum(sizes),
        "asr_entries": len(list(config.ASR_CACHE_DIR.glob("*.json"))),
        "detect_entries": len(list(config.DETECT_CACHE_DIR.glob("*.json"))),
        "audio_entries": len(list(config.AUDIO_CACHE_DIR.glob("*.wav"))),
        **counters,
    }
