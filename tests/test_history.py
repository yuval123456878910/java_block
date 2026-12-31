"""Older versions of files, finding in all files, suggestions while typing."""

import pytest
from test_project import CONFIG, TELEOP, demo   # noqa: F401

from ftcblocks import complete, project
from ftcblocks.project import Project, ProjectError
from ftcblocks.server import App


def test_versions_and_restore(demo, monkeypatch):
    p = Project(demo)
    text, st = p.read(TELEOP)
    st = p.write(TELEOP, "class A {}\n", st)
    st = p.write(TELEOP, "class B {}\n", st)                      # soon after: not another one
    assert [p.version(TELEOP, v["id"]) for v in p.versions(TELEOP)] == [text]
    monkeypatch.setattr(project, "OFTEN", 0)
    st = p.write(TELEOP, "class C {}\n", st)
    assert [p.version(TELEOP, v["id"]) for v in p.versions(TELEOP)] == ["class B {}\n", text]   # the same second does not replace one
    p.restore(TELEOP, p.versions(TELEOP)[-1]["id"])
    assert p.read(TELEOP)[0] == text and p.version(TELEOP, p.versions(TELEOP)[0]["id"]) == "class C {}\n"
    for path, id_ in ((TELEOP, "../../x"), (TELEOP, "old/../x"), ("../secret.java", "x")):
        with pytest.raises(ProjectError):
            p.version(path, id_)


def test_what_other_programs_do_is_kept(demo):
    app = App()
    app.api_open(str(demo))
    p, text = app.project, (demo / TELEOP).read_text()
    p.write(TELEOP, text + "// mine\n", p.stamp(TELEOP))
    app.api_refresh()
    n = len(p.versions(TELEOP))
    app.api_refresh()
    assert len(p.versions(TELEOP)) == n
    (demo / TELEOP).write_text("class Ai {}\n")
    app.api_refresh()
    assert p.version(TELEOP, p.versions(TELEOP)[0]["id"]) == text + "// mine\n"
    (demo / TELEOP).unlink()
    got = app.api_versions()
    assert got["deleted"] == [TELEOP]
    app.api_restore(TELEOP, app.api_versions(TELEOP)["versions"][0]["id"])
    assert (demo / TELEOP).read_text() == "class Ai {}\n" and not app.api_versions()["deleted"]
    assert app.api_version(TELEOP, p.versions(TELEOP)[-1]["id"])["diff"]


def test_search(demo):
    p = Project(demo)
    found = p.search("GAMEPAD1")
    assert found and all(f["text"][f["at"]:f["at"] + f["size"]].lower() == "gamepad1" for f in found)
    assert not p.search("GAMEPAD1", True) and not p.search("") and len(p.search("e", most=7)) == 7
    assert CONFIG in {f["path"] for f in p.search("front_left")}
    assert not p.search("a.*b(")                                   # not a pattern


CODE = """package a;
import com.qualcomm.robotcore.hardware.DcMotorEx;
public class Drive extends LinearOpMode {
    private DcMotorEx leftDrive;
    Arm arm = new Arm();
    double[] speeds = {1, 2};
    double half(double x, int times) { return x / 2; }
    public void runOpMode() {
        String name = "left.";
        ElapsedTime timer = new ElapsedTime();
        @
    }
}
"""
ARM = """public class Arm { public static final int TOP = 5; private int secret; public Servo claw; public enum State { UP, DOWN }
    public void moveTo(int place, double speed) {} public Wrist wrist() { return null; } public static Arm get() { return null; } }
class Wrist extends Joint {} class Joint { void turn(double angle) {} }"""


def suggest(typed):
    text = CODE.replace("@", typed + "|", 1)
    at = text.index("|")
    return complete.suggest(text[:at] + text[at + 1:], at, complete.classes(ARM))


def names(typed):
    return [x["show"] for x in suggest(typed)["items"]]


@pytest.mark.parametrize("typed, there", [
    ("leftDrive.setP", "setPower(power)"), ("leftDrive.", "setVelocity(ticksPerSecond)"), ("gamepad1.left_st", "left_stick_y"), ("telemetry.a", "addData(caption, value)"),
    ("arm.", "moveTo(place, speed)"), ("arm.claw.", "setPosition(position)"), ("arm.wrist().", "turn(angle)"), ("Arm.", "TOP"), ("Arm.", "get()"), ("Arm.get().", "claw"),
    ("leftDrive.setMode(DcMotor.RunMode.", "RUN_TO_POSITION"), ("DcMotor.", "RunMode"), ("name.sub", "substring(from, to)"), ("speeds.", "length"), ("Math.ma", "max(a, b)"),
    ("this.", "half(x, times)"), ("double y = ha", "half(x, times)"), ("le", "leftDrive"), ("wai", "waitForStart()"), ("ret", "return"), ("return na", "name"), ("tim", "timer")])
def test_suggestions(typed, there):
    assert there in names(typed)


def test_no_wrong_suggestions():
    assert "secret" not in names("arm.") and "TOP" in names("Arm.") and "claw" not in names("Arm.")
    for typed in ('"leftDrive.', "// leftDrive.", "/* arm.", "double lef", "nothing.", "3."):
        assert names(typed) == [], typed
    x = next(x for x in suggest("Serv")["items"] if x["text"] == "Servo")
    assert x["imports"] == "com.qualcomm.robotcore.hardware.Servo"
    assert all(set(k.split(".")) for k in complete.KNOWN)


def test_suggestions_of_the_project(demo):
    app = App()
    app.api_open(str(demo))
    (demo / TELEOP).with_name("Arm.java").write_text(ARM)
    text = CODE.replace("@", "arm.mo", 1)
    assert [x["show"] for x in app.api_complete(TELEOP, text, text.index("arm.mo") + 6)["items"]] == ["moveTo(place, speed)"]


def test_practice_project(tmp_path):
    p = Project.practice(tmp_path)
    assert not p.regular and p.configs() and not p.java_files() and {d["name"] for d in p.info()["devices"]} >= {"left_drive", "claw"}
    p.configs()[0].write_text("<Robot/>")
    assert Project.practice(tmp_path).configs()[0].read_text() == "<Robot/>"   # made once
