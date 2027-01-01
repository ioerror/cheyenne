"""
CHEYENNE desktop - entry point of the bundled server.

The desktop shell (main.js) starts this program, hands it a port and the folders for its cache and
data, and keeps its standard input open. When the shell goes away, for any reason, standard input
closes and the server stops, so no server is ever left running behind a closed app.

Frozen with PyInstaller (see cheyenne-server.spec). Run unfrozen, it finds server.py one folder up.
"""

import argparse
import os
from pathlib import Path
import sys
import threading


def _stop_with_parent():
    """Leave as soon as the shell closes our standard input."""
    try:
        while os.read(sys.stdin.fileno(), 4096):
            pass
    except Exception:
        pass
    os._exit(0)


def main():
    if not getattr(sys, "frozen", False):
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if os.environ.get("CHEYENNE_DESKTOP"):
        for key in ("CHEYENNE_STATE", "CHEYENNE_CACHE"):
            if os.environ.get(key):
                os.environ[key] = str(Path(os.environ[key]).resolve())
        if sys.stdin is not None:
            threading.Thread(target=_stop_with_parent, name="parent-watch", daemon=True).start()
    import server
    secret = os.environ.pop('CHEYENNE_DESKTOP_SESSION', '')
    if not secret:
        return server.main()
    import common
    from tools import mobile_regions, mobile_server

    parser = argparse.ArgumentParser()
    parser.add_argument('--host', choices=['127.0.0.1'], required=True)
    parser.add_argument('--port', type=int, required=True)
    args = parser.parse_args()
    root = mobile_regions.prepare(Path(common.STATE))
    with mobile_server.PhoneServer(root, args.port) as site:
        site.secret = secret
        server.initialize(args.host, 1024, 0.65, False)
        site.set_online(True)
        site.serve_forever()


if __name__ == "__main__":
    main()
