"""Suggestions while typing Java: what comes after a dot, and names. Knows the project, and the usual classes of the FTC SDK and Java."""

import re

from . import convert, specs

# name(parameters):type. A name without brackets is a field; "static" starts the ones that belong to the class itself.
_MOTOR = "setDirection(direction); getDirection():DcMotorSimple.Direction; setPower(power); getPower():double"
API = {
    "DcMotorSimple": _MOTOR,
    "CRServo": _MOTOR,
    "DcMotor": _MOTOR + "; setMode(mode); getMode():DcMotor.RunMode; setTargetPosition(position); getTargetPosition():int; getCurrentPosition():int; isBusy():boolean; "
               "setZeroPowerBehavior(behavior); getZeroPowerBehavior():DcMotor.ZeroPowerBehavior; static RunMode:DcMotor.RunMode; static ZeroPowerBehavior:DcMotor.ZeroPowerBehavior; static Direction:DcMotorSimple.Direction",
    "DcMotorEx": "<DcMotor>; setVelocity(ticksPerSecond); getVelocity():double; setPIDFCoefficients(mode, coefficients); getPIDFCoefficients(mode):PIDFCoefficients; "
                 "setVelocityPIDFCoefficients(p, i, d, f); setPositionPIDFCoefficients(p); setTargetPositionTolerance(ticks); getCurrent(unit):double; isOverCurrent():boolean; "
                 "setCurrentAlert(current, unit); setMotorEnable(); setMotorDisable(); isMotorEnabled():boolean",
    "DcMotor.RunMode": "static RUN_WITHOUT_ENCODER; static RUN_USING_ENCODER; static RUN_TO_POSITION; static STOP_AND_RESET_ENCODER",
    "DcMotor.ZeroPowerBehavior": "static BRAKE; static FLOAT",
    "DcMotorSimple.Direction": "static FORWARD; static REVERSE",
    "Servo": "setPosition(position); getPosition():double; setDirection(direction); getDirection():Servo.Direction; scaleRange(min, max); static Direction:Servo.Direction",
    "Servo.Direction": "static FORWARD; static REVERSE",
    "Gamepad": "left_stick_x:float; left_stick_y:float; right_stick_x:float; right_stick_y:float; left_trigger:float; right_trigger:float; " +
               "; ".join(f"{x}:boolean" for x in "a b x y dpad_up dpad_down dpad_left dpad_right left_bumper right_bumper left_stick_button right_stick_button back start guide "
                                                 "cross circle square triangle share options touchpad ps".split()) +
               "; rumble(milliseconds); rumbleBlips(count); stopRumble(); isRumbling():boolean; " +
               "; ".join(f"{b}Was{e}():boolean" for b in "a b x y dpadUp dpadDown dpadLeft dpadRight leftBumper rightBumper".split() for e in ("Pressed", "Released")),
    "Telemetry": "addData(caption, value):Telemetry.Item; addLine(text):Telemetry.Line; update():boolean; clear(); clearAll(); speak(text); setAutoClear(on); setMsTransmissionInterval(ms); log():Telemetry.Log",
    "Telemetry.Log": "add(text); clear()",
    "HardwareMap": "get(type, name); getAll(type):List; tryGet(type, name); dcMotor:DeviceMapping; servo:DeviceMapping; crservo:DeviceMapping; touchSensor:DeviceMapping; "
                   "colorSensor:DeviceMapping; digitalChannel:DeviceMapping; analogInput:DeviceMapping; voltageSensor:DeviceMapping; appContext",
    "DeviceMapping": "get(name); contains(name):boolean; size():int",
    "ElapsedTime": "reset(); seconds():double; milliseconds():double; nanoseconds():long; startTime():double; time():double; static Resolution:ElapsedTime.Resolution",
    "ElapsedTime.Resolution": "static SECONDS; static MILLISECONDS",
    "IMU": "initialize(parameters):boolean; resetYaw(); getRobotYawPitchRollAngles():YawPitchRollAngles; getRobotAngularVelocity(unit); static Parameters",
    "YawPitchRollAngles": "getYaw():double; getYaw(unit):double; getPitch():double; getPitch(unit):double; getRoll():double; getRoll(unit):double",
    "TouchSensor": "isPressed():boolean; getValue():double",
    "DistanceSensor": "getDistance(unit):double",
    "ColorSensor": "red():int; green():int; blue():int; alpha():int; argb():int; enableLed(on)",
    "NormalizedColorSensor": "getNormalizedColors():NormalizedRGBA; setGain(gain); getGain():float",
    "RevColorSensorV3": "<ColorSensor>; <NormalizedColorSensor>; <DistanceSensor>",
    "Rev2mDistanceSensor": "<DistanceSensor>",
    "NormalizedRGBA": "red:float; green:float; blue:float; alpha:float; toColor():int",
    "DigitalChannel": "getState():boolean; setState(on); setMode(mode); getMode():DigitalChannel.Mode; static Mode:DigitalChannel.Mode",
    "DigitalChannel.Mode": "static INPUT; static OUTPUT",
    "AnalogInput": "getVoltage():double; getMaxVoltage():double",
    "VoltageSensor": "getVoltage():double",
    "AngleUnit": "static DEGREES; static RADIANS; static normalizeDegrees(degrees):double; static normalizeRadians(radians):double",
    "DistanceUnit": "static CM; static MM; static INCH; static METER",
    "CurrentUnit": "static AMPS; static MILLIAMPS",
    "Range": "static clip(number, min, max):double; static scale(n, x1, x2, y1, y2):double",
    "RevHubOrientationOnRobot": "static LogoFacingDirection:RevHubOrientationOnRobot.LogoFacingDirection; static UsbFacingDirection:RevHubOrientationOnRobot.UsbFacingDirection",
    **dict.fromkeys(("RevHubOrientationOnRobot.LogoFacingDirection", "RevHubOrientationOnRobot.UsbFacingDirection"), "static UP; static DOWN; static LEFT; static RIGHT; static FORWARD; static BACKWARD"),
    "Limelight3A": "start(); stop(); pause(); isRunning():boolean; isConnected():boolean; pipelineSwitch(index):boolean; setPollRateHz(hz); getLatestResult():LLResult; updateRobotOrientation(yaw):boolean",
    "LLResult": "isValid():boolean; getTx():double; getTy():double; getTa():double; getBotpose():Pose3D; getBotpose_MT2():Pose3D; getFiducialResults():List; getColorResults():List; getPipelineIndex():int; getStaleness():long",
    "GoBildaPinpointDriver": "update(); getPosition():Pose2D; setPosition(pose); resetPosAndIMU(); recalibrateIMU(); setOffsets(x, y, unit); setEncoderResolution(pods); setEncoderDirections(x, y); getPosX(unit):double; getPosY(unit):double; getHeading(unit):double",
    "Pose2D": "getX(unit):double; getY(unit):double; getHeading(unit):double",
    "Pose3D": "getPosition():Position; getOrientation():YawPitchRollAngles",
    "Position": "x:double; y:double; z:double; unit:DistanceUnit",
    "AprilTagProcessor": "getDetections():List<AprilTagDetection>; getFreshDetections():List<AprilTagDetection>; setDecimation(value); static easyCreateWithDefaults():AprilTagProcessor",
    "AprilTagDetection": "id:int; metadata; ftcPose:AprilTagPoseFtc; robotPose:Pose3D; center; decisionMargin:float",
    "AprilTagPoseFtc": "x:double; y:double; z:double; yaw:double; pitch:double; roll:double; range:double; bearing:double; elevation:double",
    "VisionPortal": "close(); stopStreaming(); resumeStreaming(); stopLiveView(); resumeLiveView(); setProcessorEnabled(processor, on); getCameraState(); getFps():float; static easyCreateWithDefaults(camera, processor):VisionPortal",
    "OpMode": "gamepad1:Gamepad; gamepad2:Gamepad; telemetry:Telemetry; hardwareMap:HardwareMap; getRuntime():double; resetRuntime(); requestOpModeStop(); updateTelemetry(telemetry)",
    "LinearOpMode": "<OpMode>; waitForStart(); opModeIsActive():boolean; opModeInInit():boolean; isStarted():boolean; isStopRequested():boolean; sleep(milliseconds); idle()",
    # Java
    "String": "length():int; charAt(place):char; contains(text):boolean; indexOf(text):int; equals(other):boolean; equalsIgnoreCase(other):boolean; isEmpty():boolean; startsWith(text):boolean; endsWith(text):boolean; "
              "substring(from):String; substring(from, to):String; replace(old, new):String; toUpperCase():String; toLowerCase():String; trim():String; split(separator):String[]; static format(format, values):String; static valueOf(value):String; static join(between, parts):String",
    "Math": "static PI:double; static abs(x):double; static max(a, b):double; static min(a, b):double; static sqrt(x):double; static pow(x, power):double; static sin(radians):double; static cos(radians):double; static tan(radians):double; "
            "static atan2(y, x):double; static hypot(x, y):double; static round(x):long; static floor(x):double; static ceil(x):double; static signum(x):double; static toRadians(degrees):double; static toDegrees(radians):double; static random():double",
    "List": "add(item):boolean; add(place, item); get(place); set(place, item); remove(item); size():int; isEmpty():boolean; contains(item):boolean; indexOf(item):int; clear(); addAll(items):boolean; sort(order)",
    "ArrayList": "<List>",
    "Map": "put(key, value); get(key); getOrDefault(key, other); containsKey(key):boolean; remove(key); size():int; isEmpty():boolean; clear(); keySet():Set; values(); entrySet():Set",
    "HashMap": "<Map>",
    "Set": "add(item):boolean; contains(item):boolean; remove(item):boolean; size():int; isEmpty():boolean; clear()",
    "HashSet": "<Set>",
    "Random": "nextInt(below):int; nextDouble():double; nextBoolean():boolean",
    "Scanner": "nextLine():String; nextInt():int; nextDouble():double; hasNext():boolean; close()",
    "System": "static out:PrintStream; static currentTimeMillis():long; static nanoTime():long",
    "PrintStream": "println(text); print(text); printf(format, values)",
    "Integer": "static parseInt(text):int; static MAX_VALUE:int; static MIN_VALUE:int",
    "Double": "static parseDouble(text):double; static compare(a, b):int; static isNaN(x):boolean",
    "Thread": "static sleep(milliseconds)",
    "Arrays": "static toString(array):String; static sort(array); static fill(array, value); static asList(items):List",
    "Collections": "static sort(list); static max(list); static min(list); static reverse(list); static shuffle(list)",
    "[]": "length:int",
}
WORDS = "boolean break case char class continue double else false final float for if int long new null private protected public return static super switch this throw true try void while".split()
HIDDEN = re.compile(r'//[^\n]*|/\*.*?(?:\*/|\Z)|"(?:\\.|[^"\\\n])*(?:"|$)|\'(?:\\.|[^\'\\\n])*(?:\'|$)', re.S | re.M)
TYPE = r"(?:[A-Z][\w.]*(?:<[^;(){}]*?>)?|int|double|float|long|short|byte|char|boolean)(?:\[\])*"
VARIABLE = re.compile(rf"(?<![\w.])({TYPE})\s+([A-Za-z_]\w*)\s*(?=[=;,:)\[])")
FUNCTION = re.compile(rf"(?<![\w.])({TYPE}|void)\s+([A-Za-z_]\w*)\s*\(([^()]*)\)\s*(?:throws\s+[\w., ]+)?\{{")
PART = r"[A-Za-z_]\w*(?:\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\))?(?:\[[^\[\]]*\])?"
BEFORE_DOT = re.compile(rf"(?<![\w.])((?:{PART}\s*\.\s*)+)(\w*)$")


