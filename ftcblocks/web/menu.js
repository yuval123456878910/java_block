'use strict';
// Right-click menus for the Java, the files, text boxes and the terminal, and more choices in the menu of the blocks.
// The app's own window has no menu of the browser, so copy and paste need one here.

const Menu = {
  box: null,

  close() {
    Menu.box?.remove();
    Menu.box = null;
  },

  /** items: [text, shortcut, action, enabled] or null for a line. The focus stays where it is. */
  open(e, items) {
    e.preventDefault();
    e.stopPropagation();
    Menu.close();
    Blockly.hideChaff();
    const box = Menu.box = el('ul', {role: 'menu', className: 'popup'}, items.map((i) => (!i ? el('li', {role: 'separator'}) : el('li', {role: 'menuitem'},
      el('button', {type: 'button', disabled: i[3] === false, tabIndex: -1, onclick: () => { Menu.close(); guard(i[2]); }}, i[0], el('span', {}, i[1] || ''))))));
    box.onpointerdown = box.onmousedown = (x) => x.preventDefault();
    box.oncontextmenu = (x) => x.preventDefault();
    document.body.append(box);
    const r = e.target.getBoundingClientRect(), key = !e.clientX && !e.clientY;   // opened with the menu key
    box.style.left = Math.max(0, Math.min(key ? r.left + 10 : e.clientX, innerWidth - box.offsetWidth - 4)) + 'px';
    box.style.top = Math.max(0, Math.min(key ? r.bottom : e.clientY, innerHeight - box.offsetHeight - 4)) + 'px';
  },

  onKey(e) {
    if (!Menu.box) return;
    const all = [...Menu.box.querySelectorAll('button:not(:disabled)')], at = all.findIndex((b) => b.classList.contains('at'));
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      all[at]?.classList.remove('at');
      all[(at + (e.key === 'ArrowDown' ? 1 : at < 0 ? 0 : -1) + all.length) % all.length].classList.add('at');
    } else if (e.key === 'Enter' && at >= 0) all[at].click();
    else Menu.close();
    if (['ArrowDown', 'ArrowUp', 'Enter', 'Escape'].includes(e.key)) { e.preventDefault(); e.stopPropagation(); }
  },
};

async function clipboardText() {
  try {
    return await navigator.clipboard.readText();
  } catch {
    throw new Error('The clipboard could not be read from the menu. Press Ctrl+V to paste.');
  }
}

async function toClipboard(text) {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    const box = el('textarea', {className: 'offscreen'}), had = document.activeElement;
    box.value = text;
    document.body.append(box);
    box.select();
    const done = document.execCommand('copy');
    box.remove();
    had?.focus();
    if (!done) throw new Error('Copying did not work. Press Ctrl+C instead.');
  }
}

// ---------------------------------------------------------------- the menus

function javaMenu(e) {
  if (!S_.path) return e.preventDefault();
  const at = e.clientX || e.clientY ? cm.coordsChar({left: e.clientX, top: e.clientY}) : cm.getCursor();
  const sel = cm.listSelections()[0], inside = cm.somethingSelected() && CodeMirror.cmpPos(sel.from(), at) <= 0 && CodeMirror.cmpPos(at, sel.to()) <= 0;
  if (!inside) cm.setCursor(at);
  cm.focus();
  const some = cm.somethingSelected(), word = cm.findWordAt(at), name = cm.getRange(word.anchor, word.head), kind = cm.getTokenTypeAt(at) || '';
  const isName = /^[A-Za-z_$][\w$]*$/.test(name) && !/keyword|comment|string|atom|number/.test(kind);
  Menu.open(e, [
    ['Cut', 'Ctrl+X', async () => { await toClipboard(cm.getSelection()); cm.replaceSelection('', null, 'cut'); cm.focus(); }, some],
    ['Copy', 'Ctrl+C', async () => { await toClipboard(cm.getSelection()); cm.focus(); }, some],
    ['Paste', 'Ctrl+V', async () => { cm.replaceSelection(await clipboardText(), null, 'paste'); cm.focus(); }],
    ['Delete', 'Del', () => { cm.replaceSelection(''); cm.focus(); }, some],
    null,
    [isName ? `Rename “${name}”…` : 'Rename…', 'F2', () => renameAt(at), isName],
    ['Show its block', '', () => showBlockOf(name), isName],
    null,
    ['Undo', 'Ctrl+Z', () => cm.undo(), cm.historySize().undo > 0],
    ['Redo', 'Ctrl+Y', () => cm.redo(), cm.historySize().redo > 0],
    ['Select all', 'Ctrl+A', () => { cm.execCommand('selectAll'); cm.focus(); }],
  ]);
}

