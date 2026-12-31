"""Java <-> blocks.

A block is a dict in Blockly's JSON shape, except that a stack of statements is a plain
list (app.js links the list into Blockly's nested "next" form and back).

Losslessness: every parsed block stores, in its ``data`` string, the *segments* of its
source: literal text interleaved with holes (fields, sockets, mouths).  Writing Java
fills the holes and copies the literals, so untouched code, comments and formatting come
out byte for byte.  Only blocks that are new, or whose number of parts changed, are
written from the default layout.
"""

import copy
import itertools
import json
import re
import threading
import uuid
from functools import lru_cache

import tree_sitter_java
from tree_sitter import Language, Parser

from . import specs

_LANG = Language(tree_sitter_java.language())
_local = threading.local()
UNIT = "    "


def parse(text):
    if not hasattr(_local, "parser"):
        _local.parser = Parser(_LANG)
    return _local.parser.parse(text if isinstance(text, bytes) else text.encode())


_TOP = {"package_declaration", "import_declaration", "class_declaration", "interface_declaration", "enum_declaration",
        "record_declaration", "annotation_type_declaration", "line_comment", "block_comment"}


def syntax_errors(root, limit=20):
    """[{line, message}] for a parse tree (1-based lines)."""
    out = []
    todo = [root] if root.has_error else []
    while todo and len(out) < limit:
        n = todo.pop()
        if n.is_missing:
            out.append(dict(line=n.start_point[0] + 1, message=f"missing {n.type!r}"))
        elif n.type == "ERROR":
            bit = n.text.decode(errors="replace").strip().split("\n")[0][:40]
            out.append(dict(line=n.start_point[0] + 1, message=f"unexpected {bit!r}" if bit else "syntax error"))
        else:
            todo += [c for c in n.children if c.has_error or c.is_missing]
    if root.type == "program" and not out:   # the parser lets statements stand outside a class; Java does not
        out = [dict(line=c.start_point[0] + 1, message="this is outside of the class, check the { } above") for c in root.named_children
               if c.type not in _TOP][:limit]
    return sorted(out, key=lambda e: e["line"])


# ------------------------------------------------------------------ precedence

_BIN = {"*": 12, "/": 12, "%": 12, "+": 11, "-": 11, "<<": 10, ">>": 10, ">>>": 10, "<": 9, ">": 9, "<=": 9, ">=": 9,
        "==": 8, "!=": 8, "&": 7, "^": 6, "|": 5, "&&": 4, "||": 3}
_PREC = {"ternary_expression": 2, "assignment_expression": 1, "lambda_expression": 1, "unary_expression": 14,
         "cast_expression": 14, "update_expression": 14, "instanceof_expression": 9, "switch_expression": 1,
         "array_creation_expression": 15}


@lru_cache(4096)
def expr_prec(text):
    root = parse(f"class A {{ Object o = {text}; }}").root_node
    if root.has_error:
        return 99
    n = root.children[0].child_by_field_name("body").children[1].child_by_field_name("declarator").child_by_field_name("value")
    if n is None:
        return 99
    if n.type == "binary_expression":
        return _BIN[n.child_by_field_name("operator").type]
    return _PREC.get(n.type, 16)


def _need(parent, child):
    """Lowest precedence an expression may have where ``child`` sits without brackets."""
    t = parent.type
    if t == "binary_expression":
        p = _BIN[parent.child_by_field_name("operator").type]
        return p if child == parent.child_by_field_name("left") else p + 1
    if t in ("unary_expression", "cast_expression"):
        return 14
    if t in ("method_invocation", "field_access") and child == parent.child_by_field_name("object"):
        return 16
    if t == "array_access" and child == parent.child_by_field_name("array"):
        return 16
    if t == "instanceof_expression":
        return 9
    if t == "ternary_expression":
        return 3 if child == parent.child_by_field_name("condition") else 1
    return 0


# ------------------------------------------------------------------ helpers

_DOTTED = re.compile(r"[A-Za-z_$][\w$]*(\.[A-Za-z_$][\w$]*)*\Z")
_COMMENTS = ("line_comment", "block_comment")
_SPACE_BEFORE = ("java_method", "java_constructor", "java_class", "java_method_decl")
_NOT_BRACELESS = ("java_var", "java_vars", "java_comment", "java_comment_block", "java_class", "java_raw")
_NESTS = ("java_if", "java_for", "java_foreach", "java_while", "java_count", "java_count_to")


def _canon(x):
    return json.dumps(x or {}, sort_keys=True)


def _span(node):
    return node.start_byte, node.end_byte


def real(node):
    """Children without comments."""
    return [c for c in node.children if c.type not in _COMMENTS]


class _Block:
    """Collects the pieces of one block while its source node is being read."""

    def __init__(self, conv, type_, start, end, extra=None):
        self.c, self.type, self.start, self.end, self.extra = conv, type_, start, end, extra
        self.fields, self.inputs, self.holes = {}, {}, []

    def f(self, name, start, end, **hole):
        if name not in self.fields:
            self.fields[name] = self.c.src(start, end)
        self.holes.append((start, end, dict(f=name, **hole)))
        return self

    def v(self, name, node, **hole):
        paren = False
        need = _need(node.parent, node) if node.parent else 0
        while node.type == "parenthesized_expression":
            node, paren = [c for c in real(node) if c.is_named][0], True
        self.inputs[name] = dict(block=self.c.expr(node))
        self.holes.append((node.start_byte, node.end_byte, dict(v=name, p=0 if paren else need, **hole)))
        return self

    def opt(self, name, node, start, end, before):
        """A socket that may be empty, taking the text ``before`` it away as well."""
        if node is None:
            self.holes.append((start, start, dict(v=name, p=0, b=before, o=1)))
            return self
        self.v(name, node)
        s, e, h = self.holes.pop()
        h.update(o=1, b=self.c.src(start, s), a=self.c.src(e, end))
        self.holes.append((start, end, h))
        return self

    def s(self, name, items, start, end, kind="b"):
        chain, tail = self.c.chain(items, start, end)
        hid = f"{self.c.salt}{start}"
        for i, b in enumerate(chain):
            b["data"].update(h=hid, q=i)
        if chain:
            self.inputs[name] = dict(block=chain)
        one = "\n" not in self.c.src(start, end)
        own = self.c.indent(self.start)
        ci = next((b["data"]["i"] for b in chain if "\n" in b["data"]["pre"]), own + self.c.unit)
        self.holes.append((start, end, dict(s=name, k=kind, n=len(chain), one=int(one), ci=ci, t=tail, h=hid)))
        return self

    def done(self):
        segs, at = [], self.start
        for s, e, h in sorted(self.holes, key=lambda h: h[:2]):
            if s > at:
                segs.append(self.c.src(at, s))
            segs.append(h)
            at = e
        if self.end > at:
            segs.append(self.c.src(at, self.end))
        out = dict(type=self.type, data=dict(s=segs, x=_canon(self.extra), i=self.c.indent(self.start)))
        if self.fields:
            out["fields"] = self.fields
        if self.inputs:
            out["inputs"] = self.inputs
        if self.extra:
            out["extraState"] = self.extra
        return out


# ------------------------------------------------------------------ templates

_WRAP = {"stmt": ("class A { void m() { ", " } }"), "expr": ("class A { Object o = ", "; }"), "anno": ("class A { ", " void m(); }"), "member": ("class A { ", " }")}
_MODIFIERS = {"public", "protected", "private", "static", "final", "abstract", "synchronized", "volatile", "transient"}
_BODIES = ("block", "constructor_body", "class_body")
_IN_CLASS = ("program", "class_body", "interface_body", "enum_body_declarations")
_MEMBERS = {"class_declaration", "interface_declaration", "enum_declaration", "method_declaration", "constructor_declaration",
            "field_declaration", "static_initializer"}
# What the mouth of a block is, for the rules about where blocks may go
_HOLDS = {"class_declaration": "class", "interface_declaration": "class", "method_declaration": "method", "constructor_declaration": "method",
          "while_statement": "loop", "do_statement": "loop", "for_statement": "loop", "enhanced_for_statement": "loop", "if_statement": "if"}


def _mouth(node):
    """The name of the mouth $$name; that stands alone in a {...} node, or None."""
    if node.type in _BODIES and node.named_child_count == 1:
        m = re.match(r"\$\$(\w+)", node.named_children[0].text.decode())
        return m and m[1]


# A function with an "ensure" block: a check at the top, and every return below goes through it.
_ENSURED = re.compile(r"\bensure\.apply(?:As(?:Int|Long|Double))?\($")


