"""Run the app: `PYTHONPATH=src uv run python app/server.py` then open http://127.0.0.1:8765

Serves the phone app (app/static) and a small JSON API on top of the pipeline (app/engine.py).
Listens on localhost only: the answers are health data and nothing leaves this machine.
"""

from __future__ import annotations

import argparse
import json
import logging
import mimetypes
import re
import threading
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from engine import APP_DIR, Engine, Shared

STATIC = Path(__file__).parent / "static"
log = logging.getLogger("app")
SID = re.compile(r"[0-9a-f]{32}")
MAX_IN_MEMORY = 100        # older sessions are dropped from memory and reloaded from disk when used


class Sessions:
    """One engine locally; with per_visitor (hosted demo), one engine per browser session id."""

    def __init__(self, per_visitor: bool) -> None:
        self.shared = Shared()
        self.per_visitor = per_visitor
        self.single = None if per_visitor else Engine(self.shared)
        self.engines: OrderedDict[str, Engine] = OrderedDict()
        self.lock = threading.Lock()

    def get(self, sid: str | None) -> Engine:
        if not self.per_visitor:
            return self.single
        if not sid or not SID.fullmatch(sid):
            raise ValueError("missing session id")
        with self.lock:
            e = self.engines.pop(sid, None)
            if e is None:
                e = Engine(self.shared, APP_DIR / "sessions" / sid)
            self.engines[sid] = e
            while len(self.engines) > MAX_IN_MEMORY:
                self.engines.popitem(last=False)
            return e


class Handler(BaseHTTPRequestHandler):
    sessions: Sessions

    @property
    def engine(self) -> Engine:
        return self.sessions.get(self.headers.get("X-Ally-Session"))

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
        url = urlparse(self.path)
        path = url.path
        try:
            if path == "/api/state":
                return self._json(self.engine.state())
            if path == "/api/questions":
                e = self.engine
                return self._json({"questions": e.questions(), "personas": e.personas()})
            if path == "/api/history":
                q = {k: v[0] for k, v in parse_qs(url.query).items()}
                days = q.get("days", "all")
                return self._json(self.engine.history(q.get("end"), None if days == "all" else int(days)))
        except ValueError as err:
            return self._json({"error": str(err)}, 400)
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
        try:
            e = self.engine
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
    ap.add_argument("--sessions", action="store_true", help="one session per visitor (hosted demo)")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    Handler.sessions = Sessions(args.sessions)
    threading.Thread(target=Handler.sessions.shared.warm_up, daemon=True).start()
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"Mood baseline app: http://{args.host}:{args.port}")
    srv.serve_forever()


if __name__ == "__main__":
    main()
