export function weather(ctx) {
  const {node,button,host} = ctx;
  const labels = {wind:'Wind',rain:'Precipitation',clouds:'Clouds',temperature:'Temperature',lightning:'Lightning'};
  const units = {wind:'m/s',rain:'mm/h',clouds:'%',temperature:'C'};
  const date = t => new Date(t*1000).toISOString().slice(5,16).replace('T',' ')+' UTC';
  const wind = node('canvas'), heat = node('canvas');
  const stamp = node('small');
  const layers = node('div',null,'weather-layer');
  layers.append(heat,wind,stamp);
  ctx.style(`
    .weather-layer,.weather-layer canvas{position:absolute;inset:0;pointer-events:none;z-index:1}
    .weather-layer small{position:absolute;left:8px;top:24%;z-index:2;padding:4px 6px;
      background:var(--panel-solid);color:var(--ink-hi);font:10px/1.35 var(--mono);border-radius:5px}
    #atlas-panel .weather-fields{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:5px}
    #atlas-panel .weather-fields button{display:flex;align-items:center;gap:6px;justify-content:space-between;font-size:12px}
    #atlas-panel .weather-fields button[aria-pressed=true]{background:var(--wash);border-color:var(--ink)}
  `);
  const active = new Set(), fields = new Map(), arrows = [];
  let bundle, grid, sample, status, timer, pending, frame, lastLoad = 0;
  function select() {
    const time = ctx.time();
    const available = bundle?.frames || [];
    const nearest = available.reduce((a,b) => Math.abs(b.valid-time)<Math.abs(a.valid-time) ? b : a, available[0]);
    const next = nearest && Math.abs(nearest.valid-time)<21600 ? nearest : null;
    const flash = bundle?.lightning;
    sample = flash && flash.time<=time && time-flash.time<=5400 ? flash : null;
    if (frame === next) return;
    frame = next;
    grid = {};
    if (next) for (const key of ['u','v','rain','temperature','clouds']) {
      if (!next[key]) continue;
      const bytes = atob(next[key]);
      if (bytes.length!==360*181*2) throw Error();
      const raw = Uint8Array.from(bytes,v => v.charCodeAt(0));
      grid[key] = new DataView(raw.buffer);
    }
  }
  function lookup([x,y]) {
    const i = 2*(360*Math.round(90-y)+(Math.round(x)%360+360)%360);
    const get = k => grid?.[k]?.getInt16(i,true)/10;
    const u = get('u'), v = get('v');
    return {u,v,wind:Math.hypot(u,v),temperature:get('temperature'),rain:get('rain'),clouds:get('clouds')};
  }
  function animate() {
    const paint = wind.getContext('2d');
    const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
    const tick = () => {
      if (!layers.isConnected || document.hidden) return;
      paint.clearRect(0,0,wind.width,wind.height);
      paint.beginPath();
      for (const [x,y,a,speed] of arrows) {
        const shift = reduced ? 0 : (performance.now()*Math.min(speed,25)/1400+x+y)%24-12;
        paint.save();
        paint.translate(x,y);
        paint.rotate(a);
        paint.moveTo(shift-6,0);
        paint.lineTo(shift+4,0);
        paint.lineTo(shift,3);
        paint.moveTo(shift+4,0);
        paint.lineTo(shift,-3);
        paint.restore();
      }
      paint.lineWidth = 3;
      paint.strokeStyle = '#091d2ec0';
      paint.stroke();
      paint.lineWidth = 1.3;
      paint.strokeStyle = '#b7f6fc';
      paint.stroke();
      if (!reduced) timer = setTimeout(tick,85);
    };
    tick();
  }
  function conditions() {
    const center = ctx.map()?.center();
    if (!center || !status?.isConnected) return;
    const values = lookup(center);
    for (const [key,control] of fields) {
      const flashes = key === 'lightning';
      const n = values[key];
      control.disabled = !active.has(key) && (flashes ? !sample : !Number.isFinite(n));
      control.hidden = control.disabled;
      control.setAttribute('aria-pressed',String(active.has(key)));
      control.lastChild.textContent = flashes ? sample ? String(sample.points.length) : '--' :
        Number.isFinite(n) ? n.toFixed(key === 'clouds' ? 0 : 1)+' '+units[key] : '--';
    }
    const notes = [];
    if (frame) notes.push('Map center / NOAA GFS '+date(frame.valid));
    if (sample) notes.push('GOES-19 / 20 s sample '+date(sample.time));
    status.textContent = notes.join(' / ') || 'No sample for this time';
  }
  function paint() {
    pending = null;
    clearTimeout(timer);
    const map = ctx.map();
    if (!active.size || !map?.unproject || document.hidden) return layers.remove();
    if (layers.parentNode!==host) host.append(layers);
    const w=host.clientWidth, h=host.clientHeight;
    if (!w || !h) return;
    heat.width=wind.width=w;
    heat.height=wind.height=h;
    const brush = heat.getContext('2d');
    arrows.length = 0;
    const size = Math.max(12,Math.ceil(Math.sqrt(w*h/2100)));
    if (frame) for (let x=size/2;x<w;x+=size) for (let y=size/2;y<h;y+=size) {
      const xy = map.unproject([x,y]);
      if (!xy || !xy.every(Number.isFinite) || Math.abs(xy[1])>90) continue;
      const point = map.project(xy);
      if (!point || Math.hypot(point[0]-x,point[1]-y)>2) continue;
      const {u,v,wind:speed,rain,temperature,clouds} = lookup(xy);
      function fill(color) {
        brush.fillStyle = color;
        brush.fillRect(x-size/2,y-size/2,size,size);
      }
      if (active.has('temperature') && Number.isFinite(temperature)) {
        const hue = 240-240*Math.min(1,Math.max(0,(temperature+30)/70));
        fill('hsla('+hue+',80%,60%,0.36)');
      }
      if (active.has('clouds') && clouds>0) fill('rgba(199,211,235,'+Math.min(0.65,clouds*0.0065)+')');
      if (active.has('rain') && rain>0) fill(rain>8 ? '#b456e2bb' : rain>2 ? '#009ab3cc' : '#0072ce70');
      if (active.has('wind') && speed>0.25 && x%(3*size)<size && y%(3*size)<size) {
        const lat = xy[1]+v/80;
        if (Math.abs(lat)>89.5) continue;
        const lon = xy[0]+u/80/Math.cos(xy[1]*Math.PI/180);
        const tip = map.project([lon,lat]);
        if (tip?.every(Number.isFinite)) arrows.push([x,y,Math.atan2(tip[1]-y,tip[0]-x),speed]);
      }
    }
    const show = active.has('lightning') && sample;
    if (show) for (const xy of sample.points) {
      const p=map.project(xy);
      if (!p?.every(Number.isFinite)) continue;
      brush.strokeStyle='#4b261d';
      brush.fillStyle='#ffdf48';
      brush.beginPath();
      brush.moveTo(p[0],p[1]-5);
      brush.lineTo(p[0]-3,p[1]+1);
      brush.lineTo(p[0]+2,p[1]+1);
      brush.lineTo(p[0],p[1]+5);
      brush.stroke();
      brush.fill();
    }
    const names = [...active].filter(k => k === 'lightning' ? show : k === 'wind' ? grid?.u : grid?.[k]);
    const parts = names.some(k => k !== 'lightning') ? ['GFS '+date(frame.valid)] : [];
    if (show) parts.push('GLM '+date(sample.time));
    stamp.textContent = parts.join(' / ') || 'Weather / No sample';
    if (arrows.length) animate();
  }
  function draw() {
    conditions();
    if (!active.size) {clearTimeout(timer);layers.remove();return;}
    if (!pending) pending = setTimeout(paint,50);
  }
  function accept(data) {
    if (data?.version!==1 || !Array.isArray(data.frames) || !data.frames.length || data.frames.length>4 ||
        data.frames.some(f => !Number.isSafeInteger(f?.valid) || f.valid<1 || f.valid>253402300799 ||
          !f.u || !f.v || ['u','v','rain','clouds','temperature'].some(k => f[k] && typeof f[k]!=='string')) ||
        data.lightning && (!Number.isSafeInteger(data.lightning.time) || !Array.isArray(data.lightning.points) ||
          data.lightning.points.length>2000 || !data.lightning.points.every(ctx.valid))) throw Error();
    bundle = data;
  }
  async function load() {
    if (Date.now()-lastLoad<300000 && bundle) return;
    lastLoad = Date.now();
    const data = await ctx.resource('weather');
    if (data) accept(data);
  }
  function refresh() {
    try {select();draw();}
    catch {
      bundle=frame=sample=grid=null;
      active.clear();
      draw();
    }
  }
  ctx.tool('Weather',async () => {
    const content = ctx.panel('Weather');
    const summary = status = node('p','Loading weather...');
    content.append(summary);
    await load().catch(() => {});
    if (!content.isConnected) return;
    const group = node('div',null,'weather-fields');
    fields.clear();
    for (const [key,label] of Object.entries(labels)) {
      const toggle = button(label,() => {
        if (active.has(key)) active.delete(key);
        else active.add(key);
        draw();
      });
      toggle.append(node('b'));
      fields.set(key,toggle);
      group.append(toggle);
    }
    content.append(group,button('Clear weather',() => {active.clear();draw();}));
    refresh();
    const file = node('input');
    file.type = 'file';
    file.accept = '.json,application/json';
    file.hidden = true;
    file.onchange = async () => {
      const item = file.files[0];
      if (!item) return;
      try {
        if (item.size>5*1024*1024) throw Error();
        accept(JSON.parse(await item.text()));
        lastLoad=Infinity;
        refresh();
      } catch {
        summary.textContent='Cannot read this weather file';
      }
      file.value='';
    };
    content.append(file,button('Open weather file',() => file.click()));
  });
  document.addEventListener('visibilitychange',refresh);
  ctx.onUpdate(() => {
    if (active.size || status?.isConnected) load().catch(() => {}).then(refresh);
  });
  ctx.onDraw(draw);
}