def _ensure_java(type_, name, unit):
    """The Java before and after the condition, and the call around a returned value. None if the type has no check."""
    type_ = (type_ or "double").strip()
    if type_ in ("void", "boolean", "Boolean", "float", "byte", "short", "char"):
        return None
    small = dict(int="Int", long="Long", double="Double").get(type_)
    decl = f"{small}UnaryOperator" if small else f"UnaryOperator<{type_}>"
    return (f"{decl} ensure = returned -> {{\n{unit}if (", f") return returned;\n{unit}throw new IllegalStateException(\"{name}() may not return \" + returned);\n}};",
            f"ensure.applyAs{small}(" if small else "ensure.apply(")


def _choice(node):
    """The name of the slot in place of a word such as public; see Template._parse."""
    return node.text[2:].decode() if node.type == "marker_annotation" and node.text[1:2] == b"$" else None


def _template_node(shape, root):
    body = root.children[0].child_by_field_name("body")
    if shape == "stmt":
        return body.children[1].child_by_field_name("body").children[1]
    if shape == "expr":
        return body.children[1].child_by_field_name("declarator").child_by_field_name("value")
    if shape == "member":
        return body.children[1] if body.children[1].type in _MEMBERS else None
    return body.children[1].children[0].children[0]


class TemplateError(ValueError):
    pass


class Template:
    """A compiled block template: matches source nodes and knows its default segments."""

    def __init__(self, spec):
        self.spec = spec
        self.nodes, self.default = [], None
        for java in spec["java"]:
            raw, root, java = self._parse(spec, java)
            node = _template_node(spec["shape"], root)
            if node is None or raw[node.start_byte:node.end_byte].decode() != java:
                raise TemplateError("a block must be exactly one " + dict(stmt="statement (ending with ;)", expr="expression", anno="annotation",
                                                                          member="field, method or class")[spec["shape"]])
            self.nodes.append(node)
            segs = self._segments(raw, node)
            self.default = self.default or segs
        spec["holds"] = _HOLDS.get(self.nodes[0].type)
        names = {h.get("f") or h.get("v") or h.get("s") for h in self.default if isinstance(h, dict)}
        if names != set(spec["args"]):
            raise TemplateError(f"slots in the Java ({', '.join(sorted(names)) or 'none'}) do not match the block's slots")

    @staticmethod
    def _parse(spec, java):
        """Two kinds of slots are not Java by themselves, so the parser gets something of the same meaning:

        a choice of words such as public ($access) becomes an annotation (@$access), and the mouth of a class
        ($$body;) becomes a field ($$body $$body;).
        """
        pre, post = _WRAP[spec["shape"]]
        text = java
        for name, a in spec["args"].items():
            if a["kind"] == "opt" and {v for _, v in a["options"]} - {""} <= _MODIFIERS:
                text = re.sub(rf"(?<![\w$@.])\${name}\b(?=\s+[\w$@])", f"@${name}", text)
        mouths = [m.span() for m in re.finditer(r"\$\$\w+(?=\s*;)", text)]
        for picked in itertools.product((False, True), repeat=min(len(mouths), 4)):
            out = text
            for (s, e), member in reversed(list(zip(mouths, picked))):
                if member:
                    out = out[:e] + " " + out[s:e] + out[e:]
            raw = (pre + out + post).encode()
            root = parse(raw).root_node
            if not root.has_error:
                return raw, root, out
        raise TemplateError(f"not valid Java: {java}")

    def kind(self, name):
        try:
            return self.spec["args"][name]
        except KeyError:
            raise TemplateError(f"slot ${name} is not described") from None

    def _segments(self, raw, node):
        holes = []

        def walk(n):
            text = n.text.decode()
            name = _mouth(n)
            if name:
                self.kind(name)["kind"] = "members" if n.type == "class_body" else "body"
                holes.append((n.start_byte + 1, n.end_byte - 1, dict(s=name, k="b", n=0, one=1, ci=None, t="", h="")))
            elif _choice(n):
                self.kind(_choice(n))
                holes.append((n.start_byte, n.end_byte + (raw[n.end_byte:n.end_byte + 1] == b" "), dict(f=_choice(n), a=" ")))
            elif n.type in ("identifier", "type_identifier") and text[0] == "$":
                k = self.kind(text[1:])
                if k["kind"] == "value":
                    holes.append((n.start_byte, n.end_byte, dict(v=text[1:], p=_need(n.parent, n), d=k["default"] or "null")))
                else:
                    holes.append((n.start_byte, n.end_byte, dict(f=text[1:])))
            elif n.type == "string_literal" and re.fullmatch(r'"\$\w+"', text):
                holes.append((n.start_byte + 1, n.end_byte - 1, dict(f=text[2:-1], q=1)))
            else:
                for c in n.children:
                    walk(c)

        walk(node)
        segs, at = [], node.start_byte
        for s, e, h in holes:
            if s > at:
                segs.append(raw[at:s].decode())
            segs.append(h)
            at = e
        if node.end_byte > at:
            segs.append(raw[at:node.end_byte].decode())
        return segs

    def match(self, conv, node, start=None):
        """start: where the block begins if annotations before it are blocks of their own."""
        start = node.start_byte if start is None else start
        for t in self.nodes:
            binds = []
            if self._match(conv, t, node, binds, start) and self._consistent(conv, binds):
                b = _Block(conv, self.spec["type"], start, node.end_byte)
                for kind, name, arg in binds:
                    if kind == "v":
                        b.v(name, conv.answer(arg) if self.spec["type"] == "rule_return" and name == "VALUE" else arg, d=self.kind(name)["default"] or "null")
                    elif kind == "s":
                        conv.body(b, name, arg)
                    elif kind == "m":
                        s, e, after = arg
                        b.fields[name] = conv.src(s, e)
                        b.holes.append((s, after, dict(f=name, a=conv.src(e, after) or " ")))
                    else:
                        b.f(name, *arg, **({"q": 1} if kind == "q" else {}))
                return b.done()
        return None

    @staticmethod
    def _consistent(conv, binds):
        seen = {}
        return all(seen.setdefault(n, conv.src(*a)) == conv.src(*a) for k, n, a in binds if k in "fq")

    def _field_ok(self, conv, name, text):
        k = self.kind(name)
        if k["kind"] == "opt":
            return any(v == text for _, v in k["options"])
        if k["kind"] == "name":
            types, pattern = specs.NAME_KINDS.get(k["sub"], specs.NAME_KINDS["any"])
            if not _DOTTED.match(text):
                return False
            last = text.rsplit(".", 1)[-1]
            known = conv.types.get(last)
            if types and known and "." not in text.removeprefix("this."):
                return bool(known & types)
            return bool(re.match(pattern, last))
        return True

    def _match_modifiers(self, conv, want, have, after, binds):
        """want, have: the words before a declaration; after: where the rest of it starts."""
        i = 0
        for t in want:
            name, now = _choice(t), have[i] if i < len(have) else None
            if name:
                values = [v for _, v in self.kind(name)["options"]]
                nxt = have[i + 1].start_byte if i + 1 < len(have) else after
                if now and now.text.decode() in values:
                    binds.append(("m", name, (now.start_byte, now.end_byte, nxt)))
                    i += 1
                elif "" in values:
                    at = now.start_byte if now else after
                    binds.append(("m", name, (at, at, at)))
                else:
                    return False
            elif now and now.text == t.text:
                i += 1
            else:
                return False
        return i == len(have)

    def _match(self, conv, t, n, binds, start=0):
        text = t.text
        if t.type in ("identifier", "type_identifier") and text[:1] == b"$":
            name = text[1:].decode()
            if self.kind(name)["kind"] == "value":
                binds.append(("v", name, n))
                return True
            if not _DOTTED.match(n.text.decode(errors="replace")) or not self._field_ok(conv, name, n.text.decode()):
                return False
            binds.append(("f", name, (n.start_byte, n.end_byte)))
            return True
        if t.type != n.type:
            return False
        if t.type == "string_literal" and re.fullmatch(rb'"\$\w+"', text):
            if n.text.startswith(b'"""'):
                return False
            binds.append(("q", text[2:-1].decode(), (n.start_byte + 1, n.end_byte - 1)))
            return True
        if _mouth(t):
            binds.append(("s", _mouth(t), n))
            return True
        tc, nc = real(t), real(n)
        mods = [real(c.pop(0)) if c and c[0].type == "modifiers" else [] for c in (tc, nc)]
        if any(mods) and not (nc and self._match_modifiers(conv, mods[0], [c for c in mods[1] if c.start_byte >= start], nc[0].start_byte, binds)):
            return False
        if not tc or not nc:
            return text == n.text
        return len(tc) == len(nc) and all(self._match(conv, a, b, binds) for a, b in zip(tc, nc))


