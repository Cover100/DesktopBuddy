"""End-to-end tests for the built Desktop Buddy Workout SPA + mock server."""
from __future__ import annotations

import gzip
import json
import re
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "workout"))

import bundle_to_progmem as bundler  # noqa: E402
from mock_server import MockBuddyServer, BuddyStore  # noqa: E402


@pytest.fixture(scope="module")
def built_spa(tmp_path_factory: pytest.TempPathFactory) -> Path:
    res = subprocess.run(
        ["node", str(REPO_ROOT / "workout" / "web" / "src" / "build.mjs")],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    assert "raw" in res.stdout and "gzip" in res.stdout
    html_path = REPO_ROOT / "workout" / "web" / "dist" / "index.html"
    assert html_path.is_file()
    return html_path


def test_spa_passes_progmem_bundler_and_budget(built_spa: Path, tmp_path: Path):
    out_h = tmp_path / "web_bundle.h"
    meta = bundler.bundle_file(built_spa, out_h)
    raw_len, gz_len, etag = meta['raw_bytes'], meta['gz_bytes'], meta['etag']
    assert raw_len > 10_000
    assert gz_len <= bundler.DEFAULT_MAX_GZ_BYTES
    assert len(etag) == 16
    hdr = out_h.read_text(encoding="utf-8")
    assert f'#define WEB_BUNDLE_ETAG "{etag}"' in hdr
    assert f"static const size_t WEB_BUNDLE_GZ_LEN = {gz_len};" in hdr


def test_spa_javascript_syntax_and_no_prototype_remnants(built_spa: Path, tmp_path: Path):
    html = built_spa.read_text(encoding="utf-8")
    m = re.search(r"<script>(.*)</script>", html, re.S)
    assert m is not None, "Expected inline <script> tag"
    js_path = tmp_path / "app.js"
    js_path.write_text(m.group(1), encoding="utf-8")
    subprocess.run(["node", "--check", str(js_path)], check=True)

    # No prototype-only artifacts left in production bundle
    for forbidden in ("Demo PIN", "sim503", "Demo day (prototype only)", "20270204"):
        assert forbidden not in html, f"Prototype remnant found: {forbidden}"

    # Required production hooks & Hale deterministic timer seam
    for required in (
        "/api/pair",
        "/api/status",
        "/api/plan",
        "/api/meta",
        "/api/log/",
        "/api/time",
        "/api/react",
        "X-Buddy-Key",
        "__BUDDY_TEST__",
    ):
        assert required in html, f"Missing expected hook: {required}"


def test_mock_server_serves_built_spa_and_headless_boots(built_spa: Path, tmp_path: Path):
    store = BuddyStore(tmp_path / "data")
    srv = MockBuddyServer(
        ("127.0.0.1", 0),
        store,
        index_html=built_spa,
        pin="482913",
        api_key="k" * 32,
    )
    import threading
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base_url = f"http://127.0.0.1:{srv.server_address[1]}" 
    try:
        # Verify ETag + 304 on /
        req = urllib.request.Request(f"{base_url}/")
        with urllib.request.urlopen(req) as resp:
            assert resp.status == 200
            etag = resp.headers.get("ETag")
            assert etag
            raw = resp.read()
            if resp.headers.get("Content-Encoding") == "gzip":
                raw = gzip.decompress(raw)
            body = raw.decode("utf-8")
            assert "<title>Buddy Workout</title>" in body

        req304 = urllib.request.Request(f"{base_url}/", headers={"If-None-Match": etag})
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(req304)
        assert exc.value.code == 304

        # Verify headless Chrome renders the Pairing screen on fresh unauthenticated boot
        chrome = subprocess.run(
            [
                "google-chrome",
                "--headless=new",
                "--no-sandbox",
                "--disable-gpu",
                "--dump-dom",
                f"{base_url}/",
            ],
            capture_output=True,
            text=True,
            timeout=20,
        )
        assert chrome.returncode == 0, chrome.stderr
        assert "Pair with your Buddy" in chrome.stdout
        assert "Buddy-Setup" in chrome.stdout
        assert 'id="pin"' in chrome.stdout
    finally:
        srv.shutdown()
        srv.server_close()
