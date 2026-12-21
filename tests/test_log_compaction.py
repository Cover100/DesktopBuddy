"""Slice 6: monthly NDJSON log compaction (Sage phase2/compaction.md) + the hLogMonthGet race fix.

Covers: firmware static invariants, host C unit tests of buddy_compact_core.h, a 500-file fuzz of the C core
against the Python reference (byte-identical output and rebuildLogs()-equivalent content), the mock
compaction hook (bytes change, 503 busy, GET during compaction), crash-recovery states and the race fix.
"""
from __future__ import annotations

import json
import random
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from workout.mock_server import BuddyStore, MockBuddyServer, compact_ndjson  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
FW_DIR = REPO_ROOT / "xiao" / "buddy_workout"
HOST = REPO_ROOT / "tests" / "host"
KEY = "compact-secret-key-1"


def _func_body(src: str, name: str) -> str:
    start = src.index(name)
    i = src.index("{", start)
    depth = 0
    for j in range(i, len(src)):
        if src[j] == "{":
            depth += 1
        elif src[j] == "}":
            depth -= 1
            if depth == 0:
                return src[i:j + 1]
    raise AssertionError(name)


def _gcc() -> str:
    gcc = shutil.which("gcc")
    if not gcc:
        pytest.skip("gcc not available")
    return gcc


@pytest.fixture(scope="module")
def harness(tmp_path_factory: pytest.TempPathFactory) -> Path:
    exe = tmp_path_factory.mktemp("cmp") / "compact_harness"
    subprocess.run([_gcc(), "-std=c99", "-Wall", "-Wextra", "-Werror", "-O1", "-o", str(exe), str(HOST / "compact_harness.c")], check=True)
    return exe


def _c_compact(exe: Path, path: Path) -> tuple[int, bytes, dict]:
    res = subprocess.run([str(exe), str(path)], capture_output=True, timeout=20)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stderr.decode()), res.stdout, {}


def rebuild_logs(data: bytes) -> dict[str, dict]:
    """Python mirror of the SPA's rebuildLogs(): trim, JSON.parse, later line wins per t:id."""
    out: dict[str, dict] = {}
    for line in data.decode("utf-8", errors="replace").split("\n"):
        t = line.strip()
        if not t:
            continue
        try:
            o = json.loads(t)
        except ValueError:
            continue
        if isinstance(o, dict) and isinstance(o.get("t"), str) and isinstance(o.get("id"), str):
            out[o["t"] + ":" + o["id"]] = o
    return out


# ---------------- firmware static invariants ----------------

