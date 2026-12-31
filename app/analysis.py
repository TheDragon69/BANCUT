"""Analysis job body: audio extraction → transcript → profanity detection → slot planning."""

from __future__ import annotations

import json
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from weakref import WeakValueDictionary

from . import asr, cache, config, db, ffmpeg, planner, profanity, storage
from .models import Detection, Project
from .transcripts import load_cues, load_words

ANALYZER_VERSION = 2
_locks = WeakValueDictionary()
_locks_guard = threading.Lock()


def _cache_lock(key: str):
    """Concurrent imports of identical media share a single extraction/recognition."""
    with _locks_guard:
        return _locks.setdefault(key, threading.Lock())


@contextmanager
def _wait_for_cache(key: str, check_stop):
    """Allow a second import to pause while an identical recording is transcribing."""
    lock = _cache_lock(key)
    while not lock.acquire(timeout=0.25):
        check_stop()
    try:
        check_stop()
        yield
    finally:
        lock.release()


def _project_dir(project_id: str) -> Path:
    return config.PROJECTS_DIR / project_id


def audio_path(digest: str) -> Path:
    key = cache.stable_key({"source": digest, "clock": ffmpeg.CLOCK_VERSION})
    return config.AUDIO_CACHE_DIR / f"{key[:24]}.wav"


def _prepare_waveform(wav: Path, destination: Path) -> None:
    cached = wav.with_suffix(".peaks.json")
    with _cache_lock(cached.name):
        if cached.exists() and wav.with_suffix(".peaks.bin").exists():
            data = cached.read_bytes()
        else:
            data = json.dumps(ffmpeg.analysis_waveform(wav)).encode()
            tmp = destination.with_suffix(".tmp")
            tmp.write_bytes(data)
            tmp.replace(cached)
    destination.write_bytes(data)


def _detection_key(project: Project, source: str, words) -> str:
    return cache.stable_key(
        {
            "kind": "detect",
            "v": ANALYZER_VERSION,
            "hint": project.language_hint,
            "source": source,
            "ru": profanity.RU_LEXICON_VERSION,
            "en": profanity.EN_LEXICON_VERSION,
            "words": [[w.word, w.start, w.end, w.cue_id, w.speaker] for w in words],
        }
    )


def _asr_key(digest, model, hint, clock, revision):
    fields = {"kind": "asr", "audio": digest, "model": model, "hint": hint, "v": clock}
    if hint == "auto" and revision:
        fields["auto_revision"] = revision
    return cache.stable_key(fields)


def legacy_cache_files(project: Project) -> set[str]:
    """Recover keys still needed by projects created before ownership tracking."""
    folder = _project_dir(project.id)
    manifest = folder / "cache-files.txt"
    if manifest.exists():
        with manifest.open(encoding="utf-8") as stream:
            if stream.readline().strip() == "v1":
                return set()
    keys = set()
    digest = (project.analysis or {}).get("source_hash")
    if digest:
        keys.update({f"audio/{digest[:24]}.wav", f"audio/{digest[:24]}.peaks.json"})
        wav = audio_path(digest)
        keys.update(f"audio/{wav.with_suffix(ext).name}" for ext in (".wav", ".peaks.json", ".peaks.bin"))
    transcript_path = folder / "transcript.json"
    if transcript_path.exists():
        try:
            transcript = json.loads(transcript_path.read_bytes())
            source = transcript.get("source", "transcript")
            detection = _detection_key(project, source, load_words(transcript))
            keys.add(f"detect/{detection}.json")
            if digest and source == "asr":
                key = _asr_key(digest, transcript.get("model"), transcript.get("language_hint", project.language_hint),
                               transcript.get("clock_version", 1), transcript.get("auto_revision"))
                keys.add(f"asr/{key}.json")
        except (ValueError, KeyError, TypeError, AttributeError):
            pass
    return keys


