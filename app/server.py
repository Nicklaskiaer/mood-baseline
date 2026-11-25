"""Run the app: `PYTHONPATH=src uv run python app/server.py` then open http://127.0.0.1:8765

Serves the phone app (app/static) and a small JSON API on top of the pipeline (app/engine.py).
Listens on localhost only: the answers are health data and nothing leaves this machine.
"""

from __future__ import annotations

import argparse
import json
import logging
import mimetypes
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from engine import Engine

STATIC = Path(__file__).parent / "static"
log = logging.getLogger("app")


class Handler(BaseHTTPRequestHandler):
    engine: Engine

    def log_message(self, fmt, *args):  # quieter
        log.info("%s %s", self.command, self.path)

    def _json(self, obj, code: int = 200) -> None:
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        e = self.engine
        if path == "/api/state":
            return self._json(e.state())
        if path == "/api/questions":
            return self._json({"questions": e.questions(), "personas": e.personas()})
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        f = (STATIC / rel).resolve()
        if STATIC.resolve() not in f.parents or not f.is_file():
            return self._json({"error": "not found"}, 404)
        body = f.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(f.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        data = json.loads(raw) if raw else {}
        e = self.engine
        try:
            if path == "/api/onboard":
                return self._json(e.onboard(data["answers"]))
            if path == "/api/advance":
                return self._json(e.advance(data.get("mode", "days"), int(data.get("n", 1))))
            if path == "/api/mark":
                return self._json(e.mark(data["alert_id"], data["what"]))
            if path == "/api/feedback":
                return self._json(e.feedback(data["alert_id"], bool(data["confirmed"])))
            if path == "/api/note":
                return self._json(e.note(data["date"], data.get("text", "")))
            if path == "/api/reset":
                return self._json(e.reset())
        except (ValueError, KeyError) as err:
            return self._json({"error": str(err)}, 400)
        self._json({"error": "not found"}, 404)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--host", default="127.0.0.1", help="0.0.0.0 only for a hosted demo (deploy/hf)")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    Handler.engine = Engine()
    threading.Thread(target=Handler.engine.warm_up, daemon=True).start()
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"Mood baseline app: http://{args.host}:{args.port}")
    srv.serve_forever()


if __name__ == "__main__":
    main()
