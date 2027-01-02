"""BANCUT HTTP API: projects, review decisions, approvals, renders and QC."""

from __future__ import annotations

import errno
import hashlib
import json
import re
import shutil
import subprocess
import sys
import threading
import uuid
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import anyio
from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile
from .access import LocalAccess, Session, TRANSCRIPT_LIMIT, UploadRoute
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import __version__, analysis, asr, cache, config, db, ffmpeg, jobs, planner, preflight, render
from . import destination, storage, previews, profanity, transfers
from .models import (
    PreflightReport,
    Project,
    ProjectSummary,
    RenderOutputs,
    RenderRecord,
    Slot,
)
from .schemas import ApproveRequest, ManualSlotCreate, ProjectPatch, RenderRequest, SlotPatch
from .transcripts import parse_transcript

# Keep cleanup exclusive through upload, job submission and project updates.
_storage_lock = threading.Lock()
_writers = 0
_submissions = 0
_cleaning = False
_editing: set[str] = set()
_REPLACEMENT_LIMIT = TRANSCRIPT_LIMIT


async def _storage_access(request: Request):
    global _writers, _cleaning, _submissions
    path = request.scope["route"].path
    cleanup = request.method == "DELETE" and (path in {"/api/projects/{project_id}", "/api/cache-and-projects"} or "/renders/" in path)
    transfer = path.startswith("/api/transfers")
    if not transfer and (request.method == "GET" or not path.startswith(("/api/projects", "/api/cache"))):
        yield
        return
    origin = request.headers.get("origin")
    if (cleanup or transfer) and origin and origin != f"{request.url.scheme}://{request.url.netloc}":
        raise HTTPException(403, "Use the local studio to delete files.")
    submitting = request.method == "POST" and (
        path in {"/api/projects", "/api/projects/video", "/api/projects/link"}
        or path.endswith(("/finish", "/analyze", "/preview", "/transcript", "/render")))
    pid = request.path_params.get("project_id")
    with _storage_lock:
        if _cleaning or (cleanup and _writers) or pid in _editing:
            raise HTTPException(409, "Storage is busy. Try again after the current operation.")
        if submitting:
            if jobs.manager.pending_count() + _submissions >= config.MAX_JOBS:
                raise HTTPException(429, "The job queue is full. Wait for a job to finish.")
            _submissions += 1
        if pid:
            _editing.add(pid)
        _writers += 1
        _cleaning = cleanup
    try:
        yield
    finally:
        with _storage_lock:
            _editing.discard(pid)
            if submitting:
                _submissions -= 1
            _writers -= 1
            _cleaning = False


app = FastAPI(dependencies=[Depends(_storage_access)], title="BANCUT", version=__version__,
              docs_url=None, redoc_url=None, openapi_url="/api/openapi.json")
app.state.session = Session(config.setting("API_TOKEN", None))
app.router.route_class = UploadRoute
app.add_middleware(LocalAccess)
app.include_router(transfers.router)
db.init_db()
jobs.manager.recover()

VIDEO_MIME = {".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm",
              ".mkv": "video/x-matroska", ".avi": "video/x-msvideo", ".ts": "video/mp2t", ".flv": "video/x-flv",
              ".wmv": "video/x-ms-wmv", ".mpg": "video/mpeg", ".mpeg": "video/mpeg"}
DOWNLOAD_MIME = {
    "srt": "application/x-subrip; charset=utf-8",
    "vtt": "text/vtt; charset=utf-8",
    "qc_json": "application/json; charset=utf-8",
    "qc_md": "text/markdown; charset=utf-8",
    "stem_original": "audio/wav",
    "stem_inserts": "audio/wav",
    "mix": "audio/wav",
}


def _pdir(project_id: str) -> Path:
    return config.PROJECTS_DIR / project_id


def _get_project(project_id: str, *, header=False) -> Project:
    project = db.header(project_id) if header else db.get_project(project_id, history_limit=20)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")
    return project


def _project_payload(project: Project, *, compact=False, plan_hash: str | None = None) -> dict:
    omitted = {"source_identity"}
    if compact:
        omitted.update(("slots", "detections", "renders"))
    payload = project.model_dump(exclude=omitted)
    if compact:
        payload["detections"] = [{"id": d.id, "start": d.start, "end": d.end} for d in project.detections]
        payload["renders"] = [r.model_dump(exclude={"qc": {"spans", "metrics", "checks", "warnings"}})
                              for r in project.renders]
    payload["linked"] = project.source_identity is not None
    if payload["linked"]:
        payload["source_path"] = project.source_filename
    payload["preview_ready"] = (_pdir(project.id) / "preview.mp4").is_file()
    payload["preview_busy"] = jobs.manager.active_for_project(project.id, "preview")
    payload["resumable"] = (_pdir(project.id) / "checkpoint" / "manifest.json").is_file()
    payload["plan_hash"] = plan_hash or planner.compute_plan_hash(project)
    payload["approval_valid"] = bool(project.approved and project.approval_hash == payload["plan_hash"])
    available = storage.available(project)
    payload["preflight"] = preflight.run_preflight(project, source_available=available).model_dump()
    payload["source_url"] = f"/api/projects/{project.id}/source" if available else None
    return payload


