"""History delete (Reports -> History long-press) + removal of the old 13 Dec seed (Cody, feat/history-delete).

Covers: the C core (host, ASan/UBSan), DELETE /api/log on the mock (auth, 404, every entry removed, neighbours
byte-intact, cross-month, compaction busy/ordering, lock, restore after delete), the boot seed cleanup (mixed
fixture, real lines byte-identical, idempotent), firmware static contracts, and a headless-Chrome E2E for the
long-press UI, the baseline/PR/target recompute and restore.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
FW = REPO_ROOT / "xiao" / "buddy_workout"
HOST = REPO_ROOT / "tests" / "host"

import sys
sys.path.insert(0, str(REPO_ROOT / "workout"))
from mock_server import BuddyStore, MockBuddyServer, build_backup_bundle, validate_backup_bundle  # noqa: E402

KEY = "k" * 32
AUTH = {"X-Buddy-Key": KEY}


def _j(o) -> bytes:
    return json.dumps(o, separators=(",", ":")).encode()


# The old seed exactly as data.js seed() built it (what a restored backup could have put on the device)
SEED_SESSION = _j({"t": "session", "id": "20261213-baseline", "date": "2026-12-13", "day": "sun", "session": "baseline", "src": "baseline",
                   "ex": [{"ex": "pullup", "sets": [{"reps": 7, "completed": True}, {"reps": 6, "completed": True}, {"reps": 6, "completed": True}]},
                          {"ex": "dip_parallel", "sets": [{"reps": 10, "completed": True}, {"reps": 8, "completed": True}, {"reps": 7, "completed": True}]},
                          {"ex": "pushup_deficit", "sets": [{"reps": 10, "completed": True}, {"reps": 8, "completed": True}, {"reps": 8, "completed": True}]},
                          {"ex": "body_row", "sets": [{"reps": 5, "completed": True}, {"reps": 5, "completed": True}, {"reps": 5, "completed": True}]}]})
SEED_BODY = _j({"t": "body", "id": "20261213-body", "date": "2026-12-13", "weight_kg": 71.7, "body_fat_pct": 18.3, "subcutaneous_fat_kg": 11.8,
                "lean_mass_kg": 58.6, "visceral_fat": 5.0, "src": "baseline"})


def real_session(ymd: str, pull, dip, inc_kg=15, row=(10, 9), notes=""):
    """A strength session in CURRENT main's sessionLine() format (no "src"; id YYYYMMDD-<plan session>)."""
    d = f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:]}"
    return _j({"t": "session", "id": f"{ymd}-upper_a", "date": d, "day": "mon", "session": "upper_a", "started_at": d + "T17:02:10+10:00",
               "duration_min": 41, "effort_rpe": 7, "energy": None, "notes": notes,
               "warmup": {"status": "done", "items": ["wu_arm_circles_passthru", "wu_wgs", "wu_leg_swings"]},
               "cooldown": {"status": "partial", "items": ["cd_deadhang"]},
               "ex": [{"ex": "pullup", "sets": [{"reps": r, "completed": True} for r in pull]},
                      {"ex": "dip_parallel", "sets": [{"reps": r, "completed": True} for r in dip]},
                      {"ex": "db_incline_press", "sets": [{"reps": 10, "weight_kg": inc_kg, "completed": True}]},
                      {"ex": "db_row_1arm", "sets": [{"reps_r": row[0], "reps_l": row[1], "weight_kg": 20, "completed": True}]}],
               "week_start": d})


REAL14 = real_session("20261214", [10, 9, 9], [9, 8, 8], notes='first day "src":"baseline" in notes only')
REAL21 = real_session("20261221", [8, 8, 7], [9, 9, 8])
REAL28 = real_session("20261228", [7, 7, 6], [8, 8, 8])
LINKED14 = _j({"t": "cardio", "id": "20261214-upper_a", "date": "2026-12-14", "session": "upper_a", "mode": "zone2_walk",
               "duration_min": 15, "speed_kmh": 5.5, "incline_pct": 6})          # attached to the 14 Dec workout (same id)
SAME_DAY_CARDIO = _j({"t": "cardio", "id": "20261214-cardio_a", "date": "2026-12-14", "session": "cardio_a", "mode": "intervals",
                      "duration_min": 25, "speed_kmh": 8, "incline_pct": 1})   # standalone, same day
CARDIO16 = _j({"t": "cardio", "id": "20261216-cardio_a", "date": "2026-12-16", "session": "cardio_a", "mode": "zone2_walk",
               "duration_min": 30, "speed_kmh": 5.5, "incline_pct": 8})
BODY13_REAL = _j({"t": "body", "id": "20261213-body", "date": "2026-12-13", "weight_kg": 72.4})   # same id/date as the seed, no marker


def _gcc() -> str:
    gcc = shutil.which("gcc")
    if not gcc:
        pytest.skip("gcc not available")
    return gcc


# ---------------- C core (host) ----------------

@pytest.mark.parametrize("san", [False, True], ids=["O1", "asan-ubsan"])
def test_logdel_core_host(tmp_path: Path, san: bool):
    exe = tmp_path / "ldt"
    cmd = [_gcc(), "-std=c99", "-Wall", "-Wextra", "-Werror", "-O1", "-pthread", "-o", str(exe), str(HOST / "logdel_test.c")]
    if san:
        cmd[1:1] = ["-fsanitize=address,undefined", "-fno-sanitize-recover=all"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if san and r.returncode != 0 and "sanitize" in r.stderr:
        pytest.skip("sanitizers unavailable")
    assert r.returncode == 0, r.stderr
    res = subprocess.run([str(exe)], capture_output=True, text=True, timeout=60)
    assert res.returncode == 0, res.stdout + res.stderr
    assert "all checks passed" in res.stdout


# ---------------- mock API ----------------

def _req(base: str, method: str, path: str, body: bytes | None = None, headers: dict | None = None):
    h = dict(headers or {})
    if body is not None:
        h.setdefault("Content-Length", str(len(body)))
    rq = urllib.request.Request(base + path, data=body, headers=h, method=method)
    try:
        with urllib.request.urlopen(rq, timeout=10) as r:
            return r.status, dict(r.headers.items()), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers.items()), e.read()


@pytest.fixture
def srv(tmp_path: Path):
    store = BuddyStore(tmp_path / "data")
    s = MockBuddyServer(("127.0.0.1", 0), store, pin="482913", api_key=KEY)
    th = threading.Thread(target=s.serve_forever, daemon=True)
    th.start()
    try:
        yield s, f"http://127.0.0.1:{s.server_address[1]}"
    finally:
        s.shutdown()
        s.server_close()


def _put_month(store: BuddyStore, month: str, lines: list[bytes], final_nl: bool = True) -> bytes:
    data = b"\n".join(lines) + (b"\n" if final_nl else b"")
    store.write_whole(store.month_path(month), data)
    return data


