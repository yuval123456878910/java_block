import json
import re
import subprocess
import sys

import pytest
from test_project import demo   # noqa: F401

from ftcblocks import check, specs, terminal
from ftcblocks.server import App

GOOD = dict(label="shoot at %speed", java="shooter.shoot($speed);", shape="stmt", tab="Shooter", colour="#c2406b", tip="Shoots", slots={"speed": "value"})


def put(root, blocks):
    (root / "ftc-blocks.json").write_text(json.dumps(dict(blocks=blocks)), "utf-8")


def test_examples_in_the_skill_are_right(tmp_path):
    text = terminal.SKILL.read_text("utf-8")
    assert text.startswith("---\nname: ftc-custom-blocks\ndescription: ") and terminal.MARK.decode() in text
    found = [json.loads(x) for x in re.findall(r"```json\n(.*?)```", text, re.S)]
    blocks = [b for f in found for b in f.get("blocks", [f])]
    assert len(blocks) == 4
    put(tmp_path, blocks)
    assert check.check(tmp_path) == ([f"Block {i} “{b['label']}”: OK" for i, b in enumerate(blocks, 1)] + ["All blocks are right."], True)
    for kind in re.search(r"\| `name:motor`.*", text)[0].split("Also")[1].split("`")[1::2]:
        assert kind in specs.NAME_KINDS


@pytest.mark.parametrize("change, message", [
    (dict(java="shooter.shoot($speed)"), "not valid Java"), (dict(java="a($speed); b();"), "exactly one statement"), (dict(shape="block"), "Unknown block shape"),
    (dict(slots={"sped": "value"}), "slot “sped” is not in the Java"), (dict(slots={"speed": "number"}), "unknown kind “number”"),
    (dict(slots={"speed": "name:arm"}), "unknown kind"), (dict(slots={"speed": "opt:A||B"}), "a choice is empty"), (dict(colour="red"), "must look like"),
    (dict(java=None), "“java” is missing"), (dict(color="#112233"), "unknown key “color”"), (dict(slots=["speed"]), "must be an object"),
    (dict(shape="member"), "not valid Java"), (dict(rules={"inside": ["garage"]}), "unknown place “garage”"), (dict(rules={"twice": True}), "unknown rule"),
    (dict(rules={"slots": {"x": {"type": "number"}}}), "not a slot of the kind value"), (dict(rules={"slots": {"speed": {"type": "text", "max": 1}}}), "min and max"),
    (dict(rules={"slots": {"speed": {"type": "number", "min": 2, "max": 1}}}), "min first"), (dict(rules=[]), "must be an object")])
def test_mistakes_are_told(tmp_path, change, message):
    put(tmp_path, [GOOD, dict(GOOD, java="shooter.other($speed);", **{k: v for k, v in change.items() if k != "java"}) | change])
    lines, good = check.check(tmp_path)
    assert not good and lines[0].endswith("OK") and message in lines[1]


def test_every_kind_of_slot_and_shape(tmp_path):
    put(tmp_path, [GOOD, dict(GOOD, java="arm.go(Mode.$m, \"$t\", $v);", label="go", slots=dict(m="opt:UP>up|DOWN", t="text", v="name:motor")),
                   dict(label="ready", java="shooter.isReady()", shape="expr"), dict(label="cfg", java='find("$d")', shape="expr", slots=dict(d="config")),
                   dict(label="mine", java="@Config", shape="anno")])
    assert check.check(tmp_path)[1], check.check(tmp_path)
    put(tmp_path, [GOOD, GOOD])
    assert "same Java" in check.check(tmp_path)[0][1]


def test_command(tmp_path):
    def run():
        return subprocess.run([sys.executable, str(terminal.SKILL.parents[1] / "check_blocks.py"), "."], capture_output=True, encoding="utf-8", cwd=tmp_path)
    assert run().returncode == 1
    put(tmp_path, [GOOD])
    assert run().returncode == 0 and "OK" in run().stdout
    (tmp_path / "ftc-blocks.json").write_text("{", "utf-8")
    assert "not valid JSON" in run().stdout


def test_skill_goes_where_each_program_looks(tmp_path):
    assert terminal.add_skill("claude", tmp_path) == ".claude/skills/ftc-custom-blocks/SKILL.md"
    assert terminal.add_skill("codex", tmp_path) == ".agents/skills/ftc-custom-blocks/SKILL.md"
    assert terminal.add_skill("agy", tmp_path) is None   # the same file
    p = tmp_path / ".claude/skills/ftc-custom-blocks/SKILL.md"
    p.write_bytes(terminal.MARK + b" of an older version")
    terminal.add_skill("claude", tmp_path)
    assert p.read_bytes() == terminal.SKILL.read_bytes()
    p.write_text("my own")
    terminal.add_skill("claude", tmp_path)
    assert p.read_text() == "my own"


def test_changed_blocks_are_loaded_again(demo):
    app = App()
    was = app.api_open(str(demo))["customStamp"]
    put(demo, [GOOD])
    assert app.api_custom_stamp()["stamp"] != was
    got = app.api_reload_blocks()
    assert "custom:Shooter" in got["palette"] and got["customStamp"] == app.api_custom_stamp()["stamp"]
    (demo / "ftc-blocks.json").write_text("{", "utf-8")   # half written
    assert "damaged" in app.api_reload_blocks()
    assert '"my_' in json.dumps(app.api_parse("class A { void m() { shooter.shoot(3); } }")["block"])
