"""Render readiness checks for edit timing, speech, captions and metadata."""

from __future__ import annotations

from datetime import datetime, timezone

from . import db, profanity, tts as tts_mod
from .models import PreflightItem, PreflightReport, Project
from .planner import effective_action, tts_slots, variant_overlaps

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


def run_preflight(project: Project) -> PreflightReport:
    items: list[PreflightItem] = []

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

    # Clean variant completeness
    unclean = [s for s in project.slots if not s.manual and s.clean_action == "keep"]
    if unclean:
        items.append(
            PreflightItem(id="clean_plan", label="Clean variant covers every flagged span", status="warn",
                          detail=f"{len(unclean)} span(s) are left as 'keep' in the clean variant.", variants=["clean"])
        )
    else:
        items.append(
            PreflightItem(id="clean_plan", label="Clean variant covers every flagged span", status="pass",
                          detail="Every flagged span has a mute, bleep or substitute action in the clean variant.",
                          variants=["clean"])
        )

    # Edited spans must not overlap in either rendered variant
    overlap_notes: list[str] = []
    for variant in ("edited", "clean"):
        for first, second in variant_overlaps(project, variant):
            overlap_notes.append(f"{variant} variant: slots {first} and {second} overlap")
    if overlap_notes:
        items.append(
            PreflightItem(id="timing", label="Edited spans do not overlap", status="fail",
                          detail="; ".join(overlap_notes) + ". Move or shorten one of the spans.",
                          variants=["edited", "clean"])
        )
    else:
        items.append(
            PreflightItem(id="timing", label="Edited spans do not overlap", status="pass",
                          detail="Every edited span has its own time window.", variants=["edited", "clean"])
        )

    # Validate text only for the variant that will actually synthesize it.
    for variant in ("edited", "clean"):
        missing = [slot.id for slot, text, _ in tts_slots(project, variant) if not text]
        if missing:
            items.append(PreflightItem(
                id="replacement_text", label="Replacement text", status="fail",
                detail="Missing text for spans: " + ", ".join(missing), variants=[variant],
            ))

    # Voice consent for every voice used by TTS actions
    consents = db.list_consents()
    consent_failures: list[str] = []
    for variant in ("edited", "clean"):
        for slot, text, _action in tts_slots(project, variant):
            if not slot.voice_id or not text:
                continue
            voice = tts_mod.get_voice(slot.voice_id)
            if not voice:
                consent_failures.append(f"{slot.id}: voice '{slot.voice_id}' not found")
                continue
            if not voice.available:
                consent_failures.append(f"{slot.id}: voice '{voice.display_name}' is not available on this machine")
                continue
            if voice.requires_consent and not tts_mod.voice_has_valid_consent(voice.id, consents):
                consent_failures.append(f"{slot.id}: voice '{voice.display_name}' has no valid consent record")
    if consent_failures:
        items.append(
            PreflightItem(id="consent", label="Voice consent", status="fail",
                          detail="; ".join(consent_failures), variants=["edited", "clean"])
        )
    else:
        items.append(
            PreflightItem(id="consent", label="Voice consent", status="pass",
                          detail="All selected voices are available and any consent-restricted voice has a valid record.",
                          variants=["edited", "clean"])
        )

    # TTS provider availability
    any_tts = any(tts_slots(project, v) for v in ("edited", "clean"))
    if any_tts:
        try:
            provider = tts_mod.resolve_provider(project)
            if provider == "placeholder":
                items.append(
                    PreflightItem(id="tts_provider", label="Speech provider", status="warn",
                                  detail="No real TTS engine is available; the placeholder tone voice will be used.",
                                  variants=["edited", "clean"])
                )
            else:
                items.append(
                    PreflightItem(id="tts_provider", label="Speech provider", status="pass",
                                  detail=f"Provider '{provider}' is available.", variants=["edited", "clean"])
                )
        except Exception as exc:
            items.append(
                PreflightItem(id="tts_provider", label="Speech provider", status="fail",
                              detail=str(exc), variants=["edited", "clean"])
            )
    else:
        items.append(
            PreflightItem(id="tts_provider", label="Speech provider", status="pass",
                          detail="No synthesized speech required by the current plan.", variants=["edited", "clean"])
        )

    # Captions source
    from . import config as app_config

    transcript_exists = (app_config.PROJECTS_DIR / project.id / "transcript.json").exists()
    items.append(
        PreflightItem(
            id="captions",
            label="Captions source",
            status="pass" if transcript_exists else "warn",
            detail="Transcript available; SRT/VTT will be generated for each variant." if transcript_exists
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
