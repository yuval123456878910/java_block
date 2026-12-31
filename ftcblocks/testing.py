"""Tests for the user's own functions, run with real Java on this computer.

A robot program does not run without the robot, but a function that only calculates does. So the function, and what it uses
from its own file, is copied into a small class of its own and called there. The user's files are never changed.
"""

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from .convert import parse

CHECKS = ("is", "more", "less", "stops")
LIMIT = 2   # seconds for one test
_NAME = re.compile(r"[A-Za-z_$][\w$]*\Z")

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
}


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
    """The functions that return something: [{id, name, type, params: [[type, name]]}]"""
    out = []
    for cls, node in _classes(parse(text).root_node):
        for m in _body(node).named_children:
            if m.type != "method_declaration" or not m.child_by_field_name("body"):
                continue
            params, kind = _params(m), _text(m.child_by_field_name("type"))
            if params is None or kind == "void":
                continue
            name = _text(m.child_by_field_name("name"))
            out.append(dict(id=f"{cls}.{name}({', '.join(t for t, _ in params)})", name=name, type=kind, params=params))
    return out


# ------------------------------------------------------------------ copying a function out of its file

def _without_annotations(n):
    raw, out, at = n.text, b"", 0
    todo, cut = [n], []
    while todo:
        c = todo.pop()
        if c.type in ("annotation", "marker_annotation"):
            cut.append((c.start_byte - n.start_byte, c.end_byte - n.start_byte))
        else:
            todo += c.children
    for s, e in sorted(cut):
        out += raw[at:s]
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


def extract(text, function):
    """Java for a class with the function and everything of its file that it needs. Returns (imports, members, static?, function) or None."""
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
    todo, keep = first, []
    names = set()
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
        if m.type.endswith("_declaration") and m.type not in ("method_declaration", "field_declaration") and m.parent == root:
            java = "static " + re.sub(r"^\s*(public|final|abstract)\s+(?=(final|abstract|class|enum|interface)\b)", "", java)
        out.append(java)
    pads = [p for p in ("gamepad1", "gamepad2") if p in names and ("name", p) not in members and p not in {n for _, n in want["params"]}]
    out += [f"final com.qualcomm.robotcore.hardware.Gamepad {p} = new com.qualcomm.robotcore.hardware.Gamepad();" for p in pads]
    java = "\n\n".join(out)
    for name in own:   # Outer.LIMIT or Outer.this.x: now all in one class
        java = re.sub(rf"\b{re.escape(name)}\s*\.\s*(this\b)?", lambda m: "Code__.this" if m[1] else "Code__.", java)
    imports = [_text(n) for n in root.named_children if n.type == "import_declaration"
               and (re.match(r"import\s+(static\s+)?java\.", _text(n)) or re.sub(r"^import\s+|\s*;$", "", _text(n)) in SDK)]
    return imports, java, want


# ------------------------------------------------------------------ running

