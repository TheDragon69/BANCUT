"""Profanity detection: RU/EN lexicons, morphology, context rules and false-positive guards."""

from __future__ import annotations

from app import profanity
from app.models import Word
from helpers import make_words


def test_detect_english_lexicon_hits():
    hits = profanity.scan_text("This is fucking unbelievable, you asshole!")
    assert [h["text"] for h in hits] == ["fucking", "asshole"]
    assert all(h["language"] == "en" for h in hits)
    assert hits[0]["severity"] == 3
    assert hits[0]["suggested_clean"] == "fudge"
    assert "lexicon:'fuck'" in hits[0]["reason"]
    assert hits[1]["suggested_clean"] == "jerk"
    assert "lexicon:'asshole'" in hits[1]["reason"]


def test_detect_russian_lexicon_hits_and_yo_normalisation():
    hits = profanity.scan_text("Что за хуйня, блядь, ты мудак!")
    assert [h["text"] for h in hits] == ["хуйня", "блядь", "мудак"]
    assert all(h["language"] == "ru" for h in hits)
    assert hits[0]["severity"] == 3
    assert hits[0]["suggested_clean"] == "ерунда"
    assert hits[2]["suggested_clean"] == "дурак"

    hit = profanity.detect_token("Ёбаный")
    assert hit is not None
    entry, matched, confidence, reason = hit
    assert entry.key == "ебать"
    assert matched == "Ёбаный"
    assert confidence > 0.9
    assert "lexicon:'ебать'" in reason


def test_false_positives_are_not_flagged():
    innocent = (
        "The class will assess the passage; hello, shell, cocktail, peacock, cocksure. "
        "дам, damp, helmet, hello. "
        "хутор, хуже, пахучий, хулиган, дебил, потребитель, вебинар, убежать, бляха, сучок, блямба."
    )
    assert profanity.scan_text(innocent) == []


def test_morphology_covers_inflected_forms():
    for token in ("мудака", "мудаки", "пиздец", "пиздеца", "хуйня", "хуйни", "нахуй", "похуй", "заебал", "отъебись", "сучка"):
        hit = profanity.detect_token(token)
        assert hit is not None, token
        assert hit[0].language == "ru"
    # "бля" is an interjection in the lexicon, "бляха" (buckle) is not.
    assert profanity.detect_token("бля") is not None
    assert profanity.detect_token("бляха") is None


def test_pussy_cat_context_rule():
    assert profanity.detect_words(make_words("pussy cat", 0.0, 1.0)) == []
    assert profanity.detect_words(make_words("pussy willow", 0.0, 1.0)) == []
    hits = profanity.detect_words(make_words("You are a pussy", 0.0, 1.5))
    assert len(hits) == 1
    assert hits[0].text == "pussy"
    assert hits[0].confidence == 0.8
    assert "not followed by cat/willow" in hits[0].reason


def test_proper_name_and_ambiguous_context_rules():
    capitalised = profanity.detect_words(make_words("Dick", 0.0, 0.4))
    assert len(capitalised) == 1
    assert capitalised[0].confidence == 0.5
    assert capitalised[0].needs_review is True
    assert "capitalised like a name" in capitalised[0].reason

    lower = profanity.detect_words(make_words("dick", 0.0, 0.4))
    assert lower[0].confidence == 0.9
    assert lower[0].needs_review is False

    bloody = profanity.detect_words(make_words("bloody hands", 0.0, 0.8))
    assert len(bloody) == 1
    assert bloody[0].confidence == 0.5
    assert bloody[0].needs_review is True

    suki = profanity.detect_words(make_words("суки", 0.0, 0.4, cue_id=0))
    assert len(suki) == 1
    assert suki[0].confidence == 0.7
    assert "genitive" in suki[0].reason


def test_detect_words_fields_and_ordering():
    words = make_words("This is fucking unbelievable!", 0.5, 2.2)
    hits = profanity.detect_words(words, source="asr", id_prefix="x")
    assert len(hits) == 1
    det = hits[0]
    assert det.id == "x001"
    assert det.text == "fucking"
    assert det.lemma == "fuck"
    assert det.language == "en"
    assert det.severity == 3
    assert det.confidence == 0.97
    assert det.category == "profanity"
    assert det.source == "asr"
    assert det.cue_id == 0
    assert det.suggested_clean == "fudge"
    assert det.needs_review is False
    assert det.start == words[2].start
    assert det.end == words[2].end
    assert det.start < det.end


def test_hyphenated_tokens_are_checked_part_by_part():
    hit = profanity.detect_token("fuck-up")
    assert hit is not None
    assert hit[0].key == "fuck"
    assert hit[1] == "fuck-up" or hit[1] == "fuck"


def test_token_helpers():
    assert profanity.strip_token("(fuck!)") == "fuck"
    assert profanity.normalize("ЁБАНЫЙ") == "ебаный"
    assert profanity.normalize("don’t") == "don't"
    assert profanity.script_language("Привет") == "ru"
    assert profanity.script_language("Hello") == "en"
    assert profanity.script_language("123 !!!") is None

    words = [Word(word="fuck", start=1.0, end=0.5, cue_id=0)]
    det = profanity.detect_words(words)[0]
    assert det.end >= det.start + 0.02
