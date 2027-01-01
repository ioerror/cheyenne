const $ = selector => document.querySelector(selector);
const world = '/dynamic/world/';
const region = location.pathname.match(/^\/dynamic\/world\/([^/]+)\/$/)?.[1];

async function request(change) {
  const options = {mode: 'same-origin', cache: 'no-store', redirect: 'error'};
  if (change) Object.assign(options, {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(change),
  });
  const reply = await fetch('/api/phone', options);
  if (!reply.ok) throw Error('Cannot update the data. Try again.');
  return await reply.json();
}

function link(text, href) {
  const a = document.createElement('a');
  a.textContent = text;
  a.href = href;
  return a;
}

const menu = $('#options-menu') || $('#world-options') || (region && $('#legend'));
export const online = menu ? request().then(data => data.online === true, () => false) : Promise.resolve(false);

if ($('#boot')) {
  $('#globe').addEventListener('webglcontextlost', () => {
    if (!window.cheyenne) location.replace(world + '?simple&fallback');
  }, {capture: true, once: true});
  $('.boot-box').append(link('Open the flat map', world + '?simple'));
  $('.brand h1').replaceChildren(link('REGIONS', world));
} else if ($('#world-options')) {
  const board = link('Board', '/');
  board.className = 'tag';
  $('#topbar > .tag')?.replaceWith(board);
  if (new URLSearchParams(location.search).has('fallback')) {
    const status = document.createElement('p');
    status.textContent = 'The globe could not start. The flat map is open.';
    menu.prepend(status);
    fetch('/api/ais/areas').then(reply => reply.json()).then(data => {
      if (Number.isInteger(data.points)) status.textContent += ' Saved AIS positions: ' + data.points;
    }).catch(() => { status.textContent += ' The AIS archive is unavailable.'; });
  }
}

if (menu) {
  const label = document.createElement('label');
  label.id = 'phone-network';
  const toggle = document.createElement('input');
  toggle.type = 'checkbox';
  toggle.disabled = true;
  label.append(toggle, 'Live data');
  const update = document.createElement('button');
  update.textContent = 'Update region';
  update.hidden = true;
  const notice = document.createElement('span');
  notice.setAttribute('role', 'status');
  menu.prepend(label, update, notice);
  function show(enabled) {
    toggle.checked = enabled;
    toggle.disabled = false;
    update.hidden = !region || !enabled;
  }
  online.then(show);
  async function apply(change) {
    toggle.disabled = update.disabled = true;
    notice.textContent = 'Updating...';
    try {
      await request(change);
      location.reload();
    } catch (error) {
      try {
        show((await request()).online);
        update.disabled = false;
        notice.textContent = error.message;
      } catch {
        notice.textContent = 'Live data status unknown. Reload the page.';
      }
    }
  }
  toggle.onchange = () => apply({online: toggle.checked});
  update.onclick = () => apply({region});
}
