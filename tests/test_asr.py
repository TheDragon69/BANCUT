"""Back-ASR helper logic that works without the optional faster-whisper package."""

from __future__ import annotations

from app import asr


def test_normalize_words_strips_punctuation_and_folds_case_and_yo():
    assert asr.normalize_words("Hello, WORLD! Ёлка's don’t stop.") == [
        "hello",
        "world",
        "елка's",
        "don't",
        "stop",
    ]
    assert asr.normalize_words("") == []


def test_word_recall_multiset_semantics():
    assert asr.word_recall("Fudge this!", "fudge this") == 1.0
    assert asr.word_recall("", "") == 1.0
    assert asr.word_recall("one two three", "one three") == 0.6667
    assert asr.word_recall("no no", "no") == 0.5
    assert asr.word_recall("no", "no no") == 1.0
    assert asr.word_recall("Ёбаный", "ебаный") == 1.0
    assert asr.word_recall("hello", "") == 0.0


def test_model_name_environment_override(monkeypatch):
    monkeypatch.delenv("BANCUT_WHISPER_MODEL", raising=False)
    monkeypatch.delenv("DUBCUT_WHISPER_MODEL", raising=False)
    assert asr.asr_model_name() == "small"
    monkeypatch.setenv("DUBCUT_WHISPER_MODEL", "medium")
    assert asr.asr_model_name() == "medium"
    monkeypatch.setenv("BANCUT_WHISPER_MODEL", "large-v3-turbo")
    assert asr.asr_model_name() == "large-v3-turbo"


def test_asr_available_is_bool():
    assert isinstance(asr.asr_available(), bool)
