"""Render helpers and error paths (full render output is covered end-to-end in test_api.py)."""

from __future__ import annotations

import pytest

from app import db, render
from app.models import QCReport, QCCheck, RenderRecord
from helpers import make_project, make_slot


def _project_with_codec(codec: str | None):
    project = make_project()
    assert project.media is not None
    project.media.video_codec = codec
    return project


def test_resolve_container_matrix():
    assert render.resolve_container(_project_with_codec("h264"), None) == "mp4"
    assert render.resolve_container(_project_with_codec("h264"), "auto") == "mp4"
    assert render.resolve_container(_project_with_codec("h264"), "mp4") == "mp4"
    assert render.resolve_container(_project_with_codec("h264"), "mov") == "mov"
    assert render.resolve_container(_project_with_codec("hevc"), "auto") == "mp4"

    for codec in ("vp8", "vp9", "av1"):
        assert render.resolve_container(_project_with_codec(codec), "auto") == "webm"
        assert render.resolve_container(_project_with_codec(codec), "webm") == "webm"
    assert render.resolve_container(_project_with_codec("prores"), "mov") == "mov"
    assert render.resolve_container(_project_with_codec("dnxhd"), "mov") == "mov"

    with pytest.raises(render.RenderError, match="WebM is not possible"):
        render.resolve_container(_project_with_codec("h264"), "webm")
    with pytest.raises(render.RenderError, match="cannot be copied into MP4"):
        render.resolve_container(_project_with_codec("vp8"), "mp4")
    with pytest.raises(render.RenderError, match="cannot be copied into MP4"):
        render.resolve_container(_project_with_codec("prores"), "mp4")
    with pytest.raises(render.RenderError, match="Unsupported container"):
        render.resolve_container(_project_with_codec("h264"), "avi")

    no_media = make_project()
    no_media.media = None
    with pytest.raises(render.RenderError, match="no video stream"):
        render.resolve_container(no_media, None)
    with pytest.raises(render.RenderError, match="no video stream"):
        render.resolve_container(_project_with_codec(None), None)


def test_build_edits_for_each_variant():
    slots = [
        make_slot("k", 0.5, 1.0, action="keep", clean_action="keep"),
        make_slot("m", 1.0, 1.5, action="mute", clean_action="mute"),
        make_slot("b", 1.5, 2.0, action="bleep", clean_action="bleep"),
        make_slot("s", 2.0, 2.5, action="substitute", clean_text="fudge", clean_action="substitute"),
        make_slot("d", 2.5, 3.0, action="dub", clean_text="fudge", clean_action="bleep", dub_text=" truly "),
        make_slot("i", 4.0, 4.6, action="insert", clean_action="keep", dub_text="Extra", manual=True),
    ]
    project = make_project(slots=slots)

    edited = render._build_edits(project, "edited")
    assert [(e["slot"].id, e["action"], e["kind"], e["text"], e["start"], e["end"], e["gain"]) for e in edited] == [
        ("m", "mute", "mute", "", 1.0, 1.5, 0.0),
        ("b", "bleep", "bleep", "", 1.5, 2.0, 0.0),
        ("s", "substitute", "tts", "fudge", 2.0, 2.5, 0.0),
        ("d", "dub", "tts", "truly", 2.5, 3.0, 0.0),
        ("i", "insert", "tts", "Extra", 4.0, 4.6, render.DUCK_GAIN),
    ]

    clean = render._build_edits(project, "clean")
    # Manual slot is untouched in clean; the dubbed slot falls back to its clean_action (bleep).
    assert [(e["slot"].id, e["action"], e["kind"], e["text"]) for e in clean] == [
        ("k", "mute", "mute", ""),
        ("m", "mute", "mute", ""),
        ("b", "bleep", "bleep", ""),
        ("s", "substitute", "tts", "fudge"),
        ("d", "bleep", "bleep", ""),
    ]
    assert render._build_edits(project, "adult") == []


