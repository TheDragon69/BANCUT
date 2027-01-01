"""Revision-bound caption caches and project-owned playback derivatives."""
import json
import threading
from pathlib import Path
from bisect import bisect_right
from functools import lru_cache

from . import captions, config, db, ffmpeg, storage, transcripts

_thumbnail_workers = threading.BoundedSemaphore(2)


def revision(pid, variant):
    plan = db.plan_revision(pid)
    if not plan:
        raise FileNotFoundError
    path = config.PROJECTS_DIR / pid / "transcript.json"
    try:
        version = storage.identity(path)
    except FileNotFoundError:
        version = None
    return pid, version, plan if variant != "transcript" else None, variant


@lru_cache(maxsize=6)
def cues(key, term=""):
    # Pages for the same query share matching rows and the same eviction budget
    # as unfiltered revisions. Keep offsets and time jumps out of the cache key.
    if term:
        rows, meta = cues(key)
        return [cue for cue in rows if term in cue.text.casefold()], meta
    pid, version, _, variant = key
    path = config.PROJECTS_DIR / pid / "transcript.json"
    transcript = json.loads(path.read_bytes()) if version else {}
    if variant == "transcript":
        rows = sorted(transcripts.load_cues(transcript), key=lambda c: (c.start, c.end))
    else:
        project = db.get_project(pid, history_limit=0)
        if not project:
            raise FileNotFoundError
        rows = captions.caption_cues(project, transcript, variant)
    metadata = {k: transcript.get(k) for k in ("source", "devices", "language", "model", "engine")}
    return rows, {**metadata, "word_count": len(transcript.get("words", []))}


@lru_cache(maxsize=8)
def formatted(key, fmt):
    rows, _ = cues(key)
    return (transcripts.format_srt if fmt == "srt" else transcripts.format_vtt)(rows)


def page(key, offset, limit, at, search):
    rows, meta = cues(key, search.casefold()) if search else cues(key)
    if at is not None:
        offset = max(0, bisect_right(rows, at, key=lambda cue: cue.start) - 1)
        if offset + 1 < len(rows) and rows[offset].end <= at:
            offset += 1
    return {**meta, "cues": rows[offset:offset + limit], "offset": offset, "total": len(rows)}


def thumbnail(project):
    path = config.PROJECTS_DIR / project.id / "thumb.jpg"
    with _thumbnail_workers:
        if not path.exists():
            import tempfile
            with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".jpg", delete=False) as handle:
                temp = Path(handle.name)
            try:
                ffmpeg.ffmpeg(["-ss", "0", "-threads", "2", "-i", str(storage.source(project)),
                               "-map", "0:V:0", "-frames:v", "1", "-vf", "scale=240:-2", "-q:v", "5",
                               str(temp)], timeout=20)
                if temp.stat().st_size and not path.exists():
                    temp.replace(path)
            finally:
                temp.unlink(missing_ok=True)
    if not path.is_file():
        raise FileNotFoundError
    return path


def build_proxy(pid, progress, check_stop):
    project = db.header(pid)
    source = storage.source(project)
    size = max(1, project.media.size_bytes)
    storage.verify(project, check_stop, lambda n: progress(.02 + .03 * n / size, "Verifying linked original"))
    path = config.PROJECTS_DIR / pid / "preview.mp4"
    temp = path.with_suffix(".tmp.mp4")
    duration = project.media.duration

    def monitor(seconds):
        check_stop()
        progress(.05 + .93 * min(1, seconds / max(.01, duration)), "Creating 540p preview")

    with storage.reserve([(path.parent, int(duration * 550000) + storage.MiB)]):
        try:
            stream = next(s for s in ffmpeg.stream_info(source)["streams"] if s.get("codec_type") == "video"
                          and not s.get("disposition", {}).get("attached_pic"))
            ffmpeg.ffmpeg(["-threads", "3", "-i", str(source), "-map", "0:V:0", "-map", "0:a:0",
                           "-vf", "scale=960:540:force_original_aspect_ratio=decrease:force_divisible_by=2",
                           "-c:v", "libx264", "-threads", "4", "-preset", "veryfast", "-crf", "24",
                           "-maxrate", "3500k", "-bufsize", "7000k", "-pix_fmt", "yuv420p",
                           "-force_key_frames", "expr:gte(t,n_forced*0.5)", "-fps_mode", "passthrough",
                           "-enc_time_base:v", stream.get("time_base") or "1/90000",
                           "-af", ffmpeg.audio_clock(48000), "-c:a", "aac", "-b:a", "128k",
                           "-movflags", "+faststart", str(temp)], monitor=monitor)
            if not storage.available(project) or abs(ffmpeg.probe_media(temp).duration - duration) > .35:
                raise ValueError("Source changed or preview duration differs.")
            check_stop(final=True)
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
    return {"height": 540}
