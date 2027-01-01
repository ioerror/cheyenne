import {themeButton} from './theme.js';
import {$,h} from './util.js';
import {svg} from './track.js';

const icons={
 play:'M6 4l13 8-13 8z',pause:'M8 5v14M16 5v14',
 locate:'M20 12a8 8 0 1 1-16 0 8 8 0 1 1 16 0M12 1v6m0 10v6M1 12h6m10 0h6M14 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
 shuffle:'M3 6h2c6 0 7 12 13 12h3m-4-4 4 4-4 4M3 18h2q2 0 4-3m5-7q2-2 4-2h3m-4-4 4 4-4 4',
 external:'M6 18 18 6 M7 6H18V17',
 shade:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 2v20M12 7h8m-8 5h10m-10 5h8',
 expand:'M9 4H4v5m11-5h5v5M4 15v5h5m6 0h5v-5',
 collapse:'M4 9h5V4m6 0v5h5M4 15h5v5m6 0v-5h5',
 layers:'M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5',
 search:'M18 10a8 8 0 1 1-16 0 8 8 0 1 1 16 0 M16 16l6 6',
 globe:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M2 12h20 M12 2C6 6 6 18 12 22C18 18 18 6 12 2',
 map:'M2 5l7-3 6 3 7-3v17l-7 3-6-3-7 3z M9 2v17 M15 5v17',
 reset:'M4 10A8.5 8.5 0 1 1 5 17 M4 4v6h6',
 next:'M9 6l6 6-6 6',back:'M19 12H5M12 5l-7 7 7 7',up:'M5 15l7-7 7 7',down:'M5 9l7 7 7-7',
 pin:'M12 22s8-7 8-12A8 8 0 1 0 4 10C4 15 12 22 12 22 M15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
 Aircraft:'M12 2q-1.6 0-1.6 6L2 13v2l8.4-2v5L7 20v1.5l5-1 5 1V20l-3.4-2v-5l8.4 2v-2l-8.4-5Q13.6 2 12 2z',
 Ships:'M4 18l-2-6 10-4 10 4-2 6M6 10V5h12v5M10 5V2h4v3M12 9v9M2 21q2.5 2 5 0t5 0t5 0t5 0',
 Internet:'M2 8q10-9 20 0M5 12q7-6 14 0M8 16q4-3 8 0M11 20h2',
 Power:'M14 2 4 14h7l-1 8 10-13h-7z',
 Hazards:'M12 3 1.5 21h21zM12 9v5M12 17v.5',
 News:'M4 4h13v16H4q-2 0-2-2V4zM17 8h5v10q0 2-2 2h-4M6 8h7M6 12h7M6 16h4',
 Notices:'M4 21V3c6-4 10 5 16 0v11c-6 5-10-4-16 0'
};
const topics = [
  ['aviation','Aircraft','Follow flights and inspect their tracks'],
  ['maritime','Ships','Find vessels and follow their routes'],
  ['hazards','Hazards','Check earthquakes and heat detections'],
  ['internet','Internet','Check changes in connectivity'],
  ['power','Power','Compare forecasts and reported outages'],
  ['news','News','Read reports from local sources'],
  ['advisory','Notices','Read official notices and restrictions'],
  ['airspace','Flight notices','Check airspace restrictions'],
  ['imagery','Satellite imagery','Inspect recent satellite images']
];
icons['Flight notices'] = icons.Notices;
icons['Satellite imagery'] = 'M3 4h18v16H3z M3 16l5-6 4 5 3-3 6 6M16 8h1';
icons.Satellites = 'M6 4l4 4-6 6-3-4zM18 10l5 4-6 6-4-4zM11 7l6 6-5 5-6-6zM14 4q6 0 6 6';

function icon(name) {
  const image = svg('svg',{viewBox:'0 0 24 24','aria-hidden':'true'});
  image.append(svg('path',{d:icons[name]}));
  return image;
}

const key = value => value.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().trim();
const button = (label,onclick,...items) => h('button',{'aria-label':label,onclick},...items);
const heading = text => h('h3',null,text);

function changes(counts,before) {
  const notes = [];
  for (const [label,total] of Object.entries(counts)) {
    const old = before?.[label];
    if (!Number.isSafeInteger(old) || old < 0) continue;
    const diff = total - old;
    if (Math.abs(diff) >= Math.max(5,old/4)) notes.push(label+' '+(diff > 0 ? '+' : '')+diff);
  }
  return notes.join(' / ');
}

