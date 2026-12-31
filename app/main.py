"""BANCUT HTTP API: projects, review decisions, approvals, renders, QC, voices and consent."""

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
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

import anyio
from fastapi import Body, Depends, FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__, analysis, asr, cache, config, db, ffmpeg, jobs, planner, preflight, profanity, render
from . import destination, tts as tts_mod
from .models import (
    Consent,
    Container,
    PreflightReport,
    Project,
    ProjectSummary,
    RenderOutputs,
    RenderRecord,
    Slot,
    Voice,
)
from .schemas import ApproveRequest, ConsentCreate, ManualSlotCreate, ProjectPatch, RenderRequest, SlotPatch, VoiceCreate
from .textutil import estimate_syllables
from .transcripts import parse_transcript

# Keep cleanup exclusive through upload, job submission and project updates.
_storage_lock = threading.Lock()
_writers = 0
_cleaning = False


async def _storage_access(request: Request):
    global _writers, _cleaning
    path = request.scope["route"].path
    cleanup = request.method == "DELETE" and path in {"/api/projects/{project_id}", "/api/cache-and-projects"}
    if not cleanup and (request.method == "GET" or not path.startswith(("/api/projects", "/api/cache"))):
        yield
        return
    origin = request.headers.get("origin")
    if cleanup and origin and origin != f"{request.url.scheme}://{request.url.netloc}":
        raise HTTPException(403, "Use the local studio to delete files.")
    with _storage_lock:
        if _cleaning or (cleanup and _writers):
            raise HTTPException(409, "Storage is busy. Try again after the current operation.")
        _writers += 1
        _cleaning = cleanup
    try:
        yield
    finally:
        with _storage_lock:
            _writers -= 1
            _cleaning = False


app = FastAPI(dependencies=[Depends(_storage_access)], title="BANCUT", version=__version__, description="Profanity-aware dubbing and clean-version studio")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
db.init_db()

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


def _get_project(project_id: str) -> Project:
    project = db.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")
    return project


def _project_payload(project: Project) -> dict:
    for slot in project.slots:
        if not slot.candidates:
            planner.refresh_slot(slot)
    payload = project.model_dump()
    payload["plan_hash"] = planner.compute_plan_hash(project)
    payload["approval_valid"] = planner.approval_is_valid(project)
    payload["preflight"] = preflight.run_preflight(project, source_available=_has_source(project)).model_dump()
    payload["source_url"] = f"/api/projects/{project.id}/source" if _has_source(project) else None
    return payload


