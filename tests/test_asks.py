"""An AI wants to change a file that somebody has open."""

import json
import os
import subprocess
import sys
import threading
import time
import types

import pytest
from test_project import TELEOP, demo   # noqa: F401
from test_share import ask, shared   # noqa: F401

from ftcblocks import asks, terminal

SCRIPT = str(__import__("pathlib").Path(terminal.__file__).parent / "ask_edit.py")


class Hook:
    """What Claude Code does before an edit."""

    def __init__(self, app, path, old, new, tool="Edit"):
        given = dict(file_path=str(path), old_string=old, new_string=new) if tool == "Edit" else dict(file_path=str(path), content=new)
        env = dict(os.environ, FTCBLOCKS_ASK=f"http://127.0.0.1:{app.main}/api/hook", FTCBLOCKS_ASK_KEY=app.hook)
        self.p = subprocess.Popen([sys.executable, SCRIPT], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)
        self.p.stdin.write(json.dumps(dict(tool_name=tool, tool_input=given)))
        self.p.stdin.close()

    def result(self):
        self.p.wait(10)
        out = self.p.stdout.read()
        return json.loads(out)["hookSpecificOutput"] if out else None


@pytest.fixture
def both(shared):   # noqa: F811
    shared.h = lambda call, **a: ask(shared.main, call, a, shared.token)[1]
    shared.g = lambda call, **a: ask(shared.port, call, a, shared.guest)[1]
    return shared


def question(call, path=TELEOP):
    end = time.monotonic() + 6
    while time.monotonic() < end:
        got = call("people", path=path)["asks"]
        if got:
            return got[0]
        time.sleep(.05)
    raise AssertionError("no question")


def test_claude_code_waits_for_everybody_in_the_file(both, demo):   # noqa: F811
    f = demo / TELEOP
    both.h("read", path=TELEOP), both.g("read", path=TELEOP)
    both.h("people", path=TELEOP), both.g("people", path=TELEOP)
    hook = Hook(both, f, "waitForStart();", "waitForStart(); // ai")
    q = question(both.h)
    assert q["who"] == "Claude Code" and not q["held"] and any(x.startswith("+") and "// ai" in x for x in q["diff"])
    both.h("answer_ask", id=q["id"], accept=True)
    time.sleep(.7)
    assert hook.p.poll() is None and not both.h("people", path=TELEOP)["asks"]           # the guest has not answered yet
    both.g("answer_ask", id=question(both.g)["id"], accept=True)
    assert hook.result()["permissionDecision"] == "allow"
    f.write_text(f.read_text().replace("waitForStart();", "waitForStart(); // ai"))       # the edit itself: no second question
    assert not both.h("people", path=TELEOP)["asks"] and not both.h("stamp", path=TELEOP)["held"]


def test_one_no_is_no(both, demo):   # noqa: F811
    both.h("people", path=TELEOP), both.g("people", path=TELEOP)
    hook = Hook(both, demo / TELEOP, None, "class X {}", "Write")
    both.g("answer_ask", id=question(both.g)["id"], accept=False)
    got = hook.result()
    assert got["permissionDecision"] == "deny" and "Noa" in got["permissionDecisionReason"]


def test_nobody_in_the_file_or_always(both, demo, tmp_path):   # noqa: F811
    both.h("people", path=None), both.g("people", path=None)
    assert Hook(both, demo / TELEOP, "waitForStart();", "x();").result() is None          # Claude Code asks its own question
    both.g("people", path=TELEOP)
    hook = Hook(both, demo / TELEOP, "waitForStart();", "x();")
    both.g("answer_ask", id=question(both.g)["id"], accept=True, always=True)
    assert hook.result() is None                                                          # only a guest said yes: the host is still asked, by Claude Code
    assert Hook(both, demo / TELEOP, "waitForStart();", "x();").result() is None
    assert Hook(both, tmp_path / "other.java", "a", "b").result() is None
    hook = Hook(both, demo / TELEOP, "waitForStart();", "x();")
    assert hook.result() is None


def test_leaving_the_file_is_an_answer(both, demo):   # noqa: F811
    both.g("people", path=TELEOP)
    hook = Hook(both, demo / TELEOP, "waitForStart();", "x();")
    question(both.g)
    both.g("people", path=None)
    assert hook.result() is None


