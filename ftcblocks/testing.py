"""Tests for the user's own functions, run with real Java on this computer.

A robot program does not run without the robot, but a function that only calculates does. So the function, and what it uses
from its own file, is copied into a small class of its own and called there. The user's files are never changed.
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from .convert import parse

CHECKS = ("is", "more", "less", "runs", "stops", "rule", "test")   # test: the function is a test itself, with “check that” blocks (assert). rule: tries many inputs; none may break the ensure rule of the function or stop it
LIMIT = 2   # seconds for one test
_WHOLE = {"int": "int", "long": "long", "short": "short", "byte": "byte", "Integer": "int", "Long": "long"}
_REAL = {"double": "double", "float": "float", "Double": "double", "Float": "float"}
_RANGE = re.compile(r"(-?\d+(?:\.\d+)?)\s*(?:to|\.\.)\s*(-?\d+(?:\.\d+)?)\Z")
_RULE = re.compile(r"\bensure = returned -> \{\s*if \((.*?)\) return returned;", re.S)
_PAD_FIELDS = ("a b x y dpad_up dpad_down dpad_left dpad_right left_bumper right_bumper left_stick_button right_stick_button start back "
               "left_stick_x left_stick_y right_stick_x right_stick_y left_trigger right_trigger").split()
_PAD_SAME = dict(cross="a", circle="b", square="x", triangle="y", options="start", share="back")   # two names for one button

# The parts of the FTC SDK that work without a robot.
_PAD = ("boolean a, b, x, y, cross, circle, square, triangle, dpad_up, dpad_down, dpad_left, dpad_right, left_bumper, right_bumper, "
        "left_stick_button, right_stick_button, start, back, guide, options, share, touchpad;\n"
        "    public float left_stick_x, left_stick_y, right_stick_x, right_stick_y, left_trigger, right_trigger;")
SDK = {
    "com.qualcomm.robotcore.hardware.Gamepad": f"public class Gamepad {{\n    public {_PAD}\n}}\n",
    "com.qualcomm.robotcore.util.Range": "public class Range {\n" + "".join(
        f"    public static {t} clip({t} n, {t} min, {t} max) {{ return n < min ? min : n > max ? max : n; }}\n" for t in ("double", "float", "int", "short", "byte")) +
    "    public static double scale(double n, double x1, double x2, double y1, double y2) {\n"
    "        double a = (y1 - y2) / (x1 - x2), b = y1 - x1 * (y1 - y2) / (x1 - x2);\n        return a * n + b;\n    }\n}\n",
    # These only remember what was set, so that a test can look at it. Nothing moves.
    "com.qualcomm.robotcore.hardware.DcMotorSimple": """public class DcMotorSimple {
    public enum Direction { FORWARD, REVERSE; public Direction inverted() { return this == FORWARD ? REVERSE : FORWARD; } }
    private double power; private Direction direction = Direction.FORWARD;
    public void setPower(double p) { power = Math.max(-1, Math.min(1, p)); }
    public double getPower() { return power; }
    public void setDirection(Direction d) { direction = d; }
    public Direction getDirection() { return direction; }
}
""",
    "com.qualcomm.robotcore.hardware.DcMotor": """public class DcMotor extends DcMotorSimple {
    public enum RunMode { RUN_WITHOUT_ENCODER, RUN_USING_ENCODER, RUN_TO_POSITION, STOP_AND_RESET_ENCODER }
    public enum ZeroPowerBehavior { UNKNOWN, BRAKE, FLOAT }
    private RunMode mode = RunMode.RUN_WITHOUT_ENCODER; private ZeroPowerBehavior zero = ZeroPowerBehavior.BRAKE; private int target;
    public void setMode(RunMode m) { mode = m; }
    public RunMode getMode() { return mode; }
    public void setZeroPowerBehavior(ZeroPowerBehavior z) { zero = z; }
    public ZeroPowerBehavior getZeroPowerBehavior() { return zero; }
    public void setTargetPosition(int t) { target = t; }
    public int getTargetPosition() { return target; }
    public int getCurrentPosition() { return 0; }
    public boolean isBusy() { return false; }
}
""",
    "com.qualcomm.robotcore.hardware.DcMotorEx": """public class DcMotorEx extends DcMotor {
    private double velocity;
    public void setVelocity(double v) { velocity = v; }
    public double getVelocity() { return velocity; }
}
""",
    "com.qualcomm.robotcore.hardware.CRServo": "public class CRServo extends DcMotorSimple {\n}\n",
    "com.qualcomm.robotcore.hardware.Servo": """public class Servo {
    public enum Direction { FORWARD, REVERSE }
    private double position; private Direction direction = Direction.FORWARD;
    public void setPosition(double p) { position = Math.max(0, Math.min(1, p)); }
    public double getPosition() { return position; }
    public void setDirection(Direction d) { direction = d; }
    public Direction getDirection() { return direction; }
    public void scaleRange(double min, double max) { }
}
""",
    "org.firstinspires.ftc.robotcore.external.Telemetry": """public class Telemetry {
    public Telemetry addData(String name, Object value) { return this; }
    public Telemetry addData(String name, String format, Object... values) { return this; }
    public Telemetry addLine(String text) { return this; }
    public Telemetry addLine() { return this; }
    public boolean update() { return true; }
    public void clear() { }
    public void clearAll() { }
    public void setAutoClear(boolean on) { }
    public void speak(String text) { }
}
""",
}
_DEVICES = ("DcMotor", "DcMotorEx", "DcMotorSimple", "CRServo", "Servo")


def find_java():
    """The folder with javac and java, or None. Android Studio brings its own."""
    exe = ".exe" if os.name == "nt" else ""
    places = [Path(os.environ["JAVA_HOME"]) / "bin"] if os.environ.get("JAVA_HOME") else []
    on_path = shutil.which("javac")
    if on_path and on_path != "/usr/bin/javac" or on_path and os.uname().sysname != "Darwin":   # on a Mac that one only offers to install Java
        places.append(Path(on_path).parent)
    home = Path.home()
    roots = [Path(os.environ[k]) for k in ("ProgramFiles", "ProgramW6432", "LOCALAPPDATA") if os.environ.get(k)]
    for r in roots:
        places += [d / j / "bin" for d in [*r.glob("Android/Android Studio*"), *r.glob("Programs/Android Studio*")] for j in ("jbr", "jre")]
        places += [d / "bin" for v in ("Java", "Eclipse Adoptium", "Microsoft") for d in r.glob(v + "/*")]
    for base in ("/Applications", home / "Applications"):
        places += [d / "Contents" / j / "Contents/Home/bin" for d in Path(base).glob("Android Studio*.app") for j in ("jbr", "jre")]
    places += [d / j / "bin" for d in (Path("/opt/android-studio"), home / "android-studio", Path("/usr/local/android-studio")) for j in ("jbr", "jre")]
    places += [d / "bin" for d in [*Path("/usr/lib/jvm").glob("*"), *(home / ".jdks").glob("*")]]
    return next((p for p in places if (p / f"javac{exe}").is_file() and (p / f"java{exe}").is_file()), None)


# ------------------------------------------------------------------ what can be tested

def _text(n):
    return n.text.decode()


def _body(cls):
    return cls.child_by_field_name("body")


def _classes(root):
    """Every class of the file: (name with the classes around it, node)."""
    out = []

    def walk(n, outer):
        for c in n.named_children:
            if c.type in ("class_declaration", "enum_declaration", "interface_declaration"):
                name = outer + _text(c.child_by_field_name("name"))
                if c.type == "class_declaration":
                    out.append((name, c))
                walk(_body(c), name + ".")
    walk(root, "")
    return out


def main_class(text):
    """The class whose main method starts the program, as java wants its name (package.Outer$Inner), or None."""
    root = parse(text).root_node
    package = next((_text(n)[7:-1].strip() + "." for n in root.named_children if n.type == "package_declaration"), "")
    for name, cls in _classes(root):
        for m in _body(cls).named_children:
            if m.type == "method_declaration" and _text(m.child_by_field_name("name")) == "main" and re.match(r"[^({]*\bstatic\b[^({]*\bvoid\s+main\s*\(\s*(?:final\s+)?String\b", _text(m)):
                return package + name.replace(".", "$")
    return None


def _params(method):
    out = []
    for p in method.child_by_field_name("parameters").named_children:
        if p.type != "formal_parameter":
            if p.type in ("spread_parameter", "receiver_parameter"):
                return None
            continue
        dims = p.child_by_field_name("dimensions")
        out.append([_text(p.child_by_field_name("type")) + (_text(dims) if dims else ""), _text(p.child_by_field_name("name"))])
    return out


def functions(text):
    """The functions that can be tested: [{id, name, type, params: [[type, name]], rule: the condition of its ensure or None, checks: it is a test for others}]"""
    out = []
    for cls, node in _classes(parse(text).root_node):
        for m in _body(node).named_children:
            if m.type != "method_declaration" or not m.child_by_field_name("body"):
                continue
            params, kind = _params(m), _text(m.child_by_field_name("type"))
            name = _text(m.child_by_field_name("name"))
            if params is None or name in ("runOpMode", "main"):   # the whole program
                continue
            out.append(dict(id=f"{cls}.{name}({', '.join(t for t, _ in params)})", name=name, type=kind, params=params,
                            rule=(_RULE.search(_text(m)) or [None, None])[1], checks=not params and _has(m, "assert_statement")))
    return out


# ------------------------------------------------------------------ copying a function out of its file

def _has(n, kind):
    todo = [n]
    while todo:
        c = todo.pop()
        if c.type == kind:
            return True
        todo += c.named_children
    return False


def _check(n):
    """Java that does an assert in a test, and remembers what the two sides were."""
    cond, *more = [c for c in n.named_children if "comment" not in c.type]
    say = lambda c: json.dumps(re.sub(r"\s+", " ", _text(c)), ensure_ascii=False)
    note = f"String.valueOf({_text(more[0])})" if more else "null"
    return "{ " + " ".join(_checks(cond, say, note)) + " }"


def _checks(cond, say, note):
    while cond.type == "parenthesized_expression":
        cond = next(c for c in cond.named_children if "comment" not in c.type)
    op = _text(cond.child_by_field_name("operator")) if cond.type == "binary_expression" else ""
    a, b = cond.child_by_field_name("left"), cond.child_by_field_name("right")
    if op == "&&":   # so that the message says which one is wrong
        return _checks(a, say, note) + _checks(b, say, note)
    if op in ("==", "!=", "<", ">", "<=", ">="):
        return [f'Main__.that({say(a)}, "{op}", {say(b)}, {_text(a)}, {_text(b)}, {note});']
    return [f"Main__.that({say(cond)}, {_text(cond)}, {note});"]


def _without_annotations(n):
    """The Java without annotations, and with every assert ready for a test."""
    raw, out, at = n.text, b"", 0
    todo, cut = [n], []
    while todo:
        c = todo.pop()
        if c.type in ("annotation", "marker_annotation"):
            cut.append((c.start_byte - n.start_byte, c.end_byte - n.start_byte, ""))
        elif c.type == "assert_statement":
            cut.append((c.start_byte - n.start_byte, c.end_byte - n.start_byte, _check(c)))
        else:
            todo += c.children
    for s, e, new in sorted(cut):
        out += raw[at:s] + new.encode()
        at = e
    return (out + raw[at:]).decode()


def _used(n):
    """The names a piece of code uses: (methods, variables, types)."""
    calls, names, types, todo = set(), set(), set(), [n]
    while todo:
        c = todo.pop()
        if c.type == "method_invocation":
            obj = c.child_by_field_name("object")
            if obj is None or obj.type == "this" or _text(obj)[:1].isupper():
                calls.add(_text(c.child_by_field_name("name")))
        elif c.type == "method_reference":
            calls.add(_text(c.children[-1]))
        elif c.type == "identifier":
            names.add(_text(c))
        elif c.type == "type_identifier":
            types.add(_text(c))
        todo += c.children
    return calls, names, types | names


def extract(text, function, also=""):
    """Java for a class with the function and everything of its file that it needs. also: Java of the test, which may use more of it.

    Returns (imports, members, function, dict(pads: {gamepad: [buttons and sticks it uses]}, enums: names)) or None."""
    root = parse(text).root_node
    classes = _classes(root)
    want = next((f for f in functions(text) if f["id"] == function), None)
    if not want:
        return None
    home = function[:function.index("(")].rsplit(".", 1)[0]
    around = [n for name, n in classes if home == name or home.startswith(name + ".")][::-1]   # the class itself first
    members, seen = {}, set()
    for cls in around:
        for m in _body(cls).named_children:
            if m.type == "method_declaration":
                members.setdefault(("call", _text(m.child_by_field_name("name"))), []).append(m)
            elif m.type == "field_declaration":
                for d in m.children_by_field_name("declarator"):
                    members.setdefault(("name", _text(d.child_by_field_name("name"))), [m])
    for n in [c for c in root.named_children] + [m for cls in around for m in _body(cls).named_children]:
        if n.type in ("class_declaration", "enum_declaration", "interface_declaration") and n not in around:
            members.setdefault(("type", _text(n.child_by_field_name("name"))), [n])
    own = {_text(c.child_by_field_name("name")) for c in around}
    first = [m for m in members[("call", want["name"])] if [t for t, _ in _params(m) or []] == [t for t, _ in want["params"]]][:1]
    keep = []
    names = set(re.findall(r"[A-Za-z_$][\w$]*", re.sub(r'"(?:\\.|[^"\\])*"', "", also)))
    todo = first + [m for x in names for kind in ("name", "call") for m in members.get((kind, x), [])]
    while todo:
        m = todo.pop()
        if m.start_byte in seen:
            continue
        seen.add(m.start_byte)
        keep.append(m)
        calls, fields, types = _used(m)
        names |= fields
        for kind, group in (("call", calls), ("name", fields), ("type", types)):
            for x in group:
                todo += members.get((kind, x), [])
    keep.sort(key=lambda m: m.start_byte)
    out = []
    for m in keep:
        java = _without_annotations(m)
        device = m.type == "field_declaration" and _text(m.child_by_field_name("type")).split(".")[-1]
        if device in _DEVICES:   # in the program, the robot gives it a value
            java = re.sub(r"\b(\w+)(?=\s*[,;])", lambda x: f"{x[1]} = new com.qualcomm.robotcore.hardware.{device}()", java) if "=" not in java else java
        if m.type.endswith("_declaration") and m.type not in ("method_declaration", "field_declaration") and m.parent == root:
            java = "static " + re.sub(r"^\s*(public|final|abstract)\s+(?=(final|abstract|class|enum|interface)\b)", "", java)
        out.append(java)
    pads = [p for p in ("gamepad1", "gamepad2") if p in names and ("name", p) not in members and p not in {n for _, n in want["params"]}]
    out += [f"final com.qualcomm.robotcore.hardware.Gamepad {p} = new com.qualcomm.robotcore.hardware.Gamepad();" for p in pads]
    if "telemetry" in names and ("name", "telemetry") not in members:
        out.append("final org.firstinspires.ftc.robotcore.external.Telemetry telemetry = new org.firstinspires.ftc.robotcore.external.Telemetry();")
    if "sleep" in names and ("call", "sleep") not in members:
        out.append("void sleep(long milliseconds) { }")   # a test does not wait
    java = "\n\n".join(out)
    for name in own:   # Outer.LIMIT or Outer.this.x: now all in one class
        java = re.sub(rf"\b{re.escape(name)}\s*\.\s*(this\b)?", lambda m: "Code__.this" if m[1] else "Code__.", java)
    imports = [_text(n) for n in root.named_children if n.type == "import_declaration"
               and (re.match(r"import\s+(static\s+)?java\.", _text(n)) or re.sub(r"^import\s+|\s*;$", "", _text(n)) in SDK)]
    enums = {_text(m.child_by_field_name("name")) for m in keep if m.type == "enum_declaration"}
    uses = sorted({_PAD_SAME.get(n, n) for n in names} & set(_PAD_FIELDS))
    return imports, java, want, dict(pads={p: uses for p in pads}, enums=enums)


# ------------------------------------------------------------------ running

_MAIN = """import java.util.*;
import java.util.concurrent.*;