class Registry:
    """The blocks known for a project: built-in templates plus the user's own."""

    def __init__(self, custom=(), rules=False, common=False, ftc=True):
        """ftc: with the blocks for robots."""
        self.rules, self.ftc = rules, ftc
        self.templates, self.errors = {}, []
        for spec in list(custom) + specs.TEMPLATES:   # the user's blocks win
            if spec["category"] == "rules" and not rules or spec["category"].startswith("common_") and not common:
                continue
            if not ftc and (specs.CATEGORIES[spec["category"]][2] == "ftc" and spec["category"] != "rules" or spec["java"][0].startswith("Range.")):
                continue
            try:
                self.templates.setdefault(spec["type"], Template(spec))
            except (TemplateError, KeyError, IndexError, AttributeError) as e:
                self.errors.append(f"{spec.get('message', spec['type'])}: {e}")
        self.by_root = {}
        for t in self.templates.values():
            for n in t.nodes:
                lst = self.by_root.setdefault((t.spec["shape"], n.type), [])
                if t not in lst:
                    lst.append(t)
        for lst in self.by_root.values():   # blocks that accept any variable name go last
            lst.sort(key=lambda t: any(a["kind"] == "name" and specs.NAME_KINDS.get(a["sub"], (0, ".*"))[1] == ".*"
                                       for a in t.spec["args"].values()))
        self.spaced = set(_SPACE_BEFORE) | {k for k, t in self.templates.items() if t.spec["shape"] == "member" and t.nodes[0].type != "field_declaration"}
        self.annos = {"java_annotation"} | {k for k, t in self.templates.items() if t.spec["shape"] == "anno"}

    def match(self, conv, shape, node, start=None):
        for t in self.by_root.get((shape, node.type), ()):
            hit = t.match(conv, node, start)
            if hit:
                return hit
        return None

    def specs(self):
        return [t.spec for t in self.templates.values()] + specs.STRUCTURAL


# ------------------------------------------------------------------ Java -> blocks

class _EnumValues:
    """Stands in for the run of constants at the top of an enum."""
    type, is_named, children, parent = "enum_values", True, [], None

    def __init__(self, start, end):
        self.start_byte, self.end_byte = start, end


