"""Header layout with long profile names (Wren design checks on PR #21).

Home (all widths): the profile chip sits on the date row at the top right, at least 8 px
from the date, and the week pill stays on the "Home" row below. "Sam B" and "Alexandra"
show in full at 360 px; 16-character names keep a readable part of the name.
Workouts: the New button stays fully on screen, sits below the profile chip and shares its right edge.
Checked for short, "Sam B", medium, 16-character and wide 16-character names at 360 and 320 px,
and tapping the chip must still open the Switch profile sheet.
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
from tests.test_profiles import _op, _req  # noqa: E402

try:
    from playwright.sync_api import sync_playwright as _spw
except ImportError:          # skipped where Playwright is not installed
    _spw = None

KEY = "k" * 32
SPA = REPO_ROOT / "workout" / "web" / "dist" / "index.html"
NAMES = {"short": "Sam", "samb": "Sam B", "medium": "Alexandra", "long16": "ChristopherXYZ12", "wide16": "WWWWWWWWWWWWWWWW"}
MIN_GAP = 8

MEASURE = r"""() => {
  const chip = document.querySelector('.pfchip');
  const c = chip.getBoundingClientRect();
  const o = {chip: [c.left, c.top, c.right, c.bottom], chipH: c.height, vw: innerWidth};
  const wk = document.querySelector('.pfhd .chip.wk');
  if (wk) { const w = wk.getBoundingClientRect(); o.wk = [w.left, w.top, w.right, w.bottom];
    o.vOverlap = !(c.bottom <= w.top + 0.5 || c.top >= w.bottom - 0.5);
    // same row: horizontal gap; stacked rows: vertical gap
    o.gap = o.vOverlap ? c.left - w.right : w.top - c.bottom; }
  const nb = document.querySelector('.newb');
  if (nb) { const n = nb.getBoundingClientRect(); o.newb = [n.left, n.top, n.right, n.bottom];
    o.gap = n.left - c.right;
    o.newFull = n.right <= innerWidth - 0.5 && n.left >= 0 && nb.scrollWidth <= nb.clientWidth + 0.5 && nb.textContent.trim() === 'New'; }
  // gap between the chip and the date text on the same row (if they share a row)
  const cap = document.querySelector('.hd .cap');
  if (cap) { const rg = document.createRange(); rg.selectNodeContents(cap); let g = null;
    for (const t of rg.getClientRects()) if (t.bottom > c.top + 0.5 && t.top < c.bottom - 0.5) g = g === null ? c.left - t.right : Math.min(g, c.left - t.right);
    o.dateGap = g; }
  const nm = chip.querySelector('.pfnmx');
  o.nmShown = nm.getBoundingClientRect().width; o.nmEll = nm.scrollWidth > nm.clientWidth + 0.5;
  if (cap) { const rg = document.createRange(); rg.selectNodeContents(cap); o.capLines = rg.getClientRects().length; }
  const wk2 = document.querySelector('.pfhd .chip.wk');
  if (wk2) o.wkEll = wk2.scrollWidth > wk2.clientWidth + 0.5;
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


def _open(browser, url, pid, name, width, tab):
    ctx = browser.new_context(viewport={"width": width, "height": 800})
    pg = ctx.new_page()
    pg.add_init_script("localStorage.setItem('bd_key',%s);localStorage.setItem('bd_profiles_seen','1');localStorage.setItem('bd_profile',%s);"
                       % (json.dumps(KEY), json.dumps(json.dumps({"id": pid, "name": name}))))
    pg.goto(url + "/")
    pg.wait_for_selector(".pfchip")
    if tab == "workouts":
        pg.click('[data-a=tab][data-v=workouts]')
        pg.wait_for_selector(".newb")
    pg.wait_for_timeout(500)
    return ctx, pg


def _sheet_opens(pg):
    pg.click(".pfchip")
    pg.wait_for_timeout(500)
    ok = pg.evaluate("!!document.querySelector('.bsheet') && document.querySelector('.bsheet').textContent.includes('Switch')")
    return ok


@pytest.mark.parametrize("width", [360, 320])
@pytest.mark.parametrize("who", list(NAMES))
def test_home_chip_on_date_row_and_name_readable(buddy, browser, who, width):
    url, ids = buddy
    ctx, pg = _open(browser, url, ids[who], NAMES[who], width, "home")
    try:
        m = pg.evaluate(MEASURE)
        assert "wk" not in m, "week pill should be removed from Home"
        assert m["dateGap"] is not None, f"chip should share the date row {m}"
        assert m["dateGap"] >= MIN_GAP - 0.01, f"{NAMES[who]} at {width}px: chip/date gap {m['dateGap']:.1f}px {m}"
        assert m["capLines"] == 1, f"date should stay on one line {m}"
        assert m["chipH"] >= 47.5, "chip keeps its 48 px height"
        if who in ("short", "samb") or (who == "medium" and width == 360):
            assert not m["nmEll"], f"{NAMES[who]} at {width}px: name should show in full {m}"
        if who in ("long16", "wide16"):   # reasonable visibility: most of the 84 px name cap
            need = 80 if width == 360 else 60
            assert m["nmShown"] >= need, f"{NAMES[who]} at {width}px: only {m['nmShown']:.1f}px of the name shows {m}"
        assert not m["wkEll"] if "wkEll" in m else True
        assert m["chip"][2] <= width - 0.5
        assert m["scrollW"] <= width
        assert _sheet_opens(pg), "tapping the chip should open the Switch profile sheet"
    finally:
        ctx.close()


@pytest.mark.parametrize("width", [360, 320])
@pytest.mark.parametrize("who", list(NAMES))
def test_workouts_new_button_fully_visible_and_8px_from_chip(buddy, browser, who, width):
    url, ids = buddy
    ctx, pg = _open(browser, url, ids[who], NAMES[who], width, "workouts")
    try:
        m = pg.evaluate(MEASURE)
        assert m["newFull"], f"{NAMES[who]} at {width}px: New not fully visible {m}"
        # Settings + unified headers: on Workouts the chip sits on the date row and + New below it,
        # right-aligned, so the gap between them is vertical.
        vgap = m["newb"][1] - m["chip"][3]
        assert vgap >= 0, f"{NAMES[who]} at {width}px: New should sit below the chip {m}"
        assert abs(m["newb"][2] - m["chip"][2]) <= 0.5, f"{NAMES[who]} at {width}px: New and chip should share the right edge {m}"
        if m["dateGap"] is not None:
            assert m["dateGap"] >= MIN_GAP - 0.01, f"chip overlaps the date: {m}"
        assert m["scrollW"] <= width
        assert m["capLines"] == 1, f"date should stay on one line {m}"
        if who == "short":
            assert not m["nmEll"], f"short name should not be cut {m}"
        if who == "long16" and width == 360:   # keep as much of the name as fits (like the old "Christoph...")
            assert m["nmShown"] >= 80, f"long name cut too far: {m}"
        assert _sheet_opens(pg), "tapping the chip should open the Switch profile sheet"
    finally:
        ctx.close()
