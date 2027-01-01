import { hosted, providers, toggleProviders } from './workspace.js';
import { mountPlayer, getCam, kindOf, KIND_LABEL, KIND_COLOUR } from './camplayer.js';
import { $, h, fmtPos } from './util.js';

const id = decodeURIComponent(location.hash.slice(1));
let player = null;

async function show() {
  if (player) player.destroy();
  if (!id) { $('#media').firstChild.textContent = 'NO CAMERA GIVEN'; return; }
  if (!providers) {
    $('#media').replaceChildren(h('button', { onclick: toggleProviders }, 'Enable public sources'));
    return;
  }
  let cam;
  try { cam = await getCam(id); } catch (e) { $('#media').firstChild.textContent = `CAMERA UNAVAILABLE: ${e.message}`.toUpperCase(); return; }
  const kind = kindOf(cam);
  document.title = `${cam.name} // CHEYENNE`;
  $('#name').textContent = cam.name;
  $('#sub').replaceChildren(h('span', { class: 'tag', style: { color: KIND_COLOUR[kind] } }, KIND_LABEL[kind]),
    h('span', null, [cam.source, cam.sub, cam.facing && `FACING ${cam.facing}`].filter(Boolean).join('  \u00b7  ')));
  const status = $('#status');
  let paintCtl = () => {};
  player = mountPlayer($('#media'), cam, (text, level) => { status.textContent = text; status.className = `cv-status ${level || ''}`.trim(); }, () => paintCtl());
  paintCtl = () => {
    const rows = [];
    if (player.modes.length > 1) rows.push(h('div', { class: 'seg' }, player.modes.map((m) => h('button', { class: player.mode === m ? 'on' : '', onclick: () => { player.setMode(m); paintCtl(); } }, m === 'video' ? KIND_LABEL[kind] : 'STILL'))));
    if (cam.views && cam.views.length > 1) rows.push(h('div', { class: 'seg' }, cam.views.map((v, i) => h('button', { class: player.view === i ? 'on' : '', onclick: () => { player.setView(i); paintCtl(); } }, v.name))));
    $('#ctl').replaceChildren(...rows);
    $('#ctl').hidden = !rows.length;
  };
  paintCtl();
  $('#actions').replaceChildren(
    h('a', { href: `./${hosted && providers ? '?online=1' : ''}#ll=${cam.lat.toFixed(4)},${cam.lon.toFixed(4)}&z=12&cam=all`, title: 'Open the board centred on this camera' }, 'SHOW ON THE BOARD'),
    h('a', { href: cam.home, target: '_blank', rel: 'noopener noreferrer' }, 'OPERATOR SITE'));
  $('#foot').textContent = `${fmtPos([cam.lon, cam.lat], 4)}  \u00b7  ${cam.credit}  \u00b7  ${cam.licence}`;
}
show();
