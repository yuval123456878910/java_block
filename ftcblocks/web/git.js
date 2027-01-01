'use strict';
// Git and GitHub in one window: save a version, get the changes of the team, send mine.

async function gitDialog() {
  needProject();
  if (Windows.front('git')) return;
  await settle();
  if (Cfg.path && Cfg.save.pending()) await Cfg.saveNow();
  const body = el('div', {id: 'git', onkeydown: (e) => {   // Enter presses the button that belongs to the field, instead of Close
    if (e.key !== 'Enter' || !e.target.matches('input')) return;
    e.preventDefault();
    e.stopPropagation();
    if (e.target.type === 'text') [...body.querySelectorAll('button')].find((b) => e.target.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING)?.click();
  }}), said = el('p', {role: 'status', hidden: true});
  let now = await api('git'), busy = false, text = '';
  const tell = (t, bad) => { said.hidden = !t; said.textContent = t; said.className = bad ? 'bad' : 'ok'; };

  /** One step; draws the window again with how things are after it. */
  const act = async (what, args, waiting, done) => {
    if (busy) return;
    busy = true;
    body.querySelectorAll('button, input').forEach((b) => { b.disabled = true; });
    tell(waiting);
    try {
      await settle();
      if (Cfg.path && Cfg.save.pending()) await Cfg.saveNow();
      const got = await api('git_do', {what, ...args});
      now = got.status;
      busy = false;
      draw();
      if (got.conflicts) return choose(got.conflicts);
      tell(got.text || done);
      if (what === 'save') text = '';
      if (what === 'get') { await lookForFiles(); await lookNow(); }
    } catch (e) {
      busy = false;
      now = await api('git').catch(() => now);
      draw();
      tell(e.message, true);
    }
  };

  /** The open file may be another one now. */
  const lookNow = async () => {
    if (S_.path && !S_.project.java.includes(S_.path)) { closeFile(); drawWelcome(); } else if (S_.path) await queue(() => loadFile(S_.path, true));
    if (Cfg.path && S_.project.configs.includes(Cfg.path)) await loadConfig(Cfg.path);
    drawTree();
  };

  const choose = (files) => {
    tell('');
    const some = (prefer) => act('get', {prefer}, 'Putting the changes together…');
    body.prepend(el('div', {className: 'share-now'}, el('p', {}, el('b', {}, 'You and your team changed the same lines'), ` in ${files.map((f) => f.split('/').pop()).join(', ')}. Nothing was changed yet. Which lines should win? All other changes of both are kept.`),
      el('div', {className: 'row'}, el('button', {type: 'button', onclick: () => some('mine')}, 'Mine'), el('button', {type: 'button', onclick: () => some('theirs')}, 'Those of the team'))));
  };

  const part = (title, ...kids) => el('section', {}, el('h2', {}, title), ...kids);
  const button = (name, fn, off) => el('button', {type: 'button', disabled: off, onclick: fn}, name);

  const draw = () => {
    if (!now.installed) return body.replaceChildren(el('p', {}, 'Git is not installed on this computer. Get it from git-scm.com, then start FTC Blocks again.'));
    if (!now.repo) {
      return body.replaceChildren(el('p', {}, 'Git keeps versions of your whole project, and GitHub shares them with your team over the internet.'),
        button('Start keeping versions of this project', () => act('start', {}, 'Starting…', 'Ready. Save your first version.')));
    }
    const boxes = now.changes.map((c, i) => ({c, box: el('input', {type: 'checkbox', id: 'git' + i, checked: true})}));
    const what = el('input', {type: 'text', 'aria-label': 'What did you change?', placeholder: 'What did you change?', maxLength: 200, value: text, oninput: () => { text = what.value; }});
    const name = el('input', {type: 'text', id: 'git-name'}), mail = el('input', {type: 'text', id: 'git-mail'});
    const address = el('input', {type: 'text', id: 'git-address', spellcheck: false, placeholder: 'https://github.com/our-team/robot', value: now.official ? '' : now.address || ''});
    const linked = now.address && !now.official;
    const connect = el('div', {}, el('p', {}, now.official ? 'This project still belongs to the repository of FIRST, where you cannot send your code. Make an empty repository of your own on github.com, and paste its address here.'
      : 'Make an empty repository on github.com (without a README), and paste its address here. Choose “private” there if other teams should not see your code.'),
    el('div', {className: 'row'}, address, button('Connect', () => act('connect', {address: address.value}, 'Connecting…', 'Connected.'))));
    body.replaceChildren(
      part('1. Save a version', now.who ? '' : el('div', {}, el('p', {}, 'Your name and e-mail address go with each version. Everybody who can see the repository can see them.'),
        el('div', {className: 'form'}, el('label', {htmlFor: 'git-name'}, 'Name'), name, el('label', {htmlFor: 'git-mail'}, 'E-mail'), mail),
        button('Remember', () => act('who', {name: name.value, email: mail.value}, '', 'Remembered for this project.'))),
      now.changes.length ? el('div', {className: 'folders checks has-scrollbar'}, boxes.map(({c, box}) => el('div', {title: c.path}, box, el('label', {htmlFor: box.id}, `${c.path.split('/').pop()} (${c.kind})`)))) : el('p', {}, 'Nothing changed since the last version.'),
      now.changes.length ? el('div', {className: 'row'}, what, button('Save version', () => act('save', {text: what.value, paths: boxes.filter((b) => b.box.checked).map((b) => b.c.path)}, 'Saving…', 'Saved on this computer. Send it to share it.'), !now.who)) : ''),
      part('2. Share with your team', linked ? el('div', {}, el('p', {}, el('b', {}, now.address), now.branch ? `, branch ${now.branch}` : '', now.ahead === null ? '' : `. ${now.ahead ? `${now.ahead} not sent yet` : 'Everything is sent'}`),
        el('div', {className: 'row'}, button('Get the team’s changes', () => act('get', {}, 'Getting…')), button('Send mine', () => act('send', {}, 'Sending…', 'Sent. Your team can get it now.'))),
        el('details', {}, el('summary', {}, 'Use another repository'), connect)) : connect),
      now.log.length ? part('Last versions', el('div', {className: 'folders has-scrollbar log'}, now.log.map((l) => el('p', {}, el('b', {}, l.text), el('span', {className: 'hint'}, ` ${l.who}, ${l.when}`))))) : '');
  };
  draw();
  // While somebody works in the app, the list of changes stays up to date. Not while this window is used, so that nothing moves under the mouse.
  const timer = setInterval(async () => {
    if (busy || body.ownerDocument.hasFocus() && body.contains(body.ownerDocument.activeElement)) return;
    const got = await api('git').catch(() => null);
    if (!got || busy || !body.isConnected || JSON.stringify(got) === JSON.stringify(now)) return;
    now = got;
    draw();
  }, 4000);
  await dialog('Git and GitHub', el('div', {}, body, said), [['Close', null]], 600, {name: 'git', height: 560});
  clearInterval(timer);
}
