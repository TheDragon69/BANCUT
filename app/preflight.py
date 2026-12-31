"""Render readiness checks for edit timing, speech, captions and metadata."""

from __future__ import annotations

from datetime import datetime, timezone

from . import ffmpeg, profanity
from .models import PreflightItem, PreflightReport, Project
from .planner import variant_overlaps

_ALL_VARIANTS = ["edited", "clean", "adult"]


def _status_for(items: list[PreflightItem], variant: str) -> dict:
    relevant = [i for i in items if variant in i.variants]
    blocking = [i for i in relevant if i.status == "fail"]
    warns = [i for i in relevant if i.status == "warn"]
    if blocking:
        state = "fail"
    elif warns:
        state = "warn"
    else:
        state = "pass"
    return {
        "status": state,
        "ready": not blocking,
        "blocking": [f"{i.label}: {i.detail}" for i in blocking],
        "warnings": [f"{i.label}: {i.detail}" for i in warns],
    }


def run_preflight(project: Project, *, source_available: bool = True) -> PreflightReport:
    items: list[PreflightItem] = []

    if not source_available:
        items.append(PreflightItem(
            id="source", label="Source video", status="fail",
            detail="Source media is missing.", variants=_ALL_VARIANTS,
        ))

    # Metadata scan
    metadata_text = " ".join([project.title or "", project.description or "", " ".join(project.tags or [])])
    hits = profanity.scan_text(metadata_text)
    if hits:
        words = ", ".join(sorted({h["text"] for h in hits}))
        items.append(
            PreflightItem(
                id="metadata",
                label="Title / description / tags",
                status="warn",
                detail=f"Flagged terms in metadata: {words}. Clean metadata before publishing to broad feeds.",
                variants=["edited", "clean"],
            )
        )
    elif not (project.title or "").strip():
        items.append(
            PreflightItem(id="metadata", label="Title / description / tags", status="warn",
                          detail="Title is empty.", variants=_ALL_VARIANTS)
        )
    else:
        items.append(
            PreflightItem(id="metadata", label="Title / description / tags", status="pass",
                          detail="No flagged terms found in metadata.", variants=_ALL_VARIANTS)
        )

    # Do not publish unanalysed audio or a plan that missed a detection.
    covered = {det_id for slot in project.slots if not slot.manual for det_id in slot.detection_ids}
    complete = project.status not in {"uploaded", "analyzing", "failed", "paused"} and all(
        detection.id in covered for detection in project.detections
    )
    analysis = project.analysis or {}
    if analysis.get("transcript_source") == "asr" and analysis.get("clock_version") != ffmpeg.CLOCK_VERSION:
        items.append(PreflightItem(
            id="audio_clock", label="Audio timeline", status="fail",
            detail="Run analysis again to align the transcript with the video clock.",
            variants=["clean", "edited"],
        ))
    items.append(PreflightItem(
        id="clean_plan", label="Speech cleanup", status="pass" if complete else "fail",
        detail="All detections are covered." if complete else "Run analysis again before rendering.",
        variants=["clean"],
    ))

    # Legacy API clients may have edits that do not participate in a clean export.
    # Share identical checks, but scope failures to the output that uses the edit.
    for variant in ("edited", "clean"):
        for check in _edit_checks(project, variant):
            same = next((i for i in items if i.id == check.id and i.status == check.status
                         and i.detail == check.detail), None)
            if same:
                same.variants.append(variant)
            else:
                items.append(check)

    # Captions source
    from . import config as app_config

    transcript_exists = (app_config.PROJECTS_DIR / project.id / "transcript.json").exists()
    items.append(
        PreflightItem(
            id="captions",
            label="Captions source",
            status="pass" if transcript_exists else "warn",
            detail="Transcript available for SRT/VTT captions." if transcript_exists
            else "No transcript available: captions will only cover slots and may be empty.",
            variants=_ALL_VARIANTS,
        )
    )

    variant_states = {v: _status_for(items, v) for v in _ALL_VARIANTS}
    return PreflightReport(
        generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        items=items,
        variants=variant_states,
    )


def _edit_checks(project: Project, variant: str) -> list[PreflightItem]:
    overlaps = variant_overlaps(project, variant)
    checks = [PreflightItem(
        id="timing", label="Audio timing", status="fail" if overlaps else "pass",
        detail="Overlapping audio edits. Check the transcript timing and run analysis again."
        if overlaps else "Every edited span has its own time window.",
        variants=[variant],
    )]
    return checks
