"""Storage, transfers and long-stream regressions. All data is temporary."""
import hashlib
import json
import shutil
import sqlite3
import struct
import threading
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import asr, cache, config, db, destination, ffmpeg, jobs, main, planner, previews, render, storage, transfers
from app.models import QCReport, RenderRecord
from app.pcm import open_pcm
from helpers import make_project, make_slot, upload_project, wait_job


def test_legacy_migration_and_small_queries(tmp_path, monkeypatch, client):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "old.db")
    project = make_project(slots=[make_slot("one", 0, 1), make_slot("two", 2, 3)])
    for i in range(25):
        project.renders.append(RenderRecord(
            id=f"r_{25 - i}", status="done", variant="clean", quality="final", container="mp4",
            created_at=f"2026-01-{25 - i:02}", qc=QCReport(overall="pass", variant="clean", quality="final",
                                                           generated_at="", spans=[{"id": 1}])))
    raw = project.model_dump()
    raw["slots"][0]["action"] = "bleep"
    with sqlite3.connect(config.DB_PATH) as c:
        c.execute("CREATE TABLE projects(id TEXT PRIMARY KEY,data TEXT NOT NULL,updated_at TEXT NOT NULL)")
        c.execute("INSERT INTO projects VALUES(?,?,?)", (project.id, json.dumps(raw), project.updated_at))
    db.init_db()
    db.init_db()
    base = "/api/projects/" + project.id
    folder = config.PROJECTS_DIR / project.id
    folder.mkdir()
    (folder / project.source_path).write_bytes(b"abcdef")
    data = client.get(base).json()
    assert data["slots"][0]["action"] == "mute"
    compact = client.get(base + "?compact=true").json()
    assert "slots" not in compact and "checks" not in compact["renders"][0]["qc"]
    assert len(data["renders"]) == 20 and data["renders"][0]["qc"]["spans"] == []
    assert len(client.get(base + "/renders?offset=20").json()) == 5
    assert client.get(base + "/renders/r_25").json()["qc"]["spans"] == [{"id": 1}]
    trace = []
    original = db._connect

    def connect():
        conn = original()
        conn.set_trace_callback(trace.append)
        return conn

    monkeypatch.setattr(db, "_connect", connect)
    assert client.get(base + "/source", headers={"Range": "bytes=1-2"}).content == b"bc"
    assert all("FROM projects" in statement for statement in trace)
    assert client.get("/api/projects").json()[0]["slots"] == 2
    assert not any("decisions" in s or "reports" in s or "plans" in s for s in trace)
    trace.clear()
    full = db.get_project(project.id)
    assert len(full.renders) == 25 and all(r.qc.spans == [{"id": 1}] for r in full.renders)
    assert sum("reports" in s for s in trace) == 1
    trace.clear()
    client.patch(base + "/slots/one", json={"notes": "new"}).raise_for_status()
    assert not any("INTO plans" in s or "INTO renders" in s or "INTO reports" in s or
                   ("INTO decisions" in s and "'two'" in s) for s in trace)


def test_project_reads_reuse_saved_revision(client, demo_video, monkeypatch):
    pid, _ = upload_project(client, demo_video)
    base = "/api/projects/" + pid
    expected = planner.compute_plan_hash(db.get_project(pid))
    with monkeypatch.context() as patch:
        patch.setattr(planner, "compute_plan_hash", lambda *_: pytest.fail("unnecessary plan hash"))
        full = client.get(base).json()
        compact = client.get(base + "?compact=true").json()
    assert full["plan_hash"] == compact["plan_hash"] == expected
    assert compact["detections"] == [{k: d[k] for k in ("id", "start", "end")} for d in full["detections"]]
    client.patch(base + "/slots/" + full["slots"][0]["id"], json={"action": "mute"}).raise_for_status()
    updated = client.get(base + "?compact=true").json()["plan_hash"]
    assert updated != expected and updated == planner.compute_plan_hash(db.get_project(pid))