def _summary(project: Project, row) -> ProjectSummary:
    return ProjectSummary(
        id=project.id,
        title=project.title,
        status=project.status,
        mode=project.mode,
        duration=project.media.duration if project.media else 0.0,
        detections=row["detection_count"],
        slots=row["slot_count"],
        approved=project.approved,
        approval_valid=bool(project.approved and project.approval_hash == row["plan_hash"]),
        renders=row["render_count"],
        has_video=bool(project.media and project.media.video_codec and storage.available(project)),
        created_at=project.created_at,
        updated_at=project.updated_at,
    )


async def _upload_chunks(file: UploadFile):
    while chunk := await file.read(1 << 20):
        yield chunk


async def _save_upload(upload: Request | UploadFile, dest: Path) -> str:
    limit = config.MAX_UPLOAD_BYTES
    too_large = HTTPException(413, f"Video exceeds BANCUT_MAX_UPLOAD_MB ({limit // 1048576} MiB).")
    if isinstance(upload, Request):
        length = upload.headers.get("content-length")
        size = int(length) if length and length.isdecimal() else None
        chunks = upload.stream()
    else:
        size = upload.size
        chunks = _upload_chunks(upload)
    if limit and size is not None and size > limit:
        raise too_large
    total = 0
    digest = hashlib.sha256()
    try:
        with storage.reserve([(dest.parent, size or 0)]):
            async with await anyio.open_file(dest, "wb") as out:
                space_check = 0
                async for chunk in chunks:
                    total += len(chunk)
                    if limit and total > limit:
                        raise too_large
                    if size is None and total >= space_check:
                        if shutil.disk_usage(dest.parent).free < len(chunk) + 64 * storage.MiB:
                            raise storage.SpaceError("Insufficient free space for this upload.")
                        space_check = total + 16 * storage.MiB
                    if chunk:
                        digest.update(chunk)
                        await out.write(chunk)
    except storage.SpaceError as exc:
        raise HTTPException(507, str(exc)) from exc
    except OSError as exc:
        if exc.errno == errno.ENOSPC:
            raise HTTPException(507, "Disk full while saving the video in the BANCUT data folder.") from exc
        raise
    if not total:
        raise HTTPException(422, "Uploaded file is empty.")
    if size is not None and total != size:
        raise HTTPException(400, "Incomplete video upload.")
    return digest.hexdigest()


def _store_transcript(file: UploadFile, folder: Path, replace: bool = False) -> tuple[int, int]:
    """Parse and atomically save a spooled upload on a worker thread."""
    filename = file.filename or ""
    if Path(filename).suffix.lower() not in config.ALLOWED_TRANSCRIPT_EXT:
        raise HTTPException(422, "Transcript must be .srt, .vtt or .json.")
    if file.size is not None and file.size > _REPLACEMENT_LIMIT:
        raise HTTPException(413, "Transcript is too large.")
    data = file.file.read(_REPLACEMENT_LIMIT + 1)
    if len(data) > _REPLACEMENT_LIMIT:
        raise HTTPException(413, "Transcript is too large.")
    try:
        parsed = parse_transcript(filename, data)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if replace:
        parsed["filename"] = filename
    asr.atomic_json(folder / "transcript.json", parsed)
    return len(parsed["cues"]), len(parsed["words"])


def _clear_review_caches() -> None:
    previews.cues.cache_clear()
    previews.formatted.cache_clear()
    profanity.clear_match_cache()


def _require_source(project: Project) -> None:
    if not storage.available(project):
        raise HTTPException(409, "Source media is missing.")


def _check_storage(path: Path) -> None:
    if path.resolve() != path:
        raise HTTPException(409, "Cannot clean a redirected storage folder.")


def _approval_errors(project: Project) -> list[str]:
    errors: list[str] = []
    seen: set[str] = set()
    for variant in ("edited", "clean"):
        for first, second in planner.variant_overlaps(project, variant):
            msg = f"Slots {first} and {second} overlap in the {variant} variant. Move or shorten one of them."
            if msg not in seen:
                seen.add(msg)
                errors.append(msg)
    return errors


# ============================================================ system

