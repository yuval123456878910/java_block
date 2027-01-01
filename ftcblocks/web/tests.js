'use strict';
// "Tests": say what a function has to answer, and let real Java on this computer check it.

const TEST_CHECKS = [['is', 'gives'], ['more', 'gives more than'], ['less', 'gives less than'], ['runs', 'works without an error'], ['stops', 'stops with an error'], ['rule', 'keeps its rule for many inputs'], ['test', 'is a test for other functions']];
/** A value to start with for each type. */
const TEST_START = {int: '0', long: '0', double: '0', float: '0', short: '0', byte: '0', boolean: 'true', String: '""'};

/** The window with the tests of the open file. fresh: the name of a function to make a new test for; kind: 'rule' to show the test of its rule, 'test' if the function is a test itself. */
async function testsDialog(fresh, kind) {
  if (Windows.front('tests')) return;
  await settle();
  const path = S_.path, text = cm.getValue(), got = await api('tests', {path, text});
  const all = got.tests, fns = got.functions, byId = {}, results = new Map();
  const index = () => { Object.keys(byId).forEach((k) => delete byId[k]); fns.forEach((f) => { byId[f.id] = f; }); };
  index();
  const mine = () => all.filter((t) => t.file === path);
  const many = () => new Set(fns.map((f) => f.id.slice(0, f.id.indexOf('(')).split('.').slice(0, -1).join('.'))).size > 1;
  const nameOf = (f) => `${many() ? f.id.slice(0, f.id.indexOf('(')) : f.name}(${f.params.map((p) => p.join(' ')).join(', ')})`;
  const ruleOf = (t) => byId[t.function]?.rule?.replace(/\breturned\b/g, '<return>');
  const short = (t) => (t.check === 'test' ? t.function.slice(0, t.function.indexOf('(')).split('.').pop() : t.check === 'rule' ? `${t.function.slice(0, t.function.indexOf('(')).split('.').pop()}(${t.args.map((a) => a || '…').join(', ')}): ${ruleOf(t) || 'does not stop'}` : `${t.function.slice(0, t.function.indexOf('(')).split('.').pop()}(${t.args.join(', ')}) ${t.result && t.want ? `→ ${t.result} ` : ''}${{is: '=', more: '>', less: '<', runs: 'works', stops: 'stops'}[t.check]}${['runs', 'stops'].includes(t.check) ? '' : ' ' + (t.want || '?')}`);
  const blank = (f) => ({file: path, function: f.id, args: f.params.map(([type]) => TEST_START[type] || 'null'), first: '', check: f.checks ? 'test' : f.type === 'void' ? 'runs' : 'is', want: ''});
  const list = el('div', {className: 'folders has-scrollbar'}), form = el('div', {className: 'form'}), sum = el('p', {id: 'tests-sum', role: 'status'});
  let at = mine()[0], busy = false;
  // A function with an ensure block has a test already: its rule.
  for (const f of fns) if (f.rule && !mine().some((t) => t.function === f.id && t.check === 'rule')) all.push({...blank(f), args: f.params.map(() => ''), check: 'rule'});
  // So has a function with “check that” blocks: it is a test itself.
  const told = (f) => mine().some((t) => t.function === f.id && t.check === 'test'), addTests = () => {
    for (const f of fns) if (f.checks && !told(f)) {
      const was = mine().find((t) => t.check === 'test' && !byId[t.function]);   // it has another name now
      if (was) was.function = f.id;
      else all.push(blank(f));
    }
  };
  addTests();
  at = mine()[0];
  const self = fresh && kind === 'test' && fns.find((f) => f.name === fresh && !f.params.length);
  if (self) {
    if (!told(self)) {
      all.push({...blank(self), check: 'test'});
      await api('save_tests', {tests: all});
    }
    at = mine().find((t) => t.function === self.id && t.check === 'test');
  }
  const ruled = fresh && kind === 'rule' && mine().find((t) => t.check === 'rule' && byId[t.function]?.name === fresh);
  if (ruled) at = ruled;
  const forNew = !kind && fresh && fns.find((f) => f.name === fresh);
  if (forNew) { at = blank(forNew); all.push(at); }

  /** The functions may have changed since this window was opened. */
  const lookAgain = async () => {
    if (S_.path !== path) return;
    await settle();
    fns.splice(0, fns.length, ...(await api('tests', {path, text: cm.getValue()})).functions);
    index();
    addTests();
  };
  const newTest = async () => {
    await lookAgain();
    if (fns.length) { at = blank(byId[at?.function] || fns[0]); all.push(at); }
    draw();
  };
  const makeFunction = async () => {
    if (S_.path !== path) throw new Error(`Open ${path.split('/').pop()} again first.`);
    const {home} = insertPlaces(), java = 'private double myFunction(double x) {\n    return x * 2;\n}';
    if (!home) throw new Error('This file has no class to put a function in.');
    putBlocks(await api('typed', {java}), null, home);
    fromBlocks();   // now, because Blockly waits with telling about it while its window is in the background
    await newTest();
    status('Change the blocks of myFunction to what you need, and say in the test what it has to give.');
  };

  const drawList = () => list.replaceChildren(
    ...mine().map((t) => {
      const r = results.get(t);
      return el('button', {type: 'button', 'aria-current': String(t === at), onclick: () => { at = t; draw(); }},
        el('span', {className: 'mark ' + (r?.state || ''), 'aria-label': {ok: 'passed', bad: 'failed', error: 'could not run'}[r?.state] || 'not run yet'}, {ok: '✓', bad: '✗', error: '!'}[r?.state] || '·'), short(t));
    }),
    el('button', {type: 'button', onclick: () => guard(newTest)}, '+ New test'));

  const draw = () => {
    drawList();
    if (!fns.length && !at) {
      return form.replaceChildren(el('div', {className: 'wide'}, el('p', {}, 'This file has no function of its own yet. A test calls a function and looks at what it did, so first you need one.'),
        el('button', {type: 'button', onclick: () => guard(makeFunction)}, 'Make a function with blocks')));
    }
    if (!at) return form.replaceChildren(el('p', {className: 'wide'}, 'Choose “New test” to say what a function has to answer. The tests are saved in the project (ftc-tests.json), so teammates get them too.'));
    const t = at, f = byId[t.function], changed = () => { results.delete(t); drawList(); drawResult(); };
    const input = (key, value, set, hint = '') => el('input', {type: 'text', spellcheck: false, value, placeholder: hint, 'aria-label': key, oninput: (e) => { set(e.target.value); changed(); }});
    const want = input('Expected result', t.want, (v) => { t.want = v; }, f?.type === 'boolean' ? 'true or false' : 'the right answer');
    want.hidden = ['runs', 'stops', 'rule', 'test'].includes(t.check);
    const check = el('select', {'aria-label': 'Check', onchange: () => {
      const was = t.check, plain = blank(f || {id: t.function, params: []}).args;
      t.check = check.value;
      if (t.check === 'rule') t.args = t.args.map((a, i) => (a === plain[i] ? '' : a));
      else if (was === 'rule') t.args = t.args.map((a, i) => (!a || /\d\s*(to|\.\.)\s*-?\d/.test(a) ? plain[i] : a));
      results.delete(t);
      draw();
    }},
      TEST_CHECKS.map(([v, l]) => el('option', {value: v, selected: v === t.check}, l)));
    const result = el('p', {className: 'wide result'});
    const drawResult = () => {
      const r = results.get(t);
      result.hidden = !r;
      result.className = 'wide result ' + (r?.state || '');
      result.textContent = !r ? '' : r.state === 'ok' ? `✓ Passed: it ${r.got}` : r.state === 'bad' ? `✗ Failed: it ${r.got}` : '! ' + r.message;
    };
    form.replaceChildren(...[
      el('label', {}, 'Function'), el('select', {'aria-label': 'Function', onchange: (e) => {
        const next = blank(byId[e.target.value]);
        Object.assign(t, next, {check: t.check === 'rule' ? 'rule' : next.check, result: ''}, t.check === 'rule' ? {args: next.args.map(() => '')} : {});
        results.delete(t);
        draw();
      }}, [...(f ? [] : [el('option', {value: t.function, selected: true, disabled: true}, t.function + ' (not in the file)')]), ...fns.map((x) => el('option', {value: x.id, selected: x.id === t.function}, nameOf(x)))]),
      ...(f?.params || []).flatMap(([type, name], i) => [el('label', {}, `${name} (${type})`), input(name, t.args[i] ?? '', (v) => { t.args[i] = v; }, t.check !== 'rule' ? '' : /^(int|long|short|byte|double|float|Integer|Long|Double|Float)$/.test(type) ? 'any number, or for example 0 to 10' : 'anything')]),
      ...(['runs', 'stops', 'rule', 'test'].includes(t.check) ? [] : [el('label', {}, 'Then look at'), input('Then look at', t.result || '', (v) => { t.result = v; }, f?.type === 'void' ? 'a variable, or leftDrive.getPower()' : 'the answer, or write a variable')]),
      el('label', {}, 'It'), el('div', {className: 'row'}, check, want),
      ...(t.check === 'test' ? [el('p', {className: 'hint wide'}, 'This function is the test: each “check that” block in it has to be true. Call the function you want to test in it.')] : [el('label', {}, 'Set first'), input('Set first', t.first, (v) => { t.first = v; }, 'optional, such as gamepad1.a = true')]),
      t.check === 'rule' ? el('p', {className: 'hint wide'}, ruleOf(t) ? `Its rule is “ensure: ${ruleOf(t)}”. The app tries many inputs and looks for one that breaks it, or stops the function.`
        : 'This function has no ensure block, so the app only looks for inputs that stop it with an error.') : null,
      result,
      el('span', {}), el('button', {type: 'button', onclick: () => { all.splice(all.indexOf(t), 1); at = mine().at(-1); draw(); }}, 'Delete this test')].filter(Boolean));
    drawResult();
  };
  draw();

  const runAll = async () => {
    if (busy || !all.length) return;
    busy = true;
    sum.className = '';
    sum.textContent = 'Running…';
    try {
      await settle();   // the program may have changed since this window was opened
      const now = S_.path === path ? cm.getValue() : (await api('read', {path})).text;
      const tests = [...all], {results: res} = await api('run_tests', {tests, path, text: now});
      tests.forEach((t, i) => { if (all.includes(t)) results.set(t, res[i]); });
      const bad = tests.filter((t, i) => res[i].state !== 'ok'), away = [...new Set(bad.filter((t) => t.file !== path).map((t) => t.file.split('/').pop()))];
      sum.className = bad.length ? 'bad' : 'ok';
      sum.textContent = (bad.length ? `${bad.length} of ${tests.length} did not pass.` : tests.length === 1 ? 'The test passed.' : `All ${tests.length} tests passed.`) + (away.length ? ` Also look in ${away.join(', ')}.` : '');
      const first = bad.find((t) => t.file === path);
      if (first && !self && results.get(at)?.state === 'ok') at = first;
      draw();
    } catch (e) {
      sum.className = 'bad';
      sum.textContent = e.message;
    } finally {
      busy = false;
    }
  };
  if (GUEST) sum.textContent = 'Only the person who shares this project can run the tests, on their computer. You can write and save them here.';
  if (self && !GUEST) runAll();
  await dialog('Tests', el('div', {}, el('div', {className: 'mine tests'}, list, form), sum), [...(GUEST ? [] : [['Run all tests', runAll]]), ['Save', async () => {
    try {
      await api('save_tests', {tests: all});
      status('Your tests are saved.');
      return true;
    } catch (e) {
      sum.className = 'bad';
      sum.textContent = e.message;
    }
  }], ['Cancel', null]], 760, {name: 'tests', height: 600});
}

