"""Joining the shared project of somebody else with one's own FTC Blocks (experimental).

The app keeps a copy of the shared code in a folder on this computer and keeps both in step. So everything works as in an own
project, and an AI such as Claude Code runs here, with the login of the person at this computer. What the other computer sends is
only ever saved as Java, robot configurations, blocks and tests, below the folder of the copy.
"""

import hashlib
import http.client
import json
import re
import threading
import time
import urllib.error
import urllib.request

from . import asks, project, share
from .project import CUSTOM_FILE, TESTS_FILE, Project, ProjectError, write_atomic

EVERY = .6   # seconds
BASES = ("TeamCode/src/main/java", "src/main/java", "src")   # the last one is regular Java
JSON = (CUSTOM_FILE, TESTS_FILE)


class Lost(ProjectError):
    """The other computer does not answer. It may come back."""


class Ended(ProjectError):
    pass


def where(address):
    """What people type or paste -> http://192.168.1.5:8765"""
    m = re.fullmatch(r"(?:http://)?(\d+(?:\.\d+){3})(?::(\d{1,5}))?/?", str(address).strip())
    if not m or not share.private(m[1]):
        raise ProjectError("Type the address as it is on the other screen, for example 192.168.1.5:8765")
    return f"http://{m[1]}:{m[2] or share.PORT}"


class Line:
    """The connection to the other computer."""

    def __init__(self, url, token=""):
        self.url, self.token = url, token
        self.web = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # it is on this network

    def __call__(self, call, wait=15, **args):
        try:
            with self.web.open(urllib.request.Request(f"{self.url}/api/{call}", json.dumps(args).encode(), {"X-Token": self.token}), timeout=wait) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 403:
                raise Ended("Sharing was turned off on the other computer.") from None
            try:
                text = json.load(e)["error"]
            except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
                text = "The other computer gave no useful answer."
            raise ProjectError(text) from None
        except (OSError, ValueError, http.client.HTTPException):
            raise Lost("The other computer does not answer. Check the address, and that both computers are on the same Wi-Fi.") from None


def connect(app, address, code, name):
    """Joins and fetches everything. Returns a Joined that has to be started."""
    line = Line(where(address))
    try:
        line.token = line("join", name=name, code=code)["token"]
        got, people = line("sync"), line("people")
    except KeyError:
        raise ProjectError("That is not a shared project of FTC Blocks.") from None
    if got["base"] not in BASES:
        raise ProjectError("That project cannot be joined.")
    host = people["people"][0]["name"]
    folder = project.HOME / "joined" / "-".join(re.sub(r"[^\w]+", "_", str(x)).strip("_") or "project" for x in (host, got["name"], *([] if got["base"] == BASES[0] else [got["base"]])))
    (folder / got["base"]).mkdir(parents=True, exist_ok=True)
    joined = Joined(app, line, Project(folder, got["base"]), host, people["version"])
    joined.first(got)
    joined.project.set_regular(bool(got["regular"]))
    return joined


def same_project(version):
    return str(version).rsplit("|", 2)[0]   # without the settings


def mark(text):
    return hashlib.sha1(text.encode()).hexdigest()


