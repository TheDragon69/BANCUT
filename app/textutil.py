"""Small language helpers shared by the planner, captions and TTS placeholder."""

from __future__ import annotations

import re

_RU_VOWELS = set("аеёиоуыэюя")
_EN_VOWEL_GROUP = re.compile(r"[aeiouy]+", re.IGNORECASE)


def estimate_syllables(text: str, language: str) -> int:
    words = re.findall(r"[A-Za-zА-Яа-яЁё]+", text or "")
    if not words:
        return max(1, len((text or "").split()))
    total = 0
    for word in words:
        low = word.lower()
        if language == "ru":
            count = sum(1 for ch in low if ch in _RU_VOWELS)
        else:
            count = len(_EN_VOWEL_GROUP.findall(low))
            if low.endswith("e") and not low.endswith(("le", "ee", "ye")) and count > 1:
                count -= 1
            if low.endswith("ed") and not low.endswith(("ted", "ded")) and count > 1:
                count -= 1
        total += max(1, count)
    return max(1, total)


def syllables_per_second(language: str) -> float:
    return 4.7 if language == "ru" else 4.2


def attach_punctuation(original: str, replacement: str) -> str:
    """Keep leading/trailing punctuation from the profane surface on its replacement."""
    m = re.match(r"^([^\w]*)(.*?)([^\w]*)$", original, flags=re.UNICODE)
    if not m:
        return replacement
    lead, _core, trail = m.groups()
    return f"{lead}{replacement}{trail}"


def strip_punct(token: str) -> str:
    return re.sub(r"^[^\w]+|[^\w]+$", "", token, flags=re.UNICODE).strip("_")


def tidy_caption(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s+([,.!?;:…])", r"\1", text)
    text = re.sub(r"([(\[])\s+", r"\1", text)
    text = re.sub(r"\s+([)\]])", r"\1", text)
    return text.strip()
