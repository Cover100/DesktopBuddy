"""Fixes for Hale's on-device test of 21 Dec 2026, plus the previous best on the exercise screen.

Checked on the mock server with Playwright (skipped where Playwright is not installed):
1  My workouts at 320 px: week-plan labels do not run into the next day, "Hale test" shows in full in the
   profile chip, and "not assigned" is not cut off. 360 px keeps the one-line week-plan labels.
2  History: a session saved without RPE / energy shows no "RPE 0" / "Energy 0"; rated sessions still show them.
3  Per-side rep totals count both sides (L10/R10 x 3 = 60x) and are labelled "Per side".
4  Warm-up 2 Ready button label, "The holds start by themselves", and the save toast on one line.
5  Charts labels its sessions/wk with the selected range.
6  History shows the exact m:ss when duration_sec was saved; older entries keep rounded minutes.
7  Pairing screen hides the Buddy-Setup steps unless the page is on the setup address.
8  Empty PIN field has no placeholder dots.
10 Previous best: most reps (per side for per-side exercises, seconds for holds), current profile only,
   the session being logged now excluded, nothing shown without history.
"""
from __future__ import annotations

import json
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

KEY = "k" * 32
SPA = REPO_ROOT / "workout" / "web" / "dist" / "index.html"
DAYS = None


def _days():
    global DAYS
    if DAYS is None:
        out = subprocess.run(["node", "-e", "const fs=require('fs'),vm=require('vm');const c={};vm.createContext(c);"
                              "vm.runInContext(fs.readFileSync('workout/web/src/data.js','utf8')+';this.P=PLAN',c);"
                              "process.stdout.write(JSON.stringify(c.P.days))"], cwd=REPO_ROOT, check=True, capture_output=True, text=True)
        DAYS = json.loads(out.stdout)
    return DAYS


def _api(url, method, path, body=None, prof=None):
    h = {"X-Buddy-Key": KEY, "Content-Type": "application/json"}
    if prof:
        h["X-Buddy-Profile"] = prof
    req = urllib.request.Request(url + path, method=method, headers=h, data=json.dumps(body).encode() if body is not None else None)
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read() or b"null")


UPPER_A = [{"ex": "pullup", "sets": 3, "reps": [6, 8], "rest": 90, "load": "bw"},
           {"ex": "dip_parallel", "sets": 3, "reps": [8, 10], "rest": 90, "load": "bw"},
           {"ex": "db_incline_press", "sets": 3, "reps": [8, 10], "rest": 60, "weight_kg": 15},
           {"ex": "db_row_1arm", "sets": 3, "reps": [10, 10], "rest": 60, "weight_kg": 20, "per_side": True}]


def session(date, sid, ex, dur_min=18, dur_sec=None, rpe=None, energy=None):
    s = {"t": "session", "id": date.replace("-", "") + "-" + sid, "date": date, "session": sid, "duration_min": dur_min,
         "effort_rpe": rpe, "energy": energy, "notes": "note", "warmup": {"status": "done", "items": []},
         "cooldown": {"status": "done", "items": []}, "ex": ex}
    if dur_sec:
        s["duration_sec"] = dur_sec
    return s


HALE = session("2026-12-21", "upper_a", [
    {"ex": "pullup", "sets": [{"reps": r, "completed": True} for r in (7, 6, 6)]},
    {"ex": "dip_parallel", "sets": [{"reps": 8, "completed": True}] * 3},
    {"ex": "db_incline_press", "sets": [{"reps": 8, "weight_kg": 15, "completed": True}] * 3},
    {"ex": "db_row_1arm", "sets": [{"reps": 10, "reps_l": 10, "reps_r": 10, "weight_kg": 20, "completed": True}] * 3}],
    dur_sec=1055)

EARLIER = [
    session("2026-12-14", "upper_a", [
        {"ex": "pullup", "sets": [{"reps": r, "completed": True} for r in (8, 7, 6)]},
        {"ex": "db_row_1arm", "sets": [{"reps": 10, "reps_l": 10, "reps_r": 9, "weight_kg": 20, "completed": True},
                                       {"reps": 8, "reps_l": 8, "reps_r": 7, "weight_kg": 20, "completed": True}]}]),
    session("2026-12-17", "lower_a", [
        {"ex": "plank", "sets": [{"duration_sec": d, "completed": True} for d in (40, 45, 35)]}]),
]
OTHER_PROFILE = session("2026-12-18", "upper_a", [{"ex": "pullup", "sets": [{"reps": 15, "completed": True}] * 3}])


