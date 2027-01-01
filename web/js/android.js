(() => {
  const bridge = window.cheyenneEdits;
  const fetch = window.fetch.bind(window);
  const pending = new Map();
  let next = 0;
  bridge.onmessage = event => {
    const [id, status, body] = JSON.parse(event.data);
    pending.get(id)?.(new Response(body, {status, headers: {'Content-Type': 'application/json'}}));
  };
  window.fetch = async (input, options) => {
    if ((options?.method || input.method || 'GET').toUpperCase() !== 'POST') return fetch(input, options);
    const request = new Request(input, options);
    const url = new URL(request.url);
    if (url.origin !== location.origin) return fetch(request);
    if (url.search || request.headers.get('Content-Type') !== 'application/json') {
      throw new TypeError('Send a local JSON request.');
    }
    const body = await request.text();
    if (new TextEncoder().encode(body).length >= 16384) return new Response(null, {status: 413});
    const watch = request.headers.get('X-Cheyenne-Watch') === '1';
    const id = ++next;
    let timer, abort;
    return new Promise((resolve, reject) => {
      abort = () => reject(new DOMException('Request canceled.', 'AbortError'));
      if (request.signal.aborted) return abort();
      request.signal.addEventListener('abort', abort);
      timer = setTimeout(() => reject(new Error('The local request timed out.')), 95000);
      pending.set(id, resolve);
      bridge.postMessage(JSON.stringify([id, url.pathname, body, watch]));
    }).finally(() => {
      request.signal.removeEventListener('abort', abort);
      clearTimeout(timer);
      pending.delete(id);
    });
  };
})();
