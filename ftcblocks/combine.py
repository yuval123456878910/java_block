"""Puts several OpMode files into one.

The FTC SDK accepts OpModes that are ``public static`` classes inside another class
(AnnotatedOpModeClassFilter), so each file's classes move into one outer class.  Anything
that could change what the code means is refused with an explanation.
"""

import re

from .convert import parse, syntax_errors

_TYPES = ("class_declaration", "interface_declaration", "enum_declaration", "record_declaration", "annotation_type_declaration")
_COMMENTS = ("line_comment", "block_comment")


class CombineError(ValueError):
    pass


def _text(n):
    return n.text.decode()


def is_opmode(text):
    """Does this file hold a class marked @TeleOp or @Autonomous?"""
    for n in parse(text).root_node.children:
        if n.type == "class_declaration" and n.children[0].type == "modifiers":
            for a in n.children[0].children:
                if a.type in ("annotation", "marker_annotation") and _text(a.child_by_field_name("name")).rsplit(".")[-1] in ("TeleOp", "Autonomous"):
                    return True
    return False


def names_used(text):
    """Every identifier in the code (not in comments or strings)."""
    out, todo = set(), [parse(text).root_node]
    while todo:
        n = todo.pop()
        if n.type in ("identifier", "type_identifier"):
            out.add(_text(n))
        todo += n.children
    return out


class _File:
    def __init__(self, name, text):
        self.name, self.package = name, ""
        self.head, self.imports, self.types, self.declared = [], [], [], set()
        root = parse(text).root_node
        errors = syntax_errors(root)
        if errors:
            raise CombineError(f"{name} has a Java error on line {errors[0]['line']}. Fix it first.")
        src, kids, waiting, started = text.encode(), root.children, [], False
        prev_end = 0
        for n in kids:
            same_line = b"\n" not in src[prev_end:n.start_byte]
            if n.type in _COMMENTS:
                if same_line and self.types and not waiting:   # a remark after the closing brace
                    self.types[-1] += " " + _text(n)
                elif started:
                    waiting.append(_text(n))
                else:
                    self.head.append(_text(n))
            elif n.type == "package_declaration":
                self.package, started = re.sub(r"\s", "", _text(n)[7:-1]), True
            elif n.type == "import_declaration":
                self.imports.append(re.sub(r"\s+", " ", _text(n)))
                started = True
            elif n.type in _TYPES:
                if not started:
                    waiting, self.head, started = self.head, [], True
                self.declared.add(_text(n.child_by_field_name("name")))
                self.types.append("\n".join(waiting + [self._static(n, src)]))
                waiting = []
            prev_end = n.end_byte
        if waiting and self.types:
            self.types[-1] += "\n" + "\n".join(waiting)
        self.used = names_used(text)
        self.singles = {i[:-1].split()[-1].rsplit(".", 1)[-1]: i[:-1].split()[-1]
                        for i in self.imports if " static " not in i and not i.rstrip(" ;").endswith("*")}

    @staticmethod
    def _static(n, src):
        """The declaration as a nested one: classes need ``static``."""
        if n.type != "class_declaration":
            return _text(n)
        at = next(c for c in n.children if c.type == "class").start_byte
        if n.children[0].type == "modifiers":
            words = [c for c in n.children[0].children if not c.is_named]
            if words:
                at = words[0].start_byte
                if words[0].type == "public":
                    at = words[0].end_byte
                    return (src[n.start_byte:at] + b" static" + src[at:n.end_byte]).decode()
        return (src[n.start_byte:at] + b"static " + src[at:n.end_byte]).decode()


def combine(files, outer, others):
    """files, others: {file name: text}; others are the project's remaining files. Returns the new file's text."""
    if len(files) < 2:
        raise CombineError("Choose at least two files.")
    parts = [_File(n, t) for n, t in files.items()]
    if len({p.package for p in parts}) > 1:
        raise CombineError("These files are in different folders. Combine files from one folder at a time.")
    moved = {}
    for p in parts:
        for d in p.declared:
            if d in moved:
                raise CombineError(f"{moved[d]} and {p.name} both contain a class named {d}.")
            moved[d] = p.name
    if any(re.search(rf"\b(class|interface|enum|record)\s+{outer}\b", t) for p in parts for t in p.types):
        raise CombineError(f"One of these files already contains something named {outer}. Choose another name.")
    imported = {}
    for p in parts:
        for short, full in p.singles.items():
            owner = f"{p.package}.{short}"
            if imported.setdefault(short, (full, p.name))[0] != full:
                raise CombineError(f"{imported[short][1]} and {p.name} use two different classes that are both named {short}.")
            if full != owner and (short in moved or short == outer or f"{short}.java" in others):
                other = next((q.name for q in parts if q is not p and short in q.used and short not in q.singles), None)
                if other or short in moved or short == outer:
                    raise CombineError(f"{p.name} imports a class named {short}, which would be mixed up with another class of that name.")
    statics = {}
    for p in parts:
        for full in (i[:-1].split()[-1] for i in p.imports if " static " in i and not i.rstrip(" ;").endswith("*")):
            short = full.rsplit(".", 1)[-1]
            if statics.setdefault(short, (full, p.name))[0] != full:
                raise CombineError(f"{statics[short][1]} and {p.name} import two different things that are both named {short}.")
    for name, text in others.items():
        hit = sorted(names_used(text) & set(moved))
        if hit:
            raise CombineError(f"{name} uses {', '.join(hit)}, so {moved[hit[0]]} has to stay a file of its own.")

    pkg = parts[0].package
    own = {f"import {pkg}.{d};" for d in moved}
    imports = sorted({i for p in parts for i in p.imports} - own, key=lambda i: (" static " in i, i))
    heads = list(dict.fromkeys("\n".join(p.head) for p in parts if p.head))
    out = heads + ([f"package {pkg};"] if pkg else []) + (["\n".join(imports)] if imports else [])
    body = "\n\n".join(t for p in parts for t in p.types)
    body = re.sub(r"^(?=[^\n])", "    ", body, flags=re.M)
    text = "\n\n".join(out + [f"public class {outer} {{\n\n{body}\n}}\n"])
    if syntax_errors(parse(text).root_node):
        raise CombineError("These files could not be combined without breaking the code.")
    return text
