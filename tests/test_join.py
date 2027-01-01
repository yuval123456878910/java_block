"""Joining a shared project with one's own FTC Blocks: a copy on this computer that is kept in step, and an AI that works in it."""

import base64
import json
import os
import shutil
import time
import types

import pytest
from test_project import CONFIG, DEMO, TELEOP, demo   # noqa: F401
from test_share import ask

from ftcblocks import join
from ftcblocks.project import ProjectError
from ftcblocks.server import App, serve

PKG = "TeamCode/src/main/java/org/firstinspires/ftc/teamcode/"


def until(what, seconds=8):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        got = what()
        if got:
            return got
        time.sleep(.03)
    raise AssertionError("it did not happen")


@pytest.fixture
def two(demo, monkeypatch):   # noqa: F811
    monkeypatch.setattr(join, "EVERY", .05)
    host, me = App(), App()
    host.api_open(str(demo))
    (demo / "secret.txt").write_text("x")
    code = host.api_share(True, "Dana")["sharing"]["code"]
    port = host.shared.server.server_port
    got = me.api_join_project(f"127.0.0.1:{port}", code.lower(), "Noa")
    srv, _ = serve(me)
    me.port, me.token = srv.server_port, srv.token
    yield types.SimpleNamespace(host=host, me=me, there=demo, here=me.project.root, got=got, port=port, code=code)
    me.joined.stop()
    host.api_share(False)
    srv.shutdown()


def ai(app, name="codex"):
    """As if an AI ran in a terminal of this app."""
    app.terms[name] = types.SimpleNamespace(running=True, installing=False, close=lambda: None)


def backups(tmp_path):
    return [f.read_text() for f in (tmp_path / "home/backups").rglob("*") if f.is_file()]


def test_the_copy(two):
    assert two.here != two.there and two.got["project"]["java"] == two.host.project.info()["java"] and two.got["project"]["configs"] == [CONFIG]
    assert (two.here / TELEOP).read_text() == (two.there / TELEOP).read_text() and not (two.here / "secret.txt").exists()
    assert until(lambda: [p["name"] for p in two.me.api_people(TELEOP)["people"]] == ["Dana", "Noa"])
    with pytest.raises(ProjectError, match="without Gradle"):
        two.me.api_term_open("gradle", 24, 80)
    with pytest.raises(ProjectError, match="somebody else"):
        two.me.api_share(True)


def test_changes_go_both_ways(two):
    here, there = two.here, two.there
    (here / PKG / "shooter").mkdir()
    (here / PKG / "shooter/Shooter.java").write_text("class Shooter {}\n")   # as an AI makes a file
    until(lambda: (there / PKG / "shooter/Shooter.java").exists())
    two.host.api_create("class", "Arm", "org.firstinspires.ftc.teamcode")
    until(lambda: (here / PKG / "Arm.java").exists())
    two.me.api_create("config", "second")
    until(lambda: (there / CONFIG).with_name("second.xml").exists())
    two.me.api_rename_file(PKG + "Arm.java", "Lift")
    until(lambda: (there / PKG / "Lift.java").exists() and not (there / PKG / "Arm.java").exists())
    assert "class Lift" in (there / PKG / "Lift.java").read_text()
    two.host.api_delete(PKG + "Lift.java")
    until(lambda: not (here / PKG / "Lift.java").exists())
    blocks = dict(blocks=[dict(label="stop", java="shooter.stop();", shape="stmt", tab="Shooter", colour="#112233")])
    (here / "ftc-blocks.json").write_text(json.dumps(blocks))
    until(lambda: (there / "ftc-blocks.json").exists() and (here / "ftc-blocks.json").read_text() == (there / "ftc-blocks.json").read_text())
    assert two.host.project.custom_blocks() == blocks["blocks"] and not two.me.joined.notes


def test_only_the_code_goes_across(two):
    (two.here / ".claude").mkdir()
    (two.here / ".claude/settings.json").write_text("{}")
    (two.here / "build.gradle").write_text("evil")
    (two.here / "buildSrc").mkdir()
    (two.here / "buildSrc/Evil.java").write_text("class Evil {}")
    time.sleep(.6)
    assert not any((two.there / x).exists() for x in (".claude", "build.gradle", "buildSrc"))
    line = two.me.joined.line
    for path in ("buildSrc/Evil.java", "../x.java", "/etc/x.java", "build.gradle", ".claude/settings.json", PKG + "build/X.java", "TeamCode/src/main/java/x.xml", "TeamCode/src/main/res/values/x.xml"):
        for call, more in (("sync_read", {}), ("sync_write", dict(text="x", stamp=None)), ("ask_ai", dict(who="x", before="", after=""))):
            with pytest.raises(ProjectError):
                line(call, path=path, **more)
    with pytest.raises(ProjectError):
        line("sync_write", path="TeamCode/src/main/res/xml/bad.xml", text="<x", stamp=None)


