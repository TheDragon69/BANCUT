import json

import pytest

from scripts import publish_github
from scripts.publish import ROOT, new_sources
from scripts.release_info import GUIDES, URL, Release, footer, parse_info, prepare


def example():
    return ("Version: 9.8.7\n\n## Что нового\n\n- Поиск работает быстрее.\n\n"
            "## What’s New\n\n- Search is faster.\n\n" + footer("main"))


def test_release_text():
    release = parse_info(example().replace("\n", "\r\n"))
    assert release.subject == "Публикация BANCUT 9.8.7 / Publish BANCUT 9.8.7"
    assert release.notes.splitlines() == [
        "## Что нового в BANCUT 9.8.7", "", "- Поиск работает быстрее.", "",
        "## What’s New", "", "- Search is faster.", "", footer("v9.8.7"),
    ]


@pytest.mark.parametrize("bad", ["", "v1.0.0", "1.2", "01.2.3", "1.2.3 & echo", "1.0.0-beta"])
def test_version_is_required_and_strict(bad):
    with pytest.raises(ValueError):
        parse_info(example().replace("9.8.7", bad))


@pytest.mark.parametrize("bad", ["", "<!-- pending -->", "- One\n- Two", "### Heading"])
def test_incomplete_notes_fail(bad):
    with pytest.raises(ValueError):
        parse_info(example().replace("- Search is faster.", bad))
    with pytest.raises(ValueError):
        parse_info(example() + "\nExtra text")


def test_version_updates_are_repeatable(tmp_path):
    release = parse_info(example())
    first = prepare(release, ROOT)
    for name, body in first.items():
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(body, encoding="utf-8")
    assert prepare(release, tmp_path) == first
    lock = json.loads(first["web/package-lock.json"])
    assert lock["version"] == lock["packages"][""]["version"] == release.version
    assert lock["packages"]["node_modules/react"] == json.loads(
        (ROOT / "web/package-lock.json").read_text(encoding="utf-8"))["packages"]["node_modules/react"]
    assert f"AppVersion={release.version}" in first["packaging/setup.iss"]
    for path in GUIDES:
        assert first[path].count(f"/download/{release.tag}/") == 8
    second = prepare(Release("9.9.0", "- Исправление.", "- Fixed."), tmp_path)
    assert "### Changes in 9.8.7\n\n- Search is faster." in second["README.md"]


def test_new_files(monkeypatch):
    monkeypatch.setattr("scripts.publish.git", lambda *args: "app/access.py\0web/dist/assets/index-a.js\0")
    assert new_sources() == ["app/access.py", "web/dist/assets/index-a.js"]
    for path in ("app/notes.json", "app/credentials.json", "data/input.mp4", ".env", "personal.txt"):
        monkeypatch.setattr("scripts.publish.git", lambda *args: path + "\0")
        with pytest.raises(ValueError):
            new_sources()


def test_retry_hosted_build_only_for_changed_untagged_candidate(monkeypatch):
    from scripts import publish

    release = parse_info(example())
    answers = {
        "branch": "main", "remote": URL, "diff": "", "tag": "", "rev-parse": "same-head",
        "log": release.subject, "status": " M scripts/window.py", "show": '__version__ = "9.8.7"',
    }
    monkeypatch.setattr(publish, "check_worktree", lambda: None)
    monkeypatch.setattr(publish, "new_sources", lambda: [])
    monkeypatch.setattr(publish, "git", lambda command, *args: answers[command])
    assert publish.preflight(release, offline=True) is False  # Build a new commit.
    for key, value, message in (("tag", release.tag, "never replaced"), ("status", "", "No changes"),
                                ("log", "Other commit", "newer"), ("show", '__version__ = "9.8.8"', "newer")):
        previous = answers[key]
        answers[key] = value
        with pytest.raises(ValueError, match=message):
            publish.preflight(release, offline=True)
        answers[key] = previous


def test_github_publish_and_verification(monkeypatch, tmp_path):
    release = parse_info(example())
    for name, body in prepare(release, ROOT).items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    hashes = {name: "sha256:" + str(i) for i, name in enumerate(sorted(release.assets))}
    monkeypatch.setattr(publish_github, "assets_for", lambda _: hashes)
    monkeypatch.setattr(publish_github.subprocess, "check_output", lambda *args: b"[[]]")
    calls = []
    item = {}
    sha = "a" * 40

    def fake_api(path, method="GET", **fields):
        calls.append((path, method))
        if path == "git/tags":
            assert fields["tagger"]["email"].endswith("@users.noreply.github.com")
        if path == "releases":
            item.update(fields, id=1, prerelease=False, assets=[])
        if path == "releases/1":
            item.update(fields)
        return {
            "commits/" + sha: {"commit": {"message": release.subject}},
            "git/ref/heads/main": {"object": {"sha": sha}},
            "git/matching-refs/tags/v9.8.7": [],
            "git/tags": {"sha": "tag"}, "git/refs": {},
            "git/ref/tags/v9.8.7": {"object": {"type": "tag", "sha": "tag"}},
            "git/tags/tag": {"object": {"sha": sha}, "message": release.subject},
            "releases": item, "releases/1": item, "releases/latest": item,
        }[path]

    def upload(cmd, check):
        assert check and item["draft"] and len(cmd[6:]) == 8
        item["assets"] = [
            {"name": name, "digest": digest, "state": "uploaded",
             "browser_download_url": f"{URL}/releases/download/{release.tag}/{name}"}
            for name, digest in hashes.items()
        ]

    monkeypatch.setattr(publish_github, "api", fake_api)
    monkeypatch.setattr(publish_github.subprocess, "run", upload)
    publish_github.publish(release, sha)
    assert calls[-3:] == [("releases/1", "PATCH"), ("releases/1", "GET"), ("releases/latest", "GET")]
    assert not item["draft"] and item["body"] == release.notes
    item["assets"][0]["digest"] = "sha256:wrong"
    with pytest.raises(ValueError, match="SHA-256"):
        publish_github.check_release(item, release, hashes, draft=False)
