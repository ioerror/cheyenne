import {$,h,subsolar,wrapLon} from './util.js';
import {orbitState,catalogNumber,catalogLink,aboveHorizon,passes} from './orbits.js';
import {svg} from './track.js';
import {spaceRecords} from './space.js';

const rad = Math.PI/180, minute = 60000;
const {sin,cos,round,abs} = Math;
const clamp = (x,limit) => Math.max(-limit,Math.min(limit,x));
const clock = ms => new Date(ms).toISOString().slice(11,19);
const date = ms => new Date(ms).toISOString().slice(0,10);
const number = row => catalogNumber(row.norad);
const featured = row => /^(ISS \(ZARYA\)|CSS \(TIANHE\)|LANDSAT [89]$|SENTINEL-[12][ABC]$|SWOT$|NISAR$)/.test(row.name);
const spent = row => /\bR\/B\b|\bROCKET BODY\b/i.test(row.name);
const coordinates = ([x,y]) => abs(y).toFixed(2)+(y<0?' S':' N')+'  '+abs(x).toFixed(2)+(x<0?' W':' E');
const button = (id,label,onclick,...items) => h('button',{id,'aria-label':label,onclick},items.length ? items : label);
const pressed = (element,value) => element.setAttribute('aria-pressed',String(value));
const reference = (label,href) => h('a',{href,target:'_blank',rel:'noopener noreferrer'},label);
const gcat = 'https://planet4589.org/space/gcat/';
const sectors = {A:'Amateur / academic / nonprofit',B:'Commercial',C:'Civil government',D:'Defense'};
const pieceCode = row => row.l1.slice(9,17).trim();

function designator(code) {
  if (!/^\d{5}[A-Z]{1,3}$/.test(code)) return '';
  return (Number(code.slice(0,2))<57 ? '20' : '19')+code.slice(0,2)+'-'+code.slice(2);
}

const paths = {
  iris:'M1 12Q12 -3 23 12Q12 27 1 12ZM18 12a6 6 0 1 1-12 0 6 6 0 1 1 12 0M14 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0M3 19 21 5',
  satellite:'M8 9h8v6H8zM1 8h5v8H1zM18 8h5v8h-5zM6 12h2m8 0h2M12 9V6M9 5q3 3 6 0M12 15v4m-2 0h4',
  focus:'M2 9V3h6m8 0h6v6M2 15v6h6m8 0h6v-6M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0',
  catalog:'M3 5h2m4 0h12M3 12h2m4 0h12M3 19h2m4 0h12',
  close:'M5 5l14 14m0-14L5 19',
  back:'M21 12H3m7-7-7 7 7 7',
  search:'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0m-2 5 6 6',
  site:'M20 12a8 8 0 1 1-16 0 8 8 0 1 1 16 0M12 1v6m0 10v6M1 12h6m10 0h6',
  plus:'M4 12h16M12 4v16',minus:'M4 12h16',
  reset:'M4 10a8 8 0 1 1 1 7M4 4v6h6'
};

function icon(name) {
  const shape = svg('svg',{viewBox:'0 0 24 24','aria-hidden':'true',class:'sv-'+name});
  shape.append(svg('path',{d:paths[name]}));
  return shape;
}

function vector([x,y]) {
  const f = cos(y*rad);
  return [cos(x*rad)*f,sin(x*rad)*f,sin(y*rad)];
}

function viewingWindows(state,observer,start) {
  const ranges = passes(state,observer,start);
  if (!ranges) return null;
  const site = {longitude:observer[0]*rad,latitude:observer[1]*rad,height:0};
  const normal = vector(observer);
  const out = [];
  for (const range of ranges) {
    let current;
    for (let ms=range.start;ms<=range.end;ms+=15000) {
      const sun = vector(subsolar(ms));
      const dot = xyz => xyz[0]*sun[0]+xyz[1]*sun[1]+xyz[2]*sun[2];
      if (dot(normal)>sin(-6*rad)) {current=null;continue;}
      const p = state(ms);
      if (!p) return null;
      const {x,y,z} = p.ecf;
      const r = Math.hypot(x,y,z);
      const sunAngle = Math.acos(clamp(-dot([x,y,z])/r,1));
      if (sunAngle<=Math.asin(6378.137/r)+0.267*rad) {current=null;continue;}
      const look = globalThis.satellite.ecfToLookAngles(site,p.ecf);
      const elevation = look.elevation/rad;
      if (!(elevation>=10)) {current=null;continue;}
      const heading = round(look.azimuth/rad+360)%360;
      const direction = 'N NE E SE S SW W NW'.split(' ')[round(heading/45)%8];
      const point = {ms,elevation,direction:direction+' '+heading+'\u00b0'};
      if (!current) {
        current = {first:point,high:point};
        out.push(current);
      }
      if (elevation>current.high.elevation) current.high = point;
      current.last = point;
    }
  }
  return out;
}

function terrain(land) {
  const image = document.createElement('canvas');
  image.width = 720;
  image.height = 360;
  const ctx = image.getContext('2d');
  for (const shape of land.coordinates) {
    ctx.beginPath();
    for (const ring of shape) {
      ring.forEach(([x,y],i) => ctx[i ? 'lineTo' : 'moveTo'](360+2*x,180-2*y));
      ctx.closePath();
    }
    ctx.fill('evenodd');
  }
  const pixels = ctx.getImageData(0,0,720,360).data;
  const dots = [];
  for (let y=1;y<360;y+=2) for (let x=1;x<720;x+=2) {
    if (pixels[(y*720+x)*4+3]>100) {
      const xy = [x/2-180,90-y/2];
      dots.push([...xy,...vector(xy)]);
    }
  }
  return {dots,coasts:land.coordinates.flat()};
}

