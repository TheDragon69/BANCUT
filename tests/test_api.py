"""HTTP API tests: uploads, analysis, slot editing, approvals, preflight gating, renders."""

from __future__ import annotations

import re
from pathlib import Path

from app import asr, config, ffmpeg
from helpers import DEMO_SRT, slot_by_text, upload_project, wait_job


def _project(client, project_id: str) -> dict:
    res = client.get(f"/api/projects/{project_id}")
    assert res.status_code == 200, res.text
    return res.json()


def _approve(client, project_id: str, **extra) -> dict:
    res = client.post(f"/api/projects/{project_id}/approve", json={"approved": True, "approved_by": "QA", **extra})
    assert res.status_code == 200, res.text
    return res.json()


def _render(client, project_id: str, variant: str = "edited", quality: str = "final", container: str = "auto"):
    res = client.post(
        f"/api/projects/{project_id}/render",
        json={"variant": variant, "quality": quality, "container": container},
    )
    assert res.status_code == 202, res.text
    body = res.json()
    job = wait_job(client, body["job"]["id"], timeout=240)
    assert job["status"] == "done", job
    record = client.get(f"/api/projects/{project_id}/renders/{body['render']['id']}")
    assert record.status_code == 200, record.text
    return record.json()


def _checks(record: dict) -> dict:
    return {c["id"]: c for c in record["qc"]["checks"]}


