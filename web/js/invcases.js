import { h } from './util.js';
import { text, wrap } from './cardkit.js';

const endpoint = '/dynamic/flights/cases.json';
const stamp = t => new Date(t * 1000).toISOString().slice(0, 19).replace('T', ' ') + ' UTC';
const pointLabel = p => p && p[1].toFixed(5) + ', ' + p[0].toFixed(5);

function trace(item) {
  const { entry, created, sha256 } = item;
  const row = entry.evidence?.report;
  const canvas = h('canvas', { width: 1280, height: 720 });
  const g = canvas.getContext('2d');
  g.fillStyle = '#09181f';
  g.fillRect(0, 0, canvas.width, canvas.height);
  const title = row?.title || entry.title;
  const detail = [stamp(row?.time || created), pointLabel(row?.point || entry.point), row?.source].filter(Boolean).join(' / ');
  text(g, detail, 50, 64, 24, '#8cd5d3');
  wrap(g, title, 1180, 2, 38).forEach((line, i) => text(g, line, 50, 135 + i * 49, 38, '#ffffff'));
  wrap(g, entry.note, 1180, 9, 29).forEach((line, i) => text(g, line, 50, 258 + i * 40, 29, '#d7e2e8'));
  const credit = row?.credits?.map(c => [c.name, c.license].filter(Boolean).join(' / ')).join(', ');
  text(g, wrap(g, credit || entry.title, 1180, 1, 21)[0], 50, 634, 21, '#8cd5d3');
  text(g, 'SHA-256  ' + sha256, 50, 677, 21, '#b8c5cd');
  return { kind: 'case', title, detail, canvas, record: item };
}

async function request(path, change) {
  const options = { mode: 'same-origin', cache: 'no-store', redirect: 'error' };
  if (change) {
    options.method = 'POST';
    options.headers = { 'Content-Type': 'application/json', 'X-Cheyenne-Watch': '1' };
    options.body = JSON.stringify(change).replace(/[^ -~]/g, c => '\\u' + c.charCodeAt(0).toString(16).padStart(4, '0'));
    if (options.body.length > 4096) throw Error('Shorten the note.');
  }
  const reply = await fetch(endpoint + path, options);
  if (reply.status === 403) throw Error('Check the writer account.');
  if (reply.status === 404 && change) throw Error('The saved report is unavailable.');
  if (!reply.ok) throw Error('Cannot open this case.');
  return reply.json();
}

export function caseTools(current, addTrace) {
  const native = document.documentElement.hasAttribute('data-phone');
  if (!native && !document.documentElement.hasAttribute('data-hosted')) return null;
  const label = native ? 'Saved cases' : 'Shared cases';
  const details = h('details', null, h('summary', null, label));
  const content = h('div', { class: 'inv-block', style: { gridTemplateColumns: 'minmax(0, 1fr)' } });
  details.append(content);
  const status = h('span', { role: 'status' });
  const action = (name, fn) => h('button', { onclick: async e => {
    const button = e.currentTarget;
    button.disabled = true;
    status.textContent = '';
    try { await fn(); } catch (error) { status.textContent = error.message; }
    finally { button.disabled = false; }
  } }, name);

  function write(title = '', selected) {
    const field = (name, maxlength, type = 'text') => h('input', {
      placeholder: name, 'aria-label': name, required: true, type, maxlength, autocomplete: 'off',
    });
    const name = field('Case name', 80), note = field('New case note', 480);
    const user = field('Writer name', 96), password = field('Writer password', 256, 'password');
    name.value = title;
    const fields = [name, note, ...(native ? [] : [user, password])];
    const { S, map } = window.cheyenne;
    const center = S.target || map.getCenter().wrap().toArray();
    const pins = [...current.traces.values()].map(t => t.record).filter(Boolean);
    if (selected) pins.unshift(selected);
    const source = h('select', { 'aria-label': 'Case evidence' }, new Option('Map / ' + pointLabel(center), ''),
      pins.map(({ entry, sha256 }, i) => new Option((entry.evidence?.report.title || entry.title) + ' / ' + sha256.slice(0, 12), String(i))));
    if (selected) source.value = '0';
    const submit = action(native ? 'Save case note' : 'Share case note', async () => {
      if (!fields.every(f => f.reportValidity())) return;
      const pin = pins[source.value]?.entry;
      const change = { title: name.value.trim(), note: note.value.trim() };
      if (pin?.evidence) {
        const { region, snapshot, id } = pin.evidence;
        change.reference = { region, snapshot, id };
      } else change.point = pin?.point || center;
      if (!native) Object.assign(change, { user: user.value, password: password.value });
      password.value = '';
      const result = await request('', change);
      content.replaceChildren(action('Open case', () => list(result.case, change.title)), status);
      status.textContent = 'Saved';
    });
    content.replaceChildren(action(label, () => list()), source, ...fields, submit, status);
  }

  async function list(thread, title, before) {
    const query = new URLSearchParams();
    if (thread) query.set('case', thread);
    if (before) query.set('before', before);
    const { items, next } = await request('?' + query);
    content.replaceChildren(thread || before ? action(label, () => list()) : action('New case', () => write()), status);
    if (thread) content.append(action('Add note', () => write(title)));
    for (const item of items) {
      if (!thread) {
        content.append(action(item.title + ' (' + item.count + ')', () => list(item.case, item.title)));
        continue;
      }
      const { entry, sha256 } = item;
      const pinned = [...current.traces.values()].some(t => t.record?.sha256 === sha256);
      const pin = action(pinned ? 'Pinned' : 'Pin to investigation', async () => {
        await addTrace(trace(item), current);
        pin.replaceWith(h('span', null, 'Pinned'));
      });
      pin.disabled = pinned;
      content.append(h('section', { class: 'inv-block', style: { overflowWrap: 'anywhere' } },
        h('b', null, entry.evidence?.report.title || entry.title), entry.note,
        h('small', null, stamp(item.created), ' / ', sha256.slice(0, 16)), pin,
        action('Annotate', () => write(entry.title, item))));
    }
    if (next) content.append(action('Earlier', () => list(thread, title, next)));
  }

  details.ontoggle = () => {
    content.replaceChildren();
    if (details.open) {
      status.textContent = '';
      content.append(status);
      list().catch(error => { status.textContent = error.message; });
    }
  };
  return details;
}
