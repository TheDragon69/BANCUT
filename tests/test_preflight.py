"""Preflight gating: metadata, clean plan, timing, consent, provider."""

from __future__ import annotations

import json

from app import config, db, planner, preflight
from app import tts as tts_mod
from app.models import Consent
from helpers import approve, make_project, make_slot


def _write_transcript(project_id: str) -> None:
    pdir = config.PROJECTS_DIR / project_id
    pdir.mkdir(parents=True, exist_ok=True)
    (pdir / "transcript.json").write_text(json.dumps({"cues": [], "words": []}), encoding="utf-8")


def _ready_project(slots=None, **overrides):
    if slots is None:
        slots = [make_slot("s1", 1.0, 2.0, action="keep", clean_action="bleep")]
    data = dict(
        title="Neutral title",
        rights_confirmed=True,
        age_restricted=True,
        labels=["Explicit language"],
    )
    data.update(overrides)
    project = make_project(slots=slots, **data)
    _write_transcript(project.id)
    return approve(project)


def _items(report) -> dict:
    return {item.id: item for item in report.items}


def test_ready_project_passes_every_check():
    project = _ready_project()
    report = preflight.run_preflight(project)
    items = _items(report)
    assert set(items) == {
        "metadata", "clean_plan",
        "timing", "consent", "tts_provider", "captions",
    }
    assert {k: v.status for k, v in items.items()} == {k: "pass" for k in items}
    assert items["clean_plan"].variants == ["clean"]
    assert items["timing"].variants == ["edited", "clean"]
    assert items["captions"].detail.startswith("Transcript available")
    for variant in ("edited", "clean", "adult"):
        state = report.variants[variant]
        assert state["status"] == "pass"
        assert state["ready"] is True
        assert state["blocking"] == []
        assert state["warnings"] == []


def test_missing_transcript_warns_about_captions():
    project = _ready_project()
    (config.PROJECTS_DIR / project.id / "transcript.json").unlink()
    report = preflight.run_preflight(project)
    captions = _items(report)["captions"]
    assert captions.status == "warn"
    assert "No transcript available" in captions.detail
    for variant in ("edited", "clean", "adult"):
        assert report.variants[variant]["status"] == "warn"
        assert report.variants[variant]["ready"] is True
        assert any("Captions source" in w for w in report.variants[variant]["warnings"])


def test_render_does_not_require_approval_or_distribution_metadata():
    project = _ready_project(rights_confirmed=False, age_restricted=False, labels=[])
    project.approved = False
    project.approval_hash = None
    report = preflight.run_preflight(project)
    assert not {"approval", "rights", "adult_labels"}.intersection(_items(report))
    assert all(state["ready"] for state in report.variants.values())


def test_missing_text_only_blocks_affected_variant():
    project = _ready_project([make_slot("s1", 1, 2, action="dub", dub_text="", clean_action="bleep")])
    report = preflight.run_preflight(project)
    assert not report.variants["edited"]["ready"]
    assert report.variants["clean"]["ready"]
    assert report.variants["adult"]["ready"]
    assert "s1" in _items(report)["replacement_text"].detail


def test_metadata_scan_blocks_nothing_but_warns_edited_and_clean_only():
    project = _ready_project(title="Fucking brilliant clip")
    report = preflight.run_preflight(project)
    metadata = _items(report)["metadata"]
    assert metadata.status == "warn"
    assert metadata.variants == ["edited", "clean"]
    assert "fucking" in metadata.detail.lower()
    assert report.variants["edited"]["status"] == "warn"
    assert report.variants["clean"]["status"] == "warn"
    assert report.variants["edited"]["ready"] is True
    assert report.variants["adult"]["status"] == "pass"

    # Description and tags are scanned too.
    project = _ready_project(title="Neutral", description="what a shit show", tags=["clean"])
    metadata = _items(preflight.run_preflight(project))["metadata"]
    assert metadata.status == "warn" and "shit" in metadata.detail

    # Empty title warns on every variant.
    project = _ready_project(title="   ")
    report = preflight.run_preflight(project)
    metadata = _items(report)["metadata"]
    assert metadata.status == "warn"
    assert metadata.detail == "Title is empty."
    assert metadata.variants == ["edited", "clean", "adult"]
    assert report.variants["adult"]["status"] == "warn"


