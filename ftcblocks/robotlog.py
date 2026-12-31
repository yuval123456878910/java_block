"""Reads the log of the robot (adb logcat) and picks out what concerns the user's code: errors with their place, OpModes that start and stop, and
what the code prints. How the FTC SDK writes these: OpModeManagerImpl.handleUserCodeException, RobotLog.logStackTrace (checked with SDK 12.0)."""

import atexit
import difflib
import queue
import re
import subprocess
import threading
import time
from collections import deque

from .deploy import APP, ROBOT, devices, has_app, installed, run

LINE = re.compile(r"^(\d\d-\d\d \d\d:\d\d:\d\d\.\d+)\s+(\d+)\s+(\d+) ([VDIWEFAS]) (.*?)\s*: ?(.*)$")   # logcat -v threadtime
OFFSET = re.compile(r"^\{[ \d.-]+\} ")   # the SDK puts this before its messages if two clocks differ
THROWN = re.compile(r"^(?:(Caused by|Suppressed): )?((?:[a-z_]\w*\.)+[A-Z][\w$]*)(?:: (.*))?$")
FRAME = re.compile(r"^\s*at (\S+)\.([^.\s(]+)\(([^():]*)(?::(\d+))?\)")
STUCK = re.compile(r"OpMode '(.+)' stuck in (.+?)\. Restarting")
SWITCH = re.compile(r"^Attempting to switch to OpMode (.+)$")
KEEP = 600      # events
HISTORY = 3000  # lines that are read again from before the connection


class Parser:
    """Lines in, events out. where(class, file, line) -> path of the file in the project, or None."""

    def __init__(self, emit, where, explain):
        self.emit, self.where, self.explain = emit, where, explain
        self.traces, self.heads = {}, {}   # (process, thread, tag) -> the error that is being read; what was said before it
        self.stuck, self.pids, self.running, self.last = None, set(), False, None   # stuck: (process, event, since)

    def feed(self, line, old=False):
        m = LINE.match(line.rstrip("\r\n"))
        if not m:
            return
        at, pid, tid, level, tag, text = m.groups()
        text, key = OFFSET.sub("", text), (pid, tid, tag)
        if tag in ("RobotCore", "OpModeManager"):
            self.pids.add(pid)
        if self.stuck and pid == self.stuck[0] and (f := FRAME.match(text)):   # the SDK lists what every thread was doing
            path = self.where(f[1], f[3], f[4])
            if path:
                self._stuck(path, int(f[4]))
            return
        if self._trace(key, text, at, old):
            return
        if text == "User code threw an uncaught exception":
            self.heads[key] = "user"
        elif tag == "AndroidRuntime" and text.startswith("FATAL EXCEPTION"):
            self.heads[key] = "crash"
        elif tag == "AndroidRuntime" and text.startswith("Process: "):
            if not text.startswith(f"Process: {APP},"):
                self.heads[key] = "other"
        elif s := STUCK.search(text):
            if not self.stuck:
                self.stuck = pid, dict(kind="error", at=at, old=old, fatal=True, type="Stuck", frames=[],
                                       text=f"“{s[1]}” did not stop: it hung in {s[2]}, and the robot app started again. A loop of a linear OpMode has to end when the OpMode does: "
                                            "use “while OpMode is active”. In init, start, loop and stop, do not wait or repeat for long.", raw=text, path=None, line=None), time.monotonic()
        elif s := SWITCH.match(text):
            stop = s[1].strip().startswith("$Stop")
            if not stop or self.running:
                self.emit(dict(kind="stop" if stop else "run", at=at, old=old, text=s[1].strip()))
            self.running = not stop
        elif tag in ("System.out", "System.err") and pid in self.pids and text.strip():
            self.emit(dict(kind="print", at=at, old=old, text=text[:2000], bad=tag == "System.err"))

    def _trace(self, key, text, at, old):
        t, thrown, frame = self.traces.get(key), THROWN.match(text), FRAME.match(text)
        if t:
            part, t["since"] = t["parts"][-1], time.monotonic()
            if frame:
                part["frames"].append(frame.groups())
                return True
            if thrown and thrown[1]:
                t["parts"].append(dict(type=thrown[2], text=thrown[3] or "", frames=[], side=thrown[1] == "Suppressed"))
                return True
            if re.match(r"^\s*\.\.\. \d+ more", text):
                return True
            if not part["frames"] and not thrown and part["text"].count("\n") < 6 and text != "User code threw an uncaught exception":   # a message of several lines
                part["text"] += "\n" + text
                return True
            self._end(key)
        if thrown and not thrown[1]:
            self.traces[key] = dict(at=at, old=old, since=time.monotonic(), head=self.heads.pop(key, None), parts=[dict(type=thrown[2], text=thrown[3] or "", frames=[], side=False)])
            return True
        return False

    def _end(self, key):
        t = self.traces.pop(key)
        parts = [p for p in t["parts"] if not p["side"]]
        cause, place = parts[-1], None
        for p in reversed(parts):   # the innermost cause that goes through the user's code
            place = next(((path, int(f[3])) for f in p["frames"] if f[3] and (path := self.where(f[0], f[2], f[3]))), None)
            if place:
                break
        if t["head"] == "other" or not any(p["frames"] for p in parts) and not t["head"] or not place and not t["head"]:
            return   # another program, no error at all, or something inside the SDK that it copes with
        kind = cause["type"].rsplit(".", 1)[-1]
        raw = "\n".join(("Caused by: " if n else "") + p["type"] + (": " + p["text"] if p["text"] else "") + "".join(
            f"\n    at {c}.{m}({f}{':' + n if n else ''})" for c, m, f, n in p["frames"][:40]) for n, p in enumerate(parts))
        mark = (t["at"][:-4], raw)
        if mark == self.last:   # some errors are written twice
            return
        self.last = mark
        self.emit(dict(kind="error", at=t["at"], old=t["old"], fatal=t["head"] in ("user", "crash"), type=kind, text=self.explain(kind, cause["text"], t["head"] == "crash"),
                       raw=raw, path=place and place[0], line=place and place[1]))

    def _stuck(self, path=None, line=None):
        event, self.stuck = self.stuck[1], None
        self.emit(dict(event, path=path, line=line))

    def flush(self, age=0.0):
        """What got no new line for this many seconds is complete."""
        now = time.monotonic()
        for key in [k for k, t in self.traces.items() if now - t["since"] >= age]:
            self._end(key)
        if self.stuck and now - self.stuck[2] >= 3 * age:   # listing all threads takes a while
            self._stuck()


