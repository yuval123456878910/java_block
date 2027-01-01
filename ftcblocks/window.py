"""Lets the page open windows of its own in the native window on Windows. Other systems show those tools inside the page."""

import sys
import time

LESSON = "FTC Blocks lesson"   # the title that tutorial.js gives its window


def set_up():
    """-> (what the page may do, a function that puts the lesson in front or None); see App.windows"""
    if sys.platform != "win32":
        return "", None
    try:
        from webview.platforms import winforms
        if not winforms.is_chromium:
            return "", None
        allow(winforms.Chromium.EdgeChrome)
    except Exception as e:   # another version of pywebview: the tools stay inside the page
        print(f"No windows of their own for the tools ({e}).")
        return "", None
    return "top", on_top


def allow(browser):
    """pywebview sends every new window to the web browser. An empty one is ours, and WebView2 opens it itself if nobody handles it."""
    before = browser.on_new_window_request

    def on_new_window_request(self, sender, args):
        if str(args.get_Uri()) not in ("", "about:blank"):
            before(self, sender, args)
    browser.on_new_window_request = on_new_window_request


def on_top(seconds=3):
    """Keeps the window with the lesson in front of the app. Returns whether that worked."""
    import ctypes
    from ctypes import wintypes
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, *[ctypes.c_int] * 4, wintypes.UINT]
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def look(hwnd, _):
        text = ctypes.create_unicode_buffer(200)
        user.GetWindowTextW(wintypes.HWND(hwnd), text, 200)
        if LESSON in text.value and user.IsWindowVisible(wintypes.HWND(hwnd)):
            found.append(hwnd)
        return True
    end = time.monotonic() + seconds
    while time.monotonic() < end:   # it may still be opening
        user.EnumWindows(look, 0)
        if found:
            return all([user.SetWindowPos(h, wintypes.HWND(-1), 0, 0, 0, 0, 0x13) for h in found])   # -1: topmost; 0x13: same place and size, and do not take the focus
        time.sleep(.1)
    return False
