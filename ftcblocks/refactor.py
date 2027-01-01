"""Rename a variable, method or class everywhere it is used, and nothing else that has the same name.

What cannot be followed with certainty (a use through an object, or in another file) is reported
instead of changed.  Only classes are renamed across files.
"""

import re

from .combine import _TYPES, names_used
from .convert import parse, syntax_errors


class RenameError(ValueError):
    pass


KEYWORDS = set("""abstract assert boolean break byte case catch char class const continue default do double else enum extends
final finally float for goto if implements import instanceof int interface long native new package private protected public
return short static strictfp super switch synchronized this throw throws transient try void volatile while true false null
var yield record _""".split())
_BODIES = ("class_body", "enum_body", "interface_body", "enum_body_declarations", "annotation_type_body")
_NOT_VARIABLES = {("field_access", "field"), ("method_invocation", "name"), ("method_declaration", "name"), ("constructor_declaration", "name"),
                  ("element_value_pair", "key"), ("annotation", "name"), ("marker_annotation", "name"), ("enum_constant", "name"),
                  *((t, "name") for t in _TYPES)}


def _t(n):
    return n.text.decode()


def walk(n):
    todo = [n]
    while todo:
        n = todo.pop()
        yield n
        todo += reversed(n.children)


def _role(n):
    """The name of the field that n is in its parent."""
    for i, c in enumerate(n.parent.children):
        if c.id == n.id:
            return n.parent.field_name_for_child(i)
    return None


def _is_variable(n):
    p = n.parent
    if n.type != "identifier" or p.type in ("scoped_identifier", "package_declaration", "import_declaration", "labeled_statement",
                                            "break_statement", "continue_statement"):
        return False
    if p.type == "method_reference":
        return p.children[0].id == n.id
    return (p.type, _role(n)) not in _NOT_VARIABLES


def _declared_in(scope, name, before):
    """The identifier that declares the variable in this scope (not in scopes inside it)."""
    def declarators(d):
        return [x for v in d.children if v.type == "variable_declarator" for x in [v.child_by_field_name("name")]]

    found, t = [], scope.type
    if t in ("block", "constructor_body", "switch_block_statement_group", "for_statement"):
        for c in scope.children:
            if c.type == "local_variable_declaration" and c.start_byte <= before:
                found += declarators(c)
    elif t in _BODIES:
        for c in scope.children:
            if c.type in ("field_declaration", "constant_declaration"):
                found += declarators(c)
            elif c.type == "enum_constant":
                found.append(c.child_by_field_name("name"))
            elif c.type == "enum_body_declarations":
                got = _declared_in(c, name, before)
                found += [got] if got else []
    if t in ("enhanced_for_statement", "resource"):
        found.append(scope.child_by_field_name("name"))
    elif t == "catch_clause":
        found += [c.child_by_field_name("name") for c in scope.children if c.type == "catch_formal_parameter"]
    elif t == "try_with_resources_statement":
        found += [r.child_by_field_name("name") for c in scope.children if c.type == "resource_specification" for r in c.children if r.type == "resource"]
    elif t in ("method_declaration", "constructor_declaration", "lambda_expression"):
        ps = scope.child_by_field_name("parameters")
        if ps and ps.type == "identifier":
            found.append(ps)
        for c in ps.children if ps else ():
            if c.type == "identifier":
                found.append(c)
            elif c.type == "formal_parameter":
                found.append(c.child_by_field_name("name"))
            elif c.type == "spread_parameter":
                found += declarators(c)
        if t != "lambda_expression":   # x instanceof Type name
            found += [x.child_by_field_name("name") for x in walk(scope) if x.type == "instanceof_expression"]
    return next((f for f in found if f is not None and _t(f) == name), None)


def _resolve(n, name=None):
    """(scope, declaring identifier) of the variable that this place refers to, or (None, None)."""
    name = name or _t(n)
    scope = n.parent
    while scope:
        d = _declared_in(scope, name, n.start_byte)
        if d:
            return scope, d
        scope = scope.parent
    return None, None


def _own_class(n):
    while n and n.type not in ("class_body", "enum_body", "interface_body"):
        n = n.parent
    return n


def _through_this(n):
    """For the x of this.x and this.x()"""
    o = n.parent.child_by_field_name("object")
    return o is not None and o.type == "this"


def _methods(body, name):
    out = []
    for c in body.children:
        if c.type == "enum_body_declarations":
            out += _methods(c, name)
        elif c.type == "method_declaration" and _t(c.child_by_field_name("name")) == name:
            out.append(c)
    return out


def _is_private(member):
    mods = next((c for c in member.children if c.type == "modifiers"), None)
    return mods is not None and "private" in [c.type for c in mods.children]


