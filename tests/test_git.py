"""Git and GitHub, with repositories on this computer, and updating the app."""

import io
import subprocess
import zipfile

import pytest
from test_project import TELEOP, demo   # noqa: F401
from test_share import ask, shared   # noqa: F401

from ftcblocks import git as git_module
from ftcblocks import update
from ftcblocks.git import Git
from ftcblocks.project import ProjectError
from ftcblocks.server import App


def sh(folder, *args):
    return subprocess.run(["git", *args], cwd=folder, check=True, capture_output=True, text=True).stdout


@pytest.fixture(autouse=True)
def own_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))


@pytest.fixture
def team(demo, tmp_path):
    """The app of one person, the repository, and the copy of somebody else."""
    app = App()
    app.api_open(str(demo))
    assert app.api_git() == dict(installed=True, repo=False)
    app.api_git_do("start")
    st = app.api_git_do("who", name="Dana", email="dana@example.com")["status"]
    assert st["who"] and st["ahead"] is None and TELEOP in {c["path"] for c in st["changes"]}
    st = app.api_git_do("save", text="First", paths=[c["path"] for c in st["changes"]])["status"]
    assert not st["changes"] and st["log"][0]["text"] == "First"
    hub = tmp_path / "hub.git"
    sh(tmp_path, "init", "--bare", "-b", "main", str(hub))
    sh(demo, "remote", "add", "origin", str(hub))
    assert app.api_git_do("send")["status"]["ahead"] == 0
    other = tmp_path / "other"
    sh(tmp_path, "clone", str(hub), str(other))
    sh(other, "config", "user.name", "Noa")
    sh(other, "config", "user.email", "noa@example.com")
    return app, demo, other


def change(folder, old, new, send=True):
    f = folder / TELEOP
    f.write_text(f.read_text().replace(old, new, 1))
    if send:
        sh(folder, "commit", "-am", "x")
        sh(folder, "push")


def test_send_and_get(team):
    app, mine, other = team
    change(other, "package", "// Noa\npackage")
    f = mine / TELEOP
    f.write_text(f.read_text() + "// Dana\n")
    with pytest.raises(ProjectError, match="Save a version"):
        app.api_git_do("get")
    (mine / "notes.txt").write_text("x")
    st = app.api_git_do("save", text="-m $(x) `y`", paths=[TELEOP])["status"]
    assert st["ahead"] == 1 and [c["path"] for c in st["changes"]] == ["notes.txt"] and st["log"][0]["text"] == "-m $(x) `y`"
    with pytest.raises(ProjectError, match="in the meantime"):
        app.api_git_do("send")
    assert app.api_git_do("get")["text"] == "Got 1 new version of your team."
    assert "// Noa" in f.read_text() and "// Dana" in f.read_text()
    assert app.api_git_do("send")["status"]["ahead"] == 0
    assert app.api_git_do("get")["text"] == "You already have everything."


@pytest.mark.parametrize("prefer", ["mine", "theirs"])
def test_the_same_lines(team, prefer):
    app, mine, other = team
    change(other, "package", "/* Noa */ package")
    change(mine, "package", "/* Dana */ package", False)
    app.api_git_do("save", text="x", paths=[TELEOP])
    before = (mine / TELEOP).read_text()
    assert app.api_git_do("get")["conflicts"] == [TELEOP]
    assert (mine / TELEOP).read_text() == before and not app.api_git()["changes"]
    app.api_git_do("get", prefer=prefer)
    text = (mine / TELEOP).read_text()
    assert ("Dana" in text, "Noa" in text) == (prefer == "mine", prefer == "theirs")


def test_only_the_project_and_the_chosen_files(team):
    """A project inside a bigger repository leaves the rest alone, also what was staged elsewhere."""
    app, mine, other = team
    (mine / "elsewhere.txt").write_text("x")
    sh(mine, "add", "elsewhere.txt")
    (mine / TELEOP).unlink()
    g = Git(mine / "TeamCode")
    assert [c["path"] for c in g.status()["changes"]] == [TELEOP] and g.status()["changes"][0]["kind"] == "deleted"
    g.save("gone", [TELEOP, "elsewhere.txt"])
    assert sh(mine, "show", "--name-only", "--format=").split() == [TELEOP] and "elsewhere.txt" in sh(mine, "status", "--porcelain")
    with pytest.raises(ProjectError):
        g.save("nothing", ["../x"])


def test_addresses(team):
    app, mine, _ = team
    for bad in ("", "--upload-pack=x", "ext::sh -c x", "file:///etc", "https://x/y z", "https://github.com/FIRST-Tech-Challenge/FtcRobotController"):
        with pytest.raises(ProjectError):
            app.api_git_do("connect", address=bad)
    assert app.api_git_do("connect", address="https://github.com/our-team/robot.git")["status"]["address"].endswith("our-team/robot.git")
    sh(mine, "remote", "set-url", "origin", "https://me:secret@github.com/FIRST-Tech-Challenge/FtcRobotController.git")
    st = app.api_git()
    assert "secret" not in st["address"] and st["official"]
    with pytest.raises(ProjectError, match="FIRST"):
        app.api_git_do("send")
    with pytest.raises(ProjectError):
        app.api_git_do("run", args="x")


def test_without_git(demo, monkeypatch):
    monkeypatch.setattr(git_module.shutil, "which", lambda _: None)
    assert Git(demo).status() == dict(installed=False, repo=False)


