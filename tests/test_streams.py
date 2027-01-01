"""Long-recording regressions using short, deterministic media."""
import threading
import wave
from types import SimpleNamespace

import numpy as np
import pytest

from app import analysis, asr, config, db, ffmpeg, jobs
from app.models import RenderRecord
from helpers import make_project, upload_project, wait_job


def test_restart_reconciles_stale_records():
    record = RenderRecord(id="r_one", status="running", variant="clean", quality="final",
                          container="mp4", created_at=db.now_iso())
    p = make_project(status="rendering", renders=[record])
    db.save_project(p)
    db.save_project(make_project("analysis", status="analyzing"))
    folder = config.PROJECTS_DIR / p.id / "renders" / record.id
    folder.mkdir(parents=True)
    (folder / "mix.wav").touch()
    (folder / "other.wav").touch()
    folder.parent.joinpath("r_done").mkdir()
    (folder.parent / "r_done" / "mix.wav").touch()
    job = jobs.manager._create_job("render", p.id)
    db.init_db()
    db.init_db()
    assert not (folder / "mix.wav").exists()
    assert (folder / "other.wav").exists()
    assert (folder.parent / "r_done" / "mix.wav").exists()
    assert db.get_job(job.id).status == "failed"
    assert db.get_project(p.id).status == "review"
    assert db.get_project(p.id).renders[0].status == "failed"
    assert db.get_project("analysis").status == "failed"


def test_resume_completed_windows_without_duplicates(tmp_path, monkeypatch):
    path = tmp_path / "input.wav"
    with wave.open(str(path), "wb") as w:
        w.setparams((1, 2, 16000, 0, "NONE", ""))
        w.writeframes(bytes(32000 * 6))
    monkeypatch.setattr(asr, "_CHUNK_SECONDS", 2)
    monkeypatch.setattr(asr, "_CONTEXT_SECONDS", 0)
    calls = []

    def recognize(samples, on_device, **options):
        calls.append(options["language"])
        if len(calls) == 2:
            raise RuntimeError("interrupted")
        word = SimpleNamespace(word="test", start=.1, end=.5)
        return [SimpleNamespace(words=[word])], SimpleNamespace(language="en"), "cuda"

    monkeypatch.setattr(asr, "_recognize", recognize)
    folder = tmp_path / "checkpoint"
    with pytest.raises(RuntimeError, match="interrupted"):
        asr.transcribe(str(path), "en", checkpoint=folder)

    reads = []
    read = wave.Wave_read.readframes

    def track_read(reader, frames):
        reads.append(reader.tell())
        return read(reader, frames)

    monkeypatch.setattr(wave.Wave_read, "readframes", track_read)
    metrics = {}
    result = asr.transcribe(str(path), "en", checkpoint=folder, metrics=metrics)
    assert reads == [32000, 64000] and metrics["restored_windows"] == 1
    assert len(calls) == 4
    assert [w["start"] for w in result["words"]] == [.1, 2.1, 4.1]
    reads.clear()
    assert asr.transcribe(str(path), "en", checkpoint=folder, metrics=metrics) == result
    assert not reads and metrics["restored_windows"] == 3 and metrics["attempts"] == 0
    (folder / "2.json").write_text("{", encoding="utf-8")
    repaired = asr.transcribe(str(path), "en", checkpoint=folder)
    assert len(calls) == 5 and repaired == result and reads == [32000]
    reads.clear()
    asr.transcribe(str(path), "ru", checkpoint=folder)
    assert reads == [0, 32000, 64000]
    assert calls[-3:] == ["ru"] * 3


def test_waveform_detail_has_local_peaks(client, demo_video):
    pid, _ = upload_project(client, demo_video, mode="clean")
    route = f"/api/projects/{pid}/waveform"
    assert len(client.get(route).json()) == 480
    peaks = client.get(route + "?start=2&end=3&buckets=100").json()
    assert len(peaks) == 100 and max(peaks) > .5
    assert client.get(route + "?start=4&end=1").status_code == 422


def test_waveform_preserves_full_negative_scale_and_partial_last_peak(tmp_path):
    path = tmp_path / "input.wav"
    samples = np.zeros(160 * 4096 + 3, dtype="<i2")
    samples[0], samples[160], samples[320], samples[-1] = -32768, 32767, -1024, -16384
    with wave.open(str(path), "wb") as w:
        w.setparams((1, 2, 16000, 0, "NONE", ""))
        w.writeframes(samples.tobytes())
    ffmpeg.analysis_waveform(path)
    peaks = np.fromfile(path.with_suffix(".peaks.bin"), dtype="<u2")
    assert len(peaks) == 4097
    assert peaks[:3].tolist() == [32768, 32767, 1024]
    assert not peaks[3:-1].any() and peaks[-1] == 16384


@pytest.mark.parametrize("command", ["pause", "cancel"])
def test_stop_analysis_at_window_boundary(client, demo_video, monkeypatch, command):
    entered, finish = threading.Event(), threading.Event()
    calls = []
    monkeypatch.setattr(asr, "_CHUNK_SECONDS", 4)
    monkeypatch.setattr(asr, "asr_available", lambda: True)

    def recognize(samples, on_device, **opts):
        calls.append(1)
        on_device("cpu")
        entered.set()
        assert finish.wait(10)
        return [], None, "cpu"

    monkeypatch.setattr(asr, "_recognize", recognize)
    body = client.post("/api/projects/video?filename=test.mp4", content=demo_video.read_bytes()).json()
    job = body["job"]["id"]
    pid = body["project"]["id"]
    try:
        assert entered.wait(10)
        running = client.get(f"/api/jobs/{job}").json()
        assert running["message"] == "Transcribing audio"
        assert running["progress"] == pytest.approx(.30)
        assert client.post(f"/api/jobs/{job}/{command}").status_code == 202
    finally:
        finish.set()
    assert jobs.manager.wait(job, 10).status == ("paused" if command == "pause" else "cancelled")
    assert len(calls) == 1
    assert db.get_project(pid).status != "analyzing"
    new = client.post(f"/api/projects/{pid}/analyze").json()["job"]
    assert wait_job(client, new["id"])["status"] == "done"
    total = sum(1 for _ in asr._audio_windows(str(next(config.AUDIO_CACHE_DIR.glob("*.wav")))))
    assert len(calls) == total + (command == "cancel")