def test_delete_requires_paired_key_like_ota(srv):
    s, url = srv
    before = _put_month(s.store, "2026-12", [REAL14, REAL21])
    for hdr in ({}, {"X-Buddy-Key": "wrong" * 6}, {"X-Buddy-Key": ""}):
        code, _, body = _req(url, "DELETE", "/api/log?t=session&id=20261214-upper_a", headers=hdr)
        assert code == 401 and json.loads(body)["err"] == "unauthorized"
    assert s.store.month_path("2026-12").read_bytes() == before
    # the OTA arm route rejects the same missing key the same way
    assert _req(url, "POST", "/api/ota/arm", b"{}", {"Content-Type": "application/json"})[0] == 401


def test_delete_bad_args_unknown_id_and_months_not_deletable(srv):
    s, url = srv
    before = _put_month(s.store, "2026-12", [REAL14])
    # N5b: ids with "." or "/" (path-like) are rejected with 400, as are other characters outside [A-Za-z0-9_-]
    for q in ("", "?t=session", "?id=20261214-upper_a", "?t=body&id=20261213-body", "?t=session&id=a%20b", "?t=milestone&id=x",
              "?t=session&id=a.b", "?t=session&id=a/b", "?t=session&id=..%2Fx", "?t=session&id=%2e%2e", "?t=cardio&id=../../etc"):
        code, _, body = _req(url, "DELETE", "/api/log" + q, headers=AUTH)
        assert code == 400, (q, code)
        assert _req(url, "DELETE", "/api/log" + q, headers=AUTH)[0] == 400, q
    code, _, body = _req(url, "DELETE", "/api/log?t=session&id=20261215-upper_a", headers=AUTH)
    assert code == 404 and json.loads(body)["err"] == "not_found"
    assert _req(url, "DELETE", "/api/log?t=cardio&id=20261214-upper_a", headers=AUTH)[0] == 404   # same id, other type
    assert _req(url, "DELETE", "/api/log/2026-12", headers=AUTH)[0] == 405                          # whole months: still no
    assert s.store.month_path("2026-12").read_bytes() == before


def test_delete_removes_every_entry_and_keeps_neighbours_byte_intact(srv):
    s, url = srv
    edit = _j({"t": "session", "id": "20261214-upper_a", "date": "2026-12-14", "effort_rpe": 9, "notes": "re-saved"})
    tomb = _j({"id": "20261214-upper_a", "t": "session", "deleted": True})
    attached = _j({"t": "cardio", "id": "20261214-upper_a", "date": "2026-12-14", "session": "upper_a", "mode": "zone2_walk", "duration_min": 20})
    crlf = REAL21 + b"\r"
    keep = [CARDIO16, crlf, b"", b"not json {", BODY13_REAL]
    _put_month(s.store, "2026-12", [REAL14, keep[0], edit, attached, keep[1], tomb, keep[2], keep[3], keep[4]], final_nl=False)
    nov = _put_month(s.store, "2026-11", [real_session("20261102", [5], [5])])
    code, _, body = _req(url, "DELETE", "/api/log?t=session&id=20261214-upper_a", headers=AUTH)
    # the attached cardio (same id) goes with the workout
    assert code == 200 and json.loads(body) == {"ok": True, "removed": 4, "months": 1, "cardio": 1}
    # sets, per-side L/R, RPE/notes all live in the session line; its re-save and tombstone go too
    assert s.store.month_path("2026-12").read_bytes() == b"".join(k + b"\n" for k in keep)
    assert s.store.month_path("2026-11").read_bytes() == nov
    assert not list(s.store.log_dir.glob("*.tmp"))
    assert _req(url, "DELETE", "/api/log?t=session&id=20261214-upper_a", headers=AUTH)[0] == 404   # gone everywhere
    # the cardio entry of a day is its own History row
    code, _, body = _req(url, "DELETE", "/api/log?t=cardio&id=20261216-cardio_a", headers=AUTH)
    assert code == 200 and json.loads(body)["removed"] == 1
    assert CARDIO16 not in s.store.month_path("2026-12").read_bytes()


def test_cross_month_session_is_removed_from_every_file(srv):
    s, url = srv
    # started 23:40 on 31 Dec, saved after midnight: id from the start day, date/month from the save time
    nye = _j({"t": "session", "id": "20261231-upper_push", "date": "2027-01-01", "day": "thu", "session": "upper_push",
              "ex": [{"ex": "db_bench_flat", "sets": [{"reps": 10, "weight_kg": 20, "completed": True}]}]})
    nye_dup = _j({"t": "session", "id": "20261231-upper_push", "date": "2026-12-31", "day": "thu", "session": "upper_push", "ex": []})
    dec = [REAL28, nye_dup, CARDIO16]
    jan = [nye, real_session("20270104", [9], [9])]
    _put_month(s.store, "2026-12", dec)
    _put_month(s.store, "2027-01", jan)
    code, _, body = _req(url, "DELETE", "/api/log?t=session&id=20261231-upper_push", headers=AUTH)
    assert code == 200 and json.loads(body) == {"ok": True, "removed": 2, "months": 2, "cardio": 0}
    assert s.store.month_path("2026-12").read_bytes() == REAL28 + b"\n" + CARDIO16 + b"\n"
    assert s.store.month_path("2027-01").read_bytes() == jan[1] + b"\n"


def test_delete_vs_compaction_busy_ordering_and_lock(srv):
    s, url = srv
    _put_month(s.store, "2026-11", [real_session("20261102", [5], [5]), real_session("20261109", [6], [6]),
                                    real_session("20261102", [5, 5], [5])])   # duplicate key: compaction has work
    # 1) compaction running -> the delete gets 503 busy (the SPA queue retries after Retry-After)
    t = threading.Thread(target=s.compact_month, args=("2026-11", 0.6))
    t.start()
    time.sleep(0.15)
    code, hdr, body = _req(url, "DELETE", "/api/log?t=session&id=20261109-upper_a", headers=AUTH)
    assert code == 503 and hdr.get("Retry-After") == "3" and json.loads(body)["err"] == "busy"
    t.join()
    # 2) compaction done -> the delete runs on the compacted file
    assert _req(url, "DELETE", "/api/log?t=session&id=20261109-upper_a", headers=AUTH)[0] == 200
    after = s.store.month_path("2026-11").read_bytes()
    assert b"20261109" not in after and after.count(b"\n") == 1
    # 3) a delete changes the size, so the month is eligible for compaction again and compacts normally
    assert s.store.compaction_eligible("2026-11")
    assert s.store.compact_month("2026-11")[0] in ("noop", "rewrite")
    # 4) the delete takes the same store lock as append / PUT / compaction: it waits while the lock is held
    _put_month(s.store, "2026-12", [REAL14, REAL21])
    done = {}
    with s.store._lock:
        th = threading.Thread(target=lambda: done.setdefault("r", _req(url, "DELETE", "/api/log?t=session&id=20261214-upper_a", headers=AUTH)))
        th.start()
        time.sleep(0.4)
        assert "r" not in done          # blocked on the lock
        assert REAL14 in s.store.month_path("2026-12").read_bytes()
    th.join(5)
    assert done["r"][0] == 200 and s.store.month_path("2026-12").read_bytes() == REAL21 + b"\n"


def test_listening_gates_the_delete_too(srv):
    s, url = srv
    _put_month(s.store, "2026-12", [REAL14])
    s.set_listening(True)
    code, hdr, _ = _req(url, "DELETE", "/api/log?t=session&id=20261214-upper_a", headers=AUTH)
    assert code == 503 and hdr.get("Retry-After") == "6"
    s.set_listening(False)
    assert REAL14 in s.store.month_path("2026-12").read_bytes()


