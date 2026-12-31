"""The robot log: the format of the FTC SDK, and a stand-in for adb."""

import json
import os
import time

import pytest
from test_deploy import HUB
from test_project import demo   # noqa: F401

from ftcblocks import convert, robotlog, server
from ftcblocks.deploy import APP

CODE = "/java/org/firstinspires/ftc/teamcode/"
AUTO = "org.firstinspires.ftc.teamcode.EncoderAuto"


def log(text, tag="OpModeManager", at="12-31 10:00:05", tid=77, pid=1234):
    return [f"{at}.123  {pid}  {tid} E {tag}: {x}" for x in text.split("\n")]


CRASH = f"""User code threw an uncaught exception
java.lang.NullPointerException: Attempt to invoke interface method 'void com.qualcomm.robotcore.hardware.DcMotor.setPower(double)' on a null object reference
\tat {AUTO}.drive(EncoderAuto.java:9)
\tat {AUTO}.runOpMode(EncoderAuto.java:19)
\tat com.qualcomm.robotcore.eventloop.opmode.LinearOpMode.internalRunOpMode(LinearOpMode.java:200)"""


def read(*lines, configs=None):
    out = []
    p = robotlog.Parser(out.append, lambda cls, file, line: "T/" + file if "teamcode" in cls and line else None,
                        lambda kind, text, crash: robotlog.explain(kind, text, configs or {}, crash))
    for x in lines:
        p.feed(x)
    p.flush()
    return out


def test_crash_of_an_opmode():
    e, = read(*log(CRASH))
    assert (e["kind"], e["fatal"], e["type"], e["path"], e["line"]) == ("error", True, "NullPointerException", "T/EncoderAuto.java", 9)
    assert "a DcMotor that is still empty" in e["text"] and "LinearOpMode.java:200" in e["raw"]


def test_messages_of_other_threads_in_between():
    a, b = log(CRASH), log("something else\n    at nothing", tid=5, tag="RobotCore")
    e, = read(*[x for pair in zip(a, b * 3) for x in pair])
    assert e["line"] == 9


def test_cause_inside():
    e, = read(*log(f"""User code threw an uncaught exception
java.lang.RuntimeException: wrapped
\tat {AUTO}$1.run(EncoderAuto.java:30)
Caused by: java.lang.ArithmeticException: divide by zero
\tat {AUTO}.half(EncoderAuto.java:12)
\t... 3 more"""))
    assert (e["type"], e["line"], e["text"]) == ("ArithmeticException", 12, "A whole number is divided by 0.")


def test_only_errors_that_concern_the_code():
    assert read(*log("java.io.IOException: no network\n\tat com.qualcomm.X.y(X.java:3)", tag="RobotCore")) == []
    assert read(*log("FATAL EXCEPTION: main\nProcess: com.other.app, PID: 5\njava.lang.RuntimeException: x\n\tat com.other.A.b(A.java:1)", tag="AndroidRuntime")) == []
    e, = read(*log(f"FATAL EXCEPTION: Thread-7\nProcess: {APP}, PID: 1234\njava.lang.RuntimeException: x\n\tat {AUTO}.a(EncoderAuto.java:4)", tag="AndroidRuntime"))
    assert e["fatal"] and e["line"] == 4
    e, = read(*log(f"java.lang.RuntimeException: x\n\tat {AUTO}.a(EncoderAuto.java:4)", tag="System.err"))   # caught, and printed
    assert not e["fatal"]


def test_stuck():
    e, = read(*log(f"""OpMode 'Encoder Auto' stuck in stop(). Restarting robot controller app.
Begin thread dump
thread id=1 tid=1 name="main"
    at android.os.MessageQueue.nativePollOnce(Native Method)
thread id=50 tid=50 name="OpModeThread"
    at {AUTO}.runOpMode(EncoderAuto.java:21)""", tag="RobotCore"))
    assert (e["type"], e["line"]) == ("Stuck", 21) and "while OpMode is active" in e["text"]
    e, = read(*log("OpMode 'A' stuck in loop(). Restarting robot controller app.", tag="RobotCore"))
    assert e["path"] is None


def test_opmodes_and_prints():
    out = read(*log("Attempting to switch to OpMode $Stop$Robot$\nAttempting to switch to OpMode Encoder Auto\nAttempting to switch to OpMode $Stop$Robot$", tag="RobotCore"),
               *log("hello", tag="System.out"), *log("not ours", tag="System.out", pid=9))
    assert [(e["kind"], e["text"]) for e in out] == [("run", "Encoder Auto"), ("stop", "$Stop$Robot$"), ("print", "hello")]


def test_explanations():
    say = lambda kind, text, configs={}: robotlog.explain(kind, text, configs)
    missing = 'Unable to find a hardware device with name "left" and type DcMotor'
    assert "is not in the configuration of the robot" in say("IllegalArgumentException", missing)
    assert "This project has it in comp" in say("IllegalArgumentException", missing, {"left": ["comp"]})
    assert say("ArrayIndexOutOfBoundsException", "length=3; index=5").startswith("Item number 5 of a list does not exist. It has 3 items")
    assert "number 1 " in say("IndexOutOfBoundsException", "Index: 1, Size: 1") and "has 1 item," in say("IndexOutOfBoundsException", "Index: 1, Size: 1")
    assert "number 2 " in say("IndexOutOfBoundsException", "Index 2 out of bounds for length 2")
    assert "something that is still empty" in say("NullPointerException", "")
    assert say("MyError", "own words") == "own words" and say("MyError", "") == "The code stopped with MyError."


