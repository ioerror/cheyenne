const $ = id => document.getElementById(id);
const phone = document.documentElement.hasAttribute('data-phone');
const query = new URLSearchParams(location.search);
const region = $('region');
const view = $('view');
const panel = $('panel');
const tasks = {verify:'Check files', publish:'Publish map', collect:'Collect reports'};
let writable = false, busy = false, pending, timer;

try {
  document.documentElement.toggleAttribute('data-day', localStorage.getItem('cheyenne:world-theme') === 'day');
} catch {}
if (phone) $('login').remove();
if ([...view.options].some(o => o.value === query.get('view'))) view.value = query.get('view');

function node(tag, text = '', cls = '') {
  const item = document.createElement(tag);
  item.textContent = text;
  if (cls) item.className = cls;
  return item;
}

function control(title, action) {
  const button = node('button', title);
  button.onclick = action;
  return button;
}

function stamp(time) {
  return time ? new Date(time * 1000).toISOString().slice(0,16).replace('T', ' ') + ' UTC' : '-';
}

async function request(args, write = false) {
  const options = {mode:'same-origin', cache:'no-store', redirect:'error'};
  if (write) {
    options.method = 'POST';
    options.headers = {'Content-Type':'application/json', 'X-Cheyenne-Watch':'1'};
    options.body = JSON.stringify(args).replace(/[^ -~]/g, c => '\\u' + c.charCodeAt(0).toString(16).padStart(4,'0'));
  }
  const response = await fetch('../ops.json' + (write ? '' : '?' + new URLSearchParams(args)), options);
  if (response.status === 403) throw Error(phone ? 'Reopen the app.' : 'Check the writer account.');
  if (response.status === 400) throw Error('Check the selection and refresh.');
  if (!response.ok) throw Error('Workspace unavailable.');
  return response.json();
}

function confirm(title, body) {
  if (busy) return;
  pending = {...body, region:region.value};
  $('action').textContent = title + ' / ' + region.value.toUpperCase();
  $('confirm').showModal();
}

$('cancel').onclick = () => $('confirm').close();
$('confirm').onclose = () => $('writer').reset();
$('writer').onsubmit = event => {
  event.preventDefault();
  if (!phone) Object.assign(pending, {user:$('user').value, password:$('password').value});
  $('confirm').close();
  refresh(pending);
  pending = null;
};

function summary(data) {
  const buttons = node('div', '', 'bar');
  if (writable && region.value) {
    for (const task of data.actions) {
      const button = control(tasks[task], () => confirm(tasks[task], {op:'start', task}));
      button.disabled = data.jobs[0]?.status === 'running';
      buttons.append(button);
    }
  }
  panel.append(buttons);
  for (const job of data.jobs) {
    const row = node('article', tasks[job.task] + ' / ' + job.region.toUpperCase() + ' / ' + job.status);
    row.append(node('small', stamp(job.started) + (job.checked ? ' / ' + job.checked + ' checked' : '')));
    panel.append(row);
  }
  if (data.jobs[0]?.status === 'running') timer = setTimeout(() => refresh(), 2500);
}

function cache(data) {
  const size = bytes => (bytes / (1024 * 1024)).toFixed(2) + ' MiB';
  const total = data.files.reduce((sum, file) => sum + file.size, 0);
  panel.append(node('p', data.reports + ' reports / ' + data.sources + ' sources / ' + size(total)));
  const filter = node('input');
  filter.type = 'date';
  filter.setAttribute('aria-label', 'UTC date');
  const list = node('div');
  panel.append(filter, list);
  function show() {
    list.replaceChildren();
    for (const file of data.files) {
      if (filter.value && !stamp(file.time).startsWith(filter.value)) continue;
      const row = node('article', stamp(file.time) + (file === data.files[0] ? ' / Latest' : ''));
      if (file.snapshot) {
        const link = node('a', file.snapshot.split('/').pop() + ' / ' + size(file.size));
        link.href = '../../world/' + region.value + '/' + file.snapshot;
        link.download = region.value + '-' + file.time + '.json';
        const line = node('small');
        line.append(link);
        row.append(line);
      } else row.append(node('small', 'Unavailable'));
      list.append(row);
    }
    if (!list.children.length) list.append(node('p', 'No files for this date.'));
  }
  filter.onchange = show;
  show();
}

