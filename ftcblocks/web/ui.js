'use strict';
// Small helpers shared by the other scripts: DOM, server calls, Windows 7 dialogs.

const $ = (sel, root = document) => root.querySelector(sel);

function el(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k in e && k !== 'list' && k !== 'role') e[k] = v;
    else if (v !== null && v !== false) e.setAttribute(k, v === true ? '' : v);
  }
  e.append(...kids.flat().filter((k) => k !== null && k !== undefined && k !== false));
  return e;
}

const TOKENS = GUEST ? localStorage : sessionStorage;   // a guest who closes the page can come back as the same person
let TOKEN = location.hash.slice(1) || TOKENS.getItem('token') || '';
TOKENS.setItem('token', TOKEN);   // keeps working after a page reload
history.replaceState(null, '', location.pathname);
if (GUEST && sessionStorage.getItem('newLook')) { sessionStorage.removeItem('newLook'); location.reload(); }

function setToken(token) {
  TOKEN = token;
  TOKENS.setItem('token', token);
}

async function api(name, args = {}) {
  if (GUEST && name === 'settings') return guestSettings.save(args);
  let res;
  try {
    res = await fetch('/api/' + name, {method: 'POST', headers: {'X-Token': TOKEN}, body: JSON.stringify(args)});
  } catch {
    throw new Error(GUEST ? 'The other computer does not answer. Your last change is not saved.' : 'FTC Blocks is no longer running. Start it again.');
  }
  if (res.status === 403 && GUEST) {
    TOKENS.removeItem('token');
    throw new Error('Sharing was turned off. When it is on again, reload this page to join.');
  }
  if (res.status === 403) throw new Error('This page has expired. Start FTC Blocks again.');
  const data = await res.json();
  if (!res.ok) throw new Error(data.error);
  return data;
}

function status(text, bad = false) {
  const s = $('#st-msg');
  s.textContent = text;
  s.classList.toggle('bad', bad);
}

/** Drags the corner of a window. It stays in the middle, so it grows on both sides. */
function resizeWindow(e) {
  const grip = e.currentTarget, box = grip.parentElement, r = box.getBoundingClientRect();
  e.preventDefault();
  grip.setPointerCapture(e.pointerId);
  grip.onpointermove = (m) => {
    box.style.width = Math.max(260, r.width + 2 * (m.clientX - e.clientX)) + 'px';
    box.style.height = Math.max(140, r.height + 2 * (m.clientY - e.clientY)) + 'px';
    box.style.maxWidth = '100%';
  };
  grip.onpointerup = grip.onpointercancel = () => { grip.onpointermove = null; };
}

/** Drags a window by its title bar. A part of the bar always stays on the screen, so that it can be dragged back. A double click puts it in the middle again. */
function moveWindow(e) {
  if (e.button || e.target.closest('button')) return;
  const bar = e.currentTarget, box = bar.closest('.window'), r = bar.getBoundingClientRect();
  const [x, y] = (box.style.translate || '0 0').split(' ').map((v) => parseFloat(v) || 0), between = (v, a, b) => Math.max(a, Math.min(b, v));
  e.preventDefault();
  bar.setPointerCapture(e.pointerId);
  bar.onpointermove = (m) => {
    const dx = between(m.clientX - e.clientX, 80 - r.right, innerWidth - 80 - r.left), dy = between(m.clientY - e.clientY, -r.top, innerHeight - r.height - r.top);
    box.style.translate = `${x + dx}px ${y + dy}px`;
  };
  bar.onpointerup = bar.onpointercancel = () => { bar.onpointermove = null; };
}

/**
 * Opens a window. buttons: [[label, value | function]]. Resolves with the chosen value (null = closed).
 * own: {name, height} for a tool, which gets a window of its own that does not block the app; with here: always a panel in this page; with fresh: instead of the one that is open.
 */
