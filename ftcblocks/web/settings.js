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
  tokyo: {name: 'Tokyo Night', look: 'linear-gradient(90deg, #1a1b26 40%, #7aa2f7 40% 60%, #bb9af7 60% 80%, #7dcfff 80%)', renderer: 'zelos', size: 11, zoom: .75, dark: true, night: true},
  catppuccin: {name: 'Catppuccin', look: 'linear-gradient(90deg, #1e1e2e 40%, #cba6f7 40% 60%, #a6e3a1 60% 80%, #89dceb 80%)', renderer: 'zelos', size: 11, zoom: .75, dark: true, night: true},
  dracula: {name: 'Dracula', look: 'linear-gradient(90deg, #282a36 40%, #bd93f9 40% 60%, #ff79c6 60% 80%, #8be9fd 80%)', renderer: 'zelos', size: 11, zoom: .75, dark: true, night: true},
  monokai: {name: 'Monokai Pro', look: 'linear-gradient(90deg, #2d2a2e 40%, #ffd866 40% 60%, #ff6188 60% 80%, #78dce8 80%)', renderer: 'zelos', size: 11, zoom: .75, dark: true, night: true},
  synthwave: {name: 'SynthWave ’84', look: 'linear-gradient(90deg, #262335 40%, #ff7edb 40% 60%, #fede5d 60% 80%, #36f9f6 80%)', renderer: 'zelos', size: 11, zoom: .75, dark: true, night: true},
};
const theme = () => THEMES[document.documentElement.dataset.theme] || THEMES.seven;

/** The colours of the terminals; the night themes bring their own. */
function terminalColours() {
  if (!theme().night) return {background: '#0c0c0c', foreground: '#e6e6e6'};
  const css = getComputedStyle(document.documentElement), c = (name) => css.getPropertyValue('--c-' + name).trim();
  const out = {background: c('low'), foreground: c('fg'), cursor: c('main'), selectionBackground: c('pick'), black: c('up'), brightBlack: c('note'), white: c('fg'), brightWhite: '#ffffff'};
  for (const [ansi, name] of [['Red', 'red'], ['Green', 'green'], ['Yellow', 'yellow'], ['Blue', 'blue'], ['Magenta', 'purple'], ['Cyan', 'cyan']]) out[ansi.toLowerCase()] = out['bright' + ansi] = c(name);
  return out;
}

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
  tools: ['Terminal pane', 120, 700, 5, 250, 'px'],
};

