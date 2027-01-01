'use strict';
// "My Blocks": turn any line of Java into a block, with its own tab and colour.

const SLOT_KINDS = [['value', 'socket for a block'], ['text', 'text box'], ['config', 'configured device'], ['name:motor', 'motor variable'],
  ['name:servo', 'servo variable'], ['name:any', 'any variable'], ['opt:', 'choices (write a|b|c)']];

async function customDialog() {
  if (Windows.front('custom')) return;
  let blocks = structuredClone(S_.info.custom), at = blocks.length ? 0 : -1;
  const list = el('div', {className: 'folders has-scrollbar'}), form = el('div', {className: 'form'}), error = el('p', {className: 'bad', hidden: true});

  const draw = () => {
    list.replaceChildren(
      ...blocks.map((b, i) => el('button', {type: 'button', 'aria-current': String(i === at), onclick: () => { at = i; draw(); }},
        el('span', {className: 'chip', style: `background:${b.colour}`}), b.label || '(no text)')),
      el('button', {type: 'button', onclick: () => {
        blocks.push({label: 'shoot at %speed', java: 'shooter.shoot($speed);', shape: 'stmt', tab: 'My Blocks', colour: '#c2406b', slots: {}});
        at = blocks.length - 1;
        draw();
      }}, '+ New block'));
    const b = blocks[at];
    if (!b) return form.replaceChildren(el('p', {className: 'wide'}, 'Choose “New block” to turn a line of Java into a block of your own. Your blocks are saved in the project (ftc-blocks.json), so teammates get them too.'));
    b.slots ||= {};
    const slots = el('div', {className: 'form wide'});
    const drawSlots = () => {
      const names = [...new Set([...b.java.matchAll(/(\$\$?)([A-Za-z_]\w*)/g)].filter((m) => m[1] === '$').map((m) => m[2]))];
      for (const k of Object.keys(b.slots)) if (!names.includes(k)) delete b.slots[k];
      slots.replaceChildren(...names.flatMap((n) => {
        const now = b.slots[n] || 'value', isOpt = now.startsWith('opt:');
        const kind = el('select', {'aria-label': n}, [...SLOT_KINDS, ...(isOpt || SLOT_KINDS.some(([v]) => v === now) ? [] : [[now, now]])].map(([v, l]) => el('option', {value: v, selected: isOpt ? v === 'opt:' : v === now}, l)));
        const opts = el('input', {type: 'text', value: isOpt ? now.slice(4) : '', placeholder: 'FAST|SLOW', hidden: !isOpt, 'aria-label': 'choices'});
        const sync = () => { opts.hidden = kind.value !== 'opt:'; b.slots[n] = kind.value === 'opt:' ? 'opt:' + opts.value : kind.value; drawRules(); };
        kind.onchange = sync;
        opts.oninput = sync;
        return [el('label', {}, 'Slot ' + n), el('div', {className: 'row'}, kind, opts)];
      }));
    };
    const rules = el('div', {className: 'wide'});
    const drawRules = () => { if (Rules.on) rules.replaceChildren(Rules.form(b)); };
    const field = (label, input) => [el('label', {}, label), input];
    const java = el('textarea', {rows: 3, spellcheck: false, oninput: (e) => { b.java = e.target.value; drawSlots(); drawRules(); }});
    java.value = b.java;
    form.replaceChildren(
      ...field('Text on block', el('input', {type: 'text', value: b.label, oninput: (e) => { b.label = e.target.value; }, onchange: draw})),
      ...field('Java', java),
      el('p', {className: 'hint wide'}, 'Write $name where something can change, and $$body; between { } for blocks inside. Use %name in the text to place a slot.'),
      slots,
      ...field('Shape', el('select', {onchange: (e) => { b.shape = e.target.value; }},
        [['stmt', 'command (ends with ;)'], ['expr', 'value'], ['member', 'part of a class (field, method or class)'], ['anno', 'annotation (@…)']].map(([v, l]) => el('option', {value: v, selected: b.shape === v}, l)))),
      ...field('Tab', el('input', {type: 'text', value: b.tab, oninput: (e) => { b.tab = e.target.value; }})),
      ...field('Colour', el('input', {type: 'color', value: b.colour, oninput: (e) => { b.colour = e.target.value; }, onchange: draw})),
      rules,
      ...field('', el('button', {type: 'button', onclick: () => { blocks.splice(at, 1); at = blocks.length - 1; draw(); }}, 'Delete this block')));
    drawSlots();
    drawRules();
  };
  draw();

  const saved = await dialog('My blocks', el('div', {}, el('div', {className: 'mine'}, list, form), error), [['Save', async () => {
    try {
      return await api('save_custom', {blocks});
    } catch (e) {
      error.hidden = false;
      error.textContent = e.message;
    }
  }], ['Cancel', null]], 780, {name: 'custom', height: 640});
  if (!saved) return;
  await useBlocks(saved);
  showPalette('custom');
  status('Your blocks are saved.');
}

/** Code that matches a new block turns into it. */
async function useBlocks(got) {
  const text = cm.getValue();
  useProject({...got, project: S_.project});
  if (!S_.path) return;
  const now = await api('parse', {text});
  if (now.block && text === cm.getValue()) showBlocks(now.block, true);
}

/** Loads the blocks again after another program, such as Claude Code, changed ftc-blocks.json. */
async function lookForBlocks() {
  if (!S_.project || document.hidden || asking() || Windows.open.has('custom')) return;
  await queue(async () => {
    const busy = () => fromBlocks.pending() || fromText.pending() || ws.isDragging();
    const {stamp} = await api('custom_stamp');
    if (stamp === S_.info.customStamp || busy()) return;
    const got = await api('reload_blocks');
    S_.info.customStamp = got.customStamp;
    if (got.damaged) return status(got.damaged, true);
    const errors = got.blockErrors;
    await useBlocks({...got, blockErrors: []});   // no window here: the user may be typing to the agent
    if (errors.length) status(errors.join(' '), true); else status('My Blocks: loaded your changed blocks.');
  });
}
