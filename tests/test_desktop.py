import socket
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from app.main import app

import pytest

from scripts.launch import HOST, lock_library, studio


def test_desktop_drop_and_readiness_use_direct_scripts(monkeypatch, tmp_path):
    pytest.importorskip("webview")
    from webview.dom import _dnd_state
    from scripts import window

    monkeypatch.setitem(_dnd_state, "num_listeners", 0)
    states = iter([None, "ok", "ok"])
    controls = iter([False, True])
    requests = []

    def run_js(script):
        assert "eval(" not in script
        if "getOwnPropertyNames" in script:
            return ["drop"]
        if "addEventListener" in script:
            return "handler"
        if script.startswith("void fetch"):
            requests.append(script)
        if script == "document.body.dataset.apiCheck":
            return next(states)
        if "button#import-video" in script:
            return next(controls)

    desktop = SimpleNamespace(dom=SimpleNamespace(_elements={}), run_js=run_js)
    window._enable_drops(desktop, "http://127.0.0.1:8000/", tmp_path)
    assert _dnd_state["num_listeners"] == 1
    assert len(desktop.dom._elements["document"]._event_handlers["drop"]) == 1
    assert window._check_studio(desktop)
    assert len(requests) == 1 and "/api/projects" in requests[0]
    states = iter(["failed"])
    with pytest.raises(RuntimeError, match="access projects"):
        window._check_studio(desktop)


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
                policy = response.headers["Content-Security-Policy"]
                assert "default-src 'self'" in policy and "'unsafe-eval'" not in policy
                assert b"BANCUT" in response.read()
            with pytest.raises(HTTPError) as error:
                urlopen(url + "api/projects", timeout=5)
            assert error.value.code == 401
            auth = app.state.session.headers()
            with urlopen(Request(url + "api/projects", headers=auth), timeout=5) as response:
                assert response.status == 200
        with pytest.raises(OSError):
            socket.create_connection((HOST, int(url.rstrip("/").split(":")[-1])), timeout=1)