const Sizes = {
  now: Object.fromEntries(Object.entries(SIZES).map(([k, s]) => [k, s[4]])),

  waiting: false, took: 0,
  changed: new Set(),   // the sizes that fit() still has to look at

  /** The elements that use a size. On the root, each step of a drag would restyle the whole page, with every block. */
  users: (k) => document.querySelectorAll({side: '#side', menu: '.blocklyToolbox, #menu-split', java: '#java-pane', text: '#java', config: '#cfg-side', ai: '#ai', tools: '#tools'}[k] || ':root'),

  /** Changes sizes on the screen; keep: also remembers them. */
  set(some, keep = true) {
    for (const [k, v] of Object.entries(some)) {
      if (!SIZES[k] || !Number.isFinite(v)) continue;
      const [, min, max, , normal] = SIZES[k];
      this.now[k] = Math.min(max, Math.max(min, v));
      for (const e of this.users(k)) {
        if (this.now[k] === normal) e.style.removeProperty('--size-' + k);
        else e.style.setProperty('--size-' + k, this.now[k]);
      }
    }
    Object.keys(some).forEach((k) => this.changed.add(k));
    if (!this.waiting) {
      this.waiting = true;
      const next = () => requestAnimationFrame(() => {
        this.waiting = false;
        const start = performance.now();
        this.fit();
        this.took = performance.now() - start;
      });
      // With a very long program this is slow. Then the edge still follows the mouse, and the blocks follow a few times a second.
      if (this.took > 20) setTimeout(next, Math.min(250, this.took * 3)); else next();
    }
    if (keep) this.save();
  },

  /** Blockly and CodeMirror measure themselves, so they have to be told. */
  fit() {
    if (!ws || !cm) return;
    const changed = this.changed;
    this.changed = new Set();
    if (changed.has('blocks')) ws.getFlyout().reflow();
    if (!$('#view-code').hidden) {
      if (changed.has('menu') || changed.has('letters')) ws.getToolbox()?.handleToolboxItemResize();   // moves the code along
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
      bar.onpointermove = (m) => this.set({[name]: Math.round(at(m.clientX, box, m.clientY))}, false);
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

/** Blockly closes the block menu at every click, drag or zoom. With the setting on, only its own category, Escape or another tab closes it. */
const BlockMenu = {
  stay: false,

  set(stay) {
    this.stay = stay;
    ws.getFlyout().setAutoClose(!stay);
    ws.getFlyout().reflow();
    Blockly.svgResize(ws);
  },

  setUp() {
    // The open menu lies over the code, as always, and does not push it aside. It leaves at least half of the room for the code.
    const metrics = ws.getMetricsManager(), measure = metrics.getFlyoutMetrics;
    metrics.getFlyoutMetrics = function (own) { return {...measure.call(this, own), ...(BlockMenu.stay && {width: 0, height: 0})}; };
    // Blockly would push the code aside here as well, and it jumped to and fro while a pane was resized.
    const place = ws.getToolbox().handleToolboxItemResize;
    ws.getToolbox().handleToolboxItemResize = function () {
      const menu = ws.getFlyout();
      menu.autoClose = true;
      try { place.call(this); } finally { menu.autoClose = !BlockMenu.stay; }
    };
    let width = 0;
    Object.defineProperty(ws.getFlyout(), 'width_', {
      get: () => (BlockMenu.stay ? Math.min(width, Math.max(160, (ws.getCachedParentSvgSize().width - ws.getToolbox().getWidth()) / 2)) : width),
      set: (v) => { width = v; },
    });
    // Without auto-close Blockly ignores a click on a block of the menu; it should still add the block to the code.
    const click = Blockly.Gesture.prototype.doBlockClick, toolbox = ws.getToolbox(), autoHide = toolbox.autoHide;
    toolbox.autoHide = function (keep) { autoHide.call(this, keep || BlockMenu.stay); };
    Blockly.Gesture.prototype.doBlockClick = function () {
      const menu = ws.getFlyout();
      if (!BlockMenu.stay || this.flyout !== menu) return click.call(this);
      menu.autoClose = true;
      menu.hide = () => {};
      const before = new Set(ws.getTopBlocks(false));
      try { click.call(this); } finally { delete menu.hide; menu.autoClose = false; }
      const added = ws.getTopBlocks(false).find((b) => !before.has(b));   // it lies under the menu now
      if (added) added.moveBy((ws.getToolbox().getWidth() + menu.getWidth() + 24 - ws.getOriginOffsetInPixels().x) / ws.scale - added.getRelativeToSurfaceXY().x, 0);
    };
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && this.stay && !asking() && $('#blockly').contains(e.target)) toolbox.clearSelection();
    });
  },
};

/** The page is loaded again for another theme, because the blocks are drawn and measured differently. */
async function useTheme(id) {
  if (id === document.documentElement.dataset.theme) return;
  Windows.check();
  const loose = S_.path ? ws.getTopBlocks(false).filter((b) => b.type !== 'java_file' && !Apart.marker(b)).length : 0;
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
  if (was.settings) showView('settings');
}

/** Other colours for only one part, next to the theme: code (the Java), menu (the block menu), or both at once. */
function partColours() {
  const root = document.documentElement, night = Object.entries(THEMES).filter(([, t]) => t.night);
  const own = (part) => (theme().night && part === 'code' ? root.dataset.theme : '');   // see palettes.css
  const chosen = (part) => ((root.dataset[part] || '') === own(part) ? '' : root.dataset[part]);
  const list = (id, parts) => el('select', {id: 'set-' + id, onchange: (e) => guard(async () => {
    const v = e.target.value;
    for (const part of parts) if (v || own(part)) root.dataset[part] = v || own(part); else delete root.dataset[part];
    show();
    await api('settings', Object.fromEntries(parts.map((part) => [part, v])));
  })}, el('option', {value: ''}, 'Same as the theme'), night.map(([k, t]) => el('option', {value: k}, t.name)));
  const code = list('code', ['code']), menu = list('menu', ['menu']), both = list('both', ['code', 'menu']);
  both.append(el('option', {value: 'different', disabled: true, hidden: true}, 'Different'));
  const show = () => {
    code.value = chosen('code');
    menu.value = chosen('menu');
    both.value = code.value === menu.value ? code.value : 'different';
  };
  show();
  return el('div', {className: 'parts'}, [['Colours of the Java code', code], ['Colours of the block menu', menu], ['Both', both]].flatMap(([t, box]) => [el('label', {htmlFor: box.id}, t), box]));
}

const Settings = {at: 0};   // the part that is shown