def test_nvenc_container_and_decoder_fallback(monkeypatch, demo_video):
    project = _project_with_codec("vp8")
    assert render.resolve_container(project, "auto", "h264_nvenc") == "mp4"
    assert render.resolve_container(project, "mov", "h264_nvenc") == "mov"
    with pytest.raises(render.RenderError, match="MP4 or MOV"):
        render.resolve_container(project, "webm", "h264_nvenc")
    with pytest.raises(render.RenderError, match="adult"):
        render.resolve_container(project, "mp4", "h264_nvenc", "adult")

    calls = []

    def probe(args, **kwargs):
        calls.append(args)
        if "-hwaccel" in args:
            raise render.ffmpeg.FFmpegError("unsupported decoder")

    info = render.ffmpeg.stream_info(demo_video)
    monkeypatch.setattr(render.ffmpeg, "ffmpeg", probe)
    decode, encode = render._nvenc_options(demo_video, info)
    assert not decode and "h264_nvenc" in encode and "yuv420p" in encode
    assert len(calls) == 2 and "cuda" in calls[0]
    assert all("h264_nvenc" in args and "-frames:v" in args for args in calls)
    render._video_stream(info)["color_transfer"] = "smpte2084"
    with pytest.raises(render.RenderError, match="HDR"):
        render._nvenc_options(demo_video, info)
    assert len(calls) == 2


def test_clean_envelope_skips_inactive_groups_and_preserves_fades():
    import numpy as np

    slots = [make_slot(str(i), i * 0.1, i * 0.1 + 0.09, clean_action="mute") for i in range(24)]
    project = make_project(slots=slots)
    edits = render._build_edits(project, "clean")
    # Compare every millisecond against independent, overlapping word fades.
    expr = render._clean_envelope(project, edits)
    proc = render.ffmpeg.ffmpeg([
        "-f", "lavfi", "-i", "aevalsrc=1:s=48000:d=2.5",
        "-af", f"asetnsamples=n=48:p=0,volume=volume='{expr}':eval=frame",
        "-f", "f32le", "-",
    ])
    actual = np.frombuffer(proc.stdout, dtype="<f4")[::48]
    times = np.arange(2500) / 1000
    expected = np.ones_like(times)
    for edit in edits:
        distance = np.maximum(edit["start"] - times, times - edit["end"])
        gain = 0.4 + distance * np.where(distance > 0, 0.6 / 0.025, 0.4 / 0.0225)
        expected = np.minimum(expected, gain.clip(0, 1))
    np.testing.assert_allclose(actual, expected, atol=1e-6)


def test_build_edits_validation_errors():
    substitute_empty = make_project(
        slots=[make_slot("s", 1.0, 2.0, action="substitute", clean_text="   ")]
    )
    with pytest.raises(render.RenderError, match="clean_text \\(substitute\\) is empty"):
        render._build_edits(substitute_empty, "edited")

    dub_empty = make_project(slots=[make_slot("d", 1.0, 2.0, action="dub", dub_text="")])
    with pytest.raises(render.RenderError, match="dub_text is empty"):
        render._build_edits(dub_empty, "edited")

    invalid = make_project(slots=[make_slot("x", 1.0, 1.0, action="bleep")])
    with pytest.raises(render.RenderError, match="invalid timing"):
        render._build_edits(invalid, "edited")

    negative = make_project(slots=[make_slot("x", -0.5, 1.0, action="bleep")])
    with pytest.raises(render.RenderError, match="invalid timing"):
        render._build_edits(negative, "edited")

    overlapping = make_project(
        slots=[
            make_slot("a", 1.0, 2.0, action="bleep", clean_action="bleep"),
            make_slot("b", 1.5, 2.5, action="bleep", clean_action="bleep"),
        ]
    )
    with pytest.raises(render.RenderError, match="overlaps another edited span"):
        render._build_edits(overlapping, "edited")
    # In the clean variant the first slot is muted (still active) and the second bleeped -> still overlaps.
    with pytest.raises(render.RenderError, match="overlaps another edited span"):
        render._build_edits(overlapping, "clean")

    # A kept slot between edited spans does not count as overlap.
    no_overlap = make_project(
        slots=[
            make_slot("a", 1.0, 2.0, action="bleep", clean_action="bleep"),
            make_slot("k", 1.5, 2.5, action="keep", clean_action="keep"),
        ]
    )
    assert [e["slot"].id for e in render._build_edits(no_overlap, "edited")] == ["a"]


