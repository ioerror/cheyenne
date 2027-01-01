export const hosted = globalThis.document?.documentElement?.hasAttribute('data-hosted') === true;

function hasConsent() {
  try {
    return new URLSearchParams(location.search).has('online') && sessionStorage.getItem('cheyenne:providers') === 'yes';
  } catch {
    return false;
  }
}

export const providers = !hosted || hasConsent();

export function toggleProviders() {
  const url = new URL(location.href);
  if (providers) {
    sessionStorage.removeItem('cheyenne:providers');
    url.searchParams.delete('online');
  } else {
    sessionStorage.setItem('cheyenne:providers', 'yes');
    url.searchParams.set('online', '1');
  }
  location.replace(url);
}

export function apiPath(url) {
  if (!hosted || typeof url !== 'string') return url;
  if (!url.startsWith('/api/')) {
    if (!providers && new URL(url, location.href).origin !== location.origin) throw Error('Enable public sources in Analyze');
    return url;
  }
  return '/dynamic/board' + url + (providers ? (url.includes('?') ? '&' : '?') + 'online=1' : '');
}

export function boardContext(hash) {
  const params = new URLSearchParams(hash.slice(1));
  const path = params.get('back') || '';
  const valid = /^\/dynamic\/world\/(?:[a-z0-9_-]+\/)?(?:[?#][^\x00-\x20\\]*)?$/i;
  const back = valid.test(path) && path.length <= 2048 ? path : null;
  const at = Number(params.get('at'));
  return {
    back,
    at: Number.isFinite(at) && at > 0 && at < 4102444800 ? at : null,
    item: (params.get('item') || '').trim().slice(0, 120),
  };
}
