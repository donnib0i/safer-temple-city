"""Serve site/ locally with the same headers, clean URLs and 404 page as site/vercel.json.
/api/ requests are forwarded to the local API (node scripts/api_dev.js, port 8766).

    .venv/bin/python scripts/serve.py [port] [folder]      -> http://127.0.0.1:8000
    folder: site (default) or site-sgv. Redirects in its vercel.json (short links) work too.
"""
from __future__ import annotations

import http.client
import io
import json
import re
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

SITE = Path(__file__).resolve().parents[1] / "site"
API = ("127.0.0.1", 8766)
HIDDEN = {"vercel.json"}


def rules():
    """Re-read on every request: a rebuild changes the map's CSP script hashes."""
    config = json.loads((SITE / "vercel.json").read_text())
    return [(re.compile("^" + r["source"] + "$"), r["headers"]) for r in config["headers"]]


def redirect(path: str) -> str | None:
    for r in json.loads((SITE / "vercel.json").read_text()).get("redirects", []):
        m = re.fullmatch(re.escape(r["source"]).replace("/:path\\*", "(?:/(.*))?"), path)
        if m:
            return r["destination"].replace(":path*", (m.group(1) or "") if m.groups() else "").replace("//", "/")
    return None


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".html": "text/html; charset=utf-8",
                      ".txt": "text/plain; charset=utf-8", ".svg": "image/svg+xml", ".woff2": "font/woff2"}

    def _path(self) -> str:
        return unquote(self.path.split("?", 1)[0].split("#", 1)[0])

    def end_headers(self):
        path = self._path().lower()  # match the way the file is resolved on a case-insensitive disk
        merged = {}
        for rx, hdrs in rules():  # later rules win, as on Vercel
            if rx.match(path):
                merged.update({h["key"]: h["value"] for h in hdrs})
        for k, v in merged.items():
            self.send_header(k, v)
        super().end_headers()

    def _not_found(self):
        body = (SITE / "404.html").read_bytes()
        self.send_response(404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        return io.BytesIO(body)

    def send_head(self):
        path = self._path()
        if len(self.path) > 2048 or "//" in path:
            return self._not_found()
        target = (SITE / path.lstrip("/")).resolve()
        if not target.is_relative_to(SITE) or target.name.lower() in HIDDEN or target.name.startswith("."):
            return self._not_found()
        to = redirect(path)
        if to:
            self.send_response(307)
            self.send_header("Location", to)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return None
        if not target.exists() and target.with_suffix(".html").is_file():  # cleanUrls: /404 -> 404.html
            target = target.with_suffix(".html")
            self.path = "/" + str(target.relative_to(SITE))
        rel = target.relative_to(SITE)
        if not target.exists() or (rel.parts and not _exact_case(rel)):  # exact case only, like Vercel
            return self._not_found()
        return super().send_head()

    def _proxy_api(self):
        """Forward to the local API dev server, like Vercel runs api/*.js."""
        body = self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 65536))
        fwd = {k: v for k, v in self.headers.items() if k.lower() in
               ("content-type", "origin", "host", "accept", "sec-fetch-site", "referer")}
        fwd["X-Forwarded-For"] = self.client_address[0]
        try:
            conn = http.client.HTTPConnection(*API, timeout=10)
            conn.request(self.command, self.path, body=body or None, headers=fwd)
            r = conn.getresponse()
            data = r.read()
        except OSError:
            self.send_response(503)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"API not running: node scripts/api_dev.js")
            return
        self.send_response(r.status)
        for k, v in r.getheaders():
            if k.lower() not in ("connection", "transfer-encoding", "date", "keep-alive"):
                self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _is_api(self) -> bool:
        return self._path().startswith("/api/")

    def do_GET(self):
        return self._proxy_api() if self._is_api() else super().do_GET()

    def do_HEAD(self):
        return self._proxy_api() if self._is_api() else super().do_HEAD()

    def do_POST(self):
        if self._is_api():
            return self._proxy_api()
        self.send_error(405)

    def _api_or_405(self):
        return self._proxy_api() if self._is_api() else self.send_error(405)

    do_PUT = do_DELETE = do_PATCH = do_OPTIONS = do_TRACE = _api_or_405

    def list_directory(self, path):
        return self._not_found()

    def log_message(self, *a):
        pass


def _exact_case(rel: Path) -> bool:
    cur = SITE
    for part in rel.parts:
        if part not in {c.name for c in cur.iterdir()}:
            return False
        cur = cur / part
    return True


if __name__ == "__main__":
    if len(sys.argv) > 2:
        SITE = Path(__file__).resolve().parents[1] / sys.argv[2]
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    print(f"serving {SITE} on http://127.0.0.1:{port}")
    ThreadingHTTPServer(("127.0.0.1", port), partial(Handler, directory=str(SITE))).serve_forever()
