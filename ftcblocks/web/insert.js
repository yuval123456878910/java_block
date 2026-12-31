'use strict';
// "Insert code": type or paste Java, and it goes into the file as blocks.

/** Name, Java, and true or false if it is only for regular Java or only for robots. */
const INSERT_PARTS = [
  ['Function', 'private double myFunction(double x) {\n    return x * 2;\n}'], ['Print', 'System.out.println("Hello");'], ['Show on Driver Station', 'telemetry.addData("Name", "value");\ntelemetry.update();', false],
  ['Join text', 'String text = "Speed: " + 5;'], ['Find', 'int place = "robot".indexOf("bot");'], ['Contains', 'if ("robot".contains("bot")) {\n}'],
  ['List', 'List<String> items = new ArrayList<>();\nitems.add("a");'], ['If', 'if (gamepad1.a) {\n}', false], ['If', 'if (1 < 2) {\n}', true], ['Loop', 'for (int i = 0; i < 10; i++) {\n}'], ['Wait', 'sleep(500);', false]];

/** Where commands can go: under the selected block, or at the end of a function. */
function insertPlaces() {
  const out = [], chosen = ws.getBlockById(S_.selected);
  let m = chosen;
  while (m && !['java_method', 'java_constructor'].includes(m.type)) m = m.getSurroundParent();
  if (chosen && m && chosen !== m && chosen.nextConnection && !chosen.isInFlyout) out.push({name: 'Below the selected block', below: chosen});
  const all = ws.getAllBlocks(true).filter((b) => b.type === 'java_method' && b.getSurroundParent());
  if (all.includes(m)) all.unshift(...all.splice(all.indexOf(m), 1));
  else all.sort((a, b) => (b.getFieldValue('NAME') === 'runOpMode') - (a.getFieldValue('NAME') === 'runOpMode'));
  for (const b of all) out.push({name: `At the end of ${b.getFieldValue('NAME')}()`, end: b});
  const around = (b) => { while (b && b.type !== 'java_class') b = b.getSurroundParent(); return b; };
  const home = around(chosen) || ws.getAllBlocks(true).find((b) => b.type === 'java_class');
  return {out, home};
}

async function insertDialog() {
  await settle();
  const {out, home} = insertPlaces();
  const error = el('p', {className: 'bad', hidden: true});
  const java = el('textarea', {rows: 9, spellcheck: false, className: 'code', 'aria-label': 'Java', placeholder: 'Write or paste Java here'});
  const where = el('select', {'aria-label': 'Where'}, out.map((p, i) => el('option', {value: i}, p.name)));
  const parts = el('div', {className: 'parts'}, INSERT_PARTS.filter(([, , regular]) => regular === undefined || regular === S_.project.regular).map(([name, text]) => el('button', {type: 'button', onclick: () => {
    const before = java.value.slice(0, java.selectionStart);
    java.setRangeText((before && !before.endsWith('\n') ? '\n' : '') + text + '\n', java.selectionStart, java.selectionEnd, 'end');
    java.focus();
  }}, name)));
  const got = await dialog('Insert code', el('div', {className: 'insert'}, el('p', {}, 'Write Java, or start with one of these:'), parts, java,
    el('div', {className: 'row'}, el('label', {}, 'Where'), where),
    el('p', {className: 'hint'}, 'Commands go to the place you choose. Whole functions and variables with “private” or “public” go into the class.'), error), [['Insert', async () => {
    const fail = (text) => { error.hidden = false; error.textContent = text; };
    try {
      const res = await api('typed', {java: java.value});
      if (res.error) return fail(res.error);
      if (res.blocks.length && !(res.kind === 'member' ? home : out.length)) return fail(res.kind === 'member' ? 'This file has no class.' : 'This file has no function to put it in.');
      return res;
    } catch (e) {
      fail(e.message);
    }
  }], ['Cancel', null]], 620);
  if (!got) return;
  putBlocks(got, out[where.value], home);
}

/** Connects the new blocks and adds the imports. One step for undo. */
function putBlocks({imports, kind, blocks}, place, home) {
  Blockly.Events.setGroup(true);
  S_.group = Blockly.Events.getGroup();
  try {
    if (blocks.length) {
      const first = Blockly.serialization.blocks.append(nest(blocks), ws, {recordUndo: true});
      let last = first;
      while (last.getNextBlock()) last = last.getNextBlock();
      let at;
      if (kind !== 'member' && place.below) at = place.below.nextConnection;
      else {
        const body = (kind === 'member' ? home : place.end).getInput('BODY').connection;
        at = body;
        for (let b = body.targetBlock(); b; b = b.getNextBlock()) {
          if (kind !== 'member' && !b.getNextBlock() && ['java_return', 'rule_return'].includes(b.type)) break;   // nothing runs after a return
          at = b.nextConnection || at;
        }
      }
      const after = at.targetConnection;
      at.connect(first.previousConnection);
      if (after && last.nextConnection && after.getSourceBlock() !== last.getNextBlock()) last.nextConnection.connect(after);
      for (let p = first.getSurroundParent(); p; p = p.getSurroundParent()) if (p.isCollapsed()) p.setCollapsed(false);
      ws.centerOnBlock(first.id);
      Blockly.common.setSelected(first);
    }
    const have = new Set(ws.getBlocksByType('java_import').map((b) => b.getFieldValue('NAME')));
    const fresh = imports.filter((n) => !have.has(n));
    if (fresh.length) insertImports(fresh);
  } finally {
    Blockly.Events.setGroup(false);
  }
  status('Inserted your code.');
}
