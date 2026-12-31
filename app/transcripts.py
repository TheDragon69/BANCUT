"""Transcript parsing (SRT / VTT / JSON), word-timing estimation and caption rendering."""

from __future__ import annotations

import json
import re
from bisect import bisect_left, bisect_right
from collections.abc import Iterable
from typing import Any

from .models import Cue, Word

_TIME_RE = re.compile(
    r"(?P<h>\d{1,3}):(?P<m>\d{2}):(?P<s>\d{2})[.,](?P<ms>\d{1,3})\s*-->\s*"
    r"(?P<h2>\d{1,3}):(?P<m2>\d{2}):(?P<s2>\d{2})[.,](?P<ms2>\d{1,3})"
)
_VTT_TIME_RE = re.compile(
    r"(?:(?P<h>\d{1,3}):)?(?P<m>\d{2}):(?P<s>\d{2})[.](?P<ms>\d{1,3})\s*-->\s*"
    r"(?:(?P<h2>\d{1,3}):)?(?P<m2>\d{2}):(?P<s2>\d{2})[.](?P<ms2>\d{1,3})"
)
_TAG_RE = re.compile(r"<[^>]+>|\{\\[^}]*\}")
_SENTENCE_END_RE = re.compile(r"[.!?…][\"'»)\]]*$")


class TimeIndex:
    """Narrow timeline scans without reordering overlapping or imported items."""

    def __init__(self, intervals: Iterable[tuple[float, float]]):
        self.starts = []
        self.ends = []
        for start, end in intervals:
            self.starts.append(start)
            self.ends.append(max(self.ends[-1], end) if self.ends else end)
        # Prefix maxima and suffix minima also bound nested or unsorted items.
        for i in range(len(self.starts) - 2, -1, -1):
            self.starts[i] = min(self.starts[i], self.starts[i + 1])

    def candidates(self, start: float, end: float) -> slice:
        return slice(bisect_left(self.ends, start), bisect_right(self.starts, end))


def _ms(value: str) -> float:
    return int(value.ljust(3, "0")[:3]) / 1000.0


def _clean_text(text: str) -> str:
    text = _TAG_RE.sub("", text)
    text = text.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    return re.sub(r"\s+", " ", text).strip()


def parse_srt(text: str) -> list[Cue]:
    text = text.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")
    cues: list[Cue] = []
    for block in re.split(r"\n{2,}", text):
        lines = [ln for ln in block.split("\n") if ln.strip()]
        if not lines:
            continue
        time_idx = next((i for i, ln in enumerate(lines) if _TIME_RE.search(ln)), None)
        if time_idx is None:
            continue
        m = _TIME_RE.search(lines[time_idx])
        assert m is not None
        start = int(m.group("h")) * 3600 + int(m.group("m")) * 60 + int(m.group("s")) + _ms(m.group("ms"))
        end = int(m.group("h2")) * 3600 + int(m.group("m2")) * 60 + int(m.group("s2")) + _ms(m.group("ms2"))
        body = _clean_text(" ".join(lines[time_idx + 1 :]))
        if body and end > start:
            cues.append(Cue(id=len(cues), start=round(start, 3), end=round(end, 3), text=body))
    return cues


def parse_vtt(text: str) -> list[Cue]:
    text = text.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")
    cues: list[Cue] = []
    for block in re.split(r"\n{2,}", text):
        lines = [ln for ln in block.split("\n") if ln.strip()]
        if not lines:
            continue
        if lines[0].strip().upper().startswith(("WEBVTT", "NOTE", "STYLE", "REGION")):
            if lines[0].strip().upper().startswith("WEBVTT") and len(lines) > 1:
                lines = lines[1:]
            else:
                continue
        time_idx = next((i for i, ln in enumerate(lines) if _VTT_TIME_RE.search(ln)), None)
        if time_idx is None:
            continue
        m = _VTT_TIME_RE.search(lines[time_idx])
        assert m is not None
        start = int(m.group("h") or 0) * 3600 + int(m.group("m")) * 60 + int(m.group("s")) + _ms(m.group("ms"))
        end = int(m.group("h2") or 0) * 3600 + int(m.group("m2")) * 60 + int(m.group("s2")) + _ms(m.group("ms2"))
        body = _clean_text(" ".join(lines[time_idx + 1 :]))
        if body and end > start:
            cues.append(Cue(id=len(cues), start=round(start, 3), end=round(end, 3), text=body))
    return cues


def estimate_words(cue: Cue) -> list[Word]:
    tokens = cue.text.split()
    if not tokens:
        return []
    weights = [max(1, len(re.sub(r"[^\w]", "", t, flags=re.UNICODE))) for t in tokens]
    total = float(sum(weights))
    span = max(0.05, cue.end - cue.start)
    cursor = cue.start
    words: list[Word] = []
    for token, weight in zip(tokens, weights):
        dur = span * weight / total
        words.append(Word(word=token, start=round(cursor, 3), end=round(cursor + dur, 3), cue_id=cue.id, speaker=cue.speaker))
        cursor += dur
    return words


def cues_from_words(words: list[Word], gap: float = 0.7) -> tuple[list[Cue], list[Word]]:
    """Group loose words (e.g. from ASR) into readable caption cues."""
    ordered = sorted(words, key=lambda w: (w.start, w.end))
    cues: list[Cue] = []
    out_words: list[Word] = []
    current: list[Word] = []

    def flush() -> None:
        nonlocal current
        if not current:
            return
        cue = Cue(
            id=len(cues),
            start=round(current[0].start, 3),
            end=round(current[-1].end, 3),
            text=" ".join(w.word for w in current),
            speaker=current[0].speaker,
        )
        cues.append(cue)
        out_words.extend(Word(word=w.word, start=w.start, end=w.end, cue_id=cue.id, speaker=w.speaker) for w in current)
        current = []

    for w in ordered:
        if current:
            prev = current[-1]
            if (w.start - prev.end) > gap or prev.speaker != w.speaker or _SENTENCE_END_RE.search(prev.word) or (w.end - current[0].start) > 8.0:
                flush()
        current.append(w)
    flush()
    return cues, out_words


