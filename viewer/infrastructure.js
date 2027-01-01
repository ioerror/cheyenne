export function infrastructure(ctx) {
  const {node,button,host} = ctx;
  const kinds = {
    airports:['Airports','M10 1h2l1 7 8 5v2l-8-2-1 5 3 2v1l-4-1-4 1v-1l3-2-1-5-8 2v-2l8-5z'],
    ports:['Ports','M11 7v13M8 5a3 3 0 1 1 6 0 3 3 0 1 1-6 0M6 10h10M2 12q1 7 9 8 8-1 9-8M2 16v-4h4m10 0h4v4'],
    radio:['Radio sites','M5 2q-7 6 0 12m12-12q7 6 0 12M8 5q-3 3 0 6m6-6q3 3 0 6M7 21l4-13 4 13M9 17h4'],
    power:['Power stations','M12 1L4 13h6l-1 8 9-13h-6z'],
    railways:['Railways',[4,3],'#e98d48'],
    cables:['Submarine cables',[9,3,2,3],'#5abcd6'],
    transmission:['Power lines',[],'#b185d7']
  };
  const enabled = new Set(), groups = new Map(), pins = new Map();
  let extra = [], imported = [], pending, panel, controls, list, search, note;
  const layer = node('div',null,'infra-layer');
  const canvas = node('canvas');
  layer.append(canvas);
  ctx.style(`
    .infra-layer,.infra-layer canvas{position:absolute;inset:0;pointer-events:none;z-index:1}
    #map .infra-layer button{position:absolute;min-width:40px;height:40px;transform:translate(-50%,-50%);padding:0;
      background:none;border:0;pointer-events:auto;color:var(--ink-hi);display:grid;place-items:center;z-index:2}
    .infra-layer svg{width:15px;height:15px;background:var(--panel-solid);border:1px solid var(--line-hi);
      padding:2px;border-radius:4px;stroke:currentColor;fill:none;stroke-width:1.55;stroke-linejoin:round;box-sizing:content-box}
    #atlas-panel .infra-types{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:5px}
    #atlas-panel .infra-types button{display:flex;align-items:center;font-size:12px;gap:6px;justify-content:space-between;overflow-wrap:anywhere}
    #atlas-panel .infra-types button[aria-pressed=true]{border-color:var(--ink);background:var(--wash)}
    #atlas-panel .infra-types b{font:11px var(--mono)}
  `);
  const isPoint = kind => typeof kinds[kind][1] === 'string';
  function read(data) {
    if (data?.type!=='FeatureCollection' || !Array.isArray(data.features) || data.features.length>30000) throw Error();
    let vertices = 0;
    return data.features.map(item => {
      const {kind,name,source} = item.properties;
      const {coordinates:xy,type} = item.geometry;
      if (!Object.hasOwn(kinds,kind) || ![name,source].every(s => typeof s==='string' && s.trim() && s.length<=160)) throw Error();
      if (isPoint(kind)) {
        if (type!=='Point' || !ctx.valid(xy)) throw Error();
      } else {
        if (type!=='LineString' || !Array.isArray(xy) || xy.length<2 || xy.length>20000 ||
          (vertices+=xy.length)>180000 || !xy.every(ctx.valid)) throw Error();
      }
      return {title:name,category:kind,source,geometry:item.geometry};
    });
  }
  function rebuild() {
    const seen = new Set();
    groups.clear();
    const regions = ctx.regions().filter(r => !r.denied);
    const box = !ctx.world && regions[0]?.current?.region?.bbox;
    function add(row,r) {
      const kind = row.category==='navaids' ? 'radio' : row.category;
      if (!Object.hasOwn(kinds,kind) || !row.geometry?.coordinates) return;
      const xy = row.geometry.coordinates;
      if (isPoint(kind)) {
        if (!ctx.valid(xy)) return;
        const [x,y] = xy;
        if (box && (y<box[1] || y>box[3] || (box[0]<=box[2] ? x<box[0] || x>box[2] : x<box[0] && x>box[2]))) return;
        const key = kind+' '+x.toFixed(4)+' '+y.toFixed(4);
        if (seen.has(key)) return;
        seen.add(key);
      }
      if (!groups.has(kind)) groups.set(kind,[]);
      groups.get(kind).push({row,r,xy});
    }
    for (const r of regions) for (const row of r.current?.locations || []) add(row,r);
    for (const row of extra) add(row);
    for (const row of imported) add(row);
    refresh();
  }
  function select(kind,item) {
    if (isPoint(kind)) return ctx.inspect(item.row,item.r);
    const bounds = item.xy.reduce(([w,s,e,n],[x,y]) =>
      [Math.min(w,x),Math.min(s,y),Math.max(e,x),Math.max(n,y)],[180,90,-180,-90]);
    enabled.add(kind);
    ctx.map()?.fit(bounds);
    ctx.close();
    draw();
  }
  function pinFor(item,kind) {
    const b = button('',() => select(kind,item));
    b.setAttribute('aria-label',item.row.title);
    b.title = item.row.title;
    const ns = 'http://www.w3.org/2000/svg';
    const icon = document.createElementNS(ns,'svg'), path = document.createElementNS(ns,'path');
    icon.setAttribute('viewBox','0 0 22 22');
    path.setAttribute('d',kinds[kind][1]);
    icon.append(path);
    b.append(icon);
    pins.set(item,b);
    layer.append(b);
    return b;
  }
  function paint() {
    pending = null;
    const map = ctx.map();
    if (!map || !enabled.size || document.hidden) {layer.remove();return;}
    if (!layer.isConnected) host.append(layer);
    const w=canvas.width=host.clientWidth, h=canvas.height=host.clientHeight;
    const used=new Set(), brush=canvas.getContext('2d'), pixels=[];
    const bounds = map.bounds?.()?.flat();
    for (const kind of enabled) {
      const [,style,color] = kinds[kind];
      if (!isPoint(kind)) {
        brush.beginPath();
        brush.setLineDash(style);
        for (const item of groups.get(kind) || []) {
          let prev;
          for (const xy of item.xy) {
            const p=map.project(xy);
            if (!p?.every(Number.isFinite) || (p[0]===-1 && p[1]===-1)) {prev=null;continue;}
            if (!prev || Math.abs(prev[0]-p[0])>w/2 && Math.abs(prev[2]-xy[0])>180) brush.moveTo(...p);
            else brush.lineTo(...p);
            prev=[...p,xy[0]];
          }
        }
        brush.lineWidth=3.5;
        brush.strokeStyle='#061728aa';
        brush.stroke();
        brush.lineWidth=1.8;
        brush.strokeStyle=color;
        brush.stroke();
        continue;
      }
      for (const item of groups.get(kind) || []) {
        if (used.size>=110) break;
        if (bounds?.length===4 && (item.xy[1]<bounds[1] || item.xy[1]>bounds[3] ||
            (bounds[0]<=bounds[2] && item.xy[0]+360*Math.ceil((bounds[0]-item.xy[0])/360)>bounds[2]))) continue;
        const p=map.project(item.xy);
        if (!p?.every(Number.isFinite) || p[0]<10 || p[0]>w-10 || p[1]<10 || p[1]>h-10) continue;
        if (pixels.some(([x,y]) => Math.abs(x-p[0])<43 && Math.abs(y-p[1])<43)) continue;
        pixels.push(p);
        const b = pins.get(item) || pinFor(item,kind);
        b.style.left=p[0]+'px';
        b.style.top=p[1]+'px';
        used.add(item);
      }
    }
    for (const [item,b] of pins) if (!used.has(item)) {b.remove();pins.delete(item);}
  }
  function draw() {
    if (!enabled.size) {layer.remove();return;}
    if (!pending) pending=setTimeout(paint,50);
  }
  function results() {
    list.replaceChildren();
    const q = search.value.trim().toLowerCase();
    if (!q) return;
    for (const [kind,rows] of groups) for (const item of rows) {
      if (!item.row.title.toLowerCase().includes(q)) continue;
      const b=button(item.row.title,() => select(kind,item));
      b.append(node('small',item.row.source));
      b.className='atlas-result';
      list.append(b);
      if (list.childElementCount>=24) return;
    }
  }
  function refresh() {
    draw();
    if (!panel?.isConnected) return;
    controls.replaceChildren();
    const sources = new Set();
    for (const [kind,[label]] of Object.entries(kinds)) {
      const rows = groups.get(kind) || [];
      if (!rows.length && !enabled.has(kind)) continue;
      const b = button(label,() => {
        if (enabled.has(kind)) enabled.delete(kind);
        else enabled.add(kind);
        refresh();
      });
      b.append(node('b',String(rows.length)));
      b.setAttribute('aria-pressed',String(enabled.has(kind)));
      controls.append(b);
      if (enabled.has(kind)) for (const item of rows) sources.add(item.row.source.split(' / ')[0]);
    }
    note.textContent = [...sources].slice(0,5).join(' / ');
    results();
  }
  ctx.tool('Infrastructure',async () => {
    const body = panel=ctx.panel('Infrastructure');
    controls=node('div',null,'infra-types');
    note=node('small');
    list=node('div',null,'atlas-stack');
    search=node('input');
    search.type='search';
    search.placeholder='Find a site or line';
    search.setAttribute('aria-label',search.placeholder);
    search.oninput=results;
    const file = node('input');
    file.type='file';
    file.accept='.geojson,.json,application/geo+json,application/json';
    file.hidden=true;
    file.onchange = async () => {
      const item=file.files[0];
      if (!item) return;
      try {
        if (item.size>5*1024*1024) throw Error();
        imported=read(JSON.parse(await item.text()));
        rebuild();
      } catch {
        note.textContent='Cannot read this GeoJSON file';
      }
      file.value='';
    };
    body.append(search,controls,note,file,button('Open GeoJSON',() => file.click()),list);
    rebuild();
    if (!extra.length) {
      try {
        const data = await ctx.resource('infrastructure');
        if (data) {extra=read(data);rebuild();}
      } catch {
        if (body.isConnected) note.textContent='No saved infrastructure file';
      }
    }
  });
  ctx.onUpdate(() => {if (enabled.size || panel?.isConnected) rebuild();});
  ctx.onDraw(draw);
}
