"""Variant-aware caption generation: clean captions drop/bleep/substitute target words, dubs replace them."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .models import Cue, Project, Slot, Word
from .planner import effective_action
from .textutil import tidy_caption
from .transcripts import TimeIndex

_EMPTY_RE = re.compile(r"^[\W_]*$", re.UNICODE)
_SLOT_PADDING = 0.015


@dataclass
class _Replacement:
    slot: Slot
    owner_cue: int | None
    text: str | None  # None = keep the original words untouched


def _slot_replacement(slot: Slot, variant: str) -> str | None:
    """Caption text replacing the slot's word run. None means keep original words."""
    action = effective_action(slot, variant)
    if action == "keep":
        return None
    if action == "mute":
        return ""
    if action == "bleep":
        return "[bleep]"
    if action == "substitute":
        return (slot.clean_text or "").strip()
    if action == "dub":
        return (slot.dub_text or "").strip()
    if action == "insert":
        added = (slot.dub_text or "").strip()
        if slot.manual:
            return added
        return f"{slot.text} {added}".strip()
    return None


def _inside_slot(word: Word, slot: Slot) -> bool:
    mid = (word.start + word.end) / 2.0
    return slot.start - _SLOT_PADDING <= mid <= slot.end + _SLOT_PADDING


def caption_cues(project: Project, transcript: dict | None, variant: str) -> list[Cue]:
    cues = [Cue(**c) for c in (transcript or {}).get("cues", [])]
    words = [Word(**w) for w in (transcript or {}).get("words", [])]
    slots = [s for s in project.slots if slot_is_caption_relevant(s, variant)]
    cue_times = TimeIndex((c.start, c.end) for c in cues)
    replacements: list[_Replacement] = []
    for slot in slots:
        owner: int | None = None
        best_overlap = 0.0
        for cue in cues[cue_times.candidates(slot.start, slot.end)]:
            overlap = min(slot.end, cue.end) - max(slot.start, cue.start)
            if overlap > best_overlap:
                best_overlap = overlap
                owner = cue.id
        text = _slot_replacement(slot, variant)
        if text is not None:
            replacements.append(_Replacement(slot=slot, owner_cue=owner, text=text))

    slot_times = TimeIndex((r.slot.start - _SLOT_PADDING, r.slot.end + _SLOT_PADDING) for r in replacements)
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
            # Cue without word timings: fall back to full-cue replacement when a slot owns it.
            owned = [r for r in replacements if r.owner_cue == cue.id]
            if not owned:
                out.append(cue)
            else:
                text = " ".join(r.text or "" for r in owned)
                text = tidy_caption(text)
                if text and not _EMPTY_RE.match(text):
                    out.append(Cue(id=len(out), start=cue.start, end=cue.end, text=text, speaker=cue.speaker))
            continue
        parts: list[str] = []
        i = 0
        while i < len(cue_words):
            w = cue_words[i]
            mid = (w.start + w.end) / 2.0
            nearby = replacements[slot_times.candidates(mid, mid)]
            hit = next((r for r in nearby if _inside_slot(w, r.slot)), None)
            if hit is None:
                parts.append(w.word)
                i += 1
                continue
            if hit.owner_cue == cue.id and hit.text:
                parts.append(hit.text)
            j = i + 1
            while j < len(cue_words) and _inside_slot(cue_words[j], hit.slot):
                j += 1
            i = j
        text = tidy_caption(" ".join(parts))
        if not text or _EMPTY_RE.match(text):
            continue
        out.append(Cue(id=len(out), start=cue.start, end=cue.end, text=text, speaker=cue.speaker))

    # Replacements for slots that no existing cue covers become their own caption cues.
    covered = {r.slot.id for r in replacements if r.owner_cue is not None}
    for r in replacements:
        if r.slot.id in covered:
            continue
        text = tidy_caption(r.text or "")
        if text and not _EMPTY_RE.match(text):
            out.append(Cue(id=len(out), start=r.slot.start, end=r.slot.end, text=text))
    out.sort(key=lambda c: (c.start, c.end))
    return [Cue(id=i, start=c.start, end=c.end, text=c.text, speaker=c.speaker) for i, c in enumerate(out)]


def slot_is_caption_relevant(slot: Slot, variant: str) -> bool:
    action = effective_action(slot, variant)
    if action == "keep":
        return False
    if action == "insert" and not (slot.dub_text or "").strip():
        return False
    return True


def profanity_in_captions(cues: list[Cue]) -> list[dict]:
    from .profanity import scan_text

    hits: list[dict] = []
    for cue in cues:
        for hit in scan_text(cue.text):
            hits.append({"cue_id": cue.id, "cue_text": cue.text, **hit})
    return hits
