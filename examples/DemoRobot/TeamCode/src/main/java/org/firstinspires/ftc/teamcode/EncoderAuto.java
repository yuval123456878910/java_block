package org.firstinspires.ftc.teamcode;

import com.qualcomm.robotcore.eventloop.opmode.Autonomous;
import com.qualcomm.robotcore.eventloop.opmode.LinearOpMode;
import com.qualcomm.robotcore.hardware.DcMotor;

@Autonomous(name = "Encoder Auto", group = "Demo")
public class EncoderAuto extends LinearOpMode {

    static final double TICKS_PER_CM = 537.7 / (10.4 * Math.PI);

    private DcMotor left;
    private DcMotor right;

    @Override
    public void runOpMode() {
        left = hardwareMap.get(DcMotor.class, "front_left");
        right = hardwareMap.get(DcMotor.class, "front_right");
        left.setDirection(DcMotor.Direction.REVERSE);
        waitForStart();

        for (int i = 0; i < 4; i++) {
            driveCm(60, 0.5);
            sleep(250);
        }
    }

    /** Drives straight; negative distances go backwards. */
    private void driveCm(double cm, double power) {
        int ticks = (int) (cm * TICKS_PER_CM);
        for (DcMotor motor : new DcMotor[] {left, right}) {
            motor.setMode(DcMotor.RunMode.STOP_AND_RESET_ENCODER);
            motor.setTargetPosition(ticks);
            motor.setMode(DcMotor.RunMode.RUN_TO_POSITION);
            motor.setPower(power);
        }
        while (opModeIsActive() && left.isBusy() && right.isBusy()) {
            telemetry.addData("Position", "%d of %d", left.getCurrentPosition(), ticks);
            telemetry.update();
        }
        left.setPower(0);
        right.setPower(0);
    }
}
