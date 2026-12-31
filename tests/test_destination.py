"""Local Save As must finish before the render starts."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config, db, destination, ffmpeg, main
from helpers import upload_project, wait_job


@pytest.fixture
def local_client():
    with TestClient(main.app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000)) as client:
        yield client


def test_cancel_invalid_or_remote_dialog_never_queues(local_client, demo_video, monkeypatch, tmp_path):
    pid, _ = upload_project(local_client, demo_video, mode="clean")
    url = f"/api/projects/{pid}/render"
    body = {"choose_destination": True, "ui_language": "ru"}
    calls = []

    def cancel(title, ext, language):
        calls.append((title, ext, language))
        return None

    monkeypatch.setattr(destination, "choose_video", cancel)
    assert local_client.post(url, json=body, headers={"Origin": "https://example.com"}).status_code == 403
    assert local_client.post(url, json={**body, "container": "webm"}).status_code == 422
    assert not calls
    assert local_client.post(url, json=body).status_code == 204
    assert calls == [("Demo clip", "mp4", "ru")]
    for invalid in [tmp_path / "clip.mov", config.PROJECTS_DIR / pid / "source.mp4"]:
        monkeypatch.setattr(destination, "choose_video", lambda *_: invalid)
        assert local_client.post(url, json=body).status_code == 422
    assert db.get_project(pid).renders == []
    assert not any(job.type == "render" for job in db.list_jobs(pid))


def test_video_renders_in_selected_folder_and_survives_project_deletion(
    local_client, demo_video, tmp_path, monkeypatch,
):
    pid, _ = upload_project(local_client, demo_video, mode="clean")
    export = tmp_path / "Мой ролик.mov"
    export.write_bytes(b"previous")
    calls = []
    encode = ffmpeg.ffmpeg

    def choose(title, ext, language):
        assert not db.get_project(pid).renders
        assert ext == "mov"
        calls.append("choose")
        return export

    def inspect_output(args, **kwargs):
        if "-filter_complex" in args:
            assert export.read_bytes() == b"previous"
            assert any(Path(arg).parent == tmp_path and arg.endswith(".mov") for arg in args)
            calls.append("encode")
        return encode(args, **kwargs)

    monkeypatch.setattr(destination, "choose_video", choose)
    monkeypatch.setattr(ffmpeg, "ffmpeg", inspect_output)
    response = local_client.post(f"/api/projects/{pid}/render", json={"container": "mov", "choose_destination": True})
    assert response.status_code == 202, response.text
    result = response.json()
    assert result["render"]["export_filename"] == export.name
    job = wait_job(local_client, result["job"]["id"])
    assert job["status"] == "done", job
    assert calls == ["choose", "encode"]
    assert list(tmp_path.iterdir()) == [export]
    record = db.get_project(pid).renders[0]
    assert record.outputs.video is None
    assert record.outputs.srt and record.outputs.qc_json
    assert local_client.get(f"/api/projects/{pid}/renders/{record.id}/download/video").status_code == 404
    assert local_client.delete(f"/api/projects/{pid}").status_code == 204
    assert ffmpeg.probe_media(export).duration == pytest.approx(8.0, abs=0.15)


def test_failed_render_preserves_previous_video(local_client, demo_video, tmp_path, monkeypatch):
    pid, _ = upload_project(local_client, demo_video, mode="clean")
    export = tmp_path / "last.mp4"
    export.write_bytes(b"previous")
    monkeypatch.setattr(destination, "choose_video", lambda *_: export)

    def fail(*args, **kwargs):
        raise RuntimeError("Simulated encoder failure")

    monkeypatch.setattr(ffmpeg, "ffmpeg", fail)
    response = local_client.post(f"/api/projects/{pid}/render", json={"choose_destination": True})
    job = wait_job(local_client, response.json()["job"]["id"])
    assert job["status"] == "failed"
    assert export.read_bytes() == b"previous"
    assert list(tmp_path.iterdir()) == [export]


def test_do_not_overwrite_new_file_at_destination(tmp_path):
    path = tmp_path / "new.mp4"
    target = destination.Destination.selected(path, "mp4", config.PROJECTS_DIR)
    temp = target.temporary_video()
    path.write_bytes(b"another export")
    with pytest.raises(FileExistsError):
        target.publish(temp)
    assert path.read_bytes() == b"another export"


def test_nvenc_failure_keeps_original_destination(local_client, demo_video, monkeypatch, tmp_path):
    pid, _ = upload_project(local_client, demo_video, mode="clean")
    export = tmp_path / "previous.mp4"
    export.write_bytes(b"untouched")
    monkeypatch.setattr(destination, "choose_video", lambda *_: export)

    def unavailable(args, **kwargs):
        assert "h264_nvenc" in args
        raise ffmpeg.FFmpegError("No compatible device")

    monkeypatch.setattr(ffmpeg, "ffmpeg", unavailable)
    url = f"/api/projects/{pid}/render"
    body = {"video_encoder": "h264_nvenc", "choose_destination": True}
    assert local_client.post(url, json={**body, "container": "webm"}).status_code == 422
    assert not db.get_project(pid).renders
    result = local_client.post(url, json=body).json()
    job = wait_job(local_client, result["job"]["id"])
    assert job["status"] == "failed" and "NVENC" in job["error"]
    assert list(tmp_path.iterdir()) == [export] and export.read_bytes() == b"untouched"
