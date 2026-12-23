"""Settings tab and one shared header for the 5 main tabs (Cody, 23 Dec 2026).

- The 5th bottom-nav tab is "Settings" (gear icon) with a Profile | Backup switcher like Reports Charts | History.
  It opens on Profile (profile card); Backup shows LittleFS storage, Export, Import, the Device card and Firmware update.
- Home, Workouts, Cardio, Reports and Settings share one header: today's date above the bold title on the left,
  and nothing on the right except "+ New" on Workouts. The top-right profile pill was removed (Cody, 23 Dec 2026),
  so no .pfchip may appear on any tab. The date and <h1> must sit at the same position (0 px jump) on all 5 tabs,
  at 360x800 and 320x800, with "Cody" and with "Hale test". No horizontal overflow.
- The Workouts title is plain bold "Workouts" (no <em>, font-style normal) and "+ New" is right-aligned on its own.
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
TABS = [("today", "Home"), ("workouts", "Workouts"), ("cardio", "Cardio"), ("progress", "Reports"), ("settings", "Settings")]
TOL = 0.01   # 0 px jump (sub-pixel rounding only)

MEASURE = r"""() => {
  const q = s => document.querySelector(s);
  const box = e => { const r = e.getBoundingClientRect(); return {top: r.top, left: r.left, right: r.right, bottom: r.bottom}; };
  const h1 = q('.hd h1'), nb = q('.hd .newb'), hd = q('.hd.th');
  return {cap: box(q('.hd .cap')), capT: q('.hd .cap').textContent, h1: box(h1), h1T: h1.textContent.trim(),
    h1em: !!h1.querySelector('em, i'), h1style: getComputedStyle(h1).fontStyle, h1weight: getComputedStyle(h1).fontWeight,
    chips: document.querySelectorAll('.pfchip, .pfhr, .pfnmx').length,
    newb: nb ? box(nb) : null, hd: box(hd), newT: nb ? nb.textContent.trim() : null, newCut: nb ? nb.scrollWidth > nb.clientWidth + 0.5 : null,
    nav: [...document.querySelectorAll('.tabs button')].map(b => b.dataset.v + ':' + b.querySelector('.lb').textContent).join('|'),
    gear: !!q('.tabs [data-v=settings] use[href="#i-gear"]'),
    sw: document.documentElement.scrollWidth, appSL: q('.app').scrollLeft, appSW: q('.app').scrollWidth, vw: innerWidth};
}"""


@pytest.fixture(scope="module")
def buddy(tmp_path_factory):
    import subprocess
    subprocess.run(["node", str(REPO_ROOT / "workout" / "web" / "src" / "build.mjs")], cwd=REPO_ROOT, check=True, capture_output=True)
    store = BuddyStore(tmp_path_factory.mktemp("settings") / "data")
    srv = MockBuddyServer(("127.0.0.1", 0), store, index_html=SPA, pin="482913", api_key=KEY)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}"
    code, _, body = _op(url, {"op": "create", "name": "Hale test"})
    assert code == 201, body
    ids = {"Cody": "p1", "Hale test": json.loads(body)["profiles"][-1]["id"]}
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


def _open(browser, url, pid, name, width):
    ctx = browser.new_context(viewport={"width": width, "height": 800})
    pg = ctx.new_page()
    pg.add_init_script("localStorage.setItem('bd_key',%s);localStorage.setItem('bd_profiles_seen','1');localStorage.setItem('bd_profile',%s);"
                       % (json.dumps(KEY), json.dumps(json.dumps({"id": pid, "name": name}))))
    pg.goto(url + "/")
    pg.wait_for_selector(".hd.th")
    pg.wait_for_timeout(500)
    return ctx, pg


@pytest.mark.parametrize("width", [360, 320])
@pytest.mark.parametrize("name", ["Cody", "Hale test"])
def test_five_tabs_share_header_position(buddy, browser, name, width):
    url, ids = buddy
    ctx, pg = _open(browser, url, ids[name], name, width)
    try:
        seen = {}
        for tab, title in TABS:
            pg.click(f'[data-a=tab][data-v={tab}]')
            pg.wait_for_timeout(400)
            m = pg.evaluate(MEASURE)
            seen[tab] = m
            assert m["h1T"] == title, f"{tab}: title {m['h1T']!r}"
            assert m["chips"] == 0, f"{tab}: profile pill should be gone {m}"
            assert m["appSL"] == 0, f"{tab}: page scrolled sideways by {m['appSL']}px {m}"
            assert m["sw"] <= width, f"{tab}: horizontal overflow {m}"
            if tab == "workouts":
                assert m["h1em"] is False and m["h1style"] == "normal", f"Workouts title should be plain (not italic) {m}"
                assert int(m["h1weight"]) >= 700, f"Workouts title should be bold {m}"
                assert m["newb"] is not None and m["newT"] == "New" and not m["newCut"], f"Workouts + New missing/cut {m}"
                assert abs(m["newb"]["right"] - m["hd"]["right"]) <= 0.5, f"Workouts + New should be right-aligned {m}"
                assert m["newb"]["top"] >= m["hd"]["top"] - 0.5 and m["newb"]["bottom"] <= m["hd"]["bottom"] + 0.5, \
                    f"Workouts + New should sit on the header row beside the title {m}"
                assert m["newb"]["left"] - m["h1"]["right"] >= 8, f"Workouts + New too close to the title {m}"
            else:
                assert m["newb"] is None, f"{tab}: unexpected + New in header"
        ref = seen["cardio"]
        for tab, m in seen.items():
            for part in ("cap", "h1"):
                for k in ("top", "left"):
                    d = abs(m[part][k] - ref[part][k])
                    assert d <= TOL, f"{name} at {width}px: {tab} {part}.{k} differs from Cardio by {d:.2f}px {seen}"
        nav = seen["today"]["nav"]
        assert nav == "today:Home|workouts:Workouts|cardio:Cardio|progress:Reports|settings:Settings", nav
        assert seen["today"]["gear"], "Settings tab should use the gear icon"
    finally:
        ctx.close()


@pytest.mark.parametrize("width", [360, 320])
def test_settings_profile_and_backup_subtabs(buddy, browser, width):
    url, ids = buddy
    ctx, pg = _open(browser, url, ids["Cody"], "Cody", width)
    try:
        pg.click('[data-a=tab][data-v=settings]')
        pg.wait_for_timeout(400)
        seg = pg.evaluate("[...document.querySelectorAll('.scr .seg button')].map(b => b.textContent + ':' + b.getAttribute('aria-pressed')).join('|')")
        assert seg == "Profile:true|Backup:false", f"Settings should open on Profile: {seg}"
        assert pg.locator(".scr .pfcard").count() == 1, "Profile sub-tab should show the profile card"
        assert pg.locator("[data-c=impfile]").count() == 0, "Profile sub-tab should not show backup controls"
        for label in ("Switch profile", "Rename", "Manage profiles", "Delete this profile"):
            assert label in pg.locator(".scr .pfcard").inner_text(), label

        pg.click('[data-a=setv][data-v=backup]')
        pg.wait_for_timeout(400)
        seg = pg.evaluate("[...document.querySelectorAll('.scr .seg button')].map(b => b.textContent + ':' + b.getAttribute('aria-pressed')).join('|')")
        assert seg == "Profile:false|Backup:true", seg
        text = pg.locator(".scr").inner_text()
        for label in ("LittleFS storage", "Export", "Import", "Device", "Alert sound at 0 s", "Firmware update"):
            assert label in text, f"Backup sub-tab missing {label!r}: {text}"
        assert pg.locator("[data-c=impfile]").count() == 1
        assert pg.locator("#ota").count() == 1, "Firmware update (OTA) card missing"
        assert pg.locator(".scr .pfcard").count() == 0
        assert pg.evaluate("document.querySelector('.hd h1').getBoundingClientRect().top") == pytest.approx(33.5, abs=1.0)

        pg.click('[data-a=setv][data-v=profile]')
        pg.wait_for_timeout(300)
        assert pg.locator(".scr .pfcard").count() == 1, "switching back to Profile"
    finally:
        ctx.close()