export function explorer(regions,preview,switchView,redraw,active,searchMap) {
  const host = $('#map'), pins = $('#pins');
  const places = regions.map(region => ({
    region, id:region.link.getAttribute('href').split('/')[1], name:region.link.lastChild.textContent.trim(), layers:[]
  }));
  const historyKey = 'cheyenne:visits:' + location.pathname;
  function visits() {
    try {
      const data = JSON.parse(localStorage.getItem(historyKey));
      if (Array.isArray(data)) return data.slice(0,4).filter(item => places.some(p => p.id === item?.id && !p.region.denied));
    } catch {}
    return [];
  }
  function forget() {
    const recent = visits();
    try {
      if (recent.length) localStorage.setItem(historyKey,JSON.stringify(recent));
      else localStorage.removeItem(historyKey);
    } catch {}
  }
  function remember(event) {
    const link = event.target.closest('a');
    if (!link || event.defaultPrevented) return;
    const target = new URL(link.href);
    const place = places.find(p => p.region.url === target.origin + target.pathname);
    if (!place || place.region.denied) return;
    const recent = visits().filter(item => item.id !== place.id);
    try {localStorage.setItem(historyKey,JSON.stringify([{id:place.id,counts:place.region.counts},...recent].slice(0,4)));} catch {}
  }
  document.addEventListener('click',remember);
  window.addEventListener('pageshow',event => {if (event.persisted && open()) tab(false);});
  let selected, layer, matches = places, showingLayers = false, expanded = false;
  const panel = h('aside',{id:'explore','aria-label':'Explore the world'});
  const list = h('div',{id:'destinations'});
  const search = h('input',{type:'search',placeholder:'Find a place, craft, or satellite',
    'aria-label':'Find a region or code',autocomplete:'off',spellcheck:'false'});
  const field = h('label',{},icon('search'),search);
  const placesTab = button('Regions',() => tab(false),'Regions',h('span',{},places.length));
  const count = h('span');
  const layersTab = button('Layers',() => tab(true),'Layers',count);
  const more = button(null,() => expand(!expanded));
  const tabs = h('div',{class:'choices'},placesTab,layersTab,more);
  const tools = h('div',{id:'explore-tools'});
  const health = h('span',{id:'feed-health'});
  const actions = h('div',{id:'world-actions'});
  const message = h('span',{id:'location-status',role:'status'});
  const locate = button('Center on my location',() => position(true),icon('locate'));
  locate.title = 'Center on my location';
  const rotate = button(null,() => spinning(!enabled));
  rotate.id = 'rotate-earth';
  rotate.hidden = true;
  actions.append(locate,rotate,message);
  $('#sky-browse').after(themeButton('sky-theme'));
  for (const [id,label,glyph] of [['night','Night side','shade'],['reset','Reset view','reset']]) {
    const control = $('#'+id);
    control.title = label;
    control.setAttribute('aria-label',label);
    control.replaceChildren(icon(glyph),h('span',{},label));
  }
  const boardHealth = h('div',{id:'board-health'});
  $('#status').after(boardHealth);
  const mode = h('a');
  const reset = button('Reset view',() => {tab(false);preview();},icon('reset'));
  const change = h('a',{id:'switch-view'});
  $('#topbar').append(change,themeButton('world-theme'));
  host.append(tools);
  tools.append(h('div',{},health),mode,reset,actions);
  host.after(panel);
  panel.append(tabs,field,list);
  const open = () => location.hash !== '#full';
  const flat = () => !!$('#flat') && !host.dataset.loadingGlobe;
  const mapLink = () => (flat() ? './' : '?simple') + (document.body.classList.contains('full-map') ? '#map' : '');
  const available = topic => places.filter(p => p.layers.includes(topic));

  const motion = matchMedia('(prefers-reduced-motion: reduce)');
  let enabled = false, rotation, globe, last;
  function spinning(on) {
    if (on && selected) tab(false);
    enabled = on;
    clearInterval(rotation);
    rotate.title = on ? 'Pause rotation' : 'Start rotation';
    rotate.setAttribute('aria-label',rotate.title);
    rotate.setAttribute('aria-pressed',String(on));
    rotate.replaceChildren(icon(on ? 'pause' : 'play'));
    if (!on) return;
    last = performance.now();
    rotation = setInterval(() => {
      const now = performance.now(), dt = Math.min(250,now-last);
      last = now;
      if (open() && !document.hidden && !selected && !document.querySelector('dialog[open]')) {
        globe?.turn(dt*0.0006);
      }
    },120);
  }
  function stop() {
    if (enabled) spinning(false);
  }
  spinning(!motion.matches && open());
  motion.addEventListener('change',() => {if (motion.matches) stop();});
  for (const event of ['pointerdown','wheel','keydown']) {
    host.addEventListener(event,e => {
      if (!rotate.contains(e.target)) stop();
    },{passive:true,capture:true});
  }

  let request = 0, announced, started = false;
  const cancel = () => {request++; locate.removeAttribute('aria-busy');};
  function position(manual) {
    const token = ++request;
    clearTimeout(announced);
    message.textContent = '';
    function failed(error) {
      if (token !== request) return;
      cancel();
      if (!manual) return;
      message.textContent = error?.code === 1 ? 'Location blocked' : 'Location unavailable';
      announced = setTimeout(() => {message.textContent = '';},5000);
    }
    if (!navigator.geolocation) return failed();
    locate.setAttribute('aria-busy','true');
    navigator.geolocation.getCurrentPosition(({coords}) => {
      if (token !== request) return;
      cancel();
      if (document.hidden || document.querySelector('dialog[open]')) return;
      if (selected) tab(false);
      preview([coords.longitude,coords.latitude]);
    },failed,{maximumAge:manual ? 0 : 300000,timeout:10000,enableHighAccuracy:false});
  }
  function autoCenter() {
    if (started || !open() || document.querySelector('dialog[open]')) return;
    started = true;
    if (!navigator.permissions || request) return;
    navigator.permissions.query({name:'geolocation'}).then(permission => {
      if (permission.state === 'granted' && !request && open()) position(false);
    }).catch(() => {});
  }
  for (const event of ['pointerdown','wheel','keydown','hashchange']) {
    window.addEventListener(event,cancel,{passive:true,capture:true});
  }

  function expand(value) {
    expanded = value;
    panel.classList.toggle('expanded',value);
    more.setAttribute('aria-expanded',String(value));
    more.replaceChildren(value ? 'Less' : 'See all',icon(value ? 'down' : 'up'));
  }

  function tab(layers) {
    selected = layer = null;
    list.scrollTop = 0;
    showingLayers = layers;
    search.value = '';
    expand(layers);
    render();
  }

  function choose(place) {
    stop();
    if (panel.hidden) {
      history.pushState(null,'','#explore');
      navigate();
    }
    list.scrollTop = 0;
    selected = place;
    expand(false);
    render();
    preview(place.region.center);
    list.querySelector('a').focus({preventScroll:true});
  }

  function row(title,subtitle,symbol,action) {
    const item = button(null,action,h('span',{class:'glyph'},icon(symbol)),
      h('span',{},h('b',{},title),h('small',{},subtitle)),icon('next'));
    item.className = 'destination';
    return item;
  }

  function freshness() {
    const now = Math.floor(Date.now()/1000);
    const entries = [];
    let waiting = 0;
    for (const {region} of selected && open() ? [selected] : places) {
      if (region.failed === undefined) {waiting++;continue;}
      const feeds = [...region.sources,...(region.airspace?.sources || [])];
      if (!feeds.length && region.failed) entries.push(['Region','Failed','']);
      for (const source of feeds) {
        const age = now-source.success;
        const valid = source.success > 0 && age >= 0;
        const state = region.failed || source.error ? 'Failed' : !valid ? 'Unknown' :
          active(source,now) ? 'Current' : 'Stale';
        const elapsed = !valid ? '' : age < 60 ? '<1 min' : age < 3600 ? Math.floor(age/60)+' min' :
          age < 86400 ? Math.floor(age/3600)+' h' : Math.floor(age/86400)+' d';
        entries.push([source.name,state,elapsed]);
      }
    }
    const current = entries.filter(([,state]) => state === 'Current').length;
    const label = waiting ? 'Checking feeds...' : entries.length ? 'Feeds current '+current+'/'+entries.length :
      'No feed times';
    health.textContent = boardHealth.textContent = label;
    const details = $('#source-times');
    if (details) details.replaceChildren(heading('Last successful checks'),...entries.map(([name,state,age]) =>
      h('div',{},h('span',{},name),h('span',{},state,age && ' / '+age+' ago'))));
  }

  function card(place) {
    const back = button(null,() => {
      selected = null;
      expand(true);
      render();
    },icon('back'),layer?.[1] || 'Regions');
    const link = h('a',{id:'open-region',href:place.region.link.href},
      'Open ',place.name,' map',icon('external'));
    const zoom = button('Zoom to '+place.name,() => {
      expand(false);
      preview(place.region.center,place.region.bounds || true);
    },'Zoom here');
    list.append(back,h('h2',{},place.name),h('div',{class:'atlas-jump'},zoom,link));
    if (place.delta) list.append(h('p',{class:'delta'},'Since your last visit, ',place.delta));
    if (place.layers.length) list.append(heading('Available layers'),h('div',{class:'topics'},
      place.layers.map(([,title]) => h('span',{},icon(title),title))));
    list.append(h('div',{id:'source-times'}));
  }

  let previous;
  function surprise() {
    const choices = matches.filter(p => p !== previous);
    previous = choices[Math.floor(Math.random()*choices.length)] || matches[0];
    choose(previous);
  }

  function render() {
    const history = visits();
    for (const place of places) {
      const previous = history.find(item => item.id === place.id);
      place.delta = previous ? changes(place.region.counts || {},previous.counts) : '';
    }
    const offset = list.scrollTop, focus = document.activeElement;
    const focused = list.contains(focus);
    list.replaceChildren();
    field.hidden = !!(selected || showingLayers);
    placesTab.setAttribute('aria-pressed',String(!showingLayers));
    layersTab.setAttribute('aria-pressed',String(showingLayers));
    const loading = places.some(p => p.region.failed === undefined);
    const layers = topics.filter(t => available(t).length);
    const orbitData = places.some(p => p.region.orbits?.length);
    count.textContent = layers.length + Number(orbitData);
    const query = key(search.value);
    matches = places.filter(p => layer ? p.layers.includes(layer) : key(p.name+' '+p.region.code).includes(query));
    if (selected) card(selected);
    else if (showingLayers && !layer) {
      list.append(row('Tracking board','Map tools and live layers','layers',() => {location.hash = 'full';}));
      if (orbitData) list.append(row('Satellites','Above the horizon','Satellites',() => {
        const satelliteLayer = $('#visible-satellites');
        if (!satelliteLayer || satelliteLayer.disabled) return;
        if (satelliteLayer.getAttribute('aria-pressed') !== 'true') satelliteLayer.click();
        location.hash = 'full';
      }));
      for (const topic of layers) {
        const entries = available(topic);
        list.append(row(topic[1],topic[2]+' / '+entries.length+(entries.length === 1 ? ' region' : ' regions'),topic[1],() => {
          layer = topic;
          if (entries.length === 1 && !loading) choose(entries[0]);
          else render();
        }));
      }
      if (!layers.length && !orbitData) list.append(h('p',{},loading ?
        'Loading layers...' : 'No layers available. Select Regions to explore the map.'));
    } else {
      if (layer) list.append(button(null,() => tab(true),icon('back'),'All layers'));
      if (matches.length) {
        const title = layer ? layer[1] : query ? 'Search results' : 'Places to explore';
        list.append(h('div',{class:'discover'},heading(title),button(null,surprise,icon('shuffle'),'Surprise me')));
      }
      const recent = layer || query ? [] : history.map(item => places.find(p => p.id === item.id)).filter(p => p.region.snapshot);
      if (recent.length) {
        const clear = button('Clear recent regions',() => {
          try {localStorage.removeItem(historyKey);} catch {}
          render();
        },'Clear');
        list.append(h('div',{class:'recent'},heading('Recently opened'),clear));
        for (const place of recent) list.append(entry(place));
      }
      const suggestions = new Map();
      if (!layer && !query) {
        for (const category of ['power','maritime','aviation']) {
          const topic = layers.find(t => t[0] === category);
          const place = topic && matches.find(p => p.layers.includes(topic) && !recent.includes(p) && !suggestions.has(p));
          if (place) suggestions.set(place,topic);
        }
      }
      if (recent.length && suggestions.size) list.append(heading('Suggestions'));
      const orbits = !layer && orbitData && 'orbital objects satellites space'.includes(query);
      if (orbits) list.append(row('Orbital objects','Satellites and passes','Satellites',() => $('#open-sky').click()));
      for (const place of suggestions.keys()) list.append(entry(place,suggestions.get(place)));
      const others = matches.filter(p => !recent.includes(p) && !suggestions.has(p));
      if (others.length && (recent.length || suggestions.size)) list.append(heading('More regions'));
      for (const place of others) list.append(entry(place,layer));
      if (!matches.length && !orbits) list.append(h('p',{},query ? 'No matching regions. Try a different name or code.' : 'No regions available.'));
    }
    if (query && !showingLayers && !selected) searchMap?.(query,list);
    if (focused) {
      const current = [...list.querySelectorAll('button,a')].find(el => el.textContent === focus.textContent);
      current?.focus({preventScroll:true});
    }
    freshness();
    list.scrollTop = offset;
    redraw();
  }

  function entry(place,topic) {
    const item = row(place.name,topic?.[2] || place.layers.map(t => t[1]).join(' / ') || 'Explore the map',
      topic?.[1] || 'pin',() => choose(place));
    if (place.delta) item.querySelector('small').replaceChildren(
      h('span',{class:'delta'},place.delta+' since your visit'));
    return item;
  }

  search.onfocus = () => expand(true);
  search.oninput = () => {list.scrollTop = 0;render();};
  search.onkeydown = event => {
    if (event.key === 'Enter') list.querySelector('.destination,.atlas-result')?.click();
  };

  function update() {
    for (const place of places) {
      const {sources,airspace} = place.region;
      const categories = new Set(sources.map(s => s.category));
      if (airspace?.firs?.length || airspace?.notices?.length || airspace?.sources?.length) categories.add('airspace');
      place.layers = topics.filter(([category]) => categories.has(category));
    }
    if (open()) render();
  }

  function activate() {
    const full = location.hash === '#map';
    const home = open() && !full;
    document.body.classList.toggle('full-map',full);
    panel.hidden = !home;
    tools.hidden = !open();
    change.href = home ? '#map' : '#explore';
    change.replaceChildren(home ? 'Full map' : 'Explore',icon(home ? 'expand' : full ? 'collapse' : 'globe'));
    mode.href = mapLink();
    if (open() && document.body.classList.contains('exploring')) return false;
    if (!open()) stop();
    rotate.hidden = !open() || !globe;
    document.body.classList.toggle('globe-only',!open() && $('#world-options').hidden);
    document.body.classList.toggle('exploring',open());
    if (open()) tools.append(actions);
    else $('#regions').before(actions);
    pins.replaceChildren();
    if (open()) {
      host.querySelectorAll('#points,.traffic,#world-limits,.track-overlay,.track-overview').forEach(el => el.replaceChildren());
      update();
    } else freshness();
    return true;
  }

  function navigate() {
    switchView(activate());
  }

  function draw(view) {
    autoCenter();
    globe = view.turn ? view : null;
    rotate.hidden = !globe || !open();
    if (!globe && !host.dataset.loadingGlobe) stop();
    const simple = flat();
    if (mode.dataset.flat !== String(simple)) {
      mode.dataset.flat = String(simple);
      mode.href = mapLink();
      mode.title = simple ? 'Globe' : 'Flat map';
      mode.setAttribute('aria-label',mode.title);
      mode.replaceChildren(icon(simple ? 'globe' : 'map'),simple ? 'Globe' : 'Flat map');
      if (selected) $('#open-region').href = selected.region.link.href;
    }
    const width = host.clientWidth, height = host.clientHeight;
    const boxes = [], shown = new Set();
    const candidates = matches.filter(p => p !== selected).sort((a,b) => a.name.length-b.name.length);
    if (selected) candidates.unshift(selected);
    for (const p of candidates) {
      const [x,y] = view.project(p.region.center);
      if (!(x > 8 && y > 55 && x < width-8 && y < height-24)) continue;
      const w = Math.min(172,Math.ceil(p.name.length*7.7)+24);
      const left = Math.max(6,Math.min(width-w-6,x-w/2));
      for (const distance of [-40,40]) {
        const top = y+distance-20;
        if (top < 53 || top+40 > height-24) continue;
        const box = [Math.min(left,x-9),Math.min(y-9,top),Math.max(left+w,x+9),Math.max(y+9,top+40)];
        if (boxes.some(([l,t,r,b]) => box[0]<r && box[1]<b && box[2]>l && box[3]>t)) continue;
        boxes.push(box);
        const pin = p.pin ||= button(p.name,() => choose(p),h('span',{},p.name),h('i'));
        pin.className = 'place';
        pin.setAttribute('aria-pressed',String(p === selected));
        pin.style.cssText = 'left:'+left+'px;top:'+top+'px;width:'+w+'px;--dx:'+(x-left)+'px;--dy:'+(y-top)+'px';
        shown.add(pin);
        if (!pin.isConnected) pins.append(pin);
        break;
      }
      if (boxes.length >= (width < 560 ? 5 : 10)) break;
    }
    for (const pin of [...pins.children]) if (!shown.has(pin)) pin.remove();
  }

  expand(false);
  activate();
  window.addEventListener('hashchange',navigate);
  setInterval(() => {if (!document.hidden) freshness();},15000);
  document.addEventListener('visibilitychange',() => {if (!document.hidden) freshness();});
  return {get open() {return open();},update,draw,forget,freshness};
}
