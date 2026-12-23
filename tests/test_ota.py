"""Slice 7: secure OTA firmware update (Sage phase2/ota.md).

Host C unit tests for buddy_ota_core.h, the mock server's OTA endpoints (the Python reference of the
firmware flow), static invariants on the firmware glue, the SPA's SHA-256 / image checks, and a
360x800 headless E2E of the Backup > Firmware update flow (pinned clock).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from workout.mock_server import (  # noqa: E402
    OTA_ARM_TTL_S, BuddyStore, MockBuddyServer, make_test_image, ota_check_header,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
FW_DIR = REPO_ROOT / "xiao" / "buddy_workout"
HOST = REPO_ROOT / "tests" / "host"
KEY = "ota-secret-key-0123456789abcdef"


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


# ---------------- host C unit tests ----------------
def test_ota_core_host_unit_tests(tmp_path: Path):
    gcc = shutil.which("gcc")
    if not gcc:
        pytest.skip("gcc not available")
    exe = tmp_path / "ota_core_test"
    subprocess.run([gcc, "-std=c99", "-Wall", "-Wextra", "-Werror", "-O1", "-o", str(exe), str(HOST / "ota_core_test.c")], check=True)
    res = subprocess.run([str(exe)], capture_output=True, text=True, timeout=30)
    assert res.returncode == 0, res.stdout + res.stderr
    assert "all checks passed" in res.stdout


# ---------------- mock server ----------------
class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


@pytest.fixture()
def srv(tmp_path: Path):
    s = MockBuddyServer(("127.0.0.1", 0), BuddyStore(tmp_path / "data"), api_key=KEY)
    s.ota.clock = Clock()
    s.ota.reboot_s = 0.0
    th = threading.Thread(target=s.serve_forever, daemon=True)
    th.start()
    yield s
    s.shutdown()
    s.server_close()


def _req(s: MockBuddyServer, method: str, path: str, body: bytes | None = None, key: str | None = KEY,
         ctype: str = "application/json") -> tuple[int, dict, dict]:
    url = f"http://127.0.0.1:{s.server_address[1]}{path}"
    r = urllib.request.Request(url, data=body, method=method)
    if key is not None:
        r.add_header("X-Buddy-Key", key)
    if body is not None:
        r.add_header("Content-Type", ctype)
    try:
        with urllib.request.urlopen(r, timeout=20) as resp:
            raw = resp.read()
            return resp.status, (json.loads(raw) if raw else {}), dict(resp.headers)
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            j = json.loads(raw) if raw else {}
        except ValueError:
            j = {}
        return e.code, j, dict(e.headers)


def _arm(s, img: bytes, *, sha: str | None = None, size: int | None = None, key: str | None = KEY):
    body = json.dumps({"size": len(img) if size is None else size,
                       "sha256": sha or hashlib.sha256(img).hexdigest()}).encode()
    return _req(s, "POST", "/api/ota/arm", body, key=key)


def _upload(s, img: bytes, key: str | None = KEY):
    return _req(s, "POST", "/api/ota", img, key=key, ctype="application/octet-stream")


def test_happy_path_arm_upload_reboot_swaps_slot(srv):
    img = make_test_image(150_000)
    st, j, _ = _req(srv, "GET", "/api/status")
    assert st == 200 and j["ota"] == {"state": "valid", "slot": "app0", "next": "app1", "phase": "idle", "bytes": 0, "size": 0, "last_err": ""}
    fw0 = j["fw"]
    st, j, _ = _arm(srv, img)
    assert (st, j) == (200, {"ok": True, "expires_in": 120, "slot": "app1"})
    assert _req(srv, "GET", "/api/status")[1]["ota"]["phase"] == "armed"
    st, j, _ = _upload(srv, img)
    assert (st, j) == (200, {"ok": True, "rebooting": True, "slot": "app1"})
    st, j, _ = _req(srv, "GET", "/api/status")
    assert j["ota"]["state"] == "valid" and j["ota"]["slot"] == "app1" and j["ota"]["next"] == "app0"
    assert j["fw"] != fw0
    assert srv.ota.images == [img]


@pytest.mark.parametrize("route,body", [("/api/ota/arm", b'{"size":70000,"sha256":"' + b"0" * 64 + b'"}'), ("/api/ota", b"\xe9" * 70000)])
@pytest.mark.parametrize("key", [None, "wrong-key"])
def test_no_or_wrong_key_is_401_on_both_routes(srv, route, body, key):
    st, j, _ = _req(srv, "POST", route, body, key=key)
    assert st == 401
    assert srv.ota.phase == "idle" and not srv.ota.images


def test_upload_without_arm_rejected(srv):
    img = make_test_image(100_000)
    st, j, h = _upload(srv, img)
    assert (st, j["err"]) == (403, "not_armed")
    assert h.get("Connection") == "close"
    assert not srv.ota.images


def test_arm_expires_after_120_s(srv):
    img = make_test_image(100_000)
    assert _arm(srv, img)[0] == 200
    srv.ota.clock.t += OTA_ARM_TTL_S - 0.5
    assert _req(srv, "GET", "/api/status")[1]["ota"]["phase"] == "armed"
    srv.ota.clock.t += 0.5
    assert _req(srv, "GET", "/api/status")[1]["ota"]["phase"] == "idle"
    st, j, _ = _upload(srv, img)
    assert (st, j["err"]) == (403, "arm_expired")
    assert _upload(srv, img)[1]["err"] == "not_armed"     # and the expired arm is gone
    assert not srv.ota.images


def test_arm_is_single_use(srv):
    img = make_test_image(100_000)
    assert _arm(srv, img)[0] == 200
    assert _upload(srv, img)[0] == 200
    st, j, _ = _upload(srv, img)
    assert (st, j["err"]) == (403, "not_armed")
    assert len(srv.ota.images) == 1


def test_failed_attempt_also_consumes_the_arm(srv):
    img = make_test_image(100_000)
    assert _arm(srv, img)[0] == 200
    assert _upload(srv, img[:-1])[1]["err"] == "size_mismatch"
    assert _upload(srv, img)[1]["err"] == "not_armed"


def test_size_mismatch_rejected_before_reading_body(srv):
    img = make_test_image(100_000)
    assert _arm(srv, img, size=100_001)[0] == 200
    st, j, h = _upload(srv, img)
    assert (st, j["err"]) == (400, "size_mismatch") and h.get("Connection") == "close"


def test_sha_mismatch_rejected_and_nothing_installed(srv):
    img = make_test_image(100_000)
    assert _arm(srv, img, sha="ab" * 32)[0] == 200
    st, j, _ = _upload(srv, img)
    assert (st, j["err"]) == (422, "sha_mismatch")
    st, j, _ = _req(srv, "GET", "/api/status")
    assert j["ota"]["slot"] == "app0" and j["ota"]["last_err"] == "sha_mismatch" and j["ota"]["phase"] == "idle"
    assert not srv.ota.images


@pytest.mark.parametrize("kw,err", [
    ({"magic": 0xE8}, "bad_magic"),
    ({"chip": 0x0005}, "wrong_chip"),
    ({"desc": 0x12345678}, "bad_descriptor"),
    ({"project": b"some-other-project"}, "wrong_project"),
    ({"tag": False}, "bad_image"),            # buddy_listen: same generic project_name, no buddy_workout marker -> 422 bad_image
])
def test_wrong_images_rejected_even_with_matching_sha(srv, kw, err):
    img = make_test_image(100_000, **kw)
    srv.ota.last_arm_at = None
    assert _arm(srv, img)[0] == 200
    st, j, _ = _upload(srv, img)
    assert (st, j["err"]) == (422, err)
    assert not srv.ota.images and srv.ota.slot == "app0"


def test_arm_body_validation_and_limits(srv):
    for body in (b"{}", b'{"size":70000}', b'{"size":70000,"sha256":"xyz"}', b'{"size":"7","sha256":"' + b"0" * 64 + b'"}', b"nope"):
        assert _req(srv, "POST", "/api/ota/arm", body)[0] == 400
    assert _arm(srv, b"", size=1000, sha="00" * 32)[0] == 400                    # < 64 KB
    assert _arm(srv, b"", size=0x300001, sha="00" * 32)[:2] == (413, {"err": "too_big"})
    assert _arm(srv, b"", size=70_000, sha="00" * 32)[0] == 200
    st, j, h = _arm(srv, b"", size=70_000, sha="00" * 32)
    assert (st, j["err"], h.get("Retry-After")) == (429, "rate", "10")
    srv.ota.clock.t += 10
    assert _arm(srv, b"", size=70_000, sha="00" * 32)[0] == 200


def test_ota_arm_and_upload_have_no_voice_gate(srv):
    # Voice removed: the mock no longer models a listening state, and arm + upload go straight through.
    img = make_test_image(100_000)
    assert not hasattr(srv, "listening")
    assert _arm(srv, img)[0] == 200
    assert _upload(srv, img)[0] == 200


def test_arm_during_compaction_is_busy_and_writes_are_blocked_while_armed(srv):
    img = make_test_image(100_000)
    srv.compacting = True
    st, j, h = _arm(srv, img)
    assert (st, j["err"], h.get("Retry-After")) == (503, "busy", "3")
    srv.compacting = False
    assert _arm(srv, img)[0] == 200
    line = json.dumps({"t": "session", "id": "2026-12-14-a", "date": "2026-12-14"}).encode()
    st, j, h = _req(srv, "POST", "/api/log/2026-12", line)
    assert (st, j["err"], h.get("Retry-After")) == (503, "ota", "30")
    assert srv.ota.active()
    assert _upload(srv, img)[0] == 200
    st, _, _ = _req(srv, "POST", "/api/log/2026-12", line)
    assert st in (200, 201)


def test_rollback_simulation_keeps_old_slot(srv):
    img = make_test_image(100_000)
    srv.ota.force_unhealthy = True
    assert _arm(srv, img)[0] == 200
    assert _upload(srv, img)[0] == 200
    j = _req(srv, "GET", "/api/status")[1]
    assert j["ota"]["state"] == "rolled_back" and j["ota"]["slot"] == "app0"


def test_python_header_reference_matches_real_build_if_present():
    """The real compiled image (if a local build exists) passes the reference checks and carries the tag."""
    bins = sorted(Path("/tmp").glob("bw-out/buddy_workout.ino.bin"))
    if not bins:
        pytest.skip("no local build output")
    b = bins[0].read_bytes()
    assert ota_check_header(b[:512]) == "ok"
    assert b"DBUDDY-IMG:buddy_workout:v1" in b


# ---------------- firmware static invariants ----------------
def test_slice7_firmware_invariants():
    web = (FW_DIR / "buddy_web.h").read_text()
    ota = (FW_DIR / "buddy_ota.h").read_text()
    ino = (FW_DIR / "buddy_workout.ino").read_text()
    cmp_ = (FW_DIR / "buddy_compact.h").read_text()
    core = (FW_DIR / "buddy_ota_core.h").read_text()
    # routes: both registered, total within max_uri_handlers
    routes = re.findall(r'\{"(/[^"]*)",\s*HTTP_(\w+),', _func_body(web, "static void startHttpServer()"))
    assert ("/api/ota/arm", "POST") in routes and ("/api/ota", "POST") in routes
    assert len(routes) == 24 and "cfg.max_uri_handlers = 24;" in web   # 22 with history delete
    # auth first in both handlers; upload closes the socket on early rejects
    arm = _func_body(ota, "static esp_err_t hOtaArm(")
    up = _func_body(ota, "static esp_err_t hOtaUpload(")
    assert arm.lstrip("{ \n").startswith("if (!requireAuth(req))")
    assert up.index('"Connection", "close"') < up.index("requireAuth(req)") < up.index("otaUploadGate(")
    # only the inactive OTA slot; nothing else written
    assert "esp_ota_get_next_update_partition(nullptr)" in up
    for bad in ("esp_partition_write", "esp_partition_erase", "esp_flash_write", "Update.begin"):
        assert bad not in ota
    # order: header check -> begin -> write; digest + tag + esp_ota_end before set_boot_partition
    assert up.index("otaCheckHeader(") < up.index("esp_ota_begin(") < up.index("esp_ota_write(")
    sb = up.index("esp_ota_set_boot_partition(")
    for before in ("otaDigestEq(got, want)", "otaTagComplete(&tag)", "esp_ota_end(h)", "g_ota_bytes != size"):
        assert up.index(before) < sb, before
    assert "esp_ota_abort(h)" in up
    # rollback
    assert 'extern "C" bool verifyRollbackLater() { return true; }' in ota
    tick = _func_body(ota, "static void otaHealthTick(")
    assert "srOk" not in ota and "bool srOk" not in core   # health no longer needs speech recognition
    assert "otaHealthTick(now, WiFi.status() == WL_CONNECTED)" in ino
    assert "otaHealthOk(" in tick and "esp_ota_mark_app_valid_cancel_rollback()" in tick and "OTA_DEADLINE_MS" in tick
    assert "otaRollback(" in _func_body(ota, "static void otaBootInit()")
    assert "esp_ota_mark_app_invalid_rollback_and_reboot()" in _func_body(ota, "static void otaRollback(")
    assert "#define OTA_DEADLINE_MS 180000u" in core and "#define OTA_ARM_TTL_MS 120000u" in core
    # concurrency: OTA gate first, then compaction; writes 503 while active, compaction stands down / aborts
    gate = _func_body(web, "static bool checkWriteGate(")
    assert gate.lstrip("{ \n").startswith("if (otaActive())") and gate.index("otaActive()") < gate.index("g_compacting")
    assert "otaActive() ||" in _func_body(cmp_, "static bool cmpAbortNow(")
    assert "if (otaActive()) return;" in _func_body(cmp_, "static void compactTick(")
    lp = _func_body(ino, "void loop()")
    assert lp.index("otaHealthTick(") < lp.index("otaLcdTick(now)") < lp.index("compactTick(")
    assert "!otaActive()" in _func_body(web, "static esp_err_t hReactPost(")
    assert '"\\"ota\\":{' in web


def test_slice7_buddy_listen_untouched():
    res = subprocess.run(["git", "diff", "--name-only", "origin/main", "--", "xiao/buddy_listen"], cwd=REPO_ROOT, capture_output=True, text=True)
    if res.returncode != 0:
        pytest.skip("origin/main not available")
    assert res.stdout.strip() == ""


# ---------------- SPA pure logic (node) ----------------
def test_spa_sha256_and_image_check_match_python(tmp_path: Path):
    src = (REPO_ROOT / "workout" / "web" / "src" / "ota.js").read_text()
    pure = src.split("async function otaPick")[0]
    imgs = {"good": make_test_image(70_000), "nohdr": make_test_image(70_000, magic=0), "chip": make_test_image(70_000, chip=5),
            "notag": make_test_image(70_000, tag=False), "small": make_test_image(70_000)[:1000]}
    for k, v in imgs.items():
        (tmp_path / k).write_bytes(v)
    script = pure + r"""