def _replace(text, nodes, new):
    data = text.encode()
    for start, end in sorted({(n.start_byte, n.end_byte) for n in nodes}, reverse=True):
        data = data[:start] + new.encode() + data[end:]
    return data.decode()


def _check_name(new):
    if not re.fullmatch(r"[A-Za-z_$][\w$]*", new, re.ASCII) or new in KEYWORDS:
        raise RenameError(f"“{new}” cannot be used as a name in Java. Use letters, digits and _, and start with a letter.")


def target(text, offset=None, name=None, kind=None):
    """Finds what to rename: at a place in the text (counted as JavaScript does), or by name. Returns (kind, identifier node)."""
    root = parse(text).root_node
    errors = syntax_errors(root)
    if errors:
        raise RenameError(f"The Java has an error on line {errors[0]['line']}. Fix it first.")
    if offset is None:
        hits = {}
        for n in walk(root):
            if n.type != "identifier" or _t(n) != name:
                continue
            if kind == "variable" and _is_variable(n):
                d = _resolve(n)[1]
                if d:
                    hits[d.start_byte] = n
            elif kind == "method" and n.parent.type == "method_declaration" and _role(n) == "name":
                hits.setdefault(_own_class(n).start_byte, n)
            elif kind == "class" and n.parent.type in _TYPES and _role(n) == "name":
                hits[n.start_byte] = n
        if not hits:
            raise RenameError(f"“{name}” is not declared in this file.")
        if len(hits) > 1:
            raise RenameError(f"This file has {len(hits)} different things called “{name}”. Right-click the one you mean in the Java and rename it there.")
        return kind, next(iter(hits.values()))
    at = len(text.encode("utf-16-le")[:2 * offset].decode("utf-16-le", "ignore").encode())
    n = None
    for a, b in ((at, at + 1), (max(0, at - 1), at)):   # on the name, or right behind it
        m = root.descendant_for_byte_range(a, b)
        if m is not None and m.type in ("identifier", "type_identifier"):
            n = m
            break
    if n is None:
        raise RenameError("Put the cursor on the name of a variable, method or class first.")
    p, role = n.parent, _role(n)
    if n.type == "type_identifier" or (p.type in _TYPES and role == "name") or p.type == "constructor_declaration":
        return "class", n
    if p.type in ("method_declaration", "method_invocation") and role == "name":
        return "method", n
    if _is_variable(n) and _resolve(n)[1] is None and _t(n)[0].isupper():
        return "class", n
    if _is_variable(n) or (p.type == "field_access" and role == "field" and _through_this(n)):
        return "variable", n
    raise RenameError(f"“{_t(n)}” cannot be renamed here. Try it at the place where it is declared.")


def rename_here(text, kind, n, new, others):
    """Renames a variable or method within its file. others: {path: text} of the other files.
    Returns (new text, places that may also mean it but are not changed)."""
    _check_name(new)
    name, root = _t(n), parse(text).root_node
    n = next(x for x in walk(root) if x.start_byte == n.start_byte and x.end_byte == n.end_byte and not x.children)
    hits, doubt, member = [], [], None
    if kind == "variable":
        if n.parent.type == "field_access":
            scope = _own_class(n)
            d = _declared_in(scope, name, 0)
        else:
            scope, d = _resolve(n)
        if d is None:
            raise RenameError(f"“{name}” is not declared in this file, so it cannot be renamed here.")
        if d.parent.type == "enum_constant":
            raise RenameError("Values of an enum cannot be renamed yet.")
        field = scope.type in _BODIES
        member = d.parent.parent if field else None
        for x in walk(scope):
            if x.type == "identifier" and _t(x) == new and _is_variable(x):
                raise RenameError(f"“{new}” is already used there. Choose another name.")
            if x.type != "identifier" or _t(x) != name:
                continue
            if _is_variable(x):
                got = _resolve(x)[1]
                if got and got.start_byte == d.start_byte:
                    hits.append(x)
            elif field and x.parent.type == "field_access" and _role(x) == "field" and _through_this(x):
                got = _declared_in(_own_class(x), name, 0)
                if got and got.start_byte == d.start_byte:
                    hits.append(x)
        if field:
            doubt = [x for x in walk(root) if x.type == "identifier" and _t(x) == name and x.parent.type == "field_access"
                     and _role(x) == "field" and x.start_byte not in {h.start_byte for h in hits}]
    else:
        body = _own_class(n)
        while body and not _methods(body, name):
            body = _own_class(body.parent)
        if n.parent.type == "method_invocation" and n.parent.child_by_field_name("object") is not None and not _through_this(n):
            body = None
        if not body:
            raise RenameError(f"The method “{name}” is not in this file, so it cannot be renamed here.")
        found = _methods(body, name)
        if any(_t(a.child_by_field_name("name")) == "Override" for m in found for c in m.children if c.type == "modifiers"
               for a in c.children if a.type == "marker_annotation"):
            raise RenameError(f"“{name}” replaces a method of the parent class, so its name has to stay.")
        member = next((m for m in found if not _is_private(m)), found[0])
        for x in walk(root):
            if x.type != "identifier" or _t(x) not in (name, new):
                continue
            p, role = x.parent, _role(x)
            call = p.type == "method_invocation" and role == "name"
            ref = p.type == "method_reference" and p.children[0].id != x.id
            if not (call or ref or (p.type == "method_declaration" and role == "name")):
                continue
            inside = body.start_byte <= x.start_byte < body.end_byte
            plain = (p.children[0].type == "this") if ref else (not call or p.child_by_field_name("object") is None or _through_this(x))
            if _t(x) == new:
                if inside and plain:
                    raise RenameError(f"There is already a method “{new}” there. Choose another name.")
                continue
            own = _own_class(x)
            while own and not _methods(own, name):
                own = _own_class(own.parent)
            if inside and plain and own and own.start_byte == body.start_byte:
                hits.append(x)
            elif not plain:
                doubt.append(x)
    places = [f"line {x.start_point[0] + 1}" for x in doubt]
    if member is not None and not _is_private(member):
        own = member
        while own and own.type not in _TYPES:
            own = own.parent
        cls = _t(own.child_by_field_name("name")) if own else ""
        for path, other in others.items():
            if re.search(rf"\b{re.escape(name)}\b", other) and {name, cls} <= names_used(other):
                places.append(path.rsplit("/", 1)[-1])
    return _replace(text, hits, new), places


