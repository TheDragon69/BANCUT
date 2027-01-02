"""Persistent FIFO for local analysis, preview and export work."""
from __future__ import annotations

import os
import shutil
import threading
import time
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

from . import analysis, asr, config, db, previews, render
from .destination import Destination
from .models import Job, RenderRecord, VideoEncoder


def _new_id(prefix: str) -> str:
    return prefix + uuid.uuid4().hex[:12]


class JobManager:
    def __init__(self, max_workers: int):
        # One shared disk lane by default. Allow parallel CPU work on larger systems.
        capacity = max(1, min(max_workers, (os.cpu_count() or 1) // 4, int(config.setting("DISK_JOBS", "1"))))
        self._executor = ThreadPoolExecutor(max_workers=capacity, thread_name_prefix="bancut")
        self._gpu = threading.Semaphore(1)
        self._futures: dict[str, Future] = {}
        self._lock = threading.RLock()
        self._controls: dict[str, str | None] = {}
        self._jobs: dict[str, Job] = {}
        self._render_ids: dict[str, str] = {}
        self._closing = False

    def shutdown(self) -> None:
        with self._lock:
            self._closing = True
            for key, command in self._controls.items():
                if command is None and self._jobs[key].status == "running":
                    self._controls[key] = "pause" if self._jobs[key].type == "analyze" else "cancel"
        # Submitted but unstarted jobs retain their persisted intent for next launch.
        self._executor.shutdown(wait=True, cancel_futures=True)

    def pending_count(self):
        with self._lock:
            return len(self._jobs)

    def active_for_project(self, project_id: str, job_type: str | None = None) -> bool:
        with self._lock:
            return any(job.project_id == project_id and (job_type is None or job.type == job_type)
                       for job in self._jobs.values())

    def wait(self, job_id: str, timeout: float | None = None) -> Job | None:
        with self._lock:
            fut = self._futures.get(job_id)
        if fut is not None:
            fut.result(timeout=timeout)
        return db.get_job(job_id)

    def _create_job(self, job_type: str, project_id: str, intent=None, record=None) -> Job:
        now = db.now_iso()
        job = Job(id=_new_id("job_"), project_id=project_id, type=job_type, status="queued", created_at=now, updated_at=now)
        return db.save_job(job, intent, record)

    def _submit(self, kind, pid, intent, record=None):
        with self._lock:
            if self._closing or self.active_for_project(pid):
                raise RuntimeError("A job is already running for this project.")
            job = self._create_job(kind, pid, intent, record)
            self._track(job, intent)
            return job.model_copy()

    def _track(self, job, intent):
        with self._lock:
            self._jobs[job.id] = job
            if job.type == "render":
                self._render_ids[job.id] = intent["render"]
            self._controls[job.id] = None
            self._futures[job.id] = self._executor.submit(self._run, job, intent)

    def recover(self):
        for job, intent in db.pending():
            self._track(job, intent)

    def submit_analyze(self, project_id: str) -> Job:
        return self._submit("analyze", project_id, {})

    def submit_preview(self, pid):
        return self._submit("preview", pid, {})

    def submit_render(
        self, project_id: str, variant: str, quality: str, container: str, target: Destination | None = None,
        video_encoder: VideoEncoder = "copy", keep_stems: bool = True,
    ) -> tuple[Job, RenderRecord]:
        record = RenderRecord(id=_new_id("r_"), variant=variant, quality=quality, container=container,
                              video_encoder=video_encoder, keep_stems=keep_stems, created_at=db.now_iso(),
                              export_filename=target.path.name if target else None, message="Queued")
        intent = {"render": record.id, "encoder": video_encoder}
        if target:
            intent.update(path=str(target.path), original=target.original)
        return self._submit("render", project_id, intent, record), record

    def stop_analysis(self, job_id: str, command: str) -> bool:
        with self._lock:
            if job_id not in self._controls or self._controls[job_id] is not None:
                return False
            job = self._jobs[job_id]
            if command == "pause" and job.type != "analyze":
                return False
            self._controls[job_id] = command
            if self._futures[job_id].cancel():
                self._finish_error(job, asr.AnalysisStopped(command))
                self._forget(job_id)
            return True

    def _forget(self, key):
        with self._lock:
            self._controls.pop(key, None)
            self._jobs.pop(key, None)
            self._render_ids.pop(key, None)
            self._futures.pop(key, None)

    def _finish_error(self, job, exc):
        pid = job.project_id
        stop = isinstance(exc, asr.AnalysisStopped)
        paused = stop and str(exc) == "pause"
        job.status = ("paused" if paused else "cancelled") if stop else "failed"
        job.error = None if stop else str(exc)
        job.eta_seconds = None
        name = {"analyze": "Analysis", "render": "Render", "preview": "Preview"}[job.type]
        job.message = f"{name} {job.status}"
        if job.type == "analyze":
            if job.status == "cancelled":
                shutil.rmtree(config.PROJECTS_DIR / pid / "checkpoint", ignore_errors=True)
            db.set_status(pid, "uploaded" if job.status == "cancelled" else job.status)
        if job.type == "render":
            record = db.get_render(pid, self._render_ids[job.id])
            if record and record.status in ("queued", "running"):
                record.status, record.message, record.error = job.status, job.message, job.error
                record.finished_at = db.now_iso()
                db.update_render(pid, record, "review")
        db.save_job(job)

    def _run(self, job, intent):
        pid, key = job.project_id, job.id
        acquired = False
        stage_start = last_write = 0.0
        baseline = 0.0
        stage = ""

        def check_stop(*, final=False):
            with self._lock:
                command = self._controls.pop(key, None) if final else self._controls.get(key)
            if command:
                raise asr.AnalysisStopped(command)

        def progress(p, message):
            nonlocal last_write, baseline, stage_start, stage
            check_stop()
            now = time.monotonic()
            if job.message == message and now - last_write < .5:
                return
            last_write = now
            current_stage = message.split(" · ")[0]
            if stage != current_stage:
                stage, baseline, stage_start = current_stage, p, now
            job.message = message
            end = {"Running QC": .99, "Extracting analysis audio": .29, "Creating 540p preview": .98,
                   "Measuring mix loudness": .20,
                   "Verifying linked original": {"analyze": .08, "preview": .05, "render": .04}[job.type],
                   "Transcribing audio": .55, "Copying original streams for adult master": .65}.get(stage, .84)
            job.eta_seconds = (round(max(0, end - p) * (now - stage_start) / (p - baseline))
                               if p > baseline and now - stage_start > 1 else None)
            job.progress = max(job.progress, round(p, 3))
            db.save_job(job)

        try:
            if (job.type == "analyze" and config.setting("WHISPER_DEVICE", "auto") != "cpu"
                    or intent.get("encoder") == "h264_nvenc"):
                while not self._gpu.acquire(timeout=.2):
                    check_stop()
                    if self._closing:
                        return
                acquired = True
            with self._lock:
                check_stop()
                if self._closing:
                    return
                job.status = "running"
                progress(.02, {"analyze": "Starting analysis", "preview": "Starting preview",
                               "render": "Starting render"}[job.type])
            if job.type == "analyze":
                job.result = analysis.analyze_project(pid, progress, check_stop)
                job.message = "Analysis complete"
            elif job.type == "preview":
                job.result = previews.build_proxy(pid, progress, check_stop)
                job.message = "Preview ready"
            else:
                target = None
                if "path" in intent:
                    target = Destination(Path(intent["path"]), tuple(intent["original"]) if intent["original"] else None)
                record = db.get_render(pid, intent["render"])
                result = render.render_project(pid, record.id, record.variant, record.quality, record.container,
                                               progress, target=target, check_stop=check_stop)
                job.message = result.message
                job.result = {"render_id": record.id, "qc_overall": result.qc.overall if result.qc else None}
            job.status, job.progress, job.eta_seconds = "done", 1.0, None
            db.save_job(job)
        except Exception as exc:
            self._finish_error(job, exc)
        finally:
            if acquired:
                self._gpu.release()
            self._forget(key)


manager = JobManager(config.WEB_CONCURRENCY)