def test_replacement_size_limit_preserves_current_transcript(client, demo_video, monkeypatch):
    pid, _ = upload_project(client, demo_video)
    url = f"/api/projects/{pid}/transcript"
    previous = client.get(url).content
    monkeypatch.setattr(main, "_REPLACEMENT_LIMIT", 15)
    response = client.post(url, files={"file": ("other.srt", b"x" * 16)})
    assert response.status_code == 413
    assert client.get(url).content == previous and db.header(pid).status == "review"


def test_paged_cues_full_download_and_invalidation(client, demo_video):
    pid, _ = upload_project(client, demo_video)
    base = "/api/projects/" + pid
    first = client.get(base + "/cues?limit=1").json()
    assert len(first["cues"]) == 1 and first["total"] == 3 and "words" not in first
    assert client.get(base + "/cues?at=3").json()["offset"] == 1
    assert client.get(base + "/cues?search=ХУЙНЯ").json()["total"] == 1
    hits = previews.cues.cache_info().hits
    assert client.get(base + "/cues?search=хуйня&offset=1").json()["cues"] == []
    assert previews.cues.cache_info().hits == hits + 1
    assert client.get(base + "/cues?search=you&at=3").json()["cues"][0]["id"] == 1
    assert client.get(base + "/cues?search=fucking&variant=edited").json()["total"] == 1
    url = base + "/captions?variant=edited&format=vtt"
    text = client.get(url).json()
    assert "srt" not in text and "fucking" in text["vtt"]
    hits = previews.formatted.cache_info().hits
    assert client.get(url).json() == text and previews.formatted.cache_info().hits == hits + 1
    slot = client.get(base).json()["slots"][0]
    client.patch(base + "/slots/" + slot["id"], json={"action": "mute"}).raise_for_status()
    assert "fucking" not in client.get(url).json()["vtt"]
    assert client.get(base + "/cues?search=fucking&variant=edited").json()["total"] == 0
    changed = client.post(base + "/transcript", files={"file": ("new.srt", b"1\n00:00:00,000 --> 00:00:01,000\nHello")})
    wait_job(client, changed.json()["job"]["id"])
    assert "Hello" in client.get(url).json()["vtt"]
    assert client.get(base + "/cues?search=you&at=3").json()["total"] == 0


@pytest.mark.parametrize("start,end,buckets", [
    (0, .05, 2), (0, .05, 11), (.011, .019, 7), (.01, .04, 1),
    (0, .2, 4), (.03, .081, 15), (.1, 2, 4), (0, .04, 4),
])
def test_waveform_pooling_matches_slice_maxima(tmp_path, start, end, buckets):
    detail = tmp_path / "test.peaks.bin"
    levels = [1, 12, 3, 5, 32768]
    np.array(levels, dtype="<u2").tofile(detail)
    edges = np.linspace(start * 100, end * 100, buckets + 1, dtype=np.int64)
    peaks = [max(levels[a:max(a + 1, b)], default=0) for a, b in zip(edges, edges[1:])]
    expected = [round(p / (max(peaks) or 1), 3) for p in peaks]
    assert ffmpeg.waveform_range(detail, start, end, buckets) == expected