function showBlockOf(name) {
  S_.find = name;
  const b = ws.getAllBlocks(true).find((x) => x.type !== 'java_file' && x.type !== 'java_import' && x.inputList.some((i) => i.fieldRow.some((f) => f.getText() === name)));
  if (!b) throw new Error(`No block shows “${name}”.`);
  for (let p = b; p; p = p.getParent()) if (p.isCollapsed()) p.setCollapsed(false);
  ws.centerOnBlock(b.id);
  Blockly.common.setSelected(b);
}

function fileMenu(e, path) {
  const dir = path.split('/').slice(0, -1).join('/');
  Menu.open(e, [
    ['Open', 'Enter', () => (path.endsWith('.xml') ? openConfig : openFile)(path)],
    null,
    ['Rename…', 'F2', () => renameFile(path)],
    ['Make a copy…', '', () => copyFile(path)],
    ...(path.endsWith('.java') ? [['Move to another folder…', '', () => moveFile(path)]] : []),
    ...(path.endsWith('.java') ? [[Share.work.includes(path) ? '✓ I’m working on this file' : 'I’m working on this file', '', () => Share.toggleWork(path)]] : []),
    ['Older versions…', '', () => historyDialog(path)],
    ['Copy path', '', () => toClipboard(S_.project.root.includes('\\') ? `${S_.project.root}\\${path.replaceAll('/', '\\')}` : `${S_.project.root}/${path}`)],
    null,
    ['New Java file…', '', () => newFile('java', packageOf(dir))],
    ...(S_.project.regular ? [] : [['New robot configuration…', '', () => newFile('config')]]),
    null,
    ['Delete…', 'Del', () => deleteFile(path)],
  ]);
}

/** The package that a folder of the project stands for, or null if it is not a folder with Java. */
function packageOf(dir) {
  const base = S_.project.base;
  return !base ? dir.replaceAll('/', '.') || null : dir.startsWith(base + '/') ? dir.slice(base.length + 1).replaceAll('/', '.') : null;
}

const TEAM = 'org.firstinspires.ftc.teamcode';   // every robot project has this package
const newPackage = () => (S_.project.regular ? '' : TEAM);

function folderMenu(e, dir) {
  const pkg = packageOf(dir), own = pkg && (S_.project.regular || !(TEAM + '.').startsWith(pkg + '.'));
  Menu.open(e, [
    ['New Java file here…', '', () => newFile('java', pkg)],
    ['New folder here…', '', () => newFolder(pkg)],
    ...(S_.project.regular ? [] : [['New robot configuration…', '', () => newFile('config')]]),
    ...(own ? [null, ['Rename folder…', '', () => renameFolder(dir)], ['Delete folder…', '', () => deleteFolder(dir)]] : []),
  ]);
}

function textMenu(e, box) {
  const some = box.selectionStart !== box.selectionEnd, secret = box.type === 'password';
  Menu.open(e, [
    ['Cut', 'Ctrl+X', () => document.execCommand('cut'), some && !secret && !box.readOnly],
    ['Copy', 'Ctrl+C', () => document.execCommand('copy'), some && !secret],
    ['Paste', 'Ctrl+V', async () => { const text = await clipboardText(); box.focus(); document.execCommand('insertText', false, text); }, !box.readOnly],
    null,
    ['Select all', 'Ctrl+A', () => { box.focus(); box.select(); }],
  ]);
}

function terminalMenu(e) {
  const term = terminalAt(e.target);
  Menu.open(e, [
    ['Copy', 'Ctrl+C', async () => { await toClipboard(term.x.getSelection()); term.x.clearSelection(); }, term.x.hasSelection()],
    ['Paste', 'Ctrl+V', async () => { term.x.paste(await clipboardText()); term.x.focus(); }, term.running],
    null,
    ['Select all', '', () => term.x.selectAll()],
  ]);
}

