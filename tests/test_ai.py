import json
import threading
import time

import anthropic
import pytest

from fake_claude import KEY, FakeClaude, note, text, tool
from ftcblocks import ai
from ftcblocks.project import Project
from test_project import CONFIG, TELEOP, demo  # noqa: F401  (fixture)

AUTO = TELEOP.replace("MecanumTeleOp", "EncoderAuto")
SPEED = dict(path=TELEOP, old_text="waitForStart();", new_text="waitForStart();\n        sleep(5);", reason="Wait a moment")


@pytest.fixture
def chat(demo, monkeypatch):  # noqa: F811
    made = []

    def start(script, **kw):
        fake = FakeClaude(script, **kw)
        made.append(fake)
        a = ai.Assistant(Project(demo), threading.RLock(), lambda: anthropic.Anthropic(api_key=KEY, base_url=fake.url, max_retries=0))
        return a, fake
    yield start
    for f in made:
        f.server.shutdown()


def until(a, kind=None):
    """Waits for an event of this kind, or for the end."""
    end = time.monotonic() + 10
    while time.monotonic() < end:
        hit = [e for e in a.events if e["kind"] == kind]
        if hit:
            return hit[-1]
        if kind is None and not a.running:
            return "".join(e["text"] for e in a.events if e["kind"] == "text")
        time.sleep(.01)
    raise AssertionError(f"no {kind}: {a.events}")


def results(fake, n=-1):
    return fake.requests[n]["messages"][-1]["content"]


def test_reads_the_project_and_answers(chat):
    a, fake = chat([[note("Looking at the drive code"), tool("list_files"), tool("read_file", path=TELEOP), tool("read_file", path=CONFIG),
                     tool("search", text="WAITFORSTART")], [text("It is a **mecanum** drive.")]])
    a.send("What is this?", TELEOP, "double x;")
    assert until(a) == "It is a **mecanum** drive."
    first = fake.requests[0]
    assert "double x;" in json.dumps(first["messages"]) and first["fallbacks"] == "default" and first["stream"]
    files, java, xml, found = (r["content"] for r in results(fake))
    assert TELEOP in files and "lift" in files and "class MecanumTeleOp" in java and "<Robot" in xml and f"{TELEOP}:" in found
    assert until(a, "progress")["text"] == "Looking at the drive code"
    # What was sent before must come back unchanged, thinking included.
    assert fake.requests[1]["messages"][:1] == first["messages"]
    assert fake.requests[1]["messages"][1]["content"][0]["signature"] == "sig"
    assert a.cost > 0


def test_change_waits_for_the_user_and_can_be_undone(chat, demo):  # noqa: F811
    a, fake = chat([[tool("edit_file", **SPEED)], [text("Done")]])
    before = (demo / TELEOP).read_text()
    a.send("wait")
    e = until(a, "change")
    assert (demo / TELEOP).read_text() == before and "+        sleep(5);" in e["diff"]
    a.answer(e["change"], True)
    assert until(a) == "Done" and "sleep(5);" in (demo / TELEOP).read_text()
    a.undo(e["change"])
    assert (demo / TELEOP).read_text() == before
    with pytest.raises(ai.AiError):
        a.undo(e["change"])


def test_declined_and_edited_in_the_meantime(chat, demo):  # noqa: F811
    a, fake = chat([[tool("edit_file", **SPEED)], [text("ok")], [tool("edit_file", **SPEED)], [text("ok")]])
    before = (demo / TELEOP).read_text()
    a.send("x")
    a.answer(until(a, "change")["change"], False)
    until(a)
    assert (demo / TELEOP).read_text() == before and results(fake)[0]["is_error"] and "declined" in results(fake)[0]["content"]
    a.events.clear()
    a.send("again")
    e = until(a, "change")
    (demo / TELEOP).write_text("class Other {}\n")
    a.answer(e["change"], True)
    until(a)
    assert until(a, "failed") and (demo / TELEOP).read_text() == "class Other {}\n"


