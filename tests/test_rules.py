"""The Rules group of the block menu (experimental)."""

import json

import pytest
from test_members import walk
from test_project import demo   # noqa: F401

from ftcblocks import convert
from ftcblocks.server import App

JAVA = """class A {
    boolean ok(int a) {
        if (a > 1) return true;
        if (busy) { return false; }
        if (!(a == 3)) return false;
        if (a > 4) return true; else return false;
    }
    int n() {
        if (a) return 5;
        if (a) { return b + 1; } // why
        if (a) { x(); return 5; }
        return 0;
    }
    void go() {
        if (!(ready && a)) return;
        if (!ready) return;
        if (a) {
            return;
        }
    }
}
"""


def kinds(registry):
    root, errors = convert.java_to_blocks(JAVA, registry)
    assert not errors and convert.blocks_to_java(root, registry) == JAVA
    return [b["type"][5:] for b in walk(root) if b["type"].startswith("rule_")]


def test_returns_with_a_condition_become_rule_blocks_only_when_on():
    assert kinds(convert.Registry()) == []
    assert kinds(convert.Registry(rules=True)) == ["allow", "refuse", "return", "continue", "leave"]   # with { } it is an ordinary if block


@pytest.mark.parametrize("name, java", [("allow", "if (true) return true;"), ("refuse", "if (false) return false;"), ("return", "if (true) return 0;"),
                                        ("continue", "if (!(true)) return;"), ("leave", "if (false) return;")])
def test_new_rule_blocks(name, java):
    reg = convert.Registry(rules=True)
    root, _ = convert.java_to_blocks("class A { void m() {\n} }", reg)
    next(b for b in walk(root) if b["type"] == "java_method")["inputs"] = dict(BODY=dict(block=[dict(type="rule_" + name)]))
    assert java in convert.blocks_to_java(root, reg)


def test_the_switch_adds_and_removes_the_group(demo):
    app = App()
    assert "rules" not in app.api_open(str(demo))["palette"]
    on = app.api_settings(rules=True)
    assert len(on["palette"]["rules"]) == 13 and '"rule_' in json.dumps(on["palette"]["rules"]) and not on["blockErrors"]
    assert "rules" not in app.api_settings(rules=False)["palette"] and app.api_settings(stay=True) == {}