def _package(root):
    p = next((c for c in root.children if c.type == "package_declaration"), None)
    return re.sub(r"\s", "", _t(p)[7:-1]) if p else ""


def rename_class(files, name, new):
    """Renames a class in the whole project. files: {path: text}. Returns ({path: new text}, path of its file or None if it is a nested class)."""
    _check_name(new)
    trees = {p: parse(t).root_node for p, t in files.items() if name in t or new in t}
    homes = []
    for path, root in trees.items():
        for x in walk(root):
            if x.type in ("identifier", "type_identifier") and _t(x) == new:
                raise RenameError(f"“{new}” is already used in {path.rsplit('/', 1)[-1]}. Choose another name.")
            if x.type in _TYPES and _t(x.child_by_field_name("name")) == name:
                homes.append((path, x))
    if not homes:
        raise RenameError(f"“{name}” is not a class of this project.")
    if len(homes) > 1:
        raise RenameError(f"This project has {len(homes)} classes called “{name}”, so it is not clear which uses belong to which.")
    home, decl = homes[0]
    top = decl.parent.type == "program"
    full = ".".join(filter(None, (_package(trees[home]), name)))
    out = {}
    for path, root in trees.items():
        hits, foreign = [], False
        for x in walk(root):
            if x.type not in ("identifier", "type_identifier") or _t(x) != name:
                continue
            p = x.parent
            if top and p.type == "scoped_identifier" and p.parent.type == "import_declaration" and re.sub(r"\s", "", _t(p)) != full:
                foreign = True   # another class with this name, from a library
            if (x.type == "type_identifier" or p.type in _TYPES or p.type == "constructor_declaration" or p.type == "scoped_identifier"
                    or (_is_variable(x) and _resolve(x)[1] is None)):
                hits.append(x)
        if foreign or not hits:
            continue
        errors = syntax_errors(root)
        if errors:
            raise RenameError(f"{path.rsplit('/', 1)[-1]} uses this class and has an error on line {errors[0]['line']}. Fix it first.")
        out[path] = _replace(files[path], hits, new)
    return out, home if top else None


def _splice(text, edits):
    """edits: [(from byte, to byte, new text)]"""
    data = text.encode()
    for start, end, new in sorted(edits, reverse=True):
        data = data[:start] + new.encode() + data[end:]
    return data.decode()


