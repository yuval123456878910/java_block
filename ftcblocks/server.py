"""Local web server behind the window.  Listens on this computer only, unless the user shares the project (share.py)."""

import functools
import hashlib
import json
import mimetypes
import os
import re
import secrets
import sys
import threading
import time
import traceback
import webbrowser
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import ai, asks, combine, complete, config, convert, explain, gemini, git, join, refactor, robotlog, share, specs, terminal, testing, update
from .project import CUSTOM_FILE, HOME, TESTS_FILE, Project, ProjectError, custom_spec, scan_configs, stamp, write_atomic

WEB = Path(__file__).parent / "web"
MAX_BODY = 32 * 1024 * 1024
UNLOCKED = {"pick", "on_top", "scan_configs", "ai_poll", "ai_connect", "term_poll", "term_write", "run_tests", "share", "hook", "log_poll", "join_project", "leave", "ask_ai", "answer_ask", "git", "git_do", "update"}   # these wait for something, so must not hold the lock

PALETTES = ("tokyo", "catppuccin", "dracula", "monokai", "synthwave")   # themes whose colours can also be used for only the code or the block menu; see web/palettes.css
DARK_THEMES = ("ps1", *PALETTES)   # always dark
THEMES = ("seven", "xp", "w98", "nes", "modern", *DARK_THEMES)   # the first is the normal one; see web/settings.js
SIZES = {"blocks", "menu", "letters", "side", "java", "text", "config", "ai", "tools"}


CALLER = threading.local()   # .person: who sent the request that this thread works on, if it is a guest


