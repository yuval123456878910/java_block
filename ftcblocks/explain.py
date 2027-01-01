"""What every block does, in simple words, with a small example. Works without AI and without the internet."""

import re

from . import convert

# type: (what it does, an example as in specs.PALETTE, what to remember or None)
BLOCKS = {
    # ---- OpMode
    "ftc_teleop": ("Puts the program below in the TeleOp list of the Driver Station. TeleOp is the part of the match where drivers use the gamepads.",
                   '@m @TeleOp(name = "Drive", group = "Robot")\npublic class Drive extends LinearOpMode {\n}', "The name is what you see on the Driver Station. The group only puts programs next to each other."),
    "ftc_teleop_name": ("Puts the program below in the TeleOp list of the Driver Station, with this name.", '@m @TeleOp(name = "Drive")\npublic class Drive extends LinearOpMode {\n}', None),
    "ftc_teleop_plain": ("Puts the program below in the TeleOp list of the Driver Station. The name of the class is its name there.", "@m @TeleOp\npublic class Drive extends LinearOpMode {\n}", None),
    "ftc_auto": ("Puts the program below in the Autonomous list of the Driver Station. In Autonomous the robot drives by itself, without gamepads.",
                 '@m @Autonomous(name = "Park", group = "Robot")\npublic class Park extends LinearOpMode {\n}', None),
    "ftc_auto_pre": ("An Autonomous that also chooses a TeleOp, so that it is ready when the Autonomous is over.",
                     '@m @Autonomous(name = "Park", preselectTeleOp = "Drive")\npublic class Park extends LinearOpMode {\n}', "The TeleOp name must be exactly the one in the list of the Driver Station."),
    "ftc_auto_name": ("Puts the program below in the Autonomous list of the Driver Station, with this name.", '@m @Autonomous(name = "Park")\npublic class Park extends LinearOpMode {\n}', None),
    "ftc_auto_plain": ("Puts the program below in the Autonomous list of the Driver Station. The name of the class is its name there.", "@m @Autonomous\npublic class Park extends LinearOpMode {\n}", None),
    "ftc_disabled": ("Hides the program below from the Driver Station. The code stays, but nobody can start it.", "@m @Disabled\npublic class OldDrive extends LinearOpMode {\n}", "Delete this block to see the program again."),
    "ftc_wait": ("Waits here until somebody presses START. What comes before it happens when you press INIT.", 'telemetry.addData("Status", "Ready");\ntelemetry.update();\nwaitForStart();',
                 "Do not move the robot before this block: the match has not started yet."),
    "ftc_active": ("Yes while the program runs, no after somebody pressed STOP.", "while (opModeIsActive()) {\n    leftDrive.setPower(-gamepad1.left_stick_y);\n}", "Use it in every long loop. Without it the loop goes on after STOP, and the robot app stops with an error."),
    "ftc_ininit": ("Yes between INIT and START.", 'while (opModeInInit()) {\n    telemetry.addData("Touch", touch.isPressed());\n    telemetry.update();\n}', "Good for showing sensors while you wait for the match."),
    "ftc_started": ("Yes after somebody pressed START.", "while (!isStarted()) {\n    idle();\n}", None),
    "ftc_stopreq": ("Yes after somebody pressed STOP.", "if (isStopRequested()) return;", None),
    "ftc_sleep": ("Waits this long before the next block. 1000 milliseconds are one second.", "leftDrive.setPower(0.5);\nsleep(1000);\nleftDrive.setPower(0);",
                  "Everything else waits too, also the gamepads. Motors keep their last power. In a TeleOp, a timer is better."),
    "ftc_idle": ("Gives other parts of the robot app a moment. Put it in a loop that only waits.", "while (opModeIsActive() && leftDrive.isBusy()) {\n    idle();\n}", None),
    "ftc_stop": ("Ends this program, as if somebody pressed STOP.", "if (gamepad1.back) {\n    requestOpModeStop();\n}", None),
    "ftc_runtime": ("How many seconds the program has been going.", 'telemetry.addData("Time", getRuntime());', "It counts from INIT, not from START. Use “reset run time” after “wait for start” to count from START."),
    "ftc_reset_runtime": ("Makes the run time start at 0 again.", "waitForStart();\nresetRuntime();", None),
    # ---- Gamepad
    "ftc_stick": ("How far a stick of the gamepad is pushed: a number from -1 to 1, and 0 in the middle.", "leftDrive.setPower(-gamepad1.left_stick_y);",
                  "Pushing a stick up gives a negative number. That is why there is often a minus in front of it."),
    "ftc_trigger": ("How far a trigger of the gamepad is pressed: 0 is not at all, 1 is all the way.", "intake.setPower(gamepad1.right_trigger);", None),
    "ftc_button": ("Yes as long as this button is held down.", "if (gamepad1.a) {\n    claw.setPosition(1);\n}", "A loop goes round many times while you hold it. For something that must happen once, use “was pressed”."),
    "ftc_edge": ("Yes one time for each press (or each release), however long you hold the button.", "if (gamepad1.aWasPressed()) {\n    count++;\n}", "Good for turning things on and off."),
    "ftc_rumble": ("Makes the gamepad shake, so that the driver feels that something happened.", "gamepad1.rumble(250);", None),
    "ftc_pad_led": ("Changes the colour of the light on a PlayStation gamepad. Each colour goes from 0 to 1.", "gamepad1.setLedColor(1.0, 0.0, 0.0, 1000);", None),
    "ftc_pad_copy": ("Keeps what the gamepad is like now, to compare it with later.", "previousGamepad1.copy(gamepad1);", None),
    # ---- Hardware Map
    "ftc_hw_set": ("Connects a name in your code to a real device on the robot.", 'leftDrive = hardwareMap.get(DcMotor.class, "left_drive");',
                   "The name on the right must be exactly the one in the robot configuration, also the capital letters. Do this before “wait for start”."),
    "ftc_hw_get": ("Finds a device of the robot by its name in the robot configuration.", '@m private DcMotor arm = hardwareMap.get(DcMotor.class, "arm");', "It works only after INIT was pressed. In a real program, do this in runOpMode or init."),
    "ftc_hw_map": ("Finds a device of the robot by its name in the robot configuration. A shorter way to write it.", 'leftDrive = hardwareMap.dcMotor.get("left_drive");', None),
    # ---- Motors
    "ftc_set_power": ("Turns a motor. 1 is full speed one way, -1 full speed the other way, and 0 stops it.", "leftDrive.setPower(0.5);", "The motor keeps this power until you give it another one, so do not forget to set it to 0."),
    "ftc_get_power": ("The power that the motor has now, from -1 to 1.", 'telemetry.addData("Power", leftDrive.getPower());', None),
    "ftc_motor_dir": ("Chooses which way the motor turns with a positive power.", "leftDrive.setDirection(DcMotor.Direction.REVERSE);", "The motors on the two sides of a robot face opposite ways, so one side is usually reversed."),
    "ftc_motor_mode": ("Chooses how the motor uses its encoder, the part that counts how far it turned.",
                       "leftDrive.setMode(DcMotor.RunMode.STOP_AND_RESET_ENCODER);\nleftDrive.setMode(DcMotor.RunMode.RUN_USING_ENCODER);", "The encoder cable must be connected, except for “run without encoder”."),
    "ftc_motor_zero": ("Chooses what the motor does when its power is 0.", "arm.setZeroPowerBehavior(DcMotor.ZeroPowerBehavior.BRAKE);", None),
    "ftc_motor_target": ("Says where the motor has to go, in encoder ticks.", "arm.setTargetPosition(1000);\narm.setMode(DcMotor.RunMode.RUN_TO_POSITION);\narm.setPower(0.5);",
                         "It does not move yet. After this, set the mode to “run to position”, and then the power."),
    "ftc_motor_tol": ("How many ticks away from the target is close enough.", "arm.setTargetPositionTolerance(10);", "The variable has to be a DcMotorEx."),
    "ftc_motor_pos": ("How far the motor turned, counted by its encoder in ticks.", 'telemetry.addData("Arm", arm.getCurrentPosition());', "How many ticks make one turn depends on the motor. Its web page says it."),
    "ftc_motor_get_target": ("The place where the motor has to go, in ticks.", 'telemetry.addData("Target", arm.getTargetPosition());', None),
    "ftc_motor_busy": ("Yes while the motor is still on its way to its target.", "while (opModeIsActive() && arm.isBusy()) {\n    idle();\n}", "Only for a motor in the mode “run to position”."),
    "ftc_motor_setvel": ("Turns a motor at a speed in encoder ticks per second. The motor corrects itself, also when the battery gets weaker.", "shooter.setVelocity(1500);", "The variable has to be a DcMotorEx, and the encoder cable must be connected."),
    "ftc_motor_getvel": ("How fast the motor turns now, in encoder ticks per second.", 'telemetry.addData("Speed", shooter.getVelocity());', "The variable has to be a DcMotorEx."),
    "ftc_motor_current": ("How much electricity the motor uses. A high number often means that it is stuck.", "if (arm.getCurrent(CurrentUnit.AMPS) > 5) {\n    arm.setPower(0);\n}", "The variable has to be a DcMotorEx."),
    # ---- Servos
    "ftc_servo_set": ("Moves a servo to a place and holds it there. 0 is one end and 1 is the other.", "claw.setPosition(0.5);", "Try small steps first: a servo that cannot reach its place keeps pushing, and can break."),
    "ftc_servo_get": ("The place where the servo was told to go last.", 'telemetry.addData("Claw", claw.getPosition());', "It is not measured. If something holds the servo back, you do not see it here."),
    "ftc_servo_dir": ("Chooses which end of the servo is 0 and which one is 1.", "claw.setDirection(Servo.Direction.REVERSE);", None),
    "ftc_servo_range": ("Makes the servo use only a part of its way. After this, 0 and 1 mean the ends of that part.", "claw.scaleRange(0.2, 0.8);", "Good for keeping a claw from pushing against its own parts."),
    # ---- Sensors
    "ftc_color": ("How much of one colour the sensor sees.", "if (colorSensor.red() > colorSensor.blue()) {\n    gamepad1.rumble(250);\n}", "The numbers depend on the light and the distance. Compare colours with each other instead of with a fixed number."),
    "ftc_color_norm": ("All colours that the sensor sees, each as a number from 0 to 1.", "NormalizedRGBA colors = colorSensor.getNormalizedColors();", None),
    "ftc_color_gain": ("Makes the colour sensor more sensitive. A higher number gives higher colours.", "colorSensor.setGain(2);", "Raise it if the colours are all close to 0."),
    "ftc_distance": ("How far away the thing in front of the sensor is.", "if (distanceSensor.getDistance(DistanceUnit.CM) < 10) {\n    leftDrive.setPower(0);\n}", "If there is nothing near, it gives a very big number."),
    "ftc_touch": ("Yes while the touch sensor is pressed.", "if (touch.isPressed()) {\n    arm.setPower(0);\n}", None),
    "ftc_digital": ("Whether a digital sensor is on or off now.", "if (!limitSwitch.getState()) {\n    arm.setPower(0);\n}", "Many switches are the other way round: they say false when they are pressed."),
    "ftc_digital_mode": ("Says whether a digital port reads something or switches something.", "limitSwitch.setMode(DigitalChannel.Mode.INPUT);", None),
    "ftc_voltage": ("The voltage that a sensor gives. For a sensor that measures an angle, it changes with the angle.", 'telemetry.addData("Voltage", potentiometer.getVoltage());', None),
    # ---- IMU and odometry
    "ftc_imu_init": ("Starts the IMU, which measures how the robot is turned. It has to know how the hub sits on the robot.",
                     "imu.initialize(new IMU.Parameters(new RevHubOrientationOnRobot(RevHubOrientationOnRobot.LogoFacingDirection.UP, RevHubOrientationOnRobot.UsbFacingDirection.FORWARD)));",
                     "Look at the real hub: where do the REV logo and the USB ports point? If this is wrong, the angles are wrong."),
    "ftc_imu_reset": ("Makes the way that the robot faces now 0 degrees.", "imu.resetYaw();", None),
    "ftc_imu_angle": ("How the robot is turned.", "double heading = imu.getRobotYawPitchRollAngles().getYaw(AngleUnit.DEGREES);", "Turning left makes yaw bigger. It goes from -180 to 180 degrees, so after 180 comes -180."),
    "ftc_imu_vel": ("How fast the robot is turning now.", 'telemetry.addData("Turning", imu.getRobotAngularVelocity(AngleUnit.DEGREES).zRotationRate);', None),
    "ftc_pin_update": ("Reads the goBILDA Pinpoint, which measures where the robot is.", "pinpoint.update();\nPose2D pose = pinpoint.getPosition();", "Do this once each time the loop goes round. Without it, the position stays the same."),
    "ftc_pin_reset": ("Makes the place where the robot stands now the start (0, 0), and sets its angle to 0.", "pinpoint.resetPosAndIMU();", "The robot must stand still."),
    "ftc_pin_pos": ("Where the robot is, and which way it faces, at the last update.", "pinpoint.update();\nPose2D pose = pinpoint.getPosition();", None),
    # ---- Vision
    "ftc_tag_easy": ("Makes the part that finds AprilTags in the picture of a camera. AprilTags are the black and white squares on the field.", "aprilTag = AprilTagProcessor.easyCreateWithDefaults();", "It needs a vision portal, which gives it the pictures."),
    "ftc_portal_easy": ("Starts a camera and gives its pictures to a processor, such as the one that finds AprilTags.", 'visionPortal = VisionPortal.easyCreateWithDefaults(hardwareMap.get(WebcamName.class, "Webcam 1"), aprilTag);', None),
    "ftc_tag_list": ("A list of all AprilTags that the camera sees now. It is empty if there are none.", 'telemetry.addData("Tags", aprilTag.getDetections().size());', None),
    "ftc_portal_stream": ("Stops the pictures of the camera, starts them again, or ends the camera.", "visionPortal.stopStreaming();", "Stopping the pictures leaves more time for the rest of your code."),
    "ftc_ll_pipe": ("Chooses what the Limelight looks for. You make the pipelines on the web page of the Limelight.", "limelight.pipelineSwitch(0);", None),
    "ftc_ll_start": ("Starts reading from the Limelight.", "limelight.pipelineSwitch(0);\nlimelight.start();", "Without it there are never any results."),
    "ftc_ll_result": ("What the Limelight saw last.", "LLResult result = limelight.getLatestResult();", "Check that it is there and valid before you use it: result != null && result.isValid()."),
    # ---- Telemetry
    "ftc_tel_data": ("Writes a name and a value, to show on the Driver Station.", 'telemetry.addData("Power", leftDrive.getPower());\ntelemetry.update();', "You see nothing until “telemetry update”."),
    "ftc_tel_fmt": ("Writes a name and a value, and says how the value should look. %.2f is a number with two places after the point.", 'telemetry.addData("Power", "%.2f", leftDrive.getPower());', "%d is for whole numbers and %s for text. The wrong one stops the program with an error."),
    "ftc_tel_fmt2": ("Writes a name and two values in one line. Each % in the text is the place of one value.", 'telemetry.addData("Motors", "left (%.2f), right (%.2f)", leftDrive.getPower(), rightDrive.getPower());', "%.2f is for numbers with a point, %d for whole numbers. The wrong one stops the program with an error."),
    "ftc_tel_line": ("Writes a line of text, to show on the Driver Station.", 'telemetry.addLine("Ready to drive");\ntelemetry.update();', None),
    "ftc_tel_update": ("Sends everything you added to the Driver Station.", 'telemetry.addData("Status", "Running");\ntelemetry.update();', "The old lines go away with each update, so add all lines again before it. Use it once in a loop, at the end."),
    # ---- Timer
    "ftc_timer_new": ("Makes a timer. It starts to count at once.", "@m private ElapsedTime runtime = new ElapsedTime();", None),
    "ftc_timer_reset": ("Makes the timer start at 0 again.", "runtime.reset();", None),
    "ftc_timer_get": ("How long it is since the timer was made or reset.", "if (runtime.seconds() > 2) {\n    leftDrive.setPower(0);\n}", "Unlike sleep, a timer does not stop the rest of your code."),
    # ---- Rules
    "rule_ensure": ("Checks every value that this function returns. If one breaks the rule, the program stops with a message.", None, "Put it at the top of the function."),
    "rule_result": ("Stands for the value that the function returns, in an “ensure” block.", None, None),
    "rule_allow": ("If this is true, the function ends here with the answer true. If not, the next block runs.", "@m private boolean isAllowed() {\n    if (gamepad1.a) return true;\n    return false;\n}", None),
    "rule_refuse": ("If this is true, the function ends here with the answer false. If not, the next block runs.", "@m private boolean isAllowed() {\n    if (gamepad1.b) return false;\n    return true;\n}", None),
    "rule_return": ("If the condition is true, the function ends here with this value. If not, the next block runs.", "@m private double limit(double power) {\n    if (power > 1) return 1;\n    return power;\n}", None),
    "rule_continue": ("The rest of the function runs only if this is true.", "if (!(opModeIsActive())) return;", None),
    "rule_leave": ("If this is true, the function ends here.", "if (isStopRequested()) return;", None),
    # ---- Classes
    "java_file": ("The whole file. Everything inside it is your code.", None, "Blocks that are not inside it are not part of your program."),
    "java_package": ("Says in which folder this file is.", None, "It must match the real folder. The app takes care of that when it makes a file."),
    "java_import": ("Lets this file use a class from somewhere else, such as DcMotor.", "@m import com.qualcomm.robotcore.hardware.DcMotor;", "The app adds the ones that your blocks need."),
    "java_class": ("A class holds variables and functions that belong together. Each program of a robot is a class.", "@m public class Claw {\n    private Servo servo;\n\n    public void open() {\n        servo.setPosition(1);\n    }\n}",
                   "“extends LinearOpMode” makes it a program for the robot. The main class of a file has the name of the file."),
    "java_enum_values": ("The names that a variable of this kind can be.", "@m public enum State {\n    IDLE, RUNNING;\n}", None),
    "java_annotation": ("A note for Java or the robot app about the thing below it.", '@m @SuppressWarnings("unused")\nprivate int spare;', None),
    "java_static": ("Runs once, when the class is used for the first time.", '@m static {\n    System.out.println("Hello");\n}', None),
    # ---- Methods
    "java_method": ("Makes a function: blocks with a name, which you can use again and again.", "@m private void openClaw() {\n    claw.setPosition(1);\n}",
                    "The word before the name says what it gives back; void is nothing. A function runs only when a “call” block uses it."),
    "java_method_decl": ("Says that a function with this name exists, but not what it does. Another class fills it in.", "@m public abstract class Part {\n    public abstract void stop();\n}", None),
    "java_constructor": ("Runs when somebody makes a new thing of this class. It gets it ready.", '@m public class Claw {\n    private Servo servo;\n\n    public Claw(HardwareMap map) {\n        servo = map.get(Servo.class, "claw");\n    }\n}', "It has the same name as the class."),
    "java_return": ("Ends the function here, and gives a value back if there is one.", "@m private double half(double x) {\n    return x / 2;\n}", "Blocks after it in the same place never run."),
    "java_call": ("Runs a function and uses the value that it gives back.", "double power = half(gamepad1.left_trigger);", None),
    "java_call_stmt": ("Runs a function. When it is done, the next block goes on.", "openClaw();", None),
    "java_override": ("Says that the function below takes the place of one that the class has already, such as runOpMode.", "@m @Override\npublic void runOpMode() {\n}", "Java then warns you if you spell its name wrong."),
    "java_lambda": ("A small function without a name, which gives back one value.", "DoubleUnaryOperator half = x -> x / 2;", None),
    "java_lambda_block": ("A small function without a name, with blocks in it.", "Runnable open = () -> {\n    claw.setPosition(1);\n};", None),
    # ---- Variables
    "java_var": ("Makes a variable: a name that remembers a value.", "double power = 0.5;", "double is a number with a point, int a whole number, boolean is true or false, and String is text. A variable made inside { } exists only there."),
    "java_vars": ("Makes several variables of the same kind at once.", "int x = 0, y = 0;", None),
    "java_set": ("Changes the value of a variable.", "power = 0.5;", None),
    "java_set_ex": ("Changes a value inside something else, such as one place of an array.", "values[0] = 1;", None),
    "java_inc": ("Adds 1 to a variable, or takes 1 away.", "count++;", None),
    "java_name": ("The value of a variable.", "leftDrive.setPower(power);", None),
    # ---- Logic
    "java_if": ("Runs the blocks inside only if the condition is true. “else” is for when it is not.", "if (gamepad1.a) {\n    claw.setPosition(1);\n} else {\n    claw.setPosition(0);\n}", "It checks one time, when the program gets there. To keep checking, put it in a loop."),
    "java_ternary": ("Chooses one of two values: the first if the condition is true, else the second.", "double speed = gamepad1.right_bumper ? 0.3 : 1.0;", None),
    "java_compare": ("Compares two values. The answer is true or false.", "if (distance < 10) {\n    leftDrive.setPower(0);\n}", "For text, use “is the same as” (equals) instead of ==. Numbers with a point are almost never exactly the same, so use < or >."),
    "java_logic": ("Puts two conditions together.", "if (gamepad1.a && gamepad1.b) {\n    claw.setPosition(1);\n}", None),
    "java_not": ("Turns yes into no, and no into yes.", "if (!touch.isPressed()) {\n    arm.setPower(0.5);\n}", None),
    "java_bool": ("true means yes, and false means no.", "boolean isOpen = true;", None),
    "java_null": ("Means that there is nothing in the variable yet.", "@m private DcMotor leftDrive = null;", "Using a variable that is still null stops the program with a NullPointerException."),
    "java_instanceof": ("Checks what kind of thing something is.", "if (arm instanceof DcMotorEx) {\n    count++;\n}", None),
    "java_switch": ("Looks at one value, and goes to the case that has it.", "switch (state) {\n    case IDLE:\n        arm.setPower(0);\n        break;\n    default:\n        arm.setPower(0.5);\n        break;\n}", "Good for a robot that does things step by step."),
    "java_case": ("What to do when the switch has this value.", "switch (state) {\n    case IDLE:\n        arm.setPower(0);\n        break;\n}", "End it with “break”. Without it, the next case runs too. “default” is for all other values."),
    "java_arrow": ("What to do when the switch has this value. The short way to write a case, without “break”.", "switch (state) {\n    case IDLE -> arm.setPower(0);\n}", None),
    "java_try": ("Tries the blocks inside. If one fails with an error, “catch” runs instead of stopping the program.", "try {\n    count = Integer.parseInt(name);\n} catch (NumberFormatException e) {\n    count = 0;\n}", None),
    "java_check": ("For a test function. If this is not true, the test fails and the app says what came out instead.", "assert add(2, 3) == 5;",
                   "Right-click the function to run the test. On the robot this block does nothing."),
    "java_throw": ("Stops here with an error.", 'throw new IllegalStateException("The arm is not ready");', None),
    # ---- Loops
    "java_while": ("Repeats the blocks inside as long as the condition is true.", "while (opModeIsActive()) {\n    leftDrive.setPower(-gamepad1.left_stick_y);\n}", "On a robot, always have “OpMode is active?” in the condition. Then STOP ends the loop."),
    "java_do": ("Runs the blocks one time, and repeats them as long as the condition is true.", "do {\n    count++;\n} while (count < 10);", None),
    "java_for": ("Repeats the blocks inside. It has a start, a condition to go on, and something to do after each time.", "for (int i = 0; i < 10; i += 2) {\n    count += i;\n}", None),
    "java_count": ("Repeats the blocks inside and counts. The variable is 0, 1, 2… and never reaches the last number.", "for (int i = 0; i < 3; i++) {\n    gamepad1.rumble(250);\n    sleep(500);\n}", "From 0 up to 3 is three times: 0, 1 and 2."),
    "java_count_to": ("Repeats the blocks inside and counts. The last number is counted too.", "for (int i = 1; i <= 3; i++) {\n    count += i;\n}", None),
    "java_foreach": ("Does the blocks inside for each thing in a list, one after another.", 'for (AprilTagDetection detection : aprilTag.getDetections()) {\n    telemetry.addData("Tag", detection.id);\n}', None),
    "java_break": ("Leaves the loop or the switch at once.", "while (opModeIsActive()) {\n    if (touch.isPressed()) {\n        break;\n    }\n}", None),
    "java_continue": ("Skips the rest of this round, and goes on with the next round of the loop.", "for (int i = 0; i < 10; i++) {\n    if (i == 5) {\n        continue;\n    }\n    count += i;\n}", None),
    # ---- Math
    "java_number": ("A number.", "double power = 0.5;", "Write a point, not a comma: 0.5."),
    "java_math": ("Calculates with two values. With text, + puts the two together.", "double power = 0.5 * 2;", "Two whole numbers give a whole number: 1 / 2 is 0. Write 1.0 / 2 to get 0.5."),
    "java_unary": ("Changes the sign: 5 becomes -5, and -5 becomes 5.", "leftDrive.setPower(-power);", None),
    "java_cast": ("Changes a value into another type.", "int ticks = (int) distance;", "Changing to int cuts off everything after the point: 2.9 becomes 2."),
    "java_clip": ("Keeps a number between a smallest and a largest one. A number outside becomes the nearest of the two.", "leftDrive.setPower(Range.clip(power, -1.0, 1.0));", None),
    "java_math1": ("Calculates something with one number.", "double size = Math.abs(power);", "sin, cos and tan want radians, not degrees."),
    "java_math2": ("Calculates something with two numbers.", "double most = Math.max(leftPower, rightPower);", None),
    # ---- Text
    "java_string": ("Text. Java writes it between two quotation marks.", 'String name = "left_drive";', None),
    "java_text_format": ("Makes text out of a value, and says how it should look. %.2f is a number with two places after the point.", 'String text = String.format("%.2f", power);', "%d is for whole numbers and %s for text. The wrong one stops the program with an error."),
    # ---- Arrays and objects
    "java_index": ("One value out of an array. The first one has the number 0.", "double first = values[0];", "An array with 4 values has the places 0 to 3. Asking for place 4 stops the program with an error."),
    "java_field": ("A value that belongs to something.", "int id = tags.get(0).id;", None),
    "java_new": ("Makes a new thing of a class.", "Claw claw = new Claw(hardwareMap);", None),
    "java_anon": ("Makes a new thing, and says here what its functions do.", "Runnable open = new Runnable() {\n    public void run() {\n        claw.setPosition(1);\n    }\n};", None),
    "java_new_array": ("Makes an array: a row with room for this many values.", "double[] values = new double[4];", "The number of places cannot change later. A List can grow."),
    "java_array": ("An array with these values in it.", "double[] values = {1, 2, 3};", None),
    "java_array_new": ("Makes an array with these values in it.", "values = new double[] {1, 2, 3};", None),
    # ---- Comments and other Java
    "java_comment": ("A note for people. The robot does not read it.", "// Open the claw\nclaw.setPosition(1);", None),
    "java_comment_block": ("A longer note for people. The robot does not read it.", "/*\n * Drives with the left stick.\n */", None),
    "java_block": ("Keeps blocks together. Variables made in it exist only there.", "{\n    int x = 1;\n    count += x;\n}", None),
    "java_expr_stmt": ("Runs this piece of Java and does nothing with its value.", None, None),
    "java_raw": ("Java that has no block of its own. It works as it is.", "synchronized (this) {\n    count++;\n}", "Click it to change the Java."),
    "java_raw_expr": ("A value in Java that has no block of its own. It works as it is.", None, "Click it to change the Java."),
    # ---- Common functions
    "common_println": ("Writes a line to the log. In this app you see it in the Robot log.", 'System.out.println("Speed: " + power);', "It is not shown on the Driver Station. Use Telemetry for that."),
    "common_print": ("Writes to the log, and the next text goes on in the same line.", 'System.out.print("Hello ");', None),
    "common_concat": ("Puts two texts together.", 'String text = "Hello ".concat("robot");', "To put a text and a number together, use +."),
    "common_find": ("Where something is in a text or a list. The first place is 0.", 'int place = "robot".indexOf("bot");', "-1 means that it is not there."),
    "common_contains": ("Yes if the text or the list has this in it.", 'if (name.contains("left")) {\n    count++;\n}', None),
    "common_equals": ("Compares two texts.", 'if (team.equals("red")) {\n    count++;\n}', "Do not use == for text. It can say false for two texts that look the same."),
    "common_length": ("How many letters the text has. Spaces count too.", "int letters = name.length();", None),
    "common_empty": ("Yes if there is nothing in the text, list or map.", "if (items.isEmpty()) {\n    count = 0;\n}", None),
    "common_replace": ("The text, with one part changed into something else everywhere.", 'String text = name.replace("left", "right");', "The old text stays as it was. Put the new one in a variable."),
    "common_part": ("A piece of a text. The first letter is 0, and the last number is not part of it.", 'String part = "robot".substring(0, 3);', "This example gives “rob”."),
    "common_case": ("The text in capitals, in small letters, or without spaces around it.", "String text = name.toUpperCase();", "The old text stays as it was. Put the new one in a variable."),
    "common_split": ("Cuts a text into pieces. The answer is an array.", 'String[] parts = "a,b".split(",");', None),
    "common_to_text": ("Makes text out of a value.", "String text = String.valueOf(5);", None),
    "common_int": ("Makes a whole number out of a text.", 'int number = Integer.parseInt("12");', "If the text is not a whole number, the program stops with an error."),
    "common_double": ("Makes a number out of a text.", 'double number = Double.parseDouble("0.5");', "If the text is not a number, the program stops with an error."),
    "common_add": ("Puts something at the end of a list.", 'items.add("a");', None),
    "common_get": ("One thing out of a list, or the value that a map has for a name.", "String first = items.get(0);", "The first thing in a list is 0. Asking for a place that is not there stops the program with an error."),
    "common_set": ("Puts something else in one place of a list.", 'items.set(0, "b");', "The first place is 0."),
    "common_remove": ("Takes something out of a list or a map.", "items.remove(0);", "For a list, a whole number is the place, and anything else is the thing itself."),
    "common_clear": ("Takes everything out of a list or a map.", "items.clear();", None),
    "common_size": ("How many things are in a list or a map.", "int count = items.size();", None),
    "common_order": ("Changes the order of a list.", "Collections.sort(items);", None),
    "common_most": ("The largest or the smallest thing in a list.", "int best = Collections.max(numbers);", "The list may not be empty."),
    "common_put": ("Remembers a value for a name in a map. If the name was there already, it gets the new value.", 'scores.put("red", 10);', None),
    "common_has": ("Yes if the map has something for this name.", 'if (scores.containsKey("red")) {\n    count++;\n}', None),
    "common_random": ("A random number from 0 up to 1. It is never exactly 1.", "double x = Math.random();", None),
    "common_pick": ("A random whole number. It starts at 0 and never reaches the number you write.", "int dice = 1 + (int) (Math.random() * 6);", "With 6 it gives 0 to 5, so this example adds 1."),
    "common_now": ("The time of the clock in the computer or robot.", "long start = System.currentTimeMillis();", "Take an earlier time away from it to know how long something took."),
}

