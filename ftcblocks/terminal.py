"""Opens the user's own Claude Code in a terminal window, in the project folder.

It runs as installed, with the user's own login: this app never sees the login or the conversation.
"""

import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from .project import ProjectError

LINUX = [("x-terminal-emulator", "-e"), ("gnome-terminal", "--"), ("konsole", "-e"), ("xfce4-terminal", "-x"), ("xterm", "-e")]


def find_claude():
    """The claude program; its installer's folder may not be on the PATH yet."""
    home = Path.home() / ".local/bin"
    return shutil.which("claude") or next((str(p) for p in (home / "claude.exe", home / "claude") if p.is_file()), None)


def command(claude, folder):
    """(command, extra Popen options) that opens a new terminal window."""
    if sys.platform == "win32":
        return [claude], dict(creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0x10))
    if sys.platform == "darwin":
        line = f"cd {shlex.quote(str(folder))} && {shlex.quote(claude)}".replace("\\", "\\\\").replace('"', '\\"')
        return ["osascript", "-e", f'tell application "Terminal" to do script "{line}"', "-e", 'tell application "Terminal" to activate'], {}
    for name, flag in LINUX:
        if shutil.which(name):
            return [name, flag, claude], dict(start_new_session=True)
    raise ProjectError("No terminal program was found. Open one in the project folder and type: claude")


def open_claude(folder):
    claude = find_claude()
    if not claude:
        raise ProjectError("Claude Code was not found on this computer. Install it from claude.com/claude-code, then start FTC Blocks again.")
    cmd, options = command(claude, folder)
    subprocess.Popen(cmd, cwd=folder, env={k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}, **options)
