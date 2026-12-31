'use strict';
// The first lesson: a TeleOp that drives a motor. Each step looks at the code itself, so it does not matter how somebody gets there.

const java = () => (S_.path ? cm.getValue() : '');

/** title, text, at: what to point at, done: whether it is finished (without it: the button Next) */
const LESSON = [
  {title: 'Welcome', text: 'You are going to make a program that drives a motor with the gamepad. You need no robot. First you need a project; the practice project is a small one that you can use freely.',
    done: () => !!S_.project && !S_.project.regular, act: ['Open the practice project', () => Tutorial.practice()]},
  {title: 'Make a program', text: 'Press New… on the left. Leave the kind at “TeleOp (linear)”, a program for the part of the match with gamepads. Type a name, such as MyDrive, and press Create.', at: '#side [data-do=new]',
    done: () => /@TeleOp/.test(java()) && /extends LinearOpMode/.test(java())},
  {title: 'Two views of one file', text: 'On the left are blocks, on the right is the same program in Java. “runOpMode” is what the robot does. Everything before “wait for start” happens when you press INIT, everything after it when you press START.', at: '#blockly'},
  {title: 'Find the motor', text: 'Open Hardware Map in the block menu. Drag “set … to hardware …” into runOpMode, above “wait for start”. It connects a name in your code to a motor on the robot.', at: ['.blocklyToolboxCategory', 'Hardware Map'],
    done: () => /=\s*hardwareMap\s*\.\s*get\s*\(\s*DcMotor/.test(java())},
  {title: 'Drive', text: 'Open Motors, and drag “set motor … power to …” into the green “repeat while” loop, above “add data”. The loop goes round many times a second while the program runs.', at: ['.blocklyToolboxCategory', 'Motors'],
    almost: () => /\.setPower\s*\(/.test(java()) && 'Almost: the block is there, but not inside the green “repeat while”. Drag it in.',
    done: () => /while\s*\([^{]*\{[^]*\.setPower\s*\(/.test(java())},
  {title: 'Use the gamepad', text: 'Open Gamepad, and drag the block for a stick onto the number in “set motor power”. Now the stick decides how fast the motor turns: -1 is full speed one way, 1 the other way.', at: ['.blocklyToolboxCategory', 'Gamepad'],
    done: () => /\.setPower\s*\([^;]*gamepad[12]\s*\.\s*(left|right)_(stick|trigger)/.test(java())},
  {title: 'Now in Java', text: 'Change the word Running to Driving in the Java on the right, and watch the block change with it. While you type names, suggestions show up; Ctrl+Space asks for them.', at: '#java-pane',
    done: () => /"Driving"/.test(java())},
  {title: 'You made a TeleOp', text: 'It is saved already. With your own FtcRobotController project open and the robot connected, “Compile to robot” puts it on the robot; lift the wheels off the ground the first time. If something goes wrong with a file, File > Older versions brings it back.', at: '#to-robot'},
];

const Tutorial = {
  at: 0, box: null, timer: 0,

  start() {
    this.stop();
    this.at = 0;
    this.box = el('div', {id: 'lesson', role: 'dialog', 'aria-label': 'Tutorial'});
    document.body.append(this.box);
    this.draw();
    this.timer = setInterval(() => this.look(), 400);
  },

  stop() {
    clearInterval(this.timer);
    this.point(null);
    this.box?.remove();
    this.box = null;
  },

  async practice() {
    await settle();
    await showProject(await api('practice'));
  },

  go(n) {
    this.at = n;
    this.ready = false;
    this.draw();
  },

  draw() {
    const s = LESSON[this.at], last = this.at === LESSON.length - 1;
    this.hint = el('p', {className: 'hint', role: 'status', hidden: true});
    this.done = el('p', {className: 'ok', role: 'status', hidden: true}, '✓ Done');
    this.next = el('button', {type: 'button', className: 'default', onclick: () => (last ? this.stop() : this.go(this.at + 1))}, last ? 'Finish' : s.done ? 'Skip' : 'Next');
    this.box.replaceChildren(el('div', {className: 'window active'}, el('div', {className: 'title-bar'}, el('div', {className: 'title-bar-text'}, `${this.at + 1} of ${LESSON.length}: ${s.title}`),
      el('div', {className: 'title-bar-controls'}, el('button', {'aria-label': 'Close', type: 'button', onclick: () => this.stop()}))),
    el('div', {className: 'window-body has-space'}, el('p', {}, s.text), this.hint, this.done,
      el('div', {className: 'row'}, s.act ? el('button', {type: 'button', onclick: () => guard(s.act[1])}, s.act[0]) : '', this.at ? el('button', {type: 'button', onclick: () => this.go(this.at - 1)}, 'Back') : '', this.next))));
    this.look();
  },

  look() {
    const s = LESSON[this.at], ready = !!s.done?.();
    if (s.done && ready !== !!this.ready) {
      this.ready = ready;
      this.done.hidden = !ready;
      this.next.textContent = ready ? 'Next' : 'Skip';
    }
    const hint = !ready && s.almost?.() || '';
    if (this.hint.textContent !== hint) this.hint.textContent = hint;
    this.hint.hidden = !hint;
    const target = !s.at || ready || $('.shade') ? null : typeof s.at === 'string' ? $(s.at) : [...document.querySelectorAll(s.at[0])].find((e) => e.textContent.trim() === s.at[1]);
    if (Array.isArray(s.at) && !target && !ready && S_.tab !== 'ftc') showPalette('ftc');
    this.point(target);
  },

  point(target) {
    if (this.target === target) return;
    this.target?.classList.remove('point-here');
    target?.classList.add('point-here');
    this.target = target;
  },
};
