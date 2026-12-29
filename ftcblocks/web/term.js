'use strict';
// The Claude Code tab: a terminal that runs the user's own claude program in the project folder.

const Term = {
  x: null, fit: null, running: false, next: 0, run: 0, typed: '', sending: false, size: '',

  build() {
    this.intro = el('div', {id: 'term-intro'},
      el('p', {}, 'Runs the Claude Code on this computer, in this project and with your own login, such as your Claude Pro plan. Files it changes show up in the blocks.'),
      el('button', {className: 'default', id: 'term-start', onclick: () => guard(() => this.start())}, 'Start Claude Code'));
    this.box = el('div', {id: 'term', hidden: true});
    return [this.intro, this.box];
  },

  /** The terminal can only be made once it has a place on the screen. */
  show() {
    this.intro.hidden = true;
    this.box.hidden = false;
    if (this.x) return;
    this.x = new Terminal({fontFamily: 'Consolas, "Cascadia Mono", Menlo, "DejaVu Sans Mono", monospace', fontSize: 13, scrollback: 5000,
      theme: {background: '#0c0c0c', foreground: '#e6e6e6'}});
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
    api('term_resize', {rows: this.x.rows, cols: this.x.cols}).catch((e) => status(e.message, true));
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
        await api('term_write', {text: now});
      }
    } catch (e) {
      status(e.message, true);
    }
    this.sending = false;
  },

  focus() {
    if (this.running) { this.resize(); this.x.focus(); } else $('#term-start').focus();
  },

  async start() {
    needProject();
    await settle();
    this.show();
    this.fit.fit();
    this.x.reset();
    try {
      await api('term_open', {rows: this.x.rows, cols: this.x.cols});
    } catch (e) {
      this.reset();
      throw e;
    }
    this.size = `${this.x.rows}x${this.x.cols}`;
    this.next = 0;
    this.running = true;
    this.x.focus();
    this.follow();
  },

  /** After a page reload: goes on with a claude that is still running. */
  async resume() {
    const got = await api('term_poll');
    if (!got.running) return false;
    await Ai.open('code');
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
        const got = await api('term_poll', {after: this.next});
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
    // What it said last stays readable, for example why it could not start.
    this.x.write('\x1b[?1049l\x1b[?25l\r\n\x1b[90m[Claude Code has ended]\x1b[0m\r\n');
    this.intro.hidden = false;
    $('#term-start').textContent = 'Start Claude Code again';
    lookForFiles().catch((e) => status(e.message, true));
  },

  /** Back to the start button, for example because another project was opened. */
  reset() {
    this.run++;
    this.running = false;
    this.next = 0;
    if (!this.intro) return;
    this.intro.hidden = false;
    this.box.hidden = true;
    $('#term-start').textContent = 'Start Claude Code';
  },
};

const bytes = (b64) => Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
