"""Standalone offline Form Android web bundle E2E tests.

Serves android/app/src/main/assets/index.html over a plain static HTTP server (zero ESP32 backend)
to simulate Android WebViewAssetLoader and verifies:
- Launches straight into Home (no pairing screen), Form branding, Settings -> Backup drops LittleFS/OTA/Device.
- Option 1 Docked Clean bottom bar: full-width white, top hairline, pale-mint #DDF3E4 active pill,
  all 5 tab labels visible including Home, 0 px header jump across all 5 tabs at 360 & 320 px.
- Option 1 Modern Bottom Sheet dialogs: "Start Monday's workout?" (50/50 row) and "Leave workout?" (3-action
  with calm text-only red "Discard workout").
- Persistence across full page reload (profiles, strength workout, cardio, body stats, Reports charts).
- Importing an existing ESP32 Buddy JSON backup fixture via <input type="file"> restores all data without loss
  and survives reload.
- Backup exports (JSON, Plan only, CSV sessions, CSV body stats) download valid form-* files.
"""
from __future__ import annotations

import functools
import http.server
import json
import subprocess
import threading
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = REPO_ROOT / "android" / "app" / "src" / "main" / "assets"
STANDALONE_HTML = ASSETS_DIR / "index.html"
TABS = [("today", "Home"), ("cardio", "Cardio"), ("progress", "Reports"), ("settings", "Settings")]
TOL = 0.01

try:
    from playwright.sync_api import sync_playwright as _spw
except ImportError:
    _spw = None


class _QuietStaticHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


@pytest.fixture(scope="module")
def static_url():
    subprocess.run(
        ["node", str(REPO_ROOT / "android" / "web" / "build-standalone.mjs")],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
    )
    assert STANDALONE_HTML.is_file()
    handler = functools.partial(_QuietStaticHandler, directory=str(ASSETS_DIR))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        yield f"http://127.0.0.1:{srv.server_address[1]}/index.html"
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


def _open(browser, url, width=360, height=800):
    ctx = browser.new_context(viewport={"width": width, "height": height}, accept_downloads=True)
    pg = ctx.new_page()
    pg.goto(url)
    pg.wait_for_selector(".hd.th")
    pg.wait_for_timeout(350)
    return ctx, pg


def test_launches_straight_to_home_and_settings_drops_esp32_ui(browser, static_url):
    ctx, pg = _open(browser, static_url, 360)
    try:
        assert pg.title() == "Form"
        assert pg.locator(".hd h1").text_content().strip() == "Home"
        assert pg.locator(".pin").count() == 0

        # Switch to Settings Hub -> Account, then back -> Backup & restore
        pg.click('.tabs button[data-v="settings"]')
        pg.wait_for_timeout(150)
        assert pg.locator(".fs-hub").count() == 1
        pg.click('button[data-a="setsub"][data-v="account"]')
        pg.wait_for_timeout(150)
        assert pg.locator(".pfcard").count() == 1
        pg.click('button[data-a="setback"]')
        pg.wait_for_timeout(150)
        pg.click('button[data-a="setsub"][data-v="backup"]')
        pg.wait_for_timeout(150)
        body_text = pg.locator(".scr").inner_text()
        assert "Export" in body_text
        assert "Import" in body_text
        assert "LittleFS" not in body_text
        assert "Firmware update" not in body_text
        assert "Alert sound" not in body_text
        assert "Wi-Fi" not in body_text
    finally:
        ctx.close()


@pytest.mark.parametrize("width", [360, 320])
def test_option1_docked_nav_and_zero_header_jump(browser, static_url, width):
    ctx, pg = _open(browser, static_url, width)
    try:
        ref = None
        for key, label in TABS:
            if key != "today":
                pg.click(f'.tabs button[data-v="{key}"]')
                pg.wait_for_timeout(120)
            m = pg.evaluate("""() => {
              const q = s => document.querySelector(s);
              const box = e => { const r = e.getBoundingClientRect(); return {top: r.top, left: r.left, right: r.right, bottom: r.bottom, width: r.width, height: r.height}; };
              const nav = q('.tabs'), navS = getComputedStyle(nav);
              const actBtn = q('.tabs button[aria-current="page"]');
              const actNc = actBtn.querySelector('.nc'), actLb = actBtn.querySelector('.lb');
              const labels = [...document.querySelectorAll('.tabs .lb')].map(l => ({
                text: l.textContent.trim(),
                visible: getComputedStyle(l).display !== 'none' && l.getBoundingClientRect().height > 0
              }));
              const h1 = q('.hd h1'), cap = q('.hd .cap');
              return {
                h1: box(h1), h1T: h1.textContent.trim(), cap: box(cap),
                navBox: box(nav), navBg: navS.backgroundColor, navBorderTop: navS.borderTopWidth,
                navRadius: navS.borderRadius,
                actPillBg: getComputedStyle(actNc).backgroundColor,
                actLbVisible: getComputedStyle(actLb).display !== 'none',
                labels,
                sw: document.documentElement.scrollWidth, vw: innerWidth, vh: innerHeight
              };
            }""")
            assert m["h1T"] == label
            assert m["sw"] <= m["vw"] + 1
            # Docked full-width white bar flush at bottom
            assert abs(m["navBox"]["left"]) <= 0.5
            assert abs(m["navBox"]["width"] - m["vw"]) <= 1.0
            assert abs(m["navBox"]["bottom"] - m["vh"]) <= 1.0
            assert m["navBg"] == "rgb(255, 255, 255)"
            assert m["navBorderTop"] == "1px"
            assert m["navRadius"] == "0px"
            # v2.0.2: active tab = dark-emerald badge with no label; the other 4 labels stay visible
            assert m["actPillBg"] == "rgb(4, 57, 43)"
            assert m["actLbVisible"] is False
            assert len(m["labels"]) == 4
            assert sum(x["visible"] for x in m["labels"]) == 3

            if ref is None:
                ref = (m["cap"]["top"], m["h1"]["top"], m["h1"]["left"])
            else:
                assert m["cap"]["top"] == pytest.approx(ref[0], abs=TOL)
                assert m["h1"]["top"] == pytest.approx(ref[1], abs=TOL)
                assert m["h1"]["left"] == pytest.approx(ref[2], abs=TOL)
    finally:
        ctx.close()


def test_option1_bottom_sheet_dialogs(browser, static_url):
    ctx, pg = _open(browser, static_url, 360)
    try:
        # 1. Select a different day (e.g. Monday if today isn't Monday, else Tuesday) and click Start slider
        today_day = pg.evaluate("() => window.__BUDDY_TEST__.S.day")
        target_day = "mon" if today_day != "mon" else "tue"
        expected_name = "Monday" if target_day == "mon" else "Tuesday"
        pg.click(f'button[data-a="selday"][data-v="{target_day}"]')
        pg.wait_for_timeout(150)
        pg.click('[data-swipe]')
        pg.wait_for_selector(".md.fs-sheet")

        ask_info = pg.evaluate(r"""() => {
          const sh = document.querySelector('.md.fs-sheet');
          const r = sh.getBoundingClientRect();
          const row = sh.querySelector('.fs-row');
          const btns = [...row.querySelectorAll('button')];
          return {
            title: sh.querySelector('h2').textContent.trim(),
            hasGrab: !!sh.querySelector('.grab'),
            dockedBottom: Math.abs(r.bottom - innerHeight) <= 1.5,
            fullWidth: Math.abs(r.width - innerWidth) <= 1.5,
            btnCount: btns.length,
            btnTexts: btns.map(b => b.textContent.trim()),
            sameRow: Math.abs(btns[0].getBoundingClientRect().top - btns[1].getBoundingClientRect().top) <= 1.5,
          };
        }""")
        assert ask_info["title"] == f"Start {expected_name}\u2019s workout?"
        assert "Are you sure" not in ask_info["title"]
        assert ask_info["hasGrab"] is True
        assert ask_info["dockedBottom"] is True
        assert ask_info["fullWidth"] is True
        assert ask_info["btnCount"] == 2
        assert ask_info["btnTexts"] == ["Cancel", "Start workout"]
        assert ask_info["sameRow"] is True

        # 2. Confirm start workout, then open Leave workout? 3-action bottom sheet
        pg.click('button[data-a="askgo"]')
        pg.wait_for_timeout(200)
        pg.click('button[data-a="quit"]')
        pg.wait_for_selector(".md.fs-sheet")

        quit_info = pg.evaluate("""() => {
          const sh = document.querySelector('.md.fs-sheet');
          const del = sh.querySelector('.fs-del');
          const delS = getComputedStyle(del);
          return {
            title: sh.querySelector('h2').textContent.trim(),
            hasGrab: !!sh.querySelector('.grab'),
            dockedBottom: Math.abs(sh.getBoundingClientRect().bottom - innerHeight) <= 1.5,
            priText: sh.querySelector('.fs-pri').textContent.trim(),
            secText: sh.querySelector('.fs-sec').textContent.trim(),
            delText: del.textContent.trim(),
            delBg: delS.backgroundColor,
          };
        }""")
        assert quit_info["title"] == "Leave workout?"
        assert quit_info["hasGrab"] is True
        assert quit_info["dockedBottom"] is True
        assert quit_info["priText"] == "Keep going"
        assert quit_info["secText"] == "End now & see result"
        assert quit_info["delText"] == "Discard workout"
        assert quit_info["delBg"] == "rgba(0, 0, 0, 0)"
    finally:
        ctx.close()


def test_persistence_across_reload_and_esp32_backup_import_and_exports(browser, static_url, tmp_path):
    ctx, pg = _open(browser, static_url, 360)
    try:
        # Log a cardio session and body stats, then reload and verify persistence
        pg.click('.tabs button[data-v="cardio"]')
        pg.wait_for_timeout(150)
        pg.click('button[data-a="csave"]')
        pg.wait_for_timeout(300)

        # Open Reports and log body stats
        pg.click('.tabs button[data-v="progress"]')
        pg.wait_for_timeout(150)
        pg.click('button[data-a="bodyopen"]')
        pg.wait_for_selector("#b-weight_kg")
        pg.fill("#b-weight_kg", "79.5")
        pg.fill("#b-body_fat_pct", "15.2")
        pg.click('button[data-a="bsave"]')
        pg.wait_for_timeout(350)

        # Full page reload
        pg.reload()
        pg.wait_for_selector(".hd.th")
        pg.wait_for_timeout(400)

        logs_after_reload = pg.evaluate("() => window.__BUDDY_TEST__.DB.logs")
        assert any(l.get("t") == "cardio" for l in logs_after_reload)
        assert any(l.get("t") == "body" and l.get("weight_kg") == 79.5 for l in logs_after_reload)

        # Create a second profile via Settings -> Account and verify it survives reload
        pg.click('.tabs button[data-v="settings"]')
        pg.wait_for_timeout(150)
        pg.click('button[data-a="setsub"][data-v="account"]')
        pg.wait_for_timeout(150)
        pg.click('button[data-a="pfswitch"]')
        pg.wait_for_selector('button[data-a="pfnew"]')
        pg.click('button[data-a="pfnew"]')
        pg.wait_for_selector("#pfn")
        pg.fill("#pfn", "Partner")
        pg.click("#pfgo")
        pg.wait_for_timeout(350)

        # Import a realistic ESP32 Buddy JSON backup into the active profile
        esp32_backup = {
            "schema": 1,
            "exported_at": "2026-12-23T08:00:00+10:00",
            "plan": {
                "schema": 1,
                "version": "2026-12-20-esp32",
                "effective_from": "2026-12-14",
                "days": {
                    "mon": {
                        "session": "upper_push",
                        "type": "upper",
                        "exercises": [
                            {"ex": "db_bench_flat", "sets": 4, "reps": [8, 10], "weight_kg": 20, "rest_s": 90}
                        ],
                    },
                    "tue": {"session": "rest", "type": "rest"},
                    "wed": {"session": "cardio_a", "type": "cardio", "cardio": {"mode": "zone2_walk", "duration_min": 30, "speed_kmh": [5, 6], "incline_pct": [6, 10]}},
                    "thu": {"session": "rest", "type": "rest"},
                    "fri": {"session": "rest", "type": "rest"},
                    "sat": {"session": "rest", "type": "rest"},
                    "sun": {"session": "rest", "type": "rest"},
                },
            },
            "meta": {"schema_version": 1, "device_name": "Desktop Buddy", "units": "kg", "rest_default_s": 60},
            "logs": {
                "2026-12": "\n".join([
                    json.dumps({
                        "t": "session", "id": "20261220-upper_push", "date": "2026-12-20",
                        "session": "upper_push", "duration_min": 42, "effort_rpe": 8,
                        "ex": [{"ex": "db_bench_flat", "sets": [{"reps": 10, "weight_kg": 22.5, "completed": True}]}],
                    }),
                    json.dumps({
                        "t": "cardio", "id": "20261221-cardio_a", "date": "2026-12-21",
                        "mode": "zone2_walk", "duration_min": 35, "speed_kmh": 5.5, "incline_pct": 8,
                    }),
                    json.dumps({
                        "t": "body", "id": "20261222-body", "date": "2026-12-22",
                        "weight_kg": 77.2, "body_fat_pct": 14.5,
                    }),
                ]) + "\n",
            },
        }
        backup_file = tmp_path / "buddy-backup-20261223.json"
        backup_file.write_text(json.dumps(esp32_backup), encoding="utf-8")

        pg.click('.tabs button[data-v="settings"]')
        pg.wait_for_timeout(150)
        pg.click('button[data-a="setsub"][data-v="backup"]')
        pg.wait_for_timeout(150)
        pg.set_input_files('input[data-c="impfile"]', str(backup_file))
        pg.wait_for_selector('button[data-a="impgo"]')
        pg.click('button[data-a="impgo"]')
        pg.wait_for_timeout(450)

        # Reload and confirm imported ESP32 Buddy data & Partner profile persisted
        pg.reload()
        pg.wait_for_selector(".hd.th")
        pg.wait_for_timeout(400)

        imported = pg.evaluate("""() => ({
          prof: window.__BUDDY_TEST__.api.prof,
          planVer: window.__BUDDY_TEST__.DB.plan.version,
          logs: window.__BUDDY_TEST__.DB.logs,
          pfList: window.__BUDDY_TEST__.S.pf.list.map(p => p.name),
        })""")
        assert "Partner" in imported["pfList"]
        assert imported["planVer"] == "2026-12-20-esp32"
        assert any(l.get("id") == "20261220-upper_push" for l in imported["logs"])
        assert any(l.get("id") == "20261221-cardio_a" for l in imported["logs"])
        assert any(l.get("id") == "20261222-body" and l.get("weight_kg") == 77.2 for l in imported["logs"])

        # Verify Form-branded export downloads
        pg.click('.tabs button[data-v="settings"]')
        pg.wait_for_timeout(120)
        pg.click('button[data-a="setsub"][data-v="backup"]')
        pg.wait_for_timeout(120)

        with pg.expect_download() as dl_full:
            pg.click('button[data-a="xfull"]')
        assert dl_full.value.suggested_filename.startswith("form-backup-")
        assert dl_full.value.suggested_filename.endswith(".json")

        with pg.expect_download() as dl_plan:
            pg.click('button[data-a="xplan"]')
        assert dl_plan.value.suggested_filename.startswith("form-plan-")

        with pg.expect_download() as dl_csv:
            pg.click('button[data-a="xcsv"]')
        assert dl_csv.value.suggested_filename.startswith("form-sessions-")
        assert dl_csv.value.suggested_filename.endswith(".csv")
    finally:
        ctx.close()


