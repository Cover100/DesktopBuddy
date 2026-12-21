"""Profiles instead of pairing (Cody 12:22) with the new-device PIN kept (Cody 12:30, 21 Dec 2026).

Covers: migration of the pre-profiles layout into p1 "Cody" (idempotent, safe when interrupted),
per-profile isolation, the key rule (every data and admin route rejects a request without a valid
X-Buddy-Key and accepts one with it), the PIN lockout, firmware source invariants, and in headless
Chrome: a new device sees the pairing screen before the "Who's training?" picker, a remembered
bd_key skips the PIN, a phone paired before the update opens Cody, and a deleted remembered
profile returns to the picker with the note.
"""
from __future__ import annotations

import json
import re
import sys
import threading
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "workout"))

from workout.mock_server import BuddyStore, MockBuddyServer  # noqa: E402
from tests.test_workout_api import _req  # noqa: E402

FW = REPO_ROOT / "xiao" / "buddy_workout"
KEY = "k" * 32
PIN = "482913"
AUTH = {"X-Buddy-Key": KEY}
SPA = REPO_ROOT / "workout" / "web" / "dist" / "index.html"

LEGACY_PLAN = {"version": "legacy-1", "days": {"mon": {"label": "Push"}}}
LEGACY_LOG = b'{"t":"session","id":"s1","date":"2026-11-02"}\n{"t":"session","id":"s2","date":"2026-12-01"}'


def _legacy(root: Path) -> None:
    (root / "log").mkdir(parents=True)
    (root / "plan.json").write_text(json.dumps(LEGACY_PLAN), encoding="utf-8")
    (root / "log" / "2026-11.ndjson").write_bytes(LEGACY_LOG)
    (root / "meta.json").write_text('{"schema_version":1}', encoding="utf-8")


def _serve(store: BuddyStore):
    srv = MockBuddyServer(("127.0.0.1", 0), store, index_html=SPA, pin=PIN, api_key=KEY)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


@pytest.fixture
def buddy(tmp_path: Path):
    srv, url = _serve(BuddyStore(tmp_path / "data"))
    try:
        yield srv, url
    finally:
        srv.shutdown()
        srv.server_close()


def _profiles(url, headers=AUTH):
    code, _, body = _req(url, "GET", "/api/profiles", headers=headers)
    assert code == 200, body
    return json.loads(body)


def _op(url, body, headers=AUTH):
    return _req(url, "POST", "/api/profiles", json.dumps(body).encode(), headers={**headers, "Content-Type": "application/json"})


# ---------------------------------------------------------------- migration
def test_migration_moves_legacy_data_into_cody(tmp_path):
    root = tmp_path / "data"
    _legacy(root)
    st = BuddyStore(root)
    doc = json.loads((root / "profiles.json").read_text())
    assert doc["profiles"] == [{"id": "p1", "name": "Cody", "color": 0, "origin": True}]
    assert json.loads((root / "p" / "p1" / "plan.json").read_text()) == LEGACY_PLAN
    assert (root / "p" / "p1" / "log" / "2026-11.ndjson").read_bytes() == LEGACY_LOG
    assert not (root / "plan.json").exists() and not (root / "log").exists()
    assert (root / "meta.json").exists()          # device-level, not moved
    assert st.profile_ids() == ["p1"]


def test_migration_is_idempotent_across_reboots(tmp_path):
    root = tmp_path / "data"
    _legacy(root)
    BuddyStore(root)
    first = (root / "profiles.json").read_bytes()
    (root / "p" / "p1" / "log" / "2026-12.ndjson").write_bytes(b'{"t":"session","id":"s3","date":"2026-12-05"}\n')
    for _ in range(3):
        BuddyStore(root)
    assert (root / "profiles.json").read_bytes() == first
    assert (root / "p" / "p1" / "log" / "2026-11.ndjson").read_bytes() == LEGACY_LOG
    assert (root / "p" / "p1" / "log" / "2026-12.ndjson").exists()
    assert json.loads((root / "p" / "p1" / "plan.json").read_text()) == LEGACY_PLAN