def test_thumbnail_proxy_and_stemless_cleanup(client, demo_video, monkeypatch):
    pid, _ = upload_project(client, demo_video)
    base = "/api/projects/" + pid
    image = client.get(base + "/thumbnail")
    assert image.content.startswith(b"\xff\xd8")
    with monkeypatch.context() as patch:
        patch.setattr(ffmpeg, "ffmpeg", lambda *_a, **_kw: pytest.fail("uncached thumbnail"))
        assert client.get(base + "/thumbnail").content == image.content
    assert wait_job(client, client.post(base + "/preview").json()["job"]["id"])["status"] == "done"
    assert client.get(base + "/preview", headers={"Range": "bytes=1-5"}).status_code == 206
    result = client.post(base + "/render", json={"keep_stems": False}).json()
    assert wait_job(client, result["job"]["id"])["status"] == "done"
    record = db.get_render(pid, result["render"]["id"])
    assert not record.outputs.stem_original and not record.outputs.mix
    assert any(c.id == "audio_clock" and c.status == "pass" for c in record.qc.checks)
    folder = config.PROJECTS_DIR / pid
    assert not list((folder / "renders").rglob("*.wav"))
    assert ffmpeg.probe_media(folder / record.outputs.video).width == 320
    url = base + "/renders/" + record.id
    assert client.delete(url, headers={"origin": "http://other"}).status_code == 403
    assert client.delete(url).status_code == 204
    assert not (folder / record.outputs.video).exists() and (folder / "source.mp4").exists()
    assert client.get(url).status_code == 404


def test_link_move_modification_and_model_ownership(monkeypatch, tmp_path, demo_video):
    original = tmp_path / "reference.mp4"
    shutil.copyfile(demo_video, original)
    selected = [original]
    monkeypatch.setattr(destination, "choose_source", lambda _: selected[0])
    monkeypatch.setattr(asr, "transcribe", lambda *a, **k: {"source": "asr", "cues": [], "words": []})
    model = config.CACHE_DIR / "huggingface" / "hub" / "model.bin"
    model.parent.mkdir(exist_ok=True, parents=True)
    model.write_bytes(b"model")
    with TestClient(main.app, headers=main.app.state.session.headers(), base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000)) as client:
        assert client.post("/api/projects/link", headers={"origin": "http://evil"}).status_code == 403
        body = client.post("/api/projects/link").json()
        assert wait_job(client, body["job"]["id"])["status"] == "done"
        project = body["project"]
        assert project["linked"] and project["source_path"] == original.name
        base = "/api/projects/" + project["id"]
        assert not list((config.PROJECTS_DIR / project["id"]).glob("source.*"))
        assert client.get(base + "/source").content == original.read_bytes()
        monkeypatch.setattr(destination, "choose_video", lambda *_: original)
        assert client.post(base + "/render", json={"choose_destination": True}).status_code == 422
        selected[0] = original.rename(tmp_path / "new.mp4")
        assert client.get(base + "/source").status_code == 404
        assert client.post(base + "/relink").status_code == 200
        selected[0].write_bytes(b"changed")
        assert client.post(base + "/relink").status_code == 409
        assert client.post(base + "/analyze").status_code == 409
        assert client.delete(base).status_code == 204
        assert client.delete("/api/cache-and-projects").status_code == 204
        assert selected[0].read_bytes() == b"changed" and model.read_bytes() == b"model"
        model.unlink()