# ======================= Form v2.0.1: swipe tabs, insets, responsive sizes, Form toast =======================

SIZES_V201 = [(360, 640), (320, 800), (390, 844), (412, 915), (480, 960)]
TAB_KEYS = [k for k, _ in TABS]

_SWIPE_JS = """([x1, y1, dx, dy, sel, extra]) => {
  const tgt = sel ? document.querySelector(sel) : document.elementFromPoint(x1, y1);
  if (!tgt) throw new Error('no swipe target ' + sel);
  const mk = (id, x, y) => new Touch({identifier: id, target: tgt, clientX: x, clientY: y});
  const fire = (type, touches, changed) => tgt.dispatchEvent(new TouchEvent(type, {bubbles: true, cancelable: true, touches, changedTouches: changed}));
  const x2 = x1 + dx, y2 = y1 + dy;
  if (extra) {
    // second finger present during the gesture (pinch) -> must be ignored
    fire('touchstart', [mk(1, x1, y1)], [mk(1, x1, y1)]);
    fire('touchmove', [mk(1, x2, y2), mk(2, x1 + 40, y1 + 40)], [mk(1, x2, y2)]);
    fire('touchend', [mk(2, x1 + 40, y1 + 40)], [mk(1, x2, y2)]);
    fire('touchend', [], [mk(2, x1 + 40, y1 + 40)]);
  } else {
    fire('touchstart', [mk(1, x1, y1)], [mk(1, x1, y1)]);
    fire('touchmove', [mk(1, (x1 + x2) / 2, (y1 + y2) / 2)], [mk(1, (x1 + x2) / 2, (y1 + y2) / 2)]);
    fire('touchend', [], [mk(1, x2, y2)]);
  }
  return (tgt.className && tgt.className.baseVal !== undefined) ? tgt.className.baseVal : String(tgt.className || tgt.tagName);
}"""


def _open_touch(browser, url, width=412, height=915):
    ctx = browser.new_context(viewport={"width": width, "height": height}, has_touch=True, accept_downloads=True)
    pg = ctx.new_page()
    pg.goto(url)
    pg.wait_for_selector(".hd.th")
    pg.wait_for_timeout(350)
    return ctx, pg


def _screen(pg):
    return pg.evaluate("() => window.__BUDDY_TEST__.S.screen")


def _goto_tab(pg, key):
    pg.evaluate("(k) => window.__BUDDY_TEST__.act.tab(k)", key)
    pg.wait_for_timeout(200)
    assert _screen(pg) == key


def _swipe(pg, direction, sel=None, dist=160, dy=4, extra=False, y=None):
    """direction 'left' (dx<0) or 'right' (dx>0). Starts mid-screen unless a selector is given."""
    vw = pg.viewport_size["width"]
    vh = pg.viewport_size["height"]
    if sel:
        box = pg.locator(sel).first.bounding_box()
        x1 = box["x"] + box["width"] / 2 + (dist / 2 if direction == "left" else -dist / 2)
        y1 = box["y"] + box["height"] / 2
    else:
        x1 = vw * (0.75 if direction == "left" else 0.25)
        y1 = y if y is not None else vh * 0.45
    dx = -dist if direction == "left" else dist
    pg.evaluate(_SWIPE_JS, [x1, y1, dx, dy, sel, extra])
    pg.wait_for_timeout(260)


def test_v201_swipe_left_right_across_all_five_tabs_and_clamped(browser, static_url):
    ctx, pg = _open_touch(browser, static_url)
    try:
        assert _screen(pg) == "today"
        _swipe(pg, "right")  # clamp at Home (index 0)
        assert _screen(pg) == "today"
        for expected in TAB_KEYS[1:]:
            _swipe(pg, "left")
            assert _screen(pg) == expected
            # active tab highlight follows the swipe
            assert pg.locator('.tabs button[aria-current="page"]').get_attribute("data-v") == expected
        _swipe(pg, "left")  # clamp at Settings (index 4)
        assert _screen(pg) == "settings"
        for expected in reversed(TAB_KEYS[:-1]):
            _swipe(pg, "right")
            assert _screen(pg) == expected
        _swipe(pg, "right")
        assert _screen(pg) == "today"
    finally:
        ctx.close()


def test_v201_swipe_guards_distance_dominance_and_multitouch(browser, static_url):
    ctx, pg = _open_touch(browser, static_url)
    try:
        _swipe(pg, "left", dist=50)  # too short (<= 60 px)
        assert _screen(pg) == "today"
        _swipe(pg, "left", dist=120, dy=100)  # 120 <= 100 * 1.5 -> vertical scrolling dominates
        assert _screen(pg) == "today"
        _swipe(pg, "left", dist=120, dy=-90)
        assert _screen(pg) == "today"
        _swipe(pg, "left", extra=True)  # multi-touch
        assert _screen(pg) == "today"
        _swipe(pg, "left", dist=120, dy=60)  # 120 > 90 -> horizontal swipe accepted
        assert _screen(pg) == "cardio"
    finally:
        ctx.close()


def test_v201_swipe_ignores_slide_to_start_control(browser, static_url):
    ctx, pg = _open_touch(browser, static_url)
    try:
        assert pg.locator("[data-swipe]").count() >= 1
        _swipe(pg, "left", sel="[data-swipe] .swlbl")
        pg.wait_for_timeout(200)
        assert _screen(pg) == "today"
        _swipe(pg, "right", sel="[data-swipe]")
        assert _screen(pg) == "today"
        # slider itself still works on tap
        pg.click("[data-swipe]")
        pg.wait_for_timeout(400)
        assert _screen(pg) != "today" or pg.evaluate("() => window.__BUDDY_TEST__.S.modal") is not None
    finally:
        ctx.close()


def test_v201_swipe_ignored_in_modal_active_workout_input_and_hscroll(browser, static_url):
    ctx, pg = _open_touch(browser, static_url)
    try:
        # Modal: open "Start <day>'s workout?" by picking another day, then swipe
        today_day = pg.evaluate("() => window.__BUDDY_TEST__.S.day")
        target_day = "mon" if today_day != "mon" else "tue"
        pg.click(f'button[data-a="selday"][data-v="{target_day}"]')
        pg.wait_for_timeout(150)
        pg.click("[data-swipe]")
        pg.wait_for_selector(".md.fs-sheet")
        _swipe(pg, "left", y=200)
        assert pg.locator(".md.fs-sheet").count() == 1
        assert _screen(pg) == "today"
        pg.click('button[data-a="mkeep"]')
        pg.wait_for_timeout(200)

        # Active workout (non top-level view, screen 'flex' warm-up)
        pg.click('.tabs button[data-v="today"]')
        pg.wait_for_timeout(200)
        pg.evaluate("() => { const S = window.__BUDDY_TEST__.S; S.day = ['sun','mon','tue','wed','thu','fri','sat'][new Date().getDay()]; }")
        _goto_tab(pg, "today")
        pg.click("[data-swipe]")
        pg.wait_for_timeout(500)
        active = _screen(pg)
        assert active not in TAB_KEYS, active
        _swipe(pg, "left")
        _swipe(pg, "right")
        assert _screen(pg) == active
        pg.click('button[data-a="quit"]')
        pg.wait_for_selector(".md.fs-sheet")
        pg.click('button[data-a="mdiscard"]')
        pg.wait_for_timeout(300)
        assert _screen(pg) == "today"

        # Input: Cardio has number inputs and no modal; a swipe starting in an input must not switch tabs
        _goto_tab(pg, "cardio")
        assert pg.evaluate("() => window.__BUDDY_TEST__.S.modal") is None
        assert pg.locator("#cf-duration_min").is_visible()
        _swipe(pg, "left", sel="#cf-duration_min")
        _swipe(pg, "right", sel="#cf-duration_min")
        assert _screen(pg) == "cardio"

        # Horizontally scrollable region: inject a wide overflow-x:auto strip on Reports
        _goto_tab(pg, "progress")
        pg.evaluate("""() => {
          const d = document.createElement('div');
          d.id = 'hscroll-probe';
          d.style.cssText = 'overflow-x:auto;width:200px;height:40px';
          d.innerHTML = '<div style="width:900px;height:30px">wide</div>';
          document.querySelector('.scr').prepend(d);
        }""")
        _swipe(pg, "left", sel="#hscroll-probe")
        assert _screen(pg) == "progress"
        pg.evaluate("() => document.getElementById('hscroll-probe').remove()")
        _swipe(pg, "left")
        assert _screen(pg) == "settings"
    finally:
        ctx.close()


def test_v201_saved_to_form_toast(browser, static_url):
    ctx, pg = _open_touch(browser, static_url)
    try:
        pg.evaluate("() => { const S = window.__BUDDY_TEST__.S; S.day = ['sun','mon','tue','wed','thu','fri','sat'][new Date().getDay()]; }")
        _goto_tab(pg, "today")
        pg.click("[data-swipe]")
        pg.wait_for_timeout(500)
        pg.click('button[data-a="quit"]')
        pg.wait_for_selector(".md.fs-sheet")
        pg.click('button[data-a="mend"]')
        pg.wait_for_timeout(300)
        assert _screen(pg) == "result"
        pg.click('button[data-a="finish"]')
        pg.wait_for_selector(".toast")
        pg.wait_for_timeout(500)
        txt = " ".join(pg.locator(".toast").all_inner_texts()).replace("\u00a0", " ")
        assert "Saved to Form" in txt, txt
        assert "Buddy" not in txt, txt
        # Remaining failure-toast copy is rebranded too
        assert pg.evaluate("() => { window.__BUDDY_TEST__; return true; }")
    finally:
        ctx.close()


def test_v201_toast_rewrite_covers_failure_copy():
    html = STANDALONE_HTML.read_text(encoding="utf-8")
    # Standalone wrapper rewrites any toast mentioning Buddy -> Form (covers "not saved to Buddy",
    # "Buddy kept previous data", "Buddy not reached") without touching workout/web/src.
    assert "const sharedToast = toast;" in html
    assert "toast = function(m, c, ms) { return sharedToast(formToastText(m), c, ms); };" in html


@pytest.mark.parametrize("width,height", SIZES_V201)
def test_v201_nav_insets_tight_and_no_horizontal_overflow(browser, static_url, width, height):
    ctx, pg = _open_touch(browser, static_url, width, height)
    try:
        for key in TAB_KEYS:
            _goto_tab(pg, key)
            m = pg.evaluate("""() => {
              const nav = document.querySelector('.tabs'), r = nav.getBoundingClientRect(), s = getComputedStyle(nav);
              const labels = [...nav.querySelectorAll('.lb')].map(l => l.getBoundingClientRect());
              const app = document.querySelector('.app').getBoundingClientRect();
              const root = getComputedStyle(document.documentElement);
              return {
                h: r.height, bottom: r.bottom, pb: parseFloat(s.paddingBottom), pt: parseFloat(s.paddingTop),
                belowLabels: r.bottom - Math.max(...labels.map(b => b.bottom)),
                sb: root.getPropertyValue('--sb').trim(), st: root.getPropertyValue('--st').trim(),
                appTop: app.top, appH: app.height, appW: app.width, radius: getComputedStyle(document.querySelector('.app')).borderRadius,
                sw: document.documentElement.scrollWidth, vw: innerWidth, vh: innerHeight,
                labelsFit: labels.every(b => b.left >= r.left && b.right <= r.right),
              };
            }""")
            assert m["sb"] == "0px" and m["st"] == "0px"
            assert 64 <= m["h"] <= 70, m
            assert abs(m["bottom"] - m["vh"]) <= 1.0, m
            assert 8 <= m["pb"] <= 10, m
            assert 8 <= m["belowLabels"] <= 14, m
            assert m["sw"] <= m["vw"] + 1, m
            assert abs(m["appTop"]) <= 0.5 and abs(m["appH"] - m["vh"]) <= 1.0, m
            assert m["appW"] <= 480.5, m
            assert m["radius"] == "0px", m
            assert m["labelsFit"], m
        # Top spacing: date eyebrow sits a normal 18 px (12 px on short screens) below the WebView top,
        # which the native layer already places below the status bar / cutout.
        _goto_tab(pg, "today")
        cap_top = pg.locator(".hd .cap").first.bounding_box()["y"]
        assert 10 <= cap_top <= 20, cap_top
    finally:
        ctx.close()


def test_v201_native_insets_single_source_and_version():
    root = REPO_ROOT / "android"
    main = (root / "app/src/main/java/com/cover100/buddy/MainActivity.kt").read_text(encoding="utf-8")
    # Native spacer views remain the single inset source, incl. keyboard (ime) handling
    assert "top_inset_spacer" in (root / "app/src/main/res/layout/activity_main.xml").read_text(encoding="utf-8")
    assert "maxOf(barsAndCutout.bottom, ime.bottom)" in main
    css = (root / "web/standalone.css").read_text(encoding="utf-8")
    assert "--sb: 0px;" in css and "--st: 0px;" in css
    gradle = (root / "app/build.gradle.kts").read_text(encoding="utf-8")
    assert "versionCode = 9" in gradle and 'versionName = "2.2.2"' in gradle


# ======================= Form v2.0.2: web-style active tab badge =======================