def _cues_from_json(data: Any) -> list[Cue]:
    raw: list[dict] = []
    if isinstance(data, list):
        raw = [x for x in data if isinstance(x, dict)]
    elif isinstance(data, dict):
        if isinstance(data.get("cues"), list):
            raw = data["cues"]
        elif isinstance(data.get("segments"), list):
            raw = data["segments"]
    cues: list[Cue] = []
    for item in raw:
        try:
            start = float(item["start"])
            end = float(item["end"])
            text = _clean_text(str(item.get("text", "")))
        except (KeyError, TypeError, ValueError):
            continue
        if text and end > start:
            cues.append(Cue(id=len(cues), start=round(start, 3), end=round(end, 3), text=text, speaker=item.get("speaker")))
    return cues


def _words_from_json(data: Any) -> list[Word]:
    raw: list[dict] = []
    if isinstance(data, list):
        raw = [x for x in data if isinstance(x, dict) and "word" in x]
    elif isinstance(data, dict) and isinstance(data.get("words"), list):
        raw = [x for x in data["words"] if isinstance(x, dict) and "word" in x]
    words: list[Word] = []
    for item in raw:
        try:
            w = Word(
                word=str(item["word"]),
                start=round(max(0.0, float(item["start"])), 3),
                end=round(float(item["end"]), 3),
                speaker=item.get("speaker"),
            )
            if w.end > w.start:
                words.append(w)
        except (KeyError, TypeError, ValueError):
            continue
    words.sort(key=lambda w: (w.start, w.end))
    return words


def finalize(cues: list[Cue], words: list[Word], source: str) -> dict:
    """Normalise arbitrary transcript input into canonical cues + word-level timings."""
    cues = sorted(cues, key=lambda c: (c.start, c.end))
    if not cues and words:
        cues, words = cues_from_words(words)
    else:
        cues = [Cue(id=i, start=c.start, end=c.end, text=c.text, speaker=c.speaker) for i, c in enumerate(cues)]
        if not words:
            words = [w for c in cues for w in estimate_words(c)]
        else:
            out: list[Word] = []
            # Cues are sorted by start. The first prefix whose end reaches
            # the midpoint is also the first possible match, even for nested cues.
            times = TimeIndex((c.start - 0.05, c.end + 0.05) for c in cues)
            for w in words:
                mid = (w.start + w.end) / 2.0
                index = bisect_left(times.ends, mid)
                cue = cues[index] if index < len(cues) and times.starts[index] <= mid else None
                out.append(Word(word=w.word, start=w.start, end=w.end, cue_id=cue.id if cue else None, speaker=w.speaker or (cue.speaker if cue else None)))
            words = out
    return {
        "source": source,
        "cues": [c.model_dump() for c in cues],
        "words": [w.model_dump() for w in words],
    }


def decode_text(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp1251"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def parse_transcript(filename: str, data: bytes) -> dict:
    name = (filename or "").lower()
    text = decode_text(data)
    if name.endswith(".json") or text.lstrip().startswith(("{", "[")):
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON transcript: {exc}") from exc
        cues = _cues_from_json(payload)
        words = _words_from_json(payload)
        if not cues and not words:
            raise ValueError("JSON transcript contains no cues/segments or words with timings.")
        return finalize(cues, words, "json")
    if name.endswith(".vtt") or text.lstrip().upper().startswith("WEBVTT"):
        cues = parse_vtt(text)
        if not cues:
            raise ValueError("No cues found in VTT file.")
        return finalize(cues, [], "vtt")
    if name.endswith(".srt") or "-->" in text:
        cues = parse_srt(text)
        if not cues:
            raise ValueError("No cues found in SRT file.")
        return finalize(cues, [], "srt")
    raise ValueError("Unsupported transcript format. Use .srt, .vtt or .json (cues/segments/words).")


def parse_subtitle_file(filename: str, data: bytes) -> list[Cue]:
    parsed = parse_transcript(filename if filename.lower().endswith((".srt", ".vtt", ".json")) else "captions.srt", data)
    return [Cue(**c) for c in parsed["cues"]]


def load_words(transcript: dict | None) -> list[Word]:
    if not transcript:
        return []
    return [Word(**w) for w in transcript.get("words", [])]


def load_cues(transcript: dict | None) -> list[Cue]:
    if not transcript:
        return []
    return [Cue(**c) for c in transcript.get("cues", [])]


def _fmt_ts(seconds: float, sep: str) -> str:
    seconds = max(0.0, float(seconds))
    ms_total = int(round(seconds * 1000))
    h, rem = divmod(ms_total, 3600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def format_srt(cues: list[Cue]) -> str:
    blocks = []
    for i, cue in enumerate(cues, start=1):
        blocks.append(f"{i}\n{_fmt_ts(cue.start, ',')} --> {_fmt_ts(cue.end, ',')}\n{cue.text}\n")
    return "\n".join(blocks)


def format_vtt(cues: list[Cue]) -> str:
    blocks = ["WEBVTT\n"]
    for cue in cues:
        blocks.append(f"{_fmt_ts(cue.start, '.')} --> {_fmt_ts(cue.end, '.')}\n{cue.text}\n")
    return "\n".join(blocks)
