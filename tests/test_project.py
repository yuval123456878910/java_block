import json
import shutil
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from ftcblocks import config, project
from ftcblocks.project import Project, ProjectError
from ftcblocks.server import THEMES, WEB, App, serve

DEMO = Path(__file__).parent.parent / "examples/DemoRobot"
TELEOP = "TeamCode/src/main/java/org/firstinspires/ftc/teamcode/MecanumTeleOp.java"
CONFIG = "TeamCode/src/main/res/xml/demo_robot.xml"


@pytest.fixture
def demo(tmp_path, monkeypatch):
    monkeypatch.setattr(project, "HOME", tmp_path / "home")
    monkeypatch.setattr("ftcblocks.server.HOME", tmp_path / "home")
    return Path(shutil.copytree(DEMO, tmp_path / "demo"))


def test_open_from_any_folder_inside(demo):
    for sub in ("", "TeamCode", "TeamCode/src/main/java/org"):
        info = Project(demo / sub).info()
        assert info["root"] == str(demo) and TELEOP in info["java"] and info["configs"] == [CONFIG]


def test_write_detects_changes_and_keeps_a_backup(demo, tmp_path):
    p = Project(demo)
    text, stamp = p.read(TELEOP)
    new = p.write(TELEOP, text + "// a\n", stamp)
    assert new and p.write(TELEOP, "lost", stamp) is None
    assert (demo / TELEOP).read_text() == text + "// a\n"
    assert [b.read_text() for b in (tmp_path / "home/backups").rglob("*.java")] == [text]


def test_windows_line_endings_survive(demo):
    f = demo / TELEOP
    f.write_bytes(b"\xef\xbb\xbfclass A {\r\n}\r\n")
    p = Project(demo)
    text, stamp = p.read(TELEOP)
    assert text == "class A {\n}\n"
    p.write(TELEOP, "class B {\n}\n", stamp)
    assert f.read_bytes() == b"\xef\xbb\xbfclass B {\r\n}\r\n"


@pytest.mark.parametrize("rel", ["../x.java", "/etc/passwd", "TeamCode/../../x.java", "settings.gradle"])
def test_paths_stay_in_the_project(demo, rel):
    with pytest.raises(ProjectError):
        Project(demo).path(rel)


def test_create(demo):
    p = Project(demo)
    for kind in project.NEW_FILES:
        rel = p.create(kind, "New" + kind, "org.firstinspires.ftc.teamcode.sub")
        assert App().api_parse((demo / rel).read_text())["block"]
    with pytest.raises(ProjectError):
        p.create("teleop", "Newteleop", "org.firstinspires.ftc.teamcode.sub")
    with pytest.raises(ProjectError):
        p.create("teleop", "../Evil", "a")
    assert config.problems(config.loads((demo / p.create("config", "second", "")).read_text())) == []


def test_config_round_trip_and_checks(demo):
    text = (demo / CONFIG).read_text()
    tree = config.loads(text)
    assert config.dumps(tree) == text and config.problems(tree) == []
    odd = '<Robot type="FirstInspires-FTC"><!-- hi --><Future a="1 &amp; 2"><Thing name="t"/></Future></Robot>'
    assert config.loads(config.dumps(config.loads(odd))) == config.loads(odd)
    hub = tree["kids"][0]["kids"][0]
    hub["kids"][1]["attrs"].update(name="front_left", port="0")
    hub["kids"][2]["attrs"]["port"] = "9"
    assert len(config.problems(tree)) == 3
    with pytest.raises(config.ConfigError):
        config.loads("<calibrations/>")


def test_custom_blocks(demo):
    app = App()
    app.api_open(str(demo))
    mine = dict(label="spin at %speed", java="shooter.spin($speed);", shape="stmt", tab="Shooter", colour="#112233", slots={})
    got = app.api_save_custom([mine])
    assert "custom:Shooter" in got["palette"]
    b = app.api_parse("class A { void m() { shooter.spin(3); } }")["block"]
    assert '"my_' in json.dumps(b)
    assert Project(demo).custom_blocks() == [mine]
    for bad in ("shooter.spin($speed)", "a(); b();", "if (", ""):
        with pytest.raises(ValueError):
            try:
                app.api_save_custom([dict(mine, java=bad)])
            except ProjectError as e:
                raise ValueError from e