def test_slice6_firmware_invariants():
    web = (FW_DIR / "buddy_web.h").read_text(encoding="utf-8")
    store = (FW_DIR / "buddy_store.h").read_text(encoding="utf-8")
    cmp = (FW_DIR / "buddy_compact.h").read_text(encoding="utf-8")
    ino = (FW_DIR / "buddy_workout.ino").read_text(encoding="utf-8")
    core = (FW_DIR / "buddy_compact_core.h").read_text(encoding="utf-8")

    # Race fix: hLogMonthGet never calls LittleFS.exists() itself; serveFileWithEtag takes the mutex first
    get = _func_body(web, "static esp_err_t hLogMonthGet(")
    assert "LittleFS.exists" not in get and "serveFileWithEtag(req, path, \"application/x-ndjson\", true)" in get
    serve = _func_body(web, "static esp_err_t serveFileWithEtag(")
    assert serve.index("xSemaphoreTake(g_fs_mutex") < serve.index("LittleFS.exists(path)")
    empty = serve[serve.index("if (emptyIfMissing)"):]
    assert empty.index('httpd_resp_send(req, "", 0)') < empty.index("xSemaphoreGive(g_fs_mutex)")

    # Write gate: 503 busy while compacting; activity stamps feed the abort check
    gate = _func_body(web, "static bool checkWriteGate(")
    assert "g_compacting" in gate and '"Retry-After", "3"' in gate and '{\\"err\\":\\"busy\\"}' in gate
    for fn in ("static bool requireAuth(", "static esp_err_t hRoot(", "static esp_err_t hPing("):
        assert _func_body(web, fn).lstrip("{ \n").startswith("httpStamp();"), fn
    assert "compact" in _func_body(web, "static esp_err_t hStatus(")

    # Shared commit: storeWriteAtomic and compaction both use storeCommitTmp; .tmp/.bak naming
    assert "storeCommitTmp(path)" in _func_body(store, "static bool storeWriteAtomic(")
    commit = _func_body(store, "static bool storeCommitTmp(")
    assert 'sPath + ".tmp"' in commit and 'sPath + ".bak"' in commit
    rec = _func_body(store, "static void recoverDir(")
    assert '.endsWith(".tmp")' in rec and '.endsWith(".bak")' in rec

    # Compaction: original is only replaced after the verified .tmp (no remove/rename of orig before it)
    month = _func_body(cmp, "static int cmpMonth(")
    assert month.index("cmpWriteTmp(") < month.index("storeCommitTmp(path)")
    assert "LittleFS.remove(path)" not in cmp and "LittleFS.rename(path" not in cmp
    wt = _func_body(cmp, "static int cmpWriteTmp(")
    assert "esp_rom_crc32_le" in wt and "nl != m" in wt and "v.size() != outBytes" in wt
    assert "vTaskDelay(pdMS_TO_TICKS(15))" in wt and "cmpAbortNow(" in wt
    assert "LittleFS.format" not in cmp + store + web + ino
    task = _func_body(cmp, "static void compactTaskFn(")
    assert task.index("g_compacting = true") < task.index("xSemaphoreTake(g_fs_mutex, pdMS_TO_TICKS(2000))")
    assert 'snprintf(key, sizeof(key), "c%s_%04d%02d", pid + 1' in task and "nvs.end()" in task
    # Sage: an escaped t/id skip is recorded as "skipped" (skp_YYYYMM = size), never as the done marker
    month = _func_body(cmp, "static int cmpMonth(")
    esc = month[month.index("s.skip == CMP_SKIP_ESCAPED"):month.index("if (s.skip) {")]
    assert 'nvs.putUInt(skey, size)' in esc and "nvs.putUInt(mkey" not in esc and '"s%.6s_%.4s%.2s"' in esc
    assert 'snprintf(skey, sizeof(skey), "s%s_%04d%02d", pid + 1, y, mo)' in task and "nvs.getUInt(skey, 0)" in task
    tick = _func_body(cmp, "static void compactTick(")
    assert "voice" not in tick and "Wake" not in tick   # voice/wake trigger removed
    assert "heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL" in tick
    assert 'xTaskCreatePinnedToCore(compactTaskFn, "compact", CMP_STACK, nullptr, 1, &g_cmp_task, 1)' in tick
    assert "CMP_STACK = 6144" in cmp
    abort = _func_body(core, "static inline int cmpShouldAbort(")
    assert "voice" not in abort and "wake" not in abort.lower() and "softap" in abort and "httpStampNow != httpStampAtStart" in abort
    assert "MALLOC_CAP_SPIRAM" in month
    # No wake stamps any more (voice removed); buddy_listen untouched by this slice
    assert "g_last_wake_ms" not in ino + cmp and "g_wake_seq" not in ino + cmp
    loop = _func_body(ino, "void loop()")
    assert loop.index("handleReactions(now)") < loop.index("compactTick(now") < loop.index("if (overlayUntil)")
    diff = subprocess.run(["git", "diff", "--name-only", "origin/feat/plan-v2", "--"], cwd=REPO_ROOT, capture_output=True, text=True).stdout
    assert "buddy_listen" not in diff


def test_compact_core_host_unit_tests(tmp_path: Path):
    exe = tmp_path / "cct"
    subprocess.run([_gcc(), "-std=c99", "-Wall", "-Wextra", "-Werror", "-O1", "-o", str(exe), str(HOST / "compact_core_test.c")], check=True)
    res = subprocess.run([str(exe)], capture_output=True, text=True, timeout=30)
    assert res.returncode == 0, res.stdout + res.stderr
    assert "all checks passed" in res.stdout


# ---------------- fuzz: C core vs Python reference vs rebuildLogs() ----------------

