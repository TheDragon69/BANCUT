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
    project = make_project(slots=[make_slot("a", 1, 2), make_slot("b", 3, 4, action="mute", manual=True)])
    assert [e["slot"].id for e in render._build_edits(project, "clean")] == ["a"]
    assert [e["slot"].id for e in render._build_edits(project, "edited")] == ["b"]
    assert not render._build_edits(project, "adult")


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
    invalid = make_project(slots=[make_slot("x", 1.0, 1.0, action="mute")])
    with pytest.raises(render.RenderError, match="invalid timing"):
        render._build_edits(invalid, "edited")

    negative = make_project(slots=[make_slot("x", -0.5, 1.0, action="mute")])
    with pytest.raises(render.RenderError, match="invalid timing"):
        render._build_edits(negative, "edited")

    overlapping = make_project(
        slots=[
            make_slot("a", 1.0, 2.0, action="mute", clean_action="mute"),
            make_slot("b", 1.5, 2.5, action="mute", clean_action="mute"),
        ]
    )
    with pytest.raises(render.RenderError, match="overlaps another edited span"):
        render._build_edits(overlapping, "edited")
    # In the clean variant the first slot is muted (still active) and the second muted -> still overlaps.
    with pytest.raises(render.RenderError, match="overlaps another edited span"):
        render._build_edits(overlapping, "clean")

    # A kept slot between edited spans does not count as overlap.
    no_overlap = make_project(
        slots=[
            make_slot("a", 1.0, 2.0, action="mute", clean_action="mute"),
            make_slot("k", 1.5, 2.5, action="keep", clean_action="keep"),
        ]
    )
    assert [e["slot"].id for e in render._build_edits(no_overlap, "edited")] == ["a"]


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
        metrics={"integrated_lufs": -15.2, "edited_spans": 2},
        checks=[
            QCCheck(id="approval", label="Human approval", status="pass", detail="Approved | unchanged"),
            QCCheck(id="clicks", label="Audio clicks", status="warn", detail="Large jump"),
        ],
        spans=[{"slot_id": "s1", "start": 1.0, "end": 1.8}],
        warnings=["Large jump"],
    )
    record = RenderRecord(id="r_abc", variant="clean", quality="draft", container="mp4", created_at="2026-01-01T00:00:00+00:00")
    project = make_project(title="My clip")
    md = render._write_qc_md(qc, project, record)
    assert "# QC report — My clip" in md
    assert "- Render: `r_abc`" in md
    assert "- Overall: **WARN**" in md
    assert "| Human approval | PASS | Approved \\| unchanged |" in md
    assert "| Audio clicks | WARN | Large jump |" in md
    assert "- **integrated_lufs**: -15.2" in md
    assert "| s1 | 1.0 | 1.8 |" in md
    assert "## Warnings\n\n- Large jump" in md


def test_render_project_not_found_errors():
    with pytest.raises(render.RenderError, match="Project not found"):
        render.render_project("p_missing", "r_missing", "edited", "draft", None)

    project = make_project(project_id="p_norec")
    db.save_project(project)
    with pytest.raises(render.RenderError, match="Render record not found"):
        render.render_project("p_norec", "r_missing", "edited", "draft", None)


def test_long_export_normalizes_the_muted_audio_and_preserves_sync(tmp_path):
    import numpy as np

    # An unusually loud first ten seconds will skew loudness if the meter
    # measures the source instead of the muted mix.
    src = tmp_path / "levels.mp4"
    render.ffmpeg.ffmpeg([
        "-f", "lavfi", "-i", "color=s=160x90:r=2:d=65",
        "-f", "lavfi", "-i", "aevalsrc='if(lt(t,10),0.7,0.07)*sin(2*PI*440*t)':s=48000:d=65",
        "-c:v", "libx264", "-c:a", "aac", str(src),
    ])
    project = make_project(duration=65, source_path=str(src), slots=[make_slot("one", 0, 10.1)])
    rec = RenderRecord(id="r", variant="clean", quality="final", container="mp4",
                       created_at=db.now_iso(), keep_stems=False)
    progress, stages = [], {}

    def report(position, stage):
        progress.append(position)
        stages.setdefault(stage, position)

    details = render._render_edited(project, "clean", "final", "mp4", tmp_path,
                                    report, rec)
    assert details["normalization"] == "measured"
    assert progress == sorted(progress)
    assert list(stages.values()) == [.08, .20]  # separate metering and encoding estimates
    loud = render.ffmpeg.measure_loudness(details["video_out"])
    assert loud["integrated_lufs"] == pytest.approx(-15, abs=.5)
    assert loud["true_peak_dbtp"] <= -1 and not loud["clock_gap"]
    audio, rate = render.ffmpeg.read_wav_mono(details["mix_out"])
    assert len(audio) / rate == pytest.approx(65, abs=.03)
    assert np.max(np.abs(audio[rate:9 * rate])) < .001
    assert np.argmax(abs(audio[rate:]) > .1) / rate + 1 == pytest.approx(10.1, abs=.04)


@pytest.mark.parametrize("levels", [{}, {"integrated_lufs": -70, "lra": 0},
                                     {"integrated_lufs": -20, "lra": 14}])
def test_inconclusive_or_wide_levels_require_dynamic_normalization(levels):
    assert render._measured_filter(make_project(), levels) is None


def test_measured_mix_leaves_room_for_aac_transients():
    import numpy as np

    # A loud burst in a quieter mix can overshoot by more than 3 dB after AAC.
    chain = render._measured_filter(make_project(), {"integrated_lufs": -21.4, "lra": 10.4})
    proc = render.ffmpeg.ffmpeg([
        "-f", "lavfi", "-i", "aevalsrc='if(between(t,0.2,0.6),sin(2*PI*1000*t),0)':s=48000:d=1",
        "-af", chain, "-f", "f32le", "-",
    ])
    peak = np.max(np.abs(np.frombuffer(proc.stdout, dtype="<f4")))
    assert 20 * np.log10(peak) == pytest.approx(-5, abs=.05)


def test_render_project_failure_marks_record_failed_and_resets_project_status():
    project = make_project(
        project_id="p_fail",
        slots=[make_slot("s1", 1.0, 1.0, action="mute")],
    )
    record = RenderRecord(id="r_bad", variant="edited", quality="draft", container="mp4", created_at="2026-01-01T00:00:00+00:00")
    project.renders.append(record)
    project.status = "rendering"
    db.save_project(project)

    with pytest.raises(render.RenderError, match="invalid timing"):
        render.render_project("p_fail", "r_bad", "edited", "draft", None)

    saved = db.get_project("p_fail")
    assert saved is not None
    assert saved.status == "review"
    failed = next(r for r in saved.renders if r.id == "r_bad")
    assert failed.status == "failed"
    assert failed.error and "invalid timing" in failed.error
    assert failed.finished_at is not None
    assert failed.message == "Render failed"
