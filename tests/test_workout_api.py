"""API, auth, atomic storage, write-gate, and backup tests for Desktop Buddy Workout Tracker."""
from __future__ import annotations

import gzip
import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from workout.mock_server import (
    BuddyStore,
    MockBuddyServer,
    build_backup_bundle,
    flatten_sessions_to_csv,
    parse_ndjson_latest,
    validate_backup_bundle,
)


def _req(base_url: str, method: str, path: str, body: bytes | None = None, headers: dict[str, str] | None = None):
    hdrs = dict(headers or {})
    if body is not None:
        hdrs.setdefault("Content-Length", str(len(body)))
    req = urllib.request.Request(f"{base_url}{path}", data=body, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, dict(resp.headers.items()), resp.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers.items()), e.read()


@pytest.fixture
def buddy(tmp_path: Path):
    index = tmp_path / "index.html"
    index.write_text("<!doctype html><html><body>Buddy UI</body></html>", encoding="utf-8")
    store = BuddyStore(tmp_path / "data")
    srv = MockBuddyServer(("127.0.0.1", 0), store, index_html=index, pin="654321", api_key="test-secret-key-123")
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        yield srv, f"http://127.0.0.1:{port}"
    finally:
        srv.shutdown()
        srv.server_close()


def test_health_ping_and_gzip_root_with_etag(buddy):
    _, url = buddy
    for ep in ("/api/ping", "/api/health"):
        code, hdrs, body = _req(url, "GET", ep)
        assert code == 200
        assert json.loads(body)["ok"] is True
        assert "Access-Control-Allow-Origin" not in hdrs

    code, hdrs, body = _req(url, "GET", "/")
    assert code == 200
    assert hdrs.get("Content-Encoding") == "gzip"
    assert b"Buddy UI" in gzip.decompress(body)
    etag = hdrs["ETag"]

    code304, _, body304 = _req(url, "GET", "/", headers={"If-None-Match": etag})
    assert code304 == 304
    assert body304 == b""


def test_pin_pairing_lockout_and_auth_enforcement(buddy):
    _, url = buddy
    code, _, _ = _req(url, "GET", "/api/status")
    assert code == 401

    # 4 bad tries -> 401, 5th bad try -> 429 lockout
    for i in range(4):
        code, _, _ = _req(url, "POST", "/api/pair", json.dumps({"pin": "000000"}).encode())
        assert code == 401, f"attempt {i+1}"
    code, hdrs, _ = _req(url, "POST", "/api/pair", json.dumps({"pin": "000000"}).encode())
    assert code == 429
    assert int(hdrs.get("Retry-After", "0")) >= 1

    # Reset lockout timer in test and verify valid PIN
    srv, _ = buddy
    srv.pin_locked_until = 0.0
    code, _, body = _req(url, "POST", "/api/pair", json.dumps({"pin": "654321"}).encode())
    assert code == 200
    key = json.loads(body)["key"]
    assert key == "test-secret-key-123"

    code, _, body = _req(url, "GET", "/api/status", headers={"X-Buddy-Key": key})
    assert code == 200
    st = json.loads(body)
    assert st["tz"] == "AEST-10"
    assert st["fs"]["total"] == 6 * 1024 * 1024


def test_plan_and_meta_atomic_put_etag_and_boot_recovery(tmp_path: Path, buddy):
    srv, url = buddy
    auth = {"X-Buddy-Key": srv.api_key}

    code, hdrs, body = _req(url, "GET", "/api/plan", headers=auth)
    assert code == 200
    etag1 = hdrs["ETag"]
    plan = json.loads(body)
    plan["version"] = "2026-12-14-w2"

    # Wrong If-Match -> 412
    code, _, _ = _req(
        url, "PUT", "/api/plan",
        json.dumps(plan).encode(),
        headers={**auth, "If-Match": '"deadbeef"'},
    )
    assert code == 412

    # Matching If-Match -> 200 and .bak created
    code, hdrs2, _ = _req(
        url, "PUT", "/api/plan",
        json.dumps(plan).encode(),
        headers={**auth, "If-Match": etag1},
    )
    assert code == 200
    assert hdrs2["ETag"] != etag1
    assert (srv.store.root / "p" / "p1" / "plan.json.bak").exists()   # profiles: plan lives in the profile dir

    # Boot recovery: delete stray .tmp, restore missing file from .bak
    stray = srv.store.root / "p" / "p1" / "plan.json.tmp"
    stray.write_text("partial-write")
    srv.store.plan_path.unlink()
    srv.store.recover_at_boot()
    assert not stray.exists()
    assert srv.store.plan_path.exists()
    assert json.loads(srv.store.plan_path.read_text())["version"] == "2026-12-14-w1"

    # Oversized plan -> 413
    code, _, _ = _req(url, "PUT", "/api/plan", b"x" * (64 * 1024 + 1), headers=auth)
    assert code == 413


