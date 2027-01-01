'use strict';
// Older versions of a file, and searching all files.

const diffLines = (diff) => diff.map((l) => el('div', {className: {'+': 'plus', '-': 'minus', '@': 'at'}[l[0]] || ''}, l[0] === '@' ? '⋯' : l || ' '));

/** Shows the older versions of a file, and brings one back. */
async function historyDialog(path) {
  needProject();
  await settle();
  if (Cfg.path && Cfg.save.pending()) await Cfg.saveNow();
  const first = await api('versions', {path});
  const files = [...(path ? [path] : []), ...first.deleted.filter((f) => f !== path)];
  if (!files.length) return say('Older versions', 'Open a file first. Deleted files show up here too.');
  const short = (f) => f.split('/').pop();
  const nameOf = (f) => short(f) + (files.filter((x) => short(x) === short(f)).length > 1 ? ` in ${f.split('/').slice(-2, -1)[0]}` : '');   // a moved file was in several folders
  const pick = el('select', {'aria-label': 'File', onchange: () => guard(() => load())}, files.map((f) => el('option', {value: f}, nameOf(f) + (first.deleted.includes(f) ? ' (deleted)' : ''))));
  const list = el('div', {className: 'folders has-scrollbar', role: 'listbox', 'aria-label': 'Versions'}), diff = el('pre', {className: 'has-scrollbar diff', tabIndex: 0});
  const about = el('p', {className: 'hint'});
  let chosen = null, run = 0;
  const show = async (v, row) => {
    const mine = ++run, got = await api('version', {path: pick.value, id: v.id});
    if (mine !== run) return;
    chosen = v;
    list.querySelectorAll('button').forEach((b) => b.setAttribute('aria-selected', String(b === row)));
    diff.replaceChildren(...(got.diff.length ? diffLines(got.diff) : ['The same as the file is now.']));
  };
  const load = async () => {
    chosen = null;
    const {versions} = pick.value === path ? first : await api('versions', {path: pick.value});
    about.textContent = versions.length ? 'Green lines come back and red lines go away if you restore the version.' : 'There are no older versions of this file yet. One is kept when it changes.';
    const rows = versions.map((v) => el('button', {type: 'button', role: 'option', onclick: (e) => guard(() => show(v, e.currentTarget))}, v.time));
    list.replaceChildren(...rows);
    diff.replaceChildren();
    if (versions.length) await show(versions[0], rows[0]);
  };
  await load();
  const got = await dialog('Older versions', el('div', {}, el('div', {className: 'row'}, pick), about, el('div', {className: 'history'}, list, diff)),
    [['Restore this version', () => (chosen ? {path: pick.value, id: chosen.id, time: chosen.time} : undefined)], ['Close', null]], 820, {name: 'history', height: 620, fresh: true});
  if (!got) return;
  S_.project = (await queue(() => api('restore', {path: got.path, id: got.id}))).project;
  Env.devices = S_.project.devices;
  if (got.path === S_.path) await queue(() => loadFile(got.path, true));
  else await (got.path.endsWith('.xml') ? openConfig : openFile)(got.path);
  drawTree();
  status(`${got.path.split('/').pop()} is again as it was on ${got.time}. The version before this is kept too.`);
}

/** Puts the cursor on a line, and shows its block. */
async function goToLine(path, line, col = 0, size = 0) {
  if (S_.path === path) { await settle(); showView('code'); } else await openFile(path);
  const at = Math.min(line, cm.lineCount()) - 1;
  cm.setSelection({line: at, ch: col}, {line: at, ch: col + size});
  cm.scrollIntoView({line: at, ch: 0}, 80);
  showBlockAt((await api('locate', {text: cm.getValue(), line: at + 1})).way);
}

/** way: from convert.locate */
function showBlockAt(way) {
  let b = way && rootBlock();
  for (const [input, n] of way || []) {
    b = b?.getInputTargetBlock(input);
    for (let i = 0; b && i < n; i++) b = b.getNextBlock();
    if (b?.type === AWAY) b = Apart.of(b);
  }
  if (!b) return;
  for (let p = b; p; p = p.getParent()) if (p.isCollapsed()) p.setCollapsed(false);
  ws.centerOnBlock(b.id);
  Blockly.common.setSelected(b);
}

const Search = {text: '', exact: false};

async function searchDialog() {
  needProject();
  if (Windows.front('search')) return;
  await settle();
  const selected = cm.getSelection();
  const text = el('input', {type: 'text', spellcheck: false, 'aria-label': 'Text to find', value: selected && !selected.includes('\n') ? selected : Search.text});
  const exact = el('input', {type: 'checkbox', id: 'search-exact', checked: Search.exact});
  const list = el('div', {className: 'folders found has-scrollbar'}), count = el('p', {className: 'hint', role: 'status'});
  let run = 0;
  const go = (f) => { const here = Windows.open.get('search'); if (!here?.w) here?.close(); guard(() => (f.path.endsWith('.xml') ? openConfig(f.path) : goToLine(f.path, f.line, f.col, f.size))); };
  const find = later(async () => {
    const mine = ++run;
    Object.assign(Search, {text: text.value, exact: exact.checked});
    const {found} = text.value ? await api('search', {text: text.value, exact: exact.checked}).catch((e) => { count.textContent = e.message; return {}; }) : {found: []};
    if (mine !== run || !found) return;
    const files = new Set(found.map((f) => f.path)).size;
    count.textContent = !text.value ? 'Type what you are looking for.' : !found.length ? 'Nothing found.' : `${found.length}${found.length === 500 ? ' or more' : ''} line${found.length === 1 ? '' : 's'} in ${files} file${files === 1 ? '' : 's'}`;
    let last = '';
    list.replaceChildren(...found.flatMap((f) => {
      const head = f.path === last ? [] : [el('h2', {title: f.path}, f.path.split('/').pop())];
      last = f.path;
      return [...head, el('button', {type: 'button', className: 'hit', onclick: () => go(f)}, el('span', {className: 'time'}, String(f.line)),
        el('code', {}, f.text.slice(0, f.at).trimStart(), el('mark', {}, f.text.slice(f.at, f.at + f.size)), f.text.slice(f.at + f.size)))];
    }));
  }, 150);
  text.oninput = exact.onchange = find;
  find();
  const open = dialog('Find in all files', el('div', {className: 'search'}, text, el('div', {}, exact, el('label', {htmlFor: 'search-exact'}, 'Capital letters count')), count, list),
    [['Open the first', () => { const b = list.querySelector('.hit'); if (b) b.click(); }], ['Close', null]], 640, {name: 'search', height: 600});
  text.select();
  await open;
}
