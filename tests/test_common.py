"""The Common tab (print, join, find, ...) and Java that the user types into a window."""

import subprocess

import pytest
from test_members import walk
from test_project import demo   # noqa: F401
from test_testing import needs_java

from ftcblocks import convert, specs, testing
from ftcblocks.server import App

ON = convert.Registry(common=True)
OFF = convert.Registry()
COMMON = [t for t in specs.TEMPLATES if t["category"].startswith("common_")]


def in_class(body):
    return "class A {\n    void m() {\n" + "".join(f"        {x}\n" for x in body) + "    }\n}\n"


def kinds(java, reg):
    root, errors = convert.java_to_blocks(java, reg)
    assert not errors and convert.blocks_to_java(root, reg) == java
    return [b["type"] for b in walk(root) if b["type"].startswith("common_")]


def test_every_function_becomes_its_block_and_back():
    for t in COMMON:
        java = convert.template_example(t)
        line = f"Object o = {java[3:]};" if java.startswith("@e ") else java
        assert t["type"] in kinds(in_class([line]), ON), java
        assert not kinds(in_class([line]), OFF)


def test_brackets_stay_where_they_are_needed():
    java = in_class(['int n = ("a" + b).length();', 'int k = (int) (Math.random() * (a + 1));', 'boolean c = !("a" + b).contains("x" + y);', 'System.out.println("Speed: " + power);'])
    root, _ = convert.java_to_blocks(java, ON)
    for b in walk(root):
        b.pop("data", None)   # written anew from the blocks alone
    text = convert.blocks_to_java(root, ON)
    for bit in ('("a" + b).length()', "(Math.random() * (a + 1))", '!("a" + b).contains("x" + y)', 'println("Speed: " + power)'):
        assert bit in text


def test_ftc_blocks_are_still_preferred():
    java = in_class(["telemetry.clear();", 'telemetry.addData("a", 1);', 'motor = hardwareMap.get(DcMotor.class, "m");', "double t = runtime.seconds();"])
    on = [b["type"] for b in walk(convert.java_to_blocks(java, ON)[0])]
    assert {"ftc_tel_data", "ftc_hw_set", "ftc_timer_get"} <= set(on)


@needs_java
def test_real_java_accepts_every_block(tmp_path):
    body = ['int x1 = 0;', 'List<String> items = new ArrayList<>(Arrays.asList("a", "b"));', "Map<String, Integer> scores = new HashMap<>();", "double power = 1;"]
    for n, t in enumerate(COMMON):
        java = convert.template_example(t)
        body.append(f"Object o{n} = {java[3:]};" if java.startswith("@e ") else java)
    for n, java in enumerate(j for k, v in specs.PALETTE.items() if k.startswith("common_") for j in v):
        body.append("{ " + (f"Object p = {java[3:]};" if java.startswith("@e ") else java) + " }" if "start" not in java else "")
    body = [b for b in body if b]
    text = in_class(body)
    imports = convert.missing_imports(text)
    assert "java.util.Collections" in imports and "java.util.List" in imports
    (tmp_path / "A.java").write_text("".join(f"import {i};\n" for i in imports) + text.replace("{ List<String> items", "{ List<String> items2").replace("Map<String, Integer> scores = new HashMap<>(); }", "}"))
    got = subprocess.run([str(testing.find_java() / "javac"), "-d", str(tmp_path), str(tmp_path / "A.java")], capture_output=True, text=True)
    assert got.returncode == 0, got.stderr


@pytest.mark.parametrize("java, kind, types", [
    ('System.out.println("hi");', "command", ["common_println"]),
    ('System.out.println("hi")', "command", ["common_println"]),          # the ; forgotten
    ("int a = 1;\n\n// note\na++; // up", "command", None),
    ("private int twice(int a) {\n    return a * 2;\n}", "member", ["java_method"]),
    ("int twice(int a) { return a * 2; }\nint b() { return 1; }", "member", ["java_method", "java_method"]),
    ("private DcMotor arm;", "member", None),
    ("if (a) {\n}", "command", ["java_if"]),
])
def test_typed(java, kind, types):
    got = convert.typed(java, ON)
    assert got["kind"] == kind and got["imports"] == []
    if types:
        assert [b["type"] for b in got["blocks"]] == types


def test_typed_imports_and_mistakes():
    got = convert.typed("import java.util.Random;\nimport static java.lang.Math.*;\nint x = new Random().nextInt();\n", ON)
    assert got["imports"] == ["java.util.Random", "static java.lang.Math.*"] and len(got["blocks"]) == 1
    assert convert.typed("import java.util.Random;", ON)["blocks"] == []
    assert "error" in convert.typed("  \n", ON)
    assert convert.typed("int a = 1;\nint = 2;", ON)["error"].startswith("Line 2")
    assert "error" in convert.typed("a++;\nprivate int f() { return 1; }", ON)
    assert "error" in convert.typed("a++; } } class B { void x() { b++;", ON)


def test_the_switch(demo):
    app = App()
    app.api_open(str(demo))
    assert not app.settings["common"] and not [k for k in app.api_blocks()["palette"] if k.startswith("common_")]
    got = app.api_settings(common=True)
    assert got["common"] and got["palette"]["common_print"] and not got["blockErrors"]
    assert app.api_typed('System.out.println("a");')["blocks"][0]["type"] == "common_println"
    assert "common_print" not in app.api_settings(common=False)["palette"]
