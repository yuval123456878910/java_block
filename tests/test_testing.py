"""Tests that the user makes for their own functions."""

import json
import time

import pytest
from test_project import TELEOP, demo   # noqa: F401

from ftcblocks import testing
from ftcblocks.project import ProjectError
from ftcblocks.server import App

needs_java = pytest.mark.skipif(not testing.find_java(), reason="needs Java")

JAVA = """package org.firstinspires.ftc.teamcode;

import com.qualcomm.robotcore.eventloop.opmode.LinearOpMode;
import com.qualcomm.robotcore.eventloop.opmode.TeleOp;
import com.qualcomm.robotcore.hardware.DcMotor;
import com.qualcomm.robotcore.util.Range;
import java.util.List;
import java.util.ArrayList;
import java.util.function.IntUnaryOperator;

@TeleOp(name = "x")
public class Bot extends LinearOpMode {
    static final double TICKS = 100.0;
    enum State { IDLE, RUN }
    private DcMotor lift;
    private int count = 3;

    @Override
    public void runOpMode() { lift = hardwareMap.get(DcMotor.class, "lift"); }

    private int ticks(double cm) { return (int) (cm * TICKS); }
    int both(double cm) { return ticks(cm) * 2 + this.count; }
    double limited(double p) { return Range.clip(p, -1.0, 1.0); }
    double third(double x) { return x / 3; }
    @Deprecated
    boolean allowed() { return !gamepad1.left_bumper && gamepad1.right_trigger > 0.5; }
    State next(State s) { return s == State.IDLE ? Bot.State.RUN : State.IDLE; }
    int checked(int a) {
        IntUnaryOperator ensure = returned -> {
            if (returned < 5) return returned;
            throw new IllegalStateException("checked() may not return " + returned);
        };
        return ensure.applyAsInt(a);
    }
    int divide(int a, int b) { return a / b; }
    int forever(int a) { while (a > 0) { } return a; }
    int again(int a) { return again(a + 1); }
    int quit() { System.exit(3); return 1; }
    String hello(String n) { System.out.println("@@0\\tok\\treturns\\tx"); return "שלום " + n; }
    double[] pair(double a) { return new double[] {a, a * 2}; }
    List<String> names() { List<String> l = new ArrayList<>(); l.add("a"); return l; }
    int height() { return lift.getCurrentPosition(); }
    int over(int a) { return a; }
    int over(double a) { return 100; }
    static class Arm { int up(int a) { return a + helper(); } int helper() { return Limits.TOP; } }
}

class Limits { static final int TOP = 40; }
"""


def t(function, args=(), want="", check="is", first=""):
    return dict(file="Bot.java", function=function, args=list(args), want=want, check=check, first=first)


def test_only_functions_that_return_something():
    got = {f["id"]: f for f in testing.functions(JAVA)}
    assert "Bot.runOpMode()" not in got and got["Bot.divide(int, int)"]["params"] == [["int", "a"], ["int", "b"]]
    assert {"Bot.over(int)", "Bot.over(double)", "Bot.Arm.up(int)"} <= set(got)


