"""Several people in one project, and Gradle."""

import base64
import http.client
import json
import os
import random
import time

import pytest
from test_project import TELEOP, demo   # noqa: F401

from ftcblocks import share, terminal
from ftcblocks.project import Project, ProjectError
from ftcblocks.server import App, serve


def ask(port, call, args=None, token="", method="POST", host=None, cookie=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    c.request(method, f"/api/{call}" if method == "POST" else call, json.dumps(args or {}) if method == "POST" else None,
              {"X-Token": token, "Host": host or f"127.0.0.1:{port}", **({"Cookie": cookie} if cookie else {})})
    r = c.getresponse()
    body = r.read()
    c.close()
    return r.status, json.loads(body) if r.getheader("Content-Type") == "application/json" else body


@pytest.fixture
def shared(demo, tmp_path, monkeypatch):
    monkeypatch.setattr("ftcblocks.server.HOME", tmp_path / "home")
    monkeypatch.setattr("ftcblocks.project.HOME", tmp_path / "home")
    app = App()
    app.api_open(str(demo))
    srv, _ = serve(app)
    got = app.api_share(True, "Dana")["sharing"]
    app.port, app.main, app.token = app.shared.server.server_port, srv.server_port, srv.token
    status, joined = ask(app.port, "join", dict(name="Noa", code=got["code"].lower()))
    assert status == 200
    app.guest = joined["token"]
    yield app
    app.api_share(False)
    srv.shutdown()


def test_only_with_the_code(shared):
    start = time.monotonic()
    assert ask(shared.port, "join", dict(name="x", code="AAAAAA"))[0] == 400 and time.monotonic() - start >= 1   # guessing is slow
    for token in ("", "wrong", shared.token, "\u05e9".encode().decode("latin1")):
        assert ask(shared.port, "start", token=token)[0] == 403
    assert ask(shared.main, "start", token=shared.guest)[0] == 403                    # a guest's key does not open the first server
    assert ask(shared.port, "start", token=shared.guest, host="evil.example")[0] == 403   # a web site that points to this computer
    assert ask(shared.port, "join", [1])[0] == 400
    got = ask(shared.port, "join", dict(name="noa", code=shared.shared.code))[1]
    assert ask(shared.port, "people", token=got["token"])[1]["people"][-1]["name"] == "noa 2"


def test_guests_cannot_run_or_look_elsewhere(shared, demo):
    calls = [x[4:] for x in dir(App) if x.startswith("api_")]
    assert {"term_open", "term_write", "run_tests", "browse", "open", "settings", "ai_connect", "ai_disconnect", "gemini_model", "share"} <= set(calls) - share.GUEST
    for call in set(calls) - share.GUEST:
        assert ask(shared.port, call, token=shared.guest) == (400, dict(error="Only the person who shares this project can do that.")), call
    (demo / "buildSrc").mkdir()
    (demo / "buildSrc/Evil.java").write_text("class Evil {}")
    for path in ("buildSrc/Evil.java", "buildSrc/New.java", "../x.java", "/etc/x.java", "settings.gradle", None):
        for call, more in (("read", {}), ("write", dict(text="x", stamp="force")), ("write", dict(text="x", stamp=None)), ("config_read", {}), ("config_write", dict(tree={}, stamp="force"))):
            assert ask(shared.port, call, dict(path=path, **more), shared.guest)[0] in (400, 500), (call, path)
        assert ask(shared.port, "combine", dict(paths=[path], name="All"), shared.guest)[0] in (400, 500)
    assert (demo / "buildSrc/Evil.java").read_text() == "class Evil {}" and not (demo / "buildSrc/New.java").exists()
    assert ask(shared.port, "create", dict(kind="class", name="A", package="..x"), shared.guest)[0] == 400


def test_guests_do_not_see_where_it_is(shared, demo):
    for call in ("start", "refresh"):
        status, got = ask(shared.port, call, token=shared.guest)
        assert status == 200 and str(demo) not in json.dumps(got) and str(demo.parent) not in json.dumps(got)
    assert ask(shared.port, "start", token=shared.guest)[1]["guest"] == "Noa"
    assert ask(shared.main, "start", token=shared.token)[1]["project"]["root"] == str(demo)


def test_a_guest_makes_a_file_in_a_new_folder(shared, demo):
    status, got = ask(shared.port, "create", dict(kind="enum", name="Side", package="org.firstinspires.ftc.teamcode.shooter"), shared.guest)
    assert status == 200 and (demo / got["path"]).parent.name == "shooter"
    assert ask(shared.port, "blocks", token=shared.guest)[0] == 200   # the window asks for these after a new file


def test_a_guest_has_an_own_theme(shared):
    page = lambda **k: ask(shared.port, "/", method="GET", **k)[1]
    assert b'data-theme="seven" data-guest=""' in page() and b'data-theme="nes" class="dark" data-guest' in page(cookie="a=b; ftclook=nes.1")
    assert b'data-theme="seven"' in page(cookie='ftclook=x".1')


def test_two_people_in_one_file(shared, demo):
    host = lambda call, **a: ask(shared.main, call, a, shared.token)[1]
    guest = lambda call, **a: ask(shared.port, call, a, shared.guest)[1]
    a, b = host("read", path=TELEOP), guest("read", path=TELEOP)
    text = a["text"]
    lines = text.split("\n")
    top, end = "\n".join(lines[:1] + ["// host"] + lines[1:]), text.rstrip()[:-1] + "    int g() { return 1; }\n}\n"
    first, second = host("write", path=TELEOP, text=top, stamp=a["stamp"]), guest("write", path=TELEOP, text=end, stamp=b["stamp"])
    assert "text" not in first and "// host" in second["text"] and "int g()" in second["text"]
    assert (demo / TELEOP).read_text() == second["text"]
    # the guest typed on before the answer came: goes on from what was on that screen
    more = guest("write", path=TELEOP, text=end.replace("return 1", "return 2"), stamp=second["mine"])
    assert "// host" in more["text"] and "return 2" in more["text"] and not more["conflict"]
    # the same line: somebody has to choose
    x, y = (more["text"].replace("return 2", f"return {n}") for n in (3, 4))
    assert not host("write", path=TELEOP, text=x, stamp=more["stamp"])["conflict"]
    assert guest("write", path=TELEOP, text=y, stamp=more["stamp"])["conflict"]
    people = guest("people", path=TELEOP)["people"]
    assert [p["name"] for p in people] == ["Dana", "Noa"] and people[1]["me"]


def test_switching_off_ends_it(shared):
    c = http.client.HTTPConnection("127.0.0.1", shared.port, timeout=5)
    c.request("POST", "/api/refresh", "{}", {"X-Token": shared.guest, "Host": "127.0.0.1"})
    assert c.getresponse().read()
    shared.api_share(False)
    time.sleep(1)
    try:   # the connection that was still open
        c.request("POST", "/api/refresh", "{}", {"X-Token": shared.guest, "Host": "127.0.0.1"})
        assert c.getresponse().status == 403
    except (http.client.HTTPException, OSError):
        pass
    with pytest.raises(OSError):
        ask(shared.port, "refresh", token=shared.guest)
    assert shared.api_people()["people"] == []


def test_merge():
    base = "a\nb\nc\nd\ne\n"
    assert share.merge(base, "A\nb\nc\nd\ne\n", "a\nb\nc\nd\nE\n") == "A\nb\nc\nd\nE\n"
    assert share.merge(base, base, "x") == "x" and share.merge(base, "x", base) == "x" and share.merge(base, "x", "x") == "x"
    assert share.merge(base, "a\nb\nm\nc\nd\ne\n", "a\nb\nt\nc\nd\ne\n") == "a\nb\nt\nm\nc\nd\ne\n"   # both added something there
    assert share.merge(base, "a\nb\nM\nd\ne\n", "a\nb\nT\nd\ne\n") is None
    assert share.merge(base, "a\ne\n", "a\nb\nc\nx\nd\ne\n") is None                                  # added inside what the other one removed
    assert share.merge(base, "a\nB\nc\nd\ne\n", "a\nb\nC\nd\ne\n") == "a\nB\nC\nd\ne\n"


def test_merge_loses_nothing():
    """Random changes on different lines all arrive, whichever way round."""
    r = random.Random(4)
    for _ in range(400):
        base = [r.choice(["}", "", "x"]) + str(n % r.randint(1, 9)) + "\n" for n in range(30)]
        cut = r.randint(5, 25)
        def change(lines, tag):
            out = []
            for n, x in enumerate(lines):
                k = r.random()
                out += [f"{tag}{n}\n"] if k < .1 else [x, f"+{tag}{n}\n"] if k < .2 else [] if k < .3 else [x]
            return out
        top, low = change(base[:cut], "m"), change(base[cut + 1:], "t")
        want = "".join(top + [base[cut]] + low)
        mine, theirs = "".join(top + base[cut:]), "".join(base[:cut + 1] + low)
        got = share.merge("".join(base), mine, theirs), share.merge("".join(base), theirs, mine)
        for g in got:   # None (asking) is allowed when equal lines make it unclear, losing a change is not
            assert g is None or sorted(g.split("\n")) == sorted(want.split("\n"))
        assert got[0] is None or got[0] == want


def said(term):
    end = time.monotonic() + 8
    while term.running and time.monotonic() < end:
        time.sleep(.02)
    return base64.b64decode(term.poll(0)["data"]).decode().replace("\r", "")


@pytest.mark.skipif(os.name == "nt", reason="needs a Unix terminal")
def test_gradle(demo, tmp_path, monkeypatch):
    p = Project(str(demo))
    with pytest.raises(ProjectError, match="no Gradle"):
        terminal.gradle(p, "build", 24, 200)
    (demo / "gradlew").write_text('#!/bin/sh\necho "run $* in $(pwd) sdk $ANDROID_HOME"\n')   # not marked as a program, as after unzipping
    sdk = tmp_path / "my sdk"
    (sdk / "platform-tools").mkdir(parents=True)
    (demo / "local.properties").write_text(f"# x\nsdk.dir={sdk}\n")
    monkeypatch.delenv("ANDROID_HOME", raising=False)
    assert f"run :TeamCode:assembleDebug in {demo} sdk {sdk}" in said(terminal.gradle(p, "build", 24, 300))
    assert "run tasks --all " in said(terminal.gradle(p, "tasks --all", 24, 300))
    for bad in ("", "tasks; ls", "$(ls)", "a & b"):
        with pytest.raises(ProjectError):
            terminal.gradle(p, bad, 24, 80)
    monkeypatch.setenv("PATH", "")
    with pytest.raises(ProjectError, match="adb"):
        terminal.gradle(p, "connect", 24, 80)
    (sdk / "platform-tools/adb").write_text("#!/bin/sh\necho adb $*\n")
    (sdk / "platform-tools/adb").chmod(0o755)
    assert "adb connect 192.168.43.1:5555" in said(terminal.gradle(p, "connect", 24, 80))


def test_gradle_on_windows():
    program, rest = terminal.windows_command(r"C:\my robot\gradlew.bat", ":TeamCode:assembleDebug", "--info")
    assert rest == ' /d /s /c ""C:\\my robot\\gradlew.bat" :TeamCode:assembleDebug --info"'


def test_join_from_the_own_app(shared, tmp_path):
    app, code = App(), shared.shared.code
    at = f"127.0.0.1:{shared.port}"
    for address in (at, f" http://{at}/ "):
        url = app.api_join_friend(address, "Tal", code.lower())["url"]
        assert url.startswith(f"http://{at}/?app=seven.0#")
        assert ask(shared.port, "start", token=url.split("#")[1])[0] == 200
    with pytest.raises(ProjectError, match="right code"):
        app.api_join_friend(at, "Tal", "AAAAAA")
    with pytest.raises(ProjectError, match="Type the code"):
        app.api_join_friend(at, "Tal", " ")
    with pytest.raises(ProjectError, match="does not answer"):
        app.api_join_friend("127.0.0.1:1", "Tal", code)
    for address in ("8.8.8.8", "evil.example", "https://127.0.0.1", "127.0.0.1:99999", "127.0.0.1:8765/x", "a@127.0.0.1", "999.1.1.1", ""):
        with pytest.raises(ProjectError, match="Type the address"):
            app.api_join_friend(address, "Tal", code)
    with pytest.raises(ProjectError, match="no shared project"):   # a normal window of the app, not a shared project
        app.api_join_friend(f"127.0.0.1:{shared.main}", "Tal", code)


def test_guests_have_an_ai_chat_that_asks_the_others(shared, demo, monkeypatch):   # noqa: F811
    from fake_claude import KEY, FakeClaude, text, tool
    from ftcblocks import ai
    import anthropic
    (demo / "buildSrc").mkdir()
    (demo / "buildSrc/Secret.java").write_text("class Secret {}")
    edit = lambda what: tool("edit_file", path=TELEOP, old_text="waitForStart();", new_text=f"waitForStart();\n        {what}();", reason="x")
    fake = FakeClaude([[tool("read_file", path="buildSrc/Secret.java")], [edit("one")], [text("ok")], [edit("two")], [text("done")]])
    monkeypatch.setattr(ai, "account", lambda: "key")
    monkeypatch.setattr(ai.Assistant.__init__, "__defaults__", (lambda: anthropic.Anthropic(api_key=KEY, base_url=fake.url, max_retries=0),))
    g = lambda call, **a: ask(shared.port, call, a, shared.guest)
    h = lambda call, **a: ask(shared.main, call, a, shared.token)[1]

    def until(kind):
        end = time.monotonic() + 10
        while time.monotonic() < end:
            got = g("ai_poll", after=0)[1]["events"]
            if hit := [e for e in got if e["kind"] == kind]:
                return hit[-1]
            time.sleep(.02)
        raise AssertionError(got)

    def question():
        end = time.monotonic() + 10
        while time.monotonic() < end:
            if asks := h("people", path=None)["asks"]:
                return asks[0]
            time.sleep(.02)
        raise AssertionError("nobody was asked")

    try:
        assert g("ai_account")[1] == dict(account="key", host="Dana", allowed=True)
        assert g("ai_send", text="x", path="buildSrc/Secret.java")[0] == 400
        h("working", path=TELEOP, on=True)
        before = (demo / TELEOP).read_text()
        assert g("ai_send", text="Change it", path=TELEOP)[0] == 200
        change = until("change")
        assert "class Secret" not in json.dumps(fake.requests[-1]["messages"])     # only what the guest can see
        assert h("ai_poll")["events"] == []                                           # the host has another chat
        g("ai_answer", change=change["change"], accept=True)
        q = question()
        assert q["who"] == "The AI of Noa" and (demo / TELEOP).read_text() == before
        h("answer_ask", id=q["id"], accept=False)
        assert until("refused")["text"] == "Not allowed by Dana" and (demo / TELEOP).read_text() == before
        while g("ai_poll")[1]["running"]:
            time.sleep(.02)
        g("ai_send", text="Again", path=None)
        end = time.monotonic() + 10
        while until("change")["change"] == change["change"] and time.monotonic() < end:
            time.sleep(.02)
        g("ai_answer", change=until("change")["change"], accept=True, everything=True)
        h("answer_ask", id=question()["id"], accept=True)
        until("saved")
        assert "two();" in (demo / TELEOP).read_text() and "one();" not in (demo / TELEOP).read_text()
        h("settings", guest_ai=False)
        assert not g("ai_account")[1]["account"] and "does not let guests" in g("ai_send", text="x")[1]["error"]
    finally:
        fake.server.shutdown()
