"""The windows next to the app. The real thing needs Windows, so here are stand-ins for pywebview."""

import sys
import types

from ftcblocks import window
from ftcblocks.server import App


class Args:
    def __init__(self, uri):
        self.uri = uri

    def get_Uri(self):   # noqa: N802
        return self.uri


def stand_in(monkeypatch, chromium=True):
    class EdgeChrome:
        sent = []

        def on_new_window_request(self, sender, args):
            self.sent.append(args.get_Uri())
    forms = types.SimpleNamespace(is_chromium=chromium, Chromium=types.SimpleNamespace(EdgeChrome=EdgeChrome))
    monkeypatch.setitem(sys.modules, "webview", types.ModuleType("webview"))
    platforms = types.ModuleType("webview.platforms")
    platforms.winforms = forms
    monkeypatch.setitem(sys.modules, "webview.platforms", platforms)
    monkeypatch.setattr(sys, "platform", "win32")
    return EdgeChrome


def test_only_empty_windows_open_in_the_app(monkeypatch):
    edge = stand_in(monkeypatch)
    assert window.set_up() == ("top", window.on_top)
    for uri in ("about:blank", "https://github.com/"):
        edge().on_new_window_request(None, Args(uri))
    assert edge.sent == ["https://github.com/"]   # to the web browser, as before


def test_without_windows_the_tools_stay_in_the_page(monkeypatch):
    stand_in(monkeypatch, chromium=False)
    assert window.set_up() == ("", None)
    edge = stand_in(monkeypatch)
    del edge.on_new_window_request   # another version of pywebview
    assert window.set_up() == ("", None)
    monkeypatch.setattr(sys, "platform", "darwin")
    assert window.set_up() == ("", None)


def test_the_page_hears_what_it_may_do():
    app = App()
    assert app.api_start()["windows"] == "yes" and app.api_on_top() == dict(done=False)   # in a web browser
    app.windows, app.on_top = "top", lambda: True
    assert app.api_start()["windows"] == "top" and app.api_on_top() == dict(done=True)