def test_server_refuses_strangers(demo):
    srv, url = serve(App())
    base, token = url.split("/#")

    def post(headers):
        req = urllib.request.Request(base + "/api/start", b"{}", headers)
        try:
            return urllib.request.urlopen(req, timeout=10).status
        except urllib.error.HTTPError as e:
            return e.code

    assert post({"X-Token": token}) == 200
    assert post({}) == 403
    assert post({"X-Token": token, "Host": "evil.example"}) == 403
    with pytest.raises(urllib.error.HTTPError):
        urllib.request.urlopen(base + "/../server.py", timeout=10)
    srv.shutdown()


def test_themes_and_sizes_are_remembered(tmp_path, monkeypatch):
    monkeypatch.setattr("ftcblocks.server.HOME", tmp_path)
    srv, url = serve(App())
    page = lambda: urllib.request.urlopen(url.split("#")[0], timeout=10).read()
    assert b'<html data-theme="seven" lang' in page() and b"7.css" in page()
    App().api_settings(dark=True)
    App().api_settings(sizes={"side": 300, "text": 14.5, "evil": 3, "java": "x", "ai": True})
    assert App().settings == dict(dark=True, stay=False, rules=False, common=False, guest_ai=True, theme="seven", code="", menu="", sizes={"side": 300, "text": 14.5})
    assert b'<html data-theme="seven" class="dark" lang' in page()
    for name in THEMES:
        App().api_settings(theme=name)
        got = page().decode()
        links = [x.split('"')[0] for x in got.split('<link rel="stylesheet" href="')[1:]]
        assert f'data-theme="{name}"' in got and links[-1] == f"themes/{name}.css" and ("vendor/7css/7.css" in links) == (name == "seven")
        assert all((WEB / x).is_file() for x in links)
    App().api_settings(theme="dracula")
    assert b'data-theme="dracula" data-code="dracula" class="dark"' in page()
    App().api_settings(theme="modern", code="tokyo", menu="monokai")
    assert b'data-theme="modern" data-code="tokyo" data-menu="monokai" class="dark"' in page()
    App().api_settings(code='"><script>', menu="seven")
    assert b"data-code" not in page() and b"data-menu" not in page()
    App().api_settings(theme='"><script>', dark=False)
    assert App().settings["theme"] == "seven" and App().settings["sizes"]["side"] == 300
    App().api_settings(stay=True)
    assert App().settings["stay"] is True and App().settings["sizes"]["side"] == 300 and App().api_start()["stay"] is True
    for bad in ("[broken", "[]", '{"theme": [], "sizes": 3}'):
        (tmp_path / "settings.json").write_text(bad)
        assert b'<html data-theme="seven" lang' in page()
    srv.shutdown()


def test_delete(demo, tmp_path):
    p = Project(demo)
    text = (demo / TELEOP).read_bytes()
    p.delete(TELEOP)
    assert not (demo / TELEOP).exists() and TELEOP not in p.info()["java"]
    assert [f.read_bytes() for f in (tmp_path / "home/backups").rglob("*MecanumTeleOp.java")] == [text]
    p.delete(CONFIG)
    assert p.info()["configs"] == []
    other = demo / "TeamCode/src/main/AndroidManifest.xml"
    other.write_text("<manifest/>")
    for rel in ("TeamCode/src/main/AndroidManifest.xml", "../x.java", TELEOP):
        with pytest.raises(ProjectError):
            p.delete(rel)
    assert other.exists()


