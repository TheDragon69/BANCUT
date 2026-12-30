"""Shared test helpers and fixtures-in-code for BANCUT's pytest suite."""

from __future__ import annotations

import time
from pathlib import Path

from app import planner
from app.models import Cue, Detection, MediaInfo, Project, Slot, Word

# Cue 1: one flagged word inside a sentence.
# Cue 2: two flagged words in the same cue (grouped into one span with punctuation kept).
# Cue 3: Russian flagged word with morphology.
DEMO_SRT = """1
00:00:00,500 --> 00:00:02,200
This is fucking unbelievable!

2
00:00:02,600 --> 00:00:04,200
You are a bitch, asshole!

3
00:00:04,800 --> 00:00:06,600
Что за хуйня тут происходит?
"""


def wait_job(client, job_id: str, timeout: float = 180.0) -> dict:
    deadline = time.time() + timeout
    last: dict | None = None
    while time.time() < deadline:
        res = client.get(f"/api/jobs/{job_id}")
        res.raise_for_status()
        last = res.json()
        if last["status"] in ("done", "failed"):
            return last
        time.sleep(0.05)
    raise AssertionError(f"job {job_id} did not finish within {timeout}s: {last}")


def upload_project(
    client,
    video_path: Path,
    transcript: str = DEMO_SRT,
    *,
    title: str = "Demo clip",
    mode: str = "dub",
    language_hint: str = "en",
    wait: bool = True,
) -> tuple[str, dict]:
    files = {
        "file": (video_path.name, video_path.read_bytes(), "video/mp4"),
        "transcript": ("captions.srt", transcript.encode("utf-8"), "text/plain"),
    }
    res = client.post(
        "/api/projects",
        files=files,
        data={"title": title, "mode": mode, "language_hint": language_hint},
    )
    assert res.status_code == 201, res.text
    body = res.json()
    project_id = body["project"]["id"]
    if wait:
        job = wait_job(client, body["job"]["id"])
        assert job["status"] == "done", job
    return project_id, body


def slot_by_text(project: dict, needle: str) -> dict:
    for slot in project["slots"]:
        if needle.lower() in slot["text"].lower():
            return slot
    raise AssertionError(f"no slot containing {needle!r}: {[s['text'] for s in project['slots']]}")


def make_words(text: str, start: float, end: float, cue_id: int | None = 0, speaker: str | None = None) -> list[Word]:
    """Split text into evenly-timed word tokens (one token per whitespace-separated item)."""
    tokens = text.split()
    step = (end - start) / max(1, len(tokens))
    return [
        Word(
            word=tok,
            start=round(start + i * step, 3),
            end=round(start + (i + 1) * step, 3),
            cue_id=cue_id,
            speaker=speaker,
        )
        for i, tok in enumerate(tokens)
    ]


def make_detection(
    text: str,
    start: float,
    end: float,
    *,
    language: str = "en",
    severity: int = 3,
    suggested_clean: str = "fudge",
    cue_id: int | None = 0,
    speaker: str | None = None,
    id_: str = "d001",
) -> Detection:
    return Detection(
        id=id_,
        start=start,
        end=end,
        text=text,
        lemma=text.lower(),
        language=language,  # type: ignore[arg-type]
        severity=severity,
        confidence=0.97,
        cue_id=cue_id,
        speaker=speaker,
        reason=f"lexicon:'{text.lower()}'",
        suggested_clean=suggested_clean,
    )


def make_slot(
    slot_id: str,
    start: float,
    end: float,
    *,
    text: str = "fucking",
    language: str = "en",
    action: str = "keep",
    clean_action: str = "bleep",
    clean_text: str = "fudge",
    dub_text: str = "",
    voice_id: str | None = None,
    manual: bool = False,
) -> Slot:
    return Slot(
        id=slot_id,
        start=start,
        end=end,
        text=text,
        language=language,  # type: ignore[arg-type]
        action=action,  # type: ignore[arg-type]
        clean_action=clean_action,  # type: ignore[arg-type]
        clean_text=clean_text,
        dub_text=dub_text,
        voice_id=voice_id,
        manual=manual,
    )


def make_project(
    project_id: str = "p_test",
    slots: list[Slot] | None = None,
    *,
    duration: float = 10.0,
    title: str = "Test clip",
    **overrides,
) -> Project:
    media = MediaInfo(
        duration=duration,
        width=640,
        height=360,
        fps=25.0,
        video_codec="h264",
        audio_codec="aac",
        sample_rate=48000,
        channels=2,
        container="mp4",
        size_bytes=12345,
        has_video=True,
        has_audio=True,
    )
    data = dict(
        id=project_id,
        title=title,
        source_filename="clip.mp4",
        source_path="source.mp4",
        media=media,
        status="review",
        slots=slots or [],
        created_at="2026-01-01T00:00:00+00:00",
        updated_at="2026-01-01T00:00:00+00:00",
    )
    data.update(overrides)
    return Project(**data)


def approve(project: Project) -> Project:
    """Simulate a human approval of the project's current plan (in memory)."""
    project.approved = True
    project.approved_by = "Test Reviewer"
    project.approved_at = "2026-01-01T00:00:00+00:00"
    project.approval_hash = planner.compute_plan_hash(project)
    return project