def test_gap_keeps_analysis_and_muting_on_video_clock(client, tmp_path):
    src = tmp_path / "gap.mp4"
    ffmpeg.ffmpeg(["-f", "lavfi", "-i", "color=s=160x90:r=5:d=20",
                   "-f", "lavfi", "-i", "aevalsrc='if(between(t,15,16),0.5*sin(2*PI*440*t),0)':s=16000:d=20",
                   "-af", "aselect='not(between(t,4,9))'", "-c:v", "libx264", "-c:a", "aac", str(src)])
    assert ffmpeg.measure_loudness(src)["clock_gap"] is True
    pid, _ = upload_project(client, src, "1\n00:00:14,800 --> 00:00:16,200\nfucking\n", mode="clean")
    a, rate = ffmpeg.read_wav_mono(next(config.AUDIO_CACHE_DIR.glob("*.wav")))
    assert np.argmax(abs(a) > .1) / rate == pytest.approx(15, abs=.05)
    job = client.post(f"/api/projects/{pid}/render", json={}).json()["job"]
    assert wait_job(client, job["id"])["status"] == "done"
    record = db.get_project(pid).renders[0]
    audio, rate = ffmpeg.read_wav_mono(config.PROJECTS_DIR / pid / record.outputs.stem_original)
    assert len(audio) / rate == pytest.approx(20, abs=.05)
    assert max(abs(audio)) < .01
    assert any(c.id == "audio_clock" and c.status == "pass" for c in record.qc.checks)


def test_removed_actions_and_legacy_slots(client, demo_video):
    pid, _ = upload_project(client, demo_video, mode="clean")
    base = f"/api/projects/{pid}"
    p = db.get_project(pid)
    for action in ["bleep", "substitute", "dub", "insert"]:
        assert client.patch(base + "/slots/" + p.slots[0].id, json={"action": action}).status_code == 422
        assert client.patch(base, json={"default_clean_action": action}).status_code == 422
        assert client.post(base + "/slots", json={"action": action, "start": 7, "end": 7.5}).status_code == 422
    legacy = p.model_dump()
    legacy.update(mode="dub", default_clean_action="bleep")
    legacy["slots"][0].update(action="dub", clean_action="substitute", dub_text="bad", clean_text="old")
    legacy["slots"][1].update(action="insert", manual=True)
    converted = type(p).model_validate(legacy)
    assert converted.default_clean_action == "mute"
    assert converted.slots[0].action == converted.slots[0].clean_action == "mute"
    assert converted.slots[1].action == "keep"
    assert client.get("/api/voices").status_code == 404
    assert client.patch(base, json={"tts_provider":"edge"}).status_code == 422


def test_failure_before_export_setup_recovers_project(monkeypatch):
    project = make_project()
    db.save_project(project)

    def fail(*args, **kwargs):
        raise RuntimeError("failed before setup")

    monkeypatch.setattr(jobs.render, "render_project", fail)
    job, _ = jobs.manager.submit_render(project.id, "clean", "final", "mp4")
    assert jobs.manager.wait(job.id, 10).status == "failed"
    saved = db.get_project(project.id)
    assert saved.status == "review"
    assert saved.renders[0].status == "failed"


def test_audio_clock_preserves_late_start(tmp_path):
    src = tmp_path / "late.mkv"
    ffmpeg.ffmpeg(["-f", "lavfi", "-i", "color=s=160x90:r=5:d=4",
                   "-itsoffset", "2", "-f", "lavfi", "-i", "sine=d=2:r=16000",
                   "-c:v", "libx264", "-c:a", "pcm_s16le", str(src)])
    path = ffmpeg.extract_analysis_audio(src, tmp_path / "late.wav")
    audio, rate = ffmpeg.read_wav_mono(path)
    assert np.argmax(abs(audio) > .05) / rate == pytest.approx(2, abs=.01)
    assert len(audio) / rate == pytest.approx(4, abs=.01)


def test_pause_while_waiting_for_shared_recognition():
    def stop():
        raise asr.AnalysisStopped("pause")

    with analysis._cache_lock("shared"):
        with pytest.raises(asr.AnalysisStopped):
            with analysis._wait_for_cache("shared", stop):
                pytest.fail("Should stop before entering the shared cache")


def test_dense_separate_slots_use_one_source(client, tmp_path):
    src = tmp_path / "dense.mp4"
    ffmpeg.ffmpeg(["-f", "lavfi", "-i", "color=s=160x90:r=5:d=60",
                   "-f", "lavfi", "-i", "sine=d=60:r=16000",
                   "-c:v", "libx264", "-c:a", "aac", str(src)])
    transcript = "".join(
        f"{i+1}\n00:00:{i//10:02d},{i%10}00 --> 00:00:{i//10:02d},{i%10}80\nshit\n\n"
        for i in range(600)
    )
    pid, _ = upload_project(client, src, transcript)
    assert len(db.get_project(pid).slots) == 600
    job = client.post(f"/api/projects/{pid}/render", json={}).json()["job"]
    assert wait_job(client, job["id"])["status"] == "done"
    record = db.get_project(pid).renders[0]
    assert len(record.qc.spans) == 600
    assert record.outputs.stem_inserts is None
