"""Finding, reading and writing the files of a project: an FTC (TeamCode) one, or regular Java."""

import hashlib
import json
import os
import re
import shutil
import tempfile
import time
from pathlib import Path

from . import combine, config, refactor, specs, testing

HOME = Path(os.environ.get("FTCBLOCKS_HOME", Path.home() / ".ftcblocks"))
SKIP = {"build", ".git", ".gradle", ".idea", "node_modules", "libs"}
CUSTOM_FILE = "ftc-blocks.json"
TESTS_FILE = "ftc-tests.json"
TEAM = "org.firstinspires.ftc.teamcode"   # the package of every robot project
OFTEN = 60   # seconds after which another older version of a file is kept


class ProjectError(Exception):
    pass


def stamp(data):
    return hashlib.sha1(data).hexdigest()


def write_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".ftcblocks-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        if path.exists():
            shutil.copymode(path, tmp)
        else:
            os.chmod(tmp, 0o644)
        for attempt in range(5):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:   # Windows: another program has the file open for a moment
                if attempt == 4:
                    raise
                time.sleep(0.05)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


NEW_FILES = {
    "teleop": ("TeleOp (linear)", """package {package};

import com.qualcomm.robotcore.eventloop.opmode.LinearOpMode;
import com.qualcomm.robotcore.eventloop.opmode.TeleOp;

@TeleOp(name = "{name}", group = "Linear OpMode")
public class {name} extends LinearOpMode {

    @Override
    public void runOpMode() {
        telemetry.addData("Status", "Initialized");
        telemetry.update();
        waitForStart();

        while (opModeIsActive()) {
            telemetry.addData("Status", "Running");
            telemetry.update();
        }
    }
}
"""),
    "iterative": ("TeleOp (iterative)", """package {package};

import com.qualcomm.robotcore.eventloop.opmode.OpMode;
import com.qualcomm.robotcore.eventloop.opmode.TeleOp;

@TeleOp(name = "{name}", group = "Iterative OpMode")
public class {name} extends OpMode {

    @Override
    public void init() {
        telemetry.addData("Status", "Initialized");
    }

    @Override
    public void loop() {
        telemetry.addData("Status", "Running");
    }
}
"""),
    "auto": ("Autonomous", """package {package};

import com.qualcomm.robotcore.eventloop.opmode.Autonomous;
import com.qualcomm.robotcore.eventloop.opmode.LinearOpMode;

@Autonomous(name = "{name}", group = "Robot")
public class {name} extends LinearOpMode {

    @Override
    public void runOpMode() {
        telemetry.addData("Status", "Ready");
        telemetry.update();
        waitForStart();

        if (opModeIsActive()) {
            sleep(1000);
        }
    }
}
"""),
    "hardware": ("Robot hardware class", """package {package};

import com.qualcomm.robotcore.hardware.DcMotor;
import com.qualcomm.robotcore.hardware.HardwareMap;

public class {name} {
    public DcMotor leftDrive;

    public {name}(HardwareMap hardwareMap) {
        leftDrive = hardwareMap.get(DcMotor.class, "left_drive");
    }
}
"""),
    "class": ("Empty class", """package {package};

public class {name} {
}
"""),
    "interface": ("Interface", """package {package};

public interface {name} {
}
"""),
    "enum": ("Enum (a list of names)", """package {package};

public enum {name} {
    FIRST, SECOND
}
"""),
}


# For a project that has nothing to do with a robot. Without a package, the first line goes.
NEW_JAVA_FILES = {
    "main": ("Program (with main)", """package {package};

public class {name} {
    public static void main(String[] args) {
        System.out.println("Hello");
    }
}
"""),
    "class": NEW_FILES["class"],
    "interface": ("Interface", """package {package};

public interface {name} {
}
"""),
    "enum": ("Enum (a list of choices)", """package {package};

public enum {name} {
    FIRST, SECOND;
}
"""),
}
FTC_CODE = re.compile(rb"\b(?:com\.qualcomm\.|org\.firstinspires\.)")


# hardwareMap.get(DcMotor.class, "arm") and hardwareMap.dcMotor.get("arm")
HARDWARE = re.compile(r'\bhardwareMap\s*\.\s*(?:get\(\s*([\w.]+)\.class\s*,|(\w+)\s*\.\s*get\()\s*"([^"\\\n]+)"')
MAPS = dict(dcMotor="DcMotor", servo="Servo", crservo="CRServo", touchSensor="TouchSensor", colorSensor="ColorSensor",
            digitalChannel="DigitalChannel", analogInput="AnalogInput", voltageSensor="VoltageSensor", led="LED")


SCAN_SKIP = {x.lower() for x in SKIP} | {"appdata", "$recycle.bin", "system volume information", "windows", "program files", "program files (x86)"}