def _item(name, params=None, type_="", static=False):
    """params: None for a field"""
    return dict(name=name, params=params, type=type_, static=static)


def _parse(text):
    """The entries of API; those between < > come from another class."""
    out = []
    for x in filter(None, (x.strip() for x in text.split("; "))):
        if x[0] == "<":
            out += _parse(API[x[1:-1]])
            continue
        m = re.fullmatch(r"(static )?(\w+)(?:\((.*?)\))?(?::(.+))?", x)
        out.append(_item(m[2], m[3], m[4] or ("void" if m[3] is not None else ""), bool(m[1])))
    return out


KNOWN = {k: _parse(v) for k, v in API.items()}


def _params(text):
    return ", ".join(p.strip().split()[-1] for p in re.sub(r"<[^<>]*>", "", text).split(",") if p.strip())


def classes(text):
    """What the classes of a file offer to others: {name: dict(up, items)}"""
    out, todo = {}, [convert.parse(text).root_node]
    while todo:
        n = todo.pop()
        if n.type in ("class_declaration", "interface_declaration", "enum_declaration") and n.child_by_field_name("body"):
            t = lambda x: x.text.decode() if x else ""
            up = n.child_by_field_name("superclass")
            body = n.child_by_field_name("body")
            items = []
            out[t(n.child_by_field_name("name"))] = dict(up=re.sub(r"^extends\s+|<.*", "", t(up)), items=items)
            kids = list(body.named_children)
            for k in list(kids):
                if k.type == "enum_body_declarations":
                    kids += k.named_children
            for k in kids:
                words = next((t(c) for c in k.children if c.type == "modifiers"), "")
                if "private" in words.split():
                    continue
                static = "static" in words.split()
                if k.type == "field_declaration":
                    items += [_item(t(d.child_by_field_name("name")), None, t(k.child_by_field_name("type")), static) for d in k.children_by_field_name("declarator")]
                elif k.type == "method_declaration":
                    items.append(_item(t(k.child_by_field_name("name")), _params(t(k.child_by_field_name("parameters"))[1:-1]), t(k.child_by_field_name("type")), static))
                elif k.type == "enum_constant":
                    items.append(_item(t(k.child_by_field_name("name")), None, t(n.child_by_field_name("name")), True))
            todo += kids
        else:
            todo += n.named_children
    return out


