"""An AI wants to change a file that somebody has open, or marked as "I'm working on this file": that person is asked first."""

import difflib
import threading
import time
import uuid

AWAY = 12     # seconds without a sign of life
OFF = 90      # after this the person is not connected. Longer, because a browser lets a page in the background speak only once a minute
GONE = 3600   # after this the files that the person marked are free again
LIMIT = 600   # seconds to answer; no answer means no


class Asks:
    def __init__(self, people):
        self.everybody = people   # gives the list of all people: dict(name, path, seen, always, working)
        self.open = {}            # id -> question
        self.news = threading.Condition(threading.RLock())

    def sweep(self):
        """Removes the marks of people who have been disconnected for an hour, so that an AI can go on."""
        now = time.monotonic()
        for p in self.everybody():
            if p["working"] and now - p["seen"] > GONE:
                p["working"].clear()

    def on(self, path):
        """Who has this file open now, or is working on it."""
        self.sweep()
        now = time.monotonic()
        return [p for p in self.everybody() if now - p["seen"] < AWAY and p["path"] == path or path in p["working"]]

    def ask(self, who, path, before, after, skip=(), done=None):
        """Asks everybody who has the file open, except those in skip and those who always allow this AI. None if there is nobody to ask.

        done: called with the answer; without it, somebody waits for it with wait().
        """
        needs = [p for p in self.on(path) if who not in p["always"] and not any(p is s for s in skip)]
        if not needs:
            return None
        q = dict(id=uuid.uuid4().hex, who=who, path=path, diff=diff(before, after), needs=needs, yes=[], answer=None, by="", done=done, end=time.monotonic() + LIMIT)
        with self.news:
            self.open[q["id"]] = q
        return q

    def reply(self, id_, person, accept, always=False):
        with self.news:
            q = self.open.get(id_)
            if not q or not any(p is person for p in q["needs"]):
                return
            if always and accept:
                person["always"].add(q["who"])
            if accept:
                q["yes"].append(person)
            else:
                q["answer"], q["by"] = False, person["name"]
            self.settle(True)

    def settle(self, held=False):
        """Closes the questions that have an answer. People who left the file no longer count.

        held: also those about a change that is on the disk already. Their done() needs the lock of the app, so only somebody who has it may say so.
        """
        with self.news:
            for q in list(self.open.values()):
                if q["done"] and not held:
                    continue
                if q["answer"] is None:
                    here = self.on(q["path"])
                    left = [p for p in q["needs"] if any(p is h for h in here) and not any(p is y for y in q["yes"]) and q["who"] not in p["always"]]
                    if not left:
                        q["answer"] = True
                    elif not q["done"] and (off := [p for p in left if time.monotonic() - p["seen"] > OFF]):   # nobody there to answer: the AI does not have to wait
                        q["answer"], q["by"] = False, off[0]["name"] + " (not connected right now)"
                    elif time.monotonic() > q["end"] and not q["done"]:
                        q["answer"], q["by"] = False, "nobody (there was no answer)"
                if q["answer"] is not None:
                    del self.open[q["id"]]
                    self.news.notify_all()
                    if q["done"]:
                        q["done"](q["answer"])

    def wait(self, q, stopped=lambda: False):
        with self.news:
            while q["answer"] is None:
                if stopped():
                    self.open.pop(q["id"], None)
                    return False
                self.news.wait(.5)
                self.settle()
            return q["answer"]

    def held(self, path):
        """The question about a change that is on the disk already."""
        return next((q for q in self.open.values() if q["path"] == path and q["done"]), None)

    def for_person(self, person):
        with self.news:
            return [dict(id=q["id"], who=q["who"], path=q["path"], diff=q["diff"], held=bool(q["done"]), open=person["path"] == q["path"]) for q in self.open.values()
                    if any(p is person for p in q["needs"]) and not any(p is person for p in q["yes"])]


def diff(before, after):
    return list(difflib.unified_diff((before or "").splitlines(), after.splitlines(), lineterm="", n=2))[2:]


def edited(text, tool, given):
    """The text after an edit by Claude Code, or None if the edit does not fit; then Claude Code finds that out itself."""
    if tool == "Write":
        return given.get("content")
    for e in given.get("edits") or [given]:
        old, new = e.get("old_string"), e.get("new_string")
        if not isinstance(old, str) or not isinstance(new, str) or old not in text:
            return None
        text = text.replace(old, new) if e.get("replace_all") else text.replace(old, new, 1)
    return text