class Joined:
    def __init__(self, app, line, copy, host, version):
        self.app, self.line, self.project, self.host = app, line, copy, host
        self.version = same_project(version)
        self.base = {}      # file -> (text, stamp on the other computer) when both were last the same
        self.last = {}      # file -> the text at the last look: a file that is being written is left alone until it stays the same
        self.stuck = {}     # file -> the text that the other computer did not accept
        self.by_ai = set()  # files that a program changed, not this app
        self.approved = set()   # (file, mark of the text) that an AI may write, because everybody was asked
        self.asking = {}    # file -> dict(text, by): the others are being asked. by: None until there is an answer, "" for yes
        self.asks, self.people = [], []   # of the other computer
        self.lost, self.ended, self.notes = False, None, []
        self.over = threading.Event()

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self, why="The shared project was closed."):
        self.ended = self.ended or why
        self.asks, self.people = [], []
        self.over.set()

    def state(self):
        """For the window."""
        return dict(people=self.people, joined=dict(host=self.host, lost=self.lost, ended=self.ended, notes=self.notes[-20:], count=len(self.notes)))

    def note(self, text):
        self.notes.append(text)

    # ---- questions about changes by an AI

    def ask(self, who, path, before, after):
        """Asks the others who have the file open. Returns who refused, or None. If the other computer does not answer, they are asked when the change is sent."""
        if self.ended:
            return None
        try:
            by = self.line("ask_ai", wait=asks.LIMIT + 30, who=who, path=path, before=before, after=after)["by"]
        except ProjectError:
            return None
        if not by:
            self.approved.add((path, mark(after)))
        return by

    def reply(self, id_, accept, always):
        self.line("answer_ask", id=id_, accept=accept, always=always)
        self.asks = [q for q in self.asks if q["id"] != id_]

    # ---- in step

    def first(self, got):
        """The shared version is the right one; what was left here from an earlier time and differs goes to the backups."""
        here = self.project.shared_files()[0]
        for path in got["files"]:
            self.project.for_sync(path)   # nothing outside the folder
            text, st = self.line("sync_read", path=path)["text"], got["files"][path]
            if text is None:
                continue
            old = self._read(path) if path in here else None
            if old != text and not self._put(path, old, text, backup=True):
                raise ProjectError(f"{path} is being changed by another program. Try again.")
            self.base[path] = (text, st)
        for path in set(here) - set(got["files"]):
            self._put(path, self._read(path), None, backup=True)

    def _run(self):
        while not self.over.is_set():
            try:
                self.step()
                self.lost = False
            except Lost:
                self.lost = True
            except Ended as e:
                self.stop(str(e))
            except (ProjectError, OSError) as e:
                if str(e) not in self.notes[-1:]:
                    self.note(str(e))
            except Exception as e:   # a bug, or an answer that makes no sense: do not go on changing files
                self.stop(f"Working together stopped because of an error ({type(e).__name__}: {e}).")
            self.over.wait(2 if self.lost else EVERY)

    def step(self):
        me = self.app.host
        got = self.line("people", path=me["path"] if time.monotonic() - me["seen"] < asks.AWAY else None)
        if same_project(got["version"]) != self.version:
            raise Ended(f"{self.host} opened another project.")
        if self.ended:
            return
        self.people, self.asks = got["people"], got["asks"]
        there = self.line("sync")
        for path in set(me["working"]) ^ set(got["working"]):
            if path in there["files"] or path in got["working"]:
                self.line("working", path=path, on=path in me["working"])
        if not self.project.java_dir.is_dir():
            raise Ended("The folder of the copy on this computer is gone.")   # not: everything was deleted
        with self.app.lock:
            stamps, broken = self.project.shared_files()
        skip, here = {*there["held"], *broken}, {}
        for path in stamps:
            try:
                here[path] = self._read(path)
            except (ProjectError, OSError):
                skip.add(path)
        every = {*here, *self.base, *there["files"]} - skip
        for path in sorted(every, key=lambda x: (x not in here, x)):   # deleted files last, so that a rename is never a loss
            if self.over.is_set():
                return
            try:
                self._one(path, here.get(path), stamps.get(path), there["files"].get(path))
            except (Lost, Ended):
                raise
            except (ProjectError, OSError) as e:
                if self.stuck.get(path) != (here.get(path), there["files"].get(path)):
                    self.stuck[path] = here.get(path), there["files"].get(path)
                    self.note(f"{path.split('/')[-1]} could not be shared: {e}")

    def _one(self, path, mine, my_stamp, stamp):
        """mine: the text here; stamp: of the version on the other computer. None if the file is not there."""
        text, old = self.base.get(path, (None, None))
        changed = mine != text
        if changed and mine is not None and self.project.wrote.get(path) != my_stamp:
            self.by_ai.add(path)
        if not changed and stamp == old or self.stuck.get(path) == (mine, stamp):
            return
        if stamp != old:
            got = self.line("sync_read", path=path)
            self._pull(path, mine, text, got["text"], got["stamp"])
        elif self.last.get(path, ...) != mine:
            self.last[path] = mine   # wait until it stays the same
        else:
            self._push(path, mine, text, old)

    def _pull(self, path, mine, text, theirs, stamp):
        self.project.for_sync(path)
        new = theirs
        if mine != text and mine != theirs and mine is not None:
            if theirs is None:   # deleted there, but changed here: the change is worth more
                self.base.pop(path, None)
                return
            new = share.merge(text, mine, theirs) if text is not None else None
            if new is not None and path in JSON:
                try:
                    json.loads(new)
                except ValueError:
                    new = None
            if new is None:
                if not self._put(path, mine, theirs, backup=True):
                    return
                self.note(f"{path.split('/')[-1]} was changed in the same place by you and by somebody else. The shared version is used now; yours is in the .ftcblocks/backups folder in your home folder.")
                self._same(path, theirs, stamp)
                return
        if new != mine and not self._put(path, mine, new):
            return   # it was changed at this very moment; next time
        if new == theirs:
            self._same(path, theirs, stamp)
        else:
            self.base[path] = (theirs, stamp)   # what is different here is sent next

    def _same(self, path, text, stamp):
        """Both are the same now."""
        self.by_ai.discard(path)
        self.last.pop(path, None)
        if text is None:
            self.base.pop(path, None)
        else:
            self.base[path] = (text, stamp)

    def _push(self, path, mine, text, old):
        if path in JSON and mine is None:   # deleting all blocks or tests by removing the file is for the host
            self.base.pop(path, None)
            return
        if path in self.project.known:
            with self.app.lock:
                self.app._notice(path)   # the person here is asked first
        if self.app.asks.held(path):
            return
        who = self.app.running_ai()
        if path.endswith(".java") and path in self.by_ai and who and text is not None and mine is not None and (path, mark(mine)) not in self.approved:
            if not self._may(path, who, text, mine):
                return
        got = self.line("sync_write", path=path, text=mine, stamp=old)
        if not got["conflict"]:
            self._same(path, mine, got["stamp"])

    def _may(self, path, who, before, after):
        """Whether the others allow a change that an AI made in the copy. They are asked in the background."""
        q = self.asking.get(path)
        if q and q["by"] is None:
            return False
        if not q or q["text"] != after:
            q = self.asking[path] = dict(text=after, by=None)

            def ask():
                try:
                    q["by"] = self.line("ask_ai", wait=asks.LIMIT + 30, who=who, path=path, before=before, after=after)["by"] or ""
                except ProjectError:
                    self.asking.pop(path, None)   # again when the connection is back
            threading.Thread(target=ask, daemon=True).start()
            return False
        del self.asking[path]
        if not q["by"]:
            return True
        if self._put(path, after, before, backup=True):
            self._same(path, before, self.base[path][1])
            self.note(f"{q['by']} did not allow the change by {who} in {path.split('/')[-1]}, so it was taken back. A copy of it is in the .ftcblocks/backups folder in your home folder.")
        return False

    # ---- files here

    def _read(self, path):
        return self.project.sync_read(path)[0]

    def _put(self, path, expected, text, backup=False):
        """Writes (None: deletes) a file, unless it is no longer what was expected."""
        p = self.project
        with self.app.lock:
            file = p.for_sync(path)
            now, st = p.sync_read(path)
            if now != expected:
                return False
            if backup and now is not None:
                p._backup(file, file.read_bytes())
            if text is None:
                if now is not None:
                    p._backup(file, file.read_bytes())
                    file.unlink()
                    p.tidy(file)
                    if self.app.project is p:
                        self.app._move_marks({path: None})
            elif path in JSON:
                write_atomic(file, text.encode())
            else:
                p.write(path, text, st)
            return True
