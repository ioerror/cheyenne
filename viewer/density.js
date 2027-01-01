export function trafficCells(data,kind,time) {
  const sources = new Set(data.sources.filter(s => s.category === kind && s.success && !s.error &&
    time >= s.success && time-s.success <= (s.max_age || 2*s.interval + 120)).map(s => s.id));
  if (!sources.size) return;
  const cells = new Map(), visited = new Map();
  function add(id,point) {
    if (!Array.isArray(point)) return;
    const [stamp,x,y] = point;
    if (![stamp,x,y].every(Number.isFinite) || stamp > time || time-stamp >= 3600 ||
        Math.abs(y) > 90 || Math.abs(x) > 180) return;
    const lat = Math.min(1799,Math.floor((y+90)*10));
    const middle = (lat+.5)/10-90;
    const columns = Math.max(1,Math.round(3600*Math.cos(middle*Math.PI/180)));
    const lon = Math.min(columns-1,Math.floor((x+180)*columns/360));
    const key = lat*3600+lon;
    let seen = visited.get(key);
    if (!seen) {
      seen = new Set();
      visited.set(key,seen);
      cells.set(key,{xy:[(lon+.5)*360/columns-180,middle],count:0});
    }
    if (!seen.has(id)) {
      seen.add(id);
      cells.get(key).count++;
    }
  }
  for (const row of data.events) {
    if (row.metric !== 'transport' || row.ground || row.last_seen || row.category !== kind ||
        !sources.has(row.source) || row.geometry?.type !== 'Point') continue;
    const id = /^(ICAO [0-9A-F]{6}|MMSI \d{9})$/.test(row.identity) ? row.identity : row.id;
    add(id,[row.time,...row.geometry.coordinates]);
    if (Array.isArray(row.track)) for (const point of row.track) add(id,point);
  }
  const checks = (data.coverage || []).filter(r => r.category === kind && sources.has(r.source));
  const signature = checks.length && checks.every(r => ['ok','empty'].includes(r.status)) ?
    JSON.stringify(checks.map(r => [r.source,r.boxes || r.circles]).sort()) : null;
  return {cells,signature};
}

export function aggregateCells(hours,end,duration,compare) {
  const values = new Map();
  let matched = 0;
  function apply(row,factor) {
    for (const [id,{xy,count}] of row.cells) {
      const current = values.get(id) || {xy,value:0};
      current.value += count*factor;
      values.set(id,current);
    }
  }
  for (let hour=end;hour>end-duration;hour--) {
    const current = hours.get(hour);
    if (!current) continue;
    if (compare) {
      if (!current.signature) continue;
      const previous = [hours.get(hour-24),hours.get(hour-48)].filter(h => h?.signature === current.signature);
      if (!previous.length) continue;
      for (const row of previous) apply(row,-1/previous.length);
    }
    apply(current,1);
    matched++;
  }
  let peak = 0;
  for (const cell of values.values()) {
    cell.value /= matched;
    peak = Math.max(peak,Math.abs(cell.value));
  }
  return {values,matched,peak};
}

function drawDensity(g,map,w,h,{values,peak}) {
  if (!peak) return;
  for (const {xy,value} of values.values()) {
    if (!value) continue;
    const p = map.project(xy);
    if (!p || !p.every(Number.isFinite) || p[0] < 0 || p[0] > w || p[1] < 0 || p[1] > h) continue;
    const [x,y] = p;
    const weight = Math.sqrt(Math.abs(value)/peak);
    const r = 2+Math.min(11,weight*9);
    g.globalAlpha = .45+.45*weight;
    g.beginPath();
    if (value > 0) g.arc(x,y,r,0,Math.PI*2);
    else g.rect(x-r,y-r,2*r,2*r);
    g.fillStyle = value > 0 ? '#f5ac45' : '#58c8ff';
    g.strokeStyle = '#142437';
    g.fill();
    g.stroke();
  }
}

export function density(ctx) {
  const {node,archive,button} = ctx;
  ctx.tool('Traffic density',() => {
    const panel = ctx.panel('Traffic density');
    archive.regionPicker(panel,(region,body) => {
      if (ctx.world && region.data.region.bbox) ctx.map()?.fit(region.data.region.bbox);
      const kind = node('select'), period = node('select'), mode = node('select');
      kind.setAttribute('aria-label','Traffic');
      kind.add(new Option('Aircraft','aviation'));
      kind.add(new Option('Ships','maritime'));
      period.setAttribute('aria-label','Hours');
      for (const n of [1,3,6,12,24,72]) period.add(new Option(n+' h',n));
      mode.setAttribute('aria-label','Comparison');
      mode.add(new Option('Observed traffic','count'));
      mode.add(new Option('Change from prior days','change'));
      const run = button('Show density',calculate);
      const row = node('div',null,'atlas-row'), note = node('div',null,'atlas-stack');
      row.append(kind,period);
      body.append(row,mode,run,note);
      let ticket = 0;
      const end = Math.floor(Math.min(ctx.time(),region.latest.generated)/3600);
      const stored = new Map();
      for (const sample of archive.samples(region)) {
        if (sample.time <= ctx.time()) stored.set(Math.floor(sample.time/3600),sample);
      }
      if (region.latest.generated <= ctx.time()) stored.set(end,{time:region.latest.generated,live:true});
      function reset() {
        ++ticket;
        archive.overlay(body,null);
        note.replaceChildren();
        mode.disabled = period.value === '72';
        if (mode.disabled) mode.value = 'count';
        run.disabled = false;
      }
      kind.onchange = period.onchange = mode.onchange = reset;
      async function calculate() {
        reset();
        const id = ticket;
        const hours = new Map(), duration = +period.value, compare = mode.value === 'change';
        const selected = [...stored].filter(([h]) => [0,...compare ? [24,48] : []].some(day =>
          h <= end-day && h > end-day-duration));
        const active = () => id === ticket && body.isConnected;
        run.disabled = true;
        let done = 0;
        note.textContent = 'Loading...';
        await archive.pool(selected,async ([h,sample]) => {
          if (!active()) return;
          try {
            const data = sample.live ? region.data : await archive.load(region,sample);
            if (!active()) return;
            const cells = trafficCells(data,kind.value,sample.time);
            if (cells) hours.set(h,cells);
          } catch {}
          if (active()) note.textContent = ++done+' / '+selected.length+' samples';
        });
        if (!active()) return;
        run.disabled = false;
        const result = aggregateCells(hours,end,duration,compare);
        const {matched,peak} = result;
        if (!matched) {
          note.textContent = compare ? 'No matching search areas and hours' : 'No samples in this period';
          return;
        }
        note.replaceChildren(node('strong',matched+' of '+duration+' h / '+archive.stamp(end*3600)),
          node('small',(compare ? 'Largest change ' : 'Peak ')+Number(peak.toFixed(2))+' craft per hour / 11 km cells'));
        if (compare) note.append(node('small','Circle = more / Square = fewer at the same UTC hour'));
        const base = region.data.baselines?.find(r => r.category === kind.value && r.samples >= 4 &&
          r.time+3600 <= ctx.time() && r.range);
        if (base) note.append(node('small','Region / '+archive.stamp(base.time)+' / '+base.count+
          ' / Typical range '+base.range.join(' to ')));
        archive.overlay(body,(...args) => drawDensity(...args,result));
      }
      calculate();
    });
  });
}