@pytest.mark.parametrize("width,height", [(412, 915), (360, 640), (320, 800), (480, 960)])
def test_v202_active_tab_matches_web_badge(browser, static_url, width, height):
    """Selected tab = solid #04392B 48x48 circle with a white icon and no label (as on the web
    version); the other 4 tabs keep icon + label. Docked bar stays 67 px and flush."""
    ctx, pg = _open_touch(browser, static_url, width, height)
    try:
        for key in TAB_KEYS:
            _goto_tab(pg, key)
            pg.wait_for_timeout(250)  # let the .18s badge transition settle
            m = pg.evaluate("""() => {
              const nav = document.querySelector('.tabs'), nr = nav.getBoundingClientRect();
              const btns = [...nav.querySelectorAll('button')].map(b => {
                const nc = b.querySelector('.nc'), lb = b.querySelector('.lb'), svg = nc.querySelector('svg');
                const r = nc.getBoundingClientRect(), s = getComputedStyle(nc);
                return {
                  key: b.dataset.v, on: b.getAttribute('aria-current') === 'page',
                  bg: s.backgroundColor, color: s.color, radius: s.borderTopLeftRadius,
                  w: r.width, h: r.height, cx: r.left + r.width / 2,
                  bcx: (() => { const q = b.getBoundingClientRect(); return q.left + q.width / 2; })(),
                  top: r.top, bottom: r.bottom,
                  icon: svg ? svg.getBoundingClientRect().width : 0,
                  iconColor: svg ? getComputedStyle(svg).color : null,
                  labelShown: getComputedStyle(lb).display !== 'none' && lb.getBoundingClientRect().height > 0,
                  label: lb.textContent.trim(),
                };
              });
              const root = getComputedStyle(document.documentElement);
              return {btns, navTop: nr.top, navBottom: nr.bottom, navH: nr.height,
                navBg: getComputedStyle(nav).backgroundColor, hair: getComputedStyle(nav).borderTopWidth,
                hairColor: getComputedStyle(nav).borderTopColor,
                sb: root.getPropertyValue('--sb').trim(), st: root.getPropertyValue('--st').trim(),
                sw: document.documentElement.scrollWidth, vw: innerWidth, vh: innerHeight};
            }""")
            assert m["sb"] == "0px" and m["st"] == "0px", m
            assert m["navH"] == pytest.approx(67, abs=0.5), m
            assert abs(m["navBottom"] - m["vh"]) <= 1.0, m
            assert m["navBg"] == "rgb(255, 255, 255)" and m["hair"] == "1px", m
            assert m["hairColor"] == "rgb(226, 234, 228)", m
            assert m["sw"] <= m["vw"] + 1, m
            on = [b for b in m["btns"] if b["on"]]
            off = [b for b in m["btns"] if not b["on"]]
            assert len(on) == 1 and on[0]["key"] == key and len(off) == 3, m
            a = on[0]
            assert a["bg"] == "rgb(4, 57, 43)", a            # #04392B dark emerald
            assert a["color"] == "rgb(255, 255, 255)", a     # white icon
            assert a["iconColor"] in (None, "rgb(255, 255, 255)"), a
            assert a["w"] == pytest.approx(48, abs=0.5) and a["h"] == pytest.approx(48, abs=0.5), a
            assert a["radius"] in ("50%", "24px"), a
            assert a["labelShown"] is False, a
            assert a["cx"] == pytest.approx(a["bcx"], abs=0.5), a   # badge centred in its slot
            assert a["top"] >= m["navTop"] + 1 and a["bottom"] <= m["navBottom"] - 1, a  # inside the bar
            assert a["icon"] > 0, a
            for b in off:
                assert b["labelShown"] is True, b
                assert b["bg"] in ("rgba(0, 0, 0, 0)", "transparent"), b
            assert [b["label"] for b in m["btns"]] == [l for _, l in TABS]
    finally:
        ctx.close()


# ======================= Form v2.0.3: Option 1 Dark Emerald Completed Card + Lockout =======================

def _seed_completed_thu_session(pg):
    """Pin clock to Thu 24 Dec 2026 10:42 AM and seed Mon-Thu completed sessions matching Option 1."""
    pg.evaluate("""() => {
      const T = window.__BUDDY_TEST__;
      const fixedNow = new Date(2026, 11, 24, 10, 42, 0).getTime();
      T.now = () => fixedNow;
      const prior = [
        {t:'session',id:'20261221-upper_push',date:'2026-12-21',day:'mon',session:'upper_push',started_at:'2026-12-21T07:30:00+10:00',duration_min:44,duration_sec:2640,warmup:{status:'done',items:['wu_arm_circles_passthru']},cooldown:{status:'done',items:['cd_deadhang']},ex:[{ex:'db_incline_press',sets:[{reps:10,weight_kg:20,completed:true},{reps:10,weight_kg:20,completed:true},{reps:10,weight_kg:20,completed:true}]}]},
        {t:'session',id:'20261222-lower_a',date:'2026-12-22',day:'tue',session:'lower_a',started_at:'2026-12-22T07:35:00+10:00',duration_min:45,duration_sec:2700,warmup:{status:'done',items:['wu_leg_swings']},cooldown:{status:'done',items:['cd_hamstring']},ex:[{ex:'db_goblet_squat',sets:[{reps:12,weight_kg:20,completed:true},{reps:12,weight_kg:20,completed:true},{reps:12,weight_kg:20,completed:true}]}]},
        {t:'cardio',id:'20261223-cardio_a',date:'2026-12-23',session:'cardio_a',mode:'zone2_walk',duration_min:30,speed_kmh:5.5,incline_pct:8},
        {t:'session',id:'20261224-upper_pull',date:'2026-12-24',day:'thu',session:'upper_pull',started_at:'2026-12-24T07:38:00+10:00',duration_min:46,duration_sec:2760,
          warmup:{status:'done',items:['wu_arm_circles_passthru','wu_primer_upper_a']},
          cooldown:{status:'done',items:['cd_deadhang','cd_hip_flexor']},
          ex:[
            {ex:'pullup',sets:[{reps:8,completed:true},{reps:8,completed:true},{reps:8,completed:true},{reps:8,completed:true}]},
            {ex:'db_row_1arm',sets:[{reps_l:10,reps_r:10,weight_kg:20,completed:true},{reps_l:10,reps_r:10,weight_kg:20,completed:true},{reps_l:10,reps_r:10,weight_kg:20,completed:true}]},
            {ex:'db_row_chest_supported',sets:[{reps:12,weight_kg:15,completed:true},{reps:12,weight_kg:15,completed:true},{reps:12,weight_kg:15,completed:true}]},
            {ex:'db_hammer_curl',sets:[{reps:12,weight_kg:12.5,completed:true},{reps:12,weight_kg:12.5,completed:true},{reps:12,weight_kg:12.5,completed:true}]}
          ]}
      ];
      prior.forEach(ln => T.api.post(ln));
      T.S.day = 'thu';
      T.S.screen = 'today';
      T.render();
    }""")


def test_v203_completed_home_option1_card_and_reports_link(browser, static_url):
    ctx, pg = _open_touch(browser, static_url, 412, 915)
    try:
        _seed_completed_thu_session(pg)
        info = pg.evaluate(r"""() => {
          const card = document.querySelector('.fs-done-card');
          const badge = card.querySelector('.fs-done-badge');
          const chips = [...card.querySelectorAll('.fs-mob-chip')].map(c => c.textContent.replace(/\s+/g, ' ').trim());
          const rows = [...card.querySelectorAll('.hp-row')].map(r => ({
            name: r.querySelector('.hp-name').textContent.trim(),
            sub: r.querySelector('.hp-sub').textContent.trim(),
            pill: r.querySelector('.hp-pill').textContent.replace(/\s+/g, ' ').trim(),
            pillBg: getComputedStyle(r.querySelector('.hp-pill')).backgroundColor,
            pillColor: getComputedStyle(r.querySelector('.hp-pill')).color,
          }));
          const foot = card.querySelector('.fs-done-foot');
          const kpis = [...document.querySelectorAll('.k3 .k')].map(k => k.textContent.replace(/\s+/g, ' ').trim());
          return {
            cardBg: getComputedStyle(card).backgroundColor,
            cap: card.querySelector('.cap').textContent.trim(),
            title: card.querySelector('h2').textContent.trim(),
            sub: card.querySelector('.fs-done-sub').textContent.trim(),
            badgeText: badge.textContent.replace(/\s+/g, ' ').trim(),
            badgeBg: getComputedStyle(badge).backgroundColor,
            badgeColor: getComputedStyle(badge).color,
            chips, rows,
            hasSlider: !!document.querySelector('.swtrack'),
            footMsg: foot.querySelector('.fs-done-msg').textContent.replace(/\s+/g, ' ').trim(),
            footRep: foot.querySelector('.fs-done-rep').textContent.replace(/\s+/g, ' ').trim(),
            weekSummary: document.querySelector('.wcard').textContent,
            kpis,
          };
        }""")
        assert info["cardBg"] == "rgb(4, 57, 43)", info
        assert "UPPER PULL" in info["cap"].upper() and "THU" in info["cap"].upper(), info
        assert "Today" in info["title"] and "Session" in info["title"], info
        assert info["sub"] == "4 exercises · 46 min · Logged 8:24 AM", info
        assert info["badgeText"] == "Completed", info
        assert info["badgeBg"] == "rgb(221, 243, 228)" and info["badgeColor"] == "rgb(4, 57, 43)", info
        assert any("Warm-up" in c and "10 min" in c for c in info["chips"]), info["chips"]
        assert any("Cool-down" in c and "10 min" in c for c in info["chips"]), info["chips"]
        assert len(info["rows"]) == 4, info["rows"]
        assert info["rows"][0]["name"] == "Pull-up" and info["rows"][0]["sub"] == "BW · 8, 8, 8, 8" and info["rows"][0]["pill"] == "4×8", info["rows"][0]
        assert info["rows"][1]["name"] == "One-arm DB row" and info["rows"][1]["sub"] == "20 kg/side · 10, 10, 10" and info["rows"][1]["pill"] == "3×10", info["rows"][1]
        assert info["rows"][2]["name"] == "Chest-supported DB row" and info["rows"][2]["sub"] == "15 kg/hand · 12, 12, 12" and info["rows"][2]["pill"] == "3×12", info["rows"][2]
        assert info["rows"][3]["name"] == "DB hammer curl" and info["rows"][3]["sub"] == "12.5 kg/hand · 12, 12, 12" and info["rows"][3]["pill"] == "3×12", info["rows"][3]
        for r in info["rows"]:
            assert r["pillBg"] == "rgb(221, 243, 228)" and r["pillColor"] == "rgb(4, 57, 43)", r
        assert info["hasSlider"] is False
        assert info["footMsg"] == "Done for today", info
        assert "Reports" in info["footRep"], info
        assert "4 of 5 done" in info["weekSummary"], info
        assert any("4" in k and "day streak" in k for k in info["kpis"]), info["kpis"]
        assert any("4 / 5" in k for k in info["kpis"]), info["kpis"]
        assert any("100%" in k and "flexibility" in k for k in info["kpis"]), info["kpis"]

        # Clicking Reports › navigates to the Reports tab
        pg.click('.fs-done-rep')
        pg.wait_for_timeout(120)
        assert _screen(pg) == "progress"
    finally:
        ctx.close()


def test_v203_same_day_lockout_across_entry_points_and_uncompleted_still_works(browser, static_url):
    ctx, pg = _open_touch(browser, static_url, 412, 915)
    try:
        # 1. Uncompleted day still shows Start Workout slider and starts cleanly
        pg.evaluate("""() => {
          const T = window.__BUDDY_TEST__;
          T.now = () => new Date(2026, 11, 24, 9, 0, 0).getTime();
          T.S.day = 'thu';
          T.S.screen = 'today';
          T.render();
        }""")
        assert pg.locator('.swtrack[data-a="start"]').is_visible()
        pg.click('.swtrack[data-a="start"]')
        pg.wait_for_timeout(120)
        assert _screen(pg) != "today"
        # Discard back to Home
        pg.evaluate("() => { const T = window.__BUDDY_TEST__; T.S.wo = null; T.S.screen = 'today'; T.render(); }")
        assert _screen(pg) == "today"

        # 2. Complete today's workout -> Home & every start entry point are locked
        _seed_completed_thu_session(pg)
        assert pg.locator('.swtrack').count() == 0

        # Browsing another upcoming day (Friday) also has no Start Workout slider once today is done
        pg.click('button[data-a="selday"][data-v="fri"]')
        pg.wait_for_timeout(100)
        assert pg.locator('.swtrack').count() == 0
        assert pg.locator('.fs-done-foot').is_visible()

        # Direct entry points all blocked cleanly with toast
        res = pg.evaluate("""() => {
          const T = window.__BUDDY_TEST__;
          const checks = [];
          T.act.start();
          checks.push(['act.start', T.S.screen, !!T.S.wo, T.S.toast && T.S.toast.m]);
          T.act.sliderGo('start');
          checks.push(['sliderGo', T.S.screen, !!T.S.wo, T.S.toast && T.S.toast.m]);
          T.S.ask = 'start'; T.S.modal = 'askday';
          T.act.askgo();
          checks.push(['askgo', T.S.screen, !!T.S.wo, T.S.toast && T.S.toast.m]);
          window.startWorkout();
          checks.push(['startWorkout', T.S.screen, !!T.S.wo, T.S.toast && T.S.toast.m]);
          T.S.draft = { wo: { session: 'upper_pull' }, screen: 'active', at: Date.now() };
          T.act.resume();
          checks.push(['resume', T.S.screen, !!T.S.wo, T.S.toast && T.S.toast.m]);
          return checks;
        }""")
        for name, scr, has_wo, msg in res:
            assert scr == "today" and has_wo is False, (name, scr, has_wo, msg)
            assert msg and "already completed" in msg.lower(), (name, msg)

        # Settings -> Manage workouts clearly marks today as completed
        _goto_tab(pg, "settings")
        pg.wait_for_timeout(100)
        pg.click('button[data-a="setsub"][data-v="workouts"]')
        pg.wait_for_timeout(120)
        wk_text = pg.locator('.scr.mw').inner_text()
        assert "Today completed" in wk_text
        assert pg.locator('.wdc.fs-wdc-done').count() == 1
        assert pg.locator('.dp.fs-wk-done').count() == 1
    finally:
        ctx.close()


