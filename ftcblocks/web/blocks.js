'use strict';
// Turns the block descriptions from the server (specs.py) into Blockly blocks.

const Env = {specs: {}, nameKinds: {}, devices: [], hardware: []};

// ---------------------------------------------------------------- fields

const oneLine = (s) => s.replace(/\s*\n\s*/g, ' ⏎ ');

class TextField extends Blockly.FieldTextInput {
  constructor(value) {
    super(value);
    this.maxDisplayLength = 70;
    this.setSpellcheck(false);
  }
  getText_() {
    const v = this.isBeingEdited_ ? null : String(this.getValue() ?? '');
    return v === null ? super.getText_() : v === '' ? '…' : oneLine(v);
  }
}

/** A drop-down of names that also accepts any other name. */
class NameField extends Blockly.FieldDropdown {
  /** label: how a name shows in the list; chosen: called with the block and the name that was picked. */
  constructor(value, suggest, title, {label = (n) => n || '(nothing)', chosen = null} = {}) {
    super(function() {
      const field = this;
      const now = field?.getValue?.() || value;
      const names = [...new Set([now, ...suggest(field?.getSourceBlock?.())])];
      return [...names.map((n) => [label(n), n]), ['Write your own…', '\u0000']];
    });
    this.maxDisplayLength = 60;
    this.title_ = title;
    this.chosen_ = chosen;
    this.setValue(value);
  }
  doClassValidation_(v) { return typeof v === 'string' ? v : null; }
  /** Blockly asks for the list at every change and drawing. Finding the names goes through the whole program, so that waits until the menu opens. */
  getOptions(cached) {
    return this.opening ? super.getOptions(cached) : [[this.value_ || '…', this.value_ || '']];
  }
  dropdownCreate() {
    this.opening = true;
    try { super.dropdownCreate(); } finally { this.opening = false; }
  }
  onItemSelected_(menu, item) {
    if (item.getValue() !== '\u0000') {
      Blockly.Events.setGroup(true);
      super.onItemSelected_(menu, item);
      this.chosen_?.(this.getSourceBlock(), item.getValue());
      Blockly.Events.setGroup(false);
      return;
    }
    askText(this.title_, 'Write your own:', this.getValue()).then((v) => {
      if (v !== null && v.trim()) this.setValue(v.trim());
    });
  }
}

/** Keeps an open list inside the window, with a scroll bar if it is too long. It may lie over other panes, such as the terminal. */
function fitList() {
  const box = $('.blocklyDropDownDiv'), content = $('.blocklyDropDownContent'), gap = 8;
  const r = box.getBoundingClientRect(), extra = r.height - content.offsetHeight;
  const top = Math.max(gap, Math.min(r.top, innerHeight - gap - Math.min(r.height, 200)));   // room for some choices at least
  const room = innerHeight - gap - top;
  if (top !== r.top) {
    box.style.top = parseFloat(box.style.top) + top - r.top + 'px';
    $('.blocklyDropDownArrow').style.display = 'none';
  }
  if (r.height > room) content.style.height = room - extra + 'px';
  $('.blocklyMenuItemHighlight', content)?.scrollIntoView({block: 'nearest'});
}
const showList = Blockly.FieldDropdown.prototype.showEditor_;
Blockly.FieldDropdown.prototype.showEditor_ = function(...args) {
  showList.apply(this, args);
  if (Blockly.DropDownDiv.isVisible()) fitList();
};

/** Longer text: shows a summary, opens an editor window when clicked. */
class CodeField extends Blockly.Field {
  constructor(value) {
    super(value);
    this.SERIALIZABLE = true;
    this.maxDisplayLength = 64;
  }
  doClassValidation_(v) { return v === null || v === undefined ? null : String(v); }
  getText_() {
    const lines = String(this.getValue()).split('\n').map((l) => l.replace(/^\s*(\/\*+|\*\/|\*|\/\/)\s?/, '').trim()).filter(Boolean);
    return (lines[0] || '…') + (lines.length > 1 ? `  (+${lines.length - 1} lines)` : '');
  }
  showEditor_() {
    askCode('Edit text', this.getValue()).then((v) => { if (v !== null) this.setValue(v); });
  }
}

