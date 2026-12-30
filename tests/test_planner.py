"""Slot planning, candidate ranking, plan hashing and approval invalidation."""

from __future__ import annotations

from app import planner, profanity, transcripts
from app.models import Cue, PhraseCandidate, Slot
from helpers import approve, make_detection, make_project, make_slot, make_words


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
    slots = planner.plan_slots(detections, words, cues, default_clean_action="bleep")

    assert len(slots) == 3
    texts = [s.text for s in slots]
    assert texts == ["fucking", "bitch, asshole!", "хуйня"]
    assert [s.clean_text for s in slots] == ["fudge", "brat, jerk!", "ерунда"]
    assert [s.language for s in slots] == ["en", "en", "ru"]
    assert [s.severity for s in slots] == [3, 3, 3]
    assert all(s.action == "keep" for s in slots)
    assert all(s.clean_action == "bleep" for s in slots)
    assert all(s.confidence >= 0.9 for s in slots)
    assert all(s.candidates for s in slots)
    assert all(s.candidates == sorted(s.candidates, key=lambda c: (-c.fit_score, c.syllables, c.text)) for s in slots)
    assert slots[0].detection_ids == ["d001"]
    assert len(slots[1].detection_ids) == 2
    assert slots[1].context == "You are a bitch, asshole!"
    assert slots[2].context == "Что за хуйня тут происходит?"
    assert all(s.id.startswith("s") for s in slots)
    assert len({s.id for s in slots}) == 3
    assert [s.start for s in slots] == sorted(s.start for s in slots)
    # Non-keep default clean actions are honoured.
    slots_mute = planner.plan_slots(detections, words, cues, default_clean_action="mute")
    assert all(s.clean_action == "mute" for s in slots_mute)


def test_plan_slots_preserves_user_decisions_and_manual_slots():
    cues, words, detections = _planned_fixture()
    first = planner.plan_slots(detections, words, cues)
    first[0].action = "dub"
    first[0].dub_text = "truly"
    first[0].approved = True
    first[0].notes = "keep short"
    first[1].clean_action = "substitute"
    first[1].clean_text = "brat and a jerk!"
    manual = make_slot(
        "m1", 6.8, 7.6, text="Extra line", action="insert", clean_action="keep", dub_text="Extra line", manual=True
    )
    replanned = planner.plan_slots(detections, words, cues, existing_slots=[*first, manual])

    by_text = {s.text: s for s in replanned}
    assert by_text["fucking"].action == "dub"
    assert by_text["fucking"].dub_text == "truly"
    assert by_text["fucking"].approved is True
    assert by_text["fucking"].notes == "keep short"
    assert by_text["bitch, asshole!"].clean_action == "substitute"
    assert by_text["bitch, asshole!"].clean_text == "brat and a jerk!"
    assert "m1" in {s.id for s in replanned}
    assert replanned[-1].id == "m1" and replanned[-1].manual is True
    # Slot ids stay stable for unchanged spans.
    assert {s.id for s in first} <= {s.id for s in replanned}


def test_plan_slots_regenerates_clean_text_when_blank():
    cues, words, detections = _planned_fixture()
    first = planner.plan_slots(detections, words, cues)
    first[0].clean_text = "   "
    replanned = planner.plan_slots(detections, words, cues, existing_slots=first)
    assert replanned[0].clean_text == "fudge"


def test_rank_candidates_serialises_register_alias():
    candidates = planner.rank_candidates("en", 1.0, 3)
    assert 0 < len(candidates) <= 6
    assert all(isinstance(c, PhraseCandidate) for c in candidates)
    assert all(0.0 <= c.fit_score <= 1.0 for c in candidates)
    dumped = candidates[0].model_dump()
    assert "register" in dumped and "register_" not in dumped
    assert "register" in candidates[0].model_dump_json()
    assert "register_" not in candidates[0].model_dump_json()

    ranked = planner.rank_candidates("ru", 1.0, 2)
    assert ranked and all(c.source == "phrase_bank" for c in ranked)
    limited = planner.rank_candidates("en", 1.0, 3, limit=2)
    assert len(limited) == 2
    assert limited == candidates[:2]


