'use strict';
// The main window: project tree, the block workspace, the Java editor, and keeping the two in step.

const S_ = {
  info: null,        // server start-up data
  project: null,
  path: null,        // open Java file
  stamp: null,       // identifies the version on disk we last read or wrote
  saved: '',         // its text
  loading: false,    // blocks are being replaced from Java, ignore their events
  seq: 0,            // newest conversion; answers to older ones are dropped
  errors: [],
  tab: 'ftc',
  busy: Promise.resolve(),
  ticks: 0,
  gone: 0,           // how often the open file was not there any more
  work: 0,           // conversions that are under way
};
let ws, cm;

// ---------------------------------------------------------------- palette

const TABS = [['ftc', '★ FTC', '#c8541e'], ['java', 'Java', '#3b78b8'], ['common', 'Common', '#2e7d6b'], ['custom', 'My Blocks', '#c2406b']];
const block = (state) => ({kind: 'block', ...nest(state)});
const label = (text) => ({kind: 'label', text});

/** Palette blocks start out with names that exist in this file and this robot. */
function localize(state) {
  if (Array.isArray(state)) return state.map(localize);
  if (state.type === 'ftc_hw_set') return {...state, fields: Hw.next(ws, state.fields)};
  const out = {...state}, args = Env.specs[state.type]?.args || {};
  for (const [name, arg] of Object.entries(args)) {
    if (!(name in (state.fields || {}))) continue;
    let names = [];
    if (arg.kind === 'name' && arg.sub !== 'any') {
      const types = Env.nameKinds[arg.sub].types;
      names = usable(ws).filter((v) => types.includes(v.type)).map((v) => v.name);
    } else if (arg.kind === 'config') {
      names = Hw.known(ws).filter((d) => d.type === (state.fields.TYPE || 'WebcamName')).map((d) => d.name);
    }
    if (names.length && !names.includes(state.fields[name])) out.fields = {...out.fields, [name]: names[0]};
  }
  if (state.inputs) {
    out.inputs = Object.fromEntries(Object.entries(state.inputs).map(([k, v]) =>
      [k, Object.fromEntries(Object.entries(v).map(([kind, kid]) => [kind, localize(kid)]))]));
  }
  return out;
}

function toolbox(tab) {
  const {categories, palette, robot} = S_.info;
  const cats = [];
  const add = (name, colour, contents) => cats.push({kind: 'category', name, colour, ...(typeof contents === 'string' ? {custom: contents} : {contents})});
  const dynamic = (id) => {   // filled each time it opens
    ws.registerToolboxCategoryCallback('CAT_' + id, () => S_.info.palette[id].map((b) => block(localize(b))));
    return 'CAT_' + id;
  };
  if (tab === 'ftc') {
    add('My Robot', '#2b5d8a', robot.length
      ? robot.flatMap((d) => [label(d.label), ...d.blocks.map(block)])
      : [label('Create a robot configuration to get'), label('ready-made blocks for your devices here.')]);
  }
  for (const [id, [name, colour, where]] of Object.entries(categories)) {
    if (where !== tab || id === 'custom' || !palette[id]) continue;
    add(name, colour, id === 'variables' || id === 'methods' ? id.toUpperCase() : dynamic(id));
  }
  if (tab === 'custom') {
    for (const [id, items] of Object.entries(palette)) {
      if (!id.startsWith('custom:')) continue;
      const first = Env.specs[(Array.isArray(items[0]) ? items[0][0] : items[0]).type];
      add(id.slice(7), first.colour, dynamic(id));
    }
    add('+ New block', '#888888', 'NEWBLOCK');
  }
  return {kind: 'categoryToolbox', contents: cats};
}

function showPalette(tab) {
  const tabs = TABS.filter(([id]) => (id !== 'common' || S_.info.common) && (id !== 'ftc' || !S_.project?.regular));
  if (!tabs.some(([id]) => id === tab)) tab = 'java';
  S_.tab = tab;
  $('#palette-tabs').replaceChildren(...tabs.map(([id, name, colour]) => el('button', {
    role: 'tab', 'aria-selected': String(id === tab), style: `--tab:${colour}`, onclick: () => showPalette(id)}, name)));
  ws.updateToolbox(toolbox(tab));
  document.querySelectorAll('.blocklyToolboxCategory').forEach((row, i) => {
    row.style.borderLeftColor = ws.getToolbox().getToolboxItems()[i].getColour();
  });
}

function variableBlocks() {
  const names = [...new Set(usable(ws).map((v) => v.name))];
  const out = (S_.info.palette.variables || []).map(block);
  if (names.length) out.push(label('In this file'));
  for (const n of names) {
    out.push(block({type: 'java_name', fields: {NAME: n}}));
    if (names.length < 25) out.push(block({type: 'java_set', fields: {VAR: n, OP: '='}, inputs: {VALUE: {shadow: {type: 'java_number', fields: {V: '0'}}}}}));
  }
  return out;
}

function methodBlocks() {
  const out = (S_.info.palette.methods || []).map(block);
  const mine = ws.getAllBlocks(false).filter((b) => b.type === 'java_method' && !['runOpMode', 'init', 'loop', 'start', 'stop', 'init_loop'].includes(b.getFieldValue('NAME')));
  if (mine.length) out.push(label('In this file'));
  for (const m of mine) {
    // Commas inside <...> belong to a type, not to the list of parameters.
    const params = m.getFieldValue('PARAMS').replace(/<[^()]*>/g, '').trim();
    const state = {fields: {NAME: m.getFieldValue('NAME')}, extraState: {n: params ? params.split(',').length : 0, o: 0}};
    out.push(block({type: 'java_call_stmt', ...state}));
    if (m.getFieldValue('TYPE') !== 'void') out.push(block({type: 'java_call', ...state}));
  }
  return out;
}

// ---------------------------------------------------------------- blocks -> Java

const rootBlock = () => ws.getTopBlocks(false).find((b) => b.type === 'java_file');

/** Runs file work one piece at a time, in order. */
function queue(fn) {
  const next = S_.busy.then(fn);
  S_.busy = next.catch(() => {});
  return next;
}

let addImports = false;

const fromBlocks = later(async () => {
  const root = rootBlock(), seq = ++S_.seq;
  if (!root) return;
  if (Apart.pulled && ws.isDragging()) return fromBlocks();   // a function on its way out of its class is still part of it
  if (addImports && !ws.isDragging() && Hw.declare()) return;   // fires a change, which brings us back here
  const state = blockState(false);
  S_.work++;
  try {
    const got = await api('generate', {block: state});
    if (seq !== S_.seq) return;
    if (addImports && got.missing.length) {
      insertImports(got.missing);   // fires a change, which brings us back here
      return;
    }
    setJava(got.text);
    showErrors(got.errors, false);
    checkBlocks();
    save();
  } catch (e) {
    status(e.message, true);
  } finally {
    S_.work--;
  }
}, 60);

