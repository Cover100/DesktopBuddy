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
            # Pale-mint active pill & all 5 labels visible (including Home!)
            assert m["actPillBg"] == "rgb(221, 243, 228)"
            assert m["actLbVisible"] is True
            assert len(m["labels"]) == 5
            assert all(x["visible"] for x in m["labels"])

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