def test_the_key_of_the_hook_opens_nothing_else(both):
    assert ask(both.main, "refresh", token=both.hook)[0] == 403 and ask(both.main, "hook", token=both.token)[0] == 403
    assert ask(both.port, "hook", token=both.guest)[0] == 400


def write(demo, old, new):   # noqa: F811
    f = demo / TELEOP
    text = f.read_text()
    assert old in text
    f.write_text(text.replace(old, new, 1))


def test_codex_writes_first_and_is_asked_after(both, demo):   # noqa: F811
    both.terms["codex"] = types.SimpleNamespace(running=True, installing=False, close=lambda: None)
    before = both.h("read", path=TELEOP)
    both.g("read", path=TELEOP)
    both.h("people", path=TELEOP)
    write(demo, "waitForStart();", "waitForStart(); // one")
    q = question(both.h)
    assert q["who"] == "Codex" and q["held"] and both.h("stamp", path=TELEOP)["held"]
    write(demo, "telemetry.update();", "telemetry.update(); // two")
    # meanwhile the person types on, and that is kept
    text = "// mine\n" + before["text"]
    saved = both.h("write", path=TELEOP, text=text, stamp=before["stamp"])
    assert not saved["conflict"] and "// two" in saved["text"]
    q = question(both.h)
    assert any("// two" in x for x in q["diff"])
    both.h("answer_ask", id=q["id"], accept=False)
    assert (demo / TELEOP).read_text() == text and not both.h("stamp", path=TELEOP)["held"] and not both.h("people", path=TELEOP)["asks"]
    write(demo, "waitForStart();", "waitForStart(); // three")
    both.h("answer_ask", id=question(both.h)["id"], accept=True)
    assert "// three" in (demo / TELEOP).read_text() and not both.h("stamp", path=TELEOP)["held"]


def test_android_studio_is_not_an_ai(both, demo):   # noqa: F811
    both.h("read", path=TELEOP), both.h("people", path=TELEOP)
    write(demo, "waitForStart();", "waitForStart(); // studio")
    assert not both.h("people", path=TELEOP)["asks"] and not both.h("stamp", path=TELEOP)["held"]


def test_a_chat_asks_the_guests(both):
    waiting, got = [], []
    both.h("people", path=TELEOP), both.g("people", path=TELEOP)
    run = lambda: threading.Thread(target=lambda: got.append(both._ask_others(TELEOP, "a\n", "b\n", lambda: False, waiting.append)))
    t = run()
    t.start()
    q = question(both.g)
    assert not both.h("people", path=TELEOP)["asks"] and waiting == ["Noa"]
    both.g("answer_ask", id=q["id"], accept=False)
    t.join(5)
    assert got == ["Noa"]
    both.g("people", path=None)
    assert both._ask_others(TELEOP, "a\n", "b\n", lambda: False, waiting.append) is None


def test_edits():
    assert asks.edited("a b a", "Edit", dict(old_string="a", new_string="c")) == "c b a"
    assert asks.edited("a b a", "Edit", dict(old_string="a", new_string="c", replace_all=True)) == "c b c"
    assert asks.edited("a b", "MultiEdit", dict(edits=[dict(old_string="a", new_string="c"), dict(old_string="c b", new_string="d")])) == "d"
    assert asks.edited("a", "Edit", dict(old_string="x", new_string="c")) is None and asks.edited("a", "Write", dict(content="z")) == "z"


OTHER = TELEOP.replace(TELEOP.rsplit("/", 1)[1], "Lift.java")


@pytest.fixture
def marked(both, demo):   # noqa: F811
    """Somebody works on TELEOP, but has another file open."""
    (demo / OTHER).write_text("class Lift {}\n")
    both.h("people", path=OTHER)
    assert both.h("working", path=TELEOP, on=True)["working"] == [TELEOP]
    return both


def test_a_marked_file_asks_too(marked, demo):   # noqa: F811
    hook = Hook(marked, demo / TELEOP, "waitForStart();", "x();")
    q = question(marked.h, OTHER)
    assert q["path"] == TELEOP and not q["open"]
    marked.host["seen"] -= 60   # the window is in the background: the question stays
    time.sleep(.7)
    assert hook.p.poll() is None
    marked.h("answer_ask", id=q["id"], accept=False)
    assert hook.result()["permissionDecision"] == "deny"
    marked.h("working", path=TELEOP, on=False)
    assert Hook(marked, demo / TELEOP, "waitForStart();", "x();").result() is None


