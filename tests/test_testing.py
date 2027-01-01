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


RULES = """class A {
    enum Side { LEFT, RIGHT }
    int same(int a) {
        IntUnaryOperator ensure = returned -> {
            if (returned < 5) return returned;
            throw new IllegalStateException("same() may not return " + returned);
        };
        return ensure.applyAsInt(a);
    }
    double power(double p) {
        DoubleUnaryOperator ensure = returned -> {
            if (returned >= -1 && returned <= 1) return returned;
            throw new IllegalStateException("power() may not return " + returned);
        };
        return ensure.applyAsDouble(Range.clip(p, -1.0, 1.0));
    }
    double drive() {
        DoubleUnaryOperator ensure = returned -> {
            if (returned <= 1) return returned;
            throw new IllegalStateException("drive() may not return " + returned);
        };
        return ensure.applyAsDouble(gamepad1.left_bumper ? gamepad1.right_trigger * 2 : gamepad1.right_trigger);
    }
    double share(double a, int b) { return 10 / b + a; }
    int turn(Side s, boolean fast) { return s == Side.LEFT && fast ? 1 / 0 : 1; }
    int spin(int a) { while (a == 6) { } return a; }
    int part(String s) { return s.charAt(0); }
    int arm(DcMotor m) { return 1; }
    int plain(long a) { return 1; }
}
"""
RULE_CASES = [
    ("A.same(int)", [""], "", "bad", "stops with a = 5: same() may not return 5"), ("A.same(int)", ["0 to 4"], "", "ok", "keeps its rule for 5 inputs"),
    ("A.same(int)", ["0..5"], "", "bad", "a = 5"), ("A.same(int)", ["3"], "", "ok", "1 input"), ("A.power(double)", [""], "", "ok", "keeps its rule for 1"),
    ("A.drive()", [], "", "bad", "gamepad1.left_bumper = true"), ("A.drive()", [], "gamepad1.left_bumper = false", "ok", "keeps its rule"),
    ("A.share(double, int)", ["", ""], "", "bad", "b = 0: ArithmeticException"), ("A.share(double, int)", ["", "1 to 9"], "", "ok", "does not stop"),
    ("A.turn(Side, boolean)", ["", ""], "", "bad", "s = LEFT, fast = true"), ("A.spin(int)", [""], "", "bad", "does not come to an end with a = 6"),
    ("A.part(String)", [""], "", "bad", 's = ""'), ("A.arm(DcMotor)", [""], "", "error", "Fill in “m”"), ("A.same(int)", ["0.5 to 2"], "", "error", "whole numbers"),
    ("A.plain(long)", ["5 to 1"], "", "ok", "for 5 inputs"), ("A.same(int)", ["0 to 4"], "foo()", "error", "“Set first”"),
]


@needs_java
def test_a_rule_is_tested_with_many_inputs():
    head = "import com.qualcomm.robotcore.util.Range;\nimport java.util.function.*;\n"
    assert {f["name"]: f["rule"] for f in testing.functions(RULES)}["power"] == "returned >= -1 && returned <= 1"
    got = testing.run([t(f, a, check="rule", first=first) for f, a, first, _, _ in RULE_CASES], {"Bot.java": head + RULES})
    assert not [(c, g) for c, g in zip(RULE_CASES, got) if g["state"] != c[3] or c[4] not in g["got"] + g["message"]]


def t(function, args=(), want="", check="is", first=""):
    return dict(file="Bot.java", function=function, args=list(args), want=want, check=check, first=first)


def test_the_functions_that_can_be_tested():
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
    (t("Bot.height()", want="0"), "ok", "returns 0"),   # a motor that does not move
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
    assert [f["id"] for f in app.api_tests(TELEOP, text)["functions"]] == ["MecanumTeleOp.moveLift(double)", "MecanumTeleOp.twice(int)"]
    app.api_save_tests([test, dict(nonsense=1)])
    assert json.loads((demo / "ftc-tests.json").read_text()) == dict(tests=[test]) and app.api_tests(TELEOP, text)["tests"] == [test]
    assert app.api_run_tests([test], TELEOP, text)["results"][0]["state"] == "ok"        # the text in the editor
    assert app.api_run_tests([test], None, None)["results"][0]["state"] == "error"       # the file does not have it yet
    assert app.api_run_tests([dict(test, file="../x.java")], None, None)["results"][0]["state"] == "error"
    (demo / "ftc-tests.json").write_text("{oops")
    with pytest.raises(ProjectError):
        app.api_tests(TELEOP, text)


DOES = """import com.qualcomm.robotcore.hardware.DcMotor;
import com.qualcomm.robotcore.hardware.DcMotorSimple;
import com.qualcomm.robotcore.hardware.IMU;
import com.qualcomm.robotcore.hardware.Servo;

public class Bot {
    private DcMotor left, right;
    private Servo claw;
    private IMU imu;
    private double speed = 0.2;
    private int other = 7;

    void drive(double power) {
        left.setDirection(DcMotorSimple.Direction.REVERSE);
        left.setPower(power * speed);
        right.setPower(power);
        telemetry.addData("Power", "%.2f", power);
        telemetry.update();
        sleep(60000);
    }
    void faster() { speed += 0.1; }
    void open() { claw.setPosition(3); }
    void fail(int a) { speed = 1 / a; }
    void turn() { imu.resetYaw(); }
    void free(int a) { speed = a; }
    public void runOpMode() { }
}
"""