@pytest.mark.parametrize("stage", ["moved_plan", "moved_log", "stale_legacy_copy"])
def test_migration_interrupted_before_profiles_json_is_safe(tmp_path, stage):
    """Power cut mid-migration: profiles.json is written last, so the next boot finishes the move."""
    root = tmp_path / "data"
    _legacy(root)
    p1 = root / "p" / "p1"
    (p1 / "log").mkdir(parents=True)
    if stage in ("moved_plan", "moved_log", "stale_legacy_copy"):
        (root / "plan.json").replace(p1 / "plan.json")
    if stage == "moved_log":
        (root / "log" / "2026-11.ndjson").replace(p1 / "log" / "2026-11.ndjson")
        (root / "log").rmdir()
    if stage == "stale_legacy_copy":   # cut between copy and removal: destination already holds the data
        (p1 / "log" / "2026-11.ndjson").write_bytes(LEGACY_LOG)
    st = BuddyStore(root)
    assert st.profile_ids() == ["p1"]
    assert json.loads((p1 / "plan.json").read_text()) == LEGACY_PLAN
    assert (p1 / "log" / "2026-11.ndjson").read_bytes() == LEGACY_LOG
    assert not (root / "plan.json").exists() and not (root / "log").exists()


def test_fresh_device_starts_with_cody(tmp_path):
    st = BuddyStore(tmp_path / "data", seed_defaults=False)
    assert [p["name"] for p in st.profiles] == ["Cody"]
    assert (tmp_path / "data" / "p" / "p1" / "plan.json").read_text() == "{}"


# ---------------------------------------------------------------- isolation
def test_profiles_are_isolated_and_new_profile_starts_default(buddy):
    srv, url = buddy
    code, _, body = _op(url, {"op": "create", "name": "Sam", "color": 1})
    assert code == 201, body
    ids = [p["id"] for p in json.loads(body)["profiles"]]
    assert ids == ["p1", "p2"]
    sam = {**AUTH, "X-Buddy-Profile": "p2"}
    _, _, p1plan = _req(url, "GET", "/api/plan", headers=AUTH)
    _, _, p2plan = _req(url, "GET", "/api/plan", headers=sam)
    assert p2plan.strip() == b"{}" and p1plan.strip() != b"{}"      # new profile: built-in default plan, no history
    line = b'{"t":"session","id":"sam1","date":"2026-12-10"}'
    assert _req(url, "POST", "/api/log/2026-12", line, headers=sam)[0] == 200
    assert b"sam1" in _req(url, "GET", "/api/log/2026-12", headers=sam)[2]
    assert b"sam1" not in _req(url, "GET", "/api/log/2026-12", headers=AUTH)[2]
    assert json.loads(_req(url, "GET", "/api/log", headers=AUTH)[2]) == []
    newplan = json.dumps({"version": "sam", "days": {}}).encode()
    assert _req(url, "PUT", "/api/plan", newplan, headers=sam)[0] == 200
    assert _req(url, "GET", "/api/plan", headers=AUTH)[2] == p1plan
    # query form ?p= selects the same profile
    assert b"sam1" in _req(url, "GET", "/api/log/2026-12?p=p2", headers=AUTH)[2]


def test_deleted_or_unknown_profile_is_not_found_and_ids_are_not_reused(buddy):
    srv, url = buddy
    _op(url, {"op": "create", "name": "Sam"})
    assert _op(url, {"op": "delete", "id": "p2"})[0] == 200
    for path in ("/api/plan", "/api/log", "/api/log/2026-12"):
        code, _, body = _req(url, "GET", path, headers={**AUTH, "X-Buddy-Profile": "p2"})
        assert code == 404 and json.loads(body)["err"] == "profile_not_found", path
    assert _req(url, "GET", "/api/plan", headers={**AUTH, "X-Buddy-Profile": "p99"})[0] == 404
    code, _, body = _op(url, {"op": "create", "name": "Alex"})
    assert [p["id"] for p in json.loads(body)["profiles"]] == ["p1", "p3"]


def test_profile_limit_names_and_rename(buddy):
    srv, url = buddy
    for i in range(7):
        assert _op(url, {"op": "create", "name": f"P{i}"})[0] == 201
    assert _op(url, {"op": "create", "name": "Ninth"})[0] == 409          # max 8
    assert _op(url, {"op": "update", "id": "p1", "name": "Cody B"})[0] == 200
    assert _profiles(url)["profiles"][0]["name"] == "Cody B"
    assert _op(url, {"op": "update", "id": "p1", "name": ""})[0] == 400
    assert _op(url, {"op": "update", "id": "p1", "name": 'a"b'})[0] == 400