/** Makes a function with blocks that tests this one. The user changes the numbers in it. */
async function writeTest(b) {
  const name = b.getFieldValue('NAME'), type = b.getFieldValue('TYPE').trim();
  await settle();
  const {functions} = await api('tests', {path: S_.path, text: cm.getValue()}), f = functions.find((x) => x.name === name && x.params.map((p) => p.join(' ')).join() === b.getFieldValue('PARAMS').split(',').map((x) => x.trim().replace(/\s+/g, ' ')).join()) || functions.find((x) => x.name === name);
  if (!f) throw new Error(`The app cannot read ${name}. Look for mistakes in the Java first.`);
  const call = `${name}(${f.params.map(([t]) => TEST_START[t] || 'null').join(', ')})`;
  let home = b;
  while (home.type !== 'java_class') home = holder(home);
  const taken = new Set(functions.map((x) => x.name)), first = 'test' + name[0].toUpperCase() + name.slice(1);
  let test = first;
  for (let i = 2; taken.has(test); i++) test = first + i;
  // It fails until the user has filled in the right answer.
  const body = type === 'void' ? `${call};\n    assert false;` : `assert ${call} == ${{boolean: 'false', String: '"?"'}[type] || (TEST_START[type] ? '-1' : 'null')};`;
  putBlocks(await api('typed', {java: `private void ${test}() {\n    ${body}\n}`}), null, home);
  fromBlocks();
  status(type === 'void' ? `In ${test}, put what has to be true after ${name} in “check that”. Then right-click ${test} to run it` : `Fill in the inputs and the right answer in ${test}. Then right-click it to run the test`);
}
