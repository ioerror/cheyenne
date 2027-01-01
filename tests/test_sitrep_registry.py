from contextlib import closing

import pytest

from sitrep import collector, registry, store
from test_regions import sample_region


@pytest.mark.parametrize('bad', [
    'http://example.org/', 'https://localhost/', 'https://printer.local/', 'https://host.internal/',
    'https://192.168.1.1/', 'https://127.1/', 'https://[::1]/', 'https://0x7f000001/',
    'https://169.254.169.254/', 'https://example.org:8080/', 'https://user:pass@example.org/',
    'https://example.org/?api_key=private', 'https://example.org/?%74oken=private',
])
def test_private_endpoint(bad):
    with pytest.raises(ValueError):
        registry.endpoint(bad)
    with pytest.raises(ValueError):
        collector.SecureRedirect().redirect_request(None, None, 301, '', {}, bad)


def test_registered_sources(tmp_path):
    feed = dict(name='Reports', id='agency', url='https://news.example/atom', attribution='Publisher')
    region = dict(sample_region(), feeds=[feed])
    pairs = collector.adapters(region)
    sources = [s for s, _ in pairs]
    with closing(store.connect(tmp_path / 'db')) as db:
        data = store.current_reports(db, region, sources, 123)
    public = {s['id']: s for s in data['sources']}
    assert public['agency']['attribution'] == 'Publisher'
    assert public['agency']['redistribution'] == 'unknown'
    assert public['agency']['fresh_for'] >= public['agency']['interval']
    assert '/atom' not in store.encode(data)
    for broken in (dict(id='ioda'), dict(name=''), dict(home='https://local.lan/'), dict(attribution='')):
        with pytest.raises(ValueError):
            collector.adapters(dict(region, feeds=[dict(feed, **broken)]))