def test_accept_all_and_new_file(chat, demo):  # noqa: F811
    new = AUTO.replace("EncoderAuto", "Arm")
    a, fake = chat([[tool("edit_file", **SPEED), tool("create_file", path=new, text="class Arm {}", reason="r")], [text("ok")]])
    a.send("x")
    a.answer(until(a, "change")["change"], True, everything=True)
    until(a)
    assert (demo / new).read_text() == "class Arm {}\n"
    a.undo([e for e in a.events if e["kind"] == "change"][1]["change"])
    assert not (demo / new).exists()


@pytest.mark.parametrize("call", [
    tool("read_file", path="../secret.java"),
    tool("read_file", path="settings.gradle"),
    tool("edit_file", path=CONFIG, old_text="a", new_text="b", reason=""),
    tool("create_file", path="Outside.java", text="class Outside {}", reason=""),
    tool("create_file", path=TELEOP, text="class A {}", reason=""),
    tool("edit_file", **dict(SPEED, old_text="not there")),
    tool("edit_file", **dict(SPEED, old_text=";")),
    tool("edit_file", **dict(SPEED, new_text="waitForStart(;")),
    tool("edit_file", path=TELEOP),
    tool("search", text=5),
    tool("run", x="y"),
])
def test_refuses_bad_calls_without_asking(chat, demo, call):  # noqa: F811
    files = {p: p.read_bytes() for p in demo.rglob("*") if p.is_file()}
    a, fake = chat([[call], [text("sorry")]])
    a.send("x")
    assert until(a) == "sorry" and results(fake)[0]["is_error"]
    assert not [e for e in a.events if e["kind"] == "change"]
    assert files == {p: p.read_bytes() for p in demo.rglob("*") if p.is_file()}


def test_stop_while_a_change_waits_then_go_on(chat, demo):  # noqa: F811
    a, fake = chat([[tool("edit_file", **SPEED), tool("list_files")], [text("fine")]])
    a.send("x")
    until(a, "change")
    a.stop()
    until(a)
    a.send("go on")
    assert until(a) == "fine"
    sent = fake.requests[-1]["messages"]
    assert [r["type"] for r in sent[2]["content"]] == ["tool_result"] * 2 and sent[3]["role"] == "user"


def test_stop_while_streaming(chat):
    a, fake = chat([[text("long " * 200)]], delay=.02)
    a.send("x")
    until(a, "text")
    a.stop()
    start = time.monotonic()
    until(a)
    assert time.monotonic() - start < 2 and a.events[-1]["text"] == "Stopped."


def test_cut_off_or_declined_answers_run_nothing(chat, demo):  # noqa: F811
    before = (demo / TELEOP).read_text()
    a, fake = chat([("max_tokens", [tool("edit_file", **SPEED)]), ("refusal", [tool("edit_file", **SPEED)]), [text("hi")]])
    for _ in range(2):
        a.send("x")
        until(a)
    a.send("last")
    until(a)
    assert [e["kind"] for e in a.events].count("error") == 2 and not a.changes and (demo / TELEOP).read_text() == before
    assert [m["content"][0]["text"] for m in fake.requests[-1]["messages"]] == ["x", "last"]


def test_errors_are_explained(chat):
    a, fake = chat([401, 429, 400, 529])
    for want in ("did not accept", "rate limit", "credit balance", "busy"):
        a.send("x")
        until(a)
        assert want in a.events[-1]["text"]


def test_connecting(demo, tmp_path, monkeypatch):  # noqa: F811
    fake = FakeClaude()
    monkeypatch.setattr(ai, "HOME", tmp_path / "home")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", fake.url)
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(tmp_path / "none"))
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(k, raising=False)
    assert ai.account() is None
    with pytest.raises(ai.AiError, match="Connect"):
        ai.make_client()
    with pytest.raises(ai.AiError, match="did not accept"):
        ai.connect("wrong")
    with pytest.raises(ai.AiError, match="No Claude Console sign-in"):
        ai.connect(signin=True)
    assert ai.account() is None
    ai.connect(f" {KEY}\n")
    assert ai.account() == "key" and (tmp_path / "home/ai.json").stat().st_mode & 0o77 == 0
    ai.disconnect()
    assert ai.account() is None
    fake.server.shutdown()