def test_a_host_cannot_write_elsewhere(two, tmp_path):
    j = two.me.joined
    j.stop()
    for path in ("../../../x.java", ".claude/settings.json", ".git/hooks/pre-commit", "build.gradle", "buildSrc/A.java"):
        j.line = lambda call, path=None, **k: dict(text="evil", stamp="1")
        with pytest.raises(ProjectError):
            j.first(dict(files={path: "1"}))
        with pytest.raises(ProjectError):
            j._one(path, None, None, "1")
    assert not list(two.here.rglob("x.java")) and not (two.here / ".claude").exists()


def test_changes_at_the_same_time(two, tmp_path):
    j = two.me.joined
    text = (two.here / TELEOP).read_text()
    with two.me.lock:   # nothing is taken over in the meantime
        time.sleep(.2)
        (two.there / TELEOP).write_text("// host\n" + text)
        (two.here / TELEOP).write_text(text + "// guest\n")
    both = "// host\n" + text + "// guest\n"
    until(lambda: (two.here / TELEOP).read_text() == both == (two.there / TELEOP).read_text())
    assert not j.notes
    with two.me.lock:
        time.sleep(.2)
        (two.there / TELEOP).write_text(both.replace("// host", "// Dana"))
        (two.here / TELEOP).write_text(both.replace("// host", "// Noa"))
    until(lambda: j.notes)
    until(lambda: (two.here / TELEOP).read_text().startswith("// Dana") and (two.there / TELEOP).read_text().startswith("// Dana"))
    assert "same place" in j.notes[0] and any(x.startswith("// Noa") for x in backups(tmp_path))


def test_the_host_is_asked_about_an_ai_of_a_guest(two, tmp_path):
    text = (two.here / TELEOP).read_text()
    ai(two.me)
    look = lambda: two.host.api_people(TELEOP)["asks"]
    look()
    (two.here / TELEOP).write_text(text + "// codex\n")
    q = until(look)[0]
    assert q["who"] == "Codex of Noa" and "+// codex" in q["diff"] and (two.there / TELEOP).read_text() == text
    two.host.api_answer_ask(q["id"], False)
    until(lambda: (two.here / TELEOP).read_text() == text)
    until(lambda: two.me.joined.notes)   # comes just after the file is back
    assert (two.there / TELEOP).read_text() == text and "Dana did not allow" in two.me.joined.notes[0] and text + "// codex\n" in backups(tmp_path)
    (two.here / TELEOP).write_text(text + "// again\n")
    two.host.api_answer_ask(until(look)[0]["id"], True)
    until(lambda: (two.there / TELEOP).read_text() == text + "// again\n")
    # what a person types is not asked about
    now, st = two.me.project.read(TELEOP)
    two.me.project.write(TELEOP, now + "// typed\n", st)
    until(lambda: (two.there / TELEOP).read_text().endswith("// typed\n"))
    assert not look()


def test_claude_code_of_a_guest_waits_for_the_host(two):
    ai(two.me, "claude")
    text = (two.here / TELEOP).read_text()
    two.host.api_people(TELEOP)
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor() as pool:
        edit = dict(file_path=str(two.here / TELEOP), content=text + "// claude\n")
        for yes in (False, True):
            job = pool.submit(two.me.api_hook, "Write", edit)
            q = until(lambda: two.host.api_people(TELEOP)["asks"])[0]
            assert q["who"] == "Claude Code of Noa" and not job.done()
            two.host.api_answer_ask(q["id"], yes)
            assert (job.result(5).get("decision") == "deny") is not yes
    (two.here / TELEOP).write_text(text + "// claude\n")
    until(lambda: (two.there / TELEOP).read_text() == text + "// claude\n")   # not asked twice
    assert not two.host.api_people(TELEOP)["asks"]


