'use strict';
// "Tests": say what a function has to answer, and let real Java on this computer check it.

const TEST_CHECKS = [['is', 'returns'], ['more', 'returns more than'], ['less', 'returns less than'], ['stops', 'stops with an error'], ['rule', 'keeps its rule for many inputs']];

/** The window with the tests of the open file. fresh: the name of a function to make a new test for; rule: show the test of its rule. */
async function testsDialog(fresh, rule) {
  if (Windows.front('tests')) return;
  await settle();
  const path = S_.path, text = cm.getValue(), got = await api('tests', {path, text});
  const all = got.tests, fns = got.functions, byId = Object.fromEntries(fns.map((f) => [f.id, f])), results = new Map();
  const mine = () => all.filter((t) => t.file === path);
  const many = new Set(fns.map((f) => f.id.slice(0, f.id.indexOf('(')).split('.').slice(0, -1).join('.'))).size > 1;
  const nameOf = (f) => `${many ? f.id.slice(0, f.id.indexOf('(')) : f.name}(${f.params.map((p) => p.join(' ')).join(', ')})`;
  const ruleOf = (t) => byId[t.function]?.rule?.replace(/\breturned\b/g, '<return>');
  const short = (t) => (t.check === 'rule' ? `${t.function.slice(0, t.function.indexOf('(')).split('.').pop()}(${t.args.map((a) => a || '…').join(', ')}): ${ruleOf(t) || 'does not stop'}` : `${t.function.slice(0, t.function.indexOf('(')).split('.').pop()}(${t.args.join(', ')}) ${{is: '=', more: '>', less: '<', stops: 'stops'}[t.check]}${t.check === 'stops' ? '' : ' ' + (t.want || '?')}`);
  const start = {int: '0', long: '0', double: '0', float: '0', short: '0', byte: '0', boolean: 'true', String: '""'};
  const blank = (f) => ({file: path, function: f.id, args: f.params.map(([type]) => start[type] || 'null'), first: '', check: 'is', want: ''});
  const list = el('div', {className: 'folders has-scrollbar'}), form = el('div', {className: 'form'}), sum = el('p', {id: 'tests-sum', role: 'status'});
  let at = mine()[0], busy = false;
  // A function with an ensure block has a test already: its rule.
  for (const f of fns) if (f.rule && !mine().some((t) => t.function === f.id && t.check === 'rule')) all.push({...blank(f), args: f.params.map(() => ''), check: 'rule'});
  at = mine()[0];
  const ruled = fresh && rule && mine().find((t) => t.check === 'rule' && byId[t.function]?.name === fresh);
  if (ruled) at = ruled;
  const forNew = !ruled && fresh && fns.find((f) => f.name === fresh);
  if (forNew) { at = blank(forNew); all.push(at); }

  const drawList = () => list.replaceChildren(
    ...mine().map((t) => {
      const r = results.get(t);
      return el('button', {type: 'button', 'aria-current': String(t === at), onclick: () => { at = t; draw(); }},
        el('span', {className: 'mark ' + (r?.state || ''), 'aria-label': {ok: 'passed', bad: 'failed', error: 'could not run'}[r?.state] || 'not run yet'}, {ok: '✓', bad: '✗', error: '!'}[r?.state] || '·'), short(t));
    }),
    el('button', {type: 'button', disabled: !fns.length, onclick: () => { at = blank(byId[at?.function] || fns[0]); all.push(at); draw(); }}, '+ New test'));

  const draw = () => {
    drawList();
    if (!fns.length && !at) {
      return form.replaceChildren(el('p', {className: 'wide'}, 'This file has no function that returns something. A test calls a function and compares its answer, for example a function that works out the power for a distance.'));
    }
    if (!at) return form.replaceChildren(el('p', {className: 'wide'}, 'Choose “New test” to say what a function has to answer. The tests are saved in the project (ftc-tests.json), so teammates get them too.'));
    const t = at, f = byId[t.function], changed = () => { results.delete(t); drawList(); drawResult(); };
    const input = (key, value, set, hint = '') => el('input', {type: 'text', spellcheck: false, value, placeholder: hint, 'aria-label': key, oninput: (e) => { set(e.target.value); changed(); }});
    const want = input('Expected result', t.want, (v) => { t.want = v; }, f?.type === 'boolean' ? 'true or false' : 'the right answer');
    want.hidden = ['stops', 'rule'].includes(t.check);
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
        Object.assign(t, next, {check: t.check}, t.check === 'rule' ? {args: next.args.map(() => '')} : {});
        results.delete(t);
        draw();
      }}, [...(f ? [] : [el('option', {value: t.function, selected: true, disabled: true}, t.function + ' (not in the file)')]), ...fns.map((x) => el('option', {value: x.id, selected: x.id === t.function}, nameOf(x)))]),
      ...(f?.params || []).flatMap(([type, name], i) => [el('label', {}, `${name} (${type})`), input(name, t.args[i] ?? '', (v) => { t.args[i] = v; }, t.check !== 'rule' ? '' : /^(int|long|short|byte|double|float|Integer|Long|Double|Float)$/.test(type) ? 'any number, or for example 0 to 10' : 'anything')]),
      el('label', {}, 'It'), el('div', {className: 'row'}, check, want),
      el('label', {}, 'Set first'), input('Set first', t.first, (v) => { t.first = v; }, 'optional, such as gamepad1.a = true'),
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
      if (first && results.get(at)?.state === 'ok') at = first;
      draw();
    } catch (e) {
      sum.className = 'bad';
      sum.textContent = e.message;
    } finally {
      busy = false;
    }
  };
  if (GUEST) sum.textContent = 'Only the person who shares this project can run the tests, on their computer. You can write and save them here.';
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
