import {quietMode} from './quiet.js';
import {dashboard} from './dashboard.js';
import {infrastructure} from './infrastructure.js';
import {cases} from './cases.js';
import {vessels} from './vessels.js';
import {weather} from './weather.js';
import {density} from './density.js';
import {compareMap} from './compare-map.js';
import {coverageGrid} from './coverage-grid.js';
import {areas} from './areas.js';
import {changes} from './changes.js';
import {timeline} from './timeline.js';
const node = (tag,text,cls) => {
  const item = document.createElement(tag);
  if (text != null) item.textContent = text;
  if (cls) item.className = cls;
  return item;
};
const button = (text,fn) => {
  const b = node('button',text);
  b.type = 'button';
  b.onclick = fn;
  return b;
};
const fold = text => String(text).normalize('NFD').replace(/[\u0300-\u036f]/g,'').trim().toLowerCase();
const valid = p => Array.isArray(p) && p.length === 2 && p.every(Number.isFinite) &&
  Math.abs(p[0]) <= 180 && Math.abs(p[1]) <= 90;
const title = row => row.vessel_name || row.flight || row.title || row.registration || row.identity || row.name;

export function atlas(api) {
  const {world,host} = api;
  const root = new URL(world ? './' : '../',location.href);
  root.username = root.password = '';
  const menu = node('dialog');
  menu.id = 'atlas-panel';
  menu.setAttribute('aria-labelledby','atlas-heading');
  document.body.append(menu);
  const items = new Map(), draws = [], updates = [], details = [];
  let selection, marker, restore, places;
  const close = () => {
    menu.close();
    menu.replaceChildren();
    restore?.focus({preventScroll:true});
  };
  const tool = (label,fn) => items.set(label,fn);
  const style = css => document.head.append(node('style',css));
  function panel(label) {
    const body = node('div',null,'atlas-stack');
    const head = node('div',null,'atlas-head');
    const heading = node('h2',label);
    heading.id = 'atlas-heading';
    const back = button('Menu',open);
    back.hidden = label === 'Map tools';
    head.append(back,heading,button('Close',close));
    menu.replaceChildren(head,body);
    if (!menu.open) {
      restore = document.activeElement;
      menu.show();
    }
    menu.scrollTop = 0;
    return body;
  }
  menu.oncancel = e => {e.preventDefault();close();};
  function open() {
    document.getElementById('panel')?.close();
    if (!world) document.querySelector('#layers[aria-expanded=true]')?.click();
    const body = panel('Map tools');
    const grid = node('div',null,'atlas-grid');
    for (const [label,fn] of items) {
      const item = button(label,fn);
      if (label === 'Quiet mode') menu.querySelector('.atlas-head button:last-child').before(item);
      else grid.append(item);
    }
    body.append(grid);
  }
  function launch() {
    const b = button(world ? '\u2022\u2022\u2022' : 'Map tools',open);
    b.className = 'atlas-open';
    b.title = 'Map tools';
    b.setAttribute('aria-label','Map tools');
    b.setAttribute('aria-haspopup','dialog');
    return b;
  }
  if (world) document.getElementById('world-actions').append(launch());
  function draw() {
    if (!api.map()) return;
    if (marker) {
      const [x,y] = api.map().project(selection.row.geometry.coordinates);
      marker.hidden = !(x>=0 && y>=0 && x<=host.clientWidth && y<=host.clientHeight);
      if (!marker.hidden) Object.assign(marker.style,{left:x+'px',top:y+'px'});
    }
    draws.forEach(fn => fn());
  }
  function clear() {
    marker?.remove();
    marker = selection = null;
  }
  function inspect(row,region) {
    clear();
    selection = {row,region};
    const xy = row.geometry?.coordinates;
    if (valid(xy) && api.map()) {
      api.map().focus(xy);
      marker = button(title(row),() => inspect(row,region));
      marker.id = 'atlas-pin';
      host.append(marker);
      draw();
    }
    const body = panel(title(row));
    const text = [region?.name,row.identity,row.registration,row.model,row.role,row.operator,row.source,
      row.time && new Date(row.time*1000).toISOString().slice(0,16).replace('T',' ')+' UTC'];
    body.append(node('p',text.filter(Boolean).join(' / ')));
    const actions = node('div',null,'atlas-row');
    if (row.track?.length>1) actions.append(button('Track',() => {
      close();
      clear();
      api.track(row,region);
    }));
    if (region && world) {
      const link = node('a','Open '+region.name);
      link.href = region.url;
      actions.append(link);
    }
    actions.append(button('Clear',() => {clear();close();}));
    body.append(actions);
    for (const fn of details) fn(body,selection);
  }
  function denied(region,error) {
    if (![401,403].includes(Number(error.status || error.message))) return;
    clear();
    close();
    if (region) region.denied = true;
    api.deny?.(region);
    update();
  }
  async function loadRegion(region) {
    if (region.denied) throw Error();
    if (region.latest?.assets && region.data?.region) return region;
    const url = new URL(region.url);
    if (url.origin !== location.origin) throw Error();
    url.username = url.password = '';
    try {
      const latest = await api.read(url.href+'data/latest.json');
      if (!/^data\/snapshots\/[0-9a-f]{16}\.json$/.test(latest.snapshot)) throw Error();
      const data = await api.read(url.href+latest.snapshot);
      if (region.denied || data.version !== 1 || !data.region?.id || !Array.isArray(data.events)) throw Error();
      return {...region,latest,data,current:api.replayTime() ? region.current : data};
    } catch (error) {
      denied(region,error);
      throw error;
    }
  }
  function update() {
    if (selection?.region?.denied) {close();clear();}
    updates.forEach(fn => fn());
    draw();
  }
  function search(query,list,home=false) {
    const term = fold(query);
    if (!term) return;
    const results = new Map();
    function add(label,keys,kind,fn) {
      if (!label) return;
      const fields = [label,...keys].filter(Boolean).map(fold);
      const rank = fields.includes(term) ? 0 : fields.some(s => s.startsWith(term)) ? 1 :
        fields.some(s => s.includes(term)) ? 2 : 3;
      if (rank<3) {
        const key = label+' / '+kind;
        if (!results.has(key)) results.set(key,{rank,label,kind,fn});
      }
    }
    for (const r of api.regions()) {
      if (r.denied) continue;
      if (!home) add(r.name,[r.id,r.code],'Region',() => {close();api.map()?.focus(r.center);});
      const data = r.current;
      if (!data) continue;
      for (const row of [...(data.locations || []),...(data.events || []),...(data.ground || [])]) {
        if (!valid(row.geometry?.coordinates)) continue;
        add(title(row),[row.title,row.registration,row.flight,row.identity,row.icao,row.iata,row.model,row.operator],
          [row.registration || row.identity || row.category,r.name].filter(Boolean).join(' / '),() => inspect(row,r));
      }
      if (world) for (const row of data.orbits || []) {
        add(row.name,[row.norad,row.designator],'NORAD '+row.norad,() => {close();api.satellite(row.norad);});
      }
    }
    for (const [name,xy] of places || []) add(name,[],'Place',() =>
      inspect({title:name,geometry:{type:'Point',coordinates:xy}}));
    const entries = [...results.values()].sort((a,b) => a.rank-b.rank || a.label.localeCompare(b.label)).slice(0,24);
    if (home && entries.length) list.querySelector(':scope > p')?.remove();
    for (const {label,kind,fn} of entries) {
      const b = button('',fn);
      b.className = 'atlas-result';
      b.append(node('b',label),node('small',kind));
      list.append(b);
    }
    if (!home && !entries.length) list.append(node('p','No matches'));
  }
  function find() {
    const body = panel('Search');
    const input = node('input');
    input.type = 'search';
    input.maxLength = 100;
    input.placeholder = 'Place, flight, ship, or satellite';
    input.setAttribute('aria-label','Search the map');
    const list = node('div',null,'atlas-stack');
    body.append(input,list);
    input.oninput = () => {list.replaceChildren();search(input.value,list);};
    input.onkeydown = e => {if (e.key === 'Enter') list.querySelector('button')?.click();};
    input.focus();
  }
  tool('Search',find);
  if (document.documentElement.hasAttribute('data-dynamic') || document.documentElement.hasAttribute('data-phone')) {
    function analyze(row) {
      const view = api.saveView?.() || {};
      const hash = world ? location.hash : view.hash || '';
      const saved = world ? null : new URLSearchParams(hash.slice(1)).get('view');
      const region = saved ? JSON.parse(saved) : null;
      const bounds = region?.bounds || view.bounds;
      const point = row?.geometry?.coordinates;
      const target = valid(point) ? point : null;
      const mid = bounds && [(bounds[0]+bounds[2])/2,(bounds[1]+bounds[3])/2];
      const center = target || (valid(mid) ? mid : view.center);
      const params = new URLSearchParams({back:location.pathname+hash});
      if (valid(center)) params.set('ll',[center[1],center[0]].join(','));
      if (target) {
        params.set('tgt',target.join(','));
        params.set('item',String(title(row) || '').slice(0,120));
      }
      let zoom = view.zoom || 2;
      if (bounds?.length === 4 && bounds.every(Number.isFinite)) {
        const [w,s,e,n] = bounds;
        if (w < e && s < n) {
          params.set('area',[[w,s],[e,s],[e,n],[w,n]].map(pair => pair.join(',')).join(';'));
          zoom = Math.log2(Math.min(360/(e-w),160/(n-s)));
        }
      }
      params.set('z',Math.min(18,Math.max(target ? 9 : 1,zoom)).toFixed(2));
      const at = api.replayTime() || row?.time;
      if (at) params.set('at',at);
      if (region || at) {
        const end = at || api.time();
        const hours = region?.period === 'week' ? 168 : Number(region?.period) || 24;
        const day = time => new Date(time*1000).toISOString().slice(0,10);
        params.set('from',day(end-hours*3600));
        params.set('to',day(end));
      }
      location.assign('/dynamic/board/#'+params);
    }
    tool('Analyze',() => analyze(selection?.row));
    details.push((body,{row}) => body.append(button('Analyze',() => analyze(row))));
  }
  async function resource(name) {
    if (!['weather','infrastructure'].includes(name) || (world && !host.dataset[name])) return null;
    const url = new URL('world-assets/'+name+'.json',root);
    try {return await api.read(url.href);}
    catch (error) {
      if (Number(error.status || error.message)===404) return null;
      throw error;
    }
  }
  const ctx = {...api,node,button,root,valid,title,inspect,open,launch,close,tool,style,panel,draw,update,search,clear,denied,loadRegion,resource,
    selected:() => selection,onDetails:fn => details.push(fn),onDraw:fn => draws.push(fn),onUpdate:fn => updates.push(fn),
    places:data => {places = world ? [...(places || []),...data] : data;},
    run:label => items.get(label)?.()};
  timeline(ctx);
  changes(ctx);
  areas(ctx);
  compareMap(ctx);
  coverageGrid(ctx);
  density(ctx);
  weather(ctx);
  infrastructure(ctx);
  vessels(ctx);
  cases(ctx);
  dashboard(ctx);
  quietMode(ctx);
  return ctx;
}
