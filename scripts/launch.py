"""Run one local API for the lifetime of the desktop window."""
import asyncio
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager

import uvicorn

from app import config
from app.access import Session

HOST = "127.0.0.1"


@contextmanager
def lock_library(directory):
    # Keep the file in place. The OS releases its lock even after a crash.
    with (directory / "desktop.lock").open("a+b") as handle:
        try:
            if os.name == "nt":
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError("BANCUT is already using this library. Check for an open window or finishing jobs.") from exc
        yield


@contextmanager
def studio():
    with socket.socket() as listener:
        for port in range(8000, 8010):
            try:
                listener.bind((HOST, port))
                break
            except OSError:
                continue
        else:
            raise RuntimeError("Ports 8000-8009 are busy.")
        from app.main import app
        app.state.session = Session(os.environ.get("BANCUT_API_TOKEN") if os.environ.get("BANCUT_NO_BROWSER") else None)
        server = uvicorn.Server(uvicorn.Config(app, host=HOST, port=port, access_log=False,
                                                proxy_headers=False, ws="none"))

        def serve() -> None:
            if sys.platform == "win32":
                # Rapid WebView range-request resets can strand Proactor transports at shutdown.
                with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
                    runner.run(server.serve(sockets=[listener]))
            else:
                server.run(sockets=[listener])

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        try:
            while not server.started:
                if not thread.is_alive():
                    raise RuntimeError("BANCUT could not start its local service.")
                time.sleep(0.05)
            yield f"http://{HOST}:{port}/"
        finally:
            server.should_exit = True
            thread.join()
            app.state.session = Session()


def main():
    from app.jobs import manager

    with lock_library(config.DATA_DIR):
        try:
            with tempfile.TemporaryDirectory(prefix="bancut-drops-") as drop_dir, studio() as url:
                from app.main import app
                # The GTK window runs in a separate interpreter. Only the native
                # window writes paths here. The studio receives a one-use ID.
                app.state.drop_dir = drop_dir
                profile = str(config.DATA_DIR / "desktop")
                if os.environ.get("BANCUT_NO_BROWSER"):
                    print(url, flush=True)
                    threading.Event().wait()
                elif sys.platform == "linux":
                    # GTK bindings belong to the distribution's Python.
                    subprocess.run([os.environ["BANCUT_GTK_PYTHON"], "-m", "scripts.window", url, profile, drop_dir],
                                   input=app.state.session.bearer.encode("ascii"), check=True)
                else:
                    from scripts.window import show
                    show(url, profile, drop_dir, app.state.session.bearer)
        finally:
            manager.shutdown()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
