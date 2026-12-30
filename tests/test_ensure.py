"""The ensure block: what a function returns has to pass its condition."""

import copy
import shutil
import subprocess

import pytest
from test_members import walk

from ftcblocks import convert

REG = convert.Registry(rules=True)


def read(java, reg=REG):
    root, errors = convert.java_to_blocks(java, reg)
    assert not errors
    return root


def compare(op, limit):
    return dict(type="java_compare", fields=dict(OP=op), inputs=dict(A=dict(block=dict(type="rule_result")), B=dict(block=dict(type="java_number", fields=dict(V=limit)))))


def ensure(op=">", limit="10"):
    return dict(type="rule_ensure", inputs=dict(COND=dict(block=compare(op, limit))))


def with_ensure(java, block=None, nth=0):
    root = read(java)
    body = [b for b in walk(root) if b["type"] == "java_method"][nth]["inputs"]["BODY"]
    body["block"].insert(0, block or ensure())
    return root


JAVA = """class A {

    int a = 1;

    int speed(int x) {
        if (x > 3) return x + 1; // fast
        if (x > 2) {
            return (x);
        }
        Runnable r = () -> { return; };
        IntSupplier s = () -> { return 4; };
        return 11;
    }

    int other() {
        return 5;
    }
}
"""
CHECK = """        IntUnaryOperator ensure = returned -> {
            if (returned > 10) return returned;
            throw new IllegalStateException("speed() may not return " + returned);
        };
"""


def test_every_return_of_the_function_is_checked():
    out = convert.blocks_to_java(with_ensure(JAVA), REG)
    want = JAVA.replace("(int x) {\n", "(int x) {\n" + CHECK).replace("return x + 1;", "return ensure.applyAsInt(x + 1);")
    want = want.replace("return (x);", "return (ensure.applyAsInt(x));").replace("return 11;", "return ensure.applyAsInt(11);")
    assert out == want
    again = read(out)
    assert convert.blocks_to_java(again, REG) == out   # and stays the same
    types = [b["type"] for b in walk(again)]
    assert types.count("rule_ensure") == types.count("rule_result") == 1 and "java_call" not in types
    assert "java.util.function.IntUnaryOperator" in convert.missing_imports(out)


def test_taking_the_ensure_away_restores_plain_returns():
    root = read(convert.blocks_to_java(with_ensure(JAVA), REG))
    body = next(b for b in walk(root) if b["type"] == "java_method")["inputs"]["BODY"]["block"]
    del body[0]
    assert convert.blocks_to_java(root, REG) == JAVA


def test_the_condition_and_type_can_change():
    root = read(convert.blocks_to_java(with_ensure(JAVA), REG))
    method = next(b for b in walk(root) if b["type"] == "java_method")
    next(b for b in walk(root) if b["type"] == "java_compare" and b["inputs"]["A"]["block"]["type"] == "rule_result")["fields"]["OP"] = "<="
    method["fields"].update(TYPE="double", NAME="power")
    out = convert.blocks_to_java(root, REG)
    assert "DoubleUnaryOperator ensure = returned -> {\n            if (returned <= 10) return returned;" in out
    assert "power() may not return" in out and out.count("ensure.applyAsDouble(") == 3 and "applyAsInt" not in out


def test_a_typed_return_is_checked_after_the_next_change():
    java = convert.blocks_to_java(with_ensure(JAVA), REG).replace("ensure.applyAsInt(11)", "12")
    root = read(java)
    assert "return ensure.applyAsInt(12);" in convert.blocks_to_java(root, REG)


@pytest.mark.parametrize("java", [
    "class A {\n    int f() {\n        return ensure.applyAsInt(3);\n    }\n}\n",   # not ours: no check in this function
    "class A {\n    int f() {\n        IntUnaryOperator ensure = x -> x;\n        return ensure.applyAsInt(3);\n    }\n}\n",
    "class A {\n    int f() {\n        int returned = 3;\n        return returned;\n    }\n}\n",
])
def test_code_that_only_looks_similar_is_left_alone(java):
    root = read(java)
    assert not {"rule_ensure", "rule_result"} & {b["type"] for b in walk(root)} and convert.blocks_to_java(root, REG) == java


def test_switched_off_the_java_is_ordinary():
    java = convert.blocks_to_java(with_ensure(JAVA), REG)
    off = convert.Registry()
    root = read(java, off)
    assert not any(b["type"].startswith("rule_") for b in walk(root)) and convert.blocks_to_java(root, off) == java


@pytest.mark.skipif(not shutil.which("javac"), reason="needs Java")
def test_java_accepts_it_and_it_really_checks(tmp_path):
    java = """class T {

    static int whole(int x) {
        if (x == 1) return 11;
        return x;
    }
    static double number(int x) {
        if (x == 1) return 11;
        return x;
    }
    static String text(int x) {
        return "a" + x;
    }
    static void t(int x) {
        try { System.out.println(whole(x) + " " + number(x) + " " + text(x)); } catch (IllegalStateException e) { System.out.println(e.getMessage()); }
    }
    public static void main(String[] a) { t(1); t(5); t(12); }
}
"""
    root = read(java)
    methods = [b for b in walk(root) if b["type"] == "java_method"]
    for m in methods[:2]:
        m["inputs"]["BODY"]["block"].insert(0, copy.deepcopy(ensure()))
    not_null = compare("!=", "0")
    not_null["inputs"]["B"]["block"] = dict(type="java_null")
    methods[2]["inputs"]["BODY"]["block"].insert(0, dict(type="rule_ensure", inputs=dict(COND=dict(block=not_null))))
    out = convert.blocks_to_java(root, REG)
    out = "".join(f"import {n};\n" for n in convert.missing_imports(out)) + out
    (tmp_path / "T.java").write_text(out)
    made = subprocess.run(["javac", "T.java"], cwd=tmp_path, capture_output=True, text=True)
    assert made.returncode == 0, made.stderr + out
    ran = subprocess.run(["java", "T"], cwd=tmp_path, capture_output=True, text=True)
    assert ran.stdout.splitlines() == ["11 11.0 a1", "whole() may not return 5", "12 12.0 a12"]
