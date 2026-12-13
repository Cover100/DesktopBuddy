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
    assert (srv.store.root / "plan.json.bak").exists()

    # Boot recovery: delete stray .tmp, restore missing file from .bak
    stray = srv.store.root / "plan.json.tmp"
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

    # Write gate active -> 503 Retry-After: 6
    srv.set_listening(True)
    line1 = json.dumps({
        "t": "session", "id": "20261214-upper_a", "date": "2026-12-14",
        "session": "upper_a", "effort_rpe": 4,
        "ex": [{"ex": "pullup", "sets": [{"reps": 7, "completed": True}]}],
    }, separators=(",", ":")).encode()
    code, hdrs, _ = _req(url, "POST", "/api/log/2026-12", line1, headers=auth)
    assert code == 503
    assert hdrs.get("Retry-After") == "6"

    # Voice window ends -> retry succeeds
    srv.set_listening(False)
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

    # /api/react and /api/buddy both queue events
    for ep in ("/api/react", "/api/buddy"):
        code, _, body = _req(url, "POST", ep, json.dumps({"event": "workout_done"}).encode(), headers=auth)
        assert code == 200
        assert json.loads(body)["ok"] is True
    assert len(srv.react_events) == 2