const fs = require('fs'), crypto = require('crypto'), dir = process.argv[1], out = {};
for (const n of [0, 1, 55, 56, 63, 64, 65, 119, 120, 4097]) { const b = crypto.randomBytes(n);
  if (sha256(new Uint8Array(b)) !== crypto.createHash('sha256').update(b).digest('hex')) { console.log('SHA FAIL ' + n); process.exit(1); } }
for (const n of ['good', 'nohdr', 'chip', 'notag', 'small']) { const b = new Uint8Array(fs.readFileSync(dir + '/' + n)); out[n] = [sha256(b), otaCheck(b)]; }
console.log(JSON.stringify(out));
"""
    res = subprocess.run(["node", "-e", script, str(tmp_path)], capture_output=True, text=True, timeout=60)
    assert res.returncode == 0, res.stdout + res.stderr
    out = json.loads(res.stdout)
    for k, v in imgs.items():
        assert out[k][0] == hashlib.sha256(v).hexdigest()
    assert out["good"][1] == ""
    assert out["nohdr"][1].startswith("Not an app image")
    assert out["chip"][1] == "Built for a different chip"
    assert out["notag"][1] == "Not a Buddy Workout firmware"
    assert out["small"][1] == "File too small for a Buddy firmware"


# ---------------- 360x800 E2E ----------------
NODE_E2E = r"""
const { spawn } = require('child_process');
const fs = require('fs');
const [baseUrl, good, bad, shots] = process.argv.slice(1);
const sleep = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const chrome = require(process.env.BUDDY_CHROME_HELPER).launchChrome();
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
  ws.onmessage = ev => { const msg = JSON.parse(ev.data);
    if (msg.method === 'Runtime.exceptionThrown') pageErrors.push(msg.params.exceptionDetails.text);
    if (msg.id && pending.has(msg.id)) { const { res, rej } = pending.get(msg.id); pending.delete(msg.id); if (msg.error) rej(new Error(msg.error.message)); else res(msg.result); } };
  const send = (method, params = {}) => new Promise((res, rej) => { const id = nextId++; pending.set(id, { res, rej }); ws.send(JSON.stringify({ id, method, params })); });
  const evalJs = async (expression) => { const r = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true }); if (r.exceptionDetails) throw new Error('JS exception: ' + JSON.stringify(r.exceptionDetails)); return r.result.value; };
  const step = async (name, js) => { const v = await evalJs('(async () => { const T = window.__BUDDY_TEST__, S = T.S, wait = ms => new Promise(r => setTimeout(r, ms)), $ = s => document.querySelector(s); ' + js + ' })()'); if (v !== 'ok') throw new Error(name + ': ' + v); };
  const shot = async (name) => { if (!shots) return; await evalJs("(() => { const T = window.__BUDDY_TEST__; T.S.toast = null; T.render(); const c = document.querySelector('#ota'); if (c) c.scrollIntoView({ block: 'center' }); return 1; })()"); await sleep(150);
    const r = await send('Page.captureScreenshot', { format: 'png' }); fs.writeFileSync(shots + '/' + name + '.png', Buffer.from(r.data, 'base64')); };
  const pick = async (file) => { const doc = await send('DOM.getDocument', {}); const q = await send('DOM.querySelector', { nodeId: doc.root.nodeId, selector: 'input[data-c=otafile]' });
    if (!q.nodeId) throw new Error('no file input'); await send('DOM.setFileInputFiles', { nodeId: q.nodeId, files: [file] }); };
  try {
    await send('Page.enable'); await send('Runtime.enable'); await send('DOM.enable');
    await send('Emulation.setDeviceMetricsOverride', { width: 360, height: 800, deviceScaleFactor: 2, mobile: true });
    await send('Page.addScriptToEvaluateOnNewDocument', { source: 'window.__BUDDY_TEST__ = Object.assign(window.__BUDDY_TEST__ || {}, { now: () => 1797386400000 });' });
    await send('Page.navigate', { url: baseUrl + '/' }); await sleep(600);
    await step('pair', "const pin = $('#pin'); pin.value = '482913'; pin.dispatchEvent(new Event('input', { bubbles: true })); $('#pairgo').click();{let c=false;for(let j=0;j<60;j++){const b=document.querySelector('[data-a=pfpick][data-v=p1]');if(b){b.click();c=true;break}await new Promise(r=>setTimeout(r,50))}} for (let i = 0; i < 60 && !T.DB.logsLoaded; i++) await wait(50); return T.DB.logsLoaded ? 'ok' : 'not-loaded';");
    await step('backup', "T.act.tab('settings'); T.act.setv('backup'); for (let i = 0; i < 40 && !(S.status && S.status.ota); i++) await wait(50); T.render(); return $('#ota') && /Firmware update/.test($('#ota').textContent) && $('#ota .pill.ok').textContent === 'app0' ? 'ok' : 'no-card';");
    await shot('spa-ota-card-idle-360x800');
    // wrong image: caught in the browser before arming
    await pick(bad);
    await step('bad', "for (let i = 0; i < 100 && !(S.ota && S.ota.st === 'err'); i++) await wait(50); return S.ota && S.ota.msg === 'Not a Buddy Workout firmware' && $('#ota [role=alert]') ? 'ok' : JSON.stringify(S.ota);");
    await shot('spa-ota-wrong-image-360x800');
    await pick(good);
    await step('ready', "for (let i = 0; i < 200 && !(S.ota && S.ota.st === 'ready'); i++) await wait(50); return S.ota.st === 'ready' && /^[0-9a-f]{64}$/.test(S.ota.sha) && $('[data-a=otago]') ? 'ok' : JSON.stringify(S.ota.st);");
    await shot('spa-ota-ready-360x800');
    await step('go', "$('[data-a=otago]').click(); for (let i = 0; i < 400 && !(S.ota.st === 'up' && S.ota.pct >= 20); i++) await wait(10); return S.ota.st === 'up' && S.ota.pct < 100 && $('#otam') ? 'ok' : S.ota.st + ' ' + S.ota.pct;");
    await shot('spa-ota-uploading-360x800');
    await step('done', "for (let i = 0; i < 300 && S.ota.st !== 'done' && S.ota.st !== 'err'; i++) await wait(50); return S.ota.st === 'done' && /^Updated/.test(S.ota.msg) && S.status.ota.slot === 'app1' ? 'ok' : S.ota.st + ' ' + S.ota.msg;");
    await shot('spa-ota-done-360x800');
    // health check fails on the device -> rolled back, reported in the card
    await evalJs("fetch('/__test__/ota_unhealthy', { method: 'POST' }).then(r => r.status)");
    await pick(good);
    await step('rb', "for (let i = 0; i < 200 && S.ota.st !== 'ready'; i++) await wait(50); $('[data-a=otago]').click(); for (let i = 0; i < 400 && S.ota.st !== 'err' && S.ota.st !== 'done'; i++) await wait(50); return S.ota.st === 'err' && /rolled back/.test(S.ota.msg) && $('#ota .pill.bad') ? 'ok' : S.ota.st + ' ' + S.ota.msg;");
    await shot('spa-ota-rolled-back-360x800');
    if (pageErrors.length) throw new Error('Page errors: ' + pageErrors.join('; '));
    console.log('SLICE7_E2E_OK');
  } finally { ws.close(); chrome.cleanup(); }
})().catch(e => { console.error(e); process.exit(1); });
"""


def test_slice7_spa_update_flow_e2e(tmp_path: Path):
    if not shutil.which("google-chrome"):
        pytest.skip("google-chrome not available")
    subprocess.run(["node", str(REPO_ROOT / "workout" / "web" / "src" / "build.mjs")], cwd=str(REPO_ROOT), check=True, capture_output=True)
    html = REPO_ROOT / "workout" / "web" / "dist" / "index.html"
    s = MockBuddyServer(("127.0.0.1", 0), BuddyStore(tmp_path / "data"), index_html=html, pin="482913", api_key="k" * 32)
    s.ota.reboot_s = 1.0
    s.ota.arm_gap_s = 0.0
    s.ota_throttle_s = 0.006
    s.test_hooks = {"/__test__/ota_unhealthy": lambda: setattr(s.ota, "force_unhealthy", True)}
    th = threading.Thread(target=s.serve_forever, daemon=True)
    th.start()
    good = tmp_path / "buddy_workout.ino.bin"
    good.write_bytes(make_test_image(3_000_000))
    bad = tmp_path / "buddy_listen.ino.bin"
    bad.write_bytes(make_test_image(300_000, tag=False))
    shots = os.environ.get("SLICE7_SHOTS", "")
    try:
        res = subprocess.run(["node", "-e", NODE_E2E, f"http://127.0.0.1:{s.server_address[1]}", str(good), str(bad), shots],
                             capture_output=True, text=True, timeout=120, env=dict(os.environ))
        assert res.returncode == 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        assert "SLICE7_E2E_OK" in res.stdout
        assert len(s.ota.images) == 2 and s.ota.images[0] == good.read_bytes()
        assert s.ota.slot == "app1" and s.ota.state == "rolled_back"
    finally:
        s.shutdown()
        s.server_close()


# ---------------- Sage checks on PR #7 ----------------
def test_marker_missing_or_partial_at_end_is_422_bad_image(srv):
    from workout.mock_server import OTA_IMG_TAG, ota_tag_scan
    cases = []
    cases.append(make_test_image(100_000, tag=False))                       # no marker at all
    for keep in (1, 5, len(OTA_IMG_TAG) - 1):                               # partial marker at the very end
        b = bytearray(make_test_image(100_000, tag=False))
        b[-keep:] = OTA_IMG_TAG[:keep]
        cases.append(bytes(b))
    for img in cases:
        srv.ota.last_arm_at = None
        assert _arm(srv, img)[0] == 200
        st, j, h = _upload(srv, img)
        assert (st, j["err"]) == (422, "bad_image")
        assert h.get("Connection") == "close"
    assert not srv.ota.images and srv.ota.slot == "app0"
    # marker split across the 512 B first read and 4 KB chunk boundaries is found (every split offset)
    for B in (512, 4096, 8192):
        for k in range(1, len(OTA_IMG_TAG)):
            b = bytearray(make_test_image(100_000, tag=False))
            b[B - k:B - k + len(OTA_IMG_TAG)] = OTA_IMG_TAG
            chunks = [bytes(b[:512])] + [bytes(b[o:o + 4096]) for o in range(512, len(b), 4096)]
            assert ota_tag_scan(chunks), (B, k)
            assert b"".join(chunks) == bytes(b)
    assert not ota_tag_scan([cases[0][:512], cases[0][512:]])


def test_rollback_deadline_timer_armed_before_wifi_connect():
    """Sage check 2: the 180 s rollback deadline is an esp_timer one-shot armed at the start of setup(),
    before Wi-Fi connect begins, so a hang while connecting still rolls back."""
    ino = (FW_DIR / "buddy_workout.ino").read_text()
    ota = (FW_DIR / "buddy_ota.h").read_text()
    setup = _func_body(ino, "void setup()")
    assert "otaBootInit();" in setup
    i_init = setup.index("otaBootInit();")
    for later in ("WiFi.mode(", "startWifiNonBlocking(", "startHttpServer(", "i2s.begin(", "storeInit("):
        assert i_init < setup.index(later), later
    assert setup.lstrip("{ \n").startswith("otaBootInit();")
    assert "otaBootInit()" not in _func_body(ino, "void loop()")
    boot = _func_body(ota, "static void otaBootInit()")
    assert "esp_timer_create(" in boot and "esp_timer_start_once(g_ota_deadline_timer" in boot
    assert "OTA_DEADLINE_MS - now" in boot                     # 180 s counted from reset
    cb = _func_body(ota, "static void otaDeadlineCb(")
    assert "g_ota_pending_verify" in cb and "otaRollback(" in cb   # fires independently of loop()
    assert "esp_ota_mark_app_invalid_rollback_and_reboot()" in _func_body(ota, "static void otaRollback(")
    assert "a.dispatch_method = ESP_TIMER_TASK;" in boot


# ---------------- Hale PR #7 review: S1 + nits ----------------
def test_s1_softap_does_not_satisfy_health_check():
    ino = (FW_DIR / "buddy_workout.ino").read_text()
    calls = [c for c in re.findall(r"otaHealthTick\(([^;]*)\);", ino) if "now" in c]
    assert len(calls) == 1, calls
    assert "g_softap_active" not in calls[0], calls[0]
    assert "WiFi.status() == WL_CONNECTED" in calls[0]
    tick = _func_body((FW_DIR / "buddy_ota.h").read_text(), "static void otaHealthTick(")
    assert "g_softap_active" not in tick


def test_n1_s2_flag_clear_then_mark_valid_then_stop_timer_only_on_success():
    """N1: the flag is cleared before mark-valid (a callback in the gap sees it false).
    S2: the deadline timer is stopped only after mark-valid succeeds; the failure path never stops it."""
    tick = _func_body((FW_DIR / "buddy_ota.h").read_text(), "static void otaHealthTick(")
    clear = tick.index("g_ota_pending_verify = false;")
    mark = tick.index("esp_ota_mark_app_valid_cancel_rollback()")
    stop = tick.index("esp_timer_stop(g_ota_deadline_timer)")
    assert clear < mark < stop
    assert tick.count("esp_timer_stop(") == 1
    ok_branch = tick[mark:tick.index("} else {", mark)]
    fail_branch = tick[tick.index("} else {", mark):tick.index("return;", tick.index("} else {", mark))]
    assert "esp_timer_stop(" in ok_branch
    assert "esp_timer_stop(" not in fail_branch
    assert "g_ota_pending_verify = true;" in fail_branch
    assert "esp_timer_stop(" not in tick[:mark]          # nothing stops the timer before mark-valid


def test_n3_sequential_writes_erase():
    up = _func_body((FW_DIR / "buddy_ota.h").read_text(), "static esp_err_t hOtaUpload(")
    assert "esp_ota_begin(next, OTA_WITH_SEQUENTIAL_WRITES, &h)" in up
    assert up.index("otaCheckHeader(") < up.index("esp_ota_begin(")


def test_n6_no_serial_output_before_serial_begin():
    ota = (FW_DIR / "buddy_ota.h").read_text()
    assert not re.search(r"Serial.(print|write)", _func_body(ota, "static void otaBootInit()"))
    setup = _func_body((FW_DIR / "buddy_workout.ino").read_text(), "void setup()")
    assert setup.index("otaBootInit();") < setup.index("Serial.begin(") < setup.index("otaLogBoot();")


def test_n4_arm_while_pending_verify_is_409_pending(srv):
    img = make_test_image(100_000)
    srv.ota.state = "pending"
    st, j, _ = _arm(srv, img)
    assert (st, j["err"]) == (409, "pending")
    assert not srv.ota.armed
    srv.ota.state = "valid"
    assert _arm(srv, img)[0] == 200


def test_n4_firmware_arm_refuses_pending():
    arm = _func_body((FW_DIR / "buddy_ota.h").read_text(), "static esp_err_t hOtaArm(")
    assert "if (g_ota_pending_verify)" in arm and "pending" in arm
    assert arm.index("requireAuth(req)") < arm.index("g_ota_pending_verify") < arm.index("otaArmTry(")


def _raw(s, path, headers):
    import http.client
    c = http.client.HTTPConnection("127.0.0.1", s.server_address[1], timeout=20)
    body = b'{"size":100000,"sha256":"' + b"0" * 64 + b'"}' if path.endswith("arm") else b"\xe9" * 100000
    c.request("POST", path, body=body, headers=headers)
    r = c.getresponse()
    out = (r.status, r.read())
    c.close()
    return out


@pytest.mark.parametrize("route", ["/api/ota/arm", "/api/ota"])
@pytest.mark.parametrize("where", ["query", "other_header", "authorization"])
def test_n5_key_in_query_or_other_header_is_rejected(srv, route, where):
    img = make_test_image(100_000)
    assert _arm(srv, img)[0] == 200          # a valid arm exists, so only auth can reject the upload
    path, headers = route, {"Content-Type": "application/json"}
    if where == "query":
        path = route + "?X-Buddy-Key=" + KEY + "&key=" + KEY
    elif where == "other_header":
        headers["X-Api-Key"] = KEY
    else:
        headers["Authorization"] = "Bearer " + KEY
    st, _ = _raw(srv, path, headers)
    assert st == 401
    assert srv.ota.armed                     # the arm was neither used nor replaced
    assert not srv.ota.images


def test_n2_spa_error_messages():
    src = (REPO_ROOT / "workout" / "web" / "src" / "ota.js").read_text()
    for k in ("bad_image", "short_body", "ota_begin", "recv", "pending"):
        assert re.search(r"[,{]" + k + r":'", src), k


# ---------------- OTA follow-ups ----------------
def test_followup1_no_serial_print_before_serial_begin_on_third_boot_rollback():
    """The 3rd-boot rollback runs inside otaBootInit(), before Serial.begin. otaRollback() may only
    print once otaLogBoot() (called after Serial.begin) has marked Serial ready."""
    ota = (FW_DIR / "buddy_ota.h").read_text()
    rb = _func_body(ota, "static void otaRollback(")
    prints = [m.start() for m in re.finditer(r"Serial\.(print|write)", rb)]
    assert prints, "rollback line removed entirely? keep it for the post-Serial paths"
    guard = rb.find("if (g_ota_serial_ready)")
    assert guard != -1 and all(guard < i for i in prints), "Serial print in otaRollback not guarded by g_ota_serial_ready"
    assert re.search(r"static bool g_ota_serial_ready = false;", ota)
    # the guard adds no delay/blocking before the rollback itself
    assert "delay(" not in rb and "flush(" not in rb
    # ready flag is set in otaLogBoot, which setup() calls only after Serial.begin
    log = _func_body(ota, "static void otaLogBoot()")
    assert "g_ota_serial_ready = true;" in log
    setup = _func_body((FW_DIR / "buddy_workout.ino").read_text(), "void setup()")
    assert setup.index("otaBootInit();") < setup.index("Serial.begin(") < setup.index("otaLogBoot();")
    assert "otaRollback(" in _func_body(ota, "static void otaBootInit()")
    assert "g_ota_serial_ready" not in _func_body(ota, "static void otaBootInit()")


def test_followup2_rearm_deadline_when_inactive_after_failed_mark_valid():
    """If the one-shot deadline fired between clearing the flag and a failed mark-valid, the failure
    path must re-arm it (it is no longer active) so the restored pending flag still has a deadline."""
    tick = _func_body((FW_DIR / "buddy_ota.h").read_text(), "static void otaHealthTick(")
    mark = tick.index("esp_ota_mark_app_valid_cancel_rollback()")
    fail = tick[tick.index("} else {", mark):tick.index("return;", tick.index("} else {", mark))]
    restore = fail.index("g_ota_pending_verify = true;")
    active = fail.index("!esp_timer_is_active(g_ota_deadline_timer)")
    rearm = fail.index("esp_timer_start_once(g_ota_deadline_timer")
    assert restore < active < rearm
    assert "g_ota_deadline_timer &&" in fail          # never touch a timer that was not created
    assert "otaDeadlineRearmMs(now)" in fail
    core = (FW_DIR / "buddy_ota_core.h").read_text()
    assert "static inline uint32_t otaDeadlineRearmMs(" in core and "#define OTA_REARM_MIN_MS 1000u" in core