/** Every variable of the open file: [{name, type}] */
function declared(ws) {
  const out = [];
  for (const b of ws ? ws.getAllBlocks(false) : []) {
    if (b.type === 'java_var') out.push({name: b.getFieldValue('NAME').replace(/[\[\]\s]/g, ''), type: b.getFieldValue('TYPE')});
    else if (b.type === 'java_foreach') out.push({name: b.getFieldValue('NAME'), type: b.getFieldValue('TYPE')});
    else if (b.type === 'java_count' || b.type === 'java_count_to') out.push({name: b.getFieldValue('VAR'), type: 'int'});
    else if (b.type === 'java_vars') {
      for (const n of b.getFieldValue('VARS').split(',')) out.push({name: n.split('=')[0].trim(), type: b.getFieldValue('TYPE')});
    } else if (b.getField('PARAMS')) {
      for (const p of b.getFieldValue('PARAMS').split(',')) {
        const m = p.trim().match(/^(?:final\s+)?(.+?)\s+(\w+)$/);
        if (m) out.push({name: m[2], type: m[1]});
      }
    }
  }
  return out.filter((v) => /^[A-Za-z_$][\w$]*$/.test(v.name));
}

/** Also counts variables that are only filled from the hardwareMap here, and declared elsewhere or not yet. */
function usable(ws) {
  const out = declared(ws), names = new Set(out.map((v) => v.name));
  for (const b of ws ? ws.getAllBlocks(false) : []) {
    let from = b.type === 'ftc_hw_set' ? b : null;
    if (b.type === 'java_set' && b.getFieldValue('OP') === '=') from = b.getInputTargetBlock('VALUE');
    if (!from?.getField('CONFIG')) continue;
    const name = b.getFieldValue('VAR').replace(/^this\./, '');
    if (names.has(name) || !/^[A-Za-z_$][\w$]*$/.test(name)) continue;
    names.add(name);
    out.push({name, type: from.getField('TYPE') ? from.getFieldValue('TYPE') : Hw.SHORT[from.getFieldValue('MAP')] || ''});
  }
  return out;
}

const mainWs = (block) => {
  const ws = block?.workspace;
  return ws?.isFlyout ? ws.targetWorkspace : ws;
};

function suggestNames(kind, block) {
  const k = Env.nameKinds[kind] || {types: null};
  const names = usable(mainWs(block)).filter((v) => !k.types || k.types.includes(v.type.replace(/<.*/, ''))).map((v) => v.name);
  if (kind === 'pad') names.push('gamepad1', 'gamepad2');
  if (kind === 'telemetry') names.push('telemetry');
  return names;
}

const suggestDevices = (block) => Hw.known(mainWs(block)).map((d) => d.name);

function makeField(arg) {
  switch (arg.kind) {
    case 'opt': return new Blockly.FieldDropdown(arg.options);
    case 'name': return new NameField(arg.default || 'x', (b) => suggestNames(arg.sub, b), 'Name');
    case 'config': return new NameField(arg.default || 'device', suggestDevices, 'Device');
    case 'type': return Pick.type(arg.default || 'double', arg.sub);
    case 'mod': return Pick.mod(arg.sub);
    case 'params': return new ParamsField('');
    case 'code': return new CodeField('');
    default: return new TextField(arg.default || '');
  }
}

// ---------------------------------------------------------------- shapes

const S = ['Stmt'], M = ['Member'], C = ['Case'];
const CHECKS = {stmt: S, member: M, both: [...M, ...S], anno: [...M, ...S], any: [...M, ...S, ...C], case: C};
const MOUTH = {body: S, members: M, cases: C};

function setShape(block, shape) {
  if (shape === 'expr') {
    block.setOutput(true, null);
  } else if (shape !== 'root') {
    block.setPreviousStatement(true, CHECKS[shape]);
    block.setNextStatement(true, CHECKS[shape]);
  }
}

/** Lays a message such as "set %MOTOR power to %POWER" out as fields and inputs. */
function layOut(block, spec) {
  let row = [];
  const put = (input) => { row.forEach(([f, name]) => input.appendField(f, name)); row = []; return input; };
  for (const part of spec.message.split(/(%%?[A-Za-z_]\w*)/)) {
    const m = part.match(/^%%?([A-Za-z_]\w*)$/);
    const arg = m && spec.args[m[1]];
    if (!arg) {
      if (part.trim()) row.push([part.trim()]);
    } else if (arg.kind === 'value') {
      put(block.appendValueInput(m[1]));
    } else if (MOUTH[arg.kind]) {
      if (row.length) put(block.appendDummyInput());
      block.appendStatementInput(m[1]).setCheck(MOUTH[arg.kind]);
    } else {
      row.push([makeField(arg), m[1]]);
    }
  }
  if (row.length) put(block.appendDummyInput());
}