def _load_or_create_transcript(
    project: Project,
    analysis_wav: Path,
    audio_hash: str,
    progress,
    check_stop,
    metrics,
) -> tuple[dict, bool, float]:
    """Return (transcript, from_cache, elapsed_ms)."""
    started = time.time()
    transcript_path = _project_dir(project.id) / "transcript.json"
    if transcript_path.exists():
        try:
            transcript = json.loads(transcript_path.read_text(encoding="utf-8"))
            if transcript.get("source") != "asr" or (
                transcript.get("model") == asr.asr_model_name()
                and transcript.get("language_hint", "auto") == project.language_hint
                and transcript.get("clock_version") == ffmpeg.CLOCK_VERSION
                and (project.language_hint != "auto" or transcript.get("auto_revision") == asr.AUTO_REVISION)
            ):
                return transcript, True, (time.time() - started) * 1000
        except Exception:
            pass
    key = _asr_key(audio_hash, asr.asr_model_name(), project.language_hint, ffmpeg.CLOCK_VERSION, asr.AUTO_REVISION)
    cached = config.ASR_CACHE_DIR / f"{key}.json"

    cache.track(transcript_path.parent, cached)

    def report_window(device: str, index: int, total: int) -> None:
        label = "GPU (CUDA)" if device == "cuda" else "CPU"
        progress(0.30 + 0.25 * (index - 1) / total, f"Transcribing audio · {label} · {index}/{total}")

    with _wait_for_cache(key, check_stop):
        hit = cached.exists()
        if hit:
            data = cached.read_bytes()
            transcript = json.loads(data)
        else:
            if not asr.asr_available():
                raise RuntimeError("Speech recognition is missing. Restart BANCUT to install it, then retry analysis.")
            transcript = asr.transcribe(str(analysis_wav), project.language_hint, progress_cb=report_window,
                                        checkpoint=transcript_path.parent / "checkpoint", check_stop=check_stop, metrics=metrics)
            transcript["clock_version"] = ffmpeg.CLOCK_VERSION
            transcript["language_hint"] = project.language_hint
            data = json.dumps(transcript, ensure_ascii=False, separators=(",", ":")).encode()
            tmp = transcript_path.with_suffix(".tmp")
            tmp.write_bytes(data)
            tmp.replace(cached)
    tmp = transcript_path.with_suffix(".tmp")
    tmp.write_bytes(data)
    tmp.replace(transcript_path)
    shutil.rmtree(transcript_path.parent / "checkpoint", ignore_errors=True)
    return transcript, hit, (time.time() - started) * 1000