def _rand_line(rng: random.Random, ids: list[str]) -> bytes:
    t = rng.choice(["session", "session", "milestone", "meal"])
    rid = rng.choice(ids)
    rec: dict = {"t": t, "id": rid}
    if rng.random() < 0.85:
        rec["date"] = "2026-11-%02d" % rng.randint(1, 30)
    if rng.random() < 0.1:
        rec["deleted"] = True
    if rng.random() < 0.5:   # nested look-alike keys and tricky notes
        rec["ex"] = [{"t": "session", "id": rng.choice(ids), "sets": [{"reps": rng.randint(1, 20), "kg": rng.choice([5, 12.5, -1.5e2])}]}]
    if rng.random() < 0.4:
        rec["notes"] = rng.choice(['"t":"session","id":"x"', "brace } and { and ]", "naïve ✓ café", "tab\there", "line\\nbreak", ""])
    if rng.random() < 0.2:
        rec = dict(reversed(list(rec.items())))   # key order must not matter
    s = json.dumps(rec, ensure_ascii=rng.random() < 0.5, separators=(",", ":") if rng.random() < 0.7 else (", ", ": "))
    if rng.random() < 0.05:
        s += "\r"   # CRLF: the SPA trims it, so it is kept
    return s.encode()


JUNK = [b"garbage", b"{\"t\":\"session\",\"id\":\"a\",\"x\":tru}", b"{\"t\":\"session\"}", b"[1,2,3]", b"\x00\xff\xfe binary",
        b"{\"t\":\"session\",\"id\":\"a\"", b"{\"t\":\"session\",\"id\":5}", b"{\"t\":\"s\",\"id\":\"q\"}}", b"{\"t\":\"s\",\"id\":\"q\",}"]


def _rand_file(rng: random.Random) -> bytes:
    ids = ["s%d" % i for i in range(rng.randint(1, 12))]
    out = []
    for _ in range(rng.choice([0, 1, 2, 5, 20, 60, 150])):
        r = rng.random()
        if r < 0.06:
            out.append(rng.choice(JUNK))
        elif r < 0.09:
            out.append(b"")
        else:
            out.append(_rand_line(rng, ids))
    data = b"".join(x + b"\n" for x in out)
    if rng.random() < 0.15:   # torn tail
        data += _rand_line(rng, ids)[: rng.randint(1, 20)]
    return data


def test_fuzz_c_core_matches_python_reference_and_spa(harness: Path, tmp_path: Path):
    rng = random.Random(20261214)
    rewrites = 0
    for n in range(500):
        data = _rand_file(rng)
        p = tmp_path / ("f%03d.ndjson" % n)
        p.write_bytes(data)
        stats, c_out, _ = _c_compact(harness, p)
        res, py_out, py_stats = compact_ndjson(data)
        want = {"noop": 0, "rewrite": 1, "skip": 2}[res]
        assert stats["res"] == want, (n, stats, res, data[:400])
        assert stats["lines"] == py_stats["lines"] and stats["rejects"] == py_stats["rejects"], (n, stats, py_stats)
        if res == "rewrite":
            rewrites += 1
            assert c_out == py_out, n
            # rebuildLogs() sees exactly the same records after compaction
            assert rebuild_logs(c_out) == rebuild_logs(data), n
            # idempotent: a second pass is a no-op
            p.write_bytes(c_out)
            again, _, _ = _c_compact(harness, p)
            assert again["res"] == 0, (n, again)
            assert len(c_out) <= len(data)
    assert rewrites > 100


def test_large_month_and_too_many_lines(harness: Path, tmp_path: Path):
    # 4096 lines is the cap: exactly at the cap compacts, one more skips (never truncates)
    lines = [json.dumps({"t": "session", "id": "s%d" % (i % 4000), "date": "2026-11-%02d" % (1 + i % 28)}, separators=(",", ":")).encode() for i in range(4096)]
    p = tmp_path / "big.ndjson"
    p.write_bytes(b"".join(x + b"\n" for x in lines))
    st, out, _ = _c_compact(harness, p)
    assert st["res"] == 1 and st["survivors"] == 4000 and rebuild_logs(out) == rebuild_logs(p.read_bytes())
    p.write_bytes(p.read_bytes() + b'{"t":"session","id":"extra"}\n')
    st, _, _ = _c_compact(harness, p)
    assert st["res"] == 2 and st["skip"] == 1
    # > 512 KB file skipped
    p.write_bytes(b'{"t":"session","id":"x","n":"' + b"y" * (520 * 1024) + b'"}\n')
    st, _, _ = _c_compact(harness, p)
    assert st["res"] == 2