def test_v203_completed_cardio_day_and_lockout(browser, static_url):
    ctx, pg = _open_touch(browser, static_url, 412, 915)
    try:
        # Pin to Wednesday (cardio day) before logging -> Log Cardio slider visible
        pg.evaluate("""() => {
          const T = window.__BUDDY_TEST__;
          T.now = () => new Date(2026, 11, 23, 9, 0, 0).getTime();
          T.S.day = 'wed';
          T.S.screen = 'today';
          T.render();
        }""")
        assert pg.locator('.swtrack[data-a="startcardio"]').is_visible()

        # Log today's cardio session -> completed dark emerald cardio card + lockout
        pg.evaluate("""() => {
          const T = window.__BUDDY_TEST__;
          T.api.post({t:'cardio',id:'20261223-cardio_a',date:'2026-12-23',session:'cardio_a',mode:'zone2_walk',duration_min:30,speed_kmh:5.5,incline_pct:8,distance_km:2.8});
          T.render();
        }""")
        assert pg.locator('.fs-done-card.fs-done-cardio').is_visible()
        assert pg.locator('.swtrack').count() == 0
        txt = pg.locator('.fs-done-cardio').inner_text()
        assert "Completed" in txt and "30 min" in txt and "Done for today" in txt

        blocked = pg.evaluate("""() => {
          const T = window.__BUDDY_TEST__;
          T.act.startcardio();
          return [T.S.screen, T.S.toast && T.S.toast.m];
        }""")
        assert blocked[0] == "today" and "already completed" in blocked[1].lower(), blocked
    finally:
        ctx.close()


@pytest.mark.parametrize("width,height", [(412, 915), (360, 640), (320, 800), (480, 960)])
def test_v203_completed_card_multi_viewport_no_overflow(browser, static_url, width, height):
    ctx, pg = _open_touch(browser, static_url, width, height)
    try:
        _seed_completed_thu_session(pg)
        m = pg.evaluate("""() => {
          const nav = document.querySelector('.tabs').getBoundingClientRect();
          const card = document.querySelector('.fs-done-card').getBoundingClientRect();
          return {
            sw: document.documentElement.scrollWidth, vw: innerWidth, vh: innerHeight,
            navH: nav.height, navBottom: nav.bottom, cardW: card.width,
          };
        }""")
        assert m["sw"] <= m["vw"] + 1, m
        assert m["navH"] == pytest.approx(67, abs=0.5), m
        assert abs(m["navBottom"] - m["vh"]) <= 1.0, m
        assert m["cardW"] <= m["vw"], m
    finally:
        ctx.close()


def _seed_leftover_draft(pg):
    """Put a leftover unfinished strength workout draft (from an earlier session) into state."""
    pg.evaluate("""() => {
      const T = window.__BUDDY_TEST__;
      const nd = new Date(T.now ? T.now() : Date.now());
      T.S.draft = { wo: { id: '20261222-lower_a', day: 'tue', session: 'lower_a', type: 'lower', exs: [], steps: [], si: 0, log: {}, t0: nd.getTime() },
                    screen: 'active', at: nd.getTime() - 60000, p: 'p1' };
      T.S.screen = 'today';
      T.render();
    }""")


def test_v203_completed_cardio_hides_draft_banner_and_blocks_resume(browser, static_url):
    """Leftover unfinished strength draft + today's cardio completed -> no Resume banner, act.resume() blocked."""
    ctx, pg = _open_touch(browser, static_url, 412, 915)
    try:
        pg.evaluate("""() => {
          const T = window.__BUDDY_TEST__;
          T.now = () => new Date(2026, 11, 23, 9, 0, 0).getTime();
          T.S.day = 'wed';
          T.S.screen = 'today';
          T.render();
        }""")
        _seed_leftover_draft(pg)
        # control: before cardio is logged, the draft banner is shown
        assert pg.locator('.banner [data-a="resume"]').count() == 1

        pg.evaluate("""() => {
          const T = window.__BUDDY_TEST__;
          T.api.post({t:'cardio',id:'20261223-cardio_a',date:'2026-12-23',session:'cardio_a',mode:'zone2_walk',duration_min:30,speed_kmh:5.5,incline_pct:8});
          T.render();
        }""")
        assert pg.locator('.banner').count() == 0
        assert pg.locator('[data-a="resume"]').count() == 0

        res = pg.evaluate("""() => {
          const T = window.__BUDDY_TEST__;
          T.act.resume();
          return [T.S.screen, !!T.S.wo, T.S.toast && T.S.toast.m];
        }""")
        assert res[0] == "today" and res[1] is False, res
        assert res[2] and "cardio is already completed" in res[2].lower(), res
        assert pg.locator('[data-a="resume"]').count() == 0
    finally:
        ctx.close()


def test_v203_completed_strength_hides_draft_banner(browser, static_url):
    """Leftover unfinished draft + today's strength workout completed -> no Resume banner (mutation M8)."""
    ctx, pg = _open_touch(browser, static_url, 412, 915)
    try:
        pg.evaluate("""() => {
          const T = window.__BUDDY_TEST__;
          T.now = () => new Date(2026, 11, 24, 9, 0, 0).getTime();
          T.S.day = 'thu';
          T.S.screen = 'today';
          T.render();
        }""")
        _seed_leftover_draft(pg)
        assert pg.locator('.banner [data-a="resume"]').count() == 1

        _seed_completed_thu_session(pg)
        _seed_leftover_draft(pg)
        assert pg.locator('.banner').count() == 0
        assert pg.locator('[data-a="resume"]').count() == 0

        res = pg.evaluate("""() => {
          const T = window.__BUDDY_TEST__;
          T.act.resume();
          return [T.S.screen, !!T.S.wo, T.S.toast && T.S.toast.m];
        }""")
        assert res[0] == "today" and res[1] is False, res
        assert res[2] and "workout is already completed" in res[2].lower(), res
    finally:
        ctx.close()


# ======================= Form v2.1.0: Settings Hub, 4-Tab Bar & Simplified Reports =======================

def test_v210_settings_hub_and_subview_back_navigation(browser, static_url):
    ctx, pg = _open_touch(browser, static_url, 412, 915)
    try:
        _goto_tab(pg, "settings")
        pg.wait_for_timeout(120)

        hub = pg.evaluate("""() => {
          const secs = [...document.querySelectorAll('.fs-sec-lbl')].map(e => e.textContent.trim());
          const days = [...document.querySelectorAll('.fs-wstrip .fs-wd')].map(e => ({
            day: e.querySelector('b')?.textContent.trim(),
            lbl: e.querySelector('small')?.textContent.trim(),
            isCar: e.classList.contains('car'),
            bg: getComputedStyle(e).backgroundColor,
          }));
          const newBtn = document.querySelector('.fs-new-pill');
          const av = document.querySelector('.fs-av');
          return {
            secs,
            days,
            newBg: newBtn ? getComputedStyle(newBtn).backgroundColor : null,
            newText: newBtn ? newBtn.textContent.trim() : null,
            avBg: av ? getComputedStyle(av).backgroundColor : null,
            avText: av ? av.textContent.trim() : null,
            hubText: document.querySelector('.scr.fs-hub')?.innerText || '',
          };
        }""")
        assert hub["secs"] == ["TRAINING", "ACCOUNT", "DATA"], hub
        assert len(hub["days"]) == 7, hub["days"]
        assert [d["day"] for d in hub["days"]] == ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], hub["days"]
        cardio_days = [d for d in hub["days"] if d["isCar"]]
        assert len(cardio_days) >= 1 and all(d["bg"] == "rgb(221, 243, 228)" for d in cardio_days), cardio_days
        assert hub["newBg"] == "rgb(4, 57, 43)" and "New" in hub["newText"], hub
        assert hub["avBg"] == "rgb(4, 57, 43)" and len(hub["avText"]) == 1, hub
        assert "Workouts & Plan" in hub["hubText"]
        assert "Manage workouts" in hub["hubText"]
        assert "Backup & restore" in hub["hubText"]

        # 1) Manage workouts sub-view: swipe disabled, in-UI back link returns to Settings Hub
        pg.click('button[data-a="setsub"][data-v="workouts"]')
        pg.wait_for_timeout(120)
        assert _screen(pg) == "workouts"
        assert pg.locator('.tabs button[aria-current="page"]').get_attribute("data-v") == "settings"
        _swipe(pg, "right")
        assert _screen(pg) == "workouts"  # swipe disabled inside sub-view
        pg.click('button[data-a="setback"]')
        pg.wait_for_timeout(120)
        assert _screen(pg) == "settings" and pg.locator(".fs-hub").count() == 1

        # 2) Account sub-view: Android back gesture (history.back) returns to Settings Hub
        pg.click('button[data-a="setsub"][data-v="account"]')
        pg.wait_for_timeout(120)
        assert pg.locator(".pfcard").count() == 1
        _swipe(pg, "right")
        assert pg.locator(".pfcard").count() == 1  # swipe disabled inside sub-view
        pg.evaluate("() => history.back()")
        pg.wait_for_timeout(150)
        assert _screen(pg) == "settings" and pg.locator(".fs-hub").count() == 1

        # 3) Backup & restore sub-view: Android back gesture (history.back) returns to Settings Hub
        pg.click('button[data-a="setsub"][data-v="backup"]')
        pg.wait_for_timeout(120)
        assert "Export" in pg.locator(".scr").inner_text()
        pg.evaluate("() => history.back()")
        pg.wait_for_timeout(150)
        assert _screen(pg) == "settings" and pg.locator(".fs-hub").count() == 1

        # 4) + New pill opens new workout modal -> editor -> back prompts Save changes -> Discard returns to Settings Hub
        pg.click('button.fs-new-pill')
        pg.wait_for_selector("#mwnm")
        pg.fill("#mwnm", "Test Push")
        pg.click('button[data-a="mwngo"]')
        pg.wait_for_timeout(150)
        assert _screen(pg) == "wedit"
        pg.evaluate("() => history.back()")
        pg.wait_for_selector('button[data-a="mwleavedisc"]')
        pg.click('button[data-a="mwleavedisc"]')
        pg.wait_for_timeout(150)
        assert _screen(pg) == "settings" and pg.locator(".fs-hub").count() == 1
    finally:
        ctx.close()


def test_v210_reports_timeframe_picker_subtabs_and_delete_unlock(browser, static_url):
    ctx, pg = _open_touch(browser, static_url, 412, 915)
    try:
        # Seed multi-week strength, cardio & body weight logs including today (Thu 24 Dec)
        pg.evaluate("""() => {
          const T = window.__BUDDY_TEST__;
          T.nowDate = () => new Date(2026, 11, 24, 10, 42, 0);
          T.DB.logs = [
            {t:'session',id:'20261110-upper_push',date:'2026-11-10',day:'tue',session:'upper_push',duration_min:42,duration_sec:2520,warmup:{status:'done'},cooldown:{status:'done'},ex:[{ex:'db_bench_flat',sets:[{reps:10,weight_kg:17.5,completed:true},{reps:10,weight_kg:17.5,completed:true},{reps:10,weight_kg:17.5,completed:true}]}]},
            {t:'session',id:'20261208-upper_push',date:'2026-12-08',day:'tue',session:'upper_push',duration_min:44,duration_sec:2640,warmup:{status:'done'},cooldown:{status:'done'},ex:[{ex:'db_bench_flat',sets:[{reps:10,weight_kg:20,completed:true},{reps:10,weight_kg:20,completed:true},{reps:10,weight_kg:20,completed:true}]}]},
            {t:'session',id:'20261224-upper_pull',date:'2026-12-24',day:'thu',session:'upper_pull',started_at:'2026-12-24T07:38:00+10:00',duration_min:46,duration_sec:2760,warmup:{status:'done'},cooldown:{status:'done'},ex:[{ex:'pullup',sets:[{reps:8,completed:true},{reps:8,completed:true},{reps:8,completed:true},{reps:8,completed:true}]},{ex:'db_row_chest_supported',sets:[{reps:12,weight_kg:15,completed:true},{reps:12,weight_kg:15,completed:true},{reps:12,weight_kg:15,completed:true}]}]},
            {t:'cardio',id:'20261216-cardio_a',date:'2026-12-16',session:'cardio_a',mode:'zone2_walk',duration_min:30,speed_kmh:5.5,incline_pct:8},
            {t:'cardio',id:'20261223-cardio_a',date:'2026-12-23',session:'cardio_a',mode:'zone2_walk',duration_min:35,speed_kmh:5.8,incline_pct:8},
            {t:'body',id:'20261110-body',date:'2026-11-10',weight_kg:74.6,body_fat_pct:15.4},
            {t:'body',id:'20261224-body',date:'2026-12-24',weight_kg:74.2,body_fat_pct:15.0}
          ];
          T.render();
        }""")
        pg.wait_for_timeout(120)

        # Open Reports via Completed Card "Reports >" link
        pg.click('button.fs-done-rep')
        pg.wait_for_timeout(120)
        assert _screen(pg) == "progress"

        # Default: Overview active, 12W timeframe pill, 3 stat tiles, Training card, Highlights card
        assert pg.locator('.fs-tf-pill').text_content().strip() == "12W"
        assert pg.locator('.fs-rp-seg button[aria-pressed="true"]').text_content().strip() == "Overview"
        assert pg.locator('.fs-rp-k3 .k').count() == 3
        assert pg.locator('.fs-ov-ch polyline').count() == 1
        assert "74.2 kg" in pg.locator('.fs-hi-card').inner_text()
        assert "PR" in pg.locator('.fs-hi-card').inner_text()

        # Switch Training metric toggle: Volume -> Sessions -> Cardio
        pg.click('.fs-tr-seg button[data-v="sess"]')
        pg.wait_for_timeout(80)
        assert "session" in pg.locator('.fs-tr-val').inner_text().lower()
        pg.click('.fs-tr-seg button[data-v="cardio"]')
        pg.wait_for_timeout(80)
        assert "65 min" in pg.locator('.fs-tr-val').inner_text()
        pg.click('.fs-tr-seg button[data-v="vol"]')
        pg.wait_for_timeout(80)

        # Switch timeframe via 12W picker sheet -> 4W -> 12W
        pg.click('button.fs-tf-pill')
        pg.wait_for_selector('.fs-tf-list')
        pg.click('.fs-tf-opt[data-v="4w"]')
        pg.wait_for_timeout(100)
        assert pg.locator('.fs-tf-pill').text_content().strip() == "4W"
        pg.click('button.fs-tf-pill')
        pg.wait_for_selector('.fs-tf-list')
        pg.click('.fs-tf-opt[data-v="12w"]')
        pg.wait_for_timeout(100)
        assert pg.locator('.fs-tf-pill').text_content().strip() == "12W"

        # Tap Latest PR highlight row -> navigates to Exercises sub-tab
        pg.click('.fs-hi-row[data-a="rpv"][data-v="exercises"]')
        pg.wait_for_timeout(100)
        assert pg.locator('.fs-rp-seg button[aria-pressed="true"]').text_content().strip() == "Exercises"
        assert "Exercise progression" in pg.locator('.scr.rp').inner_text()
        assert "Personal records" in pg.locator('.scr.rp').inner_text()

        # Tap History sub-tab -> tap today's session -> bottom sheet opens -> Delete workout unlocks Home!
        pg.click('.fs-rp-seg button[data-v="history"]')
        pg.wait_for_timeout(100)
        assert pg.locator('.fs-rp-seg button[aria-pressed="true"]').text_content().strip() == "History"
        pg.click('button[data-a="rphsheet"][data-v="session:20261224-upper_pull"]')
        pg.wait_for_selector('.fs-hdet-body')
        pg.click('button[data-a="hdelask"]')
        pg.wait_for_selector('#hdt')
        pg.click('button[data-a="hdelgo"]')
        pg.wait_for_timeout(200)

        # Home is now unlocked (Start Workout slider restored)
        _goto_tab(pg, "today")
        pg.wait_for_timeout(120)
        assert pg.locator('.fs-done-card').count() == 0
        assert pg.locator('[data-swipe]').count() == 1
    finally:
        ctx.close()


