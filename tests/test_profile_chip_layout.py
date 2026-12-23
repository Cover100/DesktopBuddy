"""Header without the top-right profile pill (Cody, 23 Dec 2026).

The top-right profile pill ("Cody v" / "<Name> v") is gone from Home and Workouts (and every other tab).
Home: the date and the "Home" title stay on one line each, with no horizontal overflow, whatever the
profile name length.
Workouts: "+ New" sits on its own on the right of the header, fully on screen, right-aligned with the
content edge and vertically inside the title block (no stacking), and the title stays on one line.
Checked for short, "Sam B", medium, 16-character and wide 16-character names at 360 and 320 px.
Profiles are switched from Settings -> Profile -> Switch profile (covered below).
"""
from __future__ import annotations

import json
import sys
import threading
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from workout.mock_server import BuddyStore, MockBuddyServer  # noqa: E402
from tests.test_profiles import _op  # noqa: E402

try:
    from playwright.sync_api import sync_playwright as _spw
except ImportError:          # skipped where Playwright is not installed
    _spw = None

KEY = "k" * 32
SPA = REPO_ROOT / "workout" / "web" / "dist" / "index.html"
NAMES = {"short": "Sam", "samb": "Sam B", "medium": "Alexandra", "long16": "ChristopherXYZ12", "wide16": "WWWWWWWWWWWWWWWW"}
TABS = [("today", ".hd.th"), ("workouts", ".newb"), ("cardio", ".hd.th"), ("progress", ".hd.th"), ("settings", ".hd.th")]

MEASURE = r"""() => {
  const o = {vw: innerWidth, chips: document.querySelectorAll('.pfchip, .pfhr, .pfnmx').length};
  const hd = document.querySelector('.hd.th').getBoundingClientRect(); o.hd = [hd.left, hd.top, hd.right, hd.bottom];
  const lines = e => { const rg = document.createRange(); rg.selectNodeContents(e); return rg.getClientRects().length; };
  const cap = document.querySelector('.hd .cap'), h1 = document.querySelector('.hd h1');
  o.capLines = lines(cap); o.h1Lines = lines(h1);
  o.h1Cut = h1.scrollWidth > h1.clientWidth + 0.5;
  const nb = document.querySelector('.hd .newb');
  if (nb) { const n = nb.getBoundingClientRect(); o.newb = [n.left, n.top, n.right, n.bottom];
    o.newFull = n.right <= innerWidth - 0.5 && n.left >= 0 && nb.scrollWidth <= nb.clientWidth + 0.5 && nb.textContent.trim() === 'New';
    o.newGapH1 = n.left - h1.getBoundingClientRect().right; }
  o.appRight = document.querySelector('.scr').getBoundingClientRect().right;
  o.appSL = document.querySelector('.app').scrollLeft;
  o.scrollW = document.documentElement.scrollWidth;
  return o;
}"""


@pytest.fixture(scope="module")
def buddy(tmp_path_factory):
    import subprocess
    subprocess.run(["node", str(REPO_ROOT / "workout" / "web" / "src" / "build.mjs")], cwd=REPO_ROOT, check=True, capture_output=True)
    store = BuddyStore(tmp_path_factory.mktemp("chip") / "data")
    srv = MockBuddyServer(("127.0.0.1", 0), store, index_html=SPA, pin="482913", api_key=KEY)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}"
    ids = {}
    for k, n in NAMES.items():
        code, _, body = _op(url, {"op": "create", "name": n})
        assert code == 201, body
        ids[k] = json.loads(body)["profiles"][-1]["id"]
    try:
        yield url, ids
    finally:
        srv.shutdown()
        srv.server_close()


@pytest.fixture(scope="module")
def browser():
    if _spw is None:
        pytest.skip("Playwright not installed")
    with _spw() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
        try:
            yield b
        finally:
            b.close()


def _open(browser, url, pid, name, width, tab="today"):
    ctx = browser.new_context(viewport={"width": width, "height": 800})
    pg = ctx.new_page()
    pg.add_init_script("localStorage.setItem('bd_key',%s);localStorage.setItem('bd_profiles_seen','1');localStorage.setItem('bd_profile',%s);"
                       % (json.dumps(KEY), json.dumps(json.dumps({"id": pid, "name": name}))))
    pg.goto(url + "/")
    pg.wait_for_selector(".hd.th")
    if tab != "today":
        pg.click(f'[data-a=tab][data-v={tab}]')
    pg.wait_for_timeout(500)
    return ctx, pg