def _summary(project: Project) -> ProjectSummary:
    return ProjectSummary(
        id=project.id,
        title=project.title,
        status=project.status,
        mode=project.mode,
        duration=project.media.duration if project.media else 0.0,
        detections=len(project.detections),
        slots=len(project.slots),
        approved=project.approved,
        approval_valid=planner.approval_is_valid(project),
        renders=len(project.renders),
        has_video=bool(project.media and project.media.video_codec and _has_source(project)),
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
    if size and size > shutil.disk_usage(dest.parent).free:
        raise HTTPException(507, "Not enough free disk space in the BANCUT data folder for this video.")
    total = 0
    digest = hashlib.sha256()
    try:
        async with await anyio.open_file(dest, "wb") as out:
            async for chunk in chunks:
                total += len(chunk)
                if limit and total > limit:
                    raise too_large
                if chunk:
                    digest.update(chunk)
                    await out.write(chunk)
    except OSError as exc:
        if exc.errno == errno.ENOSPC:
            raise HTTPException(507, "Disk full while saving the video in the BANCUT data folder.") from exc
        raise
    if not total:
        raise HTTPException(422, "Uploaded file is empty.")
    if size is not None and total != size:
        raise HTTPException(400, "Incomplete video upload.")
    return digest.hexdigest()


def _has_source(project: Project) -> bool:
    return (_pdir(project.id) / project.source_path).is_file()


def _require_source(project: Project) -> None:
    if not _has_source(project):
        raise HTTPException(409, "Source media is missing.")


def _check_storage(path: Path) -> None:
    if path.resolve() != path:
        raise HTTPException(409, "Cannot clean a redirected storage folder.")


def _approval_errors(project: Project) -> list[str]:
    errors: list[str] = []
    seen: set[str] = set()
    consents = db.list_consents()
    for variant in ("edited", "clean"):
        for slot, text, action in planner.tts_slots(project, variant):
            if not text:
                msg = f"Slot {slot.id} needs replacement text for '{action}' ({variant} variant)."
                if msg not in seen:
                    seen.add(msg)
                    errors.append(msg)
            if slot.voice_id:
                voice = tts_mod.get_voice(slot.voice_id)
                if not voice:
                    msg = f"Slot {slot.id} references an unknown voice '{slot.voice_id}'."
                elif not voice.available:
                    msg = f"Slot {slot.id}: voice '{voice.display_name}' is not available on this machine."
                elif voice.requires_consent and not tts_mod.voice_has_valid_consent(voice.id, consents):
                    msg = f"Slot {slot.id}: voice '{voice.display_name}' needs a valid consent record before synthesis."
                else:
                    continue
                if msg not in seen:
                    seen.add(msg)
                    errors.append(msg)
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
    installed = tts_mod.sapi_installed_voices()
    edge_ok = tts_mod.edge_importable()
    return {
        "status": "ok",
        "version": __version__,
        "python": sys.version.split()[0],
        "ffmpeg": ffmpeg.version(),
        "providers": {
            "sapi": {"available": bool(installed), "installed_voices": installed},
            "edge": {"available": edge_ok, "note": "Requires network access; offline-safe renders fall back to SAPI." if not edge_ok else "edge-tts importable; network required."},
            "placeholder": {"available": True, "note": "Tone fallback used only when no real voice engine exists."},
        },
        "asr": {"available": asr.asr_available(), "model": asr.asr_model_name(),
                "note": "Local speech recognition with faster-whisper."},
        "pipeline": ["ingest", "VAD/chunking", "ASR + alignment", "profanity/context planner", "TTS + timing fit", "mix + mux + QC"],
        "cache": cache.stats(),
        "voices": [v.model_dump() for v in tts_mod.list_voices()],
    }


@app.get("/api/cache/stats")
def cache_stats() -> dict:
    return cache.stats()


@app.delete("/api/cache/tts")
def clear_tts_cache() -> dict:
    removed = 0
    for path in config.TTS_CACHE_DIR.glob("*.wav"):
        try:
            path.unlink()
            removed += 1
        except OSError:
            pass
    return {"removed": removed, "cache": cache.stats()}


@app.delete("/api/cache-and-projects", status_code=204)
def clear_cache_and_projects() -> Response:
    projects = db.list_projects()
    if any(jobs.manager.active_for_project(p.id) for p in projects):
        raise HTTPException(409, "Wait for analysis and rendering to finish.")
    try:
        _check_storage(config.CACHE_DIR)
        _check_storage(config.PROJECTS_DIR)
        try:
            for root in (config.CACHE_DIR, config.PROJECTS_DIR):
                if root.exists():
                    shutil.rmtree(root)
        finally:
            config.ensure_dirs()
        cache.reset_stats()
        db.delete_all_projects()
    except OSError as exc:
        raise HTTPException(409, "Cleanup incomplete. Close open files and retry.") from exc
    return Response(status_code=204)


# ============================================================ projects

@app.get("/api/projects")
def list_projects() -> list[ProjectSummary]:
    return [_summary(p) for p in db.list_projects()]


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


async def _create_project(
    file: Request | UploadFile, filename: str, title: str | None, description: str,
    mode: str, language_hint: str, transcript: UploadFile | None,
) -> dict:
    ext = Path(filename).suffix.lower()
    if ext not in config.ALLOWED_VIDEO_EXT:
        raise HTTPException(status_code=422, detail=f"Unsupported video format '{ext or 'none'}'. Use: {', '.join(sorted(config.ALLOWED_VIDEO_EXT))}.")
    if mode not in ("annotate", "dub", "clean"):
        raise HTTPException(status_code=422, detail="mode must be annotate, dub or clean.")
    if language_hint not in ("auto", "ru", "en"):
        raise HTTPException(status_code=422, detail="language_hint must be auto, ru or en.")

    project_id = "p_" + uuid.uuid4().hex[:12]
    pdir = _pdir(project_id)
    pdir.mkdir(parents=True, exist_ok=True)
    source_path = pdir / f"source{ext}"
    try:
        (pdir / "cache-files.txt").write_text("v1\n", encoding="utf-8")
        source_hash = await _save_upload(file, source_path)
        try:
            media = ffmpeg.probe_media(source_path)
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"FFprobe could not read the uploaded file: {exc}") from exc
        if not media.has_video:
            raise HTTPException(status_code=422, detail="The uploaded file has no video stream. BANCUT needs a video to copy.")
        if not media.has_audio:
            raise HTTPException(status_code=422, detail="The uploaded file has no audio stream to analyse or edit.")

        transcript_filename = None
        if transcript is not None and transcript.filename:
            text_ext = Path(transcript.filename).suffix.lower()
            if text_ext not in config.ALLOWED_TRANSCRIPT_EXT:
                raise HTTPException(status_code=422, detail="Transcript must be .srt, .vtt or .json.")
            data = await transcript.read()
            try:
                parsed = parse_transcript(transcript.filename, data)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            (pdir / "transcript.json").write_text(json.dumps(parsed, ensure_ascii=False), encoding="utf-8")
            transcript_filename = transcript.filename
    except BaseException:  # Also clean up interrupted uploads.
        shutil.rmtree(pdir, ignore_errors=True)
        raise

    now = db.now_iso()
    project = Project(
        id=project_id,
        title=(title or Path(filename).stem).strip()[:160] or "Untitled clip",
        description=description,
        mode=mode,  # type: ignore[arg-type]
        default_clean_action="mute" if mode == "clean" else "bleep",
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
    job = jobs.manager.submit_analyze(project_id)
    return {"project": _project_payload(_get_project(project_id)), "job": job.model_dump()}


@app.get("/api/projects/{project_id}")
def get_project(project_id: str) -> dict:
    return _project_payload(_get_project(project_id))


@app.patch("/api/projects/{project_id}")
def patch_project(project_id: str, patch: ProjectPatch) -> dict:
    project = _get_project(project_id)
    fields = patch.model_fields_set
    old_default = project.default_clean_action
    for key in fields:
        value = getattr(patch, key)
        if key == "title" and value is not None:
            value = value.strip()[:160] or project.title
        if key == "tags" and value is not None:
            value = [t.strip() for t in value if t.strip()][:30]
        if key == "labels" and value is not None:
            value = [t.strip() for t in value if t.strip()][:30]
        setattr(project, key, value)
    if "default_clean_action" in fields and project.default_clean_action != old_default:
        for slot in project.slots:
            if not slot.manual and slot.clean_action == old_default:
                slot.clean_action = project.default_clean_action
    if project.status == "rendered":
        project.status = "review"
    db.save_project(project)
    return _project_payload(project)


@app.delete("/api/projects/{project_id}", status_code=204)
def delete_project(project_id: str):
    project = _get_project(project_id)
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
    return Response(status_code=204)


@app.post("/api/projects/{project_id}/analyze")
def analyze_project(project_id: str) -> dict:
    project = _get_project(project_id)
    _require_source(project)
    if jobs.manager.active_for_project(project.id):
        raise HTTPException(status_code=409, detail="A job is already running for this project.")
    project.status = "analyzing"
    db.save_project(project)
    job = jobs.manager.submit_analyze(project.id)
    return {"job": job.model_dump()}


@app.post("/api/projects/{project_id}/transcript")
async def upload_transcript(project_id: str, file: UploadFile = File(...)) -> dict:
    project = _get_project(project_id)
    _require_source(project)
    if jobs.manager.active_for_project(project.id):
        raise HTTPException(status_code=409, detail="A job is already running for this project.")
    ext = Path(file.filename or "").suffix.lower()
    if ext not in config.ALLOWED_TRANSCRIPT_EXT:
        raise HTTPException(status_code=422, detail="Transcript must be .srt, .vtt or .json.")
    data = await file.read()
    if len(data) > 20 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Transcript is too large.")
    try:
        parsed = parse_transcript(file.filename or "captions.srt", data)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    parsed["filename"] = file.filename
    (_pdir(project.id) / "transcript.json").write_text(json.dumps(parsed, ensure_ascii=False), encoding="utf-8")
    project.transcript_filename = file.filename
    project.status = "analyzing"
    db.save_project(project)
    job = jobs.manager.submit_analyze(project.id)
    return {"job": job.model_dump(), "cues": len(parsed["cues"]), "words": len(parsed["words"])}


@app.get("/api/projects/{project_id}/transcript")
def get_transcript(project_id: str) -> Response:
    _get_project(project_id)
    path = _pdir(project_id) / "transcript.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail="No transcript available for this project.")
    # Already validated and serialized on import or recognition.
    return Response(content=path.read_bytes(), media_type="application/json")


@app.get("/api/projects/{project_id}/waveform")
def get_waveform(project_id: str) -> list[float]:
    project = _get_project(project_id)
    path = _pdir(project.id) / "waveform.json"
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    src = _pdir(project.id) / project.source_path
    if not src.exists():
        raise HTTPException(status_code=404, detail="Source media is missing.")
    data = ffmpeg.compute_waveform(src)
    path.write_text(json.dumps(data), encoding="utf-8")
    return data


@app.get("/api/projects/{project_id}/source")
def get_source(project_id: str) -> FileResponse:
    project = _get_project(project_id)
    path = _pdir(project.id) / project.source_path
    if not path.exists():
        raise HTTPException(status_code=404, detail="Source media is missing.")
    mime = VIDEO_MIME.get(path.suffix.lower(), "application/octet-stream")
    return FileResponse(path, media_type=mime)


@app.get("/api/projects/{project_id}/preflight")
def get_preflight(project_id: str) -> PreflightReport:
    project = _get_project(project_id)
    return preflight.run_preflight(project, source_available=_has_source(project))


# ============================================================ slots

@app.patch("/api/projects/{project_id}/slots/{slot_id}")
def patch_slot(project_id: str, slot_id: str, patch: SlotPatch) -> dict:
    project = _get_project(project_id)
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
        if key == "voice_id":
            value = patch.voice_id
            if value is not None and not tts_mod.get_voice(value):
                raise HTTPException(status_code=422, detail=f"Voice '{value}' was not found.")
            slot.voice_id = value
        elif key == "clean_text":
            slot.clean_text = (patch.clean_text or "").strip()
        elif key == "dub_text":
            slot.dub_text = (patch.dub_text or "").strip()
        elif key == "notes":
            slot.notes = (patch.notes or "")[:500]
        elif key == "text":
            slot.text = (patch.text or "").strip() or slot.text
        elif key == "context":
            slot.context = (patch.context or "")[:1000]
        else:
            setattr(slot, key, getattr(patch, key))
    planner.refresh_slot(slot)
    if project.status == "rendered":
        project.status = "review"
    db.save_project(project)
    return _project_payload(project)


@app.post("/api/projects/{project_id}/slots", status_code=201)
def add_manual_slot(project_id: str, req: ManualSlotCreate) -> dict:
    project = _get_project(project_id)
    duration = project.media.duration if project.media else None
    if req.end <= req.start + 0.02:
        raise HTTPException(status_code=422, detail="End must be at least 0.02s after start.")
    if duration and req.end > duration + 0.05:
        raise HTTPException(status_code=422, detail=f"Slot exceeds media duration ({duration:.2f}s).")
    for other in project.slots:
        if req.start < other.end - 0.001 and req.end > other.start + 0.001:
            raise HTTPException(status_code=422, detail=f"New slot overlaps slot {other.id}. Move the boundaries.")
    if req.voice_id and not tts_mod.get_voice(req.voice_id):
        raise HTTPException(status_code=422, detail=f"Voice '{req.voice_id}' was not found.")
    action = req.action
    clean_text = req.clean_text.strip()
    dub_text = req.dub_text.strip()
    if action in ("dub", "insert") and not dub_text:
        raise HTTPException(status_code=422, detail="Phrase text (dub_text) is required for dub/insert slots.")
    if action == "substitute" and not clean_text:
        clean_text = dub_text
        if not clean_text:
            raise HTTPException(status_code=422, detail="Replacement text (clean_text) is required for substitute slots.")
    clean_action = req.clean_action or project.default_clean_action
    slot = Slot(
        id="m" + uuid.uuid4().hex[:8],
        start=round(req.start, 3),
        end=round(req.end, 3),
        text=req.text.strip() or dub_text or clean_text or "(manual span)",
        context=req.context.strip() or "Manual insert",
        language=req.language,
        severity=req.severity,
        confidence=1.0,
        speaker=req.speaker,
        detection_ids=[],
        source="manual",
        action=action,
        clean_action=clean_action if clean_action in ("keep", "mute", "bleep", "substitute") else "bleep",
        clean_text=clean_text,
        dub_text=dub_text,
        voice_id=req.voice_id,
        notes=req.notes[:500],
        manual=True,
    )
    planner.refresh_slot(slot)
    project.slots.append(slot)
    project.slots.sort(key=lambda s: (s.start, s.end))
    if project.status == "rendered":
        project.status = "review"
    db.save_project(project)
    return _project_payload(project)


@app.delete("/api/projects/{project_id}/slots/{slot_id}")
def delete_manual_slot(project_id: str, slot_id: str) -> dict:
    project = _get_project(project_id)
    slot = next((s for s in project.slots if s.id == slot_id), None)
    if not slot:
        raise HTTPException(status_code=404, detail="Slot not found.")
    if not slot.manual:
        raise HTTPException(status_code=422, detail="Only manual slots can be deleted; set detected spans to 'keep' instead.")
    project.slots = [s for s in project.slots if s.id != slot_id]
    if project.status == "rendered":
        project.status = "review"
    db.save_project(project)
    return _project_payload(project)


# ============================================================ approval & render

@app.post("/api/projects/{project_id}/approve")
def approve_plan(project_id: str, req: ApproveRequest) -> dict:
    project = _get_project(project_id)
    if not req.approved:
        project.approved = False
        project.approval_hash = None
        project.approved_at = None
        project.status = "review" if project.status == "rendered" else project.status
        db.save_project(project)
        return _project_payload(project)
    if jobs.manager.active_for_project(project.id):
        raise HTTPException(status_code=409, detail="Wait for the running job to finish before approving.")
    errors = _approval_errors(project)
    if errors:
        raise HTTPException(status_code=422, detail={"message": "The plan is not ready for approval.", "errors": errors})
    project.approved = True
    project.approved_by = (req.approved_by or "Reviewer").strip()[:80] or "Reviewer"
    project.approved_at = db.now_iso()
    project.approval_hash = planner.compute_plan_hash(project)
    if project.status in ("uploaded", "analyzing", "failed"):
        project.status = "review"
    db.save_project(project)
    return _project_payload(project)


@app.post("/api/projects/{project_id}/render", status_code=202)
def start_render(project_id: str, req: RenderRequest, request: Request):
    project = _get_project(project_id)
    if not project.media:
        raise HTTPException(status_code=422, detail="Project media is missing.")
    if jobs.manager.active_for_project(project.id):
        raise HTTPException(status_code=409, detail="A job is already running for this project. Wait for it to finish.")
    report = preflight.run_preflight(project, source_available=_has_source(project))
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

        # The picker can stay open while another tab edits or reanalyses the project.
        current = _get_project(project.id)
        if jobs.manager.active_for_project(project.id) or current != project:
            raise HTTPException(status_code=409, detail="The project changed. Refresh before rendering.")
    job, record = jobs.manager.submit_render(project.id, req.variant, req.quality, container, target, req.video_encoder)
    return {"job": job.model_dump(), "render": record.model_dump()}


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    return job


@app.get("/api/projects/{project_id}/jobs")
def project_jobs(project_id: str) -> list:
    _get_project(project_id)
    return [j.model_dump() for j in db.list_jobs(project_id, limit=20)]


@app.get("/api/projects/{project_id}/renders/{render_id}")
def get_render(project_id: str, render_id: str) -> RenderRecord:
    project = _get_project(project_id)
    record = next((r for r in project.renders if r.id == render_id), None)
    if not record:
        raise HTTPException(status_code=404, detail="Render not found.")
    return record


@app.get("/api/projects/{project_id}/renders/{render_id}/download/{kind}")
def download_render(project_id: str, render_id: str, kind: str) -> FileResponse:
    project = _get_project(project_id)
    record = next((r for r in project.renders if r.id == render_id), None)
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


@app.get("/api/projects/{project_id}/captions")
def preview_captions(project_id: str, variant: str = Query("clean", pattern="^(edited|clean|adult)$")) -> dict:
    project = _get_project(project_id)
    srt, vtt, count = render.preview_captions(project, variant)
    return {"variant": variant, "srt": srt, "vtt": vtt, "cue_count": count}


# ============================================================ voices & consent

@app.get("/api/voices")
def list_voices() -> list[Voice]:
    return tts_mod.list_voices()


@app.post("/api/voices", status_code=201)
def create_voice(req: VoiceCreate) -> Voice:
    if req.provider_voice.lower().startswith("placeholder"):
        raise HTTPException(status_code=422, detail="Custom voices must map to a real SAPI or Edge voice.")
    voice = tts_mod.create_custom_voice(
        display_name=req.display_name,
        provider_voice=req.provider_voice,
        language=req.language,
        gender=req.gender,
        style=req.style,
        description=req.description,
        requires_consent=req.requires_consent,
    )
    return tts_mod.get_voice(voice.id) or voice


@app.delete("/api/voices/{voice_id}", status_code=204)
def delete_voice(voice_id: str):
    voice = tts_mod.get_voice(voice_id)
    if not voice:
        raise HTTPException(status_code=404, detail="Voice not found.")
    if voice.builtin:
        raise HTTPException(status_code=422, detail="Built-in voices cannot be deleted.")
    db.delete_voice(voice_id)
    for consent in db.list_consents(voice_id):
        db.delete_consent(consent.id)
    return JSONResponse(status_code=204, content=None)


@app.get("/api/voices/{voice_id}/consents")
def list_voice_consents(voice_id: str) -> list[Consent]:
    if not tts_mod.get_voice(voice_id):
        raise HTTPException(status_code=404, detail="Voice not found.")
    return db.list_consents(voice_id)


@app.post("/api/voices/{voice_id}/consents", status_code=201)
def add_consent(voice_id: str, req: ConsentCreate) -> Consent:
    voice = tts_mod.get_voice(voice_id)
    if not voice:
        raise HTTPException(status_code=404, detail="Voice not found.")
    signed_at = req.signed_at or datetime.now(timezone.utc).date().isoformat()
    try:
        date.fromisoformat(signed_at[:10])
        if req.expires_at:
            date.fromisoformat(req.expires_at[:10])
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="signed_at and expires_at must be ISO dates (YYYY-MM-DD).") from exc
    consent = Consent(
        id="c_" + uuid.uuid4().hex[:10],
        voice_id=voice_id,
        signer=req.signer.strip(),
        subject=req.subject.strip(),
        scope=req.scope.strip(),
        evidence=req.evidence.strip(),
        signed_at=signed_at,
        expires_at=req.expires_at or None,
        notes=req.notes.strip(),
        created_at=db.now_iso(),
    )
    return db.save_consent(consent)


@app.get("/api/consents")
def all_consents() -> list[Consent]:
    return db.list_consents()


@app.delete("/api/consents/{consent_id}", status_code=204)
def delete_consent(consent_id: str):
    if not db.delete_consent(consent_id):
        raise HTTPException(status_code=404, detail="Consent record not found.")
    return JSONResponse(status_code=204, content=None)


# ============================================================ phrase bank

@app.get("/api/phrasebank")
def get_phrasebank() -> dict:
    bank = planner.load_phrasebank()
    languages = {}
    for lang, phrases in bank["languages"].items():
        languages[lang] = [
            {**p, "syllables": estimate_syllables(p["text"], lang)} for p in phrases
        ]
    return {"review_status": bank.get("review_status", ""), "languages": languages}


# ============================================================ static frontend

if config.WEB_DIST.exists() and (config.WEB_DIST / "index.html").exists():
    app.mount("/", StaticFiles(directory=str(config.WEB_DIST), html=True), name="web")
else:
    @app.get("/")
    def root() -> dict:
        return {
            "message": "BANCUT API is running. The review UI has not been built yet (cd web && npm install && npm run build).",
            "docs": "/docs",
            "health": "/api/health",
        }
