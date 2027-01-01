"""Runs the user's own Claude Code, Codex or Antigravity in a terminal inside the window.

The program runs as installed, with the user's own login.  This app only passes on the keys that are
typed and the text that comes back.
"""

import atexit
import base64
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import testing
from .deploy import ROBOT
from .project import ProjectError, write_atomic

SKILL = Path(__file__).parent / "skill/SKILL.md"
MARK = b"<!-- Written by FTC Blocks"
KEEP = 1_000_000   # bytes of output kept, to draw the screen again after the page was reloaded


def console_python(path):
    """The installed app runs with pythonw, which has no console. In the terminal it would write nothing, and Windows would open a black window for every program it starts."""
    p = Path(path)
    console = p.with_name("python" + p.name[len("pythonw"):])
    return str(console) if p.name.lower().startswith("pythonw") and console.is_file() else path


PYTHON = console_python(sys.executable)

# command: what to run; skills: where it looks for skills in a project; folder: where its installer puts it on Windows, below LOCALAPPDATA (elsewhere it is ~/.local/bin);
# windows, unix: the maker's official installer, or None if this app does not offer to install it.
PROGRAMS = {
    "claude": dict(name="Claude Code", command="claude", skills=".claude/skills", site="claude.com/claude-code", folder=None, windows=None, unix=None),
    "codex": dict(name="Codex", command="codex", skills=".agents/skills", site="github.com/openai/codex", folder="Programs/OpenAI/Codex/bin",
                  windows="irm https://chatgpt.com/codex/install.ps1 | iex", unix="curl -fsSL https://chatgpt.com/codex/install.sh | sh"),
    "agy": dict(name="Antigravity", command="agy", skills=".agents/skills", site="antigravity.google/download", folder="agy/bin",
                windows="irm https://antigravity.google/cli/install.ps1 | iex", unix="curl -fsSL https://antigravity.google/cli/install.sh | bash"),
}


def find(which):
    """The program; its installer's folder may not be on the PATH yet."""
    p = PROGRAMS[which]
    folders = [Path.home() / ".local/bin"]
    if p["folder"] and os.environ.get("LOCALAPPDATA"):
        folders.append(Path(os.environ["LOCALAPPDATA"]) / p["folder"])
    return shutil.which(p["command"]) or next((str(f / n) for f in folders for n in (p["command"] + ".exe", p["command"]) if (f / n).is_file()), None)


def installer(which):
    """The text of the command that installs a program on this computer."""
    return PROGRAMS[which]["windows" if os.name == "nt" else "unix"]


def windows_command(program, *args):
    """(program, rest of the command line). Installed with npm, claude is a script that cmd has to run."""
    if program.lower().endswith((".cmd", ".bat")):
        return os.environ.get("COMSPEC", r"C:\Windows\System32\cmd.exe"), f' /d /s /c ""{program}"{" " + subprocess.list2cmdline(args) if args else ""}"'
    return program, " " + subprocess.list2cmdline(args) if args else None


