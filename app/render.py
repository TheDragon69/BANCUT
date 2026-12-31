"""Render pipeline: FFmpeg mix, video copy or NVENC, stems, captions and QC."""

from __future__ import annotations

import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from . import captions as captions_mod
from . import config, db, ffmpeg
from .destination import Destination
from .models import (
    Container,
    Project,
    QCReport,
    QCCheck,
    RenderOutputs,
    RenderRecord,
    VideoEncoder,
)
from .planner import compute_plan_hash, effective_action

MUTE_EDGE_GAIN = 0.40
MUTE_FADE_SECONDS = 0.100
MUTE_OUTER_SECONDS = 0.025
CLICK_THRESHOLD = 0.30
ProgressCb = Callable[[float, str], None]


class RenderError(RuntimeError):
    pass


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def project_dir(project_id: str) -> Path:
    return config.PROJECTS_DIR / project_id


def resolve_container(project: Project, requested: str | None,
                      video_encoder: VideoEncoder = "copy", variant: str = "clean") -> Container:
    media = project.media
    if not media or not media.video_codec:
        raise RenderError("Project has no video stream.")
    if video_encoder == "h264_nvenc":
        if variant == "adult":
            raise RenderError("The adult master must copy the original video.")
        if requested not in (None, "auto", "mp4", "mov"):
            raise RenderError("H.264 NVENC requires MP4 or MOV.")
        return "mov" if requested == "mov" else "mp4"
    codec = media.video_codec.lower()
    if not requested or requested == "auto":
        return "webm" if codec in {"vp8", "vp9", "av1"} else "mp4"
    if requested == "webm":
        if codec not in {"vp8", "vp9", "av1"}:
            raise RenderError(
                f"Source video is {codec}; copying it into WebM is not possible. Choose MP4/MOV or auto."
            )
        return "webm"
    if requested in ("mp4", "mov"):
        if codec in {"vp8"} or (requested == "mp4" and codec in {"prores", "dnxhd"}):
            raise RenderError(f"Source video is {codec}; it cannot be copied into {requested.upper()}. Choose auto or WEBM.")
        return requested  # type: ignore[return-value]
    raise RenderError(f"Unsupported container '{requested}'.")


def _clean_envelope(project: Project, edits: list[dict]) -> str:
    """Fade each muted word independently, even within a grouped edit."""
    detections = {d.id: d for d in project.detections}
    curves: list[tuple[float, float, str]] = []
    for edit in edits:
        intervals = []
        for key in edit["slot"].detection_ids:
            word = detections.get(key)
            if word and word.end > word.start:
                intervals.append((word.start, word.end))
        if not intervals:
            intervals.append((edit["start"], edit["end"]))
        for start, end in intervals:
            # Signed distance from the closest edge, negative inside the word.
            distance = f"(abs(t-{(start + end) / 2:.6f})-{(end - start) / 2:.6f})"
            fade = min(MUTE_FADE_SECONDS, (end - start) / 4)
            inner = MUTE_EDGE_GAIN / fade
            outer = (1 - MUTE_EDGE_GAIN) / MUTE_OUTER_SECONDS
            slope = f"if(between(t,{start:.6f},{end:.6f}),{inner:.6f},{outer:.6f})"
            curve = f"clip({MUTE_EDGE_GAIN}+{distance}*{slope},0,1)"
            padding = MUTE_OUTER_SECONDS + 0.001  # also cover expression rounding
            curves.append((start - padding, end + padding, curve))

    # FFmpeg evaluates only the selected if() branch. Skip entire groups of
    # inactive fades, but still take the quieter gain wherever two groups meet.
    curves.sort()
    while len(curves) > 1:
        parents = []
        for i in range(0, len(curves) - 1, 2):
            start, left_end, left = curves[i]
            right_start, end, right = curves[i + 1]
            if left_end <= right_start:
                expr = f"if(lt(t,{right_start:.6f}),{left},{right})"
            else:
                expr = f"min(if(lte(t,{left_end:.6f}),{left},1),if(gte(t,{right_start:.6f}),{right},1))"
            parents.append((start, max(left_end, end), expr))
        if len(curves) % 2:
            parents.append(curves[-1])
        curves = parents
    return curves[0][2] if curves else "1"


