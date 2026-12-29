"""Robot configuration files (the XML the Robot Controller app reads).

Tags, attributes and port numbers follow the FTC SDK's WriteXMLFileHandler and
@DeviceProperties annotations.  Elements we do not know are kept untouched.
"""

import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape, quoteattr

# group -> (label, attribute naming the connector, number of connectors)
GROUPS = {
    "motor": ("Motors", "port", 4),
    "servo": ("Servos", "port", 6),
    "digital": ("Digital Devices", "port", 8),
    "analog": ("Analog Inputs", "port", 4),
    "i2c": ("I2C Devices", "bus", 4),
}

# tag -> (label, group, Java type)
DEVICES = {
    "goBILDA5202SeriesMotor": ("goBILDA 5202/3/4 series", "motor", "DcMotor"),
    "goBILDA5201SeriesMotor": ("goBILDA 5201 series", "motor", "DcMotor"),
    "RevRoboticsUltraplanetaryHDHexMotor": ("REV UltraPlanetary HD Hex", "motor", "DcMotor"),
    "RevRobotics20HDHexMotor": ("REV 20:1 HD Hex", "motor", "DcMotor"),
    "RevRobotics40HDHexMotor": ("REV 40:1 HD Hex", "motor", "DcMotor"),
    "RevRoboticsCoreHexMotor": ("REV Core Hex", "motor", "DcMotor"),
    "NeveRest3.7v1Gearmotor": ("NeveRest 3.7 v1", "motor", "DcMotor"),
    "NeveRest20Gearmotor": ("NeveRest 20", "motor", "DcMotor"),
    "NeveRest40Gearmotor": ("NeveRest 40", "motor", "DcMotor"),
    "NeveRest60Gearmotor": ("NeveRest 60", "motor", "DcMotor"),
    "StudicaMaverick": ("Studica Maverick", "motor", "DcMotor"),
    "TetrixMotor": ("Tetrix", "motor", "DcMotor"),
    "Matrix12vMotor": ("Matrix 12v", "motor", "DcMotor"),
    "Motor": ("Unspecified motor", "motor", "DcMotor"),
    "Servo": ("Servo", "servo", "Servo"),
    "ContinuousRotationServo": ("Continuous rotation servo", "servo", "CRServo"),
    "RevSPARKMini": ("REV SPARKmini controller", "servo", "DcMotorSimple"),
    "RevBlinkinLedDriver": ("REV Blinkin LED driver", "servo", "RevBlinkinLedDriver"),
    "DigitalDevice": ("Digital device", "digital", "DigitalChannel"),
    "RevTouchSensor": ("REV touch sensor", "digital", "TouchSensor"),
    "Led": ("LED", "digital", "LED"),
    "AnalogInput": ("Analog input", "analog", "AnalogInput"),
    "ModernRoboticsAnalogTouchSensor": ("MR analog touch sensor", "analog", "TouchSensor"),
    "OpticalDistanceSensor": ("MR optical distance sensor", "analog", "OpticalDistanceSensor"),
    "ControlHubImuBHI260AP": ("REV internal IMU (BHI260AP)", "i2c", "IMU"),
    "LynxEmbeddedIMU": ("REV internal IMU (BNO055)", "i2c", "IMU"),
    "RevExternalImu": ("REV 9-axis IMU", "i2c", "IMU"),
    "AdafruitBNO055IMU": ("Adafruit BNO055 IMU", "i2c", "IMU"),
    "goBILDAPinpoint": ("goBILDA Pinpoint odometry", "i2c", "GoBildaPinpointDriver"),
    "SparkFunOTOS": ("SparkFun OTOS", "i2c", "SparkFunOTOS"),
    "OctoQuadFTC": ("OctoQuad", "i2c", "OctoQuad"),
    "RevColorSensorV3": ("REV color sensor V3", "i2c", "ColorSensor"),
    "LynxColorSensor": ("REV color/range sensor (V1/V2)", "i2c", "ColorSensor"),
    "ColorSensor": ("MR color sensor", "i2c", "ColorSensor"),
    "REV_VL53L0X_RANGE_SENSOR": ("REV 2m distance sensor", "i2c", "DistanceSensor"),
    "HuskyLens": ("HuskyLens", "i2c", "HuskyLens"),
    "KauaiLabsNavxMicro": ("navX-Micro", "i2c", "NavxMicroNavigationSensor"),
    "Webcam": ("Webcam", "usb", "WebcamName"),
    "EthernetDevice": ("Limelight 3A", "usb", "Limelight3A"),
}