@app.get("/api/health")
def health() -> dict:
    return {
        "status": "ok",
        "version": __version__,
        "python": sys.version.split()[0],
        "ffmpeg": ffmpeg.version(),
        "asr": {"available": asr.asr_available(), "model": asr.asr_model_name(),
                "note": "Local speech recognition with faster-whisper."},
        "pipeline": ["ingest", "VAD/chunking", "ASR + alignment", "profanity/context planner", "gradual mute", "mix + mux + QC"],
        "cache": cache.stats(),
    }


@app.get("/api/cache/stats")
def cache_stats() -> dict:
    return cache.stats()


@app.delete("/api/cache-and-projects", status_code=204)
def clear_cache_and_projects() -> Response:
    projects = db.list_projects()
    if any(jobs.manager.active_for_project(p.id) for p in projects):
        raise HTTPException(409, "Wait for analysis and rendering to finish.")
    try:
        _check_storage(config.CACHE_DIR)
        _check_storage(config.PROJECTS_DIR)
        try:
            # Older libraries keep Whisper under cache/huggingface. Clear all
            # analysis artefacts, including retired cache layouts, without models.
            if config.CACHE_DIR.exists():
                for entry in config.CACHE_DIR.iterdir():
                    if entry.name == "huggingface" or config.MODEL_DIR.is_relative_to(entry):
                        continue
                    _check_storage(entry)
                    if entry.is_dir():
                        shutil.rmtree(entry)
                    else:
                        entry.unlink()
            for root in (config.DATA_DIR / "transfers", config.PROJECTS_DIR):
                _check_storage(root)
                if root.exists():
                    shutil.rmtree(root)
        finally:
            config.ensure_dirs()
        db.delete_all_projects()
        _clear_review_caches()
    except OSError as exc:
        raise HTTPException(409, "Cleanup incomplete. Close open files and retry.") from exc
    return Response(status_code=204)


# ============================================================ projects

@app.get("/api/projects")
def list_projects() -> list[ProjectSummary]:
    return [_summary(p, row) for p, row in db.catalog()]


@app.post("/api/projects", status_code=201)
async def create_project(
    file: UploadFile = File(...),
    title: str | None = Form(None),
    description: str = Form(""),
    mode: str = Form("clean"),
    language_hint: str = Form("auto"),
    transcript: UploadFile | None = File(None),
) -> dict:
    return await _create_project(file, file.filename or "video", title, description, mode, language_hint, transcript)


@app.post("/api/projects/video", status_code=201)
async def upload_video(request: Request, filename: str, title: str = "", language_hint: str = "auto") -> dict:
    """Stream the studio's video directly to project storage without a multipart temp copy."""
    return await _create_project(request, filename, title, "", "clean", language_hint, None)


@app.post("/api/transfers/{token}/finish", status_code=201)
async def finish_transfer(request: Request, token: str):
    with transfers.session(token) as (folder, state):
        path = folder / "video.part"
        digest = await transfers.verify(request, path, state)
        result = await _create_project(path, state["filename"], state["title"], "", "clean",
                                       state["language_hint"], None, digest)
        shutil.rmtree(folder, ignore_errors=True)
        return result


async def _create_project(
    file: Request | UploadFile | Path, filename: str, title: str | None, description: str,
    mode: str, language_hint: str, transcript: UploadFile | None, source_hash: str | None = None,
) -> dict:
    ext = Path(filename).suffix.lower()
    if ext not in config.ALLOWED_VIDEO_EXT:
        raise HTTPException(status_code=422, detail=f"Unsupported video format '{ext or 'none'}'. Use: {', '.join(sorted(config.ALLOWED_VIDEO_EXT))}.")
    if mode not in ("annotate", "clean"):
        raise HTTPException(status_code=422, detail="mode must be annotate or clean.")
    if language_hint not in ("auto", "ru", "en"):
        raise HTTPException(status_code=422, detail="language_hint must be auto, ru or en.")

    project_id = "p_" + uuid.uuid4().hex[:12]
    pdir = _pdir(project_id)
    pdir.mkdir(parents=True, exist_ok=True)
    source_path = pdir / f"source{ext}"
    try:
        (pdir / "cache-files.txt").write_text("v1\n", encoding="utf-8")
        if isinstance(file, Path):
            file.replace(source_path)
        else:
            source_hash = await _save_upload(file, source_path)
        try:
            media = await anyio.to_thread.run_sync(ffmpeg.probe_media, source_path)
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"FFprobe could not read the uploaded file: {exc}") from exc
        if not media.has_video:
            raise HTTPException(status_code=422, detail="The uploaded file has no video stream. BANCUT needs a video to copy.")
        if not media.has_audio:
            raise HTTPException(status_code=422, detail="The uploaded file has no audio stream to analyse or edit.")

        transcript_filename = None
        if transcript is not None and transcript.filename:
            await anyio.to_thread.run_sync(_store_transcript, transcript, pdir)
            transcript_filename = transcript.filename
    except BaseException:  # Also clean up interrupted uploads.
        if isinstance(file, Path) and source_path.exists():
            source_path.replace(file)
        shutil.rmtree(pdir, ignore_errors=True)
        raise

    now = db.now_iso()
    project = Project(
        id=project_id,
        title=(title or Path(filename).stem).strip()[:160] or "Untitled clip",
        description=description,
        mode=mode,  # type: ignore[arg-type]
        language_hint=language_hint,  # type: ignore[arg-type]
        source_filename=filename,
        source_path=f"source{ext}",
        media=media,
        status="analyzing",
        analysis={"source_hash": source_hash},
        transcript_filename=transcript_filename,
        created_at=now,
        updated_at=now,
    )
    db.save_project(project)
    return {"project": _project_payload(project), "job": jobs.manager.submit_analyze(project_id).model_dump()}