def explain(kind, text, configs, crash=False):
    """What an error means, in simple words. configs: {device name: [configurations that have it]}"""
    first = text.split("\n")[0]
    if m := re.search(r'Unable to find a hardware device with (?:the )?name "([^"]*)"', text):
        has = configs.get(m[1])
        if has:
            return f"“{m[1]}” is not in the configuration that is active on the robot, or it is another kind of device there. This project has it in {', '.join(has)}: choose that configuration on the Driver Station."
        return f"“{m[1]}” is not in the configuration of the robot. Check the name, also capital letters, in the Robot Configuration tab and on the Driver Station."
    if kind == "NullPointerException":
        m = re.search(r"'[^']*?([A-Z]\w*)\.\w+(?:\([^']*\))?' on a null object", text)
        what = f"a {m[1]}" if m else "something"
        return f"The code uses {what} that is still empty (null). Give it a value first: a motor, servo or sensor needs its “set … to hardware” block before it is used, and after “public void runOpMode”."
    if kind == "TargetPositionNotSetException":
        return "Set the target position of the motor before you switch it to “run to position”."
    if kind == "ArithmeticException" and "zero" in text:
        return "A whole number is divided by 0."
    if m := re.search(r"(?:length=(\d+); index=(-?\d+)|Index:? (-?\d+)(?: out of bounds for length |, Size: )(\d+))", text):
        size, index = m[1] or m[4], m[2] or m[3]
        return f"Item number {index} of a list does not exist. It has {size} item{'' if size == '1' else 's'}, and counting starts at 0."
    known = {
        "StackOverflowError": "A function calls itself again and again without an end.",
        "OutOfMemoryError": "The memory of the robot is full. A list may be growing without an end.",
        "ConcurrentModificationException": "A list is changed while a loop goes through it.",
        "ClassCastException": "A value is used as another kind of thing than it is.",
        "NumberFormatException": "A text that is not a number is turned into a number.",
        "NoClassDefFoundError": "A part of the code is missing on the robot. Compile to the robot again.",
    }
    if kind in known:
        return known[kind] + (f" ({first})" if first else "")
    return first or ("The robot app crashed." if crash else f"The code stopped with {kind}.")


def moved(sent, now, line):
    """Where a line of the version on the robot is now. -> (line, same): same is False if that line was changed since."""
    if sent == now:
        return line, True
    a, b, i = sent.split("\n"), now.split("\n"), line - 1
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if i1 <= i < i2:
            return (j1 + i - i1 + 1, True) if op == "equal" else (max(1, min(j1 + i - i1, j2 - 1, len(b) - 1) + 1), False)
    return max(1, min(line, len(b))), False


