"""The assistant with Google's Gemini, through the public Gemini API and a key of the user's own Google account.

The conversation, the tools and the way changes are accepted are those of ai.py.  Android Studio's sign-in belongs
to a service that Google keeps for its own programs, so it cannot be used here.
"""

import json
import os
import re

from .ai import SYSTEM, SYSTEM_JAVA, TOOLS, AiError, Assistant, _Stopped
from .project import HOME, write_atomic

URL = "https://generativelanguage.googleapis.com/v1beta/"
KEYS = "https://aistudio.google.com/apikey"   # where the user signs in with Google and makes a key
# The free use of a key is counted in requests, for each model on its own; the smallest models allow the most.
SMALL = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-helium", "gemini-4-hydrogen"]   # the first one the key can use is the default
MODELS = SMALL + ["gemini-4-neon", "gemini-4-carbon"]
MAX_CONTEXT = 60_000   # characters of the open file that go along with a question
SAVE = """

You may use only a few requests a day, and every round of tool calls is one. So:
- The list of files and the file open in the editor come with the question. Do not ask for them again.
- Call all the tools you need at once, in the same turn.
- Propose all changes of a task in one turn, and write your explanation in that same turn, before the tool calls. \
You are not asked again once the user has accepted them."""
BLOCKED = {"SAFETY", "RECITATION", "LANGUAGE", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII"}
RETRY = {"MALFORMED_FUNCTION_CALL", "MALFORMED_RESPONSE", "UNEXPECTED_TOOL_CALL"}


class GoogleError(Exception):
    def __init__(self, status, body):
        try:
            got = json.loads(body)
            error = (got[0] if isinstance(got, list) else got)["error"]
        except (ValueError, LookupError, TypeError):
            error = {}
        self.status = status
        self.reasons = {d.get("reason") for d in error.get("details", []) if isinstance(d, dict)}
        super().__init__(error.get("message") or f"Google answered with error {status}.")


def explain(e):
    """An error of the Gemini API in words for the user."""
    import httpx2

    if isinstance(e, GoogleError):
        if e.status == 401 or "API_KEY_INVALID" in e.reasons:
            return "Google did not accept this key. Copy it again, or make a new one."
        if e.status == 429:
            return "Google’s limit for this model on your account is reached. Wait a while, or choose another model below."
        if e.status == 404:
            return "Your account cannot use this model. Choose another one below."
        if e.status >= 500:
            return "Gemini is busy or has a problem right now. Try again in a moment, or choose another model below."
        return f"Google refused this: {e}"
    if isinstance(e, httpx2.TransportError):
        return "Could not reach Google. Check your internet connection."
    return str(e) if isinstance(e, AiError) else f"{type(e).__name__}: {e}"


class Client:
    def __init__(self, key, model=None, others=None):
        import httpx2   # comes with anthropic; takes a moment to load

        self.model, self.others = model, others or {}   # others: all models of the account, with their names
        self.http = httpx2.Client(base_url=URL, headers={"x-goog-api-key": key}, timeout=httpx2.Timeout(300, connect=20))

    def models(self):
        got = self.http.get("models", params=dict(pageSize=1000))
        if got.status_code != 200:
            raise GoogleError(got.status_code, got.text)
        return {m["name"].removeprefix("models/"): m.get("displayName") or m["name"] for m in got.json().get("models", [])
                if "generateContent" in m.get("supportedGenerationMethods", [])}

    def stream(self, body):
        return self.http.stream("POST", f"models/{self.model}:streamGenerateContent", params=dict(alt="sse"), json=body)


# ---------------------------------------------------------------- the account

def _settings():
    try:
        got = json.loads((HOME / "gemini.json").read_text("utf-8"))
        return got if isinstance(got, dict) and got.get("key") and got.get("models") else {}
    except (OSError, ValueError):
        return {}


def _save(got):
    write_atomic(HOME / "gemini.json", json.dumps(got).encode())
    if os.name != "nt":
        os.chmod(HOME / "gemini.json", 0o600)


def account():
    """Never the key itself."""
    got = _settings()
    return dict(account="key" if got else None, model=got.get("model"), models=got.get("models", {}))


def connect(key):
    """Checks a key by asking which models it can use, then remembers it."""
    key = (key or "").strip()
    if not key:
        raise AiError("Paste your key first.")
    if not re.fullmatch(r"[\x21-\x7e]+", key):
        raise AiError("That does not look like a key.")
    try:
        can = Client(key).models()
    except Exception as e:
        raise AiError(explain(e)) from None
    models = {m: can[m] for m in MODELS if m in can} or {m: n for m, n in can.items() if m.startswith("gemini-")}
    if not models:
        raise AiError("This key works, but Google offers it no Gemini model for chatting.")
    _save(dict(key=key, models=models, model=next(iter(models))))


def choose(model):
    got = _settings()
    if model not in got.get("models", {}):
        raise AiError("Unknown model.")
    _save(dict(got, model=model))


def disconnect():
    (HOME / "gemini.json").unlink(missing_ok=True)


def make_client():
    got = _settings()
    if not got:
        raise AiError("Connect your Google account first.")
    return Client(got["key"], got["model"], got["models"])


# ---------------------------------------------------------------- the conversation

class Gemini(Assistant):
    NAME = "Gemini"
    explain = staticmethod(explain)

    def __init__(self, project, lock, client=make_client):
        super().__init__(project, lock, client)
        self.requests = 0
        self.known = {}      # what Gemini was told about the project: name -> text
        self.full = set()    # models whose limit was reached during this question

    def poll(self, after, wait=20):
        return dict(super().poll(after, wait), requests=self.requests)

    def send(self, *args):
        self.full = set()
        super().send(*args)

    def _context(self, path):
        out = []
        with self.lock:
            p = self.project
            now = {"list of files": json.dumps(dict(java=[p.rel(f) for f in p.java_files()], configurations=[p.rel(f) for f in p.configs()],
                                                    devices=p.devices()), ensure_ascii=False)}
            if path:
                self._known(path)
                now[path] = p.read(path)[0]
        for name, text in now.items():
            if len(text) <= MAX_CONTEXT and self.known.get(name) != text:
                self.known[name] = text
                out.append(f"<project name={json.dumps(name)}>\n{text}\n</project>")
        return out

    def _message(self, texts):
        return dict(role="user", parts=[dict(text=t) for t in texts])

    def _ask(self, client):
        """One request; shows the answer as it arrives. Returns its parts, as Google wants them back, and why it ended."""
        body = dict(contents=self.messages, systemInstruction=dict(parts=[dict(text=(SYSTEM_JAVA if self.project.regular else SYSTEM) + SAVE)]), tools=[dict(functionDeclarations=[
            dict(name=t["name"], description=t["description"], parametersJsonSchema=t["input_schema"]) for t in TOOLS])])
        parts, end = [], None
        self.requests += 1
        self.emit("working", on="")
        with client.stream(body) as answer:
            self.stream = answer
            if answer.status_code != 200:
                raise GoogleError(answer.status_code, answer.read())
            for line in answer.iter_lines():
                if self.stopping:
                    raise _Stopped
                if not line.startswith("data:"):
                    continue
                got = json.loads(line[5:])
                if "error" in got:
                    raise GoogleError(got["error"].get("code") or 500, json.dumps(got))
                if (got.get("promptFeedback") or {}).get("blockReason"):
                    return [], "SAFETY"
                for candidate in (got.get("candidates") or [])[:1]:
                    end = candidate.get("finishReason") or end
                    for p in (candidate.get("content") or {}).get("parts") or []:
                        self._add(parts, p)
        return parts, end

    def _ask_any(self, client):
        """At the limit of one small model, goes on with the next; never by itself with one that may cost much more."""
        while True:
            try:
                return self._ask(client)
            except GoogleError as e:
                self.full.add(client.model)
                left = [m for m in SMALL if m in client.others and m not in self.full]
                if e.status != 429 or client.model not in SMALL or not left:
                    raise
                self.emit("note", text=f"The limit of {client.others.get(client.model, client.model)} is reached. Going on with {client.others[left[0]]}.")
                client.model = left[0]

    def _add(self, parts, p):
        text = p.get("text")
        if p.get("thought") and "thoughtSignature" not in p:
            return   # a summary of its thinking; not needed again
        if text and not p.get("thought"):
            self.emit("text", text=text)
        if "functionCall" in p:
            self.emit("working", on=p["functionCall"].get("name", ""))
        # Pieces of plain text become one; anything signed goes back exactly as it came.
        if set(p) == {"text"} and parts and set(parts[-1]) == {"text"}:
            parts[-1] = dict(text=parts[-1]["text"] + text)
        elif p != dict(text=""):
            parts.append(p)

    def _step(self, client, start):
        for attempt in range(3):
            if self.stopping:
                raise _Stopped
            parts, end = self._ask_any(client)
            if end not in RETRY:
                break
        if end in BLOCKED:
            del self.messages[start:]   # otherwise every later question would be declined as well
            self.emit("error", text="Gemini declined this request. Try asking it in another way.")
            return True
        calls = [p["functionCall"] for p in parts if "functionCall" in p]
        if end != "STOP" or not parts:
            self.emit("error", text="The answer was cut off. Try again, or try a smaller step.")
            return True

        self.messages.append(dict(role="model", parts=parts))
        if not calls:
            return True
        results, saved = [], True
        for c in calls:
            try:
                if self.stopping:
                    raise AiError("The user stopped the work before this ran.")
                got = self._call(c.get("name"), c.get("args") or {})
                saved = saved and c["name"] in ("edit_file", "create_file") and got == "Saved."
                out = dict(result=got)
            except Exception as e:   # Gemini is told, and the conversation stays complete
                out, saved = dict(error=str(e) or type(e).__name__), False
            results.append(dict(functionResponse=dict(name=c.get("name"), response=out, **({"id": c["id"]} if "id" in c else {}))))
        self.messages.append(dict(role="user", parts=results))
        if self.stopping:
            raise _Stopped
        # It explained and changed everything in one go, so another request would only fetch "Done".
        return saved and any(p.get("text", "").strip() and not p.get("thought") for p in parts)