def test_health_reports_mute_only_pipeline(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok" and "gradual mute" in body["pipeline"]
    assert "providers" not in body and "voices" not in body
    assert "asr" in body and "asr_entries" in body["cache"]


def test_static_review_ui_is_served(client):
    res = client.get("/")
    assert res.status_code == 200
    if (config.WEB_DIST / "index.html").exists():
        assert "text/html" in res.headers["content-type"]
        assert '<div id="root">' in res.text
        assert "BANCUT" in res.text
        asset = re.search(r'src="(/assets/[^"]+\.js)"', res.text)
        assert asset, res.text
        js = client.get(asset.group(1))
        assert js.status_code == 200
        assert "javascript" in js.headers["content-type"]
        css = re.search(r'href="(/assets/[^"]+\.css)"', res.text)
        assert css
        assert client.get(css.group(1)).status_code == 200
    else:
        assert "has not been built" in res.json()["message"]


def test_unknown_project_and_job_return_404(client):
    assert client.get("/api/projects/p_missing").status_code == 404
    assert client.patch("/api/projects/p_missing", json={"title": "x"}).status_code == 404
    assert client.delete("/api/projects/p_missing").status_code == 404
    assert client.get("/api/projects/p_missing/preflight").status_code == 404
    assert client.post("/api/projects/p_missing/approve", json={"approved": True}).status_code == 404
    assert client.post("/api/projects/p_missing/render", json={}).status_code == 404
    assert client.get("/api/jobs/j_missing").status_code == 404
    assert client.get("/api/projects/p_missing/jobs").status_code == 404
    assert client.get("/api/projects/p_missing/transcript").status_code == 404
    assert client.get("/api/projects/p_missing/waveform").status_code == 404
    assert client.get("/api/projects/p_missing/source").status_code == 404
    assert client.get("/api/projects/p_missing/captions").status_code == 404
    assert client.get("/api/projects/p_missing/renders/r_missing").status_code == 404
    assert client.get("/api/projects/p_missing/renders/r_missing/download/video").status_code == 404


# ---------------------------------------------------------------- uploads


def test_upload_validation_errors(client, demo_video, tmp_path):
    video = demo_video.read_bytes()

    def post(**kwargs):
        data = {"title": "T", "mode": "clean", "language_hint": "en"}
        data.update(kwargs.pop("data", {}))
        return client.post("/api/projects", files=kwargs.pop("files"), data=data, **kwargs)

    # Extension and parameter validation.
    res = post(files={"file": ("clip.txt", b"hello", "text/plain")})
    assert res.status_code == 422
    assert "Unsupported video format" in res.json()["detail"]

    res = post(files={"file": ("clip.mp4", video, "video/mp4")}, data={"mode": "bogus"})
    assert res.status_code == 422
    assert res.json()["detail"] == "mode must be annotate or clean."

    res = post(files={"file": ("clip.mp4", video, "video/mp4")}, data={"language_hint": "de"})
    assert res.status_code == 422
    assert res.json()["detail"] == "language_hint must be auto, ru or en."

    res = post(files={"file": ("empty.mp4", b"", "video/mp4")})
    assert res.status_code == 422
    assert res.json()["detail"] == "Uploaded file is empty."

    res = post(files={"file": ("broken.mp4", b"not a real video", "video/mp4")})
    assert res.status_code == 422
    assert "FFprobe could not read the uploaded file" in res.json()["detail"]

    # Transcript validation during creation.
    res = post(files={
        "file": ("clip.mp4", video, "video/mp4"),
        "transcript": ("captions.exe", DEMO_SRT.encode("utf-8"), "text/plain"),
    })
    assert res.status_code == 422
    assert "Transcript must be .srt, .vtt or .json." in res.json()["detail"]

    res = post(files={
        "file": ("clip.mp4", video, "video/mp4"),
        "transcript": ("captions.txt", b"plain text without any timings", "text/plain"),
    })
    assert res.status_code == 422
    assert "Unsupported transcript format" in res.json()["detail"]

    res = post(files={
        "file": ("clip.mp4", video, "video/mp4"),
        "transcript": ("captions.srt", b"1\n00:00:00,000 --> 00:00:01,000\n", "text/plain"),
    })
    assert res.status_code == 422
    assert "No cues found in SRT file." in res.json()["detail"]

    res = post(files={
        "file": ("clip.mp4", video, "video/mp4"),
        "transcript": ("captions.json", b"{broken", "application/json"),
    })
    assert res.status_code == 422
    assert "Invalid JSON transcript" in res.json()["detail"]

    # No partial project survives a rejected upload.
    assert client.get("/api/projects").json() == []

    # Video-only and audio-only media are rejected with specific messages.
    silent = tmp_path / "video_only.mp4"
    ffmpeg.ffmpeg([
        "-f", "lavfi", "-i", "testsrc=size=64x64:rate=10", "-t", "1",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(silent),
    ])
    res = post(files={"file": ("video_only.mp4", silent.read_bytes(), "video/mp4")})
    assert res.status_code == 422
    assert "no audio stream" in res.json()["detail"]

    audio_only = tmp_path / "audio_only.mp4"
    ffmpeg.ffmpeg(["-f", "lavfi", "-i", "sine=frequency=440:duration=1", "-c:a", "aac", str(audio_only)])
    res = post(files={"file": ("audio_only.mp4", audio_only.read_bytes(), "video/mp4")})
    assert res.status_code == 422
    assert "no video stream" in res.json()["detail"]

    # No project directories left behind by failed uploads.
    assert list(config.PROJECTS_DIR.glob("*")) == []


def test_video_only_upload_transcribes_and_detects(client, demo_video, monkeypatch):
    from app.transcripts import parse_transcript

    def transcribe(path, hint, progress_cb, **kwargs):
        assert Path(path).exists() and hint == "auto"
        progress_cb("cuda", 1, 2)
        return {**parse_transcript("speech.srt", DEMO_SRT.encode()), "source": "asr",
                "engine": "faster-whisper", "devices": ["cuda"]}

    monkeypatch.setattr(asr, "asr_available", lambda: True)
    monkeypatch.setattr(asr, "transcribe", transcribe)
    res = client.post("/api/projects", files={"file": ("clip.mp4", demo_video.read_bytes(), "video/mp4")})
    assert res.status_code == 201
    pid = res.json()["project"]["id"]
    assert wait_job(client, res.json()["job"]["id"])["status"] == "done"
    project = _project(client, pid)
    assert project["analysis"]["transcript_source"] == "asr"
    assert project["analysis"]["asr_devices"] == ["cuda"]
    assert project["transcript_filename"] is None
    assert len(project["slots"]) == 3
    assert project["preflight"]["variants"]["clean"]["ready"]
    assert client.get(f"/api/projects/{pid}/transcript").json()["words"]


def test_missing_asr_fails_visibly_and_can_recover(client, demo_video, monkeypatch):
    monkeypatch.setattr(asr, "asr_available", lambda: False)
    res = client.post(
        "/api/projects",
        files={"file": ("My Holiday Clip.mp4", demo_video.read_bytes(), "video/mp4")},
        data={"mode": "annotate", "language_hint": "auto"},
    )
    assert res.status_code == 201, res.text
    body = res.json()
    pid = body["project"]["id"]
    assert body["project"]["title"] == "My Holiday Clip"  # falls back to the file stem
    job = wait_job(client, body["job"]["id"])
    assert job["status"] == "failed" and "Restart BANCUT" in job["error"]

    project = _project(client, pid)
    assert project["status"] == "failed"
    assert not project["preflight"]["variants"]["clean"]["ready"]
    assert client.post(f"/api/projects/{pid}/render", json={}).status_code == 422
    assert project["source_filename"] == "My Holiday Clip.mp4"
    assert project["source_path"] == "source.mp4"
    assert project["media"]["has_video"] is True and project["media"]["has_audio"] is True
    assert project["media"]["video_codec"] == "h264"
    assert 7.5 <= project["media"]["duration"] <= 8.5
    assert project["slots"] == [] and project["detections"] == []
    assert project["transcript_filename"] is None
    captions_item = next(i for i in project["preflight"]["items"] if i["id"] == "captions")
    assert captions_item["status"] == "warn"
    assert client.get(f"/api/projects/{pid}/transcript").status_code == 404

    # Uploading a transcript re-runs analysis.
    res = client.post(
        f"/api/projects/{pid}/transcript",
        files={"file": ("subs.srt", DEMO_SRT.encode("utf-8"), "text/plain")},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["cues"] == 3 and body["words"] > 0
    assert wait_job(client, body["job"]["id"])["status"] == "done"

    project = _project(client, pid)
    assert project["warnings"] == []
    assert project["transcript_filename"] == "subs.srt"
    assert len(project["detections"]) == 4
    assert len(project["slots"]) == 3
    assert project["analysis"]["transcript_source"] == "srt"
    assert project["analysis"]["cue_count"] == 3
    assert project["analysis"]["detection_count"] == 4
    assert project["analysis"]["slot_count"] == 3
    assert project["analysis"]["language_counts"] == {"en": 3, "ru": 1}
    assert project["analysis"]["audio_cached"] is True
    assert project["analysis"]["transcript_cached"] is True
    assert project["analysis"]["detect_cached"] is False  # first detection for this transcript

    transcript = client.get(f"/api/projects/{pid}/transcript").json()
    assert len(transcript["cues"]) == 3
    assert transcript["cues"][0]["text"] == "This is fucking unbelievable!"
    assert len(transcript["words"]) == body["words"]

    # Bad transcript uploads are rejected without changing the project.
    res = client.post(f"/api/projects/{pid}/transcript", files={"file": ("x.exe", b"x", "text/plain")})
    assert res.status_code == 422 and "Transcript must be" in res.json()["detail"]
    res = client.post(f"/api/projects/{pid}/transcript", files={"file": ("x.srt", b"garbage", "text/plain")})
    assert res.status_code == 422 and "No cues found in SRT file." in res.json()["detail"]
    assert _project(client, pid)["transcript_filename"] == "subs.srt"

    # Explicit re-analysis works and keeps the transcript.
    res = client.post(f"/api/projects/{pid}/analyze")
    assert res.status_code == 200
    assert wait_job(client, res.json()["job"]["id"])["status"] == "done"
    reanalyzed = _project(client, pid)
    assert len(reanalyzed["slots"]) == 3
    assert reanalyzed["analysis"]["transcript_cached"] is True
    assert reanalyzed["analysis"]["detect_cached"] is True


def test_uploaded_project_payload_and_analysis_artifacts(client, demo_video):
    pid, body = upload_project(client, demo_video)
    assert body["project"]["status"] == "analyzing"
    project = _project(client, pid)

    assert project["status"] == "review"
    assert project["mode"] == "clean" and project["language_hint"] == "en"
    assert project["warnings"] == []
    assert len(project["plan_hash"]) == 32
    assert project["approval_valid"] is False
    assert project["approved"] is False
    assert project["source_url"] == f"/api/projects/{pid}/source"
    assert project["transcript_filename"] == "captions.srt"

    slots = sorted(project["slots"], key=lambda s: s["start"])
    assert [s["text"] for s in slots] == ["fucking", "bitch, asshole!", "хуйня"]
    assert [s["language"] for s in slots] == ["en", "en", "ru"]
    assert all(s["action"] == "keep" and s["clean_action"] == "mute" for s in slots)
    assert all(s["manual"] is False and s["source"] == "srt" for s in slots)
    assert slots[0]["context"] == "This is fucking unbelievable!"
    assert slots[1]["context"] == "You are a bitch, asshole!"
    assert slots[1]["severity"] == 3 and slots[1]["confidence"] == 0.92
    assert [s["confidence"] for s in slots] == [0.97, 0.92, 0.97]
    assert abs(slots[0]["start"] - 0.908) < 0.002 and abs(slots[0]["end"] - 1.384) < 0.002
    assert slots[1]["start"] == 3.189 and slots[1]["end"] == 4.2
    assert slots[2]["start"] == 5.191 and slots[2]["end"] == 5.583

    detections = sorted(project["detections"], key=lambda d: d["start"])
    assert [(d["text"], d["lemma"], d["language"]) for d in detections] == [
        ("fucking", "fuck", "en"),
        ("bitch", "bitch", "en"),
        ("asshole", "asshole", "en"),
        ("хуйня", "хуйня", "ru"),
    ]
    assert all("lexicon" in d["reason"] for d in detections)

    # Preflight is embedded in the payload and also available over its own endpoint.
    item_ids = [i["id"] for i in project["preflight"]["items"]]
    assert item_ids == ["metadata", "clean_plan", "timing", "captions"]
    assert project["preflight"]["variants"]["edited"]["ready"] is True
    direct = client.get(f"/api/projects/{pid}/preflight")
    assert direct.status_code == 200
    assert direct.json() == project["preflight"]

    # List endpoint summaries.
    listing = client.get("/api/projects").json()
    assert len(listing) == 1
    summary = listing[0]
    assert summary["id"] == pid and summary["title"] == "Demo clip"
    assert summary["detections"] == 4 and summary["slots"] == 3
    assert summary["approved"] is False and summary["approval_valid"] is False
    assert summary["renders"] == 0 and summary["has_video"] is True
    assert summary["duration"] == project["media"]["duration"]

    # Jobs list contains the finished analysis job.
    jobs_list = client.get(f"/api/projects/{pid}/jobs").json()
    assert jobs_list and jobs_list[0]["type"] == "analyze" and jobs_list[0]["status"] == "done"

    # Waveform is a cached list of floats.
    wave = client.get(f"/api/projects/{pid}/waveform")
    assert wave.status_code == 200
    data = wave.json()
    assert isinstance(data, list) and len(data) > 10
    assert all(isinstance(v, (int, float)) for v in data[:10])
    assert (config.PROJECTS_DIR / pid / "waveform.json").exists()

    # Source video is streamed back.
    source = client.get(f"/api/projects/{pid}/source")
    assert source.status_code == 200
    assert source.headers["content-type"] == "video/mp4"
    assert source.content == demo_video.read_bytes()

    # Captions preview reflects the current plan.
    preview = client.get(f"/api/projects/{pid}/captions", params={"variant": "clean"})
    assert preview.status_code == 200
    body = preview.json()
    assert body["variant"] == "clean" and body["cue_count"] == 3
    assert "This is unbelievable!" in body["srt"]
    assert "You are a" in body["srt"]
    assert "Что за тут происходит?" in body["srt"]
    for term in ("fucking", "bitch", "asshole", "хуйня", "fudge"):
        assert term not in body["srt"].lower()
    assert body["vtt"].startswith("WEBVTT")
    assert client.get(f"/api/projects/{pid}/captions", params={"variant": "bogus"}).status_code == 422
    adult_preview = client.get(f"/api/projects/{pid}/captions", params={"variant": "adult"}).json()
    assert "This is fucking unbelievable!" in adult_preview["srt"]

    # Delete removes DB row and project directory.
    project_dir = config.PROJECTS_DIR / pid
    assert project_dir.exists()
    res = client.delete(f"/api/projects/{pid}")
    assert res.status_code == 204
    assert not project_dir.exists()
    assert client.get(f"/api/projects/{pid}").status_code == 404
    assert client.get("/api/projects").json() == []


# ---------------------------------------------------------------- project & slot editing


def test_patch_metadata_and_approval(client, demo_video):
    pid, _ = upload_project(client, demo_video)
    base = f"/api/projects/{pid}"
    project = client.patch(base, json={"title": " Demo ", "tags": [" tag ", " "]}).json()
    assert project["title"] == "Demo" and project["tags"] == ["tag"]
    assert client.patch(base, json={"target_lufs": -42}).status_code == 422
    approved = _approve(client, pid)
    assert approved["approval_valid"]
    assert client.patch(base, json={"target_lufs": -16}).json()["approval_valid"] is False
    assert not client.post(base + "/approve", json={"approved": False}).json()["approved"]


def test_detected_slot_patch_rules(client, demo_video):
    pid, _ = upload_project(client, demo_video)
    slot = _project(client, pid)["slots"][0]
    path = f"/api/projects/{pid}/slots/{slot['id']}"
    for field in ("start", "end"):
        assert client.patch(path, json={field: 2}).status_code == 422
    assert client.delete(path).status_code == 422
    updated = client.patch(path, json={"action": "mute", "notes": "x"*600}).json()["slots"][0]
    assert updated["action"] == "mute" and len(updated["notes"]) == 500


def test_manual_mute_create_patch_delete(client, demo_video):
    pid, _ = upload_project(client, demo_video)
    url = f"/api/projects/{pid}/slots"
    for start, end in [(6, 6.01), (7, 9), (5, 5.5)]:
        assert client.post(url, json={"start": start, "end": end}).status_code == 422
    res = client.post(url, json={"start": 6, "end": 7, "notes": "roll"})
    assert res.status_code == 201
    slot = res.json()["slots"][-1]
    assert slot["manual"] and slot["action"] == "mute"
    path = url + "/" + slot["id"]
    assert client.patch(path, json={"start": 5}).status_code == 422
    assert client.patch(path, json={"end": 7.5}).json()["slots"][-1]["end"] == 7.5
    assert len(client.delete(path).json()["slots"]) == 3
    assert client.delete(path).status_code == 404


def test_studio_export_cleans_detected_audio_and_captions_and_copies_video(client, demo_video):
    import wave

    import numpy as np

    pid, _ = upload_project(client, demo_video, mode="clean")
    project = _project(client, pid)
    assert project["default_clean_action"] == "mute"
    assert len(project["detections"]) == 4
    assert project["preflight"]["variants"]["clean"]["ready"]

    response = client.post(f"/api/projects/{pid}/render", json={})
    assert response.status_code == 202, response.text
    result = response.json()
    assert wait_job(client, result["job"]["id"])["status"] == "done"
    record = _project(client, pid)["renders"][0]
    assert (record["variant"], record["quality"]) == ("clean", "final")
    root = config.PROJECTS_DIR / pid
    video = root / record["outputs"]["video"]

    def video_stream(path):
        return ffmpeg.ffmpeg(["-i", str(path), "-map", "0:v:0", "-c:v", "copy", "-f", "h264", "-"]).stdout

    assert video_stream(video) == video_stream(demo_video)
    with wave.open(str(root / record["outputs"]["stem_original"]), "rb") as stem:
        rate = stem.getframerate()
        samples = np.frombuffer(stem.readframes(stem.getnframes()), dtype="<i2").reshape(-1, stem.getnchannels())
        reference = np.max(np.abs(samples[:rate // 2]))
        assert reference > 0
        for detection in project["detections"]:
            start = round(detection["start"] * rate)
            end = round(detection["end"] * rate)
            word = samples[start:end]
            # The two adjacent words in the second cue must each have two
            # quiet, audible edges and a fully silent centre.
            assert not word[len(word) // 3:2 * len(word) // 3].any()
            for edge in (word, word[::-1]):
                peaks = [np.max(np.abs(edge[i:i + 960])) / reference for i in (0, 1440, 2880)]
                assert 0.50 > peaks[0] > peaks[1] > peaks[2] > 0.04

    preview = client.get(f"/api/projects/{pid}/captions").json()
    for kind in ("srt", "vtt"):
        download = client.get(f"/api/projects/{pid}/renders/{record['id']}/download/{kind}")
        assert download.text.splitlines() == preview[kind].splitlines()
        assert "This is unbelievable!" in download.text
        assert all(d["text"] not in download.text for d in project["detections"])


def test_many_adjacent_words_render_with_a_large_filter_graph(client, demo_video):
    transcript = "1\n00:00:00,100 --> 00:00:07,900\n" + " ".join(["shit"] * 600) + "\n"
    pid, _ = upload_project(client, demo_video, transcript, mode="clean")
    assert len(_project(client, pid)["detections"]) == 600
    result = _render(client, pid, "clean")
    assert result["status"] == "done"
    assert result["outputs"]["video"]


def test_end_to_end_renders_edited_clean_adult(client, demo_video):
    pid, _ = upload_project(client, demo_video)
    base = f"/api/projects/{pid}"
    slot = slot_by_text(_project(client, pid), "fucking")
    client.patch(base + "/slots/" + slot["id"], json={"action": "mute"}).raise_for_status()
    for variant, count in (("edited", 1), ("clean", 3), ("adult", 0)):
        record = _render(client, pid, variant)
        assert record["qc"]["metrics"]["edited_spans"] == count
        assert _checks(record)["video_copied"]["status"] == "pass"
        assert not record["outputs"]["stem_inserts"]
        assert bool(record["outputs"]["mix"]) == (variant != "adult")
        download = base + "/renders/" + record["id"] + "/download/"
        for kind in ("video", "srt", "vtt", "qc_json", "qc_md"):
            assert client.get(download + kind).status_code == 200
        text = client.get(download + "srt").text
        assert ("fucking" in text) == (variant == "adult")
        assert ("bitch" in text) == (variant != "clean")
    assert len(_project(client, pid)["renders"]) == 3
    assert client.post(base + "/render", json={"variant": "invalid"}).status_code == 422


def test_streamed_video_limits_and_cleanup(client, monkeypatch):
    url = "/api/projects/video?filename=stream.mp4"
    monkeypatch.setattr(config, "MAX_UPLOAD_BYTES", 4)
    for response in (
        client.post(url, content=b"12345"),
        client.post(url, content=iter([b"1234", b"5"])),
        client.post("/api/projects", files={"file": ("clip.mp4", b"12345")}),
    ):
        assert response.status_code == 413
        assert "BANCUT_MAX_UPLOAD_MB" in response.json()["detail"]
    assert client.post(url, content=b"").status_code == 422
    assert list(config.PROJECTS_DIR.iterdir()) == []


def test_studio_video_stream(client, demo_video, monkeypatch):
    from app import cache
    from app.transcripts import parse_transcript

    def unexpected_read(*_):
        raise AssertionError("second source read")

    monkeypatch.setattr(cache, "file_hash", unexpected_read)
    monkeypatch.setattr(asr, "asr_available", lambda: True)
    monkeypatch.setattr(asr, "transcribe", lambda path, hint, progress_cb, **kwargs: parse_transcript("demo.srt", DEMO_SRT.encode()))
    video = demo_video.read_bytes()
    response = client.post(
        "/api/projects/video", params={"filename": "stream.mp4", "title": "A & B", "language_hint": "en"},
        content=iter([video[:100], video[100:]]),
    )
    assert response.status_code == 201
    project = response.json()["project"]
    assert project["title"] == "A & B" and project["language_hint"] == "en"
    assert project["default_clean_action"] == "mute"
    assert wait_job(client, response.json()["job"]["id"])["status"] == "done"
    assert (config.PROJECTS_DIR / project["id"] / "source.mp4").read_bytes() == video
    assert len(_project(client, project["id"])["slots"]) == 3
    assert _project(client, project["id"])["analysis"]["source_hash"] == cache.content_hash(video)


def test_identical_uploads_share_one_recognition(client, demo_video, monkeypatch):
    import threading
    from unittest.mock import Mock
    from app.transcripts import parse_transcript

    calls = []
    started = threading.Event()
    release = threading.Event()

    def recognize(path, hint, progress_cb, **kwargs):
        calls.append(path)
        started.set()
        assert release.wait(10)
        return {**parse_transcript("speech.srt", DEMO_SRT.encode()), "source": "asr", "model": asr.asr_model_name()}

    monkeypatch.setattr(asr, "asr_available", lambda: True)
    peaks = Mock(wraps=ffmpeg.analysis_waveform)
    monkeypatch.setattr(ffmpeg, "analysis_waveform", peaks)
    monkeypatch.setattr(asr, "transcribe", recognize)
    video = demo_video.read_bytes()
    try:
        first = client.post("/api/projects/video?filename=a.mp4", content=video).json()
        assert started.wait(10)
        second = client.post("/api/projects", files={"file": ("b.mp4", video, "video/mp4")}).json()
    finally:
        release.set()
    for body, cached in [(first, False), (second, True)]:
        assert wait_job(client, body["job"]["id"])["status"] == "done"
        pid = body["project"]["id"]
        assert _project(client, pid)["analysis"]["transcript_cached"] is cached
        assert client.get(f"/api/projects/{pid}/transcript").json()["words"]
    assert len(calls) == 1
    peaks.assert_called_once()


def test_nvenc_export_on_supported_systems(client, demo_video):
    import pytest

    try:
        ffmpeg.ffmpeg(["-i", str(demo_video), "-an", "-frames:v", "1", "-c:v", "h264_nvenc",
                       "-preset", "p4", "-f", "null", "-"], timeout=20)
    except ffmpeg.FFmpegError:
        pytest.skip("No usable NVIDIA H.264 encoder")
    pid, _ = upload_project(client, demo_video, mode="clean")
    url = f"/api/projects/{pid}/render"
    result = client.post(url, json={"video_encoder": "h264_nvenc"}).json()
    assert wait_job(client, result["job"]["id"])["status"] == "done"
    record = _project(client, pid)["renders"][0]
    checks = _checks(record)
    assert record["video_encoder"] == "h264_nvenc" and record["container"] == "mp4"
    assert "video_copied" not in checks
    assert checks["video_encoded"]["status"] == checks["duration"]["status"] == "pass"
    assert checks["captions"]["status"] == "pass"
    assert record["qc"]["metrics"]["video_codec"] == "h264"


def test_clear_cache_and_projects(client, demo_video, monkeypatch):
    from app import cache, jobs

    ids = [upload_project(client, demo_video)[0] for _ in range(2)]
    folders = [config.PROJECTS_DIR / pid for pid in ids]
    output = folders[0] / "export.mp4"
    output.write_bytes(b"keep")
    cached = config.AUDIO_CACHE_DIR / "take.wav"
    cached.write_bytes(b"cached")
    url = "/api/cache-and-projects"
    assert client.delete(url, headers={"Origin": "https://example.org"}).status_code == 403
    with monkeypatch.context() as patch:
        patch.setattr(jobs.manager, "active_for_project", lambda pid: pid == ids[1])
        assert client.delete(url).status_code == 409
        assert client.delete(f"/api/projects/{ids[1]}").status_code == 409
    assert cached.exists() and all((folder / "source.mp4").exists() for folder in folders)
    for _ in range(2):
        assert client.delete(url).status_code == 204
    assert not any(cache.stats().values())
    assert not any(path.is_file() for path in config.CACHE_DIR.rglob("*"))
    from app import db

    assert demo_video.exists() and not output.exists()
    assert client.get("/api/projects").json() == []
    assert db.list_jobs() == []
    assert not list(config.PROJECTS_DIR.iterdir())
    upload_project(client, demo_video)
    assert cache.stats()["audio_entries"] == 1


def test_delete_evicts_only_unused_cache(client, demo_video, monkeypatch):
    from app import cache, db
    from app.transcripts import parse_transcript

    def recognize(path, hint, progress_cb, **kwargs):
        return {**parse_transcript("speech.srt", DEMO_SRT.encode()), "source": "asr", "model": asr.asr_model_name()}

    monkeypatch.setattr(asr, "asr_available", lambda: True)
    monkeypatch.setattr(asr, "transcribe", recognize)
    ids = []
    for name in ("first", "second"):
        body = client.post(f"/api/projects/video?filename={name}.mp4", content=demo_video.read_bytes()).json()
        assert wait_job(client, body["job"]["id"])["status"] == "done"
        pid = body["project"]["id"]
        ids.append(pid)
    shared = next(config.AUDIO_CACHE_DIR.glob("*.peaks.bin"))
    assert client.delete(f"/api/projects/{ids[0]}").status_code == 204
    assert shared.exists()
    assert not (config.PROJECTS_DIR / ids[0]).exists()
    assert not db.list_jobs(ids[0])
    assert db.list_jobs(ids[1])
    assert all(cache.stats()[kind + "_entries"] == 1 for kind in ("audio", "asr", "detect"))
    assert list(config.AUDIO_CACHE_DIR.glob("*.peaks.json"))
    assert client.delete(f"/api/projects/{ids[1]}").status_code == 204
    assert not any(path.is_file() for path in config.CACHE_DIR.rglob("*"))
    assert not list(config.PROJECTS_DIR.iterdir())
    assert demo_video.exists()


def test_legacy_delete_and_reanalysis(client, demo_video):
    from app import cache

    pid, _ = upload_project(client, demo_video)
    folder = config.PROJECTS_DIR / pid
    (folder / "cache-files.txt").unlink()
    second, _ = upload_project(client, demo_video)
    files = {"file": ("alternate.srt", DEMO_SRT.replace("bitch", "friend").encode())}
    result = client.post(f"/api/projects/{pid}/transcript", files=files).json()
    assert wait_job(client, result["job"]["id"])["status"] == "done"
    assert cache.stats()["detect_entries"] == 2
    assert client.delete(f"/api/projects/{pid}").status_code == 204
    assert cache.stats()["detect_entries"] == 1
    assert cache.stats()["audio_entries"] == 1
    assert client.delete(f"/api/projects/{second}").status_code == 204
    assert not any(path.is_file() for path in config.CACHE_DIR.rglob("*"))


def test_delete_locked_project_can_retry(client, demo_video, monkeypatch):
    from app import main

    pid, _ = upload_project(client, demo_video)

    def locked(folder):
        raise PermissionError

    with monkeypatch.context() as patch:
        patch.setattr(main.shutil, "rmtree", locked)
        assert client.delete(f"/api/projects/{pid}").status_code == 409
    assert _project(client, pid)
    assert client.delete(f"/api/projects/{pid}").status_code == 204


def test_delete_rendered_project_removes_outputs(client, demo_video, monkeypatch, tmp_path):
    from app import cache, db

    pid, _ = upload_project(client, demo_video)
    record = _render(client, pid, variant="clean")
    folder = config.PROJECTS_DIR / pid
    for kind in ("video", "mix", "srt", "vtt", "qc_json", "qc_md"):
        assert (folder / record["outputs"][kind]).is_file()
    external = tmp_path / "saved.mp4"
    external.write_bytes((folder / record["outputs"]["video"]).read_bytes())
    assert client.delete(f"/api/projects/{pid}").status_code == 204
    assert not folder.exists()
    assert not db.get_project(pid) and not db.list_jobs(pid)
    assert not any(path.is_file() for path in config.CACHE_DIR.rglob("*"))
    assert external.stat().st_size and demo_video.is_file()


def test_bulk_cleanup_retries_after_file_error(client, demo_video, monkeypatch):
    from app import main

    pid, _ = upload_project(client, demo_video)
    original = main.shutil.rmtree

    def locked(folder):
        if folder == config.PROJECTS_DIR:
            raise PermissionError
        original(folder)

    with monkeypatch.context() as patch:
        patch.setattr(main.shutil, "rmtree", locked)
        assert client.delete("/api/cache-and-projects").status_code == 409
    assert _project(client, pid)
    assert client.delete("/api/cache-and-projects").status_code == 204
    assert client.get("/api/projects").json() == []
