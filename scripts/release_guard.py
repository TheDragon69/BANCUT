"""Verify the exact public tree and distribution contents without printing secrets."""
from __future__ import annotations

import argparse
import re
import subprocess
import zipfile
from pathlib import Path

MANIFEST = "scripts/release-files.txt"
LOCAL_ONLY = {".gitignore", ".gitattributes", "agents.md", "bancut.exe", "info.md",
              "master.md", "publish.bat", "publish.md"}
WORKFLOW = ".github/workflows/packages.yml"
DIST = re.compile(r"web/dist/assets/index-[a-zA-Z0-9_-]+\.(css|js)")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PRIVATE = re.compile(
    r"(?i)(?:\b[A-Z]:[\\/]+(?:Users|Documents and Settings|ALL)[\\/]|/(?:Users|home)/[\w.-]+/|"
    r"-----BEGIN (?:[\w ]+ )?PRIVATE KEY-----|"
    r"(?:github_pat_|gh[pousr]_|hf_|sk-(?:proj-)?)[a-z0-9_-]{24,}|AKIA[A-Z0-9]{16}|"
    r"https?://[^\s/:]+:[^\s/]+@|"
    r"(?m:^\s*(?:export[ \t]+)?[\w-]*(?:api[_-]?key|password|access[_-]?token|client[_-]?secret|api[_-]?token)"
    r"[ \t]*[:=][ \t]*[a-z0-9_+./=-]{8,}[ \t]*(?:#.*)?\r?$)|"
    r"""(?:api[_-]?key|password|access[_-]?token|client[_-]?secret)["']?\s*[:=]\s*["'][^"'$\s]{8,}["'])"""
)
PRIVATE_NAME = re.compile(r"(?i)(?:^|/)(?:\.env|data/|\.bancut/|.*(?:credential|secret|token\.json))")


def inspect_bytes(name, data):
    if len(data) > 5 * 1024 * 1024 or PRIVATE_NAME.search(name):
        raise ValueError(f"Unexpected public file: {name}")
    if name.endswith((".exe", ".ico")):
        text = "\n".join((data.decode("latin1"), data.decode("utf-16-le", errors="ignore"),
                          data[1:].decode("utf-16-le", errors="ignore")))
    else:
        text = data.decode("utf-8-sig")
        if "\0" in text:
            raise ValueError(f"Unexpected binary content: {name}")
    for match in EMAIL.finditer(text):
        if match[0] != "git@github.com" and not match[0].endswith("@users.noreply.github.com"):
            raise ValueError(f"Review the email address in {name}.")
    if PRIVATE.search(text):
        raise ValueError(f"Possible private path or credential in {name}.")


def check_identity(identity):
    if not re.fullmatch(r"TheDragon69 <161819702\+TheDragon69@users\.noreply\.github\.com>(?: \d+ [+-]\d{4})?",
                        identity.strip()):
        raise ValueError("Set the repository author and committer to the owner's GitHub noreply identity.")


def approved_paths(manifest, names):
    # Protect local files even in a fresh checkout without the owner's ignore file.
    forbidden = sorted(name for name in names if name.casefold() in LOCAL_ONLY or (
        name.casefold().startswith(".github/workflows/") and name != WORKFLOW))
    if forbidden:
        raise ValueError(f"Local-only files cannot be published: {forbidden}")
    # git add --update includes tracked files even after an ignore rule is
    # added. Check every candidate with Git's own rules, including negations.
    result = subprocess.run(
        ["git", "check-ignore", "--no-index", "--stdin", "-z"],
        input=b"".join(name.encode("utf-8") + b"\0" for name in sorted(names)),
        stdout=subprocess.PIPE,
    )
    if result.returncode not in (0, 1):
        raise ValueError("Git could not check the release paths against ignore rules.")
    if result.returncode == 0:
        ignored = result.stdout.decode("utf-8").rstrip("\0").split("\0")
        raise ValueError(f"Git ignore rules match public files: {ignored}. "
                         "Review tracked files and the release list before publishing.")
    expected = set(manifest.splitlines())
    bundle = [p for p in names if DIST.fullmatch(p)]
    if sorted(Path(p).suffix for p in bundle) != [".css", ".js"]:
        raise ValueError("Expected one generated JavaScript and one CSS bundle.")
    delta = (expected | set(bundle)) ^ set(names)
    if delta:
        raise ValueError(f"Review {MANIFEST} before changing the public file list: {sorted(delta)}")