function insertImports(names) {
  const root = rootBlock();
  const top = [];
  for (let b = root.getInputTargetBlock('BODY'); b; b = b.getNextBlock()) top.push(b);
  let at = top.filter((b) => b.type === 'java_import').pop() || top.find((b) => b.type === 'java_package');
  Blockly.Events.setGroup(S_.group || true);
  for (const name of names) {
    const b = Blockly.serialization.blocks.append({type: 'java_import', fields: {NAME: name}}, ws, {recordUndo: true});
    (at ? at.nextConnection : root.getInput('BODY').connection).connect(b.previousConnection);
    at = b;
  }
  Blockly.Events.setGroup(false);
  status('Added ' + names.map((n) => 'import ' + n).join(', '));
}

function onBlocks(e) {
  if (e.type === Blockly.Events.SELECTED && e.newElementId) S_.selected = e.newElementId;   // opening a menu clears the selection
  if (S_.loading || e.isUiEvent || !S_.path || e.type === Blockly.Events.FINISHED_LOADING) return;
  if (e.type === Blockly.Events.BLOCK_CHANGE && ['collapsed', 'inline', 'disabled'].includes(e.element)) return;
  Apart.onChange(e);
  addImports = e.recordUndo;   // replayed by undo: leave the imports alone
  S_.group = e.group;
  Hw.onChange(e);
  fromText.cancel();
  fromBlocks();
}

/** Replaces only the part of the Java that differs, so the cursor and scrolling stay put. */
function setJava(text) {
  const old = cm.getValue();
  if (old === text) return;
  let a = 0, z = 0;
  const max = Math.min(old.length, text.length);
  while (a < max && old[a] === text[a]) a++;
  while (z < max - a && old[old.length - 1 - z] === text[text.length - 1 - z]) z++;
  cm.replaceRange(text.slice(a, text.length - z), cm.posFromIndex(a), cm.posFromIndex(old.length - z), 'blocks');
  const from = cm.posFromIndex(a).line, to = cm.posFromIndex(text.length - z).line;
  for (let l = from; l <= Math.min(to, from + 200); l++) {
    const h = cm.addLineClass(l, 'background', 'line-changed');
    setTimeout(() => cm.removeLineClass(h, 'background', 'line-changed'), 900);
  }
  cm.scrollIntoView({from: {line: from, ch: 0}, to: {line: Math.min(to, from + 10), ch: 0}}, 60);
}

// ---------------------------------------------------------------- Java -> blocks

const fromText = later(async () => {
  const text = cm.getValue(), seq = ++S_.seq;
  S_.work++;
  try {
    const got = await api('parse', {text});
    if (seq !== S_.seq) return;
    showErrors(got.errors, !got.block);
    if (got.block) updateBlocks(got.block);
  } catch (e) {
    status(e.message, true);
  } finally {
    S_.work--;
  }
}, 250);

const blockState = (saveIds) => Apart.whole(saveIds);

/** Brings the blocks in line with newly parsed Java, keeping folds, scrolling and loose blocks. */
function updateBlocks(root) {
  if (!rootBlock()) return showBlocks(root, true);
  S_.loading = true;
  Blockly.Events.disable();
  const places = Apart.places();
  let done = false;
  try {
    for (const b of Apart.functions()) Apart.back(b);   // so that the blocks are in the order of the Java
    patch(ws, blockState(true), root);
    done = look(blockState(false)) === look(root);
    Apart.restore(places);
  } catch (e) {
    console.warn('Could not update in place, redrawing.', e);
  } finally {
    Blockly.Events.enable();
    S_.loading = false;
  }
  if (!done) return showBlocks(root, true, places);
  ws.clearUndo();
  Apart.redraw();
  Apart.store();
  checkBlocks();
}

/** Names the methods and classes that are folded, to fold them again after a reload. */
function foldKey(b) {
  const parts = [];
  for (let p = b; p; p = holder(p)) parts.push(p.type + ':' + (p.getFieldValue('NAME') || ''));
  return parts.join('/');
}

/** places: of the functions that were moved out of their class */
function showBlocks(root, keepView, places = Apart.places()) {
  const m = ws.getMetrics();
  const folded = keepView ? new Set(ws.getAllBlocks(false).filter((b) => b.isCollapsed()).map(foldKey)) : new Set();
  const loose = keepView ? ws.getTopBlocks(true).filter((b) => b.type !== 'java_file' && !Apart.marker(b))
    .map((b) => Blockly.serialization.blocks.save(b, {addCoordinates: true})) : [];
  const at = {x: ws.scrollX, y: ws.scrollY};
  S_.loading = true;
  Blockly.Events.disable();
  try {
    ws.clear();
    Blockly.serialization.workspaces.load({blocks: {languageVersion: 0, blocks: [{...nest(root), x: 20, y: 20}, ...loose]}}, ws, {recordUndo: false});
    Apart.restore(places);
    if (folded.size) for (const b of ws.getAllBlocks(false)) if (folded.has(foldKey(b))) b.setCollapsed(true);
  } finally {
    Blockly.Events.enable();
    S_.loading = false;
  }
  ws.clearUndo();
  if (keepView && m.contentHeight) ws.scroll(at.x, at.y);
  else goTop();
  checkBlocks();
  Apart.redraw();
  Apart.store();
}

const goTop = () => ws.scroll(0, 0);   // the file block sits at (20, 20)

function showErrors(errors, pause) {
  for (const e of S_.errors) cm.removeLineClass(e.handle, 'background', 'line-error');
  S_.errors = errors.map((e) => ({...e, handle: cm.addLineClass(Math.min(e.line, cm.lineCount()) - 1, 'background', 'line-error')}));
  const st = $('#st-java');
  st.textContent = errors.length ? `Java: line ${errors[0].line}, ${errors[0].message}` : 'Java: no syntax errors';
  st.classList.toggle('bad', errors.length > 0);
  $('#paused').hidden = !pause;
  if (pause) $('#paused-text').textContent = `Line ${errors[0].line} of the Java is not complete (${errors[0].message}). The blocks come back as soon as it is fixed.`;
}

/** Warns about hardwareMap names that no robot configuration contains, and about broken rules. */
function checkBlocks() {
  const known = new Set(Env.devices.map((d) => d.name)), broken = Rules.check();
  for (const b of ws.getAllBlocks(false)) {
    const name = b.getField('CONFIG') && b.getFieldValue('CONFIG'), out = [...(broken.get(b.id) || [])];
    if (name !== null && name !== false && known.size && !known.has(name)) out.unshift(`“${name}” is not in any robot configuration of this project.`);
    const text = out.join('\n');
    if (text === (b.warned_ || '')) continue;
    b.setWarningText(text || null);
    b.warned_ = text;
  }
  const st = $('#st-rules'), n = broken.size;
  st.hidden = !n;
  st.textContent = n === 1 ? 'Rules: 1 block breaks a rule' : `Rules: ${n} blocks break a rule`;
  st.onclick = () => { const b = ws.getBlockById([...broken.keys()][0]); if (b) { ws.centerOnBlock(b.id); Blockly.common.setSelected(b); } };
}

