import pytest

from ftcblocks.combine import CombineError, combine
from ftcblocks.convert import Registry, blocks_to_java, java_to_blocks
from ftcblocks.project import Project, ProjectError
from test_project import TELEOP, demo  # noqa: F401  (fixture)

A = """// licence
package t;

import x.One;
import x.Shared;

/** Drives. */
@TeleOp(name = "A")
public class A extends LinearOpMode {
    String s = "a\\nb";

    public void runOpMode() { new Help(); }
} // end A

class Help {
}
"""
B = """// licence
package t;
import x.Shared;
import static y.Util.*;
@Autonomous
public final class B extends LinearOpMode { enum State { X } }
"""


def test_combine():
    got = combine({"A.java": A, "B.java": B}, "OpModes", {"C.java": "package t; // A\nclass C {}"})
    assert got == """// licence

package t;

import x.One;
import x.Shared;
import static y.Util.*;

public class OpModes {

    /** Drives. */
    @TeleOp(name = "A")
    public static class A extends LinearOpMode {
        String s = "a\\nb";

        public void runOpMode() { new Help(); }
    } // end A

    static class Help {
    }

    @Autonomous
    public static final class B extends LinearOpMode { enum State { X } }
}
"""
    block, errors = java_to_blocks(got, Registry())
    assert not errors and blocks_to_java(block, Registry()) == got


@pytest.mark.parametrize("b, name, others, why", [
    (B.replace("package t", "package u"), "O", {}, "different folders"),
    (B.replace("x.Shared", "z.Shared"), "O", {}, "both named Shared"),
    (B.replace("x.Shared", "z.Help"), "O", {}, "mixed up"),
    (B.replace("State", "O"), "O", {}, "already contains"),
    (B + "class Help {}", "O", {}, "both contain"),
    (B + "}", "O", {}, "error"),
    (B, "O", {"C.java": "class C { int x = A.y; }"}, "C.java uses A"),
])
def test_refuses_what_would_change_the_code(b, name, others, why):
    with pytest.raises(CombineError, match=why):
        combine({"A.java": A, "B.java": b}, name, others)


def test_in_a_project(demo, tmp_path):  # noqa: F811
    p = Project(demo)
    files = p.opmodes()
    assert len(files) == 2 and TELEOP in files
    with pytest.raises(ProjectError):
        p.combine(files, "EncoderAuto")
    before = {(demo / f).read_text() for f in files}
    new = p.combine(files, "OpModes")
    assert p.info()["java"] == [new]
    assert {b.read_text() for b in (tmp_path / "home/backups").rglob("*.java")} == before


def test_refuses_clashing_static_imports():
    with pytest.raises(CombineError, match="both named go"):
        combine({"A.java": A.replace("import x.One", "import static x.One.go"), "B.java": B.replace("y.Util.*", "y.Util.go")}, "O", {})