CASES = [
    (t("Bot.ticks(double)", ["2.5"], "250"), "ok", "returns 250"), (t("Bot.ticks(double)", ["2.5"], "251"), "bad", "returns 250"),
    (t("Bot.both(double)", ["1"], "203"), "ok", ""), (t("Bot.limited(double)", ["7"], "1"), "ok", "returns 1.0"),
    (t("Bot.third(double)", ["1"], "0.3333333333"), "ok", ""), (t("Bot.third(double)", ["1"], "0.33"), "bad", ""),
    (t("Bot.allowed()", want="false"), "ok", ""), (t("Bot.allowed()", want="true", first="gamepad1.right_trigger = 1"), "ok", ""),
    (t("Bot.allowed()", want="true", first="gamepad1.right_trigger = 1; gamepad1.left_bumper = true;"), "bad", "returns false"),
    (t("Bot.next(State)", ["State.IDLE"], "State.RUN"), "ok", ""),
    (t("Bot.checked(int)", ["3"], "3"), "ok", ""), (t("Bot.checked(int)", ["7"], "7"), "bad", "stops: checked() may not return 7"),
    (t("Bot.checked(int)", ["7"], check="stops"), "ok", ""), (t("Bot.checked(int)", ["3"], check="stops"), "bad", "returns 3"),
    (t("Bot.divide(int, int)", ["7", "2"], "3"), "ok", ""), (t("Bot.divide(int, int)", ["7", "0"], "0"), "bad", "ArithmeticException"),
    (t("Bot.divide(int, int)", ["7", "2"], "2.5", "more"), "ok", ""), (t("Bot.divide(int, int)", ["7", "2"], "3", "less"), "bad", ""),
    (t("Bot.forever(int)", ["1"], "1"), "bad", "does not come to an end"), (t("Bot.again(int)", ["1"], "1"), "bad", "calls itself"),
    (t("Bot.quit()", want="1"), "error", "ended the whole program"), (t("Bot.hello(String)", ['"דן"'], '"שלום דן"'), "ok", "שלום דן"),
    (t("Bot.pair(double)", ["1.5"], "{1.5, 3}"), "ok", "[1.5, 3.0]"), (t("Bot.names()", want='java.util.Arrays.asList("a")'), "ok", ""),
    (t("Bot.height()", want="1"), "error", "cannot run without the robot: it uses DcMotor"),
    (t("Bot.over(int)", ["4"], "4"), "ok", ""), (t("Bot.over(double)", ["4"], "100"), "ok", ""), (t("Bot.Arm.up(int)", ["2"], "42"), "ok", ""),
    (t("Bot.ticks(double)", ['"two"'], "1"), "error", "Java does not accept an input"), (t("Bot.ticks(double)", ["1"], "abc"), "error", "the expected result"),
    (t("Bot.ticks(double)", ["1"], "1", first="foo()"), "error", "“Set first”"), (t("Bot.ticks(double)", [""], "1"), "error", "Fill in every input"),
    (t("Bot.gone()", want="1"), "error", "not in the file"), (t("Bot.ticks(double)", ["1"]), "error", "expected result"),
    (t("Bot.names()", want="1", check="more"), "error", "returns a number"),
]


@needs_java
def test_real_java_gives_the_answers():
    start = time.monotonic()
    got = testing.run([c[0] for c in CASES], {"Bot.java": JAVA})
    wrong = [(c[0]["function"], c[0]["args"], c[1:], g) for c, g in zip(CASES, got) if g["state"] != c[1] or c[2] not in g["got"] + g["message"]]
    assert not wrong
    assert time.monotonic() - start < 40


def test_without_java_it_says_so(monkeypatch):
    monkeypatch.setattr(testing, "find_java", lambda: None)
    assert "need Java" in testing.run([t("Bot.quit()", want="1")], {"Bot.java": JAVA})[0]["message"]


@needs_java
def test_saved_in_the_project_and_run_on_unsaved_code(demo):
    app = App()
    with pytest.raises(ProjectError):
        app.api_tests(TELEOP, "")
    app.api_open(str(demo))
    text = (demo / TELEOP).read_text().rstrip()[:-1] + "    int twice(int a) { return a * 2; }\n}\n"
    test = dict(file=TELEOP, function="MecanumTeleOp.twice(int)", args=["4"], first="", check="is", want="8")
    assert [f["id"] for f in app.api_tests(TELEOP, text)["functions"]] == ["MecanumTeleOp.twice(int)"]
    app.api_save_tests([test, dict(nonsense=1)])
    assert json.loads((demo / "ftc-tests.json").read_text()) == dict(tests=[test]) and app.api_tests(TELEOP, text)["tests"] == [test]
    assert app.api_run_tests([test], TELEOP, text)["results"][0]["state"] == "ok"        # the text in the editor
    assert app.api_run_tests([test], None, None)["results"][0]["state"] == "error"       # the file does not have it yet
    assert app.api_run_tests([dict(test, file="../x.java")], None, None)["results"][0]["state"] == "error"
    (demo / "ftc-tests.json").write_text("{oops")
    with pytest.raises(ProjectError):
        app.api_tests(TELEOP, text)