// ---------------------------------------------------------------- files

function showSaved() {
  const dirty = S_.path && cm.getValue() !== S_.saved;
  $('#st-save').textContent = !S_.path ? '' : dirty ? 'Saving…' : 'Saved';
}

const save = later(() => saveNow().catch((e) => status(e.message, true)), 250);

/** Writes the open file if it changed. */
function saveNow() {
  save.cancel();
  return queue(async () => {
    const path = S_.path, text = cm.getValue();
    if (!path || text === S_.saved) return showSaved();
    const got = await api('write', {path, text, stamp: S_.stamp});
    if (path !== S_.path) return;
    if (got.moved) { follow(got.moved); return save(); }
    if (got.conflict) return conflict(path, text);
    if (got.mine && got.text !== text) {   // somebody else changed other lines: the file now has both
      S_.stamp = got.mine;
      S_.saved = text;
      showSaved();
      return pull(path);
    }
    S_.stamp = got.stamp;
    S_.saved = text;
    showSaved();
  });
}

/** Somebody else renamed or moved the open file. What is typed here goes on in the file with the new name. */
function follow(path) {
  S_.path = path;
  nameFile(path);
  lookForFiles().catch(() => {});
  drawTree();
  status(`Somebody else renamed or moved this file. It is now ${path.split('/').pop()}`);
}

/** Nothing is being typed, dragged or converted, so new text may come in. */
const calm = () => !fromBlocks.pending() && !fromText.pending() && !S_.work && !ws.isDragging() && !Blockly.WidgetDiv.isVisible() && !Blockly.DropDownDiv.isVisible();

/** Brings in what is on the disk, unless the user is in the middle of a change; then it waits for the next time. */
async function pull(path) {
  const text = cm.getValue();
  if (!calm() || text !== S_.saved) return false;
  if ((await api('stamp', {path})).held) return false;   // an AI changed it, and nobody has said yes yet
  const got = await api('read', {path});
  if (path !== S_.path || cm.getValue() !== text || !calm()) return false;
  takeFile(path, got, true);
  return true;
}

async function conflict(path, text) {
  const mine = await dialog('The file changed', el('p', {}, `${path.split('/').pop()} was changed ${GUEST || Share.on ? 'in the same place by someone else' : 'by another program'} while you were editing it. Which version do you want to keep?`),
    [['Keep mine', true], ['Use the other one', false]]);
  if (mine) {
    const got = await api('write', {path, text, stamp: 'force'});
    S_.stamp = got.stamp;
    S_.saved = text;
    showSaved();
  } else if (mine === false) {
    await loadFile(path, true);
  } else {
    S_.asked = text;   // closed without choosing: do not nag until something changes
  }
}

/** Sends pending edits through before the current file goes away. */
async function settle() {
  if (!S_.path) return;
  if (fromBlocks.pending()) {
    fromBlocks.cancel();
    S_.seq++;
    const got = await api('generate', {block: blockState(false)});
    setJava(got.text);
  }
  await saveNow();
}

async function openFile(path) {
  await settle();
  showView('code');   // first, so the blocks can be laid out at their real size
  await queue(() => loadFile(path, false));
}

async function loadFile(path, keepView) {
  takeFile(path, await api('read', {path}), keepView);
}

function takeFile(path, got, keepView) {
  fromBlocks.cancel(); fromText.cancel(); save.cancel();
  S_.seq++;
  const places = Apart.load(path, got);
  Object.assign(S_, {path, stamp: got.stamp, saved: got.text, asked: null});
  Env.hardware = got.hardware;
  $('#welcome').hidden = true;
  cm.operation(() => {
    if (keepView) setJava(got.text);
    else { cm.setValue(got.text); cm.clearHistory(); }
  });
  cm.refresh();
  Blockly.svgResize(ws);
  if (got.block) (keepView ? updateBlocks(got.block) : showBlocks(got.block, false, places));
  else if (!keepView) { S_.loading = true; ws.clear(); ws.clearUndo(); setTimeout(() => { S_.loading = false; }); }
  Hw.touched = new Set(ws.getAllBlocks(false).filter((b) => b.type === 'ftc_hw_set').map((b) => b.id));   // declared with the next change, if need be
  showErrors(got.errors, !got.block);
  nameFile(path);
  showSaved();
  drawTree();
  status('Ready');
}

function nameFile(path) {
  $('#java-title').textContent = path.split('/').pop();
  $('#st-file').textContent = path;
  document.title = path.split('/').pop() + ' - FTC Blocks';
}

/** Notices when Android Studio or git changes the open file. */
async function watch() {
  await Share.tick();   // first: a change by an AI has to wait for an answer
  await lookAtDisk();
  await lookForBlocks().catch((e) => status(e.message, true));
  if ([...Terms, Shell].some((t) => t.running) && ++S_.ticks % 3 === 0) await lookForFiles().catch((e) => status(e.message, true));
  setTimeout(watch, GUEST || Share.on || !$('#ask').hidden ? 600 : 1500);
}

/** Shows files that another program added or removed, when the user comes back to this window. */
async function lookForFiles() {
  const p = S_.project;
  if (!p) return;
  const got = await api('refresh'), list = (x) => [...x.java, ...x.configs, ...x.folders].join('\n');
  if (p !== S_.project || list(got) === list(p)) return;
  S_.project = got;
  drawTree();
}

async function lookAtDisk(who = 'another program') {
  if (S_.path && !document.hidden && !asking()) {
    await queue(async () => {
      const path = S_.path;
      const {stamp, held, moved} = await api('stamp', {path});
      if (path !== S_.path) return;
      if (moved) return follow(moved);
      S_.gone = stamp || cm.getValue() !== S_.saved || !calm() ? 0 : S_.gone + 1;
      if (S_.gone > 1) {   // twice, because some programs replace a file by deleting it first
        closeFile();
        noFile();
        await lookForFiles();
        drawTree();
        return status(`${path.split('/').pop()} was deleted${GUEST || Share.on ? ' by somebody else' : ''}. File > Older versions brings it back`);
      }
      if (held || path !== S_.path || !stamp || stamp === S_.stamp || fromBlocks.pending() || fromText.pending()) return;
      const text = cm.getValue();
      if (text === S_.saved) {
        if (await pull(path)) status(GUEST || Share.on ? 'Somebody else changed this file' : `Reloaded: the file was changed by ${who}.`);
      } else if (GUEST || Share.on) {
        save();   // puts both changes together
      } else if (S_.asked !== text) {
        await conflict(path, text);
      }
    }).catch((e) => status(e.message, true));
  }
}

