from contextlib import contextmanager
import os
from pathlib import Path
import plistlib
import subprocess

from check_ios import ROOT, verify


APP = ROOT / 'build/cheyenne_phone/macos/app/Cheyenne.app'


@contextmanager
def launch(bundle, **env):
    info = plistlib.loads((bundle / 'Contents/Info.plist').read_bytes())
    executable = bundle / 'Contents/MacOS' / info['CFBundleExecutable']
    process = subprocess.Popen([executable], env={**os.environ, **env})
    try:
        yield process
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


if __name__ == '__main__':
    data = Path.home() / 'Library/Application Support'
    if any(data.glob('**/data/ais-archive.db')):
        raise RuntimeError('Use a clean Mac for the startup test.')
    subprocess.run(['codesign', '--verify', '--deep', '--strict', APP], check=True)
    with launch(APP) as app:
        verify(data)
        if app.poll() is not None:
            raise RuntimeError('The Mac app closed during startup.')
    print('The Mac board opened the archive and refused a request without a session.')
