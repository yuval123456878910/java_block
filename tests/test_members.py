"""Blocks of the user's own that are a part of a class."""

import json

import pytest
from test_project import demo   # noqa: F401

from ftcblocks import convert
from ftcblocks.project import ProjectError, custom_spec
from ftcblocks.server import App

CLASS = dict(java="$access $st class $name { $$body; }", slots=dict(access="opt:public|private|>(none)", st="opt:>(none)|static", name="text"))
FIELD = dict(java="$access static final double $n = $v;", slots=dict(access="opt:public|private", n="text"))
METHOD = dict(java="public void $n() { $$body; }", slots=dict(n="text"))
CTOR = dict(java="$access $n(int a) { $$body; }", slots=dict(access="opt:public|private", n="text"))

JAVA = """package x;

@Config
public class A extends B {
}

class Top {
    /** doc */
    @Config
    private   static class In {
        // hi
        public static final double K = 2.5; // k
        private static final double L = f(1);
        final int z = 1;

        In(int a) { }
        public In(int a) { go(); }

        @Override
        public void run() {
            class Loc { }
            sleep(3);
        }
    }
    static class C {}
}
"""


def registry(*blocks, shape="member"):
    reg = convert.Registry([custom_spec(dict(dict(label="b", shape=shape), **b)) for b in blocks])
    assert not reg.errors
    return reg


def walk(b):
    if isinstance(b, list):
        for x in b:
            yield from walk(x)
        return
    yield b
    for i in (b.get("inputs") or {}).values():
        yield from walk(i["block"])


def test_members_are_recognised_and_nothing_changes():
    reg = registry(CLASS, FIELD, METHOD, CTOR)
    root, errors = convert.java_to_blocks(JAVA, reg)
    assert not errors
    mine = [b["fields"] for b in walk(root) if b["type"].startswith("my_")]
    assert mine == [dict(access="", st="", name="Top"), dict(access="private", st="static", name="In"), dict(access="public", n="K"),
                    dict(access="private", n="L"), dict(access="public", n="In"), dict(n="run"), dict(access="", st="static", name="C")]
    assert convert.blocks_to_java(root, reg) == JAVA


def test_words_can_be_chosen_and_left_out():
    reg = registry(CLASS)
    java = "class Q {\n    static class A { }\n    private class B { }\n    class C { }\n}\n"
    root, _ = convert.java_to_blocks(java, reg)
    new = dict(A=("public", ""), B=("", "static"), C=("private", "static"), Q=("public", ""))
    for b in walk(root):
        if b["type"].startswith("my_"):
            b["fields"]["access"], b["fields"]["st"] = new[b["fields"]["name"]]
    assert convert.blocks_to_java(root, reg) == (
        "public class Q {\n    public class A { }\n    static class B { }\n    private static class C { }\n}\n")


@pytest.mark.parametrize("block, holds", [(CLASS, "class"), (FIELD, None), (METHOD, "method"), (CTOR, "method")])
def test_new_member_blocks(block, holds):
    reg = registry(block)
    spec = reg.specs()[0]
    assert spec["holds"] == holds and (block is not CLASS or spec["args"]["body"]["kind"] == "members")
    new = convert.snippet(convert.template_example(spec), reg)
    root, _ = convert.java_to_blocks("class A {\n}\n", convert.Registry())
    next(b for b in walk(root) if b["type"] == "java_class")["inputs"] = dict(BODY=dict(block=new))
    java = convert.blocks_to_java(root, reg)
    assert not convert.syntax_errors(convert.parse(java).root_node)
    again, _ = convert.java_to_blocks(java, reg)
    assert '"my_' in json.dumps(again)


@pytest.mark.parametrize("java", ["int a; int b;", "foo();", "class $name { $$body; } class B { }", "$access"])
def test_a_member_is_one_part_of_a_class(java):
    with pytest.raises(convert.TemplateError):
        convert.Template(custom_spec(dict(label="b", shape="member", java=java, slots=dict(access="opt:public|private"))))


def test_rules_travel_with_the_block():
    rules = dict(inside=["method:runOpMode"], once=True)
    assert registry(dict(java="a.b();", rules=rules), shape="stmt").specs()[0]["rules"] == rules
    with pytest.raises(ProjectError):
        custom_spec(dict(label="b", shape="stmt", java="a.b();", rules=dict(inside="loop")))


@pytest.mark.parametrize("rule, java", [(dict(type="number", min=0, max=1), "0"), (dict(type="whole", min=5), "5"), (dict(type="number", max=-2), "-2"),
                                        (dict(type="number", min=-1, max=1), "0"), (dict(type="text"), '""'), (dict(type="boolean"), "true"), (dict(type="number", max=9), "0")])
def test_an_empty_slot_fits_its_rule(rule, java):
    reg = registry(dict(java="a.b($v);", rules=dict(slots=dict(v=rule))), shape="stmt")
    assert convert.template_example(reg.specs()[0]) == f"a.b({java});"
    root, _ = convert.java_to_blocks("class A { void m() {\n} }", reg)
    next(b for b in walk(root) if b["type"] == "java_method")["inputs"] = dict(BODY=dict(block=[dict(type=reg.specs()[0]["type"])]))
    assert f"a.b({java});" in convert.blocks_to_java(root, reg)


def test_every_palette_block_still_works_next_to_own_classes(demo):
    (demo / "ftc-blocks.json").write_text(json.dumps(dict(blocks=[dict(label="b", shape="member", **x) for x in (CLASS, METHOD, dict(java="void $n() { $$body; }"))])))
    app = App()
    got = app.api_open(str(demo))
    assert not got["blockErrors"] and len(got["palette"]["motor"]) > 5


@pytest.mark.parametrize("unit", [2, 4, 8])
def test_new_blocks_use_the_indent_of_the_file(unit):
    java = "class A {\n\n    int q;\n\n    void m() {\n        a();\n    }\n}\n".replace("    ", " " * unit)   # opens with an empty line
    reg = convert.Registry()
    root, _ = convert.java_to_blocks(java, reg)
    body = next(b for b in walk(root) if b["type"] == "java_class")["inputs"]["BODY"]["block"]
    body += convert.snippet("@m int f() {\n    return 1;\n}", reg)
    assert "\n    int f() {\n        return 1;\n    }\n".replace("    ", " " * unit) in convert.blocks_to_java(root, reg)
