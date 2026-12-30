"""Checks ftc-blocks.json for the agents that write it; see check_blocks.py."""

import json
import re

from . import convert, specs
from .project import CUSTOM_FILE, ProjectError, custom_spec

KEYS = {"label", "java", "shape", "tab", "colour", "tip", "slots", "rules"}


def _slot_problem(kind):
    if not isinstance(kind, str):
        return "its kind must be text"
    if kind.startswith("opt:"):
        return None if all(o.strip() for o in kind[4:].split("|")) else "a choice is empty"
    base = kind.partition("=")[0]
    if base in ("value", "text", "config") or base[:5] == "name:" and base[5:] in specs.NAME_KINDS:
        return None
    return f"unknown kind “{kind}”"


def _problems(b, seen):
    if not isinstance(b, dict):
        return ["is not an object"]
    out = [f"“{k}” is missing or is not text" for k in ("label", "java", "shape") if not (isinstance(b.get(k), str) and b[k].strip())]
    out += [f"“{k}” must be text" for k in ("tab", "colour", "tip") if not isinstance(b.get(k, ""), str)]
    out += [f"unknown key “{k}”" for k in b if k not in KEYS]
    slots = b.get("slots") or {}
    if not isinstance(slots, dict):
        out.append("“slots” must be an object")
    if out:
        return out
    if b.get("colour") and not re.fullmatch(r"#[0-9a-fA-F]{6}", b["colour"]):
        out.append("“colour” must look like #c2406b")
    names = {m[2] for m in re.finditer(r"(\$\$?)(\w+)", b["java"]) if m[1] == "$"}
    out += [f"slot “{n}” is not in the Java as ${n}" for n in slots if n not in names]
    out += [f"slot “{n}”: {p}" for n, k in slots.items() if (p := _slot_problem(k))]
    if b["java"].strip() in seen:
        out.append("another block has the same Java")
    seen.add(b["java"].strip())
    if out:
        return out
    try:
        spec = custom_spec(b)
        convert.Template(spec)
        made = convert.snippet(convert.template_example(spec), convert.Registry([spec]))
    except (ProjectError, ValueError, KeyError, IndexError, AttributeError) as e:
        return [str(e) or type(e).__name__]
    return [] if f'"{spec["type"]}"' in json.dumps(made) else ["its Java is not recognised as this block"]


def check(root):
    """(the lines to print, is everything right)"""
    p = root / CUSTOM_FILE
    if not p.is_file():
        return [f"There is no {CUSTOM_FILE} in {root}."], False
    try:
        blocks = json.loads(p.read_text("utf-8"))["blocks"]
        if not isinstance(blocks, list):
            raise TypeError
    except ValueError as e:
        return [f"{CUSTOM_FILE} is not valid JSON: {e}"], False
    except (KeyError, TypeError):
        return [f'{CUSTOM_FILE} must be an object with a list: {{"blocks": [...]}}'], False
    lines, good, seen = [], True, set()
    for i, b in enumerate(blocks, 1):
        name = f"Block {i} “{b.get('label', '')}”" if isinstance(b, dict) else f"Block {i}"
        bad = _problems(b, seen)
        good = good and not bad
        lines += [f"{name}: {x}" for x in bad] or [f"{name}: OK"]
    return lines + ["All blocks are right." if good else "Some blocks need fixing."], good