@app.get("/api/projects/{project_id}")
def get_project(project_id: str, compact: bool = False) -> dict:
    snapshot = db.project_snapshot(project_id, history_limit=20)
    if not snapshot:
        raise HTTPException(404, "Project not found.")
    project, plan_hash = snapshot
    return _project_payload(project, compact=compact, plan_hash=plan_hash)


@app.patch("/api/projects/{project_id}")
def patch_project(project_id: str, patch: ProjectPatch) -> dict:
    project = _get_project(project_id)
    if jobs.manager.active_for_project(project_id):
        raise HTTPException(409, "Wait for the current job before changing settings.")
    fields = patch.model_fields_set
    for key in fields:
        value = getattr(patch, key)
        if value is None:
            continue
        if key == "title":
            value = value.strip()[:160] or project.title
        elif key in ("tags", "labels"):
            value = [t.strip() for t in value if t.strip()][:30]
        setattr(project, key, value)
    if project.status == "rendered":
        project.status = "review"
    db.save_project(project, changes=set())
    return _project_payload(project)


@app.delete("/api/projects/{project_id}", status_code=204)
def delete_project(project_id: str):
    project = _get_project(project_id, header=True)
    if jobs.manager.active_for_project(project.id):
        raise HTTPException(status_code=409, detail="A job is still running for this project.")
    folder = _pdir(project.id)
    try:
        _check_storage(folder)
        if folder.parent != config.PROJECTS_DIR:
            raise HTTPException(409, "Unexpected project directory.")
        remaining = [other for other in db.list_projects() if other.id != project.id]
        legacy_keep = set()
        for other in remaining:
            legacy_keep.update(analysis.legacy_cache_files(other))
        cache.evict_project(folder, [_pdir(other.id) for other in remaining], legacy_keep)
        if folder.exists():
            shutil.rmtree(folder)
    except OSError as exc:
        raise HTTPException(409, "Cleanup incomplete. Close open files and retry.") from exc
    db.delete_project(project.id)
    _clear_review_caches()
    return Response(status_code=204)


@app.post("/api/projects/{project_id}/analyze")
def analyze_project(project_id: str) -> dict:
    project = _get_project(project_id, header=True)
    _require_source(project)
    if jobs.manager.active_for_project(project.id):
        raise HTTPException(status_code=409, detail="A job is already running for this project.")
    db.set_status(project.id, "analyzing")
    job = jobs.manager.submit_analyze(project.id)
    return {"job": job.model_dump()}


@app.post("/api/projects/{project_id}/transcript")
def upload_transcript(project_id: str, file: UploadFile = File(...)) -> dict:
    project = _get_project(project_id, header=True)
    _require_source(project)
    if jobs.manager.active_for_project(project.id):
        raise HTTPException(status_code=409, detail="A job is already running for this project.")
    cues, words = _store_transcript(file, _pdir(project.id), replace=True)
    shutil.rmtree(_pdir(project.id) / "checkpoint", ignore_errors=True)
    db.set_status(project.id, "analyzing", transcript_filename=file.filename)
    job = jobs.manager.submit_analyze(project.id)
    return {"job": job.model_dump(), "cues": cues, "words": words}


@app.get("/api/projects/{project_id}/transcript")
def get_transcript(project_id: str) -> Response:
    _get_project(project_id, header=True)
    path = _pdir(project_id) / "transcript.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail="No transcript available for this project.")
    # Already validated and serialized on import or recognition.
    return Response(content=path.read_bytes(), media_type="application/json")