def test_rank_candidates_prefers_fitting_phrases():
    short_slot = planner.rank_candidates("en", 0.3, 3, limit=50)
    long_slot = planner.rank_candidates("en", 3.0, 3, limit=50)
    # A phrase that fits a 3s slot scores better and is naturally longer than one picked for 0.3s.
    assert short_slot[0].fit_score < long_slot[0].fit_score
    assert short_slot[0].est_duration < long_slot[0].est_duration


def test_effective_action_and_text_per_variant():
    regular = make_slot("s1", 1.0, 2.0, action="dub", clean_action="substitute", clean_text="brat", dub_text="truly")
    assert planner.effective_action(regular, "edited") == "dub"
    assert planner.effective_action(regular, "clean") == "substitute"
    assert planner.effective_action(regular, "adult") == "keep"
    assert planner.effective_text(regular, "edited") == "truly"
    assert planner.effective_text(regular, "clean") == "brat"
    assert planner.effective_text(regular, "adult") == ""

    manual = make_slot("m1", 5.0, 6.0, action="insert", clean_action="bleep", dub_text="Extra", manual=True)
    assert planner.effective_action(manual, "edited") == "insert"
    assert planner.effective_action(manual, "clean") == "keep"
    assert planner.effective_text(manual, "edited") == "Extra"

    muted = make_slot("s2", 3.0, 4.0, action="mute", clean_action="mute", clean_text="brat", dub_text="x")
    assert planner.effective_text(muted, "edited") == ""
    assert planner.effective_text(muted, "clean") == ""


def test_tts_slots_and_variant_overlaps():
    slots = [
        make_slot("a", 1.0, 2.0, action="dub", clean_action="bleep", dub_text="hello", clean_text="x"),
        make_slot("b", 1.5, 2.5, action="keep", clean_action="substitute", clean_text="world"),
        make_slot("c", 4.0, 5.0, action="keep", clean_action="mute", clean_text="unused"),
    ]
    project = make_project(slots=slots)

    edited_tts = planner.tts_slots(project, "edited")
    assert [(s.id, text, action) for s, text, action in edited_tts] == [("a", "hello", "dub")]
    clean_tts = planner.tts_slots(project, "clean")
    assert [(s.id, text, action) for s, text, action in clean_tts] == [("b", "world", "substitute")]
    assert planner.tts_slots(project, "adult") == []

    # a is edited (dub) and b is keep in the edited variant -> no overlap.
    assert planner.variant_overlaps(project, "edited") == []
    # In the clean variant both a (bleep) and b (substitute) are active and overlap.
    assert planner.variant_overlaps(project, "clean") == [("a", "b")]

    slots[1].action = "substitute"
    assert planner.variant_overlaps(project, "edited") == [("a", "b")]


def test_plan_hash_tracks_plan_fields_only():
    base = make_project(slots=[make_slot("s1", 1.0, 2.0, action="keep", clean_action="bleep", clean_text="fudge")])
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
        lambda p: setattr(p.slots[0], "action", "substitute"),
        lambda p: setattr(p.slots[0], "clean_action", "mute"),
        lambda p: setattr(p.slots[0], "clean_text", "crap"),
        lambda p: setattr(p.slots[0], "dub_text", "hello"),
        lambda p: setattr(p.slots[0], "voice_id", "placeholder:tone"),
        lambda p: setattr(p.slots[0], "start", 1.1),
        lambda p: setattr(p, "default_clean_action", "mute"),
        lambda p: setattr(p, "tts_provider", "placeholder"),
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
    project.slots[0].clean_action = "mute"
    assert planner.approval_is_valid(project) is False
    approve(project)
    assert planner.approval_is_valid(project) is True
    project.approved = False
    assert planner.approval_is_valid(project) is False


def test_used_custom_voice_ids():
    slots = [
        make_slot("a", 1.0, 2.0, action="substitute", clean_action="bleep", clean_text="hello", voice_id="custom:v1"),
        make_slot("b", 3.0, 4.0, action="keep", clean_action="substitute", clean_text="world", voice_id="custom:v2"),
        make_slot("c", 5.0, 6.0, action="keep", clean_action="bleep", clean_text="x", voice_id="placeholder:tone"),
    ]
    project = make_project(slots=slots)
    assert planner.used_custom_voice_ids(project) == ["custom:v1", "custom:v2"]
