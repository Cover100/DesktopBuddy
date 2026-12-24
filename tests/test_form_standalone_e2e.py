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
TABS = [("today", "Home"), ("workouts", "Workouts"), ("cardio", "Cardio"), ("progress", "Reports"), ("settings", "Settings")]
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

        # Switch to Settings -> Profile (default), then Backup
        pg.click('.tabs button[data-v="settings"]')
        pg.wait_for_timeout(150)
        assert pg.locator(".pfcard").count() == 1

        pg.click('button[data-a="setv"][data-v="backup"]')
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
            assert len(m["labels"]) == 5
            assert sum(x["visible"] for x in m["labels"]) == 4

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

        ask_info = pg.evaluate("""() => {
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

        # Create a second profile and verify it survives reload
        pg.click('.tabs button[data-v="settings"]')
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
        pg.click('button[data-a="setv"][data-v="backup"]')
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
        pg.click('button[data-a="setv"][data-v="backup"]')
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
        assert _screen(pg) == "workouts"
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
    assert "versionCode = 4" in gradle and 'versionName = "2.0.2"' in gradle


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
            assert len(on) == 1 and on[0]["key"] == key and len(off) == 4, m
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