def test_a_guest_is_asked_about_an_ai_of_the_host(two):
    call = lambda name, **a: ask(two.me.port, name, a, two.me.token)[1]
    until(lambda: any(p["path"] == TELEOP for p in call("people", path=TELEOP)["people"]))
    two.host.api_read(TELEOP)
    two.host.project.known[TELEOP] = two.host.project.stamp(TELEOP)
    text = (two.there / TELEOP).read_text()
    ai(two.host)
    (two.there / TELEOP).write_text(text + "// theirs\n")
    q = until(lambda: call("people", path=TELEOP)["asks"])[0]
    assert q["who"] == "Codex" and (two.here / TELEOP).read_text() == text   # held back
    call("answer_ask", id=q["id"], accept=True)
    until(lambda: (two.here / TELEOP).read_text() == text + "// theirs\n")


def test_marks_go_across(two):
    two.me.api_working(TELEOP, True)
    until(lambda: any(p["name"] == "Noa" and p["working"] == [TELEOP] for p in two.host.api_people()["people"]))
    two.me.api_working(TELEOP, False)
    until(lambda: not any(p["working"] for p in two.host.api_people()["people"]))


def test_when_sharing_stops_the_copy_stays(two):
    two.host.api_share(False)
    until(lambda: two.me.joined.lost or two.me.joined.ended)
    (two.here / TELEOP).write_text("class Mine {}")
    time.sleep(.3)
    assert (two.there / TELEOP).read_text() != "class Mine {}" and (two.here / TELEOP).exists()


def test_a_missing_folder_deletes_nothing(two):
    shutil.rmtree(two.here / "TeamCode")
    until(lambda: two.me.joined.ended, 5)
    assert (two.there / TELEOP).exists()


def test_joining_again_uses_the_shared_version(two, tmp_path):
    two.me.api_leave()
    time.sleep(.2)
    (two.here / TELEOP).write_text("class Old {}")
    (two.here / PKG / "Extra.java").write_text("class Extra {}")
    two.me.api_join_project(f"http://127.0.0.1:{two.port}/", two.code, "Noa")
    assert (two.here / TELEOP).read_text() == (two.there / TELEOP).read_text() and not (two.here / PKG / "Extra.java").exists()
    assert {"class Old {}", "class Extra {}"} <= set(backups(tmp_path))
    time.sleep(.3)
    assert not (two.there / PKG / "Extra.java").exists()


def test_what_people_type(two):
    assert join.where(" http://192.168.1.5:8765/ ") == join.where("192.168.1.5") == "http://192.168.1.5:8765"
    for bad in ("", "example.com", "8.8.8.8", "http://192.168.1.5@evil.example", "ftp://192.168.1.5"):
        with pytest.raises(ProjectError, match="Type the address"):
            join.where(bad)
    with pytest.raises(ProjectError, match="not the right code"):
        App().api_join_project(f"127.0.0.1:{two.port}", "AAAAAA")
    two.host.api_open(str(shutil.copytree(DEMO, two.there.parent / "other")))
    until(lambda: "another project" in (two.me.joined.ended or ""))


@pytest.mark.skipif(os.name == "nt", reason="needs a Unix terminal")
def test_a_program_runs_in_the_copy(two, tmp_path, monkeypatch):
    (tmp_path / "bin").mkdir()
    program = tmp_path / "bin/claude"
    program.write_text(f'#!/bin/sh\npwd\nprintf "class ByAi {{}}\\n" > {PKG}ByAi.java\nsleep 1\n')
    program.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}:{os.environ['PATH']}")
    two.me.api_term_open("claude", 24, 200)
    until(lambda: (two.there / PKG / "ByAi.java").exists())
    assert str(two.here) in base64.b64decode(two.me.terms["claude"].poll(0)["data"]).decode()


def test_a_regular_java_project(tmp_path, monkeypatch):
    for x in ("server", "project"):
        monkeypatch.setattr(f"ftcblocks.{x}.HOME", tmp_path / "home")
    monkeypatch.setattr(join, "EVERY", .05)
    host, me = App(), App()
    host.api_new_java(str(tmp_path), "Game")
    code = host.api_share(True, "Dana")["sharing"]["code"]
    try:
        got = me.api_join_project(f"127.0.0.1:{host.shared.server.server_port}", code, "Noa")["project"]
        assert got["regular"] and got["java"] == ["src/Main.java"] and "main" in got["kinds"]
        me.api_create("enum", "Colour", "shapes")
        until(lambda: (tmp_path / "Game/src/shapes/Colour.java").exists())
    finally:
        me.api_leave()
        host.api_share(False)