const Folders = {closed: new Set(), root: null, shown: null};   // folders the user folded

/** Project files as nested folders: {dirs: Map(name -> folder), files: [path]}. A path that ends with / is a folder. */
function folderTree(paths) {
  const root = {dirs: new Map(), files: []};
  for (const path of paths) {
    const parts = path.split('/');
    let at = root;
    for (const dir of parts.slice(0, -1)) {
      if (!at.dirs.has(dir)) at.dirs.set(dir, {dirs: new Map(), files: []});
      at = at.dirs.get(dir);
    }
    if (!path.endsWith('/')) at.files.push(path);
  }
  return root;
}

function drawTree() {
  const box = $('#tree'), p = S_.project, top = box.scrollTop;
  Cfg.drawPicker();
  $('#work-state').textContent = Share.work.includes(S_.path) ? 'On' : 'Off';
  if (!p) return box.replaceChildren(el('p', {}, 'No project is open.'));
  if (Folders.root !== p.root) Object.assign(Folders, {closed: new Set(), root: p.root, shown: null});
  const current = $('#view-config').hidden ? S_.path : Cfg.path;
  if (current && current !== Folders.shown) {   // unfold the way to a newly opened file
    for (const dir of [...Folders.closed]) if (dir === '' || current.startsWith(dir + '/')) Folders.closed.delete(dir);
    Folders.shown = current;
  }
  const byName = (x, y) => x.localeCompare(y, undefined, {sensitivity: 'base', numeric: true});
  const mark = (path) => { const m = Share.marked(path); return m ? el('span', {className: 'work', title: m[1]}, m[0] + ' ') : ''; };
  const more = (name, open) => el('button', {type: 'button', className: 'del more', title: 'More', 'aria-label': `More for ${name}`, 'aria-haspopup': 'menu', onclick: open}, '⋯');
  const file = (path) => el('li', {}, el('button', {
    className: path.endsWith('.xml') ? 'xml' : '', title: path, 'data-path': path, 'aria-current': String(path === current),
    onclick: () => guard(() => (path.endsWith('.xml') ? openConfig : openFile)(path)),
    onkeydown: (e) => { if (e.key === 'Delete') guard(() => deleteFile(path)); if (e.key === 'F2') { e.stopPropagation(); guard(() => renameFile(path)); } },
  }, mark(path), path.split('/').pop()),
  more(path.split('/').pop(), (e) => fileMenu(e, path)),
  el('button', {className: 'del', title: 'Delete', 'aria-label': `Delete ${path.split('/').pop()}`, onclick: () => guard(() => deleteFile(path))}, '✕'));
  const inside = (node, path) => el('ul', {},
    [...node.dirs].sort(([x], [y]) => byName(x, y)).map(([name, sub]) => folder(name, sub, path ? path + '/' + name : name)),
    [...node.files].sort(byName).map(file));
  const folder = (label, node, path) => {
    // Folders that hold nothing but one other folder share a line, as in Android Studio.
    while (path && !node.files.length && node.dirs.size === 1) {
      const [name, sub] = [...node.dirs][0];
      label += '/' + name;
      path += '/' + name;
      node = sub;
    }
    return el('li', {}, el('details', {
      open: !Folders.closed.has(path),
      ontoggle: (e) => { Folders.closed[e.target.open ? 'delete' : 'add'](path); },
    }, el('summary', {title: path || p.root, 'data-dir': path}, label.replaceAll('/', '/\u200b'), more(label, (e) => folderMenu(e, path))), inside(node, path)));
  };
  box.replaceChildren(el('ul', {className: 'folder-tree'}, folder(p.name, folderTree([...p.java, ...p.configs, ...p.folders.map((d) => d + '/')]), '')));
  box.scrollTop = top;
}

function useProject(got) {
  S_.info = {...S_.info, ...got};
  S_.project = got.project;
  const regular = !!got.project?.regular;
  if (regular !== 'regular' in document.documentElement.dataset) S_.tab = regular ? 'java' : 'ftc';
  document.documentElement.toggleAttribute('data-empty', !got.project);
  $('#tab-code').textContent = got.project ? 'Code' : 'Start';
  document.documentElement.toggleAttribute('data-regular', regular);   // hides what is for robots
  Env.nameKinds = S_.info.nameKinds;
  Env.devices = got.project?.devices || [];
  defineBlocks(S_.info.specs);
  showPalette(S_.tab);
  drawTree();
  if (S_.project) guard(() => Share.tick(true));   // the files that are marked
  if (got.blockErrors?.length) say('My Blocks', got.blockErrors.join('\n'));
}

/** Empties the editor. */
function closeFile() {
  fromBlocks.cancel(); fromText.cancel(); save.cancel();
  S_.seq++;
  Object.assign(S_, {path: null, stamp: null, saved: '', loading: true});
  ws.clear();
  ws.clearUndo();
  setTimeout(() => { S_.loading = false; });
  cm.setValue('');
  showErrors([], false);
  $('#java-title').textContent = 'Java';
  $('#st-java').textContent = '';
  $('#st-rules').hidden = true;
  showSaved();
}

/** What the window shows when no file is open. */
function noFile() {
  document.title = S_.project.name + ' - FTC Blocks';
  $('#st-file').textContent = S_.project.root;
  drawWelcome();
}

async function deleteFile(path) {
  needProject();
  if (!path) throw new Error('Open the file you want to delete first.');
  const name = path.split('/').pop(), config = path.endsWith('.xml');
  if (!(await ask('Delete file', `Delete ${name} from the project? A copy is kept in the .ftcblocks/backups folder in your home folder.`, 'Delete', 'Cancel'))) return;
  if (config) { if (Cfg.path === path && Cfg.save.pending()) await Cfg.saveNow(); } else await settle();
  const got = await queue(async () => {   // after any save that is still on its way
    const done = await api('delete', {path});
    if (S_.path === path) closeFile();
    if (Cfg.path === path) Cfg.close();
    return done;
  });
  S_.project = got.project;
  Env.hardware = got.hardware;
  if (!S_.path) noFile();
  if (config) {
    await refreshBlocks();
    checkBlocks();
    if (!Cfg.path) showView('code');
  }
  drawTree();
  status(`Deleted ${name}`);
}

async function openProject(path) {
  if (!path) return;
  Windows.check();
  await settle();
  await showProject(await api('open', {path}));
}