function projection(width,height,center,zoom,flat) {
  const [cx,cy] = [width/2,height/2];
  const r = Math.min(cx,cy)*0.88*zoom;
  const scale = Math.min(width/370,height/190)*zoom;
  const [lon,lat] = center, c = cos(lat*rad), s = sin(lat*rad);
  function project([x,y]) {
    const dx = wrapLon(x-lon);
    if (flat) return [cx+dx*scale,cy+(lat-y)*scale];
    const a = cos(y*rad), b = sin(y*rad), d = a*cos(dx*rad);
    return c*d+s*b < 0 ? null : [cx+r*a*sin(dx*rad),cy-r*(c*b-s*d)];
  }
  function invert(x,y) {
    if (flat) {
      const latitude = lat+(cy-y)/scale;
      if (abs(latitude)<=90 && abs(x-cx)<=180*scale) return [wrapLon(lon+(x-cx)/scale),latitude];
      return null;
    }
    const a=(x-cx)/r, b=(cy-y)/r, z=1-a*a-b*b;
    return z<0 ? null : [wrapLon(lon+Math.atan2(a,c*Math.sqrt(z)-s*b)/rad),
      Math.asin(clamp(s*Math.sqrt(z)+c*b,1))/rad];
  }
  return {cx,cy,r,scale,project,invert,flat,center};
}

function line(ctx,p,points) {
  let prev;
  for (const point of points) {
    const next = point && p.project(point);
    if (next) {
      if (prev && (!p.flat || abs(prev[0]-next[0]) < p.scale*180)) ctx.lineTo(...next);
      else ctx.moveTo(...next);
    }
    prev = next;
  }
}

function iris(ctx,{cx,cy,r}) {
  if (r>Math.min(cx,cy)) return;
  ctx.save();
  ctx.translate(cx,cy);
  const halo = ctx.createRadialGradient(0,0,r,0,0,r*1.38);
  halo.addColorStop(0,'#ff83624d');
  halo.addColorStop(0.28,'#932f42a0');
  halo.addColorStop(1,'#65153700');
  ctx.fillStyle = halo;
  ctx.fillRect(-cx,-cy,2*cx,2*cy);
  ctx.lineWidth = 0.7;
  for (let i=0;i<18;i++) {
    ctx.beginPath();
    for (let j=0;j<=360;j++) {
      const a = j*rad;
      const fold = 0.3*cos(5*a)+0.19*sin(9*a+i/7)+0.08*cos(17*a-i/4);
      const radius = r*(1.025+(1+fold)*i/84);
      ctx.lineTo(radius*cos(a),radius*sin(a));
    }
    ctx.strokeStyle = i%5 ? '#ef7e6729' : '#f9978055';
    ctx.stroke();
  }
  ctx.restore();
}

function paintEarth(ctx,p,earth,now,day) {
  const {cx,cy,r,flat,scale,center} = p;
  ctx.clearRect(0,0,cx*2,cy*2);
  if (!flat && !day) iris(ctx,p);
  ctx.save();
  ctx.beginPath();
  if (flat) ctx.rect(cx-180*scale,cy+(center[1]-90)*scale,360*scale,180*scale);
  else ctx.arc(cx,cy,r,0,Math.PI*2);
  const ocean = ctx.createRadialGradient(cx,cy,0,cx,cy,r);
  ocean.addColorStop(0,day ? '#e5f3f1' : '#142d37');
  ocean.addColorStop(0.78,day ? '#afcfd1' : '#0b1724');
  ocean.addColorStop(1,day ? '#81abad' : '#0a111d');
  ctx.fillStyle = flat ? (day ? '#c1dcdf' : '#0d1924') : ocean;
  ctx.fill();
  ctx.strokeStyle = day ? '#467c81' : '#a1eae1';
  ctx.lineWidth = 1;
  ctx.stroke();
  ctx.clip();
  const sun = vector(subsolar(now));
  const land = day ? ['#fffdf6','#c48153','#719199'] : ['#61c5bd','#c79278','#52687d'];
  const size = Math.min(3,Math.max(1,(flat ? scale : r*rad)*0.59));
  for (const dot of earth.dots) {
    const xy = p.project(dot);
    if (!xy) continue;
    const light = dot[2]*sun[0]+dot[3]*sun[1]+dot[4]*sun[2];
    ctx.fillStyle = land[light>0 ? 0 : light>-0.1 ? 1 : 2];
    ctx.fillRect(xy[0]-size/2,xy[1]-size/2,size,size);
  }
  ctx.beginPath();
  for (const ring of earth.coasts) line(ctx,p,ring);
  ctx.strokeStyle = day ? '#30686c' : '#93e1d4';
  ctx.lineWidth = 0.9;
  ctx.stroke();
  ctx.beginPath();
  for (let x=-180;x<180;x+=15) {
    line(ctx,p,Array.from({length:91},(_,i) => [x,2*i-90]));
  }
  for (let y=-75;y<=75;y+=15) {
    line(ctx,p,Array.from({length:181},(_,i) => [i*2-180,y]));
  }
  ctx.strokeStyle = day ? '#245b6d38' : '#93dce442';
  ctx.lineWidth = 0.75;
  ctx.stroke();
  if (!flat) {
    const edge = ctx.createRadialGradient(cx,cy,r*0.78,cx,cy,r);
    edge.addColorStop(0,'#38769c00');
    edge.addColorStop(0.94,'#76e0e437');
    edge.addColorStop(1,'#c7fcfc82');
    ctx.fillStyle = edge;
    ctx.fillRect(0,0,cx*2,cy*2);
  }
  ctx.restore();
  if (flat) return;
  ctx.beginPath();
  for (let i=0;i<180;i++) {
    const a = i*2*rad;
    const length = i%15 === 0 ? 11 : i%5 === 0 ? 7 : 3;
    ctx.moveTo(cx+cos(a)*(r+5),cy+sin(a)*(r+5));
    ctx.lineTo(cx+cos(a)*(r+5+length),cy+sin(a)*(r+5+length));
  }
  ctx.strokeStyle = day ? '#467c81' : '#f6b19b';
  ctx.stroke();
}