def test_ndjson_append_idempotency_tombstone_and_write_gate(buddy):
    srv, url = buddy
    auth = {"X-Buddy-Key": srv.api_key}

    # Write gate active (compacting) -> 503 busy, Retry-After: 3
    srv.compacting = True
    line1 = json.dumps({
        "t": "session", "id": "20261214-upper_a", "date": "2026-12-14",
        "session": "upper_a", "effort_rpe": 4,
        "ex": [{"ex": "pullup", "sets": [{"reps": 7, "completed": True}]}],
    }, separators=(",", ":")).encode()
    code, hdrs, _ = _req(url, "POST", "/api/log/2026-12", line1, headers=auth)
    assert code == 503
    assert hdrs.get("Retry-After") == "3"

    # Compaction ends -> retry succeeds
    srv.compacting = False
    code, _, _ = _req(url, "POST", "/api/log/2026-12", line1, headers=auth)
    assert code == 200

    # Idempotent retry / edit with same session_id -> later line wins on read
    line1_edit = json.dumps({
        "t": "session", "id": "20261214-upper_a", "date": "2026-12-14",
        "session": "upper_a", "effort_rpe": 5,
        "ex": [{"ex": "pullup", "sets": [{"reps": 8, "completed": True}]}],
    }, separators=(",", ":")).encode()
    code, _, _ = _req(url, "POST", "/api/log/2026-12", line1_edit, headers=auth)
    assert code == 200

    # Reject embedded newline & oversized line & DELETE
    code, _, _ = _req(url, "POST", "/api/log/2026-12", b'{"a":1}\n{"b":2}', headers=auth)
    assert code == 400
    code, _, _ = _req(url, "POST", "/api/log/2026-12", b"{" + b"a" * 9000 + b"}", headers=auth)
    assert code == 413
    code, _, _ = _req(url, "DELETE", "/api/log/2026-12", headers=auth)
    assert code == 405

    # Read month & verify last-write-wins + malformed line tolerance + tombstone
    code, _, months_body = _req(url, "GET", "/api/log", headers=auth)
    assert code == 200
    assert [m["m"] for m in json.loads(months_body)] == ["2026-12"]

    code, _, raw = _req(url, "GET", "/api/log/2026-12", headers=auth)
    assert code == 200
    records = parse_ndjson_latest(raw.decode() + "\n{truncated-bad-json\n")
    assert len(records) == 1
    assert records[0]["effort_rpe"] == 5
    assert records[0]["ex"][0]["sets"][0]["reps"] == 8

    # Tombstone hides record
    tomb = json.dumps({"t": "session", "id": "20261214-upper_a", "deleted": True}).encode()
    code, _, _ = _req(url, "POST", "/api/log/2026-12", tomb, headers=auth)
    assert code == 200
    _, _, raw2 = _req(url, "GET", "/api/log/2026-12", headers=auth)
    assert parse_ndjson_latest(raw2.decode()) == []


def test_backup_validate_csv_and_react_endpoints(buddy):
    srv, url = buddy
    auth = {"X-Buddy-Key": srv.api_key}

    sess = json.dumps({
        "t": "session", "id": "20261215-lower_a", "date": "2026-12-15",
        "session": "lower_a", "effort_rpe": 4,
        "ex": [{"ex": "db_goblet_squat", "sets": [{"reps": 10, "weight_kg": 20, "completed": True}]}],
    }).encode()
    code, _, _ = _req(url, "POST", "/api/log/2026-12", sess, headers=auth)
    assert code == 200

    bundle = build_backup_bundle(srv.store)
    assert validate_backup_bundle(bundle) == []
    assert "2026-12" in bundle["logs"]

    # Invalid backup schemas caught
    assert validate_backup_bundle({"schema": 99}) != []
    assert validate_backup_bundle({"schema": 1, "logs": {"bad-month": ""}}) != []

    # CSV export flattens properly
    csv_text = flatten_sessions_to_csv(list(bundle["logs"].values()))
    assert "date,session,exercise,set,reps,weight_kg,duration_sec,completed,rpe" in csv_text
    assert "2026-12-15,lower_a,db_goblet_squat,1,10,20,,true,4" in csv_text

    # /api/react still queues the end-of-workout reaction (Slice 4 moved HUD events to /api/buddy)
    code, _, body = _req(url, "POST", "/api/react", json.dumps({"event": "workout_done"}).encode(), headers=auth)
    assert code == 200
    assert json.loads(body)["ok"] is True
    assert len(srv.react_events) == 1


