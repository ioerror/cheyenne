from http.server import BaseHTTPRequestHandler
from pathlib import Path
from socketserver import UnixStreamServer
import subprocess
import sys
import tempfile
import threading

page = b"""<!DOCTYPE html><body><script>
(async () => {
  const values = [location.origin];
  try {
    localStorage.setItem("test", "value");
    values.push(localStorage.getItem("test"));
  } catch (e) {values.push(e.name)}
  try {
    await new Promise((ok, fail) => {
      const open = indexedDB.open('sample');
      open.onsuccess = ok;
      open.onerror = () => fail(open.error);
    });
    values.push('database');
  } catch (e) {values.push(e.name)}
  try {
    const response = await fetch('/write', {method:'POST', mode:'same-origin', body:'test'});
    values.push(await response.text());
  } catch (e) {values.push(e.name)}
  webkit.messageHandlers.result.postMessage(JSON.stringify(values));
})();
</script>"""


class Proxy(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def do_CONNECT(self):
        print('CONNECT received', flush=True)
        self.send_response_only(200)
        self.end_headers()
        self.close_connection = False

    def do_GET(self):
        print('GET received', flush=True)
        self.send_response(200)
        self.send_header('Content-Type', 'text/html')
        self.send_header('Content-Length', str(len(page)))
        self.end_headers()
        self.wfile.write(page)

    def do_POST(self):
        print('POST received', flush=True)
        self.send_response(200)
        self.send_header('Content-Length', '5')
        self.end_headers()
        self.wfile.write(b'saved')


with tempfile.TemporaryDirectory(dir='/tmp') as folder:
    html = Path(folder) / 'index.html'
    html.write_bytes(page)
    path = str(Path(folder) / 'local.sock')
    with UnixStreamServer(path, Proxy) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        for option in ('scheme', path):
            print('Custom scheme' if option == 'scheme' else 'Unix proxy', flush=True)
            result = subprocess.run([sys.argv[1], option, html], timeout=35)
            print('Exit', result.returncode, flush=True)
        server.shutdown()