class Buddy:
    def __init__(self, tmp):
        self.store = BuddyStore(tmp / "data")
        self.srv = MockBuddyServer(("127.0.0.1", 0), self.store, index_html=SPA, pin="482913", api_key=KEY)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        _api(self.url, "POST", "/api/profiles", {"op": "create", "name": "Hale test"})   # p2
        _api(self.url, "POST", "/api/profiles", {"op": "create", "name": "Sam"})         # p3

    def plan(self, copy=False, plank_tue=False):
        days = json.loads(json.dumps(_days()))
        plan = {"v": 2, "days": days, "workouts": [], "labels": {}}
        if copy:
            plan["workouts"].append({"id": "w_hale_qa_copy", "name": "Hale QA copy", "type": "upper", "exercises": UPPER_A})
            plan["labels"]["w_hale_qa_copy"] = "Hale QA copy"
        if plank_tue:
            ex = [{"ex": "plank", "sets": 3, "reps": [30, 45], "rest": 60}]
            plan["workouts"].append({"id": "w_core", "name": "Core", "type": "lower", "exercises": ex})
            days["tue"] = {"session": "w_core", "type": "lower", "exercises": ex}
        _api(self.url, "PUT", "/api/plan", plan, "p2")

    def log(self, rec, prof="p2"):
        _api(self.url, "POST", "/api/log/" + rec["date"][:7], rec, prof)

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


@pytest.fixture
def buddy(tmp_path):
    subprocess.run(["node", str(REPO_ROOT / "workout" / "web" / "src" / "build.mjs")], cwd=REPO_ROOT, check=True, capture_output=True)
    b = Buddy(tmp_path)
    try:
        yield b
    finally:
        b.close()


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


def open_page(browser, url, width=360, paired=True, prof="p2"):
    ctx = browser.new_context(viewport={"width": width, "height": 800 if width >= 360 else 640})
    pg = ctx.new_page()
    pg.clock.set_fixed_time(__import__("datetime").datetime(2026, 12, 21, 18, 31))
    if paired:
        pg.add_init_script("localStorage.setItem('bd_key',%s);localStorage.setItem('bd_profiles_seen','1');localStorage.setItem('bd_profile',%s);"
                           % (json.dumps(KEY), json.dumps(json.dumps({"id": prof, "name": "x"}))))
    pg.goto(url + "/")
    pg.wait_for_timeout(1200)
    pg.errs = []
    pg.on("pageerror", lambda e: pg.errs.append(str(e)))
    return ctx, pg


def tab(pg, v):
    pg.click(f'[data-a=tab][data-v="{v}"]')
    pg.wait_for_timeout(600)


def history_entry(pg):
    tab(pg, "progress")
    pg.click('[data-a=rpv][data-v=history]')
    pg.wait_for_timeout(400)
    pg.locator("[data-a=rphopen]").first.click()
    pg.wait_for_timeout(400)
    return pg.locator("[data-a=rphopen]").first.locator("xpath=..").inner_text()


# ---------- item 1 ----------
STRIP = """() => { const cells = [...document.querySelectorAll('.wstrip .wdc')];
  const rects = c => { const rg = document.createRange(); rg.selectNodeContents(c.querySelector('small')); return [...rg.getClientRects()]; };
  return cells.map((c, i) => { const rs = rects(c), nx = cells[i + 1] ? rects(cells[i + 1]) : [];
    // gap to the next day's label on the same line (labels of neighbouring days must not touch)
    let gap = null;
    for (const a of rs) for (const b of nx) if (a.bottom > b.top + 0.5 && b.bottom > a.top + 0.5) gap = gap === null ? b.left - a.right : Math.min(gap, b.left - a.right);
    return {t: c.querySelector('small').textContent, lines: rs.length, gap}; }); }"""


@pytest.mark.parametrize("width", [320, 360])
def test_item1_my_workouts_narrow(buddy, browser, width):
    buddy.plan(copy=True)
    buddy.log(HALE)
    ctx, pg = open_page(browser, buddy.url, width)
    try:
        tab(pg, "workouts")
        strip = pg.evaluate(STRIP)
        gaps = [d["gap"] for d in strip if d["gap"] is not None]
        assert gaps and min(gaps) >= 2, f"week-plan labels run together at {width}: {strip}"
        if width == 360:
            assert all(d["lines"] == 1 for d in strip), f"360 px keeps one-line labels: {strip}"
        nm = pg.locator(".mw .pfchip .pfnmx")
        assert nm.evaluate("e => e.scrollWidth <= e.clientWidth + 0.5"), "profile chip cuts 'Hale test'"
        row = pg.locator(".wr small", has_text="not assigned").first
        assert row.evaluate("e => e.scrollWidth <= e.clientWidth + 0.5"), "'not assigned' is cut off"
        assert pg.evaluate("document.documentElement.scrollWidth") <= width
    finally:
        ctx.close()


