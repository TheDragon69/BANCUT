"""Group detections and preserve manual mute decisions across analysis."""

from __future__ import annotations

import hashlib
from bisect import bisect_left, bisect_right
from functools import cached_property

from . import cache
from .models import Cue, Detection, Project, Slot, Word
from .textutil import tidy_caption


def group_detections(detections: list[Detection], gap: float = 0.35) -> list[list[Detection]]:
    ordered = sorted(detections, key=lambda d: (d.start, d.end))
    groups: list[list[Detection]] = []
    for det in ordered:
        if groups:
            current = groups[-1]
            last = current[-1]
            same_context = (
                last.language == det.language
                and last.speaker == det.speaker
                and (last.cue_id is None or det.cue_id is None or last.cue_id == det.cue_id)
            )
            if same_context and det.start - last.end <= gap and det.start >= last.end - 0.12:
                current.append(det)
                continue
        groups.append([det])
    return groups


def _slot_id(start: float, end: float) -> str:
    return "s" + hashlib.sha1(f"{start:.2f}-{end:.2f}".encode("utf-8")).hexdigest()[:8]


class _WordIndex:
    """Find words by midpoint, retaining input order for text and time order for context."""

    def __init__(self, words: list[Word]):
        self.words = words
        self.by_midpoint = sorted(((w.start + w.end) / 2, i) for i, w in enumerate(words))

    def indices(self, start: float, end: float) -> list[int]:
        lo = bisect_left(self.by_midpoint, (start - .02, -1))
        hi = bisect_right(self.by_midpoint, (end + .02, len(self.words)))
        return [i for _, i in self.by_midpoint[lo:hi]]

    @cached_property
    def chronological(self) -> tuple[list[int], list[int]]:
        # Only needed for detections without a usable subtitle cue.
        order = sorted(range(len(self.words)), key=lambda i: (self.words[i].start, self.words[i].end))
        rank = [0] * len(order)
        for position, i in enumerate(order):
            rank[i] = position
        return order, rank

    def context(self, group: list[Detection]) -> str:
        indices = self.indices(group[0].start, group[-1].end)
        if not indices:
            return " ".join(d.text for d in group)
        order, rank = self.chronological
        positions = [rank[i] for i in indices]
        neighbors = order[max(0, min(positions) - 3):max(positions) + 4]
        return " ".join(self.words[i].word for i in neighbors)


def plan_slots(
    detections: list[Detection],
    words: list[Word],
    cues: list[Cue],
    existing_slots: list[Slot] | None = None,
) -> list[Slot]:
    """Create slots from detections while preserving user decisions on unchanged spans and manual slots."""
    existing_slots = existing_slots or []
    old_by_key = {(round(s.start, 2), round(s.end, 2)): s for s in existing_slots if not s.manual}
    manual = [s.model_copy(deep=True) for s in existing_slots if s.manual]
    slots: list[Slot] = []
    used_ids: set[str] = set()
    if not detections:
        return sorted(manual, key=lambda s: (s.start, s.end))
    word_index = _WordIndex(words)
    cue_by_id = {c.id: c for c in reversed(cues)}
    for group in group_detections(detections):
        start = round(min(d.start for d in group), 3)
        end = round(max(d.end for d in group), 3)
        if end <= start:
            end = round(start + 0.05, 3)
        span = [words[i].word for i in sorted(word_index.indices(start, end))]
        text = tidy_caption(" ".join(span or [d.text for d in group]))
        sid = _slot_id(start, end)
        while sid in used_ids:
            sid += "x"
        used_ids.add(sid)
        first = group[0]
        cue = cue_by_id.get(first.cue_id)
        slot = Slot(
            id=sid,
            start=start,
            end=end,
            text=text,
            context=cue.text if cue and cue.text else word_index.context(group),
            language=first.language,
            severity=max(d.severity for d in group),
            confidence=round(min(d.confidence for d in group), 2),
            speaker=first.speaker,
            detection_ids=[d.id for d in group],
            source=first.source,
            action="keep",
        )
        old = old_by_key.get((round(start, 2), round(end, 2)))
        if old:
            slot.action = old.action
            slot.approved = old.approved
            slot.notes = old.notes
        slots.append(slot)
    slots.extend(manual)
    slots.sort(key=lambda s: (s.start, s.end))
    return slots


def effective_action(slot: Slot, variant: str) -> str:
    if variant == "clean":
        return "keep" if slot.manual else "mute"
    return slot.action if variant == "edited" else "keep"


def variant_overlaps(project: Project, variant: str) -> list[tuple[str, str]]:
    """Return pairs of edited slot ids that overlap in the given variant (render would fail)."""
    active = [s for s in sorted(project.slots, key=lambda s: (s.start, s.end)) if effective_action(s, variant) != "keep"]
    return [(a.id, b.id) for a, b in zip(active, active[1:]) if b.start < a.end - 0.001]


def compute_plan_hash(project: Project) -> str:
    payload = {
        "v": 2,
        "default_clean_action": project.default_clean_action,
        "target_lufs": project.target_lufs,
        "max_true_peak": project.max_true_peak,
        "slots": [
            {
                "id": s.id,
                "start": round(s.start, 3),
                "end": round(s.end, 3),
                "text": s.text,
                "action": s.action,
                "clean_action": s.clean_action,
            }
            for s in sorted(project.slots, key=lambda x: (x.start, x.end))
        ],
    }
    return cache.stable_key(payload)[:32]


def approval_is_valid(project: Project) -> bool:
    return bool(project.approved and project.approval_hash and project.approval_hash == compute_plan_hash(project))