const svg = (body) => 'data:image/svg+xml,' + encodeURIComponent(
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><defs><linearGradient id="g" x2="0" y2="1"><stop offset=".45" stop-color="#fdfdfd"/><stop offset=".5" stop-color="#d5d5d5"/></linearGradient></defs><rect x=".5" y=".5" width="15" height="15" rx="3" fill="url(#g)" stroke="#555"/><path d="${body}" stroke="#1e395b" stroke-width="2"/></svg>`);
const GO = svg('M4 8h8M9 5l3 3-3 3'), PLUS = svg('M8 4v8M4 8h8'), MINUS = svg('M4 8h8');

function button(icon, label, change) {
  return new Blockly.FieldImage(icon, 14, 14, label, (field) => {
    const b = field.getSourceBlock();
    if (b.isInFlyout) return;
    const before = JSON.stringify(b.state_), next = change({...b.state_});
    if (!next || JSON.stringify(next) === before) return;
    Blockly.Events.setGroup(true);
    b.loadExtraState(next);
    Blockly.Events.fire(new Blockly.Events.BlockChange(b, 'mutation', null, before, JSON.stringify(next)));
    Blockly.Events.setGroup(false);
  });
}

/** Blocks whose number of parts varies. Each has a state and a function that adds or removes parts to match it. */
const has = (b, name) => !!b.getInput(name);

function resizeArgs(b, n, before) {
  for (let i = 0; i < n; i++) {
    if (!has(b, 'ARG' + i)) {
      const input = b.appendValueInput('ARG' + i);
      if (i) input.appendField(',');
      b.moveInputBefore('ARG' + i, before);
    }
  }
  for (let i = n; has(b, 'ARG' + i); i++) b.removeInput('ARG' + i);
}

const argButtons = (input) => input
  .appendField(button(MINUS, 'fewer', (s) => s.n > 0 && {...s, n: s.n - 1}))
  .appendField(button(PLUS, 'more', (s) => ({...s, n: s.n + 1})));

const callBlock = {
  state: {n: 0, o: 0},
  init(b) {
    b.appendDummyInput('HEAD').appendField('call').appendField(Pick.call(), 'NAME').appendField('(');
    argButtons(b.appendDummyInput('END').appendField(')'));
  },
  update(b, s) {
    if (s.o && !has(b, 'OBJ')) {
      b.appendValueInput('OBJ');
      b.moveInputBefore('OBJ', 'HEAD');
      b.getInput('HEAD').fieldRow[0].setValue('.');
    }
    resizeArgs(b, s.n, 'END');
  },
};

const newBlock = (anon) => ({
  state: {n: 0},
  init(b) {
    b.appendDummyInput().appendField('new').appendField(Pick.type('MyClass', 'new'), 'TYPE').appendField('(');
    argButtons(b.appendDummyInput('END').appendField(')'));
    if (anon) b.appendStatementInput('BODY').setCheck(M);
  },
  update: (b, s) => resizeArgs(b, s.n, 'END'),
});

const arrayBlock = (typed) => ({
  state: {n: 0},
  init(b) {
    const head = b.appendDummyInput().appendField(typed ? 'new array of' : 'array');
    if (typed) head.appendField(Pick.type('double', 'item'), 'TYPE');
    head.appendField('{');
    argButtons(b.appendDummyInput('END').appendField('}'));
  },
  update: (b, s) => resizeArgs(b, s.n, 'END'),
});

const DYNAMIC = {
  java_call: callBlock,
  java_call_stmt: callBlock,
  java_new: newBlock(false),
  java_anon: newBlock(true),
  java_array: arrayBlock(false),
  java_array_new: arrayBlock(true),
  java_if: {
    state: {e: 0, l: 0},
    init(b) {
      b.appendValueInput('IF0')
        .appendField(button(MINUS, 'remove else', (s) => (s.e ? {...s, e: s.e - 1} : s.l ? {...s, l: 0} : null)))
        .appendField(button(PLUS, 'add else', (s) => (s.l ? {...s, e: s.e + 1} : {...s, l: 1})))
        .appendField('if');
      b.appendStatementInput('DO0').setCheck(S);
    },
    update(b, s) {
      for (let i = 1; i <= s.e; i++) {
        if (has(b, 'IF' + i)) continue;
        b.appendValueInput('IF' + i).appendField('else if');
        b.appendStatementInput('DO' + i).setCheck(S);
        if (has(b, 'ELSE')) { b.moveInputBefore('IF' + i, 'ELSEROW'); b.moveInputBefore('DO' + i, 'ELSEROW'); }
      }
      for (let i = s.e + 1; has(b, 'IF' + i); i++) { b.removeInput('IF' + i); b.removeInput('DO' + i); }
      if (s.l && !has(b, 'ELSE')) {
        b.appendDummyInput('ELSEROW').appendField('else');
        b.appendStatementInput('ELSE').setCheck(S);
      } else if (!s.l && has(b, 'ELSE')) {
        b.removeInput('ELSEROW');
        b.removeInput('ELSE');
      }
    },
  },
  java_try: {
    state: {c: 1, f: 0, r: 0},
    init(b) {
      b.appendDummyInput('HEAD')
        .appendField(button(MINUS, 'remove catch', (s) => (s.f ? {...s, f: 0} : s.c > 1 ? {...s, c: s.c - 1} : null)))
        .appendField(button(PLUS, 'add finally / catch', (s) => (s.f ? {...s, c: s.c + 1} : {...s, f: 1})))
        .appendField('try');
      b.appendStatementInput('BODY').setCheck(S);
    },
    update(b, s) {
      if (s.r && !b.getField('RES')) b.getInput('HEAD').appendField(new TextField(''), 'RES');
      for (let i = 0; i < s.c; i++) {
        if (has(b, 'CATCH' + i)) continue;
        b.appendDummyInput('ROW' + i).appendField('if it fails with').appendField(new TextField('Exception e'), 'EX' + i);
        b.appendStatementInput('CATCH' + i).setCheck(S);
        if (has(b, 'FINALLY')) { b.moveInputBefore('ROW' + i, 'FROW'); b.moveInputBefore('CATCH' + i, 'FROW'); }
      }
      for (let i = s.c; has(b, 'CATCH' + i); i++) { b.removeInput('ROW' + i); b.removeInput('CATCH' + i); }
      if (s.f && !has(b, 'FINALLY')) {
        b.appendDummyInput('FROW').appendField('finally');
        b.appendStatementInput('FINALLY').setCheck(S);
      } else if (!s.f && has(b, 'FINALLY')) {
        b.removeInput('FROW');
        b.removeInput('FINALLY');
      }
    },
  },
};

function defineBlocks(specs) {   // app_away is in apart.js
  Env.specs = {};
  for (const spec of specs) {
    Env.specs[spec.type] = spec;
    const dyn = DYNAMIC[spec.type];
    const def = {
      init() {
        if (dyn) {
          this.state_ = {...dyn.state};
          dyn.init(this);
          dyn.update(this, this.state_);
        } else {
          layOut(this, spec);
        }
        this.setInputsInline(true);
        this.setColour(spec.colour);
        setShape(this, spec.shape);
        if (spec.shape === 'root') this.setDeletable(false);
        const text = this.toString;
        this.toString = (max, empty) => {   // folded: the heading of the block, without what is inside
          if (!max) return text.call(this, max, empty);
          const parts = [];
          for (const input of this.inputList) {
            if (input.connection?.type === Blockly.ConnectionType.NEXT_STATEMENT) break;
            for (const f of input.fieldRow) if (!(f instanceof Blockly.FieldImage) && f.getText() !== '…') parts.push(f.getText());
            const kid = input.connection?.targetBlock();
            if (kid) parts.push(kid.toString());
          }
          const line = parts.join(' ');
          return line.length > 90 ? line.slice(0, 89) + '…' : line;
        };
        this.setTooltip(() => [spec.tip, this.getCommentText()].filter(Boolean).join('\n'));
      },
    };
    if (dyn) {
      def.saveExtraState = function() { return {...this.state_}; };
      def.loadExtraState = function(s) {
        if (typeof s === 'string') s = JSON.parse(s);   // undo hands back what the change event stored
        this.state_ = {...dyn.state, ...s};
        dyn.update(this, this.state_);
      };
    }
    Blockly.Blocks[spec.type] = def;
  }
}

// ---------------------------------------------------------------- stacks: list <-> Blockly's nested "next"

function nest(b) {
  if (Array.isArray(b)) {
    const items = b.map(nest);
    for (let i = items.length - 1; i > 0; i--) items[i - 1].next = {block: items[i]};
    return items[0];
  }
  const out = {...b};
  if (b.inputs) {
    out.inputs = {};
    for (const [k, v] of Object.entries(b.inputs)) {
      out.inputs[k] = {};
      if (v.block) out.inputs[k].block = nest(v.block);
      if (v.shadow) out.inputs[k].shadow = nest(v.shadow);
    }
  }
  return out;
}

function unnest(b) {
  const one = (x) => {
    const out = {type: x.type};
    for (const k of ['id', 'fields', 'extraState', 'data', 'icons']) if (x[k]) out[k] = x[k];
    if (x.inputs) {
      out.inputs = {};
      for (const [k, v] of Object.entries(x.inputs)) {
        const kid = v.block || v.shadow;
        const isMouth = !(Env.specs[kid.type]?.shape === 'expr');
        out.inputs[k] = {block: isMouth ? list(kid) : one(kid)};
      }
    }
    return out;
  };
  const list = (x) => {
    const out = [];
    for (; x; x = x.next?.block) out.push(one(x));
    return out;
  };
  return one(b);
}

// ---------------------------------------------------------------- updating the workspace in place

const sorted = (o) => Object.entries(o || {}).sort(([a], [b]) => (a < b ? -1 : 1));
const note = (s) => s.icons?.comment?.text || '';

/** What a block looks like, leaving out ids and source data. */
function look(s) {
  if (Array.isArray(s)) return s.map(look).join();
  return s.look_ ??= JSON.stringify([s.type, sorted(s.fields), sorted(s.extraState), note(s), sorted(s.inputs).map(([k, v]) => [k, look(v.block)])]);
}

const sameShape = (a, b) => a && b && a.type === b.type && JSON.stringify(sorted(a.extraState)) === JSON.stringify(sorted(b.extraState));

/** Turns the blocks described by ``old`` (with ids) into ``now``, touching only what differs. */
function patch(space, old, now) {
  const b = space.getBlockById(old.id);
  b.data = now.data ?? null;
  for (const [name, value] of Object.entries(now.fields || {})) {
    if (old.fields?.[name] !== value) b.setFieldValue(value, name);
  }
  if (note(old) !== note(now)) b.setCommentText(note(now) || null);
  for (const input of b.inputList) {
    if (!input.connection) continue;
    const was = old.inputs?.[input.name]?.block, is = now.inputs?.[input.name]?.block;
    if (Array.isArray(was || is)) {
      patchStack(space, input.connection, was || [], is || []);
    } else if (sameShape(was, is)) {
      patch(space, was, is);
    } else if (was || is) {
      input.connection.setShadowState(null);
      if (was) space.getBlockById(was.id)?.dispose(false);
      if (is) input.connection.connect(Blockly.serialization.blocks.append(nest(is), space).outputConnection);
    }
  }
}

function patchStack(space, first, was, is) {
  let a = 0, z = 0;
  const max = Math.min(was.length, is.length);
  while (a < max && look(was[a]) === look(is[a])) a++;
  while (z < max - a && look(was[was.length - 1 - z]) === look(is[is.length - 1 - z])) z++;
  const midWas = was.slice(a, was.length - z), midIs = is.slice(a, is.length - z);
  for (let i = 0; i < a; i++) patch(space, was[i], is[i]);
  for (let i = 1; i <= z; i++) patch(space, was[was.length - i], is[is.length - i]);
  while (midWas.length && sameShape(midWas[0], midIs[0])) patch(space, midWas.shift(), midIs.shift()), a++;
  while (midWas.length && sameShape(midWas.at(-1), midIs.at(-1))) patch(space, midWas.pop(), midIs.pop());
  const above = a ? space.getBlockById(was[a - 1].id).nextConnection : first;
  for (const s of midWas) space.getBlockById(s.id).dispose(true);
  if (midIs.length) above.connect(Blockly.serialization.blocks.append(nest(midIs), space).previousConnection);
}

// ---------------------------------------------------------------- holding a block over others

// As in Scratch: a gray block shows where a command will land, and a value only gets an outline around its slot.
// The reach is like Scratch's too. With Blockly's shorter one the gap closes and opens again on the way from one place to the next.
const reach = (renderer) => Object.assign(Blockly.config, renderer === 'zelos' ? {snapRadius: 48, connectingSnapRadius: 68} : {snapRadius: 34, connectingSnapRadius: 48});   // its blocks are smaller
Blockly.registry.getClass(Blockly.registry.Type.CONNECTION_PREVIEWER, 'default').prototype.shouldUseMarkerPreview = (held, place) =>
  [Blockly.ConnectionType.NEXT_STATEMENT, Blockly.ConnectionType.PREVIOUS_STATEMENT].includes(place.type);
