"""Block definitions.

Every *template* block is described by a snippet of Java containing placeholders:

    $NAME      a slot.  Its kind (see ``args``) decides whether it is an editable field
               on the block or a socket that other blocks plug into.
    $$BODY;    alone between braces: a C-shaped mouth that holds statements.

The same template is used to recognise Java when a file is opened, to write Java when a
block is new, and to build the palette, so adding a block means adding one line here.

Arg kinds (``"kind"`` or ``"kind=default"``):
    value            socket for an expression
    text             free text field
    opt:a|b|c        drop-down.  ``a>label`` shows a friendlier label
    name:motor       name of a variable; suggests variables of a matching type
    config           a device name from the robot configuration
    body             statements
"""

import re

# id -> (label, colour, palette tab)
CATEGORIES = {
    "rules": ("Rules", "#b3261e", "ftc"),   # experimental: only there when it is switched on in the settings
    "opmode": ("OpMode", "#2F6FBF", "ftc"),
    "gamepad": ("Gamepad", "#7B4FB5", "ftc"),
    "hardware": ("Hardware Map", "#4A6785", "ftc"),
    "motor": ("Motors", "#C8541E", "ftc"),
    "servo": ("Servos", "#B8860B", "ftc"),
    "sensor": ("Sensors", "#1F8A70", "ftc"),
    "imu": ("IMU & Odometry", "#0E7C9B", "ftc"),
    "vision": ("Vision", "#A83279", "ftc"),
    "telemetry": ("Telemetry", "#5B7F1E", "ftc"),
    "timer": ("Timer", "#8A5A3C", "ftc"),
    "structure": ("Classes & Imports", "#5F6B7A", "java"),
    "methods": ("Methods", "#8E3B8E", "java"),
    "variables": ("Variables", "#B5482E", "java"),
    "logic": ("Logic", "#3B78B8", "java"),
    "loops": ("Loops", "#3E8E41", "java"),
    "math": ("Math", "#4457A8", "java"),
    "text": ("Text", "#3A8A6E", "java"),
    "arrays": ("Arrays & Objects", "#6A4FA3", "java"),
    "comments": ("Comments", "#8B8B6B", "java"),
    "raw": ("Raw Java", "#555555", "java"),
    "common_print": ("Print", "#2E7D6B", "common"),   # the Common tab: only there when it is switched on in the settings
    "common_text": ("Text", "#3A8A6E", "common"),
    "common_lists": ("Lists", "#6A4FA3", "common"),
    "common_maps": ("Maps", "#8A4F9E", "common"),
    "common_numbers": ("Numbers", "#4457A8", "common"),
    "common_time": ("Time", "#8A5A3C", "common"),
    "custom": ("My Blocks", "#C2406B", "custom"),
}

# kind -> (declared types it may have, pattern for the name when its type is unknown)
NAME_KINDS = {
    "motor": ({"DcMotor", "DcMotorEx", "DcMotorSimple", "CRServo", "CRServoImplEx", "DcMotorImplEx"}, r".*"),
    "servo": ({"Servo", "ServoImplEx"}, r".*"),
    "pad": ({"Gamepad"}, r"(?i).*(gamepad|pad\d?$).*"),
    "color": ({"ColorSensor", "NormalizedColorSensor", "RevColorSensorV3"}, r"(?i).*colou?r.*"),
    "distance": ({"DistanceSensor", "Rev2mDistanceSensor", "RevColorSensorV3"}, r"(?i).*(dist|range|color).*"),
    "touch": ({"TouchSensor", "RevTouchSensor"}, r"(?i).*(touch|limit|switch).*"),
    "digital": ({"DigitalChannel"}, r"(?i).*(digital|touch|limit|switch|beam|led).*"),
    "analog": ({"AnalogInput", "VoltageSensor"}, r"(?i).*(analog|pot|volt|encoder|battery).*"),
    "imu": ({"IMU"}, r"(?i).*imu.*"),
    "pinpoint": ({"GoBildaPinpointDriver"}, r"(?i).*(pinpoint|odo).*"),
    "timer": ({"ElapsedTime"}, r"(?i).*(time|clock|watch).*"),
    "tags": ({"AprilTagProcessor"}, r"(?i).*tag.*"),
    "portal": ({"VisionPortal"}, r"(?i).*portal.*"),
    "limelight": ({"Limelight3A"}, r"(?i).*(limelight|^ll$).*"),
    "telemetry": ({"Telemetry", "MultipleTelemetry"}, r"(?i).*telemetry.*"),
    "any": (None, r".*"),
}

_BUTTONS = ("a|b|x|y|dpad_up|dpad_down|dpad_left|dpad_right|left_bumper|right_bumper|"
            "left_stick_button|right_stick_button|start|back|guide|options|share|"
            "cross|circle|square|triangle|touchpad|ps")
_EDGE = "|".join(f"{v}Was{p}>{l} was {p.lower()}" for p in ("Pressed", "Released") for v, l in (
    ("a", "a"), ("b", "b"), ("x", "x"), ("y", "y"), ("dpadUp", "dpad up"), ("dpadDown", "dpad down"),
    ("dpadLeft", "dpad left"), ("dpadRight", "dpad right"), ("leftBumper", "left bumper"),
    ("rightBumper", "right bumper"), ("leftStickButton", "left stick button"),
    ("rightStickButton", "right stick button"), ("start", "start"), ("back", "back")))
_LOGO = "UP|DOWN|LEFT|RIGHT|FORWARD|BACKWARD"
_ANGLE = "opt:DEGREES>degrees|RADIANS>radians"
_DIST = "opt:CM>cm|INCH>inches|MM>mm|METER>meters"

