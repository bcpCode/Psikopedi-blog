"""Shared by the browser tests: the app on a real port and a Chromium page."""

import socket
import threading
import time

import pytest
import uvicorn

from backend.main import create_app

from ..conftest import make_settings

playwright = pytest.importorskip("playwright.sync_api")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def server(make_client, tmp_path):
    """The app on a real port (browsers need one), with seeded data."""
    make_client()  # cleans and seeds the database
    port = _free_port()
    base = f"http://127.0.0.1:{port}"
    app = create_app(make_settings(public_base_url=base, session_cookie_secure=False, media_root=tmp_path / "media"))
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    for _ in range(100):
        if srv.started:
            break
        time.sleep(0.05)
    yield base
    srv.should_exit = True
    thread.join(timeout=5)


@pytest.fixture
def page(server):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(
            base_url=server, locale="tr-TR", timezone_id="Europe/Istanbul", viewport={"width": 1280, "height": 900}
        )
        tab = context.new_page()
        errors: list[str] = []
        tab.on("pageerror", lambda e: errors.append(str(e)))
        yield tab
        browser.close()
        assert not errors, errors  # no uncaught JavaScript errors anywhere in the flow