def _build_edits(project: Project, variant: str) -> list[dict]:
    edits: list[dict] = []
    previous_end = -1.0
    for slot in sorted(project.slots, key=lambda s: (s.start, s.end)):
        action = effective_action(slot, variant)
        if action == "keep":
            continue
        if slot.start < 0 or slot.end <= slot.start:
            raise RenderError(f"Slot {slot.id} has invalid timing.")
        if slot.start < previous_end - 0.001:
            raise RenderError(f"Slot {slot.id} overlaps another edited span. Move or shorten one of them.")
        previous_end = max(previous_end, slot.end)
        edits.append({"slot": slot, "action": action, "start": slot.start, "end": slot.end})
    return edits


def _video_stream(info: dict) -> dict:
    return next((s for s in info.get("streams", []) if s.get("codec_type") == "video"
                 and not s.get("disposition", {}).get("attached_pic")), {})


def _video_signature(info: dict) -> dict:
    stream = _video_stream(info)
    return {
        "codec": stream.get("codec_name"),
        "width": stream.get("width"),
        "height": stream.get("height"),
        "fps": stream.get("avg_frame_rate"),
        "pix_fmt": stream.get("pix_fmt"),
    }


def _nvenc_options(src: Path, info: dict) -> tuple[list[str], list[str]]:
    """Test the actual decoder/encoder pair before opening outputs."""
    stream = _video_stream(info)
    if (stream.get("color_transfer") in {"smpte2084", "arib-std-b67"}
            or any(side.get("rotation") for side in stream.get("side_data_list", []))
            or stream.get("field_order") not in (None, "unknown", "progressive")
            or any(stream.get(k, 0) % 2 for k in ("width", "height"))):
        raise RenderError("Use original video for HDR, rotated, interlaced or odd-sized footage.")

    encode = ["-c:v", "h264_nvenc", "-preset", "p4", "-tune", "hq", "-rc", "vbr",
              "-cq", "18", "-b:v", "0", "-fps_mode", "passthrough"]
    # Keep decoded 8-bit 4:2:0 frames on the GPU. Other sources need pixel
    # conversion or a software decoder, but still use NVENC for the encode.
    modes = [([], [*encode, "-pix_fmt", "yuv420p"])]
    if stream.get("pix_fmt") == "yuv420p":
        modes.insert(0, (["-hwaccel", "cuda", "-hwaccel_output_format", "cuda"], encode))
    for decode, output in modes:
        try:
            ffmpeg.ffmpeg([*decode, "-i", str(src), "-map", "0:V:0", "-frames:v", "1",
                           *output, "-f", "null", "-"], timeout=20)
            return decode, output
        except ffmpeg.FFmpegError as exc:
            if not decode:
                raise RenderError("NVENC could not encode this video. Check FFmpeg and the NVIDIA driver "
                                  "or choose original video.") from exc


