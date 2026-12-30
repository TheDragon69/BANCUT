#!/usr/bin/env python
"""Generate a synthetic H.264/AAC demo clip (and matching RU/EN SRT) for BANCUT.

Examples:
    python scripts/make_demo_clip.py --out demo.mp4 --srt demo.srt
    python scripts/make_demo_clip.py --out demo.mp4 --duration 12 --size 1280x720
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import ffmpeg  # noqa: E402

# Three cues that exercise English + Russian profanity, including two hits in one cue.
DEMO_CUES: list[tuple[float, float, str]] = [
    (0.5, 2.2, "This is fucking unbelievable!"),
    (2.6, 4.2, "You are a bitch, asshole!"),
    (4.8, 6.6, "Что за хуйня тут происходит?"),
]


def _ts(seconds: float) -> str:
    ms_total = int(round(max(0.0, seconds) * 1000))
    h, rem = divmod(ms_total, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def demo_srt(duration: float = 8.0) -> str:
    """SRT whose cues sit on the same relative layout as the 8-second demo clip."""
    # The layout was designed for an 8 s clip; scale gently for other durations.
    scale = max(0.25, duration / 8.0)
    blocks = []
    for i, (start, end, text) in enumerate(DEMO_CUES, start=1):
        blocks.append(f"{i}\n{_ts(start * scale)} --> {_ts(end * scale)}\n{text}\n")
    return "\n".join(blocks)


def make_clip(out: Path, *, duration: float = 8.0, width: int = 320, height: int = 180, fps: int = 25) -> Path:
    out = out.resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg.ffmpeg(
        [
            "-y",
            "-f", "lavfi", "-i", f"testsrc=size={width}x{height}:rate={fps}",
            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
            "-t", f"{duration:g}",
            "-ac", "2", "-ar", "48000",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "96k",
            "-shortest",
            str(out),
        ]
    )
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate a synthetic BANCUT demo clip + SRT.")
    parser.add_argument("--out", default="demo.mp4", help="Output video path (default: demo.mp4)")
    parser.add_argument("--srt", default=None, help="Optional SRT output path (e.g. demo.srt)")
    parser.add_argument("--duration", type=float, default=8.0, help="Clip duration in seconds (default: 8)")
    parser.add_argument("--size", default="320x180", help="Video size WxH (default: 320x180)")
    parser.add_argument("--fps", type=int, default=25, help="Frame rate (default: 25)")
    args = parser.parse_args(argv)

    try:
        width, height = (int(x) for x in args.size.lower().split("x", 1))
    except ValueError:
        parser.error("--size must look like 320x180")
    if args.duration <= 0 or width <= 0 or height <= 0:
        parser.error("--duration, width and height must be positive")

    out = make_clip(Path(args.out), duration=args.duration, width=width, height=height, fps=args.fps)
    media = ffmpeg.probe_media(out)
    print(f"video: {out} ({media.duration:.2f}s, {media.width}x{media.height}, {media.video_codec}/{media.audio_codec})")
    if args.srt:
        srt_path = Path(args.srt)
        srt_path.parent.mkdir(parents=True, exist_ok=True)
        srt_path.write_text(demo_srt(args.duration), encoding="utf-8")
        print(f"srt:   {srt_path.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
