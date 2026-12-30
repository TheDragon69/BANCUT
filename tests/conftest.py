"""Shared pytest fixtures.

The data directory is redirected to an isolated temp folder *before* importing the app so tests
never touch the developer's real ``data/`` folder. Every test starts from an empty database and
empty caches.
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import tempfile
from pathlib import Path

import pytest

_SESSION_DIR = Path(tempfile.mkdtemp(prefix="bancut_tests_"))
# Unconditionally override: a BANCUT_DATA_DIR inherited from the shell would point at real data.
os.environ["BANCUT_DATA_DIR"] = str(_SESSION_DIR / "data")
os.environ.setdefault("BANCUT_WORKERS", "2")

from fastapi.testclient import TestClient  # noqa: E402

from app import cache, config, db, ffmpeg, jobs, main  # noqa: E402


@pytest.fixture(scope="session")
def session_dir() -> Path:
    return _SESSION_DIR


@pytest.fixture(scope="session")
def demo_video(session_dir: Path) -> Path:
    """An 8-second H.264/AAC clip with a stereo 48 kHz audio track."""
    path = session_dir / "demo.mp4"
    if not path.exists():
        ffmpeg.ffmpeg(
            [
                "-f", "lavfi", "-i", "testsrc=size=320x180:rate=25",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
                "-t", "8",
                "-ac", "2", "-ar", "48000",
                "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "96k",
                "-shortest",
                str(path),
            ]
        )
    return path


@pytest.fixture(autouse=True)
def _isolated_state():
    """Wait for any job left over from a previous test, then wipe DB + caches."""
    with jobs.manager._lock:
        pending = list(jobs.manager._futures.keys())
    for job_id in pending:
        jobs.manager.wait(job_id, timeout=60)

    conn = sqlite3.connect(config.DB_PATH)
    try:
        for table in ("projects", "jobs", "voices", "consents"):
            conn.execute(f"DELETE FROM {table}")
        conn.commit()
    finally:
        conn.close()

    for folder in (
        config.PROJECTS_DIR,
        config.TTS_CACHE_DIR,
        config.ASR_CACHE_DIR,
        config.DETECT_CACHE_DIR,
        config.AUDIO_CACHE_DIR,
    ):
        shutil.rmtree(folder, ignore_errors=True)
    config.ensure_dirs()
    with cache._stats_lock:
        for key in cache._stats:
            cache._stats[key] = 0
    with jobs.manager._lock:
        jobs.manager._futures.clear()
    db.init_db()
    yield


@pytest.fixture
def client():
    with TestClient(main.app) as test_client:
        yield test_client