# ---------------- mock server: hook, 503 busy, cache invalidation, crash recovery, race fix ----------------

def _req(base: str, method: str, path: str, body: bytes | None = None):
    hdrs = {"X-Buddy-Key": KEY}
    if body is not None:
        hdrs["Content-Length"] = str(len(body))
    req = urllib.request.Request(base + path, data=body, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, dict(r.headers.items()), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers.items()), e.read()


@pytest.fixture
def srv(tmp_path: Path):
    store = BuddyStore(tmp_path / "data")
    s = MockBuddyServer(("127.0.0.1", 0), store, pin="111222", api_key=KEY)
    th = threading.Thread(target=s.serve_forever, daemon=True)
    th.start()
    try:
        yield s, "http://127.0.0.1:%d" % s.server_address[1]
    finally:
        s.shutdown()
        s.server_close()


def _seed(store: BuddyStore, month: str) -> bytes:
    rows = []
    for v in range(6):
        for sid in ("a", "b", "c"):
            rows.append({"t": "session", "id": sid, "date": "%s-%02d" % (month, {"a": 9, "b": 3, "c": 20}[sid]), "v": v, "pad": "x" * 200})
    rows.append({"t": "session", "id": "b", "deleted": True})
    data = b"".join(json.dumps(r, separators=(",", ":")).encode() + b"\n" for r in rows) + b'{"t":"session","id":"torn'
    store.month_path(month).write_bytes(data)
    return data


def test_mock_compaction_changes_bytes_keeps_records_and_quarantines(srv):
    s, base = srv
    before = _seed(s.store, "2026-11")
    st, _, body = _req(base, "GET", "/api/log")
    assert st == 200 and json.loads(body) == [{"m": "2026-11", "bytes": len(before)}]
    res, stats = s.compact_month("2026-11")
    assert res == "rewrite" and stats["survivors"] == 3 and stats["rejects"] == 1
    st, _, body = _req(base, "GET", "/api/log")
    listed = json.loads(body)
    assert listed[0]["m"] == "2026-11" and listed[0]["bytes"] < len(before)   # bytes change => SPA refetches
    st, hdrs, after = _req(base, "GET", "/api/log/2026-11")
    assert st == 200 and len(after) == listed[0]["bytes"]
    assert rebuild_logs(after) == rebuild_logs(before)
    assert [json.loads(x)["id"] for x in after.decode().splitlines()] == ["b", "a", "c"]   # tombstone (no date) first
    assert (s.store.month_path("2026-11").parent / "2026-11.rej").read_bytes().startswith(b'{"t":"session","id":"torn')
    st, _, body = _req(base, "GET", "/api/status")
    assert json.loads(body)["compact"]["saved_bytes"] == len(before) - len(after)
    # second run: nothing to do
    assert s.compact_month("2026-11")[0] == "noop"


def test_mock_503_busy_during_compaction_and_get_still_served(srv):
    s, base = srv
    before = _seed(s.store, "2026-11")
    th = threading.Thread(target=s.compact_month, args=("2026-11", 0.6))
    th.start()
    time.sleep(0.15)
    st, hdrs, body = _req(base, "POST", "/api/log/2026-12", b'{"t":"session","id":"new","date":"2026-12-01"}')
    assert st == 503 and hdrs.get("Retry-After") == "3" and json.loads(body)["err"] == "busy"
    st, _, body = _req(base, "PUT", "/api/plan", b"{}")
    assert st == 503
    st, _, got = _req(base, "GET", "/api/log/2026-11")   # GETs are never 503'd
    assert st == 200 and rebuild_logs(got) == rebuild_logs(before)
    th.join()
    st, _, _ = _req(base, "POST", "/api/log/2026-12", b'{"t":"session","id":"new","date":"2026-12-01"}')
    assert st in (200, 201)


