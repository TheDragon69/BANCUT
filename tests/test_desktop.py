import socket
from urllib.request import urlopen

import pytest

from scripts.launch import HOST, lock_library, studio


def test_library_is_exclusive_until_close(tmp_path):
    with lock_library(tmp_path):
        with pytest.raises(RuntimeError, match="already using"):
            with lock_library(tmp_path):
                pytest.fail("duplicate desktop")
    with lock_library(tmp_path):
        pass


def test_studio_serves_ui_then_releases_port():
    with socket.socket() as busy:
        try:
            busy.bind((HOST, 8000))
        except OSError:
            pass  # An existing service also exercises the fallback.
        with studio() as url:
            assert url.startswith("http://127.0.0.1:800")
            assert url != "http://127.0.0.1:8000/"
            with urlopen(url, timeout=5) as response:
                assert b"BANCUT" in response.read()
            with urlopen(url + "api/projects", timeout=5) as response:
                assert response.status == 200
        with pytest.raises(OSError):
            socket.create_connection((HOST, int(url.rstrip("/").split(":")[-1])), timeout=1)
