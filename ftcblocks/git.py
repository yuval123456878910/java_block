"""Git and GitHub in simple steps: save a version, get the changes of the team, send mine.

Runs the user's own git, with the sign-in that git has already. Nothing here ever throws work away or rewrites what was sent.
"""

import os
import re
import shutil
import subprocess

from .project import ProjectError

ADDRESS = re.compile(r"https://[\w.-]+(?::\d+)?/[\w./~-]+|git@[\w.-]+:[\w./~-]+")
OFFICIAL = re.compile(r"[/:]FIRST-Tech-Challenge/", re.I)
SIGN_IN = re.compile(r"could not read (username|password)|authentication failed|permission denied|terminal prompts disabled|access denied|\b403\b|invalid username", re.I)


class Git:
    def __init__(self, root):
        self.root = root
        self.program = shutil.which("git")

    def run(self, *args, wait=60, check=True):
        if not self.program:
            raise ProjectError("Git is not installed on this computer. Get it from git-scm.com, then start FTC Blocks again.")
        env = dict(os.environ, GIT_TERMINAL_PROMPT="0", LC_ALL="C", GIT_EDITOR="true")   # it cannot ask anything here; a sign-in window of git still works
        env.setdefault("GIT_SSH_COMMAND", "ssh -oBatchMode=yes")
        try:
            r = subprocess.run([self.program, *args], cwd=self.root, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=wait,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except subprocess.TimeoutExpired:
            raise ProjectError("Git took too long. Check the internet connection and try again.") from None
        out, said = r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace").strip()
        if check and r.returncode:
            raise ProjectError(self._explain(said or out.strip()))
        return out if check else (r.returncode, out, said)

    @staticmethod
    def _explain(said):
        if SIGN_IN.search(said):
            return "GitHub did not accept the sign-in of this computer, or you may not change that repository. Sign in once in the terminal, for example with: gh auth login"
        if re.search(r"repository .*not found|does not appear to be a git repository", said, re.I):
            return "There is no repository at that address, or you are not signed in to it."
        if re.search(r"could not resolve host|unable to access|connection|timed out", said, re.I):
            return "GitHub cannot be reached. Check the internet connection. The Wi-Fi of a robot has no internet."
        if re.search(r"tell me who you are|unable to auto-detect email|empty ident", said, re.I):
            return "Git does not know your name yet."
        return "Git says: " + said[-600:]

    def _one(self, *args):
        """The answer in one line, or None."""
        code, out, _ = self.run(*args, check=False)
        return out.strip() or None if not code else None

    def _changes(self, *more):
        """[(state, path from the top of the repository)] of this project"""
        got = self.run("status", "--porcelain", "-z", "--no-renames", "--untracked-files=all", *more, "--", ".")
        return [(x[:2], x[3:]) for x in got.split("\0") if x]

    def status(self):
        if not self.program:
            return dict(installed=False, repo=False)
        if not self._one("rev-parse", "--show-toplevel"):
            return dict(installed=True, repo=False)
        address = self._one("remote", "get-url", "origin")
        behind = ahead = None
        there = self._there()
        if there:
            behind, ahead = map(int, self.run("rev-list", "--left-right", "--count", f"{there}...HEAD").split())
        kind = lambda s: "new" if s in ("??", "A ", "AM") else "deleted" if "D" in s else "changed"
        log = self._one("log", "-n", "15", "--format=%h%x09%an%x09%ar%x09%s", "--", ".") or ""
        return dict(installed=True, repo=True, branch=self._one("symbolic-ref", "--short", "-q", "HEAD"), address=self._shown(address), official=bool(address and OFFICIAL.search(address)),
                    behind=behind, ahead=ahead, changes=[dict(path=p, kind=kind(s)) for s, p in self._changes()],
                    who=bool(self._one("config", "user.name") and self._one("config", "user.email")),
                    log=[dict(zip(("id", "who", "when", "text"), x.split("\t", 3))) for x in log.splitlines()])

    @staticmethod
    def _shown(address):
        return re.sub(r"(?<=://)[^/@]*@", "", address) if address else None   # without a password that somebody put in it

    def _there(self):
        """The branch on GitHub that belongs to this one, as far as it is known here. None if there is none."""
        if not self._one("rev-parse", "--verify", "-q", "HEAD"):
            return None
        up = self._one("rev-parse", "--abbrev-ref", "@{u}")
        branch = self._one("symbolic-ref", "--short", "-q", "HEAD")
        return up or (f"origin/{branch}" if branch and self._one("rev-parse", "--verify", "-q", f"refs/remotes/origin/{branch}") else None)

    def start(self):
        if not self._one("rev-parse", "--show-toplevel"):
            self.run("init", "-b", "main")
            ignore = self.root / ".gitignore"
            if not ignore.exists():
                ignore.write_text("build/\nout/\n.gradle/\n.idea/\nlocal.properties\n*.class\n*.iml\n", "utf-8")

    def who(self, name, email):
        """For this project only."""
        name, email = name.strip(), email.strip()
        if not name or not re.fullmatch(r"[^\s@<>]+@[^\s@<>]+", email):
            raise ProjectError("Write your name and an e-mail address.")
        self.run("config", "--local", "user.name", name)
        self.run("config", "--local", "user.email", email)

    def connect(self, address):
        address = address.strip()
        if not ADDRESS.fullmatch(address):
            raise ProjectError("Copy the address of the repository from GitHub, for example https://github.com/our-team/robot")
        if OFFICIAL.search(address):
            raise ProjectError("That is the repository of FIRST, where you cannot send your code. Use one of your own.")
        self.run("remote", "set-url" if self._one("remote", "get-url", "origin") else "add", "origin", address)

    def _ready(self):
        if self._one("rev-parse", "-q", "--verify", "MERGE_HEAD"):
            raise ProjectError("Git is in the middle of putting changes together. Finish that first, for example in Android Studio.")
        if not self._one("symbolic-ref", "--short", "-q", "HEAD"):
            raise ProjectError("The project is not on a branch now. Choose one first, for example in Android Studio.")

    def save(self, text, paths):
        self._ready()
        if not text.strip():
            raise ProjectError("Write in a few words what you changed.")
        now = {p for _, p in self._changes()}
        paths = [p for p in paths if p in now]
        if not paths:
            raise ProjectError("Choose at least one file.")
        names = [f":(top,literal){p}" for p in paths]
        for i in range(0, len(names), 100):   # Windows allows only so many letters in a command
            self.run("add", "-A", "--", *names[i:i + 100])
        if len(names) == len(now):
            self.run("commit", "-m", text.strip(), "--", ".")
        elif len(names) > 100:
            raise ProjectError("Choose all files, or at most 100.")
        else:
            self.run("commit", "-m", text.strip(), "--only", "--", *names)

    def get(self, prefer=None):
        """prefer: mine or theirs, for lines that both changed. Returns dict(conflicts) if somebody has to choose, else dict(text)."""
        self._ready()
        if any(s != "??" for s, _ in self._changes()):
            raise ProjectError("Save a version of your own changes first. Then nothing of them can get lost.")
        self.run("fetch", "origin", wait=300)
        there = self._there()
        if not there:
            return dict(text="There is nothing on GitHub for this branch yet.")
        before = self._one("rev-parse", "HEAD")
        code, out, said = self.run("merge", "--no-edit", *(["-X", dict(mine="ours", theirs="theirs")[prefer]] if prefer else []), there, wait=120, check=False)
        if code:
            both = [p for p in self.run("diff", "--name-only", "-z", "--diff-filter=U").split("\0") if p]
            if self._one("rev-parse", "-q", "--verify", "MERGE_HEAD"):
                self.run("merge", "--abort")
            if both and not prefer:
                return dict(conflicts=both)
            if both:
                raise ProjectError("One of you deleted a file that the other one changed, so this has to be solved by hand, for example in Android Studio: " + ", ".join(both))
            if "unrelated histories" in said:
                raise ProjectError("The repository on GitHub was started separately from this project. Make an empty one, without a README, and use its address.")
            raise ProjectError(self._explain(said or out))
        n = self._one("rev-list", "--count", "--no-merges", f"{before}..HEAD") or "0"
        return dict(text="You already have everything." if n == "0" else f"Got {n} new version{'' if n == '1' else 's'} of your team.")

    def send(self):
        self._ready()
        address = self._one("remote", "get-url", "--push", "origin")
        if not address:
            raise ProjectError("Connect the project to GitHub first.")
        if OFFICIAL.search(address):
            raise ProjectError("This project is still connected to the repository of FIRST, where you cannot send your code. Connect it to one of your own first.")
        if not self._one("rev-parse", "--verify", "-q", "HEAD"):
            raise ProjectError("Save a version first.")
        code, out, said = self.run("push", "-u", "origin", "HEAD", wait=300, check=False)
        if code:
            if re.search(r"non-fast-forward|fetch first|\[rejected\]", said):
                raise ProjectError("Your team sent something in the meantime. Get the changes of the team first, then send yours.")
            raise ProjectError(self._explain(said or out))
