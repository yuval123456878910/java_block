"""Local web server behind the window.  Listens on this computer only."""

import json
import mimetypes
import os
import secrets
import sys
import threading
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import ai, combine, config, convert, gemini, refactor, specs, terminal, testing
from .project import HOME, NEW_FILES, Project, ProjectError, custom_spec, scan_configs, write_atomic

WEB = Path(__file__).parent / "web"
MAX_BODY = 32 * 1024 * 1024
UNLOCKED = {"pick", "scan_configs", "ai_poll", "ai_connect", "term_poll", "term_write", "run_tests"}   # these wait for something, so must not hold the lock

THEMES = ("seven", "xp", "w98", "nes", "ps1", "modern")   # the first is the normal one; see web/settings.js
SIZES = {"blocks", "menu", "letters", "side", "java", "text", "config", "ai"}


class App:
    """State of the running program; one method per API call (``api_*``)."""

    def __init__(self):
        self.project = None
        self.registry = convert.Registry()
        self.chats, self.terms = {}, {}   # by the name of the assistant: claude or gemini; claude, codex or agy
        self.pick_folder = None   # set by the native window
        self.lock = threading.RLock()

    # ---- looks

    @property
    def settings(self):
        """What the user chose: dark, stay (the block menu stays open), rules (experimental: the rules of own blocks are enforced), common (the Common tab), theme, sizes. Anything unknown in the file is left out."""
        try:
            got = json.loads((HOME / "settings.json").read_text("utf-8"))
        except (OSError, ValueError):
            got = {}
        return self._clean(got if isinstance(got, dict) else {})

    @staticmethod
    def _clean(got):
        sizes = got.get("sizes") if isinstance(got.get("sizes"), dict) else {}
        return dict(dark=got.get("dark") is True, stay=got.get("stay") is True, rules=got.get("rules") is True, common=got.get("common") is True, theme=got["theme"] if got.get("theme") in THEMES else THEMES[0],
                    sizes={k: v for k, v in sizes.items() if k in SIZES and type(v) in (int, float) and 0 < v < 5000})

    @property
    def dark(self):
        return self.settings["dark"] or self.settings["theme"] == "ps1"   # that theme is always dark

    def api_settings(self, **changes):
        write_atomic(HOME / "settings.json", json.dumps(self._clean({**self.settings, **changes})).encode())
        if not {"rules", "common"} & set(changes):
            return {}
        self._reload_blocks()   # the Rules or Common blocks come or go
        return self.api_blocks()

    # ---- project

    def _need(self):
        if not self.project:
            raise ProjectError("Open a project first.")
        return self.project

    def _recent(self, add=None):
        f = HOME / "recent.json"
        try:
            items = [x for x in json.loads(f.read_text("utf-8")) if isinstance(x, str)]
        except (OSError, ValueError):
            items = []
        if add:
            items = [add] + [x for x in items if x != add][:7]
            try:
                write_atomic(f, json.dumps(items).encode())
            except OSError:
                pass
        return [x for x in items if os.path.isdir(x)]

    def _reload_blocks(self):
        custom, errors = [], []
        self.custom_stamp = self.project.custom_stamp() if self.project else None
        try:
            for b in self.project.custom_blocks() if self.project else ():
                try:
                    custom.append(custom_spec(b))
                except (ProjectError, KeyError, TypeError, AttributeError) as e:
                    errors.append(f"One of your blocks could not be loaded: {e}")
        except ProjectError as e:
            errors.append(str(e))
        self.registry = convert.Registry(custom, self.settings["rules"], self.settings["common"])
        self.block_errors = errors + self.registry.errors

    def api_start(self):
        self._reload_blocks()
        return dict(project=self.project.info() if self.project else None, recent=self._recent(), home=str(Path.home()),
                    kinds={k: v[0] for k, v in NEW_FILES.items()}, native=bool(self.pick_folder),
                    sizes=self.settings["sizes"], stay=self.settings["stay"], rules=self.settings["rules"], **self.api_blocks())

    def api_open(self, path):
        self.project = Project(path)
        for who in list(self.chats):
            self.api_ai_new(who)
        self.api_term_close()
        self._recent(str(self.project.root))
        self._reload_blocks()
        return dict(project=self.project.info(), **self.api_blocks())

    def api_refresh(self):
        return self._need().info()

    def api_pick(self):
        return dict(path=self.pick_folder() if self.pick_folder else None)

    def api_browse(self, path=""):
        p = Path(path or Path.home()).expanduser()
        if not p.is_dir():
            raise ProjectError("That folder does not exist.")
        p = p.resolve()
        try:
            dirs = sorted((d.name for d in p.iterdir() if d.is_dir() and not d.name.startswith(".")), key=str.lower)
        except OSError:
            raise ProjectError("You are not allowed to look in that folder.") from None
        return dict(path=str(p), parent=str(p.parent) if p.parent != p else None, dirs=dirs,
                    drives=[f"{c}:\\" for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if os.path.exists(f"{c}:\\")] if os.name == "nt" else [])

    def api_scan_configs(self, path):
        project = self._need()
        found, whole = scan_configs(path)
        mine = {project.stamp(project.rel(p)): p.name for p in project.configs()}
        return dict(configs=[dict(c, mine=mine.get(c["stamp"])) for c in found], whole=whole)

    def api_import_configs(self, paths):
        p = self._need()
        added = p.import_configs(paths)
        return dict(project=p.info(), added=added)

    # ---- blocks

    def api_blocks(self):
        reg = self.registry
        palette = {}
        for spec in [t.spec for t in reg.templates.values()]:
            cat = f"custom:{spec['tab']}" if spec["category"] == "custom" else spec["category"]
            try:
                palette.setdefault(cat, []).append(convert.snippet(convert.template_example(spec), reg))
            except (ValueError, IndexError, KeyError) as e:
                self.block_errors.append(f"{spec['message']}: {e}")
        for cat, items in specs.PALETTE.items():
            if cat == "rules" and not self.settings["rules"] or cat.startswith("common_") and not self.settings["common"]:
                continue
            done = [convert.snippet(j, reg) for j in items]
            palette[cat] = done + palette.get(cat, []) if cat in ("structure", "methods") else palette.get(cat, []) + done
        return dict(specs=reg.specs(), palette=palette, common=self.settings["common"], categories={k: list(v) for k, v in specs.CATEGORIES.items()},
                    nameKinds={k: dict(types=sorted(v[0]) if v[0] else None, pattern=v[1].replace("(?i)", "")) for k, v in specs.NAME_KINDS.items()},
                    robot=self._robot_palette(), blockErrors=getattr(self, "block_errors", []),
                    custom=self._custom(), customStamp=getattr(self, "custom_stamp", None), devices={k: list(v) for k, v in config.DEVICES.items()},
                    groups={k: list(v) for k, v in config.GROUPS.items()})

    def _custom(self):
        try:
            return self.project.custom_blocks() if self.project else []
        except ProjectError:
            return []

    def _robot_palette(self):
        """Ready-made declarations for everything in the robot configuration."""
        out, seen = [], set()
        for d in self.project.devices() if self.project else ():
            if d["name"] in seen or not d["type"]:
                continue
            seen.add(d["name"])
            words = [w for w in "".join(c if c.isalnum() and c.isascii() else " " for c in d["name"]).split()]
            var = "".join([w if i == 0 and not w.isupper() else w.capitalize() for i, w in enumerate(words)]) or "device"
            var = var[0].lower() + var[1:] if var[0].isalpha() else "_" + var
            name = d["name"].replace("\\", "\\\\").replace('"', '\\"')
            field = convert.snippet(f"@m private {d['type']} {var};", self.registry)
            field[0]["fields"]["NAME"] = var
            out.append(dict(label=f"{d['name']}  ({config.DEVICES[d['tag']][0]})", blocks=[
                field, convert.snippet(f'{var} = hardwareMap.get({d["type"]}.class, "{name}");', self.registry)]))
        return out

    def api_save_custom(self, blocks):
        p = self._need()
        for b in blocks:
            try:
                convert.Template(custom_spec(b))
            except convert.TemplateError as e:
                raise ProjectError(f"“{b.get('label')}”: {e}") from None
        p.save_custom_blocks(blocks)
        self._reload_blocks()
        return self.api_blocks()

    def api_tests(self, path, text):
        """The tests of the project, and what can be tested in the open file."""
        return dict(tests=self._need().tests(), functions=testing.functions(text))

    def api_save_tests(self, tests):
        self._need().save_tests(tests)
        return {}

    def api_run_tests(self, tests, path, text):
        """path, text: the open file as it is in the editor."""
        tests = testing.clean(tests)
        with self.lock:
            sources = self._need().texts()
        if path:
            sources[path] = text
        return dict(results=testing.run(tests, sources))

    def api_custom_stamp(self):
        return dict(stamp=self._need().custom_stamp())

    def api_reload_blocks(self):
        """After another program, such as an agent, changed ftc-blocks.json. A damaged file leaves the blocks as they are."""
        try:
            self._need().custom_blocks()
        except ProjectError as e:
            self.custom_stamp = self.project.custom_stamp()
            return dict(damaged=str(e), customStamp=self.custom_stamp)
        self._reload_blocks()
        return self.api_blocks()

    # ---- Java files

    def api_read(self, path):
        text, st = self._need().read(path)
        return dict(text=text, stamp=st, hardware=self.project.hardware(), **self.api_parse(text))

    def api_parse(self, text):
        block, errors = convert.java_to_blocks(text, self.registry)
        return dict(block=block, errors=errors)

    def api_typed(self, java):
        return convert.typed(java, self.registry)

    def api_generate(self, block):
        text = convert.blocks_to_java(block, self.registry)
        errors = convert.syntax_errors(convert.parse(text).root_node)
        own = {p.stem for p in self.project.java_files()} if self.project else set()
        return dict(text=text, errors=errors, missing=[] if errors else convert.missing_imports(text, own))

    def api_write(self, path, text, stamp):
        st = self._need().write(path, text, stamp)
        return dict(stamp=st, conflict=st is None)

    def api_delete(self, path):
        p = self._need()
        p.delete(path)
        return dict(project=p.info(), hardware=p.hardware())

    def api_rename(self, path, text, new, name=None, kind=None, offset=None):
        """Works out a rename. For a variable or method: the new text. For a class: the files it would change."""
        p = self._need()
        kind, node = refactor.target(text, offset, name, kind)
        if kind == "class":
            files, home = refactor.rename_class({**p.texts(), path: text}, node.text.decode(), new)
            return dict(files=sorted(files), moves=bool(home))
        others = {k: v for k, v in p.texts().items() if k != path}
        out, places = refactor.rename_here(text, kind, node, new, others)
        return dict(text=out, others=places)

    def api_rename_class(self, name, new):
        p = self._need()
        moved, n = p.rename_class(name, new)
        return dict(project=p.info(), moved=moved, message=f"Renamed “{name}” to “{new}” in {n} file{'s' if n > 1 else ''}")

    def api_rename_file(self, path, new):
        p = self._need()
        moved = p.rename_file(path, new)
        return dict(project=p.info(), moved=moved, message=f"Renamed to {next(iter(moved.values()), path).rsplit('/', 1)[-1]}")

    def api_copy_file(self, path, new):
        p = self._need()
        rel = p.copy_file(path, new)
        return dict(project=p.info(), path=rel, message=f"Made {rel.rsplit('/', 1)[-1]}")

    def api_stamp(self, path):
        return dict(stamp=self._need().stamp(path))

    def api_create(self, kind, name, package=""):
        if kind != "config" and kind not in NEW_FILES:
            raise ProjectError("Unknown kind of file.")
        path = self._need().create(kind, name, package)
        return dict(path=path, project=self.project.info())

    def api_opmodes(self):
        return dict(files=self._need().opmodes())

    def api_combine(self, paths, name):
        path = self._need().combine(paths, name)
        return dict(path=path, project=self.project.info())

    # ---- the assistant

    def api_term_info(self, which):
        return dict(found=bool(terminal.find(which)), installer=terminal.installer(which))

    def api_term_open(self, which, rows, cols, install=False):
        """Starts a program of terminal.PROGRAMS, or its installer, unless one is running already."""
        term, skill = self.terms.get(which), None
        if not (term and term.running):
            self.terms[which] = terminal.install(which, rows, cols) if install else terminal.start(which, self._need().root, rows, cols)
            skill = None if install else terminal.add_skill(which, self.project.root)
        return dict(skill=skill)

    def api_term_poll(self, which, after=0):
        term = self.terms.get(which)
        return term.poll(after) if term else dict(data="", next=0, running=False, installing=False)

    def api_term_write(self, which, text):
        term = self.terms.get(which)
        if term:
            term.write(text)
        return {}

    def api_term_resize(self, which, rows, cols):
        term = self.terms.get(which)
        if term:
            term.resize(rows, cols)
        return {}

    def api_term_close(self):
        """Another project: the programs end, but an installation goes on."""
        for which, term in list(self.terms.items()):
            if not (term.installing and term.running):
                term.close()
                del self.terms[which]
        return {}

    def _chat(self, who):
        self._need()
        if who not in self.chats:
            self.chats[who] = dict(claude=ai.Assistant, gemini=gemini.Gemini)[who](self.project, self.lock)
        return self.chats[who]

    def api_ai_new(self, who="claude"):
        chat = self.chats.pop(who, None)
        if chat:
            chat.stop()
        return {}

    def api_ai_account(self, who="claude"):
        return gemini.account() if who == "gemini" else dict(account=ai.account())

    def api_ai_connect(self, key=None, signin=False, who="claude"):
        if who == "gemini":
            gemini.connect(key)
        else:
            ai.connect(key, signin)
        return self.api_ai_account(who)

    def api_ai_disconnect(self, who="claude"):
        (gemini if who == "gemini" else ai).disconnect()
        return self.api_ai_account(who)

    def api_gemini_model(self, model):
        gemini.choose(model)
        return gemini.account()

    def api_gemini_keys(self):
        """Google signs people in only in a real browser."""
        return dict(url=gemini.KEYS, opened=webbrowser.open(gemini.KEYS))

    def api_ai_send(self, text, path=None, selection="", who="claude"):
        self._chat(who).send(text, path, selection)
        return {}

    def api_ai_poll(self, after=0, who="claude"):
        chat = self.chats.get(who)
        return chat.poll(after) if chat else dict(events=[], next=0, running=False, cost=0)

    def api_ai_stop(self, who="claude"):
        self._chat(who).stop()
        return {}

    def api_ai_answer(self, change, accept, everything=False, who="claude"):
        self._chat(who).answer(change, accept, everything)
        return {}

    def api_ai_undo(self, change, who="claude"):
        self._chat(who).undo(change)
        return {}

    # ---- robot configuration

    def api_config_read(self, path):
        text, st = self._need().read(path)
        tree = config.loads(text)
        return dict(tree=tree, stamp=st, xml=text, problems=config.problems(tree))

    def api_config_write(self, path, tree, stamp):
        xml = config.dumps(tree)
        st = self._need().write(path, xml, stamp)
        return dict(stamp=st, conflict=st is None, xml=xml, problems=config.problems(tree),
                    devices=self.project.devices(), robot=self._robot_palette())


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True   # answers leave at once; otherwise each key typed in the terminal takes 40 ms

    def log_message(self, *_):
        pass

    def _send(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        try:
            self.end_headers()
            self.wfile.write(body)
        except ConnectionError:   # the page was closed or reloaded while it waited
            self.close_connection = True

    def _local(self):
        """Refuses requests that reached us through another host name (DNS rebinding)."""
        ok = self.headers.get("Host") in (f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}")
        if not ok:
            self.close_connection = True
            self._send(403, b"forbidden", "text/plain")
        return ok

    def do_GET(self):
        if not self._local():
            return
        rel = self.path.split("?")[0].lstrip("/") or "index.html"
        p = (WEB / rel).resolve()
        if not p.is_relative_to(WEB.resolve()) or not p.is_file():
            self._send(404, b"not found", "text/plain")
            return
        ctype = {".js": "text/javascript", ".css": "text/css", ".html": "text/html", ".svg": "image/svg+xml"}.get(
            p.suffix) or mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        body = p.read_bytes()
        if rel == "index.html":   # from the first moment, so that it does not flash in other colours
            app = self.server.app
            name = app.settings["theme"]
            dark = ' class="dark"' if app.dark else ""
            body = body.replace(b"<html ", f'<html data-theme="{name}"{dark} '.encode(), 1)
            if name != THEMES[0]:
                body = body.replace(b"themes/seven.css", f"themes/{name}.css".encode()).replace(b'<link rel="stylesheet" href="vendor/7css/7.css">\n', b"")
        self._send(200, body, ctype + ("; charset=utf-8" if ctype.startswith("text") else ""))

    def do_POST(self):
        if not self._local():
            return
        size = int(self.headers.get("Content-Length") or 0)
        if not secrets.compare_digest(self.headers.get("X-Token", ""), self.server.token) or size > MAX_BODY:
            self.close_connection = True
            self._send(403, b"forbidden", "text/plain")
            return
        raw = self.rfile.read(size)
        app, code = self.server.app, 200
        fn = getattr(app, "api_" + self.path.removeprefix("/api/"), None)
        try:
            if fn is None:
                raise ProjectError("Unknown request.")
            args = json.loads(raw or b"{}")
            if self.path.removeprefix("/api/") in UNLOCKED:
                out = fn(**args)
            else:
                with app.lock:
                    out = fn(**args)
        except (ProjectError, combine.CombineError, refactor.RenameError, ai.AiError, config.ConfigError, convert.TemplateError) as e:
            code, out = 400, dict(error=str(e))
        except OSError as e:
            code, out = 400, dict(error=f"{e.strerror or e}: {e.filename or ''}".rstrip(": "))
        except Exception as e:   # a bug: tell the user instead of dropping the connection
            traceback.print_exc(file=sys.stderr)
            code, out = 500, dict(error=f"Internal error: {type(e).__name__}: {e}")
        self._send(code, json.dumps(out).encode(), "application/json")


def serve(app, port=0):
    """Starts the server in the background. Returns (server, url)."""
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    srv.daemon_threads = True
    srv.app, srv.token = app, secrets.token_urlsafe(24)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_port}/#{srv.token}"