function dialog(title, body, buttons = [['OK', true]], width = 440, own = null) {
  if (own?.fresh) Windows.open.get(own.name)?.close();
  if (own && Windows.front(own.name)) return Promise.resolve(null);
  return new Promise((resolve) => {
    const w = own && !own.here ? Windows.make(own.name, title, width, own.height || 560) : null;
    const around = own ? null : Windows.current(), place = w ? w.document.body : around ? around.w.document.body : $('#dialogs');
    const before = place.ownerDocument.activeElement;
    let open = true;
    const close = (value) => {
      if (!open) return;
      open = false;
      shade.remove();
      around?.inside.delete(close);
      if (own) Windows.forget(own.name);
      if (before && before.isConnected) before.focus({preventScroll: true});
      resolve(value);
    };
    const press = async (value) => {
      if (typeof value !== 'function') return close(value);
      const got = await value();         // undefined = stay open (e.g. the form is not valid yet)
      if (got !== undefined) close(got);
    };
    const foot = buttons.map(([label, value], i) =>
      el('button', {type: 'button', className: i === 0 ? 'default' : '', onclick: () => press(value)}, label));
    const id = 'dlg' + Math.random().toString(36).slice(2);
    // 7.css hides .window[role=dialog], so the role goes on the wrapper.
    const shade = el('div', {className: 'shade' + (w ? ' alone' : own ? ' panel' : ''), role: 'dialog', 'aria-modal': String(!own), 'aria-labelledby': id, onkeydown: (e) => {
      e.stopPropagation();
      if (e.key === 'Escape') close(null);
      if (e.key === 'Enter' && e.target.matches('input')) { e.preventDefault(); foot[0].click(); }
      if (e.key === 'Tab' && !own) {
        const f = [...shade.querySelectorAll('button,input,select,textarea')].filter((x) => x.offsetParent && !x.disabled);
        const edge = e.shiftKey ? f[0] : f[f.length - 1];
        if (place.ownerDocument.activeElement === edge) { e.preventDefault(); (e.shiftKey ? f[f.length - 1] : f[0]).focus(); }
      }
    }},
    el('div', {className: 'window glass active', style: `--w:${width}px`},
      el('div', {className: 'title-bar', onpointerdown: moveWindow, ondblclick: (e) => { if (!e.target.closest('button')) e.currentTarget.closest('.window').style.translate = ''; }},
        el('div', {className: 'title-bar-text', id}, title),
        el('div', {className: 'title-bar-controls'}, el('button', {'aria-label': 'Close', type: 'button', onclick: () => close(null)}))),
      el('div', {className: 'window-body has-space'}, body),
      foot.length ? el('footer', {className: 'window-footer'}, foot) : null,
      el('div', {className: 'grip', title: 'Drag to resize', onpointerdown: resizeWindow})));
    place.append(shade);
    around?.inside.add(close);
    if (own) Windows.keep(own.name, {w, shade, close: () => close(null)}, () => close(null));
    if (own && !w) {
      Windows.raise(shade);
      shade.firstElementChild.addEventListener('pointerdown', () => Windows.raise(shade), true);
    }
    (shade.querySelector('.window-body :is(input, textarea, select):not(:disabled)') || foot[0] || shade).focus();
  });
}

const say = (title, text) => dialog(title, el('p', {}, text));
const ask = (title, text, yes = 'Yes', no = 'No') => dialog(title, el('p', {}, text), [[yes, true], [no, false]]);

async function askText(title, label, value = '') {
  const input = el('input', {type: 'text', value, spellcheck: false});
  setTimeout(() => input.select());
  return dialog(title, el('label', {}, label, input), [['OK', () => input.value], ['Cancel', null]]);
}

async function askCode(title, value) {
  const box = el('textarea', {rows: Math.min(22, Math.max(6, value.split('\n').length + 1)), spellcheck: false});
  box.value = value;
  return dialog(title, box, [['OK', () => box.value], ['Cancel', null]], 720);
}

/** Runs an action and shows a failure instead of losing it. */
async function guard(fn) {
  try {
    return await fn();
  } catch (e) {
    console.error(e);
    status(e.message, true);
    await say('FTC Blocks', e.message);
  }
}

function later(fn, ms) {
  let t;
  const run = (...a) => { clearTimeout(t); t = setTimeout(() => { t = 0; fn(...a); }, ms); };
  run.cancel = () => { clearTimeout(t); t = 0; };
  run.pending = () => !!t;
  return run;
}
