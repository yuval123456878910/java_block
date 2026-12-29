package org.firstinspires.ftc.teamcode;

import com.qualcomm.robotcore.eventloop.opmode.LinearOpMode;
import com.qualcomm.robotcore.eventloop.opmode.TeleOp;
import com.qualcomm.robotcore.hardware.DcMotor;
import com.qualcomm.robotcore.hardware.Servo;
import com.qualcomm.robotcore.util.ElapsedTime;

@TeleOp(name = "Mecanum TeleOp", group = "Demo")
public class MecanumTeleOp extends LinearOpMode {

    private final ElapsedTime runtime = new ElapsedTime();
    private DcMotor frontLeft, frontRight, backLeft, backRight;
    private DcMotor lift;
    private Servo claw;

    @Override
    public void runOpMode() {
        frontLeft = hardwareMap.get(DcMotor.class, "front_left");
        frontRight = hardwareMap.get(DcMotor.class, "front_right");
        backLeft = hardwareMap.get(DcMotor.class, "back_left");
        backRight = hardwareMap.get(DcMotor.class, "back_right");
        lift = hardwareMap.get(DcMotor.class, "lift");
        claw = hardwareMap.get(Servo.class, "claw");

        // The left side is mounted mirrored
        frontLeft.setDirection(DcMotor.Direction.REVERSE);
        backLeft.setDirection(DcMotor.Direction.REVERSE);
        lift.setZeroPowerBehavior(DcMotor.ZeroPowerBehavior.BRAKE);

        waitForStart();
        runtime.reset();

        while (opModeIsActive()) {
            double drive = -gamepad1.left_stick_y;  // up is negative
            double strafe = gamepad1.left_stick_x;
            double turn = gamepad1.right_stick_x;
            double max = Math.max(Math.abs(drive) + Math.abs(strafe) + Math.abs(turn), 1.0);

            frontLeft.setPower((drive + strafe + turn) / max);
            frontRight.setPower((drive - strafe - turn) / max);
            backLeft.setPower((drive - strafe + turn) / max);
            backRight.setPower((drive + strafe - turn) / max);

            if (gamepad1.right_bumper) {
                claw.setPosition(0.8);
            } else if (gamepad1.left_bumper) {
                claw.setPosition(0.2);
            }
            moveLift(gamepad1.right_trigger - gamepad1.left_trigger);

            telemetry.addData("Run time", runtime.seconds());
            telemetry.update();
        }
    }

    private void moveLift(double power) {
        lift.setPower(power);
    }
}
