import copy
import glob
import json
import os
import pathlib
import re

import pytest

from ftcblocks import specs
from ftcblocks.convert import (Registry, blocks_to_java, java_to_blocks, missing_imports, parse, snippet, template_example)

REG = Registry()
HERE = pathlib.Path(__file__).parent
FILES = sorted(HERE.parent.glob("examples/**/*.java")) + sorted(HERE.glob("data/*.java"))
if os.environ.get("FTC_SDK"):   # point at a FtcRobotController checkout to test every official sample
    FILES += sorted(map(pathlib.Path, glob.glob(os.environ["FTC_SDK"] + "/**/*.java", recursive=True)))


def walk(b):
    for x in b if isinstance(b, list) else [b]:
        yield x
        for i in (x.get("inputs") or {}).values():
            yield from walk(i.get("block") or i.get("shadow"))


def tokens(text):
    out = []

    def go(n):
        if n.type in ("line_comment", "block_comment"):
            out.append("".join(n.text.decode().split()))
        elif n.type in ("string_literal", "character_literal") or not n.children:
            out.append(n.text.decode())
        else:
            for c in n.children:
                go(c)

    root = parse(text).root_node
    assert not root.has_error, text
    go(root)
    return [t for t in out if t not in "{}" and t]


def load(text):
    b, errors = java_to_blocks(text, REG)
    assert b, errors
    return json.loads(json.dumps(b))


def body(b, *path):
    for p in path or ("BODY",):
        b = b["inputs"][p]["block"]
    return b


def code(stmts):
    text = "class A {\n    void m() {\n        " + stmts.replace("\n", "\n        ") + "\n    }\n}\n"
    root = load(text)
    m = root["inputs"]["BODY"]["block"][0]["inputs"]["BODY"]["block"][0]
    return root, m["inputs"]["BODY"]["block"]


def out(root):
    text = blocks_to_java(root, REG)
    assert not parse(text).root_node.has_error, text
    lines = text.split("\n")
    return "\n".join(x[8:] for x in lines[2:-3]) if text.startswith("class A {\n    void m() {\n") else text


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_unedited_file_is_identical(path):
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert blocks_to_java(load(text), REG) == text


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_default_layout_keeps_the_program(path):
    """Dropping all source data forces every block through its default layout."""
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    b = load(text)
    for x in walk(b):
        x.pop("data", None)
    new = blocks_to_java(b, REG)
    same = {"DcMotorSimple": "DcMotor", "DcMotorEx": "DcMotor"}   # inherited enums: new blocks use one spelling
    drop = lambda ts: [same.get(t, t) for t in ts if t not in (";", ",", "(", ")") and not t.startswith(("//", "/*"))]
    assert drop(tokens(new)) == drop(tokens(text))
    if path.name == "Tricky.java":   # its brace-less loops turn into friendlier blocks
        return
    code_only = lambda b: [(x["type"], x.get("extraState")) for x in walk(b) if x["type"] != "java_raw" and "comment" not in x["type"]]
    assert code_only(load(new)) == code_only(load(text))


def test_registry_and_palette():
    reg = Registry(rules=True, common=True)
    assert not reg.errors
    for spec in reg.specs():
        if spec["message"]:
            assert set(re.findall(r"%%?([A-Za-z_]\w*)", spec["message"])) == set(spec["args"]), spec["type"]
    for spec in specs.TEMPLATES:
        got = snippet(template_example(spec), reg)
        got = got[0] if isinstance(got, list) else got
        assert got["type"] == spec["type"], (spec["type"], got)
    for items in specs.PALETTE.values():
        for java in items:
            assert snippet(java, reg)


def test_field_edit_touches_only_that_token():
    src = "// drive\nleft.setPower( 0.5 ) ;   // half\n\n\nfoo(1,2);"
    root, b = code(src)
    assert [x["type"] for x in b] == ["java_comment", "ftc_set_power", "java_call_stmt"]
    b[1]["inputs"]["POWER"]["block"]["fields"]["V"] = "0.9"
    b[1]["fields"]["MOTOR"] = "right"
    assert out(root) == "// drive\nright.setPower( 0.9 ) ;   // half\n\n\nfoo(1,2);"


