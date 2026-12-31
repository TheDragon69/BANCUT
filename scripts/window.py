"""Desktop UI shared by the Windows and Linux launchers."""
import os
import sys
from pathlib import Path

import webview


def show(url, profile):
    windows = sys.platform == "win32"
    webview.settings["ALLOW_DOWNLOADS"] = True
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = False
    window = webview.create_window("BANCUT", url, width=1280, height=820,
                                   min_size=(720, 480), background_color="#151517")
    if windows:
        def ready():
            if webview.renderer == "mshtml":
                print("Microsoft Edge WebView2 Runtime is required.", file=sys.stderr, flush=True)
                window.destroy()
            else:
                print("BANCUT_READY", flush=True)

        window.events.shown += ready
    elif sys.platform == "linux":
        window.events.shown += lambda: print("BANCUT_READY", flush=True)
    smoke = os.environ.get("BANCUT_DESKTOP_SMOKE") == "1"
    loaded = False
    if smoke:
        def verify():
            nonlocal loaded
            try:
                loaded = bool(window.evaluate_js("document.querySelector('#root input[type=file]') !== null"))
            finally:
                window.destroy()

        window.events.loaded += verify
    icon = Path(__file__).with_name("bancut.ico")
    webview.start(gui="edgechromium" if windows else "gtk", private_mode=False,
                  storage_path=profile, icon=str(icon))
    if windows and webview.renderer == "mshtml":
        raise RuntimeError("Install Microsoft Edge WebView2 Runtime and reopen BANCUT.")
    if smoke and not loaded:
        raise RuntimeError("The desktop import control did not load.")


if __name__ == "__main__":
    show(*sys.argv[1:])