/** After the server opened another project. */
async function showProject(got) {
  Windows.closeAll();
  closeFile();
  Cfg.close();
  Env.hardware = [];
  useProject(got);
  showView('code');
  Tools.close();
  Ai.reset();
  [...Terms, ...Tools.all].forEach((t) => t.reset());
  document.title = got.project.name + ' - FTC Blocks';
  $('#st-file').textContent = got.project.root;
  drawWelcome();
  status(`Opened ${got.project.name}`);
}

/** Lets the user choose a folder. Returns its path, or null. */
async function chooseFolder(title, text, button) {
  if (S_.info.native) return (await api('pick')).path;
  const path = el('input', {type: 'text', spellcheck: false, 'aria-label': 'Folder'});
  const list = el('div', {className: 'folders has-scrollbar'});
  const go = async (to) => {
    try {
      const got = await api('browse', {path: to});
      path.value = got.path;
      const sep = got.path.includes('\\') ? '\\' : '/';
      const join = (d) => (got.path.endsWith(sep) ? got.path : got.path + sep) + d;
      list.replaceChildren(
        ...(got.parent ? [el('button', {type: 'button', onclick: () => go(got.parent)}, '↑ Up one folder')] : []),
        ...got.drives.map((d) => el('button', {type: 'button', onclick: () => go(d)}, '🖴 ' + d)),
        ...got.dirs.map((d) => el('button', {type: 'button', onclick: () => go(join(d))}, '📁 ' + d)));
      list.scrollTop = 0;
    } catch (e) {
      list.replaceChildren(el('p', {className: 'bad'}, e.message));
    }
  };
  await go(S_.project ? S_.project.root : '');
  return dialog(title, el('div', {},
    el('p', {}, text),
    el('div', {className: 'row'}, path, el('button', {type: 'button', onclick: () => go(path.value)}, 'Go')), list),
  [[button, () => path.value], ['Cancel', null]], 520);
}

const chooseProject = async () => openProject(await chooseFolder('Open project', 'Choose your FtcRobotController (or TeamCode) folder, or any folder with Java files.', 'Open this folder'));

/** Regular Java, without a robot: a new folder with a first program in it. */
async function newJavaProject() {
  Windows.check();
  const folder = await chooseFolder('New Java project', 'Choose where to put it. The project gets a folder of its own in there.', 'Put it here');
  if (!folder) return;
  await settle();
  const name = el('input', {type: 'text', spellcheck: false, value: 'MyJavaProject'});
  const error = el('p', {className: 'bad wide', hidden: true});
  const got = await dialog('New Java project', el('div', {className: 'form'}, el('label', {}, 'Name'), name, el('p', {className: 'hint wide'}, 'In ' + folder), error), [['Create', async () => {
    try {
      return await api('new_java', {folder, name: name.value});
    } catch (e) {
      error.hidden = false;
      error.textContent = e.message;
    }
  }], ['Cancel', null]]);
  if (!got) return;
  await showProject(got);
  await openFile(got.project.java[0]);
}

function needProject() {
  if (!S_.project) throw new Error('Open a project first.');
}

/** pkg: the package to suggest */
async function newFile(kind, pkg0) {
  needProject();
  await settle();
  const config = kind === 'config';
  const type = el('select', {}, Object.entries(S_.project.kinds).map(([k, v]) => el('option', {value: k}, v)));
  const name = el('input', {type: 'text', spellcheck: false, value: config ? 'robot' : S_.project.regular ? 'MyClass' : 'MyOpMode'});
  const pkg = el('input', {type: 'text', spellcheck: false, list: 'packages', value: pkg0 ?? newPackage()});
  const error = el('p', {className: 'bad wide', hidden: true});
  const got = await dialog(config ? 'New robot configuration' : 'New Java file', el('div', {className: 'form'},
    config ? null : [el('label', {}, 'Kind'), type],
    el('label', {}, 'Name'), name,
    config ? null : [el('label', {}, 'Package'), pkg, el('datalist', {id: 'packages'}, S_.project.packages.map((p) => el('option', {value: p}))),
      el('p', {className: 'hint wide'}, `The package is the folder. Write a new one, such as ${S_.project.regular ? 'shapes' : 'org.firstinspires.ftc.teamcode.shooter'}, to make a new folder.`)], error),
  [['Create', async () => {
    try {
      return await api('create', {kind: config ? 'config' : type.value, name: name.value.trim(), package: pkg.value.trim()});
    } catch (e) {
      error.hidden = false;
      error.textContent = e.message;
    }
  }], ['Cancel', null]]);
  if (!got) return;
  S_.project = got.project;
  Env.devices = got.project.devices;
  await (config ? openConfig : openFile)(got.path);
  await refreshBlocks();
}

async function combineOpModes() {
  needProject();
  await settle();
  const {files} = await api('opmodes');
  if (files.length < 2) return say('Combine OpModes', 'This project needs at least two files with a TeleOp or Autonomous.');
  const dir = (f) => f.split('/').slice(0, -1).join('/');
  const home = S_.path && files.includes(S_.path) ? dir(S_.path) : dir(files[0]);
  const boxes = files.map((f, i) => ({f, box: el('input', {type: 'checkbox', id: 'cmb' + i, checked: dir(f) === home})}));
  const name = el('input', {type: 'text', value: 'OpModes', spellcheck: false});
  const error = el('p', {className: 'bad', hidden: true});
  const got = await dialog('Combine OpModes', el('div', {},
    el('p', {}, 'The robot still lists every OpMode separately. The chosen files are replaced by one new file; copies are kept in the .ftcblocks/backups folder in your home folder.'),
    el('div', {className: 'folders checks has-scrollbar'}, boxes.map(({f, box}) => el('div', {title: f}, box, el('label', {htmlFor: box.id}, f.slice(S_.project.base.length + 1).replace('org/firstinspires/ftc/', ''))))),
    el('div', {className: 'form'}, el('label', {}, 'Name of the new file'), name), error),
  [['Combine', async () => {
    try {
      return await api('combine', {paths: boxes.filter((b) => b.box.checked).map((b) => b.f), name: name.value.trim()});
    } catch (e) {
      error.hidden = false;
      error.textContent = e.message;
    }
  }], ['Cancel', null]], 520);
  if (!got) return;
  S_.project = got.project;
  S_.path = null;   // the open file may be gone
  await openFile(got.path);
  COMMANDS.collapseClasses();
  status('Combined. Right-click an OpMode, or use View > Expand everything, to unfold it.');
}

