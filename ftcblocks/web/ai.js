'use strict';
// The AI pane. One tab runs Claude Code (term.js); the other is a chat with Claude through the API,
// which can look at the project and propose changes to it.

const Ai = {
  next: 0, run: 0, busy: false, account: null, cards: {}, bubble: null,

  async toggle() {
    if ($('#ai').hidden) return this.open();
    $('#ai').hidden = $('#ai-split').hidden = true;
    this.resized();
  },

  /** Shows the pane, on the given tab: 'code' or 'chat'. */
  async open(tab) {
    if (!$('#ai').childElementCount) this.build();
    $('#ai').hidden = $('#ai-split').hidden = false;
    this.tab = tab || this.tab;
    if (this.tab !== 'code') this.setAccount((await api('ai_account')).account);
    this.tab ||= this.account ? 'chat' : 'code';
    for (const t of ['code', 'chat']) {
      $(`#ai-tab-${t}`).setAttribute('aria-selected', String(t === this.tab));
      $(`#ai-${t}`).hidden = t !== this.tab;
    }
    this.resized();
    if (this.tab === 'code') Term.focus();
    else (this.account ? $('#ai-text') : $('#ai-connect')).focus();
  },

  resized() {
    $('#ai-open').setAttribute('aria-expanded', String(!$('#ai').hidden));
    Blockly.svgResize(ws);
    cm.refresh();
  },

  build() {
    const text = el('textarea', {id: 'ai-text', rows: 3, placeholder: 'Ask about your code, or ask for a change', 'aria-label': 'Message to Claude',
      onkeydown: (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); guard(() => this.send()); } }});
    const tab = (id, name) => el('button', {role: 'tab', id: 'ai-tab-' + id, 'aria-controls': 'ai-' + id, onclick: () => guard(() => this.open(id))}, name);
    $('#ai').replaceChildren(
      el('h2', {}, 'AI'),
      el('div', {className: 'pane-tools', role: 'tablist'}, tab('code', 'Claude Code'), tab('chat', 'API chat')),
      el('div', {id: 'ai-code', role: 'tabpanel', 'aria-labelledby': 'ai-tab-code'}, Term.build()),
      el('div', {id: 'ai-chat', role: 'tabpanel', 'aria-labelledby': 'ai-tab-chat', hidden: true},
      el('div', {id: 'ai-log', className: 'has-scrollbar', role: 'log'}),
      el('div', {id: 'ai-setup', hidden: true},
        el('p', {}, 'A chat with Claude that can explain your code, find mistakes and propose changes, which you accept or decline.'),
        el('p', {}, 'It needs a Claude Console account: an API key that Anthropic bills for what you use. For a Claude plan such as Pro, use the Claude Code tab.'),
        el('button', {id: 'ai-connect', className: 'default', onclick: () => guard(() => this.connect())}, 'Connect with an API key…')),
      el('div', {id: 'ai-form'}, text,
        el('div', {className: 'row'}, el('span', {id: 'ai-cost'}),
          el('button', {onclick: () => guard(() => this.connect())}, 'Account…'),
          el('button', {onclick: () => guard(() => this.fresh())}, 'New chat'),
          el('button', {id: 'ai-send', className: 'default', onclick: () => guard(() => (this.busy ? api('ai_stop') : this.send()))}, 'Send')))));
    this.reset();
  },

  setAccount(account) {
    this.account = account;
    $('#ai-setup').hidden = !!account;
    $('#ai-log').hidden = !account;
    $('#ai-form').hidden = !account;
  },

  async connect() {
    const key = el('input', {type: 'password', autocomplete: 'off', spellcheck: false, placeholder: 'sk-ant-…', id: 'ai-key'});
    const error = el('p', {className: 'bad', hidden: true, role: 'alert'});
    const attempt = (args) => async () => {
      error.hidden = true;
      try {
        return await api('ai_connect', args());
      } catch (e) {
        error.hidden = false;
        error.textContent = e.message;
      }
    };
    const buttons = [['Use this key', attempt(() => ({key: key.value}))], ['Use my sign-in', attempt(() => ({signin: true}))]];
    if (this.account) buttons.push(['Disconnect', () => api('ai_disconnect')]);
    const got = await dialog('Claude Console account', el('div', {},
      this.account ? el('p', {}, this.account === 'key' ? 'Connected with an API key.' : 'Connected with the Claude Console sign-in of this computer.') : null,
      el('p', {}, el('b', {}, 'With an API key: '), 'create one at platform.claude.com under API keys and paste it here. It is stored in the .ftcblocks folder in your home folder, not in your project.'),
      el('div', {className: 'form'}, el('label', {htmlFor: 'ai-key'}, 'API key'), key),
      el('p', {}, el('b', {}, 'With a sign-in: '), 'if you have Anthropic’s ant program, run ', el('code', {}, 'ant auth login'), ' in a terminal, then choose “Use my sign-in”.'),
      el('p', {className: 'hint'}, 'Your questions and the project files Claude reads are sent to Anthropic. Usage is billed to the Console account; a Claude Pro plan does not cover it. For your Pro plan, use the Claude Code tab instead.'),
      error), [...buttons, ['Cancel', null]], 560);
    if (got) this.setAccount(got.account);
  },

  /** Empties the pane for a new conversation. */
  reset() {
    this.run++;
    Object.assign(this, {next: 0, cards: {}, bubble: null});
    if (!$('#ai-log')) return;
    $('#ai-log').replaceChildren();
    this.state(false, 0);
  },

  async fresh() {
    await api('ai_new');
    this.reset();
  },

  /** After the page was reloaded: show the conversation that is still going on. */
  async resume() {
    if (await Term.resume()) await this.open('code');
    const got = await api('ai_poll');
    if (!got.next) return;
    await this.open('chat');
    for (const e of got.events) this.show(e, true);
    this.next = got.next;
    this.follow();
  },

  async send() {
    needProject();
    const box = $('#ai-text'), text = box.value;
    if (this.busy || !text.trim()) return;
    await settle();
    await api('ai_send', {text, path: S_.path, selection: cm.getSelection()});
    box.value = '';
    this.follow();
  },

  async follow() {
    const run = ++this.run;
    try {
      for (let on = true; on;) {
        const got = await api('ai_poll', {after: this.next});
        if (run !== this.run) return;
        this.next = got.next;
        this.state(got.running, got.cost);
        const log = $('#ai-log'), low = log.scrollHeight - log.scrollTop - log.clientHeight < 60;
        for (const e of got.events) this.show(e);
        if (low || got.events.some((e) => e.kind === 'user')) log.scrollTop = log.scrollHeight;
        on = got.running;
      }
    } catch (e) {
      if (run !== this.run) return;
      this.state(false);
      this.add('bad', e.message);
    }
  },

  state(busy, cost) {
    this.busy = busy;
    $('#ai-send').textContent = busy ? 'Stop' : 'Send';
    if (cost !== undefined) $('#ai-cost').textContent = cost ? `This chat: about $${cost < .01 ? cost.toFixed(3) : cost.toFixed(2)}` : '';
    if (!busy) $('#ai-working')?.remove();
  },

  add(cls, ...kids) {
    const e = el('div', {className: cls}, ...kids);
    $('#ai-log').append(e);
    return e;
  },

  show(e, old) {
    if (e.kind !== 'working') $('#ai-working')?.remove();
    if (e.kind === 'text') {
      if (!e.more || !this.bubble) this.bubble = Object.assign(this.add('claude'), {raw: ''});
      this.bubble.raw += e.text;
      this.bubble.replaceChildren(...rich(this.bubble.raw));
    } else if (e.kind === 'working') {
      if (!$('#ai-working')) this.add('step').id = 'ai-working';
      $('#ai-working').textContent = ['edit_file', 'create_file'].includes(e.on) ? 'Writing a change…' : 'Thinking…';
    } else if (e.kind === 'user') this.add('user', e.text);
    else if (e.kind === 'progress') this.add('step', e.text);
    else if (e.kind === 'tool') this.add('step', '✓ ' + e.text);
    else if (e.kind === 'note') this.add('step', e.text);
    else if (e.kind === 'error') this.add('bad', e.text);
    else if (e.kind === 'change') this.card(e);
    else guard(() => this.settled(e, old));
  },

  /** A proposed change, with its differences and the buttons to decide. */
  card(e) {
    const name = e.path.split('/').pop();
    const answer = (accept, everything) => guard(async () => {
      if (accept) await settle();   // so that Claude's change lands on top of the latest edits
      foot.querySelectorAll('button').forEach((b) => { b.disabled = true; });
      await api('ai_answer', {change: e.change, accept, everything});
    });
    const foot = el('div', {className: 'row foot'}, e.waiting ? [
      el('button', {className: 'default', onclick: () => answer(true, false)}, 'Accept'),
      el('button', {onclick: () => answer(false, false)}, 'Decline'),
      el('button', {onclick: () => answer(true, true), title: 'Also accept the other changes in this chat without asking'}, 'Accept all')] : 'Saving…');
    this.cards[e.change] = {foot, name};
    this.add('change', el('b', {title: e.path}, (e.new ? 'New file: ' : 'Change ') + name), el('p', {}, e.reason),
      el('pre', {className: 'has-scrollbar', tabIndex: 0}, e.diff.map((l) => el('div', {className: {'+': 'plus', '-': 'minus', '@': 'at'}[l[0]] || ''}, l[0] === '@' ? '⋯' : l || ' '))), foot);
  },

  /** What became of a proposed change. */
  async settled(e, old) {
    const {foot} = this.cards[e.change];
    if (e.kind === 'saved') {
      const undo = el('button', {onclick: () => guard(async () => { await settle(); await api('ai_undo', {change: e.change}); this.follow(); })}, 'Undo');
      foot.replaceChildren(el('span', {className: 'ok'}, '✓ Saved'), undo);
    } else foot.replaceChildren(el('span', {}, {undone: 'Undone', declined: 'Declined', failed: e.text}[e.kind]));
    if (old) return;   // shown again after a page reload
    if (e.created || e.removed) {
      S_.project = await api('refresh');
      if (e.removed && e.path === S_.path) { S_.path = null; cm.setValue(''); drawWelcome(); }
      drawTree();
    }
    if (e.created) await openFile(e.path);
    else if (e.kind === 'saved' || e.kind === 'undone') await lookAtDisk('the assistant');
  },
};

/** The little Markdown that Claude uses, built as elements so that nothing in it can run. */
function rich(text) {
  const inline = (s) => s.split(/(`[^`\n]+`|\*\*[^*\n]+\*\*)/).map((t) =>
    (/^`.+`$/.test(t) ? el('code', {}, t.slice(1, -1)) : /^\*\*.+\*\*$/.test(t) ? el('b', {}, t.slice(2, -2)) : t));
  return text.split(/^```/m).map((part, i) => {
    if (i % 2) return el('pre', {className: 'has-scrollbar'}, part.replace(/^.*\n?/, '').trimEnd());
    return part.trim() ? el('div', {}, part.trim().split('\n').flatMap((line, n) => {
      const h = line.match(/^#+ (.*)/);
      return [n ? '\n' : '', ...(h ? [el('b', {}, h[1])] : inline(line.replace(/^(\s*)[-*] /, '$1• ')))];
    })) : null;
  }).filter(Boolean);
}
