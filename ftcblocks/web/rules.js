'use strict';
// Experimental: rules for the user's own blocks (My blocks). A block that breaks one does not snap in; Java that breaks one gets a warning.

const PLACES = {file: 'the top of the file', class: 'a class', method: 'a method', loop: 'a loop', if: 'an if'};
const VALUE_TYPES = {number: 'a number', whole: 'a whole number', text: 'text', boolean: 'true or false'};
const placeName = (p) => PLACES[p] || `the method ${p.slice(7)}`;

const Rules = {
  on: false,

  HOLDS: {java_class: 'class', java_method: 'method', java_constructor: 'method', java_for: 'loop', java_foreach: 'loop', java_while: 'loop', java_do: 'loop', java_if: 'if'},

  of: (b) => Env.specs[b.type]?.rules || {},

  /** The places that a block makes for the blocks inside it. */
  makes(b) {
    const kind = Rules.HOLDS[b.type] || Env.specs[b.type]?.holds;
    return !kind ? [] : kind === 'method' && b.getField('NAME') ? [kind, 'method:' + b.getFieldValue('NAME')]
      : kind === 'method' ? [kind, ...((Env.specs[b.type].java?.[0].match(/(\w+)\s*\(/) || []).slice(1).map((n) => 'method:' + n))] : [kind];
  },

  /** What is wrong with a block below these ones, from the inside out. Loose blocks are not anywhere yet. */
  placeProblem(b, around) {
    const {inside = [], notInside = []} = Rules.of(b);
    if (!inside.length && !notInside.length) return null;
    const places = around.flatMap(Rules.makes), placed = around.at(-1)?.type === 'java_file';
    if (placed && around.length === 1) places.push('file');
    const no = notInside.find((p) => places.includes(p));
    if (no) return `This block may not be inside ${placeName(no)}.`;
    if (placed && inside.length && !inside.some((p) => places.includes(p))) return `This block only works inside ${inside.map(placeName).join(' or ')}.`;
    return null;
  },

  /** What is wrong with a value in a slot. Only values that are written out can be judged, not variables or methods. */
  valueProblem(rule, b) {
    if (!rule || !b) return null;
    let kind = {java_string: 'text', java_bool: 'boolean', java_compare: 'boolean', java_logic: 'boolean', java_not: 'boolean', java_math: 'number'}[b.type], n = null;
    if (b.type === 'java_number') n = b.getFieldValue('V');
    if (b.type === 'java_unary' && b.getFieldValue('OP') === '-' && b.getInputTargetBlock('A')?.type === 'java_number') n = '-' + b.getInputTargetBlock('A').getFieldValue('V');
    if (n !== null) kind = 'number';
    const want = rule.type === 'whole' ? 'number' : rule.type;
    if (b.type === 'java_math' && want === 'text') return null;   // text + text
    if (kind && kind !== want) return `needs ${VALUE_TYPES[rule.type]}`;
    const v = n === null ? NaN : Number(n.replace(/_/g, '').replace(/[dDfFlL]$/, ''));
    if (Number.isNaN(v)) return null;
    if (rule.type === 'whole' && !/^-?\d[\d_]*[lL]?$/.test(n)) return 'needs a whole number';
    if (v < rule.min) return `must be at least ${rule.min}`;
    if (v > rule.max) return `must be at most ${rule.max}`;
    return null;
  },

  around(b) {
    const out = [];
    for (let p = b.getSurroundParent(); p; p = p.getSurroundParent()) out.push(p);
    return out;
  },

  /** May these two connections snap together? */
  allows(a, b) {
    const [above, below] = a.isSuperior() ? [a, b] : [b, a];
    const host = above.getSourceBlock(), guest = below.getSourceBlock();
    if (above.type === Blockly.ConnectionType.INPUT_VALUE) {
      const rule = Rules.of(host).slots?.[above.getParentInput().name];
      if (Rules.valueProblem(rule, guest)) return false;
    }
    const outer = above === host.nextConnection ? Rules.around(host) : [host, ...Rules.around(host)];
    return guest.getDescendants(false).every((x) => {
      const within = Rules.around(x);
      const problem = Rules.placeProblem(x, [...within, ...outer]);
      if (problem) return false;
      return !(Rules.of(x).once && outer.at(-1)?.type === 'java_file'
        && ws.getAllBlocks(false).some((o) => o !== x && !o.isInsertionMarker() && o.type === x.type && o.getRootBlock().type === 'java_file' && !guest.getDescendants(false).includes(o)));
    });
  },

  /** The method block around b, unless a lambda or a class inside the method comes first. */
  method(b) {
    const home = Rules.around(b).find((p) => ['java_method', 'java_constructor', 'java_class', 'java_lambda', 'java_lambda_block', 'java_anon'].includes(p.type) || Rules.makes(p).includes('method'));
    return home?.type === 'java_method' ? home : null;
  },

  /** The ensure block that checks this return, or null. */
  ensureOf(method) {
    let b = method?.getInputTargetBlock('BODY');
    while (b && b.type !== 'rule_ensure') b = b.getNextBlock();
    return b || null;
  },

  /** The value of an expression block as far as it is written out; undefined if it depends on the running program. */
  value(b, returned) {
    if (!b) return undefined;
    const at = (n) => Rules.value(b.getInputTargetBlock(n), returned), f = (n) => b.getFieldValue(n);
    if (b.type === 'rule_result') return returned;
    if (b.type === 'java_string') return f('V');
    if (b.type === 'java_bool') return f('V') === 'true';
    if (b.type === 'java_null') return null;
    if (b.type === 'java_number') {
      const n = Number(f('V').replace(/_/g, '').replace(/^(-?[\d.]+(?:[eE][+-]?\d+)?)[dDfFlL]$/, '$1'));
      return Number.isNaN(n) || /^-?0\d/.test(f('V')) ? undefined : n;
    }
    if (b.type === 'java_logic') {
      const [x, y] = [at('A'), at('B')], stop = f('OP') === '||';
      return x === stop || y === stop ? stop : x === undefined || y === undefined ? undefined : !stop;
    }
    if (b.type === 'java_not') { const x = at('A'); return x === undefined ? undefined : !x; }
    if (b.type === 'java_unary') { const x = at('A'); return typeof x === 'number' && f('OP') !== '~' ? (f('OP') === '-' ? -x : x) : undefined; }
    if (!['java_compare', 'java_math'].includes(b.type)) return undefined;
    const x = at('A'), y = at('B');
    if (typeof x !== 'number' || typeof y !== 'number') {   // == on text compares objects in Java
      return b.type === 'java_compare' && x !== undefined && y !== undefined && (x === null || y === null) ? (f('OP') === '==' ? x === y : f('OP') === '!=' ? x !== y : undefined) : undefined;
    }
    return {'+': x + y, '-': x - y, '*': x * y, '==': x === y, '!=': x !== y, '<': x < y, '<=': x <= y, '>': x > y, '>=': x >= y}[f('OP')];
  },

  /** What is wrong with an ensure block, a <return> block or a return that an ensure block checks. */
  ensureProblem(b) {
    if (b.type === 'rule_result') return Rules.around(b).some((p) => p.type === 'rule_ensure') ? null : '<return> only works inside an ensure block.';
    const method = Rules.method(b);
    if (b.type === 'rule_ensure') {
      if (!method || b.getSurroundParent() !== method) return 'Ensure goes directly in a function, not inside a loop, an if or a lambda.';
      if (Rules.ensureOf(method) !== b) return 'A function has one ensure block. Join the conditions with “and”.';
      const type = method.getFieldValue('TYPE').trim();
      if (type === 'void') return 'This function is void: it returns nothing that could be checked.';
      if (['boolean', 'Boolean', 'float', 'byte', 'short', 'char'].includes(type)) return `Ensure does not work with ${type}. Use ${type === 'float' ? 'double' : 'int, double, long or String'}.`;
      for (let p = b.getPreviousBlock(); p && p !== method; p = p.getPreviousBlock()) {
        if (p.type.startsWith('java_return') || p.getDescendants(false).some((x) => ['java_return', 'rule_return'].includes(x.type))) return 'Put ensure first: the returns above it are not checked.';
      }
      return null;
    }
    const check = ['java_return', 'rule_return'].includes(b.type) && Rules.ensureOf(method), given = check && b.getInputTargetBlock('VALUE');
    const value = given ? Rules.value(given) : undefined;
    if (value === undefined || Rules.value(check.getInputTargetBlock('COND'), value) !== false) return null;
    return `Not allowed: this returns ${given.toString()}, but the function has “${check.toString()}”.`;
  },

  /** Does the return in a block from the Rules menu fit the function around it? */
  returnProblem(b) {
    const kind = {rule_allow: 'boolean', rule_refuse: 'boolean', rule_return: 'value', rule_continue: 'void', rule_leave: 'void'}[b.type];
    if (!kind) return null;
    const home = Rules.around(b).find((p) => p.type === 'java_method' || p.type === 'java_constructor' || !p.nextConnection || Rules.makes(p).includes('method'));
    const type = home?.type === 'java_method' ? home.getFieldValue('TYPE').trim() : home?.type === 'java_constructor' ? 'void' : null;
    if (!type) return null;   // a lambda, or a block of the user's own
    if (kind === 'void') return type === 'void' ? null : `This function has to return a value (${type}). Use “return … only if”.`;
    if (type === 'void') return 'This function is void, so it cannot return a value. Use “only continue if”, or put this in a function that gives an answer.';
    if (kind === 'boolean' && !/^(boolean|Boolean|Object)$/.test(type)) return `Only a boolean function can allow or refuse. This one returns ${type}.`;
    return null;
  },

  /** The warnings for a block in the program. */
  problems(b) {
    const rules = Rules.of(b), out = [];
    const place = Rules.placeProblem(b, Rules.around(b));
    if (place) out.push(place);
    const back = Rules.returnProblem(b);
    if (back) out.push(back);
    const ensure = Rules.ensureProblem(b);
    if (ensure) out.push(ensure);
    for (const [name, rule] of Object.entries(rules.slots || {})) {
      const p = Rules.valueProblem(rule, b.getInputTargetBlock(name));
      if (p) out.push(`“${name}” ${p}.`);
    }
    return out;
  },

  /** block id -> warnings, for the whole program */
  check() {
    const all = new Map(), once = new Set();
    if (!Rules.on) return all;
    for (const b of ws.getAllBlocks(true)) {
      if ((!Object.keys(Rules.of(b)).length && !b.type.startsWith('rule_') && b.type !== 'java_return') || b.isInsertionMarker() || b.getRootBlock().type !== 'java_file') continue;
      const found = Rules.problems(b);
      if (Rules.of(b).once && once.has(b.type)) found.push('This block may be in a file only once.');
      once.add(b.type);
      if (found.length) all.set(b.id, found);
    }
    return all;
  },

  set(on) {
    Rules.on = !!on;
    if (S_.path) checkBlocks();
  },

  setUp() {
    // A return typed in the Java gets its check when the typing is done.
    cm.on('blur', () => setTimeout(() => {
      if (!Rules.on || !S_.path || cm.hasFocus() || S_.errors.length || !ws.getBlocksByType('rule_ensure').length) return;
      if (fromText.pending()) return void setTimeout(() => cm.hasFocus() || S_.errors.length || fromBlocks(), 900);
      fromBlocks();
    }, 200));
    const checker = ws.connectionChecker, drag = checker.doDragChecks;
    checker.doDragChecks = function (a, b, distance) { return drag.call(this, a, b, distance) && (!Rules.on || Rules.allows(a, b)); };
  },

  /** The part of the My blocks window that edits the rules of a block. */
  form(b) {
    const get = () => b.rules || {};
    const put = (k, v) => {
      const now = {...get()};
      if (v === undefined || v === false || (typeof v === 'object' && !Object.keys(v).length)) delete now[k]; else now[k] = v;
      if (Object.keys(now).length) b.rules = now; else delete b.rules;
    };
    const places = (key) => {
      const named = el('input', {type: 'text', placeholder: 'method names, such as runOpMode', 'aria-label': key === 'inside' ? 'Only inside these methods' : 'Never inside these methods',
        value: (get()[key] || []).filter((p) => p.startsWith('method:')).map((p) => p.slice(7)).join(', ')});
      const boxes = Object.keys(PLACES).filter((p) => key === 'inside' || p !== 'file').map((p) =>
        [p, el('input', {type: 'checkbox', id: `rule-${key}-${p}`, checked: (get()[key] || []).includes(p)})]);
      const sync = () => put(key, [...boxes.filter(([, x]) => x.checked).map(([p]) => p), ...named.value.split(/[\s,]+/).filter((n) => /^[A-Za-z_]\w*$/.test(n)).map((n) => 'method:' + n)]);
      boxes.forEach(([, x]) => { x.onchange = sync; });
      named.oninput = sync;
      return el('div', {className: 'rule-places'}, boxes.map(([p, x]) => el('span', {}, x, el('label', {htmlFor: x.id}, PLACES[p]))), named);
    };
    const once = el('input', {type: 'checkbox', id: 'rule-once', checked: !!get().once, onchange: () => put('once', once.checked)});
    const slots = [...new Set([...b.java.matchAll(/(\$\$?)([A-Za-z_]\w*)/g)].filter((m) => m[1] === '$').map((m) => m[2]))].filter((n) => (b.slots?.[n] || 'value') === 'value');
    if (get().slots) put('slots', Object.fromEntries(Object.entries(get().slots).filter(([n]) => slots.includes(n))));
    const slotRow = (n) => {
      const now = get().slots?.[n] || {};
      const type = el('select', {'aria-label': `What ${n} accepts`}, [['', 'anything'], ...Object.entries(VALUE_TYPES)].map(([v, l]) => el('option', {value: v, selected: v === (now.type || '')}, l)));
      const end = (k, label) => el('input', {type: 'number', step: 'any', placeholder: label, 'aria-label': `${label} of ${n}`, value: now[k] ?? ''});
      const min = end('min', 'smallest'), max = end('max', 'largest');
      const sync = () => {
        const number = ['number', 'whole'].includes(type.value), rest = {...(get().slots || {})};
        min.hidden = max.hidden = !number;
        delete rest[n];
        if (type.value) rest[n] = {type: type.value, ...(number && min.value !== '' && {min: Number(min.value)}), ...(number && max.value !== '' && {max: Number(max.value)})};
        put('slots', rest);
      };
      type.onchange = min.oninput = max.oninput = sync;
      min.hidden = max.hidden = !['number', 'whole'].includes(now.type);
      return [el('label', {}, `${n} accepts`), el('div', {className: 'row'}, type, min, max)];
    };
    return el('div', {className: 'form wide rules'}, el('h2', {className: 'wide'}, 'Rules (experimental)'),
      el('label', {}, 'Only inside'), places('inside'), el('label', {}, 'Never inside'), places('notInside'),
      el('span', {}), el('div', {}, once, el('label', {htmlFor: 'rule-once'}, 'Only once in a file')), slots.flatMap(slotRow));
  },
};