class Files:
    """The classes of the project's files, read again only when a file changes."""

    def __init__(self):
        self.seen = {}

    def all(self, texts):
        self.seen = {p: s if s and s[0] == t else (t, classes(t)) for p, t in texts.items() for s in [self.seen.get(p)]}
        return {k: v for _, c in self.seen.values() for k, v in c.items()}


def suggest(text, offset, mine, ftc=True):
    """mine: the classes of the project, without those of this file. Returns dict(part: how many letters are typed already, items: [dict(text, show, type, args, imports)], best first)."""
    clean = HIDDEN.sub(lambda m: re.sub(r"[^\n]", " ", m[0]) if m.end() < offset or m.start() >= offset else m[0], text)
    inside = next((m for m in HIDDEN.finditer(text) if m.start() < offset and (offset < m.end() or offset == m.end() and (m[0][:2] == "//" or m[0][:2] == "/*" and m[0][-2:] != "*/" or m[0][0] in "\"'" and (len(m[0]) < 2 or m[0][-1] != m[0][0])))), None)
    if inside:
        return dict(part=0, items=[])
    before = clean[:offset]
    here = classes(text)
    known = {**mine, **here}
    up = re.search(r"\bextends\s+([\w.]+)", clean)
    up = up[1].split(".")[-1] if up else ""

    def members(type_, deep=0):
        type_ = re.sub(r"<.*>", "", type_ or "")
        if type_.endswith("[]"):
            return KNOWN["[]"]
        short = type_.split(".")[-1]
        if short in known and deep < 8:
            got = known[short]
            return got["items"] + members(got["up"], deep + 1)
        return KNOWN.get(type_) or KNOWN.get(short) or []

    variables = {}
    for m in VARIABLE.finditer(clean):
        if m[2] not in variables or m.start() < offset:   # the last one before the cursor
            variables[m[2]] = m[1]
    functions = [_item(m[2], _params(m[3]), m[1]) for m in FUNCTION.finditer(clean)]
    own = functions + members(up)

    m = BEFORE_DOT.search(before)
    if m:
        part = m[2]
        chain = re.findall(PART, m[1])
        first, type_, static = chain[0], None, False
        name = re.match(r"\w+", first)[0]
        if first == "this":
            items = [_item(k, None, v) for k, v in variables.items()] + own
        elif "(" in first:
            type_ = next((f["type"] for f in own if f["name"] == name and f["params"] is not None), None)
        elif name in variables:
            type_ = variables[name]
        elif any(f["name"] == name and f["params"] is None for f in own):
            type_ = next(f["type"] for f in own if f["name"] == name and f["params"] is None)
        elif name in known or name in KNOWN:
            type_, static = name, True
        if first != "this":
            if first.endswith("]") and type_:
                type_ = re.sub(r"\[\]$", "", type_)
            items = members(type_)
        for step in chain[1:]:
            name = re.match(r"\w+", step)[0]
            got = next((f for f in items if f["name"] == name and (f["params"] is not None) == ("(" in step)), None)
            inner = got and got["static"] and got["type"].endswith("." + name)   # a class inside a class
            type_, static = (got["type"], bool(inner)) if got else (name, True) if name in known else (None, False)
            if step.endswith("]") and type_:
                type_ = re.sub(r"\[\]$", "", type_)
            items = members(type_)
        items = [x for x in items if x["static"] or not static] if not static else [x for x in items if x["static"]]
    else:
        m = re.search(r"(?<![\w.])([A-Za-z_]\w*)$", before)
        if not m or re.search(rf"(?<![\w.])(?:{TYPE}|class|void|package|import)\s+\w+$", before) and not re.search(r"\b(return|new|else)\s+\w+$", before):
            return dict(part=0, items=[])   # it is a new name
        part = m[1]
        items = [_item(k, None, v) for k, v in variables.items() if k != part or clean.count(k) > 1] + own
        items += [_item(k, None, "class") for k in known]
        items += [_item(k, None, "class") for k, q in specs.KNOWN_IMPORTS.items() if ftc or q.startswith("java.")]
        items += [_item(k, None, "class") for k in ("Math", "String", "System", "Integer", "Double", "Thread")]
        items += [_item(k, None, "") for k in WORDS]
    out, seen, low = [], set(), part.lower()
    for x in items:
        show = x["name"] + ("" if x["params"] is None else f"({x['params']})")
        if low not in x["name"].lower() or show in seen or x["name"] == part and x["params"] is None:
            continue
        seen.add(show)
        q = specs.KNOWN_IMPORTS.get(x["name"]) if x["type"] == "class" and x["name"] not in known else None
        out.append(dict(text=x["name"] + ("" if x["params"] is None else "()"), show=show, type="" if x["type"] == "void" else x["type"], args=bool(x["params"]), imports=q))
    out.sort(key=lambda x: (not x["text"].startswith(part), not x["text"].lower().startswith(low)))
    return dict(part=len(part), items=out[:60])
