'use strict';
// Choosing types, parameters and functions from a list, instead of writing them. Anything else can still be written with "Write your own…".

/** Splits at the commas that are not inside <…> or (…). */
function splitParams(text) {
  const out = [''];
  let deep = 0;
  for (const c of text) {
    if ('<('.includes(c)) deep++;
    if ('>)'.includes(c)) deep--;
    if (c === ',' && !deep) out.push('');
    else out[out.length - 1] += c;
  }
  return out.map((p) => p.trim()).filter(Boolean);
}

/** [{type, name}], or null if it is written in a way that a list cannot show. */
function readParams(text) {
  if (/\/[*/]/.test(text)) return null;
  const all = splitParams(text).map((p) => p.match(/^([\s\S]+?)\s+([A-Za-z_$][\w$]*)$/));
  return all.every(Boolean) ? all.map((m) => ({type: m[1].replace(/\s+/g, ' '), name: m[2]})) : null;
}

const Pick = {
  SIMPLE: ['int', 'double', 'boolean', 'String', 'char', 'long'],
  MORE: ['int[]', 'double[]', 'String[]', 'List<String>', 'List<Double>', 'List<Integer>', 'Map<String, Integer>'],
  ROBOT: ['DcMotor', 'DcMotorEx', 'Servo', 'CRServo', 'IMU', 'ElapsedTime', 'HardwareMap', 'Gamepad', 'Telemetry'],
  MODS: {
    method: ['public', 'private', 'protected', 'public static', 'private static', ''],
    constructor: ['public', 'private', ''],
    class: ['public', 'public static', 'private static', 'abstract', ''],
    var: ['', 'private', 'public', 'final', 'private final', 'private static', 'public static final', 'private static final'],
  },

  /** The classes of the open file and of the other files. */
  classes(block) {
    const here = (mainWs(block)?.getBlocksByType('java_class') || []).map((b) => b.getFieldValue('NAME').replace(/<.*/, '').trim());
    return [...new Set([...here, ...(S_.project?.java || []).map((p) => p.split('/').pop().replace(/\.java$/, ''))])].filter((n) => /^[A-Za-z_$][\w$]*$/.test(n));
  },

  /** kind: return (of a function), value (a variable or parameter), cast, item (of an array), new or class. */
  types(kind, block) {
    const robot = S_.project && !S_.project.regular ? this.ROBOT : [], own = this.classes(block);
    switch (kind) {
      case 'return': return ['void', ...this.SIMPLE, ...this.MORE, ...own];
      case 'cast': return ['int', 'double', 'long', 'float', 'char', 'String', ...own];
      case 'item': return [...this.SIMPLE, ...robot, ...own];
      case 'new': return [...own, 'ArrayList<>', 'HashMap<>', 'Random', ...(robot.length ? ['ElapsedTime'] : ['Scanner'])];
      case 'class': return ['String', 'Integer', 'Double', ...own];
      default: return [...this.SIMPLE, ...this.MORE, ...robot, ...own];
    }
  },

  type: (value, kind) => new NameField(value, (b) => Pick.types(kind, b), 'Type'),
  mod: (kind) => new NameField('', () => Pick.MODS[kind], 'Words before the type'),

  /** The functions that a call block can call: those of this file, or of the class of the object before the dot. */
  functions(block) {
    const space = mainWs(block);
    if (!space) return [];
    let home = null;
    if (block.getInput('OBJ')) {
      const obj = block.getInputTargetBlock('OBJ');
      const name = obj?.type === 'java_name' ? obj.getFieldValue('NAME') : null;
      const type = name && name !== 'this' ? declared(space).find((v) => v.name === name)?.type.replace(/<.*/, '') || name : name;
      if (!type) return [];
      if (type !== 'this') {
        home = space.getBlocksByType('java_class').find((c) => c.getFieldValue('NAME').replace(/<.*/, '').trim() === type);
        if (!home) return [];
      }
    }
    const around = (b) => { do b = b.getSurroundParent(); while (b && b.type !== 'java_class'); return b; };
    return space.getBlocksByType('java_method').concat(space.getBlocksByType('java_method_decl'))
      .filter((m) => m.getRootBlock().type === 'java_file' && (!home || around(m) === home))
      .filter((m) => block.type !== 'java_call' || m.getFieldValue('TYPE').trim() !== 'void')
      .filter((m) => !['main', 'runOpMode'].includes(m.getFieldValue('NAME')))
      .map((m) => ({name: m.getFieldValue('NAME'), type: m.getFieldValue('TYPE'), params: m.getFieldValue('PARAMS')}));
  },

  call() {
    const field = new NameField('doSomething', (b) => (b ? Pick.functions(b).map((f) => f.name) : []), 'Name', {
      label: (n) => {
        const f = Pick.functions(field.getSourceBlock()).filter((x) => x.name === n);
        return f.length === 1 ? `${n}(${f[0].params.replace(/\s+/g, ' ')})${f[0].type === 'void' ? '' : ' → ' + f[0].type}` : n || '…';
      },
      chosen: (b, name) => Pick.fit(b, Pick.functions(b).filter((f) => f.name === name)),
    });
    return field;
  },

  /** Gives a call as many places as the function has parameters, each with a value of the right type. */
  fit(b, found) {
    if (found.length !== 1 || b.isInFlyout) return;   // of two with the same name, nobody knows which one
    const params = splitParams(found[0].params);
    if (params.some((p) => p.includes('...'))) return;
    if (b.state_.n !== params.length) {
      const before = JSON.stringify(b.state_), next = {...b.state_, n: params.length};
      b.loadExtraState(next);
      Blockly.Events.fire(new Blockly.Events.BlockChange(b, 'mutation', null, before, JSON.stringify(next)));
    }
    params.forEach((p, i) => {
      const place = b.getInput('ARG' + i).connection;
      if (place.targetBlock()) return;
      const type = p.replace(/^final\s+/, '').replace(/\s+[\w$]+$/, '');
      const state = type === 'String' ? {type: 'java_string', fields: {V: ''}} : /^[bB]oolean$/.test(type) ? {type: 'java_bool', fields: {V: 'true'}}
        : /^(int|long|short|byte|double|float|Integer|Double)$/.test(type) ? {type: 'java_number', fields: {V: '0'}} : {type: 'java_null'};
      place.connect(Blockly.serialization.blocks.append(state, b.workspace, {recordUndo: true}).outputConnection);
    });
  },
};

