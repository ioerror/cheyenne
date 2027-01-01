function summarize(data,now) {
  const sources = data.sources || [], traffic = {};
  for (const [type,label] of [['aviation','Aircraft'],['maritime','Ships']]) {
    const feeds = sources.filter(r => r.category === type);
    if (!feeds.length) continue;
    const complete = feeds.every(s => s.success && !s.error && now-s.success <= (s.max_age || 2*s.interval+120) &&
      !(data.coverage || []).some(c => c.source === s.id && !['ok','empty'].includes(c.status)));
    const ids = new Set((data.events || []).filter(r => r.category === type && r.metric === 'transport' &&
      !r.stale && !r.last_seen && !r.ground && r.time<=now &&
      feeds.some(s => s.id === r.source && now-r.time <= (s.max_age || 2*s.interval+120))).map(r => r.identity || r.id));
    traffic[label] = complete ? ids.size : null;
  }
  const notices = {};
  for (const n of data.airspace?.notices || []) {
    if (n.number && n.starts <= now && (n.permanent || n.ends > now)) notices[n.number] = n.ends || 0;
  }
  return {time:now,traffic,notices,failed:sources.filter(s => s.error).map(s => s.name || s.id)};
}

export function changes(ctx) {
  const {node,button} = ctx;
  const previous = new Map(), latest = new Map();
  const key = id => 'cheyenne:change:'+ctx.root.pathname+id;
  function collect() {
    if (ctx.replayTime()) return;
    for (const r of ctx.regions()) {
      if (r.denied) {
        previous.delete(r.id);
        latest.delete(r.id);
        try {localStorage.removeItem(key(r.id));} catch {}
        continue;
      }
      const time = r.latest?.generated;
      if (!r.data || !time || latest.get(r.id)?.time === time) continue;
      if (!previous.has(r.id)) {
        let saved;
        try {saved = JSON.parse(localStorage.getItem(key(r.id)));} catch {}
        previous.set(r.id,saved?.time <= time && saved.traffic && saved.notices && Array.isArray(saved.failed) ? saved : null);
      }
      latest.set(r.id,summarize(r.data,time));
    }
  }
  ctx.onUpdate(collect);
  function notes(r) {
    const old = previous.get(r.id), current = latest.get(r.id);
    if (!current || r.denied) return [];
    const items = [];
    if (old) {
      for (const [type,count] of Object.entries(current.traffic)) {
        const last = old.traffic[type];
        if (count === null && Number.isFinite(last)) items.push(type+' / Partial coverage');
        if (Number.isFinite(count) && Number.isFinite(last) && Math.abs(count-last)>=Math.max(3,last/4)) {
          items.push(type+' / '+last+' to '+count);
        }
      }
      for (const [code,end] of Object.entries(current.notices)) {
        if (old.notices[code] !== end) items.push((code in old.notices ? 'Updated ' : 'New ')+code);
      }
      for (const [code,end] of Object.entries(old.notices)) {
        if (!(code in current.notices) && end && end<=current.time) items.push('Ended '+code);
      }
      for (const source of current.failed) if (!old.failed.includes(source)) items.push(source+' unavailable');
      for (const source of old.failed) if (!current.failed.includes(source)) items.push(source+' resumed');
    }
    for (const b of r.data.baselines || []) if (['low','high'].includes(b.status)) {
      items.push((b.category==='aviation'?'Aircraft':'Ships')+' / '+b.status+' activity');
    }
    return items;
  }
  ctx.changes = notes;
  ctx.tool('What changed?',() => {
    const panel = ctx.panel('What changed?');
    collect();
    let ready = false, saved = false;
    for (const r of ctx.regions()) {
      const old = previous.get(r.id);
      if (r.denied || !r.data || !latest.has(r.id)) continue;
      try {
        localStorage.setItem(key(r.id),JSON.stringify(latest.get(r.id)));
        saved = true;
      } catch {}
      const entries = notes(r);
      if (old) ready = true;
      const fresh = old ? (r.data.events || []).filter(e => e.time>old.time &&
        ['internet','news','power','hazards','advisory'].includes(e.category)) : [];
      if (!entries.length && !fresh.length) continue;
      panel.append(node('h3',r.name),node('small',old ? 'Since '+ctx.archive.stamp(old.time) : 'Recent activity'));
      for (const entry of entries) panel.append(node('p',entry));
      for (const row of fresh.sort((a,b) => b.time-a.time).slice(0,8)) {
        panel.append(button(row.title,() => ctx.inspect(row,r)));
      }
    }
    if (!panel.childElementCount) panel.append(node('p',ready?'No significant changes':saved?'Comparison saved':'No saved comparison'));
  });
}