def move(files, moved, others=()):
    """Gives files another package, and keeps every use of their classes working with the imports that it needs.

    files: {path: text} of the whole project. moved: {path: new package}. others: (package, class) of classes that are made while compiling.
    Returns {path: new text} for the files that change.
    """
    trees = {p: parse(t).root_node for p, t in files.items()}
    packages = {p: _package(root) for p, root in trees.items()}
    homes = {x: x[0] for x in others}   # (package, class) -> its package after the move
    for p, root in trees.items():
        for x in root.children:
            if x.type in _TYPES:
                homes[packages[p], _t(x.child_by_field_name("name"))] = moved.get(p, packages[p])

    def now(full):
        """The new name of old.package.Class and what is in it, or None if it stays."""
        parts = full.split(".")
        for i in range(len(parts)):
            key = ".".join(parts[:i]), parts[i]
            if i and homes.get(key, key[0]) != key[0]:
                return ".".join(filter(None, [homes[key], *parts[i:]])), homes[key]
        return None

    out = {}
    for path, root in trees.items():
        old, new = packages[path], moved.get(path, packages[path])
        short, name = path.rsplit("/", 1)[-1], lambda n: re.sub(r"\s", "", _t(n))
        edits, imported, stars, used, own, needs = [], set(), {}, set(), set(), set()   # stars: package -> what it is called now

        imports = [c for c in root.children if c.type == "import_declaration"]

        def importable(package, cls):
            if not package:
                raise RenameError(f"{short} uses “{cls}”, which would be in no folder (package). Java cannot use such a class from another folder. Move “{cls}” to a folder as well.")

        todo = [root]
        while todo:
            n = todo.pop()
            if n.type == "package_declaration":
                continue
            if n.type == "import_declaration":
                what = next(c for c in n.named_children if c.type in ("scoped_identifier", "identifier"))
                kinds, full, to = [c.type for c in n.children], name(what), now(name(what))
                if to and not new and "." not in to[0] and len(kinds) == 3:   # both without a package now: no import needed, nor possible
                    edits.append((n.start_byte, n.end_byte + len(re.match(rb"\s*" if len(imports) == 1 else rb"\n?", files[path].encode()[n.end_byte:])[0]), ""))
                elif to:
                    importable(to[1], full.rsplit(".", 1)[-1])
                    edits.append((what.start_byte, what.end_byte, to[0]))
                if "asterisk" in kinds and "static" not in kinds:
                    stars[full] = full
                    left = {v for k, v in homes.items() if k[0] == full}
                    if left and full not in left:   # nothing is there any more, and Java refuses to import that
                        stars[full] = min(left)
                        importable(min(left), full + ".*")
                        edits.append((what.start_byte, what.end_byte, min(left)))
                elif "static" not in kinds:
                    imported.add(full.rsplit(".", 1)[-1])
                continue
            if n.type in ("scoped_type_identifier", "scoped_identifier", "field_access"):   # written with its package
                full = name(n)
                to = now(full) if re.fullmatch(r"[\w$.]+", full) else None
                if to and full.count(".") == _class_at(full, homes):
                    importable(to[1], full.rsplit(".", 1)[-1])
                    edits.append((n.start_byte, n.end_byte, to[0]))
                    continue
            if n.type in _TYPES:
                own.add(_t(n.child_by_field_name("name")))
            if n.type == "type_identifier":
                if n.parent.type != "scoped_type_identifier" or n.parent.children[0].id == n.id:
                    used.add(_t(n))
            elif n.type == "identifier" and (n.parent.type in ("annotation", "marker_annotation") or _is_variable(n) and _resolve(n)[1] is None):
                used.add(_t(n))
            todo += n.children

        for x in sorted(used - imported - own):
            source = next((s for s in (old, *stars) if (s, x) in homes), None)
            if source is None:
                continue
            to = homes[source, x]
            if to != new and (source == old or to != stars[source]):
                importable(to, x)
                needs.add(f"import {to}.{x};")

        head = next((c for c in root.children if c.type == "package_declaration"), None)
        needs = "\n".join(sorted(needs))
        if imports and needs:
            edits.append((imports[0].start_byte, imports[0].start_byte, needs + "\n"))
            needs = ""
        if new != old or needs:
            if head:
                end = head.end_byte
                if not new:   # the empty lines below it go too
                    end += len(re.match(rb"\s*", files[path].encode()[end:])[0])
                edits.append((head.start_byte, end, "\n\n".join(filter(None, [f"package {new};" if new else "", needs])) + ("\n\n" if needs and not new else "")))
            else:
                edits.append((0, 0, "\n\n".join(filter(None, [f"package {new};" if new else "", needs])) + "\n\n"))
        if not edits:
            continue
        errors = syntax_errors(root)
        if errors:
            raise RenameError(f"{short} has an error on line {errors[0]['line']}. Fix it first.")
        out[path] = _splice(files[path], edits)
    return out


def _class_at(full, homes):
    """Which part of old.package.Class.field is the class: 2 in this case."""
    parts = full.split(".")
    return next((i for i in range(1, len(parts)) if (".".join(parts[:i]), parts[i]) in homes), -1)