/** Looks for robot configurations in any folder, and copies the chosen ones into the project. */
async function findConfigs() {
  needProject();
  const from = await chooseFolder('Find robot configurations', 'Choose a folder. The folders in it are searched as well.', 'Search this folder');
  if (!from) return;
  status('Looking for robot configurations…');
  const {configs, whole} = await api('scan_configs', {path: from});
  status(`Found ${configs.length} robot configuration${configs.length === 1 ? '' : 's'}`);
  const unfinished = whole ? null : el('p', {className: 'bad'}, 'This folder is very big, so not all of it was searched. Choose a smaller folder to see the rest.');
  if (!configs.length) return void await dialog('Find robot configurations', el('div', {}, el('p', {}, `No robot configurations were found in ${from}.`), unfinished));
  const rows = configs.map((c, i) => ({c, box: el('input', {type: 'checkbox', id: 'cfgs' + i, checked: !c.mine, disabled: !!c.mine})}));
  const about = (c) => {
    const n = c.devices.length, some = c.devices.slice(0, 6).join(', ') + (n > 6 ? ', …' : '');
    return `${n} device${n === 1 ? '' : 's'}${n ? ': ' + some : ''}`;
  };
  const all = (on) => rows.forEach((r) => { if (!r.c.mine) r.box.checked = on; });
  const error = el('p', {className: 'bad', hidden: true, role: 'alert'});
  const fresh = rows.filter((r) => !r.c.mine);
  let open = null;
  const show = (c) => (e) => {
    open = S_.project.configs.find((p) => p.split('/').pop() === c.mine);
    e.target.closest('.shade').querySelector('.title-bar-controls button').click();
  };
  const body = el('div', {}, el('p', {}, fresh.length ? 'Choose the ones to copy into this project. The files you found them in are not changed.' : 'All of these are in this project already.'),
    el('div', {className: 'folders found has-scrollbar'}, rows.map(({c, box}) => el('div', {title: c.path}, box, el('label', {htmlFor: box.id, 'aria-label': c.name}), el('label', {htmlFor: box.id, className: 'about'}, el('b', {}, c.name),
      el('span', {className: 'hint'}, c.folder === '.' ? '' : c.folder, c.copies > 1 ? ` (${c.copies} identical copies)` : ''),
      el('span', {className: 'hint'}, c.mine ? `In this project as ${c.mine}` : about(c))),
      c.mine ? el('button', {type: 'button', 'aria-label': `Open ${c.mine}`, onclick: show(c)}, 'Open') : null))),
    fresh.length > 1 ? el('div', {className: 'row'}, el('button', {type: 'button', onclick: () => all(true)}, 'Select all'), el('button', {type: 'button', onclick: () => all(false)}, 'Select none')) : null,
    unfinished, error);
  const got = await dialog(`Found ${configs.length} robot configuration${configs.length === 1 ? '' : 's'}`, body, fresh.length ? [['Add to project', async () => {
    const paths = rows.filter((r) => r.box.checked && !r.c.mine).map((r) => r.c.path);
    try {
      if (!paths.length) throw new Error('Choose at least one.');
      return await api('import_configs', {paths});
    } catch (e) {
      error.hidden = false;
      error.textContent = e.message;
    }
  }], ['Cancel', null]] : [['OK', null]], 600);
  if (open) return openConfig(open);
  if (!got) return;
  S_.project = got.project;
  Env.devices = got.project.devices;
  await openConfig(got.added[0]);
  await refreshBlocks();
  checkBlocks();
  status(`Added ${got.added.map((p) => p.split('/').pop()).join(', ')}`);
}

/** Fetches palettes again, e.g. after the configuration or the user's own blocks changed. */
async function refreshBlocks() {
  const got = await api('blocks');
  S_.info = {...S_.info, ...got};
  Env.devices = S_.project.devices;
  defineBlocks(got.specs);
  showPalette(S_.tab);
}

function drawWelcome() {
  const w = $('#welcome');
  w.hidden = !!S_.path;
  const p = S_.project;
  w.replaceChildren(...[
    el('h1', {}, p ? p.name : 'Program with blocks and Java'),
    el('p', {}, p ? 'Choose a file on the left, or start a new one.' : 'Open the FtcRobotController folder of your robot, or make a new Java project without a robot.'),
    el('div', {className: 'links'}, p
      ? [el('button', {onclick: () => run('new')}, 'New Java file…'), el('button', {onclick: () => run('newFolder')}, 'New folder…'), el('button', {className: 'ftc', onclick: () => run('newConfig')}, 'New robot configuration…')]
      : [el('button', {onclick: () => run('open')}, 'Open project…'), el('button', {onclick: () => run('newJava')}, 'New project…')]),
    !p && S_.info.recent.length ? el('div', {className: 'recent'}, el('h2', {}, 'Recent projects'),
      S_.info.recent.map((r) => el('button', {onclick: () => guard(() => openProject(r))}, r))) : null].filter(Boolean));
}

// ---------------------------------------------------------------- commands

function showView(which) {
  if (which === 'settings') drawSettings();
  if (which === 'join' && $('#view-join').hidden) Share.drawJoin();
  for (const id of ['code', 'config', 'join', 'settings']) {
    $('#tab-' + id).setAttribute('aria-selected', String(id === which));
    $('#view-' + id).hidden = id !== which;
  }
  drawTree();
  if (which === 'code') { Blockly.svgResize(ws); cm.refresh(); } else Blockly.hideChaff();
}

function layout(cls) {
  const v = $('#view-code');
  v.classList.remove('only-blocks', 'only-java');
  if (cls) v.classList.add(cls);
  Blockly.svgResize(ws);
  cm.refresh();
}

const FOLDABLE = ['java_method', 'java_constructor'];