function onContextMenu(e) {
  const t = e.target;
  if (t.closest('.popup')) return;
  if (t.closest('#java')) return javaMenu(e);
  if (t.closest('.term')) return terminalMenu(e);
  const file = t.closest('#tree [data-path]');
  if (file) return fileMenu(e, file.dataset.path);
  const folder = t.closest('#tree summary');
  if (folder) return folderMenu(e, folder.dataset.dir);
  if (t.matches('input:not([type=color], [type=checkbox]), textarea')) return textMenu(e, t);
  const text = String(getSelection());
  if (text && t.closest('#ai-log, #cfg-side pre')) return Menu.open(e, [['Copy', 'Ctrl+C', () => toClipboard(text)]]);
  e.preventDefault();
}

// ---------------------------------------------------------------- rename

async function renameAt(at) {
  const word = cm.findWordAt(at);
  await rename({name: cm.getRange(word.anchor, word.head), offset: cm.indexFromPos(word.anchor)});
}

/** what: {name, offset} for a place in the Java, {name, kind} for a block. */
async function rename(what) {
  const wanted = await askText('Rename', `New name for “${what.name}”:`, what.name), name = wanted?.trim();
  if (!name || name === what.name) return;
  await settle();
  const path = S_.path, text = cm.getValue();
  const args = {path, text, new: name, name: what.name, kind: what.kind || null, offset: what.offset ?? null};
  let got = await api('rename', args);
  if (got.others?.length) {
    const list = [...new Set(got.others)], more = list.length > 6 ? `, and ${list.length - 6} more` : '';
    if (!(await ask('Rename', `“${what.name}” may also be used here: ${list.slice(0, 6).join(', ')}${more}. Those places are not changed. Rename the rest anyway?`, 'Rename', 'Cancel'))) return;
  } else if (got.files) {
    if (!(await ask('Rename class', `Rename the class “${what.name}” to “${name}” in ${got.files.length} file${got.files.length > 1 ? 's' : ''}${got.moves ? ', and its file as well' : ''}? Copies of the old files are kept in the .ftcblocks/backups folder in your home folder.`, 'Rename', 'Cancel'))) return;
  }
  if (got.files) return showRenamed(await queue(() => api('rename_class', {name: what.name, new: name})), path);
  if (S_.path !== path || cm.getValue() !== text) throw new Error('The file changed in the meantime. Try again.');
  replaceJava(got.text);
  status(`Renamed “${what.name}” to “${name}”. To undo it, click the Java and press Ctrl+Z.`);
}

/** Like typing it: the blocks follow and the file is saved. */
function replaceJava(text) {
  const cursor = cm.getCursor(), old = cm.getValue().split('\n'), lines = text.split('\n');
  cm.operation(() => {
    if (old.length !== lines.length) return cm.replaceRange(text, {line: 0, ch: 0}, {line: cm.lineCount(), ch: 0}, '+rename');
    lines.forEach((line, i) => { if (line !== old[i]) cm.replaceRange(line, {line: i, ch: 0}, {line: i, ch: old[i].length}, '+rename'); });
  });
  cm.setCursor(cursor);
}

/** After files on disk got other names or contents. */
async function showRenamed(got, path) {
  S_.project = got.project;
  const now = got.moved[path] || path;
  if (path) await queue(() => loadFile(now, now === path));
  drawTree();
  status(got.message);
}

async function renameFile(path) {
  const file = path.split('/').pop(), dot = file.lastIndexOf('.'), old = file.slice(0, dot);
  const wanted = await askText('Rename', `New name for ${file}:`, old), name = wanted?.trim().replace(/\.(java|xml)$/, '');
  if (!name || name === old) return;
  await settle();
  if (Cfg.path && Cfg.save.pending()) await Cfg.saveNow();
  const got = await queue(() => api('rename_file', {path, new: name}));
  const config = Cfg.path === path, shown = !$('#view-config').hidden;
  await showRenamed(got, S_.path);
  if (config) { await loadConfig(got.moved[path]); if (shown) showView('config'); }
  Env.devices = S_.project.devices;
}

/** The path of the file that is shown, for the commands of the File menu. */
function shownFile() {
  needProject();
  const path = $('#view-config').hidden ? S_.path : Cfg.path;
  if (!path) throw new Error('Open a file first.');
  return path;
}