_MAIN = """import java.util.*;
import java.util.concurrent.*;

public class Main__ {
    interface Case { Object got() throws Throwable; Object want(); }

    static String show(Object x) {
        String s = x instanceof Object[] ? Arrays.deepToString((Object[]) x) : x == null ? "null" : x.getClass().isArray() ? list(x) : x instanceof String ? "\\"" + x + "\\"" : String.valueOf(x);
        return s.length() > 300 ? s.substring(0, 300) + "..." : s;
    }
    static String list(Object x) {
        List<Object> out = new ArrayList<>();
        for (int i = 0; i < java.lang.reflect.Array.getLength(x); i++) out.add(java.lang.reflect.Array.get(x, i));
        return out.toString();
    }
    static double num(Object x) { return x instanceof Character ? (Character) x : ((Number) x).doubleValue(); }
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
            String m = e instanceof IllegalStateException && e.getMessage() != null ? e.getMessage() : e.getClass().getSimpleName() + (e.getMessage() == null ? "" : ": " + e.getMessage());
            return new String[] {check.equals("stops") ? "ok" : "bad", "stops", m};
        }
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
            try {
                res = one.submit(() -> {
                    try { return run((Case) Class.forName("Case" + part[0]).getDeclaredConstructor().newInstance(), part[1]); }
                    catch (Throwable e) { return new String[] {"error", "", e.toString()}; }
                }).get(LIMIT, TimeUnit.SECONDS);
            } catch (TimeoutException e) {
                res = new String[] {"bad", "never", ""};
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
    imports, members, fn = code
    args, first, want = [a.strip() for a in test.get("args", [])], (test.get("first") or "").strip(), (test.get("want") or "").strip()
    calls = [f"        {t} {{}}__ = {{}};" for t, _ in fn["params"]]
    put = "\n".join(c.format(f"a{k}", a) for k, (c, a) in enumerate(zip(calls, args)))
    given = ", ".join(f"a{k}__" for k in range(len(args)))
    kind = fn["type"] if test["check"] == "is" else "double"
    return ("\n".join(imports) + f"\n\npublic class Case{i} implements Main__.Case {{\n    @SuppressWarnings(\"all\") static class Code__ {{\n{members}\n"
            f"        Object run__() throws Throwable {{\n/*first*/ {first}{';' if first and first[-1] not in ';}' else ''}\n/*args*/\n{put}\n/*end*/\n"
            f"        return {fn['name']}({given});\n        }}\n"
            f"        Object want__() {{\n/*want*/ {kind} w__ = {want if test['check'] != 'stops' else '0'};\n        return w__;\n        }}\n    }}\n"
            f"    public Object got() throws Throwable {{ return new Code__().run__(); }}\n"
            f"    public Object want() {{ return new Code__().want__(); }}\n}}\n")


def _explain(errors, java):
    """A sentence for the first javac message about a test."""
    line, message, symbol = errors[0]
    rows = java.split("\n")
    part = next((m for r in rows[line - 1::-1] for m in re.findall(r"/\*(first|args|end|want)\*/", r)), "code")
    here = {"first": "“Set first”", "args": "an input", "want": "the expected result"}.get(part, "the function")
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
    codes, cases = {}, {}
    for i, t in enumerate(tests):
        problem, key = None, (t["file"], t["function"])
        if key not in codes:
            codes[key] = extract(sources[t["file"]], t["function"]) if t["file"] in sources else None
        code = codes[key]
        if not code:
            problem = "This function is not in the file any more."
        elif t["check"] not in CHECKS:
            problem = "Unknown kind of check."
        elif len(t.get("args", [])) != len(code[2]["params"]) or any(not a.strip() for a in t["args"]):
            problem = "Fill in every input."
        elif t["check"] != "stops" and not (t.get("want") or "").strip():
            problem = "Fill in the expected result."
        elif t["check"] in ("more", "less") and code[2]["type"] not in ("int", "double", "float", "long", "short", "byte", "Integer", "Double", "Float", "Long"):
            problem = "“is more than” and “is less than” need a function that returns a number."
        if problem:
            out[i] = dict(state="error", got="", message=problem)
        else:
            cases[i] = _case(i, code, t)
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
            while todo:
                try:
                    res = _run([str(java / "java"), "-Xmx256m", "-cp", "out", "Main__", *(f"{i}:{tests[i]['check']}" for i in todo)], tmp, 15 + LIMIT * len(todo))
                    text = res.stdout
                except subprocess.TimeoutExpired as e:
                    text = e.stdout.decode("utf-8", "replace") if isinstance(e.stdout, bytes) else e.stdout or ""
                done = 0
                for m in re.finditer(r"^@@(\d+)\t(\w+)\t(\w*)\t(.*)$", text, re.M):
                    said = re.sub(r"\\u([0-9a-f]{4})", lambda x: chr(int(x[1], 16)), m[4])
                    got = {"never": "does not come to an end", "returns": f"returns {said}", "stops": f"stops: {said}"}.get(m[3], "")
                    out[int(m[1])] = dict(state=m[2], got=got, message="" if got else said)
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
                            check=t["check"] if t.get("check") in CHECKS else "is", want=str(t.get("want") or "")))
    return out