# type, category, shape, message, java (string or list of accepted spellings), args, tooltip
# shape: stmt | expr | anno
_T = [
    # ---- OpMode
    ("ftc_teleop", "opmode", "anno", "TeleOp  name %NAME group %GROUP",
     '@TeleOp(name = "$NAME", group = "$GROUP")', dict(NAME="text=My TeleOp", GROUP="text=Linear OpMode"),
     "Lists the class below as a TeleOp on the Driver Station."),
    ("ftc_teleop_name", "opmode", "anno", "TeleOp  name %NAME", '@TeleOp(name = "$NAME")', dict(NAME="text=My TeleOp"),
     "Lists the class below as a TeleOp on the Driver Station."),
    ("ftc_teleop_plain", "opmode", "anno", "TeleOp", ["@TeleOp", "@TeleOp()"], {},
     "Lists the class below as a TeleOp, using the class name."),
    ("ftc_auto", "opmode", "anno", "Autonomous  name %NAME group %GROUP",
     '@Autonomous(name = "$NAME", group = "$GROUP")', dict(NAME="text=My Auto", GROUP="text=Robot"),
     "Lists the class below as an Autonomous on the Driver Station."),
    ("ftc_auto_pre", "opmode", "anno", "Autonomous  name %NAME then select TeleOp %TELE",
     '@Autonomous(name = "$NAME", preselectTeleOp = "$TELE")', dict(NAME="text=My Auto", TELE="text=My TeleOp"),
     "An Autonomous that automatically queues up a TeleOp afterwards."),
    ("ftc_auto_name", "opmode", "anno", "Autonomous  name %NAME", '@Autonomous(name = "$NAME")',
     dict(NAME="text=My Auto"), "Lists the class below as an Autonomous on the Driver Station."),
    ("ftc_auto_plain", "opmode", "anno", "Autonomous", ["@Autonomous", "@Autonomous()"], {},
     "Lists the class below as an Autonomous, using the class name."),
    ("ftc_disabled", "opmode", "anno", "Disabled (hide from Driver Station)", "@Disabled", {},
     "Hides the OpMode below from the Driver Station list."),
    ("ftc_wait", "opmode", "stmt", "wait for start", "waitForStart();", {}, "Pauses until the driver presses START."),
    ("ftc_active", "opmode", "expr", "OpMode is active?", "opModeIsActive()", {}, "True while the OpMode is running."),
    ("ftc_ininit", "opmode", "expr", "OpMode in init?", "opModeInInit()", {}, "True between INIT and START."),
    ("ftc_started", "opmode", "expr", "OpMode started?", "isStarted()", {}, ""),
    ("ftc_stopreq", "opmode", "expr", "stop requested?", "isStopRequested()", {}, ""),
    ("ftc_sleep", "opmode", "stmt", "sleep %MS milliseconds", "sleep($MS);", dict(MS="value=1000"), "Waits (LinearOpMode only)."),
    ("ftc_idle", "opmode", "stmt", "idle", "idle();", {}, "Lets other threads run for a moment."),
    ("ftc_stop", "opmode", "stmt", "stop this OpMode", "requestOpModeStop();", {}, ""),
    ("ftc_runtime", "opmode", "expr", "run time (seconds)", "getRuntime()", {}, ""),
    ("ftc_reset_runtime", "opmode", "stmt", "reset run time", "resetRuntime();", {}, ""),
    # ---- Gamepad
    ("ftc_stick", "gamepad", "expr", "%PAD stick %AXIS", "$PAD.$AXIS",
     dict(PAD="name:pad=gamepad1", AXIS="opt:left_stick_y|left_stick_x|right_stick_x|right_stick_y"),
     "Joystick position from -1 to 1. Pushing up is negative y."),
    ("ftc_trigger", "gamepad", "expr", "%PAD trigger %AXIS", "$PAD.$AXIS",
     dict(PAD="name:pad=gamepad1", AXIS="opt:left_trigger|right_trigger"), "Trigger position from 0 to 1."),
    ("ftc_button", "gamepad", "expr", "%PAD button %BTN", "$PAD.$BTN",
     dict(PAD="name:pad=gamepad1", BTN="opt:" + _BUTTONS), "True while the button is held."),
    ("ftc_edge", "gamepad", "expr", "%PAD %BTN", "$PAD.$BTN()",
     dict(PAD="name:pad=gamepad1", BTN="opt:" + _EDGE), "True once each time the button changes."),
    ("ftc_rumble", "gamepad", "stmt", "rumble %PAD for %MS ms", "$PAD.rumble($MS);",
     dict(PAD="name:pad=gamepad1", MS="value=250"), "Vibrates the controller."),
    ("ftc_pad_led", "gamepad", "stmt", "%PAD light  red %R green %G blue %B for %MS ms", "$PAD.setLedColor($R, $G, $B, $MS);",
     dict(PAD="name:pad=gamepad1", R="value=1.0", G="value=0.0", B="value=0.0", MS="value=1000"), "PS4/PS5 light bar colour."),
    ("ftc_pad_copy", "gamepad", "stmt", "copy %PAD from %OTHER", "$PAD.copy($OTHER);",
     dict(PAD="name:pad=previousGamepad1", OTHER="value=gamepad1"), ""),
    # ---- Hardware map
    ("ftc_hw_set", "hardware", "stmt", "set %VAR to hardware %TYPE named %CONFIG",
     '$VAR = hardwareMap.get($TYPE.class, "$CONFIG");',
     dict(VAR="name:any=leftDrive", TYPE="text=DcMotor", CONFIG="config=left_drive"),
     "Connects a variable to a device from the robot configuration."),
    ("ftc_hw_get", "hardware", "expr", "hardware %TYPE named %CONFIG", 'hardwareMap.get($TYPE.class, "$CONFIG")',
     dict(TYPE="text=DcMotor", CONFIG="config=left_drive"), "A device from the robot configuration."),
    ("ftc_hw_map", "hardware", "expr", "hardware map %MAP named %CONFIG", 'hardwareMap.$MAP.get("$CONFIG")',
     dict(MAP="opt:dcMotor|servo|crservo|touchSensor|colorSensor|digitalChannel|analogInput|voltageSensor|led",
          CONFIG="config=left_drive"), "A device from the robot configuration (short form)."),
    # ---- Motors
    ("ftc_set_power", "motor", "stmt", "set motor %MOTOR power to %POWER", "$MOTOR.setPower($POWER);",
     dict(MOTOR="name:motor=leftDrive", POWER="value=0.5"), "Power from -1 to 1. Also works for CR servos."),
    ("ftc_get_power", "motor", "expr", "power of motor %MOTOR", "$MOTOR.getPower()", dict(MOTOR="name:motor=leftDrive"), ""),
    ("ftc_motor_dir", "motor", "stmt", "set motor %MOTOR direction %DIR",
     ["$MOTOR.setDirection(DcMotor.Direction.$DIR);", "$MOTOR.setDirection(DcMotorSimple.Direction.$DIR);",
      "$MOTOR.setDirection(DcMotorEx.Direction.$DIR);", "$MOTOR.setDirection(CRServo.Direction.$DIR);"],
     dict(MOTOR="name:motor=leftDrive", DIR="opt:FORWARD>forward|REVERSE>reverse"), "Reverse one side of a drivetrain."),
    ("ftc_motor_mode", "motor", "stmt", "set motor %MOTOR mode %MODE",
     ["$MOTOR.setMode(DcMotor.RunMode.$MODE);", "$MOTOR.setMode(DcMotorEx.RunMode.$MODE);"],
     dict(MOTOR="name:motor=leftDrive", MODE="opt:RUN_USING_ENCODER>run using encoder|RUN_WITHOUT_ENCODER>run without encoder|"
          "RUN_TO_POSITION>run to position|STOP_AND_RESET_ENCODER>stop and reset encoder"), ""),
    ("ftc_motor_zero", "motor", "stmt", "motor %MOTOR at zero power %MODE",
     ["$MOTOR.setZeroPowerBehavior(DcMotor.ZeroPowerBehavior.$MODE);", "$MOTOR.setZeroPowerBehavior(DcMotorEx.ZeroPowerBehavior.$MODE);"],
     dict(MOTOR="name:motor=leftDrive", MODE="opt:BRAKE>brake|FLOAT>coast"), ""),
    ("ftc_motor_target", "motor", "stmt", "set motor %MOTOR target position to %POS", "$MOTOR.setTargetPosition($POS);",
     dict(MOTOR="name:motor=leftDrive", POS="value=1000"), "Target in encoder ticks."),
    ("ftc_motor_tol", "motor", "stmt", "set motor %MOTOR target tolerance to %T", "$MOTOR.setTargetPositionTolerance($T);",
     dict(MOTOR="name:motor=leftDrive", T="value=10"), "DcMotorEx only."),
    ("ftc_motor_pos", "motor", "expr", "position of motor %MOTOR", "$MOTOR.getCurrentPosition()",
     dict(MOTOR="name:motor=leftDrive"), "Encoder ticks."),
    ("ftc_motor_get_target", "motor", "expr", "target position of motor %MOTOR", "$MOTOR.getTargetPosition()", dict(MOTOR="name:motor=leftDrive"), ""),
    ("ftc_motor_busy", "motor", "expr", "motor %MOTOR is busy?", "$MOTOR.isBusy()", dict(MOTOR="name:motor=leftDrive"),
     "True while a RUN_TO_POSITION motor is still moving."),
    ("ftc_motor_setvel", "motor", "stmt", "set motor %MOTOR velocity to %V", "$MOTOR.setVelocity($V);",
     dict(MOTOR="name:motor=leftDrive", V="value=1500"), "Ticks per second (DcMotorEx only)."),
    ("ftc_motor_getvel", "motor", "expr", "velocity of motor %MOTOR", "$MOTOR.getVelocity()", dict(MOTOR="name:motor=leftDrive"),
     "Ticks per second (DcMotorEx only)."),
    ("ftc_motor_current", "motor", "expr", "current of motor %MOTOR in %U", "$MOTOR.getCurrent(CurrentUnit.$U)",
     dict(MOTOR="name:motor=leftDrive", U="opt:AMPS>amps|MILLIAMPS>milliamps"), "DcMotorEx only."),
    # ---- Servos
    ("ftc_servo_set", "servo", "stmt", "set servo %SERVO position to %POS", "$SERVO.setPosition($POS);",
     dict(SERVO="name:servo=claw", POS="value=0.5"), "Position from 0 to 1."),
    ("ftc_servo_get", "servo", "expr", "position of servo %SERVO", "$SERVO.getPosition()", dict(SERVO="name:servo=claw"),
     "The last commanded position."),
    ("ftc_servo_dir", "servo", "stmt", "set servo %SERVO direction %DIR", "$SERVO.setDirection(Servo.Direction.$DIR);",
     dict(SERVO="name:servo=claw", DIR="opt:FORWARD>forward|REVERSE>reverse"), ""),
    ("ftc_servo_range", "servo", "stmt", "scale servo %SERVO range from %MIN to %MAX", "$SERVO.scaleRange($MIN, $MAX);",
     dict(SERVO="name:servo=claw", MIN="value=0.2", MAX="value=0.8"), ""),
    # ---- Sensors
    ("ftc_color", "sensor", "expr", "%CH of color sensor %S", "$S.$CH()",
     dict(CH="opt:red|green|blue|alpha", S="name:color=colorSensor"), ""),
    ("ftc_color_norm", "sensor", "expr", "normalized colors of %S", "$S.getNormalizedColors()", dict(S="name:color=colorSensor"), ""),
    ("ftc_color_gain", "sensor", "stmt", "set color sensor %S gain to %G", "$S.setGain($G);",
     dict(S="name:color=colorSensor", G="value=2"), ""),
    ("ftc_distance", "sensor", "expr", "distance of %S in %U", "$S.getDistance(DistanceUnit.$U)",
     dict(S="name:distance=distanceSensor", U=_DIST), ""),
    ("ftc_touch", "sensor", "expr", "touch sensor %S is pressed?", "$S.isPressed()", dict(S="name:touch=touchSensor"), ""),
    ("ftc_digital", "sensor", "expr", "digital state of %S", "$S.getState()", dict(S="name:digital=limitSwitch"), ""),
    ("ftc_digital_mode", "sensor", "stmt", "set digital channel %S mode %M", "$S.setMode(DigitalChannel.Mode.$M);",
     dict(S="name:digital=limitSwitch", M="opt:INPUT>input|OUTPUT>output"), ""),
    ("ftc_voltage", "sensor", "expr", "voltage of %S", "$S.getVoltage()", dict(S="name:analog=potentiometer"), ""),
    # ---- IMU
    ("ftc_imu_init", "imu", "stmt", "initialize IMU %IMU  logo faces %LOGO USB faces %USB",
     "$IMU.initialize(new IMU.Parameters(new RevHubOrientationOnRobot(RevHubOrientationOnRobot.LogoFacingDirection.$LOGO, "
     "RevHubOrientationOnRobot.UsbFacingDirection.$USB)));",
     dict(IMU="name:imu=imu", LOGO="opt:" + _LOGO, USB="opt:FORWARD|BACKWARD|UP|DOWN|LEFT|RIGHT"), "How the hub is mounted on the robot."),
    ("ftc_imu_reset", "imu", "stmt", "reset yaw of IMU %IMU", "$IMU.resetYaw();", dict(IMU="name:imu=imu"), "Makes the current heading zero."),
    ("ftc_imu_angle", "imu", "expr", "%M of IMU %IMU in %U", "$IMU.getRobotYawPitchRollAngles().$M(AngleUnit.$U)",
     dict(M="opt:getYaw>yaw (heading)|getPitch>pitch|getRoll>roll", IMU="name:imu=imu", U=_ANGLE), "Turning left is positive yaw."),
    ("ftc_imu_vel", "imu", "expr", "turn rate of IMU %IMU in %U per second", "$IMU.getRobotAngularVelocity(AngleUnit.$U).zRotationRate",
     dict(IMU="name:imu=imu", U=_ANGLE), ""),
    ("ftc_pin_update", "imu", "stmt", "update Pinpoint %P", "$P.update();", dict(P="name:pinpoint=pinpoint"), "goBILDA Pinpoint: call once per loop."),
    ("ftc_pin_reset", "imu", "stmt", "reset Pinpoint %P position and IMU", "$P.resetPosAndIMU();", dict(P="name:pinpoint=pinpoint"), ""),
    ("ftc_pin_pos", "imu", "expr", "Pinpoint %P position", "$P.getPosition()", dict(P="name:pinpoint=pinpoint"), "A Pose2D."),
    # ---- Vision
    ("ftc_tag_easy", "vision", "expr", "new AprilTag processor", "AprilTagProcessor.easyCreateWithDefaults()", {}, ""),
    ("ftc_portal_easy", "vision", "expr", "new vision portal  webcam %CONFIG processor %P",
     'VisionPortal.easyCreateWithDefaults(hardwareMap.get(WebcamName.class, "$CONFIG"), $P)',
     dict(CONFIG="config=Webcam 1", P="value=aprilTag"), ""),
    ("ftc_tag_list", "vision", "expr", "AprilTags seen by %P", "$P.getDetections()", dict(P="name:tags=aprilTag"), "A list of AprilTagDetection."),
    ("ftc_portal_stream", "vision", "stmt", "vision portal %P %M", "$P.$M();",
     dict(P="name:portal=visionPortal", M="opt:stopStreaming>stop streaming|resumeStreaming>resume streaming|close>close"), ""),
    ("ftc_ll_pipe", "vision", "stmt", "Limelight %L use pipeline %N", "$L.pipelineSwitch($N);",
     dict(L="name:limelight=limelight", N="value=0"), ""),
    ("ftc_ll_start", "vision", "stmt", "Limelight %L start", "$L.start();", dict(L="name:limelight=limelight"), ""),
    ("ftc_ll_result", "vision", "expr", "latest result of Limelight %L", "$L.getLatestResult()", dict(L="name:limelight=limelight"), ""),
    # ---- Telemetry
    ("ftc_tel_data", "telemetry", "stmt", "%T add data %CAP : %VAL", "$T.addData($CAP, $VAL);",
     dict(T="name:telemetry=telemetry", CAP='value="Status"', VAL='value="Running"'), "Shows a value on the Driver Station."),
    ("ftc_tel_fmt", "telemetry", "stmt", "%T add data %CAP format %FMT with %A", "$T.addData($CAP, $FMT, $A);",
     dict(T="name:telemetry=telemetry", CAP='value="Power"', FMT='value="%.2f"', A="value=0.5"), ""),
    ("ftc_tel_fmt2", "telemetry", "stmt", "%T add data %CAP format %FMT with %A , %B", "$T.addData($CAP, $FMT, $A, $B);",
     dict(T="name:telemetry=telemetry", CAP='value="Motors"', FMT='value="left (%.2f), right (%.2f)"', A="value=0.5", B="value=0.5"), ""),
    ("ftc_tel_line", "telemetry", "stmt", "%T add line %V", "$T.addLine($V);", dict(T="name:telemetry=telemetry", V='value="Hello"'), ""),
    ("ftc_tel_update", "telemetry", "stmt", "%T update", "$T.update();", dict(T="name:telemetry=telemetry"),
     "Sends the added data to the Driver Station."),
    # ---- Timer
    ("ftc_timer_new", "timer", "expr", "new timer", "new ElapsedTime()", {}, ""),
    ("ftc_timer_reset", "timer", "stmt", "reset timer %T", "$T.reset();", dict(T="name:timer=runtime"), ""),
    ("ftc_timer_get", "timer", "expr", "timer %T in %U", "$T.$U()",
     dict(T="name:timer=runtime", U="opt:seconds|milliseconds"), "Time since the last reset."),
    # ---- Rules
    # Only without { }: with them it is an ordinary if block, so that a short one can be expanded.
    ("rule_allow", "rules", "stmt", "allow if %COND", "if ($COND) return true;", dict(COND="value=true"),
     "Ends the function with the answer true if the condition matches. Otherwise the next block runs."),
    ("rule_refuse", "rules", "stmt", "refuse if %COND", "if ($COND) return false;", dict(COND="value=false"),
     "Ends the function with the answer false if the condition matches. Otherwise the next block runs."),
    ("rule_return", "rules", "stmt", "return %VALUE only if %COND", "if ($COND) return $VALUE;",
     dict(VALUE="value=0", COND="value=true"), "Returns the value if the condition matches. Otherwise the next block runs."),
    ("rule_continue", "rules", "stmt", "only continue if %COND", "if (!($COND)) return;", dict(COND="value=true"),
     "Leaves the function here unless the condition matches."),
    ("rule_leave", "rules", "stmt", "return only if %COND", "if ($COND) return;", dict(COND="value=false"),
     "Leaves the function if the condition matches. Otherwise the next block runs."),
    # ---- Java templates
    ("java_check", "methods", "stmt", "check that %COND", "assert $COND;", dict(COND="value=true"),
     "For a test function: the test fails if this is not true. It does nothing on the robot. Right-click the function to run the test."),
    ("java_override", "methods", "anno", "Override", "@Override", {}, "The method below replaces one from the parent class."),
    ("java_break", "loops", "stmt", "break out of loop / switch", "break;", {}, ""),
    ("java_continue", "loops", "stmt", "continue with next loop", "continue;", {}, ""),
    ("java_count", "loops", "stmt", "count with %VAR from %FROM up to (not including) %TO %%BODY",
     "for (int $VAR = $FROM; $VAR < $TO; $VAR++) { $$BODY; }",
     dict(VAR="text=i", FROM="value=0", TO="value=10", BODY="body"), ""),
    ("java_count_to", "loops", "stmt", "count with %VAR from %FROM to %TO %%BODY",
     "for (int $VAR = $FROM; $VAR <= $TO; $VAR++) { $$BODY; }",
     dict(VAR="text=i", FROM="value=1", TO="value=10", BODY="body"), ""),
    ("java_clip", "math", "expr", "limit %V between %MIN and %MAX", "Range.clip($V, $MIN, $MAX)",
     dict(V="value=0.5", MIN="value=-1.0", MAX="value=1.0"), ""),
    ("java_math1", "math", "expr", "%F of %A", "Math.$F($A)",
     dict(F="opt:abs>absolute value|sqrt>square root|sin|cos|tan|asin|acos|atan|toRadians>radians|toDegrees>degrees|"
          "round|floor|ceil>round up|signum>sign|exp|log", A="value=0.5"), ""),
    ("java_math2", "math", "expr", "%F of %A and %B", "Math.$F($A, $B)",
     dict(F="opt:max>largest|min>smallest|hypot|atan2|pow>power", A="value=1", B="value=2"), ""),
    ("java_text_format", "text", "expr", "format %F with %A", "String.format($F, $A)", dict(F='value="%.2f"', A="value=0.5"), ""),
    # ---- Common functions of Java
    ("common_println", "common_print", "stmt", "print %A", "System.out.println($A);", dict(A='value="Hello"'),
     "Writes a line to the log (Logcat in Android Studio). To show something on the Driver Station, use the Telemetry blocks."),
    ("common_print", "common_print", "stmt", "print %A and stay on the line", "System.out.print($A);", dict(A='value="Hello"'), "Writes to the log without starting a new line."),
    ("common_concat", "common_text", "expr", "join text %A and %B", "$A.concat($B)", dict(A='value="Hello "', B='value="robot"'),
     "Puts two texts together. To join a text and a number, use +."),
    ("common_find", "common_text", "expr", "find %B in %A", "$A.indexOf($B)", dict(A='value="robot"', B='value="bot"'),
     "The place of the first match in a text or a list. The first place is 0, and -1 means that it is not there."),
    ("common_contains", "common_text", "expr", "%A contains %B", "$A.contains($B)", dict(A='value="robot"', B='value="bot"'), "true if the text or list has it."),
    ("common_equals", "common_text", "expr", "%A %F %B", "$A.$F($B)",
     dict(A='value="red"', F="opt:equals>is the same as|equalsIgnoreCase>is the same as (any case)|startsWith>starts with|endsWith>ends with", B='value="red"'),
     "Compares texts. Do not use = for that."),
    ("common_length", "common_text", "expr", "length of text %A", "$A.length()", dict(A='value="robot"'), ""),
    ("common_empty", "common_text", "expr", "%A is empty", "$A.isEmpty()", dict(A='value=""'), "For a text, a list or a map."),
    ("common_replace", "common_text", "expr", "in %A replace %B by %C", "$A.replace($B, $C)", dict(A='value="robot"', B='value="r"', C='value="R"'), ""),
    ("common_part", "common_text", "expr", "part of %A from %B up to (not including) %C", "$A.substring($B, $C)", dict(A='value="robot"', B="value=0", C="value=3"),
     "The first letter is 0."),
    ("common_case", "common_text", "expr", "%A %F", "$A.$F()",
     dict(A='value="Robot"', F="opt:toUpperCase>in capitals|toLowerCase>in small letters|trim>without spaces around it"), ""),
    ("common_split", "common_text", "expr", "split %A at %B", "$A.split($B)", dict(A='value="a,b"', B='value=","'), "Gives an array of texts."),
    ("common_to_text", "common_text", "expr", "%A as text", "String.valueOf($A)", dict(A="value=1"), ""),
    ("common_int", "text", "expr", "parseInt %A", "Integer.parseInt($A)", dict(A='value="12"'), "Makes a whole number (int) of a text. Stops with an error if the text is not a whole number."),
    ("common_double", "text", "expr", "parseDouble %A", "Double.parseDouble($A)", dict(A='value="0.5"'), "Makes a number (double) of a text. Stops with an error if the text is not a number."),
    ("common_add", "common_lists", "stmt", "add %B to list %A", "$A.add($B);", dict(A="value=items", B='value="a"'), "At the end of the list."),
    ("common_get", "common_lists", "expr", "item %B of %A", "$A.get($B)", dict(A="value=items", B="value=0"), "The first item of a list is 0."),
    ("common_set", "common_lists", "stmt", "change item %B of list %A to %C", "$A.set($B, $C);", dict(A="value=items", B="value=0", C='value="b"'), ""),
    ("common_remove", "common_lists", "stmt", "remove %B from %A", "$A.remove($B);", dict(A="value=items", B="value=0"),
     "From a list: a whole number is the place, anything else is the item itself. From a map: the key."),
    ("common_clear", "common_lists", "stmt", "remove everything from %A", "$A.clear();", dict(A="value=items"), ""),
    ("common_size", "common_lists", "expr", "number of items in %A", "$A.size()", dict(A="value=items"), ""),
    ("common_order", "common_lists", "stmt", "%F list %A", "Collections.$F($A);", dict(F="opt:sort|reverse|shuffle", A="value=items"), ""),
    ("common_most", "common_lists", "expr", "%F in list %A", "Collections.$F($A)", dict(F="opt:max>largest|min>smallest", A="value=items"), ""),
    ("common_put", "common_maps", "stmt", "in map %A put %B = %C", "$A.put($B, $C);", dict(A="value=scores", B='value="red"', C="value=1"), ""),
    ("common_has", "common_maps", "expr", "map %A has %B", "$A.containsKey($B)", dict(A="value=scores", B='value="red"'), ""),
    ("common_random", "common_numbers", "expr", "random number from 0 to 1", "Math.random()", {}, ""),
    ("common_pick", "common_numbers", "expr", "random whole number from 0 up to (not including) %A", "(int) (Math.random() * $A)", dict(A="value=6"), ""),
    ("common_now", "common_time", "expr", "%F", "System.$F()", dict(F="opt:currentTimeMillis>milliseconds now|nanoTime>nanoseconds now"),
     "Subtract an earlier time to know how long something took."),
]

