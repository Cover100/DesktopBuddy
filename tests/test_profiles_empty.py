"""B1 (Hale QA on PR #21): deleting the last profile must not bring "Cody" back on reboot.

A readable profiles.json with an empty list is already migrated. After deleting every profile and
restarting, the list stays empty, the picker ("Who's training?" + Add profile) is shown, a browser
that remembered the deleted profile sees the deleted note, and a new profile gets a fresh id.
Missing or corrupt profiles.json still migrates/recovers as before.
"""
from __future__ import annotations

import json
import sys
import threading
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "workout"))

from workout.mock_server import BuddyStore, MockBuddyServer  # noqa: E402
from tests.test_workout_api import _req  # noqa: E402
from tests.test_profiles import AUTH, KEY, SPA, _device, _op, _profiles  # noqa: E402

try:
    from playwright.sync_api import sync_playwright as _spw
except ImportError:
    _spw = None

SCREEN = "window.__BUDDY_TEST__.S.screen"


def _start(root: Path):
    srv = MockBuddyServer(("127.0.0.1", 0), BuddyStore(root), index_html=SPA, pin="482913", api_key=KEY)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def _stop(srv):
    srv.shutdown()
    srv.server_close()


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


@pytest.mark.parametrize("scenario", ["only_cody", "cody_and_sam"])
def test_deleting_every_profile_stays_deleted_across_restart(tmp_path, browser, scenario):
    root = tmp_path / "data"
    srv, url = _start(root)
    try:
        if scenario == "only_cody":
            remembered = {"id": "p1", "name": "Cody"}
            assert _op(url, {"op": "delete", "id": "p1"})[0] == 200
            next_expected = "p2"
        else:
            code, _, body = _op(url, {"op": "create", "name": "Sam"})
            assert code == 201, body
            remembered = {"id": "p1", "name": "Cody"}
            assert _op(url, {"op": "delete", "id": "p2"})[0] == 200
            assert _op(url, {"op": "delete", "id": "p1"})[0] == 200
            next_expected = "p3"
        assert _profiles(url)["profiles"] == []
    finally:
        _stop(srv)

    # restart: nothing comes back
    srv, url = _start(root)
    try:
        assert _profiles(url)["profiles"] == []
        saved = json.loads((root / "profiles.json").read_text())
        assert saved["profiles"] == []
        for pid in ("p1", "p2"):
            code, _, body = _req(url, "GET", "/api/plan", headers={**AUTH, "X-Buddy-Profile": pid})
            assert code == 404 and b"profile_not_found" in body, (pid, code, body)
        # untagged (pre-profiles) request maps to p1: p1 is gone, so 404, never another profile
        assert _req(url, "GET", "/api/plan", headers=AUTH)[0] == 404
        # admin still needs the key
        assert _req(url, "GET", "/api/profiles")[0] == 401
        assert _req(url, "POST", "/api/ota/arm", b"{}", headers={"Content-Type": "application/json"})[0] == 401

        # paired browser with nothing remembered: picker with Add profile, no PIN
        pg = _device(browser, url, {"bd_key": KEY, "bd_profiles_seen": "1"})
        assert pg.evaluate(SCREEN) == "profiles"
        assert "training" in pg.inner_text("h1")
        assert pg.locator("[data-a=pfnew]").count() >= 1
        assert pg.locator("[data-a=pfpick]").count() == 0
        # browser that remembered the deleted profile: picker + deleted note
        pg2 = _device(browser, url, {"bd_key": KEY, "bd_profiles_seen": "1", "bd_profile": json.dumps(remembered)})
        assert pg2.evaluate(SCREEN) == "profiles"
        note = pg2.inner_text(".pfnote[role=alert]")
        assert remembered["name"] in note and "deleted" in note
        # phone paired before the update (only bd_key) also lands on the picker, not a recreated Cody
        pg3 = _device(browser, url, {"bd_key": KEY})
        assert pg3.evaluate(SCREEN) == "profiles"
        # create from the empty picker, no PIN
        pg.click("[data-a=pfnew]")
        pg.wait_for_timeout(400)
        pg.fill("#pfn", "Alex")
        pg.click("#pfgo")
        pg.wait_for_timeout(1500)
        assert pg.evaluate(SCREEN) != "pair"
        ids = [p["id"] for p in _profiles(url)["profiles"]]
        assert ids == [next_expected], ids
        assert pg.evaluate("window.__BUDDY_TEST__.api.prof") == next_expected
        for p in (pg, pg2, pg3):
            assert p.errors == []
    finally:
        _stop(srv)

    # and the new profile survives another restart, still without Cody
    srv, url = _start(root)
    try:
        assert [p["id"] for p in _profiles(url)["profiles"]] == [next_expected]
    finally:
        _stop(srv)


def test_empty_list_without_next_counter_does_not_reuse_leftover_ids(tmp_path):
    root = tmp_path / "data"
    BuddyStore(root)
    (root / "profiles.json").write_text('{"v":1,"profiles":[]}')
    (root / "p" / "p4" / "log").mkdir(parents=True)   # leftover dir from an earlier profile
    st = BuddyStore(root)
    assert st.profiles == []
    assert st.profile_create("New", 0) == "p5"


@pytest.mark.parametrize("content", [None, "{not json", '{"v":1}', '{"v":1,"profiles":[{"id":"??"}]}'])
def test_missing_or_corrupt_profiles_json_still_migrates(tmp_path, content):
    root = tmp_path / "data"
    BuddyStore(root)
    if content is None:
        (root / "profiles.json").unlink()
    else:
        (root / "profiles.json").write_text(content)
    st = BuddyStore(root)
    assert [(p["id"], p["name"]) for p in st.profiles] == [("p1", "Cody")]