async function moveFile(path) {
  if (path.endsWith('.xml')) throw new Error('Robot configurations all have to be in the same folder.');
  const file = path.split('/').pop(), now = packageOf(path.split('/').slice(0, -1).join('/')) || '';
  const pkg = el('input', {type: 'text', spellcheck: false, list: 'move-to', value: now}), error = el('p', {className: 'bad wide', hidden: true, role: 'alert'});
  setTimeout(() => pkg.select());
  await settle();
  const got = await dialog(`Move ${file}`, el('div', {className: 'form'}, el('label', {}, 'To package'), pkg,
    el('datalist', {id: 'move-to'}, S_.project.packages.map((p) => el('option', {value: p}))),
    el('p', {className: 'hint wide'}, `The package is the folder. Write a new one, such as ${newPackage() ? newPackage() + '.' : ''}shooter, to make a new folder. Other files that use this class get the import they need.`), error),
  [['Move', async () => {
    try {
      return await queue(() => api('move_file', {path, package: pkg.value.trim()}));
    } catch (e) {
      error.hidden = false;
      error.textContent = e.message;
    }
  }], ['Cancel', null]]);
  if (got) await showRenamed(got, S_.path);
}

/** pkg: the package to put it in */
async function newFolder(pkg) {
  needProject();
  const inside = pkg ?? ((S_.path && packageOf(S_.path.split('/').slice(0, -1).join('/'))) || newPackage());
  const wanted = (await askText('New folder', `Name of the new folder${inside ? ` in ${inside}` : ''}:`))?.trim();
  if (!wanted) return;
  const got = await api('new_folder', {package: (inside ? inside + '.' : '') + wanted.replace(/[\\/]/g, '.')});
  S_.project = got.project;
  drawTree();
  status(got.message + '. Right-click it to make a file in it');
}

async function renameFolder(dir) {
  const old = dir.split('/').pop(), wanted = (await askText('Rename folder', `New name for the folder ${old}:`, old))?.trim();
  if (!wanted || wanted === old) return;
  await settle();
  await showRenamed(await queue(() => api('rename_folder', {path: dir, new: wanted})), S_.path);
}

async function deleteFolder(dir) {
  const name = dir.split('/').pop(), n = S_.project.java.filter((f) => f.startsWith(dir + '/')).length;
  if (!(await ask('Delete folder', `Delete the folder ${name}${n ? ` and the ${n === 1 ? 'Java file' : n + ' Java files'} in it` : ''}?${n ? ' File > Older versions brings deleted files back.' : ''}`, 'Delete', 'Cancel'))) return;
  await settle();
  const got = await queue(async () => {
    const done = await api('delete_folder', {path: dir});
    if (done.deleted.includes(S_.path)) closeFile();
    return done;
  });
  S_.project = got.project;
  Env.hardware = got.hardware;
  if (!S_.path) noFile();
  drawTree();
  status(got.message);
}

async function copyFile(path) {
  const file = path.split('/').pop(), old = file.slice(0, file.lastIndexOf('.'));
  const wanted = await askText('Make a copy', `Name for the copy of ${file}:`, old + (path.endsWith('.xml') ? '_2' : '2')), name = wanted?.trim().replace(/\.(java|xml)$/, '');
  if (!name) return;
  await settle();
  if (Cfg.path && Cfg.save.pending()) await Cfg.saveNow();
  const got = await api('copy_file', {path, new: name});
  S_.project = got.project;
  await (path.endsWith('.xml') ? openConfig : openFile)(got.path);
  status(got.message);
}

// ---------------------------------------------------------------- blocks

/** What a block names, if it is something of this file: {name, kind} */
function named(b) {
  if (b.type === AWAY && Apart.of(b)) b = Apart.of(b);
  const all = ws.getAllBlocks(false), name = b.getField('NAME') ? b.getFieldValue('NAME') : null;
  if (b.type === 'java_class' || b.type === 'java_constructor') return {name, kind: 'class'};
  if (['java_method', 'java_call', 'java_call_stmt'].includes(b.type)) {
    return !b.state_?.o && all.some((x) => x.type === 'java_method' && x.getFieldValue('NAME') === name) ? {name, kind: 'method'} : null;
  }
  const args = Env.specs[b.type]?.args || {};
  const field = ['java_var', 'java_foreach'].includes(b.type) ? 'NAME' : ['java_count', 'java_count_to'].includes(b.type) ? 'VAR' : Object.keys(args).find((k) => args[k].kind === 'name');
  const v = field && b.getFieldValue(field).replace(/^this\./, '');
  return v && declared(ws).some((x) => x.name === v) ? {name: v, kind: 'variable'} : null;
}

