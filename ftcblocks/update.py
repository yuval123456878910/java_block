"""Updates FTC Blocks itself to the latest commit on GitHub.

A folder made with git is pulled. Any other copy, such as one of the installer, gets the files of the download.
"""

import ast
import io
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import httpx2

from .git import Git
from .project import HOME, ProjectError, write_atomic

ROOT = Path(__file__).resolve().parent.parent
REPO, BRANCH = "https://github.com/yuval123456878910/java_block", "main"
API = "https://api.github.com/repos/yuval123456878910/java_block"
OURS = ("ftcblocks", "installer", "docs", "examples", "tests")   # the folders that belong to the app


def _get(url, wait=30):
    try:
        r = httpx2.get(url, follow_redirects=True, timeout=wait)
        r.raise_for_status()
        return r
    except httpx2.HTTPError:
        raise ProjectError("GitHub cannot be reached. Check the internet connection. The Wi-Fi of a robot has no internet.") from None


def _needs(text):
    """The packages that a pyproject.toml asks for."""
    m = re.search(r"^dependencies = (\[.*?^\])", text, re.S | re.M)
    return ast.literal_eval(m[1]) if m else []


class Update:
    def __init__(self, root=ROOT, repo=REPO):
        self.root, self.repo = root, repo
        self.git = Git(root) if (root / ".git").exists() else None

    def _have(self):
        if self.git:
            return self.git.run("rev-parse", "HEAD").strip()
        try:
            return (self.root / ".version").read_text("utf-8").strip() or None
        except OSError:
            return None

    def check(self):
        """dict(have, latest, news: what changed since, as far as it is known)"""
        if not (self.root / "pyproject.toml").exists():
            raise ProjectError("This copy was installed with pip, so update it with pip too.")
        have = self._have()
        if self.git:
            self.git.run("fetch", "--quiet", self.repo, BRANCH, wait=300)
            latest = self.git.run("rev-parse", "FETCH_HEAD").strip()
            news = self.git.run("log", "--no-merges", "-n", "20", "--format=%s", "HEAD..FETCH_HEAD").splitlines()
            if not int(self.git.run("rev-list", "--count", "HEAD..FETCH_HEAD")):
                latest = have   # this one is as new, or has commits of its own on top
        else:
            m = re.search(rf"([0-9a-f]{{40}}) refs/heads/{BRANCH}\n", _get(f"{self.repo}/info/refs?service=git-upload-pack").text)
            if not m:
                raise ProjectError("GitHub gave an answer that this version does not understand.")
            latest, news = m[1], []
            if have and have != latest:
                try:   # only nice to have; GitHub allows few of these an hour
                    news = [c["commit"]["message"].split("\n")[0] for c in _get(f"{API}/compare/{have}...{latest}").json()["commits"] if len(c["parents"]) < 2][::-1][:20]
                except (ProjectError, KeyError, ValueError):
                    pass
        return dict(have=have, latest=latest, news=news)

    def apply(self):
        """Puts the newest version in place. It runs from the next start on."""
        if self.git:
            got = self.check()
            if got["have"] == got["latest"]:
                return
            self._install(self.git.run("show", "FETCH_HEAD:pyproject.toml"))
            code, _, said = self.git.run("merge", "--ff-only", "FETCH_HEAD", check=False, wait=120)
            if code:
                raise ProjectError("The code of FTC Blocks was changed on this computer, so git cannot put the new version over it. Nothing was changed.\n" + said[-400:])
            return
        try:
            z = zipfile.ZipFile(io.BytesIO(_get(f"{self.repo}/archive/refs/heads/{BRANCH}.zip", 300).content))
        except zipfile.BadZipFile:
            raise ProjectError("The download is not complete. Try again.") from None
        with z, tempfile.TemporaryDirectory(prefix="ftcblocks-") as t:
            z.extractall(t)
            new = next((p for p in Path(t).iterdir() if (p / "ftcblocks/__main__.py").exists() and (p / "pyproject.toml").exists()), None)
            if not new:
                raise ProjectError("The download is not complete. Try again.")
            self._install((new / "pyproject.toml").read_text("utf-8"))
            self._replace(new)
            write_atomic(self.root / ".version", z.comment[:40])

    def _install(self, project):
        """New packages come first: if that fails, the app is still the old one."""
        needs = _needs(project)
        if set(needs) <= set(_needs((self.root / "pyproject.toml").read_text("utf-8"))):
            return
        uv = next((p for p in (self.root.parent / "tool/uv", self.root.parent / "tool/uv.exe") if p.exists()), None)   # from the installer
        cmd = [uv, "pip", "install", "--python", sys.executable] if uv else [sys.executable, "-m", "pip", "install"]
        r = subprocess.run([*map(str, cmd), *needs], stdin=subprocess.DEVNULL, capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode:
            raise ProjectError("The parts that the new version needs could not be installed. The old version still works.\n" + r.stderr.decode("utf-8", "replace")[-400:])

    def _replace(self, new):
        """File by file: Windows does not let go of the folder that a program runs in."""
        def files(top):
            return {p.relative_to(top) for p in top.rglob("*") if p.is_file() and "__pycache__" not in p.parts}
        fresh = files(new)
        gone = {(self.root / d / f).relative_to(self.root) for d in OURS if (self.root / d).is_dir() for f in files(self.root / d)} - fresh
        kept = HOME / "backups" / "app-before-update"
        shutil.rmtree(kept, ignore_errors=True)
        done = []
        try:
            for f in sorted(fresh | gone):
                here, data = self.root / f, (new / f).read_bytes() if f in fresh else None
                old = here.read_bytes() if here.exists() else None
                if old == data:
                    continue
                if old is not None:
                    write_atomic(kept / f, old)
                done.append((here, old))
                if data is None:
                    here.unlink()
                else:
                    write_atomic(here, data)
        except OSError as e:
            for here, old in reversed(done):
                try:
                    here.unlink(missing_ok=True) if old is None else write_atomic(here, old)
                except OSError:
                    pass
            raise ProjectError(f"The new files could not be written ({e}). The old version is back.") from None