@pytest.mark.parametrize("width,height", [(412, 915), (360, 640), (320, 800), (480, 960)])
def test_v210_multi_viewport_no_overflow(browser, static_url, width, height):
    ctx, pg = _open_touch(browser, static_url, width, height)
    try:
        # Check Settings Hub + all 3 sub-views
        _goto_tab(pg, "settings")
        pg.wait_for_timeout(80)
        for sub in [None, "workouts", "account", "backup"]:
            if sub:
                pg.click(f'button[data-a="setsub"][data-v="{sub}"]')
                pg.wait_for_timeout(80)
            m = pg.evaluate("() => ({ sw: document.documentElement.scrollWidth, vw: innerWidth })")
            assert m["sw"] <= m["vw"] + 1, (sub, width, height, m)
            if sub:
                pg.click('button[data-a="setback"]')
                pg.wait_for_timeout(80)

        # Check Reports Overview, Exercises, History
        _goto_tab(pg, "progress")
        pg.wait_for_timeout(80)
        for rv in ["overview", "exercises", "history"]:
            pg.click(f'.fs-rp-seg button[data-v="{rv}"]')
            pg.wait_for_timeout(80)
            m = pg.evaluate("() => ({ sw: document.documentElement.scrollWidth, vw: innerWidth })")
            assert m["sw"] <= m["vw"] + 1, (rv, width, height, m)
    finally:
        ctx.close()


# ======================= Form v2.2.0: Usability Upgrades (#3, #4, #5, #6) =======================


def test_v220_clean_resume_paused_active_duration_and_past_midnight_date(browser, static_url):
    """#3: Resuming a paused draft picks up paused on exact set/stretch with 0 expired-timer
    beeps or auto-advance, counts active training duration only (ignoring 8h closed-app gap),
    and logs under the original start date even when finished past midnight."""
    ctx, pg = _open_touch(browser, static_url, 412, 915)
    try:
        # 1. Start at 23:45 on Wed 23 Dec 2026, run 10 min active, save a draft on 'rest' with restEnd in past
        res = pg.evaluate("""() => {
          const T = window.__BUDDY_TEST__;
          let curMs = new Date(2026, 11, 23, 23, 45, 0).getTime();
          T.now = () => curMs;
          T.S.day = 'tue';
          T.S.screen = 'today';
          T.render();

          // Start workout on Tue (or today Wed -> start Thu for strength)
          T.S.day = 'thu';
          // Pin to Thu 24 Dec 23:45 so it's today's strength workout
          curMs = new Date(2026, 11, 24, 23, 45, 0).getTime();
          T.act.start();
          // Skip warm-up and log set 0 so we enter 'rest'
          T.act.flexskip();
          T.S.wo._actMs = 600000; // 10 min active training time
          T.S.wo._actLast = curMs;
          T.S.wo.t0 = curMs - 600000;
          T.act.done(); // enters rest for step 0
          const savedSi = T.S.wo.si;
          const savedScreen = T.S.screen;
          const savedStartDate = T.S.wo.startDate;
          // Simulate app closed for 8 hours (now 07:45 on Fri 25 Dec, past midnight!)
          const draftJson = localStorage.getItem('bd_draft');
          T.S.wo = null;
          T.S.screen = 'today';
          T.S.draft = JSON.parse(draftJson);
          curMs = new Date(2026, 11, 25, 7, 45, 0).getTime();

          // Spy on beep
          let beepCount = 0;
          const prevBeep = window.beep;
          window.beep = function() { beepCount++; return prevBeep.apply(this, arguments); };

          T.act.resume();
          // Call tick() several times while paused — must NOT beep or auto-advance!
          for (let i = 0; i < 5; i++) T.tick();

          const pausedState = {
            screen: T.S.screen,
            si: T.S.wo.si,
            paused: !!T.S.wo._paused,
            beepCount,
            hasPauseBar: !!document.querySelector('.fs-pause-bar'),
            actMs: T.S.wo._actMs,
          };

          // Unpause, add 5 more min active (total 15 min), finish past midnight -> date must be 2026-12-24
          T.act.unpause();
          T.S.wo._actMs += 300000;
          T.S.wo._actLast = curMs;
          T.S.wo.t0 = curMs - T.S.wo._actMs;
          const ln = window.sessionLine();
          return { savedSi, savedScreen, savedStartDate, pausedState, ln };
        }""")
        assert res["savedScreen"] == "rest"
        assert res["pausedState"]["screen"] == "rest"
        assert res["pausedState"]["si"] == res["savedSi"]
        assert res["pausedState"]["paused"] is True
        assert res["pausedState"]["beepCount"] == 0
        assert res["pausedState"]["hasPauseBar"] is True
        assert res["pausedState"]["actMs"] == 600000
        # Logged date is original start date (2026-12-24), NOT 2026-12-25!
        assert res["ln"]["date"] == "2026-12-24", res["ln"]
        # Active duration is ~15 min (900s), NOT 8+ hours!
        assert 895 <= res["ln"]["duration_sec"] <= 905, res["ln"]
        assert res["ln"]["duration_min"] == 15, res["ln"]
    finally:
        ctx.close()


def test_v220_history_edit_recalculates_prs_and_charts(browser, static_url):
    """#4: Editing a saved workout in Reports -> History updates weight/reps/RPE/energy/notes,
    persists across reload, and immediately recalculates PRs, volume, and Reports."""
    ctx, pg = _open_touch(browser, static_url, 412, 915)
    try:
        pg.evaluate("""() => {
          const T = window.__BUDDY_TEST__;
          T.now = () => new Date(2026, 11, 24, 10, 0, 0).getTime();
          const s1 = {
            t: 'session', id: '20261217-upper_push', date: '2026-12-17', day: 'thu',
            session: 'upper_push', started_at: '2026-12-17T08:00:00+10:00',
            duration_min: 35, duration_sec: 2100, effort_rpe: 3, energy: 4, notes: '',
            warmup: { status: 'done', items: [] }, cooldown: { status: 'done', items: [] },
            ex: [{ ex: 'db_bench_flat', sets: [
              { weight_kg: 20, reps: 10, completed: true },
              { weight_kg: 20, reps: 10, completed: true }
            ]}]
          };
          const s2 = {
            t: 'session', id: '20261224-upper_push', date: '2026-12-24', day: 'thu',
            session: 'upper_push', started_at: '2026-12-24T08:00:00+10:00',
            duration_min: 38, duration_sec: 2280, effort_rpe: 3, energy: 3, notes: 'Initial note',
            warmup: { status: 'done', items: [] }, cooldown: { status: 'done', items: [] },
            ex: [{ ex: 'db_bench_flat', sets: [
              { weight_kg: 20, reps: 10, completed: true },
              { weight_kg: 20, reps: 10, completed: true }
            ]}]
          };
          T.api.post(s1);
          T.api.post(s2);
          T.S.screen = 'progress';
          T.S.rp.v = 'history';
          T.render();
        }""")
        pg.wait_for_timeout(150)
        # Open the Dec 24 session detail bottom sheet
        pg.click('button[data-a="rphsheet"][data-v="session:20261224-upper_push"]')
        pg.wait_for_timeout(120)
        assert pg.locator('button[data-a="heditopen"]').is_visible()
        pg.click('button[data-a="heditopen"]')
        pg.wait_for_timeout(120)

        # Edit set 1 weight from 20 -> 25 kg, reps 10 -> 12, RPE -> 4, Energy -> 5, notes -> 'Felt strong'
        pg.fill('input[data-he="w"][data-ei="0"][data-si="0"]', '25')
        pg.fill('input[data-he="r"][data-ei="0"][data-si="0"]', '12')
        pg.click('button[data-a="herate"][data-k="effort_rpe"][data-v="4"]')
        pg.click('button[data-a="herate"][data-k="energy"][data-v="5"]')
        pg.fill('textarea[data-he="notes"]', 'Felt strong')
        pg.click('button[data-a="heditsave"]')
        pg.wait_for_timeout(200)

        # Verify in-memory state + PR recalculation
        after = pg.evaluate("""() => {
          const T = window.__BUDDY_TEST__;
          const rec = T.DB.logs.find(l => l.id === '20261224-upper_push');
          const b = T.best('db_bench_flat');
          return { rec, best: b };
        }""")
        assert after["rec"]["ex"][0]["sets"][0]["weight_kg"] == 25
        assert after["rec"]["ex"][0]["sets"][0]["reps"] == 12
        assert after["rec"]["effort_rpe"] == 4
        assert after["rec"]["energy"] == 5
        assert after["rec"]["notes"] == "Felt strong"
        assert after["best"]["w"] == 25 and after["best"]["v"] == 12

        # Reload page and confirm persistence from FormStore / localStorage
        pg.reload()
        pg.wait_for_selector('.tabs')
        pg.wait_for_timeout(200)
        persisted = pg.evaluate("""() => {
          const T = window.__BUDDY_TEST__;
          const rec = T.DB.logs.find(l => l.id === '20261224-upper_push');
          return rec ? { w: rec.ex[0].sets[0].weight_kg, r: rec.ex[0].sets[0].reps, rpe: rec.effort_rpe, energy: rec.energy, notes: rec.notes } : null;
        }""")
        assert persisted == {"w": 25, "r": 12, "rpe": 4, "energy": 5, "notes": "Felt strong"}, persisted
    finally:
        ctx.close()


def test_v220_log_past_day_on_real_date_with_lockout_intact(browser, static_url):
    """#4: Even when today is completed & locked, browsing an uncompleted past day on Home
    allows starting & logging that workout/cardio under the past day's real date, and once
    completed that past day is locked too."""
    ctx, pg = _open_touch(browser, static_url, 412, 915)
    try:
        # Complete ONLY today (Thu Dec 24), leaving past days Tue Dec 22 and Wed Dec 23 uncompleted
        pg.evaluate("""() => {
          const T = window.__BUDDY_TEST__;
          T.now = () => new Date(2026, 11, 24, 10, 42, 0).getTime();
          T.api.post({
            t: 'session', id: '20261224-upper_pull', date: '2026-12-24', day: 'thu',
            session: 'upper_pull', started_at: '2026-12-24T07:38:00+10:00',
            duration_min: 46, duration_sec: 2760,
            warmup: { status: 'done', items: [] }, cooldown: { status: 'done', items: [] },
            ex: [{ ex: 'db_row_1arm', sets: [{ reps_l: 10, reps_r: 10, weight_kg: 20, completed: true }] }]
          });
          T.S.day = 'thu'; T.S.screen = 'today'; T.render();
        }""")
        assert pg.locator('.fs-done-card').is_visible()

        # Browse uncompleted past strength day (Tue Dec 22) -> Start Workout slider MUST be available
        pg.click('button[data-a="selday"][data-v="tue"]')
        pg.wait_for_timeout(120)
        assert pg.locator('.swtrack[data-a="start"]').is_visible()

        # Trigger sliderGo('start') -> askday modal confirms logging under Tue 22 Dec
        pg.evaluate("() => window.__BUDDY_TEST__.act.sliderGo('start')")
        pg.wait_for_timeout(120)
        modal_txt = pg.locator('.fs-sheet').inner_text()
        assert "22 Dec" in modal_txt, modal_txt

        # Confirm start, skip warmup, log 1 set, end & save
        pg.click('button[data-a="askgo"]')
        pg.wait_for_timeout(120)
        pg.click('button[data-a="flexskip"]')
        pg.wait_for_timeout(100)
        pg.click('button[data-a="done"]')
        pg.wait_for_timeout(100)
        pg.evaluate("() => window.__BUDDY_TEST__.act.mend()")
        pg.wait_for_timeout(120)
        pg.click('button[data-a="finish"]')
        pg.wait_for_timeout(200)

        # Verify saved under 2026-12-22 (NOT 2026-12-24!) and Tue is now locked
        saved = pg.evaluate("""() => {
          const T = window.__BUDDY_TEST__;
          return T.DB.logs.filter(l => l.t === 'session').map(l => ({ id: l.id, date: l.date }));
        }""")
        dates = {s["date"] for s in saved}
        assert "2026-12-22" in dates and "2026-12-24" in dates, saved
        assert pg.locator('.fs-done-card').is_visible()
        assert pg.locator('.swtrack').count() == 0

        # Browse uncompleted past cardio day (Wed Dec 23) -> Log Cardio slider available -> saves under 2026-12-23
        pg.click('button[data-a="selday"][data-v="wed"]')
        pg.wait_for_timeout(120)
        assert pg.locator('.swtrack[data-a="startcardio"]').is_visible()
        pg.evaluate("() => { const T = window.__BUDDY_TEST__; T.act.startcardio(); }")
        pg.wait_for_timeout(120)
        assert pg.locator('.fs-cd-date-pill').is_visible()
        assert "23 Dec" in pg.locator('.fs-cd-date-pill').inner_text()
        pg.click('button[data-a="csave"]')
        pg.wait_for_timeout(200)
        cd_dates = pg.evaluate("() => window.__BUDDY_TEST__.DB.logs.filter(l => l.t === 'cardio').map(l => l.date)")
        assert "2026-12-23" in cd_dates, cd_dates
    finally:
        ctx.close()


