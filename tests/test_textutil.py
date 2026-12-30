"""Language helpers: syllable estimation and punctuation-aware text tidying."""

from __future__ import annotations

from app import textutil


def test_estimate_syllables_english():
    assert textutil.estimate_syllables("Hello there world", "en") == 4
    assert textutil.estimate_syllables("Fudge", "en") == 1
    assert textutil.estimate_syllables("make", "en") == 1  # trailing silent e
    assert textutil.estimate_syllables("table", "en") == 2  # -le keeps its syllable
    assert textutil.estimate_syllables("agreed", "en") == 1  # heuristic: -ed ending reduces the count
    assert textutil.estimate_syllables("walked", "en") == 1  # -ed not counted
    assert textutil.estimate_syllables("wanted", "en") == 2  # -ted keeps -ed
    assert textutil.estimate_syllables("rhythm", "en") == 1  # y counts as a vowel
    assert textutil.estimate_syllables("", "en") == 1
    assert textutil.estimate_syllables("... !!! ???", "en") == 3  # three whitespace tokens, min 1 each


def test_estimate_syllables_russian():
    assert textutil.estimate_syllables("Привет, мир!", "ru") == 3  # При-вет (2) + мир (1)
    assert textutil.estimate_syllables("Ёлка", "ru") == 2
    assert textutil.estimate_syllables("брр", "ru") == 1
    assert textutil.estimate_syllables("Вот это да", "ru") == 4


def test_syllables_per_second_constants():
    assert textutil.syllables_per_second("ru") == 4.7
    assert textutil.syllables_per_second("en") == 4.2


def test_attach_punctuation_keeps_edges():
    assert textutil.attach_punctuation("fucking", "fudge") == "fudge"
    assert textutil.attach_punctuation("(fuck!)", "fudge") == "(fudge!)"
    assert textutil.attach_punctuation("asshole!", "jerk") == "jerk!"
    assert textutil.attach_punctuation("«блядь»", "блин") == "«блин»"
    assert textutil.attach_punctuation("слово", "слово") == "слово"


def test_strip_punct():
    assert textutil.strip_punct("(fuck!)") == "fuck"
    assert textutil.strip_punct("hello...") == "hello"
    assert textutil.strip_punct("__x__") == "x"
    assert textutil.strip_punct("?!") == ""


def test_tidy_caption_collapses_whitespace_and_punctuation_spacing():
    assert textutil.tidy_caption("  hello   world  ") == "hello world"
    assert textutil.tidy_caption("hello , world !") == "hello, world!"
    assert textutil.tidy_caption("( bleep )") == "(bleep)"
    assert textutil.tidy_caption("[ bleep ] test") == "[bleep] test"
    assert textutil.tidy_caption("слово ...") == "слово..."
    assert textutil.tidy_caption("   ") == ""
