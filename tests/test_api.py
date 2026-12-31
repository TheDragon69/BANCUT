"""HTTP API tests: uploads, analysis, slot editing, approvals, preflight gating, renders and voices."""

from __future__ import annotations

import re
from pathlib import Path

from app import asr, config, ffmpeg, tts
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


def _prepare_render_project(client, monkeypatch, video_path: Path) -> tuple[str, dict]:
    """Upload the demo clip, configure a placeholder-TTS plan without approval."""
    monkeypatch.setattr(asr, "asr_available", lambda: False)
    pid, _ = upload_project(client, video_path)
    res = client.patch(
        f"/api/projects/{pid}",
        json={
            "title": "Demo clip",
            "tts_provider": "placeholder",
        },
    )
    assert res.status_code == 200, res.text
    project = res.json()
    s0 = slot_by_text(project, "fucking")
    s1 = slot_by_text(project, "bitch")
    s2 = slot_by_text(project, "хуйня")
    assert client.patch(
        f"/api/projects/{pid}/slots/{s0['id']}",
        json={"action": "dub", "dub_text": "really", "clean_action": "substitute", "clean_text": "fudge"},
    ).status_code == 200
    assert client.patch(f"/api/projects/{pid}/slots/{s1['id']}", json={"clean_action": "bleep"}).status_code == 200
    assert client.patch(
        f"/api/projects/{pid}/slots/{s2['id']}",
        json={"clean_action": "substitute", "clean_text": "ерунда"},
    ).status_code == 200
    return pid, _project(client, pid)


# ---------------------------------------------------------------- system & UI