# Blocks whose Java is handled in code (convert.py).  Shape "both" = in classes and methods.
# mod, type and params: text that can be chosen from a list, see web/pick.js
# type, category, shape, message (None = built by app.js because the number of parts varies)
_S = [
    ("rule_ensure", "rules", "stmt", "ensure: %COND", dict(COND="value")),
    ("rule_result", "rules", "expr", "<return>", {}),
    ("java_file", "structure", "root", "Java file %%BODY", dict(BODY="members")),
    ("java_package", "structure", "member", "package %NAME", dict(NAME="text")),
    ("java_import", "structure", "member", "import %NAME", dict(NAME="text")),
    ("java_class", "structure", "both", "%MOD %KIND %NAME %HEAD %%BODY",
     dict(MOD="mod:class", KIND="opt:class|interface|enum", NAME="text", HEAD="text", BODY="members")),
    ("java_enum_values", "structure", "member", "values %TEXT", dict(TEXT="code")),
    ("java_annotation", "structure", "anno", "%TEXT", dict(TEXT="text")),
    ("java_method", "methods", "member", "%MOD %TYPE %NAME ( %PARAMS ) %THROWS %%BODY",
     dict(MOD="mod:method", TYPE="type:return", NAME="text", PARAMS="params", THROWS="text", BODY="body")),
    ("java_method_decl", "methods", "member", "%MOD %TYPE %NAME ( %PARAMS ) %THROWS (no body)",
     dict(MOD="mod:method", TYPE="type:return", NAME="text", PARAMS="params", THROWS="text")),
    ("java_constructor", "methods", "member", "constructor %MOD %NAME ( %PARAMS ) %THROWS %%BODY",
     dict(MOD="mod:constructor", NAME="text", PARAMS="params", THROWS="text", BODY="body")),
    ("java_static", "structure", "member", "static setup %%BODY", dict(BODY="body")),
    ("java_block", "raw", "both", "group { } %%BODY", dict(BODY="body")),
    ("java_return", "methods", "stmt", "return %VALUE", dict(VALUE="value")),
    ("java_call", "methods", "expr", None, {}),
    ("java_call_stmt", "methods", "stmt", None, {}),
    ("java_var", "variables", "both", "%MOD %TYPE %NAME = %INIT", dict(MOD="mod:var", TYPE="type:value", NAME="text", INIT="value")),
    ("java_vars", "variables", "both", "%MOD %TYPE %VARS", dict(MOD="mod:var", TYPE="type:value", VARS="text")),
    ("java_set", "variables", "stmt", "set %VAR %OP %VALUE",
     dict(VAR="name:any", OP="opt:=|+=|-=|*=|/=|%=|&=|OR=|^=|<<=|>>=|>>>=", VALUE="value")),
    ("java_set_ex", "variables", "stmt", "set %TARGET %OP %VALUE",
     dict(TARGET="value", OP="opt:=|+=|-=|*=|/=|%=|&=|OR=|^=|<<=|>>=|>>>=", VALUE="value")),
    ("java_inc", "variables", "stmt", "%VAR %OP", dict(VAR="name:any", OP="opt:++|--")),
    ("java_name", "variables", "expr", "%NAME", dict(NAME="name:any")),
    ("java_if", "logic", "stmt", None, {}),
    ("java_ternary", "logic", "expr", "if %COND then %A else %B", dict(COND="value", A="value", B="value")),
    ("java_compare", "logic", "expr", "%A %OP %B", dict(A="value", OP="opt:==|!=|<|<=|>|>=", B="value")),
    ("java_logic", "logic", "expr", "%A %OP %B", dict(A="value", OP="opt:&&>and|OROR>or", B="value")),
    ("java_not", "logic", "expr", "not %A", dict(A="value")),
    ("java_bool", "logic", "expr", "%V", dict(V="opt:true|false")),
    ("java_null", "logic", "expr", "null", {}),
    ("java_instanceof", "logic", "expr", "%A is a %TYPE", dict(A="value", TYPE="type:class")),
    ("java_switch", "logic", "stmt", "switch on %EXPR %%BODY", dict(EXPR="value", BODY="cases")),
    ("java_case", "logic", "case", "%LABEL : %%BODY", dict(LABEL="text", BODY="body")),
    ("java_arrow", "logic", "case", "%LABEL -> %%BODY", dict(LABEL="text", BODY="body")),
    ("java_while", "loops", "stmt", "repeat while %COND %%BODY", dict(COND="value", BODY="body")),
    ("java_do", "loops", "stmt", "do %%BODY while %COND", dict(COND="value", BODY="body")),
    ("java_for", "loops", "stmt", "for ( %INIT ; %COND ; %UPDATE ) %%BODY",
     dict(INIT="text", COND="value", UPDATE="text", BODY="body")),
    ("java_foreach", "loops", "stmt", "for each %TYPE %NAME in %ITER %%BODY",
     dict(TYPE="type:value", NAME="text", ITER="value", BODY="body")),
    ("java_try", "logic", "stmt", None, {}),
    ("java_throw", "logic", "stmt", "throw %VALUE", dict(VALUE="value")),
    ("java_number", "math", "expr", "%V", dict(V="text")),
    ("java_math", "math", "expr", "%A %OP %B",
     dict(A="value", OP="opt:+|-|*>×|/>÷|%>remainder|&|OR|^|<<|>>|>>>", B="value")),
    ("java_unary", "math", "expr", "%OP %A", dict(OP="opt:-|+|~", A="value")),
    ("java_cast", "math", "expr", "convert to %TYPE %A", dict(TYPE="type:cast", A="value")),
    ("java_string", "text", "expr", "“ %V ”", dict(V="text")),
    ("java_index", "arrays", "expr", "%ARR [ %IDX ]", dict(ARR="value", IDX="value")),
    ("java_field", "arrays", "expr", "%OBJ . %NAME", dict(OBJ="value", NAME="text")),
    ("java_new", "arrays", "expr", None, {}),
    ("java_anon", "arrays", "expr", None, {}),
    ("java_new_array", "arrays", "expr", "new %TYPE [ %SIZE ]", dict(TYPE="type:item", SIZE="value")),
    ("java_array", "arrays", "expr", None, {}),
    ("java_array_new", "arrays", "expr", None, {}),
    ("java_lambda", "methods", "expr", "lambda %PARAMS -> %BODY", dict(PARAMS="text", BODY="value")),
    ("java_lambda_block", "methods", "expr", "lambda %PARAMS -> %%BODY", dict(PARAMS="text", BODY="body")),
    ("java_expr_stmt", "raw", "stmt", "run %EXPR", dict(EXPR="value")),
    ("java_comment", "comments", "any", "// %TEXT", dict(TEXT="text")),
    ("java_comment_block", "comments", "any", "note %TEXT", dict(TEXT="code")),
    ("java_raw", "raw", "any", "Java %TEXT", dict(TEXT="code")),
    ("java_raw_expr", "raw", "expr", "Java %TEXT", dict(TEXT="code")),
]