function mapLink(area, exclude) {
  const link = node('a', 'Map');
  const map = {bounds:area.bounds, active:area.active, period:'day', layers:[], exclude};
  link.href = '../../world/' + region.value + '/#view=' + encodeURIComponent(JSON.stringify(map));
  return link;
}

function field(parent, title, type = 'text') {
  const label = node('label', title);
  const input = node('input');
  input.type = type;
  label.append(input);
  parent.append(label);
  return input;
}

function areas(data) {
  const form = node('form');
  const name = field(form, 'Area name');
  name.required = true;
  name.maxLength = 60;
  const box = node('div', '', 'bounds');
  const layers = node('div', '', 'bar');
  const bounds = ['West','South','East','North'].map((title,i) => {
    const input = field(box, title, 'number');
    input.step = 'any';
    input.min = data.bounds[i % 2];
    input.max = data.bounds[i % 2 + 2];
    input.required = true;
    return input;
  });
  const active = data.active.map(layer => field(layers, layer, 'checkbox'));
  function edit(area) {
    name.value = area.name || '';
    bounds.forEach((v,i) => v.value = area.bounds[i]);
    active.forEach((v,i) => v.checked = area.active.includes(data.active[i]));
  }
  edit(data);
  form.append(box, layers, node('button', 'Save area'));
  form.onsubmit = event => {
    event.preventDefault();
    confirm('Save ' + name.value, {op:'area', name:name.value.trim(), bounds:bounds.map(v => v.valueAsNumber),
      active:data.active.filter((_,i) => active[i].checked)});
  };
  if (writable) panel.append(form);
  for (const area of data.saved) {
    const row = node('article', area.name);
    const bar = node('div', '', 'bar');
    const board = node('a', 'Board');
    const [w,s,e,n] = area.bounds;
    const ring = [[w,s],[e,s],[e,n],[w,n],[w,s]].join(';');
    board.href = '../#' + new URLSearchParams({area:ring, ll:[(s+n)/2,(w+e)/2],
      z:Math.max(1, Math.log2(250/Math.max(e-w,n-s)))});
    bar.append(mapLink(area, data.exclude), board);
    if (writable) bar.append(control('Edit', () => {edit(area); name.focus();}),
      control('Remove', () => confirm('Remove ' + area.name, {op:'remove', name:area.name})));
    row.append(node('small', area.bounds.join(', ')), bar);
    panel.append(row);
  }
}

function pages(data) {
  const bar = node('div', '', 'bar');
  if (data.page) bar.append(control('Previous', () => refresh(null, data.page - 1)));
  bar.append(node('small', data.count + ' reports'));
  if ((data.page + 1) * 40 < data.count) bar.append(control('Next', () => refresh(null, data.page + 1)));
  panel.append(bar);
}

function reports(data) {
  pages(data);
  for (const item of data.reports) {
    const row = node('article', item.title);
    row.append(node('small', [stamp(item.time), item.source, 'r' + item.revision, item.status].join(' / ')));
    if (data.editable) {
      const details = node('details');
      details.append(node('summary', 'Review'));
      const bar = node('div', '', 'bar');
      const text = field(details, 'Correction');
      text.maxLength = 512;
      const change = (title, status) => control(title, () => {
        if (status === 'corrected' && !text.value.trim()) return text.focus();
        confirm(title + ' / ' + item.source, {op:'review', id:item.id, revision:item.revision,
          reviewed:item.reviewed, status, title:status === 'corrected' ? text.value.trim() : ''});
      });
      bar.append(change('Correct', 'corrected'), change('Verify', 'verified'),
        change('Restore', 'reported'), change('Hide', 'hidden'));
      details.append(bar);
      row.append(details);
    }
    panel.append(row);
  }
}