def test_backup_restore_still_works_after_delete(srv):
    s, url = srv
    _put_month(s.store, "2026-12", [REAL14, CARDIO16, REAL21])
    old_backup = build_backup_bundle(s.store)
    assert _req(url, "DELETE", "/api/log?t=session&id=20261214-upper_a", headers=AUTH)[0] == 200
    after = build_backup_bundle(s.store)
    assert validate_backup_bundle(after) == [] and "20261214-upper_a" not in after["logs"]["2026-12"]
    # restore (the SPA PUTs each month) brings the deleted workout back, byte-for-byte
    body = old_backup["logs"]["2026-12"].encode()
    assert _req(url, "PUT", "/api/log/2026-12", body, {**AUTH, "Content-Type": "application/x-ndjson"})[0] == 200
    assert s.store.month_path("2026-12").read_bytes() == REAL14 + b"\n" + CARDIO16 + b"\n" + REAL21 + b"\n"
    code, _, got = _req(url, "GET", "/api/log/2026-12", headers=AUTH)
    assert code == 200 and got == s.store.month_path("2026-12").read_bytes()
    assert _req(url, "DELETE", "/api/log?t=session&id=20261214-upper_a", headers=AUTH)[0] == 200   # and can be deleted again


def _cardio(cid: str, date: str, session: str, minutes: int = 20) -> bytes:
    return _j({"t": "cardio", "id": cid, "date": date, "session": session, "mode": "zone2_walk",
               "duration_min": minutes, "speed_kmh": 5.5, "incline_pct": 8})


def test_linked_cardio_is_removed_with_the_session_standalone_cardio_survives(srv):
    s, url = srv
    linked = _cardio("20261214-upper_a", "2026-12-14", "upper_a", 15)          # logged for Monday's own session
    other_day = _cardio("20261214-upper_ax", "2026-12-14", "upper_a", 20)      # "x": logged on Monday for another weekday
    cardio_day = _cardio("20261216-cardio_a", "2026-12-16", "cardio_a", 30)    # standalone cardio workout
    same_day_standalone = _cardio("20261214-cardio_a", "2026-12-14", "cardio_a", 25)
    _put_month(s.store, "2026-12", [REAL14, linked, other_day, same_day_standalone, cardio_day, REAL21])
    code, _, body = _req(url, "DELETE", "/api/log?t=session&id=20261214-upper_a", headers=AUTH)
    assert code == 200 and json.loads(body) == {"ok": True, "removed": 2, "months": 1, "cardio": 1}
    assert s.store.month_path("2026-12").read_bytes() == other_day + b"\n" + same_day_standalone + b"\n" + cardio_day + b"\n" + REAL21 + b"\n"
    # standalone cardio is still deletable on its own, and that never touches a session
    code, _, body = _req(url, "DELETE", "/api/log?t=cardio&id=20261214-cardio_a", headers=AUTH)
    assert code == 200 and json.loads(body)["cardio"] == 0
    assert s.store.month_path("2026-12").read_bytes() == other_day + b"\n" + cardio_day + b"\n" + REAL21 + b"\n"


def test_attached_cardio_in_another_month_and_orphan_cardio_is_404(srv):
    s, url = srv
    # cardio logged 31 Dec for the session, the session saved after midnight on 1 Jan
    linked_dec = _cardio("20261231-upper_push", "2026-12-31", "upper_push")
    nye = _j({"t": "session", "id": "20261231-upper_push", "date": "2027-01-01", "day": "thu", "session": "upper_push",
              "ex": [{"ex": "db_bench_flat", "sets": [{"reps": 10, "weight_kg": 20, "completed": True}]}]})
    _put_month(s.store, "2026-12", [REAL28, linked_dec, CARDIO16])
    _put_month(s.store, "2027-01", [nye, real_session("20270104", [9], [9])])
    code, _, body = _req(url, "DELETE", "/api/log?t=session&id=20261231-upper_push", headers=AUTH)
    assert code == 200 and json.loads(body) == {"ok": True, "removed": 2, "months": 2, "cardio": 1}
    assert s.store.month_path("2026-12").read_bytes() == REAL28 + b"\n" + CARDIO16 + b"\n"
    assert s.store.month_path("2027-01").read_bytes() == real_session("20270104", [9], [9]) + b"\n"
    # no session with that id -> 404, and cardio carrying that id is left alone
    orphan = _cardio("20270105-lower_a", "2027-01-05", "lower_a")
    before = _put_month(s.store, "2027-01", [orphan, real_session("20270104", [9], [9])])
    assert _req(url, "DELETE", "/api/log?t=session&id=20270105-lower_a", headers=AUTH)[0] == 404
    assert s.store.month_path("2027-01").read_bytes() == before


# ---------------- Part A: boot seed cleanup ----------------

def test_boot_seed_cleanup_mixed_fixture_real_lines_byte_identical(tmp_path: Path):
    root = tmp_path / "data"
    store = BuddyStore(root)
    nested = _j({"t": "session", "id": "20261222-upper_a", "date": "2026-12-22", "ex": [{"ex": "pullup", "sets": [{"src": "baseline", "reps": 3}]}]})
    dec = [SEED_SESSION, REAL14, SEED_BODY + b"\r", CARDIO16, BODY13_REAL, b"", REAL21, nested]
    _put_month(store, "2026-12", dec, final_nl=False)
    nov = _put_month(store, "2026-11", [real_session("20261102", [5], [5])])
    real = [ln for ln in dec if ln not in (SEED_SESSION, SEED_BODY + b"\r")]
    # reboot: storeInit -> storeDropSeedLines()
    store2 = BuddyStore(root)
    assert store2.seed_cleanup == (2, 1)
    got = store2.month_path("2026-12").read_bytes()
    assert got == b"".join(ln + b"\n" for ln in real)      # every real line byte-for-byte, same order
    assert b"20261213-baseline" not in got and b"71.7" not in got
    assert store2.month_path("2026-11").read_bytes() == nov
    # idempotent: a second reboot rewrites nothing (same inode, same mtime)
    st = store2.month_path("2026-12").stat()
    store3 = BuddyStore(root)
    st2 = store3.month_path("2026-12").stat()
    assert store3.seed_cleanup == (0, 0) and (st.st_ino, st.st_mtime_ns) == (st2.st_ino, st2.st_mtime_ns)


# ---------------- firmware static contracts ----------------

def _body(src: str, name: str) -> str:
    start = src.index(name)
    i = src.index("{", start)
    depth = 0
    for j in range(i, len(src)):
        depth += src[j] == "{"
        depth -= src[j] == "}"
        if depth == 0:
            return src[i:j + 1]
    raise AssertionError(name)


