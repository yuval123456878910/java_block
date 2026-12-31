'use strict';
// The "Robot log" tab at the bottom: errors of the code while it runs on the robot, each with a way to its block.

const RobotLog = {
  tab: 'log', name: 'Robot log', running: false, run: 0, next: 0, known: '', unseen: 0, line: null,

  build() {
    this.state = el('span', {id: 'log-state', role: 'status'});
    this.choice = el('select', {'aria-label': 'Robot', hidden: true, onchange: () => guard(() => api('log_choose', {serial: this.choice.value}))});
    this.prints = el('input', {type: 'checkbox', id: 'log-prints', checked: true, onchange: () => this.list.classList.toggle('prints', this.prints.checked)});
    this.again = el('button', {hidden: true, onclick: () => guard(() => this.start())}, 'Start again');
    this.list = el('div', {id: 'log-list', className: 'prints', tabIndex: 0, 'aria-label': 'Messages of the robot, the newest first'});
    this.say('stopped');
    return [el('div', {className: 'log-bar'}, this.state, this.again, this.choice,
      el('span', {title: 'Text that the code writes with System.out.println'}, this.prints, el('label', {htmlFor: 'log-prints'}, 'Show printed text')),
      el('button', {onclick: () => this.clear()}, 'Clear')), this.list];
  },

  async start() {
    if (!$('#tools').childElementCount) Tools.build();
    this.look();
    if (this.running) return;
    await api('log_start');
    this.next = 0;
    this.known = '';
    this.clear();
    this.follow();
  },

  stop: () => api('log_stop'),

  /** Also after a page reload, if the log is still being read. */
  async follow(reload) {
    const run = ++this.run;
    try {
      while (true) {
        const got = await api('log_poll', {after: this.next, known: this.known});
        if (run !== this.run) return;
        if (!got.running && !this.running) return;
        if (!$('#tools').childElementCount) Tools.build();
        this.running = true;
        this.next = got.next;
        this.known = got.known;
        this.say(got.state, got.robot);
        this.choice.hidden = got.robots.length < 2;
        const names = got.robots.map((r) => r.serial).join();
        if (names !== this.names) {
          this.names = names;
          this.choice.replaceChildren(...got.robots.map((r) => el('option', {value: r.serial}, `${r.model} (${r.serial})`)));
        }
        for (const e of got.events) this.add({...e, old: e.old || reload});
        reload = false;
        this.look();
        if (!got.running) break;
      }
    } catch (e) {
      if (run !== this.run) return;
      status(e.message, true);
      this.say('stopped');
    }
    this.running = false;
  },

  say(state, robot) {
    this.state.textContent = {
      looking: 'Looking for the robot… Connect it with a USB cable, or join the Wi-Fi of the Control Hub.',
      unauthorized: 'The robot does not allow this computer yet. Accept the question about USB debugging on its screen.',
      noadb: 'adb, which talks to the robot, does not start.',
      connected: `● Connected to ${robot}. Errors of your code show up here.`,
      stopped: 'Not reading the log.',
    }[state];
    this.state.classList.toggle('bad', state === 'noadb' || state === 'unauthorized');
    this.again.hidden = state !== 'stopped';
  },

  add(e) {
    const time = el('span', {className: 'time'}, e.at.slice(6, 14));
    if (e.instead) $(`#log-${e.instead}`)?.remove();
    let row;
    if (e.kind === 'error') {
      const name = e.path?.split('/').pop();
      row = el('div', {className: 'error' + (e.before ? ' before' : '')},
        el('p', {}, time, el('b', {}, e.fatal ? 'Error, the OpMode stopped: ' : 'Error: '), e.text),
        e.before ? el('p', {className: 'time'}, 'From before the newest code was put on the robot.') : '',
        e.path ? el('button', {className: 'go', onclick: () => guard(() => this.show(e, row))}, `Show ${name}, line ${e.line}`) : '',
        el('details', {}, el('summary', {}, `Details (${e.type})`), el('pre', {}, e.raw)));
      if (!e.old) {
        this.unseen++;
        status(`Error on the robot${name ? ` in ${name}, line ${e.line}` : ''}. See the Robot log.`, true);
      }
    } else if (e.kind === 'print') {
      row = el('p', {className: 'print' + (e.bad ? ' bad' : '')}, time, e.text, e.n > 1 ? el('span', {className: 'time'}, `  × ${e.n}`) : '');
    } else row = el('p', {}, time, e.kind === 'run' ? `▶ OpMode “${e.text}”` : '■ OpMode stopped');
    row.id = 'log-' + e.id;
    this.list.prepend(row);
    while (this.list.childElementCount > 600) this.list.lastChild.remove();
  },

  /** What is on the screen counts as seen. */
  look() {
    if (!$('#tools').hidden && Tools.tab === 'log') this.unseen = 0;
    this.count();
  },

  count() {
    const b = $('#tools-tab-log');
    if (b) b.textContent = this.name + (this.unseen ? ` (${this.unseen})` : '');
  },

  clear() {
    this.list.replaceChildren();
    this.unseen = 0;
    this.count();
  },

  /** Opens the file, and shows the line and its block. */
  async show(e, row) {
    if (S_.path === e.path) { await settle(); showView('code'); } else await openFile(e.path);
    const {line, same, way} = await api('log_place', {path: e.path, line: e.line});
    if (this.line) cm.removeLineClass(this.line, 'background', 'line-robot');
    this.line = cm.addLineClass(line - 1, 'background', 'line-robot');
    cm.setCursor(line - 1, 0);
    cm.scrollIntoView({line: line - 1, ch: 0}, 80);
    let b = way && rootBlock();
    for (const [input, n] of way || []) {
      b = b?.getInputTargetBlock(input);
      for (let i = 0; b && i < n; i++) b = b.getNextBlock();
    }
    if (b) {
      for (let p = b; p; p = p.getParent()) if (p.isCollapsed()) p.setCollapsed(false);
      ws.centerOnBlock(b.id);
      Blockly.common.setSelected(b);
    }
    const old = same === false || e.before;
    row.querySelector('.moved')?.remove();
    if (same === false) row.querySelector('.go').after(el('span', {className: 'moved'}, 'This line was changed after it was put on the robot, so the error may be in another place or solved already.'));
    status(old ? 'The code was changed since this error' : `${e.type} in line ${line}`, old);
  },

  resume: async () => false,

  reset() {
    this.run++;
    this.running = false;
    if (!this.list) return;
    this.clear();
    this.say('stopped');
  },
};
