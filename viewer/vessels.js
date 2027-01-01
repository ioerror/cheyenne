export function vessels(ctx) {
  const {node,button} = ctx;
  const key = 'cheyenne:vessel-watch:'+ctx.root.pathname;
  const mmsi = row => /^MMSI ([1-9][0-9]{8})$/.exec(row?.identity)?.[1];
  const stamp = time => new Date(time*1000).toISOString().slice(0,19).replace('T',' ') + ' UTC';
  const profile = r => r.data?.region?.id || r.id;
  const endpoint = document.documentElement.dataset.areas ||
    (location.pathname.startsWith('/dynamic/world/') && document.getElementById('world-flight-log') ?
      '/dynamic/world/flights/areas.json' : '');
  let watching = new Set();
  try {
    const ids = JSON.parse(localStorage.getItem(key));
    if (Array.isArray(ids)) watching = new Set(ids.filter(i => typeof i === 'string' && /^[1-9][0-9]{8}$/.test(i)).slice(0,64));
  } catch {}
  function open() {
    const panel = ctx.panel('Ship archive');
    const regions = ctx.regions().filter(r => !r.denied && r.data);
    const selected = ctx.selected()?.row;
    const search = node('input');
    Object.assign(search,{type:'search',placeholder:'Ship name or MMSI',maxLength:80,value:mmsi(selected) || ''});
    search.setAttribute('aria-label',search.placeholder);
    const scope = node('select');
    scope.setAttribute('aria-label','Ship region');
    if (ctx.world) scope.add(new Option('All regions',''));
    for (const r of regions) scope.add(new Option(r.name,profile(r)));
    const days = node('select');
    days.setAttribute('aria-label','Ship history');
    for (const n of [1,3,7,30,180]) days.add(new Option(n === 1 ? '24 hours' : n + ' days',n));
    days.value = 3;
    const flags = node('input');
    flags.type = 'checkbox';
    const label = node('label');
    label.append(flags,' Anomalies');
    const status = node('small');
    status.setAttribute('role','status');
    const list = node('div',null,'atlas-stack');
    const row = node('div',null,'atlas-row');
    const watch = node('div',null,'atlas-row');
    const selection = node('div',null,'atlas-stack');
    const actions = node('div',null,'atlas-row');
    const samples = button('Load samples',() => run(true));
    const find = button('Search',() => run(false));
    scope.hidden = scope.options.length <= 1;
    row.append(scope,days,label);
    actions.append(find,samples);
    panel.append(search,row,actions,watch,status,selection,list);
    let request = 0;
    function watches() {
      watch.replaceChildren();
      for (const id of watching) watch.append(button(id,() => {search.value = id; run(false);}));
    }
    function choose(group) {
      const first = group[0], id = mmsi(first);
      const points = new Map();
      for (const item of group) {
        for (const fix of item.track || []) {
          if (fix.length === 3 && fix.every(Number.isFinite) && fix[0] <= item.time) points.set(fix[0],fix);
        }
        points.set(item.time,[item.time,...item.geometry.coordinates]);
      }
      const series = [...points.values()].sort((a,b) => a[0]-b[0]);
      const name = node('strong',first.title || first.identity);
      const info = node('small',[first.role,first.flag,first.operator,first.provider?.name || first.source,
        first.provider?.license].filter(Boolean).join(' / '));
      const controls = node('div',null,'atlas-row');
      const toggle = button(watching.has(id) ? 'Unwatch' : 'Watch',() => {
        if (watching.has(id)) watching.delete(id);
        else if (watching.size < 64) watching.add(id);
        else {status.textContent = 'Watch up to 64 ships.';return;}
        try {localStorage.setItem(key,JSON.stringify([...watching]));}
        catch {status.textContent = 'Watch list kept in this tab only.';}
        watches();
        choose(group);
      });
      const download = button('Export JSON',() => {
        const a = node('a');
        a.download = 'ship-' + id + '.json';
        a.href = URL.createObjectURL(new Blob([JSON.stringify({mmsi:id,records:group},null,2)],{type:'application/json'}));
        a.click();
        setTimeout(() => URL.revokeObjectURL(a.href),30000);
      });
      controls.append(toggle,download);
      const sections = [];
      for (const p of series) {
        const chunk = sections[sections.length-1], last = chunk?.[chunk.length-1];
        if (!last || p[0]-last[0] > 4200 || Math.abs(p[1]-last[1]) > 180) sections.push([p]);
        else chunk.push(p);
      }
      const fixes = node('div',null,'atlas-stack');
      for (const track of sections.reverse()) {
        const p = track[track.length-1];
        const anchor = group.find(r => r.time === p[0]) || first;
        const show = button(stamp(p[0]) + ' / ' + track.length + (track.length === 1 ? ' fix' : ' fixes'),() => {
          ctx.close();
          const region = regions.find(r => profile(r) === anchor.region || r.id === anchor.region) ||
            regions.find(r => profile(r) === scope.value);
          ctx.inspect({...anchor,time:p[0],geometry:{type:'Point',coordinates:p.slice(1)},track,archived:true},region);
        });
        fixes.append(show);
      }
      const notes = node('small',[...new Set(group.flatMap(r => r.flags))].join(' / '));
      selection.replaceChildren(name,info,notes,controls,fixes);
      selection.scrollIntoView({block:'nearest'});
    }
    async function run(history, local = false) {
      const seq = ++request;
      const active = () => seq === request && panel.isConnected;
      const selectedRegions = regions.filter(r => !scope.value || scope.value === profile(r));
      const query = search.value.trim().toUpperCase().replace(/^MMSI /,'');
      const end = Math.floor(ctx.time()), start = Math.max(0,end-Number(days.value)*86400);
      const flagged = flags.checked;
      const found = new Map();
      let missing = 0, more = false;
      samples.disabled = selectedRegions.length !== 1;
      samples.title = samples.disabled ? 'Select one region.' : '';
      list.replaceChildren();
      selection.replaceChildren();
      status.textContent = 'Searching...';
      function add(item,region) {
        const id = mmsi(item);
        if (!id || item.category !== 'maritime' || item.status === 'hidden' || item.receiver === 'aishub' ||
            item.geometry?.type !== 'Point' || !(item.time >= start && item.time <= end) ||
            !(id.includes(query) || item.vessel_name?.toUpperCase().includes(query))) return;
        const flags = item.flags || [item.classification === 'unknown' && 'Unknown use',item.circling && 'Loitering'].filter(Boolean);
        if (flagged && !flags.length) return;
        const token = [id,item.time,...item.geometry.coordinates,item.source].join('/');
        const value = {...item,flags,region};
        if (!found.has(token) || item.track?.length) found.set(token,value);
      }
      for (const r of selectedRegions) for (const item of r.current?.events || r.data.events || []) add(item,profile(r));
      if (history && selectedRegions.length === 1) {
        const r = selectedRegions[0];
        try {
          const full = await ctx.loadRegion(r), data = full.data;
          const recent = (data.history || []).filter(s => s.time >= start && s.time <= end &&
            /^data\/snapshots\/[a-f0-9]{16}\.json$/.test(s.snapshot)).slice(-73).reverse();
          for (const [index,sample] of recent.entries()) {
            if (!active()) return;
            status.textContent = 'Samples ' + (index+1) + ' / ' + recent.length;
            try {
              const url = new URL(sample.snapshot,r.url);
              url.username = url.password = '';
              const snap = await ctx.read(url.href);
              if (snap.received !== sample.time || snap.region.id !== data.region.id) throw Error();
              for (const item of snap.events) add(item,profile(r));
            } catch (error) {
              if ([401,403].includes(Number(error.status || error.message))) {ctx.denied(r,error);throw error;}
              missing++;
            }
          }
          if (!recent.length) missing++;
        } catch {status.textContent = 'Samples unavailable.';return;}
      } else if (endpoint && !local) {
        const url = new URL('vessels.json',new URL(endpoint,location.href));
        url.username = url.password = '';
        try {
          const region = scope.value ? profile(await ctx.loadRegion(selectedRegions[0])) : '';
          url.search = new URLSearchParams({q:query,region,start,end,flags:flagged ? '1' : '0'});
          let count = 0;
          do {
            if (!active()) return;
            const result = await ctx.read(url.href);
            for (const entry of result.records) add(entry,entry.region);
            more = !!result.next;
            if (more) url.searchParams.set('before',result.next);
          } while (more && /^[1-9][0-9]{8}$/.test(query) && ++count < 8);
        } catch (error) {
          if ([401,403].includes(Number(error.status || error.message))) {ctx.denied(null,error);return;}
          missing++;
        }
      }
      if (!active()) return;
      const groups = new Map();
      for (const item of [...found.values()].sort((a,b) => b.time-a.time)) {
        const id = mmsi(item);
        if (!groups.has(id)) groups.set(id,[]);
        groups.get(id).push(item);
      }
      status.textContent = [groups.size + ' ships',found.size + ' reports',more && 'Partial results',
        missing && 'Archive gaps',(!endpoint || local) && !history && 'Map reports'].filter(Boolean).join(' / ');
      const pending = [...groups.entries()];
      function page() {
        for (const [id,group] of pending.splice(0,30)) {
          const label = [group[0].vessel_name,id,group.length,group.some(item => item.flags.length) && '!'].filter(Boolean).join(' / ');
          list.append(button(label,() => {search.value = id;if (endpoint && !history) run(false);else choose(group);}));
        }
        if (pending.length) {
          const more = button('More ships',() => {more.remove();page();});
          list.append(more);
        }
      }
      if (groups.size === 1) choose(groups.values().next().value);
      else page();
    }
    watches();
    search.onkeydown = event => {if (event.key === 'Enter') run(false);};
    scope.onchange = days.onchange = flags.onchange = () => run(false);
    run(false,!search.value);
  }
  ctx.onDetails((body,{row}) => {
    if (mmsi(row)) body.append(button('Ship archive',open));
  });
  ctx.tool('Ship archive',open);
}
