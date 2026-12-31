'use strict';
// The panel at the bottom: an ordinary terminal, and Gradle, which builds the app and puts it on the robot.

const Shell = makeTerminal('shell', 'shell', 'Terminal', 'An ordinary terminal in the folder of your project.', () => Tools.open('shell'));
const Gradle = makeTerminal('gradle', 'gradle', 'Gradle', 'Builds your code, as the hammer and the green arrow in Android Studio do. The first time takes minutes and needs the internet.', () => Tools.open('gradle'));
const Program = makeTerminal('program', 'program', 'Program', 'Compiles the open program and runs it on this computer. What it prints shows here, and here you type what it asks for.', () => Tools.open('program'));

const Tools = {
  tab: 'shell',
  all: [Program, Shell, Gradle, RobotLog],
  kind: {program: 'regular', gradle: 'ftc', log: 'ftc'},   // which projects have it; the others have all

  build() {
    const tab = (t) => el('button', {role: 'tab', className: this.kind[t.tab] || '', id: 'tools-tab-' + t.tab, 'aria-controls': 'tools-' + t.tab, onclick: () => guard(() => this.open(t.tab))}, t.name);
    const button = (text, fn, title) => el('button', {title, onclick: () => guard(fn)}, text);
    const shell = Shell.build(), gradle = Gradle.build(), program = Program.build();
    Gradle.button.remove();
    Program.button.remove();
    Program.missing = el('p', {className: 'bad', hidden: true}, 'Java was not found on this computer. Install a JDK, for example from adoptium.net, and try again.');
    Program.intro.append(Program.missing);
    this.missing = el('p', {className: 'bad', hidden: true}, 'This project has no Gradle (the file gradlew). Open the whole FtcRobotController folder.');
    Gradle.intro.append(this.missing);
    this.bar = el('div', {className: 'tools-bar'}, button('Compile to robot', () => this.gradle('robot'), 'Compiles the code, puts it on the robot and restarts the robot app'), button('Only compile', () => this.gradle('build'), 'Checks that the code compiles'),
      button('Connect over Wi-Fi', () => this.gradle('connect'), 'This computer has to be on the Wi-Fi of the Control Hub'), button('Clean', () => this.gradle('clean')), button('Other task…', () => this.other()));
    this.stop = button('Stop', () => (this.tab === 'log' ? RobotLog.stop() : api('term_stop', {which: this.tab})), 'Ends what is running');
    $('#tools').replaceChildren(el('div', {id: 'tools-split', className: 'edge', role: 'separator', 'aria-label': 'Resize the terminal'}),
      el('div', {className: 'pane-tools', role: 'tablist'}, this.all.map(tab), el('span', {className: 'gap'}), this.stop, el('button', {'aria-label': 'Close the terminal pane', title: 'Close', onclick: () => this.close()}, '✕')),
      el('div', {id: 'tools-program', className: 'ai-term', role: 'tabpanel', 'aria-labelledby': 'tools-tab-program', hidden: true}, el('div', {className: 'tools-bar'}, button('▶ Run program', () => this.run(), 'Compiles the open program and runs it. Ctrl+Enter')), program),
      el('div', {id: 'tools-shell', className: 'ai-term', role: 'tabpanel', 'aria-labelledby': 'tools-tab-shell'}, shell),
      el('div', {id: 'tools-gradle', className: 'ai-term', role: 'tabpanel', 'aria-labelledby': 'tools-tab-gradle', hidden: true}, this.bar, gradle),
      el('div', {id: 'tools-log', className: 'ai-term', role: 'tabpanel', 'aria-labelledby': 'tools-tab-log', hidden: true}, RobotLog.build()));
    RobotLog.count();
    Sizes.edge($('#tools-split'), 'tools', (x, box, y) => box.bottom - y);
  },

  show(tab) {
    if (!$('#tools').childElementCount) this.build();
    $('#tools').hidden = false;
    this.tab = tab;
    for (const t of this.all) {
      $('#tools-' + t.tab).hidden = t.tab !== tab;
      $('#tools-tab-' + t.tab).setAttribute('aria-selected', String(t.tab === tab));
    }
    this.resized();
  },

  /** Shows a tab. The terminal starts by itself. */
  async open(tab) {
    needProject();
    this.show(tab);
    if (tab === 'log') return RobotLog.start();
    if (tab === 'shell') return Shell.running ? Shell.focus() : Shell.start();
    if (tab === 'program') {
      Program.missing.hidden = (await api('term_info', {which: 'program'})).found;
      if (Program.running) Program.focus();
      return;
    }
    const {found} = await api('term_info', {which: 'gradle'});
    this.missing.hidden = found;
    for (const b of this.bar.children) b.disabled = !found;
    if (Gradle.running) Gradle.focus();
  },

  /** Regular Java: compiles and runs the open program. One that still runs is stopped first. */
  async run() {
    needProject();
    if (!S_.project.regular) throw new Error('This is a robot project: use Compile to robot.');
    await this.open('program');
    if (!Program.missing.hidden) return;
    Program.run++;   // the old one has nothing to say any more
    Program.running = false;
    await Program.start(false, {path: S_.path});
    status('Running the program…');
  },

  close() {   // what runs goes on
    $('#tools').hidden = true;
    this.resized();
  },

  resized() {
    Blockly.svgResize(ws);
    cm.refresh();
  },

  async gradle(task) {
    await this.open('gradle');
    if (!this.missing.hidden) return;
    if (Gradle.running) throw new Error('Gradle is still busy. Wait for it, or press Stop.');
    if (S_.path) await settle();   // build what is on the screen
    this.task = task;
    await Gradle.start(false, {task});
    if (task === 'robot') Gradle.focus();   // it may ask something
    status({build: 'Building…', robot: 'Compiling for the robot…', connect: 'Connecting to the robot…'}[task] || 'Gradle is running…');
  },

  async other() {
    const task = await askText('Gradle', 'Task to run, as you would write it after gradlew:', this.last || 'tasks');
    if (!task) return;
    this.last = task;
    await this.gradle(task);
  },
};
