"""Runtime paths and settings. Everything is overridable through environment variables."""

from __future__ import annotations

import os
from pathlib import Path


def setting(name: str, default: str | None) -> str | None:
    """Prefer BANCUT settings while supporting existing installations."""
    return os.environ.get(f"BANCUT_{name}", os.environ.get(f"DUBCUT_{name}", default))


BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(setting("DATA_DIR", str(BASE_DIR / "data"))).resolve()
PROJECTS_DIR = DATA_DIR / "projects"
CACHE_DIR = DATA_DIR / "cache"
# Existing model downloads stay in place, outside the eviction buckets.
MODEL_DIR = Path(setting("MODEL_DIR", str(CACHE_DIR / "huggingface"))).resolve()
ASR_CACHE_DIR = CACHE_DIR / "asr"
DETECT_CACHE_DIR = CACHE_DIR / "detect"
AUDIO_CACHE_DIR = CACHE_DIR / "audio"
DB_PATH = DATA_DIR / "app.db"
WEB_DIST = BASE_DIR / "web" / "dist"
LEXICON_DIR = Path(__file__).resolve().parent / "lexicons"

FFMPEG = setting("FFMPEG", "ffmpeg")
FFPROBE = setting("FFPROBE", "ffprobe")

MAX_UPLOAD_BYTES = int(setting("MAX_UPLOAD_MB", "65536")) * 1024 * 1024
if MAX_UPLOAD_BYTES < 0:
    raise ValueError("BANCUT_MAX_UPLOAD_MB cannot be negative.")
MAX_JOBS = max(1, int(setting("MAX_JOBS", "32")))
WEB_CONCURRENCY = int(setting("WORKERS", "2"))
ALLOWED_VIDEO_EXT = {".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi", ".ts", ".flv", ".wmv", ".mpg", ".mpeg"}
ALLOWED_TRANSCRIPT_EXT = {".srt", ".vtt", ".json", ".txt"}


def ensure_dirs() -> None:
    for folder in (DATA_DIR, PROJECTS_DIR, CACHE_DIR, ASR_CACHE_DIR, DETECT_CACHE_DIR, AUDIO_CACHE_DIR):
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)


ensure_dirs()
