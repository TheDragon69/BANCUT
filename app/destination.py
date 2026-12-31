"""Native video dialogs and safe publication of a local studio export."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path


def choose_video(title: str, extension: str, language: str) -> Path | None:
    # Tk owns the main thread of its own process. FastAPI runs sync routes
    # on worker threads and the render continues if the browser is closed.
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", title).strip()[:120] or "BANCUT"
    result = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), f"{name}_clean.{extension}", extension, language],
        capture_output=True, check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    selected = json.loads(result.stdout)
    return Path(selected) if selected else None


def choose_source(language: str) -> Path | None:
    # The Tk subprocess runs this file as a standalone script. Pass it the
    # same extensions that the service accepts for imports and relinks.
    from .config import ALLOWED_VIDEO_EXT

    patterns = [f"*{ext}" for ext in sorted(ALLOWED_VIDEO_EXT)]
    if sys.platform == "linux":
        # Tk uses case-sensitive globbing on Linux.
        patterns = [re.sub("[a-z]", lambda m: f"[{m[0]}{m[0].upper()}]", p) for p in patterns]
    result = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), "", "", language, *patterns],
        capture_output=True, check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    selected = json.loads(result.stdout)
    return Path(selected) if selected else None


def _dialog(name: str, extension: str, language: str, *source_patterns: str) -> str:
    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    root.withdraw()
    try:
        root.attributes("-topmost", True)
        if not extension:
            return filedialog.askopenfilename(
                parent=root, title="BANCUT — Выберите видео" if language == "ru" else "BANCUT — Choose video",
                filetypes=[("Видеофайлы" if language == "ru" else "Video files", source_patterns)],
            )
        return filedialog.asksaveasfilename(
            parent=root,
            title="BANCUT — Сохранить видео как" if language == "ru" else "BANCUT — Save video as",
            initialfile=name,
            defaultextension=f".{extension}",
            filetypes=[(extension.upper(), f"*.{extension}")],
            confirmoverwrite=True,
        )
    finally:
        root.destroy()


def _identity(path: Path) -> tuple[int, int, int, int] | None:
    try:
        stat = path.lstat()
    except FileNotFoundError:
        return None
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns


@dataclass(frozen=True)
class Destination:
    path: Path
    original: tuple[int, int, int, int] | None

    @classmethod
    def selected(cls, path: Path, extension: str, projects_dir: Path) -> Destination:
        if not path.is_absolute() or path.suffix.lower() != f".{extension}":
            raise ValueError(f"Choose a filename ending in .{extension}.")
        path = path.parent.resolve(strict=True) / path.name
        if path.is_relative_to(projects_dir.resolve()):
            raise ValueError("Choose a folder outside BANCUT's project storage.")
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError("Choose a regular video file.")
        return cls(path, _identity(path))

    def temporary_video(self) -> Path:
        # Keep the container suffix for FFmpeg. Never truncate the selected
        # file until the new video and its quality checks are complete.
        with tempfile.NamedTemporaryFile(
            dir=self.path.parent, prefix=".bancut-", suffix=self.path.suffix, delete=False,
        ) as file:
            return Path(file.name)

    def publish(self, temporary: Path) -> None:
        if _identity(self.path) != self.original:
            raise FileExistsError("The destination changed during rendering. Choose a new filename.")
        temporary.replace(self.path)


if __name__ == "__main__":
    print(json.dumps(_dialog(*sys.argv[1:])))