class Converter:
    def __init__(self, text, registry):
        self.b = text.encode()
        self.reg = registry
        self.salt = uuid.uuid4().hex[:6] + ":"
        self.root = parse(self.b).root_node
        self.unit = "\t" if re.search(r"^\t", text, re.M) else UNIT
        if self.unit == UNIT:   # how much deeper the line after a { usually is
            steps = [len(b) - len(a) for a, b in re.findall(r"^( *)(?:\S[^\n]*)?\{[^\n{}]*\n(?=(?:[ \t]*\n)*( +)\S)", text, re.M)]
            steps = [n for n in steps if n in (2, 3, 4, 8)]
            if steps:
                self.unit = " " * max(steps, key=steps.count)
        self.types, self.ensuring = {}, False
        self.lines = False   # for locate(): note the first and last line of each statement
        self._scan(self.root)

    def _scan(self, root):
        todo = [root]
        while todo:
            n = todo.pop()
            if n.type in ("field_declaration", "local_variable_declaration", "formal_parameter", "enhanced_for_statement"):
                ty = n.child_by_field_name("type")
                name = re.sub(r"<.*", "", ty.text.decode(), flags=re.S).rsplit(".", 1)[-1]
                for d in n.children_by_field_name("declarator") or [n]:
                    ident = d.child_by_field_name("name")
                    if ident:
                        self.types.setdefault(ident.text.decode(), set()).add(name)
            todo += n.named_children

    def src(self, a, b):
        return self.b[a:b].decode()

    def indent(self, at):
        start = self.b.rfind(b"\n", 0, at) + 1
        return re.match(rb"[ \t]*", self.b[start:at])[0].decode()

    def skip(self, at):
        return at + len(re.match(rb"\s*", self.b[at:])[0])

    # ---- stacks of statements

    def file(self):
        b = _Block(self, "java_file", 0, len(self.b))
        b.s("BODY", self.root.children, 0, len(self.b), "c")
        b.holes[0][2]["ci"] = ""
        out = b.done()
        out["data"]["u"] = self.unit
        return out

    def _pieces(self, items):
        """Splits nodes into (start, end, builder); leading annotations become blocks of their own."""
        i = 0
        while i < len(items):
            n = items[i]
            i += 1
            if n.type == "line_comment":
                last = n
                ind = self.indent(n.start_byte)
                own_line = not self.src(0, n.start_byte).rstrip(" \t") or self.src(0, n.start_byte).rstrip(" \t").endswith("\n")
                while (own_line and i < len(items) and items[i].type == "line_comment"
                       and self.src(last.end_byte, items[i].start_byte) == "\n" + ind):
                    last = items[i]
                    i += 1
                if last is n:
                    yield n.start_byte, n.end_byte, self._line_comment, n
                else:
                    yield n.start_byte, last.end_byte, lambda _, s=n.start_byte, e=last.end_byte: self.code("java_comment_block", s, e), n
            elif n.type == "block_comment":
                yield n.start_byte, n.end_byte, lambda n: self.code("java_comment_block", n.start_byte, n.end_byte), n
            elif n.is_named:
                start = n.start_byte
                if n.children and n.children[0].type == "modifiers":
                    for a in n.children[0].children:
                        if a.type in ("annotation", "marker_annotation"):
                            yield a.start_byte, a.end_byte, self.annotation, a
                            start = self.skip(a.end_byte)
                        elif a.type not in _COMMENTS:
                            start = a.start_byte
                            break
                    else:
                        start = next(c for c in n.children[1:] if c.type not in _COMMENTS).start_byte
                yield start, n.end_byte, lambda n, s=start: self.stmt(n, s), n
            # stray ";" stay in the gap between blocks and are copied as they are

    def chain(self, items, start, end):
        out, at = [], start
        for s, e, build, node in self._pieces(items):
            gap = self.src(at, s)
            if out and node.type == "line_comment" and "\n" not in gap and not gap.strip() and out[-1]["type"] not in ("java_comment", "java_comment_block"):
                out[-1]["data"]["c"] = gap + self.src(s, e)
                out[-1]["icons"] = dict(comment=dict(text=self.src(s, e)[2:].strip(), pinned=False, height=80, width=160))
                at = e
                continue
            b = build(node)
            b["data"].update(pre=gap, i=self.indent(s))
            if self.lines:
                b["lines"] = self.b.count(b"\n", 0, s) + 1, self.b.count(b"\n", 0, e) + 1
            out.append(b)
            at = e
        return out, self.src(at, end)

    def _line_comment(self, n):
        text = self.src(n.start_byte + 2, n.end_byte)
        lead, trail = len(text) - len(text.lstrip()), len(text.rstrip())
        s = n.start_byte + 2 + len(text[:lead].encode()) if trail else n.start_byte + 2
        return _Block(self, "java_comment", n.start_byte, n.end_byte).f("TEXT", s, s + len(text.strip().encode())).done()

    def code(self, type_, start, end):
        """A block whose text is kept as it is."""
        b = _Block(self, type_, start, end)
        ind, text = self.indent(start), self.src(start, end)
        flat = text.replace("\n" + ind, "\n")
        ml = _reindent_field(flat, ind) == text
        b.f("TEXT", start, end, ml=int(ml))
        if ml:
            b.fields["TEXT"] = flat
        return b.done()

    def raw(self, node, start=None):
        return self.code("java_raw", node.start_byte if start is None else start, node.end_byte)

    def annotation(self, n):
        hit = self.reg.match(self, "anno", n)
        return hit or _Block(self, "java_annotation", n.start_byte, n.end_byte).f("TEXT", n.start_byte, n.end_byte).done()

    def stmt(self, n, start):
        if start == n.start_byte:
            hit = self.reg.match(self, "stmt", n)
            if hit:
                return hit
        if n.parent and n.parent.type in _IN_CLASS:
            hit = self.reg.match(self, "member", n, start)
            if hit:
                return hit
        cond = self._ensure_cond(n)
        if cond and start == n.start_byte:
            b, self.ensuring = _Block(self, "rule_ensure", start, n.end_byte), True
            try:
                return b.v("COND", cond, d="true").done()
            finally:
                self.ensuring = False
        fn = getattr(self, "s_" + n.type, None)
        b = _Block(self, "", start, n.end_byte)
        return (fn and fn(n, b)) or self.raw(n, start)

    # ---- the "ensure" of a function

    def _ensure_cond(self, n):
        """The condition, if this statement is exactly the check that an ensure block writes."""
        fn = n.parent and n.parent.parent
        if not self.reg.rules or n.type != "local_variable_declaration" or not fn or fn.type != "method_declaration" or b" ensure " not in n.text:
            return None
        want = _ensure_java(self.src(*_span(fn.child_by_field_name("type"))), "", "")
        value = n.children_by_field_name("declarator")[0].child_by_field_name("value")
        body = value and value.type == "lambda_expression" and value.child_by_field_name("body")
        first = body and body.type == "block" and body.named_children and body.named_children[0]
        if not want or not first or first.type != "if_statement":
            return None
        cond = first.child_by_field_name("condition").named_children
        if len(cond) != 1:
            return None
        text = lambda s: re.sub(r"\s+|\"[^\"]*\"", "", s)
        before, after = self.src(n.start_byte, cond[0].start_byte), self.src(cond[0].end_byte, n.end_byte)
        return cond[0] if text(before) == text(want[0]) and text(after) == text(want[1]) else None

    def answer(self, n):
        """The value of a return, without the ensure.apply(...) around it if this function has an ensure block."""
        whole = n
        while n.type == "parenthesized_expression":
            n = next(c for c in real(n) if c.is_named)
        call = n.type == "method_invocation" and n.child_by_field_name("arguments")
        if not call or len(call.children) != 3 or not self.reg.rules or not _ENSURED.match(self.src(n.start_byte, call.start_byte + 1)):
            return whole
        inner, at = call.children[1], n.parent
        while at and at.type != "method_declaration":
            if at.type in ("lambda_expression", "class_body"):
                return whole
            at = at.parent
        body = at and at.child_by_field_name("body")
        check = body and next((c for c in body.named_children if c.end_byte < n.start_byte and self._ensure_cond(c)), None)
        want = check and _ensure_java(self.src(*_span(at.child_by_field_name("type"))), "", "")
        return inner if want and self.src(n.start_byte, call.start_byte + 1) == want[2] else whole

    # ---- bodies

    def body(self, b, name, n):
        """n is a {...} node."""
        kids = n.children
        b.s(name, self._members(n) if n.type == "class_body" else kids[1:-1], kids[0].end_byte, kids[-1].start_byte)

    def loose(self, b, name, n, after):
        """The body of if/for/while...: {...} or a single statement starting after byte ``after``."""
        if n.type == "block":
            self.body(b, name, n)
        else:
            b.s(name, [n], after, n.end_byte, "n")

    # ---- declarations

    def _mods(self, b, n, first):
        """MOD field: whatever stands between the block's start and node ``first``."""
        end = first.start_byte
        text = self.src(b.start, end)
        cut = b.start + len(text.rstrip().encode())
        b.holes.append((b.start, end, dict(f="MOD", a=self.src(cut, end) or " ")))
        b.fields["MOD"] = self.src(b.start, cut)

    def _optfield(self, b, name, start, end, limit):
        """Optional text between start and limit whose leading blank goes away with it."""
        if start == end:
            b.fields[name] = ""
            b.holes.append((limit, limit, dict(f=name, b=" ")))
        else:
            b.fields[name] = self.src(start, end)
            b.holes.append((limit, end, dict(f=name, b=self.src(limit, start))))

    def s_package_declaration(self, n, b):
        b.type = "java_package"
        first = real(n)[1]
        return b.f("NAME", first.start_byte, n.end_byte - 1).done()

    def s_import_declaration(self, n, b):
        b.type = "java_import"
        return b.f("NAME", real(n)[1].start_byte, real(n)[-2].end_byte).done()

    def s_class_declaration(self, n, b):
        b.type = "java_class"
        kw = next(c for c in n.children if c.type in ("class", "interface", "enum"))
        name, body = n.child_by_field_name("name"), n.child_by_field_name("body")
        tp = n.child_by_field_name("type_parameters")
        self._mods(b, n, kw)
        b.f("KIND", kw.start_byte, kw.end_byte)
        nend = (tp or name).end_byte
        b.f("NAME", name.start_byte, nend)
        head = [c for c in n.children if nend <= c.start_byte < body.start_byte and c.type not in _COMMENTS]
        if head:
            self._optfield(b, "HEAD", head[0].start_byte, head[-1].end_byte, nend)
        else:
            self._optfield(b, "HEAD", nend, nend, nend)
        b.s("BODY", self._members(body), body.children[0].end_byte, body.children[-1].start_byte)
        return b.done()

    s_interface_declaration = s_enum_declaration = s_class_declaration

    def _members(self, body):
        """Children of a class body; an enum's constants are grouped into one item."""
        kids = body.children[1:-1]
        consts = [c for c in kids if c.type == "enum_constant"]
        flat = [d for c in kids for d in (c.children if c.type == "enum_body_declarations" else [c])]
        if not consts:
            return flat
        start, end = consts[0].start_byte, consts[-1].end_byte
        for c in flat:   # the list also owns its last comma and closing ";"
            if c.start_byte >= end and c.type in (",", ";"):
                end = c.end_byte
                if c.type == ";":
                    break
            elif c.start_byte >= end and c.type not in _COMMENTS:
                break
        return ([c for c in flat if c.end_byte <= start] + [_EnumValues(start, end)]
                + [c for c in flat if c.start_byte >= end])

    def s_enum_values(self, n, b):
        return self.code("java_enum_values", n.start_byte, n.end_byte)

    def s_method_declaration(self, n, b):
        ctor = n.type == "constructor_declaration"
        ty, name = n.child_by_field_name("type"), n.child_by_field_name("name")
        params, body = n.child_by_field_name("parameters"), n.child_by_field_name("body")
        if n.child_by_field_name("dimensions"):
            return None
        b.type = "java_constructor" if ctor else "java_method" if body else "java_method_decl"
        self._mods(b, n, name if ctor else ty)
        if not ctor:
            b.f("TYPE", ty.start_byte, ty.end_byte)
        b.f("NAME", name.start_byte, name.end_byte)
        b.f("PARAMS", params.start_byte + 1, params.end_byte - 1)
        th = next((c for c in n.children if c.type == "throws"), None)
        at = params.end_byte
        self._optfield(b, "THROWS", th.start_byte if th else at, th.end_byte if th else at, at)
        if body:
            self.body(b, "BODY", body)
        return b.done()

    s_constructor_declaration = s_method_declaration

    def s_static_initializer(self, n, b):
        b.type = "java_static"
        self.body(b, "BODY", real(n)[1])
        return b.done()

    def s_block(self, n, b):
        b.type = "java_block"
        self.body(b, "BODY", n)
        return b.done()

    def s_local_variable_declaration(self, n, b):
        ty, decls = n.child_by_field_name("type"), n.children_by_field_name("declarator")
        self._mods(b, n, ty)
        b.f("TYPE", ty.start_byte, ty.end_byte)
        if len(decls) != 1:
            b.type = "java_vars"
            return b.f("VARS", decls[0].start_byte, decls[-1].end_byte).done()
        d = decls[0]
        b.type = "java_var"
        nend = (d.child_by_field_name("dimensions") or d.child_by_field_name("name")).end_byte
        b.f("NAME", d.start_byte, nend)
        value = d.child_by_field_name("value")
        return b.opt("INIT", value, nend, value.end_byte if value else nend, " = ").done()

    s_field_declaration = s_constant_declaration = s_local_variable_declaration

    # ---- statements

    def s_expression_statement(self, n, b):
        e = real(n)[0]
        if e.type == "assignment_expression":
            left, op = e.child_by_field_name("left"), e.child_by_field_name("operator")
            if _DOTTED.match(self.src(left.start_byte, left.end_byte)):
                b.type = "java_set"
                b.f("VAR", left.start_byte, left.end_byte)
            else:
                b.type = "java_set_ex"
                b.v("TARGET", left)
            return b.f("OP", op.start_byte, op.end_byte).v("VALUE", e.child_by_field_name("right")).done()
        if e.type == "update_expression":
            var = next(c for c in e.children if c.is_named and c.type not in _COMMENTS)
            op = next(c for c in e.children if c.type in ("++", "--"))
            if not _DOTTED.match(self.src(var.start_byte, var.end_byte)):
                return None
            b.type = "java_inc"
            return b.f("VAR", var.start_byte, var.end_byte).f("OP", op.start_byte, op.end_byte).done()
        if e.type == "method_invocation":
            return self._call(e, b, "java_call_stmt")
        b.type = "java_expr_stmt"
        return b.v("EXPR", e).done()

    def s_explicit_constructor_invocation(self, n, b):
        kids = real(n)
        if len(kids) != 3:
            return None
        b.type, b.extra = "java_call_stmt", dict(n=0, o=0)
        b.f("NAME", kids[0].start_byte, kids[0].end_byte)
        return self._args(b, n.child_by_field_name("arguments")).done()

    def s_return_statement(self, n, b):
        b.type = "java_return"
        kids = [c for c in real(n) if c.is_named]
        at = n.start_byte + len("return")
        if kids and self.answer(kids[0]) != kids[0]:
            return b.v("VALUE", self.answer(kids[0]), d="0").done()
        return b.opt("VALUE", kids[0] if kids else None, at, kids[0].end_byte if kids else at, " ").done()

    def s_throw_statement(self, n, b):
        b.type = "java_throw"
        return b.v("VALUE", real(n)[1]).done()

    def _cond(self, b, n):
        return b.v("COND", n.child_by_field_name("condition"), d="false")

    def s_if_statement(self, n, b):
        b.type, i = "java_if", 0
        while True:
            cond, then = n.child_by_field_name("condition"), n.child_by_field_name("consequence")
            b.v(f"IF{i}", cond, d="false")
            self.loose(b, f"DO{i}", then, cond.end_byte)
            alt = n.child_by_field_name("alternative")
            if alt is None or alt.type != "if_statement":
                break
            n, i = alt, i + 1
        if alt is not None:
            kw = next(c for c in n.children if c.type == "else")
            self.loose(b, "ELSE", alt, kw.end_byte)
        b.extra = dict(e=i, l=int(alt is not None))
        return b.done()

    def s_while_statement(self, n, b):
        b.type = "java_while"
        self._cond(b, n)
        self.loose(b, "BODY", n.child_by_field_name("body"), n.child_by_field_name("condition").end_byte)
        return b.done()

    def s_do_statement(self, n, b):
        b.type = "java_do"
        self.loose(b, "BODY", n.child_by_field_name("body"), n.start_byte + 2)
        return self._cond(b, n).done()

    def s_for_statement(self, n, b):
        b.type = "java_for"
        kids, body = n.children, n.child_by_field_name("body")
        start = next(c for c in kids if c.type == "(").end_byte
        close = [c for c in kids if c.type == ")" and c.start_byte < body.start_byte][-1]
        init = n.children_by_field_name("init")
        cond = n.child_by_field_name("condition")
        semis = [c for c in kids if c.type == ";" and c.start_byte < close.start_byte]
        if init and init[0].type == "local_variable_declaration":
            iend, cstart = init[0].end_byte - 1, init[0].end_byte
        else:
            iend, cstart = semis[0].start_byte, semis[0].end_byte
        b.f("INIT", start, iend)
        b.opt("COND", cond, cstart, cond.end_byte if cond else cstart, " ")
        ups = n.children_by_field_name("update")
        cend = semis[-1].end_byte
        self._optfield(b, "UPDATE", ups[0].start_byte if ups else cend, ups[-1].end_byte if ups else cend, cend)
        self.loose(b, "BODY", body, close.end_byte)
        return b.done()

    def s_enhanced_for_statement(self, n, b):
        b.type = "java_foreach"
        name, ty = n.child_by_field_name("name"), n.child_by_field_name("type")
        start = self.skip(next(c for c in n.children if c.type == "(").end_byte)
        b.f("TYPE", start, ty.end_byte).f("NAME", name.start_byte, name.end_byte)
        b.v("ITER", n.child_by_field_name("value"))
        close = [c for c in n.children if c.type == ")"][0]
        self.loose(b, "BODY", n.child_by_field_name("body"), close.end_byte)
        return b.done()

    def s_try_statement(self, n, b):
        b.type, res, c = "java_try", n.child_by_field_name("resources"), 0
        fin = 0
        if res:
            b.f("RES", res.start_byte + 1, res.end_byte - 1)
        self.body(b, "BODY", n.child_by_field_name("body"))
        for k in n.children:
            if k.type == "catch_clause":
                p = next(x for x in k.children if x.type == "catch_formal_parameter")
                b.f(f"EX{c}", p.start_byte, p.end_byte)
                self.body(b, f"CATCH{c}", k.child_by_field_name("body"))
                c += 1
            elif k.type == "finally_clause":
                self.body(b, "FINALLY", next(x for x in k.children if x.type == "block"))
                fin = 1
        b.extra = dict(c=c, f=fin, r=int(bool(res)))
        return b.done()

    s_try_with_resources_statement = s_try_statement

    def s_switch_expression(self, n, b):
        b.type = "java_switch"
        b.v("EXPR", n.child_by_field_name("condition"))
        self.body(b, "BODY", n.child_by_field_name("body"))
        return b.done()

    def s_switch_block_statement_group(self, n, b):
        b.type = "java_case"
        colon = [c for c in n.children if c.type == ":"][-1]
        b.f("LABEL", n.start_byte, self.b[:colon.start_byte].rstrip().__len__())
        b.s("BODY", [c for c in n.children if c.start_byte >= colon.end_byte], colon.end_byte, n.end_byte, "c")
        return b.done()

    def s_switch_rule(self, n, b):
        b.type = "java_arrow"
        kids = real(n)
        b.f("LABEL", kids[0].start_byte, kids[0].end_byte)
        self.loose(b, "BODY", kids[2], kids[1].end_byte)
        return b.done()

    # ---- expressions

    def expr(self, n):
        hit = self.reg.match(self, "expr", n)
        if hit:
            return hit
        text = self.src(n.start_byte, n.end_byte)
        b = _Block(self, "", n.start_byte, n.end_byte)
        fn = getattr(self, "e_" + n.type, None)
        if n.type in ("identifier", "this", "field_access", "class_literal", "method_reference") and re.match(
                r"[\w$]+(\.[\w$]+)*(::\w+)?\Z", text):
            if self.ensuring and text == "returned":
                b.type = "rule_result"
                return b.done()
            b.type = "java_name"
            return b.f("NAME", n.start_byte, n.end_byte).done()
        if re.fullmatch(r"-?\s*[\d.][\w.]*([eE][+-]?\d+[fFdD]?)?", text) and not n.child_by_field_name("operator") or (
                n.type == "unary_expression" and re.fullmatch(r"-[\d.][\w.]*", text)):
            b.type = "java_number"
            return b.f("V", n.start_byte, n.end_byte).done()
        return (fn and fn(n, b)) or self.code("java_raw_expr", n.start_byte, n.end_byte)

    def e_string_literal(self, n, b):
        if n.text.startswith(b'"""'):
            return None
        b.type = "java_string"
        return b.f("V", n.start_byte + 1, n.end_byte - 1, q=1).done()

    def e_true(self, n, b):
        b.type = "java_bool"
        return b.f("V", n.start_byte, n.end_byte).done()

    e_false = e_true

    def e_null_literal(self, n, b):
        b.type = "java_null"
        return b.done()

    def e_binary_expression(self, n, b):
        op = n.child_by_field_name("operator")
        p = _BIN[op.type]
        b.type = "java_logic" if p in (3, 4) else "java_compare" if p in (8, 9) else "java_math"
        d = "true" if p in (3, 4) else "0"
        return (b.v("A", n.child_by_field_name("left"), d=d).f("OP", op.start_byte, op.end_byte)
                .v("B", n.child_by_field_name("right"), d=d).done())

    def e_unary_expression(self, n, b):
        op, arg = n.child_by_field_name("operator"), n.child_by_field_name("operand")
        if op.type == "!":
            b.type = "java_not"
            return b.v("A", arg, d="true").done()
        b.type = "java_unary"
        return b.f("OP", op.start_byte, op.end_byte).v("A", arg, d="0").done()

    def e_ternary_expression(self, n, b):
        b.type = "java_ternary"
        return (b.v("COND", n.child_by_field_name("condition"), d="true").v("A", n.child_by_field_name("consequence"))
                .v("B", n.child_by_field_name("alternative")).done())

    def e_cast_expression(self, n, b):
        tys = n.children_by_field_name("type")
        b.type = "java_cast"
        return b.f("TYPE", tys[0].start_byte, tys[-1].end_byte).v("A", n.child_by_field_name("value"), d="0").done()

    def e_instanceof_expression(self, n, b):
        kids = real(n)
        b.type = "java_instanceof"
        return b.v("A", kids[0]).f("TYPE", kids[2].start_byte, n.end_byte).done()

    def e_array_access(self, n, b):
        b.type = "java_index"
        return b.v("ARR", n.child_by_field_name("array")).v("IDX", n.child_by_field_name("index"), d="0").done()

    def e_field_access(self, n, b):
        if len(real(n)) != 3:
            return None
        b.type, f = "java_field", n.child_by_field_name("field")
        return b.v("OBJ", n.child_by_field_name("object")).f("NAME", f.start_byte, f.end_byte).done()

    def e_method_invocation(self, n, b):
        return self._call(n, b, "java_call")

    def _call(self, n, b, type_):
        obj, name = n.child_by_field_name("object"), n.child_by_field_name("name")
        if n.child_by_field_name("type_arguments") or any(c.type == "super" for c in n.children) and obj and obj.type != "super":
            return None
        b.type = type_
        whole = _DOTTED.match(self.src(n.start_byte, name.end_byte))
        b.extra = dict(n=0, o=int(not whole))
        if whole:
            b.f("NAME", n.start_byte, name.end_byte)
        else:
            b.v("OBJ", obj).f("NAME", name.start_byte, name.end_byte)
        return self._args(b, n.child_by_field_name("arguments")).done()

    def _args(self, b, args):
        kids = [c for c in args.named_children if c.type not in _COMMENTS]
        for i, a in enumerate(kids):
            b.v(f"ARG{i}", a)
        b.extra["n"] = len(kids)
        return b

    def e_object_creation_expression(self, n, b):
        ty, args = n.child_by_field_name("type"), n.child_by_field_name("arguments")
        body = next((c for c in n.children if c.type == "class_body"), None)
        if real(n)[0].type != "new" or n.child_by_field_name("type_arguments"):
            return None
        b.type, b.extra = "java_anon" if body else "java_new", dict(n=0)
        self._args(b.f("TYPE", ty.start_byte, ty.end_byte), args)
        if body:
            b.s("BODY", self._members(body), body.children[0].end_byte, body.children[-1].start_byte)
        return b.done()

    def e_array_creation_expression(self, n, b):
        ty, val = n.child_by_field_name("type"), n.child_by_field_name("value")
        dims = n.children_by_field_name("dimensions")
        if val and len(dims) == 1 and dims[0].text == b"[]":
            b.type, b.extra = "java_array_new", dict(n=0)
            return self._args(b.f("TYPE", ty.start_byte, ty.end_byte), val).done()
        if not val and len(dims) == 1 and dims[0].type == "dimensions_expr" and len(real(dims[0])) == 3:
            b.type = "java_new_array"
            return b.f("TYPE", ty.start_byte, ty.end_byte).v("SIZE", real(dims[0])[1], d="1").done()
        return None

    def e_array_initializer(self, n, b):
        b.type, b.extra = "java_array", dict(n=0)
        return self._args(b, n).done()

    def e_lambda_expression(self, n, b):
        p, body = n.child_by_field_name("parameters"), n.child_by_field_name("body")
        b.f("PARAMS", p.start_byte, p.end_byte)
        if body.type == "block":
            b.type = "java_lambda_block"
            self.body(b, "BODY", body)
        else:
            b.type = "java_lambda"
            b.v("BODY", body)
        return b.done()


