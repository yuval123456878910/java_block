"""Folders, and moving files: what the person who shares a project and a guest can do with the files."""


import pytest
from test_join import PKG, two, until   # noqa: F401
from test_project import CONFIG, TELEOP, demo   # noqa: F401
from test_share import ask, shared   # noqa: F401

from ftcblocks import refactor
from ftcblocks.project import Project, ProjectError
from ftcblocks.server import App

TEAM = "org.firstinspires.ftc.teamcode"


@pytest.fixture(params=["host", "guest"])
def who(shared, request):   # noqa: F811
    """Calls the app as the person who shares the project, and as a guest."""
    port, token = (shared.main, shared.token) if request.param == "host" else (shared.port, shared.guest)
    return lambda call, **a: ask(port, call, a, token)


def test_host_and_guest_can_do_everything_with_files(who, demo):   # noqa: F811
    def good(call, **a):
        status, got = who(call, **a)
        assert status == 200, got
        return got

    for kind in ("teleop", "iterative", "auto", "hardware", "class", "interface", "enum"):
        got = good("create", kind=kind, name="My" + kind, package=TEAM)
        assert (demo / got["path"]).is_file() and got["path"] in got["project"]["java"]
        assert good("read", path=got["path"])["block"]
    assert good("create", kind="config", name="second")["path"] in good("refresh")["configs"]
    got = good("new_folder", package=TEAM + ".shooter")
    assert got["path"] == PKG + "shooter" and got["project"]["folders"] == [PKG + "shooter"] and TEAM + ".shooter" in got["project"]["packages"]
    path = good("create", kind="class", name="Wheel", package=TEAM + ".shooter")["path"]
    assert good("refresh")["folders"] == []
    path = good("rename_file", path=path, new="Disc")["moved"][path]
    assert good("copy_file", path=path, new="Disc2")["path"] == PKG + "shooter/Disc2.java"
    assert good("move_file", path=path, package=TEAM + ".parts")["moved"] == {path: PKG + "parts/Disc.java"}
    assert f"package {TEAM}.parts;" in (demo / PKG / "parts/Disc.java").read_text()
    assert good("rename_folder", path=PKG + "parts", new="pieces")["moved"] == {PKG + "parts/Disc.java": PKG + "pieces/Disc.java"}
    assert good("delete_folder", path=PKG + "pieces")["deleted"] == [PKG + "pieces/Disc.java"]
    assert not (demo / PKG / "pieces").exists() and PKG + "pieces/Disc.java" in good("versions")["deleted"]
    good("delete", path=PKG + "shooter/Disc2.java")
    assert good("refresh")["folders"] == [PKG + "shooter"]


def test_only_folders_with_java_of_the_project(who, demo, tmp_path):   # noqa: F811
    (demo / "buildSrc").mkdir()
    (demo / "buildSrc/Evil.java").write_text("class Evil {}")
    (demo / PKG / "build").mkdir()
    (tmp_path / "outside").mkdir()
    (tmp_path / "outside/Mine.java").write_text("class Mine {}")
    (demo / PKG / "link").symlink_to(tmp_path / "outside")
    top = "TeamCode/src/main/java"
    before = sorted(str(p) for p in tmp_path.rglob("*") if "home" not in p.parts)
    for path in ("", ".", "..", "/", str(tmp_path / "outside"), "buildSrc", "TeamCode", "TeamCode/src/main/res/xml", top, top + "/org", top + "/../res", PKG + "../../../../../../../buildSrc",
                 PKG[:-1], PKG + "build", PKG + "link", PKG + "nothing", TELEOP, None):
        assert who("delete_folder", path=path)[0] == 400, path
        assert who("rename_folder", path=path, new="other")[0] == 400, path
    for package in ("..x", "a/b", "/etc", "", "a..b", TEAM + ".build", TEAM + ".link", TEAM + ".link.deep", TEAM + ".new", "a b"):
        assert who("new_folder", package=package)[0] == 400, package
        assert who("move_file", path=TELEOP, package=package)[0] == 400, package
        assert who("create", kind="class", name="A", package=package)[0] == 400, package
    for path in ("buildSrc/Evil.java", "../outside/Mine.java", PKG + "link/Mine.java", CONFIG, "settings.gradle"):
        assert who("move_file", path=path, package=TEAM + ".sub")[0] == 400, path
    assert who("create", kind="class", name="int", package=TEAM)[0] == 400
    assert sorted(str(p) for p in tmp_path.rglob("*") if "home" not in p.parts) == before


