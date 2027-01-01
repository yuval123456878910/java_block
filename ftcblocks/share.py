"""Sharing the open project with other people on the same Wi-Fi (experimental).

A second web server listens on the network, but only while the user has this switched on. Guests join with a code that is
shown on the first computer. They use a browser, or their own
FTC Blocks (join.py). They may edit the code; everything that runs programs or looks outside the project is refused.
"""

import difflib
import http.client
import ipaddress
import json
import os
import re
import secrets
import socket
import threading
import time

from .asks import AWAY

PORT = 8765
LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"   # without those that look alike
MOST = 12   # guests at the same time

# What a guest may ask for. Anything else, such as terminals (also those with an assistant), Gradle, tests and other folders, is only for the host.
GUEST = {"start", "blocks", "refresh", "read", "parse", "typed", "generate", "write", "stamp", "create", "delete", "rename", "rename_class", "rename_file", "copy_file", "move_file",
         "new_folder", "rename_folder", "delete_folder",
         "opmodes", "combine", "config_read", "config_write", "save_custom", "custom_stamp", "reload_blocks", "tests", "save_tests", "people", "answer_ask", "working",
         "versions", "version", "restore", "search", "complete", "locate", "explain",
         "ai_account", "ai_new", "ai_send", "ai_poll", "ai_stop", "ai_answer", "ai_undo",
         "sync", "sync_read", "sync_write", "ask_ai"}   # the last four are for people who joined with a copy (join.py). Of the AI only the chats, which can do no more than the guest; and only if the host allows it


def private(address):
    try:
        ip = ipaddress.ip_address(address.split("%")[0])
    except ValueError:
        return False
    return ip.is_private or ip.is_loopback


def addresses():
    """The addresses of this computer on its networks, the most likely one first."""
    found = []
    for target in ("192.168.43.1", "10.255.255.255", "8.8.8.8"):   # nothing is sent; this only asks which network would be used. The first is a Control Hub.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            try:
                s.connect((target, 9))
                found.append(s.getsockname()[0])
            except OSError:
                pass
    try:
        found += socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        pass
    return [a for a in dict.fromkeys(reversed(found[:3])) if private(a) and not a.startswith("127.")] + [
        a for a in dict.fromkeys(found[3:]) if private(a) and not a.startswith("127.") and a not in found[:3]]


def join_friend(address, name, code):
    """Joins the project that somebody else shares, at the address on their screen. -> (its address, the token)"""
    m = re.fullmatch(r"(?:http://)?(\d{1,3}(?:\.\d{1,3}){3})(?::(\d{1,5}))?/?", str(address).strip(), re.I | re.A)
    if not m or not private(m[1]) or not 0 < int(m[2] or PORT) < 65536:
        raise ValueError(f"Type the address as it is on your friend's screen, such as 192.168.1.20:{PORT}.")
    if not str(code).strip():
        raise ValueError("Type the code that is on your friend's screen.")
    host, port = m[1], int(m[2] or PORT)
    c = http.client.HTTPConnection(host, port, timeout=8)   # not through a proxy: it is on the same network
    try:
        c.request("POST", "/api/join", json.dumps(dict(name=clean_name(name), code=str(code).strip()[:20])))
        got = json.loads(c.getresponse().read(10_000))
        token, error = got.get("token"), got.get("error")
    except OSError:
        raise ValueError("Your friend's computer does not answer. Check the address, that you are on the same Wi-Fi, and that sharing is still on.") from None
    except (ValueError, AttributeError, http.client.HTTPException):
        token = error = None
    finally:
        c.close()
    if isinstance(token, str) and re.fullmatch(r"[\w-]{10,100}", token, re.A):
        return f"http://{host}:{port}", token
    raise ValueError(str(error)[:200] if error else "There is no shared project at this address.")


def person(name):
    """always: the AIs that may change this person's files without asking. working: files marked as being worked on."""
    return dict(name=name, path=None, seen=time.monotonic(), always=set(), working=set(), chats={})   # chats: a guest's own, by the name of the assistant


def stop_chats(person):
    for c in list(person["chats"].values()):
        c.stop()
    person["chats"].clear()


class Share:
    def __init__(self, host):
        self.code = "".join(secrets.choice(LETTERS) for _ in range(6))
        self.host = host
        self.guests = {}   # token -> the same
        self.server = None   # set by serve()
        self.wait = threading.Lock()

    def join(self, name, code):
        """-> token, or None for a wrong code. Wrong codes are answered slowly and one at a time, so that guessing is hopeless."""
        with self.wait:
            if not secrets.compare_digest(str(code).strip().upper().encode(), self.code.encode()):
                time.sleep(1)
                return None
            self.tidy()
            if len(self.guests) >= MOST:
                raise ValueError(f"There are already {MOST} people here.")
            taken = {p["name"].lower() for p in [self.host, *self.guests.values()]}
            name = first = clean_name(name) or "Guest"
            n = 2
            while name.lower() in taken:
                name, n = f"{first} {n}", n + 1
            token = secrets.token_urlsafe(24)
            self.guests[token] = person(name)
            return token

    def tidy(self):
        """Forgets guests who left an hour ago; until then they can come back without the code."""
        for t, p in list(self.guests.items()):
            if time.monotonic() - p["seen"] > 3600:
                self.guests.pop(t, None)
                stop_chats(p)

    def people(self, me):
        """away: not connected, but the files this person marked still are."""
        now = time.monotonic()
        return [dict(name=p["name"], path=p["path"], working=sorted(p["working"]), me=p is me, away=p is not me and now - p["seen"] >= AWAY) for p in [self.host, *list(self.guests.values())] if p is me or now - p["seen"] < AWAY or p["working"]]

    def stop(self):
        for p in list(self.guests.values()):
            stop_chats(p)
        self.guests.clear()
        if self.server:
            self.server.app = None   # connections that are still open get nothing any more
            self.server.shutdown()
            self.server.server_close()


def clean_name(name):
    return "".join(c for c in str(name or "") if c.isprintable()).strip()[:20]


# ------------------------------------------------------------------ two people in one file

def _changes(base, new):
    """[(from line, to line, new lines)]"""
    a, z = 0, 0
    most = min(len(base), len(new))
    while a < most and base[a] == new[a]:
        a += 1
    while z < most - a and base[-1 - z] == new[-1 - z]:
        z += 1
    x, y = base[a:len(base) - z], new[a:len(new) - z]
    return [(i + a, j + a, y[k:m]) for op, i, j, k, m in difflib.SequenceMatcher(None, x, y, autojunk=False).get_opcodes() if op != "equal"]


def merge(base, mine, theirs):
    """Both changes in one text, or None if they are about the same lines."""
    if mine == base or mine == theirs:
        return theirs
    if theirs == base:
        return mine
    base = base.splitlines(True)
    a, b = _changes(base, theirs.splitlines(True)), _changes(base, mine.splitlines(True))
    out, at = [], 0
    while a or b:
        if a and b:
            (i, j, x), (k, m, y) = a[0], b[0]
            if a[0] == b[0]:
                b.pop(0)
                continue
            if i < m and k < j or i == j and k < i < m or k == m and i < k < j:
                return None
            first = a if (i, j) <= (k, m) else b
        else:
            first = a or b
        i, j, new = first.pop(0)
        out += base[at:i] + new
        at = j
    return "".join(out + base[at:])


REUSE = os.name != "nt"   # on Windows this would let another program take the same port
