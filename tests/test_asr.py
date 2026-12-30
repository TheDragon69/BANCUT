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


def test_overlapping_windows_keep_absolute_word_times(tmp_path, monkeypatch):
    import wave
    from types import SimpleNamespace

    path = tmp_path / "speech.wav"
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", ""))
        wav.writeframes(bytes(7 * 32000))
    monkeypatch.setattr(asr, "_CHUNK_SECONDS", 4)
    offsets = iter([0, 2])

    def recognize(samples, **options):
        offset = next(offsets)
        assert len(samples) == (6 if not offset else 5) * 16000
        assert options["language"] == "en"
        words = [SimpleNamespace(word="test", start=t - offset, end=t + 0.2 - offset)
                 for t in (3.4, 3.9, 4.5)]
        return [SimpleNamespace(words=words)], SimpleNamespace(language="en")

    monkeypatch.setattr(asr, "_get_model", lambda: SimpleNamespace(transcribe=recognize))
    result = asr.transcribe(str(path), "en")
    assert [w["start"] for w in result["words"]] == [3.4, 3.9, 4.5]
