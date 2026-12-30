"""Runtime paths and settings. Everything is overridable through environment variables."""

from __future__ import annotations

import os
from pathlib import Path


def setting(name: str, default: str) -> str:
    """Prefer BANCUT settings while supporting existing installations."""
    return os.environ.get(f"BANCUT_{name}", os.environ.get(f"DUBCUT_{name}", default))


BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(setting("DATA_DIR", str(BASE_DIR / "data"))).resolve()
PROJECTS_DIR = DATA_DIR / "projects"
CACHE_DIR = DATA_DIR / "cache"
TTS_CACHE_DIR = CACHE_DIR / "tts"
ASR_CACHE_DIR = CACHE_DIR / "asr"
DETECT_CACHE_DIR = CACHE_DIR / "detect"
AUDIO_CACHE_DIR = CACHE_DIR / "audio"
DB_PATH = DATA_DIR / "app.db"
WEB_DIST = BASE_DIR / "web" / "dist"
LEXICON_DIR = Path(__file__).resolve().parent / "lexicons"
SAPI_SCRIPT = Path(__file__).resolve().parent / "tts_sapi.ps1"

FFMPEG = setting("FFMPEG", "ffmpeg")
FFPROBE = setting("FFPROBE", "ffprobe")
POWERSHELL = setting("POWERSHELL", "powershell")

MAX_UPLOAD_BYTES = int(setting("MAX_UPLOAD_MB", "4096")) * 1024 * 1024
WEB_CONCURRENCY = int(setting("WORKERS", "2"))
ALLOWED_VIDEO_EXT = {".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi", ".ts", ".flv", ".wmv", ".mpg", ".mpeg"}
ALLOWED_TRANSCRIPT_EXT = {".srt", ".vtt", ".json", ".txt"}


def ensure_dirs() -> None:
    for folder in (DATA_DIR, PROJECTS_DIR, CACHE_DIR, TTS_CACHE_DIR, ASR_CACHE_DIR, DETECT_CACHE_DIR, AUDIO_CACHE_DIR):
        folder.mkdir(parents=True, exist_ok=True)


ensure_dirs()
