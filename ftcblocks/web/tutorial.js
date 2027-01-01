'use strict';
// Lessons in small steps. Each step looks at the code itself, so it does not matter how somebody gets there.

/** The Java of the open file, without comments. */
const lessonJava = () => (S_.path ? cm.getValue().replace(/\/\*[^]*?\*\/|\/\/.*/g, '') : '');
const javaHas = (re) => re.test(lessonJava());
/** What is before and after "wait for start". */
const beforeStart = (re) => re.test(lessonJava().split('waitForStart()')[0]);
const afterStart = (re) => re.test(lessonJava().split('waitForStart()')[1] || '');
/** What is inside "if (what)". */
const insideIf = (what, re) => { const m = lessonJava().match(new RegExp(`if\\s*\\(\\s*${what}\\s*\\)\\s*\\{([^{}]*)\\}`)); return !!m && re.test(m[1]); };

const LESSON_DEVICES = {left_drive: 'DcMotor', right_drive: 'DcMotor', arm: 'DcMotor', claw: 'Servo', touch: 'TouchSensor'};
const deviceConnected = (name) => beforeStart(new RegExp(`=\\s*hardwareMap\\s*\\.\\s*get\\s*\\(\\s*${LESSON_DEVICES[name]}(Ex)?\\.class\\s*,\\s*"${name}"`));

/** The steps that most lessons start with. */
const practiceStep = (text, ...names) => ({title: 'The practice project', text: text + ' You need no robot. This lesson uses the practice project, because it has the right devices.',
  done: () => !!S_.project && !S_.project.regular && names.every((n) => S_.project.devices.some((d) => d.name === n)), act: ['Open the practice project', () => Tutorial.practice()]});
const programStep = (name, kind, label) => ({title: 'Make a program', text: `Press New… on the left, choose the kind “${label}”, type the name ${name}, and press Create.`, at: '#side [data-do=new]',
  done: () => javaHas(new RegExp(`class\\s+${name}\\b`)), act: ['Make it for me', () => Tutorial.make(name, kind)]});
const connectStep = (name, more = '') => ({title: `Connect “${name}”`, text: `Open Hardware Map in the block menu, and drag “set … to hardware … named …” into runOpMode, above “wait for start”. After “named”, choose ${name}. ${more}`,
  at: ['.blocklyToolboxCategory', 'Hardware Map'], done: () => deviceConnected(name),
  almost: () => javaHas(/hardwareMap\s*\.\s*get/) && `Almost: click the name after “named”, and choose ${name}. The block has to be above “wait for start”.`});
const LESSON_LOOP = 'the green “repeat while” loop';