# ---------- items 2, 3, 6 ----------
def test_items_2_3_6_history(buddy, browser):
    buddy.log(HALE)
    rated = session("2026-12-18", "lower_a", [{"ex": "db_rdl", "sets": [{"reps": 10, "weight_kg": 30, "completed": True}]}], rpe=4, energy=3)
    buddy.log(rated)
    old = session("2026-12-16", "upper_a", [{"ex": "pullup", "sets": [{"reps": 6, "completed": True}]}])   # no duration_sec
    buddy.log(old)
    zero = session("2026-12-15", "lower_a", [{"ex": "db_rdl", "sets": [{"reps": 9, "weight_kg": 30, "completed": True}]}], rpe=0, energy=0)
    buddy.log(zero)
    ctx, pg = open_page(browser, buddy.url)
    try:
        tab(pg, "progress")
        pg.click('[data-a=rpv][data-v=history]')
        pg.wait_for_timeout(400)
        keys = pg.locator("[data-a=rphopen]").evaluate_all("es => es.map(e => e.dataset.v)")
        texts = {}
        for k in keys:
            pg.locator(f'[data-a=rphopen][data-v="{k}"]').click()
            pg.wait_for_timeout(300)
            texts[k] = pg.locator(f'[data-a=rphopen][data-v="{k}"]').locator("xpath=..").inner_text()
            pg.locator(f'[data-a=rphopen][data-v="{k}"]').click()
            pg.wait_for_timeout(200)
        allt = "\n=====\n".join(texts.values())
        hale = next(v for v in texts.values() if "One-arm DB row" in v)
        assert "RPE 0" not in allt and "Energy 0" not in allt, allt
        assert "RPE 4" in allt and "Energy 3" in allt, allt
        assert "60x" in hale and "30x" not in hale and "Per side" in hale, hale
        assert "17:35" in hale and "18 min" not in hale, hale
        oldt = next(v for v in texts.values() if "Pull-up" in v and "One-arm" not in v)
        assert "18 min" in oldt, oldt
    finally:
        ctx.close()


# ---------- item 5 ----------
def test_item5_charts_label_names_range(buddy, browser):
    buddy.log(HALE)
    ctx, pg = open_page(browser, buddy.url)
    try:
        tab(pg, "progress")
        for rng, want in (("12w", "12W"), ("4w", "4W"), ("6m", "6M"), ("all", "All")):
            pg.click(f'[data-a=rpr][data-v="{rng}"]')
            pg.wait_for_timeout(300)
            labels = pg.locator(".card.sec .big small").all_inner_texts()
            assert f"sessions/wk\n{want}" in labels, (rng, labels)  # range on its own second line, no separator dot
            assert not any("·" in l for l in labels if "sessions/wk" in l), (rng, labels)
    finally:
        ctx.close()


# ---------- items 7, 8 ----------
def test_items_7_8_pairing_screen(buddy, browser):
    ctx, pg = open_page(browser, buddy.url, paired=False)
    try:
        pg.wait_for_selector("#pin")
        steps = pg.locator(".scr .row b").all_inner_texts()
        assert steps == ["Enter the 6-digit PIN"], steps
        assert pg.locator("#pin").get_attribute("placeholder") is None
        assert pg.locator("#pin").get_attribute("aria-label") == "6-digit PIN"
    finally:
        ctx.close()


# ---------- items 4 and 10 helpers: walk a workout ----------
def screen(pg):
    return pg.evaluate("window.__BUDDY_TEST__.S.screen")


def start(pg):
    pg.focus("[data-a=start]")
    pg.keyboard.press("Enter")
    pg.wait_for_timeout(600)
    if "Are you sure" in pg.evaluate("document.body.innerText"):
        pg.click("[data-a=askgo]")
        pg.wait_for_timeout(600)


def advance(pg, secs):
    import datetime as dt
    t = pg.evaluate("window.__t || 0")
    for _ in range(int(secs / 5) + 1):
        t += 5
        pg.clock.set_fixed_time(dt.datetime(2026, 12, 21, 18, 31) + dt.timedelta(seconds=t))
        pg.wait_for_timeout(80)
    pg.evaluate(f"window.__t = {t}")


def walk(pg, pred, limit=70):
    for _ in range(limit):
        if pred(pg):
            return True
        acts = pg.evaluate("() => [...document.querySelectorAll('[data-a]')].map(e => e.dataset.a)")
        nxt = next((a for a in ["swgo", "gready", "gdone", "done", "next", "finalgo"] if a in acts), None)
        if nxt:
            pg.locator(f"[data-a={nxt}]").first.click()
            pg.wait_for_timeout(200)
        advance(pg, 80 if nxt else 10)
    return pred(pg)