def test_envelope_expr_builds_nested_ramped_regions():
    assert render._envelope_expr([]) == "1"
    single = render._envelope_expr([(1.0, 2.0, 0.22)])
    assert single.startswith("if(between(t,1.0000,2.0000),")
    assert "0.2200" in single
    assert single.endswith(",1)")
    assert "if(lt(t,1.0150),1+(-0.7800)*(t-1.0000)/0.0150," in single
    assert "if(gt(t,1.9850),0.2200+(1-0.2200)*(t-1.9850)/0.0150,0.2200)" in single

    two = render._envelope_expr([(5.0, 6.0, 0.5), (1.0, 2.0, 0.2)])
    assert two.count("if(between(") == 2
    # Outer region is the earliest one.
    assert two.startswith("if(between(t,1.0000,2.0000),")
    assert "if(between(t,5.0000,6.0000)," in two

    tiny = render._envelope_expr([(1.0, 1.001, 0.3)])
    assert tiny == "if(between(t,1.0000,1.0010),0.3000,1)"


def test_video_signature_extracts_video_stream():
    info = {
        "streams": [
            {"codec_type": "audio", "codec_name": "aac"},
            {
                "codec_type": "video",
                "codec_name": "h264",
                "width": 640,
                "height": 360,
                "avg_frame_rate": "25/1",
                "pix_fmt": "yuv420p",
            },
        ]
    }
    assert render._video_signature(info) == {
        "codec": "h264", "width": 640, "height": 360, "fps": "25/1", "pix_fmt": "yuv420p",
    }
    assert render._video_signature({}) == {
        "codec": None, "width": None, "height": None, "fps": None, "pix_fmt": None,
    }


def test_write_qc_md_formats_checks_spans_and_warnings():
    qc = QCReport(
        overall="warn",
        variant="clean",
        quality="draft",
        generated_at="2026-01-01T00:00:00+00:00",
        metrics={"integrated_lufs": -15.2, "tts_spans": 2},
        checks=[
            QCCheck(id="approval", label="Human approval", status="pass", detail="Approved | unchanged"),
            QCCheck(id="tts_fits", label="Speech fits slots", status="warn", detail="One span overflowed"),
        ],
        spans=[
            {
                "slot_id": "s1", "start": 1.0, "text": "a | b", "natural_duration": 0.9,
                "slot_duration": 0.8, "tempo": 1.05, "status": "fitted", "first_candidate_fit": True,
            }
        ],
        warnings=["One span overflowed"],
    )
    record = RenderRecord(id="r_abc", variant="clean", quality="draft", container="mp4", created_at="2026-01-01T00:00:00+00:00")
    project = make_project(title="My clip")
    md = render._write_qc_md(qc, project, record)
    assert "# QC report — My clip" in md
    assert "- Render: `r_abc`" in md
    assert "- Overall: **WARN**" in md
    assert "| Human approval | PASS | Approved \\| unchanged |" in md
    assert "| Speech fits slots | WARN | One span overflowed |" in md
    assert "- **integrated_lufs**: -15.2" in md
    assert "| s1 | 1.0 | a / b | 0.9 | 0.8 | 1.05 | fitted | True |" in md
    assert "## Warnings\n\n- One span overflowed" in md


def test_render_project_not_found_errors():
    with pytest.raises(render.RenderError, match="Project not found"):
        render.render_project("p_missing", "r_missing", "edited", "draft", None)

    project = make_project(project_id="p_norec")
    db.save_project(project)
    with pytest.raises(render.RenderError, match="Render record not found"):
        render.render_project("p_norec", "r_missing", "edited", "draft", None)


def test_render_project_failure_marks_record_failed_and_resets_project_status():
    project = make_project(
        project_id="p_fail",
        slots=[make_slot("s1", 1.0, 2.0, action="substitute", clean_text="")],
    )
    record = RenderRecord(id="r_bad", variant="edited", quality="draft", container="mp4", created_at="2026-01-01T00:00:00+00:00")
    project.renders.append(record)
    project.status = "rendering"
    db.save_project(project)

    with pytest.raises(render.RenderError, match="clean_text"):
        render.render_project("p_fail", "r_bad", "edited", "draft", None)

    saved = db.get_project("p_fail")
    assert saved is not None
    assert saved.status == "review"
    failed = next(r for r in saved.renders if r.id == "r_bad")
    assert failed.status == "failed"
    assert failed.error and "clean_text" in failed.error
    assert failed.finished_at is not None
    assert failed.message == "Render failed"
