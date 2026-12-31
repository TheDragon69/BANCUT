"""Language helpers: punctuation-aware text tidying."""

from __future__ import annotations

from app import textutil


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