def _render_edited(
    project: Project,
    variant: str,
    quality: str,
    container: Container,
    render_dir: Path,
    progress: ProgressCb,
    record: RenderRecord,
    output_file: Path | None = None,
) -> dict:
    """Render edited/clean variants. Returns details used by QC."""
    src = project_dir(project.id) / project.source_path
    edits = _build_edits(project, variant)
    decode, encode = [], ["-c:v", "copy"]
    src_info = None
    if record.video_encoder == "h264_nvenc":
        progress(0.06, "Checking NVIDIA hardware encoding")
        src_info = ffmpeg.stream_info(src)
        decode, encode = _nvenc_options(src, src_info)
    progress(0.60, "Building FFmpeg mix graph")
    args = [*decode, "-i", str(src)]
    orig_chain = f"[0:a:0]{ffmpeg.audio_clock(48000)},aformat=sample_fmts=fltp:channel_layouts=stereo"
    if edits:
        envelope = _clean_envelope(project, edits)
        orig_chain += f",asetnsamples=n=48:p=0,volume=volume='{envelope}':eval=frame"
    loudnorm = (
        f"loudnorm=I={project.target_lufs:.1f}:TP={project.max_true_peak - 0.5:.1f}:LRA=11,"
        "aresample=48000"
    )
    filter_complex = (
        f"{orig_chain},asplit=2[orig_mix][orig_stem];"
        f"[orig_mix]{loudnorm},asplit=2[mix_a][mix_w]"
    )

    video_out = output_file or render_dir / f"video.{container}"
    mix_out = render_dir / "mix.wav"
    stem_orig_out = render_dir / "stem_original.wav"

    audio_codec = ["-c:a", "libopus", "-b:a", "160k"] if container == "webm" else ["-c:a", "aac", "-b:a", "192k"]
    if len(filter_complex) > 16000:
        # Long transcripts can exceed the Windows command-line limit.
        graph = render_dir / "mix.ffgraph"
        graph.write_text(filter_complex, encoding="utf-8")
        # FFmpeg 6 uses the legacy script flag. New builds read option
        # values from a file with the -/ prefix.
        legacy = re.match(r"ffmpeg version n?6\.", ffmpeg.version())
        args += ["-filter_complex_script" if legacy else "-/filter_complex", str(graph)]
    else:
        args += ["-filter_complex", filter_complex]
    args += ["-map", "0:V:0", "-map", "[mix_a]", *encode, *audio_codec, "-max_muxing_queue_size", "4096"]
    if container in ("mp4", "mov"):
        args += ["-movflags", "+faststart"]
    args += [str(video_out)]
    # Stems and PCM mix.
    args += [
        "-map", "[orig_stem]", "-c:a", "pcm_s16le", str(stem_orig_out),
        "-map", "[mix_w]", "-c:a", "pcm_s16le", str(mix_out),
    ]
    progress(0.68, "Mixing audio and encoding H.264 on GPU (NVENC)" if src_info else "Mixing audio and muxing copied video")
    ffmpeg.ffmpeg(args, timeout=None)
    if not video_out.exists():
        raise RenderError("FFmpeg did not produce the output video.")

    return {
        "edits": edits,
        "src_info": src_info,
        "video_out": video_out,
        "mix_out": mix_out,
        "stem_orig_out": stem_orig_out,
    }


def _render_adult(project: Project, container: Container, render_dir: Path, progress: ProgressCb) -> dict:
    """Adult master: original streams, no audio edits."""
    media = project.media
    src = project_dir(project.id) / project.source_path
    ext = container
    video_out = render_dir / f"video.{ext}"
    audio_copy_ok = False
    if media:
        acodec = (media.audio_codec or "").lower()
        if container in ("mp4", "mov") and acodec in {"aac", "mp3", "alac", "ac3", "eac3"}:
            audio_copy_ok = True
        if container == "webm" and acodec in {"opus", "vorbis"}:
            audio_copy_ok = True
    if audio_copy_ok:
        audio_codec = ["-c:a", "copy"]
    elif container == "webm":
        audio_codec = ["-c:a", "libopus", "-b:a", "192k"]
    else:
        audio_codec = ["-c:a", "aac", "-b:a", "256k"]
    args = ["-i", str(src), "-map", "0:V:0", "-map", "0:a:0?", "-c:v", "copy", *audio_codec,
            "-max_muxing_queue_size", "4096"]
    if container in ("mp4", "mov"):
        args += ["-movflags", "+faststart"]
    args += [str(video_out)]
    progress(0.6, "Copying original streams for adult master")
    ffmpeg.ffmpeg(args, timeout=None)
    if not video_out.exists():
        raise RenderError("FFmpeg did not produce the adult master.")
    return {
        "edits": [],
        "video_out": video_out,
        "mix_out": None,
        "stem_orig_out": None,
        "audio_copied": audio_copy_ok,
    }