/** Each step: title, text, at: what to point at (a category, and its tab if it is not FTC), done: whether it is finished (without it: the button Next), almost: a hint */
const LESSONS = [
  {name: 'Your first TeleOp', about: 'Drive a motor with the gamepad.', steps: [
    {title: 'Welcome', text: 'You are going to make a program that drives a motor with the gamepad. You need no robot. First you need a project; the practice project is a small one that you can use freely.',
      done: () => !!S_.project && !S_.project.regular, act: ['Open the practice project', () => Tutorial.practice()]},
    {title: 'Make a program', text: 'Press New… on the left. Leave the kind at “TeleOp (linear)”, a program for the part of the match with gamepads. Type a name, such as MyDrive, and press Create.', at: '#side [data-do=new]',
      done: () => javaHas(/@TeleOp/) && javaHas(/extends LinearOpMode/)},
    {title: 'Two views of one file', text: 'On the left are blocks, on the right is the same program in Java. “runOpMode” is what the robot does. Everything before “wait for start” happens when you press INIT, everything after it when you press START. Right-click any block and choose “Explain this block” to read what it does.', at: '#blockly'},
    {title: 'Find the motor', text: 'Open Hardware Map in the block menu. Drag “set … to hardware …” into runOpMode, above “wait for start”. It connects a name in your code to a motor on the robot.', at: ['.blocklyToolboxCategory', 'Hardware Map'],
      done: () => javaHas(/=\s*hardwareMap\s*\.\s*get\s*\(\s*DcMotor/)},
    {title: 'Drive', text: `Open Motors, and drag “set motor … power to …” into ${LESSON_LOOP}, above “add data”. The loop goes round many times a second while the program runs.`, at: ['.blocklyToolboxCategory', 'Motors'],
      almost: () => javaHas(/\.setPower\s*\(/) && 'Almost: the block is there, but not inside the green “repeat while”. Drag it in.',
      done: () => javaHas(/while\s*\([^{]*\{[^]*\.setPower\s*\(/)},
    {title: 'Use the gamepad', text: 'Open Gamepad, and drag the block for a stick onto the number in “set motor power”. Now the stick decides how fast the motor turns: -1 is full speed one way, 1 the other way.', at: ['.blocklyToolboxCategory', 'Gamepad'],
      done: () => javaHas(/\.setPower\s*\([^;]*gamepad[12]\s*\.\s*(left|right)_(stick|trigger)/)},
    {title: 'Now in Java', text: 'Change the word Running to Driving in the Java on the right, and watch the block change with it. While you type names, suggestions show up; Ctrl+Space asks for them.', at: '#java-pane',
      done: () => javaHas(/"Driving"/)},
    {title: 'You made a TeleOp', text: 'It is saved already. With your own FtcRobotController project open and the robot connected, “Compile to robot” puts it on the robot; lift the wheels off the ground the first time. If something goes wrong with a file, File > Older versions brings it back.', at: '#to-robot'}]},

  {name: 'A claw with a servo', about: 'Open and close a claw with two buttons.', steps: [
    practiceStep('A servo goes to a place and stays there. You are going to open and close a claw with it.', 'claw'),
    programStep('MyClaw', 'teleop', 'TeleOp (linear)'),
    connectStep('claw', 'The type then changes to Servo by itself.'),
    {title: 'Check a button', text: `Open Gamepad, and drag “if … button a” into ${LESSON_LOOP}. What is inside it happens only while somebody holds A.`, at: ['.blocklyToolboxCategory', 'Gamepad'],
      done: () => afterStart(/while[^]*if\s*\(\s*gamepad1\.a\s*\)/)},
    {title: 'Open the claw', text: 'Open Servos, and drag “set servo … position to …” into the “if”. Then click the number and make it 1. A servo goes from 0, one end, to 1, the other end.', at: ['.blocklyToolboxCategory', 'Servos'],
      almost: () => (insideIf('gamepad1\\.a', /\.setPosition\s*\(/) ? 'Almost: now make the number 1.' : javaHas(/\.setPosition\s*\(/) && 'Almost: the block has to be inside the “if”.'),
      done: () => insideIf('gamepad1\\.a', /\.setPosition\s*\(\s*1(\.0*)?\s*\)/)},
    {title: 'Close the claw', text: 'Do the same for closing: right-click the “if”, choose Duplicate, and put the copy below the first one. Change its button to b, and its position to 0.', at: '#blockly',
      almost: () => (afterStart(/if\s*\(\s*gamepad1\.b\s*\)/) ? 'Almost: set the position in the second “if” to 0.' : (lessonJava().match(/if\s*\(\s*gamepad1\.a\s*\)/g) || []).length > 1 && 'Almost: click “a” in the second one, and choose b.'),
      done: () => insideIf('gamepad1\\.b', /\.setPosition\s*\(\s*0(\.0*)?\s*\)/)},
    {title: 'Your claw works', text: 'On a real robot, 0 and 1 are often too far: the claw pushes against itself, and the servo can break. Start with numbers near 0.5, such as 0.4 and 0.6, and go further in small steps.'}]},

  {name: 'A sensor', about: 'Show a touch sensor, and react to it.', steps: [
    practiceStep('A sensor tells your program something about the world. You are going to use a touch sensor.', 'touch'),
    programStep('MySensor', 'teleop', 'TeleOp (linear)'),
    connectStep('touch', 'The type then changes to TouchSensor by itself.'),
    {title: 'Show it', text: 'Open Sensors, and drag “touch sensor … is pressed?” onto the text “Running” in the loop. The Driver Station then shows true or false. Always look at a sensor like this first, before you use it.', at: ['.blocklyToolboxCategory', 'Sensors'],
      done: () => afterStart(/while[^]*addData\s*\([^;]*\.isPressed\s*\(\s*\)/)},
    {title: 'Ask a question', text: `Open Logic on the Java tab, and drag an “if” into ${LESSON_LOOP}. Then drag another “touch sensor … is pressed?” from Sensors onto its condition.`, at: ['.blocklyToolboxCategory', 'Logic', 'java'],
      almost: () => afterStart(/while[^]*if\s*\(/) && 'Almost: now put “touch sensor … is pressed?” from Sensors (FTC tab) in the “if”.',
      done: () => afterStart(/while[^]*if\s*\(\s*\w+\.isPressed\s*\(\s*\)\s*\)/)},
    {title: 'React', text: 'Open Gamepad, and drag “rumble …” into the “if”. The gamepad now shakes while the sensor is pressed, so the driver knows it without looking.', at: ['.blocklyToolboxCategory', 'Gamepad'],
      almost: () => javaHas(/\.rumble\s*\(/) && 'Almost: the block has to be inside the “if”.',
      done: () => insideIf('\\w+\\.isPressed\\s*\\(\\s*\\)', /\.rumble\s*\(/)},
    {title: 'You used a sensor', text: 'Other sensors work the same way. A touch sensor says yes or no; a distance or colour sensor gives a number, so you compare it: “distance < 10”. A touch sensor is also good for stopping an arm at its end.'}]},

  {name: 'An arm with an encoder', about: 'Send a motor to an exact place.', steps: [
    practiceStep('A motor has no idea where it is. An encoder counts how far it turned, in “ticks”. With it, an arm can go to the same place every time.', 'arm'),
    programStep('MyArm', 'teleop', 'TeleOp (linear)'),
    connectStep('arm'),
    {title: 'Start at 0', text: 'Open Motors, and drag “set motor … mode …” to just below the block you made, above “wait for start”. Choose “stop and reset encoder”. The place where the arm is at INIT is now 0, so always start with the arm down.', at: ['.blocklyToolboxCategory', 'Motors'],
      almost: () => javaHas(/\.setMode\s*\(/) && 'Almost: choose “stop and reset encoder” in the block, and put it above “wait for start”.',
      done: () => beforeStart(/hardwareMap[^]*\.setMode\s*\([\w.]*STOP_AND_RESET_ENCODER/)},
    {title: 'Look at the ticks', text: 'Drag “position of motor …” from Motors onto the text “Running” in the loop. On a robot, you can now move the arm by hand and read the ticks of each place you need.', at: ['.blocklyToolboxCategory', 'Motors'],
      done: () => afterStart(/while[^]*addData\s*\([^;]*\.getCurrentPosition\s*\(\s*\)/)},
    {title: 'Choose a button', text: `Drag “if … button a” from Gamepad into ${LESSON_LOOP}.`, at: ['.blocklyToolboxCategory', 'Gamepad'],
      done: () => afterStart(/while[^]*if\s*\(\s*gamepad1\.a\s*\)/)},
    {title: 'Go there', text: 'Put three blocks from Motors in the “if”, in this order: “set motor … target position to …”, “set motor … mode …” with “run to position”, and “set motor … power to …”. The order matters: without a target, the mode stops the program with an error.', at: ['.blocklyToolboxCategory', 'Motors'],
      almost: () => {
        const t = insideIf('gamepad1\\.a', /\.setTargetPosition\s*\(/), m = insideIf('gamepad1\\.a', /RUN_TO_POSITION/), p = insideIf('gamepad1\\.a', /\.setPower\s*\(/);
        if (!t && !m && !p) return '';
        return 'Almost: ' + (!t ? 'the target position is missing in the “if”.' : !m ? '“set mode” with “run to position” is missing in the “if”.' : !p ? 'the power is missing in the “if”.' : 'put them in the right order: target, mode, power.');
      },
      done: () => insideIf('gamepad1\\.a', /\.setTargetPosition\s*\([^]*\.setMode\s*\([\w.]*RUN_TO_POSITION[^]*\.setPower\s*\(/)},
    {title: 'Your arm knows its place', text: 'Press A, and the arm goes to its target and holds itself there. For more places, duplicate the “if” with another button and another target. On a real robot, start with a small target and a low power, such as 0.3, and keep your hands away.'}]},

  {name: 'Your first Autonomous', about: 'Let the robot drive by itself.', steps: [
    practiceStep('In Autonomous, the robot drives without gamepads. You are going to make it drive forward and stop.', 'left_drive', 'right_drive'),
    programStep('MyAuto', 'auto', 'Autonomous'),
    connectStep('left_drive'),
    connectStep('right_drive'),
    {title: 'Turn one side around', text: 'The two motors look away from each other, so with the same power the robot would spin. Drag “set motor … direction …” from Motors to above “wait for start”, and choose “reverse” for the left motor.', at: ['.blocklyToolboxCategory', 'Motors'],
      almost: () => javaHas(/\.setDirection\s*\(/) && 'Almost: choose “reverse”, and put the block above “wait for start”.',
      done: () => beforeStart(/\.setDirection\s*\([\w.]*REVERSE\s*\)/)},
    {title: 'Go', text: 'Drag “set motor … power to …” two times into the “if”, above “sleep”. Choose the left motor in one and the right motor in the other. Sleep then waits one second while they turn.', at: ['.blocklyToolboxCategory', 'Motors'],
      almost: () => Tutorial.powers(0).size === 1 && 'Almost: the other motor needs its power too, above “sleep”.',
      done: () => Tutorial.powers(0).size > 1},
    {title: 'Stop', text: 'A motor keeps its power until you change it. So put two more “set motor … power to …” blocks below “sleep”, for the left and the right motor, with the number 0.', at: ['.blocklyToolboxCategory', 'Motors'],
      almost: () => Tutorial.powers(1).size && 'Almost: both motors need the power 0 below “sleep”.',
      done: () => [...Tutorial.powers(1).values()].filter((v) => /^0(\.0*)?$/.test(v)).length > 1},
    {title: 'You made an Autonomous', text: 'Change the power and the time to go faster or further. A full battery drives further in the same time than an empty one; the lesson about encoders shows how to be more exact. The first time, put the robot on a box, so that its wheels turn in the air.'}]},
];

const Tutorial = {
  at: 0, box: null, timer: 0,

  /** A list of all lessons. */
  async choose() {
    let n = null;
    await dialog('Tutorials', el('div', {className: 'lessons'}, el('p', {}, 'Each lesson takes a few minutes. Start with the first one if you are new.'),
      LESSONS.map((l, i) => el('button', {type: 'button', onclick: (e) => { n = i; e.currentTarget.closest('.shade').querySelector('.title-bar-controls button').click(); }}, el('b', {}, `${i + 1}. ${l.name}`), el('span', {}, l.about)))), [['Close', null]], 460);
    if (n !== null) this.start(n);
  },

  start(n = 0) {
    const again = !!this.box;
    this.lesson = n;
    this.steps = LESSONS[n].steps;
    this.at = 0;
    this.ready = false;
    if (!again) {
      this.card = el('div', {className: 'window active'});
      this.box = el('div', {id: 'lesson', role: 'dialog', 'aria-label': 'Lesson'}, this.card);
      document.body.append(this.box);
      this.timer = setInterval(() => this.look(), 400);
    }
    this.draw();
    if (!again) this.ownWindow();
  },

  /** In the Windows app, the lesson gets a window that stays on top of the blocks. Elsewhere it would end up behind them, so there it is a card in this page. */
  async ownWindow() {
    const box = this.box, w = S_.info?.windows === 'top' ? Windows.make('lesson', 'FTC Blocks lesson', 460, 340) : null;
    if (!w) return;
    w.document.body.append(box);
    Windows.keep('lesson', {w, shade: box, close: () => this.stop()}, () => this.stop());
    const got = await api('on_top').catch(() => null);
    if (got?.done || this.box !== box) return;
    document.body.append(box);
    Windows.forget('lesson');
  },

  stop() {
    clearInterval(this.timer);
    this.point(null);
    this.box?.remove();
    this.box = null;
    Windows.forget('lesson');
  },

  async practice() {
    Windows.check();
    await settle();
    await showProject(await api('practice'));
  },

  /** Makes the program of a lesson, or opens it if it is there from last time. */
  async make(name, kind) {
    const there = S_.project?.java.find((p) => p.endsWith(`/${name}.java`));
    if (there) return openFile(there);
    needProject();
    await settle();
    const got = await api('create', {kind, name, package: 'org.firstinspires.ftc.teamcode'});
    S_.project = got.project;
    Env.devices = got.project.devices;
    await openFile(got.path);
  },

  /** motor -> its power, above (0) or below (1) the first sleep. */
  powers(part) {
    const text = (lessonJava().split('waitForStart()')[1] || '').split(/sleep\s*\([^)]*\)\s*;/)[part] || '';
    return new Map([...text.matchAll(/(\w+)\.setPower\s*\(([^;]*)\)\s*;/g)].map((m) => [m[1], m[2].trim()]));
  },

  go(n) {
    this.at = n;
    this.ready = false;
    this.draw();
  },

  draw() {
    const s = this.steps[this.at], last = this.at === this.steps.length - 1;
    this.hint = el('p', {className: 'hint', role: 'status', hidden: true});
    this.done = el('p', {className: 'ok', role: 'status', hidden: true}, '✓ Done');
    this.next = el('button', {type: 'button', className: 'default', onclick: () => (last ? this.stop() : this.go(this.at + 1))}, last ? 'Finish' : s.done ? 'Skip' : 'Next');
    this.card.replaceChildren(el('div', {className: 'title-bar', title: 'Drag to move', onpointerdown: moveWindow}, el('div', {className: 'title-bar-text'}, `${this.at + 1} of ${this.steps.length}: ${s.title}`),
      el('div', {className: 'title-bar-controls'}, el('button', {'aria-label': 'Close', type: 'button', onclick: () => this.stop()}))),
    el('div', {className: 'window-body has-space'}, el('p', {}, s.text), this.hint, this.done,
      el('div', {className: 'row'}, last && LESSONS[this.lesson + 1] ? el('button', {type: 'button', onclick: () => this.start(this.lesson + 1)}, 'Next lesson') : '', s.act ? el('button', {type: 'button', onclick: () => guard(s.act[1])}, s.act[0]) : '', this.at ? el('button', {type: 'button', onclick: () => this.go(this.at - 1)}, 'Back') : '', this.next)));
    this.look();
  },

  look() {
    const s = this.steps[this.at], ready = !!s.done?.();
    if (s.done && ready !== !!this.ready) {
      this.ready = ready;
      this.done.hidden = !ready;
      this.next.textContent = ready ? 'Next' : 'Skip';
    }
    const hint = !ready && s.almost?.() || '';
    if (this.hint.textContent !== hint) this.hint.textContent = hint;
    this.hint.hidden = !hint;
    const target = !s.at || ready || asking() ? null : typeof s.at === 'string' ? $(s.at) : [...document.querySelectorAll(s.at[0])].find((e) => e.textContent.trim() === s.at[1]);
    if (Array.isArray(s.at) && !target && !ready && this.shown !== s) showPalette(s.at[2] || 'ftc');   // once: after that, the user may look at another tab
    this.shown = s;
    this.point(target);
  },

  point(target) {
    if (this.target === target) return;
    this.target?.classList.remove('point-here');
    target?.classList.add('point-here');
    this.target = target;
  },
};