def look(function, args=(), result="", want="", check="is", first=""):
    return dict(t(function, args, want, check, first), result=result)


DONE = [
    (look("Bot.drive(double)", ["0.5"], check="runs"), "ok", "works without an error"),
    (look("Bot.drive(double)", ["0.5"], "left.getPower()", "0.1"), "ok", "gives 0.1"),
    (look("Bot.drive(double)", ["0.5"], "right.getPower()", "1"), "bad", "gives 0.5"),
    (look("Bot.drive(double)", ["0.5"], "left.getDirection()", "DcMotorSimple.Direction.REVERSE"), "ok", "REVERSE"),
    (look("Bot.faster()", result="speed", want="0.3"), "ok", "gives 0.3"), (look("Bot.faster()", result="speed", want="1", first="speed = 0.9"), "ok", ""),
    (look("Bot.faster()", result="speed", want="0.2", check="more"), "ok", ""), (look("Bot.faster()", result="other", want="7"), "ok", ""),
    (look("Bot.open()", result="claw.getPosition()", want="1"), "ok", "gives 1.0"),   # as on the robot, not more than 1
    (look("Bot.fail(int)", ["0"], check="runs"), "bad", "ArithmeticException"), (look("Bot.fail(int)", ["0"], check="stops"), "ok", ""),
    (look("Bot.free(int)", ["", ], check="rule"), "ok", "does not stop"), (look("Bot.fail(int)", [""], check="rule"), "bad", "a = 0"),
    (look("Bot.faster()", want="1"), "error", "Fill in what to look at"), (look("Bot.faster()", result="nothing", want="1"), "error", "“Then look at”"),
    (look("Bot.turn()", check="runs"), "error", "cannot run without the robot: it uses IMU"),
]


@needs_java
def test_functions_that_only_do_something():
    assert "Bot.runOpMode()" not in {f["id"] for f in testing.functions(DOES)}
    got = testing.run([c[0] for c in DONE], {"Bot.java": DOES})
    assert not [(c[0]["function"], c[1:], g) for c, g in zip(DONE, got) if g["state"] != c[1] or c[2] not in g["got"] + g["message"]]


def test_what_to_look_at_is_saved_only_if_there_is_something():
    old = t("Bot.ticks(double)", ["1"], "1")
    assert testing.clean([old, dict(old, result="speed"), dict(old, check="runs")]) == [old, dict(old, result="speed"), dict(old, check="runs")]


SELF = """import com.qualcomm.robotcore.hardware.DcMotor;

public class Bot {
    private DcMotor left;
    int add(int a, int b) { return a - b; }
    double third() { return 0.1 + 0.2; }
    String hi(String n) { return "שלום " + n; }
    char letter() { return 'a'; }
    void drive(double p) { left.setPower(p); }
    void boom() { throw new IllegalArgumentException("no"); }

    void good() {
        assert add(5, 3) == 2;
        assert (third() == 0.3) : "x";
        assert hi("a") == "שלום a" && letter() == 'a';
        assert letter() == 97;
        assert hi("a") != null;
    }
    void wrong() { assert add(2, 3) == 5; }
    void both() { assert add(2, 3) == add(5, 0) : "look \\"here\\""; }
    void less() { assert add(5, 3) > 7; }
    void plain() { assert hi("a").isEmpty(); }
    void motor() { drive(0.5); assert left.getPower() == 0.5; }
    void swallow() { try { assert false; } catch (Exception e) { } }
    void empty() { add(1, 2); }
    boolean yes() { return add(1, 1) == 0; }
    boolean no() { return false; }
    void stop() { boom(); assert true; }
    void input(int a) { assert a == 1; }
}
"""
SELVES = [("good()", "ok", "did 6 checks"), ("wrong()", "bad", "add(2, 3) has to be 5, but it is -1"), ("both()", "bad", 'but it is -1 and add(5, 0) is 5 (look "here")'),
          ("less()", "bad", "add(5, 3) > 7 is not true: add(5, 3) is 2"), ("plain()", "bad", 'hi("a").isEmpty() is not true'), ("motor()", "ok", "1 check"),
          ("swallow()", "bad", "false is not true"), ("empty()", "error", "checks nothing"), ("yes()", "ok", "returns true"), ("no()", "bad", "returns false"),
          ("stop()", "bad", "IllegalArgumentException"), ("input(int)", "error", "has no inputs")]


@needs_java
def test_a_function_can_be_the_test():
    found = {f["name"] for f in testing.functions(SELF) if f["checks"]}
    assert found == {"good", "wrong", "both", "less", "plain", "motor", "swallow", "stop"}   # not input(): a test has no inputs
    tests = [t("Bot." + f, ["1"] if "int" in f else [], check="test") for f, _, _ in SELVES]
    assert testing.clean(tests) == tests
    got = testing.run(tests, {"Bot.java": SELF})
    assert not [(c, g) for c, g in zip(SELVES, got) if g["state"] != c[1] or c[2] not in g["got"] + g["message"]]
