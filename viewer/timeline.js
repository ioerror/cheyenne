const hour = time => Math.floor(time / 3600);
const stamp = time => new Date(time * 1000).toISOString().slice(5,16).replace('T',' ') + ' UTC';

function samples(region) {
  const rows = region?.data?.history;
  if (region?.denied || !Array.isArray(rows)) return [];
  return rows.slice(-73).filter(r => Number.isSafeInteger(r?.time) && r.time > 0 && r.time <= 253402300799 &&
    /^data\/snapshots\/[a-f0-9]{16}\.json$/.test(r.snapshot)).sort((a,b) => a.time-b.time);
}

function at(region,time) {
  return samples(region).reverse().find(row => hour(row.time) === hour(time) && row.time <= time);
}

function scene(region,time) {
  const folder = region.latest?.assets;
  if (region.denied || !/^assets\/[a-f0-9]{16}\/$/.test(folder)) return;
  const images = (region.data?.products || []).filter(p => p.kind === 'visual' &&
    /^(satellite\.jpg|product-[a-f0-9]{16}\.(jpg|png))$/.test(p.file) && Date.parse(p.time) <= time*1000);
  const image = images.sort((a,b) => Date.parse(b.time)-Date.parse(a.time))[0];
  if (!image) return;
  const url = new URL(folder+image.file,region.url);
  if (url.origin !== location.origin) return;
  url.username = url.password = '';
  return {...image,url:url.href};
}

async function pool(items,callback) {
  let index = 0;
  async function worker() {
    while (index < items.length) await callback(items[index++]);
  }
  await Promise.all(items.slice(0,3).map(worker));
}

function nearest(regions,center) {
  if (!center) return regions[0];
  function distance(r) {
    const p = r.data?.region?.center;
    if (!p) return Infinity;
    const dx = Math.abs(center[0]-p[0]) % 360;
    return Math.hypot(Math.min(dx,360-dx),center[1]-p[1]);
  }
  return regions.slice().sort((a,b) => distance(a)-distance(b))[0];
}