def parse_arg(text):
    """'opt:a>x|b=default' -> dict(kind, options, default)"""
    if text.startswith("opt:"):
        opts = []
        for o in text[4:].split("|"):
            value, _, label = o.partition(">") if not re.fullmatch(r"[<>=]+", o) else (o, "", "")
            value = value.replace("OR", "|") if value in ("OR", "OROR", "OR=") else value
            opts.append([label or value, value])
        return dict(kind="opt", options=opts, default=opts[0][1])
    kind, eq, default = text.partition("=")
    kind, _, sub = kind.partition(":")
    return dict(kind=kind, sub=sub, default=default if eq else "")


def make_template(type_, category, shape, message, java, args, tip="", colour=None):
    javas = [java] if isinstance(java, str) else list(java)
    return dict(type=type_, category=category, shape=shape, message=message, java=javas,
                args={k: parse_arg(v) for k, v in args.items()}, tip=tip,
                colour=colour or CATEGORIES[category][1])


TEMPLATES = [make_template(*t) for t in _T]
STRUCTURAL = [dict(type=t, category=c, shape=s, message=m, args={k: parse_arg(v) for k, v in a.items()},
                   tip="", colour=CATEGORIES[c][1]) for t, c, s, m, a in _S]

_OPMODE = """@TeleOp(name = "My TeleOp", group = "Linear OpMode")
public class MyTeleOp extends LinearOpMode {
    private DcMotor leftDrive = null;
    private DcMotor rightDrive = null;

    @Override
    public void runOpMode() {
        leftDrive = hardwareMap.get(DcMotor.class, "left_drive");
        rightDrive = hardwareMap.get(DcMotor.class, "right_drive");
        waitForStart();
        while (opModeIsActive()) {
            telemetry.update();
        }
    }
}"""
_TANK = """leftDrive.setPower(-gamepad1.left_stick_y);
rightDrive.setPower(-gamepad1.right_stick_y);"""
_MECANUM = """double drive = -gamepad1.left_stick_y;
double strafe = gamepad1.left_stick_x;
double turn = gamepad1.right_stick_x;
double max = Math.max(Math.abs(drive) + Math.abs(strafe) + Math.abs(turn), 1.0);
frontLeft.setPower((drive + strafe + turn) / max);
frontRight.setPower((drive - strafe - turn) / max);
backLeft.setPower((drive - strafe + turn) / max);
backRight.setPower((drive + strafe - turn) / max);"""
_RTP = """leftDrive.setTargetPosition(1000);
leftDrive.setMode(DcMotor.RunMode.RUN_TO_POSITION);
leftDrive.setPower(0.5);
while (opModeIsActive() && leftDrive.isBusy()) {
    idle();
}
leftDrive.setPower(0);"""