def test_insert_move_delete():
    root, b = code("a();\nif (x) {\n    b();\n}\nc();")
    b[1]["inputs"]["DO0"]["block"].append(b.pop(0))
    assert out(root) == "if (x) {\n    b();\n    a();\n}\nc();"
    root, b = code("a();\nif (x) {\n    b();\n}\nc();")
    inner = b[1]["inputs"]["DO0"]["block"].pop()
    del b[1]["inputs"]["DO0"]
    b.insert(0, inner)
    b.append(dict(type="ftc_tel_update", fields=dict(T="telemetry")))
    assert out(root) == "b();\na();\nif (x) {\n}\nc();\ntelemetry.update();"


def test_braceless_bodies_gain_braces_only_when_needed():
    src = "if (x) a();\nelse\n    b();\nwhile (y);"
    root, b = code(src)
    assert out(copy.deepcopy(root)) == src
    b[0]["inputs"]["DO0"]["block"].append(dict(type="java_break"))
    assert out(root) == "if (x) {\n    a();\n    break;\n}\nelse\n    b();\nwhile (y);"


def test_precedence_brackets():
    root, b = code("double v = a * c;\nx = y - z;\nw = -q;")
    add = dict(type="java_math", fields=dict(OP="+"), inputs=dict(
        A=dict(block=dict(type="java_name", fields=dict(NAME="p"))), B=dict(shadow=dict(type="java_number", fields=dict(V="1")))))
    b[0]["inputs"]["INIT"]["block"]["inputs"]["A"]["block"] = add
    b[1]["inputs"]["VALUE"]["block"]["inputs"]["B"]["block"] = copy.deepcopy(add)
    b[2]["inputs"]["VALUE"]["block"]["inputs"]["A"]["block"] = dict(type="java_number", fields=dict(V="-2"))
    assert out(root) == "double v = (p + 1) * c;\nx = y - (p + 1);\nw = -(-2);"


def test_optional_and_empty_sockets():
    root, b = code("int x = (3);\nreturn;\nwhile (go) {\n}\nfoo(1);")
    del b[0]["inputs"]
    b[1]["inputs"] = dict(VALUE=dict(block=dict(type="java_name", fields=dict(NAME="x"))))
    del b[2]["inputs"]
    del b[3]["inputs"]
    assert out(root) == "int x;\nreturn x;\nwhile (false) {\n}\nfoo(null);"


def test_strings_are_escaped():
    root, b = code('foo("a\\n\\"b");')
    assert out(copy.deepcopy(root)) == 'foo("a\\n\\"b");'
    b[0]["inputs"]["ARG0"]["block"]["fields"]["V"] = 'say "hi" \\'
    assert out(root) == 'foo("say \\"hi\\" \\\\");'


def test_known_types_decide_the_block():
    text = "class A { Lift lift; Servo s; void m() { lift.setPosition(1); s.setPosition(1); arm.setPosition(1); } }"
    types = [x["type"] for x in walk(load(text))]
    assert types.count("ftc_servo_set") == 2 and types.count("java_call_stmt") == 1


def test_comments_on_blocks():
    root, b = code("a(); b(); // why")
    b[0]["icons"] = dict(comment=dict(text="new\nnote"))
    assert out(root) == "a();  // new note\nb(); // why"


def test_reshaped_blocks():
    root, b = code("if (a) {\n    x(); // keep\n}\nfoo(1);")
    b[0]["extraState"] = dict(e=1, l=1)
    b[1]["extraState"]["n"] = 2
    assert out(root) == "if (a) {\n    x(); // keep\n} else if (false) {\n} else {\n}\nfoo(1, null);"


def test_errors_are_reported():
    b, errors = java_to_blocks("class A {\n  void m() {\n    int = 3;\n  }\n}", REG)
    assert b is None and errors[0]["line"] == 3
    b, errors = java_to_blocks("class A {\n}\nfoo();", REG)
    assert b is None and errors[0]["line"] == 3


def test_missing_imports():
    text = "import java.util.*;\n@TeleOp class A extends LinearOpMode { DcMotor.Direction d; List<Servo> s; void m() { Range.clip(1,2,3); } }"
    assert [m.rsplit(".", 1)[1] for m in missing_imports(text)] == ["LinearOpMode", "TeleOp", "DcMotor", "Servo", "Range"]


def test_unicode_and_tabs():
    src = "class A {\n\tvoid m() {\n\t\tfoo(\"é✓\"); // naïve\n\t}\n}"
    root = load(src)
    assert blocks_to_java(root, REG) == src
