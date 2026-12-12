# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["ortools>=9.10,<10"]
# ///
"""Truck Day Planner: a local web app for the dispatcher.

Run:   uv run --managed-python app.py
Then open http://localhost:8765

Nothing leaves this machine except map tiles. Nothing is written to any
food bank system; the outputs are printouts, a CSV and message drafts.
"""
import json
import os
import sys
import threading
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import planner  # noqa: E402

LOCK = threading.Lock()
PORT = int(os.environ.get("PORT", 8765))


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(HERE / "static"), **kw)

    def log_message(self, fmt, *args):
        if "/api/" in (args[0] if args else ""):
            sys.stderr.write("%s\n" % (fmt % args))

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/api/defaults":
            return self._json(planner.DEFAULT_SETTINGS)
        return super().do_GET()

    def do_POST(self):
        if self.path != "/api/solve":
            return self._json({"error": "not found"}, 404)
        n = int(self.headers.get("Content-Length", 0))
        settings = json.loads(self.rfile.read(n) or b"{}")
        try:
            with LOCK:
                return self._json(planner.solve(settings))
        except Exception as e:  # show the problem in the page, keep serving
            import traceback
            traceback.print_exc()
            return self._json({"error": f"{type(e).__name__}: {e}"}, 500)


if __name__ == "__main__":
    if not planner.DATA.exists():
        sys.exit(f"Sample data not found at {planner.DATA}. Set MCFB_DATA to the Impact Lab repo's data/ folder.")
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    url = f"http://localhost:{PORT}"
    print(f"Truck Day Planner running at {url}  (Ctrl+C to stop)")
    if not os.environ.get("NO_BROWSER"):
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