class RobotLog:
    def __init__(self, adb, where, explain):
        self.adb, self.where, self.explain = adb, where, explain
        self.news = threading.Condition()
        self.events, self.count = deque(maxlen=KEEP), 0
        self.state, self.robot, self.robots, self.want = "looking", "", [], None
        self.running, self.process, self.installed = True, None, ""
        self.seen, self.first, self.tried = deque(maxlen=2 * HISTORY), True, 0
        threading.Thread(target=self._loop, daemon=True).start()
        atexit.register(self.stop)

    # ---- for the window

    def poll(self, after, known="", wait=20):
        """Events after number `after`. known: the state that the window shows."""
        now = lambda: f"{self.state}|{self.robot}|{len(self.robots)}"
        with self.news:
            if self.running and self.count <= after and now() == known:
                self.news.wait(wait)
        time.sleep(.08)   # a whole bunch at once
        with self.news:
            return dict(events=[e for e in self.events if e["id"] > after], next=self.count, state=self.state, robot=self.robot, robots=self.robots, known=now(), running=self.running)

    def choose(self, serial):
        self.want = serial
        self._kill()

    def stop(self):
        atexit.unregister(self.stop)
        self.running = False
        self._kill()
        self._say("stopped", "")

    def _kill(self):
        if self.process:
            try:
                self.process.kill()
            except OSError:
                pass

    def _say(self, state, robot=""):
        with self.news:
            if (state, robot) != (self.state, self.robot) and (self.running or state == "stopped"):
                self.state, self.robot = state, robot
                self.news.notify_all()

    def _emit(self, event):
        with self.news:
            last = self.events[-1] if self.events else None
            event.update(n=1, before=event["at"][:14] < self.installed[5:])   # from code that is not on the robot any more
            if last and event["kind"] == "print" == last["kind"] and event["text"] == last["text"]:   # the same again
                event.update(n=last["n"] + 1, instead=last["id"])
                self.events.pop()
            self.count += 1
            event["id"] = self.count
            self.events.append(event)
            self.news.notify_all()

    # ---- in its own thread

    def _loop(self):
        try:   # by itself first: the server of adb goes on, and must not keep the output of a command open
            subprocess.run([self.adb, "start-server"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            pass
        while self.running:
            try:
                got = self._find()
                if got:
                    self._watch(*got)
            except OSError:   # adb itself does not start
                self._say("noadb")
            for _ in range(20 if self.running else 0):
                if self.running:
                    time.sleep(.1)

    def _find(self):
        found = devices(self.adb)
        robots = [(serial, model) for serial, state, model in found if state == "device" and has_app(self.adb, serial)]
        self.robots = [dict(serial=s, model=m) for s, m in robots]
        if not robots:
            self._say("unauthorized" if any(state == "unauthorized" for _, state, _ in found) else "looking")
            if self.running and time.monotonic() - self.tried > 6:
                if any(serial == ROBOT for serial, _, _ in found):   # a connection that broke
                    run(self.adb, "disconnect", ROBOT, timeout=5)
                run(self.adb, "connect", ROBOT, timeout=6)
                self.tried = time.monotonic()
            return None
        return next((r for r in robots if r[0] == self.want), robots[0])

    def _watch(self, serial, model):
        clock = run(self.adb, "-s", serial, "shell", "date '+%m-%d %H:%M:%S'", timeout=8) if self.first else ""
        self.installed = installed(self.adb, serial)
        parser = Parser(self._emit, self.where, self.explain)
        parser.pids.update(run(self.adb, "-s", serial, "shell", "pidof " + APP, timeout=8).split())
        self.process = p = subprocess.Popen([self.adb, "-s", serial, "logcat", "-v", "threadtime", "-T", str(HISTORY)], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                            stderr=subprocess.DEVNULL)
        lines, seen = queue.Queue(), set(self.seen)

        def read():
            for raw in p.stdout:
                lines.put(raw.decode("utf-8", "replace"))
            lines.put(None)

        threading.Thread(target=read, daemon=True).start()
        self._say("connected", model)
        quiet = looked = time.monotonic()
        while self.running:
            if time.monotonic() - looked > .4:   # there may be no pause at all
                looked = time.monotonic()
                parser.flush(.4)
            try:
                line = lines.get(timeout=.4)
            except queue.Empty:
                if time.monotonic() - quiet > 8:   # when the Wi-Fi is gone, adb does not notice
                    if "ok" not in run(self.adb, "-s", serial, "shell", "echo ok", timeout=5):
                        break
                    quiet = time.monotonic()
                continue
            if line is None:
                break
            quiet = time.monotonic()
            if line in seen:   # read again after the connection was lost
                continue
            self.seen.append(line)
            old = bool(clock) and line[:14] <= clock
            if not old and "Start proc" in line and APP in line:   # perhaps with new code
                self.installed = installed(self.adb, serial)
            parser.feed(line, old)
        parser.flush()
        self.first = False
        self._kill()
        p.wait()
        self._say("looking")
