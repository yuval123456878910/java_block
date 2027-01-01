'use strict';
// Functions that the user moved out of their class, to place them anywhere on the work area. They stay part of the class: a marker (a block of the type
// app_away) keeps their place in it, and the program is written as if the function were still there. Where they lie is remembered for each file.

const AWAY = 'app_away', FUNCTIONS = ['java_method', 'java_constructor'];

/** The block around this one. For a function that was moved out, that is the class with its marker. */
const holder = (b) => b.getSurroundParent() || Apart.marker(b)?.getSurroundParent() || null;

/** Whether a block is part of the program, and not loose. */
function inFile(b) {
  for (let root = b.getRootBlock(), n = 0; root && n < 50; root = Apart.marker(root)?.getRootBlock(), n++) if (root.type === 'java_file') return true;
  return false;
}

const Apart = {
  pulled: null,    // a function that is being dragged out of its class
  saved: '[]',     // the places as they were last stored
  lines: null,
  tall: new Map(),   // where the functions ended when they were last looked at: {id: {top, bottom}}

  markers: () => ws.getBlocksByType(AWAY).filter((m) => !m.isInsertionMarker()),
  marker: (b) => (FUNCTIONS.includes(b.type) ? Apart.markers().find((m) => m.state_.id === b.id) || null : null),
  /** The function that a marker stands for. */
  of: (m) => { const b = ws.getBlockById(m.state_.id); return b && !b.getParent() ? b : null; },

  /** The state of the program for the server: each marker is replaced by its function. */
  whole(saveIds) {
    const save = (b) => Blockly.serialization.blocks.save(b, {addCoordinates: false, addNextBlocks: b.type === 'java_file', saveIds: true});
    const walk = (x, depth) => {
      if (!x) return x;
      if (x.type === AWAY) {
        const b = depth < 20 && ws.getBlockById(x.extraState.id), next = walk(x.next?.block, depth);
        if (!b || b.getParent()) return next;
        return {...walk(save(b), depth + 1), next: next && {block: next}};
      }
      const out = {...x};
      if (!saveIds) delete out.id;
      if (x.inputs) out.inputs = Object.fromEntries(Object.entries(x.inputs).map(([k, v]) => [k, Object.fromEntries(Object.entries(v).map(([kind, kid]) => [kind, walk(kid, depth)]).filter(([, kid]) => kid))]).filter(([, v]) => v.block || v.shadow));
      if (x.next) { const next = walk(x.next.block, depth); if (next) out.next = {block: next}; else delete out.next; }
      return out;
    };
    return unnest(walk(save(rootBlock()), 0));
  },

  /** All functions of the program, in the order of the Java. */
  functions() {
    const out = [], root = rootBlock();
    const walk = (top, depth) => {
      for (const d of top.getDescendants(true)) {
        if (FUNCTIONS.includes(d.type)) out.push(d);
        const b = d.type === AWAY && depth < 20 && Apart.of(d);
        if (b) walk(b, depth + 1);
      }
    };
    if (root) walk(root, 0);
    return out;
  },

  key(b) {
    const parts = [b.getFieldValue('PARAMS')];
    for (let p = b; p; p = holder(p)) if (p.getField('NAME')) parts.push(p.getFieldValue('NAME'));
    return parts.join('/');
  },

  /** Where the functions lie that were moved out. n: the number of the function, in case it gets another name. */
  places() {
    const all = this.functions();
    return all.map((b, n) => ({b, n})).filter(({b}) => this.marker(b)).map(({b, n}) => {
      const at = b.getRelativeToSurfaceXY();
      return {key: this.key(b), n, of: all.length, x: Math.round(at.x), y: Math.round(at.y)};
    });
  },

  /** Puts a marker in the place of a function. The function itself stays where it is on the screen, and can then be moved. */
  out(b) {
    const above = b.previousConnection.targetConnection;
    if (!above) return;
    b.unplug(true);
    this.mark(b, above);
  },

  mark(b, above) {
    const m = Blockly.serialization.blocks.append({type: AWAY, extraState: {id: b.id}}, ws, {recordUndo: Blockly.Events.getRecordUndo()});
    above.connect(m.previousConnection);
    return m;
  },

  /** Puts a function back in the place of its marker. */
  back(b) {
    const m = this.marker(b), above = m?.previousConnection.targetConnection;
    if (!above) return;
    m.dispose(true);
    above.connect(b.previousConnection);
  },

  /** Without undo or events, for when the program is loaded again or changed from the Java. */
  restore(places) {
    if (!places.length) return;
    const all = this.functions(), todo = new Set(places), found = [];
    const take = (p, b) => { if (b && todo.has(p) && !found.some((f) => f.b === b)) { todo.delete(p); found.push({p, b}); } };
    for (const p of places) take(p, all.find((b) => this.key(b) === p.key && !found.some((f) => f.b === b)));
    for (const p of places) if (p.of === all.length) take(p, all[p.n]);   // it was given another name
    for (const {p, b} of found) {
      this.out(b);
      const at = b.getRelativeToSurfaceXY();
      b.moveBy(p.x - at.x, p.y - at.y);
    }
    // Blockly lets other blocks connect to new blocks a moment after they were made, but only to the ones that are in the file block then.
    setTimeout(() => { for (const {b} of found) if (!b.disposed) b.setConnectionTracking(true); }, 5);
  },

  /** A free place next to the program. */
  place(b) {
    Blockly.renderManagement.triggerQueuedRenders(ws);
    const rects = ws.getTopBlocks(false).filter((t) => t !== b).map((t) => t.getBoundingRectangle()), me = b.getBoundingRectangle(), gap = 30;
    const w = me.right - me.left, h = me.bottom - me.top, root = rootBlock().getBoundingRectangle();
    let x = root.right + 2 * gap, y = root.top;
    for (let i = 0; i < 2000; i++) {
      const hit = rects.find((r) => r.left < x + w + gap && r.right + gap > x && r.top < y + h + gap && r.bottom + gap > y);
      if (!hit) break;
      y = hit.bottom + gap;
      if (y > root.top + 700) { y = root.top; x = Math.max(x + 60, hit.right + 2 * gap); }
    }
    b.moveBy(x - me.left, y - me.top);
  },

  group(fn) {
    const had = Blockly.Events.getGroup();
    if (!had) Blockly.Events.setGroup(true);
    try { fn(); } finally { if (!had) Blockly.Events.setGroup(false); }
  },

  /** The command for one function. */
  takeOut(b) { this.group(() => { this.out(b); this.place(b); }); this.show(b); },

  allOut() {
    const todo = this.functions().filter((b) => !this.marker(b) && b.previousConnection.isConnected());
    if (!todo.length) return status(this.markers().length ? 'All functions are out of their class already' : 'This file has no functions');
    this.group(() => { todo.forEach((b) => this.out(b)); todo.forEach((b) => this.place(b)); });
    this.fit();
    status('The functions are next to the class now. Drag them where you like; they are still part of it');
  },

  allBack() {
    const todo = this.functions().filter((b) => this.marker(b));
    if (!todo.length) return status('All functions are in their class');
    this.group(() => todo.forEach((b) => this.back(b)));
    Blockly.renderManagement.triggerQueuedRenders(ws);
    ws.setScale(ws.options.zoomOptions.startScale);
    goTop();
    status('The functions are back in their class');
  },

  /** A loose function becomes part of the class. */
  adopt(b) {
    const home = ws.getBlocksByType('java_class', true).find(inFile);
    if (!home) throw new Error('This file has no class.');
    this.group(() => {
      let at = home.getInput('BODY').connection;
      for (let k = at.targetBlock(); k; k = k.getNextBlock()) at = k.nextConnection;
      this.mark(b, at);
    });
  },

  /** Zooms out until everything is in view, but not so far that it cannot be read. */
  fit() {
    const scale = ws.scale;
    Blockly.renderManagement.triggerQueuedRenders(ws);
    ws.zoomToFit();
    if (ws.scale <= scale && ws.scale >= .45) return;
    ws.setScale(Math.max(.45, Math.min(scale, ws.scale)));
    goTop();
  },

  show(b) {
    ws.centerOnBlock(b.id);
    Blockly.common.setSelected(b);
  },

  // ---- what the user does with the mouse and the keyboard

  /** Before other things look at a change. */
  onChange(e) {
    if (!e.recordUndo) return;   // undo has done all of it already
    if (e.type === Blockly.Events.BLOCK_MOVE && e.oldParentId && !e.newParentId) {
      const b = ws.getBlockById(e.blockId), from = ws.getBlockById(e.oldParentId);
      if (b && from && FUNCTIONS.includes(b.type) && !this.marker(b) && inFile(from) && ws.isDragging()) this.pulled = {id: b.id, from: from.id, input: e.oldInputName, group: e.group};
    }
    if (e.type === Blockly.Events.BLOCK_MOVE && e.newParentId) {   // dragged into a class: then it needs no marker
      const b = ws.getBlockById(e.blockId);
      for (let k = b && !ws.isDragging() ? b : null; k; k = k.getNextBlock()) {
        const m = this.marker(k);
        if (m && k.getRootBlock().type === 'java_file') this.as(e.group, () => m.dispose(true));
      }
    }
    if (e.type === Blockly.Events.BLOCK_DELETE) this.deleted(e);
  },

  as(group, fn) {
    const had = Blockly.Events.getGroup();
    Blockly.Events.setGroup(group || true);
    try { fn(); } finally { Blockly.Events.setGroup(had); }
  },

  /** A function and its marker go together. */
  deleted(e) {
    const ids = new Set(e.ids), gone = [];
    const walk = (x) => {
      if (!x) return;
      if (x.type === AWAY) gone.push(x.extraState.id);
      for (const v of Object.values(x.inputs || {})) walk(v.block);
      walk(x.next?.block);
    };
    walk(e.oldJson);
    this.as(e.group, () => {
      for (const m of this.markers()) if (ids.has(m.state_.id)) m.dispose(true);
      for (const id of gone) {
        const b = ws.getBlockById(id);
        if (b && !b.getParent() && !this.marker(b) && !this.pulled) b.dispose(true);
      }
    });
  },

  /** After a function was dragged out of its class: it stays part of the class, and the blocks that came along go back. */
  dropped() {
    const p = this.pulled;
    if (!p || ws.isDragging()) return;
    this.pulled = null;
    const b = ws.getBlockById(p.id), from = ws.getBlockById(p.from);
    if (!b || !from || b.getParent() || this.marker(b)) return;   // thrown away, or dropped in another place
    const above = p.input ? from.getInput(p.input)?.connection : from.nextConnection;
    if (!above) return;
    this.as(p.group, () => {
      const rest = b.getNextBlock();
      if (rest) rest.unplug(false);
      const m = this.mark(b, above);
      if (rest) {
        let end = m;
        while (end.getNextBlock()) end = end.getNextBlock();
        end.nextConnection.connect(rest.previousConnection);
      }
    });
    status(`${b.getFieldValue('NAME')} is still part of its class. Right-click it to put it back`);
  },

  /** Nothing snaps to the outside of a function that was moved out: it would not be part of the program. */
  allows(a, b) {
    const [above, below] = a.isSuperior() ? [a, b] : [b, a];
    if (above.type !== Blockly.ConnectionType.NEXT_STATEMENT) return true;
    const host = above.getSourceBlock(), guest = below.getSourceBlock();
    if (above === host.nextConnection && !host.getSurroundParent() && this.marker(host.getRootBlock())) return false;   // inside the function is fine
    return !this.marker(guest) || host.getRootBlock().type === 'java_file' || !!this.marker(host.getRootBlock());
  },

  // ---- lines from the markers to their functions

  /** When a function gets longer, the ones below it that it would cover go down. */
  spread() {
    const gap = 30, fns = this.markers().map((m) => this.of(m)).filter(Boolean), was = this.tall, todo = [], rect = (b) => b.getBoundingRectangle();
    for (const b of [rootBlock(), ...fns]) {
      const old = b && was.get(b.id), now = b && rect(b);
      if (old && Math.abs(old.top - now.top) < 1 && now.bottom > old.bottom + 1) todo.push([b, old.bottom]);
    }
    const record = Blockly.Events.getRecordUndo();
    Blockly.Events.setRecordUndo(false);
    try {
      for (let n = 0; todo.length && n < 500; n++) {
        const [b, end] = todo.shift(), me = rect(b);
        for (const x of fns) {
          const at = rect(x);
          if (x === b || at.left >= me.right || at.right <= me.left || at.top < end - 1 || at.top >= me.bottom + gap / 2) continue;
          x.moveBy(0, me.bottom + gap - at.top);
          todo.push([x, at.bottom]);
        }
      }
    } finally {
      Blockly.Events.setRecordUndo(record);
    }
    this.tall = new Map([rootBlock(), ...fns].filter(Boolean).map((b) => { const {top, bottom} = rect(b); return [b.id, {top, bottom}]; }));
  },

  draw() {
    if (!this.lines) {
      this.lines = Blockly.utils.dom.createSvgElement('g', {class: 'apart-lines'});
      ws.getCanvas().prepend(this.lines);
    }
    const chosen = Blockly.common.getSelected()?.id, out = [];
    for (const m of this.markers()) {
      const b = this.of(m);
      let seen = !!b;
      for (let p = m.getSurroundParent(); p; p = p.getSurroundParent()) if (p.isCollapsed()) seen = false;
      if (!seen) continue;
      const from = m.getRelativeToSurfaceXY(), to = b.getRelativeToSurfaceXY(), x = from.x + m.width, y = from.y + m.height / 2, right = to.x >= x;
      const end = right ? to.x : to.x + b.width, bend = Math.max(40, Math.abs(end - x) / 2);
      out.push(Blockly.utils.dom.createSvgElement('path', {d: `M${x},${y} C${x + bend},${y} ${right ? end - bend : end + bend},${to.y + 16} ${end},${to.y + 16}`, class: [m.id, b.id].includes(chosen) ? 'chosen' : ''}));
    }
    this.lines.replaceChildren(...out);
  },

  redraw() {
    if (this.waiting) return;
    this.waiting = true;
    requestAnimationFrame(() => {
      this.waiting = false;
      if (S_.loading) return;
      if (!ws.isDragging()) this.spread();
      this.draw();
      if (ws.isDragging() && this.markers().length) this.redraw();
    });
  },

  // ---- remembering

  stored: (path) => { try { return JSON.parse(localStorage.getItem('apart') || '{}')[path] || []; } catch { return []; } },

  /** A file was read: its places. */
  load(path, got) {
    const places = (GUEST ? this.stored(path) : got.apart) || [];
    this.saved = JSON.stringify(places);
    return places;
  },

  store: later(() => {
    if (!S_.path || S_.loading || !rootBlock() || ws.isDragging()) return;
    const places = Apart.places(), text = JSON.stringify(places), path = S_.path;
    if (text === Apart.saved) return;
    Apart.saved = text;
    if (!GUEST) return void api('apart', {path, places}).catch((e) => console.warn(e));
    try {
      localStorage.setItem('apart', JSON.stringify({...JSON.parse(localStorage.getItem('apart') || '{}'), [path]: places}));
    } catch { /* they are only not remembered */ }
  }, 400),

  setUp() {
    const label = (m) => {
      const b = Apart.of(m);
      return b ? `${[b.getFieldValue('TYPE'), b.getFieldValue('NAME')].filter(Boolean).join(' ')}(${b.getFieldValue('PARAMS').trim() ? '…' : ''})` : '…';
    };
    Blockly.Blocks[AWAY] = {
      init() {
        this.state_ = {id: ''};
        this.appendDummyInput().appendField(new Blockly.FieldImage(GO, 14, 14, 'Go to this function', () => { const b = Apart.of(this); if (b) Apart.show(b); })).appendField(new Blockly.FieldLabel('…'), 'LABEL');
        this.setColour(Env.specs.java_method?.colour || 290);
        setShape(this, 'member');
        this.setDeletable(false);
        this.setTooltip('This function is part of the class here, but you moved its blocks to another place. Click the arrow to go there, or right-click to put it back.');
      },
      saveExtraState() { return {...this.state_}; },
      loadExtraState(s) { this.state_ = typeof s === 'string' ? JSON.parse(s) : {...s}; },
    };
    ws.addChangeListener((e) => {
      if (S_.loading || !S_.path) return;
      this.dropped();
      if (e.type === Blockly.Events.VIEWPORT_CHANGE) return;
      Blockly.Events.disable();   // a new label is not something to undo
      try { for (const m of this.markers()) if (m.getFieldValue('LABEL') !== label(m)) m.getField('LABEL').setValue(label(m)); } finally { Blockly.Events.enable(); }
      this.redraw();
      this.store();
    });
    // Blockly pushes blocks away from each other that are close but not connected. Functions stay where the user put them.
    const proto = Blockly.RenderedConnection.prototype, bump = proto.bumpAwayFrom;
    proto.bumpAwayFrom = function (other, ...more) {
      if ([this, other].some((c) => c && Apart.marker(c.getSourceBlock().getRootBlock()))) return;
      return bump.call(this, other, ...more);
    };
    const checker = ws.connectionChecker, drag = checker.doDragChecks;
    checker.doDragChecks = function (a, b, distance) { return drag.call(this, a, b, distance) && Apart.allows(a, b); };
    const {registry, ScopeType} = Blockly.ContextMenuRegistry;
    const add = (id, weight, text, when, fn) => registry.register({id, weight, scopeType: ScopeType.BLOCK, displayText: text,
      preconditionFn: (s) => (!s.block.isInFlyout && s.block.workspace === ws && when(s.block) ? 'enabled' : 'hidden'), callback: (s) => guard(() => fn(s.block))});
    const fn = (b) => FUNCTIONS.includes(b.type);
    add('apartOut', .36, 'Move out of the class', (b) => fn(b) && b.getRootBlock().type === 'java_file' || fn(b) && !!b.getParent() && inFile(b), (b) => this.takeOut(b));
    add('apartBack', .36, 'Put back in the class', (b) => (b.type === AWAY ? !!this.of(b) : !!this.marker(b)), (b) => { const f = b.type === AWAY ? this.of(b) : b; this.group(() => this.back(f)); this.show(f); });
    add('apartGo', .37, 'Go to this function', (b) => b.type === AWAY && !!this.of(b), (b) => this.show(this.of(b)));
    add('apartPlace', .37, 'Show its place in the class', (b) => !!this.marker(b), (b) => this.show(this.marker(b)));
    add('apartAdopt', .36, 'Make it part of the class', (b) => fn(b) && !b.getParent() && !this.marker(b), (b) => this.adopt(b));
  },
};
