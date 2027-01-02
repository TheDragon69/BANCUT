"""Windows release entry point. Run Publish.bat --check for an offline preview."""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from scripts.release_guard import (DIST, MANIFEST, approved_paths, check_identity, check_tree,
                                   inspect_bytes, verify_commit)
from scripts.release_info import REPO, URL, Release, app_version, parse_info, prepare

ROOT = Path(__file__).resolve().parents[1]
APP = "app/__init__.py"


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], encoding="utf-8").rstrip("\n")


def new_sources() -> list[str]:
    names = git("ls-files", "--others", "--exclude-standard", "-z").strip("\0").split("\0")
    approved = set(Path(MANIFEST).read_text(encoding="utf-8").splitlines())
    sources = []
    for name in filter(None, names):
        if (name not in approved and not DIST.fullmatch(name)) or Path(name).is_symlink():
            raise ValueError(f"Unexpected new file {name}. Review the release file list.")
        sources.append(name)
    return sources


def check_worktree() -> set[str]:
    for role in ("GIT_AUTHOR_IDENT", "GIT_COMMITTER_IDENT"):
        check_identity(git("var", role))
    names = set(filter(None, git("ls-files", "--cached", "--others", "--exclude-standard", "-z").split("\0")))
    paths = {name for name in names if Path(name).exists() or Path(name).is_symlink()}
    approved_paths(Path(MANIFEST).read_text(encoding="utf-8"), paths)
    for name in paths:
        path = Path(name)
        if path.is_symlink() or not path.is_file() or path.resolve() != Path.cwd() / path:
            raise ValueError("Unexpected link or non-file in the release tree.")
        if path.stat().st_size > 5 * 1024 * 1024:
            raise ValueError("Unexpected large release file.")
        inspect_bytes(name, path.read_bytes())
    return paths


def preflight(release: Release, offline: bool) -> bool:
    check_worktree()
    if git("branch", "--show-current") != "main":
        raise ValueError("Publish from main only.")
    for option in ([], ["--push"]):
        remote = git("remote", "get-url", *option, "--all", "origin")
        if remote.removesuffix(".git") not in {URL, f"git@github.com:{REPO}"}:
            raise ValueError(f"Expected a single origin for {REPO}.")
    if git("diff", "--cached", "--name-only"):
        raise ValueError("Review and unstage existing staged changes first. Your index was left intact.")
    if not offline:
        git("fetch", "--tags", "origin", "main")
    if git("tag", "--list", release.tag):
        raise ValueError(f"{release.tag} already exists. Published tags are never replaced.")
    head = git("rev-parse", "HEAD")
    upstream = git("rev-parse", "origin/main")
    candidate = git("log", "-1", "--format=%B") == release.subject
    edits = bool(git("status", "--porcelain"))
    if head != upstream:
        if candidate and not edits and git("log", "-1", "--format=%P") == upstream:
            verify_commit(head)
            return True
        raise ValueError("Local HEAD and origin/main differ. Sync or review unpushed commits first.")
    old = app_version(git("show", f"HEAD:{APP}"))
    # A failed hosted build leaves the candidate on main without a tag.
    # Publish a correction on top of it, preserving the owner's version.
    if release.version == old and candidate:
        if not edits:
            raise ValueError(f"No changes since the last push. Check the build or retry it at {URL}/actions.")
    elif tuple(map(int, release.version.split("."))) <= tuple(map(int, old.split("."))):
        raise ValueError(f"Choose a version newer than {old}. For an existing push check {URL}/actions.")
    new_sources()
    return False


def check_build(work: Path):
    bash = Path(shutil.which("git") or "git").resolve().parents[1] / "bin/bash.exe"
    for script in ("scripts/start-linux.sh", "packaging/build-linux.sh"):
        subprocess.run([bash, "-n", script], check=True)
    subprocess.run(["npm.cmd", "--prefix", "web", "ci", "--ignore-scripts"], check=True)
    subprocess.run(["npm.cmd", "--prefix", "web", "run", "build"], check=True)
    subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                    "-File", r".\scripts\build-windows.ps1"], check=True)
    env = dict(os.environ, BANCUT_DESKTOP_SMOKE="1", BANCUT_DATA_DIR=str(work / "data"))
    subprocess.run([str(ROOT / "BANCUT.exe")], env=env, check=True, timeout=180)
    subprocess.run([sys.executable, "-m", "pytest", "-q"], check=True)
    subprocess.run([sys.executable, "scripts/smoke.py"], check=True)


def commit(release: Release, files: dict[str, str], work: Path):
    for name, content in files.items():
        Path(name).write_text(content, encoding="utf-8", newline="\n")
    check_build(work)
    if parse_info(Path("info.md").read_text(encoding="utf-8-sig")) != release:
        raise ValueError("info.md changed during the build. Review it and retry.")
    if git("diff", "--cached", "--name-only"):
        raise ValueError("The index changed during the build. Review it before retrying.")
    check_worktree()
    sources = new_sources()
    message = work / "commit.txt"
    message.write_text(release.subject + "\n", encoding="utf-8")
    try:
        git("add", "--update", "--", ".")
        if sources:
            git("add", "--", *sources)
        check_tree(git("write-tree"))
        print(git("diff", "--cached", "--stat"))
        subprocess.run(["git", "diff", "--cached", "--check"], check=True)
        subprocess.run(["git", "commit", "-F", message], check=True)
    except (ValueError, OSError, subprocess.SubprocessError):
        git("restore", "--staged", "--", ".")
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    preview = parser.add_mutually_exclusive_group()
    preview.add_argument("--check", action="store_true", help="validate and preview without writing or pushing")
    preview.add_argument("--files", action="store_true", help="list public source paths before any version or build edits")
    args = parser.parse_args()
    os.chdir(ROOT)
    if args.files:
        paths = check_worktree()
        print(f"Public source snapshot before building ({len(paths)} files, including unchanged files):")
        print(*sorted(paths), sep="\n")
        print("Preview only. No build, commit or push.")
        return
    release = parse_info(Path("info.md").read_text(encoding="utf-8-sig"))
    retry = preflight(release, args.check)
    print(f"BANCUT {release.version}\n\n{release.notes}\n", flush=True)
    files = prepare(release, ROOT)
    if args.check:
        print(git("status", "--short"))
        print("Preview only. No build, commit or push.")
        return
    if not retry:
        with tempfile.TemporaryDirectory(prefix="bancut-release-") as work:
            commit(release, files, Path(work))
    sha = git("rev-parse", "HEAD")
    if git("log", "-1", "--format=%B") != release.subject:
        raise ValueError("Unexpected release commit message. Review git log before pushing.")
    if git("log", "-1", "--format=%P") != git("rev-parse", "origin/main"):
        raise ValueError("Expected exactly one release commit on top of origin/main.")
    verify_commit(sha)
    subprocess.run(["git", "push", "--no-follow-tags", "origin", f"{sha}:refs/heads/main"], check=True)
    if git("ls-remote", "origin", "refs/heads/main").split()[0] != sha:
        raise ValueError("Could not verify the pushed revision. Check GitHub.")
    print(f"Pushed {sha}. GitHub Actions will publish after both builds pass.\n"
          f"Check progress and any errors at {URL}/actions\nRelease page: {URL}/releases/tag/{release.tag}")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        sys.exit(f"Stopped: {error}")
