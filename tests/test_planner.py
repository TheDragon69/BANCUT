"""Slot planning, plan hashing and approval invalidation."""

from __future__ import annotations

from app import planner, profanity, transcripts
from app.models import Cue, Word
from helpers import approve, make_detection, make_project, make_slot


def _planned_fixture():
    cues = [
        Cue(id=0, start=0.5, end=2.2, text="This is fucking unbelievable!"),
        Cue(id=1, start=2.6, end=4.2, text="You are a bitch, asshole!"),
        Cue(id=2, start=4.8, end=6.6, text="Что за хуйня тут происходит?"),
    ]
    words = [w for c in cues for w in transcripts.estimate_words(c)]
    detections = profanity.detect_words(words)
    return cues, words, detections


def test_group_detections_respects_gap_language_speaker_and_cue():
    a = make_detection("fuck", 0.0, 0.4, id_="a")
    b = make_detection("shit", 0.6, 0.9, id_="b")  # gap 0.2 -> grouped
    c = make_detection("damn", 1.6, 1.9, id_="c")  # gap 0.7 -> new group
    assert [[d.id for d in g] for g in planner.group_detections([a, b, c])] == [["a", "b"], ["c"]]

    other_lang = make_detection("бля", 0.5, 0.8, language="ru", id_="ru")
    assert len(planner.group_detections([a, other_lang])) == 2

    other_cue = make_detection("shit", 0.6, 0.9, cue_id=9, id_="c2")
    assert len(planner.group_detections([a, other_cue])) == 2

    other_speaker = make_detection("shit", 0.6, 0.9, speaker="B", id_="s2")
    assert len(planner.group_detections([a, other_speaker])) == 2


def test_plan_slots_builds_explainable_spans():
    cues, words, detections = _planned_fixture()
    slots = planner.plan_slots(detections, words, cues)

    assert len(slots) == 3
    texts = [s.text for s in slots]
    assert texts == ["fucking", "bitch, asshole!", "хуйня"]
    assert [s.language for s in slots] == ["en", "en", "ru"]
    assert [s.severity for s in slots] == [3, 3, 3]
    assert all(s.action == "keep" for s in slots)
    assert all(s.clean_action == "mute" for s in slots)
    assert all(s.confidence >= 0.9 for s in slots)
    assert slots[0].detection_ids == ["d001"]
    assert len(slots[1].detection_ids) == 2
    assert slots[1].context == "You are a bitch, asshole!"
    assert slots[2].context == "Что за хуйня тут происходит?"
    assert all(s.id.startswith("s") for s in slots)
    assert len({s.id for s in slots}) == 3
    assert [s.start for s in slots] == sorted(s.start for s in slots)


def test_plan_slots_preserves_user_decisions_and_manual_slots():
    cues, words, detections = _planned_fixture()
    first = planner.plan_slots(detections, words, cues)
    first[0].action = "mute"
    first[0].approved = True
    first[0].notes = "keep short"
    manual = make_slot("m1", 6.8, 7.6, text="Manual", action="mute", manual=True)
    replanned = planner.plan_slots(detections, words, cues, existing_slots=[*first, manual])

    by_text = {s.text: s for s in replanned}
    assert by_text["fucking"].action == "mute"
    assert by_text["fucking"].approved is True
    assert by_text["fucking"].notes == "keep short"
    assert "m1" in {s.id for s in replanned}
    assert replanned[-1].id == "m1" and replanned[-1].manual is True
    # Slot ids stay stable for unchanged spans.
    assert {s.id for s in first} <= {s.id for s in replanned}


def test_missing_cue_context_preserves_time_order_without_rescanning_words():
    class CountedWords(list):
        scans = 0

        def __iter__(self):
            self.scans += 1
            return super().__iter__()

    words = CountedWords(Word(word=str(i), start=i, end=i + .2) for i in reversed(range(100)))
    hits = [make_detection(str(i), i, i + .2, id_=str(i), cue_id=None) for i in range(0, 100, 5)]
    slots = planner.plan_slots(hits, words, [])
    assert slots[0].context == "0 1 2 3"
    assert slots[1].context == "2 3 4 5 6 7 8"
    assert words.scans <= 3


def test_context_uses_chronological_neighbors_but_span_keeps_input_order():
    words = [Word(word="later", start=2, end=2.2), Word(word="earlier", start=1.8, end=2),
             Word(word="outer", start=0, end=4), Word(word="outside", start=7, end=8)]
    hits = [make_detection("one", 1.8, 2.2, cue_id=42), make_detection("empty", 5, 6, id_="b")]
    first, second = planner.plan_slots(hits, words, [])
    assert first.context == "outer earlier later outside"
    assert first.text == "later earlier outer"
    assert second.context == second.text == "empty"


def test_plan_hash_tracks_plan_fields_only():
    base = make_project(slots=[make_slot("s1", 1.0, 2.0, action="keep", clean_action="mute")])
    h0 = planner.compute_plan_hash(base)
    assert len(h0) == 32

    # Non-plan fields do not affect the hash.
    same = base.model_copy(deep=True)
    same.slots[0].notes = "a note"
    same.slots[0].approved = True
    same.approved = True
    same.approved_by = "Someone"
    same.title = "Another title"
    same.rights_confirmed = True
    assert planner.compute_plan_hash(same) == h0

    # Every plan-relevant field invalidates the hash.
    for mutate in (
        lambda p: setattr(p.slots[0], "action", "mute"),
        lambda p: setattr(p.slots[0], "start", 1.1),
        lambda p: setattr(p, "target_lufs", -14.0),
        lambda p: setattr(p, "max_true_peak", -1.5),
    ):
        changed = base.model_copy(deep=True)
        mutate(changed)
        assert planner.compute_plan_hash(changed) != h0


def test_approval_validity_and_invalidation():
    project = make_project(slots=[make_slot("s1", 1.0, 2.0, action="keep")])
    assert planner.approval_is_valid(project) is False
    project.approved = True
    project.approval_hash = planner.compute_plan_hash(project)
    assert planner.approval_is_valid(project) is True
    project.slots[0].action = "mute"
    assert planner.approval_is_valid(project) is False
    approve(project)
    assert planner.approval_is_valid(project) is True
    project.approved = False
    assert planner.approval_is_valid(project) is False