/** Draws the Settings tab. */
function drawSettings() {
  const root = document.documentElement;
  const looks = el('div', {className: 'themes'}, Object.entries(THEMES).map(([id, t]) =>
    el('button', {type: 'button', 'aria-pressed': String(id === root.dataset.theme), onclick: () => guard(() => useTheme(id))}, el('i', {style: 'background:' + t.look}), t.name)));
  const dark = el('input', {type: 'checkbox', id: 'set-dark', checked: root.classList.contains('dark'), disabled: !!theme().dark, onchange: () => run('dark')});
  const stay = el('input', {type: 'checkbox', id: 'set-stay', checked: BlockMenu.stay, onchange: () => guard(async () => {
    BlockMenu.set(stay.checked);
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
  const rules = el('input', {type: 'checkbox', id: 'set-rules', checked: Rules.on, onchange: () => guard(async () => {
    await queue(async () => {
      const got = await api('settings', {rules: rules.checked});
      Rules.set(rules.checked);
      await useBlocks(got);
    });
  })});
  const common = el('input', {type: 'checkbox', id: 'set-common', checked: S_.info.common, disabled: !!S_.project?.regular, onchange: () => guard(async () => {
    await queue(async () => useBlocks(await api('settings', {common: common.checked})));
    showPalette(common.checked ? 'common' : S_.tab);
  })});
  const blocks = el('div', {role: 'tabpanel', hidden: true},
    el('div', {}, common, el('label', {htmlFor: 'set-common'}, S_.project?.regular ? 'Common functions (always on for regular Java)' : 'Common functions')),
    el('p', {className: 'hint'}, 'Adds a Common tab to the block menu with the functions people use most in Java: print, join, find, contains and replace for text; '
      + 'add, get, remove and sort for lists; maps, random numbers and the time. The import a block needs is added by itself.'));
  const experimental = el('div', {id: 'set-experimental', role: 'tabpanel', hidden: true},
    el('p', {}, 'New things that may still change. They are off until you turn them on.'),
    el('div', {}, rules, el('label', {htmlFor: 'set-rules'}, 'Rules')),
    el('p', {className: 'hint'}, 'Adds a Rules group to the block menu, on the FTC tab (in regular Java on the Java tab). “ensure: <return> > 10” at the top of a function checks everything the function returns, and is tested with many inputs in Edit > Tests. '
      + '“allow if” and “only continue if” return only if a condition matches. '
      + 'You can also give your own blocks rules in the My blocks window: where a block may go, whether it may be used only once, and which values it accepts. '
      + 'A block that breaks a rule does not snap in, and Java that breaks one gets a warning. The Java itself is never changed.'),
    el('button', {type: 'button', id: 'set-myblocks', onclick: () => guard(() => run('custom'))}, 'Open My blocks…'),
    el('h2', {style: 'margin-top:14px'}, 'Working together'), Share.form());
  const pick = (i) => { Settings.at = i; [look, blocks, experimental].forEach((p, k) => { p.hidden = k !== i; tabs.children[k]?.setAttribute('aria-selected', String(k === i)); }); };
  const tabs = el('div', {className: 'pane-tools', role: 'tablist'}, GUEST ? ['Themes and sizes'] : ['Themes and sizes', 'Blocks', 'Experimental'].map((t, i) =>
    el('button', {type: 'button', role: 'tab', 'aria-selected': String(!i), onclick: () => pick(i)}, t)));
  const look = el('div', {role: 'tabpanel'}, el('h2', {}, 'Theme'), looks,
    el('div', {}, dark, el('label', {htmlFor: 'set-dark'}, theme().dark ? 'Dark mode (this theme is always dark)' : 'Dark mode')),
    partColours(),
    el('h2', {style: 'margin-top:14px'}, 'Sizes'), el('div', {className: 'sizes'}, rows.flat()),
    el('div', {}, stay, el('label', {htmlFor: 'set-stay'}, 'Keep the block menu open when I click, drag or zoom')),
    el('p', {className: 'hint'}, 'You can also drag the edges between the panes, and the bottom right corner of a window.'),
    el('button', {type: 'button', onclick: () => {
      Sizes.set(Object.fromEntries(Object.entries(SIZES).map(([k, s]) => [k, s[4]])));
      Object.values(sliders).forEach((f) => f());
    }}, 'Normal sizes'));
  $('#view-settings').replaceChildren(el('div', {className: 'sheet'}, el('div', {className: 'head'}, el('h1', {}, 'Settings'),
    GUEST ? '' : el('button', {type: 'button', id: 'set-update', onclick: () => run('update')}, 'Update FTC Blocks…')), tabs, look, blocks, experimental));
  pick(GUEST ? 0 : Settings.at);
}