# ------------------------------------------------------------------ blocks -> Java

def _F(name, **k):
    return dict(f=name, **k)


def _V(name, p=0, d="null", **k):
    return dict(v=name, p=p, d=d, **k)


def _S(name, k="b", ci=None):
    return dict(s=name, k=k, n=0, one=1, ci=ci, t="", h="")


_MOD = _F("MOD", a=" ")
_SIMPLE = {
    "rule_result": ["returned"],
    "java_file": [_S("BODY", "c", "")],
    "java_package": ["package ", _F("NAME"), ";"],
    "java_import": ["import ", _F("NAME"), ";"],
    "java_class": [_MOD, _F("KIND"), " ", _F("NAME"), _F("HEAD", b=" "), " {", _S("BODY"), "}"],
    "java_enum_values": [_F("TEXT", ml=1)],
    "java_annotation": [_F("TEXT")],
    "java_method": [_MOD, _F("TYPE", a=" "), _F("NAME"), "(", _F("PARAMS"), ")", _F("THROWS", b=" "), " {", _S("BODY"), "}"],
    "java_method_decl": [_MOD, _F("TYPE", a=" "), _F("NAME"), "(", _F("PARAMS"), ")", _F("THROWS", b=" "), ";"],
    "java_constructor": [_MOD, _F("NAME"), "(", _F("PARAMS"), ")", _F("THROWS", b=" "), " {", _S("BODY"), "}"],
    "java_static": ["static {", _S("BODY"), "}"],
    "java_block": ["{", _S("BODY"), "}"],
    "java_return": ["return", _V("VALUE", b=" ", o=1), ";"],
    "java_var": [_MOD, _F("TYPE"), " ", _F("NAME"), _V("INIT", b=" = ", o=1), ";"],
    "java_vars": [_MOD, _F("TYPE"), " ", _F("VARS"), ";"],
    "java_set": [_F("VAR"), " ", _F("OP"), " ", _V("VALUE"), ";"],
    "java_set_ex": [_V("TARGET"), " ", _F("OP"), " ", _V("VALUE"), ";"],
    "java_inc": [_F("VAR"), _F("OP"), ";"],
    "java_name": [_F("NAME")],
    "java_ternary": [_V("COND", 3, "true"), " ? ", _V("A", 1), " : ", _V("B", 1)],
    "java_not": ["!", _V("A", 14, "true")],
    "java_bool": [_F("V")],
    "java_null": ["null"],
    "java_instanceof": [_V("A", 9), " instanceof ", _F("TYPE")],
    "java_switch": ["switch (", _V("EXPR"), ") {", _S("BODY"), "}"],
    "java_case": [_F("LABEL"), ":", _S("BODY", "c")],
    "java_arrow": [_F("LABEL"), " -> {", _S("BODY"), "}"],
    "java_while": ["while (", _V("COND", d="false"), ") {", _S("BODY"), "}"],
    "java_do": ["do {", _S("BODY"), "} while (", _V("COND", d="false"), ");"],
    "java_for": ["for (", _F("INIT"), ";", _V("COND", b=" ", o=1), ";", _F("UPDATE", b=" "), ") {", _S("BODY"), "}"],
    "java_foreach": ["for (", _F("TYPE"), " ", _F("NAME"), " : ", _V("ITER"), ") {", _S("BODY"), "}"],
    "java_throw": ["throw ", _V("VALUE"), ";"],
    "java_number": [_F("V")],
    "java_unary": [_F("OP"), _V("A", 14, "0")],
    "java_cast": ["(", _F("TYPE"), ") ", _V("A", 14, "0")],
    "java_string": ['"', _F("V", q=1), '"'],
    "java_index": [_V("ARR", 16), "[", _V("IDX", d="0"), "]"],
    "java_field": [_V("OBJ", 16), ".", _F("NAME")],
    "java_new_array": ["new ", _F("TYPE"), "[", _V("SIZE", d="1"), "]"],
    "java_lambda": [_F("PARAMS"), " -> ", _V("BODY")],
    "java_lambda_block": [_F("PARAMS"), " -> {", _S("BODY"), "}"],
    "java_expr_stmt": [_V("EXPR"), ";"],
    "java_comment": ["//", _F("TEXT", b=" ")],
    "java_comment_block": [_F("TEXT", ml=1)],
    "java_raw": [_F("TEXT", ml=1)],
    "java_raw_expr": [_F("TEXT", ml=1)],
}


