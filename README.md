# FTC Blocks

Open your FTC (TeamCode) project and edit the Java as coloured blocks. Blocks and Java are two views of
the same file: change one and the other follows, and the `.java` file is saved as you go.

![FTC Blocks](docs/screenshot.png)

## Start

You need [Python 3.10 or newer](https://www.python.org/downloads/). The first start needs the internet to
install three packages; after that everything works offline.

- **Windows:** double-click `run.bat`
- **Mac / Linux:** `./run.sh`

Then choose **Open…** and pick your `FtcRobotController` folder. To look around first, open
`examples/DemoRobot`.

On Linux the window needs Qt (`.venv/bin/pip install "pywebview[qt]"`). Without it, the app opens in your
browser instead. `--browser` does the same anywhere.

## What it does

- **★ FTC tab:** OpMode, Gamepad, Motors, Servos, Sensors, IMU & Odometry, Vision, Telemetry, Timer, and
  **My Robot**, which has ready-made blocks for the devices in your robot configuration.
- **Java tab:** classes, methods, variables, logic, loops, math, text, arrays, comments.
- **My Blocks tab:** turn a line of Java such as `shooter.shoot($speed);` into your own block, with its own
  tab and colour. They are saved in `ftc-blocks.json` in the project, so the whole team gets them.
- **Robot Configuration:** edit the hubs, ports, cameras and Limelight in `TeamCode/src/main/res/xml`. It
  points out duplicate names and ports, and blocks warn when they use a device that is not configured.
- Two fingers on the trackpad scroll; pinch (or Ctrl + mouse wheel) zooms the blocks or the Java text.
- **File > Combine OpModes into one file** puts several OpModes in one Java file; the robot still lists each one.
- Missing FTC imports are added when a block needs them.

## Good to know

- Code you do not touch keeps its exact formatting and comments. Changing the number of parts of a block
  (adding an `else`, or an argument) rewrites that block's own line in the standard layout.
- Java without a block of its own shows as a grey “Java” block that you can click and edit.
- While the Java has a syntax error the blocks pause, and come back when it is fixed.
- It checks syntax only. Android Studio still builds the code and puts it on the robot.
- If Android Studio changes the open file, it is reloaded; if both changed, you are asked which to keep.
- The first time a file is changed in a session, the original is copied to `.ftcblocks/backups` in your home folder.

## For developers

| File | What is in it |
| --- | --- |
| `ftcblocks/specs.py` | The blocks. An FTC block is one line: its text and a Java template |
| `ftcblocks/convert.py` | Java to blocks (tree-sitter) and blocks to Java |
| `ftcblocks/config.py` | Robot configuration XML, following the FTC SDK |
| `ftcblocks/combine.py` | Putting several OpModes in one file |
| `ftcblocks/project.py`, `server.py` | Files, and the local server behind the window |
| `ftcblocks/web/` | The window: Blockly, CodeMirror and 7.css, all bundled |

```bash
pip install -e ".[test]" && pytest
```

Set `FTC_SDK=/path/to/FtcRobotController` to also run the tests against every official sample.

Bundled libraries: Blockly (Apache 2.0), CodeMirror (MIT), 7.css (MIT); licences are in `ftcblocks/web/vendor`.
