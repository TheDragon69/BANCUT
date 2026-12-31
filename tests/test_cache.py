"""Content-hash caches."""

from __future__ import annotations

from app import cache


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
