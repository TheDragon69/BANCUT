"""Variant-aware caption generation."""

from __future__ import annotations

from app import captions, transcripts
from app.models import Cue
from helpers import make_project, make_slot, make_words


def _transcript():
    cues = [
        {"id": 0, "start": 0.5, "end": 2.2, "text": "This is fucking unbelievable!", "speaker": None},
        {"id": 1, "start": 2.6, "end": 4.2, "text": "You are a bitch, asshole!", "speaker": None},
        {"id": 2, "start": 4.8, "end": 6.6, "text": "Что за хуйня тут происходит?", "speaker": None},
        {"id": 3, "start": 6.8, "end": 7.5, "text": "No timings here", "speaker": None},
    ]
    # Use the same word-timing estimator the analyser uses so slot boundaries line up.
    words = [w.model_dump() for cue in cues[:3] for w in transcripts.estimate_words(Cue(**cue))]
    return {"cues": cues, "words": words}


def _project():
    slots = [
        make_slot(
            "a", 0.9, 1.4, text="fucking", clean_action="substitute", clean_text="fudge",
            action="dub", dub_text="truly",
        ),
        make_slot("b", 3.3, 3.95, text="bitch, asshole!", clean_action="bleep"),
        make_slot("c", 5.2, 5.6, text="хуйня", language="ru", clean_action="mute", clean_text="ерунда"),
        make_slot("d", 6.8, 7.5, text="No timings here", clean_action="substitute", clean_text="Clean line"),
        make_slot(
            "e", 8.0,8.6, text="Extra phrase", action="insert", clean_action="keep",
            dub_text="Extra", manual=True,
        ),
        make_slot(
            "f", 9.0, 9.6, text="wow", action="insert", clean_action="keep",
            dub_text="Added line", manual=True,
        ),
    ]
    return make_project(slots=slots, duration=10.0)


def test_edited_captions_apply_dubs_and_keep_originals():
    cues = captions.caption_cues(_project(), _transcript(), "edited")
    assert [(c.start, c.end, c.text) for c in cues] == [
        (0.5, 2.2, "This is truly unbelievable!"),
        (2.6, 4.2, "You are a bitch, asshole!"),
        (4.8, 6.6, "Что за хуйня тут происходит?"),
        (6.8, 7.5, "No timings here"),
        (8.0, 8.6, "Extra"),
        (9.0, 9.6, "Added line"),
    ]
    assert [c.id for c in cues] == list(range(len(cues)))


def test_clean_captions_replace_bleep_substitute_and_mute():
    cues = captions.caption_cues(_project(), _transcript(), "clean")
    assert [(c.start, c.end, c.text) for c in cues] == [
        (0.5, 2.2, "This is fudge unbelievable!"),
        (2.6, 4.2, "You are a [bleep]"),
        (4.8, 6.6, "Что за тут происходит?"),
        (6.8, 7.5, "Clean line"),
    ]
    # Manual slots are never edited in the clean variant.
    assert all(c.start < 8.0 for c in cues)
    assert captions.profanity_in_captions(cues) == []


def test_adult_captions_keep_everything():
    cues = captions.caption_cues(_project(), _transcript(), "adult")
    assert [c.text for c in cues] == [
        "This is fucking unbelievable!",
        "You are a bitch, asshole!",
        "Что за хуйня тут происходит?",
        "No timings here",
    ]
    hits = captions.profanity_in_captions(cues)
    assert sorted(h["text"] for h in hits) == ["asshole", "bitch", "fucking", "хуйня"]
    assert {h["cue_id"] for h in hits} == {0, 1, 2}
    assert all(h["cue_text"] == cues[h["cue_id"]].text for h in hits)


def test_captions_without_transcript_still_emit_edited_slots():
    cues = captions.caption_cues(_project(), None, "edited")
    assert [(c.start, c.end, c.text) for c in cues] == [
        (0.9, 1.4, "truly"),
        (8.0, 8.6, "Extra"),
        (9.0, 9.6, "Added line"),
    ]
    clean = captions.caption_cues(_project(), None, "clean")
    assert [(c.start, c.end, c.text) for c in clean] == [
        (0.9, 1.4, "fudge"),
        (3.3, 3.95, "[bleep]"),
        (6.8, 7.5, "Clean line"),
    ]
    assert captions.caption_cues(_project(), None, "adult") == []


