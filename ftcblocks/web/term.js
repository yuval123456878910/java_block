'use strict';
// The Claude Code, Codex and Antigravity tabs: terminals that run the user's own programs in the project folder.

/** which: the server's name for the program; tab: of the AI pane; about: what its first page says. */
const makeTerminal = (which, tab, name, about, open = () => Ai.open(tab)) => ({
  which, tab, name, installing: false, x: null, fit: null, running: false, next: 0, run: 0, typed: '', sending: false, size: '',

  build() {
    this.button = el('button', {className: 'default', onclick: () => guard(() => this.start())}, 'Start ' + name);
    this.command = el('code', {});
    this.get = el('div', {hidden: true}, el('p', {}, `${name} is not installed on this computer. The button runs the official installer here:`),
      el('p', {}, this.command), el('button', {className: 'default', onclick: () => guard(() => this.start(true))}, 'Install ' + name));
    this.intro = el('div', {className: 'term-intro'}, el('p', {}, about), this.button, this.get);
    this.box = el('div', {className: 'term', hidden: true});
    return [this.intro, this.box];
  },

  /** Offers to install the program if it is missing. */
  async look() {
    const {found, installer} = await api('term_info', {which});
    this.command.textContent = installer;
    this.get.hidden = found || !installer;
    this.button.hidden = !this.get.hidden;
  },

  /** The terminal can only be made once it has a place on the screen. */
  show() {
    this.intro.hidden = true;
    this.box.hidden = false;
    if (this.x) return;
    this.x = new Terminal({fontFamily: 'Consolas, "Cascadia Mono", Menlo, "DejaVu Sans Mono", monospace', fontSize: 13, scrollback: 5000,
      theme: terminalColours()});
    this.fit = new FitAddon.FitAddon();
    this.x.loadAddon(this.fit);
    this.x.open(this.box);
    this.x.onData((text) => this.write(text));
    this.x.attachCustomKeyEventHandler((e) => {
      const key = e.key.toLowerCase();
      if (!(e.ctrlKey || e.metaKey) || e.altKey) return true;
      if (key === 'v') return false;   // the browser pastes, and xterm passes that on
      if (key === 'c' && this.x.hasSelection()) {   // copy; without a selection it interrupts, as usual
        if (e.type === 'keydown') { document.execCommand('copy'); this.x.clearSelection(); }
        e.preventDefault();
        return false;
      }
      return true;
    });
    new ResizeObserver(later(() => this.resize(), 60)).observe(this.box);
  },

  resize() {
    if (!this.x || !this.box.offsetParent) return;
    this.fit.fit();
    const size = `${this.x.rows}x${this.x.cols}`;
    if (!this.running || size === this.size) return;
    this.size = size;
    api('term_resize', {which, rows: this.x.rows, cols: this.x.cols}).catch((e) => status(e.message, true));
  },

  /** Keys go out in order; what is typed while a request is under way goes with the next one. */
  async write(text) {
    if (!this.running) return;
    this.typed += text;
    if (this.sending) return;
    this.sending = true;
    try {
      while (this.typed) {
        const now = this.typed;
        this.typed = '';
        await api('term_write', {which, text: now});
      }
    } catch (e) {
      status(e.message, true);
    }
    this.sending = false;
  },

  async focus() {
    if (this.running) { this.resize(); this.x.focus(); return; }
    await this.look();
    (this.button.hidden ? this.get.lastChild : this.button).focus();
  },

  async start(install = false, more = {}) {
    if (!install) needProject();
    await settle();
    this.show();
    this.fit.fit();
    this.x.reset();
    try {
      const {skill} = await api('term_open', {which, install, rows: this.x.rows, cols: this.x.cols, ...more});
      if (skill) status(`${name} can now make blocks for you: added ${skill} to the project.`);
    } catch (e) {
      this.reset();
      throw e;
    }
    this.size = `${this.x.rows}x${this.x.cols}`;
    this.next = 0;
    this.installing = install;
    this.running = true;
    this.x.focus();
    this.follow();
  },

  /** After a page reload: goes on with a program that is still running. */
  async resume() {
    const got = await api('term_poll', {which});
    if (!got.running) return false;
    this.installing = got.installing;
    await open();
    this.show();
    this.running = true;
    this.fit.fit();
    this.x.write(bytes(got.data));
    this.next = got.next;
    this.resize();
    this.follow();
    return true;
  },

  async follow() {
    const run = ++this.run;
    try {
      while (true) {
        const got = await api('term_poll', {which, after: this.next});
        if (run !== this.run) return;
        this.next = got.next;
        if (got.data) await new Promise((done) => this.x.write(bytes(got.data), done));   // at the speed it can draw
        if (!got.running) break;
      }
    } catch (e) {
      if (run !== this.run) return;
      status(e.message, true);
    }
    this.running = false;
    if (which === 'gradle' && Tools.task === 'robot') RobotLog.start().catch(() => {});   // from now on, tell when the new code has an error
    // What it said last stays readable, for example why it could not start.
    const full = this.x.buffer.active.type === 'alternate';   // leaving a full screen that is not there would write over the last lines
    this.x.write(`${full ? '\x1b[?1049l' : ''}\x1b[?25l\r\n\x1b[90m[${this.installing ? 'The installer' : name} has ended]\x1b[0m\r\n`);
    this.intro.hidden = false;
    this.button.textContent = `Start ${name}${this.installing ? '' : ' again'}`;
    this.look().catch((e) => status(e.message, true));
    if (!this.installing) lookForFiles().catch((e) => status(e.message, true));
  },

  /** Back to the start button, for example because another project was opened. */
  reset() {
    if (this.running && this.installing) return;
    this.run++;
    this.running = false;
    this.next = 0;
    if (!this.intro) return;
    this.intro.hidden = false;
    this.box.hidden = true;
    this.button.textContent = 'Start ' + name;
  },
});

const Terms = [
  makeTerminal('claude', 'code', 'Claude Code',
    'Runs the Claude Code on this computer, in this project and with your own login, such as your Claude Pro plan. Files it changes show up in the blocks.'),
  makeTerminal('codex', 'codex', 'Codex',
    'Runs OpenAI’s Codex in this project. The first time, choose “Sign in with ChatGPT” to use your ChatGPT account. Files it changes show up in the blocks.'),
  makeTerminal('agy', 'agy', 'Antigravity',
    'Runs Google’s Antigravity (agy), which has Gemini, in this project. The first time, sign in with your Google account in the browser. Files it changes show up in the blocks.'),
];
/** The terminal that an element of the page belongs to. */
const terminalAt = (e) => [...Terms, ...Tools.all].find((t) => t.box?.contains(e));

const bytes = (b64) => Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
