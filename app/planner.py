"""Group detections and preserve manual mute decisions across analysis."""

from __future__ import annotations

import hashlib

from . import cache
from .models import Cue, Detection, Project, Slot, Word
from .textutil import tidy_caption
from .transcripts import TimeIndex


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


def _context_for(group: list[Detection], words: list[Word], cues: dict[int, Cue]) -> str:
    first, last = group[0], group[-1]
    cue = cues.get(first.cue_id) if first.cue_id is not None else None
    if cue and cue.text:
        return cue.text
    ordered = sorted(words, key=lambda w: (w.start, w.end))
    if not ordered:
        return " ".join(d.text for d in group)
    idxs = [i for i, w in enumerate(ordered) if first.start - 0.02 <= (w.start + w.end) / 2.0 <= last.end + 0.02]
    if not idxs:
        return " ".join(d.text for d in group)
    lo = max(0, idxs[0] - 3)
    hi = min(len(ordered), idxs[-1] + 4)
    return " ".join(w.word for w in ordered[lo:hi])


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
    word_times = TimeIndex((w.start, w.end) for w in words)
    cue_by_id = {c.id: c for c in reversed(cues)}
    for group in group_detections(detections):
        start = round(min(d.start for d in group), 3)
        end = round(max(d.end for d in group), 3)
        if end <= start:
            end = round(start + 0.05, 3)
        nearby = words[word_times.candidates(start - 0.02, end + 0.02)]
        span = [w.word for w in nearby if start - .02 <= (w.start + w.end) / 2 <= end + .02]
        text = tidy_caption(" ".join(span or [d.text for d in group]))
        sid = _slot_id(start, end)
        while sid in used_ids:
            sid += "x"
        used_ids.add(sid)
        first = group[0]
        slot = Slot(
            id=sid,
            start=start,
            end=end,
            text=text,
            context=_context_for(group, words, cue_by_id),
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
    for m in manual:
        slots.append(m)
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