_DIRECTION = {"FORWARD": "A positive power or position goes the normal way.", "REVERSE": "Everything goes the other way round."}
_CHANGE = {"=": "= puts the new value in it.", "+=": "+= adds to what it has already.", "-=": "-= takes away from what it has.", "*=": "*= multiplies what it has.", "/=": "/= divides what it has."}
# (type, part of the block): {what is chosen: what that means}
CHOICES = {
    ("ftc_motor_mode", "MODE"): {
        "RUN_USING_ENCODER": "Run using encoder: the motor keeps its speed steady. The power is then a part of its top speed.",
        "RUN_WITHOUT_ENCODER": "Run without encoder: the motor just gets the power. You can still read the encoder.",
        "RUN_TO_POSITION": "Run to position: the motor goes to its target and stays there. Set the target first, or the program stops with an error.",
        "STOP_AND_RESET_ENCODER": "Stop and reset encoder: the motor stops and its position becomes 0. Choose another mode after it, or the motor does not turn."},
    ("ftc_motor_zero", "MODE"): {"BRAKE": "Brake: it holds back, and stops quickly.", "FLOAT": "Coast: it rolls on until it stops by itself."},
    ("ftc_motor_dir", "DIR"): _DIRECTION,
    ("ftc_servo_dir", "DIR"): _DIRECTION,
    ("ftc_digital_mode", "M"): {"INPUT": "Input reads a switch or a sensor.", "OUTPUT": "Output switches something, such as a light."},
    ("ftc_imu_angle", "M"): {"getYaw": "Yaw is turning left or right.", "getPitch": "Pitch is tipping to the front or the back.", "getRoll": "Roll is tipping to a side."},
    ("ftc_portal_stream", "M"): {"stopStreaming": "The camera stops, but can start again.", "resumeStreaming": "The camera goes on after it was stopped.", "close": "The camera is finished and cannot start again in this program."},
    ("java_compare", "OP"): {"==": "== asks if both are the same.", "!=": "!= asks if they are different.", "<": "< asks if the left one is smaller.", "<=": "<= asks if the left one is smaller or the same.",
                             ">": "> asks if the left one is bigger.", ">=": ">= asks if the left one is bigger or the same."},
    ("java_logic", "OP"): {"&&": "“and”: both have to be true.", "||": "“or”: one of them being true is enough."},
    ("java_math", "OP"): {"%": "Remainder is what is left after dividing: 7 % 3 is 1."},
    ("java_inc", "OP"): {"++": "++ adds 1.", "--": "-- takes 1 away."},
    ("java_set", "OP"): _CHANGE,
    ("java_set_ex", "OP"): _CHANGE,
    ("java_math1", "F"): {
        "abs": "Absolute value makes it positive: -3 becomes 3.", "sqrt": "The square root of 9 is 3.", "round": "Rounds to the nearest whole number: 2.6 becomes 3.", "floor": "Rounds down: 2.9 becomes 2.",
        "ceil": "Rounds up: 2.1 becomes 3.", "signum": "The sign is -1, 0 or 1: is it negative, zero or positive?", "toRadians": "Makes radians out of degrees.", "toDegrees": "Makes degrees out of radians.",
        "asin": "asin gives radians, not degrees.", "acos": "acos gives radians, not degrees.", "atan": "atan gives radians, not degrees."},
    ("java_math2", "F"): {"max": "Gives the larger one.", "min": "Gives the smaller one.", "pow": "Power: 2 and 3 give 2 × 2 × 2, which is 8.", "hypot": "The length of a line that goes this far to the side and this far up.",
                          "atan2": "The angle of a direction, in radians. The first number is y and the second is x."},
    ("common_order", "F"): {"sort": "Sorts from small to large, or from A to Z.", "reverse": "Turns the order around.", "shuffle": "Mixes the list."},
}


def explain(block, registry):
    """dict(what, choice, remember, java: of this block, example, blocks: of the example, own: it is a block of the team)"""
    type_ = block["type"]
    spec = next((s for s in registry.specs() if s["type"] == type_), None)
    if not spec:
        raise ValueError("unknown block")
    what, example, remember = BLOCKS.get(type_, ("", None, None))
    own = type_ not in BLOCKS
    if own:
        what = spec.get("tip") or "This is a block that your team made. It writes the Java below."
    fields = block.get("fields") or {}
    choice = [c[fields[name]] for (t, name), c in CHOICES.items() if t == type_ and fields.get(name) in c]
    try:
        java = convert.blocks_to_java(block, registry).strip()
    except Exception:   # a loose block may miss parts; the explanation is still good
        java = ""
    blocks = None
    if example:
        try:
            blocks = convert.snippet(example, registry)
        except (ValueError, IndexError, KeyError):
            pass
    return dict(what=what, choice=" ".join(choice), remember=remember, java=java, example=re.sub(r"^@[me] ", "", example) if example else None, blocks=blocks, own=own)