public class Main__ {
    interface Case { Object got() throws Throwable; Object want(); }

    /** A test that tries many inputs. */
    interface Many { Object[][] pools(); Object call(Object[] in, int n) throws Throwable; }

    static volatile String now = "";
    static double size;

    static Object[] whole(long lo, long hi, boolean all) {
        Set<Object> out = new LinkedHashSet<>();
        if (all && hi - lo <= 2000) { for (long i = lo; i <= hi; i++) out.add(i); return out.toArray(); }
        for (long i : new long[] {0, 1, -1, 2, -2, 3, 5, 7, 10, -10, 100, -100, lo, hi, lo + 1, hi - 1, (lo + hi) / 2}) if (i >= lo && i <= hi) out.add(i);
        Random r = new Random(1);
        for (int i = 0; i < 40; i++) out.add(lo + (long) (r.nextDouble() * (hi - lo + 1)));
        return out.toArray();
    }
    static Object[] real(double lo, double hi, boolean all) {
        Set<Object> out = new LinkedHashSet<>();
        for (double i : new double[] {0, 0.1, -0.1, 0.5, -0.5, 1, -1, 2, -2, 3, 5, 10, -10, 90, -90, 180, -180, 360, 100, -100, lo, hi, (lo + hi) / 2}) if (i >= lo && i <= hi) out.add(i == 0 ? 0.0 : i);
        for (int i = 0; i <= (all ? 1000 : 20); i++) out.add(Math.round((lo + (hi - lo) * i / (all ? 1000 : 20)) * 1e6) / 1e6 + 0.0);
        Random r = new Random(1);
        for (int i = 0; i < (all ? 500 : 20); i++) out.add(Math.max(lo, Math.min(hi, Math.round((lo + r.nextDouble() * (hi - lo)) * 1000) / 1000.0)));
        return out.toArray();
    }
    /** Presses and moves the parts of a gamepad that the function uses. The first time it is left alone. */
    static void pad(Object pad, int n, String... parts) throws Exception {
        Random r = new Random(n * 31L);
        for (String p : parts) {
            java.lang.reflect.Field f = pad.getClass().getField(p);
            if (n == 0) continue;
            if (f.getType() == boolean.class) f.setBoolean(pad, r.nextInt(3) == 0);
            else {
                float[] some = {0, 1, 0.5f, Math.round(r.nextFloat() * 100) / 100f};
                f.setFloat(pad, some[r.nextInt(4)] * (p.endsWith("trigger") || r.nextBoolean() ? 1 : -1) + 0f);
            }
        }
        String[] same = {"cross", "a", "circle", "b", "square", "x", "triangle", "y", "options", "start", "share", "back"};
        for (int i = 0; i < same.length; i += 2) pad.getClass().getField(same[i]).setBoolean(pad, pad.getClass().getField(same[i + 1]).getBoolean(pad));
    }
    static void begin() { now = ""; size = 0; }
    static void note(String name, Object x) {
        now += (now.isEmpty() ? "" : ", ") + name + " = " + show(x);
        size += x instanceof Number ? Math.abs(num(x)) + (num(x) < 0 ? 0.01 : 0) + (num(x) == Math.rint(num(x)) ? 0 : 0.5) : x instanceof String ? ((String) x).length() : 0;
    }
    static void notePad(String name, Object pad, String... parts) throws Exception {
        for (String p : parts) {
            Object x = pad.getClass().getField(p).get(pad);
            if (!Boolean.FALSE.equals(x) && !(x instanceof Float && (Float) x == 0)) { note(name + "." + p, x); size += 1; }
        }
    }
    static String why(Throwable e) {
        if (e instanceof StackOverflowError) return "the function calls itself without an end";
        return e instanceof IllegalStateException && e.getMessage() != null ? e.getMessage() : e.getClass().getSimpleName() + (e.getMessage() == null ? "" : ": " + e.getMessage());
    }
    static String[] many(Many c, boolean varies) throws Throwable {
        Object[][] pools = c.pools();
        long total = 1;
        for (Object[] p : pools) total = Math.min(total * p.length, 1000000);
        int tries = varies || total > 3000 ? 3000 : (int) total, done = 0;
        long stop = System.nanoTime() + 600000000L * LIMIT;
        Random r = new Random(1);
        double best = Double.MAX_VALUE;
        String[] bad = null;
        for (int t = 0; t < tries && (t == 0 || System.nanoTime() < stop); t++, done++) {
            Object[] in = new Object[pools.length];
            long at = t;
            for (int i = 0; i < in.length; i++) {
                in[i] = pools[i][total > 3000 ? r.nextInt(pools[i].length) : (int) (at % pools[i].length)];
                at /= pools[i].length;
            }
            begin();
            try {
                c.call(in, varies ? t : 0);
            } catch (Exception | StackOverflowError e) {
                if (size < best) { best = size; bad = new String[] {"bad", "breaks", (now.isEmpty() ? "" : "with " + now + ": ") + why(e)}; }
            }
        }
        return bad != null ? bad : new String[] {"ok", "keeps", String.valueOf(done)};
    }