const COMMANDS = {
  open: chooseProject,
  newJava: newJavaProject,
  join: () => { showView('join'); $('#join-address')?.focus(); },
  runProgram: () => Tools.run(),
  new: () => newFile('java'),
  newConfig: () => newFile('config'),
  newFolder: () => newFolder(),
  renameFile: () => renameFile(shownFile()),
  copyFile: () => copyFile(shownFile()),
  moveFile: () => moveFile(shownFile()),
  findConfigs: findConfigs,
  working: () => Share.toggleWork($('#view-config').hidden ? S_.path : null),
  save: async () => { await settle(); status('Saved'); },
  deleteFile: () => deleteFile($('#view-config').hidden ? S_.path : Cfg.path),
  deleteBlock: () => {
    const b = Blockly.common.getSelected() || ws.getBlockById(S_.selected);
    if (!(b instanceof Blockly.BlockSvg) || !b.isDeletable() || b.workspace !== ws) throw new Error('Click the block you want to delete first.');
    b.checkAndDelete();
  },
  rename: () => {
    const b = Blockly.common.getSelected() || (cm.hasFocus() ? null : ws.getBlockById(S_.selected));
    const what = b instanceof Blockly.BlockSvg && b.workspace === ws && named(b);
    if (what) return rename(what);
    if (!S_.path) throw new Error('Open a file first.');
    return renameAt(cm.getCursor());
  },
  undo: () => (!$('#view-config').hidden ? Cfg.undo() : cm.hasFocus() ? cm.undo() : ws.undo(false)),
  redo: () => (!$('#view-config').hidden ? Cfg.redo() : cm.hasFocus() ? cm.redo() : ws.undo(true)),
  viewBoth: () => layout(''),
  viewBlocks: () => layout('only-blocks'),
  viewJava: () => layout('only-java'),
  combine: combineOpModes,
  assistant: () => Ai.toggle(),
  claudeCode: () => Ai.open('code'),
  codex: () => Ai.open('codex'),
  agy: () => Ai.open('agy'),
  gemini: () => Ai.open('gemini'),
  robotLog: () => Tools.open('log'),
  terminal: () => ($('#tools').hidden || Tools.tab !== 'shell' ? Tools.open('shell') : Tools.close()),
  build: () => Tools.gradle('build'),
  robot: () => Tools.gradle('robot'),
  connect: () => Tools.gradle('connect'),
  clean: () => Tools.gradle('clean'),
  otherTask: () => Tools.other(),
  collapseClasses: () => {   // classes inside another class; a file's only class stays open
    ws.getAllBlocks(false).filter((b) => b.type === 'java_class' && b.getSurroundParent()?.type === 'java_class').forEach((b) => b.setCollapsed(true));
    goTop();
  },
  collapse: () => { ws.getAllBlocks(false).filter((b) => FOLDABLE.includes(b.type)).forEach((b) => b.setCollapsed(true)); goTop(); },
  expand: () => ws.getAllBlocks(false).forEach((b) => b.isCollapsed() && b.setCollapsed(false)),
  top: goTop,
  functionsOut: () => { if (!rootBlock()) throw new Error('Open a Java file first.'); showView('code'); Apart.allOut(); },
  functionsBack: () => { if (!rootBlock()) throw new Error('Open a Java file first.'); showView('code'); Apart.allBack(); },
  settings: () => showView('settings'),
  dark: async () => {
    if (theme().dark) return status('This theme is always dark');
    const on = document.documentElement.classList.toggle('dark');
    showDark();
    await api('settings', {dark: on});
  },
  insert: () => {
    needProject();
    if (!rootBlock()) return say('Insert code', 'Open a Java file first.');
    return insertDialog();
  },
  tests: (fresh, rule) => {
    needProject();
    if (!S_.path) return say('Tests', 'Open a Java file first.');
    return testsDialog(typeof fresh === 'string' ? fresh : null, rule);
  },
  custom: () => { needProject(); return customDialog(); },
  history: () => historyDialog($('#view-config').hidden ? S_.path : Cfg.path),
  search: searchDialog,
  git: gitDialog,
  update: updateDialog,
  tutorial: () => Tutorial.choose(),
  firstLesson: () => Tutorial.start(),
  explain: () => explainDialog(Blockly.common.getSelected() || ws.getBlockById(S_.selected)),
  find: async () => {
    const what = await askText('Find a block', 'Text on the block:', S_.find || '');
    if (!what) return;
    S_.find = what;
    const hits = ws.getAllBlocks(true).filter((b) => b.type !== 'java_file' && b.inputList.some((i) => i.fieldRow.some((f) => f.getText().toLowerCase().includes(what.toLowerCase()))));
    if (!hits.length) return status(`Nothing found for “${what}”`);
    const now = hits.indexOf(Blockly.common.getSelected());
    const b = hits[(now + 1) % hits.length];
    for (let p = b; p; p = p.getParent()) if (p.isCollapsed()) p.setCollapsed(false);
    ws.centerOnBlock(b.id);
    Blockly.common.setSelected(b);
    status(`${hits.indexOf(b) + 1} of ${hits.length} for “${what}”. Find again for the next one.`);
  },
  help: () => dialog('How it works', el('div', {},
    el('p', {}, 'Blocks and Java are two views of the same file. Change either one and the other follows; the file is saved as you go, so Android Studio always has your latest code.'),
    el('p', {}, 'Untouched code keeps its exact formatting and comments. Java that has no block of its own appears as a grey “Java” block you can click to edit.'),
    el('p', {}, 'Right-click a block to add a comment, duplicate it or fold it. Loose blocks that are not inside the file block are not part of your code.'),
    el('p', {}, 'Is the program one long stack? Drag a function out of its class, or choose View > Move functions out. It stays part of the class, and you can put it anywhere.'),
    el('p', {}, 'Older versions of your files are kept. File > Older versions shows them and brings them back, also deleted files.'),
    el('p', {}, 'New here? Help > Tutorials shows step by step how to make your first programs. Right-click a block and choose “Explain this block” to read what it does.')), [['OK', true]], 520, {name: 'help', height: 380}),
};

const showDark = () => { if ($('#set-dark')) $('#set-dark').checked = document.documentElement.classList.contains('dark'); $('#dark-state').textContent = document.documentElement.classList.contains('dark') ? 'On' : 'Off'; };

/** What only the host can do: it runs on the computer of the host, or changes which project is open there. */
const HOST_ONLY = new Set(['newJava', 'join', 'git', 'tutorial', 'firstLesson', 'update', 'runProgram', 'findConfigs', 'claudeCode', 'codex', 'agy', 'robotLog', 'terminal', 'robot', 'build', 'connect', 'clean', 'otherTask']);

const run = (name, ...args) => {
  if (GUEST && name === 'open') return status('Only the person who shares this project can open another one');
  if (GUEST && HOST_ONLY.has(name)) return status('Only the person who shares this project can do that, on their computer');
  return guard(() => COMMANDS[name](...args));
};

// ---------------------------------------------------------------- zoom

const zoomJava = (factor) => Sizes.set({text: Sizes.now.text * factor});

/** Pinching a trackpad arrives as Ctrl + wheel, except in the Mac window, which sends gesture events. */
function setUpZoom() {
  document.addEventListener('wheel', (e) => {
    if (!e.ctrlKey) return;
    e.preventDefault();   // never zoom the whole window; Blockly handles its own area
    if (e.target.closest('#java')) zoomJava(Math.exp(-Math.max(-50, Math.min(50, e.deltaY)) / 200));
  }, {passive: false});
  let last = 1;
  document.addEventListener('gesturestart', (e) => { e.preventDefault(); last = 1; });
  document.addEventListener('gesturechange', (e) => {
    e.preventDefault();
    const factor = e.scale / last;
    last = e.scale;
    if (e.target.closest('#java')) return zoomJava(factor);
    if (!e.target.closest('#blockly')) return;
    const at = Blockly.browserEvents.mouseToSvg(e, ws.getParentSvg(), ws.getInverseScreenCTM());
    ws.zoom(at.x, at.y, Math.log(factor) / Math.log(ws.options.zoomOptions.scaleSpeed));
  });
}

// ---------------------------------------------------------------- start

