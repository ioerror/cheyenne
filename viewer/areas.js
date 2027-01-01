export function areas(ctx) {
  const {node,button} = ctx;
  const key = 'cheyenne:areas:'+ctx.root.pathname;
  function rows() {
    try {
      return JSON.parse(localStorage.getItem(key)).slice(0,40).filter(r => typeof r?.name==='string' && r.view);
    } catch {return [];}
  }
  function show() {
    const body = ctx.panel('Saved areas');
    const field = node('input');
    field.placeholder = 'Area name';
    field.maxLength = 48;
    field.setAttribute('aria-label','Area name');
    const status = node('small');
    status.setAttribute('role','status');
    function store(list) {
      try {localStorage.setItem(key,JSON.stringify(list));show();}
      catch {status.textContent = 'Cannot save on this device';}
    }
    function save() {
      const name = field.value.trim();
      if (!name) return field.focus();
      const view = ctx.saveView();
      if (!view) return;
      const list = rows();
      if (list.some(r => r.name===name)) return status.textContent = 'Use a different name';
      if (list.length>=40) return status.textContent = 'Remove an area first';
      store([{name,view},...list]);
    }
    field.onkeydown = e => {if (e.key==='Enter') save();};
    const controls = node('div',null,'atlas-row');
    if (ctx.world) controls.append(button('Draw area',() => {
      ctx.close();
      ctx.drawArea();
    }));
    controls.append(button('Save view',save));
    body.append(field,controls,status);
    for (const r of rows()) {
      const line = node('div',null,'atlas-row');
      line.append(button(r.name,() => {
        if (restore(r)) ctx.close();
        else status.textContent = 'Area unavailable';
      }),button('Remove',() => store(rows().filter(a => a.name!==r.name))));
      body.append(line);
    }
  }
  function restore({view}) {
    if (view.region) {
      const r = ctx.regions().find(item => !item.denied && item.id===view.region);
      if (!r || typeof view.hash!=='string' || !view.hash.startsWith('#view=') || view.hash.length>3000) return false;
      const url = new URL(r.url);
      if (url.origin!==location.origin) return false;
      url.hash = view.hash;
      if (location.search.includes('simple')) url.search='?simple';
      if (ctx.world) location.assign(url.href);
      else {
        history.replaceState(null,'',url);
        ctx.restoreView();
      }
      return true;
    }
    if (!ctx.world || !ctx.valid(view.center) || !Number.isFinite(view.zoom) || view.zoom<0 ||
        view.zoom>24 || !Array.isArray(view.disabled) || view.disabled.length>100) return false;
    const b = view.bounds;
    if (b && !(Array.isArray(b) && b.length===4 && b.every(Number.isFinite) && b[0]>=-180 &&
        b[0]<=180 && b[2]>b[0] && b[2]-b[0]<=360 && b[1]>=-90 && b[3]<=90 && b[3]>b[1])) return false;
    ctx.restoreView(view);
    return true;
  }
  ctx.areas = {rows,restore};
  ctx.tool('Saved areas',show);
}
