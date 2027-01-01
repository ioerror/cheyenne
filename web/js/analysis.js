import { startTool, exportAnnotations, importAnnotations } from './annotations.js';
import { openWeather } from './weather.js';
import { closePicker } from './hud.js';
import { adsb, aircraftAlerts } from './adsb.js';
import { intel, setReportAlerts } from './intel.js';
import { quakes, THRESHOLDS, setAlerts } from './quakes.js';
import { S, on, clock, emit } from './state.js';
import { lights, ndvi } from './trends.js';
import { burn } from './burns.js';
import { det } from './ships.js';
import { ccd } from './ccd.js';
import { BOX_ZOOM } from './archive.js';
import { map } from './globe.js';
import { setTarget, revealSection, selectRecord, scan } from './mission.js';
import { $, h, fmtPos, stamp, DAY, isoDay } from './util.js';
import { hosted, providers, toggleProviders } from './workspace.js';
import { openSection } from './sections.js';
import { isPhone, setDrawer } from './mobile.js';

function focusPoint() {
  const centre = map.getCenter().wrap();
  return S.target || [centre.lng, centre.lat];
}

function group(title, ...items) {
  return h('details', null, h('summary', null, title), h('div', { class: 'analysis-actions' }, items));
}

function chooser(label, items, selected) {
  return h('select', { 'aria-label': label }, items.map(([id, name]) =>
    h('option', { value: id, selected: id === selected }, name)));
}

function imagery(action) {
  const sources = [...S.cons.values()].filter(c => c.archive && (providers || c.archive.provider === 'opendata'));
  const catalog = chooser('Image source', sources.map(c => [c.id, c.name]), S.active);
  return group('Imagery', catalog, action('Find scenes', () => {
    if (!S.target && map.getZoom() < BOX_ZOOM) setTarget(focusPoint());
    revealSection(catalog.value, 'sect-scan');
  }));
}

function sceneTools(action) {
  const scenes = S.results.filter(r => r.kind === 'scene').sort((a, b) => b.time - a.time);
  if (!scenes.length) return null;
  const pick = chooser('Scene', scenes.map(r => [r.id, stamp(r.time) + ' ' + r.platform]), S.selected);
  const show = section => revealSection(S.active, section, 'acquired');
  return group('Images (' + scenes.length + ')', pick,
    action('Open image', () => selectRecord(pick.value)),
    scenes.length > 1 && action('Compare dates', () => show('sect-compare')),
    scenes.length > 1 && scenes[0].collection !== 'opendata' && action('Time lapse', () => show('sect-lapse')));
}

function radarTools(action) {
  const scenes = S.results.filter(r => r.kind === 'scene' && r.collection === 'sentinel-1-grd');
  const current = scenes.find(r => r.id === S.selected) || scenes.sort((a, b) => b.time - a.time)[0];
  const focus = tool => {
    if (S.targetArea && !tool.job) tool.half = 'focus';
  };
  return group('Radar',
    action(current ? 'Compare with AIS' : 'Find ship images', () => {
      if (!current) return revealSection('sentinel-1', 'sect-scan');
      focus(det);
      selectRecord(current.id);
      $('#sect-ships')?.scrollIntoView();
    }),
    action('NISAR change', () => {
      focus(ccd);
      revealSection('nisar', 'sect-ccd', 'acquired');
    }));
}

function environment(action) {
  function graph(id, section, tool) {
    if (!tool.job) tool.half = S.targetArea ? 'focus' : null;
    revealSection(id, section, 'acquired');
  }
  return group('Environment',
    action('Night lights', () => graph('viirs', 'sect-lights', lights)),
    action('Vegetation', () => graph('modis', 'sect-ndvi', ndvi)),
    action('Burn scars', () => {
      if (S.targetArea && !burn.job) burn.half = 'focus';
      revealSection('sentinel-2', 'sect-burn', 'acquired');
    }));
}

function openPanel(pane, section) {
  $('#tab-' + pane).click();
  setDrawer(true);
  if (section) {
    openSection(section);
    $('#sect-' + section).scrollIntoView();
  }
}