function track(ctx,p,state,now) {
  for (const [from,to,dash] of [[-60,0,[]],[0,180,[5,5]]]) {
    ctx.beginPath();
    const points = [];
    for (let i=from;i<=to;i++) points.push(state(now+30000*i)?.xy);
    line(ctx,p,points);
    ctx.setLineDash(dash);
    ctx.lineWidth = 4;
    ctx.strokeStyle = '#03100fb0';
    ctx.stroke();
    ctx.lineWidth = 1.8;
    ctx.strokeStyle = '#ffca76';
    ctx.stroke();
  }
  ctx.setLineDash([]);
}

async function readAsset(name,signal) {
  const response = await fetch('./world-assets/'+name,{signal,cache:'no-store',mode:'same-origin',redirect:'error'});
  if (!response.ok) throw response;
  const reader = response.body.getReader();
  const decoder = new TextDecoder('utf-8',{fatal:true});
  let text = '', size = 0;
  for (;;) {
    const {value,done} = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size>8388608) {
      await reader.cancel();
      throw Error();
    }
    text += decoder.decode(value,{stream:true});
  }
  return JSON.parse(text+decoder.decode());
}

async function activeRows(signal) {
  const rows = await readAsset('active.txt',signal);
  if (!Array.isArray(rows) || !rows.length || rows.length>25000) throw Error();
  const seen = new Set();
  for (const row of rows) {
    if (row?.catalog !== 'active' || !Number.isSafeInteger(row.fetched) || !Number.isFinite(row.epoch) ||
        typeof row.name !== 'string' || row.name.length>128 || typeof row.norad !== 'string' ||
        !/^[0-9A-HJ-NP-Z][0-9]{4}$/.test(row.norad) || seen.has(row.norad) ||
        ![row.l1,row.l2].every((v,i) => typeof v === 'string' && v.length===69 && v.startsWith((i+1)+' '+row.norad))) throw Error();
    seen.add(row.norad);
  }
  return rows.sort((a,b) => a.name.localeCompare(b.name));
}