@app.get("/api/projects/{project_id}/waveform")
def get_waveform(project_id: str, start: float = Query(0, ge=0, le=1e7),
                 end: float | None = Query(None, gt=0, le=1e7),
                 buckets: int = Query(480, ge=1, le=4096)) -> list[float]:
    project = _get_project(project_id, header=True)
    path = _pdir(project.id) / "waveform.json"
    if end is None and not start and buckets == 480 and path.exists():
        return json.loads(path.read_bytes())
    end = end if end is not None else (project.media.duration if project.media else 0)
    if start >= end:
        raise HTTPException(422, "Invalid waveform range.")
    digest = (project.analysis or {}).get("source_hash")
    if not digest:
        raise HTTPException(404, "Run analysis to generate waveform detail.")
    wav = analysis.audio_path(digest)
    detail = wav.with_suffix(".peaks.bin")
    if not detail.is_file():
        raise HTTPException(404, "Run analysis to generate waveform detail.")
    return ffmpeg.waveform_range(detail, start, end, buckets)


@app.get("/api/projects/{project_id}/source")
def get_source(project_id: str) -> FileResponse:
    project = _get_project(project_id, header=True)
    path = storage.source(project)
    if not storage.available(project):
        raise HTTPException(status_code=404, detail="Source media is missing or changed.")
    mime = VIDEO_MIME.get(path.suffix.lower(), "application/octet-stream")
    return FileResponse(path, media_type=mime)


@app.get("/api/projects/{project_id}/preflight")
def get_preflight(project_id: str) -> PreflightReport:
    project = _get_project(project_id)
    return preflight.run_preflight(project, source_available=storage.available(project))


# ============================================================ slots

@app.patch("/api/projects/{project_id}/slots/{slot_id}")
def patch_slot(project_id: str, slot_id: str, patch: SlotPatch) -> dict:
    project = _get_project(project_id)
    _idle(project_id)
    slot = next((s for s in project.slots if s.id == slot_id), None)
    if not slot:
        raise HTTPException(status_code=404, detail="Slot not found.")
    fields = patch.model_fields_set
    if not slot.manual:
        for forbidden in ("start", "end", "text", "context", "severity", "language"):
            if forbidden in fields:
                raise HTTPException(status_code=422, detail="Timing and source text can only be edited on manual slots.")
    duration = project.media.duration if project.media else None

    if slot.manual and ("start" in fields or "end" in fields):
        new_start = float(patch.start) if patch.start is not None else slot.start
        new_end = float(patch.end) if patch.end is not None else slot.end
        if new_end <= new_start + 0.02:
            raise HTTPException(status_code=422, detail="Slot end must be at least 0.02s after its start.")
        if new_start < 0 or (duration and new_end > duration + 0.05):
            raise HTTPException(status_code=422, detail="Slot must lie inside the media duration.")
        for other in project.slots:
            if other.id != slot.id and new_start < other.end - 0.001 and new_end > other.start + 0.001:
                raise HTTPException(status_code=422, detail=f"Manual slot overlaps slot {other.id}.")
        slot.start, slot.end = round(new_start, 3), round(new_end, 3)

    for key in fields:
        if key in ("start", "end"):
            continue
        if getattr(patch, key) is None:
            continue
        if key == "notes":
            slot.notes = (patch.notes or "")[:500]
        elif key == "text":
            slot.text = (patch.text or "").strip() or slot.text
        elif key == "context":
            slot.context = (patch.context or "")[:1000]
        else:
            setattr(slot, key, getattr(patch, key))
    if project.status == "rendered":
        project.status = "review"
    db.save_project(project, changes={slot.id})
    return _project_payload(project)


@app.post("/api/projects/{project_id}/slots", status_code=201)
def add_manual_slot(project_id: str, req: ManualSlotCreate) -> dict:
    project = _get_project(project_id)
    _idle(project_id)
    duration = project.media.duration if project.media else None
    if req.end <= req.start + 0.02:
        raise HTTPException(status_code=422, detail="End must be at least 0.02s after start.")
    if duration and req.end > duration + 0.05:
        raise HTTPException(status_code=422, detail=f"Slot exceeds media duration ({duration:.2f}s).")
    for other in project.slots:
        if req.start < other.end - 0.001 and req.end > other.start + 0.001:
            raise HTTPException(status_code=422, detail=f"New slot overlaps slot {other.id}. Move the boundaries.")
    slot = Slot(
        id="m" + uuid.uuid4().hex[:8],
        start=round(req.start, 3),
        end=round(req.end, 3),
        text=req.text.strip() or "(manual span)",
        context=req.context.strip() or "Manual mute",
        language=req.language,
        severity=req.severity,
        confidence=1.0,
        speaker=req.speaker,
        detection_ids=[],
        source="manual",
        action=req.action,
        notes=req.notes[:500],
        manual=True,
    )
    project.slots.append(slot)
    project.slots.sort(key=lambda s: (s.start, s.end))
    if project.status == "rendered":
        project.status = "review"
    db.save_project(project, changes={slot.id})
    return _project_payload(project)


