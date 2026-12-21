"""Auto pairing PIN (Cody, 21 Dec 2026): an unpaired browser on the pairing screen makes the Buddy show the PIN.

Trigger: GET /api/ping?pair=1 (existing open route, no new handler). Timings: 60 s per request, keep-alive every
20 s from the page, at most 180 s per burst, then 60 s rest. Cleared when a device pairs. The PIN is never in a
response to an unpaired client. The firmware timing logic (buddy_pair_show.h) is compiled and run on the host;
the HTTP behaviour is tested through the mock server, which mirrors it.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from workout.mock_server import BuddyStore, MockBuddyServer  # noqa: E402

try:
    from playwright.sync_api import sync_playwright as _spw
except ImportError:
    _spw = None

FW = REPO_ROOT / "xiao" / "buddy_workout"
KEY = "k" * 32
PIN = "482913"
SPA = REPO_ROOT / "workout" / "web" / "dist" / "index.html"


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture
def buddy(tmp_path):
    subprocess.run(["node", str(REPO_ROOT / "workout" / "web" / "src" / "build.mjs")], cwd=REPO_ROOT, check=True, capture_output=True)
    srv = MockBuddyServer(("127.0.0.1", 0), BuddyStore(tmp_path / "data"), index_html=SPA, pin=PIN, api_key=KEY)
    clk = Clock()
    srv.clock = clk
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield srv, f"http://127.0.0.1:{srv.server_address[1]}", clk
    finally:
        srv.shutdown()
        srv.server_close()


def _get(url, path, headers=None):
    req = urllib.request.Request(url + path, headers=headers or {})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, r.read().decode("latin-1")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("latin-1")


def _pair(url, pin):
    req = urllib.request.Request(url + "/api/pair", data=json.dumps({"pin": pin}).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, r.read().decode("latin-1")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("latin-1")


def test_trigger_shows_pin_then_times_out_after_60s(buddy):
    srv, url, clk = buddy
    assert not srv.pin_on_lcd()
    assert _get(url, "/api/ping")[0] == 200
    assert not srv.pin_on_lcd(), "a plain ping is not a pairing attempt"
    code, body = _get(url, "/api/ping?pair=1")
    assert code == 200 and json.loads(body)["ok"] is True
    assert srv.pin_on_lcd()
    clk.t += 59
    assert srv.pin_on_lcd()
    clk.t += 2
    assert not srv.pin_on_lcd(), "overlay ends 60 s after the last request"


def test_keepalive_holds_pin_up_but_caps_at_180s_then_rests_60s(buddy):
    srv, url, clk = buddy
    t0 = clk.t
    _get(url, "/api/ping?pair=1")
    while clk.t - t0 < 150:
        clk.t += 20
        _get(url, "/api/ping?pair=1")
        assert srv.pin_on_lcd(), f"keep-alive should hold the PIN at +{clk.t - t0:.0f}s"
    clk.t = t0 + 178.5
    assert srv.pin_on_lcd()
    clk.t = t0 + 181
    _get(url, "/api/ping?pair=1")
    assert not srv.pin_on_lcd(), "cap: never longer than 180 s per burst"
    clk.t = t0 + 239
    _get(url, "/api/ping?pair=1")
    assert not srv.pin_on_lcd(), "rest: ignored for 60 s after the burst"
    clk.t = t0 + 241
    _get(url, "/api/ping?pair=1")
    assert srv.pin_on_lcd(), "after the rest a new burst can start"


def test_repeated_triggers_cannot_keep_pin_up_forever(buddy):
    srv, url, clk = buddy
    shown = 0
    n = 2400                      # a request every second for 40 minutes
    for i in range(n):
        _get(url, "/api/ping?pair=1")
        shown += 1 if srv.pin_on_lcd() else 0
        clk.t += 1
    assert shown <= n * 0.76, shown   # 180 s shown / 60 s rest = 75 %
    assert shown >= n * 0.5, shown


def test_overlay_clears_when_device_pairs(buddy):
    srv, url, clk = buddy
    _get(url, "/api/ping?pair=1")
    assert srv.pin_on_lcd()
    assert _pair(url, "000000")[0] == 401
    assert srv.pin_on_lcd(), "a wrong PIN does not clear it"
    code, body = _pair(url, PIN)
    assert code == 200 and "key" in body
    assert not srv.pin_on_lcd()
    _get(url, "/api/ping?pair=1")
    assert srv.pin_on_lcd(), "no rest after pairing: the next new device can pair right away"


def test_pin_never_in_responses_to_unpaired_client(buddy):
    srv, url, clk = buddy
    for path in ("/api/ping?pair=1", "/api/ping", "/api/health", "/", "/api/status", "/api/profiles", "/api/plan"):
        code, body = _get(url, path)
        assert PIN not in body, path
        assert KEY not in body, path
    code, body = _pair(url, "111111")
    assert code == 401 and PIN not in body


def test_lockout_unchanged(buddy):
    srv, url, clk = buddy
    for _ in range(4):
        assert _pair(url, "111111")[0] == 401
    assert _pair(url, "111111")[0] == 429
    assert _pair(url, PIN)[0] == 429


def test_firmware_source_reuses_ping_route_and_route_count_stays_24():
    web = (FW / "buddy_web.h").read_text()
    assert '{"/api/ping",   HTTP_GET,  hPing,         nullptr}' in web
    assert 'httpd_query_key_value(q, "pair"' in web
    assert web.count("HTTP_GET,") + web.count("HTTP_POST,") + web.count("HTTP_PUT,") + web.count("HTTP_DELETE,") >= 24
    routes = web[web.index("const httpd_uri_t routes[] = {"):]
    routes = routes[:routes.index("};")]
    assert routes.count("{") - 1 == 24
    assert "cfg.max_uri_handlers = 24;" in web
    ino = (FW / "buddy_workout.ino").read_text()
    assert "showOverlay(15000u);" in ino, "the 3 s button hold still shows the PIN as an extra way"


def test_pairing_screen_copy_has_no_button_hold():
    html = SPA.read_text(encoding="utf-8")
    assert "Hold the Buddy button" not in html
    assert "Look at your Buddy\\'s screen for the PIN. If it isn\\'t showing, it will appear again within about a minute." in html
    ino = (FW / "buddy_workout.ino").read_text()
    assert '"Clears when your phone is paired"' in ino
    assert ino.count('"Short press to close | Hold 8s for Wi-Fi setup"') == 1, "SoftAP setup overlay keeps its footer"
    assert "/api/ping?pair=1" in html


@pytest.mark.skipif(shutil.which("g++") is None, reason="g++ not installed")
def test_firmware_timing_logic_on_host(tmp_path):
    src = tmp_path / "t.cpp"
    src.write_text(r'''
#include "buddy_pair_show.h"
#include <stdio.h>
#define CHECK(c) do { if (!(c)) { printf("FAIL line %d: %s\n", __LINE__, #c); return 1; } } while (0)
int main() {
  PairShow s = {0, 0, 0, 0};
  CHECK(pairShowRequest(s, 1000)); CHECK(s.until == 61000);
  CHECK(!pairShowTick(s, 60000)); CHECK(s.state == 1);
  CHECK(pairShowRequest(s, 21000)); CHECK(s.until == 81000);          // keep-alive extends
  CHECK(pairShowTick(s, 81000)); CHECK(s.state == 2);                 // timeout -> rest
  CHECK(!pairShowRequest(s, 100000));                                  // rest ignores
  CHECK(pairShowRequest(s, 141000)); CHECK(s.start == 141000);        // after rest
  // keep-alives every 20 s; stop before the cap. A request exactly at the cap (start + 180 s) already finds the
  // burst ran out (now >= until) and moves to rest, so ticking at the cap afterwards would return false.
  for (uint32_t t = 141000; t < 141000 + 180000; t += 20000) pairShowRequest(s, t);
  CHECK(s.until == 141000 + 180000);                                   // cap holds
  CHECK(s.state == 1);                                                // still showing just before the cap
  CHECK(!pairShowTick(s, 141000 + 180000 - 1)); CHECK(s.state == 1);
  CHECK(pairShowTick(s, 141000 + 180000)); CHECK(s.state == 2);        // ends at the cap
  CHECK(!pairShowRequest(s, 141000 + 180000)); CHECK(s.state == 2);   // a request at the cap is refused (rest)
  PairShow p = {0, 0, 0, 0};
  pairShowRequest(p, 5000); CHECK(pairShowPaired(p)); CHECK(p.state == 0);
  CHECK(pairShowRequest(p, 6000));                                    // no rest after pairing
  printf("OK\n"); return 0;
}
''')
    exe = tmp_path / "t"
    subprocess.run(["g++", "-Wall", "-Wextra", "-Werror", "-I", str(FW), str(src), "-o", str(exe)], check=True)
    out = subprocess.run([str(exe)], capture_output=True, text=True)
    assert out.returncode == 0 and "OK" in out.stdout, out.stdout + out.stderr


@pytest.mark.skipif(_spw is None, reason="Playwright not installed")
def test_ui_pairing_screen_asks_buddy_to_show_pin(buddy):
    srv, url, clk = buddy
    srv.clock = __import__("time").monotonic
    with _spw() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
        try:
            pg = b.new_page(viewport={"width": 360, "height": 800})
            seen = []
            pg.on("request", lambda r: seen.append(r.url))
            pg.goto(url + "/")
            pg.wait_for_selector("#pin")
            pg.wait_for_timeout(800)
            assert any("/api/ping?pair=1" in u for u in seen), seen
            assert srv.pin_on_lcd()
            assert "Hold the Buddy button" not in pg.inner_text("body")
            pg.fill("#pin", PIN)
            pg.click("#pairgo")
            pg.wait_for_timeout(1500)
            assert not srv.pin_on_lcd(), "cleared after pairing"
            n = len([u for u in seen if "pair=1" in u])
            pg.wait_for_timeout(500)
            assert pg.evaluate("window.__BUDDY_TEST__.S.screen") != "pair"
        finally:
            b.close()
