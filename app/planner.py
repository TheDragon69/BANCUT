"""Slot planning: group detections into editable spans, build clean text, and rank phrase-bank candidates."""

from __future__ import annotations

import hashlib
import json
from functools import lru_cache

from . import cache, config, profanity
from .models import Cue, Detection, PhraseCandidate, Project, Slot, Word
from .textutil import attach_punctuation, estimate_syllables, syllables_per_second, tidy_caption
from .transcripts import TimeIndex


@lru_cache(maxsize=1)
def load_phrasebank() -> dict:
    return json.loads((config.LEXICON_DIR / "phrasebank.json").read_text(encoding="utf-8"))


def rank_candidates(language: str, slot_duration: float, intensity_hint: int, limit: int = 6) -> list[PhraseCandidate]:
    """Slot-first selection: estimate each phrase's natural duration and prefer those that fit the slot."""
    bank = load_phrasebank()["languages"].get(language, [])
    rate = syllables_per_second(language)
    hint = max(1, min(4, int(intensity_hint or 2)))
    duration = max(0.15, slot_duration)
    scored: list[PhraseCandidate] = []
    for item in bank:
        text = item["text"]
        syllables = estimate_syllables(text, language)
        est = round(syllables / rate + 0.05, 3)
        ratio = est / duration
        if 0.5 <= ratio <= 1.04:
            fit = 1.0
        elif ratio < 0.5:
            fit = max(0.0, 1.0 - (0.5 - ratio) * 1.4)
        else:
            fit = max(0.0, 1.0 - (ratio - 1.04) * 1.6)
        intensity_match = 1.0 - min(1.0, abs(int(item.get("intensity", 2)) - hint) / 4.0)
        score = max(0.0, min(1.0, 0.72 * fit + 0.28 * intensity_match))
        scored.append(
            PhraseCandidate(
                text=text,
                syllables=syllables,
                intensity=int(item.get("intensity", 2)),
                register=item.get("register", "neutral"),
                est_duration=est,
                fit_score=round(score, 3),
                tags=list(item.get("tags", [])),
                source="phrase_bank",
            )
        )
    scored.sort(key=lambda c: (-c.fit_score, c.syllables, c.text))
    return scored[:limit]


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


def _match_detection(word: Word, group: list[Detection]) -> Detection | None:
    """Find the detection behind a word. Words are often back-to-back, so overlap tolerance alone
    would attribute a word to the previous detection; prefer the detection containing its midpoint."""
    mid = (word.start + word.end) / 2.0
    for det in group:
        if det.start - 0.02 <= mid <= det.end + 0.02:
            return det
    best: Detection | None = None
    best_overlap = 0.0
    for det in group:
        overlap = min(word.end, det.end) - max(word.start, det.start)
        if overlap > best_overlap:
            best, best_overlap = det, overlap
    return best


def _build_span_text(words: list[Word], group: list[Detection], start: float, end: float) -> tuple[str, str]:
    span = [w for w in words if start - 0.02 <= (w.start + w.end) / 2.0 <= end + 0.02]
    if not span:
        text = " ".join(d.text for d in group)
        clean = " ".join(d.suggested_clean or d.text for d in group)
        return text, clean
    text_parts: list[str] = []
    clean_parts: list[str] = []
    for w in span:
        match = _match_detection(w, group)
        text_parts.append(w.word)
        if match and match.suggested_clean:
            clean_parts.append(attach_punctuation(w.word, match.suggested_clean))
        else:
            clean_parts.append(w.word)
    return tidy_caption(" ".join(text_parts)), tidy_caption(" ".join(clean_parts))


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


def refresh_slot(slot: Slot) -> Slot:
    intensity = 2 if slot.manual and slot.severity <= 1 else slot.severity
    slot.candidates = rank_candidates(slot.language, slot.end - slot.start, intensity)
    return slot


def plan_slots(
    detections: list[Detection],
    words: list[Word],
    cues: list[Cue],
    existing_slots: list[Slot] | None = None,
    default_clean_action: str = "bleep",
) -> list[Slot]:
    """Create slots from detections while preserving user decisions on unchanged spans and manual inserts."""
    existing_slots = existing_slots or []
    clean_default = default_clean_action if default_clean_action in ("mute", "bleep", "substitute") else "bleep"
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
        text, clean_text = _build_span_text(nearby, group, start, end)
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
            clean_action=clean_default,
            clean_text=clean_text,
        )
        old = old_by_key.get((round(start, 2), round(end, 2)))
        if old:
            slot.action = old.action
            slot.clean_action = old.clean_action
            slot.clean_text = old.clean_text.strip() or clean_text
            slot.dub_text = old.dub_text
            slot.voice_id = old.voice_id
            slot.approved = old.approved
            slot.notes = old.notes
        slots.append(refresh_slot(slot))
    for m in manual:
        refresh_slot(m)
        slots.append(m)
    slots.sort(key=lambda s: (s.start, s.end))
    return slots


def effective_action(slot: Slot, variant: str) -> str:
    if variant == "clean":
        if slot.manual:
            return "keep"
        # Legacy projects may keep a detection or supply an unsafe replacement.
        # Both the audio mixer and caption writer must suppress the original.
        if slot.clean_action == "keep" or (
            slot.clean_action == "substitute" and profanity.scan_text(slot.clean_text)
        ):
            return "mute"
        return slot.clean_action
    if variant == "edited":
        return slot.action
    return "keep"


def effective_text(slot: Slot, variant: str) -> str:
    action = effective_action(slot, variant)
    if action == "substitute":
        return (slot.clean_text or "").strip()
    if action in ("dub", "insert"):
        return (slot.dub_text or "").strip()
    return ""


def variant_overlaps(project: Project, variant: str) -> list[tuple[str, str]]:
    """Return pairs of edited slot ids that overlap in the given variant (render would fail)."""
    active = [s for s in sorted(project.slots, key=lambda s: (s.start, s.end)) if effective_action(s, variant) != "keep"]
    return [(a.id, b.id) for a, b in zip(active, active[1:]) if b.start < a.end - 0.001]


def tts_slots(project: Project, variant: str) -> list[tuple[Slot, str, str]]:
    """Return (slot, text, effective_action) for every slot that needs synthesized speech."""
    out: list[tuple[Slot, str, str]] = []
    if variant == "adult":
        return out
    for slot in project.slots:
        action = effective_action(slot, variant)
        if action in ("substitute", "dub", "insert"):
            out.append((slot, effective_text(slot, variant), action))
    return out


def compute_plan_hash(project: Project) -> str:
    payload = {
        "v": 1,
        "default_clean_action": project.default_clean_action,
        "tts_provider": project.tts_provider,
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
                "clean_text": s.clean_text.strip(),
                "dub_text": s.dub_text.strip(),
                "voice_id": s.voice_id,
            }
            for s in sorted(project.slots, key=lambda x: (x.start, x.end))
        ],
    }
    return cache.stable_key(payload)[:32]


def approval_is_valid(project: Project) -> bool:
    return bool(project.approved and project.approval_hash and project.approval_hash == compute_plan_hash(project))


def used_custom_voice_ids(project: Project) -> list[str]:
    ids: set[str] = set()
    for variant in ("edited", "clean"):
        for slot, text, _action in tts_slots(project, variant):
            if slot.voice_id and text:
                ids.add(slot.voice_id)
    return sorted(ids)