# ---------------------------------------------------------------- key rule (Cody 12:30)
DATA_ROUTES = [
    ("GET", "/api/status", None), ("POST", "/api/time", b'{"epoch":1797386400}'),
    ("GET", "/api/plan", None), ("PUT", "/api/plan", b'{"days":{}}'),
    ("GET", "/api/meta", None), ("PUT", "/api/meta", b'{"schema_version":1}'),
    ("GET", "/api/log", None), ("GET", "/api/log/2026-12", None),
    ("POST", "/api/log/2026-12", b'{"t":"session","id":"x","date":"2026-12-01"}'),
    ("PUT", "/api/log/2026-12", b'{"t":"session","id":"x","date":"2026-12-01"}'),   # import "Replace all" writes months
    ("DELETE", "/api/log?t=session&id=x", None),
    ("POST", "/api/react", b"{}"), ("GET", "/api/buddy", None), ("POST", "/api/buddy", b"{}"), ("PUT", "/api/buddy", b"{}"),
    ("GET", "/api/profiles", None),
    ("POST", "/api/profiles", b'{"op":"create","name":"Intruder"}'),
    ("POST", "/api/profiles", b'{"op":"delete","id":"p1"}'),                           # deleting a profile
    ("POST", "/api/ota/arm", b'{"size":1024,"sha256":"' + b"0" * 64 + b'"}'),         # firmware / OTA
    ("POST", "/api/ota", b"\xe9" + b"\0" * 64),
]


@pytest.mark.parametrize("method,path,body", DATA_ROUTES)
def test_data_and_admin_routes_reject_missing_or_wrong_key(buddy, method, path, body):
    srv, url = buddy
    before = _profiles(url)
    for headers in ({}, {"X-Buddy-Key": ""}, {"X-Buddy-Key": "wrong" * 6}, {"X-Buddy-Key": KEY[:-1]}):
        code, _, _ = _req(url, method, path, body, headers=headers)
        assert code == 401, (method, path, headers, code)
    assert _profiles(url) == before          # nothing created or deleted by the rejected calls


@pytest.mark.parametrize("method,path,body", DATA_ROUTES)
def test_data_and_admin_routes_accept_valid_key(buddy, method, path, body):
    srv, url = buddy
    code, _, resp = _req(url, method, path, body, headers=AUTH)
    assert code != 401, (method, path, code, resp)
    if (method, path) in (("GET", "/api/plan"), ("GET", "/api/profiles"), ("GET", "/api/log"), ("GET", "/api/status")):
        assert code == 200


def test_unpaired_device_cannot_learn_profile_ids(buddy):
    srv, url = buddy
    for path in ("/api/log/2026-12", "/api/plan"):
        assert _req(url, "PUT" if "log" in path else "GET", path, b"{}" if "log" in path else None,
                    headers={"X-Buddy-Profile": "p42"})[0] == 401


def test_pair_with_lcd_pin_gives_the_device_key(buddy):
    srv, url = buddy
    code, _, body = _req(url, "POST", "/api/pair", json.dumps({"pin": PIN}).encode())
    assert code == 200
    key = json.loads(body)["key"]
    assert _req(url, "GET", "/api/profiles", headers={"X-Buddy-Key": key})[0] == 200


def test_five_wrong_pins_lock_pairing_for_60s(buddy):
    srv, url = buddy
    codes = [_req(url, "POST", "/api/pair", json.dumps({"pin": "000000"}).encode())[0] for _ in range(4)]
    assert codes == [401] * 4
    code, hdrs, body = _req(url, "POST", "/api/pair", json.dumps({"pin": "000000"}).encode())
    assert code == 429
    # even the right PIN is refused while locked
    assert _req(url, "POST", "/api/pair", json.dumps({"pin": PIN}).encode())[0] == 429
    import time
    assert 0 < srv.pin_locked_until - time.monotonic() <= 60.5
    srv.pin_locked_until = 0.0                     # lock expired
    assert _req(url, "POST", "/api/pair", json.dumps({"pin": PIN}).encode())[0] == 200


# ---------------------------------------------------------------- firmware source invariants
def _routes():
    web = (FW / "buddy_web.h").read_text()
    start = web[web.index("static void startHttpServer()"):]
    return re.findall(r'\{"(/[^"]*)",\s*HTTP_(\w+),', start)


def test_firmware_route_table_keeps_pair_and_fits_limit():
    web = (FW / "buddy_web.h").read_text()
    routes = _routes()
    assert ("/api/pair", "POST") in routes
    assert ("/api/profiles", "GET") in routes and ("/api/profiles", "POST") in routes
    limit = int(re.search(r"cfg\.max_uri_handlers = (\d+);", web).group(1))
    assert len(routes) == 24 and len(routes) <= limit == 24


