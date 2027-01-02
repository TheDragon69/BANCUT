"""Shared release format for the Windows publisher and GitHub Actions."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

REPO = "TheDragon69/BANCUT"
URL = f"https://github.com/{REPO}"
VERSION = r"(?:0|[1-9]\d*)(?:\.(?:0|[1-9]\d*)){2}"
GUIDES = ("README.ru.md", "README.md")


def footer(ref: str) -> str:
    base = f"{URL}/blob/{ref}"
    return f"[Русская инструкция]({base}/README.ru.md) | [English guide]({base}/README.md)"


@dataclass(frozen=True)
class Release:
    version: str
    ru: str
    en: str

    @property
    def tag(self):
        return "v" + self.version

    @property
    def subject(self):
        return f"Публикация BANCUT {self.version} / Publish BANCUT {self.version}"

    @property
    def notes(self):
        return (f"## Что нового в BANCUT {self.version}\n\n{self.ru}\n\n"
                f"## What’s New\n\n{self.en}\n\n{footer(self.tag)}")

    @property
    def assets(self):
        base = f"BANCUT-{self.version}"
        return {
            f"{base}-Windows-x64-Setup.exe", f"{base}-Windows-x64.zip",
            *(f"{base}-Linux{arch}.{ext}" for arch in ("", "-arm64") for ext in ("zip", "tar.gz")),
            *(f"bancut_{self.version}-1_{arch}.deb" for arch in ("amd64", "arm64")),
        }


def parse_info(text: str) -> Release:
    lines = [s.strip() for s in text.splitlines() if s.strip()]
    match = re.fullmatch(rf"Version:\s*({VERSION})", lines[0] if lines else "", re.ASCII)
    if not match:
        raise ValueError("Set Version: X.Y.Z on the first line of info.md (numbers only, no v).")
    if lines[-1] != footer("main"):
        raise ValueError("Restore the two guide links on the last line of info.md.")
    lines = [s for s in lines[1:-1] if not re.fullmatch(r"<!--.*-->", s)]
    if not lines or lines[0] != "## Что нового" or "## What’s New" not in lines:
        raise ValueError("Restore the Russian and English headings in info.md.")
    split = lines.index("## What’s New")
    ru, en = lines[1:split], lines[split + 1:]
    if not ru or len(ru) != len(en) or any(
        not line.startswith("- ") or not re.search(pattern, line)
        for group, pattern in ((ru, "[а-яА-ЯёЁ]"), (en, "[a-zA-Z]")) for line in group
    ):
        raise ValueError("Add matching '- ' bullets in Russian and English to info.md.")
    return Release(match[1], "\n".join(ru), "\n".join(en))


def app_version(source: str) -> str:
    match = re.search(rf'^__version__ = "({VERSION})"$', source, re.MULTILINE)
    if not match:
        raise ValueError("Cannot read app/__init__.py version.")
    return match[1]


def verify_guides(files: dict[str, str], release: Release):
    for name in GUIDES:
        urls = re.findall(r"https://github.com/TheDragon69/BANCUT/releases/download/[^)]+", files[name])
        expected = {f"{URL}/releases/download/{release.tag}/{asset}" for asset in release.assets}
        if set(urls) != expected or f"{URL}/releases/tag/{release.tag}" not in files[name]:
            raise ValueError(f"Check release and download links in {name}.")


def published_notes(files: dict[str, str]) -> Release:
    """Reconstruct only the release bullets already printed in the public guides."""
    version = app_version(files["app/__init__.py"])
    sections = []
    for path, heading in zip(GUIDES, ("Что нового в", "What’s new in")):
        marker = f"### {heading} {version}"
        lines = files[path].splitlines()
        if lines.count(marker) != 1:
            raise ValueError(f"Expected a single {version} release section in {path}.")
        bullets = []
        for line in lines[lines.index(marker) + 1:]:
            if line.startswith("##"):
                break
            if line.strip():
                bullets.append(line)
        sections.append("\n".join(bullets))
    return parse_info(f"Version: {version}\n## Что нового\n{sections[0]}\n"
                      f"## What’s New\n{sections[1]}\n{footer('main')}")


def prepare(release: Release, root: Path) -> dict[str, str]:
    """Plan all edits before writing. Retain historical versions and dependency pins."""
    files = {path: (root / path).read_text(encoding="utf-8") for path in (
        "app/__init__.py", "web/package.json", "web/package-lock.json", "web/index.html",
        "packaging/setup.iss", *GUIDES,
    )}
    old = app_version(files["app/__init__.py"])
    new = release.version
    files["app/__init__.py"] = files["app/__init__.py"].replace(
        f'__version__ = "{old}"', f'__version__ = "{new}"')
    for path in ("web/package.json", "web/package-lock.json"):
        data = json.loads(files[path])
        data["version"] = new
        if path.endswith("lock.json"):
            data["packages"][""]["version"] = new
        files[path] = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    for template in ("AppVersion={}", "OutputBaseFilename=BANCUT-{}-Windows-x64-Setup"):
        iss = files["packaging/setup.iss"]
        if template.format(old) not in iss.splitlines():
            raise ValueError("Unexpected version in packaging/setup.iss.")
        files["packaging/setup.iss"] = iss.replace(template.format(old), template.format(new))

    for path, heading, previous, downloads, bullets in (
        (GUIDES[0], "Что нового в", "Изменения в", "Скачать", release.ru),
        (GUIDES[1], "What’s new in", "Changes in", "Download", release.en),
    ):
        intro, history = files[path].split(f"### {heading} {old}\n", 1)
        history, rest = history.split(f"## {downloads} v{old}\n", 1)
        downloads_text, rest = rest.split("\n## ", 1)
        if old == new:  # Retry after an interrupted build.
            history = history[history.index(f"### {previous} "):]
        else:
            history = f"### {previous} {old}\n" + history
        files[path] = (intro.replace(old, new) + f"### {heading} {new}\n\n{bullets}\n\n"
                       + history + f"## {downloads} v{new}\n"
                       + downloads_text.replace(old, new) + "\n## " + rest)
    verify_guides(files, release)
    if published_notes(files) != release:
        raise ValueError("The generated guide sections differ from the approved release notes.")
    if not (root / "MASTER.md").is_file():
        return files
    master = (root / "MASTER.md").read_text(encoding="utf-8").splitlines(keepends=True)
    if f"[Release v{old}]" not in master[2] or f"for BANCUT v{old}." not in master[4]:
        raise ValueError("Check the current release and review date at the top of MASTER.md.")
    master[2] = master[2].replace(f"v{old}", release.tag)
    master[4] = re.sub(r"Reviewed \d{4}-\d\d-\d\d", f"Reviewed {date.today()}", master[4]).replace(
        f"v{old}", release.tag)
    if old != new:
        row = next(i for i, line in enumerate(master) if line.startswith("| 20") and
                   i > master.index("## Change history\n"))
        master.insert(row, f"| {date.today()} | [{release.tag} candidate]({URL}/releases/tag/{release.tag}) "
                      f"| See [changes](README.md) and [package checks]({URL}/actions/workflows/packages.yml). |\n")
    files["MASTER.md"] = "".join(master)
    return files