def test_clean_plan_warns_on_kept_non_manual_slots_only():
    project = _ready_project(
        slots=[
            make_slot("s1", 1.0, 2.0, action="keep", clean_action="keep"),
            make_slot("m1", 3.0, 4.0, action="keep", clean_action="keep", manual=True),
        ]
    )
    report = preflight.run_preflight(project)
    clean_plan = _items(report)["clean_plan"]
    assert clean_plan.status == "warn"
    assert "1 span(s)" in clean_plan.detail
    assert report.variants["clean"]["status"] == "warn"
    assert report.variants["clean"]["ready"] is True
    assert report.variants["edited"]["status"] == "pass"

    project.slots[0].clean_action = "bleep"
    approve(project)
    report = preflight.run_preflight(project)
    clean_plan = _items(report)["clean_plan"]
    assert clean_plan.status == "pass"
    assert report.variants["clean"]["status"] == "pass"


def test_overlapping_edited_spans_fail_timing_and_block_render():
    slots = [
        make_slot("a", 1.0, 2.0, action="substitute", clean_text="hello", clean_action="bleep"),
        make_slot("b", 1.5, 2.5, action="keep", clean_action="substitute", clean_text="world"),
    ]
    project = _ready_project(slots=slots)
    assert planner.variant_overlaps(project, "edited") == []
    assert planner.variant_overlaps(project, "clean") == [("a", "b")]

    report = preflight.run_preflight(project)
    timing = _items(report)["timing"]
    assert timing.status == "fail"
    assert "clean variant: slots a and b overlap" in timing.detail
    assert "edited variant" not in timing.detail
    assert report.variants["clean"]["ready"] is False
    assert report.variants["edited"]["ready"] is False
    assert report.variants["adult"]["ready"] is True

    # Remove the clean-variant overlap, then create an edited-variant one.
    project.slots[1].clean_action = "keep"
    approve(project)
    report = preflight.run_preflight(project)
    assert _items(report)["timing"].status == "pass"
    assert report.variants["edited"]["ready"] is True
    assert report.variants["clean"]["ready"] is True

    project.slots[1].action = "substitute"
    approve(project)
    report = preflight.run_preflight(project)
    timing = _items(report)["timing"]
    assert timing.status == "fail"
    assert "edited variant: slots a and b overlap" in timing.detail
    assert "clean variant" not in timing.detail
    assert report.variants["edited"]["ready"] is False


def _custom_voice(provider_voice: str = "sapi:Microsoft Zira Desktop"):
    return tts_mod.create_custom_voice(
        display_name="Studio Clone",
        provider_voice=provider_voice,
        language="en",
        requires_consent=True,
    )


def _consent(voice_id: str, **overrides) -> Consent:
    data = dict(
        id="c1", voice_id=voice_id, signer="Jane Doe", subject="Jane Doe",
        scope="BANCUT dubbing", signed_at="2025-01-01", created_at=db.now_iso(),
    )
    data.update(overrides)
    return Consent(**data)