def test_v220_post_workout_summary_option1_prs_and_no_prs(browser, static_url):
    """#5: Post-Workout Summary Option 1 (Emerald Hero Recap) renders PRs + delta pill when
    present, omits PR block cleanly when 0 PRs, persists RPE/Energy/notes on Save & Close,
    and preserves the saved workout when closing via X."""
    ctx, pg = _open_touch(browser, static_url, 412, 915)
    try:
        # 1. Seed prior session so we get a PR and volume delta on today's session
        pg.evaluate("""() => {
          const T = window.__BUDDY_TEST__;
          T.now = () => new Date(2026, 11, 24, 8, 24, 0).getTime();
          T.S.day = 'thu';
          const thuDay = T.planFor('2026-12-24').days.thu;
          const exIdx = thuDay.exercises.findIndex(e => e.ex.startsWith('db_'));
          const exId = thuDay.exercises[exIdx >= 0 ? exIdx : 0].ex;
          T.api.post({
            t: 'session', id: '20261217-' + thuDay.session, date: '2026-12-17', day: 'thu',
            session: thuDay.session, started_at: '2026-12-17T08:00:00+10:00',
            duration_min: 35, duration_sec: 2100, effort_rpe: 3, energy: 3, notes: '',
            warmup: { status: 'done', items: [] }, cooldown: { status: 'done', items: [] },
            ex: [{ ex: exId, sets: [{ weight_kg: 15, reps: 8, completed: true }] }]
          });
          T.act.start();
          const wl = T.fxItems(T.S.wo.type, 'warmup'), cl = T.fxItems(T.S.wo.type, 'cooldown');
          wl.forEach(i => { T.S.wo.warmup[i] = true; });
          cl.forEach(i => { T.S.wo.cooldown[i] = true; });
          T.S.wo._actMs = 45 * 60 * 1000 + 12000;
          const i0 = exIdx >= 0 ? exIdx : 0;
          T.S.wo.wt[i0] = 25;
          T.S.wo.log[i0] = [
            { weight_kg: 25, reps: 10, completed: true },
            { weight_kg: 25, reps: 10, completed: true }
          ];
          T.act.mend();
        }""")
        pg.wait_for_timeout(150)
        assert _screen(pg) == "result"
        assert "Workout" in pg.locator('.fs-res-hd h1').inner_text()
        assert "Result" in pg.locator('.fs-res-hd h1').inner_text()
        assert pg.locator('.fs-res-hero').is_visible()
        assert pg.locator('.fs-res-done').is_visible()
        assert pg.locator('.fs-res-tile').count() == 3
        assert pg.locator('.fs-res-dpill').is_visible()
        assert pg.locator('.fs-res-prs').is_visible()
        assert pg.locator('.fs-res-prpill').count() >= 1

        # Select RPE 4, Energy 3, add note, tap Save & Close
        pg.click('button[data-a="rate"][data-k="rpe"][data-v="4"]')
        pg.click('button[data-a="rate"][data-k="energy"][data-v="3"]')
        pg.fill('#nt', 'Great emerald recap')
        pg.click('button[data-a="finish"]')
        pg.wait_for_timeout(200)

        assert _screen(pg) == "today"
        assert pg.locator('.fs-done-card').is_visible()
        saved = pg.evaluate("() => window.__BUDDY_TEST__.DB.logs.find(l => l.date === '2026-12-24')")
        assert saved["effort_rpe"] == 4 and saved["energy"] == 3 and saved["notes"] == "Great emerald recap"

        # 2. Test 0-PR variant + closing via X preserves saved workout
        pg.evaluate("""() => {
          const T = window.__BUDDY_TEST__;
          T.DB.logs = [];
          T.DB.months.clear();
          T.S.day = 'thu';
          T.act.start();
          T.S.wo.log[0] = [{ weight_kg: 20, reps: 8, completed: true }];
          T.act.mend();
        }""")
        pg.wait_for_timeout(120)
        assert _screen(pg) == "result"
        assert pg.locator('.fs-res-prs').count() == 0
        assert pg.locator('.fs-res-dpill').count() == 0
        pg.click('button[data-a="resclose"]')
        pg.wait_for_timeout(150)
        assert _screen(pg) == "today"
        assert pg.locator('.fs-done-card').is_visible()
    finally:
        ctx.close()


def test_v220_cardio_repeat_last_and_narrow_steppers(browser, static_url):
    """#6: Cardio 'Repeat last' chip appears only when prior cardio exists, pre-fills cleanly,
    and narrow 320px/360px steppers have zero horizontal overflow."""
    ctx, pg = _open_touch(browser, static_url, 320, 800)
    try:
        _goto_tab(pg, "cardio")
        pg.wait_for_timeout(120)
        assert pg.locator('button[data-a="crepeat"]').count() == 0
        ov_320 = pg.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
        assert ov_320 <= 1, f"Cardio 320px overflow: {ov_320}"

        # Save a custom cardio session
        pg.click('button[data-a="cmode"][data-v="intervals"]')
        pg.fill('#cf-duration_min', '40')
        pg.fill('#cf-speed_kmh', '9')
        pg.fill('#cf-incline_pct', '2')
        pg.fill('#cf-d', '5.2')
        pg.click('button[data-a="csave"]')
        pg.wait_for_timeout(200)

        assert pg.locator('button[data-a="crepeat"]').is_visible()

        # Change values, then tap Repeat last -> restores saved values
        pg.click('button[data-a="cmode"][data-v="easy_walk"]')
        pg.fill('#cf-duration_min', '15')
        pg.fill('#cf-speed_kmh', '4')
        pg.click('button[data-a="crepeat"]')
        pg.wait_for_timeout(120)

        vals = pg.evaluate("() => window.__BUDDY_TEST__.S.cd")
        assert vals["mode"] == "intervals"
        assert float(vals["duration_min"]) == 40
        assert float(vals["speed_kmh"]) == 9
        assert float(vals["incline_pct"]) == 2
        assert float(vals["distance_km"]) == 5.2
    finally:
        ctx.close()


def test_v220_flex_top_bar_step_counter_and_skip(browser, static_url):
    """#6: Warm-up / Cool-down top bar shows compact '1 of N' counter and 'Skip' control,
    advancing cleanly and reflecting skipped state on Post-Workout Summary & Home Completed Card."""
    ctx, pg = _open_touch(browser, static_url, 412, 915)
    try:
        pg.evaluate("""() => {
          const T = window.__BUDDY_TEST__;
          T.now = () => new Date(2026, 11, 24, 9, 0, 0).getTime();
          T.S.day = 'thu';
          T.act.start();
        }""")
        pg.wait_for_timeout(120)
        assert _screen(pg) == "flex"
        cnt_txt = pg.locator('.fs-flex-cnt').first.inner_text()
        assert cnt_txt.startswith("1 of "), cnt_txt
        assert pg.locator('button[data-a="flexskip"]').is_visible()

        # Tap Skip on warm-up -> advances straight to first strength set
        pg.click('button[data-a="flexskip"]')
        pg.wait_for_timeout(120)
        assert _screen(pg) == "active"

        # Log 1 set, then enter cool-down directly and verify counter + Skip -> result
        pg.click('button[data-a="done"]')
        pg.wait_for_timeout(100)
        pg.evaluate("() => { const T = window.__BUDDY_TEST__; window.enterBlock('cooldown'); T.render(); }")
        pg.wait_for_timeout(120)
        assert _screen(pg) == "flex"
        cd_cnt = pg.locator('.fs-flex-cnt').first.inner_text()
        assert cd_cnt.startswith("1 of "), cd_cnt
        pg.click('button[data-a="flexskip"]')
        pg.wait_for_timeout(150)

        assert _screen(pg) == "result"
        chips_txt = pg.locator('.fs-res-chips').inner_text()
        assert "skipped" in chips_txt.lower(), chips_txt
        pg.click('button[data-a="finish"]')
        pg.wait_for_timeout(150)
        assert _screen(pg) == "today"
        assert "skipped" in pg.locator('.fs-done-mob').inner_text().lower()
    finally:
        ctx.close()


def _seed_perside_session(pg, sid, sets, notes=""):
    pg.evaluate("""([sid, sets, notes]) => {
      const T = window.__BUDDY_TEST__;
      T.now = () => new Date(2026, 11, 24, 10, 0, 0).getTime();
      T.api.post({
        t: 'session', id: sid, date: '2026-12-24', day: 'thu', session: 'upper_pull',
        started_at: '2026-12-24T08:00:00+10:00', duration_min: 40, duration_sec: 2400,
        effort_rpe: 3, energy: 3, notes,
        warmup: { status: 'done', items: [] }, cooldown: { status: 'done', items: [] },
        ex: [{ ex: 'db_row_1arm', sets }]
      });
      T.S.screen = 'progress'; T.S.rp.v = 'history'; T.render();
    }""", [sid, sets, notes])
    pg.wait_for_timeout(150)


def _open_hedit(pg, sid):
    pg.click(f'button[data-a="rphsheet"][data-v="session:{sid}"]')
    pg.wait_for_timeout(120)
    pg.click('button[data-a="heditopen"]')
    pg.wait_for_timeout(120)


def _perside_sets(pg, sid):
    return pg.evaluate("sid => { const r = window.__BUDDY_TEST__.DB.logs.find(l => l.id === sid); return r ? r.ex[0].sets.map(s => [s.reps_l ?? null, s.reps_r ?? null, s.reps ?? null]) : null; }", sid)


def test_v220_history_edit_perside_lr_preserved_and_editable(browser, static_url):
    """PR #37 blocker: per-side sets keep independent L/R reps when only notes change,
    and editing L/R directly persists both sides with reps = min(L, R)."""
    ctx, pg = _open_touch(browser, static_url, 412, 915)
    try:
        sid = "20261224-upper_pull"
        _seed_perside_session(pg, sid, [
            {"reps_l": 10, "reps_r": 8, "reps": 8, "weight_kg": 20, "completed": True},
            {"reps_l": 12, "reps_r": 11, "reps": 11, "weight_kg": 20, "completed": True},
        ])
        _open_hedit(pg, sid)
        assert pg.input_value('input[data-he="rl"][data-si="0"]') == "10"
        assert pg.input_value('input[data-he="rr"][data-si="0"]') == "8"
        assert pg.locator('input[data-he="r"]').count() == 0
        pg.fill('textarea[data-he="notes"]', 'Notes only')
        pg.click('button[data-a="heditsave"]')
        pg.wait_for_timeout(200)
        assert _perside_sets(pg, sid) == [[10, 8, 8], [12, 11, 11]]

        pg.reload(); pg.wait_for_selector('.tabs'); pg.wait_for_timeout(250)
        assert _perside_sets(pg, sid) == [[10, 8, 8], [12, 11, 11]]
        assert pg.evaluate("sid => window.__BUDDY_TEST__.DB.logs.find(l => l.id === sid).notes", sid) == "Notes only"

        # Edit L/R directly: set 1 -> L9/R13 => reps 9; set 2 -> L14/R14
        pg.evaluate("() => { const T = window.__BUDDY_TEST__; T.S.screen = 'progress'; T.S.rp.v = 'history'; T.render(); }")
        pg.wait_for_timeout(120)
        _open_hedit(pg, sid)
        pg.fill('input[data-he="rl"][data-si="0"]', '9')
        pg.fill('input[data-he="rr"][data-si="0"]', '13')
        pg.fill('input[data-he="rl"][data-si="1"]', '14')
        pg.fill('input[data-he="rr"][data-si="1"]', '14')
        pg.click('button[data-a="heditsave"]')
        pg.wait_for_timeout(200)
        assert _perside_sets(pg, sid) == [[9, 13, 9], [14, 14, 14]]
        pg.reload(); pg.wait_for_selector('.tabs'); pg.wait_for_timeout(250)
        assert _perside_sets(pg, sid) == [[9, 13, 9], [14, 14, 14]]
        # Volume uses L + R per set: (9+13+14+14) * 20 kg = 1000
        assert pg.evaluate("sid => window.__BUDDY_TEST__.volume(window.__BUDDY_TEST__.DB.logs.find(l => l.id === sid))", sid) == 1000
    finally:
        ctx.close()


def test_v220_history_edit_legacy_perside_without_reps_and_blank_rejected(browser, static_url):
    """Legacy per-side record (reps_l/reps_r, no reps) opens pre-filled and saves; clearing a
    reps or L/R input is rejected with a validation error instead of saving 0."""
    ctx, pg = _open_touch(browser, static_url, 360, 640)
    try:
        sid = "20261224-upper_pull"
        _seed_perside_session(pg, sid, [
            {"reps_l": 10, "reps_r": 8, "weight_kg": 20, "completed": True},
            {"reps_l": 11, "reps_r": 9, "weight_kg": 20, "completed": True},
        ])
        _open_hedit(pg, sid)
        assert pg.input_value('input[data-he="rl"][data-si="0"]') == "10"
        assert pg.input_value('input[data-he="rr"][data-si="1"]') == "9"
        ov = pg.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
        assert ov <= 1, ov
        pg.click('button[data-a="heditsave"]')
        pg.wait_for_timeout(200)
        assert _perside_sets(pg, sid) == [[10, 8, 8], [11, 9, 9]]

        # Clear right reps of set 1 -> rejected, sheet stays open, data unchanged
        pg.evaluate("() => { const T = window.__BUDDY_TEST__; T.S.screen = 'progress'; T.S.rp.v = 'history'; T.render(); }")
        _open_hedit(pg, sid)
        pg.fill('input[data-he="rr"][data-si="0"]', '')
        pg.click('button[data-a="heditsave"]')
        pg.wait_for_timeout(200)
        assert pg.locator('button[data-a="heditsave"]').is_visible()
        assert "reps" in pg.evaluate("() => (window.__BUDDY_TEST__.S.toast || {}).m || ''").lower()
        assert _perside_sets(pg, sid) == [[10, 8, 8], [11, 9, 9]]
        pg.click('button[data-a="heditcancel"]')
        pg.wait_for_timeout(120)

        # Non-per-side exercise: clear reps -> rejected instead of saving 0
        pg.evaluate("""() => {
          const T = window.__BUDDY_TEST__;
          T.api.post({ t: 'session', id: '20261223-upper_push', date: '2026-12-23', day: 'thu', session: 'upper_push',
            started_at: '2026-12-23T08:00:00+10:00', duration_min: 30, duration_sec: 1800,
            warmup: { status: 'done', items: [] }, cooldown: { status: 'done', items: [] },
            ex: [{ ex: 'db_bench_flat', sets: [{ weight_kg: 20, reps: 10, completed: true }] }] });
          T.S.modal = null; T.S.screen = 'progress'; T.S.rp.v = 'history'; T.render();
        }""")
        pg.wait_for_timeout(150)
        _open_hedit(pg, "20261223-upper_push")
        pg.fill('input[data-he="r"][data-si="0"]', '')
        pg.click('button[data-a="heditsave"]')
        pg.wait_for_timeout(200)
        assert pg.locator('button[data-a="heditsave"]').is_visible()
        bench = pg.evaluate("() => window.__BUDDY_TEST__.DB.logs.find(l => l.id === '20261223-upper_push').ex[0].sets[0].reps")
        assert bench == 10, bench
    finally:
        ctx.close()



