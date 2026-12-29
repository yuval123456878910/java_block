"""python -m ftcblocks [folder] [--browser]"""

import argparse
import sys
import threading
import webbrowser

from .project import ProjectError
from .server import App, serve


def main():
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
    _, url = serve(app, a.port)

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

            app.pick_folder = pick
            try:
                webview.start()
                return
            except Exception as e:   # no GUI toolkit on this computer
                app.pick_folder = None
                print(f"Could not open a window ({e}), using the web browser instead.")
    print(f"FTC Blocks is running at {url}\nPress Ctrl+C to stop.")
    if not a.no_open:
        webbrowser.open(url)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