def scan_configs(folder, seconds=20, most=300):
    """Finds every robot configuration in a folder and the folders in it. Returns (list, was everything looked at).

    Files with the same contents are listed once, with the number of copies.
    """
    root = Path(folder).expanduser()
    if not folder or not root.is_dir():
        raise ProjectError("That folder does not exist.")
    root, end, found, whole = root.resolve(), time.monotonic() + seconds, {}, True
    for d, dirs, files in os.walk(root):
        if time.monotonic() > end or len(found) >= most:
            whole = False
            break
        dirs[:] = sorted((x for x in dirs if x.lower() not in SCAN_SKIP and not x.startswith(".")), key=str.lower)
        for f in sorted(files, key=str.lower):
            if not f.lower().endswith(".xml"):
                continue
            p = Path(d) / f
            try:
                if p.stat().st_size > 1_000_000:
                    continue
                data = p.read_bytes()
                if b"<Robot" not in data:
                    continue
                tree = config.loads(data.decode("utf-8-sig"))
            except (OSError, UnicodeDecodeError, config.ConfigError):
                continue
            mark = stamp(data)
            if mark in found:
                found[mark]["copies"] += 1
                continue
            found[mark] = dict(path=str(p), name=p.stem, folder=p.parent.relative_to(root).as_posix(), stamp=mark, copies=1,
                               devices=[x["name"] for x in config.devices(tree) if x["name"]])
    return list(found.values()), whole