def test_firmware_every_data_and_admin_handler_requires_key():
    web = (FW / "buddy_web.h").read_text()
    ota = (FW / "buddy_ota.h").read_text()
    auth = web[web.index("static bool requireAuth("):]
    auth = auth[:auth.index("\n}\n")]
    assert "X-Buddy-Key" in auth
    for src, fn in ((web, "hPlanGet"), (web, "hPlanPut"), (web, "hLogList"), (web, "hLogMonthGet"),
                    (web, "hLogMonthPost"), (web, "hLogMonthPut"), (web, "hLogDelete"), (web, "hReactPost"),
                    (web, "hBuddyGet"), (web, "hBuddyPost"), (web, "hBuddyPut"), (web, "hProfilesGet"),
                    (web, "hProfilesPost"), (web, "hStatus"), (ota, "hOtaArm"), (ota, "hOtaUpload")):
        i = src.index(f" {fn}(httpd_req_t *req)")
        body = src[i:src.index("\n}\n", i)]
        assert "requireAuth(req)" in body, fn
        if "profSelect(req)" in body:
            assert body.index("requireAuth(req)") < body.index("profSelect(req)"), fn
    put = web[web.index("static esp_err_t putFileWithIfMatch("):]
    assert "requireAuth(req)" in put[:400]          # plan / meta / month PUT


def test_firmware_migration_writes_profiles_json_last_and_first_profile_is_cody():
    p = (FW / "buddy_profiles.h").read_text()
    assert '"Cody"' in p
    mig = p[p.index("static void profMigrate()"):]
    mig = mig[:mig.index("\n}\n")]
    assert mig.rindex("profSave()") > mig.index("/data/plan.json")
    boot = p[p.index("static void profBoot()"):]
    boot = boot[:boot.index("\n}\n")]
    assert boot.index("recoverDir(d);") < boot.index('f.print("{}")')


def test_firmware_lockout_and_pin_display_unchanged():
    import subprocess
    web = (FW / "buddy_web.h").read_text()
    ino = (FW / "buddy_workout.ino").read_text()
    base_web = subprocess.run(["git", "show", "origin/main:xiao/buddy_workout/buddy_web.h"], cwd=REPO_ROOT,
                              capture_output=True, text=True, check=True).stdout
    def fn(src, sig):
        i = src.index(sig)
        return src[i:src.index("\n}\n", i)]
    assert fn(web, "static bool requireAuth(") == fn(base_web, "static bool requireAuth(")
    # auto pairing PIN adds one line to hPair (signal loop() to clear the LCD overlay); everything else is unchanged
    strip = lambda f: f.replace("    g_pair_show_done = g_pair_show_done + 1;   // auto pairing PIN: loop() clears the overlay\n", "")
    # PR #22 is merged, so origin/main has the line too: strip it from both sides. Any other hPair change still fails.
    assert "g_pair_show_done = g_pair_show_done + 1;" in fn(web, "static esp_err_t hPair(")   # the line itself stays
    assert strip(fn(web, "static esp_err_t hPair(")) == strip(fn(base_web, "static esp_err_t hPair("))
    base_ino = subprocess.run(["git", "show", "origin/main:xiao/buddy_workout/buddy_workout.ino"], cwd=REPO_ROOT,
                              capture_output=True, text=True, check=True).stdout
    # the button handling (3 s hold shows the PIN) is untouched
    def block(src):
        i = src.index("Hold 3 s")
        return src[i:i + 200]
    assert block(ino) == block(base_ino)


# ---------------------------------------------------------------- browser flows (headless Chrome via Playwright)
try:
    from playwright.sync_api import sync_playwright as _spw
except ImportError:          # CI has no Playwright: the browser tests skip, the API tests still run
    _spw = None

SCREEN = "window.__BUDDY_TEST__.S.screen"
PROF = "window.__BUDDY_TEST__.api.prof"


@pytest.fixture
def browser():
    if _spw is None:
        pytest.skip("Playwright not installed")
    with _spw() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
        try:
            yield b
        finally:
            b.close()


def _device(browser, url, storage=None):
    """A separate browser context = a separate device/browser with its own localStorage."""
    ctx = browser.new_context(viewport={"width": 360, "height": 800})
    pg = ctx.new_page()
    pg.errors = []
    pg.on("pageerror", lambda e: pg.errors.append(str(e)))
    if storage:
        pg.add_init_script("".join(f"localStorage.setItem({json.dumps(k)},{json.dumps(v)});" for k, v in storage.items()))
    pg.goto(url + "/")
    pg.wait_for_timeout(1200)
    return pg


