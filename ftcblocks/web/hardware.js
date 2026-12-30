'use strict';
// Hardware names. A "set … to hardware … named …" block fills in what is already known: choosing a device
// also sets the type and the variable, and a variable that does not exist yet is declared in the class.

const Hw = {
  touched: new Set(),   // "set … to hardware" blocks the user added or changed
  added: new Set(),     // variables this file declared by itself; renamed along with their block

  key: (name) => String(name).toLowerCase().replace(/[^a-z0-9]/g, ''),   // left_drive and leftDrive are the same thing

  /** The usual Java name for a device: "left_drive" -> leftDrive */
  variable(name) {
    const words = name.split(/[^A-Za-z0-9]+/).filter(Boolean);
    const v = words.map((w, i) => (i === 0 && w !== w.toUpperCase() ? w[0].toLowerCase() + w.slice(1) : (i ? w[0].toUpperCase() : w[0].toLowerCase()) + w.slice(1).toLowerCase())).join('');
    return !v ? 'device' : /^\d/.test(v) ? '_' + v : v;
  },

  /** Devices from the robot configuration, the open file and the project's other files: [{name, type}] */
  known(ws, except) {
    const here = [];
    for (const b of ws ? ws.getAllBlocks(false) : []) {
      if (b === except || !b.getField('CONFIG')) continue;
      here.push({name: b.getFieldValue('CONFIG'), type: b.getField('TYPE') ? b.getFieldValue('TYPE') : Hw.SHORT[b.getFieldValue('MAP')] || ''});
    }
    const out = new Map();
    for (const d of [...Env.devices, ...here, ...Env.hardware.filter((h) => h.file !== S_.path)]) {
      if (d.name && !out.get(d.name)?.type) out.set(d.name, {name: d.name, type: d.type});
    }
    return [...out.values()];
  },

  SHORT: {dcMotor: 'DcMotor', servo: 'Servo', crservo: 'CRServo', touchSensor: 'TouchSensor', colorSensor: 'ColorSensor',
    digitalChannel: 'DigitalChannel', analogInput: 'AnalogInput', voltageSensor: 'VoltageSensor', led: 'LED'},

  /** Fields for the block in the palette: the next device this file does not use yet. */
  next(ws, fields) {
    const used = new Set(ws.getAllBlocks(false).filter((b) => b.getField('CONFIG')).map((b) => b.getFieldValue('CONFIG')));
    const d = Hw.known(ws).find((x) => x.type && !used.has(x.name));
    if (!d) return fields;
    const v = declared(ws).find((x) => Hw.key(x.name) === Hw.key(d.name));
    return {VAR: v ? v.name : Hw.variable(d.name), TYPE: v ? v.type : d.type, CONFIG: d.name};
  },

  isUsed(ws, name, except) {
    const word = new RegExp(`(^|[^\\w$])${name.replace(/\$/g, '\\$&')}($|[^\\w$])`);
    return ws.getAllBlocks(false).some((b) => !except.includes(b) && b.type !== 'java_import' && b.inputList.some((i) => i.fieldRow.some((f) =>
      f.name && f.name !== 'CONFIG' && typeof f.getValue() === 'string' && word.test(f.getValue()))));
  },

  /** Called for every change the user makes to blocks. */
  onChange(e) {
    if (!e.recordUndo) return;
    for (const id of e.ids || [e.blockId]) if (ws.getBlockById(id)?.type === 'ftc_hw_set') Hw.touched.add(id);
    const b = ws.getBlockById(e.blockId);
    if (e.type !== Blockly.Events.BLOCK_CHANGE || e.element !== 'field' || !['ftc_hw_set', 'ftc_hw_get'].includes(b?.type)) return;
    if (b.getFieldValue(e.name) !== e.newValue) return;   // changed again since
    const group = Blockly.Events.getGroup();
    Blockly.Events.setGroup(e.group || true);
    try {
      Hw.follow(b, e.name, String(e.oldValue));
    } finally {
      Blockly.Events.setGroup(group);
    }
  },

  follow(b, field, old) {
    const set = (block, name, value) => { if (value && block.getFieldValue(name) !== value) block.setFieldValue(value, name); };
    const device = () => Hw.known(ws, b).find((d) => d.name === b.getFieldValue('CONFIG'));
    if (b.type === 'ftc_hw_get') {
      if (field === 'CONFIG') set(b, 'TYPE', device()?.type);
      return;
    }
    const find = (name) => declared(ws).find((v) => v.name === name);
    const ours = (name) => ws.getAllBlocks(false).find((x) => x.type === 'java_var' && Hw.added.has(x.id) && x.getFieldValue('NAME') === name);
    const was = field === 'VAR' ? old : b.getFieldValue('VAR'), mine = ours(was);
    const free = !Hw.isUsed(ws, was, [b, mine]);   // nothing else needs the old variable
    if (field === 'TYPE') {
      if (mine) set(mine, 'TYPE', b.getFieldValue('TYPE'));
      return;
    }
    if (field === 'CONFIG') {
      const name = b.getFieldValue('CONFIG');
      const follows = Hw.key(was) === Hw.key(old) && !Hw.isUsed(ws, was, [b, ...ws.getAllBlocks(false).filter((x) => x.type === 'java_var' && x.getFieldValue('NAME') === was)]);
      if (Hw.key(was) !== Hw.key(name) && (!find(was) || follows)) {
        set(b, 'VAR', declared(ws).find((v) => Hw.key(v.name) === Hw.key(name))?.name || Hw.variable(name));
      }
    } else {
      set(b, 'CONFIG', Hw.known(ws, b).find((d) => Hw.key(d.name) === Hw.key(b.getFieldValue('VAR')))?.name);
    }
    const now = b.getFieldValue('VAR'), there = find(now);
    if (there && !(mine && now === was)) {
      if (/^[A-Z][\w.]*$/.test(there.type)) set(b, 'TYPE', there.type);
      if (mine && free && now !== was) mine.dispose(true);
      return;
    }
    set(b, 'TYPE', device()?.type);
    if (mine && (free || now === was)) {
      set(mine, 'NAME', now);
      set(mine, 'TYPE', b.getFieldValue('TYPE'));
    }
  },

  /** Declares the variables of the blocks the user just added. Returns true if it changed something. */
  declare() {
    const names = [];
    for (const id of [...Hw.touched]) {
      const b = ws.getBlockById(id);
      if (b && b.getRootBlock().type !== 'java_file') continue;   // still loose: wait until it has a place
      Hw.touched.delete(id);
      if (!b) continue;
      const name = b.getFieldValue('VAR'), type = b.getFieldValue('TYPE');
      if (!/^[A-Za-z_$][\w$]*$/.test(name) || !/^[A-Z][\w.]*$/.test(type) || declared(ws).some((v) => v.name === name)) continue;
      let home = b;
      const mouth = (c) => (c.type === 'java_class' ? 'BODY' : Object.entries(Env.specs[c.type]?.holds === 'class' ? Env.specs[c.type].args : {}).find(([, a]) => a.kind === 'members')?.[0]);
      while (home && !mouth(home)) home = home.getSurroundParent();
      // A parent class of the team's own may have the variable already.
      const parent = (home?.getFieldValue('HEAD') ?? Env.specs[home?.type]?.java?.[0] ?? '').match(/\bextends\s+([\w.]+)/)?.[1].split('.').pop();
      if (!home || (parent && !['LinearOpMode', 'OpMode'].includes(parent))) continue;
      let at = null;
      for (let m = home.getInputTargetBlock(mouth(home)); m; m = m.getNextBlock()) if (['java_var', 'java_vars'].includes(m.type)) at = m;
      Blockly.Events.setGroup(S_.group || true);
      const v = Blockly.serialization.blocks.append({type: 'java_var', fields: {MOD: 'private', TYPE: type, NAME: name}}, ws, {recordUndo: true});
      (at ? at.nextConnection : home.getInput(mouth(home)).connection).connect(v.previousConnection);
      Blockly.Events.setGroup(false);
      Hw.added.add(v.id);
      names.push(`${type} ${name}`);
    }
    if (names.length) status('Added the variable ' + names.join(', '));
    return names.length > 0;
  },
};
