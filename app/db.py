"""Small SQLite document store. Projects, voices and jobs are stored as JSON documents."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from typing import Any

from . import config
from .models import Consent, Job, Project, RenderRecord, Voice

_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    data TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    type TEXT NOT NULL,
    status TEXT NOT NULL,
    progress REAL NOT NULL DEFAULT 0,
    message TEXT NOT NULL DEFAULT '',
    result TEXT,
    error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS voices (
    id TEXT PRIMARY KEY,
    data TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS consents (
    id TEXT PRIMARY KEY,
    voice_id TEXT NOT NULL,
    data TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(config.DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _lock:
        conn = _connect()
        try:
            conn.executescript(SCHEMA)
            # Jobs cannot survive a process restart: surface them as failed instead of hanging.
            conn.execute(
                "UPDATE jobs SET status='failed', error='interrupted by server restart', updated_at=? "
                "WHERE status IN ('queued','running')",
                (now_iso(),),
            )
            conn.commit()
        finally:
            conn.close()


# ---------------------------------------------------------------- projects

def save_project(project: Project) -> Project:
    project.updated_at = now_iso()
    data = project.model_dump_json()
    with _lock:
        conn = _connect()
        try:
            conn.execute(
                "INSERT INTO projects(id, data, updated_at) VALUES(?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET data=excluded.data, updated_at=excluded.updated_at",
                (project.id, data, project.updated_at),
            )
            conn.commit()
        finally:
            conn.close()
    return project


def get_project(project_id: str) -> Project | None:
    conn = _connect()
    try:
        row = conn.execute("SELECT data FROM projects WHERE id=?", (project_id,)).fetchone()
    finally:
        conn.close()
    if not row:
        return None
    return Project.model_validate_json(row["data"])


def list_projects() -> list[Project]:
    conn = _connect()
    try:
        rows = conn.execute("SELECT data FROM projects ORDER BY updated_at DESC").fetchall()
    finally:
        conn.close()
    return [Project.model_validate_json(r["data"]) for r in rows]


def delete_all_projects() -> None:
    with _lock:
        conn = _connect()
        try:
            conn.execute("DELETE FROM jobs")
            conn.execute("DELETE FROM projects")
            conn.commit()
        finally:
            conn.close()


def delete_project(project_id: str) -> bool:
    with _lock:
        conn = _connect()
        try:
            conn.execute("DELETE FROM jobs WHERE project_id=?", (project_id,))
            cur = conn.execute("DELETE FROM projects WHERE id=?", (project_id,))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()


def update_render(project_id: str, render: RenderRecord) -> None:
    """Patch a single render record without clobbering concurrent slot edits."""
    with _lock:
        project = get_project(project_id)
        if not project:
            return
        replaced = False
        for i, existing in enumerate(project.renders):
            if existing.id == render.id:
                project.renders[i] = render
                replaced = True
                break
        if not replaced:
            project.renders.insert(0, render)
        save_project(project)


def update_slot_fits(project_id: str, fits: dict[str, "FitInfo"]) -> None:  # type: ignore[name-defined]
    """Attach fresh timing-fit results to matching slots without overwriting concurrent user edits."""
    if not fits:
        return
    with _lock:
        project = get_project(project_id)
        if not project:
            return
        changed = False
        for slot in project.slots:
            if slot.id in fits:
                slot.fit = fits[slot.id]
                changed = True
        if changed:
            save_project(project)


# ---------------------------------------------------------------- jobs

def save_job(job: Job) -> Job:
    job.updated_at = now_iso()
    with _lock:
        conn = _connect()
        try:
            conn.execute(
                "INSERT INTO jobs(id, project_id, type, status, progress, message, result, error, created_at, updated_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET status=excluded.status, "
                "progress=excluded.progress, message=excluded.message, result=excluded.result, "
                "error=excluded.error, updated_at=excluded.updated_at",
                (
                    job.id,
                    job.project_id,
                    job.type,
                    job.status,
                    job.progress,
                    job.message,
                    json.dumps(job.result, ensure_ascii=False) if job.result is not None else None,
                    job.error,
                    job.created_at,
                    job.updated_at,
                ),
            )
            conn.commit()
        finally:
            conn.close()
    return job


def _job_from_row(row: sqlite3.Row) -> Job:
    return Job(
        id=row["id"],
        project_id=row["project_id"],
        type=row["type"],
        status=row["status"],
        progress=row["progress"],
        message=row["message"],
        result=json.loads(row["result"]) if row["result"] else None,
        error=row["error"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def get_job(job_id: str) -> Job | None:
    conn = _connect()
    try:
        row = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    finally:
        conn.close()
    return _job_from_row(row) if row else None


def list_jobs(project_id: str | None = None, limit: int = 50) -> list[Job]:
    conn = _connect()
    try:
        if project_id:
            rows = conn.execute(
                "SELECT * FROM jobs WHERE project_id=? ORDER BY created_at DESC LIMIT ?", (project_id, limit)
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
    finally:
        conn.close()
    return [_job_from_row(r) for r in rows]


# ---------------------------------------------------------------- voices / consents

def save_voice(voice: Voice) -> Voice:
    with _lock:
        conn = _connect()
        try:
            conn.execute(
                "INSERT INTO voices(id, data, updated_at) VALUES(?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET data=excluded.data, updated_at=excluded.updated_at",
                (voice.id, voice.model_dump_json(), now_iso()),
            )
            conn.commit()
        finally:
            conn.close()
    return voice


def list_custom_voices() -> list[Voice]:
    conn = _connect()
    try:
        rows = conn.execute("SELECT data FROM voices ORDER BY updated_at DESC").fetchall()
    finally:
        conn.close()
    return [Voice.model_validate_json(r["data"]) for r in rows]


def get_voice_record(voice_id: str) -> Voice | None:
    conn = _connect()
    try:
        row = conn.execute("SELECT data FROM voices WHERE id=?", (voice_id,)).fetchone()
    finally:
        conn.close()
    return Voice.model_validate_json(row["data"]) if row else None


def delete_voice(voice_id: str) -> bool:
    with _lock:
        conn = _connect()
        try:
            cur = conn.execute("DELETE FROM voices WHERE id=?", (voice_id,))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()


def save_consent(consent: Consent) -> Consent:
    with _lock:
        conn = _connect()
        try:
            conn.execute(
                "INSERT INTO consents(id, voice_id, data, created_at) VALUES(?,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET data=excluded.data",
                (consent.id, consent.voice_id, consent.model_dump_json(), consent.created_at),
            )
            conn.commit()
        finally:
            conn.close()
    return consent


def list_consents(voice_id: str | None = None) -> list[Consent]:
    conn = _connect()
    try:
        if voice_id:
            rows = conn.execute("SELECT data FROM consents WHERE voice_id=? ORDER BY created_at DESC", (voice_id,)).fetchall()
        else:
            rows = conn.execute("SELECT data FROM consents ORDER BY created_at DESC").fetchall()
    finally:
        conn.close()
    return [Consent.model_validate_json(r["data"]) for r in rows]


def delete_consent(consent_id: str) -> bool:
    with _lock:
        conn = _connect()
        try:
            cur = conn.execute("DELETE FROM consents WHERE id=?", (consent_id,))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()


def get_meta(key: str) -> Any:
    return None
