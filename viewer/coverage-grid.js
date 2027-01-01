function searched(row,[lon,lat]) {
  const rad = Math.PI/180;
  return row.boxes?.some(([w,s,e,n]) => s <= lat && lat <= n &&
    (w <= e ? w <= lon && lon <= e : lon >= w || lon <= e)) ||
    row.circles?.some(([y,x,nm]) =>
      Math.sin((lat-y)*rad/2)**2 + Math.cos(lat*rad)*Math.cos(y*rad)*Math.sin((lon-x)*rad/2)**2 <=
      Math.sin(nm/6880.13)**2);
}

export function coverageState(point,checks) {
  let state = 'Unknown', newest = 0;
  for (const row of checks) {
    if (row.time < newest || !searched(row,point)) continue;
    newest = row.time;
    state = ({ok:'Searched',empty:'Searched',failed:'Failed',idle:'Old',partial:'Partial'})[row.status] || 'Unknown';
  }
  return state;
}

export function viewData(ctx,kind,source) {
  const checks = [], positions = new Map(), feeds = new Map();
  for (const r of ctx.regions()) {
    if (r.denied) continue;
    const data = ctx.replayTime() ? r.current : r.data;
    if (!data) continue;
    const now = ctx.replayTime() && data.received || ctx.time();
    const byId = new Map();
    for (const feed of data.sources || []) {
      if (feed.category !== kind || (source && feed.id !== source)) continue;
      byId.set(feed.id,feed);
      const old = feeds.get(feed.id);
      if (!old || feed.success > old.success) feeds.set(feed.id,feed);
    }
    for (const row of data.coverage || []) {
      if (byId.has(row.source) && row.time && row.time <= now) checks.push(row);
    }
    for (const row of data.events || []) {
      if (row.category !== kind || row.metric !== 'transport' || row.ground || row.last_seen ||
          row.time > now || row.geometry?.type !== 'Point' || !ctx.valid(row.geometry.coordinates)) continue;
      const feed = byId.get(row.source) || (row.feeds?.includes(source) && byId.get(source));
      if (!feed) continue;
      const id = (/^(ICAO [0-9A-F]{6}|MMSI \d{9})$/.test(row.identity) && row.identity) || row.id;
      const age = feed.max_age || feed.interval*2 + 120;
      const stale = row.stale || feed.error || !feed.success || now-feed.success > age || now-row.time > age;
      const previous = positions.get(id);
      if (!previous || previous.time < row.time) positions.set(id,{xy:row.geometry.coordinates,time:row.time,stale});
    }
  }
  return {checks,positions,feeds};
}

export function coverageGrid(ctx) {
  const {host,node,button} = ctx;
  let kind = 'aviation', source = '', enabled = false, details;
  const canvas = node('canvas');
  canvas.setAttribute('aria-hidden','true');
  canvas.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;pointer-events:none;z-index:1';
  function draw() {
    const map = ctx.map();
    if (!enabled || !map?.unproject) return;
    const w = canvas.width = host.clientWidth, h = canvas.height = host.clientHeight;
    if (!w || !h) return;
    const g = canvas.getContext('2d');
    const size = Math.max(32,Math.ceil(Math.sqrt(w*h/900)));
    const {checks,positions,feeds} = viewData(ctx,kind,source);
    const cells = new Map();
    let fresh = 0, old = 0;
    const key = (x,y) => Math.floor(x/size) + ':' + Math.floor(y/size);
    for (const {xy,stale} of positions.values()) {
      const p = map.project(xy);
      if (!p || !p.every(Number.isFinite) || p[0] < 0 || p[1] < 0 || p[0] >= w || p[1] >= h) continue;
      const id = key(...p), cell = cells.get(id) || {fresh:0,old:0};
      if (stale) {cell.old++;old++;}
      else {cell.fresh++;fresh++;}
      cells.set(id,cell);
    }
    const colors = {Current:'#18a68e',Old:'#ce812a',Searched:'#3884ad',Failed:'#b33a5c',Partial:'#986cbc'};
    for (let x=0;x<w;x+=size) for (let y=0;y<h;y+=size) {
      const cell = cells.get(key(x,y));
      const center = [x+size/2,y+size/2];
      const p = map.unproject(center);
      if (!cell && (!p || !p.every(Number.isFinite) || Math.abs(p[1]) > 90)) continue;
      const q = p && map.project(p);
      if (!cell && (!q || Math.hypot(q[0]-center[0],q[1]-center[1]) > 2)) continue;
      const state = cell ? (cell.fresh ? 'Current' : 'Old') : coverageState(p,checks);
      if (state === 'Unknown') continue;
      g.fillStyle = colors[state];
      g.globalAlpha = cell ? Math.min(.72,.3 + .08*Math.log2(cell.fresh+cell.old)) : .18;
      g.fillRect(x+1,y+1,size-2,size-2);
      g.globalAlpha = .9;
      if (state === 'Current') g.fillRect(x+3,y+3,6,6);
      else if (state === 'Searched') g.fillRect(x+size/2,y+size/2,2,2);
      else {
        g.strokeStyle = colors[state];
        g.beginPath();
        g.moveTo(x+2,y+size-2);
        g.lineTo(x+size-2,y+2);
        if (state === 'Failed') {g.moveTo(x+2,y+2);g.lineTo(x+size-2,y+size-2);}
        g.stroke();
      }
    }
    if (details?.isConnected) {
      details.replaceChildren(node('strong',fresh+' current / '+old+' old in view'),
        node('small','Square = current, dot = searched, stripe = old or partial, X = failed, blank = unknown'));
      for (const feed of feeds.values()) {
        const last = feed.success ? ctx.archive.stamp(feed.success) : 'No reports';
        details.append(node('small',feed.name+' / '+last+(feed.error ? ' / '+feed.error : '')));
      }
    }
  }
  ctx.onDraw(draw);
  ctx.onUpdate(draw);
  ctx.tool('Observation coverage',() => {
    const panel = ctx.panel('Observation coverage');
    const transport = node('select'), provider = node('select');
    transport.setAttribute('aria-label','Traffic type');
    provider.setAttribute('aria-label','Report source');
    transport.add(new Option('Aircraft','aviation'));
    transport.add(new Option('Ships','maritime'));
    transport.value = kind;
    details = node('div',null,'atlas-stack');
    function sources() {
      provider.replaceChildren(new Option('All sources',''));
      for (const feed of viewData(ctx,kind,'').feeds.values()) provider.add(new Option(feed.name,feed.id));
      provider.value = source;
      if (provider.selectedIndex < 0) source = provider.value = '';
    }
    function show(on) {
      enabled = on;
      toggle.textContent = on ? 'Hide coverage' : 'Show coverage';
      toggle.setAttribute('aria-pressed',String(enabled));
      if (on) {host.append(canvas);draw();}
      else {canvas.remove();details.replaceChildren();}
    }
    const toggle = button('',() => show(!enabled));
    transport.onchange = () => {kind = transport.value;source = '';sources();show(true);};
    provider.onchange = () => {source = provider.value;show(true);};
    panel.append(transport,provider,toggle,details);
    sources();
    show(true);
  });
}
