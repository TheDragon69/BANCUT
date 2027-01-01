"""Recognition helper logic that works without the optional faster-whisper package."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app import asr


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
    monkeypatch.setattr(asr, "_audio_windows", lambda path, checkpoint: [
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


@pytest.mark.parametrize("fail_batch", [False, True])
def test_long_cuda_decode_preserves_context_order_and_checkpoint(auto_device, monkeypatch, tmp_path, fail_batch):
    """Emulate just the model boundary, including unequal prompts and a failed GPU batch."""
    import numpy as np
    import ctranslate2 as ct

    calls = []

    class Backend:
        device = "cuda"

        def generate(self, features, prompts, **opts):
            ids = np.asarray(features).reshape(-1).tolist()
            calls.append(ids)
            if len(ids) > 1 and fail_batch:
                raise RuntimeError("CUDA out of memory")
            return [(i, prompt) for i, prompt in zip(ids, prompts, strict=True)]

    class Model:
        model = Backend()

        def transcribe(self, audio, **opts):
            assert opts == dict(language="en", word_timestamps=True, vad_filter=True, beam_size=5)
            number = round(float(audio[0]) * 8)
            enc = ct.StorageView.from_array(np.array([[[number]]], dtype=np.float32))

            def segments():
                for prompt in [[1, 2, 3], [number] * (4 + number % 2), [number] * 6]:
                    result, context = self.model.generate(enc, [prompt], beam_size=5)[0]
                    assert (result, context) == (number, prompt)
                    if len(prompt) == 3:
                        word = SimpleNamespace(word=str(number), start=1.0, end=2.0)
                        yield SimpleNamespace(words=[word], end=2.5)

            return segments(), SimpleNamespace(language="en")

    monkeypatch.setattr(asr, "_model", Model())
    monkeypatch.setenv("BANCUT_WHISPER_BATCH_SIZE", "3")
    monkeypatch.setattr(asr, "_CHUNK_SECONDS", 3)
    monkeypatch.setattr(asr, "_CONTEXT_SECONDS", 0)
    import wave
    path = tmp_path / "long.wav"
    with wave.open(str(path), "wb") as w:
        w.setparams((1, 2, 16000, 0, "NONE", ""))
        for i in range(7):
            w.writeframes(np.full(48000, i * 4096, dtype="<i2").tobytes())
    folder = tmp_path / "checkpoint"
    progress = []
    out = asr.transcribe(str(path), "en", lambda d, i, n: progress.append(i), checkpoint=folder)
    assert any(len(batch) > 1 for batch in calls)
    assert [w["word"] for w in out["words"]] == list("0123456")
    assert [w["start"] for w in out["words"]] == [1, 4, 7, 10, 13, 16, 19]
    assert progress == sorted(progress)
    assert progress[1] == pytest.approx(3.5)  # 2.5 of the first three windows decoded
    assert progress[-1] == 7
    calls.clear()
    assert asr.transcribe(str(path), "en", checkpoint=folder) == out
    assert not calls

    def pause():
        if calls:
            raise asr.AnalysisStopped("pause")

    with pytest.raises(asr.AnalysisStopped, match="pause"):
        asr.transcribe(str(path), "en", check_stop=pause)
    # A worker awaiting its next decode must not block shutdown or leak a result.
    calls.clear()
    monkeypatch.setenv("BANCUT_WHISPER_BATCH_SIZE", "1")
    assert asr.transcribe(str(path), "en") == out
    assert all(len(batch) == 1 for batch in calls)