class ConfigError(ValueError):
    pass


def node(tag, attrs, *kids):
    return dict(tag=tag, attrs=attrs, kids=list(kids))


def default():
    return node("Robot", {"type": "FirstInspires-FTC"},
                node("LynxUsbDevice", {"name": "Control Hub Portal", "serialNumber": "(embedded)", "parentModuleAddress": "173"},
                     node("LynxModule", {"name": "Control Hub", "port": "173"},
                          node("ControlHubImuBHI260AP", {"name": "imu", "port": "0", "bus": "0"}))))


def loads(text):
    try:
        root = ET.fromstring(text.encode(), ET.XMLParser(target=ET.TreeBuilder(insert_comments=True)))
    except ET.ParseError as e:
        raise ConfigError(f"This is not valid XML: {e}") from None

    def conv(e):
        if e.tag is ET.Comment:
            return dict(comment=e.text or "")
        return node(e.tag, dict(e.attrib), *map(conv, e))

    if root.tag != "Robot":
        raise ConfigError("This is not a robot configuration (no <Robot> element).")
    return conv(root)


def dumps(tree):
    out = ["<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>"]

    def go(n, pad):
        if "comment" in n:
            out.append(f"{pad}<!--{n['comment']}-->")
            return
        attrs = "".join(f" {k}={quoteattr(str(v))}" for k, v in n["attrs"].items())
        if n["kids"]:
            out.append(f"{pad}<{escape(n['tag'])}{attrs}>")
            for k in n["kids"]:
                go(k, pad + "    ")
            out.append(f"{pad}</{n['tag']}>")
        else:
            out.append(f"{pad}<{n['tag']}{attrs} />")

    go(tree, "")
    text = "\n".join(out) + "\n"
    loads(text)   # never write a file the robot could not read
    return text


def devices(tree):
    """Every named device a program can ask the hardwareMap for."""
    out = []

    def go(n):
        for k in n.get("kids", ()):
            if k.get("tag") in DEVICES:
                out.append(dict(tag=k["tag"], name=k["attrs"].get("name", ""), type=DEVICES[k["tag"]][2]))
            elif "tag" in k and not k["kids"] and k["tag"] not in ("LynxModule", "ServoHub", "LynxUsbDevice"):
                out.append(dict(tag=k["tag"], name=k["attrs"].get("name", ""), type=""))
            go(k)

    go(tree)
    return out


def problems(tree):
    out, seen = [], set()
    for d in devices(tree):
        if not d["name"].strip():
            out.append(f"A {DEVICES.get(d['tag'], (d['tag'],))[0]} has no name.")
        elif d["name"] in seen:
            out.append(f"The name “{d['name']}” is used more than once.")
        elif d["name"] != d["name"].strip():
            out.append(f"The name “{d['name']}” starts or ends with a space.")
        seen.add(d["name"])
    for k in tree["kids"]:
        if k.get("tag") == "Webcam" and not k["attrs"].get("serialNumber", "").strip():
            out.append(f"Webcam “{k['attrs'].get('name')}” needs its serial number (the robot shows it when you scan for devices).")

    def go(n):
        used = {}
        for k in n.get("kids", ()):
            info = DEVICES.get(k.get("tag"))
            if info and info[1] in GROUPS:
                label, attr, count = GROUPS[info[1]]
                try:
                    p = int(k["attrs"].get(attr, k["attrs"].get("port", "")))
                except ValueError:
                    p = -1
                who = f"{n['attrs'].get('name', n['tag'])}: {k['attrs'].get('name') or info[0]}"
                if not 0 <= p < count:
                    out.append(f"{who} needs a {attr} from 0 to {count - 1}.")
                elif info[1] != "i2c" and (info[1], p) in used:
                    out.append(f"{who} shares {label.lower()} {attr} {p} with {used[info[1], p]}.")
                used.setdefault((info[1], p), k["attrs"].get("name", ""))
            go(k)

    go(tree)
    return out
