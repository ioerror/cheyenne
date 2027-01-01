export function dashboard(ctx) {
  const {node,button} = ctx;
  const key = 'cheyenne:dashboard:'+ctx.root.pathname;
  function load() {
    try {
      const rows = JSON.parse(localStorage.getItem(key));
      return rows.slice(0,40).filter(r => ['craft','region','orbit'].includes(r?.type) &&
        typeof r.id==='string' && typeof r.name==='string');
    } catch {return [];}
  }
  let pins = load();
  const match = r => pins.find(item => item.type===r.type && item.id===r.id);
  function toggle(r) {
    if (match(r)) pins = pins.filter(item => item!==match(r));
    else if (pins.length < 40) pins.push(r);
    else return 'Dashboard full';
    try {localStorage.setItem(key,JSON.stringify(pins));}
    catch {return 'Device storage unavailable';}
    return match(r) ? 'Remove from dashboard' : 'Add to dashboard';
  }
  function pin(r) {
    const b = button(match(r) ? 'Remove from dashboard' : 'Add to dashboard',() => {
      b.textContent = toggle(r);
    });
    return b;
  }
  ctx.onDetails((body,{row}) => {
    if (row.identity) body.append(pin({type:'craft',id:row.identity,name:ctx.title(row)}));
  });
  const sky = document.getElementById('sky-viewer');
  sky?.addEventListener('cheyenne-plan',({detail}) => {
    detail.box.append(pin({type:'orbit',id:String(detail.row.norad),name:detail.row.name}));
  });
  function show() {
    const body = ctx.panel('My dashboard');
    const regions = ctx.regions().filter(r => !r.denied && r.data);
    const add = node('select');
    add.setAttribute('aria-label','Pin a region');
    add.add(new Option('Pin a region',''));
    for (const r of regions) if (!match({type:'region',id:r.id})) add.add(new Option(r.name,r.id));
    add.onchange = () => {
      const r = regions.find(r => r.id===add.value);
      if (r) {
        const label = toggle({type:'region',id:r.id,name:r.name});
        if (!match({type:'region',id:r.id})) body.append(node('p',label));
        else show();
      }
    };
    body.append(add);
    const entries = [...pins];
    try {
      const ids = JSON.parse(localStorage.getItem('cheyenne:vessel-watch:'+ctx.root.pathname));
      if (Array.isArray(ids)) for (const id of ids.slice(0,64)) {
        const r = {type:'craft',id:'MMSI '+id,name:'MMSI '+id};
        if (/^[1-9][0-9]{8}$/.test(id) && !match(r)) entries.push(r);
      }
    } catch {}
    for (const pin of entries) {
      const line = node('div',null,'atlas-row'), note = node('small');
      let open;
      if (pin.type==='region') {
        const r = regions.find(r => r.id===pin.id);
        if (!r) continue;
        open = () => {if (ctx.world) location.assign(r.url);else ctx.close();};
        note.textContent = ctx.changes(r).join(' / ') || (r.latest?.generated ? ctx.archive.stamp(r.latest.generated) : '');
      } else if (pin.type==='orbit') {
        if (!sky) continue;
        open = () => {ctx.close();ctx.satellite(pin.id);};
        note.textContent = 'Next sunlit pass from map center';
        requestAnimationFrame(() => {
          if (!note.isConnected) return;
          const detail = {id:pin.id,observer:ctx.map()?.center(),time:ctx.time()*1000};
          sky.dispatchEvent(new CustomEvent('cheyenne-prediction',{detail}));
          note.textContent = detail.pass ? 'Map center / '+ctx.archive.stamp(detail.pass/1000) :
            detail.available ? 'No sunlit pass in 24 h' : 'Open the catalog';
        });
      } else {
        let row,region;
        for (const r of regions) for (const e of r.current?.events || []) {
          if (e.identity===pin.id && (!row || row.time<e.time)) {row=e;region=r;}
        }
        note.textContent = row ? region.name+' / '+ctx.archive.stamp(row.time) : 'No position in this view';
        if (row) open = () => ctx.inspect(row,region);
      }
      const item = button(pin.name,open);
      item.disabled = !open;
      line.append(item);
      if (match(pin)) line.append(button('Remove',() => {toggle(pin);show();}));
      body.append(line,note);
    }
    const saved = ctx.areas.rows();
    if (saved.length) body.append(node('h3','Saved areas'));
    for (const entry of saved) {
      if (!ctx.world && !regions.some(r => r.id===entry.view.region)) continue;
      body.append(button(entry.name,() => {if (ctx.areas.restore(entry)) ctx.close();}));
    }
    body.append(button('What changed?',() => ctx.run('What changed?')));
  }
  ctx.tool('My dashboard',show);
}
