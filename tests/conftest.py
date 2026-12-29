"""Shared fixtures: a local HTTP site and a real headless Chromium. No external network."""
from __future__ import annotations

import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import fitz
import pytest
from playwright.async_api import async_playwright


@dataclass
class Site:
    """Register routes as ``path -> body`` or ``path -> (status, headers, body)``."""

    base: str = ""
    routes: dict = field(default_factory=dict)
    hits: list = field(default_factory=list)

    def url(self, path: str) -> str:
        return self.base + path


@pytest.fixture
def site() -> Iterator[Site]:
    store = Site()

    class Handler(BaseHTTPRequestHandler):
        def _serve(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            if length:
                self.rfile.read(length)
            store.hits.append((self.command, self.path, dict(self.headers)))
            route = store.routes.get(self.path.split("?")[0])
            if callable(route):
                route = route(self)
            if route is None:
                status, headers, body = 404, {}, b"not found"
            elif isinstance(route, tuple):
                status, headers, body = route
            else:
                status, headers, body = 200, {}, route
            if isinstance(body, str):
                body = body.encode("utf-8")
            self.send_response(status)
            headers = {"Content-Type": "text/html; charset=utf-8", **headers}
            for name, value in headers.items():
                for item in value if isinstance(value, list) else [value]:
                    self.send_header(name, item)
            self.end_headers()
            self.wfile.write(body)

        do_GET = do_POST = _serve

        def log_message(self, *args) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    store.base = f"http://127.0.0.1:{server.server_port}"
    yield store
    server.shutdown()
    server.server_close()


@pytest.fixture
async def page():
    """A bare headless page for testing the in-page scripts."""
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        context = await browser.new_context(viewport={"width": 1280, "height": 1024})
        yield await context.new_page()
        await browser.close()


def pdf_text(path: str) -> str:
    with fitz.open(path) as doc:
        return " ".join(" ".join(p.get_text() for p in doc).split())


def pdf_size(path: str) -> tuple[int, float, float]:
    with fitz.open(path) as doc:
        return doc.page_count, doc[0].rect.width, doc[0].rect.height
