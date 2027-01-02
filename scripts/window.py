"""Desktop UI shared by the Windows and Linux launchers."""
import os
import re
import sys
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

import webview
from webview.dom.element import Element


def _stream_webview_uploads(window):
    """Run on the WinForms thread, after pywebview registers its request filter."""
    if webview.renderer != "edgechromium":
        return
    from Microsoft.Web.WebView2.Core import CoreWebView2WebResourceContext

    def initialized(sender, args):
        if args.IsSuccess:
            # pywebview 6.2.1 intercepts every request for its request_sent event.
            # WebView2 then tries to allocate the entire video before the POST.
            # BANCUT uses no request hooks. Let Chromium stream files directly.
            sender.CoreWebView2.RemoveWebResourceRequestedFilter("*", CoreWebView2WebResourceContext.All)

    window.native.webview.CoreWebView2InitializationCompleted += initialized


def _enable_drops(window, url, drop_dir):
    """Resolve one desktop drop without sending a path or video bytes to JavaScript."""
    def dropped(event):
        request_id = event.get("bancutDrop", "")
        if not event.get("isTrusted") or not re.fullmatch(r"[a-f0-9]{32}", request_id) or window.get_current_url() != url:
            return
        files = event.get("dataTransfer", {}).get("files", [])
        token = ""
        if len(files) == 1 and files[0].get("pywebviewFullPath"):
            file = files[0]
            path = Path(file["pywebviewFullPath"])
            try:
                # pywebview matches native drops by name. Reject stale matches.
                if path.is_absolute() and path.name == file["name"]:
                    stat = path.stat()
                    if stat.st_size == file["size"] and abs(stat.st_mtime_ns // 1_000_000 - file["lastModified"]) < 1000:
                        ticket = Path(drop_dir) / uuid.uuid4().hex
                        ticket.write_text(str(path), encoding="utf-8")
                        token = ticket.name
            except OSError:
                pass  # The studio offers the picker when the drop is unavailable.
        window.run_js(f"window.dispatchEvent(new CustomEvent('bancut-drop-{request_id}', {{detail:'{token}'}}))")

    # pywebview 6.2.1 wraps evaluate_js in eval(), which WebKit blocks under
    # our CSP. Its document lookup and listener registration are synchronous.
    # Run those scripts directly, keeping the native drop registry on this window.
    def run_dom_script(script):
        result = window.run_js(script)
        if result is None:
            raise RuntimeError("Could not register the desktop drop handler.")
        return result

    document = Element(SimpleNamespace(dom=window.dom, evaluate_js=run_dom_script), "document")
    document.on("drop", dropped)
    window.run_js("document.documentElement.dataset.desktopDrop = 'true'")


def _check_studio(window, timeout=10):
    # GTK cannot marshal a JS Promise as a native return value. Start one
    # request and read only primitive values while React finishes mounting.
    window.run_js(
        "void fetch('/api/projects').then(r => {"
        "document.body.dataset.apiCheck = r.ok ? 'ok' : 'failed'"
        "}).catch(() => {document.body.dataset.apiCheck = 'failed'})"
    )
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status = window.run_js("document.body.dataset.apiCheck")
        if status == "failed":
            raise RuntimeError("The desktop session could not access projects.")
        if status == "ok" and window.run_js(
            "document.documentElement.dataset.desktopDrop === 'true' && "
            "document.querySelector('#root button#import-video') !== null"
        ) is True:
            return True
        time.sleep(0.1)
    return False


def show(url, profile, drop_dir, token):
    # A persistent WebView profile can reuse an old index from the same local port.
    # Refresh the entry page while keeping the content-hashed assets cacheable.
    nonce = uuid.uuid4().hex
    connect = f"{url}connect?launch={nonce}"
    url = f"{url}?launch={nonce}"
    if not re.fullmatch("[a-f0-9]{64}", token):
        raise RuntimeError("Missing desktop session.")
    windows = sys.platform == "win32"
    webview.settings["ALLOW_DOWNLOADS"] = True
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = False
    window = webview.create_window("BANCUT", connect, width=1280, height=820,
                                   min_size=(720, 480), background_color="#151517")
    if windows:
        window.events.before_show += _stream_webview_uploads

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

    started = False

    def on_load():
        nonlocal loaded, started
        if not started and window.get_current_url() == connect:
            started = True
            # A blank, same-origin page exchanges the native secret for an HttpOnly
            # session cookie before the UI, video player or downloads issue requests.
            window.run_js(
                "void fetch('/api/session',{method:'POST',headers:{Authorization:'Bearer " + token + "'}})"
                ".then(r=>{if(!r.ok)throw Error();location.replace('/?launch=" + nonce + "')})"
                ".catch(()=>{document.body.textContent='BANCUT session failed. Restart BANCUT.'})"
            )
            return
        try:
            if window.get_current_url() == url:
                _enable_drops(window, url, drop_dir)
                if smoke:
                    loaded = _check_studio(window)
        finally:
            if smoke:
                window.destroy()

    window.events.loaded += on_load
    icon = Path(__file__).with_name("bancut.ico")
    webview.start(gui="edgechromium" if windows else "gtk", private_mode=False,
                  storage_path=profile, icon=str(icon))
    if windows and webview.renderer == "mshtml":
        raise RuntimeError("Install Microsoft Edge WebView2 Runtime and reopen BANCUT.")
    # The initial document and JS bundle exercise the same wildcard filter as uploads.
    if smoke and windows and window.events.request_sent.is_set():
        raise RuntimeError("WebView2 is intercepting requests and may buffer large video uploads.")
    if smoke and not loaded:
        raise RuntimeError("The desktop import control did not load.")


if __name__ == "__main__":
    show(*sys.argv[1:], sys.stdin.buffer.read(64).decode("ascii"))