def test_health_reports_pipeline_providers_and_voices(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["version"]
    assert body["ffmpeg"]
    assert body["python"]
    assert set(body["providers"]) == {"sapi", "edge", "placeholder"}
    assert body["providers"]["placeholder"]["available"] is True
    assert isinstance(body["providers"]["sapi"]["installed_voices"], list)
    assert body["providers"]["placeholder"]["available"] is True
    assert set(body["asr"]) >= {"available", "model", "note"}
    assert body["pipeline"] == ["ingest", "VAD/chunking", "ASR + alignment", "profanity/context planner", "TTS + timing fit", "mix + mux + QC"]
    assert set(body["cache"]) >= {"tts_entries", "tts_hits", "tts_misses", "tts_synthesized"}
    ids = {v["id"] for v in body["voices"]}
    assert {"sapi:irina", "sapi:zira", "placeholder:tone"} <= ids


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


def test_phrasebank_endpoint_adds_syllable_counts(client):
    res = client.get("/api/phrasebank")
    assert res.status_code == 200
    body = res.json()
    assert body["review_status"]
    assert set(body["languages"]) >= {"en", "ru"}
    for lang in ("en", "ru"):
        assert body["languages"][lang]
        for phrase in body["languages"][lang]:
            assert phrase["syllables"] >= 1
            assert phrase["text"]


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
        data = {"title": "T", "mode": "dub", "language_hint": "en"}
        data.update(kwargs.pop("data", {}))
        return client.post("/api/projects", files=kwargs.pop("files"), data=data, **kwargs)

    # Extension and parameter validation.
    res = post(files={"file": ("clip.txt", b"hello", "text/plain")})
    assert res.status_code == 422
    assert "Unsupported video format" in res.json()["detail"]

    res = post(files={"file": ("clip.mp4", video, "video/mp4")}, data={"mode": "bogus"})
    assert res.status_code == 422
    assert res.json()["detail"] == "mode must be annotate, dub or clean."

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

    def transcribe(path, hint, progress_cb):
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
    assert project["mode"] == "dub" and project["language_hint"] == "en"
    assert project["warnings"] == []
    assert len(project["plan_hash"]) == 32
    assert project["approval_valid"] is False
    assert project["approved"] is False
    assert project["source_url"] == f"/api/projects/{pid}/source"
    assert project["transcript_filename"] == "captions.srt"

    slots = sorted(project["slots"], key=lambda s: s["start"])
    assert [s["text"] for s in slots] == ["fucking", "bitch, asshole!", "хуйня"]
    assert [s["clean_text"] for s in slots] == ["fudge", "brat, jerk!", "ерунда"]
    assert [s["language"] for s in slots] == ["en", "en", "ru"]
    assert all(s["action"] == "keep" and s["clean_action"] == "bleep" for s in slots)
    assert all(s["manual"] is False and s["source"] == "srt" for s in slots)
    assert all(len(s["candidates"]) == 6 for s in slots)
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
    assert item_ids == ["metadata", "clean_plan", "timing", "consent", "tts_provider", "captions"]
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
    # Fresh slots default to clean_action=bleep, so the clean preview masks every hit.
    assert "This is [bleep] unbelievable!" in body["srt"]
    assert "You are a [bleep]" in body["srt"]
    assert "Что за [bleep] тут происходит?" in body["srt"]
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


def test_patch_project_fields_and_default_clean_action_migration(client, demo_video):
    pid, _ = upload_project(client, demo_video)
    project = _project(client, pid)
    s0 = slot_by_text(project, "fucking")
    s1 = slot_by_text(project, "bitch")
    s2 = slot_by_text(project, "хуйня")

    # Customise one slot's clean action and add a manual slot.
    assert client.patch(
        f"/api/projects/{pid}/slots/{s1['id']}",
        json={"clean_action": "substitute", "clean_text": "brat, jerk!"},
    ).status_code == 200
    res = client.post(
        f"/api/projects/{pid}/slots",
        json={"start": 6.2, "end": 6.9, "action": "insert", "dub_text": "Extra line", "clean_action": "bleep"},
    )
    assert res.status_code == 201, res.text
    manual_id = next(s["id"] for s in res.json()["slots"] if s["manual"])

    res = client.patch(
        f"/api/projects/{pid}",
        json={"default_clean_action": "mute"},
    )
    assert res.status_code == 200
    project = res.json()
    by_id = {s["id"]: s for s in project["slots"]}
    assert project["default_clean_action"] == "mute"
    assert by_id[s0["id"]]["clean_action"] == "mute"
    assert by_id[s2["id"]]["clean_action"] == "mute"
    assert by_id[s1["id"]]["clean_action"] == "substitute"  # customised: untouched
    assert by_id[manual_id]["clean_action"] == "bleep"  # manual slot: untouched

    # Switching again only migrates slots still equal to the previous default.
    res = client.patch(f"/api/projects/{pid}", json={"default_clean_action": "bleep"})
    by_id = {s["id"]: s for s in res.json()["slots"]}
    assert by_id[s0["id"]]["clean_action"] == "bleep"
    assert by_id[s2["id"]]["clean_action"] == "bleep"
    assert by_id[s1["id"]]["clean_action"] == "substitute"
    assert by_id[manual_id]["clean_action"] == "bleep"

    # Setting the same default again leaves customised slots alone too.
    res = client.patch(
        f"/api/projects/{pid}",
        json={"title": "  Renamed clip  ", "description": "docs", "tags": [" a ", "", "b"], "labels": ["Explicit language", "  "],
              "rights_confirmed": True, "age_restricted": True, "target_lufs": -16, "max_true_peak": -1.5,
              "tts_provider": "placeholder", "default_clean_action": "bleep"},
    )
    assert res.status_code == 200
    project = res.json()
    assert project["title"] == "Renamed clip"
    assert project["description"] == "docs"
    assert project["tags"] == ["a", "b"]
    assert project["labels"] == ["Explicit language"]
    assert project["rights_confirmed"] is True and project["age_restricted"] is True
    assert project["target_lufs"] == -16 and project["max_true_peak"] == -1.5
    assert project["tts_provider"] == "placeholder"
    assert {s["id"]: s["clean_action"] for s in project["slots"]}[s1["id"]] == "substitute"

    # A blank title keeps the previous title; numeric/choice bounds are validated.
    res = client.patch(f"/api/projects/{pid}", json={"title": "   "})
    assert res.status_code == 200 and res.json()["title"] == "Renamed clip"
    assert client.patch(f"/api/projects/{pid}", json={"target_lufs": -40}).status_code == 422
    assert client.patch(f"/api/projects/{pid}", json={"max_true_peak": 2}).status_code == 422
    assert client.patch(f"/api/projects/{pid}", json={"tts_provider": "polly"}).status_code == 422
    assert client.patch(f"/api/projects/{pid}", json={"default_clean_action": "delete"}).status_code == 422


def test_slot_patch_rules(client, demo_video, monkeypatch):
    pid, _ = upload_project(client, demo_video)
    project = _project(client, pid)
    s0 = slot_by_text(project, "fucking")

    # Non-manual slots reject timing/source fields.
    for field, value in (("start", 1.0), ("end", 1.5), ("text", "x"), ("context", "x"), ("severity", 4), ("language", "ru")):
        res = client.patch(f"/api/projects/{pid}/slots/{s0['id']}", json={field: value})
        assert res.status_code == 422, (field, res.text)
        assert res.json()["detail"] == "Timing and source text can only be edited on manual slots."

    res = client.patch(f"/api/projects/{pid}/slots/nope", json={"action": "mute"})
    assert res.status_code == 404

    res = client.patch(
        f"/api/projects/{pid}/slots/{s0['id']}",
        json={"action": "dub", "dub_text": "  really  ", "clean_action": "substitute", "clean_text": "  fudge  ", "notes": "n" * 600},
    )
    assert res.status_code == 200, res.text
    slot = next(s for s in res.json()["slots"] if s["id"] == s0["id"])
    assert slot["action"] == "dub" and slot["dub_text"] == "really"
    assert slot["clean_action"] == "substitute" and slot["clean_text"] == "fudge"
    assert len(slot["notes"]) == 500

    # Unknown voice is rejected; a known voice can be set and cleared.
    res = client.patch(f"/api/projects/{pid}/slots/{s0['id']}", json={"voice_id": "custom:missing"})
    assert res.status_code == 422 and res.json()["detail"] == "Voice 'custom:missing' was not found."
    res = client.patch(f"/api/projects/{pid}/slots/{s0['id']}", json={"voice_id": "sapi:zira"})
    assert res.status_code == 200
    assert next(s for s in res.json()["slots"] if s["id"] == s0["id"])["voice_id"] == "sapi:zira"
    res = client.patch(f"/api/projects/{pid}/slots/{s0['id']}", json={"voice_id": None})
    assert res.status_code == 200
    assert next(s for s in res.json()["slots"] if s["id"] == s0["id"])["voice_id"] is None

    # Invalid enum values are rejected by the request schema.
    assert client.patch(f"/api/projects/{pid}/slots/{s0['id']}", json={"action": "shout"}).status_code == 422
    assert client.patch(f"/api/projects/{pid}/slots/{s0['id']}", json={"severity": 9}).status_code == 422

    # Approval is invalidated when the plan changes.
    res = client.patch(f"/api/projects/{pid}", json={"rights_confirmed": True})
    assert res.status_code == 200
    assert _approve(client, pid)["approval_valid"] is True

    res = client.patch(f"/api/projects/{pid}/slots/{s0['id']}", json={"clean_text": ""})
    assert res.status_code == 200
    body = res.json()
    assert body["approval_valid"] is False
    assert body["approved"] is True  # still flagged, but the hash no longer matches
    assert body["status"] == "review"
    slot = next(s for s in body["slots"] if s["id"] == s0["id"])
    assert slot["clean_text"] == ""

    # Voice availability / consent are checked through the API: a custom voice can be assigned,
    # but approval stays blocked until a valid consent record exists.
    monkeypatch.setattr(tts, "sapi_installed_voices", lambda refresh=False: ["Microsoft Zira Desktop"])
    res = client.post("/api/voices", json={"display_name": "Studio Clone", "provider_voice": "sapi:Microsoft Zira Desktop", "language": "en"})
    assert res.status_code == 201, res.text
    voice = res.json()
    assert voice["requires_consent"] is True and voice["available"] is True
    res = client.patch(
        f"/api/projects/{pid}/slots/{s0['id']}",
        json={"clean_text": "fudge", "voice_id": voice["id"]},
    )
    assert res.status_code == 200
    blocked = client.post(f"/api/projects/{pid}/approve", json={"approved": True, "approved_by": "QA"})
    assert blocked.status_code == 422
    detail = blocked.json()["detail"]
    assert detail["message"] == "The plan is not ready for approval."
    assert detail["errors"] == [
        f"Slot {s0['id']}: voice 'Studio Clone' needs a valid consent record before synthesis."
    ]

    res = client.post(
        f"/api/voices/{voice['id']}/consents",
        json={"signer": "Jane Doe", "subject": "Jane Doe", "scope": "BANCUT dubbing"},
    )
    assert res.status_code == 201, res.text
    assert _approve(client, pid)["approval_valid"] is True


def test_approval_validation_and_preflight_render_gate(client, demo_video, monkeypatch):
    monkeypatch.setattr(asr, "asr_available", lambda: False)
    pid, _ = upload_project(client, demo_video)
    project = _project(client, pid)
    s0 = slot_by_text(project, "fucking")

    assert all(state["ready"] for state in project["preflight"]["variants"].values())
    assert _approve(client, pid)["approval_valid"] is True
    res = client.patch(f"/api/projects/{pid}/slots/{s0['id']}", json={"action": "mute"})
    assert res.json()["approval_valid"] is False
    assert res.json()["preflight"]["variants"]["edited"]["ready"]

    # Withdrawing approval clears the flag/hash, and re-approval restores it.
    res = client.post(f"/api/projects/{pid}/approve", json={"approved": False})
    assert res.status_code == 200
    body = res.json()
    assert body["approved"] is False and body["approval_hash"] is None and body["approved_at"] is None
    assert body["approval_valid"] is False
    assert _approve(client, pid)["approval_valid"] is True

    # Edited passes preflight -> container validation is reached.
    res = client.post(f"/api/projects/{pid}/render", json={"variant": "edited", "container": "webm"})
    assert res.status_code == 422
    assert "copying it into WebM is not possible" in res.json()["detail"]

    # Missing replacement text blocks approval with one message per problem.
    client.patch(f"/api/projects/{pid}",
                 json={"age_restricted": True, "labels": ["Explicit language"], "tts_provider": "placeholder"})
    res = client.patch(f"/api/projects/{pid}/slots/{s0['id']}", json={"action": "dub", "dub_text": "", "clean_action": "substitute", "clean_text": " "})
    assert res.status_code == 200
    blocked = client.post(f"/api/projects/{pid}/approve", json={"approved": True})
    assert blocked.status_code == 422
    errors = blocked.json()["detail"]["errors"]
    assert errors == [
        f"Slot {s0['id']} needs replacement text for 'dub' (edited variant).",
        f"Slot {s0['id']} needs replacement text for 'substitute' (clean variant).",
    ]

    # Unavailable custom voice blocks approval even after adding consent.
    monkeypatch.setattr(tts, "sapi_installed_voices", lambda refresh=False: ["Microsoft Zira Desktop"])
    voice = client.post(
        "/api/voices",
        json={"display_name": "Missing Voice", "provider_voice": "sapi:Microsoft Nobody", "language": "en"},
    ).json()
    assert voice["available"] is False
    assert client.post(
        f"/api/voices/{voice['id']}/consents",
        json={"signer": "Jane", "subject": "Jane", "scope": "BANCUT"},
    ).status_code == 201
    assert client.patch(
        f"/api/projects/{pid}/slots/{s0['id']}",
        json={"dub_text": "hello", "clean_text": "fudge", "voice_id": voice["id"]},
    ).status_code == 200
    blocked = client.post(f"/api/projects/{pid}/approve", json={"approved": True})
    assert blocked.status_code == 422
    assert blocked.json()["detail"]["errors"] == [
        f"Slot {s0['id']}: voice 'Missing Voice' is not available on this machine."
    ]

    # Clearing the voice and providing text makes approval succeed; invalid request bodies are rejected.
    assert client.patch(f"/api/projects/{pid}/slots/{s0['id']}", json={"voice_id": None}).status_code == 200
    assert _approve(client, pid)["approval_valid"] is True
    assert client.post(f"/api/projects/{pid}/render", json={"variant": "nope"}).status_code == 422
    assert client.post(f"/api/projects/{pid}/render", json={"variant": "edited", "container": "avi"}).status_code == 422


# ---------------------------------------------------------------- manual slots


def test_manual_slot_create_patch_delete(client, demo_video):
    pid, _ = upload_project(client, demo_video)
    project = _project(client, pid)
    s2 = slot_by_text(project, "хуйня")

    # Invalid creations.
    res = client.post(f"/api/projects/{pid}/slots", json={"start": 6.0, "end": 6.01, "dub_text": "x"})
    assert res.status_code == 422 and res.json()["detail"] == "End must be at least 0.02s after start."
    res = client.post(f"/api/projects/{pid}/slots", json={"start": 7.0, "end": 8.6, "dub_text": "x"})
    assert res.status_code == 422 and "Slot exceeds media duration" in res.json()["detail"]
    res = client.post(f"/api/projects/{pid}/slots", json={"start": 5.0, "end": 5.4, "dub_text": "x"})
    assert res.status_code == 422 and f"New slot overlaps slot {s2['id']}" in res.json()["detail"]
    res = client.post(f"/api/projects/{pid}/slots", json={"start": 6.0, "end": 6.5, "action": "dub", "dub_text": "  "})
    assert res.status_code == 422 and res.json()["detail"] == "Phrase text (dub_text) is required for dub/insert slots."
    res = client.post(f"/api/projects/{pid}/slots", json={"start": 6.0, "end": 6.5, "action": "substitute", "clean_text": ""})
    assert res.status_code == 422 and "Replacement text (clean_text) is required" in res.json()["detail"]
    res = client.post(f"/api/projects/{pid}/slots", json={"start": 6.0, "end": 6.5, "dub_text": "x", "voice_id": "custom:nope"})
    assert res.status_code == 422 and res.json()["detail"] == "Voice 'custom:nope' was not found."

    # Successful insert: manual insert with empty phrase text falls back for the label.
    res = client.post(
        f"/api/projects/{pid}/slots",
        json={"start": 6.2, "end": 6.9, "action": "insert", "dub_text": " Extra line ", "speaker": "Narrator", "notes": "roll"},
    )
    assert res.status_code == 201, res.text
    body = res.json()
    manual = next(s for s in body["slots"] if s["manual"])
    mid = manual["id"]
    assert mid.startswith("m") and len(mid) == 9
    assert manual["source"] == "manual" and manual["detection_ids"] == []
    assert manual["start"] == 6.2 and manual["end"] == 6.9
    assert manual["text"] == "Extra line" and manual["dub_text"] == "Extra line"
    assert manual["context"] == "Manual insert" and manual["speaker"] == "Narrator"
    assert manual["confidence"] == 1.0 and manual["notes"] == "roll"
    assert manual["clean_action"] == "bleep"  # project default
    assert len(manual["candidates"]) == 6
    assert [s["start"] for s in body["slots"]] == sorted(s["start"] for s in body["slots"])

    # Overlapping with the manual slot is rejected in either direction.
    res = client.post(f"/api/projects/{pid}/slots", json={"start": 6.5, "end": 7.2, "dub_text": "x"})
    assert res.status_code == 422 and f"New slot overlaps slot {mid}" in res.json()["detail"]

    # Substitute falls back to dub_text when clean_text is blank.
    res = client.post(
        f"/api/projects/{pid}/slots",
        json={"start": 7.1, "end": 7.6, "action": "substitute", "dub_text": "replacement", "clean_action": "mute"},
    )
    assert res.status_code == 201, res.text
    sub = next(s for s in res.json()["slots"] if s["manual"] and s["start"] == 7.1)
    assert sub["text"] == "replacement" and sub["clean_text"] == "replacement" and sub["clean_action"] == "mute"

    # Patch manual timing.
    res = client.patch(f"/api/projects/{pid}/slots/{mid}", json={"start": 6.0, "end": 6.5, "text": "New label"})
    assert res.status_code == 200, res.text
    patched = next(s for s in res.json()["slots"] if s["id"] == mid)
    assert patched["start"] == 6.0 and patched["end"] == 6.5 and patched["text"] == "New label"

    res = client.patch(f"/api/projects/{pid}/slots/{mid}", json={"start": 6.4, "end": 6.42})
    assert res.status_code == 422 and res.json()["detail"] == "Slot end must be at least 0.02s after its start."
    res = client.patch(f"/api/projects/{pid}/slots/{mid}", json={"start": -1.0, "end": 6.4})
    assert res.status_code == 422 and res.json()["detail"] == "Slot must lie inside the media duration."
    res = client.patch(f"/api/projects/{pid}/slots/{mid}", json={"start": 6.0, "end": 8.5})
    assert res.status_code == 422 and res.json()["detail"] == "Slot must lie inside the media duration."
    res = client.patch(f"/api/projects/{pid}/slots/{mid}", json={"start": 5.0, "end": 5.3})
    assert res.status_code == 422 and f"Manual slot overlaps slot {s2['id']}" in res.json()["detail"]

    # Empty text keeps the previous label; other fields update normally.
    res = client.patch(f"/api/projects/{pid}/slots/{mid}", json={"text": "   ", "severity": 4, "context": "ctx", "notes": "n2"})
    assert res.status_code == 200
    patched = next(s for s in res.json()["slots"] if s["id"] == mid)
    assert patched["text"] == "New label" and patched["severity"] == 4
    assert patched["context"] == "ctx" and patched["notes"] == "n2"
    assert client.patch(f"/api/projects/{pid}/slots/{mid}", json={"severity": 0}).status_code == 422
    assert client.patch(f"/api/projects/{pid}/slots/{mid}", json={"language": "fr"}).status_code == 422

    # Only manual slots can be deleted.
    res = client.delete(f"/api/projects/{pid}/slots/{s2['id']}")
    assert res.status_code == 422 and "Only manual slots can be deleted" in res.json()["detail"]
    assert client.delete(f"/api/projects/{pid}/slots/nope").status_code == 404
    res = client.delete(f"/api/projects/{pid}/slots/{mid}")
    assert res.status_code == 200
    assert all(s["id"] != mid for s in res.json()["slots"])
    res = client.delete(f"/api/projects/{pid}/slots/{sub['id']}")
    assert res.status_code == 200
    assert len(res.json()["slots"]) == 3


# ---------------------------------------------------------------- end-to-end renders


def test_studio_export_cleans_detected_audio_and_captions_and_copies_video(client, demo_video):
    import wave

    import numpy as np

    pid, _ = upload_project(client, demo_video, mode="clean")
    project = _project(client, pid)
    assert project["default_clean_action"] == "mute"
    assert len(project["detections"]) == 4
    first, second, _ = project["slots"]
    for slot, patch in [
        (first, {"clean_action": "keep", "action": "dub", "dub_text": ""}),
        (second, {"clean_action": "substitute", "clean_text": "fucking"}),
    ]:
        response = client.patch(f"/api/projects/{pid}/slots/{slot['id']}", json=patch)
        assert response.status_code == 200
    assert not response.json()["preflight"]["variants"]["edited"]["ready"]
    assert response.json()["preflight"]["variants"]["clean"]["ready"]

    response = client.post(f"/api/projects/{pid}/render", json={})
    assert response.status_code == 202, response.text
    result = response.json()
    assert wait_job(client, result["job"]["id"])["status"] == "done"
    record = _project(client, pid)["renders"][0]
    assert (record["variant"], record["quality"]) == ("clean", "final")
    assert record["provider"] == "none"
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
    transcript = "1\n00:00:00,100 --> 00:00:07,900\n" + " ".join(["shit"] * 220) + "\n"
    pid, _ = upload_project(client, demo_video, transcript, mode="clean")
    assert len(_project(client, pid)["detections"]) == 220
    result = _render(client, pid, "clean")
    assert result["status"] == "done"
    assert result["outputs"]["video"]


def test_identical_fitted_takes_share_recognition_but_keep_both_checks(client, demo_video, monkeypatch):
    from unittest.mock import Mock

    transcript = "1\n00:00:01,000 --> 00:00:02,000\nshit\n\n2\n00:00:04,000 --> 00:00:05,000\nshit\n"
    pid, _ = upload_project(client, demo_video, transcript, mode="clean")
    client.patch(f"/api/projects/{pid}", json={"tts_provider": "placeholder"}).raise_for_status()
    for slot in _project(client, pid)["slots"]:
        client.patch(f"/api/projects/{pid}/slots/{slot['id']}",
                     json={"clean_action": "substitute", "clean_text": "oops"}).raise_for_status()
    hear = Mock(return_value="oops")
    monkeypatch.setattr(asr, "asr_available", lambda: True)
    monkeypatch.setattr(asr, "back_transcribe", hear)
    result = _render(client, pid, "clean")
    hear.assert_called_once()
    assert result["qc"]["metrics"]["tts_spans"] == 2
    assert "across 2 span" in _checks(result)["back_asr"]["detail"]
    assert all(slot["fit"] for slot in _project(client, pid)["slots"])


def test_end_to_end_renders_edited_clean_adult(client, demo_video, monkeypatch):
    pid, initial = _prepare_render_project(client, monkeypatch, demo_video)
    project = _project(client, pid)
    s0 = slot_by_text(project, "fucking")
    s1 = slot_by_text(project, "bitch")
    s2 = slot_by_text(project, "хуйня")
    variants = initial["preflight"]["variants"]
    assert {v: variants[v]["ready"] for v in ("edited", "clean", "adult")} == {"edited": True, "clean": True, "adult": True}

    source_streams = ffmpeg.stream_info(demo_video)

    # ---------- edited (dub + bleep + keep) ----------
    edited = _render(client, pid, "edited", "final")
    assert edited["status"] == "done" and edited["error"] is None
    assert edited["variant"] == "edited" and edited["quality"] == "final" and edited["container"] == "mp4"
    assert edited["provider"] == "placeholder"
    assert edited["plan_hash"] == initial["plan_hash"]
    assert edited["finished_at"] and edited["duration_ms"] is not None
    outputs = edited["outputs"]
    for kind in ("video", "srt", "vtt", "stem_original", "stem_inserts", "mix", "qc_json", "qc_md"):
        assert outputs[kind], kind
        assert outputs[kind].startswith(f"renders/{edited['id']}/")
        assert (config.PROJECTS_DIR / pid / outputs[kind]).exists(), kind

    qc = edited["qc"]
    assert qc["overall"] == "warn"  # placeholder provider warning
    assert qc["variant"] == "edited" and qc["quality"] == "final"
    checks = _checks(edited)
    assert set(checks) == {
        "consent", "video_copied", "loudness", "true_peak", "duration",
        "tts_fits", "first_candidate_fit", "tts_provider", "clicks", "captions", "back_asr",
    }
    assert checks["consent"]["status"] == "pass"
    assert checks["video_copied"]["status"] == "pass" and "h264 320x180" in checks["video_copied"]["detail"]
    assert checks["loudness"]["status"] == "pass" and abs(checks["loudness"]["value"] - (-15.0)) <= 1.2
    assert checks["true_peak"]["status"] in ("pass", "warn")
    assert checks["duration"]["status"] == "pass"
    assert checks["tts_fits"]["status"] == "pass" and checks["tts_fits"]["value"] == 1
    assert checks["first_candidate_fit"]["status"] == "pass" and checks["first_candidate_fit"]["value"] == 1.0
    assert checks["tts_provider"]["status"] == "warn" and "Placeholder tone" in checks["tts_provider"]["detail"]
    assert checks["clicks"]["status"] == "pass"
    assert checks["captions"]["status"] == "pass" and checks["captions"]["value"] == 3
    assert checks["back_asr"]["status"] == "skipped"
    assert qc["warnings"] == [checks["tts_provider"]["detail"]]
    assert qc["metrics"]["edited_spans"] == 1 and qc["metrics"]["tts_spans"] == 1
    assert qc["metrics"]["video_codec"] == "h264" and qc["metrics"]["back_asr_recall"] is None
    assert 7.9 <= qc["metrics"]["output_duration_s"] <= 8.1
    assert len(qc["spans"]) == 1
    span = qc["spans"][0]
    assert span["slot_id"] == s0["id"] and span["action"] == "dub" and span["kind"] == "tts" and span["text"] == "really"
    assert span["provider"] == "placeholder" and span["voice_id"] == "placeholder:tone"
    assert span["status"] in ("fitted", "natural") and span["first_candidate_fit"] is True
    assert span["chosen_rate_pct"] == 0 and span["tempo"] > 1.0 and span["overflow"] == 0.0

    # Video stream is copied, audio is re-encoded, duration kept.
    out_video = config.PROJECTS_DIR / pid / outputs["video"]
    probed = ffmpeg.probe_media(out_video)
    assert probed.has_video and probed.has_audio
    assert probed.video_codec == "h264" and probed.audio_codec == "aac"
    assert probed.width == 320 and probed.height == 180
    assert abs(probed.duration - 8.0) <= 0.15
    out_streams = ffmpeg.stream_info(out_video)
    src_v = next(s for s in source_streams["streams"] if s["codec_type"] == "video")
    out_v = next(s for s in out_streams["streams"] if s["codec_type"] == "video")
    for key in ("codec_name", "width", "height", "avg_frame_rate"):
        assert out_v[key] == src_v[key], key
    assert abs(ffmpeg.wav_duration(config.PROJECTS_DIR / pid / outputs["mix"]) - 8.0) <= 0.05
    assert abs(ffmpeg.wav_duration(config.PROJECTS_DIR / pid / outputs["stem_original"]) - 8.0) <= 0.05
    # The inserts stem holds time-positioned inserts, so it ends at the last edit (~1.38s).
    ins = ffmpeg.wav_duration(config.PROJECTS_DIR / pid / outputs["stem_inserts"])
    assert abs(ins - s0["end"]) <= 0.05

    # Captions and QC files for the edited variant.
    srt = client.get(f"/api/projects/{pid}/renders/{edited['id']}/download/srt")
    assert srt.status_code == 200
    assert "This is really unbelievable!" in srt.text
    assert "You are a bitch, asshole!" in srt.text and "Что за хуйня тут происходит?" in srt.text
    assert 'filename="Demo_clip_edited_final_srt.srt"' in srt.headers["content-disposition"]
    vtt = client.get(f"/api/projects/{pid}/renders/{edited['id']}/download/vtt")
    assert vtt.status_code == 200 and vtt.text.startswith("WEBVTT")
    assert "00:00:00.500 --> 00:00:02.200" in vtt.text
    qc_json = client.get(f"/api/projects/{pid}/renders/{edited['id']}/download/qc_json")
    assert qc_json.status_code == 200 and qc_json.json() == qc
    qc_md = client.get(f"/api/projects/{pid}/renders/{edited['id']}/download/qc_md")
    assert qc_md.status_code == 200
    assert "# QC report — Demo clip" in qc_md.text
    assert f"- Render: `{edited['id']}`" in qc_md.text
    assert f"renders/{edited['id']}/" in outputs["video"]
    video_dl = client.get(f"/api/projects/{pid}/renders/{edited['id']}/download/video")
    assert video_dl.status_code == 200
    assert video_dl.headers["content-type"] == "video/mp4"
    assert video_dl.content[:12].find(b"ftyp") != -1
    assert 'filename="Demo_clip_edited_final_video.mp4"' in video_dl.headers["content-disposition"]
    assert client.get(f"/api/projects/{pid}/renders/{edited['id']}/download/mix").headers["content-type"] == "audio/wav"

    # ---------- clean (substitute + bleep + substitute) ----------
    clean = _render(client, pid, "clean", "final")
    assert clean["status"] == "done" and clean["variant"] == "clean" and clean["quality"] == "final"
    assert clean["id"] != edited["id"] and clean["provider"] == "placeholder"
    assert all(clean["outputs"][k] for k in ("video", "srt", "vtt", "stem_original", "stem_inserts", "mix", "qc_json", "qc_md"))
    qc_clean = clean["qc"]
    assert qc_clean["overall"] == "warn"
    cchecks = _checks(clean)
    assert cchecks["video_copied"]["status"] == "pass"
    assert cchecks["captions"]["status"] == "pass" and "no flagged words remain" in cchecks["captions"]["detail"]
    assert cchecks["captions"]["value"] == 3
    assert cchecks["tts_fits"]["status"] == "warn" and cchecks["tts_fits"]["value"] == 1
    assert s2["id"] in cchecks["tts_fits"]["detail"]
    assert cchecks["first_candidate_fit"]["status"] == "warn" and cchecks["first_candidate_fit"]["value"] == 0.5
    assert cchecks["tts_provider"]["status"] == "warn"
    assert cchecks["back_asr"]["status"] == "skipped"
    assert qc_clean["metrics"]["edited_spans"] == 3 and qc_clean["metrics"]["tts_spans"] == 2
    clean_spans = {row["slot_id"]: row for row in qc_clean["spans"]}
    assert set(clean_spans) == {s0["id"], s1["id"], s2["id"]}
    assert clean_spans[s0["id"]]["action"] == "substitute" and clean_spans[s0["id"]]["text"] == "fudge"
    assert clean_spans[s0["id"]]["status"] == "short" and clean_spans[s0["id"]]["first_candidate_fit"] is True
    assert clean_spans[s1["id"]]["action"] == "bleep" and clean_spans[s1["id"]]["kind"] == "bleep"
    assert "natural_duration" not in clean_spans[s1["id"]]
    assert clean_spans[s2["id"]]["text"] == "ерунда" and clean_spans[s2["id"]]["status"] == "too_long"
    assert clean_spans[s2["id"]]["first_candidate_fit"] is False and clean_spans[s2["id"]]["overflow"] > 0.2

    clean_srt = client.get(f"/api/projects/{pid}/renders/{clean['id']}/download/srt").text
    assert "This is fudge unbelievable!" in clean_srt
    assert "You are a [bleep]" in clean_srt
    assert "Что за ерунда тут происходит?" in clean_srt
    for term in ("fucking", "bitch", "asshole", "хуйня"):
        assert term not in clean_srt.lower()
    clean_probe = ffmpeg.probe_media(config.PROJECTS_DIR / pid / clean["outputs"]["video"])
    assert abs(clean_probe.duration - 8.0) <= 0.15 and clean_probe.video_codec == "h264"
    assert abs(ffmpeg.wav_duration(config.PROJECTS_DIR / pid / clean["outputs"]["mix"]) - 8.0) <= 0.05
    # Inserts stem ends at the last edited span (the Russian substitute at ~5.58s).
    clean_ins = ffmpeg.wav_duration(config.PROJECTS_DIR / pid / clean["outputs"]["stem_inserts"])
    assert abs(clean_ins - s2["end"]) <= 0.05

    # ---------- adult (original streams copied) ----------
    adult = _render(client, pid, "adult", "final")
    assert adult["status"] == "done" and adult["variant"] == "adult" and adult["quality"] == "final"
    assert adult["provider"] in (None, "")
    for key in ("video", "srt", "vtt", "qc_json", "qc_md"):
        assert adult["outputs"][key]
    for key in ("mix", "stem_original", "stem_inserts"):
        assert adult["outputs"][key] is None
        res = client.get(f"/api/projects/{pid}/renders/{adult['id']}/download/{key}")
        assert res.status_code == 404 and "has no" in res.json()["detail"]
    qc_adult = adult["qc"]
    achecks = _checks(adult)
    assert set(achecks) == {
        "consent", "video_copied", "loudness", "true_peak", "duration",
        "audio_stream", "captions", "back_asr",
    }
    assert achecks["video_copied"]["status"] == "pass"
    assert achecks["audio_stream"]["status"] == "pass" and "bit-for-bit" in achecks["audio_stream"]["detail"]
    assert achecks["loudness"]["status"] == "warn" and "original audio preserved" in achecks["loudness"]["detail"]
    assert achecks["duration"]["status"] == "pass"
    assert achecks["captions"]["status"] == "pass" and "0 edited span(s)" in achecks["captions"]["detail"]
    assert achecks["back_asr"]["status"] == "skipped"
    assert qc_adult["spans"] == [] and qc_adult["metrics"]["edited_spans"] == 0
    adult_srt = client.get(f"/api/projects/{pid}/renders/{adult['id']}/download/srt").text
    assert "This is fucking unbelievable!" in adult_srt
    assert "You are a bitch, asshole!" in adult_srt
    assert "Что за хуйня тут происходит?" in adult_srt
    adult_probe = ffmpeg.probe_media(config.PROJECTS_DIR / pid / adult["outputs"]["video"])
    assert adult_probe.video_codec == "h264" and adult_probe.audio_codec == "aac"
    assert abs(adult_probe.duration - 8.0) <= 0.15

    # Download error paths.
    assert client.get(f"/api/projects/{pid}/renders/{adult['id']}/download/bogus").status_code == 404
    assert client.get(f"/api/projects/{pid}/renders/r_nope/download/video").status_code == 404
    assert client.get(f"/api/projects/{pid}/renders/{edited['id']}").json()["id"] == edited["id"]

    # All variants rendered without approval.
    final = _project(client, pid)
    assert final["status"] == "rendered" and final["approved"] is False
    assert sorted((r["variant"], r["status"]) for r in final["renders"]) == [
        ("adult", "done"), ("clean", "done"), ("edited", "done"),
    ]
    jobs_list = client.get(f"/api/projects/{pid}/jobs").json()
    assert sum(1 for j in jobs_list if j["type"] == "render" and j["status"] == "done") == 3

    # Mutating the plan leaves it ready for another render.
    res = client.patch(f"/api/projects/{pid}/slots/{s0['id']}", json={"clean_action": "mute"})
    assert res.status_code == 200
    mutated = res.json()
    assert mutated["status"] == "review" and mutated["preflight"]["variants"]["clean"]["ready"]
    stats = client.get("/api/cache/stats").json()
    assert stats["tts_entries"] >= 3 and stats["tts_synthesized"] >= 3
    assert client.delete("/api/cache/tts").json()["removed"] == stats["tts_entries"]
    assert client.get("/api/cache/stats").json()["tts_entries"] == 0
    assert client.get("/api/health").json()["cache"]["tts_entries"] == 0


# ---------------------------------------------------------------- voices & consents


def test_voices_consents_and_custom_voice_lifecycle(client, monkeypatch):
    monkeypatch.setattr(tts, "sapi_installed_voices", lambda refresh=False: ["Microsoft Zira Desktop"])
    monkeypatch.setattr(tts, "edge_importable", lambda: False)

    voices = client.get("/api/voices").json()
    by_id = {v["id"]: v for v in voices}
    assert by_id["sapi:zira"]["available"] is True
    assert by_id["sapi:irina"]["available"] is False
    assert by_id["edge:en-aria"]["available"] is False
    assert by_id["placeholder:tone"]["available"] is True
    assert by_id["sapi:zira"]["consent_valid"] is None
    assert by_id["placeholder:tone"]["consent_valid"] is None

    # Custom voices cannot map to the placeholder engine.
    res = client.post("/api/voices", json={"display_name": "Tone", "provider_voice": "placeholder:tone", "language": "en"})
    assert res.status_code == 422
    assert "Custom voices must map to a real SAPI or Edge voice." in res.json()["detail"]

    res = client.post(
        "/api/voices",
        json={"display_name": "  Studio Clone  ", "provider_voice": " sapi:Microsoft Zira Desktop ", "language": "en",
              "gender": "female", "style": "warm", "description": "cloned voice"},
    )
    assert res.status_code == 201, res.text
    voice = res.json()
    vid = voice["id"]
    assert vid.startswith("custom:") and len(vid) == len("custom:") + 10
    assert voice["display_name"] == "Studio Clone" and voice["provider_voice"] == "sapi:Microsoft Zira Desktop"
    assert voice["provider"] == "custom" and voice["builtin"] is False
    assert voice["requires_consent"] is True and voice["available"] is True
    assert voice["consent_valid"] is False and voice["style"] == "warm" and voice["description"] == "cloned voice"

    listed = {v["id"]: v for v in client.get("/api/voices").json()}
    assert vid in listed and listed[vid]["consent_valid"] is False

    # Validation of voice creation body.
    assert client.post("/api/voices", json={"display_name": "", "provider_voice": "sapi:zira", "language": "en"}).status_code == 422
    assert client.post("/api/voices", json={"display_name": "X", "provider_voice": "sapi:zira", "language": "de"}).status_code == 422
    assert client.post("/api/voices", json={"display_name": "X", "provider_voice": "  ", "language": "en"}).status_code == 422

    # Consent endpoints.
    assert client.get("/api/voices/custom:missing/consents").status_code == 404
    assert client.post("/api/voices/custom:missing/consents", json={"signer": "A", "subject": "A", "scope": "s"}).status_code == 404
    assert client.get(f"/api/voices/{vid}/consents").json() == []
    assert client.get("/api/consents").json() == []

    assert client.post(f"/api/voices/{vid}/consents", json={"signer": "A", "subject": "A"}).status_code == 422
    bad_date = client.post(
        f"/api/voices/{vid}/consents",
        json={"signer": "A", "subject": "A", "scope": "BANCUT", "signed_at": "01/02/2026"},
    )
    assert bad_date.status_code == 422 and "ISO dates" in bad_date.json()["detail"]
    bad_expiry = client.post(
        f"/api/voices/{vid}/consents",
        json={"signer": "A", "subject": "A", "scope": "BANCUT", "expires_at": "not-a-date"},
    )
    assert bad_expiry.status_code == 422 and "ISO dates" in bad_expiry.json()["detail"]

    res = client.post(
        f"/api/voices/{vid}/consents",
        json={"signer": "  Jane Doe ", "subject": " Jane Doe ", "scope": " BANCUT dubbing ", "evidence": " doc.pdf ",
              "expires_at": "2999-12-31", "notes": " ok "},
    )
    assert res.status_code == 201, res.text
    consent = res.json()
    cid = consent["id"]
    assert cid.startswith("c_") and len(cid) == len("c_") + 10
    assert consent["voice_id"] == vid
    assert consent["signer"] == "Jane Doe" and consent["subject"] == "Jane Doe" and consent["scope"] == "BANCUT dubbing"
    assert consent["evidence"] == "doc.pdf" and consent["notes"] == "ok"
    assert consent["expires_at"] == "2999-12-31" and consent["signed_at"]  # defaults to today
    assert consent["created_at"]

    assert [c["id"] for c in client.get(f"/api/voices/{vid}/consents").json()] == [cid]
    assert [c["id"] for c in client.get("/api/consents").json()] == [cid]
    listed = {v["id"]: v for v in client.get("/api/voices").json()}
    assert listed[vid]["consent_valid"] is True

    # Deleting a consent record flips validity back; missing consent id -> 404.
    assert client.delete(f"/api/consents/{cid}").status_code == 204
    assert client.delete(f"/api/consents/{cid}").status_code == 404
    assert {v["id"]: v for v in client.get("/api/voices").json()}[vid]["consent_valid"] is False

    # Add a second consent, then delete the voice: its consents are removed with it.
    second = client.post(
        f"/api/voices/{vid}/consents",
        json={"signer": "Jane", "subject": "Jane", "scope": "BANCUT"},
    ).json()
    assert client.delete(f"/api/voices/sapi:zira").status_code == 422  # built-in voice protected
    assert client.delete("/api/voices/custom:missing").status_code == 404
    assert client.delete(f"/api/voices/{vid}").status_code == 204
    assert vid not in {v["id"] for v in client.get("/api/voices").json()}
    assert client.get("/api/consents").json() == []
    assert client.delete(f"/api/consents/{second['id']}").status_code == 404
    assert client.get(f"/api/voices/{vid}/consents").status_code == 404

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
    monkeypatch.setattr(asr, "transcribe", lambda path, hint, progress_cb: parse_transcript("demo.srt", DEMO_SRT.encode()))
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

    def recognize(path, hint, progress_cb):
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
    cache.record_tts(True)
    cached = config.TTS_CACHE_DIR / "take.wav"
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

    def recognize(path, hint, progress_cb):
        return {**parse_transcript("speech.srt", DEMO_SRT.encode()), "source": "asr", "model": asr.asr_model_name()}

    monkeypatch.setattr(asr, "asr_available", lambda: True)
    monkeypatch.setattr(asr, "transcribe", recognize)
    ids = []
    for name in ("first", "second"):
        body = client.post(f"/api/projects/video?filename={name}.mp4", content=demo_video.read_bytes()).json()
        assert wait_job(client, body["job"]["id"])["status"] == "done"
        pid = body["project"]["id"]
        ids.append(pid)
        project = db.get_project(pid)
        voice = tts.default_voice_for(project, "en", provider="placeholder")
        folder = config.PROJECTS_DIR / pid
        shared, _ = tts.synthesize_take(voice, "shared", 0, project_dir=folder)
        if name == "first":
            private, _ = tts.synthesize_take(voice, "private", 0, project_dir=folder)
    assert cache.stats()["tts_entries"] == 2
    assert client.delete(f"/api/projects/{ids[0]}").status_code == 204
    assert not private.exists() and shared.exists()
    assert not (config.PROJECTS_DIR / ids[0]).exists()
    assert not db.list_jobs(ids[0])
    assert db.list_jobs(ids[1])
    assert all(cache.stats()[kind + "_entries"] == 1 for kind in ("audio", "asr", "detect", "tts"))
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


def test_delete_rendered_project_removes_outputs_and_takes(client, demo_video, monkeypatch, tmp_path):
    from app import cache, db

    pid, _ = _prepare_render_project(client, monkeypatch, demo_video)
    record = _render(client, pid, variant="clean")
    folder = config.PROJECTS_DIR / pid
    for kind in ("video", "mix", "srt", "vtt", "qc_json", "qc_md"):
        assert (folder / record["outputs"][kind]).is_file()
    assert list((folder / "takes").glob("*.wav"))
    assert cache.stats()["tts_entries"] >= 2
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
