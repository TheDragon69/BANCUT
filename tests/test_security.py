"""Regression checks with a temporary library and synthetic media only."""
import json
import shutil
import zipfile

import pytest
from fastapi.testclient import TestClient

from app import access, config, destination, ffmpeg, jobs, main
from helpers import upload_project, wait_job
from scripts import release_guard as guard

BASE = "http://127.0.0.1:8000"


def local():
    return TestClient(main.app, base_url=BASE, client=("127.0.0.1", 50000))


def test_desktop_session_scope_and_rotation(monkeypatch):
    with local() as c:
        old = main.app.state.session.headers()
        assert c.get("/connect").status_code == 200
        assert c.get("/api/openapi.json").status_code == 401
        assert c.post("/api/session").status_code == 401
        assert c.get("/api/projects").status_code == 401
        assert c.delete("/api/cache-and-projects").status_code == 401
        assert c.post("/api/projects", content=b"").status_code == 401
        assert c.get("/api/projects/p_x/source", headers={"range": "bytes=0-1"}).status_code == 401
        assert c.get("/api/projects/p_x/transcript").status_code == 401
        auth = c.post("/api/session", headers=old)
        assert auth.status_code == 204
        assert "httponly" in auth.headers["set-cookie"].lower()
        assert "samesite=strict" in auth.headers["set-cookie"].lower()
        ok = c.get("/api/projects", headers={"Sec-Fetch-Site": "same-origin"})
        assert ok.status_code == 200
        assert ok.headers["cache-control"] == "no-store"
        assert ok.headers["x-frame-options"] == "DENY"
        assert "access-control-allow-origin" not in ok.headers
        monkeypatch.setitem(main.app.state._state, "session", access.Session())
        assert c.get("/api/projects").status_code == 401
        assert c.get("/api/projects", headers=old).status_code == 401


@pytest.mark.parametrize("headers", [
    {"origin": "null"}, {"origin": "https://example.org"},
    {"origin": "http://127.0.0.1:8001"}, {"host": "example.org:8000"},
    {"host": "127.0.0.1:9000"}, {"sec-fetch-site": "cross-site"},
])
def test_local_boundary_applies_before_reads_or_writes(client, headers):
    for method, path in [("GET", "/api/projects"), ("POST", "/api/projects/video"),
                         ("OPTIONS", "/api/projects"), ("POST", "/api/session")]:
        r = client.request(method, path, headers=headers)
        assert r.status_code == 403
        assert "access-control-allow-origin" not in r.headers


def test_credentials_do_not_override_loopback():
    with TestClient(main.app, base_url=BASE, client=("192.0.2.1", 8080)) as c:
        assert c.get("/api/projects", headers=main.app.state.session.headers()).status_code == 403
    with pytest.raises(ValueError):
        access.Session("short")


def test_upload_requires_bounded_multipart_form(client):
    assert client.post("/api/projects", data={"file": "sample"}).status_code == 415
    upload = {"file": ("sample.mp4", b"sample", "video/mp4", {"X-Note": "a" * 65536})}
    # The pinned multipart parser rejects an oversized header as malformed.
    assert client.post("/api/projects", files=upload).status_code == 400
    assert client.get("/api/projects").json() == []


def test_initial_transcript_and_queue_limits(client, monkeypatch):
    monkeypatch.setattr(access, "TRANSCRIPT_LIMIT", 7)
    r = client.post("/api/projects", files={
        "file": ("sample.mp4", b"sample"), "transcript": ("sample.srt", b"abcdefgh")})
    assert r.status_code == 413
    monkeypatch.setattr(jobs.manager, "pending_count", lambda: config.MAX_JOBS)
    assert client.post("/api/projects/link").status_code == 429
    assert not list(config.PROJECTS_DIR.iterdir())
    assert client.get("/api/projects").json() == []


@pytest.mark.parametrize("container", ["mp4", "mov", "webm"])
def test_clean_export_removes_personal_tags(client, demo_video, tmp_path, monkeypatch, container):
    source = tmp_path / ("tagged." + container)
    out = tmp_path / ("result." + container)
    codec = ["-c", "copy"] if container != "webm" else ["-c:v", "libvpx-vp9", "-speed", "8", "-c:a", "libopus"]
    ffmpeg.ffmpeg(["-i", str(demo_video), *codec, "-metadata", "title=FixtureTitle",
                   "-metadata", "artist=FixtureArtist", "-metadata", "comment=FixtureComment",
                   "-metadata", "location=+10.0000+020.0000/", "-metadata:s:v:0", "title=FixtureTrack", str(source)])
    original = json.dumps(ffmpeg.stream_info(source))
    assert "FixtureTitle" in original and "+10.0000" in original
    pid, _ = upload_project(client, source)
    monkeypatch.setattr(destination, "choose_video", lambda *_: out)
    response = client.post(f"/api/projects/{pid}/render", json={
        "variant": "clean", "quality": "final", "container": container,
        "choose_destination": True, "keep_stems": False})
    assert response.status_code == 202, response.text
    assert wait_job(client, response.json()["job"]["id"])["status"] == "done"
    result = json.dumps(ffmpeg.stream_info(out))
    assert "Fixture" not in result and "+10.0000" not in result
    assert json.dumps(ffmpeg.stream_info(source)) == original


def test_public_tree_rejects_personal_content():
    address = b"example" + b"@" + b"example.org"
    for bad in [address, b"private " + b"C:" + b"/Users" + b"/example/video",
                b"ghp_" + b"A" * 36, b"token " + b"-----BEGIN " + b"PRIVATE KEY-----",
                b"BANCUT_API_TOKEN=" + b"A" * 32]:
        with pytest.raises(ValueError):
            guard.inspect_bytes("info.md", bad)
    with pytest.raises(ValueError):
        guard.inspect_bytes("BANCUT.exe", b"x" + address.decode().encode("utf-16-le"))
    with pytest.raises(ValueError):
        guard.check_identity("Owner <" + address.decode() + ">")
    guard.check_identity("TheDragon69 <161819702+TheDragon69@users.noreply.github.com>")


def test_package_manifest_rejects_unexpected_files_and_content(tmp_path, monkeypatch):
    source = tmp_path / "source"
    for name in guard.package_files("windows") | {guard.MANIFEST}:
        dest = source / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if name == "BANCUT.exe":
            dest.write_bytes(b"MZ test launcher")
        else:
            shutil.copyfile(name, dest)
    monkeypatch.chdir(source)
    root = tmp_path / "BANCUT"
    for name in guard.package_files("windows"):
        dest = root / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(name, dest)
    guard.verify_folder(root, "windows")
    archive = tmp_path / "app.zip"
    with zipfile.ZipFile(archive, "w") as z:
        for path in root.rglob("*"):
            if path.is_file():
                z.write(path, path.relative_to(tmp_path))
    guard.verify_windows_zip(archive)
    with zipfile.ZipFile(archive, "a") as z:
        z.writestr("BANCUT/private.txt", "example")
    with pytest.raises(ValueError):
        guard.verify_windows_zip(archive)
    (root / "MASTER.md").write_bytes(b"private")
    with pytest.raises(ValueError):
        guard.verify_folder(root, "windows")
    (root / "MASTER.md").unlink()
    (root / "app/main.py").write_text("changed")
    with pytest.raises(ValueError):
        guard.verify_folder(root, "windows")
