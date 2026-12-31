"""Projects of regular Java, without a robot."""

import subprocess
import urllib.request

import pytest

from ftcblocks import convert, project, server, terminal, testing
from ftcblocks.project import Project, ProjectError
from ftcblocks.server import App, serve
from test_project import DEMO

needs_java = pytest.mark.skipif(not testing.find_java(), reason="needs a JDK")


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(project, "HOME", tmp_path / "home")
    monkeypatch.setattr(server, "HOME", tmp_path / "home")
    return App()


def test_new_project(app, tmp_path):
    got = app.api_new_java(str(tmp_path), "My Game")
    p = got["project"]
    assert p["regular"] and p["java"] == ["src/Main.java"] and p["packages"] == [""] and "teleop" not in p["kinds"]
    assert "package" not in (tmp_path / "My Game/src/Main.java").read_text()
    assert Project(tmp_path / "My Game").regular   # and when it is opened again
    with pytest.raises(ProjectError, match="already exists"):
        app.api_new_java(str(tmp_path), "My Game")
    for bad in ("", "../x", "a/b", "a\\b", ".x", "x."):
        with pytest.raises(ProjectError):
            app.api_new_java(str(tmp_path), bad)


def test_files_with_and_without_a_package(app, tmp_path):
    app.api_new_java(str(tmp_path), "a")
    for kind in project.NEW_JAVA_FILES:
        text = (tmp_path / "a" / app.api_create(kind, "In" + kind, "game.parts")["path"]).read_text()
        assert text.startswith("package game.parts;\n") and not app.api_parse(text)["errors"]
        text = (tmp_path / "a" / app.api_create(kind, "No" + kind)["path"]).read_text()
        assert text.startswith("public ") and not app.api_parse(text)["errors"]
    assert app.project.packages() == ["", "game.parts"]
    with pytest.raises(ProjectError, match="Unknown kind"):
        app.api_create("teleop", "X")


def test_which_projects_are_regular(tmp_path):
    assert not Project(DEMO).regular and not Project(DEMO / "TeamCode").regular
    (tmp_path / "A.java").write_text("class A {}")
    assert Project(tmp_path).regular
    (tmp_path / "B.java").write_text("import com.qualcomm.robotcore.hardware.Servo;\nclass B {}")
    assert not Project(tmp_path).regular


def test_the_menu_has_nothing_of_a_robot(app, tmp_path):
    app.api_settings(rules=True)
    got = app.api_new_java(str(tmp_path), "a")
    shown = {k: v for k, v in got["palette"].items() if v}
    assert got["common"] and not got["blockErrors"] and "common_print" in shown and got["categories"]["rules"][2] == "java"
    assert all(got["categories"][k][2] != "ftc" for k in shown)
    assert not [w for w in ("qualcomm", "gamepad", "hardwareMap", "HardwareMap", "Range.") if w in str(shown)]
    got = app.api_open(str(DEMO))
    assert not got["common"] and got["palette"]["motor"] and "qualcomm" in str(got["palette"]["structure"])


def test_imports_are_only_those_of_java():
    text = "class A { Servo s; Scanner in; }"
    assert convert.missing_imports(text, ftc=False) == ["java.util.Scanner"]


def test_main_class():
    main = "public static void main(String[] args) {}"
    assert testing.main_class(f"class A {{ {main} }}") == "A"
    assert testing.main_class(f"package a.b;\nclass A {{ static class B {{ {main} }} }}") == "a.b.A$B"
    assert testing.main_class("class A { void main(int x) {} }") is None


def run(p, rel, tmp_path, given=""):
    r = subprocess.run(terminal.java_program(p, rel, tmp_path / "out"), cwd=p.root, input=given, capture_output=True, text=True, timeout=60)
    return r.returncode, r.stdout + r.stderr


@needs_java
def test_run(app, tmp_path):
    app.api_new_java(str(tmp_path), "my app")
    p, src = app.project, tmp_path / "my app/src"
    assert "Hello" in run(p, "src/Main.java", tmp_path)[1]
    (src / "tools").mkdir()
    (src / "tools/Twice.java").write_text("package tools;\npublic class Twice { public static int of(int x) { return 2 * x; } }")
    (src / "Broken.java").write_text("class Broken { int x = ; }")   # not used, so it does not matter
    (src / "Main.java").write_text("import java.util.Scanner;\npublic class Main { public static void main(String[] a) { System.out.println(tools.Twice.of(new Scanner(System.in).nextInt())); } }")
    code, out = run(p, "src/tools/Twice.java", tmp_path, "21\n")   # has no main: the only program is used
    assert code == 0 and "42" in out
    (src / "Main.java").write_text("public class Main { public static void main(String[] a) { int x = \"no\"; } }")
    code, out = run(p, "src/Main.java", tmp_path)
    assert code == 1 and "Main.java:1" in out and "does not compile" in out
    assert sorted(x.name for x in (tmp_path / "my app").iterdir()) == ["src"]   # nothing is left in the project


@needs_java
def test_run_says_what_is_missing(app, tmp_path):
    (tmp_path / "p").mkdir()
    (tmp_path / "p/A.java").write_text("class A {}")
    with pytest.raises(ProjectError, match="main"):
        terminal.java_program(Project(tmp_path / "p"), "A.java", tmp_path / "out")
    for n in "BC":
        (tmp_path / f"p/{n}.java").write_text(f"class {n} {{ public static void main(String[] a) {{}} }}")
    with pytest.raises(ProjectError, match="B.java, C.java"):
        terminal.java_program(Project(tmp_path / "p"), "A.java", tmp_path / "out")


@pytest.mark.parametrize("end", [b"\n", b"\r\n"])
def test_other_themes_come_without_the_windows_7_styles(app, tmp_path, monkeypatch, end):
    """Git on Windows ends lines with \\r\\n. The buttons of the dark themes were white because of that."""
    page = (server.WEB / "index.html").read_bytes().replace(b"\r\n", b"\n").replace(b"\n", end)
    (tmp_path / "web").mkdir()
    (tmp_path / "web/index.html").write_bytes(page)
    monkeypatch.setattr(server, "WEB", tmp_path / "web")
    httpd, url = serve(app)
    try:
        for name in server.THEMES:
            app.api_settings(theme=name)
            got = urllib.request.urlopen(url.split("#")[0]).read()
            assert (b"7.css" in got) == (name == "seven") and f"themes/{name}.css".encode() in got
    finally:
        httpd.shutdown()


@pytest.mark.parametrize("first", ["public class A {\n}\n", "// About\npublic class A {\n}\n"])
def test_an_import_above_the_first_line_gets_its_own_line(first):
    reg = convert.Registry(ftc=False)
    top, _ = convert.java_to_blocks(first, reg)
    top["inputs"]["BODY"]["block"].insert(0, dict(type="java_import", fields=dict(NAME="java.util.List")))
    out = convert.blocks_to_java(top, reg)
    assert out.startswith("import java.util.List;\n") and out.endswith(first)


@pytest.mark.parametrize("common", [False, True])
def test_parse_int_is_always_in_the_menu(common):
    app = App()
    app.registry = convert.Registry(common=common)
    text = str(app.api_blocks()["palette"]["text"])
    assert "common_int" in text and "common_double" in text
    java = 'class A { int a = Integer.parseInt("12"); }'
    top, _ = convert.java_to_blocks(java, app.registry)
    assert "common_int" in str(top) and convert.blocks_to_java(top, app.registry) == java