# ---------------- Slice 4: /api/buddy HUD events + settings ----------------
def _bj(url, method, obj, key="test-secret-key-123", raw=None):
    hdrs = {"Content-Type": "application/json"}
    if key:
        hdrs["X-Buddy-Key"] = key
    body = raw if raw is not None else (json.dumps(obj).encode() if obj is not None else None)
    return _req(url, method, "/api/buddy", body, headers=hdrs)


def test_buddy_events_auth_validation_and_ota_gate(buddy):
    srv, url = buddy
    # paired key required (same as other writes)
    assert _bj(url, "POST", {"event": "set_done"}, key=None)[0] == 401
    assert _bj(url, "POST", {"event": "set_done"}, key="wrong")[0] == 401
    assert _bj(url, "GET", None, key=None)[0] == 401
    assert _bj(url, "PUT", {"rest": False}, key=None)[0] == 401
    # valid events are queued
    good = [
        {"event": "rest_start", "s": 90, "next": "Pull-up"},
        {"event": "rest_end"},
        {"event": "set_done"},
        {"event": "pr"},
        {"event": "workout_start"},
        {"event": "nudge_dismiss"},
        {"event": "rest_start", "s": 60, "next": "Chest-supported DB row long name"},
    ]
    for ev in good:
        code, _, body = _bj(url, "POST", ev)
        assert code == 200, ev
        assert json.loads(body) == {"ok": True, "queued": True}
    assert [e["event"] for e in srv.buddy_events] == [e["event"] for e in good]
    assert srv.buddy_events[0] == {"event": "rest_start", "s": 90, "next": "Pull-up"}
    assert srv.buddy_events[-1]["next"] == "Chest-supported DB row long name"[:23] + "."   # 23 + "." like firmware
    assert len(srv.buddy_events[-1]["next"]) == 24
    # bad input -> 400, nothing queued
    n = len(srv.buddy_events)
    for bad in (
        {"event": "explode"}, {"event": "rest_start"}, {"event": "rest_start", "s": 0},
        {"event": "rest_start", "s": 901}, {"event": "rest_start", "s": "90"}, {"event": "rest_start", "s": 9.5},
        {"event": "rest_start", "s": True}, {"event": "rest_start", "s": 30, "next": 5}, {}, [],
    ):
        assert _bj(url, "POST", bad)[0] == 400, bad
    assert _bj(url, "POST", None, raw=b"not json")[0] == 400
    assert _bj(url, "POST", None, raw=b"x" * 200)[0] == 413
    assert len(srv.buddy_events) == n
    # OTA receiving -> 503 ota + Retry-After 30, nothing queued, settings writes blocked too
    srv.ota.phase = "receiving"
    code, hdrs, body = _bj(url, "POST", {"event": "set_done"})
    assert code == 503 and hdrs.get("Retry-After") == "30" and json.loads(body) == {"err": "ota"}
    assert _bj(url, "PUT", {"cheer": False})[0] == 503
    assert _bj(url, "GET", None)[0] == 200
    srv.ota.phase = "idle"
    # no voice gate any more; /api/buddy POST stays exempt from the compacting busy gate (N1)
    srv.compacting = True
    assert _bj(url, "POST", {"event": "set_done"})[0] == 200
    srv.compacting = False
    assert len(srv.buddy_events) == n + 1
    assert _bj(url, "POST", {"event": "set_done"})[0] == 200


