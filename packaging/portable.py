"""Entry point inside the Linux executable. Only the system Python runs this."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import zipfile


def main():
    try:
        import gi
        gi.require_version("Gtk", "3.0")
        from gi.repository import GLib, Gtk
    except (ImportError, ValueError):
        message = "BANCUT requires Python GTK 3 bindings. Install the BANCUT DEB package for automatic dependency setup."
        if shutil.which("zenity"):
            subprocess.run(["zenity", "--error", "--text", message])
        sys.exit(message)

    splash = Gtk.Window(title="BANCUT")
    splash.set_position(Gtk.WindowPosition.CENTER)
    splash.set_resizable(False)
    splash.set_deletable(False)
    splash.set_border_width(28)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
    splash.add(box)
    spinner = Gtk.Spinner()
    spinner.start()
    box.add(spinner)
    box.add(Gtk.Label(label="Starting BANCUT…\nFirst setup requires internet access."))
    splash.show_all()

    failed = False

    def finish(error):
        nonlocal failed
        failed = bool(error)
        splash.hide()
        if error and os.environ.get("BANCUT_DESKTOP_SMOKE") != "1":
            dialog = Gtk.MessageDialog(message_type=Gtk.MessageType.ERROR,
                                       buttons=Gtk.ButtonsType.CLOSE, text="BANCUT")
            dialog.format_secondary_text(error)
            dialog.run()
            dialog.destroy()
        Gtk.main_quit()

    def run():
        try:
            gi.require_version("WebKit2", "4.1")
            with tempfile.TemporaryDirectory(prefix="bancut-") as folder:
                with zipfile.ZipFile(sys.argv[0]) as bundle:
                    bundle.extractall(folder)
                env = os.environ.copy()
                env.pop("BANCUT_NO_BROWSER", None)
                with subprocess.Popen(["/bin/bash", "BANCUT.command"], cwd=folder, env=env,
                                      stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as child:
                    tail = b""
                    for line in child.stdout:
                        sys.stderr.buffer.write(line)
                        tail = (tail + line)[-1000:]
                        if line.strip() == b"BANCUT_READY":
                            GLib.idle_add(splash.hide)
                    if child.wait():
                        raise RuntimeError(tail.decode(errors="replace"))
        except Exception as exc:
            print(exc, file=sys.stderr)
            GLib.idle_add(finish, f"{exc}\n\nFor system dependencies, install the BANCUT DEB package.")
        else:
            GLib.idle_add(finish, None)

    worker = threading.Thread(target=run)
    worker.start()
    Gtk.main()
    worker.join()
    return int(failed)


sys.exit(main())
