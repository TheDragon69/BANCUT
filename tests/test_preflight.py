"""Preflight gating: metadata, clean plan, timing."""

from __future__ import annotations

import json

from app import config, planner, preflight
from helpers import approve, make_detection, make_project, make_slot


def _write_transcript(project_id: str) -> None:
    pdir = config.PROJECTS_DIR / project_id
    pdir.mkdir(parents=True, exist_ok=True)
    (pdir / "transcript.json").write_text(json.dumps({"cues": [], "words": []}), encoding="utf-8")


def _ready_project(slots=None, **overrides):
    if slots is None:
        slots = [make_slot("s1", 1.0, 2.0, action="keep", clean_action="mute")]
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


def _items(report, variant=None) -> dict:
    return {item.id: item for item in report.items if not variant or variant in item.variants}


def test_ready_project_passes_every_check():
    project = _ready_project()
    report = preflight.run_preflight(project)
    items = _items(report)
    assert set(items) == {
        "metadata", "clean_plan",
        "timing", "captions",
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


def test_legacy_asr_needs_aligned_analysis_before_export():
    project = _ready_project(analysis={"transcript_source": "asr"})
    report = preflight.run_preflight(project)
    assert not report.variants["clean"]["ready"]
    assert not report.variants["edited"]["ready"]
    assert report.variants["adult"]["ready"]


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


def test_clean_plan_mutes_kept_detections_and_ignores_manual_inserts():
    project = _ready_project([
        make_slot("s1", 1, 2, clean_action="keep"),
        make_slot("m1", 3, 4, clean_action="keep", manual=True),
    ])
    assert [planner.effective_action(s, "clean") for s in project.slots] == ["mute", "keep"]
    assert preflight.run_preflight(project).variants["clean"]["status"] == "pass"


def test_uncovered_detection_blocks_clean_render():
    project = _ready_project(slots=[], detections=[make_detection("shit", 1, 2)])
    report = preflight.run_preflight(project)
    assert _items(report)["clean_plan"].status == "fail"
    assert not report.variants["clean"]["ready"]


def test_overlaps_block_only_the_affected_render():
    project = _ready_project([
        make_slot("a", 1, 2, action="mute", clean_action="mute"),
        make_slot("b", 1.5, 2.5, action="keep", clean_action="mute"),
    ])
    report = preflight.run_preflight(project)
    assert _items(report, "clean")["timing"].status == "fail"
    assert not report.variants["clean"]["ready"]
    assert report.variants["edited"]["ready"]
    assert report.variants["adult"]["ready"]

    project.slots[1].manual = True
    project.slots[1].action = "mute"
    report = preflight.run_preflight(project)
    assert _items(report, "edited")["timing"].status == "fail"
    assert not report.variants["edited"]["ready"]
    assert report.variants["clean"]["ready"]
