import base64
import os
import subprocess
import sys
import time
import types

import pytest

from ftcblocks import terminal
from ftcblocks.project import ProjectError

ECHO = r"""#!/usr/bin/env python3
import os, sys, signal
print("in", os.getcwd(), sys.stdin.isatty(), tuple(os.get_terminal_size()), "\u05e9", flush=True)
signal.signal(signal.SIGWINCH, lambda *_: print("size", tuple(os.get_terminal_size()), flush=True))
signal.signal(signal.SIGINT, lambda *_: print("interrupted", flush=True))
while True:
    line = input()
    if line == "quit":
        print("bye"); break
    print("got", line, flush=True)
"""


def until(term, text):
    end = time.monotonic() + 8
    while time.monotonic() < end:
        got = base64.b64decode(term.poll(0)["data"]).decode()
        if text in got:
            return got
        time.sleep(.02)
    raise AssertionError(f"no {text!r} in {got!r}")


@pytest.fixture
def program(tmp_path):
    p = tmp_path / "my claude"
    p.write_text(ECHO)
    p.chmod(0o755)
    return str(p)


@pytest.mark.skipif(os.name == "nt", reason="needs a Unix terminal")
def test_a_real_terminal(program, tmp_path):
    t = terminal.Terminal([program], tmp_path, 24, 90)
    until(t, f"in {tmp_path} True (90, 24) \u05e9")
    t.write("hello \u05e9\r")
    until(t, "got hello \u05e9")
    t.resize(30, 100)
    until(t, "size (100, 30)")
    t.write("\x03")
    until(t, "interrupted")
    seen = t.poll(0)["next"]
    start = time.monotonic()
    assert t.poll(seen, wait=.1)["data"] == "" and time.monotonic() - start >= .09
    t.write("quit\r")
    until(t, "bye")
    t.poll(t.poll(0)["next"], wait=5)
    assert not t.poll(10 ** 9)["running"]
    t.write("late")   # must not raise


@pytest.mark.skipif(os.name == "nt", reason="needs a Unix terminal")
def test_close_ends_the_program(program, tmp_path):
    t = terminal.Terminal([program], tmp_path, 24, 90)
    until(t, "in ")
    t.close()
    assert t.pty.process.poll() is not None


def test_old_output_is_dropped(monkeypatch):
    monkeypatch.setattr(terminal, "KEEP", 100)
    parts = [bytes([65 + n]) * 30 for n in range(10)] + [b""]
    monkeypatch.setattr(terminal, "WindowsPty" if os.name == "nt" else "UnixPty", lambda *a: types.SimpleNamespace(read=lambda: parts.pop(0)))
    t = terminal.Terminal(["x"], ".", 24, 80)
    while t.running:
        time.sleep(.01)
    got = t.poll(0)
    assert got["next"] == 300 and len(t.out) <= 100 and base64.b64decode(got["data"]).endswith(b"J" * 30)
    assert base64.b64decode(t.poll(290)["data"]) == b"J" * 10


def test_windows_calls(monkeypatch, tmp_path):
    """The calls made to pywinpty, checked against its published interface."""
    calls = []

    class PTY:
        pid = 7

        def __init__(self, cols, rows):
            calls.append((cols, rows))
            self.out = ["", "caf\u00e9"]

        def spawn(self, appname, cmdline=None, cwd=None, env=None):
            calls.append((appname, cmdline, cwd, env))

        def isalive(self):
            return bool(self.out)

        def read(self, blocking=False):
            return self.out.pop(0) if self.out else ""

        def set_size(self, cols, rows):
            calls.append(("size", cols, rows))

    monkeypatch.setitem(sys.modules, "winpty", types.SimpleNamespace(PTY=PTY))
    monkeypatch.setattr(subprocess, "run", lambda cmd, **_: calls.append(cmd))
    p = terminal.WindowsPty([r"C:\x\claude.exe"], tmp_path, dict(A="1", B="2"), 24, 80)
    assert calls == [(80, 24), (r"C:\x\claude.exe", None, str(tmp_path), "A=1\0B=2\0")]
    p.resize(10, 20)
    p.kill()
    assert calls[2:] == [("size", 20, 10), ["taskkill", "/f", "/t", "/pid", "7"]]
    assert p.read() == "caf\u00e9".encode() and p.read() == b""


def test_npm_install_goes_through_cmd(monkeypatch):
    monkeypatch.setenv("COMSPEC", "cmd.exe")
    assert terminal.windows_command(r"C:\Program Files\claude.CMD") == ("cmd.exe", r' /d /s /c ""C:\Program Files\claude.CMD""')


@pytest.mark.parametrize("which, folder, exe", [("claude", ".local/bin", "claude.exe"), ("codex", ".local/bin", "codex"), ("agy", ".local/bin", "agy"),
                                                ("codex", "local/Programs/OpenAI/Codex/bin", "codex.exe"), ("agy", "local/agy/bin", "agy.exe")])
def test_not_installed_then_found(monkeypatch, tmp_path, which, folder, exe):
    monkeypatch.setattr(terminal.shutil, "which", lambda n: None)
    monkeypatch.setattr(terminal.Path, "home", lambda: tmp_path)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    with pytest.raises(ProjectError, match="not found.*Install it from"):
        terminal.start(which, tmp_path, 24, 80)
    exe = tmp_path / folder / exe
    exe.parent.mkdir(parents=True)
    exe.touch()
    assert terminal.find(which) == str(exe)


@pytest.mark.skipif(os.name == "nt", reason="needs a Unix terminal")
def test_install_runs_in_the_terminal(monkeypatch):
    monkeypatch.setitem(terminal.PROGRAMS["codex"], "unix", "echo installing | cat; test -t 0 && echo with a terminal")
    t = terminal.install("codex", 24, 80)
    assert "installing" in until(t, "with a terminal") and t.poll(0)["installing"]
    with pytest.raises(ProjectError):
        terminal.install("claude", 24, 80)


def test_install_command_line_on_windows():
    assert terminal.windows_command("powershell.exe", "-NoProfile", "-Command", "irm https://x/y.ps1 | iex") == (
        "powershell.exe", ' -NoProfile -Command "irm https://x/y.ps1 | iex"')


def test_programs_run_with_the_python_that_has_a_console(tmp_path):
    """The installed app runs with pythonw.exe. With that, Windows opens a window of its own for Java."""
    for name in ("pythonw.exe", "python.exe"):
        (tmp_path / name).touch()
    assert terminal.console_python(str(tmp_path / "pythonw.exe")) == str(tmp_path / "python.exe")
    assert terminal.console_python(str(tmp_path / "python.exe")) == str(tmp_path / "python.exe")
    (tmp_path / "python.exe").unlink()
    assert terminal.console_python(str(tmp_path / "pythonw.exe")) == str(tmp_path / "pythonw.exe")
    assert terminal.console_python("/usr/bin/python3") == "/usr/bin/python3"