def test_guests(shared):
    for call in ("git", "git_do", "update", "restart", "practice"):
        status, said = ask(shared.port, call, token=shared.guest)
        assert status == 400 and "Only the person who shares" in said["error"], call
    assert ask(shared.port, "search", dict(text="gamepad1"), token=shared.guest)[1]["found"]
    assert ask(shared.port, "versions", dict(path=TELEOP), token=shared.guest)[0] == 200
    assert ask(shared.port, "versions", dict(path="../../x.java"), token=shared.guest)[0] == 400


# ---- updating the app

OLD = {"ftcblocks/__main__.py": "old", "ftcblocks/gone.py": "x", "pyproject.toml": 'dependencies = [\n    "a",\n]\n', "run.sh": "same"}
NEW = {"ftcblocks/__main__.py": "new", "ftcblocks/web/more.js": "y", "pyproject.toml": 'dependencies = [\n    "a",\n]\n', "run.sh": "same"}


def fill(folder, files):
    for name, text in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text)


@pytest.fixture
def copy(tmp_path, monkeypatch):
    monkeypatch.setattr(update, "HOME", tmp_path / "home")
    fill(tmp_path / "app", {**OLD, "mine.txt": "keep", ".version": "a" * 40})
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        for name, text in NEW.items():
            z.writestr("java_block-main/" + name, text)
        z.comment = b"b" * 40

    class Answer:
        content, text = data.getvalue(), "001e# service\n003d" + "c" * 40 + " refs/heads/claude/main\n003d" + "b" * 40 + " refs/heads/main\n"

        def json(self):
            return dict(commits=[dict(commit=dict(message="Better\n\nmore"), parents=[1])])
    monkeypatch.setattr(update, "_get", lambda url, wait=0: Answer)
    Answer.json = lambda: dict(commits=[dict(commit=dict(message="Better\n\nmore"), parents=[1])])
    return tmp_path / "app"


def test_update_of_a_copy(copy, tmp_path):
    u = update.Update(copy)
    assert u.check() == dict(have="a" * 40, latest="b" * 40, news=["Better"])
    u.apply()
    assert (copy / "ftcblocks/__main__.py").read_text() == "new" and (copy / "ftcblocks/web/more.js").exists() and not (copy / "ftcblocks/gone.py").exists()
    assert (copy / "mine.txt").read_text() == "keep" and u.check()["have"] == u.check()["latest"]
    assert (tmp_path / "home/backups/app-before-update/ftcblocks/gone.py").read_text() == "x"


def test_update_that_fails_changes_nothing(copy, monkeypatch):
    real = update.write_atomic

    def write(p, data):
        if p.name == "more.js":
            raise OSError("full")
        real(p, data)
    monkeypatch.setattr(update, "write_atomic", write)
    with pytest.raises(ProjectError, match="old version is back"):
        update.Update(copy).apply()
    assert {n: (copy / n).read_text() for n in OLD} == OLD and (copy / ".version").read_text() == "a" * 40


def test_update_of_a_clone(tmp_path):
    hub, mine = tmp_path / "hub", tmp_path / "mine"
    fill(hub, OLD)
    for a in (["init", "-b", "main"], ["config", "user.name", "x"], ["config", "user.email", "x@x.x"], ["add", "."], ["commit", "-m", "one"]):
        sh(hub, *a)
    sh(tmp_path, "clone", str(hub), str(mine))
    u = update.Update(mine, str(hub))
    assert u.check()["news"] == [] and u.check()["have"] == u.check()["latest"]
    fill(hub, NEW)
    sh(hub, "add", ".")
    sh(hub, "commit", "-m", "two")
    assert u.check()["news"] == ["two"]
    (mine / "ftcblocks/__main__.py").write_text("changed here")
    with pytest.raises(ProjectError, match="changed on this computer"):
        u.apply()
    assert (mine / "ftcblocks/__main__.py").read_text() == "changed here"
    sh(mine, "checkout", ".")
    u.apply()
    assert (mine / "ftcblocks/__main__.py").read_text() == "new" and sh(mine, "status", "--porcelain") == ""


def test_the_packages_of_this_app_are_found():
    assert any(x.startswith("tree-sitter-java") for x in update._needs((update.ROOT / "pyproject.toml").read_text()))


def test_settings_of_another_python(monkeypatch, tmp_path):
    """Someone had PYTHONPATH set to another version: the installer, the app and what it starts all loaded the wrong files."""
    import os
    import sys

    from ftcblocks import __main__
    (tmp_path / "typing.py").write_text("raise ImportError('the wrong Python')")
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    monkeypatch.setenv("PYTHONHOME", str(tmp_path))
    r = subprocess.run([sys.executable, "-E", "-m", "ftcblocks", str(tmp_path / "nothing")], cwd=update.ROOT, capture_output=True, text=True)
    assert r.returncode == 1 and "wrong Python" not in r.stderr and "Traceback" not in r.stderr, r.stderr
    monkeypatch.setattr(sys, "argv", ["ftcblocks", str(tmp_path / "nothing")])
    with pytest.raises(SystemExit):
        __main__.main()
    assert not {"PYTHONPATH", "PYTHONHOME"} & set(os.environ)
    for f in ("installer/install.ps1", "installer/install.sh", "run.sh", "run.bat"):
        assert "PYTHONHOME" in (update.ROOT / f).read_text()