def test_item4_labels_and_toast(buddy, browser):
    ctx, pg = open_page(browser, buddy.url)
    try:
        start(pg)
        pg.click("[data-a=gready]")
        pg.wait_for_timeout(200)
        advance(pg, 80)
        assert pg.locator("[data-a=gready]").first.get_attribute("aria-label") == "Ready, start right side"
        pg.click("[data-a=gready]")
        pg.wait_for_timeout(300)
        assert "The holds start by themselves" in pg.evaluate("document.body.innerText")
        assert walk(pg, lambda p: screen(p) == "result")
        pg.click("[data-a=finish]")
        pg.wait_for_timeout(300)
        toast = pg.locator(".toast").first
        txt = toast.inner_text()
        assert txt.replace("\u00a0", " ") == "Saved to Buddy · Upper Push", txt
        lines = toast.evaluate("e => { const r = document.createRange(); r.selectNodeContents(e); return r.getClientRects().length; }")
        assert lines == 1, "save toast wraps onto a second line"
        pg.wait_for_timeout(1500)
    finally:
        ctx.close()
    saved = buddy.store  # duration_sec is written by the page (item 6)
    month = buddy.srv  # noqa: F841
    import glob, os
    files = glob.glob(os.path.join(str(saved.root), "p", "p2", "log", "*.ndjson"))
    rec = json.loads(Path(files[0]).read_text().strip().splitlines()[-1])
    assert rec["duration_sec"] >= 60 and rec["duration_min"] == max(1, round(rec["duration_sec"] / 60)), rec


def meta(pg):
    return pg.evaluate("() => [...document.querySelectorAll('.meta')].map(e => e.innerText).join(' | ')")


def to_row(pg):
    assert walk(pg, lambda p: screen(p) == "active" and "One-arm DB row" in p.evaluate("document.body.innerText"))


@pytest.mark.parametrize("width", [360, 320])
def test_item10_previous_best(buddy, browser, width):
    buddy.plan(plank_tue=True)
    for r in EARLIER:
        buddy.log(r)
    buddy.log(OTHER_PROFILE, "p3")
    ctx, pg = open_page(browser, buddy.url, width)
    try:
        pg.click("[data-a=selday][data-v=thu]")
        pg.wait_for_timeout(300)
        start(pg)
        assert walk(pg, lambda p: screen(p) == "active")
        m = meta(pg)
        assert "Best 8x" in m, m          # 8 from 14 Dec; the other profile's 15 does not count
        to_row(pg)
        m = meta(pg)
        assert "Best L10 · R9" in m, m
        fits = pg.evaluate("() => [...document.querySelectorAll('.meta span')].every(e => e.getBoundingClientRect().right <= innerWidth)")
        assert fits
    finally:
        ctx.close()
    ctx, pg = open_page(browser, buddy.url, width)
    try:
        pg.click("[data-a=selday][data-v=tue]")
        pg.wait_for_timeout(400)
        start(pg)
        assert walk(pg, lambda p: screen(p) == "active" and "Plank" in p.evaluate("document.body.innerText"))
        assert "Best 45 s" in meta(pg), meta(pg)
    finally:
        ctx.close()


def test_item10_no_history_and_relog(buddy, browser):
    # no history: nothing shown
    ctx, pg = open_page(browser, buddy.url)
    try:
        start(pg)
        assert walk(pg, lambda p: screen(p) == "active")
        assert "Best" not in meta(pg), meta(pg)
    finally:
        ctx.close()
    # re-log of today's saved session: that saved copy is not its own previous best
    for r in EARLIER:
        buddy.log(r)
    buddy.log(dict(HALE, id="20261221-upper_pull", session="upper_pull"))   # today, same id as the session about to be logged; row L10/R10
    ctx, pg = open_page(browser, buddy.url)
    try:
        pg.click("[data-a=selday][data-v=thu]")
        pg.wait_for_timeout(300)
        start(pg)
        assert walk(pg, lambda p: screen(p) == "active")
        assert "Best 8x" in meta(pg), meta(pg)
        to_row(pg)
        assert "Best L10 · R9" in meta(pg), meta(pg)
    finally:
        ctx.close()


def test_item10_current_session_sets_do_not_count(buddy, browser):
    buddy.log(session("2026-12-14", "upper_a", [{"ex": "pullup", "sets": [{"reps": 8, "completed": True}]}]))
    ctx, pg = open_page(browser, buddy.url)
    try:
        pg.click("[data-a=selday][data-v=thu]")
        pg.wait_for_timeout(300)
        start(pg)
        assert walk(pg, lambda p: screen(p) == "active")
        # log set 1 with 12 reps on the rest screen, then the next pull-up set still shows Best 8x
        pg.click("[data-a=done]")
        pg.wait_for_timeout(300)
        pg.click('[data-a=pick][data-v="12"]')
        pg.wait_for_timeout(200)
        pg.click("[data-a=next]")
        pg.wait_for_timeout(300)
        assert screen(pg) == "active"
        assert "Best 8x" in meta(pg), meta(pg)
    finally:
        ctx.close()