def _write_qc_md(qc: QCReport, project: Project, record: RenderRecord) -> str:
    lines = [
        f"# QC report — {project.title}",
        "",
        f"- Render: `{record.id}`",
        f"- Variant: **{qc.variant}** · quality: **{qc.quality}**",
        f"- Overall: **{qc.overall.upper()}**",
        f"- Generated: {qc.generated_at}",
        "",
        "## Checks",
        "",
        "| Check | Status | Detail |",
        "|---|---|---|",
    ]
    for check in qc.checks:
        detail = check.detail.replace("|", "\\|")
        lines.append(f"| {check.label} | {check.status.upper()} | {detail} |")
    lines += ["", "## Metrics", ""]
    for key, value in qc.metrics.items():
        lines.append(f"- **{key}**: {value}")
    if qc.spans:
        lines += ["", "## Muted spans", "", "| Slot | Start | End |", "|---|---:|---:|"]
        for span in qc.spans:
            lines.append(f"| {span['slot_id']} | {span['start']} | {span['end']} |")
    if qc.warnings:
        lines += ["", "## Warnings", ""] + [f"- {w}" for w in qc.warnings]
    lines.append("")
    return "\n".join(lines)


def _build_qc(
    project: Project,
    record: RenderRecord,
    variant: str,
    quality: str,
    details: dict,
    captions_cues,
    duration_ms: int,
) -> QCReport:
    checks: list[QCCheck] = []
    warnings: list[str] = []
    media = project.media
    src = project_dir(project.id) / project.source_path
    video_out: Path = details["video_out"]
    mix_out: Path | None = details["mix_out"]
    is_adult = variant == "adult"

    def add(check_id: str, label: str, status: str, detail: str, value=None) -> None:
        checks.append(QCCheck(id=check_id, label=label, status=status, detail=detail, value=value))
        if status in ("warn", "fail"):
            warnings.append(detail)

    # Probe the video while FFmpeg scans the exported audio. Reuse the same
    # output probe for duration instead of opening the whole container again.
    out_sig: dict = {}
    out_duration = None
    gpu = record.video_encoder == "h264_nvenc"
    check_id, label = ("video_encoded", "GPU video encoding") if gpu else ("video_copied", "Video stream copied")
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="bancut-qc") as pool:
        loudness = pool.submit(ffmpeg.measure_loudness, video_out)
        source = None if details.get("src_info") else pool.submit(ffmpeg.stream_info, src)
        try:
            out_info = ffmpeg.stream_info(video_out)
            out_duration = ffmpeg.media_info(video_out, out_info).duration
            src_sig = _video_signature(source.result() if source else details["src_info"])
            out_sig = _video_signature(out_info)
            dimensions = all(src_sig[k] and src_sig[k] == out_sig[k] for k in ("width", "height"))
            if gpu:
                valid = dimensions and out_sig["codec"] == "h264"
                message = "NVENC produced H.264 at the original resolution."
            else:
                valid = dimensions and all(src_sig[k] == out_sig[k] for k in ("codec", "fps"))
                message = (f"Video stream matches source ({out_sig['codec']} {out_sig['width']}x{out_sig['height']} "
                           f"@ {out_sig['fps']}) and was muxed with -c:v copy.")
            add(check_id, label, "pass" if valid else "fail",
                message if valid else f"Video stream mismatch: source {src_sig} vs output {out_sig}.",
                value=out_sig["codec"])
        except Exception as exc:
            add(check_id, label, "fail", f"Could not verify streams: {exc}")
        loud = loudness.result()

    # --- loudness + true peak
    integrated = loud.get("integrated_lufs")
    true_peak = loud.get("true_peak_dbtp")
    if integrated is None:
        add("loudness", "Integrated loudness", "warn", "Could not measure integrated loudness.")
    else:
        target = project.target_lufs
        if is_adult:
            status = "pass" if -16.0 <= integrated <= -14.0 else "warn"
            add("loudness", "Integrated loudness", status,
                f"{integrated:.1f} LUFS (original audio preserved; social-ready target is -16 to -14 LUFS).", value=integrated)
        else:
            delta = abs(integrated - target)
            status = "pass" if delta <= 1.2 else ("warn" if delta <= 2.5 else "fail")
            add("loudness", "Integrated loudness", status,
                f"{integrated:.1f} LUFS (target {target:.1f} LUFS).", value=integrated)
    if true_peak is None:
        add("true_peak", "True peak", "warn", "Could not measure true peak.")
    else:
        limit = project.max_true_peak
        if true_peak <= limit:
            status = "pass"
        elif true_peak <= 0.0:
            status = "warn"
        else:
            status = "fail"
        add("true_peak", "True peak", status, f"{true_peak:.1f} dBTP (limit {limit:.1f} dBTP).", value=true_peak)

    # --- duration
    src_duration = media.duration if media else 0.0
    if out_duration is None:
        add("duration", "Duration match", "warn", "Could not probe output duration.")
    else:
        drift = abs(out_duration - src_duration)
        add("duration", "Duration match", "pass" if drift <= 0.35 else "fail",
            f"Output {out_duration:.2f}s vs source {src_duration:.2f}s (drift {drift:.2f}s).", value=round(drift, 3))

    # --- audio preserved (adult)
    if is_adult:
        copied_audio = bool(details.get("audio_copied"))
        add("audio_stream", "Audio stream preserved", "pass" if copied_audio else "warn",
            "Original audio stream copied bit-for-bit." if copied_audio else
            "Source audio codec is not valid in the chosen container; audio was re-encoded for the adult master.")

    if mix_out and mix_out.exists():
        mix_duration = ffmpeg.wav_duration(mix_out)
        expected = (project.analysis or {}).get("audio_duration", src_duration)
        drift = abs(mix_duration - expected)
        gap = loud.get("clock_gap")
        status = "fail" if drift > .05 or gap else ("pass" if gap is False else "warn")
        add("audio_clock", "Audio timeline", status,
            f"Mix {mix_duration:.3f}s, analysis {expected:.3f}s, output discontinuity: {gap}.",
            value=round(drift, 3))

    span_rows = [
        {"slot_id": e["slot"].id, "start": e["start"], "end": e["end"], "action": "mute", "kind": "mute"}
        for e in details["edits"]
    ]

    # --- click check
    if mix_out and mix_out.exists() and details["edits"]:
        boundaries = []
        for e in details["edits"]:
            boundaries += [e["start"], e["end"]]
        jump = ffmpeg.max_sample_jump(mix_out, boundaries)
        add("clicks", "Edit-boundary click check", "pass" if jump <= CLICK_THRESHOLD else "warn",
            f"Largest sample jump near edit boundaries: {jump:.3f} (threshold {CLICK_THRESHOLD}).", value=jump)

    # --- captions
    cues = captions_cues
    n_slots_caption = sum(1 for s in project.slots if effective_action(s, variant) != "keep")
    if not cues:
        add("captions", "Captions", "skipped", "No transcript or captionable spans; SRT/VTT files are empty.")
    elif variant == "clean":
        hits = captions_mod.profanity_in_captions(cues)
        if hits:
            words = sorted({h["text"] for h in hits})
            add("captions", "Clean captions", "warn",
                f"{len(hits)} flagged word(s) remain in clean captions: {', '.join(words)}. Check transcript timing.",
                value=len(hits))
        else:
            add("captions", "Clean captions", "pass", f"{len(cues)} cue(s) written; no flagged words remain.", value=len(cues))
    else:
        add("captions", "Captions", "pass",
            f"{len(cues)} cue(s) written with {n_slots_caption} edited span(s) applied.", value=len(cues))

    if any(c.status == "fail" for c in checks):
        overall = "fail"
    elif any(c.status == "warn" for c in checks):
        overall = "warn"
    else:
        overall = "pass"

    metrics = {
        "integrated_lufs": integrated,
        "true_peak_dbtp": true_peak,
        "loudness_range_lu": loud.get("lra"),
        "source_duration_s": src_duration,
        "output_duration_s": out_duration,
        "edited_spans": len(details["edits"]),
        "render_time_s": round(duration_ms / 1000.0, 2),
        "video_codec": out_sig.get("codec"),
        "video_encoder": record.video_encoder,
    }
    return QCReport(
        overall=overall,
        variant=variant,  # type: ignore[arg-type]
        quality=quality,  # type: ignore[arg-type]
        generated_at=now_iso(),
        metrics=metrics,
        checks=checks,
        spans=span_rows,
        warnings=warnings,
    )


