from hashlib import sha256
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

from test_serve_world import auth, cert, reader
from tools.board_gateway import BASE, OPS, BoardGateway, response
from tools.board_sources import Sources
from tools.workspace import Workspace


__all__ = ['cert', 'reader']


def test_board_access(reader):
    site, users, request, origin = reader
    read = auth('reader', users['reader'])
    world = site.root
    site.gateway.workspace = Workspace(world, world.parent / 'workspace')
    for url in (BASE, BASE + 'api/status', BASE + 'js/analysis.js', BASE + 'ops/', OPS):
        assert request(url)[0] == 401
        assert request(url, headers=read)[0] == 200
        assert request(url, 'HEAD', headers=read)[:2] == (200, b'')
    headers = dict(read, Origin=origin, **{'Content-Type': 'application/json', 'X-Cheyenne-Watch': '1'})
    job = dict(user='writer', password=users['writer'], op='start', region='xx', task='verify')
    body = json.dumps(job)
    assert request(OPS, 'POST', read, body)[0] == 403
    assert request(OPS, 'POST', dict(headers, Origin='https://invalid.example'), body)[0] == 403
    assert request(OPS, 'POST', headers, json.dumps(dict(job, password=users['reader'])))[0] == 403
    assert request(OPS, 'POST', headers, body)[0] == 200
    assert users['writer'].encode() not in request(OPS, headers=read)[1]
    assert request(BASE + 'api/adsb', 'POST', headers, body)[0] == 404
    assert b'data-hosted' in request(BASE, headers=read)[1]
    assert 'https:' not in request(BASE, headers=read)[2]['Content-Security-Policy']
    assert 'https:' in request(BASE + '?online=1', headers=read)[2]['Content-Security-Policy']


def test_public_source_selection(tmp_path, monkeypatch):
    monkeypatch.setattr('common.CACHE', str(tmp_path))
    sources = Sources()
    gateway = BoardGateway(tmp_path, providers=sources)
    with patch('urllib.request.OpenerDirector.open', side_effect=AssertionError('External request')):
        for route in ('quakes?feed=https://example.test', 'opendata?src=other', 'download?item=a',
                      'export?collection=../&item=test', 'meteo?field=a&t=nan', 'plans?start=nan'):
            assert gateway.get(BASE + 'api/' + route + '&online=1')[0] == 400
        assert gateway.get(BASE + 'api/geo')[0] == 503
        with patch.object(sources, 'get', return_value=response({'ok': True})) as call:
            assert gateway.get(BASE + 'api/geo?online=1')[0] == 200
            call.assert_called_once_with('geo', {})


def test_native_and_hosted_files():
    from tools.stage_mobile import destination
    with tempfile.TemporaryDirectory() as folder:
        hosted = BoardGateway(Path(folder))
        native = BoardGateway(Path(folder), native=True)
        for directory in ('js', 'css', 'ops'):
            for path in (hosted.assets / directory).glob('*'):
                if path.suffix not in ('.js', '.css', '.html'):
                    continue
                name = path.relative_to(hosted.assets.parent)
                assert destination(name) == name
                url = BASE + name.relative_to('web').as_posix()
                status, content, mime = hosted.get(url)
                assert status == 200
                if mime != 'text/html':
                    assert sha256(content).digest() == sha256(native.get(url)[1]).digest()
        for name in ('mobile_server', 'workspace', 'board_gateway', 'board_reports'):
            assert destination(Path('tools') / (name + '.py'))
