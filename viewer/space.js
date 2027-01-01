import {h} from './util.js';

const topics = {iod:'Optical sightings',radio:'Radio downlinks',flash:'Flash periods',laser:'Laser ranges',
  discos:'ESA DISCOS'};
const link = (href,label) => h('a',{href,rel:'noopener noreferrer',target:'_blank'},label);
const stamp = row => row.utc || row.updated || '';
const field = (label,value) => value == null ? [] : [h('dt',{},label),h('dd',{},value)];
const unit = (value,suffix) => value == null ? null : value+' '+suffix;
const archive = /^https:\/\/www\.satobs\.org\/seesat\/[A-Z][a-z]{2}-\d{4}\/\d{4}\.html$/;
const citations = {
  discos:/^https:\/\/discosweb\.esoc\.esa\.int\/api\/objects\?filter=eq\(satno,[1-9]\d{0,5}\)$/,
  laser:/^https:\/\/edc\.dgfi\.tum\.de\/en\/data\/npt2\/[1-9]\d{0,9}\/$/,
  radio:/^https:\/\/db\.satnogs\.org\/api\/transmitters\/$/,
  iod:archive, flash:archive
};

function comparePeriods(rows) {
  const last = new Map();
  for (const entry of rows) {
    if (entry.kind !== 'flash') continue;
    const later = last.get(entry.row.piece);
    if (later && later.row.utc !== entry.row.utc) later.previous = entry;
    last.set(entry.row.piece,entry);
  }
}

function details(kind,row,previous) {
  if (kind === 'discos') return [
    field('Class',row.objectClass),field('Mission',row.mission),field('Mass',unit(row.mass,'kg')),
    field('Shape',row.shape),field('Height',unit(row.height,'m')),field('Width',unit(row.width,'m')),
    field('Depth',unit(row.depth,'m')),field('Diameter',unit(row.diameter,'m')),field('Span',unit(row.span,'m'))
  ];
  if (kind === 'laser') return [
    field('Slant range',row.range_m.toFixed(3)+' m'),field('Station',row.station),
    field('Round trip',unit(row.tof_s,'s')),field('Clock event',row.epoch),
    field('Time scatter',unit(row.rms_ps,'ps RMS')),field('Returns',row.shots),
    field('Window',unit(row.window_s,'s')),field('Revision',row.revision)
  ];
  if (kind === 'flash') {
    const fields = [field('Flash period',unit(row.period,'s')),field('Period error',unit(row.periodError,'s')),
      field('Cycles',row.cycles),field('Duration',unit(row.duration,'s'))];
    if (previous) {
      const old = previous.row, ratio = row.period/old.period;
      fields.push(field('Previous',link(previous.href,old.period+' s / '+old.utc.slice(0,10))),
        field('Change',((ratio-1)*100).toFixed(1)+'%'));
      if (Math.abs(ratio-1)>=0.05 && [row,old].every(r => r.cycles>=3 && r.periodError != null) &&
          Math.abs(row.period-old.period)>row.periodError+old.periodError) {
        fields.push(field('Review',Math.abs(Math.max(ratio,1/ratio)-2)<0.04 ? 'Near 2:1' : 'Check for tumbling'));
      }
    }
    return fields;
  }
  if (kind === 'radio') {
    const band = row.low === row.high ? [row.low] : [row.low,row.high];
    return [field('Downlink',band.map(hz => hz/1e6).join(' - ')+' MHz'),
      field('Mode',row.mode),field('Status',row.status+(row.unconfirmed ? ' / unconfirmed' : ''))];
  }
  if (kind === 'iod') return [
    field(row.frame,row.x+'\u00b0 / '+row.y+'\u00b0'),field('Epoch',row.epoch),
    field('Station',row.station),field('Time error',unit(row.timeError,'s')),
    field('Angle error',unit(row.angleError,'arcsec'))
  ];
}

function infer(rows,objects) {
  const ids = new Map(), pieces = new Map(), found = new Map(), matches = new Map();
  for (const item of objects) {
    ids.set(item.norad,ids.has(item.norad) ? null : item);
    if (item.piece) pieces.set(item.piece,pieces.has(item.piece) ? null : item);
  }
  for (const {kind,row} of rows) {
    if (kind === 'iod' && row.norad >= 90000) continue;
    const item = row.norad ? ids.get(row.norad) : pieces.get(row.piece);
    if (!item || item.conflict || (row.piece && row.piece !== item.piece)) continue;
    const basis = [row.norad && 'NORAD',row.piece && 'COSPAR'].filter(Boolean).join(' + ');
    if (!basis) continue;
    matches.set(row,item.norad);
    found.set(kind+':'+item.norad,{kind,row,item,basis});
  }
  return {list:[...found.values()],matches};
}

