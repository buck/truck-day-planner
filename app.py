# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["ortools>=9.10,<10", "anthropic", "numpy", "scipy"]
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
import reader  # noqa: E402



def load_dotenv():
    """Read KEY=VALUE lines from a .env file here or in the parent folder.

    Lets the dispatcher keep ANTHROPIC_API_KEY in a local .env file (git
    ignores it) instead of typing it each time. A variable already set in the
    environment wins. Values are never printed."""
    for path in (HERE / ".env", HERE.parent / ".env"):
        if not path.is_file():
            continue
        for line in path.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.removeprefix("export ").split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


load_dotenv()
LOCK = threading.Lock()
PORT = int(os.environ.get("PORT", 8765))


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(HERE / "static"), **kw)

    def end_headers(self):
        # Always serve the latest page and script; a stale cached app.js hides new tabs.
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, fmt, *args):
        if "/api/" in (str(args[0]) if args else ""):   # args[0] is an HTTPStatus for server errors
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
        if self.path == "/api/ordered":
            return self._json(planner.ordered_pallets())
        if self.path == "/api/sample-reading":
            return self._json(reader.sample_reading())
        return super().do_GET()

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(n) or b"{}")
        if self.path == "/api/read-sheets":
            return self._read_sheets(body)
        if self.path != "/api/solve":
            return self._json({"error": "not found"}, 404)
        settings = body
        try:
            with LOCK:
                return self._json(planner.solve(settings))
        except Exception as e:  # show the problem in the page, keep serving
            import traceback
            traceback.print_exc()
            return self._json({"error": f"{type(e).__name__}: {e}"}, 500)

    def _read_sheets(self, body):
        import anthropic
        images = body.get("images") or []
        if not images:
            return self._json({"error": "No photos were sent."}, 400)
        try:
            return self._json(reader.read_sheets(images, list(planner.ordered_pallets())))
        except anthropic.AuthenticationError:
            return self._json({"error": "Claude isn't signed in on this computer.", "need_auth": True}, 401)
        except anthropic.APIConnectionError:
            return self._json({"error": "Couldn't reach Claude. Check the internet connection."}, 502)
        except anthropic.APIStatusError as e:
            return self._json({"error": f"Claude returned an error ({e.status_code}): {e.message}"}, 502)
        except Exception as e:
            msg = str(e)
            if "api_key" in msg or "auth" in msg.lower():
                return self._json({"error": "Claude isn't signed in on this computer.", "need_auth": True}, 401)
            import traceback
            traceback.print_exc()
            return self._json({"error": f"{type(e).__name__}: {e}"}, 500)


if __name__ == "__main__":
    if not planner.DATA.exists():
        sys.exit(f"Sample data not found at {planner.DATA}. Set MCFB_DATA to the Impact Lab repo's data/ folder.")
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    url = f"http://localhost:{PORT}"
    print(f"Truck Day Planner running at {url}  (Ctrl+C to stop)")

    def warm_up():
        """Plan once in the background, so the first page load finds the comparison and road shapes ready."""
        try:
            with LOCK:   # a page load during warm-up waits for it, then finds everything cached
                planner.solve()
        except Exception as e:  # the page's own request will report any real problem
            sys.stderr.write(f"warm-up plan failed: {e}\n")
    threading.Thread(target=warm_up, daemon=True).start()
    if not os.environ.get("NO_BROWSER"):
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
