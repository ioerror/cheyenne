export function cases(ctx) {
  const {node,button} = ctx;
  const local = document.documentElement.hasAttribute('data-phone');
  const endpoint = document.documentElement.dataset.areas ||
    (location.pathname.startsWith('/dynamic/world/') && document.getElementById('world-flight-log') ?
      '/dynamic/world/flights/areas.json' : '');
  const api = endpoint && new URL('cases.json',new URL(endpoint,location.href));
  if (api) api.username = api.password = '';
  const utc = stamp => new Date(stamp*1000).toISOString().slice(0,19).replace('T',' ') + ' UTC';
  function download(items) {
    const link = node('a');
    link.download = 'case.json';
    link.href = URL.createObjectURL(new Blob([JSON.stringify({version:1,items},null,2)],{type:'application/json'}));
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href),30000);
  }
  function field(placeholder,maxLength,type = 'text') {
    const input = node('input');
    Object.assign(input,{type,placeholder,maxLength,required:true,autocomplete:'off'});
    input.setAttribute('aria-label',placeholder);
    return input;
  }
  function show(items,local,partial = false) {
    const panel = ctx.panel(local ? 'Local file' : items[0].entry.title);
    const actions = node('div',null,'atlas-row');
    actions.append(button('Cases',open),button(partial ? 'Export page' : 'Export JSON',() => download(items)));
    if (!local) actions.append(button('Add note',() => compose(items[0].entry.title)));
    panel.append(actions);
    for (const {entry,created,sha256} of items) {
      const row = entry.evidence?.report;
      const point = row?.point || entry.point;
      const item = node('section',null,'atlas-stack');
      item.append(node('b',entry.title),node('p',entry.note));
      if (row) item.append(node('small',[row.title,row.source,row.identity,row.time && utc(row.time),
        ...((row.credits || []).map(s => [s.name,s.license].filter(Boolean).join(' / ')))].filter(Boolean).join(' / ')));
      if (ctx.valid(point)) item.append(button('Map ' + point[1].toFixed(4) + ', ' + point[0].toFixed(4),() => {
        ctx.inspect({title:row?.title || entry.title,source:row?.source,identity:row?.identity,
          time:row?.time || created,geometry:{type:'Point',coordinates:point},caseNote:entry.note});
      }));
      const summary = node('small','Saved ' + utc(created));
      item.append(summary);
      if (sha256) item.append(node('code',sha256.slice(0,16)));
      panel.append(item);
    }
    return panel;
  }
  function compose(title = '') {
    const panel = ctx.panel(api ? 'Add to case' : 'Save map note');
    const chosen = ctx.selected();
    const row = chosen?.row;
    const point = row?.geometry?.coordinates || ctx.map()?.center();
    if (!ctx.valid(point)) {panel.append(node('p','Select a point.'));return;}
    const name = field('Case name',80);
    name.value = title;
    const note = field('Map note',480);
    const user = field('Writer name',96);
    const password = field('Writer password',256,'password');
    const status = node('p');
    status.setAttribute('role','status');
    const pin = point.map(n => Number(n.toFixed(6)));
    const ref = api && chosen?.region && !row.archived && row.id && row.source && row.time;
    const label = ref ? 'Report' : 'Map point';
    const place = node('small',[label,row?.title,pin[1]+', '+pin[0]].filter(Boolean).join(' / '));
    panel.append(name,place,note);
    if (api && !local) panel.append(user,password);
    const save = button(api ? (local ? 'Save case' : 'Share with readers') : 'Export JSON',async () => {
      if (![name,note,...(api && !local ? [user,password] : [])].every(i => i.reportValidity())) return;
      const entry = {title:name.value.trim(),note:note.value.trim(),point:pin};
      if (!api) {
        if (row?.source && row.title) {
          const report = {title:row.title,source:row.source,time:row.time,identity:row.identity,point:pin};
          entry.evidence = {report,id:row.id,region:chosen.region?.id};
        }
        return download([{entry,created:Math.floor(Date.now()/1000)}]);
      }
      save.disabled = true;
      status.textContent = '';
      const credentials = local ? {} : {user:user.value,password:password.value};
      password.value = '';
      try {
        if (ref) {
          const region = await ctx.loadRegion(chosen.region);
          const data = region.current;
          const original = data?.events.find(r => r.id === row.id && r.source === row.source && r.time === row.time &&
            r.geometry?.coordinates?.every((v,k) => v === point[k]));
          const path = data?.received ? region.data.history?.find(h => h.time === data.received)?.snapshot : region.latest.snapshot;
          const match = /^data\/snapshots\/([0-9a-f]{16})\.json$/.exec(path);
          if (!original || !match) {status.textContent = 'Select the report again.';return;}
          delete entry.point;
          entry.reference = {id:original.id,region:new URL(region.url).pathname.split('/').filter(Boolean).pop(),snapshot:match[1]};
        }
        if (!panel.isConnected) return;
        const body = JSON.stringify({...entry,...credentials}).replace(/[^\x00-\x7f]/g,c =>
          '\\u' + c.charCodeAt(0).toString(16).padStart(4,'0'));
        if (body.length > 4096) {status.textContent = 'Shorten the note.';return;}
        const response = await fetch(api,{method:'POST',mode:'same-origin',referrerPolicy:'same-origin',cache:'no-store',redirect:'error',
          headers:{'Content-Type':'application/json','X-Cheyenne-Watch':'1'},body});
        if (response.status === 401) return ctx.denied(null,response);
        if (!response.ok) {
          status.textContent = response.status === 403 ? 'Check the writer account.' :
            response.status === 404 ? 'Report expired. Select it again.' : 'Cannot save this entry.';
          return;
        }
        const result = await response.json();
        if (panel.isConnected) list(result.case);
      } catch {status.textContent = 'Cannot save this entry.';}
      finally {save.disabled = false;}
    });
    panel.append(save,status);
    if (title) note.focus();
    else name.focus();
  }
  async function list(thread) {
    let panel = ctx.panel('Shared cases');
    if (!thread) panel.append(button('New case',() => compose()));
    const status = node('small','Loading...');
    panel.append(status);
    async function read(before) {
      const url = new URL(api);
      if (thread) url.searchParams.set('case',thread);
      if (before) url.searchParams.set('before',before);
      try {
        const {items,next} = await ctx.read(url.href);
        if (!panel.isConnected) return;
        status.remove();
        if (thread && items.length) panel = show(items,false,!!(before || next));
        else for (const r of items) panel.append(button(r.title+' / '+r.count,() => list(r.case)));
        if (!items.length) panel.append(node('small','No entries'));
        if (next) {
          const more = button('Older entries',() => {more.remove();read(next);});
          panel.append(more);
        }
      } catch (error) {
        ctx.denied(null,error);
        status.textContent = 'Cases unavailable.';
        panel.append(status);
      }
    }
    read();
  }
  function open() {
    if (api) return list();
    const panel = ctx.panel('Case files');
    const status = node('small');
    const file = node('input');
    Object.assign(file,{type:'file',accept:'application/json,.json'});
    file.setAttribute('aria-label','Open case file');
    file.onchange = async () => {
      try {
        const selected = file.files[0];
        if (!selected || selected.size > 1048576) throw Error();
        const {version,items} = JSON.parse(await selected.text());
        if (version !== 1 || !Array.isArray(items) || !items.length || items.length > 50 ||
            !items.every(({entry,created}) => typeof entry?.title === 'string' && typeof entry.note === 'string' &&
              entry.title.length <= 80 && entry.note.length <= 480 &&
              Number.isSafeInteger(created) && created > 0 && created < 253402300800)) throw Error();
        for (const {entry,sha256} of items) {
          const r = entry.evidence?.report;
          if (!ctx.valid(entry.point || r?.point) || (sha256 && !/^[0-9a-f]{64}$/.test(sha256)) ||
              (r && (typeof r.title !== 'string' || typeof r.source !== 'string' ||
                (r.time != null && (!Number.isSafeInteger(r.time) || r.time < 0 || r.time >= 253402300800)) ||
                (r.credits && !Array.isArray(r.credits))))) throw Error();
        }
        if (panel.isConnected) show(items,true);
      } catch {status.textContent = 'Check the case file.';}
    };
    panel.append(button('Save map note',() => compose()),node('small','Open case file'),file,status);
  }
  ctx.onDetails((body,{row}) => {
    if (row.caseNote) body.append(node('p',row.caseNote));
    body.append(button(api ? 'Add to case' : 'Save map note',() => compose()));
  });
  ctx.tool(api ? 'Shared cases' : 'Case files',open);
}