class Project:
    def __init__(self, path, base=None):
        """base: where the Java is, for the copy of a shared project, which is still empty."""
        root = Path(path).expanduser().resolve()
        if not root.is_dir():
            raise ProjectError(f"“{path}” is not a folder.")
        # Opening a folder inside TeamCode still finds the whole module.
        for p in (root, *root.parents):
            if (p / "src/main/java").is_dir():
                root = p.parent if (p.parent / "settings.gradle").exists() or (p.parent / "settings.gradle.kts").exists() else p
                break
        self.root = root
        self.backed_up = {}   # file -> when an older version was kept last
        self.known = {}     # file -> stamp of the version that this app wrote or has seen; another one came from another program
        self.wrote = {}     # file -> stamp of the last version that this app wrote itself
        self.marks = {}     # what stamps() found in each file
        self.scanned = {}   # what hardware() found in each file
        self.module = next((m for m in (root / "TeamCode", root) if (m / "src/main/java").is_dir()), None)
        self.xml_dir = (self.module or root) / "src/main/res/xml"
        self.java_dir = self.module / "src/main/java" if self.module else root
        if not self.module and (root / "src").is_dir() and all(p.is_relative_to(root / "src") for p in self.java_files()):
            self.java_dir = root / "src"   # packages start there
        if base:
            self.java_dir = root / base
        elif not self.java_files():
            if self.module is None:
                raise ProjectError("No Java files here. Open the FtcRobotController folder, or its TeamCode folder. For regular Java, use File > New Java project.")
        self.set_regular(not self._is_ftc())

        self.made = set()   # folders made here, for a project whose other folders are not listed
        self.before = {}    # file -> (mark, contents) at the last keep_changes()
        self.keep_changes()

    def set_regular(self, on):
        self.regular = on
        self.kinds = NEW_JAVA_FILES if self.regular else NEW_FILES

    @classmethod
    def practice(cls, home=None):
        """A small robot project to learn with. Made once."""
        root = (home or Path.home()) / "FTC Blocks practice"
        java, robot = root / "TeamCode/src/main/java/org/firstinspires/ftc/teamcode", root / "TeamCode/src/main/res/xml/practice_robot.xml"
        java.mkdir(parents=True, exist_ok=True)
        if not robot.exists() or robot.read_text("utf-8") == PRACTICE_OLD:
            write_atomic(robot, PRACTICE.encode())
        return cls(root)

    @classmethod
    def new_java(cls, folder, name):
        """Makes the folder of a regular Java project, with a first program in it."""
        name, home = name.strip(), Path(folder).expanduser()
        if not folder or not home.is_dir():
            raise ProjectError("That folder does not exist.")
        if not re.fullmatch(r"\w(?:[\w .-]*[\w-])?", name):
            raise ProjectError("A project name may only use letters, digits, spaces, _, - and dots, and starts with a letter or digit.")
        root = home / name
        if root.exists() and (not root.is_dir() or any(root.iterdir())):
            raise ProjectError(f"“{name}” already exists there. Choose another name, or open it with File > Open project.")
        write_atomic(root / "src/Main.java", cls._new_text(NEW_JAVA_FILES["main"][1], "Main", "").encode())
        return cls(root)

    def _is_ftc(self):
        """Whether this is robot code. Without any sign of that, it is regular Java."""
        if (self.root / "TeamCode").is_dir() or self.root.name == "TeamCode" or self.configs():
            return True
        for p in self.java_files():
            try:
                if FTC_CODE.search(p.read_bytes()):
                    return True
            except OSError:
                pass
        return False

    # ---- paths

    def rel(self, p):
        return p.relative_to(self.root).as_posix()

    def path(self, rel, suffixes=(".java", ".xml")):
        p = (self.root / rel).resolve()
        if not p.is_relative_to(self.root) or p.suffix.lower() not in suffixes:
            raise ProjectError("That file is not part of this project.")
        return p

    # ---- listing

    def java_files(self):
        out = []
        for d, dirs, files in os.walk(self.java_dir):
            dirs[:] = sorted(x for x in dirs if x not in SKIP and not x.startswith("."))
            out += [Path(d) / f for f in sorted(files) if f.endswith(".java")]
            if len(out) > 5000:
                break
        return out

    def configs(self):
        out = []
        for p in sorted(self.xml_dir.glob("*.xml")) if self.xml_dir.is_dir() else ():
            try:
                config.loads(p.read_text("utf-8-sig"))
            except (config.ConfigError, UnicodeDecodeError):
                continue   # webcam calibrations and other resources live here too
            out.append(p)
        return out

    def devices(self):
        out = []
        for p in self.configs():
            out += [dict(d, config=p.stem) for d in config.devices(config.loads(p.read_text("utf-8-sig"))) if d["name"]]
        return out

    def hardware(self):
        """Devices the project's Java asks the hardwareMap for: they may be configured on the Driver Station only."""
        out = []
        for p in self.java_files():
            try:
                st = p.stat()
                seen = self.scanned.get(p)
                if not seen or seen[0] != (st.st_mtime_ns, st.st_size):
                    text = p.read_text("utf-8-sig", errors="replace")
                    seen = self.scanned[p] = (st.st_mtime_ns, st.st_size), dict.fromkeys(HARDWARE.findall(text))
            except OSError:
                continue   # removed at this moment
            out += [dict(name=name, type=cls or MAPS.get(short, ""), file=self.rel(p)) for cls, short, name in seen[1]]
        return out

    def info(self):
        files, folders = [self.rel(p) for p in self.java_files()], [self.rel(p) for p in self.empty_folders()]
        base = self.rel(self.java_dir)
        return dict(root=str(self.root), name=self.root.name, java=files, folders=folders, base="" if base == "." else base,
                    regular=self.regular, kinds={k: v[0] for k, v in self.kinds.items()},
                    configs=[self.rel(p) for p in self.configs()], devices=self.devices(), packages=self.packages())

    def packages(self):
        dirs = sorted({self.package_of(d) for d in (*(p.parent for p in self.java_files()), *self.empty_folders())})
        dirs = [d for d in dirs if re.fullmatch(r"[\w.]+", d)]   # others, such as my-folder, cannot be a package
        if self.regular:
            return ["", *dirs]
        return dirs if TEAM in dirs else [TEAM] + dirs

    def package_of(self, folder):
        return ".".join(folder.relative_to(self.java_dir).parts)

    def empty_folders(self):
        """The folders for Java without anything in them that is listed. In a loose folder, which may be anything, only those made here."""
        if self.java_dir == self.root:
            return sorted(d for d in self.made if d.is_dir() and not any(d.rglob("*.java")))
        out = []
        for d, dirs, files in os.walk(self.java_dir):
            dirs[:] = sorted(x for x in dirs if x not in SKIP and not x.startswith("."))
            if not dirs and not any(f.endswith(".java") for f in files) and Path(d) != self.java_dir:
                out.append(Path(d))
            if len(out) > 5000:
                break
        return out

    # ---- reading and writing

    def read(self, rel):
        data = self.path(rel).read_bytes()
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ProjectError("This file is not saved as UTF-8 text, so it cannot be edited safely.") from None
        return text.replace("\r\n", "\n"), stamp(data)

    def write(self, rel, text, expected):
        """Saves unless the file changed since it was read. Returns the new stamp, or None on conflict."""
        p = self.path(rel)
        old = p.read_bytes() if p.exists() else None
        if expected != "force" and (stamp(old) if old is not None else None) != expected:
            return None
        if old is not None:
            if b"\r\n" in old:
                text = text.replace("\n", "\r\n")
            if old.startswith(b"\xef\xbb\xbf"):
                text = "\ufeff" + text
        data = text.encode()
        if data != old:
            if old is not None and (time.monotonic() - self.backed_up.get(p, -OFTEN) >= OFTEN or expected == "force"):
                self._backup(p, old)
            write_atomic(p, data)
        self.known[rel] = self.wrote[rel] = stamp(data)
        return stamp(data)

    def _backup(self, p, data):
        """Keeps an older version of a file: from before this session's first change, then every few minutes, and whenever it is replaced."""
        self.backed_up[p] = time.monotonic()
        folder, now = self._backups() / p.relative_to(self.root).parent, time.time()
        last = self._kept(folder, p.name)[:1]
        if last and last[0].read_bytes() == data:
            return
        while (to := folder / f"{time.strftime('%Y%m%d-%H%M%S', time.localtime(now))}-{p.name}").exists():
            now += 1
        write_atomic(to, data)

    def _backups(self):
        return HOME / "backups" / f"{self.root.name}-{stamp(str(self.root).encode())[:8]}"

    @staticmethod
    def _kept(folder, name):
        """The older versions of a file, the newest first."""
        if not folder.is_dir():
            return []
        return sorted((f for f in folder.iterdir() if f.name[16:] == name and re.match(r"\d{8}-\d{6}-", f.name)), key=lambda f: f.name, reverse=True)

    # ---- older versions

    def keep_changes(self):
        """Keeps what other programs, such as an AI, change or delete. Called now and then."""
        now = {}
        for p in [*self.java_files(), *self.configs()]:
            try:
                st, old = p.stat(), self.before.get(p)
                mark = st.st_mtime_ns, st.st_size
                now[p] = old if old and old[0] == mark else (mark, p.read_bytes())
            except OSError:
                pass   # it is being changed at this moment
        for p, (_, data) in self.before.items():
            new = now[p][1] if p in now else None
            if new != data and (new is None or stamp(new) != self.wrote.get(self.rel(p))):
                self._backup(p, data)
        self.before = now

    def versions(self, rel):
        """[dict(id, time)], the newest first. The oldest ones may be of another file with the same name."""
        p = self.for_sync(rel)
        top = self._backups()
        kept = [("", f) for f in self._kept(top / p.relative_to(self.root).parent, p.name)] + ([("old/", f) for f in self._kept(top, p.name)] if p.parent != self.root else [])
        return [dict(id=mark + f.name, time=time.strftime("%Y-%m-%d %H:%M", time.strptime(f.name[:15], "%Y%m%d-%H%M%S"))) for mark, f in kept[:300]]

    def version(self, rel, id_):
        if id_ not in {v["id"] for v in self.versions(rel)}:
            raise ProjectError("That version is not there any more.")
        folder = self._backups() if id_.startswith("old/") else self._backups() / self.for_sync(rel).relative_to(self.root).parent
        return (folder / id_.removeprefix("old/")).read_bytes().decode("utf-8-sig", "replace").replace("\r\n", "\n")

    def restore(self, rel, id_):
        """Makes an older version the file again. The one of now is kept as well."""
        text = self.version(rel, id_)
        self.write(rel, text, "force")
        return text

    def deleted(self):
        """The files that are gone, but have an older version."""
        top, out = self._backups(), set()
        for f in top.rglob("*") if top.is_dir() else ():
            if f.parent == top and self.java_dir != self.root or not re.match(r"\d{8}-\d{6}-.*\.(java|xml)$", f.name):
                continue
            rel = (f.parent.relative_to(top) / f.name[16:]).as_posix()
            try:
                if rel not in out and not self.for_sync(rel).exists():
                    out.add(rel)
            except ProjectError:
                pass
        return sorted(out)

    # ---- finding

    def search(self, what, exact=False, most=500):
        """[dict(path, line, col, text)] for every line with this text in the Java and the configurations."""
        find = re.compile(re.escape(what), 0 if exact else re.I)
        out = []
        texts = self.texts()
        for p in self.configs():
            texts[self.rel(p)] = p.read_text("utf-8-sig", errors="replace").replace("\r\n", "\n")
        for rel, text in texts.items():
            for n, line in enumerate(text.split("\n"), 1):
                m = find.search(line) if what else None
                if m:
                    cut = max(0, m.start() - 60)
                    out.append(dict(path=rel, line=n, col=m.start(), size=m.end() - m.start(), text=line[cut:cut + 200], at=m.start() - cut))
                    if len(out) >= most:
                        return out
        return out

    def stamp(self, rel):
        p = self.path(rel)
        return stamp(p.read_bytes()) if p.exists() else None

    def create(self, kind, name, package):
        if kind == "config":
            if not re.fullmatch(r"[a-z][a-z0-9_]*", name):
                raise ProjectError("A configuration name may only use small letters, digits and _, and starts with a letter.")
            p, text = self.xml_dir / f"{name}.xml", config.dumps(config.default())
        else:
            if not re.fullmatch(r"[A-Za-z_]\w*", name):
                raise ProjectError("A class name may only use letters, digits and _, and starts with a letter.")
            if name in refactor.KEYWORDS:
                raise ProjectError(f"“{name}” is a word of Java itself. Choose another name.")
            if kind not in self.kinds:
                raise ProjectError("Unknown kind of file.")
            p = self._package_dir(package) / f"{name}.java"
            text = self._new_text(self.kinds[kind][1], name, package)
        if p.exists():
            raise ProjectError(f"{p.name} already exists.")
        write_atomic(p, text.encode())
        return self.rel(p)

    def _package_dir(self, package):
        """The folder of a package, which need not exist yet."""
        if not (self.regular and not package) and not re.fullmatch(r"[A-Za-z_]\w*(\.[A-Za-z_]\w*)*", package):
            raise ProjectError("That is not a valid package name. Use letters, digits and _, with a dot between folders.")
        parts = package.split(".") if package else []
        for x in parts:
            if x in refactor.KEYWORDS or x in SKIP:
                raise ProjectError(f"A folder for Java cannot be called “{x}”. Choose another name.")
        d = self.java_dir.joinpath(*parts)
        if not d.resolve().is_relative_to(self.java_dir.resolve()):   # through a link to somewhere else
            raise ProjectError("That folder is not part of this project.")
        return d

    # ---- folders

    def new_folder(self, package):
        d = self._package_dir(package)
        if d.exists():
            raise ProjectError(f"“{d.name}” already exists there.")
        d.mkdir(parents=True)
        self.made.add(d)
        return self.rel(d)

    def _fixed(self, d):
        """The folders that the Java of every robot project is in."""
        return not self.regular and self.java_dir.joinpath(*TEAM.split(".")).is_relative_to(d)

    def _folder(self, rel):
        """A folder with Java that may be renamed or deleted."""
        d = self.root / str(rel)
        inside = d.is_relative_to(self.java_dir) and d.relative_to(self.java_dir).parts
        if not inside or any(x in SKIP or x.startswith(".") for x in inside) or not d.is_dir() or d.resolve() != self.java_dir.resolve().joinpath(*inside):
            raise ProjectError("Only the folders for Java of this project can be changed here.")
        if self._fixed(d):
            raise ProjectError("Every robot project has this folder, so it stays as it is.")
        return d

    def move_file(self, rel, package):
        """Puts a Java file in the folder of another package. Returns {old path: new path}."""
        p = self._listed(rel)
        if p.suffix != ".java":
            raise ProjectError("Robot configurations all have to be in the same folder.")
        target = self._package_dir(package) / p.name
        if target == p:
            raise ProjectError(f"{p.name} is in that folder already.")
        if target.exists():
            raise ProjectError(f"{p.name} already exists in that folder.")
        return self._move({p: target}, p, target)

    def rename_folder(self, rel, new):
        d = self._folder(rel)
        target = self._package_dir(".".join(filter(None, [self.package_of(d.parent), new])))
        if target.parent != d.parent:
            raise ProjectError("A folder name may only use letters, digits and _, and starts with a letter.")
        if target.exists() and not (new.lower() == d.name.lower() and target.samefile(d)):   # Windows: only the case differs
            raise ProjectError(f"“{new}” already exists there. Choose another name.")
        moved = self._move({p: target / p.relative_to(d) for p in self.java_files() if p.is_relative_to(d)}, d, target)
        self.made = {target / x.relative_to(d) if x.is_relative_to(d) else x for x in self.made}
        return moved

    def _move(self, files, old, new):
        """files: {path: new path} of the Java in old, which is a file or a folder and becomes new."""
        texts, moved = self.texts(), {self.rel(p): self.rel(to) for p, to in files.items()}
        for rel in moved:
            self.read(rel)   # says so if it is not UTF-8
        made = () if self.regular else [(TEAM, "R"), (TEAM, "BuildConfig")]
        changed = refactor.move(texts, {self.rel(p): self.package_of(to.parent) for p, to in files.items()}, made)
        for p in files:
            self._backup(p, p.read_bytes())
        for rel, text in changed.items():
            self.write(rel, text, "force")
        new.parent.mkdir(parents=True, exist_ok=True)
        os.rename(old, new)
        return moved

    def delete_folder(self, rel):
        """Deletes the Java in a folder after a backup, and the folder if nothing else is in it. Returns (the deleted files, whether the folder is gone)."""
        d, gone, dirs = self._folder(rel), [], []
        for p in [p for p in self.java_files() if p.is_relative_to(d)]:
            self.delete(self.rel(p))
            gone.append(self.rel(p))
        for x, kids, _ in os.walk(d):
            kids[:] = [k for k in kids if k not in SKIP and not k.startswith(".")]
            dirs.append(x)
        for x in reversed(dirs):
            try:
                os.rmdir(x)
            except OSError:   # there is something in it that is not ours
                pass
        return gone, not d.exists()

    def tidy(self, p):
        """After the other computer deleted this file: the folders that are empty now go as well."""
        for d in p.parents:
            if not d.is_relative_to(self.java_dir) or d == self.java_dir or self._fixed(d):
                break
            try:
                d.rmdir()
            except OSError:
                break

    @staticmethod
    def _new_text(text, name, package):
        if not package:
            text = text.replace("package {package};\n\n", "")
        return text.replace("{name}", name).replace("{package}", package)

    def delete(self, rel):
        """Removes a Java file or robot configuration, after a backup."""
        p = self._listed(rel)
        self._backup(p, p.read_bytes())
        p.unlink()
        self.backed_up.pop(p, None)

    # ---- keeping the copy of somebody who joined in step (join.py)

    def for_sync(self, rel):
        """The file, if it is one that is shared: a Java file, a robot configuration, the own blocks or the tests. It need not exist yet."""
        if rel in (CUSTOM_FILE, TESTS_FILE):
            return self.root / rel
        p = self.path(rel)
        if p.exists():
            return self._listed(rel)
        if p.suffix.lower() == ".xml":
            good = p.parent == self.xml_dir.resolve() and re.fullmatch(r"[a-z][a-z0-9_]*\.xml", p.name)
        else:
            inside = p.is_relative_to(self.java_dir.resolve()) and p.relative_to(self.java_dir.resolve()).parts
            good = inside and p.suffix == ".java" and not any(x in SKIP or x.startswith(".") for x in inside)
        if not good:
            raise ProjectError("That file is not part of this project.")
        return p

    def shared_files(self):
        """({file: stamp}, files that are there but cannot be used at the moment)"""
        out, listed = {}, [*self.java_files(), *self.configs(), *(self.root / x for x in (CUSTOM_FILE, TESTS_FILE))]
        for p in listed:
            try:
                st = p.stat()
                seen = self.marks.get(p)
                if not seen or seen[0] != (st.st_mtime_ns, st.st_size):
                    seen = self.marks[p] = (st.st_mtime_ns, st.st_size), stamp(p.read_bytes())
                out[self.rel(p)] = seen[1]
            except OSError:   # it does not exist, or was removed at this moment
                pass
        rest = [self.rel(p) for p in self.xml_dir.glob("*.xml")] if self.xml_dir.is_dir() else []
        return out, [r for r in rest if r not in out]

    def sync_read(self, rel):
        """(text, stamp), or (None, None) if there is no such file."""
        try:
            data = self.for_sync(rel).read_bytes()
            return data.decode("utf-8-sig").replace("\r\n", "\n"), stamp(data)
        except FileNotFoundError:
            return None, None
        except UnicodeDecodeError:
            raise ProjectError(f"{rel} is not saved as UTF-8 text, so it cannot be shared.") from None

    # ---- configurations from elsewhere

    def import_configs(self, paths):
        """Copies configurations into the project, under names Android accepts. Returns their paths in the project."""
        ready = []
        for path in paths:   # look at all of them before writing any
            p = Path(path)
            try:
                data = p.read_bytes()
                config.loads(data.decode("utf-8-sig"))
            except (OSError, UnicodeDecodeError, config.ConfigError):
                raise ProjectError(f"{p.name} is no longer there, or is not a robot configuration any more. Search again.") from None
            ready.append((p.stem, data))
        out = []
        for stem, data in ready:
            name = re.sub(r"[^a-z0-9]+", "_", stem.lower()).strip("_") or "robot"
            if not name[0].isalpha():
                name = "robot_" + name
            target, n = self.xml_dir / f"{name}.xml", 2
            while target.exists() and target.read_bytes() != data:
                target, n = self.xml_dir / f"{name}_{n}.xml", n + 1
            if not target.exists():
                write_atomic(target, data)
            out.append(self.rel(target))
        return list(dict.fromkeys(out))

    # ---- renaming

    def texts(self):
        out = {}
        for p in self.java_files():
            try:
                out[self.rel(p)] = p.read_text("utf-8-sig").replace("\r\n", "\n")
            except UnicodeDecodeError:
                pass
        return out

    def rename_class(self, name, new):
        """Returns ({old path: new path}, number of changed files)."""
        texts = self.texts()
        changed, home = refactor.rename_class(texts, name, new)
        moves = {}
        if home and Path(home).stem == name:
            target = self.path(home).with_name(f"{new}.java")
            if target.exists():
                raise ProjectError(f"{target.name} already exists. Choose another name.")
            moves[home] = self.rel(target)
        for rel, text in changed.items():
            self.write(rel, text, "force")   # keeps a backup
        for old, to in moves.items():
            os.rename(self.root / old, self.root / to)
        return moves, len(changed)

    def _listed(self, rel):
        p = self.path(rel)
        if p not in {*self.java_files(), *self.configs()}:
            raise ProjectError("Only the Java files and robot configurations of this project can be changed here.")
        return p

    def for_guest(self, rel):
        """Guests only get at the files in the list. Others, for example below buildSrc, would run on this computer."""
        return self.rel(self._listed(rel))

    def _sibling(self, p, new):
        config_ = p.suffix.lower() == ".xml"
        if not re.fullmatch(r"[a-z][a-z0-9_]*" if config_ else r"[A-Za-z_][A-Za-z0-9_]*", new):
            raise ProjectError("A configuration name may only use small letters, digits and _, and starts with a letter." if config_
                               else "A class name may only use letters, digits and _, and starts with a letter.")
        target = p.with_name(new + p.suffix)
        if target.exists() and not (new.lower() == p.stem.lower() and target.samefile(p)):   # Windows: only the case differs
            raise ProjectError(f"{target.name} already exists. Choose another name.")
        return target

    def rename_file(self, rel, new):
        p = self._listed(rel)
        target = self._sibling(p, new)
        if p.suffix.lower() == ".java" and p.stem in refactor.names_used(self.read(rel)[0]):
            return self.rename_class(p.stem, new)[0]   # the class has to have the name of its file
        self._backup(p, p.read_bytes())
        os.rename(p, target)
        return {rel: self.rel(target)}

    def copy_file(self, rel, new):
        p = self._listed(rel)
        target = self._sibling(p, new)
        if target.exists():
            raise ProjectError(f"{target.name} already exists. Choose another name.")
        text = self.read(rel)[0]
        if p.suffix.lower() == ".java":
            text = refactor.rename_class({rel: text}, p.stem, new)[0][rel]
            # The Driver Station needs a different name for each OpMode.
            text = re.sub(r'(@(?:TeleOp|Autonomous)\s*\([^)"]*(?:"[^"]*"[^)"]*)*?\bname\s*=\s*"[^"]*)"', rf'\g<1> ({new})"', text)
        write_atomic(target, text.encode())
        return self.rel(target)

    # ---- several OpModes in one file

    def opmodes(self):
        out = []
        for p in self.java_files():
            try:
                if combine.is_opmode(p.read_text("utf-8-sig")):
                    out.append(self.rel(p))
            except UnicodeDecodeError:
                pass
        return out

    def combine(self, rels, name):
        """Moves the classes of the given files into a new file and removes the old ones (after a backup)."""
        if not re.fullmatch(r"[A-Za-z_]\w*", name):
            raise ProjectError("A class name may only use letters, digits and _, and starts with a letter.")
        paths = [self.path(r) for r in dict.fromkeys(rels)]
        if len({p.parent for p in paths}) > 1:
            raise ProjectError("These files are in different folders. Combine files from one folder at a time.")
        target = paths[0].parent / f"{name}.java" if paths else None
        if target and target.exists():
            raise ProjectError(f"{target.name} already exists. Choose another name.")
        texts = {p.name: self.read(self.rel(p))[0] for p in paths}
        others = {}
        for p in self.java_files():
            if p not in paths:
                others[self.rel(p) if p.name in others else p.name] = p.read_text("utf-8-sig", errors="replace")
        text = combine.combine(texts, name, others)
        old = {p: p.read_bytes() for p in paths}
        for p, data in old.items():
            self._backup(p, data)
        write_atomic(target, text.encode())
        for p in paths:
            p.unlink()
        return self.rel(target)

    # ---- the user's own blocks, kept in the project so the whole team shares them

    def custom_blocks(self):
        p = self.root / CUSTOM_FILE
        if not p.exists():
            return []
        try:
            data = json.loads(p.read_text("utf-8"))
            return [b for b in data["blocks"] if isinstance(b, dict)]
        except (ValueError, KeyError, TypeError):
            raise ProjectError(f"{CUSTOM_FILE} is damaged; fix or delete it to use your own blocks.") from None

    def custom_stamp(self):
        """Changes when the file of the user's blocks does."""
        try:
            return stamp((self.root / CUSTOM_FILE).read_bytes())
        except OSError:
            return None

    def tests(self):
        """The tests the user made for their functions."""
        try:
            got = json.loads((self.root / TESTS_FILE).read_text("utf-8-sig"))
        except FileNotFoundError:
            return []
        except ValueError as e:
            raise ProjectError(f"{TESTS_FILE} is damaged: {e}") from None
        return testing.clean(got.get("tests") if isinstance(got, dict) else None)

    def save_tests(self, tests):
        write_atomic(self.root / TESTS_FILE, (json.dumps(dict(tests=testing.clean(tests)), indent=2, ensure_ascii=False) + "\n").encode())

    def save_custom_blocks(self, blocks):
        write_atomic(self.root / CUSTOM_FILE, (json.dumps(dict(blocks=blocks), indent=2) + "\n").encode())