def check_tree(tree):
    """Scan blobs selected by Git, including tracked edits, notes and generated files."""
    entries = subprocess.check_output(["git", "ls-tree", "-r", "-z", tree]).split(b"\0")
    files = {}
    for entry in filter(None, entries):
        meta, name = entry.split(b"\t", 1)
        mode, kind, oid = meta.split()
        if kind != b"blob" or mode not in {b"100644", b"100755"}:
            raise ValueError("Links and submodules are not allowed in a release.")
        files[name.decode()] = oid
    with subprocess.Popen(["git", "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as reader:
        manifest = ""
        for name, oid in files.items():
            reader.stdin.write(oid + b"\n")
            reader.stdin.flush()
            size = int(reader.stdout.readline().split()[2])
            if size > 5 * 1024 * 1024:
                raise ValueError(f"Unexpected large file: {name}")
            data = reader.stdout.read(size)
            if reader.stdout.read(1) != b"\n":
                raise ValueError("Could not verify Git content.")
            inspect_bytes(name, data)
            if name == MANIFEST:
                manifest = data.decode()
    if reader.returncode:
        raise ValueError("Git object verification failed.")
    approved_paths(manifest, files)


def verify_commit(sha):
    identities = subprocess.check_output(
        ["git", "log", "-1", "--format=%an <%ae>%n%cn <%ce>", sha], encoding="utf-8").splitlines()
    if len(identities) != 2:
        raise ValueError("Missing Git identities.")
    for identity in identities:
        check_identity(identity)
    check_tree(sha)


def package_files(platform):
    paths = Path(MANIFEST).read_text(encoding="utf-8").splitlines()
    files = {p for p in paths if p.startswith("app/")}
    files.update({"requirements.txt", "README.md", "README.ru.md", "web/dist/index.html",
                  "scripts/__init__.py", "scripts/launch.py", "scripts/window.py", "scripts/bancut.ico"})
    files.update(p.as_posix() for p in Path("web/dist/assets").iterdir() if DIST.fullmatch(p.as_posix()))
    if platform == "windows":
        files.update({"BANCUT.exe", "scripts/start-windows.ps1", "scripts/requirements-cuda.txt"})
    else:
        files.update({"BANCUT", "scripts/start-linux.sh", "scripts/linux_window.py", "scripts/requirements-gtk.txt"})
    return files


def verify_folder(root, platform, installed=False):
    expected = package_files(platform)
    entries = list(root.rglob("*"))
    if any(p.is_symlink() for p in entries):
        raise ValueError("Unexpected link inside package.")
    actual = {p.relative_to(root).as_posix() for p in entries if p.is_file()}
    if installed:
        actual = {p for p in actual if not re.fullmatch(r"unins\d{3}\.(?:exe|dat|msg)", p)}
    if actual != expected:
        raise ValueError(f"Package manifest mismatch: {sorted(actual ^ expected)}")
    for name in expected:
        path = root / name
        if name == "BANCUT":
            if not path.stat().st_size:
                raise ValueError("Empty Linux launcher.")
        elif path.read_bytes() != Path(name).read_bytes():
            raise ValueError(f"Unexpected package content: {name}")


def verify_windows_zip(path):
    with zipfile.ZipFile(path) as archive:
        expected = {"BANCUT/" + p for p in package_files("windows")}
        files = [entry.filename for entry in archive.infolist() if not entry.is_dir()]
        if len(files) != len(expected) or set(files) != expected:
            raise ValueError("Unexpected Windows ZIP file list.")
        for name in files:
            data = archive.read(name)
            if name == "BANCUT/BANCUT.exe":
                if not data.startswith(b"MZ"):
                    raise ValueError("Invalid Windows launcher.")
                inspect_bytes(name, data)
            else:
                original = Path(name.removeprefix("BANCUT/")).read_bytes()
                if data.replace(b"\r\n", b"\n") != original.replace(b"\r\n", b"\n"):
                    raise ValueError(f"Unexpected Windows archive content: {name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--commit")
    parser.add_argument("--folder", type=Path)
    parser.add_argument("--platform", choices=("linux", "windows"))
    parser.add_argument("--installed", action="store_true")
    args = parser.parse_args()
    if args.commit:
        verify_commit(args.commit)
    elif args.folder and args.platform:
        verify_folder(args.folder, args.platform, args.installed)
    else:
        parser.error("Provide --commit or --folder with --platform.")
