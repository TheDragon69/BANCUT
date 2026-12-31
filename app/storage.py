"""Volume-aware working space and read-only linked media."""
import os
import shutil
import threading
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path

from . import config, cache
from .models import Project

MiB = 1 << 20
_lock = threading.Lock()
_reserved = defaultdict(int)


class SpaceError(OSError):
    pass


def source(project: Project) -> Path:
    return config.PROJECTS_DIR / project.id / project.source_path


def identity(path: Path):
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns


def available(project: Project) -> bool:
    try:
        path = source(project)
        return path.is_file() and (project.source_identity is None or identity(path) == project.source_identity)
    except OSError:
        return False


def verify(project, check_stop=None, progress=None) -> str:
    """Check linked content before using cached analysis or publishing a render."""
    path = source(project)
    expected = (project.analysis or {}).get("source_hash")
    if not project.source_identity:
        return expected or cache.file_hash(path)
    if available(project):
        digest = cache.file_hash(path, check_stop=check_stop, progress=progress)
        if available(project) and (not expected or digest == expected):
            return digest
    raise ValueError("Linked source moved or changed. Relink the original video.")


def file_limit(folder: Path) -> int | None:
    if os.name == "nt":
        import ctypes
        root = ctypes.create_unicode_buffer(32768)
        fs = ctypes.create_unicode_buffer(256)
        api = ctypes.windll.kernel32
        if api.GetVolumePathNameW(str(folder), root, len(root)) and api.GetVolumeInformationW(
                root, None, 0, None, None, None, fs, len(fs)):
            if fs.value.upper() in ("FAT", "FAT32"):
                return (1 << 32) - 1
    else:
        import resource
        limit = resource.getrlimit(resource.RLIMIT_FSIZE)[0]
        if limit != resource.RLIM_INFINITY:
            return limit
        # Identify the mounted filesystem without spawning a process per chunk.
        try:
            dev = folder.stat().st_dev
            target = f"{os.major(dev)}:{os.minor(dev)}"
            with Path("/proc/self/mountinfo").open() as mounts:
                for line in mounts:
                    if line.split()[2] == target and line.split(" - ")[1].split()[0] in ("msdos", "vfat"):
                        return (1 << 32) - 1
        except (OSError, ValueError, IndexError):
            pass
    return None


def check_file(folder, size):
    limit = file_limit(folder)
    if limit is not None and size > limit:
        raise SpaceError(f"File too large for the filesystem at {folder}.")


@contextmanager
def reserve(files):
    """Charge temporary files once per device. Existing destinations still occupy their full size."""
    totals = defaultdict(int)
    folders = {}
    for folder, size in files:
        check_file(folder, size)
        device = folder.stat().st_dev
        totals[device] += size
        folders[device] = folder
    with _lock:
        for device, amount in totals.items():
            folder = folders[device]
            free = shutil.disk_usage(folder).free - _reserved[device]
            if free < amount + 32 * MiB:
                raise SpaceError(f"Not enough free disk space at {folder}. Need about {amount // MiB + 32} MiB.")
        for device, amount in totals.items():
            _reserved[device] += amount
    try:
        yield
    finally:
        with _lock:
            for device, amount in totals.items():
                _reserved[device] -= amount


def export_files(project, record, target):
    folder = config.PROJECTS_DIR / project.id
    media = project.media
    seconds = max(media.duration, (project.analysis or {}).get("audio_duration", 0))
    pcm = int(seconds * 192000) + MiB
    video = media.size_bytes
    if record.video_encoder == "h264_nvenc":
        video = max(video, int(seconds * (media.width or 1920) * (media.height or 1080) * (media.fps or 30) * .02))
    yield target.path.parent if target else folder, int(video * 1.05 + seconds * 32000) + MiB
    yield folder, 16 * MiB
    if record.variant != "adult":
        yield folder, pcm  # normalized mix is needed during QC even when discarded
        if record.keep_stems:
            yield folder, pcm