def _no_pill_anywhere(pg, width):
    for tab, sel in TABS:
        pg.click(f'[data-a=tab][data-v={tab}]')
        pg.wait_for_selector(sel)
        pg.wait_for_timeout(300)
        assert pg.locator(".pfchip, .pfhr, .pfnmx").count() == 0, f"{tab}: profile pill still in the header"
        assert pg.evaluate("document.documentElement.scrollWidth") <= width, f"{tab}: horizontal overflow"
    pg.click('[data-a=setv][data-v=backup]')
    pg.wait_for_timeout(300)
    assert pg.locator(".pfchip, .pfhr, .pfnmx").count() == 0, "Settings/Backup: profile pill still in the header"


@pytest.mark.parametrize("width", [360, 320])
@pytest.mark.parametrize("who", list(NAMES))
def test_home_header_has_no_profile_pill(buddy, browser, who, width):
    url, ids = buddy
    ctx, pg = _open(browser, url, ids[who], NAMES[who], width)
    try:
        m = pg.evaluate(MEASURE)
        assert m["chips"] == 0, f"profile pill should be removed from Home {m}"
        assert m["capLines"] == 1, f"date should stay on one line {m}"
        assert m["h1Lines"] == 1 and not m["h1Cut"], f"title should stay on one line {m}"
        assert m["appSL"] == 0 and m["scrollW"] <= width, f"horizontal overflow {m}"
        _no_pill_anywhere(pg, width)
    finally:
        ctx.close()


@pytest.mark.parametrize("width", [360, 320])
@pytest.mark.parametrize("who", list(NAMES))
def test_workouts_new_button_alone_on_right_of_header(buddy, browser, who, width):
    url, ids = buddy
    ctx, pg = _open(browser, url, ids[who], NAMES[who], width, "workouts")
    try:
        m = pg.evaluate(MEASURE)
        assert m["chips"] == 0, f"profile pill should be removed from Workouts {m}"
        assert m["newFull"], f"{NAMES[who]} at {width}px: New not fully visible {m}"
        # + New is the only thing on the right: right-aligned with the content edge ...
        assert abs(m["newb"][2] - m["hd"][2]) <= 0.5, f"{NAMES[who]} at {width}px: New should be right-aligned {m}"
        # ... and on the same row as the title block (not stacked), inside its vertical span.
        assert m["newb"][1] >= m["hd"][1] - 0.5 and m["newb"][3] <= m["hd"][3] + 0.5, \
            f"{NAMES[who]} at {width}px: New should sit within the header row {m}"
        assert m["newGapH1"] >= 8, f"{NAMES[who]} at {width}px: New too close to the title {m}"
        assert m["capLines"] == 1 and m["h1Lines"] == 1 and not m["h1Cut"], f"date/title should stay on one line {m}"
        assert m["appSL"] == 0 and m["scrollW"] <= width, f"horizontal overflow {m}"
    finally:
        ctx.close()


@pytest.mark.parametrize("width", [360, 320])
def test_switch_profile_from_settings_profile(buddy, browser, width):
    url, ids = buddy
    ctx, pg = _open(browser, url, ids["short"], NAMES["short"], width)
    try:
        pg.click('[data-a=tab][data-v=settings]')
        pg.wait_for_selector(".scr .pfcard")
        assert pg.locator(".scr .pfcard .pfid b").inner_text() == "Sam"
        pg.click(".scr .pfcard [data-a=pfswitch]")
        pg.wait_for_selector(".bsheet [data-a=pfpick]")
        assert "Switch" in pg.locator(".bsheet").inner_text()
        pg.click(f".bsheet [data-a=pfpick][data-v={ids['medium']}]")
        pg.wait_for_timeout(1200)
        assert json.loads(pg.evaluate("localStorage.getItem('bd_profile')"))["id"] == ids["medium"], "profile should switch"
        pg.click('[data-a=tab][data-v=settings]')
        pg.wait_for_selector(".scr .pfcard")
        assert pg.locator(".scr .pfcard .pfid b").inner_text() == "Alexandra", "Settings -> Profile shows the new profile"
        assert pg.locator(".pfchip").count() == 0
        # Manage profiles and Rename stay reachable from the same card.
        pg.click(".scr .pfcard [data-a=pfmanage]")
        pg.wait_for_timeout(500)
        assert pg.locator(".bsheet, .ov").count() >= 1, "Manage profiles should open"
    finally:
        ctx.close()
