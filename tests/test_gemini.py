import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from ftcblocks import gemini
from ftcblocks.ai import AiError
from ftcblocks.project import Project
from test_ai import SPEED, until
from test_project import TELEOP, demo  # noqa: F401  (fixture)

KEY = "test-key"
NAMES = {"gemini-3.5-flash-lite": "Lite", "gemini-helium": "Helium", "gemini-4-carbon": "Carbon"}


def text(t):
    return dict(text=t)


def tool(name, sign=None, **args):
    return dict(functionCall=dict(name=name, args=args, id=f"id-{name}"), **(dict(thoughtSignature=sign) if sign else {}))


class FakeGemini:
    """script: a list of answers, each a list of parts, or (finishReason, parts), or an HTTP error number."""

    def __init__(self, script=(), delay=0):
        self.script, self.requests, self.models = list(script), [], []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def reply(self, code, got):
                body = json.dumps(got).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.headers.get("x-goog-api-key") != KEY:   # as the real one answers
                    return self.reply(400, dict(error=dict(code=400, message="API key not valid.", details=[dict(reason="API_KEY_INVALID")])))
                self.reply(200, dict(models=[dict(name="models/" + m, displayName=n, supportedGenerationMethods=["generateContent"]) for m, n in NAMES.items()]
                                     + [dict(name="models/embed", supportedGenerationMethods=["embedContent"])]))

            def do_POST(self):
                assert self.path.endswith(":streamGenerateContent?alt=sse")
                outer.models.append(self.path.split("/")[-1].split(":")[0])
                outer.requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                got = outer.script.pop(0)
                if isinstance(got, int):
                    return self.reply(got, [dict(error=dict(code=got, message="no", details=[]))])
                end, parts = got if isinstance(got, tuple) else ("STOP", got)
                self.send_response(200)
                self.end_headers()
                try:
                    for p in parts:
                        pieces = [dict(text=p["text"][i:i + 9]) for i in range(0, len(p["text"]), 9)] if set(p) == {"text"} else [p]
                        for piece in pieces:
                            time.sleep(delay)
                            self.send(dict(candidates=[dict(content=dict(role="model", parts=[piece]))]))
                    self.send(dict(promptFeedback=dict(blockReason="SAFETY")) if end == "BLOCK" else dict(candidates=[dict(content={}, finishReason=end)]))
                except OSError:
                    pass

            def send(self, got):
                self.wfile.write(f"data: {json.dumps(got)}\r\n\r\n".encode())
                self.wfile.flush()

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, args=(.02,), daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1beta/"


@pytest.fixture
def chat(demo, monkeypatch):  # noqa: F811
    def start(script, model="gemini-3.5-flash-lite", **kw):
        fake = FakeGemini(script, **kw)
        monkeypatch.setattr(gemini, "URL", fake.url)
        return gemini.Gemini(Project(demo), threading.RLock(), lambda: gemini.Client(KEY, model, NAMES)), fake
    return start


def test_one_request_with_the_open_file_and_history_unchanged(chat):
    a, fake = chat([[dict(text="hm", thought=True), text("It is a **mecanum** drive.")], [text("Yes.")]])
    a.send("What is this?", TELEOP, "double x;")
    assert until(a) == "It is a **mecanum** drive." and len(fake.requests) == a.poll(0)["requests"] == 1
    sent = json.dumps(fake.requests[0]["contents"])
    assert "class MecanumTeleOp" in sent and "lift" in sent and "double x;" in sent
    a.send("Sure?", TELEOP)
    until(a)
    second = fake.requests[1]["contents"]
    assert second[:2] == fake.requests[0]["contents"] + [dict(role="model", parts=[text("It is a **mecanum** drive.")])]
    assert "class MecanumTeleOp" not in json.dumps(second[2])   # not sent twice


def test_change_in_one_request_and_undo(chat, demo):  # noqa: F811
    a, fake = chat([[text("I add a pause."), tool("edit_file", "sig", **SPEED)], [text("ok")]])
    before = (demo / TELEOP).read_text()
    a.send("wait", TELEOP)
    e = until(a, "change")
    assert (demo / TELEOP).read_text() == before
    a.answer(e["change"], True)
    until(a)
    assert "sleep(5);" in (demo / TELEOP).read_text() and len(fake.requests) == 1
    a.undo(e["change"])
    assert (demo / TELEOP).read_text() == before
    a.send("and now?")
    until(a)
    _, model, result, _ = fake.requests[1]["contents"]
    assert model["parts"][1]["thoughtSignature"] == "sig"
    assert result["parts"] == [dict(functionResponse=dict(name="edit_file", id="id-edit_file", response=dict(result="Saved.")))]


def test_reads_and_bad_calls_are_answered(chat):
    a, fake = chat([[tool("search", text="WAITFORSTART"), tool("nothing"), tool("read_file")], [text("Found")]])
    a.send("where")
    assert until(a) == "Found"
    found, unknown, bad = (p["functionResponse"]["response"] for p in fake.requests[1]["contents"][-1]["parts"])
    assert TELEOP in found["result"] and "no tool" in unknown["error"] and "INVALID_JSON" in bad["error"]


def test_next_small_model_at_the_limit_but_never_a_big_one(chat):
    a, fake = chat([429, [text("Hi")]])
    a.send("hi")
    assert until(a) == "Hi" and fake.models == ["gemini-3.5-flash-lite", "gemini-helium"]
    assert "Going on with Helium" in until(a, "note")["text"]
    a, fake = chat([429, 429])
    a.send("hi")
    assert "limit" in until(a, "error")["text"] and len(fake.models) == 2


@pytest.mark.parametrize("answer, says", [(("SAFETY", []), "declined"), (("BLOCK", []), "declined"), (("MAX_TOKENS", [text("a")]), "cut off"),
                                          (503, "busy"), (404, "cannot use"), (400, "refused")])
def test_errors(chat, answer, says):
    a, _ = chat([answer])
    a.send("x")
    assert says in until(a, "error")["text"]


def test_stop(chat):
    a, _ = chat([[text("word " * 300)]], delay=.02)
    a.send("x")
    until(a, "text")
    a.stop()
    until(a)
    assert a.events[-1]["text"] == "Stopped."


def test_account(monkeypatch, tmp_path):
    fake = FakeGemini()
    monkeypatch.setattr(gemini, "URL", fake.url)
    monkeypatch.setattr(gemini, "HOME", tmp_path)
    assert gemini.account()["account"] is None
    for bad in ("", "wrong", "with space"):
        with pytest.raises(AiError):
            gemini.connect(bad)
    gemini.connect(f" {KEY}\n")
    assert gemini.account() == dict(account="key", model="gemini-3.5-flash-lite", models=NAMES)
    assert os.name == "nt" or (tmp_path / "gemini.json").stat().st_mode & 0o77 == 0
    gemini.choose("gemini-helium")
    assert gemini.make_client().model == "gemini-helium"
    with pytest.raises(AiError):
        gemini.choose("other")
    gemini.disconnect()
    assert gemini.account()["account"] is None