export function spaceRecords(readAsset,catalog,showOrbit) {
  const enabled = document.getElementById('map').hasAttribute('data-orbit-records');
  if (!enabled) return;
  const read = () => readAsset('records.json');
  const dialog = h('dialog',{id:'space-records','aria-label':'Satellite records'});
  const close = h('button',{'aria-label':'Close records',onclick:() => dialog.close()},'Done');
  const list = h('div',{id:'space-list'});
  const total = h('span',{id:'space-count',role:'status'});
  const search = h('input',{type:'search',placeholder:'ID or COSPAR','aria-label':'Search records',oninput:reset});
  const select = h('select',{'aria-label':'Record type',onchange:reset});
  const more = h('button',{onclick:() => render(offset+20)},'Next');
  const back = h('button',{onclick:() => render(offset-20)},'Previous');
  const credit = h('div',{id:'space-credit'});
  let rows, identities, target, request, offset = 0;
  const scope = h('button',{onclick:() => {target=null;reset();}});
  dialog.append(h('div',{class:'sv-row'},h('h2',{},'Records'),close),
    h('div',{id:'space-controls'},select,search),scope,credit,list,
    h('div',{class:'sv-row'},back,total,more));

  function card({row,kind,href,item,basis,previous}) {
    if (item) return h('article',{},h('b',{},item.name),
      h('div',{},'NORAD '+item.norad+' / '+item.piece),
      h('div',{},topics[kind]+' / '+basis),
      h('button',{onclick:() => {dialog.close();showOrbit(item);}},'Predicted orbit'));
    if (kind === 'radio') href = 'https://db.satnogs.org/satellite/'+encodeURIComponent(row.sat)+'/';
    if (kind === 'discos') href = 'https://discosweb.esoc.esa.int/objects/'+encodeURIComponent(row.discos);
    const label = kind === 'iod' ? 'Reported ID ' : 'NORAD ';
    return h('article',{},
      h('div',{class:'sv-row'},h('b',{},[row.norad && label+row.norad,row.piece].filter(Boolean).join(' / ')),
        link(href,'Source \u2197')),
      kind === 'discos' ? h('b',{},row.name || 'DISCOS '+row.discos) :
        h('time',{},row.utc ? row.utc.replace('T',' ').replace('Z',' UTC') : 'Updated '+row.updated),
      h('dl',{},details(kind,row,previous)));
  }

  function render(start) {
    if (!rows) return;
    const kind = select.value, term = search.value.trim().toUpperCase();
    const records = kind === 'inferred' ? identities.list : rows.filter(entry => entry.kind === kind);
    const hits = records.filter(({row,item}) => (!target || identities.matches.get(row) === target.norad) &&
      (!term || [row.norad,row.piece,row.name,item?.name,row.mode,row.low/1e6].some(v => v && String(v).toUpperCase().includes(term))));
    offset = Math.max(0,Math.min(start,hits.length));
    const page = hits.slice(offset,offset+20);
    back.disabled = !offset;
    more.disabled = offset+page.length >= hits.length;
    total.textContent = hits.length ? (offset+1)+'-'+(offset+page.length)+' / '+hits.length : '0 records';
    scope.hidden = !target;
    if (target) scope.textContent = 'NORAD '+target.norad+' / Show all';
    credit.textContent = kind === 'inferred' ? 'Inferred from catalog IDs' : 'Measured / SeeSat-L';
    if (kind === 'discos') credit.replaceChildren(
      link('https://discosweb.esoc.esa.int/',records.length ? 'Object data / ESA DISCOS' : 'ESA DISCOS / Sign in'),
      records.length ? '' : ' / No cached records');
    if (kind === 'laser') credit.replaceChildren('Measured / ',
      link('https://ilrs.gsfc.nasa.gov/about/cite.html','ILRS / EUROLAS Data Center'));
    if (kind === 'radio') credit.replaceChildren(
      link('https://db.satnogs.org/about/','SatNOGS DB contributors'),
      ' / Filtered / ',link('https://creativecommons.org/licenses/by-sa/4.0/','CC BY-SA 4.0'));
    search.placeholder = kind === 'radio' ? 'ID, mode, MHz' : 'ID or COSPAR';
    list.replaceChildren(...page.map(card));
    list.scrollTop = 0;
  }
  function reset() {render(0);}

  async function open(filter) {
    target = filter;
    search.value = '';
    scope.hidden = true;
    back.disabled = more.disabled = true;
    total.textContent = 'Loading...';
    dialog.showModal();
    const token = request = {};
    try {
      if (!rows) {
        const data = await read();
        if (token !== request) return;
        const entries = [];
        for (const {kind,source,rows:reports} of data) {
          if (!Object.hasOwn(topics,kind) || !citations[kind].test(source)) throw Error();
          for (const row of reports) entries.push({kind,row,href:source});
        }
        rows = entries.sort((a,b) => stamp(b.row).localeCompare(stamp(a.row)));
        comparePeriods(rows);
      }
      identities = infer(rows,catalog());
      const types = Object.keys(topics).filter(k => k === 'discos' || rows.some(r => r.kind === k));
      const initial = target && types.find(k => rows.some(r => r.kind === k && identities.matches.get(r.row) === target.norad));
      select.replaceChildren(...types.map(k => h('option',{value:k},topics[k])),
        h('option',{value:'inferred'},'Inferred identities'));
      select.value = initial || types[0];
      reset();
    } catch {
      rows = null;
      total.textContent = 'Records unavailable';
    }
  }
  function clear() {
    request = rows = identities = target = null;
    if (dialog.open) dialog.close();
    list.replaceChildren();
    select.replaceChildren();
    credit.textContent = '';
    search.value = '';
  }
  dialog.onclose = () => {
    if (dialog.open) return;
    request = target = identities = null;
    list.replaceChildren();
    credit.textContent = '';
  };
  return {dialog,clear,button:h('button',{id:'sky-records',onclick:() => open()},'Records'),
    forObject:(norad,piece) => h('button',{id:'sky-object-records',onclick:() => open({norad,piece})},'Records for this object')};
}