def test_firmware_delete_route_auth_gate_lock_and_commit():
    web = (FW / "buddy_web.h").read_text()
    ota = (FW / "buddy_ota.h").read_text()
    store = (FW / "buddy_store.h").read_text()
    ino = (FW / "buddy_workout.ino").read_text()
    core = (FW / "buddy_compact_core.h").read_text()
    h = _body(web, "static esp_err_t hLogDelete(")
    # auth exactly as the OTA arm handler (requireAuth first), then the shared write gate, then the lock
    assert _body(ota, "static esp_err_t hOtaArm(").lstrip("{ \n").startswith("if (!requireAuth(req)) return ESP_OK;")
    assert h.lstrip("{ \n").startswith("if (!requireAuth(req)) return ESP_OK;")
    assert h.index("requireAuth(req)") < h.index("checkWriteGate(req)") < h.index("cmpDeleteArgsOk(")
    take = h.index("xSemaphoreTake(g_fs_mutex, portMAX_DELAY);")
    assert take < h.index("storeDeleteWorkout(id, &primary") < h.index("xSemaphoreGive(g_fs_mutex);")
    assert take < h.index("storeFilterAllMonths(cmpDropKey") < h.index("xSemaphoreGive(g_fs_mutex);")
    dw = _body(store, "static int storeDeleteWorkout(")
    assert "cmpDeleteWorkoutRun(" in dw and "storeDeleteMonthOp" in dw          # the pass order lives in the host-tested core
    mo = _body(store, "static int storeDeleteMonthOp(")
    assert "storeFilterMonthChecked(path, cmpDropWorkout, k, write != 0)" in mo
    run = _body(core, "static inline int cmpDeleteWorkoutRun(")
    # count pass first: unknown session -> nothing written; N7: months without a session line are rewritten first, the session's months last
    assert run.index("op(i, 0, &k, ctx)") < run.index("if (k.primary == 0) return 0;") < run.index("op(i, 1, &k, ctx)")
    assert "hasSession[i] ? 1 : 0) != last" in run
    assert '"404 Not Found"' in h and "g_hud_rescan = true" in h and "g_last_workout_ymd = 0" in h
    routes = _body(web, "static void startHttpServer()")
    assert re.search(r'\{"/api/log",\s*HTTP_DELETE,\s*hLogDelete,', routes)
    n = len(re.findall(r'^\s*\{"/[^"]*",\s*HTTP_[A-Z]+,', routes, re.M))
    assert n == 22 and n <= int(re.search(r"cfg\.max_uri_handlers = (\d+);", web).group(1))
    # atomic: .tmp written + verified, then the shared storeCommitTmp (orig -> .bak, .tmp -> orig)
    rw = _body(store, "static bool storeFilterRewrite(")
    assert '".tmp"' in rw and "storeCommitTmp(path)" in rw and "LittleFS.remove(tmp)" in rw and "crc == ec.crc" in rw
    fm = _body(store, "static int storeFilterMonthChecked(const char *path, CmpDropFn drop, void *dctx, bool write) {")
    assert "a.dropped == 0" in fm and "res = 0" in fm          # no match -> no flash write (idempotent)
    # boot cleanup runs after the .tmp/.bak recovery, under the same mutex
    si = _body(store, "static bool storeInit(")
    assert si.index('recoverDir("/data/log")') < si.index("storeDropSeedLines();")
    ds = _body(store, "static void storeDropSeedLines() {")
    assert ds.index("xSemaphoreTake(g_fs_mutex") < ds.index("storeFilterAllMonths(cmpIsSeedLine") < ds.index("xSemaphoreGive(g_fs_mutex)")
    # the seed filter never looks at dates
    seed = _body(core, "static inline int cmpIsSeedLine(")
    assert "date" not in seed.lower() and '"baseline"' in seed and "CMP_SEED_SESSION_ID" in seed
    assert "if (g_hud_rescan) { g_hud_rescan = false; scannedYmd = 0; }" in ino