def test_cue_without_words_uses_full_cue_replacement_for_bleep():
    transcript = {
        "cues": [{"id": 0, "start": 1.0, "end": 2.0, "text": "What the fuck is this", "speaker": "A"}],
        "words": [],
    }
    slot = make_slot("s1", 1.4, 1.7, text="fuck", clean_action="bleep")
    project = make_project(slots=[slot])
    cues = captions.caption_cues(project, transcript, "clean")
    assert len(cues) == 1
    assert cues[0].text == "[bleep]"
    assert cues[0].speaker == "A"

    # A mute on a wordless cue drops the cue completely.
    slot.clean_action = "mute"
    assert captions.caption_cues(project, transcript, "clean") == []

    # A legacy keep or a flagged substitute must never leak the source text.
    slot.clean_action = "keep"
    assert captions.caption_cues(project, transcript, "clean") == []
    slot.clean_action = "substitute"
    slot.clean_text = "another fucking line"
    assert captions.caption_cues(project, transcript, "clean") == []


def test_slot_spanning_multiple_words_replaces_once_and_keeps_surrounding_text():
    transcript = {
        "cues": [{"id": 0, "start": 0.0, "end": 3.0, "text": "One fucking two shit three", "speaker": None}],
        "words": [w.model_dump() for w in make_words("One fucking two shit three", 0.0, 3.0, cue_id=0)],
    }
    slot = make_slot("s1", 0.55, 2.2, text="fucking two shit", clean_action="substitute", clean_text="whole phrase")
    cues = captions.caption_cues(make_project(slots=[slot]), transcript, "clean")
    assert [c.text for c in cues] == ["One whole phrase three"]


def test_slot_with_dub_text_spanning_cue_boundary_only_replaces_owner_cue():
    transcript = {
        "cues": [
            {"id": 0, "start": 0.0, "end": 1.0, "text": "Alpha beta", "speaker": None},
            {"id": 1, "start": 1.05, "end": 2.0, "text": "gamma delta", "speaker": None},
        ],
        "words": [
            *[w.model_dump() for w in make_words("Alpha beta", 0.0, 1.0, cue_id=0)],
            *[w.model_dump() for w in make_words("gamma delta", 1.05, 2.0, cue_id=1)],
        ],
    }
    # Slot overlaps cue 0 more than cue 1, so cue 0 owns the replacement and cue 1 is untouched.
    slot = make_slot("s1", 0.4, 1.2, text="beta gamma", action="dub", clean_action="bleep", dub_text="REPLACED")
    cues = captions.caption_cues(make_project(slots=[slot]), transcript, "edited")
    assert [c.text for c in cues] == ["Alpha REPLACED", "gamma delta"]


def test_slot_is_caption_relevant_matrix():
    keep = make_slot("k", 1, 2, action="keep", clean_action="keep")
    assert captions.slot_is_caption_relevant(keep, "edited") is False
    assert captions.slot_is_caption_relevant(keep, "clean") is True
    assert captions.slot_is_caption_relevant(keep, "adult") is False

    insert_empty = make_slot("i", 1, 2, action="insert", clean_action="bleep", dub_text="   ")
    assert captions.slot_is_caption_relevant(insert_empty, "edited") is False
    insert = make_slot("i2", 1, 2, action="insert", clean_action="bleep", dub_text="Hi")
    assert captions.slot_is_caption_relevant(insert, "edited") is True
    # Non-manual clean variant uses clean_action (bleep -> relevant), adult keeps everything.
    assert captions.slot_is_caption_relevant(insert, "clean") is True
    assert captions.slot_is_caption_relevant(insert, "adult") is False
    manual_insert = make_slot("m1", 1, 2, action="insert", clean_action="bleep", dub_text="Hi", manual=True)
    assert captions.slot_is_caption_relevant(manual_insert, "edited") is True
    assert captions.slot_is_caption_relevant(manual_insert, "clean") is False


def test_profanity_in_captions_empty_for_clean_text():
    assert captions.profanity_in_captions([]) == []
    from app.models import Cue

    assert captions.profanity_in_captions([Cue(id=0, start=0, end=1, text="Completely harmless line")]) == []