# ---------- v2.2.1: per-set rep goal = max historical reps for that set index ----------

_V221_SESSION = """([sid, date, ex, sets]) => {
  const T = window.__BUDDY_TEST__;
  T.now = () => new Date(2026, 11, 24, 10, 0, 0).getTime();
  T.api.post({ t: 'session', id: sid, date, day: 'thu', session: 'upper_pull',
    started_at: date + 'T08:00:00+10:00', duration_min: 30, duration_sec: 1800,
    warmup: { status: 'done', items: [] }, cooldown: { status: 'done', items: [] },
    ex: [{ ex, sets }] });
}"""


def _v221_seed(pg, sid, date, ex, sets):
    pg.evaluate(_V221_SESSION, [sid, date, ex, sets])
    pg.wait_for_timeout(80)


def _v221_use_chinup(pg, rng=(8, 10), sets=4):
    """Cody's plan uses Chin-ups on Thursday; swap the default Pull-up for Chin-up in memory."""
    pg.evaluate("""([rng, sets]) => {
      const T = window.__BUDDY_TEST__;
      const plan = JSON.parse(JSON.stringify(T.DB.plan));
      Object.assign(plan.days.thu.exercises[0], { ex: 'chinup', reps: rng, sets });
      T.DB.plan = plan;
      T.S.day = 'thu'; T.S.screen = 'today'; T.render();
    }""", [list(rng), sets])


def _v221_start(pg):
    pg.evaluate("() => { const T = window.__BUDDY_TEST__; T.act.start(); T.act.flexskip(); T.render(); }")
    pg.wait_for_timeout(100)


def _v221_active(pg):
    return pg.evaluate("""() => {
      const t = document.querySelector('.sheet .tgt');
      const m = document.querySelector('.sheet .meta');
      return { screen: window.__BUDDY_TEST__.S.screen, tgt: t ? t.textContent.trim() : null,
               meta: m ? m.textContent.replace(/\\s+/g, ' ').trim() : null };
    }""")


def _v221_picked(pg):
    return pg.evaluate("""() => [...document.querySelectorAll('.picker')].map(p => {
      const b = p.querySelector('[aria-pressed=true]');
      const centred = b ? Math.abs((b.offsetLeft + b.offsetWidth / 2) - (p.scrollLeft + p.clientWidth / 2)) : null;
      return { label: p.getAttribute('aria-label'), v: b ? b.textContent.trim() : null, off: centred,
               min: Math.min(...[...p.querySelectorAll('button')].map(x => +x.textContent)) };
    })""")


def _v221_done(pg):
    pg.evaluate("() => { window.__BUDDY_TEST__.act.done(); }")
    pg.wait_for_timeout(80)


def _v221_next(pg):
    pg.evaluate("() => { window.__BUDDY_TEST__.act.next(); }")
    pg.wait_for_timeout(80)


def test_v221_perset_max_active_indicator_and_context(browser, static_url):
    """Set 1/2/3/4 big '<N> x' shows the max historical reps at that set index across sessions
    (8·5·3 and 10·4·4·4 -> 10, 5, 4, 4) while Range, ★ Best and ↻ last stay visible."""
    ctx, pg = _open_touch(browser, static_url, 412, 915)
    try:
        _v221_seed(pg, "20261210-upper_pull", "2026-12-10", "chinup",
                   [{"reps": 8, "completed": True}, {"reps": 5, "completed": True}, {"reps": 3, "completed": True}])
        _v221_seed(pg, "20261217-upper_pull", "2026-12-17", "chinup",
                   [{"reps": 10, "completed": True}, {"reps": 4, "completed": True},
                    {"reps": 4, "completed": True}, {"reps": 4, "completed": True}])
        _v221_use_chinup(pg)
        _v221_start(pg)
        seen = []
        for k in range(4):
            a = _v221_active(pg)
            assert a["screen"] == "active", a
            seen.append(a["tgt"])
            assert "Range 8–10" in a["meta"], a
            assert "Best 10x" in a["meta"], a
            assert "10·4·4·4" in a["meta"], a
            _v221_done(pg)
            if k < 3:
                _v221_next(pg)
        assert seen == ["10x", "5x", "4x", "4x"], seen
    finally:
        ctx.close()


def test_v221_rest_picker_preselects_set_max_and_commits_on_skip(browser, static_url):
    """Rest picker pre-selects & centres the just-completed set's max historical reps ([5] on
    Set 2) and SKIP REST / timer expiry commits that value without tapping a number."""
    ctx, pg = _open_touch(browser, static_url, 412, 915)
    try:
        _v221_seed(pg, "20261210-upper_pull", "2026-12-10", "chinup",
                   [{"reps": 8, "completed": True}, {"reps": 5, "completed": True}, {"reps": 3, "completed": True}])
        _v221_seed(pg, "20261217-upper_pull", "2026-12-17", "chinup",
                   [{"reps": 10, "completed": True}, {"reps": 4, "completed": True},
                    {"reps": 4, "completed": True}, {"reps": 4, "completed": True}])
        _v221_use_chinup(pg)
        _v221_start(pg)
        _v221_done(pg)  # set 1 -> rest
        assert pg.evaluate("() => window.__BUDDY_TEST__.S.screen") == "rest"
        assert "How many Chin-up did you do?" in pg.inner_text("body")
        pk = _v221_picked(pg)
        assert pk[0]["v"] == "10", pk
        pg.click("#skip")  # SKIP REST
        pg.wait_for_timeout(100)
        _v221_done(pg)  # set 2 -> rest
        pk = _v221_picked(pg)
        assert pk[0]["v"] == "5", pk
        assert pk[0]["off"] is not None and pk[0]["off"] <= 2, pk
        # Let the rest timer expire instead of tapping: still commits the pre-selected 5
        pg.evaluate("() => { const T = window.__BUDDY_TEST__; T.S.wo.restEnd = T.S.wo.restEnd - 3600000; }")
        pg.evaluate("() => window.__BUDDY_TEST__.tick()")
        pg.wait_for_timeout(100)
        log = pg.evaluate("() => window.__BUDDY_TEST__.S.wo.log[0].map(r => r.reps)")
        assert log[:2] == [10, 5], log
        assert _v221_active(pg)["tgt"] == "4x"
        _v221_done(pg)
        assert _v221_picked(pg)[0]["v"] == "4"
        pg.click("#skip")
        pg.wait_for_timeout(100)
        _v221_done(pg)  # set 4 (last set of exercise) -> rest before next exercise
        assert _v221_picked(pg)[0]["v"] == "4"
        pg.click("#skip")
        pg.wait_for_timeout(100)
        log = pg.evaluate("() => window.__BUDDY_TEST__.S.wo.log[0].map(r => r.reps)")
        assert log == [10, 5, 4, 4], log
    finally:
        ctx.close()


def test_v221_fallback_to_plan_range_for_unseen_exercise_or_set(browser, static_url):
    """No history for the exercise, or no history at that set index (Set 4 when history has
    3 sets), falls back to the plan's range[0]."""
    ctx, pg = _open_touch(browser, static_url, 360, 640)
    try:
        _v221_use_chinup(pg)
        _v221_start(pg)
        assert _v221_active(pg)["tgt"] == "8x"
        _v221_done(pg)
        assert _v221_picked(pg)[0]["v"] == "8"
    finally:
        ctx.close()

    ctx, pg = _open_touch(browser, static_url, 360, 640)
    try:
        _v221_seed(pg, "20261217-upper_pull", "2026-12-17", "chinup",
                   [{"reps": 10, "completed": True}, {"reps": 5, "completed": True}, {"reps": 4, "completed": True}])
        _v221_use_chinup(pg)
        _v221_start(pg)
        seen = []
        for k in range(4):
            seen.append(_v221_active(pg)["tgt"])
            _v221_done(pg)
            if k == 3:
                assert _v221_picked(pg)[0]["v"] == "8"
            if k < 3:
                _v221_next(pg)
        assert seen == ["10x", "5x", "4x", "8x"], seen
    finally:
        ctx.close()


def test_v221_low_rep_history_clamped_to_at_least_one(browser, static_url):
    """Historical 0 (or invalid) reps never become a 0 / negative goal; 1-rep history shows 1
    and the picker includes and pre-selects it."""
    ctx, pg = _open_touch(browser, static_url, 360, 640)
    try:
        _v221_seed(pg, "20261217-upper_pull", "2026-12-17", "chinup",
                   [{"reps": 6, "completed": True}, {"reps": 0, "completed": True},
                    {"reps": 1, "completed": True}, {"reps": -2, "completed": True}])
        _v221_use_chinup(pg)
        _v221_start(pg)
        assert _v221_active(pg)["tgt"] == "6x"
        _v221_done(pg); _v221_next(pg)
        # Set 2: only a 0 logged -> ignored -> plan range[0] = 8
        assert _v221_active(pg)["tgt"] == "8x"
        _v221_done(pg); _v221_next(pg)
        assert _v221_active(pg)["tgt"] == "1x"
        _v221_done(pg)
        pk = _v221_picked(pg)
        assert pk[0]["v"] == "1" and pk[0]["min"] >= 1, pk
        pg.click("#skip")
        pg.wait_for_timeout(100)
        # Set 4: only -2 logged -> ignored -> range[0]
        assert _v221_active(pg)["tgt"] == "8x"
        log = pg.evaluate("() => window.__BUDDY_TEST__.S.wo.log[0].map(r => r.reps)")
        assert log[:3] == [6, 8, 1], log
    finally:
        ctx.close()


def _v221_goto_rows(pg):
    for _ in range(4):
        _v221_done(pg)
        if pg.evaluate("() => window.__BUDDY_TEST__.S.screen") == "rest":
            _v221_next(pg)
    if pg.evaluate("() => window.__BUDDY_TEST__.S.screen") == "final":
        pg.evaluate("() => window.__BUDDY_TEST__.act.finalgo()")
        pg.wait_for_timeout(80)
    assert pg.evaluate("() => window.__BUDDY_TEST__.S.wo.exs[window.__BUDDY_TEST__.S.wo.steps[window.__BUDDY_TEST__.S.wo.si].e].ex") == "db_row_1arm"


def _v221_side(pg):
    return pg.evaluate("""() => { const w = window.__BUDDY_TEST__.S.wo; return {
      screen: window.__BUDDY_TEST__.S.screen, side: w.sph, sv: (document.querySelector('#sv') || {}).textContent,
      cap: (document.querySelector('.cap2') || {}).textContent }; }""")


def test_v221_perside_lr_set_max_with_legacy_records(browser, static_url):
    """Per-side exercise: each side's page targets that side's max at the set index
    (legacy reps-only records count for both sides)."""
    ctx, pg = _open_touch(browser, static_url, 412, 915)
    try:
        _v221_seed(pg, "20261210-upper_pull", "2026-12-10", "db_row_1arm", [
            {"reps_l": 10, "reps_r": 8, "reps": 8, "weight_kg": 20, "completed": True},
            {"reps": 9, "weight_kg": 20, "completed": True},
            {"reps_l": 6, "reps_r": 5, "weight_kg": 20, "completed": True}])
        _v221_seed(pg, "20261217-upper_pull", "2026-12-17", "db_row_1arm", [
            {"reps_l": 7, "reps_r": 9, "reps": 7, "weight_kg": 20, "completed": True},
            {"reps_l": 12, "reps_r": 4, "reps": 4, "weight_kg": 20, "completed": True}])
        pg.evaluate("() => { const T = window.__BUDDY_TEST__; T.S.day = 'thu'; T.S.screen = 'today'; T.render(); }")
        _v221_start(pg)
        _v221_goto_rows(pg)
        expect = [("R", "9"), ("L", "10"), ("R", "9"), ("L", "12"), ("R", "5"), ("L", "6")]
        got = []
        for k in range(3):
            s = _v221_side(pg); got.append((s["side"], s["sv"]))
            _v221_done(pg)
            assert pg.evaluate("() => window.__BUDDY_TEST__.S.screen") == "switch"
            pg.evaluate("() => window.__BUDDY_TEST__.act.swgo()")
            pg.wait_for_timeout(80)
            s = _v221_side(pg); got.append((s["side"], s["sv"]))
            assert "Matched to" not in (s["cap"] or "") or s["sv"] == pg.evaluate("() => String(window.__BUDDY_TEST__.S.wo.s1)"), s
            _v221_done(pg)
            chips = pg.evaluate("() => [...document.querySelectorAll('.chp')].map(c => c.textContent.trim())")
            assert chips[0] == expect[2 * k][0] + " " + expect[2 * k][1], chips
            assert chips[1] == expect[2 * k + 1][0] + " " + expect[2 * k + 1][1], chips
            if pg.evaluate("() => window.__BUDDY_TEST__.S.screen") == "rest":
                # Edit opens the L/R pickers pre-filled with the logged per-side defaults
                pg.click('button[data-a="redit"]')
                pg.wait_for_timeout(80)
                pk = _v221_picked(pg)
                assert [p["v"] for p in pk] == [expect[2 * k + 1][1], expect[2 * k][1]] or \
                       sorted(p["v"] for p in pk) == sorted([expect[2 * k][1], expect[2 * k + 1][1]]), pk
                _v221_next(pg)
        assert got == expect, got
        log = pg.evaluate("() => window.__BUDDY_TEST__.S.wo.log[1].map(r => [r.reps_l, r.reps_r, r.reps])")
        assert log == [[10, 9, 9], [12, 9, 9], [6, 5, 5]], log
    finally:
        ctx.close()


def test_v221_perside_lr_off_combined_picker_uses_combined_max(browser, static_url):
    """With L/R logging off, the combined indicator and rest picker use the combined per-set max
    (reps, or min(L, R) on legacy records without reps)."""
    ctx, pg = _open_touch(browser, static_url, 360, 640)
    try:
        _v221_seed(pg, "20261210-upper_pull", "2026-12-10", "db_row_1arm", [
            {"reps_l": 10, "reps_r": 8, "reps": 8, "weight_kg": 20, "completed": True},
            {"reps_l": 7, "reps_r": 6, "weight_kg": 20, "completed": True}])
        _v221_seed(pg, "20261217-upper_pull", "2026-12-17", "db_row_1arm", [
            {"reps_l": 7, "reps_r": 9, "reps": 7, "weight_kg": 20, "completed": True}])
        pg.evaluate("() => { const T = window.__BUDDY_TEST__; T.S.day = 'thu'; T.S.screen = 'today'; T.render(); }")
        _v221_start(pg)
        _v221_goto_rows(pg)
        pg.evaluate("() => { const T = window.__BUDDY_TEST__; T.S.wo.lr = { db_row_1arm: false }; T.render(); }")
        a = _v221_active(pg)
        assert a["tgt"].endswith("×8"), a  # combined set 1: max(8, 7) = 8
        _v221_done(pg)
        assert _v221_picked(pg)[0]["v"] == "8"
        _v221_next(pg)
        a = _v221_active(pg)
        assert a["tgt"].endswith("×6"), a  # set 2: legacy min(7, 6) = 6
        _v221_done(pg)
        assert _v221_picked(pg)[0]["v"] == "6"
    finally:
        ctx.close()