function sources(action, back) {
  const region = back?.match(/^\/dynamic\/world\/([a-z0-9_-]+)\//i)?.[1];
  const query = region ? '?region=' + encodeURIComponent(region) : '';
  const workspace = hosted || document.documentElement.hasAttribute('data-phone') || window.cheyenneDesktop;
  return group('Sources',
    action('Aircraft and ships', () => openPanel('assets', 'seaair')),
    action('Cameras', () => openPanel('assets', 'ground')),
    action('Hazards', () => openPanel('assets', 'hazards')),
    action('Reports', () => openPanel('intel')),
    action('Feed status', () => $('#btn-links').click()),
    workspace && h('a', { href: '/dynamic/board/ops/' + query }, 'Operations'));
}

function missions(action) {
  const sources = [...S.cons.values()].filter(c => c.geom && !c.gibs);
  const fleet = chooser('Mission', sources.map(c => [c.id, c.name]), S.active);
  const days = chooser('Days ahead', [3, 7, 14].map(n => [n, n + ' days']), S.futureDays || 7);
  const next = S.results.filter(r => ['planned', 'predicted'].includes(r.kind) && r.time >= clock.now())
    .sort((a, b) => a.time - b.time)[0];
  return group('Missions', fleet, days,
    action('Find passes', () => {
      const refresh = S.active === fleet.value && S.futureDays !== Number(days.value);
      S.futureDays = Number(days.value);
      if (refresh) scan();
      revealSection(fleet.value, 'sect-passes', 'future');
    }),
    next && action('Next ' + next.kind + ' pass', () => {
      selectRecord(next.id);
      clock.set(next.time - 45000);
      if (next.sat) emit('pick-sat', next.sat.id);
    }));
}

function alerts() {
  const magnitude = chooser('Earthquake threshold', THRESHOLDS, quakes.th);
  magnitude.id = 'quake-level';
  magnitude.onchange = () => setAlerts({ th: Number(magnitude.value) });
  const toggle = (label, enabled, change) => h('label', null,
    h('input', { type: 'checkbox', checked: enabled, onchange: e => change(e.target.checked) }), label);
  return group('Alerts',
    !hosted && toggle('Squawks', adsb.alerts, aircraftAlerts),
    toggle('Reports', intel.alerts, setReportAlerts),
    h('label', { for: magnitude.id }, 'Earthquakes'), magnitude);
}

function controls(action, point) {
  const shape = chooser('Map tool', [['note', 'Note'], ['measure', 'Ruler'], ['arrow', 'Arrow'],
    ['line', 'Line'], ['area', 'Outline']]);
  const time = h('input', { type: 'datetime-local', 'aria-label': 'Board time in UTC',
    min: '1970-01-01T00:00', max: '2099-12-31T23:59', required: true,
    value: new Date(clock.now()).toISOString().slice(0, 16) });
  const result = group('Map tools', shape, action('Start here', () => startTool(shape.value, point)),
    action('Load marks', importAnnotations), action('Save marks', exportAnnotations),
    time, action('Set UTC', () => { if (time.checkValidity()) clock.set(time.valueAsNumber); }),
    action('Day / night', () => {
      const day = document.documentElement.toggleAttribute('data-day');
      try { localStorage.setItem('cheyenne:world-theme', day ? 'day' : 'night'); } catch {}
    }),
    action('Shortcuts', () => $('#btn-guide').click()));
  if (isPhone()) result.append($('#timeline'));
  return result;
}

function theme() {
  try {
    document.documentElement.toggleAttribute('data-day', localStorage.getItem('cheyenne:world-theme') === 'day');
  } catch {}
}

export function initAnalysis(context) {
  theme();
  window.addEventListener('pageshow', theme);
  window.addEventListener('storage', theme);
  if (hosted || context.back) {
    const link = h('a', { href: context.back || '/dynamic/world/' }, context.back ? 'BACK' : 'WORLD');
    $('.brand h1').replaceChildren(link);
  }
  let source = new URLSearchParams(location.hash.slice(1)).get('tgt')?.split(',').map(Number).join(',');
  on('analyze-event', ({ point, time, name }) => {
    closePicker();
    if (!Number.isFinite(time)) return;
    source = point.join(',');
    context.item = String(name || '').slice(0, 120);
    clock.set(time);
    S.custom = true;
    S.from = isoDay(time - DAY);
    S.to = isoDay(Math.min(time + DAY, Date.now()));
    setTarget(point);
    open();
  });
  on('aoi', () => {
    if (source && S.target?.join(',') !== source) context.item = '';
  });
  const dialog = h('dialog', { id: 'analysis', 'aria-labelledby': 'analysis-title' });
  document.body.append(dialog);
  function open() {
    setDrawer(false);
    const point = focusPoint();
    const action = (label, run) => h('button', { onclick: () => { dialog.close(); run(); } }, label);
    dialog.replaceChildren(
      h('header', null, h('b', { id: 'analysis-title' }, 'Analyze'), h('button', { onclick: () => dialog.close() }, 'Close')),
      h('p', null, context.item || (S.target ? 'Focus' : 'Map center'), ' / ', fmtPos(point), !clock.live && (' / ' + stamp(clock.now()))),
      h('div', { class: 'analysis-actions' },
        action(S.target ? 'Clear focus' : 'Focus here', () => setTarget(S.target ? null : point)),
        hosted && action(providers ? 'Use cache only' : 'Enable public sources', toggleProviders),
        action('Map card', () => $('#btn-card').click()),
        action('Investigations', () => $('#btn-inv').click()),
      ),
      group('At this point',
        action('Center map', () => map.easeTo({ center: point })),
        action('Weather', () => {
          const pixel = map.project(point);
          openWeather(point, pixel.x, pixel.y, clock.now() < Date.now() - DAY ? 'history' : 'now');
        }),
        !clock.live && action('Live time', () => clock.goLive())),
      imagery(action),
      sceneTools(action),
      radarTools(action),
      environment(action),
      sources(action, context.back),
      missions(action),
      alerts(),
      controls(action, point),
    );
    dialog.showModal();
  }
  for (const button of document.querySelectorAll('[data-analysis]')) button.onclick = open;
  dialog.onkeydown = event => event.stopPropagation();
  dialog.onclose = () => {
    if (dialog.contains($('#timeline'))) $('#credits').before($('#timeline'));
  };
  $('#timeline').addEventListener('click', () => {
    if (dialog.open && S.selected) dialog.close();
  });
}