def _arg_segs(n):
    out = []
    for i in range(n):
        out += [", "] * (i > 0) + [_V(f"ARG{i}")]
    return out


def _default(b, reg):
    t, x = b["type"], b.get("extraState") or {}
    if t in _SIMPLE:
        return _SIMPLE[t]
    if t in reg.templates:
        return reg.templates[t].default
    if t in ("java_math", "java_compare", "java_logic"):
        op = b["fields"]["OP"]
        p, d = _BIN.get(op, 11), "true" if t == "java_logic" else "0"
        return [_V("A", p, d), " ", _F("OP"), " ", _V("B", p + 1, d)]
    args = _arg_segs(int(x.get("n", 0)))
    if t in ("java_call", "java_call_stmt"):
        obj = [_V("OBJ", 16), "."] if x.get("o") else []
        return obj + [_F("NAME"), "("] + args + [")"] + [";"] * (t == "java_call_stmt")
    if t == "java_new":
        return ["new ", _F("TYPE"), "("] + args + [")"]
    if t == "java_anon":
        return ["new ", _F("TYPE"), "("] + args + [") {", _S("BODY"), "}"]
    if t == "java_array":
        return ["{"] + args + ["}"]
    if t == "java_array_new":
        return ["new ", _F("TYPE"), "[] {"] + args + ["}"]
    if t == "java_if":
        out = ["if (", _V("IF0", d="false"), ") {", _S("DO0"), "}"]
        for i in range(1, int(x.get("e", 0)) + 1):
            out += [" else if (", _V(f"IF{i}", d="false"), ") {", _S(f"DO{i}"), "}"]
        return out + ([" else {", _S("ELSE"), "}"] if x.get("l") else [])
    if t == "java_try":
        out = ["try "] + (["(", _F("RES"), ") "] if x.get("r") else []) + ["{", _S("BODY"), "}"]
        for i in range(int(x.get("c", 0))):
            out += [" catch (", _F(f"EX{i}"), ") {", _S(f"CATCH{i}"), "}"]
        return out + ([" finally {", _S("FINALLY"), "}"] if x.get("f") else [])
    raise ValueError(f"unknown block {t!r}")