def _enter_pin(pg, pin=PIN):
    pg.fill("#pin", pin)
    pg.click("#pairgo")
    pg.wait_for_timeout(1200)


def test_ui_new_device_sees_pairing_before_picker_then_is_remembered(buddy, browser):
    srv, url = buddy
    pg = _device(browser, url)
    assert pg.evaluate(SCREEN) == "pair"
    assert "Pair with your Buddy" in pg.inner_text("body") and "training?" not in pg.inner_text("body")
    _enter_pin(pg, "000000")
    assert pg.evaluate(SCREEN) == "pair" and "Wrong PIN" in pg.inner_text("#pe")
    _enter_pin(pg)
    assert pg.evaluate(SCREEN) == "profiles" and "training?" in pg.inner_text("body")
    assert pg.evaluate("localStorage.getItem('bd_key')") == KEY
    pg.click("[data-a=pfpick][data-v=p1]")
    pg.wait_for_timeout(1200)
    assert pg.evaluate(PROF) == "p1"
    # remembered: reload skips the PIN and opens the last selected profile
    pg.reload()
    pg.wait_for_timeout(1200)
    assert pg.evaluate(SCREEN) != "pair" and pg.evaluate(PROF) == "p1"
    assert pg.errors == []


def test_ui_reload_after_pin_before_choosing_goes_to_picker_not_pin(buddy, browser):
    srv, url = buddy
    pg = _device(browser, url)
    _enter_pin(pg)
    assert pg.evaluate(SCREEN) == "profiles"
    pg.reload()
    pg.wait_for_timeout(1200)
    assert pg.evaluate(SCREEN) == "profiles"


def test_ui_remembered_key_skips_pin_and_opens_last_profile(buddy, browser):
    srv, url = buddy
    _op(url, {"op": "create", "name": "Sam"})
    pg = _device(browser, url, {"bd_key": KEY, "bd_profiles_seen": "1", "bd_profile": json.dumps({"id": "p2", "name": "Sam"})})
    assert pg.evaluate(SCREEN) != "pair"
    assert pg.evaluate(PROF) == "p2"
    assert pg.errors == []


def test_ui_phone_paired_before_update_skips_pin_and_opens_cody(buddy, browser):
    srv, url = buddy
    _op(url, {"op": "create", "name": "Sam"})
    pg = _device(browser, url, {"bd_key": KEY})      # old pairing stored only bd_key
    assert pg.evaluate(SCREEN) != "pair"
    assert pg.evaluate(PROF) == "p1"
    assert json.loads(pg.evaluate("localStorage.getItem('bd_profile')"))["name"] == "Cody"
    assert pg.errors == []


def test_ui_stale_key_returns_to_pairing(buddy, browser):
    srv, url = buddy
    pg = _device(browser, url, {"bd_key": "x" * 32, "bd_profiles_seen": "1"})
    pg.wait_for_timeout(800)
    assert pg.evaluate(SCREEN) == "pair"


def test_ui_deleted_remembered_profile_returns_to_picker_with_note(buddy, browser):
    srv, url = buddy
    _op(url, {"op": "create", "name": "Sam"})
    assert _op(url, {"op": "delete", "id": "p2"})[0] == 200
    pg = _device(browser, url, {"bd_key": KEY, "bd_profiles_seen": "1", "bd_profile": json.dumps({"id": "p2", "name": "Sam"})})
    assert pg.evaluate(SCREEN) == "profiles"
    assert "Sam" in pg.inner_text(".pfnote[role=alert]") and "deleted" in pg.inner_text(".pfnote[role=alert]")
    assert pg.evaluate(PROF) in (None, "")
    assert pg.errors == []


def test_ui_lockout_after_five_wrong_pins(buddy, browser):
    srv, url = buddy
    pg = _device(browser, url)
    for _ in range(5):
        _enter_pin(pg, "000000")
    assert pg.evaluate(SCREEN) == "pair"
    txt = pg.inner_text("body").lower()
    assert "lock" in txt or "wait" in txt or "too many" in txt, txt
    assert pg.is_disabled("#pin") and pg.is_disabled("#pairgo")   # correct PIN cannot be entered while locked
    import time
    assert srv.pin_locked_until > time.monotonic()
    assert pg.evaluate("localStorage.getItem('bd_key')") is None