function pasteAfter(b) {
  const p = Blockly.clipboard.paste(Blockly.clipboard.getLastCopiedData(), ws);
  const a = b?.nextConnection, c = p?.previousConnection;
  if (a && c && ws.connectionChecker.canConnect(a, c, false)) a.connect(c);
}

const SHORT_IFS = {rule_allow: 'true', rule_refuse: 'false', rule_return: null, rule_continue: null, rule_leave: null};

/** Turns a block such as "return 0 only if …" into an if block with a return in it. In Java it gets { }, which keeps it that way. */
function expandIf(b) {
  const make = (state) => Blockly.serialization.blocks.append(state, ws, {recordUndo: true});
  const move = (from, to) => { const kid = from.connection.targetBlock(); if (kid) to.connection.connect(kid.outputConnection); };
  Blockly.Events.setGroup(true);
  try {
    const at = b.getRelativeToSurfaceXY(), value = SHORT_IFS[b.type];
    const out = make({type: 'java_if', x: at.x, y: at.y, inputs: {DO0: {block: {type: 'java_return', ...(value ? {inputs: {VALUE: {block: {type: 'java_bool', fields: {V: value}}}}} : {})}}}});
    let place = out.getInput('IF0');
    if (b.type === 'rule_continue') {
      const not = make({type: 'java_not'});
      place.connection.connect(not.outputConnection);
      place = not.getInput('A');
    }
    move(b.getInput('COND'), place);
    if (b.type === 'rule_return') move(b.getInput('VALUE'), out.getInputTargetBlock('DO0').getInput('VALUE'));
    if (b.getCommentText()) out.setCommentText(b.getCommentText());
    const above = b.previousConnection.targetConnection;
    b.unplug(true);
    if (above) above.connect(out.previousConnection);   // what was below comes after it
    b.dispose(false);
    Blockly.common.setSelected(out);
  } finally {
    Blockly.Events.setGroup(false);
  }
}

/** The menu of a block opens when the right mouse button goes down. It has to fit in the window, and letting that button go may not choose what is under it. */
function keepMenuSafe() {
  const div = Blockly.WidgetDiv.getDiv();
  for (const kind of ['pointerup', 'mouseup', 'click']) div.addEventListener(kind, (e) => { if (e.button === 2 && e.target.closest('.blocklyContextMenu')) e.stopPropagation(); }, true);
  new MutationObserver(() => {
    const menu = div.querySelector('.blocklyContextMenu');
    if (!menu) return;
    const room = innerHeight - 8, now = menu.getBoundingClientRect();
    if (now.height > room && menu.style.maxHeight !== room + 'px') Object.assign(menu.style, {maxHeight: room + 'px', overflowY: 'auto'});
    const box = menu.getBoundingClientRect(), by = Math.round(box.top < 4 ? 4 - box.top : Math.min(0, innerHeight - 4 - box.bottom));
    if (by) div.style.top = parseFloat(div.style.top || 0) + by + 'px';
  }).observe(div, {childList: true, subtree: true, attributes: true, attributeFilter: ['style']});
}

