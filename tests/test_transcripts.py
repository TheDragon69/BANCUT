"""Transcript parsing (SRT/VTT/JSON), word timing estimation and caption formatting."""

from __future__ import annotations

import json

import pytest

from app import transcripts
from app.models import Cue, Word


def test_time_index_preserves_overlaps_order_and_inclusive_edges():
    intervals = [(0, 1), (2, 8), (5, 6), (3, 4), (9, 10)]
    index = transcripts.TimeIndex(intervals)
    for start, end in [(0, 0), (1, 2), (3, 3.5), (4, 5), (8, 8), (8.5, 8.6), (9, 12)]:
        def hits(items):
            return [(a, b) for a, b in items if a <= end and b >= start]

        assert hits(intervals[index.candidates(start, end)]) == hits(intervals)


def test_json_word_alignment_preserves_first_nested_match_and_padding():
    cues = [
        Cue(id=1, start=1.5, end=2, text="nested"),
        Cue(id=2, start=1, end=4, text="outer", speaker="first"),
        Cue(id=3, start=5, end=6, text="last"),
    ]
    words = [Word(word="a", start=t, end=t) for t in (0.8, 0.95, 1.8, 4.05, 4.3, 5.2, 7)]
    result = transcripts.finalize(cues, words, "json")["words"]
    assert [w["cue_id"] for w in result] == [None, 0, 0, 0, None, 2, None]
    assert result[2]["speaker"] == "first"


def test_parse_srt_with_bom_crlf_tags_and_entities():
    body = (
        "\ufeff1\r\n00:00:01,000 --> 00:00:02,500\r\n<i>Hello</i> &amp; welcome\r\n\r\n"
        "2\r\n00:00:03,250 --> 00:00:04,000\r\nSecond line\r\ncontinues here\r\n\r\n"
        "broken block without timestamps\r\n\r\n"
        "3\r\n00:00:05,000 --> 00:00:04,000\r\nReversed timing skipped\r\n"
    )
    cues = transcripts.parse_srt(body)
    assert [c.id for c in cues] == [0, 1]
    assert cues[0].start == 1.0 and cues[0].end == 2.5
    assert cues[0].text == "Hello & welcome"
    assert cues[1].start == 3.25 and cues[1].end == 4.0
    assert cues[1].text == "Second line continues here"


def test_parse_srt_flexible_fractions():
    cues = transcripts.parse_srt("1\n00:00:01.5 --> 00:00:02,250\nShort ms\n")
    assert len(cues) == 1
    assert cues[0].start == 1.5
    assert cues[0].end == 2.25


def test_parse_vtt_header_note_short_timestamps_and_voice_tags():
    body = """WEBVTT - test file

NOTE this is a comment
spanning two lines

cue-1
00:01.000 --> 00:02.500 align:start
Hello <v Bob>world</v>

01:00:03.000 --> 01:00:04.250
Second cue
"""
    cues = transcripts.parse_vtt(body)
    assert len(cues) == 2
    assert cues[0].start == 1.0 and cues[0].end == 2.5
    assert cues[0].text == "Hello world"
    assert cues[1].start == 3603.0 and cues[1].end == 3604.25
    assert cues[1].text == "Second cue"


def test_parse_transcript_srt_estimates_word_timings():
    parsed = transcripts.parse_transcript(
        "captions.srt",
        b"1\n00:00:01,000 --> 00:00:02,000\nOne two three\n",
    )
    assert parsed["source"] == "srt"
    assert len(parsed["cues"]) == 1
    assert len(parsed["words"]) == 3
    words = parsed["words"]
    assert [w["word"] for w in words] == ["One", "two", "three"]
    assert words[0]["start"] == 1.0
    assert words[-1]["end"] == 2.0
    assert all(w["cue_id"] == 0 for w in words)
    assert words[0]["end"] <= words[1]["start"] + 1e-6


def test_parse_transcript_vtt_and_content_sniffing():
    vtt = b"WEBVTT\n\n00:00.500 --> 00:01.500\nHi there\n"
    parsed = transcripts.parse_transcript("notes.txt", vtt)
    assert parsed["source"] == "vtt"
    assert parsed["cues"][0]["text"] == "Hi there"

    srt = b"1\n00:00:00,500 --> 00:00:01,500\nHi there\n"
    parsed = transcripts.parse_transcript("captions.unknown", srt)
    assert parsed["source"] == "srt"


def test_parse_transcript_json_cues_estimates_words():
    payload = {
        "cues": [
            {"start": 0.0, "end": 1.0, "text": "Hello world", "speaker": "A"},
            {"start": 1.5, "end": 2.5, "text": "Second cue"},
        ]
    }
    parsed = transcripts.parse_transcript("t.json", json.dumps(payload).encode("utf-8"))
    assert parsed["source"] == "json"
    assert len(parsed["cues"]) == 2
    assert len(parsed["words"]) == 4
    assert parsed["words"][0]["speaker"] == "A"
    assert parsed["words"][2]["cue_id"] == 1


