"""A stand-in for the Claude API: plays back scripted answers over HTTP, so the real SDK is used."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

KEY = "test-key"


def text(t):
    return dict(type="text", text=t)


def tool(name, **args):
    return dict(type="tool_use", id=f"toolu_{time.monotonic_ns()}", name=name, input=args)


def note(t):
    return dict(type="thinking", thinking=t, signature="sig")


class FakeClaude:
    """script: a list of answers, each a list of blocks, or (stop_reason, blocks), or an HTTP error number."""

    def __init__(self, script=(), delay=0):
        self.script, self.delay, self.requests = list(script), delay, []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def reply(self, code, body, ctype="application/json"):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def error(self, code, message):
                self.reply(code, json.dumps(dict(type="error", error=dict(type="x", message=message))).encode())

            def do_GET(self):
                if self.headers.get("Authorization") != f"Bearer {KEY}":
                    return self.error(401, "invalid API key")
                self.reply(200, json.dumps(dict(data=[], has_more=False, first_id=None, last_id=None)).encode())

            def do_POST(self):
                outer.requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                got = outer.script.pop(0)
                if isinstance(got, int):
                    return self.error(got, "Your credit balance is too low")
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                try:
                    outer.play(self.wfile, *(got if isinstance(got, tuple) else (None, got)))
                except OSError:   # the app hung up
                    pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, args=(.02,), daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def play(self, out, stop, blocks):
        def send(kind, **data):
            out.write(f"event: {kind}\ndata: {json.dumps(dict(data, type=kind))}\n\n".encode())
            out.flush()

        send("message_start", message=dict(id="msg_1", type="message", role="assistant", model="claude-opus-5-6", content=[],
                                           stop_reason=None, stop_sequence=None, usage=dict(input_tokens=1000, output_tokens=1)))
        for i, b in enumerate(blocks):
            empty = dict(b, **{k: v for k, v in dict(text="", thinking="", signature="", input={}).items() if k in b})
            send("content_block_start", index=i, content_block=empty)
            if b["type"] == "text":
                parts = [dict(type="text_delta", text=b["text"][n:n + 12]) for n in range(0, len(b["text"]), 12)]
            elif b["type"] == "thinking":
                parts = [dict(type="thinking_delta", thinking=b["thinking"]), dict(type="signature_delta", signature=b["signature"])]
            else:
                j = json.dumps(b["input"])
                parts = [dict(type="input_json_delta", partial_json=j[n:n + 20]) for n in range(0, len(j), 20)]
            for d in parts:
                time.sleep(self.delay)
                send("content_block_delta", index=i, delta=d)
            send("content_block_stop", index=i)
        stop = stop or ("tool_use" if any(b["type"] == "tool_use" for b in blocks) else "end_turn")
        send("message_delta", delta=dict(stop_reason=stop, stop_sequence=None), usage=dict(output_tokens=100))
        send("message_stop")