@app.delete("/api/projects/{project_id}/slots/{slot_id}")
def delete_manual_slot(project_id: str, slot_id: str) -> dict:
    project = _get_project(project_id)
    _idle(project_id)
    slot = next((s for s in project.slots if s.id == slot_id), None)
    if not slot:
        raise HTTPException(status_code=404, detail="Slot not found.")
    if not slot.manual:
        raise HTTPException(status_code=422, detail="Only manual slots can be deleted; set detected spans to 'keep' instead.")
    project.slots = [s for s in project.slots if s.id != slot_id]
    if project.status == "rendered":
        project.status = "review"
    db.save_project(project, changes={slot.id})
    return _project_payload(project)


# ============================================================ approval & render

@app.post("/api/projects/{project_id}/approve")
def approve_plan(project_id: str, req: ApproveRequest) -> dict:
    project = _get_project(project_id)
    _idle(project_id)
    if not req.approved:
        project.approved = False
        project.approval_hash = None
        project.approved_at = None
        project.status = "review" if project.status == "rendered" else project.status
        db.save_project(project, changes=set())
        return _project_payload(project)
    errors = _approval_errors(project)
    if errors:
        raise HTTPException(status_code=422, detail={"message": "The plan is not ready for approval.", "errors": errors})
    project.approved = True
    project.approved_by = (req.approved_by or "Reviewer").strip()[:80] or "Reviewer"
    project.approved_at = db.now_iso()
    project.approval_hash = planner.compute_plan_hash(project)
    db.save_project(project, changes=set())
    return _project_payload(project)


@app.post("/api/projects/{project_id}/render", status_code=202)
def start_render(project_id: str, req: RenderRequest, request: Request):
    project = _get_project(project_id)
    if not project.media:
        raise HTTPException(status_code=422, detail="Project media is missing.")
    if jobs.manager.active_for_project(project.id):
        raise HTTPException(status_code=409, detail="A job is already running for this project. Wait for it to finish.")
    report = preflight.run_preflight(project, source_available=storage.available(project))
    state = report.variants.get(req.variant, {})
    if not state.get("ready"):
        raise HTTPException(
            status_code=422,
            detail={"message": f"Preflight blocked the {req.variant} render.", "blocking": state.get("blocking", [])},
        )
    try:
        container = render.resolve_container(project, req.container, req.video_encoder, req.variant)
    except render.RenderError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    target = None
    if req.choose_destination:
        local = {"localhost", "127.0.0.1", "::1"}
        origin = request.headers.get("origin")
        if (not request.client or request.client.host not in local or request.url.hostname not in local
                or (origin and urlsplit(origin).hostname not in local)):
            raise HTTPException(status_code=403, detail="Open BANCUT on localhost to choose a destination.")
        if req.variant != "clean" or req.quality != "final":
            raise HTTPException(status_code=422, detail="The save dialog is for final clean videos.")
        try:
            path = destination.choose_video(project.title, container, req.ui_language)
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            raise HTTPException(status_code=503, detail="Could not open the local Save As dialog.") from exc
        if path is None:
            return Response(status_code=204)
        try:
            target = destination.Destination.selected(path, container, config.PROJECTS_DIR)
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        if target.path.is_relative_to(config.DATA_DIR) and any(
                target.path.is_relative_to(root) for root in (config.CACHE_DIR, config.DATA_DIR / "transfers")):
            raise HTTPException(422, "Choose a destination outside the cache.")
        if any(other.source_identity and (target.path == storage.source(other) or
               (target.original and target.original[:2] == other.source_identity[:2])) for other in db.list_projects()):
            raise HTTPException(422, "Cannot overwrite a linked original.")

        # The picker can stay open while another tab edits or reanalyses the project.
        current = _get_project(project.id)
        if jobs.manager.active_for_project(project.id) or current != project:
            raise HTTPException(status_code=409, detail="The project changed. Refresh before rendering.")
    estimate = RenderRecord(id="estimate", variant=req.variant, container=container, quality=req.quality,
                            created_at=db.now_iso(), video_encoder=req.video_encoder, keep_stems=req.keep_stems)
    try:
        with storage.reserve(storage.export_files(project, estimate, target)):
            pass
    except storage.SpaceError as exc:
        raise HTTPException(507, str(exc)) from exc
    job, record = jobs.manager.submit_render(project.id, req.variant, req.quality, container, target,
                                             req.video_encoder, req.keep_stems)
    return {"job": job.model_dump(), "render": record.model_dump()}