def test_parse_transcript_json_segments_and_words():
    payload = {
        "segments": [
            {"start": 0.0, "end": 1.0, "text": "Hello world", "speaker": "SPK1"},
            {"start": 1.2, "end": 2.0, "text": "Again"},
        ],
        "words": [
            {"word": "Hello", "start": 0.0, "end": 0.4},
            {"word": "world", "start": 0.45, "end": 0.95},
            {"word": "Again", "start": 1.2, "end": 1.9},
        ],
    }
    parsed = transcripts.parse_transcript("t.json", json.dumps(payload).encode("utf-8"))
    assert len(parsed["cues"]) == 2
    words = parsed["words"]
    assert [w["word"] for w in words] == ["Hello", "world", "Again"]
    assert [w["cue_id"] for w in words] == [0, 0, 1]
    assert words[0]["speaker"] == "SPK1"


def test_parse_transcript_words_only_json_builds_cues():
    payload = [
        {"word": "Hello", "start": 0.0, "end": 0.4},
        {"word": "world.", "start": 0.45, "end": 0.9},
        {"word": "Next", "start": 0.95, "end": 1.2},
        {"word": "line", "start": 1.25, "end": 1.6},
    ]
    parsed = transcripts.parse_transcript("words.json", json.dumps(payload).encode("utf-8"))
    assert parsed["source"] == "json"
    # "world." ends a sentence, so "Next line" starts a new cue even without a large gap.
    assert [c["text"] for c in parsed["cues"]] == ["Hello world.", "Next line"]
    assert [w["cue_id"] for w in parsed["words"]] == [0, 0, 1, 1]


def test_parse_transcript_errors():
    with pytest.raises(ValueError, match="Invalid JSON"):
        transcripts.parse_transcript("bad.json", b"{not json")
    with pytest.raises(ValueError, match="no cues"):
        transcripts.parse_transcript("empty.json", b'{"foo": 1}')
    with pytest.raises(ValueError, match="Unsupported"):
        transcripts.parse_transcript("notes.txt", b"just some plain prose without timings")
    with pytest.raises(ValueError, match="No cues"):
        transcripts.parse_transcript("empty.srt", b"1\n00:00:00,000 --> 00:00:01,000\n\n")


def test_parse_transcript_decodes_cp1251():
    srt = "1\n00:00:01,000 --> 00:00:02,000\nПривет, мир!\n"
    parsed = transcripts.parse_transcript("ru.srt", srt.encode("cp1251"))
    assert parsed["cues"][0]["text"] == "Привет, мир!"


def test_estimate_words_shares_cue_span():
    cue = Cue(id=3, start=1.0, end=2.5, text="One two three", speaker="S")
    words = transcripts.estimate_words(cue)
    assert [w.word for w in words] == ["One", "two", "three"]
    assert words[0].start == 1.0
    assert words[-1].end == 2.5
    assert all(w.cue_id == 3 and w.speaker == "S" for w in words)
    assert all(a.end <= b.start + 1e-9 for a, b in zip(words, words[1:]))
    assert transcripts.estimate_words(Cue(id=0, start=0, end=1, text="   ")) == []


def test_cues_from_words_groups_by_gap_sentence_and_speaker():
    words = [
        Word(word="Hello", start=0.0, end=0.4, speaker="A"),
        Word(word="world.", start=0.45, end=0.9, speaker="A"),
        Word(word="Again", start=1.0, end=1.4, speaker="A"),
        Word(word="Other", start=2.5, end=2.9, speaker="B"),
        Word(word="speaker", start=2.95, end=3.4, speaker="B"),
    ]
    cues, out = transcripts.cues_from_words(words)
    assert [c.text for c in cues] == ["Hello world.", "Again", "Other speaker"]
    assert [c.id for c in cues] == [0, 1, 2]
    assert [w.cue_id for w in out] == [0, 0, 1, 2, 2]


def test_format_srt_vtt_and_roundtrip():
    cues = [
        Cue(id=0, start=1.0, end=2.5, text="Hello world"),
        Cue(id=1, start=3661.5, end=3662.0, text="Late cue"),
    ]
    srt = transcripts.format_srt(cues)
    assert "1\n00:00:01,000 --> 00:00:02,500\nHello world\n" in srt
    assert "00:00:01,000 --> 00:00:02,500" in srt
    assert "01:01:01,500 --> 01:01:02,000" in srt

    reparsed = transcripts.parse_srt(srt)
    assert [(c.start, c.end, c.text) for c in reparsed] == [
        (c.start, c.end, c.text) for c in cues
    ]

    vtt = transcripts.format_vtt(cues)
    assert vtt.startswith("WEBVTT")
    assert "00:00:01.000 --> 00:00:02.500" in vtt
    reparsed_vtt = transcripts.parse_vtt(vtt)
    assert [(c.start, c.end, c.text) for c in reparsed_vtt] == [
        (c.start, c.end, c.text) for c in cues
    ]


def test_load_helpers_and_parse_subtitle_file():
    parsed = transcripts.parse_transcript(
        "t.srt", b"1\n00:00:01,000 --> 00:00:02,000\nHello there\n"
    )
    cues = transcripts.load_cues(parsed)
    words = transcripts.load_words(parsed)
    assert len(cues) == 1 and isinstance(cues[0], Cue)
    assert len(words) == 2 and isinstance(words[0], Word)
    assert transcripts.load_words(None) == []
    assert transcripts.load_cues(None) == []

    sub = transcripts.parse_subtitle_file("captions.srt", b"1\n00:00:01,000 --> 00:00:02,000\nHi\n")
    assert [c.text for c in sub] == ["Hi"]
