"""Variant-aware caption generation."""

from __future__ import annotations

from app import captions, transcripts
from app.models import Cue
from helpers import make_project, make_slot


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
    return make_project(slots=[
        make_slot("a", .9, 1.4, action="mute"),
        make_slot("b", 3.18, 4.2),
        make_slot("c", 5.19, 5.6),
        make_slot("d", 6.8, 7.5),
    ])


def test_clean_omits_muted_words_and_empty_cues():
    cues = captions.caption_cues(_project(), _transcript(), "clean")
    assert [c.text for c in cues] == ["This is unbelievable!", "You are a", "Что за тут происходит?"]
    assert not captions.profanity_in_captions(cues)


def test_edited_omits_only_selected_words():
    cues = captions.caption_cues(_project(), _transcript(), "edited")
    assert cues[0].text == "This is unbelievable!"
    assert cues[1].text == "You are a bitch, asshole!"
    assert cues[-1].text == "No timings here"
    assert captions.profanity_in_captions(cues)


def test_adult_preserves_words():
    cues = captions.caption_cues(_project(), _transcript(), "adult")
    assert [c.text for c in cues] == [c["text"] for c in _transcript()["cues"]]


def test_empty_transcript_cannot_add_text():
    assert captions.caption_cues(_project(), None, "edited") == []


def test_cross_cue_mute_preserves_surrounding_words():
    project = make_project(slots=[make_slot("a", .9, 3.18)])
    cues = captions.caption_cues(project, _transcript(), "clean")
    assert [c.text for c in cues[:2]] == ["This is", "bitch, asshole!"]


def test_nested_unsorted_mutes_and_untimed_cue_boundaries():
    project = make_project(slots=[make_slot("nested", 2, 3), make_slot("outer", 1, 4)])
    data = {"cues": [
        {"id": 8, "start": 4, "end": 5, "text": "touching"},
        {"id": 3, "start": 0, "end": 4.5, "text": "timed", "speaker": "A"},
        {"id": 2, "start": 3.99, "end": 4.5, "text": "overlap"},
    ], "words": [
        {"word": str(i), "start": t, "end": t, "cue_id": 3}
        for i, t in enumerate([4.016, 4.015, 3.5, 2, 1 - .015, .984])
    ]}
    cues = captions.caption_cues(project, data, "clean")
    assert [(c.id, c.text, c.speaker) for c in cues] == [(0, "5 0", "A"), (1, "touching", None)]
    assert data["cues"][1]["text"] == "timed"