def test_lines_that_moved():
    old = "a\nb\nc\nd"
    assert robotlog.moved(old, old, 3) == (3, True)
    assert robotlog.moved(old, "new\na\nb\nc\nd", 3) == (4, True)
    assert robotlog.moved(old, "a\nb\nC\nd", 3) == (3, False)
    assert robotlog.moved(old, "a\nb", 4)[0] == 2 and robotlog.moved(old, "", 1) == (1, False)


def test_way_to_the_block():
    text = "class A {\n    void m() {\n        // hi\n        if (x) {\n            a();\n            b(\n                1);\n        }\n    }\n}\n"
    registry = convert.Registry()

    def at(line):
        b = convert.java_to_blocks(text, registry)[0]
        for name, n in convert.locate(text, line, registry):
            b = b["inputs"][name]["block"][n]
        return convert.blocks_to_java(b, registry) if b["type"] == "java_file" else b["type"], json.dumps(b.get("fields", {}))

    assert '"m"' in at(2)[1] and "comment" in at(3)[0] and "if" in at(4)[0] and at(8)[0] == at(4)[0]
    assert '"a"' in at(5)[1] and '"b"' in at(6)[1] and at(6) == at(7)
    assert convert.locate("class {", 1, registry) is None and convert.locate(text, 99, registry) is None
    assert "lines" not in json.dumps(convert.java_to_blocks(text, registry)[0])


ADB = """#!/bin/sh
cd {t}
echo "$*" >> calls
case "$*" in
  "devices -l") echo "List of devices attached"; cat devices;;
  *"pm path"*) echo package:/x.apk;;
  *"dumpsys package"*) cat installed;;
  *"shell date"*) echo "12-31 09:00:00";;
  *"shell pidof"*) echo 1234;;
  *"echo ok"*) echo ok;;
  *logcat*) exec tail -n +1 -f log;;
esac
exit 0
"""


@pytest.fixture
def robot(demo, tmp_path, monkeypatch):   # noqa: F811
    if os.name == "nt":
        pytest.skip("needs a Unix shell")
    t = tmp_path / "robot"
    (t / "sdk/platform-tools").mkdir(parents=True)
    f = t / "sdk/platform-tools/adb"
    f.write_text(ADB.format(t=t))
    f.chmod(0o755)
    (demo / "local.properties").write_text(f"sdk.dir={t}/sdk\n")
    for name, text in dict(devices="", log="", calls="", installed="    lastUpdateTime=2026-12-31 08:00:00\n").items():
        (t / name).write_text(text)
    monkeypatch.setattr(server, "HOME", tmp_path / "home")
    app = server.App()
    app.api_open(str(demo))
    app.dir = t
    yield app
    app.api_log_stop()


def wait(app, ok, after=0):
    end, got = time.monotonic() + 15, {}
    while time.monotonic() < end:
        got = app.api_log_poll(after, got.get("known", ""))
        if ok(got):
            return got
    raise AssertionError(got)


def add(app, lines):
    with open(app.dir / "log", "a") as f:
        f.write("".join(x + "\n" for x in lines))


def test_reads_from_the_robot(robot):
    path = next(p for p in robot.project.texts() if p.endswith(".java"))
    cls = "org.firstinspires.ftc.teamcode." + path.split("/")[-1][:-5]
    crash = CRASH.replace(AUTO, cls).replace("EncoderAuto", cls.split(".")[-1])
    add(robot, log(crash, at="12-31 07:00:00"))
    robot.api_log_start()
    assert wait(robot, lambda g: g["state"] == "looking")["running"]
    (robot.dir / "devices").write_text(HUB)
    got = wait(robot, lambda g: g["events"])
    assert got["robot"] == "Control Hub v1 0" and got["events"][0]["old"] and got["events"][0]["before"] and got["events"][0]["path"] == path
    add(robot, log(crash))
    got = wait(robot, lambda g: g["events"], got["next"])
    assert not got["events"][0]["old"] and not got["events"][0]["before"] and got["events"][0]["line"] == 9

    assert robot.api_log_place(path, 9)["same"] is None   # not put there with this program
    text = robot.project.texts()[path]
    sent = robot._sent()
    sent.parent.mkdir(parents=True)
    sent.write_text(json.dumps(dict(installed="2026-12-31 08:00:00", files={path: text})))
    assert robot.api_log_place(path, 9)["same"] is True
    robot.project.path(path).write_text("// one more\n" + text)
    got = robot.api_log_place(path, 9)
    assert (got["line"], got["same"]) == (10, True)
    sent.write_text(json.dumps(dict(installed="2026-12-30 08:00:00", files={path: text})))   # Android Studio put another version there
    assert robot.api_log_place(path, 9)["same"] is None

    robot.api_log_stop()
    assert not robot.api_log_poll()["running"]


def test_an_error_in_a_busy_log(robot):
    (robot.dir / "devices").write_text(HUB)
    robot.api_log_start()
    wait(robot, lambda g: g["state"] == "connected")
    add(robot, log(CRASH))
    for _ in range(40):   # never a pause
        add(robot, log("busy", tag="LynxModule", tid=3))
        time.sleep(.05)
        if robot.log.events:
            break
    assert robot.log.events and robot.log.events[0]["line"] == 9


def test_after_the_connection_broke(robot):
    (robot.dir / "devices").write_text(HUB)
    add(robot, log(CRASH))
    robot.api_log_start()
    got = wait(robot, lambda g: g["events"])
    robot.log._kill()
    wait(robot, lambda g: g["state"] == "looking")
    wait(robot, lambda g: g["state"] == "connected")
    time.sleep(1)
    assert robot.api_log_poll(0)["next"] == got["next"]   # the same lines are not told again


def test_a_guest_cannot_read_it():
    from ftcblocks import share
    assert not any(x.startswith("log_") for x in share.GUEST)
