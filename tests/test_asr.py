"""Back-ASR helper logic that works without the optional faster-whisper package."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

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

    monkeypatch.setattr(asr, "_model", SimpleNamespace(model=SimpleNamespace(device="cuda"), transcribe=recognize))
    progress = []
    result = asr.transcribe(str(path), "en", lambda *args: progress.append(args))
    assert [w["start"] for w in result["words"]] == [3.4, 3.9, 4.5]
    assert progress == [("cuda", 1, 2), ("cuda", 2, 2)]
    assert result["devices"] == ["cuda"]


@pytest.fixture
def auto_device(monkeypatch):
    monkeypatch.delenv("BANCUT_WHISPER_DEVICE", raising=False)
    monkeypatch.delenv("DUBCUT_WHISPER_DEVICE", raising=False)
    monkeypatch.setattr(asr, "_model", None)
    monkeypatch.setattr(asr, "_cuda_available", lambda: True)


@pytest.mark.parametrize("available, expected", [(True, "cuda"), (False, "cpu")])
def test_auto_selects_and_reuses_model(auto_device, monkeypatch, available, expected):
    loads = []
    monkeypatch.setattr(asr, "_cuda_available", lambda: available)
    monkeypatch.setattr(asr, "_load_model", lambda device: loads.append(device) or object())
    assert asr._get_model() is asr._get_model()
    assert loads == [expected]


def test_device_overrides_skip_detection(auto_device, monkeypatch):
    monkeypatch.setattr(asr, "_cuda_available", lambda: pytest.fail("unexpected probe"))
    monkeypatch.setattr(asr, "_load_model", lambda device: device)
    monkeypatch.setenv("DUBCUT_WHISPER_DEVICE", "cuda")
    monkeypatch.setenv("BANCUT_WHISPER_DEVICE", "CPU")
    assert asr._get_model() == "cpu"
    monkeypatch.setattr(asr, "_model", None)
    monkeypatch.delenv("BANCUT_WHISPER_DEVICE")
    assert asr._get_model() == "cuda"


def test_gpu_setup_failure_falls_back_only_in_auto(auto_device, monkeypatch):
    def load(device):
        if device == "cuda":
            raise OSError("missing cuBLAS")
        return device

    monkeypatch.setattr(asr, "_load_model", load)
    assert asr._get_model() == "cpu"
    monkeypatch.setattr(asr, "_model", None)
    monkeypatch.setenv("BANCUT_WHISPER_DEVICE", "cuda")
    with pytest.raises(OSError, match="cuBLAS"):
        asr._get_model()


def test_missing_model_does_not_trigger_cpu_retry(auto_device, monkeypatch):
    attempts = []

    def missing(device):
        attempts.append(device)
        raise FileNotFoundError("missing model files")

    monkeypatch.setattr(asr, "_load_model", missing)
    with pytest.raises(FileNotFoundError):
        asr._get_model()
    assert attempts == ["cuda"]


def test_lazy_gpu_error_retries_only_current_window(auto_device, monkeypatch):
    calls = []

    def load(device):
        def segments(audio):
            calls.append((device, audio))
            yield SimpleNamespace(words=[SimpleNamespace(word=audio, start=0, end=0.2)])
            if device == "cuda" and audio == "second":
                raise RuntimeError("CUDA out of memory")

        return SimpleNamespace(model=SimpleNamespace(device=device),
                               transcribe=lambda audio, **opts: (segments(audio), None))

    monkeypatch.setattr(asr, "_load_model", load)
    monkeypatch.setattr(asr, "_audio_windows", lambda _: [
        ("first", 0, 0, 1, 3), ("second", 1, 1, 2, 3), ("third", 2, 2, 3, 3),
    ])
    result = asr.transcribe("speech.wav")
    assert calls == [("cuda", "first"), ("cuda", "second"), ("cpu", "second"), ("cpu", "third")]
    assert result["devices"] == ["cuda", "cpu"]
    assert [w["word"] for w in result["words"]] == ["first", "second", "third"]

    monkeypatch.setenv("BANCUT_WHISPER_DEVICE", "cuda")
    monkeypatch.setattr(asr, "_model", None)
    with pytest.raises(RuntimeError, match="CUDA out of memory"):
        asr.transcribe("speech.wav")