@pytest.mark.parametrize("state", ["tmp_only", "bak_and_tmp_orig_missing", "orig_and_bak"])
def test_crash_recovery_states(tmp_path: Path, state: str):
    """compaction.md §5: a power cut at any step leaves the old or the new file, never neither."""
    store = BuddyStore(tmp_path / "data")
    old = _seed(store, "2026-10")
    _, new, _ = compact_ndjson(old)
    p = store.month_path("2026-10")
    tmp, bak = p.with_name(p.name + ".tmp"), p.with_name(p.name + ".bak")
    if state == "tmp_only":                     # cut during pass 2 / verify
        tmp.write_bytes(new[: len(new) // 2])
        expect = old
    elif state == "bak_and_tmp_orig_missing":   # cut between orig->.bak and .tmp->orig
        p.rename(bak)
        tmp.write_bytes(new)
        expect = old
    else:                                       # cut before .bak was removed
        bak.write_bytes(old)
        p.write_bytes(new)
        expect = new
    BuddyStore(tmp_path / "data").recover_at_boot()
    assert p.read_bytes() == expect and not tmp.exists() and not bak.exists()
    assert rebuild_logs(p.read_bytes()) == rebuild_logs(old)


def test_month_get_never_serves_empty_during_atomic_rewrite(srv):
    """Race regression: exists-check and read happen under the store lock, so a reader racing an atomic
    rewrite (orig -> .bak, .tmp -> orig) always gets a complete file, never an empty 200 or a 404."""
    s, base = srv
    data = _seed(s.store, "2026-11")
    p = s.store.month_path("2026-11")
    stop = threading.Event()

    def writer():
        while not stop.is_set():
            s.store.write_whole(p, data)

    th = threading.Thread(target=writer)
    th.start()
    try:
        for _ in range(150):
            st, _, body = _req(base, "GET", "/api/log/2026-11")
            assert st == 200 and body == data
    finally:
        stop.set()
        th.join()



# ---------------- Sage's answers on the PR #6 questions (CRLF, depth 16, escaped-skip bookkeeping) ----------------

def _run(harness: Path, tmp_path: Path, data: bytes, name: str = "x.ndjson"):
    p = tmp_path / name
    p.write_bytes(data)
    st, out, _ = _c_compact(harness, p)
    return st, out


def test_crlf_lines_kept_trimmed_and_written_back_as_lf(harness: Path, tmp_path: Path):
    data = (b'{"t":"session","id":"b","date":"2026-11-02","v":1}\r\n'
            b'{"t":"session","id":"a","date":"2026-11-01"}\r\n'
            b'{"t":"session","id":"b","date":"2026-11-02","v":2}\r\n\r\n')
    st, out = _run(harness, tmp_path, data)
    want = b'{"t":"session","id":"a","date":"2026-11-01"}\n{"t":"session","id":"b","date":"2026-11-02","v":2}\n'
    assert st["res"] == 1 and out == want and b"\r" not in out
    assert compact_ndjson(data)[:2] == ("rewrite", want)
    assert rebuild_logs(out) == rebuild_logs(data)
    # a lone CRLF line with nothing else to compact is still normalised to LF
    one = b'{"t":"session","id":"a"}\r\n'
    st, out = _run(harness, tmp_path, one)
    assert st["res"] == 1 and out == b'{"t":"session","id":"a"}\n'
    assert compact_ndjson(one)[:2] == ("rewrite", out)
    # idempotent afterwards
    st, _ = _run(harness, tmp_path, out)
    assert st["res"] == 0


def _nest(levels: int) -> bytes:
    """A valid record whose deepest container is at the given depth (the top-level object is depth 1)."""
    return b'{"t":"session","id":"deep","x":' + b"[" * (levels - 1) + b"]" * (levels - 1) + b"}"


def test_depth_over_16_goes_to_reject_list(harness: Path, tmp_path: Path):
    keep = b'{"t":"session","id":"ok","date":"2026-11-01"}\n'
    ok16, deep17 = _nest(16), _nest(17)
    data = keep + ok16 + b"\n" + deep17 + b"\n" + keep.replace(b'"ok"', b'"ok2"') + b"\n"
    st, out = _run(harness, tmp_path, data)
    assert st["res"] == 1 and st["rejects"] == 1 and st["survivors"] == 3, st
    assert deep17 not in out and ok16 in out
    res, py_out, py_stats = compact_ndjson(data)
    assert res == "rewrite" and py_out == out and py_stats["rejected"] == [deep17]   # depth-17 line quarantined
    # object nesting counts the same way
    deep_obj = b'{"t":"session","id":"o","x":' + b'{"a":' * 16 + b"1" + b"}" * 16 + b"}"
    res, _, py_stats = compact_ndjson(keep + deep_obj + b"\n")
    assert py_stats["rejected"] == [deep_obj]


def test_escaped_tid_skips_month_and_is_recorded_as_skipped_not_done(srv, harness: Path, tmp_path: Path):
    s, base = srv
    store = s.store
    dup = b'{"t":"session","id":"a","v":1}\n{"t":"session","id":"a","v":2}\n'
    for month, esc in (("2026-09", b'{"t":"session","id":"b\\u0063"}\n'),            # escaped id value
                       ("2026-10", b'{"\\u0074":"session","id":"b"}\n')):           # escaped depth-1 key
        data = dup + esc
        p = store.month_path(month)
        p.write_bytes(data)
        st, out = _run(harness, tmp_path, data, month + ".ndjson")
        assert st["res"] == 2 and st["skip"] == 2 and out == b""
        assert s.compact_month(month)[0] == "skip"
        assert p.read_bytes() == data                                   # untouched
        assert month in store.cmp_skipped and month not in store.cmp_done  # "skipped", not "done"
        assert store.cmp_skipped[month] == len(data)
        assert not store.compaction_eligible(month)                     # same size: not retried
        p.write_bytes(data + b'{"t":"session","id":"c"}\n')             # e.g. an import changes the size
        assert store.compaction_eligible(month)
        assert s.compact_month(month)[0] == "skip" and store.cmp_skipped[month] == p.stat().st_size
        p.write_bytes(dup + b'{"t":"session","id":"c"}\n')               # import replaces the escaped line
        assert store.compaction_eligible(month)
        assert s.compact_month(month)[0] == "rewrite" and month in store.cmp_done
    # escaped text inside notes is user text: never a skip
    assert compact_ndjson(dup + b'{"t":"session","id":"n","notes":"\\u0041 \\"t\\""}\n')[0] == "rewrite"



# ---------------- Hale PR #6 review: M1 (restored months without trailing \n), N1, N2 ----------------

RESTORE_BODY = (b'{"t":"session","id":"2026-11-03-upper_a","date":"2026-11-03","session":"upper_a"}\n'
                b'{"t":"session","id":"2026-11-04-cardio_a","date":"2026-11-04","session":"cardio_a"}\n'
                b'{"t":"session","id":"2026-11-05-lower_a","date":"2026-11-05","session":"lower_a"}')   # no trailing \n


def test_m1_restore_style_body_keeps_last_record_through_compaction(harness: Path, tmp_path: Path):
    st, out = _run(harness, tmp_path, RESTORE_BODY)
    assert st["rejects"] == 0 and st["survivors"] == 3, st
    final = out if st["res"] == 1 else RESTORE_BODY
    assert rebuild_logs(final) == rebuild_logs(RESTORE_BODY) and len(rebuild_logs(final)) == 3
    assert b"2026-11-05-lower_a" in final
    res, py_out, py_stats = compact_ndjson(RESTORE_BODY)
    assert py_stats["rejects"] == 0
    assert rebuild_logs(py_out if res == "rewrite" else RESTORE_BODY) == rebuild_logs(RESTORE_BODY)
    # a superseded record as the un-terminated tail still resolves to the last line
    dup = RESTORE_BODY + b'\n{"t":"session","id":"2026-11-03-upper_a","date":"2026-11-03","v":2}'
    st, out = _run(harness, tmp_path, dup)
    assert st["rejects"] == 0 and rebuild_logs(out if st["res"] == 1 else dup) == rebuild_logs(dup)
    # a genuinely torn tail is still rejected
    torn = RESTORE_BODY + b'\n{"t":"session","id":"2026-11-06'
    st, out = _run(harness, tmp_path, torn)
    assert st["rejects"] == 1 and rebuild_logs(out) == rebuild_logs(RESTORE_BODY)
    # valid tail without \n and nothing else to do: rewritten once to add the \n, then idempotent
    one = b'{"t":"session","id":"a"}'
    st, out = _run(harness, tmp_path, one)
    assert st["res"] == 1 and out == one + b"\n"
    assert _run(harness, tmp_path, out)[0]["res"] == 0


def test_m1_fuzz_with_valid_record_tail_without_newline(harness: Path, tmp_path: Path):
    rng = random.Random(611)
    checked = 0
    for n in range(200):
        data = _rand_file(rng)
        if data.endswith(b"\n"):
            data = data[:-1]
        if not data or data.endswith(b"\n"):
            continue
        tail = data.rsplit(b"\n", 1)[-1]
        try:
            obj = json.loads(tail.decode())
        except ValueError:
            continue
        if not (isinstance(obj, dict) and isinstance(obj.get("t"), str) and isinstance(obj.get("id"), str)):
            continue
        st, out = _run(harness, tmp_path, data, "v%03d.ndjson" % n)
        res, py_out, _ = compact_ndjson(data)
        assert st["res"] == {"noop": 0, "rewrite": 1, "skip": 2}[res], n
        if res == "skip":
            continue
        final = out if res == "rewrite" else data
        assert rebuild_logs(final) == rebuild_logs(data), n          # the un-terminated last record survives
        if res == "rewrite":
            assert out == py_out and out.endswith(b"\n"), n
        checked += 1
    assert checked > 50


def test_m1_put_restore_normalises_and_append_after_restore_does_not_glue(srv):
    s, base = srv
    st, _, _ = _req(base, "PUT", "/api/log/2026-11", RESTORE_BODY)
    assert st == 200
    assert s.store.month_path("2026-11").read_bytes() == RESTORE_BODY + b"\n"   # PUT adds the missing \n
    st, _, _ = _req(base, "POST", "/api/log/2026-11", b'{"t":"body","id":"2026-11-06-body","date":"2026-11-06"}')
    assert st in (200, 201)
    lines = s.store.month_path("2026-11").read_bytes().decode().splitlines()
    assert len(lines) == 4 and all(isinstance(json.loads(x), dict) for x in lines)
    # a file already stored without \n by an older build: append inserts the \n first
    s.store.month_path("2026-10").write_bytes(RESTORE_BODY.replace(b"2026-11", b"2026-10"))
    st, _, _ = _req(base, "POST", "/api/log/2026-10", b'{"t":"body","id":"2026-10-06-body","date":"2026-10-06"}')
    assert st in (200, 201)
    raw = s.store.month_path("2026-10").read_bytes()
    assert raw.count(b"\n") == 4 and len(rebuild_logs(raw)) == 4
    assert s.compact_month("2026-10")[0] in ("noop", "rewrite")
    assert len(rebuild_logs(s.store.month_path("2026-10").read_bytes())) == 4


def test_n1_buddy_posts_not_busy_during_compaction_but_log_writes_are(srv):
    s, base = srv
    _seed(s.store, "2026-11")
    th = threading.Thread(target=s.compact_month, args=("2026-11", 0.6))
    th.start()
    time.sleep(0.15)
    st, _, _ = _req(base, "POST", "/api/buddy", b'{"event":"set_done"}')
    assert st == 200
    st, _, _ = _req(base, "PUT", "/api/buddy", b'{"rest":false}')
    assert st == 200
    st, _, _ = _req(base, "POST", "/api/log/2026-12", b'{"t":"session","id":"x","date":"2026-12-01"}')
    assert st == 503
    th.join()


def test_n2_n3_n4_firmware_invariants():
    ino = (FW_DIR / "buddy_workout.ino").read_text(encoding="utf-8")
    cmp = (FW_DIR / "buddy_compact.h").read_text(encoding="utf-8")
    scan = _func_body(ino, "static bool hudScanTodayLog(")
    assert "portMAX_DELAY" not in scan and "pdMS_TO_TICKS(100)) != pdTRUE) return false;" in scan
    assert "if (hudScanTodayLog(lt.ymd)) scannedYmd = lt.ymd; else scanBusy = true;" in ino
    assert "int slot = scanBusy ? -1 : hudNudgeDue(&in);" in ino   # N5: no decision on a stale date
    assert 'LittleFS.open(rejp, "a")' in cmp and "CMP_REJ_CAP - have" in cmp          # N3
    wt = _func_body(cmp, "static int cmpWriteTmp(")
    verify = wt[wt.index("uint32_t vcrc"):]
    assert "cmpAbortNow(http0)" in verify                                             # N4
