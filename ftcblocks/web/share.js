'use strict';
// Several people in one project over Wi-Fi (experimental). The host turns it on; guests join from their own app or open the address in a browser,
// or join with their own AI: then their app keeps a copy of the project on their computer.

const GUEST = 'guest' in document.documentElement.dataset;

/** What a guest chooses stays in the browser of the guest. */
const guestSettings = {
  read: () => { try { return JSON.parse(localStorage.getItem('ftcblocks') || '{}'); } catch { return {}; } },
  save(some) {
    const now = {...this.read(), ...some};
    localStorage.setItem('ftcblocks', JSON.stringify(now));
    document.cookie = `ftclook=${now.theme || 'seven'}.${now.dark ? 1 : 0}; path=/; max-age=31536000; SameSite=Strict`;
    return {};
  },
};

/** Came from the window of the own app (File > Join a friend's project), so there is a way back to it. */
const FROM_APP = GUEST && (() => {
  const look = /[?&]app=(\w+)\.([01])/.exec(location.search);
  if (look) {
    sessionStorage.setItem('fromApp', '1');
    if (!guestSettings.read().theme) {   // the first time: the same colours as in the app
      guestSettings.save({theme: look[1], dark: look[2] === '1'});
      sessionStorage.setItem('newLook', '1');
    }
  }
  return sessionStorage.getItem('fromApp') === '1';
})();
if (FROM_APP) document.documentElement.dataset.fromApp = '';

if (GUEST) for (const part of ['code', 'menu']) if (guestSettings.read()[part]) document.documentElement.dataset[part] = guestSettings.read()[part];