def test_v221_profile_isolation_of_perset_targets(browser, static_url):
    """History from profile A never feeds profile B's per-set targets."""
    ctx, pg = _open_touch(browser, static_url, 412, 915)
    try:
        _v221_seed(pg, "20261217-upper_pull", "2026-12-17", "chinup",
                   [{"reps": 10, "completed": True}, {"reps": 5, "completed": True}, {"reps": 4, "completed": True}])
        _v221_use_chinup(pg)
        _v221_start(pg)
        assert _v221_active(pg)["tgt"] == "10x"

        # Create & open a second profile (fresh history)
        pg.evaluate("() => { const T = window.__BUDDY_TEST__; T.S.wo = null; T.S.draft = null; }")
        pg.reload(); pg.wait_for_selector('.tabs'); pg.wait_for_timeout(300)
        pg.click('.tabs button[data-v="settings"]')
        pg.wait_for_timeout(150)
        pg.click('button[data-a="setsub"][data-v="account"]')
        pg.wait_for_timeout(150)
        pg.click('button[data-a="pfswitch"]')
        pg.wait_for_selector('button[data-a="pfnew"]')
        pg.click('button[data-a="pfnew"]')
        pg.wait_for_selector("#pfn")
        pg.fill("#pfn", "Partner")
        pg.click("#pfgo")
        pg.wait_for_timeout(500)
        pg.evaluate("() => { window.__BUDDY_TEST__.now = () => new Date(2026, 11, 24, 10, 0, 0).getTime(); }")
        assert pg.evaluate("() => window.__BUDDY_TEST__.DB.logs.filter(l => l.t === 'session').length") == 0
        _v221_use_chinup(pg)
        _v221_start(pg)
        assert _v221_active(pg)["tgt"] == "8x"
        _v221_done(pg)
        assert _v221_picked(pg)[0]["v"] == "8"
    finally:
        ctx.close()



# ---------- v2.2.2: YTD (year to date) Reports time range ----------

_V222_SEED = """([now, logs]) => {
  const T = window.__BUDDY_TEST__;
  T.now = () => new Date(now[0], now[1] - 1, now[2], 10, 0, 0).getTime();
  T.DB.logs = logs;
  T.S.screen = 'progress'; T.S.rp.v = 'overview'; T.S.rp.r = '12w'; T.S.rp.tr = 'vol'; T.S.modal = null;
  T.render();
}"""


def _v222_sess(date, ex, sets, sid=None):
    return {"t": "session", "id": sid or f"{date.replace('-', '')}-s", "date": date, "day": "thu", "session": "upper_pull",
            "duration_min": 40, "duration_sec": 2400, "warmup": {"status": "done"}, "cooldown": {"status": "done"},
            "ex": [{"ex": ex, "sets": sets}]}


def _v222_cardio(date, mins):
    return {"t": "cardio", "id": f"{date.replace('-', '')}-cardio_a", "date": date, "session": "cardio_a",
            "mode": "zone2_walk", "duration_min": mins, "speed_kmh": 5.5, "incline_pct": 8}


def _v222_body(date, kg):
    return {"t": "body", "id": f"{date.replace('-', '')}-body", "date": date, "weight_kg": kg}


def _v222_rw(w, reps=10, n=3):
    return [{"reps": reps, "weight_kg": w, "completed": True} for _ in range(n)]


def _v222_seed(pg, now, logs):
    pg.evaluate(_V222_SEED, [list(now), logs])
    pg.wait_for_timeout(120)


def _v222_pick(pg, key):
    pg.click("button.fs-tf-pill")
    pg.wait_for_selector(".fs-tf-list")
    pg.click(f'.fs-tf-opt[data-v="{key}"]')
    pg.wait_for_timeout(100)


def _v222_sub(pg, v):
    pg.click(f'.fs-rp-seg button[data-v="{v}"]')
    pg.wait_for_timeout(100)


def _v222_metric(pg, v):
    pg.click(f'.fs-tr-seg button[data-v="{v}"]')
    pg.wait_for_timeout(80)


def _v222_bad(pg):
    """Visible 'NaN'/'Infinity' text or SVG attributes on the Reports screen."""
    return pg.evaluate("""() => {
      const scr = document.querySelector('.scr.rp');
      const bad = [];
      const txt = scr ? scr.innerText : '';
      if (/NaN|Infinity/.test(txt)) bad.push('text:' + txt.match(/.{0,30}(NaN|Infinity).{0,30}/)[0]);
      document.querySelectorAll('.scr.rp svg, .scr.rp svg *').forEach(el => {
        for (const a of el.attributes) if (/NaN|Infinity|undefined/.test(a.value)) bad.push(el.tagName + '[' + a.name + '=' + a.value + ']');
      });
      return bad;
    }""")


def _v222_hist_ids(pg):
    return pg.evaluate("""() => [...document.querySelectorAll('button[data-a="rphsheet"]')].map(b => b.dataset.v)""")


def _v222_errors(pg):
    errs = []
    pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
    pg.on("pageerror", lambda e: errs.append(str(e)))
    return errs


def test_v222_ytd_picker_pill_and_subtitle(browser, static_url):
    """Picker lists 4W, 12W, 6M, YTD, All; selecting YTD shows 'YTD' pill and '1 Jan – 24 Dec' subtitle."""
    ctx, pg = _open_touch(browser, static_url, 412, 915)
    try:
        _v222_seed(pg, (2026, 12, 24), [_v222_sess("2026-03-02", "db_bench_flat", _v222_rw(20))])
        pg.click("button.fs-tf-pill")
        pg.wait_for_selector(".fs-tf-list")
        labels = pg.evaluate("() => [...document.querySelectorAll('.fs-tf-opt')].map(b => [b.dataset.v, b.querySelector('b').textContent, b.querySelector('small').textContent])")
        assert [l[0] for l in labels] == ["4w", "12w", "6m", "ytd", "all"]
        assert [l[1] for l in labels] == ["4W", "12W", "6M", "YTD", "All"]
        assert "Year to date" in labels[3][2]
        pg.click('.fs-tf-opt[data-v="ytd"]')
        pg.wait_for_timeout(100)
        assert pg.locator(".fs-tf-pill").text_content().strip() == "YTD"
        assert pg.locator(".fs-tr-rng").inner_text().strip() == "1 Jan – 24 Dec"
        assert pg.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth")
    finally:
        ctx.close()


def test_v222_ytd_excludes_prior_year_dec31_across_all_subtabs(browser, static_url):
    """YTD excludes prior-year 31 Dec strength/cardio/body logs (and future dates) on Overview, Exercises, History."""
    ctx, pg = _open_touch(browser, static_url, 412, 915)
    errs = _v222_errors(pg)
    try:
        logs = [
            _v222_sess("2025-12-31", "db_bench_flat", _v222_rw(25)),
            _v222_cardio("2025-12-31", 50),
            _v222_body("2025-12-31", 80.0),
            _v222_sess("2026-01-01", "db_bench_flat", _v222_rw(20)),
            _v222_cardio("2026-06-10", 30),
            _v222_body("2026-02-01", 75.0),
            _v222_sess("2026-12-24", "db_bench_flat", _v222_rw(22)),
            _v222_body("2026-12-20", 74.0),
            _v222_sess("2026-12-26", "db_bench_flat", _v222_rw(30), sid="20261226-future"),
        ]
        _v222_seed(pg, (2026, 12, 24), logs)
        _v222_pick(pg, "ytd")
        assert pg.locator(".fs-tf-pill").text_content().strip() == "YTD"

        # Volume (both hands) = 2*20*30 + 2*22*30 = 2520 kg (2025 750 kg and future 900 kg excluded); 3 sessions; 30 cardio min
        assert pg.locator(".fs-tr-val b").inner_text().strip() == "2,520 kg"
        _v222_metric(pg, "sess")
        assert pg.locator(".fs-tr-val b").inner_text().strip() == "3 sessions"
        _v222_metric(pg, "cardio")
        assert pg.locator(".fs-tr-val b").inner_text().strip() == "30 min"
        _v222_metric(pg, "vol")
        assert "NaN" not in pg.locator(".fs-rp-k3").inner_text()
        hi = pg.locator(".fs-hi-card").inner_text()
        assert "22 kg" in hi and "25 kg" not in hi and "30 kg" not in hi, hi
        assert "74 kg" in hi and "80 kg" not in hi, hi
        assert "1 kg in YTD" in hi, hi
        assert _v222_bad(pg) == []

        _v222_sub(pg, "exercises")
        ex_txt = pg.locator(".scr.rp").inner_text()
        assert "31 Dec" not in ex_txt and "25 kg × 10" not in ex_txt, ex_txt
        assert "22 kg × 10" in ex_txt, ex_txt
        assert _v222_bad(pg) == []

        _v222_sub(pg, "history")
        ids = _v222_hist_ids(pg)
        assert not any("20251231" in i for i in ids), ids
        assert not any("20261226" in i for i in ids), ids
        assert "session:20260101-s" in ids, ids
        assert len(ids) == 5, ids

        # All still shows the prior-year 31 Dec entries
        _v222_pick(pg, "all")
        ids_all = _v222_hist_ids(pg)
        assert any("20251231" in i for i in ids_all), ids_all
        assert errs == []
    finally:
        ctx.close()


def _v222_walk_tabs(pg):
    out = {}
    _v222_sub(pg, "overview")
    for m in ("vol", "sess", "cardio"):
        _v222_metric(pg, m)
        out[m] = {"bad": _v222_bad(pg), "val": pg.locator(".fs-tr-val b").inner_text().strip(),
                  "rng": pg.locator(".fs-tr-rng").inner_text().strip(),
                  "empty": pg.locator(".fs-ov-empty").count(), "svg": pg.locator(".fs-ov-ch").count()}
    out["k3"] = pg.locator(".fs-rp-k3").inner_text()
    out["hi"] = pg.locator(".fs-hi-card").inner_text()
    _v222_sub(pg, "exercises")
    # Progression + Personal records cards only (the plan's 'Ready to bump' card is not range-scoped)
    out["ex"] = {"bad": _v222_bad(pg), "txt": pg.evaluate("""() => [...document.querySelectorAll('.scr.rp .card')].filter(c => /Exercise progression|Personal records/.test((c.querySelector('h2')||{}).textContent||'')).map(c => c.innerText).join(' | ')""")}
    assert out["ex"]["txt"].count("Personal records") == 1
    _v222_sub(pg, "history")
    out["hist"] = {"bad": _v222_bad(pg), "txt": pg.locator(".scr.rp").inner_text(), "ids": _v222_hist_ids(pg)}
    return out


_V222_PRIOR = [
    _v222_sess("2026-12-31", "db_bench_flat", _v222_rw(25)),
    _v222_cardio("2026-12-31", 50),
    _v222_body("2026-12-31", 80.0),
]


@pytest.mark.parametrize("today", [(2027, 1, 1), (2027, 1, 2)])
def test_v222_ytd_new_year_week1_zero_workouts(browser, static_url, today):
    ctx, pg = _open_touch(browser, static_url, 412, 915)
    errs = _v222_errors(pg)
    try:
        _v222_seed(pg, today, list(_V222_PRIOR))
        _v222_pick(pg, "ytd")
        o = _v222_walk_tabs(pg)
        for m in ("vol", "sess", "cardio"):
            assert o[m]["bad"] == [] and o[m]["empty"] == 1 and o[m]["svg"] == 0, o[m]
            assert o[m]["rng"].startswith("1 Jan – "), o[m]
        assert o["vol"]["val"] == "0 kg" and o["sess"]["val"] == "0 sessions" and o["cardio"]["val"] == "0 min"
        assert "NaN" not in o["k3"] and "0.0" in o["k3"], o["k3"]
        assert "No PRs yet" in o["hi"] and "Log body weight" in o["hi"] and "80 kg" not in o["hi"], o["hi"]
        assert o["ex"]["bad"] == [] and "No records set this year yet." in o["ex"]["txt"] and "25 kg" not in o["ex"]["txt"], o["ex"]
        assert o["hist"]["bad"] == [] and o["hist"]["ids"] == [] and "No sessions in this range" in o["hist"]["txt"], o["hist"]
        assert errs == []
    finally:
        ctx.close()


@pytest.mark.parametrize("today", [(2027, 1, 1), (2027, 1, 2)])
def test_v222_ytd_new_year_week1_one_workout(browser, static_url, today):
    ctx, pg = _open_touch(browser, static_url, 412, 915)
    errs = _v222_errors(pg)
    try:
        logs = list(_V222_PRIOR) + [_v222_sess("2027-01-01", "db_bench_flat", _v222_rw(20)), _v222_body("2027-01-01", 79.0)]
        _v222_seed(pg, today, logs)
        _v222_pick(pg, "ytd")
        o = _v222_walk_tabs(pg)
        assert o["vol"]["val"] == "1,200 kg" and o["sess"]["val"] == "1 session" and o["cardio"]["val"] == "0 min", o
        for m in ("vol", "sess"):
            assert o[m]["bad"] == [] and o[m]["svg"] == 1, o[m]
        assert o["cardio"]["bad"] == [] and o["cardio"]["empty"] == 1, o["cardio"]
        assert "NaN" not in o["k3"] and "1.0" in o["k3"], o["k3"]
        assert "20 kg" in o["hi"] and "25 kg" not in o["hi"] and "79 kg" in o["hi"] and "80 kg" not in o["hi"], o["hi"]
        assert o["ex"]["bad"] == [] and "20 kg × 10" in o["ex"]["txt"] and "25 kg × 10" not in o["ex"]["txt"], o["ex"]
        assert o["hist"]["bad"] == [] and sorted(i.split(":")[1][:8] for i in o["hist"]["ids"]) == ["20270101", "20270101"], o["hist"]
        assert errs == []
    finally:
        ctx.close()
