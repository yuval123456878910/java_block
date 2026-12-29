import pytest

from ftcblocks import refactor
from ftcblocks.refactor import RenameError

CODE = '''package t;
import a.b.Range;
public class Bot extends LinearOpMode {
    private DcMotor arm; // arm
    int speed = 1;
    void go(int speed) { this.speed = speed; arm.setPower(speed); say("arm"); }
    void two() {
        speed++;
        int arm = 3;
        arm++;
        this.arm.setPower(arm);
        for (int i = 0; i < speed; i++) { use(i); }
        for (String i : names) use(i);
        Runnable r = () -> { int speed = 5; use(speed); };
        list.forEach(arm2 -> use(arm2));
        go(1); this.go(2); other.go(3); use(this::go); other.speed = 4;
        if (x instanceof Foo f) use(f);
        go: while (true) break go;
    }
    @Override public void runOpMode() { two(); Bot b = new Bot(); Bot.start(); }
    public Bot() {}
}
'''


def at(text, bit, inside, new, nth=0, others=None):
    """Renames the name `inside`, found within the nth `bit`."""
    pos = -1
    for _ in range(nth + 1):
        pos = text.index(bit, pos + 1)
    kind, node = refactor.target(text, offset=pos + bit.index(inside))
    return refactor.rename_here(text, kind, node, new, others or {})


def changed(old, new):
    return [b.strip() for a, b in zip(old.split("\n"), new.split("\n")) if a != b]


def test_field_and_shadowing_local():
    out, doubt = at(CODE, "DcMotor arm", "arm", "lift")
    assert changed(CODE, out) == ["private DcMotor lift; // arm",
                                  'void go(int speed) { this.speed = speed; lift.setPower(speed); say("arm"); }', "this.lift.setPower(arm);"]
    assert doubt == []
    out, _ = at(CODE, "int arm = 3", "arm", "n")
    assert changed(CODE, out) == ["int n = 3;", "n++;", "this.arm.setPower(n);"]
    assert at(CODE, "this.arm", "arm", "lift")[0] == at(CODE, "DcMotor arm", "arm", "lift")[0]


def test_parameter_field_and_lambda():
    out, _ = at(CODE, "go(int speed", "speed", "s")
    assert changed(CODE, out) == ['void go(int s) { this.speed = s; arm.setPower(s); say("arm"); }']
    out, doubt = at(CODE, "speed++", "speed", "s")
    assert changed(CODE, out) == ["int s = 1;", 'void go(int speed) { this.s = speed; arm.setPower(speed); say("arm"); }', "s++;",
                                  "for (int i = 0; i < s; i++) { use(i); }"]
    assert doubt == ["line 16"]
    assert changed(CODE, at(CODE, "arm2 ->", "arm2", "m")[0]) == ["list.forEach(m -> use(m));"]
    assert changed(CODE, at(CODE, "use(i)", "i)", "k", 1)[0]) == ["for (String k : names) use(k);"]
    assert changed(CODE, at(CODE, "use(f)", "f", "g")[0]) == ["if (x instanceof Foo g) use(g);"]


def test_method():
    out, doubt = at(CODE, "void go(", "go", "move")
    assert changed(CODE, out) == ['void move(int speed) { this.speed = speed; arm.setPower(speed); say("arm"); }',
                                  "move(1); this.move(2); other.go(3); use(this::move); other.speed = 4;"]
    assert doubt == ["line 16"]
    _, doubt = at(CODE, "void go(", "go", "move", others={"x/A.java": "class A { Bot b; void f() { b.go(1); } }", "x/B.java": "class B { void go() {} } // Bot"})
    assert doubt == ["line 16", "A.java"]


@pytest.mark.parametrize("bit, inside, new", [
    ("DcMotor arm", "arm", "speed"), ("DcMotor arm", "arm", "class"), ("DcMotor arm", "arm", "1x"), ("void runOpMode", "runOpMode", "x"),
    ("say(", "say", "x"), ("list.", "list", "x"), ("void go(", "go", "two"), ("other.go(3)", "go", "x"), ("int speed = 1", "speed", "i"),
])
def test_refused(bit, inside, new):
    with pytest.raises(RenameError):
        at(CODE, bit, inside, new)


def test_by_name_as_from_a_block():
    kind, node = refactor.target(CODE, name="go", kind="method")
    assert refactor.rename_here(CODE, kind, node, "move", {})[0] == at(CODE, "void go(", "go", "move")[0]
    with pytest.raises(RenameError, match="different things"):
        refactor.target(CODE, name="arm", kind="variable")
    with pytest.raises(RenameError, match="not declared"):
        refactor.target(CODE, name="nothing", kind="variable")
    assert refactor.target(CODE, offset=CODE.index("Bot.start"))[0] == "class"


def test_offsets_count_like_javascript():
    text = 'class A { String s = "\U0001F916\u05e9"; int \u05d0b, arm; }'
    pos = len(text[:text.index("arm")].encode("utf-16-le")) // 2
    assert refactor.target(text, offset=pos)[1].text == b"arm"


def test_class_in_the_whole_project():
    files = {"t/Bot.java": CODE,
             "t/Use.java": "package t;\nclass Use extends Bot { List<Bot> l; int Bots; /* Bot */ Object o = Bot.X; }",
             "u/Far.java": "package u;\nimport t.Bot;\nclass Far { Bot b; }",
             "u/Lib.java": "package u;\nimport other.Bot;\nclass Lib { Bot b; }"}
    out, home = refactor.rename_class(files, "Bot", "Robo")
    assert home == "t/Bot.java" and set(out) == {"t/Bot.java", "t/Use.java", "u/Far.java"}
    assert "public class Robo extends" in out["t/Bot.java"] and "Robo b = new Robo(); Robo.start();" in out["t/Bot.java"] and "public Robo() {}" in out["t/Bot.java"]
    assert out["t/Use.java"].endswith("class Use extends Robo { List<Robo> l; int Bots; /* Bot */ Object o = Robo.X; }")
    assert "import t.Robo;" in out["u/Far.java"]
    for new in ("Use", "Range", "int"):
        with pytest.raises(RenameError):
            refactor.rename_class(files, "Bot", new)
