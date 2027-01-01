'use strict';
// Tools such as Tests, Git and the lessons open in a window of their own, next to the app. Its contents are made by this page, so everything works as
// if it were here. Where the app cannot open windows (a Mac, or a browser that blocks them), they are panels on top of the page that do not block it.

const Windows = {
  last: null, until: 0,   // the window that was used last
  open: new Map(),   // name -> {w: the window, or null for a panel here, shade, close, inside: Set of what closes the questions in it}
  top: 60,

  /** An empty window with the looks of this page, or null. */
  make(name, title, width, height) {
    if (!GUEST && !S_.info?.windows) return null;
    const x = Math.round(screenX + Math.max(0, outerWidth - width) / 2), y = Math.round(screenY + Math.max(0, outerHeight - height) / 2);
    let w = null;
    try { w = window.open('', `ftcblocks-${name}-${Date.now()}`, `popup,width=${width},height=${height},left=${x},top=${y}`); } catch { /* blocked */ }
    if (!w || w.closed) return null;
    const d = w.document;
    d.write('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"></head><body class="own"></body></html>');
    d.close();
    d.title = title;
    const ready = [], show = () => { d.body.style.opacity = ''; };
    d.body.style.opacity = 0;   // until it has its looks; a hidden field could not get the focus
    for (const s of document.querySelectorAll('link[rel=stylesheet], style')) {
      const copy = d.importNode(s, true);
      if (s.href) {
        copy.href = s.href;
        ready.push(new Promise((r) => { copy.onload = copy.onerror = r; }));
      }
      d.head.append(copy);
    }
    Promise.all(ready).then(show);
    setTimeout(show, 3000);
    this.look(d);
    this.looks ||= new MutationObserver(() => { for (const o of this.open.values()) if (o.w) this.look(o.w.document); });
    this.looks.observe(document.documentElement, {attributes: true});
    w.addEventListener('keydown', (e) => { if (e.key === 'F5' || ((e.ctrlKey || e.metaKey) && ['r', 's', 'p'].includes(e.key.toLowerCase()))) e.preventDefault(); });   // loading it again would empty it
    return w;
  },

  /** The theme, dark mode and sizes are attributes of <html>. */
  look(d) {
    for (const a of document.documentElement.attributes) d.documentElement.setAttribute(a.name, a.value);
    for (const a of [...d.documentElement.attributes]) if (!document.documentElement.hasAttribute(a.name)) d.documentElement.removeAttribute(a.name);
  },

  /** Keeps a window until it is closed. gone: called once, also when the user closes it. */
  keep(name, o, gone) {
    this.open.set(name, {inside: new Set(), ...o});
    if (!o.w) return;
    const end = () => {
      clearInterval(timer);
      if (this.open.get(name)?.w === o.w) gone();
    };
    const timer = setInterval(() => { if (o.w.closed) end(); }, 500);   // some windows close without saying so
    o.w.addEventListener('pagehide', end);
    o.w.addEventListener('focus', () => { this.last = this.open.get(name); });
  },

  forget(name) {
    const o = this.open.get(name);
    if (!o) return;
    this.open.delete(name);
    for (const close of [...o.inside]) close(null);
    if (o.w && !o.w.closed) o.w.close();
  },

  /** Brings an open one to the front. Returns whether there is one. */
  front(name) {
    const o = this.open.get(name);
    if (!o) return false;
    this.last = o;
    this.until = Date.now() + 500;   // it takes a moment before the window says that it is in front
    if (o.w) o.w.focus(); else { this.raise(o.shade); o.shade.querySelector('.window-body :is(input, select, button, textarea)')?.focus(); }
    return true;
  },

  raise(shade) { shade.style.zIndex = Math.min(99, ++this.top); },   // below what has to be answered first

  /** Where a question belongs: in the window that is being used. */
  current() {
    const all = [...this.open.values()].filter((o) => o.w && !o.w.closed);
    return all.find((o) => o === this.last && (Date.now() < this.until || o.w.document.hasFocus())) || all.find((o) => o.w.document.hasFocus()) || null;
  },

  /** Before something that closes them all: what is typed in these would be lost. */
  check() {
    for (const [name, title] of [['tests', 'Tests'], ['custom', 'My blocks']]) {
      if (this.front(name)) throw new Error(`Save or close the ${title} window first.`);
    }
  },

  /** They belong to the project that is open. A lesson goes on. */
  closeAll(also) {
    for (const [name, o] of [...this.open]) if (also || name !== 'lesson') o.close();
  },
};

/** Whether something has to be answered here first. */
const asking = () => !!$('.shade:not(.panel)');

window.addEventListener('pagehide', () => Windows.closeAll(true));