# Extra palette entries, written as Java. "@m " = class member / annotation, "@e " = expression, else statements.
def _ensure(op, limit):
    return dict(type="rule_ensure", inputs=dict(COND=dict(block=dict(type="java_compare", fields=dict(OP=op), inputs=dict(
        A=dict(block=dict(type="rule_result")), B=dict(shadow=dict(type="java_number", fields=dict(V=limit))))))))


PALETTE = {
    "rules": [_ensure(">", "10"), dict(type="rule_result"),
              """@m private int myNumber() {
    IntUnaryOperator ensure = returned -> {
        if (returned > 10) return returned;
        throw new IllegalStateException("myNumber() may not return " + returned);
    };
    return ensure.applyAsInt(11);
}""",
              "@m private boolean isAllowed() {\n    if (gamepad1.left_bumper) return false;\n    return true;\n}", "return true;", "return false;",
              "if (isAllowed()) {\n}", "@e isAllowed()"],
    "opmode": ["@m " + _OPMODE, "@m " + _OPMODE.replace("public class", "public static class"), "while (opModeIsActive()) {\n}", "@m @Override\npublic void runOpMode() {\n}",
               "@m @Override\npublic void init() {\n}", "@m @Override\npublic void loop() {\n}",
               "@m @Override\npublic void start() {\n}", "@m @Override\npublic void stop() {\n}"],
    "gamepad": ["if (gamepad1.a) {\n}"],
    "hardware": ["@m private DcMotor leftDrive = null;", "@m private Servo claw = null;", "@m private IMU imu = null;"],
    "motor": [_TANK, _MECANUM, _RTP],
    "servo": ["@m private Servo claw = null;"],
    "timer": ["@m private ElapsedTime runtime = new ElapsedTime();"],
    "vision": ["for (AprilTagDetection detection : aprilTag.getDetections()) {\n}", "@e detection.id", "@e detection.ftcPose.range",
               "@e detection.ftcPose.bearing", "@e detection.ftcPose.yaw"],
    "structure": ["@m import com.qualcomm.robotcore.hardware.DcMotor;", "@m public class MyClass {\n}",
                  "@m public enum State {\n    IDLE, RUNNING;\n}", "@m @SuppressWarnings(\"unused\")", "@m static {\n}"],
    "methods": ["@m public void myMethod() {\n}", "assert 1 + 1 == 2;", "@m private double calculate(double x) {\n    return x;\n}",
                "@m public MyClass(HardwareMap hardwareMap) {\n}", "return;", "return 0;", "myMethod();", "@e calculate(1)",
                "@e () -> 0", "@e () -> {\n}"],
    "variables": ["double power = 0;", "int count = 0;", "boolean isOpen = false;", "String name = \"\";",
                  "@m private final double SPEED = 0.5;", "power = 0;", "power += 1;", "count++;", "@e power"],
    "logic": ["if (true) {\n}", "if (true) {\n} else {\n}", "@e 1 == 2", "@e true && true", "@e !true", "@e true", "@e null",
              "@e true ? 1 : 2", "switch (state) {\n    case IDLE:\n        break;\n    default:\n        break;\n}",
              "try {\n} catch (Exception e) {\n}"],
    "loops": ["while (true) {\n}", "do {\n} while (true);", "for (int i = 0; i < 10; i += 2) {\n}", "for (String item : items) {\n}"],
    "math": ["@e 0", "@e 1 + 2", "@e 1 * 2", "@e -power", "@e (int) power", "@e Math.PI"],
    "text": ['@e "text"', '@e "a" + "b"', '@e name.equals("a")', "@e name.length()"],
    "arrays": ["double[] values = new double[4];", "double[] values = {1, 2, 3};", "@e values[0]", "values[0] = 1;",
               "@e values.length", "@e new MyClass()", "@e new double[] {1, 2}", "List<String> items = new ArrayList<>();",
               "items.add(\"a\");"],
    "comments": ["// comment", "/*\n * A longer note\n */"],
    "common_print": ['System.out.println("Speed: " + power);'],
    "common_text": ['@e "Speed: " + power', '@e Integer.parseInt("12")', '@e Double.parseDouble("0.5")'],
    "common_lists": ["List<String> items = new ArrayList<>();", "for (String item : items) {\n}", '@e items.contains("a")', '@e items.indexOf("a")'],
    "common_maps": ["Map<String, Integer> scores = new HashMap<>();", '@e scores.get("red")'],
    "common_time": ["long start = System.currentTimeMillis();", "@e System.currentTimeMillis() - start"],
    "raw": ["int x = 0, y = 0;", "synchronized (this) {\n}", "@e (char) 65"],
}