def test_consent_preflight_tracks_missing_valid_expired_and_unknown_voices(monkeypatch):
    monkeypatch.setattr(tts_mod, "sapi_installed_voices", lambda refresh=False: ["Microsoft Zira Desktop"])
    monkeypatch.setattr(tts_mod, "edge_importable", lambda: False)
    voice = _custom_voice()
    slot = make_slot("s1", 1.0, 2.0, action="dub", clean_action="bleep", dub_text="hello", voice_id=voice.id)
    project = _ready_project(slots=[slot])

    # No consent record -> fail.
    report = preflight.run_preflight(project)
    consent = _items(report)["consent"]
    assert consent.status == "fail"
    assert "has no valid consent record" in consent.detail
    assert report.variants["edited"]["ready"] is False
    assert report.variants["adult"]["ready"] is True

    # Expired consent -> fail.
    expired = db.save_consent(_consent(voice.id, id="c_expired", expires_at="2020-01-01"))
    consent = _items(preflight.run_preflight(project))["consent"]
    assert consent.status == "fail" and "has no valid consent record" in consent.detail

    # Future-dated consent -> fail.
    db.delete_consent(expired.id)
    future = db.save_consent(_consent(voice.id, id="c_future", signed_at="2999-01-01"))
    consent = _items(preflight.run_preflight(project))["consent"]
    assert consent.status == "fail"

    # Valid consent -> pass.
    db.delete_consent(future.id)
    valid = db.save_consent(_consent(voice.id, id="c_valid"))
    report = preflight.run_preflight(project)
    consent = _items(report)["consent"]
    assert consent.status == "pass"
    assert report.variants["edited"]["ready"] is True

    # Unknown voice -> fail.
    db.delete_consent(valid.id)
    project.slots[0].voice_id = "custom:missing"
    consent = _items(preflight.run_preflight(project))["consent"]
    assert consent.status == "fail"
    assert "'custom:missing' not found" in consent.detail

    # Unavailable voice -> fail even with valid consent.
    missing = _custom_voice("sapi:Microsoft Nobody")
    db.save_consent(_consent(missing.id, id="c_missing"))
    project.slots[0].voice_id = missing.id
    consent = _items(preflight.run_preflight(project))["consent"]
    assert consent.status == "fail"
    assert "is not available on this machine" in consent.detail


def test_consent_check_covers_clean_variant_and_skips_keep_slots(monkeypatch):
    monkeypatch.setattr(tts_mod, "sapi_installed_voices", lambda refresh=False: ["Microsoft Zira Desktop"])
    monkeypatch.setattr(tts_mod, "edge_importable", lambda: False)
    voice = _custom_voice()
    # Slot is 'keep' in edited but 'substitute' in clean (using the custom voice).
    slot = make_slot(
        "s1", 1.0, 2.0, action="keep", clean_action="substitute",
        clean_text="hello", voice_id=voice.id,
    )
    project = _ready_project(slots=[slot])
    consent = _items(preflight.run_preflight(project))["consent"]
    assert consent.status == "fail"
    assert "has no valid consent record" in consent.detail

    # A keep slot that never triggers synthesis is not checked.
    slot.action = "keep"
    slot.clean_action = "mute"
    project = _ready_project(slots=[slot])
    assert _items(preflight.run_preflight(project))["consent"].status == "pass"


def test_tts_provider_preflight_status(monkeypatch):
    monkeypatch.setattr(tts_mod, "sapi_installed_voices", lambda refresh=False: [])
    monkeypatch.setattr(tts_mod, "edge_importable", lambda: False)
    slot = make_slot("s1", 1.0, 2.0, action="dub", clean_action="bleep", dub_text="hello")

    project = _ready_project(slots=[slot])
    item = _items(preflight.run_preflight(project))["tts_provider"]
    assert item.status == "warn"
    assert "placeholder tone voice" in item.detail

    project.tts_provider = "sapi"
    item = _items(preflight.run_preflight(project))["tts_provider"]
    assert item.status == "fail"
    assert "no Windows speech voices" in item.detail

    project.tts_provider = "edge"
    item = _items(preflight.run_preflight(project))["tts_provider"]
    assert item.status == "fail"
    assert "edge-tts" in item.detail

    monkeypatch.setattr(tts_mod, "sapi_installed_voices", lambda refresh=False: ["Microsoft Zira Desktop"])
    project.tts_provider = "auto"
    item = _items(preflight.run_preflight(project))["tts_provider"]
    assert item.status == "pass" and "Provider 'sapi' is available" in item.detail

    monkeypatch.setattr(tts_mod, "edge_importable", lambda: True)
    project.tts_provider = "edge"
    item = _items(preflight.run_preflight(project))["tts_provider"]
    assert item.status == "pass" and "Provider 'edge' is available" in item.detail

    # No synthesis required anywhere -> pass regardless of provider setup.
    monkeypatch.setattr(tts_mod, "sapi_installed_voices", lambda refresh=False: [])
    monkeypatch.setattr(tts_mod, "edge_importable", lambda: False)
    no_tts = _ready_project(slots=[make_slot("s1", 1.0, 2.0, action="keep", clean_action="mute")], tts_provider="sapi")
    item = _items(preflight.run_preflight(no_tts))["tts_provider"]
    assert item.status == "pass"
    assert "No synthesized speech required" in item.detail
