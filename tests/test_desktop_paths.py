import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace

import pytest

from desktop import server_entry
from sitrep import collector


def test_desktop_resolves_storage_before_import(tmp_path, monkeypatch):
    folder = tmp_path / 'actual'
    folder.mkdir()
    link = tmp_path / 'alias'
    try:
        link.symlink_to(folder, target_is_directory=True)
    except OSError:
        pytest.skip('Cannot create a directory link.')
    monkeypatch.setattr(sys, 'stdin', None)
    monkeypatch.setattr(sys, 'path', sys.path.copy())
    monkeypatch.setenv('CHEYENNE_DESKTOP', '1')
    monkeypatch.delenv('CHEYENNE_DESKTOP_SESSION', raising=False)
    monkeypatch.setenv('CHEYENNE_STATE', str(link / 'state'))
    monkeypatch.setenv('CHEYENNE_CACHE', str(link / 'cache'))
    monkeypatch.setitem(sys.modules, 'server', SimpleNamespace(main=lambda: None))
    server_entry.main()
    assert Path(os.environ['CHEYENNE_STATE']) == folder.resolve() / 'state'
    assert Path(os.environ['CHEYENNE_CACHE']) == folder.resolve() / 'cache'


def test_close_file_before_replacement(tmp_path, monkeypatch):
    target = tmp_path / 'profile'
    target.write_bytes(b'old')
    opened = []
    create = tempfile.NamedTemporaryFile
    replace = os.replace

    def track(**options):
        opened.append(create(**options))
        return opened[-1]

    def move(source, dest):
        assert opened[-1].closed
        if len(opened) == 1:
            raise PermissionError()
        replace(source, dest)

    monkeypatch.setattr(tempfile, 'NamedTemporaryFile', track)
    monkeypatch.setattr(os, 'replace', move)
    with pytest.raises(PermissionError):
        collector.write_file(target, b'new')
    assert list(tmp_path.iterdir()) == [target] and target.read_bytes() == b'old'
    collector.write_file(target, b'new')
    assert list(tmp_path.iterdir()) == [target] and target.read_bytes() == b'new'
