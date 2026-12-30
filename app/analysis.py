"""Analysis job body: audio extraction → transcript → profanity detection → slot planning."""

from __future__ import annotations

import json
import time
from pathlib import Path

from . import asr, cache, config, db, ffmpeg, planner, profanity
from .models import Detection, Project
from .transcripts import load_cues, load_words

ANALYZER_VERSION = 2


def _project_dir(project_id: str) -> Path:
    return config.PROJECTS_DIR / project_id


def _load_or_create_transcript(
    project: Project,
    analysis_wav: Path,
    audio_hash: str,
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
            ):
                return transcript, True, (time.time() - started) * 1000
        except Exception:
            pass
    key = cache.stable_key(
        {"kind": "asr", "audio": audio_hash, "model": asr.asr_model_name(), "hint": project.language_hint, "v": 1}
    )
    cached = config.ASR_CACHE_DIR / f"{key}.json"
    if cached.exists():
        transcript = json.loads(cached.read_text(encoding="utf-8"))
        transcript_path.write_text(json.dumps(transcript, ensure_ascii=False), encoding="utf-8")
        return transcript, True, (time.time() - started) * 1000
    if not asr.asr_available():
        raise RuntimeError("Speech recognition is missing. Run BANCUT.bat to install it, then retry analysis.")
    transcript = asr.transcribe(str(analysis_wav), project.language_hint)
    transcript["language_hint"] = project.language_hint
    cached.write_text(json.dumps(transcript, ensure_ascii=False), encoding="utf-8")
    transcript_path.write_text(json.dumps(transcript, ensure_ascii=False), encoding="utf-8")
    return transcript, False, (time.time() - started) * 1000


def analyze_project(project_id: str, progress_cb=None) -> dict:
    progress = progress_cb or (lambda _p, _m: None)
    timings: dict[str, float] = {}
    t_all = time.time()
    project = db.get_project(project_id)
    if not project:
        raise RuntimeError("Project not found.")
    pdir = _project_dir(project_id)
    pdir.mkdir(parents=True, exist_ok=True)
    warnings: list[str] = []
    src = pdir / project.source_path

    # 1. analysis audio (16 kHz mono) cached by source content hash
    progress(0.08, "Hashing source and preparing analysis audio")
    t0 = time.time()
    prev_hash = (project.analysis or {}).get("source_hash")
    audio_cache = config.AUDIO_CACHE_DIR / f"{prev_hash[:24]}.wav" if prev_hash else None
    if prev_hash and audio_cache and audio_cache.exists():
        audio_hash = prev_hash
        analysis_wav = audio_cache
        audio_cached = True
    else:
        audio_hash = cache.file_hash(src)
        prev_hash = audio_hash
        audio_cache = config.AUDIO_CACHE_DIR / f"{audio_hash[:24]}.wav"
        if audio_cache.exists():
            analysis_wav = audio_cache
            audio_cached = True
        else:
            tmp_wav = pdir / "analysis_16k.tmp.wav"
            ffmpeg.extract_analysis_audio(src, tmp_wav)
            tmp_wav.replace(audio_cache)
            analysis_wav = audio_cache
            audio_cached = False
    timings["audio_ms"] = round((time.time() - t0) * 1000, 1)

    # 2. waveform (for the review UI)
    waveform_path = pdir / "waveform.json"
    if not waveform_path.exists():
        waveform_path.write_text(json.dumps(ffmpeg.compute_waveform(analysis_wav)), encoding="utf-8")

    # 3. transcript: uploaded/ASR
    progress(0.30, "Resolving transcript" if project.transcript_filename else "Transcribing audio")
    transcript, transcript_cached, transcript_ms = _load_or_create_transcript(project, analysis_wav, audio_hash)
    timings["transcript_ms"] = round(transcript_ms, 1)

    # 4. detection (cached by transcript + lexicon versions)
    progress(0.55, "Detecting RU/EN profanity")
    t0 = time.time()
    detect_cached = False
    words = load_words(transcript)
    cues = load_cues(transcript)
    source = transcript.get("source", "transcript")
    det_key = cache.stable_key(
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
    cached_path = config.DETECT_CACHE_DIR / f"{det_key}.json"
    if cached_path.exists():
        raw = json.loads(cached_path.read_text(encoding="utf-8"))
        detections = [Detection(**d) for d in raw]
        detect_cached = True
    else:
        detections = profanity.detect_words(words, source=source, language_hint=project.language_hint)
        cached_path.write_text(json.dumps([d.model_dump() for d in detections], ensure_ascii=False), encoding="utf-8")
    if not words:
        warnings.append("No speech detected in the video.")
    elif not detections:
        warnings.append("No RU/EN profanity matched the lexicon in this transcript. Add manual spans if needed.")
    timings["detect_ms"] = round((time.time() - t0) * 1000, 1)

    # 5. slot planning with user-decision preservation
    progress(0.80, "Planning edit slots")
    slots = planner.plan_slots(
        detections, words, cues, existing_slots=project.slots, default_clean_action=project.default_clean_action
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
        "transcript_source": transcript.get("source"),
        "transcript_engine": transcript.get("engine"),
        "asr_model": transcript.get("model"),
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
    db.save_project(project)
    return project.analysis