function traffic(data) {
  const bar = node('div', '', 'bar');
  const session = data.session;
  if (session.status) {
    bar.append(node('span', [session.name, session.status, stamp(session.until)].join(' / ')),
      control('Stop', () => confirm('Stop recording', {op:'record', minutes:0, area:''})));
    if (!data.page) timer = setTimeout(() => refresh(), session.checked ? 60000 : 2500);
  } else if (writable) {
    const area = node('select');
    area.setAttribute('aria-label', 'Recording area');
    area.append(new Option('Whole region', ''));
    for (const a of data.saved) area.append(new Option(a.name, a.name));
    bar.append(area);
    for (const minutes of [15, 60]) bar.append(control(minutes + ' min', () =>
      confirm('Record cached positions for ' + minutes + ' min', {op:'record', minutes, area:area.value})));
  }
  panel.append(bar);
  pages(data);
  if (data.reports.length) {
    const link = node('a', 'Save page as JSON');
    link.href = '../ops.json?' + new URLSearchParams({op:'traffic', region:region.value, page:data.page});
    link.download = region.value + '-positions-' + data.page + '.json';
    panel.append(link);
  }
  for (const r of data.reports) {
    const row = node('article', [r.identity, r.name, r.source].filter(Boolean).join(' / '));
    row.append(node('small', [stamp(r.observed), r.lat, r.lon].join(' / ')));
    panel.append(row);
  }
}

function sources(data) {
  const bar = node('div', '', 'bar');
  panel.append(bar);
  if (!data.sources.length) return panel.append(node('p', 'No sources.'));
  const inputs = data.sources.map(source => {
    const row = node('article');
    const line = node('div', '', 'bar');
    const check = field(line, source.name || source.id, 'checkbox');
    check.checked = !data.exclude.includes(source.id);
    check.disabled = !writable;
    const state = source.failed ? 'Failed' : source.success ? (source.count ?? '-') + ' reports' : 'No check';
    row.append(line, node('small', [source.category, state, stamp(source.success), source.license].filter(Boolean).join(' / ')));
    panel.append(row);
    return check;
  });
  if (writable) bar.append(control('Save selection', () => {
    const exclude = data.sources.filter((_,i) => !inputs[i].checked).map(s => s.id);
    confirm('Update map, review, and recording sources', {op:'select', exclude, previous:data.exclude});
  }));
  bar.append(mapLink(data, data.exclude));
}

const render = {summary, cache, areas, reports, traffic, sources};

async function refresh(body, page = 0) {
  if (busy) return;
  busy = true;
  clearTimeout(timer);
  region.disabled = view.disabled = $('reload').disabled = true;
  $('status').textContent = 'Loading...';
  try {
    if (body) await request(body, true);
    const data = await request({op:'summary'});
    writable = data.writable;
    const current = region.value || query.get('region');
    region.replaceChildren(...data.regions.map(id => new Option(id.toUpperCase(), id)));
    if (data.regions.includes(current)) region.value = current;
    panel.replaceChildren();
    $('status').textContent = region.value ? '' : 'No regional maps.';
    if (!region.value) return;
    const params = {op:view.value, region:region.value};
    if (page) params.page = page;
    history.replaceState(null, '', '?' + new URLSearchParams({region:region.value, view:view.value}));
    render[view.value](view.value === 'summary' ? data : await request(params));
  } catch (error) {
    $('status').textContent = error.message;
  } finally {
    busy = false;
    region.disabled = view.disabled = $('reload').disabled = false;
  }
}

region.onchange = view.onchange = $('reload').onclick = () => refresh();
refresh();