@app.post("/api/jobs/{job_id}/{command}", status_code=202)
def control_analysis(job_id: str, command: Literal["pause", "cancel"]):
    if not jobs.manager.stop_analysis(job_id, command):
        raise HTTPException(409, "Job is no longer active or does not support this command.")
    return {"requested": command}


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    return job


@app.get("/api/projects/{project_id}/jobs")
def project_jobs(project_id: str) -> list:
    _get_project(project_id, header=True)
    return [j.model_dump() for j in db.list_jobs(project_id, limit=20)]


@app.get("/api/projects/{project_id}/renders/{render_id}")
def get_render(project_id: str, render_id: str) -> RenderRecord:
    record = db.get_render(project_id, render_id)
    if not record:
        raise HTTPException(status_code=404, detail="Render not found.")
    return record


@app.get("/api/projects/{project_id}/renders/{render_id}/download/{kind}")
def download_render(project_id: str, render_id: str, kind: str) -> FileResponse:
    project = _get_project(project_id, header=True)
    record = db.get_render(project_id, render_id)
    if not record:
        raise HTTPException(status_code=404, detail="Render not found.")
    if kind not in RenderOutputs.model_fields:
        raise HTTPException(status_code=404, detail="Unknown output kind.")
    rel = getattr(record.outputs, kind)
    if not rel:
        raise HTTPException(status_code=404, detail=f"This render has no '{kind}' output.")
    pdir = _pdir(project_id)
    full = (pdir / rel).resolve()
    try:
        full.relative_to((pdir / "renders" / render_id).resolve())
    except ValueError:
        raise HTTPException(status_code=404, detail="Invalid output path.")
    if not full.exists():
        raise HTTPException(status_code=404, detail="Output file is missing.")
    suffix = full.suffix.lower()
    if kind == "video":
        media_type = VIDEO_MIME.get(suffix, "application/octet-stream")
    else:
        media_type = DOWNLOAD_MIME.get(kind, "application/octet-stream")
    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", project.title).strip("_")[:48] or project_id
    download_name = f"{slug}_{record.variant}_{record.quality}_{kind}{suffix}"
    return FileResponse(full, media_type=media_type, filename=download_name)


def _idle(pid):
    if jobs.manager.active_for_project(pid):
        raise HTTPException(409, "Wait for the current job to finish.")


@app.get("/api/projects/{project_id}/renders")
def render_history(project_id: str, offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100)):
    _get_project(project_id, header=True)
    return db.history(project_id, offset, limit)


@app.delete("/api/projects/{project_id}/renders/{render_id}", status_code=204)
def remove_render(project_id: str, render_id: str):
    _idle(project_id)
    if not re.fullmatch(r"r_[a-zA-Z0-9_-]+", render_id) or not db.get_render(project_id, render_id):
        raise HTTPException(404, "Render not found.")
    folder = _pdir(project_id) / "renders" / render_id
    _check_storage(folder)
    try:
        if folder.exists():
            shutil.rmtree(folder)
    except OSError as exc:
        raise HTTPException(409, "Close the render files and retry.") from exc
    db.delete_render(project_id, render_id)
    return Response(status_code=204)


@app.get("/api/projects/{project_id}/cues")
def cue_page(project_id: str, variant: Literal["transcript", "edited", "clean", "adult"] = "transcript",
             offset: int = Query(0, ge=0), limit: int = Query(60, ge=1, le=200),
             at: float | None = Query(None, ge=0), search: str = Query("", max_length=500)):
    try:
        return previews.page(previews.revision(project_id, variant), offset, limit, at, search)
    except FileNotFoundError as exc:
        raise HTTPException(404, "Project not found.") from exc


@app.get("/api/projects/{project_id}/captions")
def preview_captions(project_id: str, variant: Literal["edited", "clean", "adult"] = "clean",
                     format: Literal["srt", "vtt"] | None = None) -> dict:
    try:
        key = previews.revision(project_id, variant)
        formats = (format,) if format else ("srt", "vtt")
        return {"variant": variant, "cue_count": len(previews.cues(key)[0]),
                **{fmt: previews.formatted(key, fmt) for fmt in formats}}
    except FileNotFoundError as exc:
        raise HTTPException(404, "Project not found.") from exc


@app.get("/api/projects/{project_id}/thumbnail")
def get_thumbnail(project_id: str):
    project = _get_project(project_id, header=True)
    _require_source(project)
    try:
        return FileResponse(previews.thumbnail(project), media_type="image/jpeg",
                            headers={"Cache-Control": "private, max-age=3600"})
    except (OSError, ffmpeg.FFmpegError) as exc:
        raise HTTPException(404, "Thumbnail unavailable.") from exc


