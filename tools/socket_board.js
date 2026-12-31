async function checkSocketBoard() {
  let step = 'boot';
  const check = value => { if (!value) throw Error(step); };
  const read = async (path, options) => {
    const response = await fetch(path, {mode: 'same-origin', redirect: 'error', cache: 'no-store', ...options});
    check(response.ok);
    return response;
  };
  const request = item => new Promise((resolve, reject) => {
    item.onsuccess = () => resolve(item.result);
    item.onerror = item.onblocked = reject;
  });
  async function run() {
    while (!window.cheyenne || document.getElementById('boot')) await new Promise(done => setTimeout(done, 50));
    step = 'origin';
    check(location.origin === 'cheyenne://localhost');
    step = 'webgl';
    const {map} = window.cheyenne;
    const canvas = map.getCanvas();
    const gl = canvas.getContext('webgl2') || canvas.getContext('webgl');
    check(gl && !gl.isContextLost() && canvas.width && canvas.height && map.getSource('cy-sats'));
    step = 'get';
    check((await (await read('/api/phone')).json()).online === false);
    step = 'post';
    const reply = await read('/api/phone', {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{"online":false}',
    });
    check((await reply.json()).online === false);
    step = 'watch';
    const action = {action: 'add', kind: 'flight', value: 'ABC123'};
    await read('/dynamic/flights/change.json', {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(action),
    });
    check((await (await read('/dynamic/flights/data.json?op=list')).json()).watches[0].value === action.value);
    step = 'world';
    const root = '/dynamic/world/';
    check((await (await read(root + 'world-assets/land.geojson')).json()).type === 'MultiPolygon');
    const index = await (await read(root)).text();
    const link = index.match(/href="\.\/([a-z0-9][a-z0-9_-]{0,62})\/" data-lon=/);
    check(link);
    step = 'region';
    const folder = root + link[1] + '/';
    const {snapshot} = await (await read(folder + 'data/latest.json')).json();
    check(/^data\/snapshots\/[a-f0-9]{16}\.json$/.test(snapshot));
    check((await (await read(folder + snapshot)).json()).region.id === link[1]);
    step = 'database';
    const open = indexedDB.open('cheyenne-socket-test', 1);
    open.onupgradeneeded = () => open.result.createObjectStore('probe');
    const db = await request(open);
    try {
      const value = Date.now();
      await request(db.transaction('probe', 'readwrite').objectStore('probe').put(value, 'value'));
      check(await request(db.transaction('probe').objectStore('probe').get('value')) === value);
    } finally {
      db.close();
      indexedDB.deleteDatabase(db.name);
    }
    step = 'worker';
    const url = URL.createObjectURL(new Blob(['postMessage(7)'], {type: 'text/javascript'}));
    let worker;
    try {
      worker = new Worker(url);
      const message = await new Promise((resolve, reject) => {
        worker.onmessage = resolve;
        worker.onerror = reject;
      });
      check(message.data === 7);
    } finally {
      worker?.terminate();
      URL.revokeObjectURL(url);
    }
    return 'ok';
  }
  const timeout = new Promise(resolve => setTimeout(() => resolve(step), 60000));
  const result = await Promise.race([run().catch(() => step), timeout]);
  await read('/api/status?socketcheck=' + result);
}

checkSocketBoard();
