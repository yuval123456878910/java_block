---
name: ftc-custom-blocks
description: Creates and changes custom blocks for FTC Blocks, the app that shows this robot's Java as coloured blocks. Use it when the user asks for a block, custom blocks, "My Blocks", a new tab of blocks, or wants to use their own methods or subsystems (shooter, arm, drive) as blocks.
---
<!-- Written by FTC Blocks, which updates this file. Delete this line to keep your own version. -->

# Custom blocks for FTC Blocks

A custom block is one piece of Java with slots in it. The block writes that Java, and the same Java anywhere in the
project is shown as the block. The blocks are in `ftc-blocks.json` in the top folder of the project (next to
`settings.gradle`, if there is one). FTC Blocks loads the file again by itself after it changes.

## Steps

1. Read `ftc-blocks.json` if it exists. Keep every block that is there unless the user asked to change or remove it.
2. Find the Java that the block should write. Look in the TeamCode sources for the method, its parameters and the name of
   the variable it is called on. If the method does not exist, write it first, or ask. A block cannot call code that is not there.
3. Add the block to the `blocks` list and save the file as plain JSON (UTF-8, no comments).
4. Check it, and fix what it reports. In the terminal of FTC Blocks:
   - macOS, Linux, Git Bash: `"$FTCBLOCKS_PYTHON" "$FTCBLOCKS_CHECK" .`
   - PowerShell: `& $env:FTCBLOCKS_PYTHON $env:FTCBLOCKS_CHECK .`

   If `FTCBLOCKS_CHECK` is not set, skip this and tell the user the blocks were not checked.
5. Tell the user the name of the block and that it is on the **My Blocks** tab, under the name you gave in `tab`.

## The file

```json
{
  "blocks": [
    {
      "label": "shoot at %speed for %seconds seconds",
      "java": "shooter.shoot($speed, $seconds);",
      "shape": "stmt",
      "tab": "Shooter",
      "colour": "#c2406b",
      "tip": "Spins the shooter up, then feeds the balls",
      "slots": {"speed": "value", "seconds": "value"}
    }
  ]
}
```

| Key | Meaning |
|---|---|
| `label` | Text on the block. `%name` places a slot in it. Slots that are not in the text are put at its end. |
| `java` | The Java, with `$name` for each slot. |
| `shape` | `stmt`: a command, exactly one statement. `expr`: a value that fits into other blocks, without `;`. `member`: a part of a class, exactly one field, method, constructor or class. `anno`: an annotation. |
| `rules` | Optional, see Rules for a block. |
| `tab` | Group on the My Blocks tab. Use one per subsystem. |
| `colour` | `#rrggbb`. Give blocks of one tab the same colour, dark enough for white text. |
| `tip` | Optional help text, shown when the mouse is over the block. |
| `slots` | The kind of each `$name`. A slot that is not listed is a `value`. |

## Kinds of slots

| Kind | On the block |
|---|---|
| `value` | A socket for a number, a variable or any other value block. The usual choice for a parameter. |
| `text` | A text box, for a name in the code or for text between quotes: `"$message"`. |
| `opt:A\|B\|C` | A list of fixed choices. `opt:FAST>fast\|SLOW>slow` writes `FAST` and shows "fast". |
| `config` | A device name from the robot configuration. Put it between quotes: `"$device"`. |
| `name:motor`, `name:servo`, `name:any` | A list of the variables of that type. Also `imu`, `color`, `distance`, `touch`, `digital`, `analog`, `timer`, `pad`, `telemetry`. |

(In JSON the choices are separated by a plain `|`, without a backslash.)

`$$name;` alone between braces is a mouth that holds other blocks. It is not listed in `slots`:

```json
{"label": "while the shooter is ready %%body", "java": "while (shooter.isReady()) { $$body; }", "shape": "stmt", "tab": "Shooter", "colour": "#c2406b"}
```

## Parts of a class

`stmt` blocks only fit inside methods. For anything that stands in a class (or at the top of a file), use `"shape": "member"`.
Words such as `public`, `private`, `static` and `final` can be a choice there. An empty choice, `>(none)`, leaves the word out:

```json
{
  "label": "%access %static class %name %%body",
  "java": "$access $static class $name { $$body; }",
  "shape": "member", "tab": "Classes", "colour": "#5f6b7a",
  "slots": {"access": "opt:public|private|>(none)", "static": "opt:>(none)|static", "name": "text"}
}
```

- The mouth of a class holds fields, methods and classes. The mouth of a method holds commands.
- Write the words in the usual order: access, `static`, `final`.
- A class at the top of a file cannot be `private` or `static`. Make a block for each place if both are needed.
- An annotation such as `@Config` above a class or method is a block of its own (`anno`), not a part of the member block.

## Rules for a block

`rules` limits how a block is used. Add them when the user asks, or when the Java only works in one place. The app enforces them
if the user turned on **View > Settings > Experimental > Rules for my blocks**: a block that breaks a rule does not snap in, and
Java that breaks one gets a warning. Tell the user to turn it on.

```json
{
  "label": "feed at %power", "java": "feeder.feed($power);", "shape": "stmt", "tab": "Shooter", "colour": "#c2406b",
  "rules": {"inside": ["loop", "method:runOpMode"], "notInside": ["if"], "once": true, "slots": {"power": {"type": "number", "min": 0, "max": 1}}}
}
```

| Rule | Meaning |
|---|---|
| `inside` | The block must be somewhere inside at least one of these: `file` (at the top, not in a class), `class`, `method`, `method:name`, `loop`, `if`. |
| `notInside` | The block may not be anywhere inside one of these. |
| `once` | `true`: only one of this block in a file. |
| `slots` | For slots of the kind `value`: a `type` (`number`, `whole`, `text`, `boolean`) and for numbers `min` and `max`. Only written-out values are judged, not variables or method calls. |

## Good blocks

- One block is one statement, one expression or one part of a class. For several lines, put them in a method and make a block that calls it.
- Two blocks cannot have the same `java`.
- Do not make a block for something FTC Blocks already has: motor power, servo position, gamepad, telemetry, sleep, timers,
  if, loops and variables. A block of the user's own takes the place of the built-in one for the same Java.
- Write labels as a short phrase a beginner understands, in the user's language, and say the unit ("%power (0 to 1)").
- The slot names are for you and the file; use letters, digits and `_`, starting with a letter.
- Changing the `java` of a block means that code written with the old one no longer shows as this block. Ask first, or
  change that code too.