def test_codex_and_a_marked_file(marked, demo):   # noqa: F811
    marked.terms["codex"] = types.SimpleNamespace(running=True, installing=False, close=lambda: None)
    text = (demo / TELEOP).read_text()
    write(demo, "waitForStart();", "waitForStart(); // one")
    q = question(marked.h, OTHER)
    assert q["who"] == "Codex" and q["held"]
    marked.h("answer_ask", id=q["id"], accept=False)
    assert (demo / TELEOP).read_text() == text
    write(demo, "waitForStart();", "waitForStart(); // two")
    marked.h("answer_ask", id=question(marked.h, OTHER)["id"], accept=True)
    assert "// two" in (demo / TELEOP).read_text()
    saved = marked.g("write", path=TELEOP, text=text, stamp="force")                      # another person's change is no AI's
    assert saved["stamp"] and not marked.h("people", path=OTHER)["asks"]


def test_a_guest_marks_a_file(both, demo):   # noqa: F811
    both.g("people", path=None), both.h("people", path=None)
    both.g("working", path=TELEOP, on=True)
    people = both.h("people", path=None)
    assert people["working"] == [] and people["people"][1]["working"] == [TELEOP]
    hook = Hook(both, demo / TELEOP, "waitForStart();", "x();")
    both.g("answer_ask", id=question(both.g, None)["id"], accept=False)
    assert "Noa" in hook.result()["permissionDecisionReason"]
    for bad in ("../x.java", "buildSrc/Evil.java", "/etc/passwd"):
        assert ask(both.port, "working", dict(path=bad, on=True), both.guest)[0] == 400


def test_marks_follow_the_file(marked, demo):   # noqa: F811
    new = marked.h("rename_file", path=TELEOP, new="Driving")["moved"][TELEOP]
    assert marked.h("people", path=None)["working"] == [new]
    marked.h("delete", path=new)
    assert marked.h("people", path=None)["working"] == []


def test_marks_stay_for_an_hour_after_disconnecting(both, demo):   # noqa: F811
    person = next(iter(both.shared.guests.values()))
    both.h("people", path=None), both.g("people", path=None)
    both.g("working", path=TELEOP, on=True)
    person["seen"] -= asks.GONE - 60
    got = Hook(both, demo / TELEOP, "waitForStart();", "x();").result()                   # at once: nobody is there to answer
    assert got["permissionDecision"] == "deny" and "Noa (not connected right now)" in got["permissionDecisionReason"]
    assert both.h("people", path=None)["people"][1] == dict(name="Noa", path=None, working=[TELEOP], me=False, away=True)   # the others still see the mark
    assert both.g("people", path=None)["working"] == [TELEOP]                             # back in time
    person["seen"] -= asks.GONE + 1
    assert Hook(both, demo / TELEOP, "waitForStart();", "x();").result() is None
    assert both.g("people", path=None)["working"] == []                                   # and coming back does not bring the marks back


def test_the_app_is_started_again(marked, demo):   # noqa: F811
    from ftcblocks import server
    f = server.HOME / "working.json"

    def again():
        app = server.App()
        app.api_open(str(demo))
        return app.api_people(None)["working"]

    assert again() == [TELEOP]
    f.write_text(json.dumps({k: dict(v, seen=v["seen"] - asks.GONE) for k, v in json.loads(f.read_text()).items()}))
    assert again() == []
    for bad in ("[]", "{", '{"a": 1}'):
        f.write_text(bad)
        assert again() == []


def test_codex_waits_for_who_comes_back(marked, demo):   # noqa: F811
    marked.terms["codex"] = types.SimpleNamespace(running=True, installing=False, close=lambda: None)
    marked.g("working", path=TELEOP, on=True), marked.h("working", path=TELEOP, on=False)
    person = next(iter(marked.shared.guests.values()))
    person["seen"] -= 600
    text = (demo / TELEOP).read_text()
    write(demo, "waitForStart();", "waitForStart(); // one")
    marked.h("people", path=None)
    assert marked.h("stamp", path=TELEOP)["held"]
    marked.g("answer_ask", id=question(marked.g, None)["id"], accept=False)
    assert (demo / TELEOP).read_text() == text
