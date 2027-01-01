export function comparisonSample(data,time) {
  const craft = new Map(), values = new Map();
  const sources = new Map(data.sources.map(s => [s.id,s]));
  for (const row of data.events) {
    if (!Number.isFinite(row.time) || row.time > time) continue;
    if (['morning_outage_mw','reachability_change'].includes(row.metric) && Number.isFinite(row.value)) {
      if (!(values.get(row.metric)?.time >= row.time)) values.set(row.metric,row);
    }
    if (row.metric !== 'transport' || row.ground || row.last_seen || row.stale ||
        !['aviation','maritime'].includes(row.category) || row.geometry?.type !== 'Point') continue;
    const feed = sources.get(row.source);
    if (!feed || feed.error || !feed.success || (feed.max_age && time-row.time > feed.max_age) ||
        time-feed.success > (feed.max_age || feed.interval*2+120)) continue;
    const id = (/^(ICAO [0-9A-F]{6}|MMSI \d{9})$/.test(row.identity) && row.identity) || row.id;
    if (!(craft.get(id)?.time >= row.time)) craft.set(id,row);
  }
  const points = [...craft.values()];
  const items = [];
  for (const [kind,label] of [['aviation','Aircraft'],['maritime','Ships']]) {
    const feeds = data.sources.filter(s => s.category === kind);
    const count = points.filter(r => r.category === kind).length;
    const ok = feeds.some(s => s.success && !s.error && time-s.success <= (s.max_age || s.interval*2 + 120));
    items.push([label,count || (ok ? 0 : '--')]);
  }
  for (const [metric,label,unit] of [['morning_outage_mw','Power cut',' MW'],['reachability_change','Internet','%']]) {
    const row = values.get(metric);
    if (row) items.push([label,row.value+unit]);
  }
  return {points,items:new Map(items)};
}

function mapOverlay(ctx) {
  let owner, draw, observer;
  const canvas = ctx.node('canvas');
  canvas.setAttribute('aria-hidden','true');
  canvas.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;pointer-events:none;z-index:2';
  ctx.style('#map.atlas-history :is(.vehicle,.track-overview),#map.moving.atlas-history>canvas{visibility:hidden}');
  function remove() {
    observer?.disconnect();
    canvas.remove();
    ctx.host.classList.remove('atlas-history');
    owner = draw = null;
  }
  function render() {
    if (!owner) return;
    if (!owner.isConnected) return remove();
    const map = ctx.map();
    if (!map) return;
    const width = canvas.width = ctx.host.clientWidth, height = canvas.height = ctx.host.clientHeight;
    if (!width || !height) return;
    draw(canvas.getContext('2d'),map,width,height);
  }
  ctx.onDraw(render);
  return (panel,fn) => {
    remove();
    if (!panel.isConnected || !fn) return;
    owner = panel;
    draw = fn;
    ctx.host.append(canvas);
    ctx.host.classList.add('atlas-history');
    observer = new MutationObserver(() => {if (!panel.isConnected) remove();});
    observer.observe(document.getElementById('atlas-panel'),{childList:true,subtree:true});
    render();
  };
}

function drawSplit(g,map,w,h,pair,split) {
  const x = Math.round(w*split);
  for (const [i,{points}] of pair.entries()) {
    g.save();
    g.beginPath();
    g.rect(i ? x : 0,0,i ? w-x : x,h);
    g.clip();
    for (const row of points) {
      const p = map.project(row.geometry.coordinates);
      if (!p || !p.every(Number.isFinite) || p[0] < 0 || p[0] > w || p[1] < 0 || p[1] > h) continue;
      const [a,b] = p;
      const air = row.category === 'aviation';
      g.beginPath();
      if (air) {g.moveTo(a,b-4);g.lineTo(a+4,b+3);g.lineTo(a-4,b+3);g.closePath();}
      else g.rect(a-3,b-3,6,6);
      g.fillStyle = air ? '#ade1ff' : '#56e1c4';
      g.strokeStyle = '#0a2539';
      g.fill();
      g.stroke();
    }
    g.restore();
  }
  g.fillStyle = '#081926';
  g.fillRect(x-2,0,4,h);
  g.fillStyle = '#e2fffd';
  g.fillRect(x-1,0,2,h);
}