class WindowsPty:
    def __init__(self, command, folder, env, rows, cols):
        from winpty import PTY

        self.pty = PTY(cols, rows)
        app, rest = windows_command(*command)
        self.pty.spawn(app, cmdline=rest, cwd=str(folder), env="\0".join(f"{k}={v}" for k, v in env.items()) + "\0")

    def read(self):
        """Waits for output; b'' at the end."""
        while True:
            alive = self.pty.isalive()   # asked first, so that the last words of a program are not lost
            try:
                data = self.pty.read(blocking=False)
            except Exception:   # winpty raises its own error when the program has ended
                return b""
            if data:
                return data.encode("utf-8", "replace")
            if not alive:
                return b""
            time.sleep(.01)

    def write(self, text):
        self.pty.write(text)

    def resize(self, rows, cols):
        self.pty.set_size(cols, rows)

    def kill(self):
        if self.pty.isalive() and self.pty.pid:
            # The whole tree: with npm, claude runs below cmd.
            subprocess.run(["taskkill", "/f", "/t", "/pid", str(self.pty.pid)], capture_output=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


class UnixPty:
    # Makes the terminal the new program's own, so that Ctrl+C and resizing reach it.
    START = "import fcntl, os, sys, termios; fcntl.ioctl(0, termios.TIOCSCTTY, 0); os.execv(sys.argv[1], sys.argv[1:])"

    def __init__(self, command, folder, env, rows, cols):
        self.fd, child = os.openpty()
        self.resize(rows, cols)
        try:
            self.process = subprocess.Popen([PYTHON, "-c", self.START, *command], stdin=child, stdout=child, stderr=child,
                                            cwd=folder, env=env, start_new_session=True)
        finally:
            os.close(child)

    def read(self):
        try:
            return os.read(self.fd, 65536)
        except OSError:   # Linux reports the end as an error
            return b""

    def write(self, text):
        data = text.encode()
        while data:
            data = data[os.write(self.fd, data):]

    def resize(self, rows, cols):
        import fcntl
        import struct
        import termios

        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

    def kill(self):
        if self.process.poll() is None:
            os.killpg(self.process.pid, signal.SIGHUP)
            try:
                self.process.wait(2)
            except subprocess.TimeoutExpired:
                os.killpg(self.process.pid, signal.SIGKILL)
                self.process.wait()


class Terminal:
    def __init__(self, command, folder, rows, cols, installing=False, more=()):
        self.installing = installing
        env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
        env.update(TERM="xterm-256color", COLORTERM="truecolor", FTCBLOCKS_PYTHON=PYTHON,   # the skill checks blocks with these
                   FTCBLOCKS_CHECK=str(Path(__file__).parent / "check_blocks.py"), **dict(more))
        try:
            self.pty = (WindowsPty if os.name == "nt" else UnixPty)(command, folder, env, *self._size(rows, cols))
        except ImportError:
            raise ProjectError("The terminal part is not installed. Close FTC Blocks and start it again with run.bat.") from None
        self.out, self.start = bytearray(), 0   # start: number of the first byte still kept
        self.news = threading.Condition()
        self.running = True
        threading.Thread(target=self._read, daemon=True).start()
        atexit.register(self.close)

    @staticmethod
    def _size(rows, cols):
        return max(2, min(500, int(rows))), max(10, min(1000, int(cols)))

    def _read(self):
        while data := self.pty.read():
            with self.news:
                self.out += data
                if len(self.out) > KEEP:
                    cut = len(self.out) - KEEP // 2
                    del self.out[:cut]
                    self.start += cut
                self.news.notify_all()
        with self.news:
            self.running = False
            self.news.notify_all()

    def poll(self, after, wait=20):
        """Output from byte `after` on; waits until there is some."""
        with self.news:
            if self.running and self.start + len(self.out) <= after:
                self.news.wait(wait)
            end = self.start + len(self.out)
            data = bytes(self.out[max(0, after - self.start):])
            return dict(data=base64.b64encode(data).decode(), next=end, running=self.running, installing=self.installing)

    def write(self, text):
        if self.running:
            try:
                self.pty.write(text)
            except Exception:   # it ended at this very moment
                pass

    def resize(self, rows, cols):
        if self.running:
            self.pty.resize(*self._size(rows, cols))

    def close(self):
        atexit.unregister(self.close)
        if self.running:
            try:
                self.pty.kill()
            except OSError:
                pass


def ask_first(folder):
    """Settings for Claude Code that make it ask FTC Blocks before each edit. Returns the arguments for it."""
    command = " ".join(f'"{Path(p).as_posix()}"' for p in (PYTHON, Path(__file__).parent / "ask_edit.py"))   # works in bash and in cmd
    f = folder / "claude-hooks.json"
    try:
        write_atomic(f, json.dumps(dict(hooks=dict(PreToolUse=[dict(matcher="Edit|MultiEdit|Write", hooks=[dict(type="command", command=command, timeout=630)])]))).encode())
    except OSError:
        return []
    return ["--settings", str(f)]


def start(which, folder, rows, cols, args=(), more=()):
    program = find(which)
    if not program:
        raise ProjectError("{name} was not found on this computer. Install it from {site}, then try again.".format(**PROGRAMS[which]))
    return Terminal([program, *args], folder, rows, cols, more=more)


def shell(folder, rows, cols):
    """An ordinary terminal."""
    if os.name == "nt":
        program = shutil.which("powershell") or os.environ.get("COMSPEC", r"C:\Windows\System32\cmd.exe")
    else:
        program = next((s for s in (os.environ.get("SHELL"), "/bin/bash", "/bin/sh") if s and os.access(s, os.X_OK)), "/bin/sh")
    return Terminal([program], folder, rows, cols)


# ---- a regular Java program

def java_program(project, rel, out):
    """The command that compiles and runs a Java file. If it has no main, the only other file that has one is used. out: where the classes go."""
    java = testing.find_java()
    if not java:
        raise ProjectError("Running a program needs Java. Install a JDK (for example from adoptium.net), then try again.")
    texts = project.texts()
    name = testing.main_class(texts[rel]) if rel in texts else None
    if not name:
        others = {k: n for k, v in texts.items() if (n := testing.main_class(v))}
        if not others:
            raise ProjectError("No file of this project has “public static void main(String[] args)”, where a program starts. New… > Program makes one.")
        if len(others) > 1:
            raise ProjectError("The open file has no main method. Open the program you want to run: " + ", ".join(k.rsplit("/", 1)[-1] for k in others) + ".")
        rel, name = next(iter(others.items()))
    out = out / (hashlib.sha1(str(project.root).encode()).hexdigest()[:16])
    libraries = [p for p in (project.java_dir.parent / "resources", project.java_dir) if p.is_dir()]
    libraries += [p / "*" for p in (project.root / "lib", project.root / "libs") if p.is_dir()]
    return [PYTHON, str(Path(__file__).parent / "run_java.py"), str(java), str(project.java_dir), str(out), str(project.root / rel), name, *map(str, libraries)]


# ---- Gradle, which turns the project into the app on the robot

GRADLE = dict(build="assembleDebug", clean="clean")


def gradle_folder(root):
    """Where the project keeps its Gradle, or None."""
    return next((p for p in (root, root.parent) if (p / ("gradlew.bat" if os.name == "nt" else "gradlew")).is_file()), None)


def android_sdk(folder):
    """The Android SDK: as Android Studio noted it in the project, or in its usual place."""
    try:
        noted = re.search(r"^\s*sdk\.dir\s*=\s*(.+?)\s*$", (folder / "local.properties").read_text("utf-8", "replace"), re.M)
    except OSError:
        noted = None
    places = [re.sub(r"\\(.)", r"\1", noted[1])] if noted else []
    places += [os.environ[k] for k in ("ANDROID_HOME", "ANDROID_SDK_ROOT") if os.environ.get(k)]
    if os.environ.get("LOCALAPPDATA"):
        places.append(str(Path(os.environ["LOCALAPPDATA"]) / "Android/Sdk"))
    places += [str(Path.home() / x) for x in ("Library/Android/sdk", "Android/Sdk")]
    return next((Path(p) for p in places if Path(p).is_dir()), None)


def adb(folder):
    sdk = android_sdk(folder)
    own = sdk / "platform-tools" / ("adb.exe" if os.name == "nt" else "adb") if sdk else None
    return str(own) if own and own.is_file() else shutil.which("adb")


def gradle(project, task, rows, cols, sent=None):
    """task: build, robot (compile, install and start), clean, connect (to the robot, over Wi-Fi), or the words the user typed after gradlew.

    sent: where deploy.py notes the code that went to the robot.
    """
    folder = gradle_folder(project.root)
    if not folder:
        raise ProjectError("This project has no Gradle (gradlew). Open the whole FtcRobotController folder.")
    program = adb(folder)
    if task in ("connect", "robot"):
        if not program:
            raise ProjectError("adb, which talks to the robot, was not found. It comes with Android Studio (Settings > Android SDK > Platform-Tools).")
    if task == "connect":
        return Terminal([program, "connect", ROBOT], folder, rows, cols)
    inner = (project.module or project.root).relative_to(folder).parts
    if task == "robot":
        words = []
    elif task in GRADLE:
        words = [":" + ":".join((*inner, GRADLE[task])) if inner and task != "clean" else GRADLE[task]]
    else:
        words = task.split()
        if not words or not all(re.fullmatch(r"[\w:.,/=-]+", w) for w in words):
            raise ProjectError("Write the names of Gradle tasks, for example: tasks --all")
    more, java, sdk = dict(FTCBLOCKS_SENT=str(sent)) if sent else {}, testing.find_java(), android_sdk(folder)
    if java and not os.environ.get("JAVA_HOME"):
        more["JAVA_HOME"] = str(java.parent)
    if sdk and not os.environ.get("ANDROID_HOME"):
        more["ANDROID_HOME"] = str(sdk)
    # Through sh, because the file is often not marked as a program after it was copied or unzipped.
    command = [str(folder / "gradlew.bat")] if os.name == "nt" else ["/bin/sh", str(folder / "gradlew")]
    if task == "robot":
        command = [PYTHON, str(Path(__file__).parent / "deploy.py"), program, "".join(":" + x for x in inner), *command]
    return Terminal([*command, *words], folder, rows, cols, more=more)


def add_skill(which, root):
    """Puts the skill for making blocks where the program finds it. Returns its path if the file is new.

    The user's own version, without the line about FTC Blocks, is left alone.
    """
    p = root / PROGRAMS[which]["skills"] / "ftc-custom-blocks/SKILL.md"
    text = SKILL.read_bytes()
    try:
        old = p.read_bytes() if p.exists() else None
        if old is None or MARK in old and old.replace(b"\r\n", b"\n") != text.replace(b"\r\n", b"\n"):
            write_atomic(p, text)
        return p.relative_to(root).as_posix() if old is None else None
    except OSError:   # the program works without it
        return None


def install(which, rows, cols):
    text = installer(which)
    if not text:
        raise ProjectError("Install it from {site}.".format(**PROGRAMS[which]))
    if os.name == "nt":
        shell = shutil.which("powershell") or r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
        command = [shell, "-NoProfile", "-ExecutionPolicy", "ByPass", "-Command", text]
    else:
        command = ["/bin/sh", "-c", text]
    return Terminal(command, Path.home(), rows, cols, installing=True)
