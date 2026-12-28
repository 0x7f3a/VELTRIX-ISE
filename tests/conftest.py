"""Shared pytest fixtures for the VELTRIX-ISE test suite."""

from __future__ import annotations

import http.server
import socket
import socketserver
import sys
import threading
from pathlib import Path
from typing import Iterator

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from veltrix.app import VeltrixApp  # noqa: E402

LAB_PAGE = b"""<!doctype html>
<html><head><title>VELTRIX lab</title>
<!-- TODO: remove debug endpoint before release -->
</head><body>
<h1>VELTRIX local lab</h1>
<form method="post" action="/login">
  <input name="user" type="text">
  <input name="password" type="password">
  <button type="submit">Sign in</button>
</form>
<a href="/search?q=hello">search</a>
</body></html>
"""


class _LabHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 - http.server API
        if self.path.startswith("/.env"):
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Server", "VeltrixLab/1.0")
        self.send_header("Set-Cookie", "lab_session=abc123; Path=/")
        self.end_headers()
        self.wfile.write(LAB_PAGE)

    def do_POST(self) -> None:  # noqa: N802 - http.server API
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length:
            self.rfile.read(length)
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"<html><body>submitted</body></html>")

    def log_message(self, *_args: object) -> None:
        return


@pytest.fixture(scope="session")
def lab_server() -> Iterator[str]:
    """A local HTTP fixture for the AURORA adapter tests."""

    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _LabHandler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/"
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture()
def app(tmp_path: Path) -> Iterator[VeltrixApp]:
    instance = VeltrixApp(tmp_path / "workspace")
    try:
        yield instance
    finally:
        instance.close()


@pytest.fixture(scope="session")
def qt_app():
    """A QApplication for GUI tests; skipped when Qt cannot be imported."""

    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        from PySide6.QtWidgets import QApplication
    except Exception as exc:  # noqa: BLE001 - missing Qt libraries
        pytest.skip(f"Qt runtime unavailable: {exc}")
    instance = QApplication.instance() or QApplication([])
    return instance


def wait_for(qt_app, predicate, timeout: float = 45.0) -> bool:
    """Process Qt events until *predicate()* is true or the timeout expires."""

    import time

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qt_app.processEvents()
        if predicate():
            return True
        time.sleep(0.02)
    qt_app.processEvents()
    return bool(predicate())


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])
