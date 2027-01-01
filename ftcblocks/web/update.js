'use strict';
// Updates the app itself to the latest commit on GitHub.

async function updateDialog() {
  status('Looking for a new version…');
  const got = await api('update');
  status('');
  if (got.have === got.latest) return say('Update FTC Blocks', `You have the newest version (${got.latest.slice(0, 7)}).`);
  const said = el('p', {className: 'hint', role: 'status', hidden: true});
  let busy = false;
  const ok = await dialog('Update FTC Blocks', el('div', {}, el('p', {}, got.have ? 'There is a new version.' : `The newest version is ${got.latest.slice(0, 7)}. It is not known which one you have.`),
    got.news.length ? el('ul', {className: 'has-scrollbar news'}, got.news.map((n) => el('li', {}, n))) : '', said), [['Update', async () => {
    if (busy) return;
    busy = true;
    Object.assign(said, {hidden: false, className: 'hint', textContent: 'Updating… This can take a minute.'});
    try {
      await api('update', {do: true});
      return true;
    } catch (e) {
      Object.assign(said, {className: 'bad', textContent: e.message});
    } finally {
      busy = false;
    }
  }], ['Not now', null]], 520);
  if (!ok) return;
  if (!got.restart) return say('Updated', 'Close FTC Blocks and start it again to use the new version.');
  const now = await dialog('Updated', el('p', {}, 'FTC Blocks has to start again to use the new version. Programs in the terminals stop, and guests have to join again.'), [['Start again now', true], ['Later', null]]);
  if (!now) return;
  Windows.check();
  await settle();
  if (Cfg.path && Cfg.save.pending()) await Cfg.saveNow();
  await api('restart');
  status('Starting again…');
}
