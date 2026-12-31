"""Content-hash caches. Expensive artefacts are keyed by everything that affects them."""

from __future__ import annotations

import hashlib
import json
import re
import threading
from pathlib import Path

from . import config


def content_hash(data: bytes | str) -> str:
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def stable_key(payload: dict) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def file_hash(path: str | Path, chunk: int = 1 << 20, *, check_stop=None, progress=None) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            block = fh.read(chunk)
            if not block:
                break
            if check_stop:
                check_stop()
            h.update(block)
            if progress:
                progress(fh.tell())
    return h.hexdigest()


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
        for bucket in (config.AUDIO_CACHE_DIR, config.ASR_CACHE_DIR, config.DETECT_CACHE_DIR, config.CACHE_DIR / "tts"):
            if bucket.resolve() != bucket:
                raise OSError("Redirected cache directory")
            if not bucket.exists():  # Only legacy installations have a speech cache.
                continue
            for path in bucket.iterdir():
                key = path.relative_to(config.CACHE_DIR).as_posix()
                if key in keep:
                    continue
                if key in owned or (legacy and re.fullmatch(r"[a-f0-9]{24,64}(?:\.peaks)?\.(?:wav|json|bin)", path.name)):
                    path.unlink(missing_ok=True)


def stats() -> dict:
    return {
        "asr_entries": len(list(config.ASR_CACHE_DIR.glob("*.json"))),
        "detect_entries": len(list(config.DETECT_CACHE_DIR.glob("*.json"))),
        "audio_entries": len(list(config.AUDIO_CACHE_DIR.glob("*.wav"))),
    }
