'use strict';
// Themes, and the sizes of all parts of the window. Both are remembered by the server.

/** The style sheets are in themes/. renderer: how Blockly draws; font: of the blocks, size in points; zoom: of the code at first; web: a font to wait for. */
const THEMES = {
  seven: {name: 'Windows 7', look: 'linear-gradient(#dceafa 45%, #9cc3ea 45%)'},
  xp: {name: 'Windows XP', look: 'linear-gradient(#0a5bee 35%, #ece9d8 35%)', font: 'Tahoma, "Segoe UI", "Noto Sans", sans-serif'},
  w98: {name: 'Windows 98', look: 'linear-gradient(#000080 35%, #c0c0c0 35%)', font: '"MS Sans Serif", Arial, "Noto Sans", sans-serif'},
  nes: {name: 'NES', look: 'linear-gradient(90deg, #209cee 33%, #92cc41 33% 66%, #e76e55 66%)', font: '"Press Start 2P", "Segoe UI Symbol", "Noto Sans", sans-serif', size: 7, web: '"Press Start 2P"'},
  ps1: {name: 'PlayStation', look: 'linear-gradient(#0d2289, #06093b)', font: 'Play, "Segoe UI", "Noto Sans", sans-serif', web: 'Play', dark: true},
  modern: {name: 'Modern', look: 'linear-gradient(#4c97ff 35%, #fff 35%)', renderer: 'zelos', size: 11, zoom: .75},
};
const theme = () => THEMES[document.documentElement.dataset.theme] || THEMES.seven;

/** name: [label, smallest, largest, step, normal, unit] */
const SIZES = {
  blocks: ['Blocks in the menu', 40, 130, 5, 70, '%'],
  menu: ['Block menu (Motors, Servos…)', 100, 320, 2, 152, 'px'],
  letters: ['Letters in the app', 75, 160, 5, 100, '%'],
  side: ['Project pane', 150, 500, 2, 236, 'px'],
  java: ['Java pane', 15, 80, 1, 38, '%'],
  text: ['Letters of the Java', 8, 32, .5, 12.5, 'px'],
  config: ['XML of the configuration', 15, 70, 1, 34, '%'],
  ai: ['AI pane', 280, 1000, 5, 480, 'px'],
};

const Sizes = {
  now: Object.fromEntries(Object.entries(SIZES).map(([k, s]) => [k, s[4]])),

  /** Changes sizes on the screen; keep: also remembers them. */
  set(some, keep = true) {
    for (const [k, v] of Object.entries(some)) {
      if (!SIZES[k] || !Number.isFinite(v)) continue;
      const [, min, max, , normal] = SIZES[k];
      this.now[k] = Math.min(max, Math.max(min, v));
      if (this.now[k] === normal) document.documentElement.style.removeProperty('--size-' + k);
      else document.documentElement.style.setProperty('--size-' + k, this.now[k]);
    }
    cancelAnimationFrame(this.frame);
    this.frame = requestAnimationFrame(() => this.fit('blocks' in some));
    if (keep) this.save();
  },

  /** Blockly and CodeMirror measure themselves, so they have to be told. */
  fit(menu) {
    if (!ws || !cm) return;
    if (menu) ws.getFlyout().reflow();
    if (!$('#view-code').hidden) {
      ws.getToolbox()?.handleToolboxItemResize();
      Blockly.svgResize(ws);
      cm.refresh();
    }
    if (!$('#ai').hidden) Ai.resized();
  },

  /** Lets the user drag an edge. at(event, bar) gives the new size; a double click brings the normal size back. */
  edge(bar, name, at) {
    bar.title = 'Drag to resize. Double-click for the normal size.';
    bar.onpointerdown = (e) => {
      if (e.button) return;
      e.preventDefault();
      bar.setPointerCapture(e.pointerId);
      bar.classList.add('dragging');
      const box = bar.parentElement.getBoundingClientRect();
      bar.onpointermove = (m) => this.set({[name]: Math.round(at(m.clientX, box))}, false);
      bar.onpointerup = bar.onpointercancel = () => {
        bar.onpointermove = bar.onpointerup = bar.onpointercancel = null;
        bar.classList.remove('dragging');
        this.save();
      };
    };
    bar.ondblclick = () => this.set({[name]: SIZES[name][4]});
  },

  setUp() {
    this.save = later(() => api('settings', {sizes: this.now}).catch((e) => status(e.message, true)), 400);
    this.edge($('#side-split'), 'side', (x, box) => x - $('#side').getBoundingClientRect().left);
    this.edge($('#menu-split'), 'menu', (x, box) => x - box.left);
    this.edge($('#split'), 'java', (x, box) => (box.right - x) / box.width * 100);
    this.edge($('#ai-split'), 'ai', (x) => $('#ai').getBoundingClientRect().right - x);
  },
};

