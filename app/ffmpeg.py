"""FFmpeg / ffprobe helpers. All calls use argument arrays (no shell interpolation)."""

from __future__ import annotations

import json
import re
import subprocess
import threading
import time
from collections import deque
from pathlib import Path

import numpy as np

from . import config
from .models import MediaInfo
from .pcm import open_pcm


class FFmpegError(RuntimeError):
    pass


def run(args: list[str], timeout: float | None = None, check: bool = True) -> subprocess.CompletedProcess:
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except FileNotFoundError as exc:
        raise FFmpegError(f"Executable not found: {args[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise FFmpegError(f"{Path(args[0]).name} timed out after {timeout}s") from exc
    if check and proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace")[-1500:]
        raise FFmpegError(f"{Path(args[0]).name} exited with {proc.returncode}: {err}")
    return proc


def ffmpeg(args, timeout=None, **options):
    return _run_ffmpeg(args, timeout=timeout, **options)


def _run_ffmpeg(args: list[str], timeout: float | None = None, *, monitor=None, blocks=None,
           check=True) -> subprocess.CompletedProcess:
    # Restrict each demuxer separately. Only the generated gain stream needs a pipe.
    filtered = []
    for i, arg in enumerate(args):
        if arg == "-i":
            filtered.extend(["-protocol_whitelist", "pipe" if args[i + 1] == "pipe:0" else "file"])
        filtered.append(arg)
    args = filtered
    command = [config.FFMPEG, "-hide_banner", "-nostdin", "-y"]
    if monitor is None and blocks is None:
        return run([*command, *args], timeout=timeout, check=check)
    # Keep polling even if FFmpeg stops reporting progress (e.g. moving the MP4 index).
    command += ["-nostats", "-progress", "pipe:1", "-filter_complex_threads", "2", *args]
    deadline = None if timeout is None else time.monotonic() + timeout
    errors = deque(maxlen=128)
    gap_line = b""

    def read_errors():
        nonlocal gap_line
        for line in process.stderr:
            # The QC graph prints the first clock gap only. Preserve that line
            # even if later decoder diagnostics roll off the bounded buffer.
            if b"Parsed_ashowinfo_" in line:
                gap_line = line
            errors.append(line)

    failure = []
    position = 0.0

    def read_progress():
        nonlocal position
        for line in process.stdout:
            if line.startswith(b"out_time_us="):
                try:
                    position = max(position, int(line.split(b"=")[1]) / 1e6)
                except ValueError:
                    pass

    def feed():
        try:
            with process.stdin:
                for block in blocks:
                    process.stdin.write(block)
        except (BrokenPipeError, OSError) as exc:
            if not isinstance(exc, BrokenPipeError) and getattr(exc, "winerror", None) != 109:
                failure.append(exc)
        except Exception as exc:
            failure.append(exc)

    with subprocess.Popen(command, stdin=subprocess.PIPE if blocks is not None else subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as process:
        readers = [threading.Thread(target=read_progress), threading.Thread(target=read_errors)]
        if blocks is not None:
            readers.append(threading.Thread(target=feed))
        for thread in readers:
            thread.start()
        try:
            while process.poll() is None:
                if deadline is not None and time.monotonic() >= deadline:
                    raise FFmpegError(f"FFmpeg timed out after {timeout}s")
                if monitor:
                    monitor(position)
                if failure:
                    raise failure[0]
                try:
                    process.wait(.2)
                except subprocess.TimeoutExpired:
                    pass
        finally:
            if process.poll() is None:
                process.kill()
            process.wait()
            for thread in readers:
                thread.join()
        err = b"".join(errors)
        if gap_line and gap_line not in err:
            err = gap_line + err
        if failure and process.returncode == 0:
            raise failure[0]
        if check and process.returncode:
            raise FFmpegError(err[-1500:].decode(errors="replace"))
        return subprocess.CompletedProcess(command, process.returncode, b"", err)


def ffprobe(args: list[str]) -> subprocess.CompletedProcess:
    return run([config.FFPROBE, "-v", "error", "-protocol_whitelist", "file", *args], timeout=60)


def _fraction(value: str | None) -> float | None:
    if not value or value in ("0/0", "N/A"):
        return None
    try:
        if "/" in value:
            num, den = value.split("/", 1)
            return round(float(num) / float(den), 3) if float(den) else None
        return float(value)
    except (ValueError, ZeroDivisionError):
        return None


def probe_media(path: str | Path) -> MediaInfo:
    return media_info(path, stream_info(path))


def media_info(path: str | Path, data: dict) -> MediaInfo:
    streams = data.get("streams", [])
    fmt = data.get("format", {})
    video = next((s for s in streams if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    duration = 0.0
    for candidate in (fmt.get("duration"), (video or {}).get("duration"), (audio or {}).get("duration")):
        try:
            if candidate is not None:
                duration = float(candidate)
                break
        except (TypeError, ValueError):
            continue
    container = (fmt.get("format_name") or "unknown").split(",")[0]
    return MediaInfo(
        duration=round(duration, 3),
        width=int(video["width"]) if video and video.get("width") else None,
        height=int(video["height"]) if video and video.get("height") else None,
        fps=_fraction(video.get("avg_frame_rate")) if video else None,
        video_codec=video.get("codec_name") if video else None,
        audio_codec=audio.get("codec_name") if audio else None,
        sample_rate=int(audio["sample_rate"]) if audio and audio.get("sample_rate") else None,
        channels=int(audio["channels"]) if audio and audio.get("channels") else None,
        container=container,
        size_bytes=int(fmt.get("size") or Path(path).stat().st_size),
        has_video=video is not None,
        has_audio=audio is not None,
    )


def version() -> str:
    try:
        out = run([config.FFMPEG, "-version"], timeout=10).stdout.decode("utf-8", errors="replace")
        return out.splitlines()[0] if out else "unknown"
    except Exception as exc:  # pragma: no cover - environment dependent
        return f"unavailable ({exc})"


CLOCK_VERSION = 2


def audio_clock(rate: int) -> str:
    """Honor packet time from the container origin, filling gaps and cutting overlaps."""
    return f"aresample={rate}:async=1:first_pts=0:min_hard_comp=0.01,asetpts=N/SR/TB"


def extract_analysis_audio(src: str | Path, out_wav: str | Path, monitor=None) -> Path:
    """16 kHz mono PCM used for ASR and waveform analysis. Video is never decoded."""
    out_wav = Path(out_wav)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg(["-i", str(src), "-vn", "-map", "0:a:0", "-af", audio_clock(16000), "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", "-rf64", "auto", str(out_wav)], monitor=monitor)
    return out_wav


def wav_duration(path: str | Path) -> float:
    with open_pcm(path) as w:
        return w.getnframes() / float(w.getframerate() or 1)


def read_wav_mono(path: str | Path) -> tuple[np.ndarray, int]:
    with open_pcm(path) as w:
        channels = w.getnchannels()
        width = w.getsampwidth()
        rate = w.getframerate()
        raw = w.readframes(w.getnframes())
    if width == 2:
        data = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif width == 4:
        data = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
    else:
        data = np.frombuffer(raw, dtype=np.uint8).astype(np.float32) / 128.0 - 1.0
    if channels > 1:
        data = data.reshape(-1, channels).mean(axis=1)
    return data, rate


def analysis_waveform(path: Path, buckets: int = 480) -> list[float]:
    """Build 10 ms peaks in bounded blocks, then reduce them for the overview."""
    detail = path.with_suffix(".peaks.bin")
    tmp = detail.with_suffix(".tmp")
    with open_pcm(path) as wav, tmp.open("wb") as stream:
        step = wav.getframerate() // 100
        while raw := wav.readframes(step * 4096):
            samples = np.frombuffer(raw, dtype="<i2")
            starts = np.arange(0, samples.size, step)
            high = np.maximum.reduceat(samples, starts)
            low = np.minimum.reduceat(samples, starts)
            # Widen only the extrema before negating, since -32768 has no int16 opposite.
            levels = np.maximum(high, -low.astype(np.int32))
            stream.write(levels.astype("<u2").tobytes())
    tmp.replace(detail)
    return waveform_range(detail, 0, detail.stat().st_size / 200, buckets)


def waveform_range(detail: Path, start: float, end: float, buckets: int) -> list[float]:
    """Max-pool just the visible interval. Missing tail audio stays silent."""
    edges = np.linspace(start * 100, end * 100, buckets + 1, dtype=np.int64)
    first = int(edges[0])
    edges -= first
    # reduceat takes one sample for duplicate edges and runs the final bucket
    # through the end of the array. Bound that last read even at extreme zoom.
    count = max(int(edges[-1]), int(edges[-2]) + 1)
    with detail.open("rb") as stream:
        available = stream.seek(0, 2) // 2 - first
        if available <= 0:
            return [0.0] * buckets
        stream.seek(first * 2)
        samples = np.frombuffer(stream.read(min(count, available) * 2), dtype="<u2")
    valid = edges[:-1].searchsorted(samples.size)
    peaks = np.maximum.reduceat(samples, edges[:valid]).tolist()
    top = max(peaks, default=0) or 1
    return [round(peak / top, 3) for peak in peaks] + [0.0] * (buckets - valid)


def measure_loudness(path: str | Path, monitor=None) -> dict:
    """EBU R128 integrated loudness and true peak using FFmpeg's ebur128 filter."""
    proc = _run_ffmpeg(
        ["-i", str(path), "-vn",
         "-filter_complex",
         "[0:a:0]asplit[levels][clock];[levels]ebur128=peak=true:framelog=verbose[out];"
         "[clock]asetpts='gt(abs(T-N/SR),0.05)',aselect='eq(pts,1)*isnan(prev_selected_n)',ashowinfo,anullsink",
         "-map", "[out]", "-f", "null", "-"],
        check=False, monitor=monitor,
    )
    out = loudness_summary(proc.stderr)
    if proc.returncode == 0:
        out["clock_gap"] = b"Parsed_ashowinfo_" in proc.stderr
    return out


def loudness_summary(stderr: bytes) -> dict:
    """Read the last EBU R128 summary from either the mix pass or decoded QC."""
    text = stderr.decode("utf-8", errors="replace")
    summary = text[text.rfind("Summary:"):] if "Summary:" in text else text
    out: dict = {}
    m = re.search(r"Integrated loudness:\s*I:\s*(-?[\d.]+)\s*LUFS", summary)
    if m:
        out["integrated_lufs"] = float(m.group(1))
    m = re.search(r"Loudness range:\s*LRA:\s*(-?[\d.]+)\s*LU", summary)
    if m:
        out["lra"] = float(m.group(1))
    m = re.search(r"True peak:\s*Peak:\s*(-?[\d.]+)\s*dBFS", summary)
    if m:
        out["true_peak_dbtp"] = float(m.group(1))
    return out


def stream_info(path: str | Path) -> dict:
    """Raw ffprobe output used to verify that the video stream was copied."""
    proc = ffprobe(["-show_streams", "-show_format", "-of", "json", str(path)])
    return json.loads(proc.stdout.decode("utf-8", errors="replace") or "{}")


def max_sample_jump(path: str | Path, times: list[float], window: float = 0.03) -> float:
    return peak_jump(path, times, window)[0]


def peak_jump(path: str | Path, times: list[float], window: float = 0.03) -> tuple[float, float | None]:
    """Magnitude and time of the second sample in the largest jump near an edit."""
    if not times:
        return 0.0, None
    worst = 0.0
    position = None
    with open_pcm(path) as w:
        rate = w.getframerate()
        channels = w.getnchannels()
        width = w.getsampwidth()
        total = w.getnframes()
        if width != 2:
            return 0.0, None
        for t in times:
            center = int(max(0.0, t - window) * rate)
            frames = int(2 * window * rate)
            frames = min(max(16, frames), total - center)
            if frames <= 1:
                continue
            w.setpos(center)
            raw = w.readframes(frames)
            data = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
            if channels > 1:
                data = data.reshape(-1, channels).mean(axis=1)
            if data.size > 1:
                jumps = np.abs(np.diff(data))
                index = int(np.argmax(jumps))
                if jumps[index] > worst:
                    worst = float(jumps[index])
                    position = (center + index + 1) / rate
    return round(worst, 4), position
