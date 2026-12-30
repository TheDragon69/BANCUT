"""Lexicon + morphology + context-rule profanity detector for Russian and English.

The detector is deliberately transparent: every hit names the lexicon entry and the context
rule that produced its confidence. A transformer context classifier can be layered on top by
re-scoring detections; the rule layer stays as the explainable baseline and false-positive gate.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache

from . import config
from .models import Detection, Word

_TOKEN_RE = re.compile(r"[A-Za-zА-Яа-яЁё]+(?:-[A-Za-zА-Яа-яЁё]+)*")
_EDGE_STRIP_RE = re.compile(r"^[^\w]+|[^\w]+$", re.UNICODE)
_CYRILLIC_RE = re.compile(r"[а-яё]", re.IGNORECASE)
_LATIN_RE = re.compile(r"[a-z]", re.IGNORECASE)


@dataclass(frozen=True)
class LexEntry:
    key: str
    language: str
    regex: re.Pattern
    severity: int
    category: str
    suggested_clean: str
    ambiguity: float
    note: str = ""
    context: str = ""


def _load_lexicon() -> tuple[dict[str, list[LexEntry]], int]:
    by_language: dict[str, list[LexEntry]] = {}
    version = 0
    for lang in ("en", "ru"):
        payload = json.loads((config.LEXICON_DIR / f"profanity_{lang}.json").read_text(encoding="utf-8"))
        version = max(version, int(payload.get("version", 1)))
        entries: list[LexEntry] = []
        for item in payload["entries"]:
            entries.append(
                LexEntry(
                    key=item["key"],
                    language=lang,
                    regex=re.compile(item["pattern"], re.IGNORECASE),
                    severity=int(item["severity"]),
                    category=item.get("category", "profanity"),
                    suggested_clean=item.get("suggested_clean", ""),
                    ambiguity=float(item.get("ambiguity", 0.05)),
                    note=item.get("note", ""),
                    context=item.get("context", ""),
                )
            )
        by_language[lang] = entries
    return by_language, version


LEXICON, LEXICON_VERSION = _load_lexicon()
RU_LEXICON_VERSION = json.loads((config.LEXICON_DIR / "profanity_ru.json").read_text(encoding="utf-8")).get("version", 1)
EN_LEXICON_VERSION = json.loads((config.LEXICON_DIR / "profanity_en.json").read_text(encoding="utf-8")).get("version", 1)


def strip_token(surface: str) -> str:
    return _EDGE_STRIP_RE.sub("", surface or "").strip("_")


def normalize(token: str) -> str:
    return token.lower().replace("ё", "е").replace("’", "'").replace("`", "'")


def script_language(text: str) -> str | None:
    if _CYRILLIC_RE.search(text):
        return "ru"
    if _LATIN_RE.search(text):
        return "en"
    return None


@lru_cache(maxsize=1)
def _morph():
    try:
        import pymorphy3

        return pymorphy3.MorphAnalyzer()
    except Exception:  # pragma: no cover - optional dependency
        return None


def lemma_for(token: str, language: str, fallback: str) -> str:
    if language != "ru":
        return fallback
    morph = _morph()
    if morph is None:
        return fallback
    try:
        parsed = morph.parse(token.replace("ё", "е"))
        if parsed:
            return parsed[0].normal_form
    except Exception:  # pragma: no cover - dictionary edge cases
        pass
    return fallback


def _match_entry(norm: str, language: str) -> LexEntry | None:
    for entry in LEXICON.get(language, []):
        if entry.regex.fullmatch(norm):
            return entry
    return None


def _apply_context(
    entry: LexEntry,
    surface: str,
    norm: str,
    prev_norm: str,
    next_norm: str,
    sentence_initial: bool,
) -> tuple[float | None, str]:
    """Return (confidence override or None, context reason). confidence None with reason 'skip' drops the hit."""
    confidence = round(max(0.05, 1.0 - entry.ambiguity), 2)
    reason = f"lexicon:'{entry.key}'"

    if entry.context == "proper_name":
        if surface[:1].isupper() and not surface.isupper():
            return 0.5, reason + "; capitalised like a name (Dick) — verify"
        return confidence, reason

    if entry.context == "cat_context":
        if next_norm in {"cat", "cats", "willow", "willows", "foot", "footing"}:
            return None, "skip"
        return confidence, reason + "; not followed by cat/willow"

    if entry.context == "bloody_literal":
        return 0.5, reason + "; British intensifier or literal ('bloody hands') — verify"

    if entry.context == "suki_ambiguous":
        if norm == "суки":
            return 0.7, reason + "; also genitive of 'сук' (bough)"
        return confidence, reason

    if entry.ambiguity >= 0.4:
        reason += "; often non-profane in context — verify"
    return confidence, reason


def detect_token(
    surface: str,
    *,
    prev_norm: str = "",
    next_norm: str = "",
    sentence_initial: bool = True,
    language_hint: str = "auto",
) -> tuple[LexEntry, str, float, str] | None:
    """Detect a single surface token. Returns (entry, matched_token, confidence, reason) or None."""
    token = strip_token(surface)
    if not token:
        return None
    parts = [token]
    if "-" in token:
        parts.extend(p for p in token.split("-") if p)
    for part in parts:
        language = script_language(part)
        if not language:
            continue
        norm = normalize(part)
        entry = _match_entry(norm, language)
        if not entry:
            continue
        confidence, reason = _apply_context(entry, part, norm, prev_norm, next_norm, sentence_initial)
        if confidence is None:
            continue
        return entry, part, confidence, reason
    return None


def detect_words(
    words: list[Word],
    *,
    source: str = "transcript",
    language_hint: str = "auto",
    id_prefix: str = "d",
) -> list[Detection]:
    detections: list[Detection] = []
    ordered = sorted(words, key=lambda w: (w.start, w.end))
    norms = [normalize(strip_token(w.word)) for w in ordered]
    for i, word in enumerate(ordered):
        prev_surface = ordered[i - 1].word if i > 0 else ""
        next_surface = ordered[i + 1].word if i + 1 < len(ordered) else ""
        prev_norm = norms[i - 1] if i > 0 else ""
        next_norm = norms[i + 1] if i + 1 < len(ordered) else ""
        prev_is_break = (i == 0) or bool(re.search(r"[.!?…:;]\s*$", prev_surface)) or (
            ordered[i - 1].cue_id != word.cue_id
        )
        # Only treat the previous word as sentence context when it is in the same cue/phrase.
        same_cue_prev = i > 0 and ordered[i - 1].cue_id == word.cue_id
        ctx_prev = prev_norm if same_cue_prev else ""
        result = detect_token(
            word.word,
            prev_norm=ctx_prev,
            next_norm=next_norm,
            sentence_initial=prev_is_break,
            language_hint=language_hint,
        )
        if not result:
            continue
        entry, matched, confidence, reason = result
        language = entry.language
        lemma = lemma_for(matched, language, entry.key)
        start = max(0.0, float(word.start))
        end = max(start + 0.02, float(word.end))
        detections.append(
            Detection(
                id=f"{id_prefix}{len(detections) + 1:03d}",
                start=round(start, 3),
                end=round(end, 3),
                text=matched,
                lemma=lemma,
                language=language,
                severity=entry.severity,
                confidence=confidence,
                category=entry.category,
                source=source,
                cue_id=word.cue_id,
                speaker=word.speaker,
                reason=reason,
                suggested_clean=entry.suggested_clean,
                needs_review=confidence < 0.6,
            )
        )
    return detections


def scan_text(text: str) -> list[dict]:
    """Lightweight scan used for metadata / caption preflight."""
    hits: list[dict] = []
    tokens = _TOKEN_RE.findall(text or "")
    for i, surface in enumerate(tokens):
        prev_norm = normalize(tokens[i - 1]) if i > 0 else ""
        next_norm = normalize(tokens[i + 1]) if i + 1 < len(tokens) else ""
        result = detect_token(surface, prev_norm=prev_norm, next_norm=next_norm)
        if result:
            entry, matched, confidence, reason = result
            hits.append(
                {
                    "text": matched,
                    "language": entry.language,
                    "severity": entry.severity,
                    "confidence": confidence,
                    "suggested_clean": entry.suggested_clean,
                    "reason": reason,
                }
            )
    return hits