def test_firmware_delete_args_reject_dot_and_slash(tmp_path: Path):
    # N5b: the firmware id rule is [A-Za-z0-9_-]{1,40}; checked on the host.
    core = (FW / "buddy_compact_core.h").read_text()
    fn = _body(core, "static inline int cmpDeleteArgsOk(")
    assert "c == '_' || c == '-'" in fn and "'.'" not in fn and "'/'" not in fn
    src = r'''
#include <stdio.h>
#include "FWDIR/buddy_compact_core.h"
int main(void) {
  int bad = 0;
  const char *ok[] = { "20261214-upper_a", "a_b-9", "0123456789012345678901234567890123456789" };
  const char *no[] = { "a.b", "a/b", "../x", "..", ".", "/", "20261214-upper_a.", "a b", "01234567890123456789012345678901234567890", "" };
  for (unsigned i = 0; i < sizeof(ok) / sizeof(ok[0]); i++) if (!cmpDeleteArgsOk("session", ok[i])) { printf("rejected ok id %s\n", ok[i]); bad++; }
  for (unsigned i = 0; i < sizeof(no) / sizeof(no[0]); i++) if (cmpDeleteArgsOk("session", no[i]) || cmpDeleteArgsOk("cardio", no[i])) { printf("accepted bad id %s\n", no[i]); bad++; }
  return bad ? 1 : 0;
}
'''.replace("FWDIR", str(FW))
    c = tmp_path / "args.c"
    c.write_text(src)
    exe = tmp_path / "args"
    subprocess.run([_gcc(), "-std=c99", "-Wall", "-Wextra", "-Werror", "-o", str(exe), str(c)], check=True)
    r = subprocess.run([str(exe)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout


def test_spa_seed_gone_and_delete_wiring():
    src = {p.name: p.read_text() for p in (REPO_ROOT / "workout" / "web" / "src").glob("*.js")}
    allsrc = "".join(src.values())
    assert "function seed(" not in allsrc and "seed()" not in allsrc and "baselines" not in allsrc
    assert "71.7" not in allsrc and "baseline:'Baseline'" not in src["data.js"]
    assert "!isSeed(l)" in src["app1.js"] and "!isSeed(l)" in src["app4.js"]
    assert "'DELETE','/api/log?t='" in src["app1.js"]
    assert "baselines" not in (REPO_ROOT / "workout" / "mock_server.py").read_text()


# ---------------- E2E: long-press delete, baseline / PR / target recompute, restore ----------------

E2E = r"""
const { spawn } = require('child_process');
const fs = require('fs');
const baseUrl = process.argv[1], SHOTS = process.argv[2], PIN_MS = Number(process.argv[3]);
const REAL14_STR = process.argv[4], SEED_STR = process.argv[5];
const sleep = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const chrome = spawn('google-chrome', ['--headless=new', '--no-sandbox', '--disable-gpu', '--remote-debugging-port=0', 'about:blank'], { stdio: ['ignore', 'pipe', 'pipe'] });
  let wsUrl = '';
  const deadline = Date.now() + 15000;
  chrome.stderr.on('data', d => { const m = /DevTools listening on (ws:\/\/[^\s]+)/.exec(d.toString()); if (m) wsUrl = m[1]; });
  while (!wsUrl && Date.now() < deadline) await sleep(50);
  if (!wsUrl) throw new Error('Chrome DevTools failed to start');
  const httpBase = wsUrl.replace(/^ws:\/\//, 'http://').replace(/\/devtools\/.*$/, '');
  const page = (await (await fetch(httpBase + '/json')).json()).find(t => t.type === 'page');
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
  let nextId = 1; const pending = new Map(), pageErrors = [];
  ws.onmessage = ev => { const m = JSON.parse(ev.data);
    if (m.method === 'Runtime.exceptionThrown') pageErrors.push(m.params.exceptionDetails.text);
    if (m.method === 'Runtime.consoleAPICalled') console.log(m.params.args.map(a => a.value).join(' '));
    if (m.id && pending.has(m.id)) { const { res, rej } = pending.get(m.id); pending.delete(m.id); m.error ? rej(new Error(m.error.message)) : res(m.result); } };
  const send = (method, params = {}) => new Promise((res, rej) => { const id = nextId++; pending.set(id, { res, rej }); ws.send(JSON.stringify({ id, method, params })); });
  const evalJs = async e => { const r = await send('Runtime.evaluate', { expression: e, awaitPromise: true, returnByValue: true }); if (r.exceptionDetails) throw new Error('JS: ' + JSON.stringify(r.exceptionDetails)); return r.result.value; };
  const shot = async name => { const r = await send('Page.captureScreenshot', { format: 'png' }); fs.writeFileSync(SHOTS + '/' + name, Buffer.from(r.data, 'base64')); };
  const PRE = 'const T = window.__BUDDY_TEST__, S = T.S, A = T.act, wait = ms => new Promise(r => setTimeout(r, ms)); const txt = () => document.body.innerText;' +
    'const q = async () => { for (let i = 0; i < 160 && (T.api.q.length || T.api.busy); i++) await wait(25); };' +
    'const month = async m => (await fetch("/api/log/" + m, { headers: { "X-Buddy-Key": T.api.key() } })).text();';
  const step = async (label, code) => { const v = await evalJs('(async () => {' + PRE + code + '})()'); if (v !== 'ok') throw new Error(label + ': ' + v); };
  try {
    await send('Page.enable'); await send('Runtime.enable');
    await send('Emulation.setDeviceMetricsOverride', { width: 390, height: 844, deviceScaleFactor: 2, mobile: true });
    await send('Page.addScriptToEvaluateOnNewDocument', { source: 'window.__BUDDY_TEST__ = Object.assign(window.__BUDDY_TEST__ || {}, { now: () => ' + PIN_MS + ' });' });
    await send('Page.navigate', { url: baseUrl + '/' });
    await sleep(600);
    const ok = await evalJs('(async () => { const pin = document.querySelector("#pin"); pin.value = "482913"; pin.dispatchEvent(new Event("input", { bubbles: true })); document.querySelector("#pairgo").click();' +
      'for (let i = 0; i < 80; i++) { await new Promise(r => setTimeout(r, 50)); if (window.__BUDDY_TEST__.DB.logsLoaded) return true; } return false; })()');
    if (!ok) throw new Error('logs not loaded');

    // A: the seed on the device is ignored; baseline / PRs come from 14 Dec; progression from logged values + plan fallback
    await step('seed+baseline', [
      "if (T.DB.logs.some(l => T.isSeed(l) || l.src === 'baseline')) return 'seed-in-logs';",
      "if (!T.best('dip_parallel') || T.best('dip_parallel').v !== 9) return 'dip-best-from-seed ' + JSON.stringify(T.best('dip_parallel'));",
      "if (T.best('pushup_deficit') || T.best('body_row')) return 'seed-only-exercise-has-best';",
      "const b = T.baseFor('pullup'); if (!b || b.date !== '2026-12-14' || b.sets.map(s => s.reps).join() !== '10,9,9') return 'pullup-baseline ' + JSON.stringify(b);",
      "if (T.baseFor('dip_parallel').date !== '2026-12-14') return 'dip-baseline';",
      "if (T.best('pullup').v !== 10) return 'pullup-pr ' + JSON.stringify(T.best('pullup'));",
      "if (T.lastFor('pullup').date !== '2026-12-28') return 'last';",
      "if (T.target({ ex: 'pullup', reps: [6, 8] }, 0) !== 8) return 'target-logged ' + T.target({ ex: 'pullup', reps: [6, 8] }, 0);",
      "if (T.target({ ex: 'pushup_deficit', reps: [8, 12] }, 0) !== 8) return 'target-plan-fallback';",
      "if (T.planW({ ex: 'db_bench_flat', weight_kg: 20 }) !== 20 || T.planW({ ex: 'db_incline_press', weight_kg: 12.5 }) !== 15) return 'planW';",
      "A.tab('progress'); await wait(150);",
      "let h = txt();",
      "if (/71\\.7 kg/.test(h)) return 'seed-body-shown';",
      "if (!/baseline 10·9·9/.test(h)) return 'bench-baseline-missing ' + h.slice(h.indexOf('Benchmarks'), h.indexOf('Benchmarks') + 300);",
      "if (/baseline 10·8·7|baseline 7·6·6|baseline 10·8·8|baseline 5·5·5/.test(h)) return 'seed-baseline-shown';",
      "S.rp.ex = 'pullup'; T.render(); await wait(50);",
      "const chartBl = v => [...document.querySelectorAll('svg text')].map(t => t.textContent).filter(x => /^baseline /.test(x));",
      "if (!chartBl().some(x => /^baseline 10( |$)/.test(x))) return 'chart-baseline-line ' + chartBl().join('|');",
      "A.rpv('history'); await wait(150);",
      "h = txt();",
      "if (/13 Dec/.test(h)) return 'seed-row-in-history';",
      "const rows = [...document.querySelectorAll('.hbtn')];",
      "if (rows.filter(r => r.dataset.lp).length !== 6 || rows.length !== 7) return 'lp-rows ' + rows.length;",
      "if (!document.querySelector('[data-v=\"session:20261214-upper_a\"]').innerText.includes('Baseline')) return 'badge';",
      "const hint = document.querySelector('.hhint'); if (!hint || hint.textContent !== 'Hold a workout to delete it') return 'hint-missing ' + (hint && hint.textContent);",
      "if (!hint.classList.contains('mut') || !hint.classList.contains('sm')) return 'hint-not-muted';",
      "A.rpft('body'); await wait(50); if (document.querySelector('.hhint')) return 'hint-shown-on-body-filter';",   // N9: body rows have no delete menu
      "A.rpft('session'); await wait(50); if (!document.querySelector('.hhint')) return 'hint-missing-on-strength-filter';",
      "A.rpft('cardio'); await wait(50); if (!document.querySelector('.hhint')) return 'hint-missing-on-cardio-filter';",
      "A.rpft('all'); await wait(50); if (!document.querySelector('.hhint')) return 'hint-missing-on-all-filter';",
      "S.toast = null; T.render();",
      "return 'ok';"].join('\n'));
    await shot('history-before.png');
    await evalJs('document.querySelector(".hhint").scrollIntoView({block:"center"})'); await sleep(100);
    await shot('history-hint.png');

    // B1: long-press opens the menu; the release click does not toggle the row
    await step('longpress', [
      "const el = document.querySelector('[data-lp=\"session:20261214-upper_a\"]'), r = el.getBoundingClientRect(), o = { bubbles: true, clientX: r.x + 40, clientY: r.y + 20, pointerId: 1, pointerType: 'touch', isPrimary: true };",
      "el.dispatchEvent(new PointerEvent('pointerdown', o)); await wait(300);",
      "if (S.modal) return 'opened-too-early';",
      "await wait(400);",
      "if (S.modal !== 'hmenu') return 'no-menu ' + S.modal;",
      "const md = document.querySelector('.md'); if (!md || !/Delete workout/.test(md.innerText) || !/Upper A · Mon 14 Dec/.test(md.innerText)) return 'menu-text ' + (md && md.innerText);",
      "el.dispatchEvent(new PointerEvent('pointerup', o));",
      "const db = document.querySelector('[data-a=\"hdelask\"]').getBoundingClientRect();",
      "document.elementFromPoint(db.x + 20, db.y + 10).click();   // the finger lifts over the sheet's Delete button: swallowed",
      "if (S.modal !== 'hmenu') return 'release-click-hit-menu ' + S.modal;",
      "document.elementFromPoint(o.clientX, o.clientY).click();",
      "if (S.rp.open['session:20261214-upper_a']) return 'row-toggled';",
      "if (S.modal !== 'hmenu') return 'menu-closed-by-release';",
      "return 'ok';"].join('\n'));
    await shot('longpress-menu.png');
    await step('confirm', [
      "document.querySelector('[data-a=\"hdelask\"]').click();",
      "if (S.modal !== 'hdel') return 'no-confirm';",
      "const md = document.querySelector('.md');",
      "if (md.querySelector('h2').innerText !== 'Delete this workout?' || !/This can't be undone\\./.test(md.innerText)) return 'confirm-text ' + md.innerText;",
      "const a = document.activeElement; if (!a || a.dataset.a !== 'mkeep' || a.innerText !== 'Cancel') return 'cancel-not-default ' + (a && a.outerHTML);",
      "const btns = [...md.querySelectorAll('button')].map(b => b.innerText).join('|'); if (btns !== 'Cancel|Delete workout') return 'buttons ' + btns;",
      "if (!/Its cardio entry is deleted too\. This can't be undone\./.test(md.innerText)) return 'attached-cardio-not-announced ' + md.innerText;",
      "if (!document.querySelector('[data-a=\"hdelgo\"]').classList.contains('red')) return 'delete-not-red';",
      "return 'ok';"].join('\n'));
    await shot('confirm-dialog.png');
    await step('cancel', [
      "document.activeElement.click(); await wait(100);",
      "if (S.modal) return 'cancel-dead';",
      "if (!T.histItem('session:20261214-upper_a')) return 'deleted-on-cancel';",
      "if (!(await month('2026-12')).includes('20261214-upper_a')) return 'device-changed-on-cancel';",
      "document.querySelector('[data-a=\"rphopen\"][data-v=\"session:20261214-upper_a\"]').click();",
      "if (S.modal || !S.rp.open['session:20261214-upper_a']) return 'tap';",
      "A.rphopen('session:20261214-upper_a');",
      "return 'ok';"].join('\n'));
    // B2: delete the 14 Dec (baseline + PR) session through the menu (contextmenu = right-click / Android long-press)
    await step('delete14', [
      "const el = document.querySelector('[data-lp=\"session:20261214-upper_a\"]');",
      "el.dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true }));",
      "if (S.modal !== 'hmenu') return 'ctx-menu';",
      "document.querySelector('[data-a=\"hdelask\"]').click(); document.querySelector('[data-a=\"hdelgo\"]').click();",
      "await q(); await wait(100);",
      "if (!S.toast || S.toast.m !== 'Workout deleted') return 'toast ' + (S.toast && S.toast.m);",
      "const t = await month('2026-12');",
      "if (t.includes('20261214-upper_a')) return 'device-still-has-it';",
      "if (T.histItem('cardio:20261214-upper_a') || T.kind('cardio').some(c => c.id === '20261214-upper_a')) return 'attached-cardio-still-shown';",
      "if (!T.histItem('cardio:20261216-cardio_a') || !T.histItem('cardio:20261214-cardio_a')) return 'standalone-cardio-removed';",
      "console.log('DEC_AFTER_DELETE=' + JSON.stringify(t)); console.log('NOV_AFTER_DELETE=' + JSON.stringify(await month('2026-11')));",
      "if (T.histItem('session:20261214-upper_a') || document.querySelector('[data-v=\"session:20261214-upper_a\"]')) return 'row-still-shown';",
      "const b = T.baseFor('pullup'); if (!b || b.date !== '2026-12-21' || b.sets.map(s => s.reps).join() !== '8,8,7') return 'baseline-not-moved ' + JSON.stringify(b);",
      "if (T.best('pullup').v !== 8) return 'pr-not-rolled-back ' + JSON.stringify(T.best('pullup'));",
      "if (!document.querySelector('[data-v=\"session:20261221-upper_a\"]').innerText.includes('Baseline')) return 'badge-not-moved';",
      "return 'ok';"].join('\n'));
    await shot('history-after.png');
    await step('charts-after', [
      "A.rpv('charts'); await wait(100);",
      "const h = txt(); if (!/baseline 8·8·7/.test(h) || /baseline 10·9·9/.test(h)) return 'bench-after';",
      "S.rp.ex = 'pullup'; T.render(); await wait(50);",
      "const bl = [...document.querySelectorAll('svg text')].map(t => t.textContent).filter(x => /^baseline /.test(x));",
      "if (!bl.some(x => /^baseline 8( |$)/.test(x)) || bl.some(x => /^baseline 10( |$)/.test(x))) return 'chart-after ' + bl.join('|');",
      "return 'ok';"].join('\n'));
    // targets roll back when the latest session is deleted (same queue call the dialog makes)
    await step('delete28-target', [
      "if (T.target({ ex: 'pullup', reps: [6, 8] }, 0) !== 8) return 'pre';",
      "await T.api.del('session', '20261228-upper_a'); await q();",
      "if (T.lastFor('pullup').date !== '2026-12-21') return 'last-after';",
      "if (T.target({ ex: 'pullup', reps: [6, 8] }, 0) !== 9) return 'target-not-rolled-back ' + T.target({ ex: 'pullup', reps: [6, 8] }, 0);",
      "await T.api.loadAll(true); if (T.best('pullup').v !== 8 || T.baseFor('pullup').date !== '2026-12-21') return 'after-reload';",
      "return 'ok';"].join('\n'));
    // restore after delete: an old backup (with the seed in it) brings 14 Dec back; the seed stays out
    await step('restore', [
      "A.tab('backup'); await wait(50);",
      "const NL = String.fromCharCode(10);",
      "const dt = new DataTransfer(); dt.items.add(new File([JSON.stringify({ schema: 1, plan: T.DB.plan, logs: { '2026-12': " + JSON.stringify(SEED_STR) + " + NL + " + JSON.stringify(REAL14_STR) + " + NL } })], 'buddy-backup-20261214.json'));",
      "const inp = document.querySelector('[data-c=impfile]'); inp.files = dt.files; inp.dispatchEvent(new Event('change', { bubbles: true })); await wait(250);",
      "if (!S.imp) return 'backup-rejected ' + (S.toast && S.toast.m);",
      "S.imp.mode = 'merge'; A.impgo();",
      "for (let i = 0; i < 120 && !(S.toast && /Imported/.test(S.toast.m)); i++) await wait(25);",
      "await q();",
      "if (!T.histItem('session:20261214-upper_a')) return 'not-restored';",
      "if (T.DB.logs.some(l => T.isSeed(l))) return 'seed-restored';",
      "if (T.baseFor('pullup').date !== '2026-12-14' || T.best('pullup').v !== 10) return 'baseline-after-restore';",
      "return 'ok';"].join('\n'));
    if (pageErrors.length) throw new Error('Page errors: ' + pageErrors.join('; '));
    console.log('HISTORY_DELETE_E2E_OK');
  } finally { ws.close(); chrome.kill('SIGKILL'); }
})().catch(e => { console.error(e); process.exit(1); });
"""


@pytest.fixture(scope="module")
def built_spa_hd() -> Path:
    subprocess.run(["node", str(REPO_ROOT / "workout" / "web" / "src" / "build.mjs")], cwd=str(REPO_ROOT), capture_output=True, text=True, check=True)
    return REPO_ROOT / "workout" / "web" / "dist" / "index.html"


def test_history_delete_long_press_recompute_and_restore_e2e(built_spa_hd: Path, tmp_path: Path):
    if not shutil.which("google-chrome"):
        pytest.skip("google-chrome not available")
    store = BuddyStore(tmp_path / "data")
    # written after "boot", so the seed really sits on the device and the SPA must ignore it by marker
    dec = [SEED_SESSION, SEED_BODY, REAL14, LINKED14, SAME_DAY_CARDIO, CARDIO16, REAL21, REAL28]
    _put_month(store, "2026-12", dec)
    nov_line = _j({"t": "body", "id": "20261120-body", "date": "2026-11-20", "weight_kg": 73.0})
    _put_month(store, "2026-11", [nov_line])
    srv = MockBuddyServer(("127.0.0.1", 0), store, index_html=built_spa_hd, pin="482913", api_key=KEY)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    shots = Path(os.environ.get("BUDDY_SHOT_DIR") or tmp_path)
    shots.mkdir(parents=True, exist_ok=True)
    try:
        # Tue 29 Dec 2026 17:00 AEST
        res = subprocess.run(["node", "-e", E2E, f"http://127.0.0.1:{srv.server_address[1]}", str(shots), "1798527600000",
                              REAL14.decode(), SEED_SESSION.decode()], capture_output=True, text=True, timeout=90)
        assert res.returncode == 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        assert "HISTORY_DELETE_E2E_OK" in res.stdout
        # after the dialog delete, every other December line was byte-identical (the delete touches nothing else)
        m = re.search(r"DEC_AFTER_DELETE=(.*)", res.stdout)
        assert m and json.loads(m.group(1)).encode() == b"".join(x + b"\n" for x in dec if x not in (REAL14, LINKED14))
        m = re.search(r"NOV_AFTER_DELETE=(.*)", res.stdout)
        assert m and json.loads(m.group(1)).encode() == nov_line + b"\n"     # other months untouched by the delete
        for n in ("history-before.png", "history-hint.png", "longpress-menu.png", "confirm-dialog.png", "history-after.png"):
            assert (shots / n).stat().st_size > 5000
        final = store.month_path("2026-12").read_bytes()
        assert REAL14 in final and REAL28 not in final
    finally:
        srv.shutdown()
        srv.server_close()

NITS_E2E = r"""
const { spawn } = require('child_process');
const fs = require('fs');
const baseUrl = process.argv[1], SHOTS = process.argv[2], PIN_MS = Number(process.argv[3]);
const REAL14_STR = process.argv[4], SEED_STR = process.argv[5];
const sleep = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const chrome = spawn('google-chrome', ['--headless=new', '--no-sandbox', '--disable-gpu', '--remote-debugging-port=0', 'about:blank'], { stdio: ['ignore', 'pipe', 'pipe'] });
  let wsUrl = '';
  const deadline = Date.now() + 15000;
  chrome.stderr.on('data', d => { const m = /DevTools listening on (ws:\/\/[^\s]+)/.exec(d.toString()); if (m) wsUrl = m[1]; });
  while (!wsUrl && Date.now() < deadline) await sleep(50);
  if (!wsUrl) throw new Error('Chrome DevTools failed to start');
  const httpBase = wsUrl.replace(/^ws:\/\//, 'http://').replace(/\/devtools\/.*$/, '');
  const page = (await (await fetch(httpBase + '/json')).json()).find(t => t.type === 'page');
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
  let nextId = 1; const pending = new Map(), pageErrors = [];
  ws.onmessage = ev => { const m = JSON.parse(ev.data);
    if (m.method === 'Runtime.exceptionThrown') pageErrors.push(m.params.exceptionDetails.text);
    if (m.method === 'Runtime.consoleAPICalled') console.log(m.params.args.map(a => a.value).join(' '));
    if (m.id && pending.has(m.id)) { const { res, rej } = pending.get(m.id); pending.delete(m.id); m.error ? rej(new Error(m.error.message)) : res(m.result); } };
  const send = (method, params = {}) => new Promise((res, rej) => { const id = nextId++; pending.set(id, { res, rej }); ws.send(JSON.stringify({ id, method, params })); });
  const evalJs = async e => { const r = await send('Runtime.evaluate', { expression: e, awaitPromise: true, returnByValue: true }); if (r.exceptionDetails) throw new Error('JS: ' + JSON.stringify(r.exceptionDetails)); return r.result.value; };
  const shot = async name => { const r = await send('Page.captureScreenshot', { format: 'png' }); fs.writeFileSync(SHOTS + '/' + name, Buffer.from(r.data, 'base64')); };
  const PRE = 'const T = window.__BUDDY_TEST__, S = T.S, A = T.act, wait = ms => new Promise(r => setTimeout(r, ms)); const txt = () => document.body.innerText;' +
    'const q = async () => { for (let i = 0; i < 160 && (T.api.q.length || T.api.busy); i++) await wait(25); };' +
    'const month = async m => (await fetch("/api/log/" + m, { headers: { "X-Buddy-Key": T.api.key() } })).text();';
  const step = async (label, code) => { const v = await evalJs('(async () => {' + PRE + code + '})()'); if (v !== 'ok') throw new Error(label + ': ' + v); };
  try {
    await send('Page.enable'); await send('Runtime.enable');
    await send('Emulation.setDeviceMetricsOverride', { width: 390, height: 844, deviceScaleFactor: 2, mobile: true });
    await send('Page.addScriptToEvaluateOnNewDocument', { source: 'window.__BUDDY_TEST__ = Object.assign(window.__BUDDY_TEST__ || {}, { now: () => ' + PIN_MS + ' });' });
    await send('Page.navigate', { url: baseUrl + '/' });
    await sleep(600);
    const ok = await evalJs('(async () => { const pin = document.querySelector("#pin"); pin.value = "482913"; pin.dispatchEvent(new Event("input", { bubbles: true })); document.querySelector("#pairgo").click();' +
      'for (let i = 0; i < 80; i++) { await new Promise(r => setTimeout(r, 50)); if (window.__BUDDY_TEST__.DB.logsLoaded) return true; } return false; })()');
    if (!ok) throw new Error('logs not loaded');


    const run = async (label, code) => { const v = await evalJs('(async () => {' + PRE + code + '})()'); if (v !== 'ok') throw new Error(label + ': ' + v); };
    const lp = k => "await (async () => { const el = document.querySelector('[data-lp=\"" + k + "\"]'), r = el.getBoundingClientRect(), o = { bubbles: true, clientX: r.x + 40, clientY: r.y + 20, pointerId: 1, pointerType: 'touch', isPrimary: true }; el.dispatchEvent(new PointerEvent('pointerdown', o)); await wait(700); el.dispatchEvent(new PointerEvent('pointerup', o)); el.dispatchEvent(new MouseEvent('click', { bubbles: true })); await wait(50); })()";

    // N5a: a real, UNMARKED line dated 13 Dec stays visible (isSeed must not match by date)
    await run('N5a', [
      "A.tab('progress'); A.rpv('history'); await wait(150);",
      "if (!T.DB.logs.some(l => l.id === '20261213-upper_a')) return 'unmarked-13dec-missing';",
      "if (!document.querySelector('[data-v=\"session:20261213-upper_a\"]')) return 'unmarked-13dec-row-missing ' + txt().slice(0, 300);",
      "if (T.isSeed({ t: 'session', id: '20261213-upper_a', date: '2026-12-13' }) || T.isSeed({ t: 'body', id: '20261213-body', date: '2026-12-13' })) return 'isSeed-by-date';",
      "return 'ok';"].join('\n'));

    // N3: 13 Dec is the earliest session with pull-ups, but its pull-up sets are all 0 / incomplete, so the
    // pull-up baseline is 14 Dec; 13 Dec logged dips, so it is the dip baseline and keeps the badge.
    await run('N3', [
      "const bp = T.baseFor('pullup'); if (!bp || bp.date !== '2026-12-14') return 'pullup-baseline ' + JSON.stringify(bp);",
      "const bd = T.baseFor('dip_parallel'); if (!bd || bd.date !== '2026-12-13') return 'dip-baseline ' + JSON.stringify(bd);",
      "A.rpv('charts'); S.rp.ex = 'pullup'; T.render(); await wait(80);",
      "const bl = [...document.querySelectorAll('svg text')].map(t => t.textContent).filter(x => /^baseline /.test(x));",
      "if (!bl.some(x => /^baseline 10( |$)/.test(x)) || bl.some(x => /^baseline 0( |$)/.test(x))) return 'chart-baseline ' + bl.join('|');",
      "const bench = txt(); if (/baseline 0·0|baseline 0 /.test(bench)) return 'bench-zero-baseline';",
      "if (!/baseline 10·9·9/.test(bench)) return 'bench-baseline ' + bench.slice(bench.indexOf('Benchmarks'), bench.indexOf('Benchmarks') + 300);",
      "A.rpv('history'); await wait(80);",
      "if (document.querySelector('[data-v=\"session:20261213-upper_a\"]').innerText.includes('Baseline') !== true) return 'badge-13dec-dips';",
      "if (document.querySelector('[data-v=\"session:20261214-upper_a\"]').innerText.includes('Baseline') !== true) return 'badge-14dec-pullup';",
      "if (document.querySelector('[data-v=\"session:20261221-upper_a\"]').innerText.includes('Baseline')) return 'badge-21dec';",
      "return 'ok';"].join('\n'));

    // N4: focus goes to Cancel only when the confirm opens; a re-render leaves focus where the user put it
    await run('N4 focus', [
      await lp("session:20261221-upper_a"),
      "if (S.modal !== 'hmenu') return 'no-menu';",
      "A.hdelask();",
      "if (S.modal !== 'hdel' || document.activeElement.dataset.a !== 'mkeep') return 'cancel-not-default';",
      "const del = document.querySelector('[data-a=\"hdelgo\"]'); del.focus();",
      "T.render(); await wait(30); T.render();",
      "if (document.activeElement !== document.querySelector('[data-a=\"hdelgo\"]')) return 'refocused ' + document.activeElement.outerHTML;",
      "A.mkeep(); if (S.modal) return 'cancel';",
      "return 'ok';"].join('\n'));

    // N4: the target row vanishes while the menu (or confirm) is open -> the menu closes and long-press still works
    for (const [which, tgt, other] of [['hmenu', '20261221-upper_a', '20261228-upper_a'], ['hdel', '20261228-upper_a', '20261214-upper_a']]) {
      await run('N4 vanish ' + which, [
        await lp('session:' + tgt),
        which === 'hdel' ? "A.hdelask();" : "",
        "if (S.modal !== '" + which + "') return 'not-open ' + S.modal;",
        "const r = await fetch('/api/log?t=session&id=" + tgt + "', { method: 'DELETE', headers: { 'X-Buddy-Key': T.api.key() } });",
        "if (r.status !== 200) return 'device-delete ' + r.status;",
        "await T.api.loadAll(true); await wait(100);",
        "if (T.histItem('session:" + tgt + "')) return 'row-still-there';",
        "if (S.modal !== null || S.hk) return 'stale-modal ' + S.modal;",
        "if (document.querySelector('.md')) return 'stale-dialog';",
        await lp('session:' + other),
        "if (S.modal !== 'hmenu') return 'longpress-blocked ' + S.modal;",
        "A.mkeep();",
        "return 'ok';"].join('\n'));
    }
    if (pageErrors.length) throw new Error('Page errors: ' + pageErrors.join('; '));
    console.log('NITS_E2E_OK');
  } finally { ws.close(); chrome.kill('SIGKILL'); }
})().catch(e => { console.error(e); process.exit(1); });
"""


def test_history_nits_n3_n4_n5a_e2e(built_spa_hd: Path, tmp_path: Path):
    """Hale PR #12 nits: N5a an unmarked real 13 Dec line stays visible; N3 the baseline skips an earliest
    session whose sets are all 0 / incomplete (chart, Benchmarks and badge agree); N4 Cancel is focused only
    when the confirm opens, and a vanished target row closes the menu/confirm."""
    if not shutil.which("google-chrome"):
        pytest.skip("google-chrome not available")
    store = BuddyStore(tmp_path / "data")
    zero13 = _j({"t": "session", "id": "20261213-upper_a", "date": "2026-12-13", "day": "sun", "session": "upper_a",
                 "started_at": "2026-12-13T17:00:00+10:00", "duration_min": 20, "effort_rpe": None, "energy": None, "notes": "",
                 "ex": [{"ex": "pullup", "sets": [{"reps": 0, "completed": True}, {"reps": 5, "completed": False}]},
                        {"ex": "dip_parallel", "sets": [{"reps": 6, "completed": True}]}], "week_start": "2026-12-07"})
    _put_month(store, "2026-12", [zero13, REAL14, REAL21, REAL28])
    srv = MockBuddyServer(("127.0.0.1", 0), store, index_html=built_spa_hd, pin="482913", api_key=KEY)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        res = subprocess.run(["node", "-e", NITS_E2E, f"http://127.0.0.1:{srv.server_address[1]}", str(tmp_path), "1798527600000"],
                             capture_output=True, text=True, timeout=90)
        assert res.returncode == 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        assert "NITS_E2E_OK" in res.stdout
    finally:
        srv.shutdown()
        srv.server_close()