export function compareMap(ctx) {
  const {node,archive} = ctx;
  archive.overlay = mapOverlay(ctx);
  ctx.style(`
    .atlas-scenes{position:relative;display:grid;min-height:0}
    .atlas-scenes img{grid-area:1/1;width:100%;height:auto;max-height:22dvh;object-fit:contain}
    .atlas-scenes img:nth-of-type(2){clip-path:inset(0 calc(100% - var(--swipe)) 0 0)}
    #atlas-panel .atlas-summary{display:grid;grid-template-columns:1fr auto 1fr;gap:4px 12px;font:12px var(--mono)}
    .atlas-summary>*:nth-child(3n+1){text-align:right}
    .atlas-summary>*:nth-child(3n+2){text-align:center;color:var(--ink-dim)}
  `);
  ctx.tool('Compare dates',() => {
    const panel = ctx.panel('Compare dates');
    archive.regionPicker(panel,(region,body) => {
      const rows = archive.samples(region);
      const current = region.latest?.generated;
      if (Number.isFinite(current) && current > (rows.at(-1)?.time || 0)) rows.push({time:current,live:true});
      const images = (region.data.products || []).filter(r => r.kind === 'visual').map(r => Date.parse(r.time)/1000);
      if (rows.length < 2 && images.length > 1) rows.splice(0,rows.length,...images.sort((a,b) => a-b).map(time => ({time,image:true})));
      if (rows.length < 2) return body.append(node('p','Two samples required'));
      if (ctx.world && region.data.region.bbox) ctx.map()?.fit(region.data.region.bbox);
      const before = node('select'), after = node('select'), range = node('input'), summary = node('div');
      for (const select of [before,after]) {
        select.setAttribute('aria-label',select === before ? 'Earlier sample' : 'Later sample');
        for (const row of rows) select.add(new Option(archive.stamp(row.time)));
      }
      before.selectedIndex = Math.max(0,rows.length-25);
      after.selectedIndex = rows.length-1;
      range.type = 'range';
      range.value = '50';
      range.setAttribute('aria-label','Comparison divider');
      const dates = node('div',null,'atlas-row'), scene = node('div',null,'atlas-scenes');
      dates.append(before,after);
      body.append(dates,range,scene,summary);
      let ticket = 0;
      range.oninput = () => {scene.style.setProperty('--swipe',range.value+'%');ctx.draw();};
      range.oninput();
      async function change() {
        const id = ++ticket;
        archive.overlay(body,null);
        if (after.selectedIndex < 1) after.selectedIndex = 1;
        if (before.selectedIndex >= after.selectedIndex) before.selectedIndex = after.selectedIndex-1;
        for (const el of before.options) el.disabled = el.index >= after.selectedIndex;
        after.options[0].disabled = true;
        const chosen = [rows[before.selectedIndex],rows[after.selectedIndex]];
        const photos = chosen.map(row => archive.scene(region,row.time));
        const active = () => id === ticket && body.isConnected;
        scene.replaceChildren();
        summary.replaceChildren(node('small','Loading...'));
        if (photos.every(Boolean) && photos[0].url !== photos[1].url &&
            JSON.stringify(photos[0].bbox) === JSON.stringify(photos[1].bbox)) {
          for (const photo of photos.slice().reverse()) {
            const img = node('img');
            img.alt = photo.source+' / '+photo.time;
            img.onerror = () => {if (active()) scene.replaceChildren(node('small','No image'));};
            img.src = photo.url;
            scene.append(img);
          }
          scene.append(node('small',photos.map(p => p.time.slice(0,10)+' '+p.source).join(' / ')));
        }
        if (chosen[0].image) return summary.replaceChildren();
        const results = await Promise.all(chosen.map(async row => {
          const data = row.live ? region.data : await archive.load(region,row);
          return comparisonSample(data,row.time);
        })).catch(() => null);
        if (!active()) return;
        if (!results) return summary.replaceChildren(node('small','Sample unavailable'));
        const grid = node('div',null,'atlas-summary');
        const [left,right] = results.map(r => r.items);
        for (const name of new Set([...left.keys(),...right.keys()])) {
          grid.append(node('b',left.get(name) ?? '--'),node('span',name),node('b',right.get(name) ?? '--'));
        }
        summary.replaceChildren(grid,node('small','Triangle = aircraft / Square = ship'));
        archive.overlay(body,(g,map,w,h) => drawSplit(g,map,w,h,results,+range.value/100));
      }
      before.onchange = after.onchange = change;
      change();
    });
  });
}
