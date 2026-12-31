"""Render readiness checks for edit timing, speech, captions and metadata."""

from __future__ import annotations

from datetime import datetime, timezone

from . import db, profanity, tts as tts_mod
from .models import Consent, PreflightItem, PreflightReport, Project
from .planner import tts_slots, variant_overlaps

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
    complete = project.status not in {"uploaded", "analyzing", "failed"} and all(
        detection.id in covered for detection in project.detections
    )
    items.append(PreflightItem(
        id="clean_plan", label="Speech cleanup", status="pass" if complete else "fail",
        detail="All detections are covered." if complete else "Run analysis again before rendering.",
        variants=["clean"],
    ))

    # Legacy API clients may have edits that do not participate in a clean export.
    # Share identical checks, but scope failures to the output that uses the edit.
    consents = db.list_consents()
    for variant in ("edited", "clean"):
        for check in _edit_checks(project, variant, consents):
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


def _edit_checks(project: Project, variant: str, consents: list[Consent]) -> list[PreflightItem]:
    overlaps = variant_overlaps(project, variant)
    checks = [PreflightItem(
        id="timing", label="Audio timing", status="fail" if overlaps else "pass",
        detail="Overlapping audio edits. Check the transcript timing and run analysis again."
        if overlaps else "Every edited span has its own time window.",
        variants=[variant],
    )]

    speech = tts_slots(project, variant)
    missing = [slot.id for slot, text, _ in speech if not text]
    if missing:
        checks.append(PreflightItem(
            id="replacement_text", label="Replacement text", status="fail",
            detail="Missing text for spans: " + ", ".join(missing), variants=[variant],
        ))

    failures = []
    for slot, text, _ in speech:
        if not slot.voice_id or not text:
            continue
        voice = tts_mod.get_voice(slot.voice_id)
        if not voice:
            failures.append(f"{slot.id}: voice '{slot.voice_id}' not found")
        elif not voice.available:
            failures.append(f"{slot.id}: voice '{voice.display_name}' is not available on this machine")
        elif voice.requires_consent and not tts_mod.voice_has_valid_consent(voice.id, consents):
            failures.append(f"{slot.id}: voice '{voice.display_name}' has no valid consent record")
    checks.append(PreflightItem(
        id="consent", label="Voice consent", status="fail" if failures else "pass",
        detail="; ".join(failures) or "All selected voices are available and any consent-restricted voice has a valid record.",
        variants=[variant],
    ))

    status = "pass"
    detail = "No synthesized speech required by the current plan."
    if speech:
        try:
            provider = tts_mod.resolve_provider(project)
            if provider == "placeholder":
                status = "warn"
                detail = "No real TTS engine is available; the placeholder tone voice will be used."
            else:
                detail = f"Provider '{provider}' is available."
        except Exception as exc:
            status = "fail"
            detail = str(exc)
    checks.append(PreflightItem(
        id="tts_provider", label="Speech provider", status=status, detail=detail, variants=[variant],
    ))
    return checks