export function timeline(ctx) {
  const {node,button} = ctx;
  let ticket = 0, selectedId, playing, timer;
  async function load(region,row) {
    if (!samples(region).some(r => r.snapshot === row?.snapshot && r.time === row.time)) throw Error();
    const url = new URL(row.snapshot,region.url);
    if (url.origin !== location.origin) throw Error();
    url.username = url.password = '';
    let data;
    try {
      data = await ctx.read(url.href);
    } catch (error) {
      if ([401,403].includes(Number(error.status || error.message))) ctx.denied?.(region,error);
      throw error;
    }
    if (region.denied || data?.version !== 1 || data.received !== row.time || !data.region?.id ||
        data.region.id !== region.data.region.id || !Array.isArray(data.events) || !Array.isArray(data.sources)) {
      throw Error();
    }
    const products = (region.data.products || []).filter(p => Date.parse(p.time) <= row.time*1000);
    return {...data,products,orbits:region.data.orbits || []};
  }

  function regionPicker(panel,onSelect,all = false) {
    const available = ctx.regions().filter(r => !r.denied);
    const menu = node('select'), body = node('div',null,'atlas-stack');
    menu.setAttribute('aria-label','Region');
    for (const region of available) menu.add(new Option(region.name,region.id));
    if (all && available.length > 1) menu.add(new Option('All regions','*'));
    if (available.length) menu.value = [...menu.options].some(o => o.value === selectedId) ?
      selectedId : nearest(available,ctx.map()?.center())?.id;
    menu.hidden = available.length < 2;
    panel.append(menu,body);
    let request = 0;
    menu.onchange = async () => {
      const current = ++request;
      const active = () => current === request && body.isConnected;
      selectedId = menu.value;
      const regions = available.filter(r => menu.value === '*' || r.id === menu.value);
      body.replaceChildren(node('small','Loading...'));
      const loaded = [];
      await pool(regions,async r => {
        if (!active()) return;
        try {
          const region = await ctx.loadRegion(r);
          if (region && !region.denied) loaded.push(region);
        } catch {}
      });
      if (!active()) return;
      body.replaceChildren();
      if (!loaded.length) body.append(node('p','No reports available'));
      else onSelect(all ? loaded : loaded[0],body,regions.length);
    };
    menu.onchange();
    return menu;
  }
  ctx.archive = {samples,at,load,regionPicker,scene,stamp,pool};
  ctx.style(`
    .atlas-replay{position:absolute;z-index:5;left:8px;top:8px;color:var(--amber);background:var(--panel-solid);
      border:1px solid var(--line);border-radius:11px;padding:0 10px;min-height:44px;font:600 12px system-ui}
    #atlas-panel .atlas-scene{display:grid;grid-template-columns:66px 1fr;gap:8px;align-items:center;color:var(--ink-dim)}
    #atlas-panel .atlas-scene img{width:66px;max-height:62px;object-fit:contain}
    #atlas-panel input[type=range]{width:100%;min-height:36px;margin:0;accent-color:var(--ink)}
  `);
  function cancel() {
    ++ticket;
    clearTimeout(timer);
    if (playing) playing.textContent = 'Play';
    playing = null;
  }
  function live() {
    cancel();
    ctx.replay(0,null);
    ctx.close();
  }
  const exit = button('Live',live);
  exit.className = 'atlas-replay';
  exit.hidden = true;
  ctx.host.append(exit);
  ctx.onUpdate(() => {
    const time = ctx.replayTime();
    exit.hidden = !time || document.querySelector('#replay:not([hidden])') !== null;
    if (time) exit.textContent = stamp(time) + ' / Live';
    if (!time && ctx.regions().some(r => r.denied)) cancel();
  });
  document.addEventListener('visibilitychange',() => {if (document.hidden) cancel();});
  ctx.tool('Timeline',() => {
    cancel();
    const panel = ctx.panel('Timeline');
    const menu = regionPicker(panel,(regions,body,count) => {
      const slots = new Map();
      for (const r of regions) for (const {time} of samples(r)) {
        slots.set(hour(time),Math.max(time,slots.get(hour(time)) || 0));
      }
      const times = [...slots.values()].sort((a,b) => a-b);
      if (!times.length) return body.append(node('p','No saved hours'));
      const slider = node('input'), note = node('output'), media = node('div');
      slider.type = 'range';
      slider.min = '0';
      slider.max = String(times.length-1);
      slider.setAttribute('aria-label','Timeline hour in UTC');
      const now = times.indexOf(ctx.replayTime());
      slider.value = String(now < 0 ? times.length-1 : now);
      const row = node('div',null,'atlas-row');
      const prev = button('Prev',() => step(-1)), next = button('Next',() => step(1));
      const play = button('Play',() => {
        if (playing) return cancel();
        playing = play;
        play.textContent = 'Pause';
        jump(next.disabled ? 0 : +slider.value+1);
      });
      row.append(prev,play,next,button('Live',live));
      body.append(note,slider,row,media);
      function label(index) {
        const time = times[index];
        const gap = index && hour(time)-hour(times[index-1])-1;
        note.textContent = stamp(time) + (gap ? ' / Gap ' + gap + ' h' : '');
        prev.disabled = !index;
        next.disabled = index === times.length-1;
        play.disabled = times.length === 1;
      }
      function step(delta) {
        cancel();
        jump(+slider.value+delta);
      }
      async function jump(index) {
        if (!body.isConnected || !times[index]) return cancel();
        const time = times[index], id = ++ticket;
        slider.value = String(index);
        label(index);
        media.replaceChildren(node('small','Loading...'));
        const frames = new Map();
        await pool(regions,async r => {
          if (id !== ticket || !body.isConnected) return;
          const row = at(r,time);
          if (!row) return;
          try {
            const data = await load(r,row);
            frames.set(r.id,{row,data});
          } catch {}
        });
        if (id !== ticket || !body.isConnected) return;
        if (!frames.size) {
          cancel();
          return media.replaceChildren(node('small','Sample unavailable'));
        }
        ctx.replay(time,frames);
        media.replaceChildren();
        if (ctx.world) note.textContent += ' / ' + frames.size + ' of ' + count;
        const image = count === 1 && scene(regions[0],time);
        if (image) {
          const link = node('a',null,'atlas-scene'), img = node('img');
          link.href = img.src = image.url;
          img.alt = 'Satellite image';
          link.target = '_blank';
          link.rel = 'noopener noreferrer';
          link.append(img,node('small',image.time.slice(0,10)+' / '+image.source));
          media.append(link);
        }
        if (playing && !next.disabled) timer = setTimeout(() => jump(index+1),1800);
        else cancel();
      }
      slider.oninput = () => {cancel();label(+slider.value);media.replaceChildren();};
      slider.onchange = () => step(0);
      jump(+slider.value);
    },true);
    menu.addEventListener('change',cancel);
  });
}