def test_a_folder_with_other_files_stays(demo):   # noqa: F811
    p = Project(demo)
    p.create("class", "A", TEAM + ".sub.deep")
    (demo / PKG / "sub/notes.txt").write_text("mine")
    assert p.delete_folder(PKG + "sub") == ([PKG + "sub/deep/A.java"], False)
    assert (demo / PKG / "sub/notes.txt").read_text() == "mine" and not (demo / PKG / "sub/deep").exists()
    p.create("class", "B", TEAM + ".sub")
    p.rename_folder(PKG + "sub", "other")   # what else is in it goes along
    assert (demo / PKG / "other/notes.txt").exists() and not (demo / PKG / "sub").exists()
    with pytest.raises(ProjectError, match="already exists"):
        p.new_folder(TEAM + ".other")
    p.new_folder(TEAM + ".empty")
    for bad in ("other", "a.b", "", "..", "class"):
        with pytest.raises(ProjectError):
            p.rename_folder(PKG + "empty", bad)
    with pytest.raises(ProjectError, match="already"):
        p.move_file(PKG + "other/B.java", TEAM + ".other")


def test_move_keeps_every_use_working():
    files = {"Arm": "package a;\n\npublic class Arm {\n    Claw claw = new Claw(); // Claw\n    int id = R.raw.x;\n}\n",
             "Claw": "package a;\n\npublic class Claw { }\n",
             "Same": "package a;\n\nclass Same extends Arm { String s = \"a.Arm\"; }\n",
             "Named": "package b;\n\nimport a.Arm;\nimport static a.Arm.make;\n\nclass Named { Arm x; a.Arm y = a.Arm.make(); a.Claw z; }\n",
             "Star": "package b;\n\nimport a.*;\n\nclass Star { Arm x; Claw y; }\n",
             "Other": "package c;\n\nimport lib.Arm;\n\nclass Other { Arm x; }\n",
             "Variable": "package a;\n\nclass Variable { int f(int Arm) { return Arm; } }\n"}
    out = refactor.move(files, {"Arm": "a.parts"}, [("a", "R")])
    assert out["Arm"] == "package a.parts;\n\nimport a.Claw;\nimport a.R;\n\npublic class Arm {\n    Claw claw = new Claw(); // Claw\n    int id = R.raw.x;\n}\n"
    assert out["Same"] == "package a;\n\nimport a.parts.Arm;\n\nclass Same extends Arm { String s = \"a.Arm\"; }\n"
    assert out["Named"] == "package b;\n\nimport a.parts.Arm;\nimport static a.parts.Arm.make;\n\nclass Named { Arm x; a.parts.Arm y = a.parts.Arm.make(); a.Claw z; }\n"
    assert out["Star"] == "package b;\n\nimport a.parts.Arm;\nimport a.*;\n\nclass Star { Arm x; Claw y; }\n"
    assert set(out) == {"Arm", "Same", "Named", "Star"}
    # the whole package: nothing is left to import from the old one
    out = refactor.move(files, {k: "z" for k in ("Arm", "Claw", "Same", "Variable")})
    assert out["Star"] == "package b;\n\nimport z.*;\n\nclass Star { Arm x; Claw y; }\n"
    assert out["Same"] == files["Same"].replace("package a;", "package z;") and "import" not in out["Arm"]


def test_move_without_a_package():
    files = {"Main": "// hi\npublic class Main { Shape s; }\n", "Shape": "public class Shape { }\n"}
    out = refactor.move(files, {"Shape": "shapes"})
    assert out == {"Main": "import shapes.Shape;\n\n// hi\npublic class Main { Shape s; }\n", "Shape": "package shapes;\n\npublic class Shape { }\n"}
    back = refactor.move({**files, **out}, {"Shape": ""})
    assert back == files   # without the import, because Java cannot import from no package


def test_a_class_without_a_package_cannot_be_used_from_one():
    files = {"Main": "public class Main { Shape s; }\n", "Shape": "public class Shape { }\n"}
    with pytest.raises(refactor.RenameError, match="no folder"):
        refactor.move(files, {"Main": "game"})
    assert set(refactor.move(files, {"Main": "game", "Shape": "game"})) == {"Main", "Shape"}
    with pytest.raises(refactor.RenameError, match="Broken has an error on line 1"):
        refactor.move({**files, "Broken": "class Broken { Shape s; "}, {"Shape": "x"})