def test_desktop_drop_and_clean_export_keep_original(monkeypatch, tmp_path, demo_video):
    drop_dir = tmp_path / "drops"
    drop_dir.mkdir()
    monkeypatch.setattr(main.app.state, "drop_dir", str(drop_dir), raising=False)
    ticket = drop_dir / ("a" * 32)
    original = tmp_path / "Мой ролик.mp4"
    shutil.copyfile(demo_video, original)
    ticket.write_text(str(original), encoding="utf-8")
    output = tmp_path / "clean.mov"
    monkeypatch.setattr(destination, "choose_video", lambda *_: output)
    monkeypatch.setattr(destination, "choose_source", lambda _: None)
    monkeypatch.setattr(asr, "transcribe", lambda *a, **k: {"source": "asr", "cues": [], "words": []})
    with TestClient(main.app, headers=main.app.state.session.headers(), base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000)) as client:
        route = "/api/projects/link"
        assert client.post(route).status_code == 204
        assert client.post(route, params={"drop_id": str(original)}).status_code == 422
        url = route + "?drop_id=" + ticket.name
        assert client.post(url, headers={"origin": "http://other"}).status_code == 403
        assert client.get("/api/projects").json() == []
        result = client.post(url)
        assert result.status_code == 201 and not ticket.exists()
        assert client.post(url).status_code == 422
        project = result.json()["project"]
        assert project["linked"] and project["title"] == original.stem and project["language_hint"] == "auto"
        assert project["source_path"] == original.name
        assert wait_job(client, result.json()["job"]["id"])["status"] == "done"
        folder = config.PROJECTS_DIR / project["id"]
        assert not list(folder.glob("source.*"))
        base = "/api/projects/" + project["id"]
        render = client.post(base + "/render", json={
            "variant": "clean", "quality": "final", "container": "mov", "video_encoder": "copy",
            "keep_stems": False, "choose_destination": True,
        }).json()
        assert wait_job(client, render["job"]["id"])["status"] == "done"
        assert not list(folder.rglob("*.wav"))
        record = db.get_render(project["id"], render["render"]["id"])
        assert record.outputs.srt and record.outputs.vtt and record.outputs.qc_json
        assert any(c.id == "video_copied" and c.status == "pass" for c in record.qc.checks)
        assert client.delete("/api/cache-and-projects").status_code == 204
        assert output.exists() and original.read_bytes() == demo_video.read_bytes()