/** Blockly closes the block menu whenever the zoom changes. With the setting on, it stays open. */
const BlockMenu = {
  stay: false,
  setUp() {
    const setScale = ws.setScale, hideChaff = ws.hideChaff, toolbox = ws.getToolbox(), autoHide = toolbox.autoHide;
    let zooming = false;
    ws.setScale = function (scale) {
      const before = zooming;
      zooming = true;
      try { setScale.call(this, scale); } finally { zooming = before; }
    };
    ws.hideChaff = function (keep) { hideChaff.call(this, keep || (zooming && BlockMenu.stay)); };
    // The + and - buttons also take the focus from the menu, which closes it too.
    toolbox.autoHide = function (keep) { autoHide.call(this, keep || (zooming && BlockMenu.stay)); };
    $('#blockly').addEventListener('pointerdown', (e) => {
      if (!e.target.closest('.blocklyZoom')) return;
      zooming = true;
      setTimeout(() => { zooming = false; });
    }, true);
  },
};

/** The page is loaded again for another theme, because the blocks are drawn and measured differently. */
async function useTheme(id) {
  if (id === document.documentElement.dataset.theme) return;
  const loose = S_.path ? ws.getTopBlocks(false).filter((b) => b.type !== 'java_file').length : 0;
  if (loose && !(await ask('Change theme', 'Some blocks are not attached to your program, and changing the theme removes them. Your Java is not affected.', 'Change theme', 'Cancel'))) return;
  await settle();
  if (Cfg.path && Cfg.save.pending()) await Cfg.saveNow();
  await api('settings', {theme: id, sizes: Sizes.now});
  sessionStorage.setItem('again', JSON.stringify({root: S_.project?.root, path: S_.path, config: $('#view-config').hidden ? null : Cfg.path, settings: true}));
  location.reload();
}

/** After a change of theme: back to the file that was open. */
async function openAgain() {
  const was = JSON.parse(sessionStorage.getItem('again') || 'null');
  sessionStorage.removeItem('again');
  if (!was || was.root !== S_.project?.root) return;
  if (was.path) await openFile(was.path);
  if (was.config) await openConfig(was.config);
  if (was.settings) settingsDialog();
}

async function settingsDialog() {
  const root = document.documentElement;
  const looks = el('div', {className: 'themes'}, Object.entries(THEMES).map(([id, t]) =>
    el('button', {type: 'button', 'aria-pressed': String(id === root.dataset.theme), onclick: () => guard(() => useTheme(id))}, el('i', {style: 'background:' + t.look}), t.name)));
  const dark = el('input', {type: 'checkbox', id: 'set-dark', checked: root.classList.contains('dark'), disabled: !!theme().dark, onchange: () => run('dark')});
  const stay = el('input', {type: 'checkbox', id: 'set-stay', checked: BlockMenu.stay, onchange: () => guard(async () => {
    BlockMenu.stay = stay.checked;
    await api('settings', {stay: stay.checked});
  })});
  const sliders = {}, rows = Object.entries(SIZES).map(([k, [label, min, max, step, , unit]]) => {
    const out = el('output', {});
    const show = () => { out.textContent = Math.round(Sizes.now[k] * 10) / 10 + (unit === '%' ? '%' : ''); };
    const bar = el('input', {type: 'range', id: 'size-' + k, min, max, step, value: Sizes.now[k], oninput: () => { Sizes.set({[k]: Number(bar.value)}); show(); }});
    sliders[k] = () => { bar.value = Sizes.now[k]; show(); };
    show();
    return [el('label', {htmlFor: 'size-' + k}, label), bar, out];
  });
  await dialog('Themes and sizes', el('div', {}, el('h2', {}, 'Theme'), looks,
    el('div', {}, dark, el('label', {htmlFor: 'set-dark'}, theme().dark ? 'Dark mode (this theme is always dark)' : 'Dark mode')),
    el('h2', {style: 'margin-top:14px'}, 'Sizes'), el('div', {className: 'sizes'}, rows.flat()),
    el('div', {}, stay, el('label', {htmlFor: 'set-stay'}, 'Keep the block menu open when I zoom')),
    el('p', {className: 'hint'}, 'You can also drag the edges between the panes, and the bottom right corner of a window like this one.'),
    el('button', {type: 'button', onclick: () => {
      Sizes.set(Object.fromEntries(Object.entries(SIZES).map(([k, s]) => [k, s[4]])));
      Object.values(sliders).forEach((f) => f());
    }}, 'Normal sizes')), [['Close', null]], 560);
}
