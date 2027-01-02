"""Publish only the artifacts of this successful main push, using the Actions token."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path

from scripts.release_guard import verify_commit, verify_windows_zip
from scripts.release_info import GUIDES, REPO, URL, Release, app_version, parse_info, verify_guides


def require(condition, message):
    if not condition:
        raise ValueError(message)


def api(path, method="GET", **fields):
    command = ["gh", "api", f"repos/{REPO}/{path}", "--method", method]
    if fields:
        command.extend(["--input", "-"])
    return json.loads(subprocess.check_output(command, input=json.dumps(fields).encode() if fields else None))


def check_main(sha):
    require(api("git/ref/heads/main")["object"]["sha"] == sha, "main has advanced. Stop publication.")


def ensure_tag(release: Release, sha: str):
    ref = f"refs/tags/{release.tag}"
    refs = api(f"git/matching-refs/tags/{release.tag}")
    if not any(item["ref"] == ref for item in refs):
        tag = api("git/tags", "POST", tag=release.tag, message=release.subject, object=sha, type="commit",
                  tagger={"name": "github-actions[bot]",
                          "email": "41898282+github-actions[bot]@users.noreply.github.com"})
        api("git/refs", "POST", ref=ref, sha=tag["sha"])
    target = api(f"git/ref/tags/{release.tag}")["object"]
    require(target["type"] == "tag", "Expected an annotated tag.")
    tag = api("git/tags/" + target["sha"])
    require(tag["object"]["sha"] == sha and tag["message"].strip() == release.subject,
            "Tag does not match the verified commit. Never move a release tag.")


def assets_for(release: Release) -> dict[str, str]:
    out = Path("out")
    require({path.name for path in out.iterdir()} == release.assets, "Expected exactly eight packages.")
    verify_windows_zip(out / f"BANCUT-{release.version}-Windows-x64.zip")
    hashes = {}
    for name in sorted(release.assets):
        with (out / name).open("rb") as stream:
            hashes[name] = "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest()
    return hashes


def check_release(item, release, hashes, *, draft, allow_missing=False):
    require(item["tag_name"] == release.tag and item["name"] == f"BANCUT {release.version}"
            and item["draft"] == draft and not item["prerelease"]
            and item["body"].replace("\r\n", "\n").strip() == release.notes,
            "Unexpected release title, notes or status.")
    missing = set(hashes)
    for asset in item["assets"]:
        name = asset["name"]
        require(name in missing and asset["state"] == "uploaded", f"Unexpected asset {name}")
        digest = asset.get("digest")
        if not digest:
            data = subprocess.check_output(["gh", "api", "-H", "Accept: application/octet-stream",
                                            f"repos/{REPO}/releases/assets/{asset['id']}"])
            digest = "sha256:" + hashlib.sha256(data).hexdigest()
        require(digest == hashes[name], f"SHA-256 mismatch for {name}")
        if not draft:
            require(asset["browser_download_url"] == f"{URL}/releases/download/{release.tag}/{name}",
                    f"Wrong download link for {name}")
        missing.remove(name)
    require(allow_missing or not missing, f"Missing packages: {sorted(missing)}")
    return missing


def publish(release: Release, sha: str):
    require(api(f"commits/{sha}")["commit"]["message"].strip() == release.subject,
            "GitHub commit message does not match info.md.")
    require(app_version(Path("app/__init__.py").read_text(encoding="utf-8")) == release.version,
            "Wrong app version.")
    verify_guides({path: Path(path).read_text(encoding="utf-8") for path in GUIDES}, release)
    hashes = assets_for(release)
    check_main(sha)
    pages = json.loads(subprocess.check_output(
        ["gh", "api", f"repos/{REPO}/releases?per_page=100", "--paginate", "--slurp"]))
    existing = [item for page in pages for item in page if item["tag_name"] == release.tag]
    require(len(existing) <= 1, "Conflicting releases for this tag.")
    if existing:
        item = existing[0]
        missing = check_release(item, release, hashes, draft=True, allow_missing=True)
    ensure_tag(release, sha)
    if not existing:
        item = api("releases", "POST", tag_name=release.tag, target_commitish=sha,
                   name=f"BANCUT {release.version}", body=release.notes, draft=True)
        missing = set(hashes)
    if missing:
        subprocess.run(["gh", "release", "upload", release.tag, "--repo", REPO,
                        *(f"out/{name}" for name in sorted(missing))], check=True)
    path = f"releases/{item['id']}"
    check_release(api(path), release, hashes, draft=True)
    check_main(sha)
    api(path, "PATCH", draft=False, make_latest="true")
    check_release(api(path), release, hashes, draft=False)
    require(api("releases/latest")["tag_name"] == release.tag, "Check latest release status.")
    print(f"Verified {URL}/releases/tag/{release.tag} and all eight downloads.")


if __name__ == "__main__":
    require(os.environ.get("GITHUB_REPOSITORY") == REPO and os.environ.get("GITHUB_EVENT_NAME") == "push"
            and os.environ.get("GITHUB_REF") == "refs/heads/main", "Run only in the main push workflow.")
    verify_commit(os.environ["GITHUB_SHA"])
    publish(parse_info(Path("info.md").read_text(encoding="utf-8-sig")), os.environ["GITHUB_SHA"])