@app.post("/api/projects/{project_id}/preview", status_code=202)
def build_preview(project_id: str):
    project = _get_project(project_id, header=True)
    _require_source(project)
    _idle(project_id)
    return {"job": jobs.manager.submit_preview(project_id)}


@app.get("/api/projects/{project_id}/preview")
def get_preview(project_id: str):
    project = _get_project(project_id, header=True)
    _require_source(project)
    path = _pdir(project.id) / "preview.mp4"
    if not path.is_file():
        raise HTTPException(404, "No preview available.")
    return FileResponse(path, media_type="video/mp4")


def _pick(request, language, drop_id=None):
    local = {"localhost", "127.0.0.1", "::1"}
    origin = request.headers.get("origin")
    if (not request.client or request.client.host not in local or request.url.hostname not in local
            or (origin and origin != f"{request.url.scheme}://{request.url.netloc}")):
        raise HTTPException(403, "Use the local studio to choose a source.")
    try:
        if drop_id is None:
            selected = destination.choose_source(language)
        else:
            folder = getattr(request.app.state, "drop_dir", None)
            if not folder or not re.fullmatch(r"[a-f0-9]{32}", drop_id):
                raise HTTPException(422, "Use Import video to choose the original.")
            ticket = Path(folder) / drop_id
            try:
                selected = Path(ticket.read_text(encoding="utf-8"))
                ticket.unlink()
            except FileNotFoundError as exc:
                raise HTTPException(422, "Use Import video to choose the original.") from exc
        if selected is None:
            return None
        path = selected.resolve(strict=True)
        if not path.is_file() or path.suffix.lower() not in config.ALLOWED_VIDEO_EXT:
            raise HTTPException(422, "Choose a supported video file.")
        if path.is_relative_to(config.DATA_DIR) or path.name.startswith(".bancut-"):
            raise HTTPException(422, "Choose a video outside BANCUT storage.")
        return path
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise HTTPException(503, "Unable to open the selected video.") from exc


@app.post("/api/projects/link", status_code=201)
def link_source(request: Request, title: str = "", language_hint: Literal["en", "ru", "auto"] = "auto",
                ui_language: Literal["en", "ru"] = "en", drop_id: str | None = None):
    path = _pick(request, ui_language, drop_id)
    if not path:
        return Response(status_code=204)
    try:
        identity = storage.identity(path)
        media = ffmpeg.probe_media(path)
        unchanged = identity == storage.identity(path)
    except (OSError, ffmpeg.FFmpegError) as exc:
        raise HTTPException(422, "Cannot read the selected video.") from exc
    if not media.has_audio or not media.has_video or not unchanged:
        raise HTTPException(422, "Select a stable video with audio.")
    pid = "p_" + uuid.uuid4().hex[:12]
    _pdir(pid).mkdir()
    (_pdir(pid) / "cache-files.txt").write_text("v1\n", encoding="utf-8")
    project = Project(id=pid, title=(title.strip() or path.stem)[:160], source_filename=path.name, mode="clean",
                      language_hint=language_hint, source_path=str(path), source_identity=identity, media=media,
                      status="analyzing", created_at=db.now_iso(), updated_at=db.now_iso())
    db.save_project(project)
    return {"project": _project_payload(project), "job": jobs.manager.submit_analyze(pid)}


@app.post("/api/projects/{project_id}/relink")
def relink(project_id: str, request: Request, ui_language: Literal["en", "ru"] = "en"):
    project = _get_project(project_id)
    _idle(project_id)
    if not project.source_identity:
        raise HTTPException(409, "Only linked projects can be relinked.")
    path = _pick(request, ui_language)
    if not path:
        return Response(status_code=204)
    expected = (project.analysis or {}).get("source_hash")
    try:
        identity = storage.identity(path)
        matches = expected and cache.file_hash(path) == expected and identity == storage.identity(path)
    except OSError as exc:
        raise HTTPException(409, "Unable to read the selected video.") from exc
    if not matches:
        raise HTTPException(409, "Content differs or is unverified. Import as a new project.")
    if _get_project(project_id) != project:
        raise HTTPException(409, "Project changed. Refresh and retry.")
    project.source_path, project.source_identity, project.source_filename = str(path), identity, path.name
    db.save_project(project, changes=set())
    return _project_payload(project)


# ============================================================ static frontend

if config.WEB_DIST.exists() and (config.WEB_DIST / "index.html").exists():
    app.mount("/", StaticFiles(directory=str(config.WEB_DIST), html=True), name="web")
else:
    @app.get("/")
    def root() -> dict:
        return {
            "message": "BANCUT API is running. The review UI has not been built yet (cd web && npm install && npm run build).",
            "schema": "/api/openapi.json",
            "health": "/api/health",
        }