export function skyViewer(regions,getObserver,hasActive = $('#map').hasAttribute('data-active-orbits')) {
  const start = button('open-sky','Satellites',open,icon('satellite'),h('span',{},'Satellites'));
  const {orbitLabel,orbitPicks} = $('#map').dataset;
  const group = new Set(orbitPicks?.split(','));
  const picks = new WeakSet();
  function markGroup(records) {
    if (group.size) for (const row of records) if (group.has(number(row))) picks.add(row);
    return records;
  }
  const primary = row => featured(row) || picks.has(row);
  let onlyPicks = false;
  const filter = button('sky-picks',orbitLabel,() => {
    onlyPicks = !onlyPicks;
    page = 0;
    query.value = '';
    update();
  },h('span',{},orbitLabel),h('b'));
  $('#topbar').append(start);
  const viewer = h('dialog',{id:'sky-viewer','aria-label':'Satellite tracker'});
  const close = button('sky-close','Back to world',() => viewer.close(),icon('back'),'World');
  const time = h('time',{id:'sky-time'});
  const browse = button('sky-browse','Catalog',() => listing(true),icon('catalog'),'Catalog');
  const site = h('select',{id:'sky-site','aria-label':'Observer location'},
    h('option',{value:''},'Map center'),
    regions.map((r,i) => h('option',{value:i},r.link.lastChild.textContent.trim())));
  const horizon = button('sky-horizon','Above horizon',() => {
    onlyAbove = !onlyAbove;
    page = 0;
    query.value = '';
    if (onlyAbove) locate();
    update();
  });
  const locateButton = button('sky-locate','Set observer on map',() => {
    placing = !placing;
    pressed(locateButton,placing);
    map.classList.toggle('placing',placing);
  },icon('site'));
  const globe = button('sky-projection','Flat map',() => {
    flat = !flat;
    globe.textContent = flat ? 'Globe' : 'Flat map';
    globe.setAttribute('aria-label',globe.textContent);
    reset();
  });
  const query = h('input',{id:'sky-search',type:'search',placeholder:'Name, NORAD, or COSPAR',
    'aria-label':'Find a satellite',autocomplete:'off',spellcheck:'false'});
  const total = h('span',{id:'sky-total'});
  const country = h('select',{id:'sky-country','aria-label':'Owner country or organization'});
  const sector = h('select',{id:'sky-sector','aria-label':'Owner sector'},
    h('option',{value:''},'All sectors'),
    Object.entries(sectors).map(([key,title]) => h('option',{value:key},title)),
    h('option',{value:'!'},'ID conflict'),
    h('option',{value:'?'},'Unmatched'));
  const filters = h('div',{id:'sky-filters',hidden:true},country,sector);
  const owners = new Map(), matches = new WeakMap(), conflicts = new WeakMap();
  let edition, indexed;
  function indexOwners(records) {
    if (indexed === records) return;
    indexed = records;
    if (!owners.size) {
      const states = JSON.parse($('#map').dataset.orbitStates || 'null');
      if (!states) return;
      edition = states.date;
      for (const [state,owner,flags,keys] of states.groups) {
        const info = {state,owner,flags};
        for (const key of keys) owners.set(key.slice(0,5),{piece:key.slice(5),info});
      }
    }
    const counts = new Map();
    for (const row of records) {
      const entry = owners.get(row.norad);
      if (!entry || !designator(pieceCode(row))) continue;
      if (pieceCode(row) !== entry.piece) {
        conflicts.set(row,designator(entry.piece));
        continue;
      }
      const info = entry.info;
      matches.set(row,info);
      counts.set(info.state,(counts.get(info.state) || 0)+1);
    }
    const current = country.value;
    country.replaceChildren(h('option',{value:''},'Country / group'),
      ...[...counts.keys()].sort().map(key => h('option',{value:key},key+' ('+counts.get(key)+')')));
    if (counts.has(current)) country.value = current;
    filters.hidden = !records.length;
  }
  const catalog = h('div',{id:'sky-catalog'});
  const empty = h('p',{id:'sky-empty'});
  const all = button('sky-all','Full catalog',toggleAll);
  pressed(all,false);
  const note = h('span',{id:'sky-load',role:'status'});
  const more = button('sky-more','Next page',() => pageBy(1));
  const less = button('sky-less','Previous page',() => pageBy(-1));
  const range = h('span');
  const pages = h('div',{id:'sky-pages'},less,range,more);
  const records = spaceRecords(readAsset,() => (full?.points ? full.records : rows).map(row => ({
    norad:Number(number(row)),piece:designator(pieceCode(row)),name:row.name,conflict:conflicts.has(row)
  })),item => {
    if (refs.open) refs.close();
    onlyPicks = onlyAbove = false;
    country.value = sector.value = '';
    query.value = String(item.norad);
    query.oninput();
    listing(false);
    const target = visible.find(p => Number(number(p.row)) === item.norad);
    if (target) choose(target.row.norad);
  });
  const drawer = h('aside',{id:'sky-drawer','aria-label':'Satellite catalog'},
    h('div',{class:'sv-row'},icon('catalog'),'Catalog',total,
      button('sky-dismiss','Close catalog',() => listing(false),icon('close'))),
    (hasActive || records) && h('div',{id:'sky-groups'},hasActive && all,note,records?.button),
    filters,h('label',{},icon('search'),query),empty,catalog,pages);
  const base = h('canvas',{'aria-hidden':'true'}), overlay = h('canvas',{'aria-hidden':'true'});
  const markers = h('div',{id:'sky-markers'});
  const message = h('div',{id:'sky-message',role:'status'});
  const pin = h('span',{id:'sky-observer'},icon('site'));
  const tag = h('span',{id:'sky-label'});
  const map = h('div',{id:'sky-map',tabindex:'0','aria-label':'Satellite ground tracks'},
    base,overlay,markers,tag,pin,message);
  const scale = h('div',{id:'sky-scale'},
    button('sky-plus','Zoom in',() => zoomBy(1.45),icon('plus')),
    button('sky-minus','Zoom out',() => zoomBy(1/1.45),icon('minus')),
    button('sky-reset','Reset view',reset,icon('reset')));
  const source = h('span',{id:'sky-source'});
  const name = h('h2',{id:'sky-name'}), id = h('span',{id:'sky-id'});
  const record = h('div',{id:'sky-record'});
  const refs = h('dialog',{id:'sky-references','aria-labelledby':'sky-title'});
  function showSources() {
    const row = selected?.row;
    if (!row) return;
    const code = number(row), piece = designator(pieceCode(row));
    const match = matches.get(row);
    refs.replaceChildren(
      h('div',{class:'sv-row'},h('h2',{id:'sky-title'},row.name),
        button('sky-done','Close sources',() => refs.close(),icon('close'))),
      h('div',{id:'sky-codes'},'NORAD '+code+(piece ? ' / COSPAR '+piece : '')),
      ...(records ? [records.forObject(Number(code),piece)] : []),
      ...(edition ? [
        h('h3',{},'GCAT / '+edition),
        match ? h('dl',{},
          h('dt',{},'Owner / operator'),h('dd',{},match.owner),
          h('dt',{},'Country / group'),h('dd',{},match.state),
          h('dt',{},'Sector'),h('dd',{},[...match.flags].map(k => sectors[k] || 'Unknown').join(' + '))) :
          h('span',{},conflicts.has(row) ? 'ID conflict / GCAT '+conflicts.get(row) : 'No matching record'),
        h('div',{id:'sky-credit'},reference('GCAT data / J. McDowell',gcat),
          reference('CC BY 4.0','https://creativecommons.org/licenses/by/4.0/'))
      ] : []),
      h('h3',{},'Catalogs'),
      catalogLink(row),
      reference('Heavens-Above / '+code,'https://www.heavens-above.com/SatInfo.aspx?satid='+code),
      reference('UN space object index','https://www.unoosa.org/unoosa/en/osoindex/search/search-objects.html'),
      h('h3',{},'Independent observations'),
      reference(piece ? 'Search SatTrackCam for '+piece : 'SatTrackCam','https://sattrackcam.blogspot.com/'+(piece ? 'search?q='+piece : '')),
      reference('SeeSat-L archive','https://www.satobs.org/seesat/index.html'),
      reference('Observation methods','https://www.langbroek.org/satobs.html'));
    refs.showModal();
  }
  const sources = button('sky-sources','Sources',showSources);
  const follow = button('sky-follow','Follow',() => {following = !following;draw();});
  const height = h('b'), position = h('b'), period = h('b'), next = h('b');
  viewer.addEventListener('cheyenne-prediction',({detail}) => {
    const row = (full?.records || rows).find(r => String(r.norad)===detail.id);
    const state = row && orbitState(row);
    if (!state || !detail.observer) return;
    const windows = viewingWindows(state,detail.observer,detail.time);
    detail.available = !!windows;
    detail.pass = windows?.[0]?.first.ms;
  });
  function plan() {
    if (!selected) return;
    const windows = viewingWindows(selected.state,observer,now);
    refs.replaceChildren(
      h('div',{class:'sv-row'},h('h2',{id:'sky-title'},selected.row.name),
        button('sky-done','Close pass planner',() => refs.close(),icon('close'))),
      h('div',{},coordinates(observer)),
      h('h3',{},'Sunlit passes / Next 24 h'),
      h('p',{},'Elevation 10\u00b0 or more / Sun at or below -6\u00b0'),
      h('p',{},source.textContent));
    if (!windows?.length) refs.append(h('p',{},windows ? 'No matching pass' : 'No prediction'));
    for (const {first,high,last} of windows || []) {
      const table = h('dl');
      for (const [label,p] of [['Start',first],['Peak',high],['End',last]]) {
        table.append(h('dt',{},label+' '+clock(p.ms)),h('dd',{},p.direction+' / '+round(p.elevation)+'\u00b0'));
      }
      refs.append(h('h3',{},date(first.ms)+(date(last.ms)!==date(first.ms) ? ' to '+date(last.ms) : '')+' UTC'),table);
    }
    viewer.dispatchEvent(new CustomEvent('cheyenne-plan',{detail:{box:refs,row:selected.row}}));
    refs.showModal();
    refs.scrollTop = 0;
  }
  const planner = button('sky-plan','Plan a sunlit pass',plan,h('span',{},'Passes / UTC'),next);
  const value = (label,field) => h('div',{},h('span',{},label),field);
  const data = h('section',{id:'sky-data'},
    h('div',{class:'sv-row'},icon('satellite'),record,sources,follow),
    h('div',{id:'sky-values'},value('Altitude',height),value('Predicted position',position),
      value('Period',period),planner));
  const place = h('span',{id:'sky-coordinates'});
  viewer.append(
    h('header',{},close,h('h1',{},icon('iris'),'Satellites'),time,browse),
    h('main',{},h('div',{id:'sky-tools'},h('label',{},site),locateButton,horizon,globe),
      h('div',{id:'sky-screen'},map,group.size > 0 && filter,scale,h('div',{id:'sky-key'},
        h('span',{},'Past 30 min'),h('span',{},'Next 90 min')),place),data),
    drawer,refs,records?.dialog,h('footer',{},source,h('span',{},'Natural Earth')));
  document.body.append(viewer);

  let rows = [], visible = [], selected, terrainData, land, now, frame, interval, previous;
  let observer, custom, center, projected, prediction, background, width, heightPx;
  let zoom = 1, flat = false, following = false, onlyAbove = false, placing = false;
  const pointers = new Map(), pins = new Map(), entries = new Map();
  const resize = new ResizeObserver(schedule);
  let page = 0, full, controller, scanning, screen = [];
  const pageSize = 80;
  function pageBy(n) {
    page += n;
    catalog.scrollTop = 0;
    catalogRows();
  }
  function stopAll() {
    controller?.abort();
    full = controller = scanning = null;
    screen = [];
    page = 0;
    pressed(all,false);
    note.textContent = '';
  }
  function toggleAll() {
    query.value = '';
    page = 0;
    if (controller) {
      stopAll();
      update();
      return;
    }
    loadActive();
  }
  async function loadActive() {
    if (full) full.due = Infinity;
    const request = controller = new AbortController();
    const timeout = setTimeout(() => request.abort(),45000);
    note.textContent = 'Loading...';
    pressed(all,true);
    try {
      const records = markGroup(await activeRows(request.signal));
      if (request !== controller) return;
      scanning = null;
      const due = Math.max(Date.now()+15*minute,Math.min(records[0].fetched*1000,Date.now())+182*minute);
      full = {...full,records,stamp:0,due,failed:false};
      update();
    } catch (e) {
      if (request !== controller) return;
      if (full && e.status!==401 && e.status!==403) {
        full.due = Date.now()+15*minute;
        full.failed = true;
        note.textContent = 'Update failed';
      } else {
        stopAll();
        note.textContent = 'Catalog unavailable';
      }
      update();
    } finally {
      clearTimeout(timeout);
    }
  }
  function scan() {
    if (scanning || (full.points && now-full.stamp<10000 && full.site===observer)) return;
    const token = scanning = {}, stamp = now, site = observer, points = [], missing = [];
    const records = full.records;
    let offset = 0, above = 0;
    if (!full.points) note.textContent = 'Calculating...';
    function batch() {
      if (scanning !== token || !viewer.open || document.hidden) {
        if (scanning === token) scanning = null;
        return;
      }
      const part = records.slice(offset,offset+320);
      const hits = new Map(aboveHorizon(part,site,stamp).map(hit => [hit.row,hit]));
      above += hits.size;
      for (const row of part) {
        const hit = hits.get(row), state = orbitState(row), p = hit || state?.(stamp);
        if (p) points.push({row,hit,state,xy:p.xy,height:p.height});
        else missing.push(row);
      }
      offset += part.length;
      if (offset<records.length) {
        setTimeout(batch,0);
        return;
      }
      scanning = null;
      Object.assign(full,{stamp,site,points,missing,above});
      if (!full.failed) note.textContent = missing.length ? missing.length+' unavailable' : records.length+' objects';
      update();
    }
    setTimeout(batch,0);
  }
  function listing(on) {
    viewer.classList.toggle('show-list',on);
    if (on) query.focus({preventScroll:true});
    else if (getComputedStyle(browse).display !== 'none') browse.focus({preventScroll:true});
  }
  function locate() {
    center = observer.slice();
    following = false;
    zoom = 1;
  }
  function reset() {
    following = false;
    center = flat ? [0,0] : (selected?.xy || observer).slice();
    zoom = 1;
    draw();
  }
  function setSite(xy) {
    observer = [wrapLon(xy[0]),clamp(xy[1],90)];
    prediction = scanning = null;
    page = 0;
    if (full) full.points = null;
    locate();
    update();
  }
  site.onchange = () => setSite(site.value === '' ? getObserver() : site.value === 'point' ? custom : regions[Number(site.value)].center);
  country.onchange = sector.onchange = query.oninput = () => {
    page = 0;
    catalog.scrollTop = 0;
    update();
  };
  function choose(code) {
    const item = visible.find(item => String(item.row.norad) === code);
    if (!item) return;
    selected = item;
    following = true;
    listing(false);
    update();
  }
  function catalogRows() {
    const last = Math.max(0,Math.ceil(visible.length/pageSize)-1);
    page = Math.min(page,last);
    pages.hidden = !last;
    less.disabled = !page;
    more.disabled = page===last;
    range.textContent = (page+1)+' / '+(last+1);
    const section = visible.slice(page*pageSize,(page+1)*pageSize);
    const current = new Set(section.map(item => item.row));
    for (const [row,entry] of entries) if (!current.has(row)) {
      entry.remove();
      entries.delete(row);
    }
    let prev;
    for (const {row,hit} of section) {
      let entry = entries.get(row);
      if (!entry) {
        const code = String(row.norad);
        const info = matches.get(row);
        entry = h('button',{dataset:{norad:code},onclick:() => choose(code)},
          icon('satellite'),h('span',{},h('b',{},row.name),
            h('small',{},'NORAD '+number(row)+(info ? ' / '+info.state : conflicts.has(row) ? ' / ID conflict' : '')+
              (picks.has(row) ? ' / '+orbitLabel : ''))),h('em'));
        entry.classList.toggle('pick',picks.has(row));
        entries.set(row,entry);
      }
      entry.lastChild.textContent = hit ? round(hit.elevation)+'\u00b0' : '';
      pressed(entry,row === selected?.row);
      if ((prev ? prev.nextSibling : catalog.firstChild) !== entry) catalog.insertBefore(entry,prev ? prev.nextSibling : catalog.firstChild);
      prev = entry;
    }
    total.textContent = String(visible.length);
  }
  function telemetry() {
    data.hidden = !selected;
    if (!selected) {
      if (refs.open) refs.close();
      refs.replaceChildren();
      record.replaceChildren();
      delete record.dataset.id;
      name.textContent = id.textContent = source.textContent = tag.textContent = '';
      for (const field of [height,position,period,next]) field.textContent = '';
      prediction = null;
      return;
    }
    const {row,xy,state,hit} = selected;
    if (record.dataset.id !== row.norad) {
      const link = catalogLink(row);
      if (link) {
        link.title = link.textContent;
        link.replaceChildren(id,name);
        record.replaceChildren(link);
      } else record.replaceChildren(id,name);
      record.dataset.id = row.norad;
    }
    data.classList.toggle('pick',picks.has(row));
    tag.classList.toggle('pick',picks.has(row));
    const stale = full?.failed || now-row.fetched*1000>360*minute || abs(now-row.epoch*1000)>7*1440*minute;
    source.textContent = (stale ? 'Stale / ' : '')+(row.catalog ? 'CelesTrak GP' : 'TLE')+' / '+date(row.epoch*1000)+' '+clock(row.epoch*1000).slice(0,5)+' UTC';
    source.classList.toggle('old',stale);
    name.textContent = tag.textContent = row.name;
    id.textContent = 'NORAD '+number(row)+(spent(row) ? ' / Rocket body' : '')+(hit ? ' / '+round(hit.elevation)+'\u00b0 elevation' : '');
    height.textContent = round(selected.height)+' km';
    position.textContent = coordinates(xy);
    period.textContent = (1440/Number(row.l2.slice(52,63))).toFixed(1)+' min';
    if (prediction?.row !== row || now >= prediction.until) {
      const windows = passes(state,observer,now);
      prediction = {row,windows,until:now+minute};
    }
    const pass = prediction.windows?.[0];
    next.textContent = !prediction.windows ? '--' : !pass ? 'None in 24 h' : (pass.start<=now ? 'Now' : clock(pass.start).slice(0,5))+' / '+round(pass.elevation)+'\u00b0';
  }
  function update(incoming) {
    if (incoming) {
      if (regions.some(region => region.denied)) records?.clear();
      rows = markGroup(incoming);
      if (controller && regions.some(region => region.denied)) stopAll();
    }
    if (!viewer.open || document.hidden) return;
    now = Number(document.documentElement.dataset.replayTime)*1000 || Date.now();
    time.replaceChildren(h('span',{},date(now)+' '),clock(now)+' UTC');
    indexOwners(full?.points ? full.records : rows);
    const term = query.value.trim().toUpperCase();
    const placeFilter = country.value, role = sector.value;
    const match = row => {
      if (onlyPicks && !picks.has(row)) return false;
      const info = matches.get(row);
      if (placeFilter && info?.state !== placeFilter) return false;
      const flags = info?.flags || (conflicts.has(row) ? '!' : '?');
      if (role && !flags.includes(role)) return false;
      return !term || [row.name,String(row.norad),number(row),designator(pieceCode(row)),info?.owner]
        .some(t => t?.toUpperCase().includes(term));
    };
    const filtered = term || onlyPicks || placeFilter || role;
    if (full && now>=full.due) loadActive();
    if (full) scan();
    let above;
    if (full?.points) {
      above = full.above;
      visible = full.points.filter(item => (!onlyAbove || item.hit) && match(item.row));
    } else {
      const available = rows;
      const hits = new Map(aboveHorizon(available,observer,now).map(hit => [hit.row,hit]));
      above = hits.size;
      visible = [];
      for (const row of available) {
        const hit = hits.get(row);
        if ((onlyAbove && !hit) || !match(row)) continue;
        const state = orbitState(row);
        const point = hit || state?.(now);
        if (point) visible.push({row,hit,state,xy:point.xy,height:point.height});
      }
    }
    const old = selected?.row;
    selected = visible.find(item => item.row.norad === old?.norad) ||
      visible.find(item => number(item.row) === '25544') || visible[0];
    if (refs.open && old?.norad !== selected?.row.norad) refs.close();
    if (selected && !onlyAbove && (!old || old.norad !== selected.row.norad)) center = selected.xy.slice();
    if (full?.points && selected) {
      const current = selected.state(now);
      if (current) selected = {...selected,xy:current.xy,height:current.height};
      else selected = null;
    }
    if (!selected) following = false;
    const available = full?.records || rows;
    if (group.size) {
      pressed(filter,onlyPicks);
      filter.lastChild.textContent = available.filter(row => picks.has(row)).length;
    }
    const unavailable = term && !visible.length && full?.missing?.find(match);
    const messageText = full && !full.points ? 'Calculating...' : unavailable ? 'Position unavailable' : !available.length ? 'No orbit data' : !available.some(row => abs(now-row.epoch*1000)<=30*1440*minute) ?
      'Orbit data expired' : term || placeFilter || role ? 'No matches' : onlyAbove ? 'None above the horizon' : onlyPicks ? 'No group positions' : 'No positions';
    message.hidden = !!visible.length;
    empty.hidden = message.hidden;
    empty.textContent = message.textContent = visible.length ? '' : messageText;
    if (unavailable) {
      const link = catalogLink(unavailable);
      if (link) empty.append(link);
    }
    pressed(horizon,onlyAbove);
    horizon.textContent = 'Above horizon '+(filtered ? visible.filter(item => item.hit).length : above);
    catalogRows();
    telemetry();
    draw();
  }
  function schedule() {
    if (viewer.open && !frame) frame = requestAnimationFrame(() => {frame = null;draw();});
  }
  function draw() {
    if (!viewer.open || document.hidden) return;
    const w=map.clientWidth, ht=map.clientHeight;
    if (!w || !ht) return;
    const ratio = Math.min(2,window.devicePixelRatio || 1);
    if (width!==w || heightPx!==ht) {
      width=w;
      heightPx=ht;
      for (const canvas of [base,overlay]) {
        canvas.width = round(w*ratio);
        canvas.height = round(ht*ratio);
        canvas.getContext('2d').scale(ratio,ratio);
      }
      background = '';
    }
    if (following && selected) center = selected.xy.slice();
    pressed(follow,following);
    if (follow.dataset.mode !== String(following)) {
      follow.dataset.mode = String(following);
      follow.replaceChildren(icon('focus'),following ? 'Following' : 'Follow');
    }
    const p = projected = projection(w,ht,center,zoom,flat);
    const day = document.documentElement.hasAttribute('data-day');
    const key = [day,flat,zoom,...center,Math.floor(now/minute)].join('/');
    if (key !== background) {
      if (!terrainData && land) terrainData = terrain(land);
      paintEarth(base.getContext('2d'),p,terrainData || {dots:[],coasts:[]},now,day);
      background = key;
    }
    const ctx = overlay.getContext('2d');
    ctx.clearRect(0,0,w,ht);
    screen = [];
    const dense = visible.length>400;
    if (dense) {
      ctx.fillStyle = day ? '#0d354a99' : '#d9fbff99';
      const size = zoom>2 ? 2.8 : 1.45;
      for (const {row,xy} of visible) {
        if (row===selected?.row || primary(row)) continue;
        const pt = p.project(xy);
        if (!pt || pt[0]<0 || pt[0]>w || pt[1]<0 || pt[1]>ht) continue;
        ctx.fillRect(pt[0]-size/2,pt[1]-size/2,size,size);
        screen.push([pt[0],pt[1],row.norad]);
      }
    }
    if (selected) track(ctx,p,selected.state,now);
    const move = (el,xy) => {
      const pt = p.project(xy);
      el.hidden = !pt || pt[0]<0 || pt[0]>w || pt[1]<0 || pt[1]>ht;
      if (!el.hidden) el.style.transform = 'translate('+pt[0]+'px,'+pt[1]+'px)';
    };
    move(pin,observer);
    place.textContent = coordinates(observer);
    const keep = new Set();
    const labels = [];
    if (selected) {
      const pt = p.project(selected.xy);
      if (pt) labels.push(pt);
    }
    ctx.font = '500 11px "IBM Plex Mono", monospace';
    ctx.fillStyle = '#ffd36e';
    ctx.strokeStyle = '#090e19';
    ctx.lineWidth = 3;
    tag.hidden = true;
    for (const item of visible) {
      const {row} = item;
      if (dense && row!==selected?.row && !primary(row)) continue;
      const xy = row===selected?.row ? selected.xy : item.xy;
      const code = String(row.norad);
      let mark = pins.get(code);
      if (!mark) {
        mark = h('button',{dataset:{norad:code},onclick:() => choose(code)});
        mark.classList.toggle('pick',picks.has(row));
        mark.classList.toggle('mission',featured(row));
        mark.classList.toggle('body',spent(row));
        markers.append(mark);
        pins.set(code,mark);
      }
      const label = row.name+(picks.has(row) ? ' / '+orbitLabel : '');
      if (mark.title !== label) {
        mark.title = label;
        mark.setAttribute('aria-label',label);
      }
      keep.add(code);
      move(mark,xy);
      const active = row === selected?.row;
      if (mark.getAttribute('aria-pressed') !== String(active)) {
        pressed(mark,active);
        mark.replaceChildren(...(active ? [icon('satellite')] : []));
      }
      if (!active && !mark.hidden && primary(row)) {
        const [x,y] = p.project(xy);
        const title = row.name.replace('SENTINEL-','S').replace('LANDSAT ','L').split(' ')[0];
        if (x<w-58 && y>24 && y<ht-40 && !labels.some(([a,b]) => abs(x-a)<96 && abs(y-b)<28)) {
          ctx.fillStyle = picks.has(row) ? '#ff938c' : '#ffd36e';
          ctx.strokeText(title,x+8,y-7);
          ctx.fillText(title,x+8,y-7);
          labels.push([x,y]);
        }
      }
      if (active && !mark.hidden) {
        move(tag,xy);
        tag.classList.toggle('left',p.project(xy)[0]>w*0.58);
      }
    }
    for (const [code,mark] of pins) if (!keep.has(code)) {
      mark.remove();
      pins.delete(code);
    }
  }
  function zoomBy(factor) {
    zoom = Math.min(7,Math.max(1,zoom*factor));
    schedule();
  }
  let drag, moved;
  const distance = () => {
    const [a,b] = pointers.values();
    return b ? Math.max(1,Math.hypot(a.clientX-b.clientX,a.clientY-b.clientY)) : 1;
  };
  function anchor() {
    drag = {center,zoom,distance:distance(),first:pointers.values().next().value};
  }
  map.onpointerdown = e => {
    if (!pointers.size) moved = false;
    pointers.set(e.pointerId,e);
    if (pointers.size>1) moved = true;
    anchor();
  };
  map.onpointermove = e => {
    if (!pointers.has(e.pointerId)) return;
    pointers.set(e.pointerId,e);
    const dx=e.clientX-drag.first.clientX, dy=e.clientY-drag.first.clientY;
    if (!moved && Math.hypot(dx,dy)<5) return;
    moved = true;
    map.setPointerCapture(e.pointerId);
    following = false;
    if (pointers.size>1) {
      zoom = Math.min(7,Math.max(1,drag.zoom*distance()/drag.distance));
    } else {
      const k = flat ? projected.scale : projected.r*rad;
      center = [wrapLon(drag.center[0]-dx/k),clamp(drag.center[1]+dy/k,90)];
    }
    schedule();
  };
  function release(e) {
    pointers.delete(e.pointerId);
    if (pointers.size) anchor();
  }
  map.onpointercancel = map.onpointerup = release;
  map.onpointerleave = e => {if (!map.hasPointerCapture(e.pointerId)) release(e);};
  map.addEventListener('click',e => {
    if (e.detail && moved) {
      e.stopPropagation();
      return;
    }
    const box = map.getBoundingClientRect();
    if (!placing) {
      if (e.target.closest('button')) return;
      let closest, best = 144;
      for (const [x,y,code] of screen) {
        const d = (e.clientX-box.left-x)**2+(e.clientY-box.top-y)**2;
        if (d<best) {closest=code;best=d;}
      }
      if (closest) choose(closest);
      return;
    }
    e.stopPropagation();
    const point = projected.invert(e.clientX-box.left,e.clientY-box.top);
    if (!point) return;
    if (!site.querySelector('[value=point]')) site.add(new Option('Map point','point'));
    custom = point;
    site.value = 'point';
    locateButton.click();
    setSite(point);
  },true);
  map.onkeydown = e => {
    const step = 10/zoom;
    const change = {ArrowUp:[0,step],ArrowDown:[0,-step],ArrowLeft:[-step,0],ArrowRight:[step,0]}[e.key];
    if (!change) return;
    e.preventDefault();
    following = false;
    center = [wrapLon(center[0]+change[0]),clamp(center[1]+change[1],90)];
    schedule();
  };
  map.onwheel = e => {e.preventDefault();zoomBy(e.deltaY<0 ? 1.15 : 1/1.15);};
  window.addEventListener('cheyenne-theme',draw);
  function open() {
    if (viewer.open) return;
    previous = location.hash === '#satellites' ? '' : location.hash;
    if (location.hash !== '#satellites') history.replaceState(null,'','#satellites');
    site.value = '';
    site.querySelector('[value=point]')?.remove();
    country.value = sector.value = query.value = '';
    viewer.classList.remove('show-list');
    onlyPicks = onlyAbove = following = flat = false;
    if (placing) locateButton.click();
    globe.textContent = 'Flat map';
    globe.setAttribute('aria-label','Flat map');
    viewer.showModal();
    map.focus({preventScroll:true});
    setSite(getObserver());
    resize.observe(map);
    interval = setInterval(() => update(),1000);
  }
  viewer.onclose = () => {
    records?.clear();
    clearInterval(interval);
    stopAll();
    resize.disconnect();
    pointers.clear();
    pins.clear();
    entries.clear();
    indexed = null;
    country.replaceChildren();
    total.textContent = query.value = empty.textContent = '';
    markers.replaceChildren();
    catalog.replaceChildren();
    visible = [];
    selected = null;
    telemetry();
    if (location.hash === '#satellites') history.replaceState(null,'',previous || location.pathname+location.search);
  };
  window.addEventListener('hashchange',() => {
    if (location.hash === '#satellites') open();
    else if (viewer.open) viewer.close();
  });
  document.addEventListener('visibilitychange',() => {if (!document.hidden) update();});
  if (location.hash === '#satellites') open();
  function find(code) {
    open();
    query.value = String(code);
    query.oninput();
    choose(String(code));
    if (!selected || String(selected.row.norad) !== String(code)) listing(true);
  }
  return {find,update,land(data) {land=data; terrainData=null; background=''; schedule();}};
}
