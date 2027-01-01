# FTC Blocks

Open your FTC (TeamCode) project and edit the Java as coloured blocks. Blocks and Java are two views of
the same file: change one and the other follows, and the `.java` file is saved as you go.

![FTC Blocks](docs/screenshot.png)

## Start

### Install it

Nothing else is needed, not even Python, and it asks for no administrator. It installs only for you.

- **Windows:** open [Install FTC Blocks.bat](installer/Install%20FTC%20Blocks.bat), press the download button (**Download raw file**), and double-click the file.
  Windows may warn that it does not know the file: choose **More info > Run anyway**. FTC Blocks is then on your desktop and in the Start menu.
- **Mac / Linux:** run this in a terminal:
  ```bash
  curl -fsSL https://raw.githubusercontent.com/yuval123456878910/java_block/main/installer/install.sh | sh
  ```

The **Settings** tab (or **Help**) has **Update FTC Blocks…**, which gets the newest version from GitHub and starts the app again. If it fails, the old version stays.
To remove the app, run the installer with `-Remove` (Windows) or `--remove` (Mac and Linux). Your projects and older versions of files stay.

### Or run it from the folder

You need [Python 3.10 or newer](https://www.python.org/downloads/). The first start needs the internet to
install its packages; after that everything except the AI assistant works offline.

- **Windows:** double-click `run.bat`
- **Mac / Linux:** `./run.sh`

**New here?** Choose **Help > Tutorials**. Five short lessons show step by step how to make your first TeleOp, a claw with a servo, a program with a
sensor, an arm with an encoder, and your first Autonomous. They use a practice project, so you need no robot.

Then choose **Open…** and pick your `FtcRobotController` folder. To look around first, open
`examples/DemoRobot`.

**Without a robot:** choose **File > New Java project (no robot)…** for regular Java, or open any folder with Java files. The robot
blocks, menus and the Robot Configuration are left out, the Common tab (print, lists, text) is on, and **▶ Run program** (`Ctrl+Enter`) compiles
and runs the open program on your computer, in a tab at the bottom where it can also ask for input. It needs a JDK, for example from
[adoptium.net](https://adoptium.net/) (Android Studio brings one too). Jar files in a `lib` folder can be used; libraries that Maven or Gradle
download cannot. The app sees by itself which kind a project is: it is a robot project if it has a `TeamCode` folder, a robot configuration
or code that uses the FTC SDK.

On Linux the window needs Qt (`.venv/bin/pip install "pywebview[qt]"`). Without it, the app opens in your
browser instead. `--browser` does the same anywhere.

## What it does

- **★ FTC tab:** OpMode, Gamepad, Motors, Servos, Sensors, IMU & Odometry, Vision, Telemetry, Timer, and
  **My Robot**, which has ready-made blocks for the devices in your robot configuration.
- **Java tab:** classes, methods, variables, logic, loops, math, text, arrays, comments.
- **My Blocks tab:** turn a line of Java such as `shooter.shoot($speed);` into your own block, with its own
  tab and colour. They are saved in `ftc-blocks.json` in the project, so the whole team gets them.
  Claude Code, Codex and Antigravity can make them too: ask for example "make blocks for my shooter class".
  When you start one in the AI pane, the app adds a skill to the project that explains how (`.claude/skills` or `.agents/skills`),
  and new blocks appear by themselves.
  A block can be a command, a value, an annotation, or a part of a class: a field, a method or a whole class, with
  `public` / `private` / `static` as a choice.
- **Common tab:** turn it on in **Settings > Blocks**. It has the functions people use most in Java: print, join, find, contains,
  replace, lists, maps, random numbers and the time. The import a block needs is added by itself.
- **Insert code:** press **Ctrl+K** (or **Edit > Insert code**), type or paste Java, and it goes into the file as blocks: below the
  selected block, or at the end of a function. Whole functions go into the class.
- **Tests:** choose **Edit > Tests**, or right-click a function. Say what goes in and what has to come out, and
  **Run all tests** checks it with real Java on your computer (Android Studio brings it). The tests are saved in `ftc-tests.json`.
  A function that uses sensors cannot run without the robot, so put the calculation in a function of its own. The gamepads
  can be set: `gamepad1.a = true`.
  **Rules are tests too:** a function with an `ensure` block is in the list by itself. The app tries up to about 3000 inputs (numbers from -1000 to 1000,
  or the range you write, such as `0 to 10`, and the gamepad parts it uses) and shows one that breaks the rule, such as `a = 5`.
  A function that only does something can be tested too: say what to **look at** after it, such as a variable or `leftDrive.getPower()`, or only that it works without an error.
  Motors and servos remember what was set in a test, but nothing moves.
- **Test functions made of blocks:** right-click a function and choose **Write a test function for …**. You get a function such as `testAdd` with a **check that** block
  (Java tab, Methods), such as *check that add(2, 3) == 5*. Right-click it and choose **Run the test**. Every function without inputs that has a **check that** block is a test.
  In Java it is `assert`, which does nothing on the robot.
- **Functions apart from the class:** drag a function out of its class, or choose **View > Move functions out of the class**, and put it anywhere. A marker with an arrow
  keeps its place in the class, so the Java stays the same. Right-click the function or its marker to put it back. Where the functions lie is remembered on your computer.
- **Explain this block:** right-click a block, also in the block menu, or select it and press `F1`. It says in simple words what the block does, what
  to watch out for, and shows a small example. It needs no AI and no internet.
- **Suggestions:** while you type Java, a list shows what fits: after `leftDrive.` the functions of a motor, and otherwise your variables, functions and
  classes. Enter or Tab takes one and adds the import it needs. `Ctrl+Space` asks for the list. It knows your project and the usual FTC classes, not every library.
- **Find in all files** (`Ctrl+Shift+F`) searches all Java and the robot configurations. Click a line to go to it and its block.
- **Older versions:** **File > Older versions…** (or right-click a file) shows what a file was like before, and brings a version back. Deleted files
  come back here too. What an AI or another program changes while the app is open is kept as well.
- **Git and GitHub:** **File > Git and GitHub…** saves versions of the project, gets the changes of your team and sends yours. It uses the
  [Git](https://git-scm.com/) on your computer and its sign-in. If you and your team changed the same lines, it asks whose should win.
- **Terminal** (`` Ctrl+` ``, or **Run > Terminal**): an ordinary terminal at the bottom of the window, in your project folder.
- **Gradle:** if the project has it (every FtcRobotController project does), **▶ Compile to robot** saves and compiles the code, finds the robot
  (USB cable, or the Wi-Fi of a Control Hub), installs it and restarts the robot app, so do not press it while the robot moves. The **Run** menu can
  also only compile, connect, clean, or run another task. It needs Android Studio's Android SDK on this computer.
- **Robot log:** the third tab at the bottom (**Run > Robot log**) reads the log of the robot over the same USB cable or Wi-Fi. When your code
  stops with an error on the robot, it says in simple words what is wrong, and **Show** jumps to the line and its block. It also shows which OpMode
  ran and what the code prints with `System.out.println`. Errors from before you connected are read too. After **Compile to robot** it runs by itself,
  and it warns if you changed the line since. Telemetry stays on the Driver Station, and so does the message about a loop that the robot could still stop by itself.
- **Working together (experimental):** **Settings > Experimental > Share this project over Wi-Fi** shows an address and a code.
  Others on the same Wi-Fi open the tab **Join a friend** in their own app and type them in; their own AI works right away. Without the app, they open the address in a browser.
  Everybody edits the same code at the same time. See below.
- **Rules (experimental):** turn them on in **Settings > Experimental**. The block menu then has a **Rules** group.
  `ensure: <return> > 10` at the top of a function checks every value it returns: a written-out value that breaks it gets a warning
  at once, also in a call such as `f(7)`, and any other value is checked while the robot runs (the OpMode stops with a message). The other blocks are `allow if`,
  `refuse if`, `return … only if`, `only continue if` and `return only if`. Each is one line of Java, such as `if (ready) return true;`. With `{ }` around the return it is an ordinary **if** block;
  right-click a short one and choose **Expand into an if block** to get that.
- **Rules for your own blocks:** with the same switch, **My blocks** lets you say where a
  block may go, that it is used only once, and which values it accepts. A block that breaks a rule does not snap in, and Java that
  breaks one gets a warning.
- **Robot Configuration:** edit the hubs, ports, cameras and Limelight in `TeamCode/src/main/res/xml`. It
  points out duplicate names and ports, and blocks warn when they use a device that is not configured.
  The drop-down at the top switches between all configurations of the project.
  Undo and Redo work here too, and a removed Control Hub can be added again.
- **File > Find robot configurations in a folder** searches a folder, and all folders in it, for configurations and copies
  the ones you choose into the project.
- The **Settings** tab (Ctrl+,) has eleven themes: Windows 7, Windows XP, Windows 98, NES, PlayStation, Modern (like Scratch), and
  Tokyo Night, Catppuccin, Dracula, Monokai Pro and SynthWave '84, which also colour the Java and the terminals.
  **Colours of the Java code** and **Colours of the block menu** use one of those five for only that part (or **Both** at once), for example Dracula code in a plain dark Modern app.
  It also sets the size of the menu blocks, the letters and every pane. Panes and dialogs can be resized by dragging their edges too.
- **Windows of their own:** the lessons, Tests, Git, My blocks, Older versions, Find in all files and How it works open next to the app, so you can put them anywhere,
  also on another screen, and go on working. On a Mac and on Linux they are panels inside the app that you can drag by their title bar.
- **Keep the block menu open when I click, drag or zoom**, also in the settings, leaves the menu open until you click its category again or press Escape.
- Two fingers on the trackpad scroll; pinch (or Ctrl + mouse wheel) zooms the blocks or the Java text.
- **File > Combine OpModes into one file** puts several OpModes in one Java file; the robot still lists each one.
- **Choose instead of typing:** click the name in a **call** block for a list of the functions in your file, with what they need and give back. The call
  then gets a place for each value. Types, words such as `public static`, and the parameters of a function are chosen the same way.
  **Write your own…** at the end of each list takes anything else.
- **Hardware names fill themselves in.** Choose a device in a `set … to hardware … named …` block and its type and
  variable follow; a missing variable is declared for you. Names come from the robot configuration and from the
  project's other Java files.
- **Right-click** the Java, a block or a file for cut, copy, paste, delete and **Rename** (`F2`). Renaming changes every use of
  that variable, method or class, and leaves other things with the same name alone.
- **Files and folders:** point at a file or folder in the list and press **⋯** (or right-click it) to make a Java file or folder there, and to rename, copy, move or
  delete it. The **File** menu has the same for the open file. When a class moves to another folder, its `package` line changes and the files that use it get the import
  they need. In a robot project the `teamcode` folder itself stays where it is.
- **Delete** a file with the ✕ next to it, and a block with the Delete key. Deleted files are kept in the backups folder.
- **View > Dark mode** switches the whole window to dark colours, and is remembered.
- **AI assistant** (`Ctrl+I`): ask Claude or Gemini about your code or for a change. See below.
- Missing FTC imports are added when a block needs them.

## Good to know

- Code you do not touch keeps its exact formatting and comments. Changing the number of parts of a block
  (adding an `else`, or an argument) rewrites that block's own line in the standard layout.
- Java without a block of its own shows as a grey “Java” block that you can click and edit.
- While the Java has a syntax error the blocks pause, and come back when it is fixed.
- The editor checks syntax only. **Run > Only compile** or Android Studio finds the other mistakes.
- If Android Studio changes the open file, it is reloaded; if both changed, you are asked which to keep.
- Older versions of changed and deleted files are in `.ftcblocks/backups` in your home folder: the one from before the first change, and then at most one a minute.
- Suggestions, searching, older versions and Git work without the AI. Only Git (to share) and updating need the internet.

## Working together

- The tab **Join a friend** also has the button to leave the project again. The copy on your computer stays.
- Changes in different places of one file are put together. If two people change the same lines, one of them is asked what to keep.
- Guests can do the same with the project's Java files, folders and robot configurations as you: make, change, rename, copy, move and delete them. If somebody renames
  or moves the file you have open, your window follows it. If you joined with the app, an empty folder reaches the others when there is a file in it.
- Guests cannot open a terminal, run Gradle or tests, use Claude Code, Codex or Antigravity, or see other files.
- Guests can use the **Claude chat** and **Gemini** tabs of the AI pane, each with a chat of their own. These use the account that is connected on your
  computer, so what they ask counts for you; switch it off under the code in the settings. Before an AI changes a file that somebody else has
  open or marked as **I'm working on this file**, that person is asked. A guest's AI sees only the files that the guest sees.
- **Your own AI in somebody else's project:** open the tab **Join a friend** in FTC Blocks on your own computer, and type the address and
  the code. You get a copy of the code (in `.ftcblocks/joined` in your home folder) that is kept the same in both directions. Claude Code, Codex, Antigravity,
  the chats, the terminal and the tests then run on your computer, with your own login. Before your AI changes a file that somebody else has open, that person
  is asked. If the Wi-Fi drops, your changes are sent when it is back. When sharing stops, the copy stays, but joining again starts from the shared version;
  files of yours that differ go to the backups folder. Only Java, robot configurations, your own blocks and tests are copied, so compiling to the robot stays with
  the person who shares.
- Code that others write runs on your computer when you run tests or Gradle, and the connection is not encrypted. Share only with people
  you trust, on a Wi-Fi you trust. Sharing stops when you switch it off or close the app.
- If the others cannot open the address, allow Python in the firewall question of Windows. Some school networks keep computers
  apart; then use another Wi-Fi.
- When somebody else's change arrives, the undo list of your blocks starts again.

## AI assistant

There are several ways to use an assistant:

- **Claude Code**, for a Claude plan such as Pro or Max. If it is installed, the **Claude Code** tab of the AI pane
  runs it in your project folder, with your own login. Files it changes are reloaded here.
- **Codex** (OpenAI, with your ChatGPT account) and **Antigravity** (`agy`, Google, with your Google account) run in the same way in
  their own tabs. If one is missing, its **Install** button shows the maker's official install command and runs it in the pane.
- **Gemini**, with your Google account and nothing to install. The **Gemini** tab opens Google AI Studio in your browser, where
  you sign in and create a key to paste once. (Android Studio's own sign-in is a private service of Google that other programs may not use.)
- **The Claude chat tab**, for a Claude Console account.

**An AI asks before it changes a file that is open.** Everybody who has the file open sees the change and chooses **Allow**, **Don't allow** or
**Always allow** (until the app is closed); one "no" is enough. In a chat, your own **Accept** counts as your answer. Claude Code waits for the
answer before it edits, except when it changes a file with a command of its own. Codex and Antigravity cannot be made to wait, so their change is held back from
your window and taken out of the file again if you refuse. Closing or switching the file counts as leaving it.

**I'm working on this file:** right-click a Java file (or use the **File** menu) to mark it. Then you are asked in the same way while you have another file
open. A ✎ shows in the file list, with the name if it is somebody else's. Choose it again to remove the mark. If you disconnect (close the page
or the app, or lose the Wi-Fi), your marks stay for one hour, and an AI that wants to change those files is refused. After that they are removed.

Google counts the free use of a key in requests per model, and sets the limits. To save requests, the open file goes along with
your question, the chat starts with a Flash-Lite model, and at its limit it goes on with the next small model. The larger
models are only used if you choose them. If billing is on for your key, Google charges for use.

Both chats work the same way. The assistant can read the project's Java files and robot configurations, explain code, and propose
changes. You see every change first and accept or decline it; accepted ones have an **Undo** button. It checks
syntax but cannot compile or run code, so test new code with the robot's wheels off the ground.

The Claude chat needs a [Claude Console](https://platform.claude.com/) account, which is billed for what you use (the pane shows
roughly how much). A Claude Pro plan does not cover this. Choose **Account…** and either sign in or paste an API key:

```bash
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

A pasted key is stored in `.ftcblocks/ai.json` in your home folder, never in the project. Your questions and the
files Claude reads are sent to Anthropic. The Google key is in `.ftcblocks/gemini.json`, and what Gemini reads is sent to Google,
which may use it to improve its products when the key is used for free. Nothing is sent until you connect an account and ask something.

## For developers

| File | What is in it |
| --- | --- |
| `ftcblocks/specs.py` | The blocks. An FTC block is one line: its text and a Java template |
| `ftcblocks/convert.py` | Java to blocks (tree-sitter) and blocks to Java |
| `ftcblocks/web/pick.js` | The lists for types, parameters and functions |
| `ftcblocks/run_java.py` | Compiles and runs a program of a regular Java project |
| `ftcblocks/config.py` | Robot configuration XML, following the FTC SDK |
| `ftcblocks/ai.py` | The assistant: talking to Claude, its tools, accepting and undoing changes |
| `ftcblocks/gemini.py` | The same assistant with Google's Gemini |
| `ftcblocks/refactor.py` | Renaming variables, methods and classes |
| `ftcblocks/skill/SKILL.md`, `ftcblocks/check.py`, `ftcblocks/check_blocks.py` | The skill that teaches agents to make blocks, and the check they run |
| `ftcblocks/terminal.py` | The terminal that runs the user's own Claude Code, Codex or Antigravity, and installs the last two |
| `ftcblocks/deploy.py` | Compile to robot: compiles, finds the robot, installs and starts the app |
| `ftcblocks/robotlog.py` | The robot log: reads it with adb, finds the errors of your code and explains them |
| `ftcblocks/share.py` | Sharing over Wi-Fi: joining, what guests may do, putting two people's changes together |
| `ftcblocks/join.py` | Joining a shared project with one's own FTC Blocks: keeps a copy in step, so that an AI can work in it |
| `ftcblocks/asks.py`, `ftcblocks/ask_edit.py` | Asking before an AI changes an open file, and the hook that Claude Code runs |
| `ftcblocks/combine.py` | Putting several OpModes in one file |
| `ftcblocks/project.py`, `server.py` | Files, and the local server behind the window |
| `ftcblocks/web/apart.js` | Functions that are moved out of their class |
| `ftcblocks/window.py`, `ftcblocks/web/windows.js` | Windows of their own for the tools |
| `ftcblocks/web/` | The window: Blockly, CodeMirror, xterm.js and the themes (`themes/`), all bundled |

```bash
pip install -e ".[test]" && pytest
```

Set `FTC_SDK=/path/to/FtcRobotController` to also run the tests against every official sample.

Bundled libraries: Blockly (Apache 2.0), CodeMirror (MIT), xterm.js (MIT), 7.css, XP.css and 98.css (MIT). The NES and PlayStation themes follow
NES.css and PSone.css (MIT). Fonts: Press Start 2P and Play (OFL), MS Sans Serif by lou (CC BY-SA 3.0). The licences are in `ftcblocks/web/vendor`.