    static String show(Object x) {
        String s = x instanceof Object[] ? Arrays.deepToString((Object[]) x) : x == null ? "null" : x.getClass().isArray() ? list(x) : x instanceof String ? "\\"" + x + "\\"" : String.valueOf(x);
        return s.length() > 300 ? s.substring(0, 300) + "..." : s;
    }
    static String list(Object x) {
        List<Object> out = new ArrayList<>();
        for (int i = 0; i < java.lang.reflect.Array.getLength(x); i++) out.add(java.lang.reflect.Array.get(x, i));
        return out.toString();
    }
    static double num(Object x) { if (!(x instanceof Number || x instanceof Character)) throw new IllegalArgumentException("Only numbers can be more or less."); return x instanceof Character ? (Character) x : ((Number) x).doubleValue(); }
    static boolean same(Object a, Object b) {
        if (a == null || b == null) return a == b;
        if (a instanceof Number && b instanceof Number) {
            if (!(a instanceof Double || a instanceof Float || b instanceof Double || b instanceof Float)) return a.equals(b) || ((Number) a).longValue() == ((Number) b).longValue();
            double x = num(a), y = num(b);
            return Double.compare(x, y) == 0 || Math.abs(x - y) <= 1e-6 * Math.max(1, Math.max(Math.abs(x), Math.abs(y)));
        }
        if (a.getClass().isArray() && b.getClass().isArray()) {
            int n = java.lang.reflect.Array.getLength(a);
            if (n != java.lang.reflect.Array.getLength(b)) return false;
            for (int i = 0; i < n; i++) if (!same(java.lang.reflect.Array.get(a, i), java.lang.reflect.Array.get(b, i))) return false;
            return true;
        }
        return a.equals(b);
    }
    /** A check in a test function was not right. */
    static class Wrong extends RuntimeException { Wrong(String s) { super(s); } }
    static volatile String wrong;   // also if the function catches the exception
    static volatile int checks;