def test_hardware_names_in_code(demo):
    p = Project(demo)
    f = demo / TELEOP
    f.with_name("Arm.java").write_text('class Arm { void f() { a = hardwareMap.get( DcMotorEx.class,\n "arm 1"); b = hardwareMap.servo.get("wrist"); } }')
    got = [(h["type"], h["name"]) for h in p.hardware() if h["file"].endswith("Arm.java")]
    assert got == [("DcMotorEx", "arm 1"), ("Servo", "wrist")]
    assert ("DcMotor", "front_left") in [(h["type"], h["name"]) for h in p.hardware()]
    f.with_name("Arm.java").unlink()
    assert not any(h["name"] == "wrist" for h in p.hardware())


def test_rename_and_copy_files(demo, tmp_path):
    p = Project(demo)
    d = TELEOP.rsplit("/", 1)[0]
    crlf = (demo / TELEOP).read_bytes().replace(b"\n", b"\r\n")
    (demo / TELEOP).write_bytes(crlf)
    assert p.copy_file(TELEOP, "Drive2") == f"{d}/Drive2.java"
    assert b'@TeleOp(name = "Mecanum TeleOp (Drive2)", group = "Demo")' in (demo / d / "Drive2.java").read_bytes()
    assert b"public class Drive2 extends" in (demo / d / "Drive2.java").read_bytes() and (demo / TELEOP).read_bytes() == crlf
    assert p.rename_file(TELEOP, "Drive") == {TELEOP: f"{d}/Drive.java"}
    assert (demo / d / "Drive.java").read_bytes() == crlf.replace(b"MecanumTeleOp", b"Drive") and not (demo / TELEOP).exists()
    assert list((tmp_path / "home/backups").rglob("*MecanumTeleOp.java"))
    for rel, new in ((f"{d}/Drive.java", "Drive2"), (f"{d}/Drive.java", "a/b"), (CONFIG, "Big"), ("../x.java", "y")):
        with pytest.raises((ProjectError, ValueError)):
            p.rename_file(rel, new)
    assert p.rename_file(CONFIG, "robot")[CONFIG].endswith("/robot.xml") and len(p.info()["configs"]) == 1


def test_scan_and_import_configs(demo, tmp_path):
    p, box = Project(demo), tmp_path / "stuff"
    text = (demo / CONFIG).read_text()
    for rel, data in {"Old Robot 2024.xml": text.replace("claw", "grabber"), "a/b/2nd.xml": text.replace("claw", "x"), "a/copy.xml": text.replace("claw", "x"),
                      "mine.xml": text, "a/layout.xml": "<LinearLayout/>", "a/broken.xml": "<Robot", "a/build/skip.xml": text.replace("claw", "y"),
                      ".git/skip.xml": text.replace("claw", "z")}.items():
        (box / rel).parent.mkdir(parents=True, exist_ok=True)
        (box / rel).write_text(data)
    (box / "a/latin.xml").write_bytes(b"<Robot>\xff</Robot>")
    app = App()
    app.api_open(str(demo))
    got = app.api_scan_configs(str(box))
    assert got["whole"] and [(c["name"], c["folder"], c["copies"], c["mine"]) for c in got["configs"]] == [
        ("mine", ".", 1, "demo_robot.xml"), ("Old Robot 2024", ".", 1, None), ("copy", "a", 2, None)]
    assert "grabber" in got["configs"][1]["devices"]
    added = app.api_import_configs([c["path"] for c in got["configs"]] + [str(box / "a/b/2nd.xml")])["added"]
    assert [a.rsplit("/", 1)[1] for a in added] == ["mine.xml", "old_robot_2024.xml", "copy.xml", "robot_2nd.xml"]
    (box / "mine.xml").write_text(text.replace("claw", "other"))
    assert p.import_configs([str(box / "mine.xml")])[0].endswith("/mine_2.xml") and p.import_configs([str(box / "mine.xml")])[0].endswith("/mine_2.xml")
    n = len(p.configs())
    with pytest.raises(ProjectError):
        p.import_configs([str(box / "Old Robot 2024.xml").replace("Old", "No"), str(box / "a/copy.xml")])
    for bad in ("", str(box / "nowhere")):
        with pytest.raises(ProjectError):
            app.api_scan_configs(bad)
    assert len(p.configs()) == n
    assert project.scan_configs(str(box), seconds=-1) == ([], False)