def test_chunk_resume_and_verified_finish(client, demo_video, monkeypatch):
    raw = demo_video.read_bytes()
    monkeypatch.setattr(transfers, "CHUNK", len(raw) // 2 + 1)
    monkeypatch.setattr(asr, "transcribe", lambda *a, **k: {"source": "asr", "cues": [], "words": []})
    spec = {"filename": "test.mp4", "size": len(raw)}
    state = client.post("/api/transfers", json=spec).json()
    base = "/api/transfers/" + state["id"]
    part = config.DATA_DIR / "transfers" / state["id"] / "video.part"

    def send(pos, chunk):
        return client.put(base, params={"offset": pos, "sha256": hashlib.sha256(chunk).hexdigest()}, content=chunk)

    n = transfers.CHUNK
    assert send(0, raw[:n]).status_code == 200
    assert send(0, raw[:n]).status_code == 409
    assert send(n, b"partial").status_code == 422
    assert client.get(base).json()["offset"] == n
    assert send(n, raw[n:]).status_code == 200
    part.write_bytes(b"x" + raw[1:])
    assert client.post(base + "/finish").status_code == 422
    part.write_bytes(raw)
    result = client.post(base + "/finish").json()
    assert wait_job(client, result["job"]["id"])["status"] == "done"
    assert result["project"]["analysis"]["source_hash"] == cache.file_hash(demo_video)
    assert not part.exists() and client.get(base).status_code == 404
    other = client.post("/api/transfers", json=spec).json()
    assert client.delete("/api/transfers/" + other["id"]).status_code == 204


@pytest.mark.parametrize("size", [(1 << 32) - 1024, (1 << 32) + 1024])
def test_large_pcm_seek_near_end(tmp_path, size):
    path = tmp_path / "large.wav"
    with path.open("wb") as stream:
        if size < 1 << 32:
            stream.write(struct.pack("<4sI4s", b"RIFF", size + 36, b"WAVE"))
        else:
            stream.write(struct.pack("<4sI4s4sIQQQI", b"RF64", 0xffffffff, b"WAVE", b"ds64", 28,
                                     size + 72, size, size // 4, 0))
        stream.write(struct.pack("<4sIHHIIHH4sI", b"fmt ", 16, 1, 2, 48000, 192000, 4, 16, b"data", min(size, 0xffffffff)))
        stream.seek(size - 4, 1)
        stream.write(b"\xff\x7f" * 2)
    assert ffmpeg.wav_duration(path) == size / 192000
    with open_pcm(path) as wav:
        wav.setpos(wav.getnframes() - 1)
        assert wav.readframes(1) == b"\xff\x7f" * 2
    jump, position = ffmpeg.peak_jump(path, [size / 192000 - .01])
    assert jump > .99
    assert position == (size // 4 - 1) / 48000


def test_space_accounting(monkeypatch):
    class Volume:
        def __init__(self, dev):
            self.dev = dev

        def stat(self):
            return SimpleNamespace(st_dev=self.dev)

    monkeypatch.setattr(storage, "file_limit", lambda _: None)
    monkeypatch.setattr(shutil, "disk_usage", lambda _: SimpleNamespace(free=100 << 20))
    with pytest.raises(storage.SpaceError), storage.reserve([(Volume(1), 40 << 20), (Volume(1), 40 << 20)]):
        pass
    with storage.reserve([(Volume(1), 40 << 20), (Volume(2), 40 << 20)]):
        with pytest.raises(storage.SpaceError), storage.reserve([(Volume(2), 40 << 20)]):
            pass
    monkeypatch.setattr(storage, "file_limit", lambda _: 2**32-1)
    with pytest.raises(storage.SpaceError):
        storage.check_file(Volume(1), 2**32)


@pytest.mark.parametrize("step", ["mix", "qc"])
def test_cancel_before_publication(client, monkeypatch, demo_video, tmp_path, step):
    pid, _ = upload_project(client, demo_video)
    previous = tmp_path / "save.mp4"
    previous.write_bytes(b"last export")
    target = destination.Destination.selected(previous, "mp4", config.PROJECTS_DIR)
    entered, finish = threading.Event(), threading.Event()
    real = ffmpeg._run_ffmpeg

    def block(args, **kw):
        if ("-filter_complex" in args and (step == "mix") == ("pipe:0" in args)):
            entered.set()
            assert finish.wait(10)
            kw["monitor"](1)
        return real(args, **kw)

    monkeypatch.setattr(ffmpeg, "_run_ffmpeg", block)
    job, record = jobs.manager.submit_render(pid, "clean", "final", "mp4", target)
    try:
        assert entered.wait(10)
        assert client.post(f"/api/jobs/{job.id}/pause").status_code == 409
        assert client.post(f"/api/jobs/{job.id}/cancel").status_code == 202
    finally:
        finish.set()
    assert jobs.manager.wait(job.id, 10).status == "cancelled"
    assert db.get_render(pid, record.id).status == "cancelled"
    assert db.header(pid).status == "review"
    assert previous.read_bytes() == b"last export" and list(tmp_path.iterdir()) == [previous]
    assert not list((config.PROJECTS_DIR / pid / "renders" / record.id).iterdir())


def test_queued_intent_survives_restart_and_can_be_cancelled(client, demo_video):
    pid, _ = upload_project(client, demo_video)
    record = RenderRecord(id="r_queue", variant="clean", quality="final", container="mp4", created_at=db.now_iso())
    # Ordering by wall time is unreliable if the clock changed after a previous export.
    previous = record.model_copy(update={"id": "r_old", "created_at": "2099-12-31", "status": "done"})
    db.update_render(pid, previous)
    job = jobs.manager._create_job("render", pid, {"render": record.id}, record)
    db.init_db()
    assert db.get_job(job.id).queue_position == 1
    worker = jobs.JobManager(1)
    release = threading.Event()
    worker._executor.submit(release.wait, 10)
    try:
        worker.recover()
        assert worker.stop_analysis(job.id, "cancel")
        assert db.get_job(job.id).status == "cancelled" and not db.pending()
        assert db.get_render(pid, record.id).status == "cancelled"
    finally:
        release.set()
        worker.shutdown()


def test_gain_blocks_preserve_overlaps_and_cross_second_boundary():
    slots = [make_slot(str(i), x, x + .08) for i, x in enumerate([.95, 1.04, 1.8])]
    project = make_project(slots=slots)
    edits = render._build_edits(project, "clean")
    blocks = render._gain_blocks(project, edits)
    gains = np.frombuffer(next(blocks) + next(blocks), dtype="<f4")
    t = np.arange(len(gains)) / 48000
    expected = np.ones_like(t)
    for slot in slots:
        distance = np.maximum(slot.start - t, t - slot.end)
        expected = np.minimum(expected, (.4 + distance * np.where(distance > 0, 24, 20)).clip(0, 1))
    np.testing.assert_allclose(gains, expected, atol=1e-6)


def test_recovery_removes_only_owned_external_scratch(tmp_path):
    previous = tmp_path / "existing.mp4"
    previous.write_bytes(b"previous")
    target = destination.Destination.selected(previous, "mp4", config.PROJECTS_DIR)
    temp = target.temporary_video()
    db.track_staging(temp)
    unowned = target.temporary_video()
    db.track_staging(unowned)
    unowned.rename(tmp_path / "moved.mp4")
    unowned.write_bytes(b"different file")
    db.init_db()
    assert not temp.exists() and previous.read_bytes() == b"previous"
    assert unowned.read_bytes() == b"different file"


def test_low_space_leaves_previous_export_untouched(client, tmp_path, demo_video, monkeypatch):
    pid, _ = upload_project(client, demo_video)
    previous = tmp_path / "previous.mp4"
    previous.write_bytes(b"completed")
    monkeypatch.setattr(shutil, "disk_usage", lambda _: SimpleNamespace(free=0))
    assert client.post(f"/api/projects/{pid}/render", json={}).status_code == 507
    target = destination.Destination.selected(previous, "mp4", config.PROJECTS_DIR)
    job, record = jobs.manager.submit_render(pid, "clean", "final", "mp4", target)
    assert jobs.manager.wait(job.id, 5).status == "failed"
    assert db.get_render(pid, record.id).status == "failed"
    assert previous.read_bytes() == b"completed" and list(tmp_path.iterdir()) == [previous]


def test_ffmpeg_cancellation_stops_block_feeder():
    calls = []

    def cancel(seconds):
        calls.append(seconds)
        if len(calls) == 2:
            raise asr.AnalysisStopped("cancel")

    def blocks():
        while True:
            yield bytes(48000 * 4)

    with pytest.raises(asr.AnalysisStopped):
        ffmpeg.ffmpeg(["-f", "f32le", "-ar", "48000", "-i", "pipe:0", "-f", "null", "-"],
                      monitor=cancel, blocks=blocks())


def test_managed_ffmpeg_respects_timeout():
    with pytest.raises(ffmpeg.FFmpegError, match="timed out"):
        ffmpeg.ffmpeg(["-f", "lavfi", "-i", "anullsrc", "-f", "null", "-"],
                      monitor=lambda _: None, timeout=.2)


def test_rf64_writer_and_waveform(tmp_path):
    wav = tmp_path / "forced.wav"
    ffmpeg.ffmpeg(["-f", "lavfi", "-i", "sine=r=16000:d=1", "-c:a", "pcm_s16le", "-rf64", "always", str(wav)])
    assert wav.read_bytes()[:4] == b"RF64"
    assert ffmpeg.wav_duration(wav) == 1
    assert len(ffmpeg.analysis_waveform(wav)) == 480
    assert len(next(asr._audio_windows(str(wav)))[0]) == 16000

@pytest.mark.parametrize(("confidence", "hint", "expected"), [(.99, "auto", 2), (.4, "auto", 1), (.99, "ru", 1)])
def test_retry_only_uncovered_cross_language_audio(monkeypatch, confidence, hint, expected):
    calls = []

    def recognize(samples, **options):
        calls.append(len(samples))
        assert options["beam_size"] == 5
        if len(calls) == 1:
            info = SimpleNamespace(language="ru", duration_after_vad=9)
            word = SimpleNamespace(word="привет", start=.1, end=2)
        else:
            info = SimpleNamespace(language="en", language_probability=confidence)
            word = SimpleNamespace(word="hello", start=1.2, end=2.3)
        return [SimpleNamespace(words=[word])], info, "cpu"

    monkeypatch.setattr(asr, "_audio_windows", lambda path, checkpoint: [(np.zeros(160000), 0, 0, 10, 1)])
    monkeypatch.setattr(asr, "_recognize", recognize)
    metrics = {}
    out = asr.transcribe("speech.wav", hint, metrics=metrics)
    assert calls == ([160000] if hint == "ru" else [160000, 128000])
    assert [w["start"] for w in out["words"]] == [.1, 3.2][:expected]
    assert metrics["recovered_tails"] == expected - 1


def test_checkpoint_uses_language_revision(tmp_path, monkeypatch):
    folder, wav = tmp_path / "windows", tmp_path / "test.wav"
    wav.touch()
    asr._prepare_checkpoint(folder, wav, "auto")
    part = folder / "1.json"
    part.touch()
    monkeypatch.setattr(asr, "AUTO_REVISION", 100)
    asr._prepare_checkpoint(folder, wav, "auto")
    assert not part.exists()


def test_shutdown_retains_queued_export_and_pauses_analysis(demo_video, client, monkeypatch):
    first, _ = upload_project(client, demo_video)
    second, _ = upload_project(client, demo_video)
    started = threading.Event()
    release = threading.Event()

    def analyze(pid, progress, stop):
        started.set()
        release.wait(5)
        stop()

    monkeypatch.setattr(jobs.analysis, "analyze_project", analyze)
    worker = jobs.JobManager(1)
    job = worker.submit_analyze(first)
    assert started.wait(5)
    pending, _ = worker.submit_render(second, "clean", "final", "mp4")
    closing = threading.Thread(target=worker.shutdown)
    closing.start()
    try:
        for _ in range(100):
            if worker._closing:
                break
            threading.Event().wait(.01)
    finally:
        release.set()
        closing.join(10)
    assert db.get_job(job.id).status == "paused"
    assert db.get_job(pending.id).status == "queued"
    db.init_db()
    resumed = jobs.JobManager(1)
    try:
        resumed.recover()
        assert resumed.wait(pending.id, 30).status == "done"
    finally:
        resumed.shutdown()


def test_shutdown_keeps_job_waiting_for_gpu(client, demo_video, monkeypatch):
    pid, _ = upload_project(client, demo_video)
    worker = jobs.JobManager(1)
    waiting = threading.Event()

    def busy(timeout):
        waiting.set()
        threading.Event().wait(timeout)
        return False

    monkeypatch.setattr(worker._gpu, "acquire", busy)
    pending, _ = worker.submit_render(pid, "clean", "final", "mp4", video_encoder="h264_nvenc")
    try:
        assert waiting.wait(5)
    finally:
        worker.shutdown()
    assert db.get_job(pending.id).status == "queued"
    assert db.pending()[0][0].id == pending.id


def test_clock_rebased_after_normalization(client, demo_video, monkeypatch):
    pid, _ = upload_project(client, demo_video)
    run = ffmpeg.ffmpeg

    def simulate_bad_flush(args, **kw):
        if "-filter_complex" in args:
            i = args.index("-filter_complex") + 1
            # Reproduce a timestamp jump from a buffered normalization tail.
            args[i] = args[i].replace("aresample=48000,asettb",
                                      "aresample=48000,asetpts='PTS+gte(T,5)*0.088/TB',asettb")
        return run(args, **kw)

    monkeypatch.setattr(ffmpeg, "ffmpeg", simulate_bad_flush)
    job, record = jobs.manager.submit_render(pid, "clean", "final", "mp4")
    assert jobs.manager.wait(job.id, 30).status == "done"
    qc = db.get_render(pid, record.id).qc
    assert next(c.status for c in qc.checks if c.id == "audio_clock") == "pass"
