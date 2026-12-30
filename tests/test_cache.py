"""Content-hash caches and TTS cache keys."""

from __future__ import annotations

from app import cache, config


def test_content_hash_and_stable_key():
    assert cache.content_hash("abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert cache.content_hash("abc") == cache.content_hash(b"abc")
    assert cache.content_hash("abc") != cache.content_hash("abd")

    assert cache.stable_key({"a": 1, "b": 2}) == cache.stable_key({"b": 2, "a": 1})
    assert cache.stable_key({"a": 1}) != cache.stable_key({"a": 2})
    # Unicode is preserved (not escaped), so Russian text keys deterministically.
    assert len(cache.stable_key({"text": "Привет"})) == 64


def test_file_hash(tmp_path):
    path = tmp_path / "blob.bin"
    path.write_bytes(b"hello world")
    assert cache.file_hash(path) == cache.content_hash(b"hello world")


def test_tts_key_depends_on_every_input():
    base = dict(provider="sapi", voice="Microsoft Zira Desktop", language="en", text="hello", rate_pct=0, pitch=0, style="neutral", seed=0)
    base_key = cache.tts_key(**base)
    assert len(base_key) == 64
    for field, value in (
        ("provider", "placeholder"),
        ("voice", "Microsoft Irina Desktop"),
        ("language", "ru"),
        ("text", "hello!"),
        ("rate_pct", 16),
        ("pitch", 2),
        ("style", "angry"),
        ("seed", 7),
    ):
        changed = dict(base)
        changed[field] = value
        assert cache.tts_key(**changed) != base_key, field


def test_tts_path_and_cache_stats():
    key = cache.tts_key("placeholder", "tone", "en", "hello", 0)
    path = cache.tts_path(key)
    assert path == config.TTS_CACHE_DIR / f"{key}.wav"
    assert path.suffix == ".wav"

    path.write_bytes(b"x" * 128)
    cache.record_tts(hit=False, synthesized=True)
    cache.record_tts(hit=True)
    cache.record_tts(hit=True)
    stats = cache.stats()
    assert stats["tts_entries"] == 1
    assert stats["tts_bytes"] == 128
    assert stats["tts_misses"] == 1
    assert stats["tts_synthesized"] == 1
    assert stats["tts_hits"] == 2
    for key_name in ("asr_entries", "detect_entries", "audio_entries"):
        assert stats[key_name] == 0