# What a regular Java project has in the menu instead: the same without anything of a robot.
_FOR_JAVA = {"com.qualcomm.robotcore.hardware.DcMotor": "java.util.Scanner", "HardwareMap hardwareMap": "String name", "gamepad1.left_bumper": "1 > 2"}


def _for_java(item):
    for a, b in _FOR_JAVA.items() if isinstance(item, str) else ():
        item = item.replace(a, b)
    return item


JAVA_PALETTE = {k: [_for_java(x) for x in v] for k, v in PALETTE.items() if CATEGORIES[k][2] != "ftc" or k == "rules"}
JAVA_PALETTE["structure"].insert(1, "@m public class Main {\n    public static void main(String[] args) {\n    }\n}")
JAVA_PALETTE["methods"].insert(0, "@m public static void main(String[] args) {\n}")

# Simple class name -> import, offered automatically when a block needs it.
KNOWN_IMPORTS = {q.rsplit(".", 1)[1]: q for q in """
com.qualcomm.robotcore.eventloop.opmode.Autonomous com.qualcomm.robotcore.eventloop.opmode.Disabled
com.qualcomm.robotcore.eventloop.opmode.LinearOpMode com.qualcomm.robotcore.eventloop.opmode.OpMode
com.qualcomm.robotcore.eventloop.opmode.TeleOp com.qualcomm.robotcore.hardware.AnalogInput
com.qualcomm.robotcore.hardware.CRServo com.qualcomm.robotcore.hardware.ColorSensor com.qualcomm.robotcore.hardware.DcMotor
com.qualcomm.robotcore.hardware.DcMotorEx com.qualcomm.robotcore.hardware.DcMotorSimple
com.qualcomm.robotcore.hardware.DigitalChannel com.qualcomm.robotcore.hardware.DistanceSensor
com.qualcomm.robotcore.hardware.Gamepad com.qualcomm.robotcore.hardware.HardwareMap com.qualcomm.robotcore.hardware.IMU
com.qualcomm.robotcore.hardware.LED com.qualcomm.robotcore.hardware.NormalizedColorSensor
com.qualcomm.robotcore.hardware.NormalizedRGBA com.qualcomm.robotcore.hardware.PIDFCoefficients
com.qualcomm.robotcore.hardware.Servo com.qualcomm.robotcore.hardware.TouchSensor com.qualcomm.robotcore.hardware.VoltageSensor
com.qualcomm.robotcore.util.ElapsedTime com.qualcomm.robotcore.util.Range com.qualcomm.hardware.lynx.LynxModule
com.qualcomm.hardware.rev.RevHubOrientationOnRobot com.qualcomm.hardware.rev.RevColorSensorV3
com.qualcomm.hardware.rev.RevBlinkinLedDriver com.qualcomm.hardware.rev.Rev2mDistanceSensor
com.qualcomm.hardware.dfrobot.HuskyLens com.qualcomm.hardware.gobilda.GoBildaPinpointDriver
com.qualcomm.hardware.limelightvision.LLResult com.qualcomm.hardware.limelightvision.Limelight3A
com.qualcomm.hardware.sparkfun.SparkFunOTOS com.qualcomm.hardware.digitalchickenlabs.OctoQuad
org.firstinspires.ftc.robotcore.external.Telemetry
org.firstinspires.ftc.robotcore.external.hardware.camera.WebcamName
org.firstinspires.ftc.robotcore.external.navigation.AngleUnit org.firstinspires.ftc.robotcore.external.navigation.CurrentUnit
org.firstinspires.ftc.robotcore.external.navigation.DistanceUnit org.firstinspires.ftc.robotcore.external.navigation.Pose2D
org.firstinspires.ftc.robotcore.external.navigation.Pose3D org.firstinspires.ftc.robotcore.external.navigation.YawPitchRollAngles
org.firstinspires.ftc.vision.VisionPortal org.firstinspires.ftc.vision.apriltag.AprilTagDetection
org.firstinspires.ftc.vision.apriltag.AprilTagProcessor
java.util.function.DoubleUnaryOperator java.util.function.IntUnaryOperator java.util.function.LongUnaryOperator
java.util.function.UnaryOperator java.util.ArrayList java.util.List java.util.Locale java.util.Map java.util.HashMap java.util.Arrays java.util.Collections java.util.Random
java.util.Set java.util.HashSet java.util.Scanner
""".split()}
