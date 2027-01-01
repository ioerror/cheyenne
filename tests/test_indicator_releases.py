from contextlib import closing
from hashlib import sha256

import pytest

from sitrep import releases, series, store


MAPPING = dict(source='cc-example', metric='exports', publisher='Example', area='CU', currency='USD',
               scale='1', unit='USD', basis='current prices', columns=['mes', 'dolares'],
               period='mes', value='dolares', frequency='month')
BODY = b'mes,dolares\n2026-03,0\n2026-04,\n'


def receipt(body, issue):
    return dict(columnas=MAPPING['columns'], filas=2, como_citar='Example credit', issued=issue,
                sha256=sha256(body).hexdigest())


def test_corrected_release(tmp_path):
    path = tmp_path / 'db'
    with closing(store.connect(path)) as db:
        assert releases.save(db, MAPPING, receipt(BODY, 10), BODY, 11) == 2
        assert releases.save(db, MAPPING, receipt(BODY, 10), BODY, 12) == 0
    corrected = BODY.replace(b',0', b',42')
    with closing(store.connect(path)) as db:
        assert releases.save(db, MAPPING, receipt(corrected, 20), corrected, 21) == 1
        args = db, 'cc-example', 'exports'
        assert [r['value'] for r in series.history(*args, as_of=20)] == [0, None]
        assert [r['value'] for r in series.history(*args)] == [42, None]
        assert [r['value'] for r in series.history(*args, revisions=True)] == [0, 42, None]
        with pytest.raises(ValueError):
            releases.save(db, MAPPING, receipt(BODY, 10), BODY, 30)
        for changes in (dict(currency='CUP'), dict(basis='fixed prices'), dict(unit='EUR'), dict(scale='1000')):
            with pytest.raises(ValueError):
                releases.save(db, dict(MAPPING, **changes), receipt(BODY, 30), BODY, 31)
        assert db.execute('SELECT count(*) FROM indicator_releases').fetchone()[0] == 2


@pytest.mark.parametrize('bad', [
    BODY.replace(b'mes', b'other'), BODY.splitlines(True)[0] + BODY.splitlines(True)[1],
    BODY.replace(b'04', b'03'), BODY.replace(b'04', b'14'), BODY.replace(b',0', b',nan'),
    BODY.replace(b',0', b',1,2'), BODY.replace(b'04', b'04-01'),
])
def test_bad_release_is_atomic(tmp_path, bad):
    with closing(store.connect(tmp_path / 'db')) as db:
        releases.save(db, MAPPING, receipt(BODY, 10), BODY, 11)
        for stamp in (receipt(BODY, 15), receipt(bad, 15)):
            with pytest.raises(ValueError):
                releases.save(db, MAPPING, stamp, bad, 20)
        assert db.execute('SELECT count(*) FROM indicator_releases').fetchone()[0] == 1
        assert len(series.history(db, 'cc-example', revisions=True)) == 2


def test_currency_in_each_row(tmp_path):
    mapping = dict(MAPPING, columns=['mes', 'dolares', 'moneda'])
    mixed = b'mes,dolares,moneda\n2026-03,0,USD\n2026-04,1,CUP\n'
    entry = dict(receipt(mixed, 10), columnas=mapping['columns'])
    with closing(store.connect(tmp_path / 'db')) as db:
        with pytest.raises(ValueError, match='currency'):
            releases.save(db, mapping, entry, mixed, 11)
        assert not series.history(db, 'cc-example')


def test_local_import(tmp_path, monkeypatch, capsys):
    import json
    import sys

    mapping = tmp_path / 'mapping.json'
    entry = tmp_path / 'release.json'
    data = tmp_path / 'release.csv'
    mapping.write_text(json.dumps(MAPPING))
    monkeypatch.setattr(sys, 'argv', ['releases', str(tmp_path / 'db'), str(mapping), str(entry), str(data)])
    for issued, body in ((10, BODY), (10, BODY), (20, BODY.replace(b',0', b',2'))):
        monkeypatch.setattr(releases.time, 'time', lambda: issued + 1)
        data.write_bytes(body)
        entry.write_text(json.dumps(receipt(body, issued)))
        releases.main()
        doc = json.loads(capsys.readouterr().out)
    assert [r['issued'] for r in doc['releases']] == [10, 20]
    assert [r['value'] for r in doc['observations']] == [0, 2, None]
    assert doc['releases'][0]['como_citar'] == 'Example credit'
