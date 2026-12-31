"""Compiles the code and puts it on the robot. Runs in the Gradle terminal: deploy.py <adb> <module, such as :TeamCode> <gradlew and what comes before it>

The code is built before the robot is looked for: Gradle may need the internet, and on the Wi-Fi of a Control Hub there is none.
"""

import json
import os
import subprocess
import sys

ROBOT = "192.168.43.1:5555"   # a Control Hub, on its own Wi-Fi
APP = "com.qualcomm.ftcrobotcontroller"
START = APP + "/org.firstinspires.ftc.robotcontroller.internal.PermissionValidatorWrapper"


class Failed(Exception):
    pass


def say(text):
    print(text, flush=True)


def step(text):
    say(f"\n\x1b[1;36m== {text}\x1b[0m")


def run(adb, *args, timeout=15):
    try:
        r = subprocess.run([adb, *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
        return r.stdout.decode("utf-8", "replace").strip()
    except subprocess.TimeoutExpired:
        return ""


def devices(adb):
    """[(serial, state, model)]"""
    out = []
    for line in run(adb, "devices", "-l", timeout=30).splitlines():
        words = line.split()
        if len(words) > 1 and not line.startswith(("*", "List of")):
            out.append((words[0], words[1], next((w[6:].replace("_", " ") for w in words if w.startswith("model:")), words[0])))
    return out


def has_app(adb, serial):
    return "package:" in run(adb, "-s", serial, "shell", "pm", "path", APP)


def installed(adb, serial):
    """When the app was put on the robot, by the robot's own clock: 2026-01-31 12:00:00. Empty if it does not say."""
    return next((line.split("=", 1)[1].strip() for line in run(adb, "-s", serial, "shell", "dumpsys", "package", APP).splitlines() if "lastUpdateTime=" in line), "")


def find(adb):
    """The robot's serial number. Asks until there is one."""
    while True:
        found = devices(adb)
        if not any(state == "device" and has_app(adb, serial) for serial, state, _ in found):
            say("Looking for a Control Hub on the Wi-Fi...")
            run(adb, "connect", ROBOT, timeout=8)
            found = devices(adb)
        ready = [(serial, model, has_app(adb, serial)) for serial, state, model in found if state == "device"]
        robots = [r for r in ready if r[2]]
        if len(robots) == 1:
            return robots[0][:2]
        if len(robots) > 1:
            for n, (serial, model, _) in enumerate(robots, 1):
                say(f"  {n}. {model} ({serial})")
            answer = input("Which robot? Type its number and press Enter: ").strip()
            if answer.isdigit() and 0 < int(answer) <= len(robots):
                return robots[int(answer) - 1][:2]
            continue
        for serial, model, _ in ready:   # never without asking: it may be somebody's own phone
            if input(f"{model} ({serial}) does not have the robot app yet. Install it there? Type y or n: ").strip().lower() in ("y", "yes"):
                return serial, model
        if any(state == "unauthorized" for _, state, _ in found):
            say("The device is connected, but it does not allow this computer yet. Accept the question about USB debugging on its screen.")
        else:
            say("No robot found. Connect it with a USB cable, or join the Wi-Fi of the Control Hub.")
        input("Then press Enter to look again (or press Stop): ")


def deploy(adb, module, gradlew):
    step("Compiling")
    if subprocess.call([*gradlew, module + ":assembleDebug"]):
        raise Failed("The code was not compiled, and nothing was put on the robot. The first error above says why.")
    step("Finding the robot")
    serial, model = find(adb)
    say(f"Found {model} ({serial})")
    step("Installing")
    if subprocess.call([*gradlew, module + ":installDebug"], env=dict(os.environ, ANDROID_SERIAL=serial)):
        raise Failed("The code compiled, but it was not installed. If it says INSTALL_FAILED_UPDATE_INCOMPATIBLE, the robot has an app from another computer: "
                     "uninstall the FTC Robot Controller app from the robot first.")
    sent = os.environ.get("FTCBLOCKS_SENT")
    if sent:   # the code that is on the robot now, so that the robot log finds the right lines later
        try:
            with open(sent + ".new", encoding="utf-8") as f:
                files = json.load(f)
            with open(sent, "w", encoding="utf-8") as f:
                json.dump(dict(installed=installed(adb, serial), files=files), f)
        except (OSError, ValueError):
            pass
    step("Starting the robot app")
    out = run(adb, "-s", serial, "shell", "am", "start", "-n", START, timeout=30)
    if not out or "Error" in out or "error:" in out:
        raise Failed("The code is on the robot, but its app did not start. Restart the robot.\n" + out)
    say(f"\n\x1b[1;32mDone: your code is on {model}. Choose the OpMode on the Driver Station.\x1b[0m")


if __name__ == "__main__":
    try:
        deploy(sys.argv[1], sys.argv[2], sys.argv[3:])
    except Failed as e:
        say(f"\n\x1b[1;31m{e}\x1b[0m")
        sys.exit(1)
    except (EOFError, KeyboardInterrupt):
        sys.exit(1)
