"""Serve site/ and run update.py on POST /api/update (the page's manual update button)."""
import argparse
import functools
import http.server
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LOCK = threading.Lock()
MIN_GAP = 120  # seconds; repeated taps reuse the last fetch instead of hitting Costco again
last_ok = 0.0


def run_update():
    global last_ok
    with LOCK:
        if time.monotonic() - last_ok < MIN_GAP and last_ok:
            return True
        r = subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "update.py")], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=600,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        log(r.stdout + r.stderr)
        if r.returncode == 0:
            last_ok = time.monotonic()
        return r.returncode == 0


def log(text):
    with open(ROOT / "cache" / "update.log", "a", encoding="utf-8") as f:
        f.write(f"--- {time.strftime('%Y-%m-%d %H:%M:%S')}\n{text}\n")


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map,
                      ".webmanifest": "application/manifest+json"}

    def do_POST(self):
        # The custom header forces a CORS preflight, so other web pages cannot trigger this.
        if self.path.split("?")[0] != "/api/update" or self.headers.get("X-Update") != "1":
            return self.send_error(404)
        ok = run_update()
        self.send_response(200 if ok else 500)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args()
    (ROOT / "cache").mkdir(exist_ok=True)
    handler = functools.partial(Handler, directory=str(ROOT / "site"))
    http.server.ThreadingHTTPServer((a.host, a.port), handler).serve_forever()