/** The parameters of a function: a click opens a list with a type and a name for each. */
class ParamsField extends Blockly.Field {
  constructor(value) {
    super(value);
    this.SERIALIZABLE = true;
    this.maxDisplayLength = 70;
  }
  doClassValidation_(v) { return v === null || v === undefined ? null : String(v); }
  getText_() { return this.getValue() ? oneLine(String(this.getValue())) : '…'; }
  showEditor_() {
    const now = this.getValue();
    (readParams(now) ? askParams(now, this.getSourceBlock()) : askText('Parameters', 'Types and names, with commas between them:', now))
      .then((v) => { if (v !== null && v !== now) this.setValue(v); });
  }
}

async function askParams(text, block) {
  const rows = el('div', {className: 'params'}), error = el('p', {className: 'bad', hidden: true, role: 'alert'});
  const names = () => [...rows.children].map((r) => r.querySelector('.name').value.trim());
  const add = ({type, name}) => {
    const select = el('select', {'aria-label': 'Type', onchange: () => {
      if (select.value) return;
      const own = el('input', {type: 'text', className: 'type', spellcheck: false, placeholder: 'type', 'aria-label': 'Type'});
      select.replaceWith(own);
      own.focus();
    }}, [...new Set([type, ...Pick.types('value', block)])].map((t) => el('option', {value: t}, t)), el('option', {value: ''}, 'Write your own…'));
    select.classList.add('type');
    const row = el('div', {}, select, el('input', {type: 'text', className: 'name', value: name, spellcheck: false, 'aria-label': 'Name'}),
      el('button', {type: 'button', title: 'Remove', 'aria-label': 'Remove', onclick: () => row.remove()}, '✕'));
    rows.append(row);
    return row;
  };
  readParams(text).forEach(add);
  const more = el('button', {type: 'button', onclick: () => {
    const used = names(), free = ['x', 'y', 'z', 'a', 'b', 'c'].find((n) => !used.includes(n)) || 'value' + (used.length + 1);
    add({type: 'double', name: free}).querySelector('.name').select();
  }}, '+ Add a parameter');
  const wrong = (why) => { error.hidden = false; error.textContent = why; };
  return dialog('Parameters', el('div', {}, el('p', {}, 'What the function needs to know when it is called.'), rows, more, error), [['OK', () => {
    const all = names(), types = [...rows.children].map((r) => r.querySelector('.type').value.trim());
    if (types.includes('')) return wrong('Choose a type for every parameter.');
    const bad = all.find((n) => !/^[A-Za-z_$][\w$]*$/.test(n));
    if (bad !== undefined) return wrong(bad ? `“${bad}” cannot be a name. Use letters, digits and _, and start with a letter.` : 'Give every parameter a name.');
    if (new Set(all).size < all.length) return wrong('Two parameters have the same name.');
    return all.map((n, i) => types[i] + ' ' + n).join(', ');
  }], ['Cancel', null]]);
}