const Share = {
  work: [],   // the files marked as "I'm working on this file"
  others: '',
  on: false, now: null, name: '', version: null, lost: false,

  /** Asks a guest for a name and the code. */
  async join() {
    const old = guestSettings.read();
    const name = el('input', {type: 'text', id: 'join-name', maxLength: 20, value: old.name || '', autocomplete: 'off'});
    const code = el('input', {type: 'text', id: 'join-code', maxLength: 6, spellcheck: false, autocomplete: 'off', className: 'code'});
    const error = el('p', {className: 'bad', hidden: true, role: 'alert'});
    for (;;) {
      const token = await dialog('Join a project', el('div', {}, el('p', {}, 'Somebody shares their robot code with you. The code is on their screen.'),
        el('div', {className: 'form'}, el('label', {htmlFor: 'join-name'}, 'Your name'), name, el('label', {htmlFor: 'join-code'}, 'Code'), code), error), [['Join', async () => {
        const res = await fetch('/api/join', {method: 'POST', body: JSON.stringify({name: name.value, code: code.value})}).catch(() => null);
        const got = res ? await res.json().catch(() => ({error: 'Sharing was turned off.'})) : {error: 'The other computer does not answer.'};
        if (got.token) return got.token;
        error.hidden = false;
        error.textContent = got.error;
      }], ...(FROM_APP ? [['Back to my projects', 'back']] : [])], 420);
      if (token === 'back') { history.back(); return new Promise(() => {}); }
      if (!token) continue;
      guestSettings.save({name: name.value});
      setToken(token);
      return;
    }
  },

  /** In the own app: goes to the project that a friend shares, in the same window. */
  async joinFriend() {
    const field = (id, more) => el('input', {type: 'text', id, spellcheck: false, autocomplete: 'off', ...more});
    const address = field('friend-address', {placeholder: '192.168.1.20:8765', value: sessionStorage.getItem('friend') || ''});
    const code = field('friend-code', {maxLength: 6, className: 'code'}), name = field('friend-name', {maxLength: 20, value: sessionStorage.getItem('friend-name') || ''});
    const error = el('p', {className: 'bad', hidden: true, role: 'alert'});
    let busy = false;
    const url = await dialog('Join a friend’s project', el('div', {},
      el('p', {}, 'Your friend turns on View > Settings > Experimental > Share this project over Wi-Fi. Then the address and the code are on their screen. You both have to be on the same Wi-Fi.'),
      el('div', {className: 'form'}, el('label', {htmlFor: 'friend-address'}, 'Address'), address, el('label', {htmlFor: 'friend-code'}, 'Code'), code, el('label', {htmlFor: 'friend-name'}, 'Your name'), name),
      error, el('p', {className: 'hint'}, 'Your own project stays as it is. File > Leave this project brings you back to it.')), [['Join', async () => {
      if (busy) return;
      busy = true;
      error.hidden = false;
      error.className = '';
      error.textContent = 'Connecting…';
      try {
        await settle();   // your own last change is saved first
        const got = await api('join_friend', {address: address.value, name: name.value, code: code.value});
        sessionStorage.setItem('friend', address.value);
        sessionStorage.setItem('friend-name', name.value);
        return got.url;
      } catch (e) {
        error.className = 'bad';
        error.textContent = e.message;
      } finally {
        busy = false;
      }
    }], ['Cancel', null]], 460);
    if (url) location.assign(url);
  },

  /** Back from the project of a friend to the own app. */
  async leave() {
    if (!FROM_APP) throw new Error('Close this page to leave the project.');
    try {
      await settle();
    } catch (e) {
      if (!await ask('Leave this project', e.message + ' Leave anyway?', 'Leave', 'Stay')) return;
      fromBlocks.cancel();
      S_.saved = cm.getValue();
    }
    history.back();
  },

  joined: null, notes: 0,   // joined: while this app works on a copy of somebody else's project

  /** Joins the project of somebody else with this app, so that the AIs, the terminal and the tests run on this computer. */
  async joinDialog() {
    if (this.joined && !this.joined.ended) {
      if (await ask('Join a project', `You are working in a copy of the project of ${this.joined.host}. Leave it? The copy on this computer stays open, but is no longer kept the same.`, 'Leave', 'Stay')) await api('leave');
      return this.tick(true);
    }
    const old = guestSettings.read();
    const address = el('input', {type: 'text', id: 'join-address', spellcheck: false, autocomplete: 'off', placeholder: '192.168.1.5:8765', value: old.address || ''});
    const code = el('input', {type: 'text', id: 'join-code', maxLength: 6, spellcheck: false, autocomplete: 'off', className: 'code'});
    const name = el('input', {type: 'text', id: 'join-name', maxLength: 20, value: old.name || '', autocomplete: 'off'});
    const error = el('p', {className: 'bad', hidden: true, role: 'alert'});
    const got = await dialog('Join with my own AI', el('div', {},
      el('p', {}, 'The other person turns on View > Settings > Experimental > Share this project over Wi-Fi. The address and the code are then on their screen.'),
      el('div', {className: 'form'}, el('label', {htmlFor: 'join-address'}, 'Address'), address, el('label', {htmlFor: 'join-code'}, 'Code'), code, el('label', {htmlFor: 'join-name'}, 'Your name'), name),
      el('p', {className: 'hint'}, 'This computer gets a copy of their code, and every change goes both ways at once. Claude Code, Codex, Gemini, the terminal and the tests run on this computer, with your own login. '
        + 'Their code also runs here when you run tests, and an AI reads it, so join only people you trust.'), error),
    [['Join', async () => {
      error.hidden = true;
      try {
        await settle();
        return await api('join_project', {address: address.value, code: code.value, name: name.value});
      } catch (e) {
        error.hidden = false;
        error.textContent = e.message;
      }
    }], ['Cancel', null]], 480);
    if (!got) return;
    guestSettings.save({name: name.value, address: address.value.trim()});
    this.notes = 0;
    this.now = null;   // joining ends one's own sharing
    showProject(got);
  },

  /** A browser cannot start programs, so a guest needs the app for that. */
  aboutAi: () => dialog('AI on your computer', el('div', {},
    el('p', {}, 'This window shows the project on the computer of your friend, so it cannot start programs such as Claude Code here. FTC Blocks on this computer can, in a copy that stays the same as theirs, with your own login:'),
    el('ol', {}, el('li', {}, 'Start FTC Blocks on this computer, or choose File > Leave this project if you are in it already.'), el('li', {}, 'Choose File > Join with my own AI.'),
      el('li', {}, 'Address: ', el('b', {className: 'share-url'}, location.host), '. The code is the one you used here.'), el('li', {}, 'Press AI, and choose Claude Code, Codex, Antigravity, Claude chat or Gemini.')),
    el('p', {className: 'hint'}, 'What the AI changes shows up for everybody. If somebody has the file open, they are asked first.')), [['OK', true]], 480),

  /** Tells the others which file is open here, and hears who else is there. */
  async tick(first) {
    if (!first && !GUEST && !this.on && !this.work.length && !Terms.some((t) => t.running) && $('#ask').hidden) return;
    let got;
    try {
      got = await api('people', {path: $('#view-config').hidden ? S_.path : Cfg.path});
    } catch (e) {
      if (!GUEST) return;
      this.lost = true;
      this.draw([]);
      status(e.message, true);
      return;
    }
    if (this.lost) { this.lost = false; status('Connected again'); }
    this.joined = got.joined || null;
    this.on = !!(this.now || this.joined);
    this.draw(got.people);
    if (this.joined && this.joined.count > this.notes) {
      const news = this.joined.notes.slice(-(this.joined.count - this.notes));
      this.notes = this.joined.count;
      say('Working together', news.join('\n'));
    }
    if (!first && !got.working.length && this.work.some((f) => S_.project.java.includes(f))) status('You were disconnected for an hour, so your files are no longer marked');
    this.mark(got.working, got.people);
    this.ask(got.asks);
    if (GUEST && this.version && got.version !== this.version) {   // the host opened another project
      await settle().catch(() => {});
      S_.saved = cm.getValue();
      return location.reload();
    }
    this.version = got.version;
    if (++this.count % 4 === 0) await lookForFiles().catch(() => {});
  },
  count: 0,

  /** Shows in the list of files who works on what. */
  mark(work, people = []) {
    const others = JSON.stringify(people.filter((p) => !p.me && p.working.length).map((p) => [p.name, p.working, p.away]));
    if (work.join('\n') === this.work.join('\n') && others === this.others) return;
    this.work = work;
    this.others = others;
    drawTree();
  },

  /** [mark for the list, explanation], or nothing */
  marked(path) {
    const who = JSON.parse(this.others || '[]').filter(([, files]) => files.includes(path)), names = who.map(([name]) => name);
    const away = who.filter(([, , off]) => off).map(([name]) => ` ${name} is not connected; the mark stays for one hour.`).join('');
    const mine = this.work.includes(path);
    if (!mine && !names.length) return null;
    return [mine ? '✎' : '✎ ' + names[0], `${[...(mine ? ['You'] : []), ...names].join(', ')} ${mine || names.length > 1 ? 'are' : 'is'} working on this file. An AI has to ask before it changes it.${away}`];
  },

  async toggleWork(path) {
    if (!path) throw new Error('Open a file first.');
    const on = !this.work.includes(path);
    if (on && path === S_.path) await settle();
    this.mark((await api('working', {path, on})).working, JSON.parse(this.others || '[]').map(([name, working, away]) => ({name, working, away})));
    const name = path.split('/').pop();
    status(on ? `You are working on ${name}: an AI has to ask before it changes it` : `${name} is no longer marked`);
  },

  /** An AI wants to change the file that is open here. It does not take the keyboard, so that nobody says yes while typing. */
  ask(asks) {
    const box = $('#ask'), q = asks[0], key = q ? q.id + q.diff.length : '';
    if (box.dataset.key === key) return;
    box.dataset.key = key;
    box.hidden = !q;
    if (!q) return box.replaceChildren();
    const answer = (accept, always) => guard(async () => {
      box.querySelectorAll('button').forEach((b) => { b.disabled = true; });
      try { await api('answer_ask', {id: q.id, accept, always}); } finally { box.dataset.key = ''; box.hidden = true; }
      await lookAtDisk(q.who);
    });
    box.replaceChildren(el('div', {className: 'window active'}, el('div', {className: 'title-bar'}, el('div', {className: 'title-bar-text'}, `${q.who} wants to change ${q.path.split('/').pop()}`)),
      el('div', {className: 'window-body has-space'},
        el('p', {}, (q.open ? 'You have this file open. ' : 'You are working on this file. ') + (q.held ? 'You get this change only if you allow it; otherwise it is taken back.' : 'It is changed only if you allow it.')),
        el('pre', {className: 'has-scrollbar', tabIndex: 0}, q.diff.map((l) => el('div', {className: {'+': 'plus', '-': 'minus', '@': 'at'}[l[0]] || ''}, l[0] === '@' ? '⋯' : l || ' '))),
        el('div', {className: 'row'}, el('button', {onclick: () => answer(true, false)}, 'Allow'), el('button', {onclick: () => answer(false, false)}, 'Don’t allow'),
          el('button', {title: `Until the app is closed, ${q.who} may change any file you have open or are working on`, onclick: () => answer(true, true)}, 'Always allow')))));
  },

  draw(people) {
    const others = people.filter((p) => !p.me && !p.away), file = (p) => (p.path ? p.path.split('/').pop() : 'no file open');
    const box = $('#st-people');
    const j = this.joined, lost = this.lost || !!(j && (j.lost || j.ended));
    box.hidden = !GUEST && !this.on;
    box.classList.toggle('bad', lost);
    box.title = j?.ended || '';
    box.textContent = j?.ended ? `Not shared any more: this is your own copy. ${j.ended}` : j?.lost ? `No connection to ${j.host}. Your changes are sent when it is back` : this.lost ? 'Connection lost' : others.length ? 'Here: ' + others.map((p) => `${p.name} (${file(p)})`).join(', ') : GUEST || j ? 'Nobody else is here' : 'Shared: nobody has joined yet';
    const here = others.filter((p) => p.path && p.path === S_.path).map((p) => p.name);
    $('#java-people').textContent = here.length ? here.join(', ') + (here.length > 1 ? ' are' : ' is') + ' in this file too' : '';
  },

  /** The part of the settings window. */
  form() {
    const out = el('div', {id: 'share-form'}), error = el('p', {className: 'bad', hidden: true});
    const draw = (sharing) => {
      this.now = sharing;
      this.on = !!sharing;
      const box = el('input', {type: 'checkbox', id: 'set-share', checked: this.on, onchange: async () => {
        error.hidden = true;
        try {
          draw((await api('share', {on: box.checked, name: name.value})).sharing);
        } catch (e) {
          box.checked = false;
          error.hidden = false;
          error.textContent = e.message;
        }
        if (!this.on) this.draw([]); else this.tick();
        $('#set-share').focus();   // so that Escape still closes the window
      }});
      const guests = el('input', {type: 'checkbox', id: 'share-ai', checked: sharing?.ai, onchange: () => guard(async () => {
        await api('settings', {guest_ai: guests.checked});
        sharing.ai = guests.checked;
      })});
      const name = el('input', {type: 'text', id: 'share-name', maxLength: 20, value: sharing?.name || this.name || '', placeholder: 'Host', disabled: this.on, oninput: () => { this.name = name.value; }});
      out.replaceChildren(el('div', {}, box, el('label', {htmlFor: 'set-share'}, 'Share this project over Wi-Fi')),
        sharing ? el('div', {className: 'share-now'}, el('p', {}, 'On the other computer, on the same Wi-Fi, choose File > Join a friend’s project and type this address, or open it in a browser. With File > Join with my own AI, they work in a copy and use their own Claude Code:'),
          ...(sharing.urls.length ? sharing.urls.map((u) => el('p', {}, el('b', {className: 'share-url'}, u))) : [el('p', {className: 'bad'}, 'This computer is not on a network.')]),
          el('p', {}, 'Code: ', el('b', {className: 'share-code'}, sharing.code)),
          el('div', {}, guests, el('label', {htmlFor: 'share-ai'}, 'Guests may use the AI chats with my account')),
          el('p', {className: 'hint'}, 'What they ask counts for your Claude or Gemini account, and Claude chat costs you money.'))
          : el('div', {className: 'row'}, el('label', {htmlFor: 'share-name'}, 'Your name'), name),
        el('p', {className: 'hint'}, 'Several people can then edit the same code at the same time, also in one file. Guests can change, add and delete the code of this project. '
          + 'They cannot open a terminal, run Gradle or tests, use Claude Code, or see your other files. '
          + 'Those who join with their own AI can do that on their own computer. Their AI asks before it changes a file that somebody has open. '
          + 'When you run tests or Gradle, code that they wrote runs on your computer, and the connection is not encrypted, so share only with people you trust, on a Wi-Fi you trust. '
          + 'It stops when you switch it off or close the app.'), error);
    };
    draw(this.now);
    return out;
  },
};
