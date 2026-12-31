"""In-process durable job runner. Jobs are persisted in SQLite and executed on a small thread pool."""

from __future__ import annotations

import threading
import uuid
from concurrent.futures import Future, ThreadPoolExecutor

from . import analysis, config, db, render
from .destination import Destination
from .models import Job, RenderRecord, VideoEncoder


def _new_id(prefix: str) -> str:
    return prefix + uuid.uuid4().hex[:12]


class JobManager:
    def __init__(self, max_workers: int):
        self._executor = ThreadPoolExecutor(max_workers=max(1, max_workers), thread_name_prefix="bancut")
        self._futures: dict[str, Future] = {}
        self._lock = threading.Lock()

    def shutdown(self) -> None:
        """Finish submitted work before releasing the desktop library lock."""
        self._executor.shutdown(wait=True)

    # ------------------------------------------------------------ introspection
    def active_for_project(self, project_id: str, job_type: str | None = None) -> bool:
        with self._lock:
            for job_id, fut in list(self._futures.items()):
                if fut.done():
                    self._futures.pop(job_id, None)
                    continue
                job = db.get_job(job_id)
                if job and job.project_id == project_id and job.status in ("queued", "running"):
                    if job_type is None or job.type == job_type:
                        return True
        return False

    def wait(self, job_id: str, timeout: float | None = None) -> Job | None:
        with self._lock:
            fut = self._futures.get(job_id)
        if fut is not None:
            try:
                fut.result(timeout=timeout)
            except Exception:
                pass
        return db.get_job(job_id)

    # ------------------------------------------------------------ job creation
    def _create_job(self, job_type: str, project_id: str) -> Job:
        now = db.now_iso()
        job = Job(id=_new_id("job_"), project_id=project_id, type=job_type, status="queued", created_at=now, updated_at=now)
        db.save_job(job)
        return job

    def _set(self, job_id: str, **fields) -> Job | None:
        job = db.get_job(job_id)
        if not job:
            return None
        for key, value in fields.items():
            setattr(job, key, value)
        return db.save_job(job)

    def _track(self, job_id: str, future: Future) -> None:
        with self._lock:
            self._futures[job_id] = future

    # ------------------------------------------------------------ analyze
    def submit_analyze(self, project_id: str) -> Job:
        job = self._create_job("analyze", project_id)
        fut = self._executor.submit(self._run_analyze, job.id, project_id)
        self._track(job.id, fut)
        return job

    def _run_analyze(self, job_id: str, project_id: str) -> None:
        self._set(job_id, status="running", progress=0.02, message="Starting analysis")

        def cb(p: float, msg: str) -> None:
            self._set(job_id, progress=round(p, 3), message=msg)

        try:
            summary = analysis.analyze_project(project_id, cb)
            self._set(job_id, status="done", progress=1.0, message="Analysis complete", result=summary)
        except Exception as exc:
            self._set(job_id, status="failed", error=str(exc), message="Analysis failed")
            project = db.get_project(project_id)
            if project:
                project.status = "failed"
                db.save_project(project)

    # ------------------------------------------------------------ render
    def submit_render(
        self, project_id: str, variant: str, quality: str, container: str, target: Destination | None = None,
        video_encoder: VideoEncoder = "copy",
    ) -> tuple[Job, RenderRecord]:
        record = RenderRecord(
            id=_new_id("r_"),
            variant=variant,  # type: ignore[arg-type]
            quality=quality,  # type: ignore[arg-type]
            container=container,  # type: ignore[arg-type]
            video_encoder=video_encoder,
            export_filename=target.path.name if target else None,
            status="queued",
            message="Queued",
            created_at=db.now_iso(),
        )
        project = db.get_project(project_id)
        if not project:
            raise RuntimeError("Project not found.")
        project.renders.insert(0, record)
        project.status = "rendering"
        db.save_project(project)
        job = self._create_job("render", project_id)
        fut = self._executor.submit(self._run_render, job.id, project_id, record.id, variant, quality, container, target)
        self._track(job.id, fut)
        return job, record

    def _run_render(
        self, job_id: str, project_id: str, render_id: str, variant: str, quality: str, container: str,
        target: Destination | None,
    ) -> None:
        self._set(job_id, status="running", progress=0.03, message="Starting render")

        def cb(p: float, msg: str) -> None:
            self._set(job_id, progress=round(p, 3), message=msg)

        try:
            record = render.render_project(project_id, render_id, variant, quality, container, cb, target=target)
            self._set(
                job_id,
                status="done",
                progress=1.0,
                message=record.message or "Render complete",
                result={"render_id": render_id, "qc_overall": record.qc.overall if record.qc else None},
            )
        except Exception as exc:
            self._set(job_id, status="failed", error=str(exc), message="Render failed")
            record = next((r for r in (db.get_project(project_id).renders if db.get_project(project_id) else []) if r.id == render_id), None)
            if record and record.status != "failed":
                record.status = "failed"
                record.error = str(exc)
                record.message = "Render failed"
                db.update_render(project_id, record)


manager = JobManager(config.WEB_CONCURRENCY)
