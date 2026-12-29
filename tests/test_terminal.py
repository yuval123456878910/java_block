import shlex

import pytest

from ftcblocks import terminal
from ftcblocks.project import ProjectError


def opened(monkeypatch, platform, folder):
    calls = []
    monkeypatch.setattr(terminal.sys, "platform", platform)
    monkeypatch.setattr(terminal.shutil, "which", lambda n: f"/bin/{n}" if n in ("claude", "konsole") else None)
    monkeypatch.setattr(terminal.subprocess, "Popen", lambda cmd, **kw: calls.append((cmd, kw)))
    terminal.open_claude(folder)
    return calls[0]


def test_windows_opens_a_new_console_in_the_project(monkeypatch, tmp_path):
    cmd, kw = opened(monkeypatch, "win32", tmp_path)
    assert cmd == ["/bin/claude"] and kw["cwd"] == tmp_path and kw["creationflags"] == 0x10


def test_mac_quotes_the_folder(monkeypatch, tmp_path):
    cmd, _ = opened(monkeypatch, "darwin", 'a "b" c\'s; rm x')
    script = cmd[2].split('do script "', 1)[1][:-1].replace('\\"', '"').replace("\\\\", "\\")
    assert shlex.split(script) == ["cd", 'a "b" c\'s; rm x', "&&", "/bin/claude"]


def test_linux(monkeypatch, tmp_path):
    assert opened(monkeypatch, "linux", tmp_path)[0] == ["konsole", "-e", "/bin/claude"]


def test_not_installed(monkeypatch, tmp_path):
    monkeypatch.setattr(terminal.shutil, "which", lambda n: None)
    monkeypatch.setattr(terminal.Path, "home", lambda: tmp_path)
    with pytest.raises(ProjectError, match="not found"):
        terminal.open_claude(tmp_path)
    exe = tmp_path / ".local/bin/claude.exe"
    exe.parent.mkdir(parents=True)
    exe.touch()
    assert terminal.find_claude() == str(exe)