function setUp() {
  showDark();
  Blockly.dialog.setAlert((m, cb) => say('FTC Blocks', m).then(cb));
  Blockly.dialog.setConfirm((m, cb) => ask('FTC Blocks', m).then((v) => cb(!!v)));
  Blockly.dialog.setPrompt((m, v, cb) => askText('FTC Blocks', m, v).then(cb));
  const look = Blockly.Theme.defineTheme('seven', {
    name: 'seven', base: Blockly.Themes.Classic,
    fontStyle: {family: theme().font || '"Segoe UI", "Noto Sans", sans-serif', size: theme().size || 10.5, weight: 'normal'},
    componentStyles: {scrollbarColour: '#b4c3d6', scrollbarOpacity: .9, insertionMarkerColour: '#000', insertionMarkerOpacity: .25},
  });
  reach(theme().renderer);
  ws = Blockly.inject('blockly', {
    toolbox: {kind: 'categoryToolbox', contents: [{kind: 'category', name: ' ', contents: []}]},
    media: 'vendor/blockly/media/', theme: look, renderer: theme().renderer || 'geras', sounds: false, trashcan: true, comments: true,
    grid: {spacing: 24, length: 2, colour: '#d5e0ec', snap: false},
    zoom: {controls: true, wheel: true, pinch: true,   // with move.wheel on: two fingers scroll, pinch (Ctrl + wheel) zooms
      startScale: theme().zoom || .95, maxScale: 2, minScale: .3},
    move: {wheel: true, scrollbars: true, drag: true},
  });
  Blockly.common.setParentContainer(document.body);   // where lists open. Inside the block area, the panes around it would cut long ones off
  ws.getFlyout().getFlyoutScale = () => Sizes.now.blocks / 100;   // zooming the code leaves the menu of blocks as it is
  ws.registerToolboxCategoryCallback('VARIABLES', variableBlocks);
  ws.registerToolboxCategoryCallback('METHODS', methodBlocks);
  ws.registerToolboxCategoryCallback('NEWBLOCK', () => [
    label('Make a block from any line of Java,'), label('on a tab and in a colour you choose.'),
    {kind: 'button', text: 'Make or edit my blocks…', callbackkey: 'custom'}]);
  ws.registerButtonCallback('custom', () => run('custom'));
  ws.addChangeListener(onBlocks);
  // Values have no line of their own in Java, so a comment on them would be lost.
  const item = Blockly.ContextMenuRegistry.registry.getItem('blockComment'), when = item.preconditionFn;
  item.preconditionFn = (scope, e) => (scope.block?.outputConnection ? 'hidden' : when(scope, e));

  cm = CodeMirror($('#java'), {mode: 'text/x-java', lineNumbers: true, indentUnit: 4, matchBrackets: true, autoCloseBrackets: true, styleActiveLine: true,
    extraKeys: {Tab: (c) => (c.somethingSelected() ? c.indentSelection('add') : c.replaceSelection('    ', 'end'))}});
  Complete.setUp();
  setUpZoom();
  BlockMenu.setUp();
  Rules.setUp();
  Apart.setUp();
  cm.getInputField().setAttribute('aria-label', 'Java code');
  cm.on('change', (_, change) => {
    if (change.origin === 'blocks' || change.origin === 'setValue' || !S_.path) return;
    fromBlocks.cancel();
    showSaved();
    fromText();
    save();
  });

  document.addEventListener('click', (e) => {
    const b = e.target.closest('[data-do]');
    if (!b) return;
    document.activeElement?.blur();   // closes the menu
    run(b.dataset.do);
  });
  for (const id of ['code', 'join', 'settings']) $('#tab-' + id).onclick = () => showView(id);
  $('#tab-config').onclick = () => guard(async () => {
    if (!Cfg.path && S_.project?.configs.length) await openConfig(S_.project.configs[0]);
    else { Cfg.draw(); showView('config'); }
  });
  $('#paused-go').onclick = () => { layout(''); cm.setCursor(S_.errors[0].line - 1, 0); cm.scrollIntoView(null, 100); cm.focus(); };
  setUpMenus();
  document.addEventListener('keydown', (e) => {
    if (e.key === 'F1' && !asking() && !e.target.closest('.term')) { e.preventDefault(); return run('explain'); }
    if (e.key === 'F2' && !asking() && !e.target.closest('.term') && (cm.hasFocus() || !e.target.matches('input, textarea'))) {
      e.preventDefault();
      if (cm.hasFocus()) guard(() => renameAt(cm.getCursor())); else run('rename');
      return;
    }
    if (!(e.ctrlKey || e.metaKey) || asking() || e.target.closest('.term')) return;
    if (e.key === 'Enter' && S_.project?.regular && !GUEST) { e.preventDefault(); return run('runProgram'); }
    const step = {z: e.shiftKey ? 'redo' : 'undo', y: 'redo'}[e.key.toLowerCase()];
    if (step && !$('#view-config').hidden && !e.target.closest('#ai')) { e.preventDefault(); return Cfg[step](); }
    if (e.shiftKey && e.key.toLowerCase() === 'f') { e.preventDefault(); return run('search'); }
    const key = {',': 'settings', s: 'save', o: 'open', f: 'find', i: 'assistant', k: 'insert', '`': 'terminal'}[e.key.toLowerCase()];
    if (!key || (key === 'find' && cm.hasFocus())) return;
    e.preventDefault();
    run(key);
  });
  Sizes.setUp();
  window.addEventListener('focus', () => lookForFiles().catch((e) => status(e.message, true)));
  window.addEventListener('beforeunload', (e) => {
    if (S_.path && (fromBlocks.pending() || cm.getValue() !== S_.saved)) e.preventDefault();
  });
}

guard(async () => {
  const web = theme().web;   // the blocks are measured, so their font has to be there first
  if (web) await Promise.race([Promise.all([400, 700].map((w) => document.fonts.load(`${w} 12px ${web}`))), new Promise((r) => setTimeout(r, 3000))]);
  setUp();
  if (GUEST && !TOKEN) await Share.join();
  try {
    S_.info = await api('start');
  } catch (e) {
    if (!GUEST || TOKEN && TOKENS.getItem('token')) throw e;
    await Share.join();   // the host started sharing again, with another code
    S_.info = await api('start');
  }
  if (GUEST) Object.assign(S_.info, {sizes: {}, stay: false}, guestSettings.read());
  Share.now = S_.info.sharing;
  Share.on = !!S_.info.sharing;
  Sizes.set(S_.info.sizes, false);
  BlockMenu.set(S_.info.stay);
  Rules.set(S_.info.rules);
  useProject(S_.info);
  drawWelcome();
  if (S_.project) $('#st-file').textContent = S_.project.root;
  watch();
  if (!GUEST) {
    await Ai.resume();
    for (const t of Tools.all) if (await t.resume()) break;
    await RobotLog.follow(true);
  }
  await openAgain();
});
