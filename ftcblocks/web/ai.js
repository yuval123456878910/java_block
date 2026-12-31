'use strict';
// The AI pane. Three tabs run programs in a terminal (term.js); the others are chats with Claude and with Gemini through
// their APIs, which can look at the project and propose changes to it. Both chats use the same part of the page.

const CHATS = {
  chat: {who: 'claude', name: 'Claude', button: 'Connect with an API key…', about: [
    'A chat with Claude that can explain your code, find mistakes and propose changes, which you accept or decline.',
    'It needs a Claude Console account: an API key that Anthropic bills for what you use. For a Claude plan such as Pro, use the Claude Code tab.']},
  gemini: {who: 'gemini', name: 'Gemini', button: 'Connect my Google account…', about: [
    'A chat with Google’s Gemini that can explain your code, find mistakes and propose changes, which you accept or decline.',
    'It uses your Google account. There is nothing to install.']},
};

const AiTerms = () => (GUEST ? [] : Terms);   // programs run on the computer of the host, so a guest has only the chats

const Ai = {
  who: null, next: 0, run: 0, busy: false, account: null, cards: {}, bubble: null,

  async toggle() {
    if ($('#ai').hidden) return this.open();
    $('#ai').hidden = $('#ai-split').hidden = true;
    this.resized();
  },

  /** Shows the pane, on the given tab: 'code', 'codex', 'agy', 'chat' or 'gemini'. */
  async open(tab) {
    if (!$('#ai').childElementCount) this.build();
    $('#ai').hidden = $('#ai-split').hidden = false;
    this.tab = tab || this.tab;
    if (!this.tab) {
      const [claude, gemini] = await Promise.all(['claude', 'gemini'].map((who) => api('ai_account', {who})));
      this.tab = claude.account ? 'chat' : gemini.account || GUEST ? 'gemini' : 'code';
    }
    const term = AiTerms().find((t) => t.tab === this.tab);
    for (const b of $('#ai').querySelectorAll('[role=tab]')) b.setAttribute('aria-selected', String(b.id === 'ai-tab-' + this.tab));
    for (const t of AiTerms()) $('#ai-' + t.tab).hidden = t !== term;
    $('#ai-chat').hidden = !!term;
    if (!term) await this.showChat(CHATS[this.tab]);
    this.resized();
    if (term) await term.focus();
    else if (this.account || !GUEST) (this.account ? $('#ai-text') : $('#ai-connect')).focus();
  },

  async showChat(chat) {
    $('#ai-chat').setAttribute('aria-labelledby', 'ai-tab-' + this.tab);
    if (this.who === chat.who) return;
    this.who = chat.who;
    this.name = chat.name;
    $('#ai-about').replaceChildren(...chat.about.map((p) => el('p', {}, p)));
    $('#ai-connect').textContent = chat.button;
    $('#ai-text').setAttribute('aria-label', 'Message to ' + chat.name);
    this.reset();
    const run = this.run;
    const [account, got] = await Promise.all([this.api('ai_account'), this.api('ai_poll')]);
    if (run !== this.run) return;   // already on another tab
    this.setAccount(account);
    for (const e of got.events) this.show(e, true);
    this.next = got.next;
    this.state(got.running, got.cost, got.requests);
    $('#ai-log').scrollTop = $('#ai-log').scrollHeight;
    if (got.running) this.follow();
  },

  /** A call about the assistant that is on the screen. */
  api(name, args) {
    return api(name, {who: this.who, ...args});
  },

  resized() {
    $('#ai-open').setAttribute('aria-expanded', String(!$('#ai').hidden));
    Blockly.svgResize(ws);
    cm.refresh();
  },

  build() {
    const text = el('textarea', {id: 'ai-text', rows: 3, placeholder: 'Ask about your code, or ask for a change', 
      onkeydown: (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); guard(() => this.send()); } }});
    const tab = (id, name) => el('button', {role: 'tab', id: 'ai-tab-' + id, 'aria-controls': 'ai-' + id, onclick: () => guard(() => this.open(id))}, name);
    $('#ai').replaceChildren(
      el('h2', {}, 'AI'),
      el('div', {className: 'pane-tools', role: 'tablist'}, AiTerms().map((t) => tab(t.tab, t.name)), tab('chat', 'Claude chat'), tab('gemini', 'Gemini'),
        GUEST ? el('button', {onclick: () => Share.aboutAi()}, 'Claude Code…') : null),
      ...AiTerms().map((t) => el('div', {id: 'ai-' + t.tab, className: 'ai-term', role: 'tabpanel', 'aria-labelledby': 'ai-tab-' + t.tab, hidden: true}, t.build())),
      el('div', {id: 'ai-chat', role: 'tabpanel', 'aria-labelledby': 'ai-tab-chat', hidden: true},
      el('div', {id: 'ai-log', className: 'has-scrollbar', role: 'log'}),
      el('div', {id: 'ai-setup', hidden: true},
        el('div', {id: 'ai-about'}),
        el('button', {id: 'ai-connect', className: 'default', onclick: () => guard(() => this.connect())})),
      el('div', {id: 'ai-form'}, text,
        el('div', {className: 'row'}, el('span', {id: 'ai-cost'}),
          el('select', {id: 'ai-model', 'aria-label': 'Gemini model', title: 'Each model has its own limits', onchange: (e) => guard(() => api('gemini_model', {model: e.target.value}))}),
          GUEST ? null : el('button', {onclick: () => guard(() => this.connect())}, 'Account…'),
          el('button', {onclick: () => guard(() => this.fresh())}, 'New chat'),
          el('button', {id: 'ai-send', className: 'default', onclick: () => guard(() => (this.busy ? this.api('ai_stop') : this.send()))}, 'Send')))));
    this.reset();
  },

  setAccount({account, model, models, host, allowed}) {
    this.account = account;
    if (GUEST) {
      $('#ai-connect').hidden = true;
      $('#ai-about').replaceChildren(el('p', {}, allowed ? `This chat uses the ${this.name} account of ${host}, who has not connected one yet. On their computer: AI > ${this.tab === 'chat' ? 'Claude chat' : 'Gemini'}. Then open this tab again.`
        : `${host} does not let guests use the AI. They can change that on their computer in View > Settings > Experimental.`));
      if (!account) this.who = null;   // looks again the next time the tab is opened
    }
    $('#ai-model').hidden = !models;
    if (models) $('#ai-model').replaceChildren(...Object.entries(models).map(([id, name]) => el('option', {value: id, selected: id === model}, name)));
    $('#ai-setup').hidden = !!account;
    $('#ai-log').hidden = !account;
    $('#ai-form').hidden = !account;
  },

  async connect() {
    if (this.who === 'gemini') return this.connectGoogle();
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
    if (got) this.setAccount(got);
  },

  async connectGoogle() {
    const key = el('input', {type: 'password', autocomplete: 'off', spellcheck: false, id: 'ai-key'});
    const error = el('p', {className: 'bad', hidden: true, role: 'alert'});
    const buttons = [['Connect', async () => {
      error.hidden = true;
      try {
        return await api('ai_connect', {who: 'gemini', key: key.value});
      } catch (e) {
        error.hidden = false;
        error.textContent = e.message;
      }
    }]];
    if (this.account) buttons.push(['Disconnect', () => api('ai_disconnect', {who: 'gemini'})]);
    const open = el('button', {type: 'button', id: 'ai-google', onclick: () => guard(async () => {
      const got = await api('gemini_keys');
      if (!got.opened) await say('Google AI Studio', `Open this address in your browser: ${got.url}`);
      key.focus();
    })}, 'Sign in with Google in my browser…');
    const got = await dialog('Google account', el('div', {},
      this.account ? el('p', {}, 'Connected.') : null,
      el('p', {}, el('b', {}, '1. '), 'Sign in with Google and create a key there (“Create API key”). It is made for your own account.'),
      el('p', {}, open),
      el('p', {}, el('b', {}, '2. '), 'Copy the key and paste it here. You only do this once.'),
      el('div', {className: 'form'}, el('label', {htmlFor: 'ai-key'}, 'Key'), key),
      el('p', {className: 'hint'}, 'The key is stored in the .ftcblocks folder in your home folder, not in your project. Google decides which models are free and how much you can use them. If billing is on for your key, Google charges for use.'),
      el('p', {className: 'hint'}, 'Your questions and the project files Gemini reads are sent to Google, which may use them to improve its products when you use it for free.'),
      error), [...buttons, ['Cancel', null]], 560);
    if (got) this.setAccount(got);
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
    await this.api('ai_new');
    this.reset();
  },

  /** After the page was reloaded: show the conversation that is still going on. */
  async resume() {
    for (const t of [...AiTerms()].reverse()) await t.resume();
    for (const [tab, {who}] of Object.entries(CHATS)) if ((await api('ai_poll', {who})).next) return this.open(tab);
  },

  async send() {
    needProject();
    const box = $('#ai-text'), text = box.value;
    if (this.busy || !text.trim()) return;
    await settle();
    await this.api('ai_send', {text, path: S_.path, selection: cm.getSelection()});
    box.value = '';
    this.follow();
  },

  async follow() {
    const run = ++this.run;
    try {
      for (let on = true; on;) {
        const got = await this.api('ai_poll', {after: this.next});
        if (run !== this.run) return;
        this.next = got.next;
        this.state(got.running, got.cost, got.requests);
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

  state(busy, cost, requests) {
    this.busy = busy;
    $('#ai-send').textContent = busy ? 'Stop' : 'Send';
    if (cost !== undefined) $('#ai-cost').textContent = cost ? `This chat: about $${cost < .01 ? cost.toFixed(3) : cost.toFixed(2)}` : '';
    if (requests) $('#ai-cost').textContent = `This chat: ${requests} request${requests === 1 ? '' : 's'}`;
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
    const who = this.who, answer = (accept, everything) => guard(async () => {
      if (accept) await settle();   // so that the change lands on top of the latest edits
      foot.querySelectorAll('button').forEach((b) => { b.disabled = true; });
      await api('ai_answer', {who, change: e.change, accept, everything});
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
    const {foot} = this.cards[e.change], who = this.who;
    if (e.kind === 'saved') {
      const undo = el('button', {onclick: () => guard(async () => { await settle(); await api('ai_undo', {who, change: e.change}); this.follow(); })}, 'Undo');
      foot.replaceChildren(el('span', {className: 'ok'}, '✓ Saved'), undo);
    } else foot.replaceChildren(el('span', {}, {undone: 'Undone', declined: 'Declined'}[e.kind] || e.text));
    if (old || e.kind === 'asking' || e.kind === 'refused') return;   // shown again after a page reload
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
