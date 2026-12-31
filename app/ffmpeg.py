"""FFmpeg / ffprobe helpers. All calls use argument arrays (no shell interpolation)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import wave
from pathlib import Path

import numpy as np

from . import config
from .models import MediaInfo

SAMPLE_RATE = 48000


class FFmpegError(RuntimeError):
    pass


def run(args: list[str], timeout: float | None = None, check: bool = True) -> subprocess.CompletedProcess:
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
        )
    except FileNotFoundError as exc:
        raise FFmpegError(f"Executable not found: {args[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise FFmpegError(f"{Path(args[0]).name} timed out after {timeout}s") from exc
    if check and proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace")[-1500:]
        raise FFmpegError(f"{Path(args[0]).name} exited with {proc.returncode}: {err}")
    return proc


def ffmpeg(args: list[str], timeout: float | None = None) -> subprocess.CompletedProcess:
    return run([config.FFMPEG, "-hide_banner", "-nostdin", "-y", *args], timeout=timeout)


def ffprobe(args: list[str]) -> subprocess.CompletedProcess:
    return run([config.FFPROBE, "-v", "error", *args], timeout=60)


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


def extract_analysis_audio(src: str | Path, out_wav: str | Path) -> Path:
    """16 kHz mono PCM used for ASR and voice analysis. Video is never decoded."""
    out_wav = Path(out_wav)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg(["-i", str(src), "-vn", "-map", "0:a:0", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(out_wav)])
    return out_wav


def to_wav48(src: str | Path, out_wav: str | Path) -> Path:
    out_wav = Path(out_wav)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg(["-i", str(src), "-vn", "-ac", "2", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le", str(out_wav)])
    return out_wav


def wav_duration(path: str | Path) -> float:
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / float(w.getframerate() or 1)


def read_wav_mono(path: str | Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as w:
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
    """Get peaks one bucket at a time from the cached mono PCM16 WAV."""
    with wave.open(str(path), "rb") as wav:
        edges = np.linspace(0, wav.getnframes(), buckets + 1, dtype=int)
        peaks = []
        for frames in np.diff(edges):
            raw = wav.readframes(int(frames))
            samples = np.frombuffer(raw, dtype="<i2")
            peaks.append(max(int(samples.max(initial=0)), -int(samples.min(initial=0))))
    top = max(peaks) or 1
    return [round(peak / top, 3) for peak in peaks]


def compute_waveform(src: str | Path, buckets: int = 480) -> list[float]:
    proc = subprocess.run(
        [config.FFMPEG, "-hide_banner", "-nostdin", "-v", "error", "-i", str(src), "-vn", "-map", "0:a:0",
         "-ac", "1", "-ar", "4000", "-f", "f32le", "-"],
        capture_output=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        timeout=300,
    )
    if proc.returncode != 0 or not proc.stdout:
        return [0.0] * buckets
    samples = np.frombuffer(proc.stdout, dtype="<f4")
    if samples.size == 0:
        return [0.0] * buckets
    edges = np.linspace(0, samples.size, buckets + 1, dtype=int)
    peaks = np.zeros(buckets, dtype=np.float32)
    for i in range(buckets):
        a, b = edges[i], edges[i + 1]
        if b > a:
            peaks[i] = float(np.max(np.abs(samples[a:b])))
    top = float(peaks.max()) or 1.0
    return [round(float(v / top), 3) for v in peaks]


def fit_tempo(in_wav: str | Path, out_wav: str | Path, tempo: float, max_duration: float) -> Path:
    """Pitch-preserving time fit (FFmpeg atempo) and hard trim to the slot length."""
    in_wav, out_wav = Path(in_wav), Path(out_wav)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    if abs(tempo - 1.0) < 1e-4:
        shutil.copyfile(in_wav, out_wav)
        return out_wav
    ffmpeg(
        ["-i", str(in_wav), "-af", f"atempo={tempo:.5f},atrim=0:{max_duration:.4f},asetpts=PTS-STARTPTS",
         "-ar", str(SAMPLE_RATE), "-ac", "2", "-c:a", "pcm_s16le", str(out_wav)]
    )
    return out_wav


def measure_loudness(path: str | Path) -> dict:
    """EBU R128 integrated loudness and true peak using FFmpeg's ebur128 filter."""
    proc = run(
        [config.FFMPEG, "-hide_banner", "-nostdin", "-i", str(path), "-vn", "-map", "0:a:0",
         "-af", "ebur128=peak=true:framelog=verbose", "-f", "null", "-"],
        check=False,
    )
    text = proc.stderr.decode("utf-8", errors="replace")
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
    """Largest sample-to-sample jump near edit boundaries (click detector)."""
    if not times:
        return 0.0
    worst = 0.0
    with wave.open(str(path), "rb") as w:
        rate = w.getframerate()
        channels = w.getnchannels()
        width = w.getsampwidth()
        total = w.getnframes()
        if width != 2:
            return 0.0
        for t in times:
            center = int(max(0.0, t - window) * rate)
            frames = int(2 * window * rate)
            frames = max(16, min(frames, total - center))
            if frames <= 1:
                continue
            w.setpos(center)
            raw = w.readframes(frames)
            data = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
            if channels > 1:
                data = data.reshape(-1, channels).mean(axis=1)
            if data.size > 1:
                worst = max(worst, float(np.max(np.abs(np.diff(data)))))
    return round(worst, 4)