def analyze_project(project_id: str, progress_cb=None, check_stop=None) -> dict:
    progress = progress_cb or (lambda _p, _m: None)
    check_stop = check_stop or (lambda **_: None)
    check_stop()
    timings: dict[str, float] = {}
    t_all = time.time()
    project = db.get_project(project_id, history_limit=0)
    if not project:
        raise RuntimeError("Project not found.")
    pdir = _project_dir(project_id)
    pdir.mkdir(parents=True, exist_ok=True)
    warnings: list[str] = []
    src = pdir / project.source_path

    # 1. analysis audio (16 kHz mono) cached by source content hash
    t0 = time.time()
    size = max(1, project.media.size_bytes if project.media else 0)
    audio_hash = storage.verify(project, check_stop,
                                lambda n: progress(.02 + .06 * n / size, "Verifying linked original"))
    progress(0.08, "Hashing source and preparing analysis audio")
    if project.source_identity and not (project.analysis or {}).get("source_hash"):
        project.analysis = {"source_hash": audio_hash}
        db.save_project(project, changes=set())
    analysis_wav = audio_path(audio_hash)
    cache.track(pdir, analysis_wav, analysis_wav.with_suffix(".peaks.json"), analysis_wav.with_suffix(".peaks.bin"))
    with _wait_for_cache(audio_hash, check_stop):
        audio_cached = analysis_wav.exists()
        if not audio_cached:
            tmp_wav = pdir / "analysis_16k.tmp.wav"
            seconds = project.media.duration if project.media else 0
            with storage.reserve([(pdir, int(seconds * 32200) + storage.MiB)]):
                try:
                    def monitor(position):
                        check_stop()
                        progress(.08 + .21 * min(1, position / max(1, seconds)), "Extracting analysis audio")

                    ffmpeg.extract_analysis_audio(src, tmp_wav, monitor=monitor)
                    if project.source_identity and not storage.available(project):
                        raise ValueError("Linked source changed during extraction.")
                    tmp_wav.replace(analysis_wav)
                finally:
                    tmp_wav.unlink(missing_ok=True)
    timings["audio_ms"] = round((time.time() - t0) * 1000, 1)

    # 2–3. Prepare the preview while Whisper runs. Both read the completed WAV.
    waveform_path = pdir / "waveform.json"
    check_stop()
    progress(0.30, "Resolving transcript" if project.transcript_filename else "Transcribing audio")
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="bancut-waveform") as pool:
        peaks = pool.submit(_prepare_waveform, analysis_wav, waveform_path)
        metrics = {}
        transcript, transcript_cached, transcript_ms = _load_or_create_transcript(
            project, analysis_wav, audio_hash, progress, check_stop, metrics)
        peaks.result()
    check_stop()
    timings["transcript_ms"] = round(transcript_ms, 1)

    # 4. detection (cached by transcript + lexicon versions)
    progress(0.55, "Detecting RU/EN profanity")
    t0 = time.time()
    detect_cached = False
    words = load_words(transcript)
    cues = load_cues(transcript)
    source = transcript.get("source", "transcript")
    det_key = _detection_key(project, source, words)
    cached_path = config.DETECT_CACHE_DIR / f"{det_key}.json"
    cache.track(pdir, cached_path)
    with _cache_lock(det_key):
        if cached_path.exists():
            raw = json.loads(cached_path.read_bytes())
            detections = [Detection(**d) for d in raw]
            detect_cached = True
        else:
            detections = profanity.detect_words(words, source=source, language_hint=project.language_hint)
            tmp = pdir / "detections.tmp"
            tmp.write_text(json.dumps([d.model_dump() for d in detections], ensure_ascii=False), encoding="utf-8")
            tmp.replace(cached_path)
    if not words:
        warnings.append("No speech detected in the video.")
    elif not detections:
        warnings.append("No RU/EN profanity matched the lexicon in this transcript.")
    timings["detect_ms"] = round((time.time() - t0) * 1000, 1)

    # 5. slot planning with user-decision preservation
    progress(0.80, "Planning edit slots")
    slots = planner.plan_slots(
        detections, words, cues, existing_slots=project.slots
    )

    languages: dict[str, int] = {}
    for d in detections:
        languages[d.language] = languages.get(d.language, 0) + 1

    project.detections = detections
    project.slots = slots
    project.warnings = warnings
    project.status = "review"
    project.analysis = {
        "source_hash": audio_hash,
        "clock_version": ffmpeg.CLOCK_VERSION,
        "audio_duration": ffmpeg.wav_duration(analysis_wav),
        "transcript_source": transcript.get("source"),
        "transcript_engine": transcript.get("engine"),
        "asr_model": transcript.get("model"),
        "asr_devices": transcript.get("devices", []),
        "asr_performance": metrics or None,
        "word_count": len(words),
        "cue_count": len(cues),
        "detection_count": len(detections),
        "slot_count": len(slots),
        "language_counts": languages,
        "audio_cached": audio_cached,
        "transcript_cached": transcript_cached,
        "detect_cached": detect_cached,
        "timings_ms": timings,
        "total_ms": round((time.time() - t_all) * 1000, 1),
    }
    check_stop(final=True)
    db.save_project(project)
    return project.analysis