PRACTICE = """<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>
<Robot type="FirstInspires-FTC">
    <LynxUsbDevice name="Control Hub Portal" serialNumber="(embedded)" parentModuleAddress="173">
        <LynxModule name="Control Hub" port="173">
            <goBILDA5202SeriesMotor name="left_drive" port="0" />
            <goBILDA5202SeriesMotor name="right_drive" port="1" />
            <goBILDA5202SeriesMotor name="arm" port="2" />
            <Servo name="claw" port="0" />
            <RevTouchSensor name="touch" port="1" />
            <ControlHubImuBHI260AP name="imu" port="0" bus="0" />
        </LynxModule>
    </LynxUsbDevice>
</Robot>
"""
PRACTICE_OLD = re.sub(r'.*name="(arm|touch)".*\n', "", PRACTICE)   # what the first version of the app made

PLACES = ("file", "class", "method", "loop", "if")   # or method:name
VALUE_TYPES = ("number", "whole", "text", "boolean")


def rule_problem(rules, args):
    """What is wrong with the rules of a block, or None. args: the kinds of its slots.

    {"inside": [places], "notInside": [places], "once": true, "slots": {"power": {"type": "number", "min": 0, "max": 1}}}
    """
    if not isinstance(rules, dict):
        return "“rules” must be an object"
    for k, v in rules.items():
        if k in ("inside", "notInside"):
            if not isinstance(v, list):
                return f"rule “{k}” must be a list"
            for x in v:
                if not isinstance(x, str) or x not in PLACES and not re.fullmatch(r"method:[A-Za-z_]\w*", x):
                    return f"rule “{k}”: unknown place “{x}”"
        elif k == "once":
            if not isinstance(v, bool):
                return "rule “once” must be true or false"
        elif k == "slots":
            if not isinstance(v, dict):
                return "rule “slots” must be an object"
            for name, r in v.items():
                if args.get(name) != "value":
                    return f"rule for “{name}”: this is not a slot of the kind value"
                if not isinstance(r, dict) or r.get("type") not in VALUE_TYPES or set(r) - {"type", "min", "max"}:
                    return f"rule for “{name}” needs a type ({', '.join(VALUE_TYPES)}), and may have min and max"
                ends = [r[x] for x in ("min", "max") if x in r]
                if any(type(x) not in (int, float) for x in ends) or ends and r["type"] not in ("number", "whole") or len(ends) == 2 and ends[0] > ends[1]:
                    return f"rule for “{name}”: min and max must be numbers, with min first, for a number or whole"
        else:
            return f"unknown rule “{k}”"
    return None


