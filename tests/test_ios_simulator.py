import errno
from pathlib import Path
import plistlib
from unittest.mock import MagicMock, Mock, call

import pytest

from tools import check_ios


def test_select_available_phone():
    phone = 'com.apple.CoreSimulator.SimDeviceType.iPhone-16'
    prefix = 'com.apple.CoreSimulator.SimRuntime.iOS-'
    devices = {
        prefix + '16-4': [dict(deviceTypeIdentifier=phone, isAvailable=True)],
        prefix + '26-2': [dict(deviceTypeIdentifier=phone, isAvailable=False),
                          dict(deviceTypeIdentifier=phone.replace('iPhone', 'iPad'), isAvailable=True)],
    }
    with pytest.raises(RuntimeError, match='simulator'):
        check_ios.select(devices)
    devices[prefix + '17-5'] = [dict(deviceTypeIdentifier=phone, isAvailable=True)]
    assert check_ios.select(devices) == (phone, prefix + '17-5')


@pytest.mark.parametrize('status', [0, errno.ETIMEDOUT, errno.ECONNREFUSED])
def test_check_private_board(tmp_path, monkeypatch, status):
    archive = tmp_path / 'Library/data/ais-archive.db'
    archive.parent.mkdir(parents=True)
    archive.touch()
    (archive.parent.parent / 'board-unix').touch()
    client = MagicMock()
    client.__enter__.return_value = client
    client.connect_ex.return_value = status
    monkeypatch.setattr(check_ios.socket, 'socket', Mock(return_value=client))
    if status == errno.ECONNREFUSED:
        check_ios.verify(tmp_path)
    else:
        with pytest.raises(RuntimeError, match='closed'):
            check_ios.verify(tmp_path)
    client.connect_ex.assert_called_once_with(('127.0.0.1', 8642))
    client.__exit__.assert_called_once()


@pytest.mark.parametrize('fail', [True, False])
def test_remove_only_the_test_device(tmp_path, monkeypatch, fail):
    uid = '34ABCD01-B424-40F0-8638-ABB882826C34'
    simctl = Mock(side_effect=['{"devices":{}}', uid, '', '', str(tmp_path), '', ''])
    monkeypatch.setattr(check_ios, 'simctl', simctl)
    monkeypatch.setattr(check_ios, 'select', lambda devices: ('phone', 'runtime'))
    monkeypatch.setattr(check_ios, 'APP', tmp_path)
    (tmp_path / 'Info.plist').write_bytes(plistlib.dumps({'CFBundleIdentifier': 'test.app'}))
    build = Mock(side_effect=RuntimeError('Build failed') if fail else None)
    verify = Mock()
    monkeypatch.setattr(check_ios.subprocess, 'run', build)
    monkeypatch.setattr(check_ios, 'verify', verify)
    if fail:
        with pytest.raises(RuntimeError, match='Build failed'):
            check_ios.main()
        verify.assert_not_called()
    else:
        check_ios.main()
        verify.assert_called_once_with(Path(tmp_path))
        assert call('launch', uid, 'test.app') in simctl.call_args_list
    assert build.call_args.args[0][-2:] == ['--simulator', uid]
    assert simctl.call_args == call('delete', uid)
