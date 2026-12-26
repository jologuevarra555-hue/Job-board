"""The job board in your Codespace (the same page as the published site).

    python -m pipeline.web            # then open the forwarded port 8000 (Codespaces shows a pop-up)

It reads the saved postings (data/normalized/jobs.json) fresh on every visit and shows every job that is still listed and
not closed, from every employer, with its posting text (pipeline/board.py, ui/board.*). Nothing is uploaded anywhere. The
server listens on 127.0.0.1 only, so the Codespaces port forward (private to your GitHub account by default) is the only
way in. It uses only the Python standard library."""
import argparse
import json
import os
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from .board import Refusal, build_board, get_today
from .site_data import with_facets

ROOT = Path(__file__).resolve().parent.parent
UI = ROOT / "ui"
PAGE = UI / "board.html"
UI_TYPES = {".woff2": "font/woff2", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml",
            ".gz": "application/gzip", ".json": "application/json"}
UI_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,50}\.[a-z0-9]{1,8}")   # bounded: no slow matching on long input
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")


def allowed_host(host_header: str) -> bool:
    """The server answers only to its own names: this machine, or the Codespace's own forwarded address. A page that
    reaches 127.0.0.1 under another name (DNS rebinding) is refused."""
    try:
        name = (urlparse("//" + (host_header or "")).hostname or "").lower().rstrip(".")
    except ValueError:
        return False
    if name in LOCAL_HOSTS:
        return True
    # GitHub's forwarding domain (its standard one if the variable is missing); only GitHub controls names under it.
    domain = (os.environ.get("GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN") or "app.github.dev").lower().strip(".")
    codespace = (os.environ.get("CODESPACE_NAME") or "").lower()
    if not name.endswith("." + domain):
        return False
    return not codespace or name.startswith(codespace + "-")       # this Codespace's own forwarded ports only


def ui_file(name: str):
    """(bytes, content type) of a file directly in ui/, or None. Only plain names with a known file type are served."""
    if not isinstance(name, str) or len(name) > 64 or not UI_NAME.fullmatch(name):
        return None
    # The file is picked from ui/'s own listing, never built from the address, so no address can reach another folder.
    files = {p.name: p for p in UI.iterdir() if p.is_file() and p.suffix in UI_TYPES}
    path = files.get(name)
    if path is None:
        return None
    return path.read_bytes(), UI_TYPES[path.suffix]


def make_handler(root: Path, today=None, jobs_file=None):
    class Handler(BaseHTTPRequestHandler):
        server_version = "JobFinder"

        def log_message(self, fmt, *args):          # one line per page, none per data request
            if not self.path.startswith("/api/"):
                sys.stderr.write("  %s %s\n" % (self.command, self.path))

        def _send(self, code, body: bytes, ctype: str, scripts: str = "'self'", connections: str = "'self'"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", f"default-src 'self'; script-src {scripts}; style-src 'self'; "
                             f"img-src 'self' data:; connect-src {connections}; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code=200):
            self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def do_GET(self):
            if not allowed_host(self.headers.get("Host")):
                return self._json({"error": "Open Job Finder through its own address (the Codespace's forwarded port)."}, 403)
            path = urlparse(self.path).path
            if path in ("/", "/index.html", "/board", "/board/", "/list", "/list/"):
                return self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            if path.startswith("/ui/"):
                f = ui_file(path[len("/ui/"):])
                if f and path == "/ui/streets.js":
                    # Only the street worker needs the tile catalogue and its versioned map files.
                    return self._send(200, *f, connections="'self' https://tiles.openfreemap.org/planet "
                                      "https://tiles.openfreemap.org/planet/")
                # the translator (its own background script) runs WebAssembly; the page itself may not
                scripts = "'self' 'wasm-unsafe-eval'" if path == "/ui/translate.js" else "'self'"
                return self._send(200, *f, scripts) if f else self._json({"error": "Not found"}, 404)
            if path == "/api/labour":       # Statistics Canada figures (pipeline/labour.py); none saved yet: 404
                f = Path(root) / "data" / "labour.json"
                return self._send(200, f.read_bytes(), "application/json; charset=utf-8") if f.is_file() \
                    else self._json({"error": "No labour market figures saved yet"}, 404)
            if path == "/api/board":
                try:
                    return self._json(with_facets(build_board(root, today, jobs_file)))
                except Refusal as e:
                    return self._json({"error": str(e)}, 503)
            return self._json({"error": "Not found"}, 404)

    return Handler


def serve(root: Path, host: str, port: int, today=None, jobs_file=None):
    return ThreadingHTTPServer((host, port), make_handler(root, today, jobs_file))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m pipeline.web", description=__doc__.split("\n\n")[0])
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--host", default="127.0.0.1", help="leave as 127.0.0.1 (only reachable through the private Codespaces port)")
    ap.add_argument("--today", help="pretend today is this date, e.g. 2026-10-20")
    args = ap.parse_args(argv)
    try:
        today = get_today(args.today) if args.today else None
        board = build_board(ROOT, today)
        httpd = serve(ROOT, args.host, args.port, today=today)
    except Refusal as e:
        print("Stopped. Nothing was started.\n" + str(e))
        return 1
    except OSError as e:
        print(f"Could not start on port {args.port} ({e}). Is it already running in another terminal? "
              f"Stop that one with Ctrl+C, or use another port:  python -m pipeline.web --port 8001")
        return 1
    print(f"{board['count']} open jobs from {len(board['sources'])} employers.")
    url = f"http://127.0.0.1:{args.port}"
    cs, dom = os.environ.get("CODESPACE_NAME"), os.environ.get("GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN")
    print(f"\nOpen: {url}")
    if cs and dom:
        print(f"In Codespaces the address is:  https://{cs}-{args.port}.{dom}/")
        print("(Keep the port's visibility 'Private' in the PORTS tab. Only you can open it then.)")
    print("Stop the app with Ctrl+C.\n", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