function setUpMenus() {
  keepMenuSafe();
  const {registry, ScopeType} = Blockly.ContextMenuRegistry;
  const add = (id, weight, scopeType, displayText, preconditionFn, callback) => registry.register({id, weight, scopeType, displayText, preconditionFn, callback});
  const onBlock = (when = () => true) => (s) => (s.block.isInFlyout ? 'hidden' : when(s.block) ? 'enabled' : 'disabled');
  const copied = () => !!Blockly.clipboard.getLastCopiedData();
  add('explainBlock', .05, ScopeType.BLOCK, 'Explain this block', () => 'enabled', (s) => guard(() => explainDialog(s.block)));
  add('cutBlock', .1, ScopeType.BLOCK, 'Cut', onBlock((b) => b.isDeletable()), (s) => { Blockly.clipboard.copy(s.block); s.block.checkAndDelete(); });
  add('copyBlock', .2, ScopeType.BLOCK, 'Copy', onBlock((b) => b.isDeletable()), (s) => Blockly.clipboard.copy(s.block));
  add('pasteBlock', .3, ScopeType.BLOCK, 'Paste below', (s) => (s.block.isInFlyout || !s.block.nextConnection ? 'hidden' : copied() ? 'enabled' : 'disabled'), (s) => pasteAfter(s.block));
  add('insertBelow', .35, ScopeType.BLOCK, 'Insert code below…', (s) => (s.block.isInFlyout || !s.block.nextConnection ? 'hidden' : 'enabled'), (s) => { S_.selected = s.block.id; run('insert'); });
  add('renameBlock', .4, ScopeType.BLOCK, (s) => `Rename “${named(s.block).name}”…`, (s) => (!s.block.isInFlyout && named(s.block) ? 'enabled' : 'hidden'), (s) => guard(() => rename(named(s.block))));
  const isTest = (b) => !!b.getInputTargetBlock('BODY')?.getDescendants(false).some((d) => d.type === 'java_check');
  add('testBlock', .5, ScopeType.BLOCK, (s) => `Test “${s.block.getFieldValue('NAME')}” with a form…`, (s) => (!s.block.isInFlyout && s.block.type === 'java_method' && !['runOpMode', 'main'].includes(s.block.getFieldValue('NAME')) && !isTest(s.block) ? 'enabled' : 'hidden'),
    (s) => run('tests', s.block.getFieldValue('NAME')));
  add('expandIf', .38, ScopeType.BLOCK, 'Expand into an if block', (s) => (!s.block.isInFlyout && s.block.type in SHORT_IFS ? 'enabled' : 'hidden'), (s) => expandIf(s.block));
  const owner = (b) => { while (b && b.type !== 'java_method') b = b.getSurroundParent(); return b; };
  add('testRule', .5, ScopeType.BLOCK, 'Test this rule…', (s) => (!s.block.isInFlyout && s.block.type === 'rule_ensure' && owner(s.block) ? 'enabled' : 'hidden'), (s) => run('tests', owner(s.block).getFieldValue('NAME'), 'rule'));
  const testable = (s) => !s.block.isInFlyout && s.block.type === 'java_method' && holder(s.block) && !['runOpMode', 'main'].includes(s.block.getFieldValue('NAME'));
  add('testFunction', .51, ScopeType.BLOCK, (s) => `Write a test function for “${s.block.getFieldValue('NAME')}”`, (s) => (testable(s) && !isTest(s.block) ? 'enabled' : 'hidden'), (s) => guard(() => writeTest(s.block)));
  add('testSelf', .52, ScopeType.BLOCK, (s) => (isTest(s.block) ? `Run the test “${s.block.getFieldValue('NAME')}”` : `Use “${s.block.getFieldValue('NAME')}” as a test for other functions`), (s) => (testable(s) && !s.block.getFieldValue('PARAMS').trim() ? 'enabled' : 'hidden'), (s) => guard(() => {
    const name = s.block.getFieldValue('NAME');
    if (!isTest(s.block) && !/^[Bb]oolean$/.test(s.block.getFieldValue('TYPE').trim())) throw new Error(`Put a “check that” block in ${name} first. It is in the Java tab, under Methods. What you put in it has to be true.`);
    return run('tests', name, 'test');
  }));
  add('pasteHere', .1, ScopeType.WORKSPACE, 'Paste', (s) => (s.workspace !== ws ? 'hidden' : copied() ? 'enabled' : 'disabled'), () => pasteAfter(null));

  document.addEventListener('contextmenu', (e) => { if (!e.target.closest('#blockly, .blocklyWidgetDiv, .blocklyDropDownDiv') || e.target.matches('input, textarea')) onContextMenu(e); }, true);
  document.addEventListener('pointerdown', (e) => { if (!e.target.closest('.popup')) Menu.close(); }, true);
  document.addEventListener('keydown', Menu.onKey, true);
  document.addEventListener('wheel', Menu.close, {capture: true, passive: true});
  window.addEventListener('blur', Menu.close);
  window.addEventListener('resize', Menu.close);
}