def test_buddy_settings_get_put_and_quiet_today(buddy):
    srv, url = buddy
    code, _, body = _bj(url, "GET", None)
    assert code == 200
    assert json.loads(body) == {"rest": True, "cheer": True, "nudge": True, "quiet_today": False, "days": 127,
                                "day_names": [""] * 7}
    code, _, body = _bj(url, "PUT", {"cheer": False, "days": 62})
    assert code == 200
    j = json.loads(body)
    assert j["cheer"] is False and j["rest"] is True and j["days"] == 62
    code, _, body = _bj(url, "PUT", {"quiet_today": True})
    assert code == 200 and json.loads(body)["quiet_today"] is True
    # quiet_today is dated: on the next Brisbane day it reads false again
    srv.epoch_offset += 86400
    assert json.loads(_bj(url, "GET", None)[2])["quiet_today"] is False
    srv.epoch_offset -= 86400
    assert json.loads(_bj(url, "GET", None)[2])["quiet_today"] is True
    for bad in ({"nudge": "yes"}, {"days": 128}, {"days": -1}, {"other": 1}, {}):
        assert _bj(url, "PUT", bad)[0] == 400, bad
    assert json.loads(_bj(url, "GET", None)[2])["cheer"] is False   # unchanged after rejects


def test_buddy_settings_day_names(buddy):
    _, url = buddy
    names = ["Upper A", "Lower A", "Cardio A", "Upper Push", "Upper Pull", "Lower B", "Cardio B"]
    code, _, body = _bj(url, "PUT", {"day_names": names})
    assert code == 200 and json.loads(body)["day_names"] == names
    code, _, body = _bj(url, "PUT", {"day_names": ['A|B', "", 'x"y', "1234567890123456", "e", "f", "g"]})
    assert code == 200 and json.loads(body)["day_names"][:4] == ["A'B", "", "x'y", "1234567890123456"]
    for bad in (names[:6], names + ["x"], ["12345678901234567"] + names[1:], "Upper A", [1, 2, 3, 4, 5, 6, 7]):
        assert _bj(url, "PUT", {"day_names": bad})[0] == 400, bad
    assert json.loads(_bj(url, "GET", None)[2])["day_names"][0] == "A'B"


def test_buddy_day_names_bytes_cap_and_mapping(buddy):
    """Hale re-check: body cap, byte length, quotes, non-ASCII, Mon..Sun order (mirrors hudParseDayNames)."""
    _, url = buddy
    code, _, body = _bj(url, "PUT", {"day_names": ["Café", "é" * 8, 'q"q', "back\\s", "pipe|", "Sat name", "Sun name"]})
    assert code == 200
    dn = json.loads(body)["day_names"]
    assert dn == ["Caf??", "?" * 16, "q'q", "back's", "pipe'", "Sat name", "Sun name"]   # index 0 = Monday
    assert _bj(url, "PUT", {"day_names": ["é" * 9] + [""] * 6})[0] == 400                 # 18 UTF-8 bytes
    big = json.dumps({"day_names": ["a"] * 7, "pad": "x" * 600}).encode()
    assert _bj(url, "PUT", None, raw=big)[0] == 413                                       # PUT body cap 512


def test_csv_mirror_appends_slice5_columns():
    """Sage M5: reps_l,reps_r,level,clean appended at the END; old columns unchanged."""
    nd = "\n".join(json.dumps(x) for x in [
        {"t": "session", "id": "a", "date": "2026-12-15", "session": "lower_a", "effort_rpe": 3,
         "ex": [{"ex": "db_bulgarian_split_squat", "sets": [{"reps": 9, "reps_l": 10, "reps_r": 9, "weight_kg": 10, "completed": True}]},
                {"ex": "ab_roller", "sets": [{"reps": 8, "level": 1, "clean": False}]},
                {"ex": "pullup", "sets": [{"reps": 6}]}]},
        {"t": "milestone", "id": "ab_roller-20261215-L0", "date": "2026-12-15", "ex": "ab_roller", "level": 0, "src": "start"}])
    rows = flatten_sessions_to_csv([nd]).strip().splitlines()
    assert rows[0] == "date,session,exercise,set,reps,weight_kg,duration_sec,completed,rpe,reps_l,reps_r,level,clean"
    assert rows[1] == "2026-12-15,lower_a,db_bulgarian_split_squat,1,9,10,,true,3,10,9,,"
    assert rows[2] == "2026-12-15,lower_a,ab_roller,1,8,,,true,3,,,1,false"
    assert rows[3] == "2026-12-15,lower_a,pullup,1,6,,,true,3,,,,"
    assert len(rows) == 4   # milestone lines are not sessions
