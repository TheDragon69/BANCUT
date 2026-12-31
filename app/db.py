"""Indexed project headers, editable decisions, render history and durable jobs."""

from __future__ import annotations

import json
import re
import sqlite3
import threading
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from pydantic import TypeAdapter

from . import config, planner
from .models import Detection, Job, Project, RenderRecord, Slot, QCReport

_detections = TypeAdapter(list[Detection])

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
CREATE INDEX IF NOT EXISTS recent_projects ON projects(updated_at DESC);
CREATE INDEX IF NOT EXISTS recent_jobs ON jobs(project_id,created_at DESC);
CREATE INDEX IF NOT EXISTS job_queue ON jobs(status,created_at);
CREATE TABLE IF NOT EXISTS plans(
    project_id TEXT PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
    detections BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS decisions(
    project_id TEXT REFERENCES projects(id) ON DELETE CASCADE,
    id TEXT, start REAL, end REAL, data TEXT NOT NULL, PRIMARY KEY(project_id,id)
);
CREATE INDEX IF NOT EXISTS decision_times ON decisions(project_id,start,end);
CREATE TABLE IF NOT EXISTS renders(
    project_id TEXT REFERENCES projects(id) ON DELETE CASCADE,
    id TEXT, created TEXT, status TEXT, data TEXT NOT NULL, PRIMARY KEY(project_id,id)
);
CREATE INDEX IF NOT EXISTS history ON renders(project_id,created DESC);
CREATE INDEX IF NOT EXISTS busy_renders ON renders(status);
CREATE TABLE IF NOT EXISTS reports(
    project_id TEXT, id TEXT, data TEXT NOT NULL, PRIMARY KEY(project_id,id),
    FOREIGN KEY(project_id,id) REFERENCES renders(project_id,id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS staging(
    path TEXT PRIMARY KEY, device TEXT NOT NULL, inode TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS intents(
    id TEXT PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE, data TEXT NOT NULL
);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(config.DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def _discard_partial_files(project_id: str, render_id: str | None = None) -> None:
    """Only clean known scratch files inside interrupted projects in this library."""
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", project_id):
        return
    folder = config.PROJECTS_DIR / project_id
    names = ("analysis_16k.tmp.wav", "transcript.tmp", "waveform.tmp", "detections.tmp", "preview.tmp.mp4", "thumb.tmp.jpg")
    if render_id is not None:
        if not re.fullmatch(r"r_[a-zA-Z0-9_-]+", render_id):
            return
        folder = folder / "renders" / render_id
        names = ("mix.wav", "stem_original.wav", "stem_inserts.wav", "mix.ffgraph",
                 "video.mp4", "video.mov", "video.webm", "captions.srt", "captions.vtt", "qc.json", "qc.md")
    try:
        if folder.resolve() != folder:
            return
        for name in names:
            (folder / name).unlink(missing_ok=True)
    except OSError:
        # A file held by a surviving FFmpeg process must not block recovery.
        pass



def track_staging(path, *, finished=False):
    with _lock, closing(_connect()) as conn, conn:
        if finished:
            conn.execute("DELETE FROM staging WHERE path=?", (str(path),))
        else:
            stat = path.lstat()
            conn.execute("INSERT INTO staging VALUES(?,?,?)", (str(path), str(stat.st_dev), str(stat.st_ino)))


def _recover_staging(conn):
    for row in conn.execute("SELECT * FROM staging").fetchall():
        path = Path(row["path"])
        try:
            if re.fullmatch(r"\.bancut-[a-zA-Z0-9_-]+\.(mp4|mov|webm)", path.name) and path.resolve() == path:
                stat = path.lstat()
                if stat.st_ino and (str(stat.st_dev), str(stat.st_ino)) == (row["device"], row["inode"]):
                    path.unlink()
        except FileNotFoundError:
            pass
        except OSError:
            continue
        conn.execute("DELETE FROM staging WHERE path=?", (str(path),))


def init_db() -> None:
    with _lock, closing(_connect()) as conn, conn:
        conn.executescript(SCHEMA)
        conn.execute("BEGIN IMMEDIATE")
        if "plan_hash" not in {r[1] for r in conn.execute("PRAGMA table_info(projects)")}:
            for column in ("plan_hash TEXT", "detection_count INTEGER", "slot_count INTEGER", "status TEXT"):
                conn.execute(f"ALTER TABLE projects ADD COLUMN {column}")
            # Convert one document at a time. A bad row rolls back the entire migration.
            for row in conn.execute("SELECT id FROM projects").fetchall():
                data = conn.execute("SELECT data FROM projects WHERE id=?", (row["id"],)).fetchone()[0]
                _store(conn, Project.model_validate_json(data))
        if "eta" not in {r[1] for r in conn.execute("PRAGMA table_info(jobs)")}:
            conn.execute("ALTER TABLE jobs ADD COLUMN eta INTEGER")
        conn.execute("CREATE INDEX IF NOT EXISTS project_status ON projects(status)")
        _recover_staging(conn)
        for row in conn.execute("SELECT project_id FROM jobs WHERE type='preview' AND status='running'"):
            _discard_partial_files(row["project_id"])
        now = now_iso()
        conn.execute("UPDATE jobs SET status='failed', error='interrupted by server restart',updated_at=?,eta=NULL "
                     "WHERE status='running' OR (status='queued' AND id NOT IN (SELECT id FROM intents))", (now,))
        conn.execute("DELETE FROM intents WHERE id NOT IN (SELECT id FROM jobs WHERE status='queued')")
        for row in conn.execute("SELECT id,status FROM projects WHERE status IN ('analyzing','rendering') "
                                "AND id NOT IN (SELECT project_id FROM jobs WHERE status='queued')").fetchall():
            if row["status"] == "analyzing":
                _discard_partial_files(row["id"])
            _status(conn, row["id"], "failed" if row["status"] == "analyzing" else "review")
        for row in conn.execute("SELECT project_id,data FROM renders WHERE status IN ('queued','running') "
                                "AND id NOT IN (SELECT json_extract(data,'$.render') FROM intents "
                                "WHERE json_extract(data,'$.render') IS NOT NULL)").fetchall():
            record = RenderRecord.model_validate_json(row["data"])
            _discard_partial_files(row["project_id"], record.id)
            record.status, record.message, record.finished_at = "failed", "Export interrupted", now
            record.error = "Interrupted by restart. Start a new export."
            _render(conn, row["project_id"], record)


def _status(conn, pid, status):
    now = now_iso()
    conn.execute("UPDATE projects SET status=?,updated_at=?,data=json_set(data,'$.status',?,'$.updated_at',?) "
                 "WHERE id=?", (status, now, status, now, pid))


def set_status(pid, status):
    with _lock, closing(_connect()) as conn, conn:
        _status(conn, pid, status)


def _render(conn, pid, record):
    # Keep check summaries in history. Detailed spans belong only to the individual report.
    data = record.model_dump_json(exclude={"qc": {"spans"}})
    conn.execute("INSERT INTO renders VALUES(?,?,?,?,?) ON CONFLICT(project_id,id) DO UPDATE SET "
                 "status=excluded.status,data=excluded.data", (pid, record.id, record.created_at, record.status, data))
    if record.qc:
        conn.execute("INSERT OR REPLACE INTO reports VALUES(?,?,?)", (pid, record.id, record.qc.model_dump_json()))


def _store(conn, project, *, changes=None):
    pid = project.id
    header = project.model_dump_json(exclude={"detections", "slots", "renders"})
    conn.execute("INSERT INTO projects(id,data,updated_at,plan_hash,detection_count,slot_count,status) "
                 "VALUES(?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data,"
                 "updated_at=excluded.updated_at,plan_hash=excluded.plan_hash,detection_count=excluded.detection_count,"
                 "slot_count=excluded.slot_count,status=excluded.status",
                 (pid, header, project.updated_at, planner.compute_plan_hash(project),
                  len(project.detections), len(project.slots), project.status))
    if changes is None:
        conn.execute("INSERT OR REPLACE INTO plans VALUES(?,?)", (pid, _detections.dump_json(project.detections)))
        conn.execute("DELETE FROM decisions WHERE project_id=?", (pid,))
        for record in reversed(project.renders):
            _render(conn, pid, record)
    else:
        conn.executemany("DELETE FROM decisions WHERE project_id=? AND id=?", ((pid, key) for key in changes))
    conn.executemany("INSERT INTO decisions VALUES(?,?,?,?,?)",
                     ((pid, slot.id, slot.start, slot.end, slot.model_dump_json())
                      for slot in project.slots if changes is None or slot.id in changes))


def save_project(project: Project, *, changes=None) -> Project:
    """Full analysis or import. Pass changed slot IDs (empty for header only) for edits."""
    project.updated_at = now_iso()
    with _lock, closing(_connect()) as conn, conn:
        _store(conn, project, changes=changes)
    return project


def plan_revision(pid):
    with closing(_connect()) as conn:
        row = conn.execute("SELECT plan_hash FROM projects WHERE id=?", (pid,)).fetchone()
        return row[0] if row else None


def header(pid: str) -> Project | None:
    with closing(_connect()) as conn:
        row = conn.execute("SELECT data FROM projects WHERE id=?", (pid,)).fetchone()
        return Project.model_validate_json(row[0]) if row else None


def catalog():
    with closing(_connect()) as conn:
        rows = conn.execute("SELECT data,detection_count,slot_count,plan_hash,"
                            "(SELECT count(*) FROM renders r WHERE r.project_id=p.id) AS render_count "
                            "FROM projects p ORDER BY updated_at DESC").fetchall()
    return [(Project.model_validate_json(r["data"]), r) for r in rows]


def _history(conn, pid, offset, limit, full):
    rows = conn.execute("SELECT data FROM renders WHERE project_id=? ORDER BY created DESC,rowid DESC LIMIT ? OFFSET ?",
                        (pid, limit, offset))
    records = [RenderRecord.model_validate_json(row[0]) for row in rows]
    if full:
        for record in records:
            if record.qc:
                row = conn.execute("SELECT data FROM reports WHERE project_id=? AND id=?", (pid, record.id)).fetchone()
                if row:
                    record.qc = QCReport.model_validate_json(row[0])
    return records


def history(pid, offset=0, limit=20):
    with closing(_connect()) as conn:
        return _history(conn, pid, offset, limit, False)


def get_render(pid, rid):
    with closing(_connect()) as conn:
        row = conn.execute("SELECT r.data,q.data FROM renders r LEFT JOIN reports q USING(project_id,id) "
                           "WHERE project_id=? AND id=?", (pid, rid)).fetchone()
        if row:
            record = RenderRecord.model_validate_json(row[0])
            if row[1]:
                record.qc = QCReport.model_validate_json(row[1])
            return record


def get_project(project_id: str, *, history_limit=-1) -> Project | None:
    with closing(_connect()) as conn:
        conn.execute("BEGIN")
        row = conn.execute("SELECT p.data,a.detections FROM projects p JOIN plans a ON a.project_id=p.id WHERE p.id=?",
                           (project_id,)).fetchone()
        if not row:
            return None
        slots = conn.execute("SELECT data FROM decisions WHERE project_id=? ORDER BY start,end,rowid",
                             (project_id,)).fetchall()
        records = _history(conn, project_id, 0, history_limit, history_limit < 0) if history_limit else []
    project = Project.model_validate_json(row["data"])
    project.detections = _detections.validate_json(row["detections"])
    project.slots = [Slot.model_validate_json(s[0]) for s in slots]
    project.renders = records
    return project


def list_projects():
    return [project for project, _ in catalog()]


def delete_render(pid, rid):
    with _lock, closing(_connect()) as conn, conn:
        conn.execute("DELETE FROM renders WHERE project_id=? AND id=?", (pid, rid))


def update_render(project_id: str, render: RenderRecord, status=None) -> None:
    with _lock, closing(_connect()) as conn, conn:
        _render(conn, project_id, render)
        if status:
            _status(conn, project_id, status)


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



def pending():
    with closing(_connect()) as conn:
        return [(_job_from_row(r), json.loads(r["data"])) for r in conn.execute(
            "SELECT j.*,i.data FROM jobs j JOIN intents i ON j.id=i.id WHERE status='queued' ORDER BY j.rowid")]


def save_job(job: Job, intent=None, record=None) -> Job:
    job.updated_at = now_iso()
    with _lock:
        conn = _connect()
        try:
            conn.execute(
                "INSERT INTO jobs(id, project_id, type, status, progress, message, result, error, created_at, updated_at, eta) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET status=excluded.status, "
                "progress=excluded.progress, message=excluded.message, result=excluded.result, "
                "error=excluded.error, updated_at=excluded.updated_at, eta=excluded.eta",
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
                    job.updated_at, job.eta_seconds,
                ),
            )
            if intent is not None:
                conn.execute("INSERT INTO intents VALUES(?,?)", (job.id, json.dumps(intent)))
                if record:
                    _render(conn, job.project_id, record)
                    _status(conn, job.project_id, "rendering")
            elif job.status != "queued":
                conn.execute("DELETE FROM intents WHERE id=?", (job.id,))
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
        progress=row["progress"], eta_seconds=row["eta"],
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
    if row:
        job = _job_from_row(row)
        if job.status == "queued":
            with closing(_connect()) as conn:
                job.queue_position = conn.execute("SELECT COUNT(*) FROM jobs WHERE status='queued' AND rowid <= "
                                                  "(SELECT rowid FROM jobs WHERE id=?)", (job_id,)).fetchone()[0]
        return job
    return None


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
