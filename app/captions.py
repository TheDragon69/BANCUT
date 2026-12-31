"""Variant-aware caption generation: omit muted words from captions."""

from __future__ import annotations

import re

from .models import Cue, Project, Slot, Word
from .planner import effective_action
from .textutil import tidy_caption
from .transcripts import TimeIndex

_EMPTY_RE = re.compile(r"^[\W_]*$", re.UNICODE)
_SLOT_PADDING = 0.015


def _inside_slot(word: Word, slot: Slot) -> bool:
    mid = (word.start + word.end) / 2.0
    return slot.start - _SLOT_PADDING <= mid <= slot.end + _SLOT_PADDING


def caption_cues(project: Project, transcript: dict | None, variant: str) -> list[Cue]:
    cues = [Cue(**c) for c in (transcript or {}).get("cues", [])]
    words = [Word(**w) for w in (transcript or {}).get("words", [])]
    slots = [s for s in project.slots if effective_action(s, variant) == "mute"]
    slot_times = TimeIndex((s.start - _SLOT_PADDING, s.end + _SLOT_PADDING) for s in slots)
    by_cue: dict[int, list[Word]] = {}
    for w in words:
        if w.cue_id is not None:
            by_cue.setdefault(w.cue_id, []).append(w)
    for wl in by_cue.values():
        wl.sort(key=lambda w: (w.start, w.end))

    out: list[Cue] = []
    for cue in cues:
        cue_words = by_cue.get(cue.id, [])
        if not cue_words:
            # With no word-level timing, omit the whole affected cue.
            if not any(s.start < cue.end and s.end > cue.start for s in slots[slot_times.candidates(cue.start, cue.end)]):
                out.append(cue)
            continue
        parts = []
        for word in cue_words:
            mid = (word.start + word.end) / 2
            if not any(_inside_slot(word, s) for s in slots[slot_times.candidates(mid, mid)]):
                parts.append(word.word)
        text = tidy_caption(" ".join(parts))
        if not text or _EMPTY_RE.match(text):
            continue
        out.append(Cue(id=len(out), start=cue.start, end=cue.end, text=text, speaker=cue.speaker))

    out.sort(key=lambda c: (c.start, c.end))
    return [Cue(id=i, start=c.start, end=c.end, text=c.text, speaker=c.speaker) for i, c in enumerate(out)]


def profanity_in_captions(cues: list[Cue]) -> list[dict]:
    from .profanity import scan_text

    hits: list[dict] = []
    for cue in cues:
        for hit in scan_text(cue.text):
            hits.append({"cue_id": cue.id, "cue_text": cue.text, **hit})
    return hits