class App:
    """State of the running program; one method per API call (``api_*``)."""

    def __init__(self):
        self.project = None
        self.registry = convert.Registry()
        self.log = None   # of the robot
        self.chats, self.terms = {}, {}   # by the name of the assistant: claude or gemini; claude, codex or agy
        self.pick_folder = None   # set by the native window
        self.lock = threading.RLock()
        self.shared = None   # a share.Share while other people can join
        self.files = complete.Files()
        self.close = None    # set by __main__: ends the app
        self.windows = "yes"   # whether the page can open windows: "" no, "top" also one that stays in front (see window.py)
        self.on_top = None   # set by the native window: puts the lesson in front
        self.again = None    # the project to start again with
        self.git_lock = threading.Lock()
        self.joined = None   # a join.Joined while this is the copy of somebody else's project
        self.host = share.person("Host")
        self.saved_marks = 0
        self.asks = asks.Asks(lambda: [self.host, *(list(self.shared.guests.values()) if self.shared else [])])
        self.allowed = {}   # file -> until when a change by Claude Code is expected, because it was allowed
        self.address, self.hook = None, secrets.token_urlsafe(24)   # for ask_edit.py; this key opens nothing else
        self.moved = {}     # old path -> new path, so that others who have the file open can follow it
        self.texts = OrderedDict()   # (file, stamp) -> text: the versions that people's changes started from

    # ---- looks

    @property
    def settings(self):
        """What the user chose: dark, stay (the block menu stays open), rules (experimental: the rules of own blocks are enforced), guest_ai (guests may use the AI chats, with the accounts of this computer), common (the Common tab), theme, code and menu (other colours for the Java and for the block menu), sizes. Anything unknown in the file is left out."""
        try:
            got = json.loads((HOME / "settings.json").read_text("utf-8"))
        except (OSError, ValueError):
            got = {}
        return self._clean(got if isinstance(got, dict) else {})

    @staticmethod
    def _clean(got):
        sizes = got.get("sizes") if isinstance(got.get("sizes"), dict) else {}
        return dict(dark=got.get("dark") is True, stay=got.get("stay") is True, rules=got.get("rules") is True, common=got.get("common") is True, guest_ai=got.get("guest_ai") is not False, theme=got["theme"] if got.get("theme") in THEMES else THEMES[0],
                    **{k: got[k] if got.get(k) in PALETTES else "" for k in ("code", "menu")},
                    sizes={k: v for k, v in sizes.items() if k in SIZES and type(v) in (int, float) and 0 < v < 5000})

    @property
    def dark(self):
        return self.settings["dark"] or self.settings["theme"] in DARK_THEMES

    @property
    def regular(self):
        """Whether the project is regular Java, without a robot."""
        return bool(self.project and self.project.regular)

    @property
    def common(self):
        """Regular Java always has the Common tab: printing is in it."""
        return self.settings["common"] or self.regular

    def api_settings(self, **changes):
        write_atomic(HOME / "settings.json", json.dumps(self._clean({**self.settings, **changes})).encode())
        if not {"rules", "common"} & set(changes):
            return {}
        self._reload_blocks()   # the Rules or Common blocks come or go
        return self.api_blocks()

    # ---- project

    def _need(self):
        if not self.project:
            raise ProjectError("Open a project first.")
        return self.project

    def _recent(self, add=None):
        f = HOME / "recent.json"
        try:
            items = [x for x in json.loads(f.read_text("utf-8")) if isinstance(x, str)]
        except (OSError, ValueError):
            items = []
        if add:
            items = [add] + [x for x in items if x != add][:7]
            try:
                write_atomic(f, json.dumps(items).encode())
            except OSError:
                pass
        return [x for x in items if os.path.isdir(x)]

    def _reload_blocks(self):
        custom, errors = [], []
        self.custom_stamp = self.project.custom_stamp() if self.project else None
        try:
            for b in self.project.custom_blocks() if self.project else ():
                try:
                    custom.append(custom_spec(b))
                except (ProjectError, KeyError, TypeError, AttributeError) as e:
                    errors.append(f"One of your blocks could not be loaded: {e}")
        except ProjectError as e:
            errors.append(str(e))
        self.registry = convert.Registry(custom, self.settings["rules"], self.common, not self.regular)
        self.block_errors = errors + self.registry.errors

    def api_start(self):
        self._reload_blocks()
        guest = getattr(CALLER, "person", None)
        return dict(project=self.project.info() if self.project else None, recent=[] if guest else self._recent(), home="" if guest else str(Path.home()),
                    guest=guest and guest["name"], sharing=self._sharing(),
                    native=bool(self.pick_folder), windows="" if guest else self.windows,
                    sizes=self.settings["sizes"], stay=self.settings["stay"], rules=self.settings["rules"], **self.api_blocks())

    def api_on_top(self):
        return dict(done=bool(self.on_top and self.on_top()))

    def api_new_java(self, folder, name):
        return self.api_open(Project.new_java(folder, name).root)

    def api_open(self, path):
        project = Project(path)
        self._recent(str(project.root))
        return self._use(project)

    def _use(self, project):
        if self.joined:
            self.joined.stop()
            self.joined = None
        self.project = project
        for chat in self.chats.values():
            chat.stop()
        self.chats.clear()
        self.api_term_close()
        self.texts.clear()
        self.moved.clear()
        for x in self.asks.everybody():
            x["working"].clear()
            share.stop_chats(x)
        old = self._marks().get(str(self.project.root))
        if old and time.time() - old["seen"] < asks.GONE:
            self.host["working"].update(old["files"])
            self.host["seen"] = time.monotonic()
        if self.shared and not self._can_share():
            self._stop_sharing()
        self._reload_blocks()
        return dict(project=self.project.info(), **self.api_blocks())

    # ---- other people on the same Wi-Fi

    def _sharing(self):
        s = self.shared
        if not s or getattr(CALLER, "person", None):
            return None
        return dict(code=s.code, name=s.host["name"], ai=self.settings["guest_ai"], urls=[f"http://{a}:{s.server.server_port}" for a in share.addresses()])

    def _can_share(self):
        """Not a loose folder with some Java in it: guests can add files, and that might be anywhere."""
        return bool(self.project.module or self.project.java_dir != self.project.root)

    def _stop_sharing(self):
        old, self.shared = self.shared, None
        if old:
            threading.Thread(target=old.stop, daemon=True).start()

    def api_share(self, on, name=""):
        with self.lock:
            if not on:
                self._stop_sharing()
            elif self.joined and not self.joined.ended:
                raise ProjectError("This is the project of somebody else. Others can join it with the same address and code that you used.")
            elif not self.shared:
                self._need()
                if not self._can_share():
                    raise ProjectError("Only a project with a TeamCode or src folder can be shared.")
                self.host["name"] = share.clean_name(name) or "Host"
                new = share.Share(self.host)
                for port in (share.PORT, 0):   # the usual one, so that the address stays the same
                    try:
                        new.server = listen(self, "0.0.0.0", port, new)
                        break
                    except OSError:
                        if not port:
                            raise
                self.shared = new
            return dict(sharing=self._sharing())

    def api_people(self, path=None):
        """Who is here and which file they have open. version: another one means that the page has to be loaded again."""
        s, me = self.shared, self._me()
        self.asks.sweep()   # first: who comes back after a long time has lost the marks
        me.update(path=path, seen=time.monotonic())
        if not self.project:
            return dict(people=[], version=None, asks=[], working=[])
        for p in list(self.project.known):
            if not self.asks.on(p) and not self.asks.held(p):
                del self.project.known[p]
        if me is self.host and me["working"] and time.monotonic() - self.saved_marks > 60:
            self._save_marks()   # notes that this person is still here
        self._watch_marks()
        if path and path.endswith(".java"):
            self._notice(path)
        self.asks.settle(True)
        working = sorted(me["working"])
        if self.joined:
            return dict(version=None, asks=self.asks.for_person(me) + self.joined.asks, working=working, **self.joined.state())
        if not s:
            return dict(people=[], version=None, asks=self.asks.for_person(me), working=working)
        now = self.settings
        return dict(people=s.people(me), working=working, asks=self.asks.for_person(me), version=f"{self.project.root.name}|{hash(str(self.project.root))}|{now['rules']}|{now['common']}")

    # ---- this app has joined the project of somebody else: join.py keeps a copy of it here

    def api_join_project(self, address, code, name=""):
        joined = join.connect(self, address, code, share.clean_name(name) or "Guest")   # without the lock: it waits for the other computer
        with self.lock:
            if self.shared:
                self._stop_sharing()
            got = self._use(joined.project)
            self.joined = joined
            joined.start()
            return got

    def api_leave(self):
        """Stops keeping it in step; the copy stays open."""
        if self.joined:
            self.joined.stop("You left the shared project.")
        return {}

    # The next four are what join.py asks for on the computer of the host.

    def api_sync(self):
        p = self._need()
        files, broken = p.shared_files()
        for path in files:
            if path in p.known:
                self._notice(path)
        return dict(name=p.root.name, base=p.rel(p.java_dir), regular=p.regular, files=files, held=broken + [f for f in files if self.asks.held(f)])

    def api_sync_read(self, path):
        text, st = self._need().sync_read(path)
        return dict(text=text, stamp=st)

    def api_sync_write(self, path, text, stamp):
        """Saves (text None: deletes) a file, but only if it is still the version with this stamp; otherwise join.py puts the changes together first."""
        p = self._need()
        p.for_sync(path)
        if path in p.known:
            self._notice(path)
        if self.asks.held(path) or p.sync_read(path)[1] != stamp:
            return dict(conflict=True)
        if path in (CUSTOM_FILE, TESTS_FILE):
            try:
                got = json.loads(text)
                if path == TESTS_FILE:
                    p.save_tests(got["tests"])
                else:
                    self.api_save_custom(got["blocks"])
            except (ValueError, KeyError, TypeError, AttributeError):
                raise ProjectError(f"{path} is damaged.") from None
            return dict(conflict=False, stamp=None)   # written in the standard layout, so it has to be read again
        if text is None:
            if stamp:
                p.delete(path)
                p.tidy(p.root / path)
                self._move_marks({path: None})
            return dict(conflict=False, stamp=None)
        if path.endswith(".xml"):
            config.loads(text)
        return dict(conflict=False, stamp=p.write(path, text, stamp))

    def api_ask_ai(self, who, path, before, after):
        """An AI on the computer of somebody who joined wants to change a file: asks everybody else who has it open."""
        me = self._me()
        with self.lock:
            self._need().for_sync(path)
            q = self.asks.ask(f"{share.clean_name(who)} of {me['name']}", path, str(before), str(after), skip=[me])
        return dict(by=None if not q or self.asks.wait(q) else q["by"] or "nobody")

    # ---- files marked as "I'm working on this file"

    def api_working(self, path, on):
        """Marks a file, so that an AI has to ask before it changes it, also while another file is open."""
        me = self._me()
        if on:
            path = self._need().for_guest(path)   # the way it is written in the list
            if not path.endswith(".java"):
                raise ProjectError("Only Java files can be marked.")
            me["working"].add(path)
        else:
            me["working"].discard(path)
        me.update(seen=time.monotonic())
        self._save_marks()
        self._watch_marks()
        self.asks.settle(True)
        return dict(working=sorted(me["working"]))

    def _marks(self):
        """{project folder: dict(files, seen)} of the person at this computer, for when the app is started again within the hour."""
        try:
            got = json.loads((HOME / "working.json").read_text("utf-8"))
            return {k: dict(files=[str(x) for x in v["files"]], seen=float(v["seen"])) for k, v in got.items()}
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            return {}

    def _save_marks(self):
        now, root = time.time(), str(self.project.root)
        every = {k: v for k, v in self._marks().items() if k != root and now - v["seen"] < asks.GONE}
        if self.host["working"]:
            every[root] = dict(files=sorted(self.host["working"]), seen=now)
        self.saved_marks = time.monotonic()
        try:
            HOME.mkdir(parents=True, exist_ok=True)
            write_atomic(HOME / "working.json", json.dumps(every).encode())
        except OSError:
            pass   # the marks still hold until the app is closed

    def _move_marks(self, moved):
        """moved: {old path: new path, or None when the file was deleted}"""
        for old, new in moved.items():
            if new and new != old:
                self.moved[old] = new
                for (path, st), text in list(self.texts.items()):
                    if path == old:
                        self._remember(new, st, text)
        for x in self.asks.everybody():
            for old, new in moved.items():
                if old in x["working"]:
                    x["working"].discard(old)
                    x["working"].update([new] if new else [])
        self._save_marks()

        def follow(mine):
            had = {old: mine.pop(old) for old in moved if old in mine}
            mine.update({moved[old]: places for old, places in had.items() if moved[old]})
        self._save_apart(follow)

    # ---- functions that were moved out of their class: where they lie. Only for the person at this computer, so not in the project

    def _apart(self):
        try:
            got = json.loads((HOME / "apart.json").read_text("utf-8"))
            return {k: v for k, v in got.items() if isinstance(v, dict)}
        except (OSError, ValueError, AttributeError):
            return {}

    def _save_apart(self, change):
        """change: gets {path: places} of this project, and changes it."""
        every, root = self._apart(), str(self.project.root)
        mine = every.pop(root, {})
        before = json.dumps(mine)
        change(mine)
        if json.dumps(mine) == before:
            return
        every = dict([*every.items()][-40:])   # the projects that were used last
        if mine:
            every[root] = mine
        try:
            HOME.mkdir(parents=True, exist_ok=True)
            write_atomic(HOME / "apart.json", json.dumps(every).encode())
        except OSError:
            pass   # they are only not remembered

    def api_apart(self, path, places):
        self._need()
        places = [dict(key=str(p["key"]), **{k: int(p[k]) for k in ("n", "of", "x", "y")}) for p in places[:2000]]
        self._save_apart(lambda mine: mine.update({path: places}) if places else mine.pop(path, None))
        return {}

    def _followed(self, path):
        """Where a file is now that was renamed or moved, or None."""
        seen = set()
        while path in self.moved and path not in seen and not self.project.stamp(path):
            seen.add(path)
            path = self.moved[path]
        return path if seen and self.project.stamp(path) else None

    def _watch_marks(self):
        """Keeps the last text of the marked files, and sees when one was changed."""
        p = self.project
        for path in sorted(set().union(*(x["working"] for x in self.asks.everybody()))):
            try:
                if path in p.known:
                    self._notice(path)
                    if (path, p.known[path]) in self.texts:
                        self.texts.move_to_end((path, p.known[path]))
                elif p.stamp(path):
                    text, st = p.read(path)
                    self._remember(path, st, text)
                    p.known[path] = st
            except (ProjectError, OSError):   # it cannot be read right now
                pass

    # ---- an AI wants to change a file that somebody has open or is working on

    def _me(self):
        return getattr(CALLER, "person", None) or self.host

    def api_answer_ask(self, id, accept, always=False):
        if self.joined and any(q["id"] == id for q in self.joined.asks):
            self.joined.reply(id, bool(accept), bool(always))
        else:
            with self.lock:
                self.asks.reply(id, self._me(), bool(accept), bool(always))
        return {}

    def api_hook(self, tool, given):
        """Claude Code is about to edit a file: waits until everybody who has it open answered. No decision: Claude Code goes on as it always does."""
        with self.lock:
            p = self.project
            try:
                path = p.rel(p.path(given["file_path"]))
                before = p.read(path)[0] if p.stamp(path) else ""
            except (ProjectError, OSError, KeyError, TypeError, AttributeError):
                return {}
            after = asks.edited(before, tool, given)
            here, joined = self.asks.on(path), self.joined
        if after is None or not here and not joined:
            return {}
        q = self.asks.ask("Claude Code", path, before, after)
        by = q["by"] if q and not self.asks.wait(q) else joined.ask("Claude Code", path, before, after) if joined else None
        if by:
            return dict(decision="deny", reason=f"Refused by {by}, who is working on this file in FTC Blocks. Do not change it another way; ask the user what to do.")
        self.allowed[path] = time.monotonic() + 600
        # This computer's owner said yes, so Claude Code need not ask the same again. If only guests did, it still asks.
        return dict(decision="allow", reason="Allowed in FTC Blocks") if any(x is self.host for x in here) else {}

    def _ask_others(self, path, before, after, stopped, waiting, me=None):
        """For the chats: the person whose chat it is (me; nobody means the host) accepted already."""
        me = me or self.host
        q = self.asks.ask("The AI" if me is self.host else f"The AI of {me['name']}", path, before, after, skip=[me])
        if q:
            waiting(", ".join(x["name"] for x in q["needs"]))
            if not self.asks.wait(q, stopped):
                return q["by"] or "nobody"
        if self.joined:
            waiting("the others who have it open")
            return self.joined.ask("The AI", path, before or "", after)

    def running_ai(self):
        """The name of an AI that runs in a terminal here."""
        return next((terminal.PROGRAMS[k]["name"] for k, t in list(self.terms.items()) if k in terminal.PROGRAMS and t.running and not t.installing), None)

    def _notice(self, path):
        """Codex and Antigravity write without asking. If the file changed while somebody has it open, that person is asked now, and "no" takes it back."""
        p = self.project
        st, old = p.stamp(path), p.known.get(path)
        if st == old or st is None:
            return
        p.known[path] = st
        if old is None:
            return
        if self.allowed.pop(path, 0) > time.monotonic():
            return
        who = self.running_ai()
        before = self.texts.get((path, old))
        if not who or before is None:
            return
        after = p.read(path)[0]
        self._remember(path, st, after)
        q = self.asks.held(path)
        if q:   # more of the same
            q["steps"].append((before, after))
            q["diff"] += asks.diff(before, after)
            return
        steps = [(before, after)]
        q = self.asks.ask(who, path, before, after, done=lambda yes: None if yes else self._take_back(path, steps))
        if q:
            q["steps"] = steps

    def _take_back(self, path, steps):
        p = self.project
        now, st = p.read(path)
        for before, after in reversed(steps):   # what people wrote in the meantime stays
            now = share.merge(after, now, before)
            if now is None:
                raise ProjectError("This change could not be taken back, because the same lines were edited after it. Change them by hand.")
        p._backup(p.path(path), p.path(path).read_bytes())
        self._remember(path, p.write(path, now, st), now)

    def _remember(self, path, st, text):
        self.texts[path, st] = text
        self.texts.move_to_end((path, st))
        while len(self.texts) > 200:
            self.texts.popitem(last=False)

    def _together(self, path, text, st):
        """Somebody else saved this file first: puts both changes into it, if they are not about the same lines."""
        p, base = self._need(), self.texts.get((path, st))
        if base is None or not p.stamp(path):
            return None
        theirs, now = p.read(path)
        both = share.merge(base, text, theirs)
        wrong = lambda t: convert.syntax_errors(convert.parse(t).root_node)
        if both is None or path.endswith(".java") and wrong(both) and not wrong(text) and not wrong(theirs):
            return None
        new = p.write(path, both, now)
        if new is None:
            return None
        mine = "mine-" + stamp(text.encode())   # what this person has on the screen, from where their next change starts
        self._remember(path, mine, text)
        self._remember(path, new, both)
        return dict(stamp=new, conflict=False, text=both, mine=mine)

    def api_refresh(self):
        self._need().keep_changes()
        return self.project.info()

    def api_practice(self):
        return self.api_open(Project.practice().root)

    # ---- older versions, finding, suggestions

    def api_versions(self, path=None):
        """The older versions of a file, and the files that were deleted."""
        p = self._need()
        p.keep_changes()
        return dict(versions=p.versions(path) if path else [], deleted=p.deleted())

    def api_version(self, path, id):
        """diff: what coming back to it would change."""
        p = self._need()
        text = p.version(path, id)
        return dict(text=text, diff=asks.diff(p.sync_read(path)[0], text))

    def api_restore(self, path, id):
        self._need().restore(path, id)
        return dict(project=self.project.info())

    def api_search(self, text, exact=False):
        return dict(found=self._need().search(str(text)[:200], bool(exact)))

    def api_complete(self, path, text, offset):
        p = self._need()
        texts = {k: v for k, v in p.texts().items() if k != path}
        return complete.suggest(text, int(offset), self.files.all(texts), not p.regular)

    def api_explain(self, block):
        return explain.explain(block, self.registry)

    def api_locate(self, text, line):
        """The way to the block of a line."""
        return dict(way=convert.locate(text, line, self.registry))

    # ---- the app itself

    def api_update(self, do=False):
        """Looks for a newer version of the app, or puts it in place."""
        with self.git_lock:
            u = update.Update()
            if do:
                u.apply()
            return dict({} if do else u.check(), restart=bool(self.close))

    def api_restart(self):
        if not self.close:
            raise ProjectError("Close FTC Blocks and start it again.")
        self.again = [str(self.project.root)] if self.project and not self.joined else []
        threading.Timer(.5, self.close).start()   # after this answer
        return {}

    # ---- Git and GitHub

    def _git(self):
        with self.lock:
            p = self._need()
            if self.joined:
                raise ProjectError("This is a copy of somebody else's project. The person who shares it can save versions of it.")
            return p, git.Git(p.root)

    def api_git(self):
        with self.git_lock:
            return self._git()[1].status()

    def api_git_do(self, what, **args):
        """what: start, who, connect, save, get or send"""
        if what not in ("start", "who", "connect", "save", "get", "send"):
            raise ProjectError("Unknown request.")
        with self.git_lock:
            p, g = self._git()
            try:
                done = getattr(g, what)(**args)
            finally:
                if what == "get":
                    with self.lock:   # these changes are of the team, not of an AI
                        for path in list(p.known):
                            p.known[path] = p.stamp(path)
            return dict(done or {}, status=g.status())

    def api_pick(self):
        return dict(path=self.pick_folder() if self.pick_folder else None)

    def api_browse(self, path=""):
        p = Path(path or Path.home()).expanduser()
        if not p.is_dir():
            raise ProjectError("That folder does not exist.")
        p = p.resolve()
        try:
            dirs = sorted((d.name for d in p.iterdir() if d.is_dir() and not d.name.startswith(".")), key=str.lower)
        except OSError:
            raise ProjectError("You are not allowed to look in that folder.") from None
        return dict(path=str(p), parent=str(p.parent) if p.parent != p else None, dirs=dirs,
                    drives=[f"{c}:\\" for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if os.path.exists(f"{c}:\\")] if os.name == "nt" else [])

    def api_scan_configs(self, path):
        project = self._need()
        found, whole = scan_configs(path)
        mine = {project.stamp(project.rel(p)): p.name for p in project.configs()}
        return dict(configs=[dict(c, mine=mine.get(c["stamp"])) for c in found], whole=whole)

    def api_import_configs(self, paths):
        p = self._need()
        added = p.import_configs(paths)
        return dict(project=p.info(), added=added)

    # ---- blocks

    def api_blocks(self):
        reg = self.registry
        palette = {}
        for spec in [t.spec for t in reg.templates.values()]:
            cat = f"custom:{spec['tab']}" if spec["category"] == "custom" else spec["category"]
            try:
                palette.setdefault(cat, []).append(convert.snippet(convert.template_example(spec), reg))
            except (ValueError, IndexError, KeyError) as e:
                self.block_errors.append(f"{spec['message']}: {e}")
        for cat, items in (specs.PALETTE if reg.ftc else specs.JAVA_PALETTE).items():
            if cat == "rules" and not self.settings["rules"] or cat.startswith("common_") and not self.common:
                continue
            done = [convert.snippet(j, reg) for j in items]
            palette[cat] = done + palette.get(cat, []) if cat in ("structure", "methods") else palette.get(cat, []) + done
        return dict(specs=reg.specs(), palette=palette, common=self.common,
                    categories={k: [*v[:2], "java" if k == "rules" and not reg.ftc else v[2]] for k, v in specs.CATEGORIES.items()},
                    nameKinds={k: dict(types=sorted(v[0]) if v[0] else None, pattern=v[1].replace("(?i)", "")) for k, v in specs.NAME_KINDS.items()},
                    robot=self._robot_palette(), blockErrors=getattr(self, "block_errors", []),
                    custom=self._custom(), customStamp=getattr(self, "custom_stamp", None), devices={k: list(v) for k, v in config.DEVICES.items()},
                    groups={k: list(v) for k, v in config.GROUPS.items()})

    def _custom(self):
        try:
            return self.project.custom_blocks() if self.project else []
        except ProjectError:
            return []

    def _robot_palette(self):
        """Ready-made declarations for everything in the robot configuration."""
        out, seen = [], set()
        for d in self.project.devices() if self.project else ():
            if d["name"] in seen or not d["type"]:
                continue
            seen.add(d["name"])
            words = [w for w in "".join(c if c.isalnum() and c.isascii() else " " for c in d["name"]).split()]
            var = "".join([w if i == 0 and not w.isupper() else w.capitalize() for i, w in enumerate(words)]) or "device"
            var = var[0].lower() + var[1:] if var[0].isalpha() else "_" + var
            name = d["name"].replace("\\", "\\\\").replace('"', '\\"')
            field = convert.snippet(f"@m private {d['type']} {var};", self.registry)
            field[0]["fields"]["NAME"] = var
            out.append(dict(label=f"{d['name']}  ({config.DEVICES[d['tag']][0]})", blocks=[
                field, convert.snippet(f'{var} = hardwareMap.get({d["type"]}.class, "{name}");', self.registry)]))
        return out

    def api_save_custom(self, blocks):
        p = self._need()
        for b in blocks:
            try:
                convert.Template(custom_spec(b))
            except convert.TemplateError as e:
                raise ProjectError(f"“{b.get('label')}”: {e}") from None
        p.save_custom_blocks(blocks)
        self._reload_blocks()
        return self.api_blocks()

    def api_tests(self, path, text):
        """The tests of the project, and what can be tested in the open file."""
        return dict(tests=self._need().tests(), functions=testing.functions(text))

    def api_save_tests(self, tests):
        self._need().save_tests(tests)
        return {}

    def api_run_tests(self, tests, path, text):
        """path, text: the open file as it is in the editor."""
        tests = testing.clean(tests)
        with self.lock:
            sources = self._need().texts()
        if path:
            sources[path] = text
        return dict(results=testing.run(tests, sources))

    def api_custom_stamp(self):
        return dict(stamp=self._need().custom_stamp())

    def api_reload_blocks(self):
        """After another program, such as an agent, changed ftc-blocks.json. A damaged file leaves the blocks as they are."""
        try:
            self._need().custom_blocks()
        except ProjectError as e:
            self.custom_stamp = self.project.custom_stamp()
            return dict(damaged=str(e), customStamp=self.custom_stamp)
        self._reload_blocks()
        return self.api_blocks()

    # ---- Java files

    def api_read(self, path):
        text, st = self._need().read(path)
        self._remember(path, st, text)
        if not self.asks.on(path):
            p = self.project
            p.known[path] = st
        return dict(text=text, stamp=st, hardware=self.project.hardware(), apart=[] if getattr(CALLER, "person", None) else self._apart().get(str(self.project.root), {}).get(path, []), **self.api_parse(text))

    def api_parse(self, text):
        block, errors = convert.java_to_blocks(text, self.registry)
        return dict(block=block, errors=errors)

    def api_typed(self, java):
        return convert.typed(java, self.registry)

    def api_generate(self, block):
        text = convert.blocks_to_java(block, self.registry)
        errors = convert.syntax_errors(convert.parse(text).root_node)
        own = {p.stem for p in self.project.java_files()} if self.project else set()
        return dict(text=text, errors=errors, missing=[] if errors else convert.missing_imports(text, own, self.registry.ftc))

    def api_write(self, path, text, stamp):
        if path in self._need().known and stamp != "force":
            self._notice(path)
        to = self._followed(path) if stamp != "force" else None
        if to:
            return dict(stamp=None, conflict=False, moved=to)
        st = self.project.write(path, text, stamp)
        if st is None and (self.shared or self.joined or self.asks.held(path)):
            both = self._together(path, text, stamp)
            if both:
                return both
        if st:
            self._remember(path, st, text)
        return dict(stamp=st, conflict=st is None)

    def api_delete(self, path):
        p = self._need()
        p.delete(path)
        self._move_marks({path: None})
        return dict(project=p.info(), hardware=p.hardware())

    def api_rename(self, path, text, new, name=None, kind=None, offset=None):
        """Works out a rename. For a variable or method: the new text. For a class: the files it would change."""
        p = self._need()
        kind, node = refactor.target(text, offset, name, kind)
        if kind == "class":
            files, home = refactor.rename_class({**p.texts(), path: text}, node.text.decode(), new)
            return dict(files=sorted(files), moves=bool(home))
        others = {k: v for k, v in p.texts().items() if k != path}
        out, places = refactor.rename_here(text, kind, node, new, others)
        return dict(text=out, others=places)

    def api_rename_class(self, name, new):
        p = self._need()
        moved, n = p.rename_class(name, new)
        p.known.clear()   # these came from this app
        self._move_marks(moved)
        return dict(project=p.info(), moved=moved, message=f"Renamed “{name}” to “{new}” in {n} file{'s' if n > 1 else ''}")

    def api_rename_file(self, path, new):
        p = self._need()
        moved = p.rename_file(path, new)
        p.known.clear()
        self._move_marks(moved)
        return dict(project=p.info(), moved=moved, message=f"Renamed to {next(iter(moved.values()), path).rsplit('/', 1)[-1]}")

    def api_move_file(self, path, package):
        p = self._need()
        moved = p.move_file(path, package)
        p.known.clear()
        self._move_marks(moved)
        return dict(project=p.info(), moved=moved, message=f"Moved {path.rsplit('/', 1)[-1]} to {package or 'the folder at the top'}")

    def api_new_folder(self, package):
        p = self._need()
        path = p.new_folder(package)
        return dict(project=p.info(), path=path, message=f"Made the folder {path.rsplit('/', 1)[-1]}")

    def api_rename_folder(self, path, new):
        p = self._need()
        moved = p.rename_folder(path, new)
        p.known.clear()
        self._move_marks(moved)
        return dict(project=p.info(), moved=moved, message=f"Renamed the folder to {new}")

    def api_delete_folder(self, path):
        p = self._need()
        deleted, gone = p.delete_folder(path)
        self._move_marks(dict.fromkeys(deleted))
        name = path.rsplit("/", 1)[-1]
        return dict(project=p.info(), hardware=p.hardware(), deleted=deleted,
                    message=f"Deleted the folder {name}" if gone else f"Deleted the Java in {name}. The folder has other files, so it stays")

    def api_copy_file(self, path, new):
        p = self._need()
        rel = p.copy_file(path, new)
        return dict(project=p.info(), path=rel, message=f"Made {rel.rsplit('/', 1)[-1]}")

    def api_stamp(self, path):
        if path in self._need().known:
            self._notice(path)
        return dict(stamp=self.project.stamp(path), moved=self._followed(path), held=bool(self.asks.held(path)))

    def api_create(self, kind, name, package=""):
        path = self._need().create(kind, name, package)
        return dict(path=path, project=self.project.info())

    def api_opmodes(self):
        return dict(files=self._need().opmodes())

    def api_combine(self, paths, name):
        path = self._need().combine(paths, name)
        return dict(path=path, project=self.project.info())

    # ---- the assistant

    def api_term_info(self, which):
        if which == "shell":
            return dict(found=True, installer=None)
        if which == "program":
            return dict(found=bool(testing.find_java()), installer=None)
        if which == "gradle":
            return dict(found=bool(self.project and terminal.gradle_folder(self.project.root)), installer=None)
        return dict(found=bool(terminal.find(which)), installer=terminal.installer(which))

    def api_term_open(self, which, rows, cols, install=False, task="build", path=None):
        """Starts a program of terminal.PROGRAMS, its installer, a plain terminal (shell) or Gradle, unless one is running already.

        program: compiles and runs the Java file `path`; what ran before is stopped.
        """
        term, skill = self.terms.get(which), None
        if which == "program":
            ready = terminal.java_program(self._need(), path, HOME / "run")   # first, so that a mistake leaves the old one alone
            if term:
                term.close()
            self.terms[which] = terminal.Terminal(ready, self.project.root, rows, cols)
            return dict(skill=None)
        if which in ("shell", "gradle"):
            if not (term and term.running):
                root = self._need().root
                self.terms[which] = terminal.shell(root, rows, cols) if which == "shell" else self._gradle(task, rows, cols)
        elif not (term and term.running):
            self.terms[which] = terminal.install(which, rows, cols) if install else self._start(which, rows, cols)
            skill = None if install else terminal.add_skill(which, self.project.root)
        return dict(skill=skill)

    def _sent(self):
        """Where the code that is on the robot is kept, to find the lines of its errors."""
        return HOME / "sent" / (hashlib.sha1(str(self.project.root).encode()).hexdigest()[:16] + ".json")

    def _gradle(self, task, rows, cols):
        if self.joined:
            raise ProjectError("The copy of a shared project has only the code, without Gradle. The person who shares it can compile it and put it on the robot.")
        if task != "robot":
            return terminal.gradle(self.project, task, rows, cols)
        sent = self._sent()
        write_atomic(sent.with_name(sent.name + ".new"), json.dumps(self.project.texts()).encode())
        return terminal.gradle(self.project, task, rows, cols, sent)

    # ---- the log of the robot

    def api_log_start(self):
        project = self._need()
        if self.log and self.log.running:
            return {}
        adb = terminal.adb(terminal.gradle_folder(project.root) or project.root)
        if not adb:
            raise ProjectError("adb, which talks to the robot, was not found. It comes with Android Studio (Settings > Android SDK > Platform-Tools).")

        def where(cls, file, line):   # org.firstinspires.ftc.teamcode.Auto$1, Auto.java
            folder = cls.split("$")[0].split(".")[:-1]
            p = project.java_dir.joinpath(*folder, file)
            return project.rel(p) if file.endswith(".java") and line and p.is_file() else None

        def explain(kind, text, crash):
            configs = {}
            if "hardware device" in text:
                for d in project.devices():
                    configs.setdefault(d["name"], []).append(d["config"])
            return robotlog.explain(kind, text, configs, crash)

        self.log = robotlog.RobotLog(adb, where, explain)
        return {}

    def api_log_poll(self, after=0, known=""):
        log = self.log
        return log.poll(after, known) if log else dict(events=[], next=0, state="stopped", robot="", robots=[], known="", running=False)

    def api_log_choose(self, serial):
        if self.log:
            self.log.choose(serial)
        return {}

    def api_log_stop(self):
        if self.log:
            self.log.stop()
        return {}

    def api_log_place(self, path, line):
        """Where a line of the code on the robot is in the file now. same: whether it is still that line; None if nobody knows."""
        now, sent = self._need().texts().get(path), None
        if now is None:
            raise ProjectError(f"{path} does not exist any more.")
        try:
            got = json.loads(self._sent().read_text("utf-8"))
            if got["installed"] and self.log and got["installed"] == self.log.installed:   # otherwise something else put another version there
                sent = got["files"].get(path)
        except (OSError, ValueError, KeyError):
            pass
        line, same = robotlog.moved(sent, now, line) if sent is not None else (min(line, now.count("\n") + 1), None)
        return dict(line=line, same=same, way=convert.locate(now, line, self.registry))

    def _start(self, which, rows, cols):
        ask = which == "claude" and self.address
        return terminal.start(which, self._need().root, rows, cols, terminal.ask_first(HOME) if ask else (),
                              dict(FTCBLOCKS_ASK=self.address + "/api/hook", FTCBLOCKS_ASK_KEY=self.hook) if ask else ())

    def api_term_poll(self, which, after=0):
        term = self.terms.get(which)
        return term.poll(after) if term else dict(data="", next=0, running=False, installing=False)

    def api_term_write(self, which, text):
        term = self.terms.get(which)
        if term:
            term.write(text)
        return {}

    def api_term_resize(self, which, rows, cols):
        term = self.terms.get(which)
        if term:
            term.resize(rows, cols)
        return {}

    def api_term_stop(self, which):
        term = self.terms.get(which)
        if term:
            term.close()
        return {}

    def api_term_close(self):
        """Another project: the programs end, but an installation goes on."""
        self.api_log_stop()
        self.log = None
        for which, term in list(self.terms.items()):
            if not (term.installing and term.running):
                term.close()
                del self.terms[which]
        return {}

    def _chat(self, who):
        self._need()
        me, chats = self._me(), self._chats()
        if who not in chats:
            new = dict(claude=ai.Assistant, gemini=gemini.Gemini)[who](self.project, self.lock)
            new.ask_others, new.guest = functools.partial(self._ask_others, me=me), me is not self.host
            chats[who] = new
        return chats[who]

    def _chats(self):
        """Everybody has chats of their own."""
        me = self._me()
        return self.chats if me is self.host else me["chats"]

    def _guest_ai(self):
        """Whether the person who asks may start something with the AI."""
        return self._me() is self.host or self.settings["guest_ai"]

    def api_ai_new(self, who="claude"):
        chat = self._chats().pop(who, None)
        if chat:
            chat.stop()
        return {}

    def api_ai_account(self, who="claude"):
        if self._me() is not self.host:   # a guest uses the account of the host, but cannot change anything about it
            on = self.settings["guest_ai"]
            return dict(account=on and (gemini.account()["account"] if who == "gemini" else ai.account()), host=self.host["name"], allowed=on)
        return gemini.account() if who == "gemini" else dict(account=ai.account())

    def api_ai_connect(self, key=None, signin=False, who="claude"):
        if who == "gemini":
            gemini.connect(key)
        else:
            ai.connect(key, signin)
        return self.api_ai_account(who)

    def api_ai_disconnect(self, who="claude"):
        (gemini if who == "gemini" else ai).disconnect()
        return self.api_ai_account(who)

    def api_gemini_model(self, model):
        gemini.choose(model)
        return gemini.account()

    def api_gemini_keys(self):
        """Google signs people in only in a real browser."""
        return dict(url=gemini.KEYS, opened=webbrowser.open(gemini.KEYS))

    def api_ai_send(self, text, path=None, selection="", who="claude"):
        if not self._guest_ai():
            raise ProjectError(f"{self.host['name']} does not let guests use the AI.")
        self._chat(who).send(text, path, selection)
        return {}

    def api_ai_poll(self, after=0, who="claude"):
        chat = self._chats().get(who)
        return chat.poll(after) if chat else dict(events=[], next=0, running=False, cost=0)

    def api_ai_stop(self, who="claude"):
        self._chat(who).stop()
        return {}

    def api_ai_answer(self, change, accept, everything=False, who="claude"):
        self._chat(who).answer(change, accept, everything)
        return {}

    def api_ai_undo(self, change, who="claude"):
        self._chat(who).undo(change)
        self.project.known.clear()
        return {}

    # ---- robot configuration

    def api_config_read(self, path):
        text, st = self._need().read(path)
        tree = config.loads(text)
        return dict(tree=tree, stamp=st, xml=text, problems=config.problems(tree))

    def api_config_write(self, path, tree, stamp):
        xml = config.dumps(tree)
        st = self._need().write(path, xml, stamp)
        return dict(stamp=st, conflict=st is None, xml=xml, problems=config.problems(tree),
                    devices=self.project.devices(), robot=self._robot_palette())


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True   # answers leave at once; otherwise each key typed in the terminal takes 40 ms

    def log_message(self, *_):
        pass

    def _send(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        try:
            self.end_headers()
            self.wfile.write(body)
        except ConnectionError:   # the page was closed or reloaded while it waited
            self.close_connection = True

    def _local(self):
        """Refuses requests that reached us through another host name (DNS rebinding)."""
        if self.server.share:   # an address in numbers cannot be somebody's web site
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
            ok = self.server.app is not None and share.private(self.client_address[0]) and share.private(host)
        else:
            ok = self.headers.get("Host") in (f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}")
        if not ok:
            self.close_connection = True
            self._send(403, b"forbidden", "text/plain")
        return ok

    def do_GET(self):
        if not self._local():
            return
        rel = self.path.split("?")[0].lstrip("/") or "index.html"
        p = (WEB / rel).resolve()
        if not p.is_relative_to(WEB.resolve()) or not p.is_file():
            self._send(404, b"not found", "text/plain")
            return
        ctype = {".js": "text/javascript", ".css": "text/css", ".html": "text/html", ".svg": "image/svg+xml"}.get(
            p.suffix) or mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        body = p.read_bytes()
        if rel == "index.html":   # from the first moment, so that it does not flash in other colours
            app = self.server.app
            name = app.settings["theme"]
            dark = app.dark
            if self.server.share:   # a guest has a theme of their own
                look = re.search(r"\bftclook=(\w+)\.([01])", self.headers.get("Cookie") or "")
                name = look[1] if look and look[1] in THEMES else THEMES[0]
                dark = bool(look and look[2] == "1") or name in DARK_THEMES
            code, menu = ("", "") if self.server.share else (app.settings["code"], app.settings["menu"])   # a guest's come from their browser
            code = code or (name if name in PALETTES else "")
            dark = (f' data-code="{code}"' if code else "") + (f' data-menu="{menu}"' if menu else "") + (' class="dark"' if dark else "") + (' data-guest=""' if self.server.share else "")
            body = body.replace(b"<html ", f'<html data-theme="{name}"{dark} '.encode(), 1)
            if name != THEMES[0]:
                body = body.replace(b"themes/seven.css", f"themes/{name}.css".encode()).replace(b'<link rel="stylesheet" href="vendor/7css/7.css">', b"")   # only the tag: on Windows, Git may have saved the file with other line ends
        self._send(200, body, ctype + ("; charset=utf-8" if ctype.startswith("text") else ""))

    def do_POST(self):
        if not self._local():
            return
        size = int(self.headers.get("Content-Length") or 0)
        call, guests = self.path.removeprefix("/api/"), self.server.share
        if guests and call == "join" and size < 1000:
            return self._join(guests, self.rfile.read(size))
        CALLER.person = guests.guests.get(self.headers.get("X-Token", "")) if guests else None
        allowed = CALLER.person is not None if guests else secrets.compare_digest(self.headers.get("X-Token", "").encode(), (self.server.app.hook if call == "hook" else self.server.token).encode())
        if not allowed or size > (MAX_BODY // 8 if guests else MAX_BODY):
            self.close_connection = True
            self._send(403, b"forbidden", "text/plain")
            return
        raw = self.rfile.read(size)
        app, code = self.server.app, 200
        fn = getattr(app, "api_" + call, None)
        try:
            if fn is None:
                raise ProjectError("Unknown request.")
            args = json.loads(raw or b"{}")
            if guests:
                self._check(app, call, args)
            if call in UNLOCKED:
                out = fn(**args)
            else:
                with app.lock:
                    out = fn(**args)
        except (ProjectError, combine.CombineError, refactor.RenameError, ai.AiError, config.ConfigError, convert.TemplateError) as e:
            code, out = 400, dict(error=str(e))
        except OSError as e:
            code, out = 400, dict(error=f"{e.strerror or e}: {'' if guests else e.filename or ''}".rstrip(": "))
        except Exception as e:   # a bug: tell the user instead of dropping the connection
            traceback.print_exc(file=sys.stderr)
            code, out = 500, dict(error="Something went wrong on the other computer." if guests else f"Internal error: {type(e).__name__}: {e}")
        if guests:   # not where the project is on the other computer
            info = out.get("project") if isinstance(out.get("project"), dict) else out
            if "root" in info:
                info["root"] = info["name"]
        self._send(code, json.dumps(out).encode(), "application/json")

    @staticmethod
    def _check(app, call, args):
        """Refuses what a guest may not do."""
        if call not in share.GUEST:
            raise ProjectError("Only the person who shares this project can do that.")
        if call in ("read", "write", "stamp", "config_read", "config_write", "rename", "combine") or call == "ai_send" and args.get("path"):
            with app.lock:
                p = app._need()
                if call == "combine":
                    for path in args.get("paths") or ():
                        p.for_guest(path)
                elif call != "stamp" and (call != "write" or p.stamp(args.get("path"))):
                    p.for_guest(args.get("path"))
                elif call == "write" and not p.path(args.get("path")).is_relative_to(p.java_dir):   # putting back a file that somebody deleted
                    raise ProjectError("That file is not part of this project.")

    def _join(self, guests, raw):
        try:
            got = json.loads(raw)
            token = guests.join(got.get("name"), got.get("code"))
            self._send(200 if token else 400, json.dumps(dict(token=token) if token else dict(error="That is not the right code.")).encode(), "application/json")
        except (ValueError, AttributeError) as e:
            self._send(400, json.dumps(dict(error=str(e))).encode(), "application/json")


class Listener(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = share.REUSE


def listen(app, address, port, guests=None):
    """guests: a share.Share, for the server that other computers can reach."""
    srv = Listener((address, port), Handler)
    srv.app, srv.token, srv.share = app, secrets.token_urlsafe(24), guests
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def serve(app, port=0):
    """Starts the server in the background. Returns (server, url)."""
    srv = listen(app, "127.0.0.1", port)
    app.address = f"http://127.0.0.1:{srv.server_port}"
    return srv, f"http://127.0.0.1:{srv.server_port}/#{srv.token}"
