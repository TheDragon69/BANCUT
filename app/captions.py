"""Variant-aware caption generation: omit muted words from captions."""

from __future__ import annotations

import re
from bisect import bisect_right
from collections import defaultdict

from .models import Cue, Project, Word
from .planner import effective_action
from .textutil import tidy_caption
from .transcripts import TimeIndex, load_cues, load_words

_EMPTY_RE = re.compile(r"^[\W_]*$", re.UNICODE)
_SLOT_PADDING = 0.015


def caption_cues(project: Project, transcript: dict | None, variant: str) -> list[Cue]:
    cues = sorted(load_cues(transcript), key=lambda c: (c.start, c.end))
    slots = sorted((s for s in project.slots if effective_action(s, variant) == "mute"), key=lambda s: s.start)
    slot_times = TimeIndex((s.start - _SLOT_PADDING, s.end + _SLOT_PADDING) for s in slots)

    def muted(word: Word) -> bool:
        # Among slots starting by the midpoint, the largest end covers nested mutes.
        mid = (word.start + word.end) / 2
        count = bisect_right(slot_times.starts, mid)
        return count > 0 and slot_times.ends[count - 1] >= mid

    by_cue: dict[int, list[Word]] = defaultdict(list)
    for w in load_words(transcript):
        if w.cue_id is not None:
            by_cue[w.cue_id].append(w)

    out: list[Cue] = []
    for cue in cues:
        cue_words = by_cue.get(cue.id)
        if cue_words:
            cue_words.sort(key=lambda w: (w.start, w.end))
            text = tidy_caption(" ".join(w.word for w in cue_words if not muted(w)))
            if not text or _EMPTY_RE.match(text):
                continue
        else:
            # Untimed cues use strict overlap, without the word midpoint padding.
            nearby = slots[slot_times.candidates(cue.start, cue.end)]
            if any(s.start < cue.end and s.end > cue.start for s in nearby):
                continue
            text = cue.text
        out.append(Cue(id=len(out), start=cue.start, end=cue.end, text=text, speaker=cue.speaker))
    return out


def profanity_in_captions(cues: list[Cue]) -> list[dict]:
    from .profanity import scan_text

    hits: list[dict] = []
    for cue in cues:
        for hit in scan_text(cue.text):
            hits.append({"cue_id": cue.id, "cue_text": cue.text, **hit})
    return hits
