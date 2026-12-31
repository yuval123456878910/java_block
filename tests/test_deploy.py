"""Compile to robot, with stand-ins for Gradle and adb."""

import base64
import json
import os
import time

import pytest
from test_project import demo   # noqa: F401

from ftcblocks import server, terminal
from ftcblocks.project import Project

pytestmark = pytest.mark.skipif(os.name == "nt", reason="needs a Unix terminal")

ADB = """#!/bin/sh
cd {t}
echo "$*" >> calls
case "$*" in
  "devices -l") echo "List of devices attached"; cat devices;;
  connect*) [ -f hub ] && cat hub > devices; echo ok;;
  *"pm path"*) grep -q "$2" robots && echo package:/x.apk;;
  *"am start"*) cat started;;
  *"dumpsys package"*) echo "    lastUpdateTime=2026-12-31 08:00:00";;
esac
exit 0
"""
HUB = "192.168.43.1:5555 device product:x model:Control_Hub_v1_0 device:y\n"


class Bench:
    def __init__(self, demo, t):   # noqa: F811
        self.t, self.demo = t, demo
        (t / "sdk/platform-tools").mkdir(parents=True)
        f = t / "sdk/platform-tools/adb"
        f.write_text(ADB.format(t=t))
        f.chmod(0o755)
        (demo / "local.properties").write_text(f"sdk.dir={t}/sdk\n")
        (demo / "gradlew").write_text(f'#!/bin/sh\necho "gradle $1 [$ANDROID_SERIAL]" >> {t}/calls\n[ "$1" != "$(cat {t}/fail)" ]\n')
        self.set(devices="", robots="192.168.43.1:5555", started="Starting: Intent", fail="", calls="")

    def set(self, **files):
        for name, text in files.items():
            (self.t / name).write_text(text)

    def start(self):
        self.term = terminal.gradle(Project(str(self.demo)), "robot", 40, 300)

    def text(self):
        return base64.b64decode(self.term.poll(0)["data"]).decode()

    def until(self, words):
        end = time.monotonic() + 8
        while words not in self.text():
            assert time.monotonic() < end, self.text()
            time.sleep(.02)

    def ended(self):
        end = time.monotonic() + 8
        while self.term.running:
            assert time.monotonic() < end, self.text()
            time.sleep(.02)
        return self.text()

    def gradle(self):
        return [x for x in (self.t / "calls").read_text().splitlines() if x.startswith("gradle")]


@pytest.fixture
def bench(demo, tmp_path, monkeypatch):   # noqa: F811
    monkeypatch.delenv("ANDROID_SERIAL", raising=False)
    b = Bench(demo, tmp_path / "bench")
    yield b
    b.term.close()


def test_finds_the_hub_on_the_wifi(bench):
    bench.set(hub=HUB)
    bench.start()
    assert "Done: your code is on Control Hub v1 0" in bench.ended()
    assert bench.gradle() == ["gradle :TeamCode:assembleDebug []", "gradle :TeamCode:installDebug [192.168.43.1:5555]"]
    assert "-s 192.168.43.1:5555 shell am start -n com.qualcomm.ftcrobotcontroller/" in (bench.t / "calls").read_text()


def test_code_that_does_not_compile_stays_off_the_robot(bench):
    bench.set(devices=HUB, fail=":TeamCode:assembleDebug")
    bench.start()
    assert "nothing was put on the robot" in bench.ended() and len(bench.gradle()) == 1


def test_waits_for_a_robot(bench):
    bench.start()
    bench.until("No robot found")
    bench.set(devices="ABC unauthorized usb:1\n")
    bench.term.write("\n")
    bench.until("USB debugging")
    bench.set(devices=HUB)
    bench.term.write("\n")
    assert "Done" in bench.ended()


def test_never_on_a_phone_without_asking(bench):
    bench.set(devices="PHONE1 device model:Pixel_9\n")
    bench.start()
    bench.until("Pixel 9 (PHONE1) does not have the robot app yet")
    bench.term.write("n\n")
    bench.until("No robot found")
    assert len(bench.gradle()) == 1
    bench.set(devices="PHONE1 device model:Pixel_9\n" + HUB)   # with a robot next to it there is nothing to ask
    bench.term.write("\n")
    bench.ended()
    assert bench.gradle()[1] == "gradle :TeamCode:installDebug [192.168.43.1:5555]"


def test_two_robots(bench):
    bench.set(devices=HUB + "USB7 device model:Moto_G\n", robots="192.168.43.1:5555 USB7")
    bench.start()
    bench.until("Which robot?")
    bench.term.write("2\n")
    assert "Done: your code is on Moto G" in bench.ended() and bench.gradle()[1].endswith("[USB7]")


def test_failed_install_and_start(bench):
    bench.set(devices=HUB, fail=":TeamCode:installDebug")
    bench.start()
    assert "it was not installed" in bench.ended() and "am start" not in (bench.t / "calls").read_text()
    bench.set(fail="", started="Error type 3")
    bench.start()
    out = bench.ended()
    assert "did not start" in out and "Done" not in out


def test_remembers_the_code_on_the_robot(bench, tmp_path, monkeypatch):
    monkeypatch.setattr(server, "HOME", tmp_path / "home")
    app = server.App()
    app.api_open(str(bench.demo))
    bench.set(devices=HUB, fail=":TeamCode:installDebug")

    def go():
        app.api_term_open("gradle", 40, 300, task="robot")
        bench.term = app.terms["gradle"]
        bench.ended()

    go()
    assert not app._sent().exists()   # it was not installed
    bench.set(fail="")
    go()
    assert json.loads(app._sent().read_text("utf-8")) == dict(installed="2026-12-31 08:00:00", files=app.project.texts())