def _reindent_field(text, ind):
    return re.sub(r"\n(?=[^\n])", lambda _: "\n" + ind, text)


def _quote(text):
    """Makes text typed into a block safe between double quotes, keeping existing escapes."""
    out = re.sub(r'\\.|"|\n', lambda m: {'"': '\\"', "\n": "\\n"}.get(m[0], m[0]), text, flags=re.S)
    return out + "\\" if len(re.search(r"\\*\Z", text)[0]) % 2 else out


def _child(b, name):
    c = (b.get("inputs") or {}).get(name) or {}
    return c.get("block") or c.get("shadow")


class Writer:
    def __init__(self, registry):
        self.reg = registry
        self.unit = UNIT
        self.fn = self.check = None   # the function being written, and the call its ensure block puts around returned values

    def file(self, b):
        self.unit = _data(b).get("u", UNIT)
        return self.render(b, "")

    def render(self, b, ind):
        t = b["type"]
        if t not in ("java_method", "java_constructor", "java_class", "java_lambda", "java_lambda_block", "java_anon"):
            return self._render(b, ind)
        before = self.fn, self.check
        self.fn, self.check = (b if t == "java_method" else None), None
        try:
            return self._render(b, ind)
        finally:
            self.fn, self.check = before

    def _ensure(self, b, segs):
        """The pieces of an ensure block. They depend on the function it is in."""
        fields = (self.fn or {}).get("fields") or {}
        top = self.fn and any(k is b for k in _child(self.fn, "BODY") or ())
        new = _ensure_java(fields.get("TYPE") if top else None, fields.get("NAME", "This function"), self.unit)
        new = new or _ensure_java("double", fields.get("NAME", "This function"), self.unit)
        if top and not self.check:
            self.check = new[2]
        flat = lambda s: re.sub(r"\s+", "", s)
        if segs and len(segs) == 3 and flat(segs[0]) == flat(new[0]) and flat(segs[2]) == flat(new[1]):
            return segs
        return [new[0], _V("COND", 0, "true"), new[1]]

    def _returned(self, b, segs):
        """Puts the check around the value of a return, or takes it away when the ensure block is gone."""
        i = next((i for i, h in enumerate(segs) if isinstance(h, dict) and h.get("v") == "VALUE"), None)
        if i is None:
            return segs
        pre, post = segs[i - 1] if i and isinstance(segs[i - 1], str) else "", segs[i + 1] if len(segs) > i + 1 and isinstance(segs[i + 1], str) else ""
        old = _ENSURED.search(pre)
        if (old[0] if old else None) == self.check or not old and _child(b, "VALUE") is None:
            return segs
        if old:
            pre, post = pre[:old.start()], post[1:]
        if self.check:
            pre, post = pre + segs[i].get("b", "") + self.check, ")" + post
        return segs[:i - 1] + [pre, dict({k: v for k, v in segs[i].items() if k not in ("b", "o")}, p=0), post] + segs[i + 2:]

    def _render(self, b, ind):
        d = _data(b)
        want = {n for n in (b.get("inputs") or {}) if _child(b, n)} | set(b.get("fields") or {})
        have = {h.get("f") or h.get("v") or h.get("s") for h in d.get("s", ()) if isinstance(h, dict)}
        if d and d.get("x") == _canon(b.get("extraState")) and want <= have and d.get("t", b["type"]) == b["type"]:
            segs, old = d["s"], d["i"]
        else:
            segs, old = _default(b, self.reg) if b["type"] != "rule_ensure" else None, ""
        if b["type"] == "rule_ensure":
            was, segs = segs, self._ensure(b, segs)
            old = old if segs is was else ""
        elif b["type"] in ("java_return", "rule_return"):
            segs = self._returned(b, segs)
        same = old == ind

        def lit(s):
            return s if same else s.replace("\n" + old, "\n" + ind)

        out = ""
        for i, h in enumerate(segs):
            if isinstance(h, str):
                out += lit(h)
            elif "f" in h:
                text = str((b.get("fields") or {}).get(h["f"], ""))
                if h.get("q"):
                    text = _quote(text)
                elif h.get("ml"):
                    text = _reindent_field(text, ind)
                if text:
                    out += lit(h.get("b", "")) + text + lit(h.get("a", ""))
            elif "v" in h:
                kid = _child(b, h["v"])
                if kid is None and h.get("o"):
                    continue
                text = self.render(kid, self._expr_indent(kid, old, ind)) if kid else h.get("d", "null")
                if h["p"] and expr_prec(text) < h["p"] or (text[:1] in "+-" and out[-1:] == text[:1]):
                    text = f"({text})"
                out += lit(h.get("b", "")) + text + lit(h.get("a", ""))
            else:
                last = not any(isinstance(x, dict) and "s" in x for x in segs[i + 1:])
                out += self.stack(b, h, old, ind, last)
        return out

    @staticmethod
    def _expr_indent(kid, old, ind):
        """Expressions keep their own continuation indent relative to the statement they sit in."""
        i = _data(kid).get("i")
        if i is None:
            return ind
        return ind + i[len(old):] if i.startswith(old) else i

    def stack(self, b, h, old, ind, last):
        kids = _child(b, h["s"]) or []
        if isinstance(kids, dict):
            kids = [kids]
        kind, hid = h["k"], h["h"]

        def move(i):
            return ind + i[len(old):] if i.startswith(old) else i

        mine = [bool(hid) and _data(k).get("h") == hid for k in kids]
        keep = h["n"] > 0 and bool(kids) and (not h["one"] or (len(kids) == h["n"] and all(mine)))
        if kind == "n":
            keep = keep and len(kids) == 1 and mine[0] and kids[0]["type"] not in _NOT_BRACELESS and (last or kids[0]["type"] not in _NESTS)
            if not kids and h["n"] == 0:
                return h["t"]
        if not kids:
            t = h["t"] if "\n" in h["t"] or not h["n"] else ""
            return " {}" if kind == "n" else "" if kind == "c" and (h["n"] or not hid) else t.replace("\n" + old, "\n" + ind) or ("\n" + ind if not hid else "")
        ci = ind + self.unit if h["ci"] is None else move(h["ci"])
        if kind == "n" and not keep:
            ci = ind + self.unit
        out, prev, prev_kid, annos = "", None, None, self._annos()
        for k, own in zip(kids, mine):
            d = _data(k)
            own = own and keep
            pre, at = d.get("pre", ""), move(d["i"]) if own else ci
            pushed = own and prev_kid and d["q"] == 0   # it was the first, and now something new is above it
            follows = own and not pushed and d["q"] == (0 if prev is None else prev + 1)
            if own and at == d["i"] and ("\n" in pre or follows) and not (prev_kid and "\n" not in pre and _line_end(prev_kid)):
                gap = pre
            elif own and follows and "\n" not in pre and not (prev_kid and _line_end(prev_kid)):
                gap = pre
            else:
                lines = pre.count("\n") if "pre" in d and not (pushed and "\n" not in pre) else (
                    2 if (k["type"] in self.reg.spaced or k["type"] in annos) and prev_kid and prev_kid["type"] not in annos else 1)
                gap = "\n" * max(1, lines) + at
                if prev_kid is None:
                    gap = "" if b["type"] == "java_file" else "\n" + at
            out += gap + self.render(k, at) + self._trail(k)
            prev, prev_kid = (d["q"] if own else None), k
        tail = h["t"].replace("\n" + old, "\n" + ind)
        if kind == "n":
            return out if keep else " {" + out + "\n" + ind + "}"
        if kind == "c":
            return out + (tail if keep or b["type"] == "java_file" else "")
        if not keep or ("\n" not in tail and _line_end(kids[-1])):
            tail = "\n" + ind
        return out + tail

    def _annos(self):
        return self.reg.annos

    @staticmethod
    def _trail(b):
        note = ((b.get("icons") or {}).get("comment") or {}).get("text", "")
        old = _data(b).get("c", "")
        if old and old.lstrip()[2:].strip() == note:
            return old
        note = " ".join(note.split())
        return f"  // {note}" if note else ""