def test_empty_folders_of_a_loose_folder(tmp_path, monkeypatch):
    monkeypatch.setattr("ftcblocks.project.HOME", tmp_path / "home")
    (tmp_path / "loose/photos").mkdir(parents=True)
    (tmp_path / "loose/A.java").write_text("class A {}")
    p = Project(tmp_path / "loose")
    assert p.info()["folders"] == []
    p.new_folder("shapes")
    assert p.info()["folders"] == ["shapes"] and p.packages() == ["", "shapes"]
    p.move_file("A.java", "shapes")
    assert p.info()["java"] == ["shapes/A.java"] and p.info()["folders"] == []


def test_others_follow_a_moved_file(shared, demo):   # noqa: F811
    host = lambda call, **a: ask(shared.main, call, a, shared.token)[1]
    guest = lambda call, **a: ask(shared.port, call, a, shared.guest)[1]
    path = host("create", kind="class", name="Arm", package=TEAM)["path"]
    got = guest("read", path=path)
    guest("working", path=path, on=True)
    first = host("move_file", path=path, package=TEAM + ".parts")["moved"][path]
    new = host("rename_file", path=first, new="Lift")["moved"][first]
    assert guest("stamp", path=path)["moved"] == new and guest("people", path=new)["working"] == [new]
    # the guest typed something before seeing that
    text = got["text"].replace("}", "    int x;\n}")
    assert guest("write", path=path, text=text, stamp=got["stamp"])["moved"] == new
    done = guest("write", path=new, text=text, stamp=got["stamp"])
    assert not done["conflict"] and "int x;" in done["text"] and "class Lift" in done["text"] and not (demo / path).exists()
    host("delete", path=new)
    assert guest("stamp", path=path) == dict(stamp=None, moved=None, held=False)


def test_folders_with_a_copy(two):   # noqa: F811
    two.me.api_new_folder(TEAM + ".shooter")
    two.me.api_create("class", "Wheel", TEAM + ".shooter")
    until(lambda: (two.there / PKG / "shooter/Wheel.java").exists())
    two.me.api_rename_folder(PKG + "shooter", "launcher")
    until(lambda: (two.there / PKG / "launcher/Wheel.java").exists() and not (two.there / PKG / "shooter").exists())
    two.host.api_move_file(PKG + "launcher/Wheel.java", TEAM)
    until(lambda: (two.here / PKG / "Wheel.java").exists() and not (two.here / PKG / "launcher").exists())
    two.host.api_delete(PKG + "Wheel.java")
    until(lambda: not (two.here / PKG / "Wheel.java").exists())
    assert (two.here / PKG).is_dir() and not two.me.joined.notes




def test_older_versions_after_folders_change(demo):
    app = App()
    app.api_open(str(demo))
    path = app.api_create("class", "Arm", "org.firstinspires.ftc.teamcode.parts")["path"]
    text = (demo / path).read_text()
    app.api_delete_folder(path.rsplit("/", 1)[0])
    assert not (demo / path).parent.exists() and path in app.api_versions()["deleted"]
    app.api_restore(path, app.api_versions(path)["versions"][0]["id"])
    assert (demo / path).read_text() == text
    new = app.api_rename_folder(path.rsplit("/", 1)[0], "robot")["moved"][path]
    assert app.api_versions(path)["versions"] and (demo / new).exists()


def test_places_of_functions_follow_the_file(demo):
    """Where functions lie that were moved out of their class."""
    app = App()
    app.api_open(str(demo))
    path = app.api_create("class", "Arm", "org.firstinspires.ftc.teamcode")["path"]
    place = [dict(key="/up/Arm", n=0, of=1, x=400, y=-20)]
    app.api_apart(path, place)
    assert app.api_read(path)["apart"] == place and app.api_read(TELEOP)["apart"] == []
    new = app.api_move_file(path, "org.firstinspires.ftc.teamcode.parts")["moved"][path]
    again = App()
    again.api_open(str(demo))
    assert again.api_read(new)["apart"] == place
    again.api_apart(new, [])
    assert again.api_read(new)["apart"] == []
    with pytest.raises((KeyError, ValueError)):
        again.api_apart(new, [dict(key="x", n="no", of=1, x=1, y=1)])
