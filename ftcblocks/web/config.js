'use strict';
// The Robot Configuration tab: edits the XML files the Robot Controller app reads.

const Cfg = {
  path: null, tree: null, stamp: null, xml: '', problems: [],
  past: [], future: [], now: '', typing: null,   // for undo: earlier and later versions of the tree, as JSON

  close() { Object.assign(this, {path: null, tree: null, stamp: null}); this.forget(); this.draw(); },

  forget() { Object.assign(this, {past: [], future: [], now: JSON.stringify(this.tree), typing: null}); },

  /** Goes one change back, or forward again. */
  step(from, to) {
    if (!this.path || !this[from].length) return status(from === 'past' ? 'Nothing to undo here' : 'Nothing to redo here');
    this[to].push(this.now);
    this.now = this[from].pop();
    this.tree = JSON.parse(this.now);
    this.typing = null;
    this.draw();
    this.save();
    status(from === 'past' ? 'Undone' : 'Done again');
  },

  undo() { this.step('past', 'future'); },
  redo() { this.step('future', 'past'); },

  changed(redraw) {
    const box = redraw ? null : document.activeElement, now = JSON.stringify(this.tree);
    if (now !== this.now) {
      if (!box || box !== this.typing) this.past.push(this.now);   // typing in one box is one step
      this.future = [];
      this.now = now;
      this.typing = box;
      this.showUndo();
    }
    if (redraw) this.draw();
    $('#cfg-saved') && ($('#cfg-saved').textContent = 'Saving…');
    this.save();
  },

  save: later(() => Cfg.saveNow().catch((e) => status(e.message, true)), 300),

  saveNow(force) {
    this.save.cancel();
    return queue(async () => {
      if (!this.path) return;
      const got = await api('config_write', {path: this.path, tree: this.tree, stamp: force ? 'force' : this.stamp});
      if (got.conflict) {
        const mine = await dialog('The file changed', el('p', {}, 'This configuration was changed by another program. Which version do you want to keep?'),
          [['Keep mine', true], ['Use the other one', false]]);
        if (mine) setTimeout(() => this.saveNow(true).catch((e) => status(e.message, true)));
        else if (mine === false) await loadConfig(this.path);
        return;
      }
      Object.assign(this, {stamp: got.stamp, xml: got.xml, problems: got.problems});
      S_.project.devices = Env.devices = got.devices;
      S_.info.robot = got.robot;
      showPalette(S_.tab);
      checkDevices();
      this.drawSide();
    });
  },

  /** Lists every configuration of the project in the drop-down. */
  drawPicker() {
    const box = $('#cfg-pick');
    if (!box || !S_.project) return;
    const all = S_.project.configs.includes(this.path) ? S_.project.configs : [...S_.project.configs, this.path];
    const name = (p) => p.split('/').pop().replace(/\.xml$/, '');
    box.replaceChildren(...all.map((p) => el('option', {value: p, selected: p === this.path}, name(p))),
      el('option', {disabled: true}, '──────────'), el('option', {value: 'new'}, 'New configuration…'), el('option', {value: 'find'}, 'Find in a folder…'));
    box.value = this.path;
  },

  async pick(value) {
    $('#cfg-pick').value = this.path;   // stays on the open one until another one is really open
    if (value === 'new' || value === 'find') return run(value === 'new' ? 'newConfig' : 'findConfigs');
    await guard(() => openConfig(value));
    $('#cfg-pick')?.focus();
  },

  showUndo() {
    if (!$('#cfg-undo')) return;
    $('#cfg-undo').disabled = !this.past.length;
    $('#cfg-redo').disabled = !this.future.length;
  },

  /** The hub inside the Control Hub, with its built-in IMU. */
  addControlHub() {
    let p = this.tree.kids.find((k) => k.tag === 'LynxUsbDevice' && k.attrs.serialNumber === '(embedded)');
    if (!p) this.tree.kids.unshift(p = {tag: 'LynxUsbDevice', attrs: {name: 'Control Hub Portal', serialNumber: '(embedded)'}, kids: []});
    p.attrs.parentModuleAddress = '173';
    const names = JSON.stringify(this.tree).includes('"name":"imu"');
    p.kids.unshift({tag: 'LynxModule', attrs: {name: 'Control Hub', port: '173'},
      kids: [{tag: 'ControlHubImuBHI260AP', attrs: {name: names ? 'imu2' : 'imu', port: '0', bus: '0'}, kids: []}]});
    this.changed(true);
    status('Added the Control Hub');
  },

  /** Moves or creates a device on a connector. tag '' removes it. */
  setDevice(hub, dev, tag, attrs) {
    if (!tag) hub.kids.splice(hub.kids.indexOf(dev), 1);
    else if (dev) dev.tag = tag;
    else hub.kids.push({tag, attrs: {name: '', ...attrs}, kids: []});
    this.changed(true);
  },

  draw() {
    const view = $('#view-config');
    if (!this.path) {
      view.replaceChildren(el('div', {id: 'cfg-main'}, el('div', {className: 'cfg-top'}, el('h1', {}, 'Robot Configuration')),
        el('p', {}, S_.project ? 'This project has no robot configuration file yet. Create one to name your motors, servos and sensors here and use them in blocks.' : 'Open a project first.'),
        S_.project ? el('div', {className: 'row'}, el('button', {onclick: () => run('newConfig')}, 'New robot configuration…'), el('button', {onclick: () => run('findConfigs')}, 'Find in a folder…')) : null));
      return;
    }
    const top = $('#cfg-main')?.scrollTop || 0;
    const portal = this.tree.kids.find((k) => k.tag === 'LynxUsbDevice');
    const usb = this.tree.kids.filter((k) => k.tag && k.tag !== 'LynxUsbDevice');
    const freeAddress = () => { const used = this.hubs().map((h) => h.attrs.port); let a = 2; while (used.includes(String(a))) a++; return String(a); };
    const addHub = (tag, name) => () => {
      const port = freeAddress();
      let p = portal;
      if (!p) this.tree.kids.unshift(p = {tag: 'LynxUsbDevice', attrs: {name: 'Control Hub Portal', serialNumber: '(embedded)', parentModuleAddress: '173'}, kids: []});
      p.kids.push({tag, attrs: {name: `${name} ${port}`, port}, kids: []});
      this.changed(true);
    };
    const addUsb = (tag, attrs) => () => {
      const n = usb.filter((u) => u.tag === tag).length + 1;
      this.tree.kids.push({tag, attrs: {...attrs, name: tag === 'Webcam' ? `Webcam ${n}` : n > 1 ? `limelight${n}` : 'limelight'}, kids: []});
      this.changed(true);
    };
    view.replaceChildren(
      el('div', {id: 'cfg-main', className: 'has-scrollbar'},
        el('div', {className: 'cfg-top'}, el('label', {className: 'pick'}, 'Configuration',
            el('select', {id: 'cfg-pick', onchange: (e) => this.pick(e.target.value)})),
          el('button', {id: 'cfg-undo', title: 'Ctrl+Z', onclick: () => this.undo()}, 'Undo'),
          el('button', {id: 'cfg-redo', title: 'Ctrl+Y', onclick: () => this.redo()}, 'Redo'),
          this.hubs().some((h) => h.attrs.port === '173') ? null : el('button', {id: 'cfg-control', className: 'default', onclick: () => this.addControlHub()}, '+ Control Hub'),
          el('button', {onclick: addHub('LynxModule', 'Expansion Hub')}, '+ Expansion Hub'),
          el('button', {onclick: addHub('ServoHub', 'Servo Hub')}, '+ Servo Hub'),
          el('button', {onclick: addUsb('Webcam', {name: '', serialNumber: ''})}, '+ Webcam'),
          el('button', {onclick: addUsb('EthernetDevice', {name: '', serialNumber: 'EthernetOverUsb:eth0:172.29.0.25', port: '0', ipAddress: '172.29.0.1'})}, '+ Limelight')),
        ...this.hubs().map((h) => this.hub(h)),
        usb.length ? this.panel('USB and cameras', usb.map((u) => this.usbRow(u))) : null),
      el('div', {id: 'cfg-split', className: 'edge', role: 'separator', 'aria-label': 'Resize the XML'}),
      el('div', {id: 'cfg-side'}, el('div', {id: 'cfg-problems'}), el('pre', {className: 'has-scrollbar'})));
    $('#cfg-main').scrollTop = top;
    Sizes.edge($('#cfg-split'), 'config', (x, box) => (box.right - x) / box.width * 100);
    this.drawPicker();
    this.showUndo();
    this.drawSide();
  },

  hubs() {
    return this.tree.kids.filter((k) => k.tag === 'LynxUsbDevice').flatMap((p) => p.kids.filter((k) => k.tag === 'LynxModule' || k.tag === 'ServoHub'));
  },

  panel: (title, kids) => el('div', {className: 'window hub'}, el('div', {className: 'title-bar'}, el('div', {className: 'title-bar-text'}, title)),
    el('div', {className: 'window-body has-space'}, kids)),

  text(n, attr, label, cls = '', redraw = false) {
    return el('input', {type: 'text', className: cls, value: n.attrs[attr] ?? '', spellcheck: false, 'aria-label': label, placeholder: label,
      oninput: (e) => { n.attrs[attr] = e.target.value; this.changed(false); }, onchange: () => redraw && this.draw()});
  },

  remove(parent, n, what) {
    return el('button', {onclick: async () => {
      const main = n.attrs.port === '173' && n.tag === 'LynxModule', count = n.kids.length;
      const text = `Remove ${what}${count ? ` and the ${count === 1 ? 'device' : count + ' devices'} on it` : ''}?`;
      if ((main || count) && !(await ask('Remove', main ? text + ' A robot with a Control Hub needs it.' : text, 'Remove', 'Cancel'))) return;
      if (!parent.kids.includes(n)) return;   // reloaded while the question was open
      parent.kids.splice(parent.kids.indexOf(n), 1);
      this.changed(true);
      status(`Removed ${what}. Undo (Ctrl+Z) brings it back.`);
    }}, 'Remove');
  },

  usbRow(u) {
    const cam = u.tag === 'Webcam', known = cam || u.tag === 'EthernetDevice';
    return el('div', {className: 'port usb hub-head'}, el('span', {}, cam ? 'Webcam' : known ? 'Limelight' : u.tag), this.text(u, 'name', 'name in code'),
      cam ? this.text(u, 'serialNumber', 'serial number from the robot') : known ? this.text(u, 'ipAddress', 'IP address') : el('span', {}, 'kept as it is'),
      this.remove(this.tree, u, u.attrs.name));
  },

  hub(h) {
    const servoHub = h.tag === 'ServoHub';
    const portal = this.tree.kids.find((p) => p.kids?.includes(h));
    const groups = Object.entries(S_.info.groups).filter(([g]) => !servoHub || g === 'servo');
    const shown = new Set();
    const body = groups.map(([g, [label, attr, count]]) => {
      const mine = h.kids.filter((k) => S_.info.devices[k.tag]?.[1] === g);
      const at = (k) => Number(k.attrs[attr] ?? k.attrs.port);
      const rows = [];
      for (let i = 0; i < count; i++) {
        const here = mine.filter((k) => at(k) === i);
        here.forEach((k) => shown.add(k));
        rows.push(...here.map((k) => this.row(h, g, attr, i, k)));
        if (!here.length || g === 'i2c') rows.push(this.row(h, g, attr, i, null, here.length));
      }
      mine.filter((k) => !shown.has(k)).forEach((k) => { shown.add(k); rows.push(this.row(h, g, attr, at(k), k)); });
      return el('fieldset', {}, el('legend', {}, label), rows);
    });
    const other = h.kids.filter((k) => k.tag && !shown.has(k));
    return this.panel(`${h.attrs.name || h.tag}`, [
      el('div', {className: 'hub-head'}, el('label', {}, 'Name '), this.text(h, 'name', 'hub name', '', true),
        h.attrs.port === '173' ? el('span', {}, 'built into the Control Hub') : [el('label', {}, 'Address '), this.text(h, 'port', 'address', 'addr')],
        this.remove(portal, h, h.attrs.name)),
      ...body,
      other.length ? el('p', {className: 'hub-head hint'}, 'Kept as they are: ' + other.map((k) => `${k.attrs.name || '?'} (${k.tag})`).join(', ')) : null]);
  },

  row(h, group, attr, i, dev, extra = 0) {
    const word = attr === 'bus' ? 'Bus' : 'Port';
    const options = Object.entries(S_.info.devices).filter(([, d]) => d[1] === group).map(([tag, d]) => el('option', {value: tag, selected: dev?.tag === tag}, d[0]));
    const attrs = group === 'i2c' ? {port: String(extra), bus: String(i)} : {port: String(i)};
    return el('div', {className: 'port'}, el('span', {}, extra ? '' : `${word} ${i}`),
      el('select', {'aria-label': `Device on ${word} ${i}`, onchange: (e) => this.setDevice(h, dev, e.target.value, attrs)},
        el('option', {value: '', selected: !dev}, extra ? '(add another)' : 'Nothing'), options),
      dev ? this.text(dev, 'name', 'name in code') : el('span'));
  },

  drawSide() {
    if (!$('#cfg-side')) return;
    $('#cfg-side pre').textContent = this.xml;
    $('#cfg-problems').replaceChildren(el('h2', {}, 'Check'), this.problems.length
      ? el('ul', {}, this.problems.map((p) => el('li', {}, p))) : el('p', {className: 'ok'}, 'No problems found.'),
    el('p', {className: 'hint', id: 'cfg-saved'}, 'Saved. The robot lists this configuration after the next build.'));
  },
};

async function loadConfig(path) {
  const got = await api('config_read', {path});
  Object.assign(Cfg, {path, tree: got.tree, stamp: got.stamp, xml: got.xml, problems: got.problems});
  Cfg.forget();
  Cfg.draw();
}

async function openConfig(path) {
  if (Cfg.path && Cfg.save.pending()) await Cfg.saveNow();
  await loadConfig(path);
  showView('config');
}
