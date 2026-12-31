'use strict';
// Suggestions while typing Java. The server knows the classes (complete.py).

const Complete = {
  setUp() {
    cm.on('inputRead', (_, change) => {
      if (change.origin !== '+input' || cm.state.completionActive || cm.getOption('readOnly')) return;
      const typed = change.text[change.text.length - 1];
      if (typed === '.' || /^\w$/.test(typed) && /(^|[^\w.])[A-Za-z_]\w$|\.\w$/.test(cm.getLine(cm.getCursor().line).slice(0, cm.getCursor().ch))) this.show(false);
    });
    cm.addKeyMap({'Ctrl-Space': () => this.show(true)});
  },

  show(asked) {
    if (!S_.path) return;
    cm.showHint({completeSingle: false, closeCharacters: /[\s()[\]{};:>,=+*/!&|"'-]/, hint: () => this.find(asked)});
  },

  async find(asked) {
    const text = cm.getValue(), to = cm.getCursor();
    const got = await api('complete', {path: S_.path, text, offset: cm.indexFromPos(to)}).catch(() => ({items: []}));
    if (!got.items.length || cm.getValue() !== text) {
      if (asked && !got.items.length) status('No suggestions here');
      return null;
    }
    return {from: {line: to.line, ch: to.ch - got.part}, to, list: got.items.map((i) => ({
      text: i.text, className: 'suggestion', render: (row) => row.append(el('b', {}, i.show), el('span', {}, i.type)), hint: (_, data) => this.put(data, i)}))};
  },

  put({from, to}, item) {
    cm.operation(() => {
      const next = cm.getRange(cm.getCursor(), {line: to.line, ch: to.ch + 1}), call = item.text.endsWith('()');
      cm.replaceRange(call && next === '(' ? item.text.slice(0, -2) : item.text, from, cm.getCursor(), 'complete');
      if (call && item.args && next !== '(') cm.setCursor({line: cm.getCursor().line, ch: cm.getCursor().ch - 1});
      if (item.imports) this.addImport(item.imports);
    });
  },

  addImport(name) {
    const lines = cm.getValue().split('\n'), pkg = name.slice(0, name.lastIndexOf('.'));
    if (lines.some((l) => [`import ${name};`, `import ${pkg}.*;`].includes(l.trim()))) return;
    let at = -1, last = -1;
    lines.forEach((l, i) => { if (/^\s*package\s/.test(l)) at = i; if (/^\s*import\s/.test(l)) last = i; });
    const after = last >= 0 ? last : at;
    cm.replaceRange((after === at && at >= 0 ? '\n' : '') + `import ${name};\n`, {line: after + 1, ch: 0}, null, 'complete');
  },
};
