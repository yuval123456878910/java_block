"""python -m ftcblocks [folder] [--browser]"""

import argparse
import os
import subprocess
import sys
import threading
import webbrowser

from . import window
from .project import ProjectError
from .server import App, serve
from .update import ROOT


def main():
    for x in ("PYTHONHOME", "PYTHONPATH"):   # settings of another Python: with them, the programs we start would load the wrong files
        os.environ.pop(x, None)
    ap = argparse.ArgumentParser(prog="ftcblocks", description="Edit FTC Java code as blocks.")
    ap.add_argument("project", nargs="?", help="FtcRobotController or TeamCode folder to open")
    ap.add_argument("--browser", action="store_true", help="use the web browser instead of a window")
    ap.add_argument("--no-open", action="store_true", help="only start the server and print its address")
    ap.add_argument("--port", type=int, default=0)
    a = ap.parse_args()

    app = App()
    if a.project:
        try:
            app.api_open(a.project)
        except ProjectError as e:
            sys.exit(str(e))
    server, url = serve(app, a.port)
    # After an update the app starts again. The same way, but with the project that was open last.
    again = lambda: [sys.executable, "-m", "ftcblocks", *app.again, *(["--browser"] if a.browser else []), *(["--no-open"] if a.no_open else []), *(["--port", str(a.port)] if a.port else [])]

    if not a.browser and not a.no_open:
        try:
            import webview
        except ImportError:
            print("pywebview is not installed, using the web browser instead.")
        else:
            win = webview.create_window("FTC Blocks", url, width=1400, height=860, min_size=(900, 560),
                                        background_color="#1B222B" if app.dark else "#FFFFFF")

            def pick():
                kind = webview.FileDialog.FOLDER if hasattr(webview, "FileDialog") else webview.FOLDER_DIALOG
                got = win.create_file_dialog(kind)
                return got[0] if got else None

            app.pick_folder, app.close = pick, win.destroy
            app.windows, app.on_top = window.set_up()
            try:
                webview.start()
                if app.again is not None:
                    subprocess.Popen(again(), cwd=ROOT)
                return
            except Exception as e:   # no GUI toolkit on this computer
                app.pick_folder, app.windows, app.on_top = None, "yes", None
                print(f"Could not open a window ({e}), using the web browser instead.")
    print(f"FTC Blocks is running at {url}\nPress Ctrl+C to stop.")
    if not a.no_open:
        webbrowser.open(url)
    end = threading.Event()
    app.close = end.set
    try:
        while not end.wait(3600):   # Windows does not see Ctrl+C in a wait without an end
            pass
        server.shutdown()
        server.server_close()
        subprocess.call(again(), cwd=ROOT)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