def _line_end(b):
    """Does the Java of this block end in a // comment (so a line break must follow)?"""
    if Writer._trail(b) or b["type"] == "java_comment":
        return True
    if b["type"] == "java_comment_block":
        return str(b["fields"].get("TEXT", "")).rsplit("\n", 1)[-1].lstrip().startswith("//")
    if b["type"] == "java_case":
        kids = _child(b, "BODY") or []
        return bool(kids) and _line_end(kids[-1])
    return False


def _data(b):
    d = b.get("data")
    if isinstance(d, str):
        try:
            d = b["data"] = json.loads(d)
        except ValueError:
            d = b["data"] = {}
    return d or {}


# ------------------------------------------------------------------ public API

def _pack(b):
    """Serialises the data dicts, as Blockly keeps ``data`` as a string."""
    if isinstance(b, list):
        for x in b:
            _pack(x)
        return b
    b["data"] = json.dumps(b["data"], separators=(",", ":"))
    for i in (b.get("inputs") or {}).values():
        _pack(i["block"])
    return b


def java_to_blocks(text, registry):
    """-> (block or None, errors)"""
    conv = Converter(text, registry)
    errors = syntax_errors(conv.root)
    if errors or conv.root.has_error:
        return None, errors or [dict(line=1, message="syntax error")]
    return _pack(conv.file()), []


def locate(text, line, registry):
    """The way from the file block to the smallest statement on a line: [[name of the input, how many blocks down], ...]. None if there is none."""
    conv = Converter(text, registry)
    if conv.root.has_error:
        return None
    conv.lines = True
    top = conv.file()

    def way(b):
        for name, i in b.get("inputs", {}).items():
            kids = i["block"] if isinstance(i["block"], list) else [i["block"]]
            for n, kid in enumerate(kids):
                a, z = kid.get("lines", (0, 1 << 30))
                if a <= line <= z:
                    deeper = way(kid)
                    if deeper is not None or "lines" in kid:
                        return [[name, n], *(deeper or [])]
        return None

    return way(top)


def blocks_to_java(block, registry):
    return Writer(registry).file(block)


def typed(java, registry):
    """Java that the user typed, to put somewhere in a file.

    -> dict(imports: [names], kind: "command" or "member", blocks) or dict(error).
    """
    imports = []

    def note(m):
        imports.append(m[1].strip())
        return ""
    java = re.sub(r"^[ \t]*import[ \t]+((?:static[ \t]+)?[\w.]+(?:\.\*)?)[ \t]*;[ \t]*\n?", note, java.replace("\r\n", "\n"), flags=re.M).strip("\n")
    if not java.strip():
        return dict(imports=imports, kind="command", blocks=[]) if imports else dict(error="Write some Java first.")
    first = None
    for pre, post, kind in (("class A { void m() {\n", "\n} }", "command"), ("class A {\n\n", "\n}", "member")):
        for end in ("", ";"):   # a forgotten ; at the end
            conv = Converter(pre + java + end + post, registry)
            top = conv.root.named_children
            if conv.root.has_error or len(top) != 1:
                first = first or [dict(e, line=e["line"] - pre.count("\n")) for e in syntax_errors(conv.root)]
                continue
            inner = top[0].child_by_field_name("body").named_children
            if kind == "command" and (len(inner) != 1 or any(c.type in _MEMBERS for c in inner[0].child_by_field_name("body").named_children)):
                continue   # a class inside a method is allowed in Java, but it is not what is meant
            if kind == "command" and any(re.match(r"(private|public|protected|static)\b", c.text.decode()) for c in inner[0].child_by_field_name("body").named_children):
                continue   # the parser lets a variable in a method be private; Java does not
            out = _pack(conv.file())["inputs"]["BODY"]["block"][0]["inputs"]["BODY"]["block"]
            return dict(imports=imports, kind=kind, blocks=out[0]["inputs"]["BODY"]["block"] if kind == "command" else out)
    lines = java.count("\n") + 1
    e = first[0] if first else dict(line=1, message="this does not fit in one place")
    return dict(error=f"Line {min(max(e['line'], 1), lines)}: {e['message']}. Write commands, or whole functions, but not both at once.")


def snippet(java, registry):
    """Palette entry for a piece of Java: no source data, literals as replaceable shadows."""
    if isinstance(java, dict):
        return copy.deepcopy(java)
    def inside(b):   # the class or method around it may be shown as a block of the user's own
        return next(i["block"] for i in b["inputs"].values() if isinstance(i["block"], list))

    shape = {"@m ": "m", "@e ": "expr"}.get(java[:3], "stmt")
    java = java[3:] if java[0] == "@" and java[1:3] in ("m ", "e ") else java
    if shape == "expr":
        pre, post = _WRAP["expr"]
        conv = Converter(pre + java + post, registry)
        out = conv.expr(_template_node("expr", conv.root))
    else:
        pre, post = ("class A { void m() {\n", "\n} }") if shape == "stmt" else ("", "")
        conv = Converter(pre + java + post, registry)
        if shape == "m" and conv.root.has_error or shape == "m" and not re.search(r"\b(class|import|enum)\b", java.split("{")[0]):
            bare = java.startswith("@") and "\n" not in java   # an annotation needs something to sit on
            conv = Converter("class MyClass {\n" + java + "\nvoid x();" * bare + "\n}", registry)
            out = inside(conv.file()["inputs"]["BODY"]["block"][0])
            out = out[:1] if bare else out
        else:
            out = conv.file()["inputs"]["BODY"]["block"]
            if shape == "stmt":
                out = inside(inside(out[0])[0])
    if conv.root.has_error:
        raise ValueError(f"bad snippet: {java}")

    def strip(b):
        if isinstance(b, list):
            return [strip(x) for x in b]
        b.pop("data", None)
        for i in (b.get("inputs") or {}).values():
            kid = strip(i.pop("block"))
            shadow = isinstance(kid, dict) and kid["type"] in ("java_number", "java_string", "java_bool")
            i["shadow" if shadow else "block"] = kid
        return b

    return strip(out)


def template_example(spec):
    """Java for a template block with its default values, or None for anything unusual."""
    java = spec["java"][0]
    for name, a in spec["args"].items():
        java = re.sub(rf"\$\$ *{name} *;", "", java)
        java = re.sub(rf"\${name}\b", lambda _: a["default"] if a["kind"] == "opt" else a["default"] or "x", java)
    return {"stmt": "", "expr": "@e ", "anno": "@m ", "member": "@m "}[spec["shape"]] + java


def missing_imports(text, project_classes=(), ftc=True):
    """Known FTC/Java classes that are used but not imported. ftc: False for only those of Java."""
    root = parse(text).root_node
    used, have, stars, package = set(), set(project_classes), set(), ""
    todo = [root]
    while todo:
        n = todo.pop()
        if n.type == "import_declaration":
            name = re.sub(r"^import\s+(static\s+)?|\s*;$", "", n.text.decode())
            (stars if name.endswith(".*") else have).add(name[:-2] if name.endswith(".*") else name.rsplit(".", 1)[-1])
            continue
        if n.type == "package_declaration":
            package = n.text.decode()[7:-1].strip()
            continue
        if n.type in ("class_declaration", "interface_declaration", "enum_declaration"):
            have.add(n.child_by_field_name("name").text.decode())
        if n.type == "type_identifier" and n.parent.type != "scoped_type_identifier":
            used.add(n.text.decode())
        elif n.type == "identifier" and (n.parent.type in ("marker_annotation", "annotation") or (
                n.parent.type in ("field_access", "method_invocation") and n == n.parent.child_by_field_name("object"))):
            used.add(n.text.decode())
        elif n.type == "scoped_type_identifier":
            todo.append(n.named_children[0])
            used.add(n.text.decode().split(".")[0])
            continue
        todo += n.named_children
    known = specs.KNOWN_IMPORTS if ftc else {k: v for k, v in specs.KNOWN_IMPORTS.items() if v.startswith("java.")}
    return sorted(known[u] for u in used - have if u in known and known[u].rsplit(".", 1)[0] not in stars | {package})