def render_project(
    project_id: str,
    render_id: str,
    variant: str,
    quality: str,
    container_requested: str | None = None,
    progress: ProgressCb | None = None,
    *,
    target: Destination | None = None,
) -> RenderRecord:
    """Run a complete render. Updates the persisted render record as it progresses."""
    progress = progress or (lambda _p, _m: None)
    started = time.time()
    project = db.get_project(project_id)
    if not project:
        raise RenderError("Project not found.")
    record = next((r for r in project.renders if r.id == render_id), None)
    if not record:
        raise RenderError("Render record not found.")

    def update(p: float, msg: str, status: str = "running") -> None:
        record.status = status  # type: ignore[assignment]
        record.progress = round(p, 3)
        record.message = msg
        db.update_render(project_id, record)
        progress(p, msg)

    temporary: Path | None = None
    try:
        container = resolve_container(project, container_requested, record.video_encoder, variant)
        record.container = container
        record.plan_hash = compute_plan_hash(project)
        update(0.04, "Preparing render")
        render_dir = project_dir(project_id) / "renders" / render_id
        render_dir.mkdir(parents=True, exist_ok=True)

        if variant == "adult":
            details = _render_adult(project, container, render_dir, lambda p, m: update(0.05 + 0.6 * p, m))
        else:
            if target:
                temporary = target.temporary_video()
            details = _render_edited(project, variant, quality, container, render_dir, update, record, temporary)

        # Captions
        transcript = _load_transcript(project_id)
        progress(0.86, "Writing captions")
        cues = captions_mod.caption_cues(project, transcript, variant)
        srt_path = render_dir / "captions.srt"
        vtt_path = render_dir / "captions.vtt"
        from .transcripts import format_srt, format_vtt

        srt_path.write_text(format_srt(cues), encoding="utf-8")
        vtt_path.write_text(format_vtt(cues), encoding="utf-8")

        # QC
        progress(0.90, "Running QC")
        duration_ms = int((time.time() - started) * 1000)
        qc = _build_qc(project, record, variant, quality, details, cues, duration_ms)
        qc_json_path = render_dir / "qc.json"
        qc_md_path = render_dir / "qc.md"

        rel = lambda p: p.relative_to(project_dir(project_id)).as_posix() if p else None
        record.outputs = RenderOutputs(
            video=None if target else rel(details["video_out"]),
            srt=rel(srt_path),
            vtt=rel(vtt_path),
            stem_original=rel(details.get("stem_orig_out")),
            mix=rel(details.get("mix_out")),
            qc_json=rel(qc_json_path),
            qc_md=rel(qc_md_path),
        )
        record.qc = qc
        record.duration_ms = int((time.time() - started) * 1000)
        record.finished_at = now_iso()
        qc_json_path.write_text(json.dumps(qc.model_dump(), ensure_ascii=False, indent=2), encoding="utf-8")
        qc_md_path.write_text(_write_qc_md(qc, project, record), encoding="utf-8")
        if target and temporary:
            target.publish(temporary)
            temporary = None
        update(1.0, f"Done — QC {qc.overall}", status="done")

        # Mark project rendered (without clobbering slot edits made during the render).
        saved = db.get_project(project_id)
        if saved:
            saved.status = "rendered"
            db.save_project(saved)
        return record
    except Exception as exc:
        record.status = "failed"
        record.error = str(exc)
        record.message = "Render failed"
        record.finished_at = now_iso()
        record.duration_ms = int((time.time() - started) * 1000)
        db.update_render(project_id, record)
        saved = db.get_project(project_id)
        if saved:
            saved.status = "review" if saved.status == "rendering" else saved.status
            db.save_project(saved)
        raise
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)


def _load_transcript(project_id: str) -> dict | None:
    path = project_dir(project_id) / "transcript.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def preview_captions(project: Project, variant: str) -> tuple[str, str, int]:
    transcript = _load_transcript(project.id)
    cues = captions_mod.caption_cues(project, transcript, variant)
    from .transcripts import format_srt, format_vtt

    return format_srt(cues), format_vtt(cues), len(cues)
