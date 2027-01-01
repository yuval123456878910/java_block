"""The explanations of the blocks."""

import json

import pytest

from ftcblocks import convert, explain, project, specs

REG = convert.Registry([], True, True, True)   # with the rules and the Common blocks
NO_EXAMPLE = {"rule_ensure", "rule_result", "java_file", "java_package", "java_expr_stmt", "java_raw_expr"}


def test_every_block_is_explained():
    assert {s["type"] for s in specs.TEMPLATES + specs.STRUCTURAL} == set(explain.BLOCKS)
    assert {t for t, (_, example, _) in explain.BLOCKS.items() if not example} == NO_EXAMPLE


@pytest.mark.parametrize("type_", sorted(set(explain.BLOCKS) - NO_EXAMPLE))
def test_the_example_has_the_block(type_):
    assert f'"{type_}"' in json.dumps(convert.snippet(explain.BLOCKS[type_][1], REG))


def test_choices_are_real():
    known = {s["type"]: s for s in REG.specs()}
    for (type_, name), texts in explain.CHOICES.items():
        assert set(texts) <= {v for _, v in known[type_]["args"][name]["options"]}, type_


def test_explain():
    b = convert.snippet("arm.setMode(DcMotor.RunMode.RUN_TO_POSITION);", REG)[0]
    got = explain.explain(b, REG)
    assert "Set the target first" in got["choice"] and got["java"] == "arm.setMode(DcMotor.RunMode.RUN_TO_POSITION);" and got["blocks"] and not got["own"]
    assert explain.explain(convert.snippet("@e gamepad1.a", REG), REG)["java"] == "gamepad1.a"
    with pytest.raises(ValueError):
        explain.explain(dict(type="nothing"), REG)


def test_a_block_of_the_team():
    spec = project.custom_spec(dict(label="shoot at %speed", java="shooter.shoot($speed);", shape="stmt", tab="Shooter"))
    reg = convert.Registry([spec], True, True, True)
    got = explain.explain(convert.snippet("shooter.shoot(3);", reg)[0], reg)
    assert got["own"] and got["what"] and got["java"] == "shooter.shoot(3);"


def test_the_practice_project_gets_the_new_devices(tmp_path):
    p = project.Project.practice(tmp_path)
    robot = p.configs()[0]
    robot.write_text(project.PRACTICE_OLD)
    assert '"touch"' not in project.PRACTICE_OLD and '"claw"' in project.PRACTICE_OLD
    names = {d["name"]: d["type"] for d in project.Project.practice(tmp_path).info()["devices"]}
    assert names["arm"] == "DcMotor" and names["touch"] == "TouchSensor" and names["claw"] == "Servo"
