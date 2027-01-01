'use strict';
// "Explain this block": what a block does, with a small example. The texts are in explain.py.

async function explainDialog(b) {
  if (b?.type === AWAY) b = Apart.of(b);
  if (!b) throw new Error('Click a block first, then press F1.');
  const got = await api('explain', {block: unnest(Blockly.serialization.blocks.save(b, {addCoordinates: false, addNextBlocks: false, saveIds: false}))});
  const name = ['java_call', 'java_call_stmt'].includes(b.type) && b.getFieldValue('NAME');
  const here = name && ws.getBlocksByType('java_method').some((m) => m.getFieldValue('NAME') === name);
  const title = b.toString(60) || 'This block';
  const place = el('div', {className: 'example'});
  const shown = dialog('What does this block do?', el('div', {className: 'explain'}, el('p', {}, el('b', {}, title)), el('p', {}, got.what),
    here ? el('p', {}, `“${name}” is a function in this file.`) : '', got.choice ? el('p', {}, got.choice) : '',
    got.remember ? el('p', {className: 'remember'}, el('b', {}, 'Good to know: '), got.remember) : '',
    got.java ? [el('h2', {}, 'Your block in Java'), el('pre', {className: 'has-scrollbar'}, got.java)] : '',
    got.example && !got.own ? [el('h2', {}, 'Example'), place, el('pre', {className: 'has-scrollbar'}, got.example)] : ''), [['OK', true]], 560, {name: 'explain', here: true, fresh: true});   // here: the blocks are drawn by this page
  let small = null;
  if (got.blocks && place.isConnected) {
    try {
      small = drawExample(place, got.blocks);
    } catch (e) {
      console.warn(e);
      place.remove();   // the Java of the example is still there
    }
  } else place.remove();
  await shown;
  small?.dispose();
  Blockly.common.setMainWorkspace(ws);
}

/** Blocks to look at, as large as they need. */
function drawExample(place, blocks) {
  const small = Blockly.inject(place, {readOnly: true, media: 'vendor/blockly/media/', theme: ws.getTheme(), renderer: ws.options.renderer, sounds: false, zoom: {startScale: .75}, move: {scrollbars: true, drag: true, wheel: false}});
  try {
    Blockly.serialization.blocks.append({...nest(blocks), x: 8, y: 8}, small);
    const box = small.getBlocksBoundingBox();
    place.style.height = Math.min(260, (box.bottom - box.top) * small.scale + 26) + 'px';
    Blockly.svgResize(small);
    if ((box.right - box.left) * small.scale + 26 < place.clientWidth && place.style.height !== '260px') small.scrollbar?.setContainerVisible(false);   // all of it fits
    small.scroll(10 - box.left * small.scale, 10 - box.top * small.scale);
  } catch (e) {
    small.dispose();
    throw e;
  }
  return small;
}