def custom_spec(b):
    """{label, java, shape, colour, tab} written by the user -> template spec.

    Slots are written $name (socket) or $name:text / $name:motor=leftDrive ... in the label only as %name.
    """
    args, java = {}, b["java"].strip()
    for m in re.finditer(r"\$\$?(\w+)", java):
        kind = "body" if m[0].startswith("$$") else (b.get("slots") or {}).get(m[1], "value")
        args[m[1]] = kind
    label = b["label"].strip()
    for name in args:
        mark = ("%%" if args[name] == "body" else "%") + name
        if not re.search(rf"%{name}\b", label):
            label += " " + mark
        elif args[name] == "body":
            label = re.sub(rf"%+{name}\b", mark, label)
    colour = b.get("colour", "")
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", colour):
        colour = specs.CATEGORIES["custom"][1]
    if b.get("shape") not in ("stmt", "expr", "anno", "member"):
        raise ProjectError("Unknown block shape.")
    problem = rule_problem(b.get("rules", {}), args)
    if problem:
        raise ProjectError(problem)
    for name, r in b.get("rules", {}).get("slots", {}).items():   # an empty slot gets a value that fits its rule
        low = r.get("min", 0) if r.get("max", 0) >= 0 else r.get("min", r["max"])
        args[name] = "value=" + dict(text='""', boolean="true").get(r["type"], str(max(low, 0) if r.get("max", 0) >= 0 else low))
    slug = "my_" + hashlib.sha1(java.encode()).hexdigest()[:10]
    return dict(specs.make_template(slug, "custom", b["shape"], label, java, args, b.get("tip", ""), colour),
                tab=b.get("tab") or "My Blocks", rules=b.get("rules", {}))