    static void that(String a, String op, String b, Object x, Object y, String note) {
        if (x instanceof Character && y instanceof Number) x = (int) (Character) x;
        if (y instanceof Character && x instanceof Number) y = (int) (Character) y;
        boolean ok = op.equals("==") ? same(x, y) : op.equals("!=") ? !same(x, y)
            : op.equals("<") ? num(x) < num(y) : op.equals(">") ? num(x) > num(y) : op.equals("<=") ? num(x) <= num(y) || same(x, y) : num(x) >= num(y) || same(x, y);
        String right = b.equals(show(y)) ? "" : " and " + b + " is " + show(y);
        judge(ok, (op.equals("==") ? a + " has to be " + b + ", but it is " + show(x) : a + " " + op + " " + b + " is not true: " + a + " is " + show(x)) + right, note);
    }
    static void that(String a, boolean ok, String note) { judge(ok, a + " is not true", note); }
    static void judge(boolean ok, String text, String note) {
        checks++;
        if (ok) return;
        if (wrong == null) wrong = text + (note == null ? "" : " (" + note + ")");
        throw new Wrong(wrong);
    }
    static String clean(String s) {
        StringBuilder out = new StringBuilder();
        for (char c : s.toCharArray()) out.append(c < 32 || c > 126 || c == '\\\\' ? String.format("\\\\u%04x", (int) c) : String.valueOf(c));
        return out.toString();
    }
    static String[] run(final Case c, String check) throws Throwable {
        Object got;
        try {
            got = c.got();
        } catch (StackOverflowError e) {
            return new String[] {check.equals("stops") ? "ok" : "bad", "stops", "the function calls itself without an end"};
        } catch (Exception e) {
            if (wrong != null && !check.equals("stops")) return new String[] {"bad", "wrong", wrong};
            String m = e instanceof IllegalStateException && e.getMessage() != null ? e.getMessage() : e.getClass().getSimpleName() + (e.getMessage() == null ? "" : ": " + e.getMessage());
            return new String[] {check.equals("stops") ? "ok" : "bad", "stops", m};
        }
        if (wrong != null && !check.equals("stops")) return new String[] {"bad", "wrong", wrong};
        if (check.equals("test")) {
            if (got instanceof Boolean) return new String[] {(Boolean) got ? "ok" : "bad", "returns", show(got)};
            return checks > 0 ? new String[] {"ok", "checked", String.valueOf(checks)} : new String[] {"error", "", "nocheck"};
        }
        if (check.equals("runs")) return new String[] {"ok", got == null ? "runs" : "returns", got == null ? "" : show(got)};
        if (check.equals("stops")) return new String[] {"bad", "returns", show(got)};
        Object want = c.want();
        boolean ok = check.equals("is") ? same(got, want) : check.equals("more") ? num(got) > num(want) : num(got) < num(want);
        return new String[] {ok ? "ok" : "bad", "returns", show(got)};
    }
    public static void main(String[] args) throws Exception {
        java.io.PrintStream out = System.out;
        System.setOut(new java.io.PrintStream(new java.io.ByteArrayOutputStream()));
        for (String a : args) {
            final String[] part = a.split(":");
            ExecutorService one = Executors.newSingleThreadExecutor(r -> { Thread t = new Thread(r); t.setDaemon(true); return t; });
            String[] res;
            now = "";
            wrong = null;
            checks = 0;
            try {
                res = one.submit(() -> {
                    try {
                        Object c = Class.forName("Case" + part[0]).getDeclaredConstructor().newInstance();
                        return c instanceof Many ? many((Many) c, part[1].equals("rulepad")) : run((Case) c, part[1]);
                    }
                    catch (Throwable e) { return new String[] {"error", "", e.toString()}; }
                }).get(LIMIT, TimeUnit.SECONDS);
            } catch (TimeoutException e) {
                res = new String[] {"bad", "never", now};
            }
            out.println("@@" + part[0] + "\\t" + res[0] + "\\t" + res[1] + "\\t" + clean(res[2]));
            out.flush();
        }
        Runtime.getRuntime().halt(0);
    }
}
""".replace("LIMIT", str(LIMIT))


def _case(i, code, test):
    """One test as a class of its own, so that a mistake in one does not stop the others."""
    imports, members, fn, _ = code
    args, first, want = [a.strip() for a in test.get("args", [])], (test.get("first") or "").strip(), (test.get("want") or "").strip()
    calls = [f"        {t} {{}}__ = {{}};" for t, _ in fn["params"]]
    put = "\n".join(c.format(f"a{k}", a) for k, (c, a) in enumerate(zip(calls, args)))
    given = ", ".join(f"a{k}__" for k in range(len(args)))
    look = (test.get("result") or "").strip().rstrip(";")
    kind = "Object" if look and test["check"] == "is" else fn["type"] if test["check"] == "is" else "double"
    call = f"{fn['name']}({given});"
    end = f"        return {call}\n" if fn["type"] != "void" and not look else f"        {call}\n        return /*result*/ {look or 'null'};\n"
    return ("\n".join(imports) + f"\n\npublic class Case{i} implements Main__.Case {{\n    @SuppressWarnings(\"all\") static class Code__ {{\n{members}\n"
            f"        Object run__() throws Throwable {{\n/*first*/ {first}{';' if first and first[-1] not in ';}' else ''}\n/*args*/\n{put}\n/*end*/\n"
            f"{end}        }}\n"
            f"        Object want__() {{\n/*want*/ {kind} w__ = {want if test['check'] not in ('stops', 'runs', 'test') else '0'};\n        return w__;\n        }}\n    }}\n"
            f"    public Object got() throws Throwable {{ return new Code__().run__(); }}\n"
            f"    public Object want() {{ return new Code__().want__(); }}\n}}\n")


def _pools(code, test):
    """For each input: (Java for the values to try, or None if it was filled in; Java that takes one of them)."""
    params, out = code[2]["params"], []
    free = sum(not a.strip() or bool(_RANGE.match(a.strip())) for a in test["args"])
    for (kind, name), a in zip(params, (a.strip() for a in test["args"])):
        limits, i = _RANGE.match(a), len(out)
        if a and not limits:
            out.append((None, a))
        elif kind in _WHOLE or kind in _REAL:
            lo, hi = (limits[1], limits[2]) if limits else ("-128", "127") if kind == "byte" else ("-1000", "1000")
            if float(lo) > float(hi):
                lo, hi = hi, lo
            whole = kind in _WHOLE
            if whole and not (re.fullmatch(r"-?\d{1,18}", lo) and re.fullmatch(r"-?\d{1,18}", hi)):
                raise ValueError(f"“{name}” needs whole numbers, such as 0 to 10.")
            end = "L" if whole else "D"
            out.append((f"Main__.{'whole' if whole else 'real'}({lo}{end}, {hi}{end}, {str(free < 2).lower()})", f"((Number) in__[{i}]).{(_WHOLE if whole else _REAL)[kind]}Value()"))
        elif limits:
            raise ValueError(f"“{name}” is not a number, so it cannot go from … to ….")
        elif kind in ("boolean", "Boolean"):
            out.append(("new Object[] {false, true}", f"(Boolean) in__[{i}]"))
        elif kind == "String":
            out.append(('new Object[] {"", "a", "red", "blue", "Hello robot", "12", "0.5"}', f"(String) in__[{i}]"))
        elif kind.split(".")[-1] in code[3]["enums"]:
            out.append((f"{kind.split('.')[-1]}.values()", f"({kind}) in__[{i}]"))
        else:
            raise ValueError(f"Fill in “{name}”: the app cannot think of values of the type {kind}.")
    return out


def _many(i, code, test):
    """A test that tries many inputs."""
    imports, members, fn, info = code
    pools, first = _pools(code, test), (test.get("first") or "").strip()
    values = ", ".join(p or "new Object[] {null}" for p, _ in pools)
    put = "\n".join(f"        {t} a{k}__ = {take};" for k, ((t, _), (_, take)) in enumerate(zip(fn["params"], pools)))
    parts = {p: "".join(f', "{x}"' for x in uses) for p, uses in info["pads"].items() if uses}
    before = "".join(f"        Main__.pad({p}, n__{x});\n" for p, x in parts.items())
    note = "".join(f'        Main__.note("{n}", a{k}__);\n' for k, (_, n) in enumerate(fn["params"]))
    note += "".join(f'        Main__.notePad("{p}", {p}{x});\n' for p, x in parts.items())
    given = ", ".join(f"a{k}__" for k in range(len(pools)))
    return ("\n".join(imports) + f"\n\npublic class Case{i} implements Main__.Many {{\n    @SuppressWarnings(\"all\") static class Code__ {{\n{members}\n"
            f"        Object[][] pools__() {{ return new Object[][] {{{values}}}; }}\n"
            f"        Object run__(Object[] in__, int n__) throws Throwable {{\n{before}/*first*/ {first}{';' if first and first[-1] not in ';}' else ''}\n/*args*/\n{put}\n/*end*/\n"
            f"{note}        {'return ' * (fn['type'] != 'void')}{fn['name']}({given});\n{'        return null;' * (fn['type'] == 'void')}\n        }}\n    }}\n"
            f"    public Object[][] pools() {{ return new Code__().pools__(); }}\n"
            f"    public Object call(Object[] in, int n) throws Throwable {{ return new Code__().run__(in, n); }}\n}}\n")


def _explain(errors, java):
    """A sentence for the first javac message about a test."""
    line, message, symbol = errors[0]
    rows = java.split("\n")
    part = next((m for r in rows[line - 1::-1] for m in re.findall(r"/\*(first|args|end|want|result)\*/", r)), "code")
    here = {"first": "“Set first”", "args": "an input", "want": "the expected result", "result": "“Then look at”"}.get(part, "the function")
    if part in ("code", "end"):
        lost = [s for _, m, s in errors if s]
        if lost:
            names = list(dict.fromkeys(re.sub(r"^\w+\s+", "", s) for s in lost))[:4]
            return "This function cannot run without the robot: it uses " + ", ".join(names) + ". Put the calculation in a function of its own and test that one."
    detail = f"{message} ({re.sub('^variable ', '', symbol)})" if symbol else message
    return f"Java does not accept {here}: {detail}."


def _run(cmd, cwd, seconds):
    env = {k: v for k, v in os.environ.items() if k not in ("JAVA_TOOL_OPTIONS", "_JAVA_OPTIONS", "CLASSPATH")}
    return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=seconds, stdin=subprocess.DEVNULL,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def run(tests, sources, java=None):
    """tests: [{file, function, args, first, check, want}]; sources: {file: text}.

    Returns [{state: ok|bad|error, got, message}] in the same order.
    """
    out = [None] * len(tests)
    java = java or find_java()
    if not java:
        return [dict(state="error", got="", message="Tests need Java. It comes with Android Studio; without that, install a JDK (for example from adoptium.net).") for _ in tests]
    codes, cases, rules = {}, {}, {}
    whose = [(t["file"], t["function"], " ".join(str(t.get(k) or "") for k in ("first", "result"))) for t in tests]
    for i, t in enumerate(tests):
        problem, key = None, whose[i]
        if key not in codes:
            codes[key] = extract(sources[t["file"]], *key[1:]) if t["file"] in sources else None
        code = codes[key]
        rules[i] = code and code[2]["rule"]
        if not code:
            problem = "This function is not in the file any more."
        elif t["check"] not in CHECKS:
            problem = "Unknown kind of check."
        elif t["check"] == "test" and code[2]["params"]:
            problem = "A test function has no inputs. Call the other function in it with the numbers you want, such as: check that add(2, 3) == 5."
        elif len(t.get("args", [])) != len(code[2]["params"]) or t["check"] != "rule" and any(not a.strip() for a in t["args"]):
            problem = "Fill in every input."
        elif t["check"] in ("is", "more", "less") and code[2]["type"] == "void" and not (t.get("result") or "").strip():
            problem = "This function gives no answer. Fill in what to look at after it, such as a variable or leftDrive.getPower()."
        elif t["check"] not in ("runs", "stops", "rule", "test") and not (t.get("want") or "").strip():
            problem = "Fill in the expected result."
        elif t["check"] in ("more", "less") and not (t.get("result") or "").strip() and code[2]["type"] not in ("int", "double", "float", "long", "short", "byte", "Integer", "Double", "Float", "Long"):
            problem = "“is more than” and “is less than” need a function that returns a number."
        if problem:
            out[i] = dict(state="error", got="", message=problem)
        else:
            try:
                cases[i] = (_many if t["check"] == "rule" else _case)(i, code, t)
            except ValueError as e:
                out[i] = dict(state="error", got="", message=str(e))
    with tempfile.TemporaryDirectory(prefix="ftcblocks-tests-", ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        (tmp / "Main__.java").write_text(_MAIN, "utf-8")
        for name, body in SDK.items():
            f = tmp / (name.replace(".", "/") + ".java")
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(f"package {name.rsplit('.', 1)[0]};\n\n{body}", "utf-8")
        for i, text in cases.items():
            (tmp / f"Case{i}.java").write_text(text, "utf-8")
        (tmp / "out").mkdir()
        try:
            while cases:
                files = ["Main__.java", *(n.replace(".", "/") + ".java" for n in SDK), *(f"Case{i}.java" for i in cases)]
                made = _run([str(java / "javac"), "-J-Duser.language=en", "-J-Xmx512m", "-encoding", "UTF-8", "-proc:none", "-nowarn", "-Xmaxerrs", "1000", "-d", "out", *files], tmp, 60)
                if made.returncode == 0:
                    break
                wrong = {}
                for m in re.finditer(r"^Case(\d+)\.java:(\d+): error: (.*)\n((?:(?!^\S+\.java:\d+: ).*\n?)*)", made.stderr, re.M):
                    symbol = re.search(r"^\s*symbol:\s*(.*)$", m[4], re.M)
                    wrong.setdefault(int(m[1]), []).append((int(m[2]), m[3].strip(), re.sub(r"\s+", " ", symbol[1]).strip() if symbol else ""))
                if not wrong:
                    raise OSError("Java could not prepare the tests. " + made.stderr.strip()[:300])
                for i, errors in wrong.items():
                    out[i] = dict(state="error", got="", message=_explain(errors, cases.pop(i)))
            todo = list(cases)
            kinds = {i: tests[i]["check"] + "pad" * (tests[i]["check"] == "rule" and any(codes[whose[i]][3]["pads"].values())) for i in cases}
            while todo:
                try:
                    res = _run([str(java / "java"), "-Xmx256m", "-cp", "out", "Main__", *(f"{i}:{kinds[i]}" for i in todo)], tmp, 15 + LIMIT * len(todo))
                    text = res.stdout
                except subprocess.TimeoutExpired as e:
                    text = e.stdout.decode("utf-8", "replace") if isinstance(e.stdout, bytes) else e.stdout or ""
                done = 0
                for m in re.finditer(r"^@@(\d+)\t(\w+)\t(\w*)\t(.*)$", text, re.M):
                    said = re.sub(r"\\u([0-9a-f]{4})", lambda x: chr(int(x[1], 16)), m[4])
                    got = {"never": "does not come to an end" + f" with {said}" * bool(said), "breaks": f"stops {said}",
                           "keeps": f"{'keeps its rule' if rules.get(int(m[1])) else 'does not stop'} for {said} input{'s' * (said != '1')}", "returns": f"{'gives' if (tests[int(m[1])].get('result') or '').strip() else 'returns'} {said}", "runs": "works without an error", "wrong": f"found a mistake: {said}", "checked": f"did {said} check{'s' * (said != '1')}", "stops": f"stops: {said}"}.get(m[3], "")
                    out[int(m[1])] = dict(state=m[2], got=got, message="" if got else "This test function checks nothing. Put a “check that” block in it." if said == "nocheck" else said)
                    todo.remove(int(m[1]))
                    done += 1
                if not done:   # the function ended the whole program, for example with System.exit
                    out[todo.pop(0)] = dict(state="error", got="", message="This test ended the whole program.")
        except subprocess.TimeoutExpired:
            for i in cases:
                out[i] = out[i] or dict(state="error", got="", message="Java took too long.")
        except OSError as e:
            for i in cases:
                out[i] = out[i] or dict(state="error", got="", message=str(e))
    return out


# ------------------------------------------------------------------ the file with the tests

def clean(tests):
    """Only what a test consists of, and only if it makes sense."""
    out = []
    for t in tests if isinstance(tests, list) else ():
        if isinstance(t, dict) and isinstance(t.get("file"), str) and isinstance(t.get("function"), str) and isinstance(t.get("args", []), list):
            out.append(dict(file=t["file"], function=t["function"], args=[str(a) for a in t.get("args", [])], first=str(t.get("first") or ""),
                            check=t["check"] if t.get("check") in CHECKS else "is", want=str(t.get("want") or ""), **({"result": str(t["result"])} if t.get("result") else {})))
    return out
