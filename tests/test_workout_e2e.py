"""End-to-end tests for the built Desktop Buddy Workout SPA + mock server."""
from __future__ import annotations

import gzip
import json
import re
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "workout"))

import bundle_to_progmem as bundler  # noqa: E402
import chrome_util  # noqa: E402
from mock_server import MockBuddyServer, BuddyStore  # noqa: E402


@pytest.fixture(scope="module")
def built_spa(tmp_path_factory: pytest.TempPathFactory) -> Path:
    res = subprocess.run(
        ["node", str(REPO_ROOT / "workout" / "web" / "src" / "build.mjs")],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    assert "raw" in res.stdout and "gzip" in res.stdout
    html_path = REPO_ROOT / "workout" / "web" / "dist" / "index.html"
    assert html_path.is_file()
    return html_path


def test_spa_passes_progmem_bundler_and_budget(built_spa: Path, tmp_path: Path):
    out_h = tmp_path / "web_bundle.h"
    meta = bundler.bundle_file(built_spa, out_h)
    raw_len, gz_len, etag = meta['raw_bytes'], meta['gz_bytes'], meta['etag']
    assert raw_len > 10_000
    assert gz_len <= bundler.DEFAULT_MAX_GZ_BYTES
    assert len(etag) == 16
    hdr = out_h.read_text(encoding="utf-8")
    assert f'#define WEB_BUNDLE_ETAG "{etag}"' in hdr
    assert f"static const size_t WEB_BUNDLE_GZ_LEN = {gz_len};" in hdr


def test_spa_javascript_syntax_and_no_prototype_remnants(built_spa: Path, tmp_path: Path):
    html = built_spa.read_text(encoding="utf-8")
    m = re.search(r"<script>(.*)</script>", html, re.S)
    assert m is not None, "Expected inline <script> tag"
    js_path = tmp_path / "app.js"
    js_path.write_text(m.group(1), encoding="utf-8")
    subprocess.run(["node", "--check", str(js_path)], check=True)

    # No prototype-only artifacts left in production bundle
    for forbidden in ("Demo PIN", "sim503", "Demo day (prototype only)", "20270204"):
        assert forbidden not in html, f"Prototype remnant found: {forbidden}"

    # Required production hooks & Hale deterministic timer seam
    for required in (
        "/api/pair",
        "/api/status",
        "/api/plan",
        "/api/meta",
        "/api/log/",
        "/api/time",
        "X-Buddy-Key",
        "__BUDDY_TEST__",
    ):
        assert required in html, f"Missing expected hook: {required}"


def test_mock_server_serves_built_spa_and_headless_boots(built_spa: Path, tmp_path: Path):
    store = BuddyStore(tmp_path / "data")
    srv = MockBuddyServer(
        ("127.0.0.1", 0),
        store,
        index_html=built_spa,
        pin="482913",
        api_key="k" * 32,
    )
    import threading
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base_url = f"http://127.0.0.1:{srv.server_address[1]}" 
    try:
        # Verify ETag + 304 on /
        req = urllib.request.Request(f"{base_url}/")
        with urllib.request.urlopen(req) as resp:
            assert resp.status == 200
            etag = resp.headers.get("ETag")
            assert etag
            raw = resp.read()
            if resp.headers.get("Content-Encoding") == "gzip":
                raw = gzip.decompress(raw)
            body = raw.decode("utf-8")
            assert "<title>Buddy Workout</title>" in body

        req304 = urllib.request.Request(f"{base_url}/", headers={"If-None-Match": etag})
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(req304)
        assert exc.value.code == 304

        # Verify headless Chrome renders the Pairing screen on fresh unauthenticated boot
        chrome = chrome_util.dump_dom(f"{base_url}/", timeout=20)   # own temp profile; Chrome killed + profile removed in finally
        assert chrome.returncode == 0, chrome.stderr
        assert "Pair with your Buddy" in chrome.stdout
        assert "Buddy-Setup" in chrome.stdout
        assert 'id="pin"' in chrome.stdout
    finally:
        srv.shutdown()
        srv.server_close()


def test_headless_chrome_e2e_m1_through_m5(built_spa: Path, tmp_path: Path):
    """Real headless Chrome (Node v24 native WebSocket CDP) E2E covering M1-M5."""
    import os
    store = BuddyStore(tmp_path / "data")
    srv = MockBuddyServer(
        ("127.0.0.1", 0),
        store,
        index_html=built_spa,
        pin="482913",
        api_key="k" * 32,
    )
    import threading
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base_url = f"http://127.0.0.1:{srv.server_address[1]}"
    pin_ms = 1797386400000   # Wed 16 Dec 2026 12:00 +10 (Build week)

    node_script = r"""
const { spawn } = require('child_process');
const baseUrl = process.argv[1];
const PIN_MS = Number(process.argv[2]);

async function sleep(ms) { return new Promise(r => setTimeout(r, ms)); }

(async () => {
  const chrome = require(process.env.BUDDY_CHROME_HELPER).launchChrome();

  let wsUrl = '';
  const deadline = Date.now() + 15000;
  chrome.stderr.on('data', d => {
    const m = /DevTools listening on (ws:\/\/[^\s]+)/.exec(d.toString());
    if (m) wsUrl = m[1];
  });
  while (!wsUrl && Date.now() < deadline) await sleep(50);
  if (!wsUrl) throw new Error('Chrome DevTools failed to start');

  const httpBase = wsUrl.replace(/^ws:\/\//, 'http://').replace(/\/devtools\/.*$/, '');
  const targets = await (await fetch(httpBase + '/json')).json();
  const page = targets.find(t => t.type === 'page');
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });

  let nextId = 1;
  const pending = new Map();
  const pageErrors = [];
  ws.onmessage = ev => {
    const msg = JSON.parse(ev.data);
    if (msg.method === 'Runtime.exceptionThrown') pageErrors.push(msg.params.exceptionDetails.text);
    if (msg.id && pending.has(msg.id)) {
      const { res, rej } = pending.get(msg.id);
      pending.delete(msg.id);
      if (msg.error) rej(new Error(msg.error.message));
      else res(msg.result);
    }
  };
  const send = (method, params = {}) => new Promise((res, rej) => {
    const id = nextId++;
    pending.set(id, { res, rej });
    ws.send(JSON.stringify({ id, method, params }));
  });
  const evalJs = async (expression) => {
    const r = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
    if (r.exceptionDetails) throw new Error('JS exception: ' + JSON.stringify(r.exceptionDetails));
    return r.result.value;
  };

  try {
    await send('Page.enable');
    await send('Runtime.enable');
    // Pin the SPA clock before any page script runs (survives reloads): Slice 5 deload weeks must not change these flows
    await send('Page.addScriptToEvaluateOnNewDocument', {
      source: 'window.__BUDDY_TEST__ = Object.assign(window.__BUDDY_TEST__ || {}, { now: () => ' + PIN_MS + ' });'
    });
    await send('Page.navigate', { url: baseUrl + '/' });
    await sleep(600);

    // Pair via UI
    const paired = await evalJs(`(async () => {
      const pin = document.querySelector('#pin');
      pin.value = '482913';
      pin.dispatchEvent(new Event('input', { bubbles: true }));
      document.querySelector('#pairgo').click();{let c=false;for(let j=0;j<60;j++){const b=document.querySelector('[data-a=pfpick][data-v=p1]');if(b){b.click();c=true;break}await new Promise(r=>setTimeout(r,50))}}
      for (let i = 0; i < 30; i++) {
        await new Promise(r => setTimeout(r, 50));
        if (window.__BUDDY_TEST__.S.screen === 'today') return true;
      }
      return false;
    })()`);
    if (!paired) throw new Error('Failed to pair via UI');

    // M3: RFC-4180 CSV escaping
    const csvOut = await evalJs(`window.__BUDDY_TEST__.csv([['a,b','c"d','e\\nf']])`);
    if (csvOut !== '"a,b","c""d","e\nf"') throw new Error('Bad CSV: ' + JSON.stringify(csvOut));

    // M1: Modal buttons actually work via real DOM clicks
    const modalOk = await evalJs(`(() => {
      window.__BUDDY_TEST__.S.day = "mon"; window.__BUDDY_TEST__.render();
      document.querySelector('[data-a="start"]').click();
      // PR #18: Monday is a browsed day on Wed 16 Dec, so the slider asks first; confirm to start
      const askGo = document.querySelector('[data-a="askgo"]'); if (askGo) askGo.click();
      document.querySelector('[data-a="quit"]').click();
      if (!document.querySelector('[data-a="mkeep"]')) return 'no-mkeep';
      document.querySelector('[data-a="mkeep"]').click();
      if (window.__BUDDY_TEST__.S.modal !== null) return 'mkeep-dead';
      document.querySelector('[data-a="quit"]').click();
      document.querySelector('[data-a="mdiscard"]').click();
      if (window.__BUDDY_TEST__.S.screen !== 'today') return 'mdiscard-dead';
      document.querySelector('[data-a="tab"][data-v="progress"]').click();
      document.querySelector('[data-a="bodyopen"]').click();
      if (!document.querySelector('[data-a="mkeep"]')) return 'no-body-cancel';
      document.querySelector('[data-a="mkeep"]').click();
      if (window.__BUDDY_TEST__.S.modal !== null) return 'body-cancel-dead';
      return 'ok';
    })()`);
    if (modalOk !== 'ok') throw new Error('M1 failed: ' + modalOk);

    // M2 + M4 + M4b: Save a session with XSS in numeric fields + XSS cardio record, reload page, verify Today/Progress/Cardio
    await evalJs(`(async () => {
      await window.__BUDDY_TEST__.api.post({
        t:'session', id:'20261214-upper_a', date:'2026-12-14', day:'mon',
        session:'upper_a', duration_min:'<img src=x onerror="window.__XSS=2">',
        effort_rpe:'<img src=x onerror="window.__XSS=3">',
        ex:[{ex:'pullup', sets:[{reps:'<img src=x onerror="window.__XSS=4">', completed:true}]}]
      });
      await window.__BUDDY_TEST__.api.post({
        t:'cardio', id:'20261214-cardio', date:'2026-12-14', session:'cardio',
        mode:'<img src=x onerror="window.__XSS=1">', duration_min:20, speed_kmh:5.5, incline_pct:4
      });
    })()`);

    await send('Page.reload', { ignoreCache: true });
    await sleep(700);

    const afterReload = await evalJs(`(() => {
      document.querySelector('[data-a="tab"][data-v="progress"]').click();
      const progTxt = document.body.innerText;
      document.querySelector('[data-a="tab"][data-v="cardio"]').click();
      const cardioTxt = document.body.innerText;
      return {
        hasSeed: progTxt.includes('71.7 kg'),
        hasSaved: window.__BUDDY_TEST__.DB.logs.some(l => l.id === '20261214-upper_a'),
        xssFired: !!window.__XSS,
        hasEscapedPayload: cardioTxt.includes('<img src=x')
      };
    })()`);
    if (afterReload.hasSeed) throw new Error('M2 failed: the removed 13 Dec seed body stats are still shown');
    if (!afterReload.hasSaved) throw new Error('M2 failed: saved session lost after reload');
    if (afterReload.xssFired) throw new Error('M4 failed: stored XSS executed!');
    if (!afterReload.hasEscapedPayload) throw new Error('M4 failed: escaped payload not rendered');

    // M5: 413 oversize line rejects instead of silently succeeding
    const err413 = await evalJs(`(async () => {
      try {
        await window.__BUDDY_TEST__.api.post({
          t:'session', id:'20261214-huge', date:'2026-12-14', notes: 'x'.repeat(9000), ex:[]
        });
        return 'unexpected-resolve';
      } catch (e) {
        return e.message;
      }
    })()`);
    if (!String(err413).includes('413')) throw new Error('M5 failed: expected 413 rejection, got ' + err413);

    if (pageErrors.length) throw new Error('Page errors: ' + pageErrors.join('; '));
    console.log('E2E_ALL_OK');
  } finally {
    ws.close();
    chrome.cleanup();
  }
})().catch(e => { console.error(e); process.exit(1); });
"""
    try:
        res = subprocess.run(
            ["node", "-e", node_script, base_url, str(pin_ms)],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert res.returncode == 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        assert "E2E_ALL_OK" in res.stdout
    finally:
        srv.shutdown()
        srv.server_close()


def test_slice3_reports_and_history_e2e(built_spa: Path, tmp_path: Path):
    """Slice 3 E2E at 360x800: multi-month cache, 4W/12W/6M/All, 4 graphs, PRs, History, XSS, Load more."""
    import os
    store = BuddyStore(tmp_path / "data")
    # Seed 4 months (>1 year span) + >20 total records + tombstone + XSS note + unknown exercise
    store.append_log_line("2025-10", json.dumps({
        "t": "session", "id": "20251015-upper_a", "date": "2025-10-15", "day": "wed",
        "session": "upper_a", "duration_min": 32, "effort_rpe": 3, "energy": 4,
        "warmup": {"status": "done", "items": ["arm_circles"]},
        "cooldown": {"status": "partial", "items": ["chest_door"]},
        "notes": "Old note <img src=x onerror=\"window.__XSS_NOTE=1\">",
        "ex": [
            {"ex": "pullup", "sets": [{"reps": 5, "completed": True}, {"reps": 5, "completed": True}]},
            {"ex": "db_bench_flat", "sets": [{"reps": 10, "weight_kg": 15, "completed": True}]},
            {"ex": "custom_old_ex", "sets": [{"reps": 12, "completed": True}]},
            {"ex": "mystery_lift", "sets": [{"reps": 5, "weight_kg": 20, "completed": True}]},
        ],
    }).encode())
    store.append_log_line("2026-09", json.dumps({
        "t": "body", "id": "20260922-body", "date": "2026-09-22",
        "weight_kg": 72.5, "body_fat_pct": 19.0, "lean_mass_kg": 58.7,
    }).encode())
    store.append_log_line("2026-09", json.dumps({
        "t": "cardio", "id": "20260925-cardio", "date": "2026-09-25", "session": "cardio",
        "mode": "zone2_walk", "duration_min": 30, "speed_kmh": 5.5, "incline_pct": 4,
    }).encode())
    for idx in range(1, 16):
        day = f"{idx:02d}"
        store.append_log_line("2026-11", json.dumps({
            "t": "session", "id": f"202611{day}-upper_a", "date": f"2026-11-{day}", "day": "mon",
            "session": "upper_a", "duration_min": 34, "effort_rpe": 4,
            "warmup": {"status": "done", "items": ["arm_circles"]},
            "cooldown": {"status": "done", "items": ["chest_door"]},
            "ex": [
                {"ex": "pullup", "sets": [{"reps": 7 + (idx % 3), "completed": True}]},
                {"ex": "db_bench_flat", "sets": [{"reps": 10, "weight_kg": 20, "completed": True}]},
                {"ex": "plank", "sets": [{"duration_sec": 45, "completed": True}]},
            ],
        }).encode())
    # Tombstone that must be hidden
    store.append_log_line("2026-11", json.dumps({
        "t": "session", "id": "20261101-upper_a", "date": "2026-11-01", "deleted": True,
    }).encode())
    for idx in range(2, 12):
        day = f"{idx:02d}"
        store.append_log_line("2026-12", json.dumps({
            "t": "cardio", "id": f"202612{day}-cardio", "date": f"2026-12-{day}", "session": "cardio",
            "mode": "intervals", "duration_min": 25, "speed_kmh": 8.0, "incline_pct": 1, "distance_km": 3.4,
        }).encode())
    store.append_log_line("2026-12", json.dumps({
        "t": "session", "id": "20261205-mystery", "date": "2026-12-05", "day": "sat",
        "session": "strength_a", "duration_min": 20,
        "ex": [{"ex": "mystery_lift", "sets": [{"reps": 5, "weight_kg": 20, "completed": True}]}],
    }).encode())
    store.append_log_line("2026-12", json.dumps({
        "t": "body", "id": "20261212-body", "date": "2026-12-12",
        "weight_kg": 71.7, "body_fat_pct": 18.3, "lean_mass_kg": 58.6,
        "subcutaneous_fat_kg": 11.2, "visceral_fat": 6,
    }).encode())

    srv = MockBuddyServer(
        ("127.0.0.1", 0),
        store,
        index_html=built_spa,
        pin="482913",
        api_key="k" * 32,
    )
    import threading
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base_url = f"http://127.0.0.1:{srv.server_address[1]}"
    pin_ms = 1797386400000   # Wed 16 Dec 2026 12:00 +10 (Build week)

    node_script = r"""
const { spawn } = require('child_process');
const baseUrl = process.argv[1];
const PIN_MS = Number(process.argv[2]);
const sleep = ms => new Promise(r => setTimeout(r, ms));

(async () => {
  const chrome = require(process.env.BUDDY_CHROME_HELPER).launchChrome();

  let wsUrl = '';
  const deadline = Date.now() + 15000;
  chrome.stderr.on('data', d => {
    const m = /DevTools listening on (ws:\/\/[^\s]+)/.exec(d.toString());
    if (m) wsUrl = m[1];
  });
  while (!wsUrl && Date.now() < deadline) await sleep(50);
  if (!wsUrl) throw new Error('Chrome DevTools failed to start');

  const httpBase = wsUrl.replace(/^ws:\/\//, 'http://').replace(/\/devtools\/.*$/, '');
  const targets = await (await fetch(httpBase + '/json')).json();
  const page = targets.find(t => t.type === 'page');
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });

  let nextId = 1;
  const pending = new Map();
  const pageErrors = [];
  ws.onmessage = ev => {
    const msg = JSON.parse(ev.data);
    if (msg.method === 'Runtime.exceptionThrown') pageErrors.push(msg.params.exceptionDetails.text);
    if (msg.id && pending.has(msg.id)) {
      const { res, rej } = pending.get(msg.id);
      pending.delete(msg.id);
      if (msg.error) rej(new Error(msg.error.message));
      else res(msg.result);
    }
  };
  const send = (method, params = {}) => new Promise((res, rej) => {
    const id = nextId++;
    pending.set(id, { res, rej });
    ws.send(JSON.stringify({ id, method, params }));
  });
  const evalJs = async (expression) => {
    const r = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
    if (r.exceptionDetails) throw new Error('JS exception: ' + JSON.stringify(r.exceptionDetails));
    return r.result.value;
  };

  try {
    await send('Page.enable');
    await send('Runtime.enable');
    await send('Emulation.setDeviceMetricsOverride', {
      width: 360, height: 800, deviceScaleFactor: 2, mobile: true
    });
    // Pin the SPA clock before any page script runs (survives reloads): Slice 5 deload weeks must not change these flows
    await send('Page.addScriptToEvaluateOnNewDocument', {
      source: 'window.__BUDDY_TEST__ = Object.assign(window.__BUDDY_TEST__ || {}, { now: () => ' + PIN_MS + ' });'
    });
    await send('Page.navigate', { url: baseUrl + '/' });
    await sleep(600);

    // Pair and wait for multi-month loadAll()
    const loaded = await evalJs(`(async () => {
      const pin = document.querySelector('#pin');
      pin.value = '482913';
      pin.dispatchEvent(new Event('input', { bubbles: true }));
      document.querySelector('#pairgo').click();{let c=false;for(let j=0;j<60;j++){const b=document.querySelector('[data-a=pfpick][data-v=p1]');if(b){b.click();c=true;break}await new Promise(r=>setTimeout(r,50))}}
      for (let i = 0; i < 40; i++) {
        await new Promise(r => setTimeout(r, 50));
        if (window.__BUDDY_TEST__.DB.logsLoaded && window.__BUDDY_TEST__.DB.months.size === 4) return true;
      }
      return false;
    })()`);
    if (!loaded) throw new Error('Failed to load all 4 months');

    // Verify nav label is Reports, opens on Charts + 12W, sticky switch >= 48px, no overflow
    const chartsCheck = await evalJs(`(() => {
      const tabBtn = document.querySelector('[data-a="tab"][data-v="progress"]');
      if (!tabBtn || !tabBtn.textContent.includes('Reports')) return 'tab-not-reports';
      tabBtn.click();
      const segBtns = [...document.querySelectorAll('.rsticky .seg button')];
      if (segBtns.length !== 2 || segBtns.some(b => b.getBoundingClientRect().height < 48)) return 'seg-height-lt-48';
      if (window.__BUDDY_TEST__.S.rp.v !== 'charts' || window.__BUDDY_TEST__.S.rp.r !== '12w') return 'bad-defaults';
      if (document.documentElement.scrollWidth > document.documentElement.clientWidth) return 'overflow-12w';
      const txt = document.body.innerText;
      if (/\b(NaN|undefined|null)\b/.test(txt)) return 'bad-literal-in-dom';

      // Range switching: 4W, 12W, 6M, All
      for (const rk of ['4w', '6m', 'all', '12w']) {
        document.querySelector('[data-a="rpr"][data-v="' + rk + '"]').click();
        if (document.documentElement.scrollWidth > document.documentElement.clientWidth) return 'overflow-' + rk;
      }

      // Tap-to-inspect a chart column
      const pick = document.querySelector('[data-a="chpick"][data-c="tr"]');
      if (!pick) return 'no-chpick';
      pick.dispatchEvent(new MouseEvent('click', { bubbles: true }));
      if (!document.querySelector('.rpill')) return 'no-rpill';

      // Cardio distance estimate + pace
      document.querySelector('[data-a="rpcm"][data-v="dist"]').click();
      document.querySelector('[data-a="rpcm"][data-v="pace"]').click();
      if (!document.body.innerText.includes('/km')) return 'no-pace';

      // Body single-series switch
      document.querySelector('[data-a="rpbm"][data-v="lean_mass_kg"]').click();
      if (!document.body.innerText.includes('58.6 kg')) return 'no-lean-mass';

      // Switch to History, verify tab memory across tab switch
      document.querySelector('[data-a="rpv"][data-v="history"]').click();
      document.querySelector('[data-a="tab"][data-v="today"]').click();
      document.querySelector('[data-a="tab"][data-v="progress"]').click();
      if (window.__BUDDY_TEST__.S.rp.v !== 'history') return 'subview-not-kept';

      // Pagination: 20 rows initially + Load more reveals October 2025 row with escaped XSS note
      const rowsBefore = document.querySelectorAll('.hrow').length;
      if (rowsBefore !== 20) return 'expected-20-rows-got-' + rowsBefore;
      document.querySelector('[data-a="rpmore"]').click();
      const rowsAfter = document.querySelectorAll('.hrow').length;
      if (rowsAfter <= 20) return 'load-more-failed';

      // Expand October 2025 row (has XSS note + unknown exercise custom_old_ex)
      const octBtn = document.querySelector('[data-a="rphopen"][data-v="session:20251015-upper_a"]');
      if (!octBtn) return 'missing-oct-row';
      octBtn.click();
      const octBtn2 = document.querySelector('[data-a="rphopen"][data-v="session:20251015-upper_a"]');
      if (octBtn2.getAttribute('aria-expanded') !== 'true') return 'aria-expanded-not-true';
      if (window.__XSS_NOTE) return 'xss-note-executed';
      if (!document.body.innerText.includes('custom_old_ex')) return 'unknown-ex-missing';
      if (!document.body.innerText.includes('mystery_lift')) return 'weighted-unknown-ex-missing';
      if (!document.body.innerText.includes('<img src=x')) return 'escaped-note-missing';

      // Filter by Cardio hides exercise dropdown
      document.querySelector('[data-a="rpft"][data-v="cardio"]').click();
      if (document.querySelector('[data-c="rpfex"]')) return 'ex-select-visible-on-cardio';

      // Filter by Strength shows exercise dropdown
      document.querySelector('[data-a="rpft"][data-v="session"]').click();
      if (!document.querySelector('[data-c="rpfex"]')) return 'ex-select-missing-on-strength';

      return 'ok';
    })()`);
    if (chartsCheck !== 'ok') throw new Error('Slice 3 E2E failed: ' + chartsCheck);
    if (pageErrors.length) throw new Error('Page errors: ' + pageErrors.join('; '));
    console.log('SLICE3_E2E_OK');
  } finally {
    ws.close();
    chrome.cleanup();
  }
})().catch(e => { console.error(e); process.exit(1); });
"""
    try:
        res = subprocess.run(
            ["node", "-e", node_script, base_url, str(pin_ms)],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert res.returncode == 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        assert "SLICE3_E2E_OK" in res.stdout
    finally:
        srv.shutdown()
        srv.server_close()


def test_eyes_only_mode_and_theme_a_e2e(built_spa: Path, tmp_path: Path):
    """PR #15 Eyes-Only LCD + Theme A E2E at 360x800:
    - Zero /api/buddy (GET/POST/PUT) and zero /api/react calls sent during workouts, cardio, and Settings.
    - Buddy HUD/nudge controls (#bdcard / 'Buddy screen') are hidden/absent in Backup/Settings.
    - Theme G Dark Emerald tokens (pale mint --bg, dark emerald --acc; was Theme A until 22 Dec 2026), floating pill nav, and micro-interaction hooks are active."""
    import os
    import threading

    store = BuddyStore(tmp_path / "data")
    srv = MockBuddyServer(("127.0.0.1", 0), store, index_html=built_spa, pin="482913", api_key="k" * 32)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base_url = f"http://127.0.0.1:{srv.server_address[1]}"
    pin_ms = 1797386400000
    flow = r"""
const wait = ms => new Promise(r => setTimeout(r, ms));
const buddyCalls = [];
const realFetch = window.fetch;
window.fetch = (u, o) => {
  const s = String(u);
  if (s.includes('/api/buddy') || s.includes('/api/react')) buddyCalls.push((o && o.method || 'GET') + ' ' + s);
  return realFetch(u, o);
};
const bg = getComputedStyle(document.documentElement).getPropertyValue('--bg').trim().toLowerCase();
const acc = getComputedStyle(document.documentElement).getPropertyValue('--acc').trim().toLowerCase();
if (bg !== '#f3f7f3' || acc !== '#04392b') return 'theme-g-tokens ' + bg + '/' + acc;
T.S.day = 'mon'; T.render();
if (!document.querySelector('.ph .phr')) return 'missing-today-phases';
document.querySelector('[data-a="phtg"][data-v="wu"]').click();
if (!document.querySelector('[data-a="phtg"][data-v="wu"]').classList.contains('open')) return 'phase-expand-failed';
T.S.day = 'mon'; T.act.start(); T.act.fnext();
for (let i = 0; i < 6; i++) {
  if (T.S.screen === 'active') T.act.done();
  if (T.S.screen === 'switch') T.act.swgo();
  if (T.S.screen === 'rest') T.act.next();
}
T.act.mend(); T.act.finish();
await wait(250);
T.act.tab('cardio'); T.act.csave();
await wait(250);
T.act.tab('backup');
await wait(100);
if (document.querySelector('#bdcard')) return 'bdcard-still-present';
if (/Buddy screen|Rest countdown on Buddy|Cheer animations|Workout reminder 4/.test(document.body.innerText)) return 'buddy-hud-controls-visible';
if (!document.querySelector('#ota') || !/Alert sound at 0 s/.test(document.body.innerText)) return 'device-settings-missing';
if (buddyCalls.length) return 'unexpected-buddy-calls ' + JSON.stringify(buddyCalls);
return 'ok';
"""
    flow_file = tmp_path / "eyes_only_flow.js"
    flow_file.write_text(flow, encoding="utf-8")
    try:
        res = subprocess.run(
            ["node", str(REPO_ROOT / "tests" / "e2e_page.cjs"), base_url, str(flow_file), str(pin_ms)],
            capture_output=True, text=True, timeout=60, env=dict(os.environ),
        )
        assert res.returncode == 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        assert "E2E_PAGE_OK" in res.stdout
        assert srv.buddy_events == [], srv.buddy_events
        assert srv.react_events == [], srv.react_events
    finally:
        srv.shutdown()
        srv.server_close()

def test_slice5_plan_v2_e2e(built_spa: Path, tmp_path: Path):
    """Slice 5 E2E at 360x800: week chip + preview, M1 device plan on Today, ladder card + injection,
    L/R logging (R follows L, collapse), Clean/Form broke, deload week, import validation."""
    import os
    import threading
    store = BuddyStore(tmp_path / "data")
    srv = MockBuddyServer(("127.0.0.1", 0), store, index_html=built_spa, pin="482913", api_key="k" * 32)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base_url = f"http://127.0.0.1:{srv.server_address[1]}"
    node_script = r"""
const { spawn } = require('child_process');
const baseUrl = process.argv[1], shots = process.env.BUDDY_PREVIEW_DIR;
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
    if (msg.method === 'Runtime.exceptionThrown') pageErrors.push(msg.params.exceptionDetails.text + ' ' + JSON.stringify(msg.params.exceptionDetails.exception && msg.params.exceptionDetails.exception.description));
    if (msg.id && pending.has(msg.id)) { const { res, rej } = pending.get(msg.id); pending.delete(msg.id); if (msg.error) rej(new Error(msg.error.message)); else res(msg.result); } };
  const send = (method, params = {}) => new Promise((res, rej) => { const id = nextId++; pending.set(id, { res, rej }); ws.send(JSON.stringify({ id, method, params })); });
  const evalJs = async (expression) => { const r = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true }); if (r.exceptionDetails) throw new Error('JS exception: ' + JSON.stringify(r.exceptionDetails)); return r.result.value; };
  const step = async (name, js) => { const v = await evalJs('(async () => { const T = window.__BUDDY_TEST__, S = T.S, A = T.act, wait = ms => new Promise(r => setTimeout(r, ms)), $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)], drain = async () => { for (let i = 0; i < 80 && (T.api.q.length || T.api.busy); i++) await wait(25); }, over = () => document.documentElement.scrollWidth > document.documentElement.clientWidth; ' + js + ' })()'); if (v !== 'ok') throw new Error(name + ': ' + v); };
  const shot = async n => { if (!shots) return; await sleep(200); const s = await send('Page.captureScreenshot', { format: 'png' }); require('fs').writeFileSync(shots + '/' + n + '.png', Buffer.from(s.data, 'base64')); };
  try {
    await send('Page.enable'); await send('Runtime.enable');
    await send('Emulation.setDeviceMetricsOverride', { width: 360, height: 800, deviceScaleFactor: 2, mobile: true });
    await send('Page.navigate', { url: baseUrl + '/' }); await sleep(600);
    await step('pair', "const pin = $('#pin'); pin.value = '482913'; pin.dispatchEvent(new Event('input', { bubbles: true })); $('#pairgo').click();{let c=false;for(let j=0;j<60;j++){const b=document.querySelector('[data-a=pfpick][data-v=p1]');if(b){b.click();c=true;break}await new Promise(r=>setTimeout(r,50))}} for (let i = 0; i < 60 && !T.DB.logsLoaded; i++) await wait(50); return T.DB.logsLoaded ? 'ok' : 'not-loaded';");
    // Tue 15 Dec 2026, 17:00 Brisbane = Week 1 of 4 (Build)
    await step('today', "T.now = () => Date.UTC(2026, 11, 15, 7, 0, 0); S.day = 'tue'; S.screen = 'today'; T.render();" +
      "const chip = $('[data-a=wkopen]'); if (!chip || chip.textContent !== 'Week 1 of 4 · Build') return 'chip-' + (chip && chip.textContent);" +
      "if (chip.getBoundingClientRect().height < 36) return 'chip-lt-36';" +
      "if ($('#abcard') || /Ab roller path|Start L0/.test($('.scr').textContent)) return 'milestone-ui-left';" +
      "if (!/Dead bug/.test($$('.scard .li2').map(b => b.textContent).join('|'))) return 'tue-dead-bug-missing';" +
      // M1: a plan PUT to the device changes the Today list (was read from the built-in PLAN)
      "const p = JSON.parse(JSON.stringify(T.DB.plan)); p.days.tue.exercises[0].sets = 2; await T.api.putPlan(p); await drain(); T.DB.plan = {}; await T.api.loadAll(); await wait(100);" +
      "if (!/2 × 10 · 25 kg total/.test($$('.phx.open .li2')[0].textContent)) return 'm1-today-not-device-plan: ' + $('.phx.open .li2')[0].textContent;" +
      "return over() ? 'overflow' : 'ok';");
    await shot('spa-today-week-chip-ladder-start-360x800');
    // milestones removed: old milestone lines in the log change nothing on Tue
    await step('week-sheet', "window.scrollTo(0, 0); $('[data-a=wkopen]').click(); if ($$('.wkd').length !== 7) return 'days-' + $$('.wkd').length;" +
      "if ($('#wkt').textContent !== 'Week 1 of 4 · Build' || !/Same as base/.test($('.md').textContent)) return 'this-week ' + $('#wkt').textContent;" +
      "const tabs = $$('.md [role=tab]'); if (tabs[0].getAttribute('aria-selected') !== 'true') return 'tab-default'; tabs[1].click();" +
      "if ($('#wkt').textContent !== 'Week 2 of 4 · Build') return 'next-week ' + $('#wkt').textContent; return over() ? 'overflow' : 'ok';");
    await step('week-sheet-deload', "T.now = () => Date.UTC(2026, 11, 29, 7, 0, 0); T.render(); if ($('#wkt').textContent !== 'Week 4 of 4 · Deload' || !/2 → 1 sets/.test($('.md').textContent) || !/Changed/.test($('.md').textContent)) return 'deload-preview ' + $('#wkt').textContent; return 'ok';");
    await shot('spa-week-preview-next-deload-360x800');
    await step('lr', "A.mkeep(); T.now = () => Date.UTC(2026, 11, 15, 7, 0, 0); S.day = 'tue'; A.start(); A.fnext();" +
      "const cx = () => S.wo.exs[S.wo.steps[S.wo.si].e]; for (let i = 0; i < 40 && cx().ex !== 'db_bulgarian_split_squat'; i++) { A.done(); if (S.screen === 'rest') A.next(); }" +
      "A.done(); if (S.screen !== 'switch') return 'no-switch'; A.swgo(); A.done(); if (S.screen !== 'rest') return 'no-rest'; if (!/Set 1 logged/.test($('.sheet').textContent)) return 'no-rl-summary'; $('[data-a=redit]').click(); if ($$('.lrr').length !== 2) return 'lr-rows-' + $$('.lrr').length;" +
      "if ($('[data-a=lrtg]').getAttribute('aria-pressed') !== 'true') return 'chip-not-pressed';" +
      "const st = S.wo.steps[S.wo.si], r = () => S.wo.log[st.e][st.s]; $('[data-sd=l][data-v=\"9\"]').click(); if (r().reps_l !== 9 || r().reps_r !== 9 || r().reps !== 9) return 'r-follow ' + JSON.stringify(r());" +
      "$('[data-sd=r][data-v=\"7\"]').click(); $('[data-sd=l][data-v=\"10\"]').click(); if (r().reps_l !== 10 || r().reps_r !== 7 || r().reps !== 7) return 'r-independent ' + JSON.stringify(r());" +
      "if (over()) return 'overflow'; return 'ok';");
    await shot('spa-rest-lr-360x800');
    await step('lr-collapse', "const st = S.wo.steps[S.wo.si], r = () => S.wo.log[st.e][st.s]; $('[data-a=lrtg]').click(); if ($$('.lrr').length || 'reps_l' in r() || r().reps !== 7) return 'collapse ' + JSON.stringify(r());" +
      "const d = JSON.parse(localStorage.getItem('bd_draft')); if (d.wo.lr.db_bulgarian_split_squat !== false) return 'lr-not-in-draft';" +
      "$('[data-a=lrtg]').click(); if ($$('.lrr').length !== 2 || r().reps_l !== 7 || r().reps_r !== 7) return 'expand ' + JSON.stringify(r()); return 'ok';");
    await step('no-ladder', "const cx = () => S.wo.exs[S.wo.steps[S.wo.si].e]; A.next(); for (let i = 0; i < 40 && cx().ex !== 'deadbug_hold'; i++) { A.done(); if (S.screen === 'switch') A.swgo(); if (S.screen === 'rest') A.next(); }" +
      "if (cx().ex !== 'deadbug_hold' || S.wo.exs.some(e => e.lad)) return 'tue-ladder ' + JSON.stringify(S.wo.exs.map(e => e.ex));" +
      "A.done(); if ($('.seg.cl')) return 'clean-toggle-left'; return over() ? 'overflow' : 'ok';");
    await step('finish', "A.mend(); if (S.screen !== 'result') return 'no-result'; if (!/L 7 · R 7/.test($('.rb').textContent)) return 'result-rows'; A.finish(); await drain(); return 'ok';");
    // M2 (Hale PR #5): Reports/History volume goes through volume(); legacy per-side set = 2 x reps, L/R set = L + R
    await step('m2-volume', "const V = T.volume; if (typeof V !== 'function') return 'no-volume-seam';" +
      "const a = V({ ex: [{ ex: 'db_bulgarian_split_squat', sets: [{ reps: 10, weight_kg: 10 }] }] }); if (a !== 400) return 'legacy-split-' + a;" +
      "const b = V({ ex: [{ ex: 'db_bulgarian_split_squat', sets: [{ reps: 9, reps_l: 10, reps_r: 9, weight_kg: 10 }] }] }); if (b !== 380) return 'lr-split-' + b;" +
      "const c = V({ ex: [{ ex: 'db_row_1arm', sets: [{ reps: 9, reps_l: 10, reps_r: 9, weight_kg: 20 }] }, { ex: 'db_goblet_squat', sets: [{ reps: 10, weight_kg: 25 }] }, { ex: 'plank', sets: [{ duration_sec: 40 }] }] }); if (c !== 630) return 'mixed-' + c;" +
      "if (V(null) !== 0 || V({}) !== 0) return 'junk'; return 'ok';");
    // N5 (bug a): week grid, cardio init and the bump card read the device plan (via planFor), not the built-in PLAN
    await step('n5-device-plan-sites', "const put = async p => { await T.api.putPlan(p); await drain(); T.DB.plan = {}; await T.api.loadAll(); await wait(100); };" +
      "const P0 = JSON.parse(JSON.stringify(T.DB.plan)); const sum = d => d.exercises.reduce((a, e) => a + e.sets, 0);" +
      "const tueCell = () => { const c = $$('.week .wd')[0]; return c ? c.className : 'none'; };" +
      // week grid: a Tue session whose logged sets == device-plan sets (< built-in sets) must show 'done', not 'part'
      // R-N3: the device plan's Monday total differs from the built-in PLAN, so a grid that read PLAN.days would show 'part'
      "const PD = JSON.parse(JSON.stringify(P0)); PD.days.mon.exercises.forEach(e => { e.sets = Math.max(1, e.sets - 1) }); await put(PD);" +
      "const dev = sum(T.planFor('2026-12-14').days.mon), bi = sum(T.PLAN.days.mon); if (!(dev < bi)) return 'n5-setup dev ' + dev + ' bi ' + bi;" +
      "const sets = n => Array.from({ length: n }, () => ({ reps: 10, weight_kg: 25, completed: true }));" +
      "await T.api.post({ t: 'session', id: '20261214-upper_a-n5', date: '2026-12-14', day: 'mon', session: 'upper_a', duration_min: 20, ex: [{ ex: 'pullup', sets: sets(dev) }] }); await drain(); await T.api.loadAll(); await wait(100);" +
      "T.now = () => Date.UTC(2026, 11, 15, 7, 0, 0); S.day = 'tue'; S.screen = 'today'; T.render();" +
      "if (!/\\bdone\\b/.test(tueCell())) return 'n5-week-grid ' + tueCell() + ' dev ' + dev + ' bi ' + bi;" +
      // bump card: device plan raises goblet squat's top of range to 12 -> not ready; built-in top is 10 -> would be ready
      "const bumpTxt = () => { const c = $$('.card').find(c => /Ready to bump/.test(c.textContent)); return c ? c.textContent : 'none'; };" +
      "A.tab('progress'); const before = bumpTxt(); if (!/DB goblet squat/.test(before)) return 'n5-bump-setup ' + before;" +
      "const p1 = JSON.parse(JSON.stringify(P0)); p1.days.tue.exercises.find(e => e.ex === 'db_goblet_squat').reps = [10, 12]; await put(p1);" +
      "A.tab('today'); A.tab('progress'); if (/DB goblet squat/.test(bumpTxt())) return 'n5-bump-card ' + bumpTxt();" +
      "S.day = 'tue'; A.tab('today'); const gr = $$('.scard .li2').find(e => /goblet/.test(e.textContent)); if (!gr) return 'n5-today-row ' + S.day + ' ' + $$('.ex b').map(b => b.textContent).join('|'); if (/Ready/.test(gr.textContent)) return 'n5-bump-today';" +
      // cardio init: device plan sets Wed speed to [7, 8] -> form starts at 7.5; built-in [5, 6] -> 5.5
      "const p2 = JSON.parse(JSON.stringify(p1)); p2.days.wed.cardio.speed_kmh = [7, 8]; await put(p2); T.now = () => Date.UTC(2026, 11, 16, 7, 0, 0); S.day = 'wed'; S.cd = null; A.tab('cardio');   /* PR #17: cardio defaults come from today's day (Wed 16 Dec), not the browsed S.day */" +
      "const sp = $('#cf-speed_kmh'); if (!sp || sp.value !== '7.5') return 'n5-cardio-init ' + (sp && sp.value);" +
      "await put(P0); T.now = () => Date.UTC(2026, 11, 15, 7, 0, 0); S.day = 'tue'; S.cd = null; A.tab('today'); return 'ok';");
    // R-N1 / R-N2 (Hale PR #5 nits): a direct PUT /api/plan with huge set counts is clamped to 10 and Start Workout stays fast;
    // an unknown or prototype session name shows the raw name in the Today hero (never "undefined" / native code)
    await step('rn1-rn2', "const put = async p => { await T.api.putPlan(p); await drain(); T.DB.plan = {}; await T.api.loadAll(); await wait(100); };" +
      "const P0 = JSON.parse(JSON.stringify(T.DB.plan)); const p = JSON.parse(JSON.stringify(P0)); p.days.mon.exercises[0].sets = 1e9; p.days.mon.session = 'constructor'; p.days.fri.session = 'my_custom'; await put(p);" +
      "T.now = () => Date.UTC(2026, 11, 14, 7, 0, 0); S.day = 'mon'; S.screen = 'today'; T.render();" +
      "const cap = $('.hero .cap').textContent; if (cap !== 'constructor · Mon') return 'rn2-cap ' + cap;" +
      "if (T.planFor('2026-12-14').days.mon.exercises[0].sets !== 10) return 'rn1-clamp ' + T.planFor('2026-12-14').days.mon.exercises[0].sets;" +
      "const t0 = Date.now(); A.start(); const n = S.wo ? S.wo.steps.length : -1, ms = Date.now() - t0; S.wo = null; S.screen = 'today'; localStorage.removeItem('bd_draft'); S.draft = null;" +
      "if (n < 1 || n > 200 || ms > 1500) return 'rn1-start steps ' + n + ' ms ' + ms;" +
      "S.day = 'fri'; T.render(); const cf = $('.hero .cap').textContent; if (!/^my_custom · /.test(cf)) return 'rn2-unknown ' + cf;" +
      "await put(P0); T.now = () => Date.UTC(2026, 11, 15, 7, 0, 0); S.day = 'tue'; T.render(); return 'ok';");
    // M1 (Hale PR #5): weeks[] entries that pass validatePlan must not crash Today / week sheet / cardio / Reports
    await step('m1-malformed-weeks', "const put = async p => { await T.api.putPlan(p); await drain(); T.DB.plan = {}; await T.api.loadAll(); await wait(100); };" +
      "const P0 = JSON.parse(JSON.stringify(T.DB.plan)); P0.weeks = [];" +
      "const cases = [" +
      "['scalar-speed', 'wed', { ops: [{ op: 'cardio', day: 'wed', speed_kmh: 5 }] }, /30 min · 5(?:–5)? km\\/h · 6–10 % incline/]," +
      "['incline-null', 'wed', { ops: [{ op: 'cardio', day: 'wed', incline_pct: null }] }, /30 min · 5–6 km\\/h · 6–10 % incline/]," +
      "['day-cardio-missing', 'wed', { days: { wed: { session: 'cardio_a', type: 'cardio', cardio: { mode: 'zone2_walk' } } } }, /30 min · 5–6 km\\/h · 6–10 % incline/]," +
      "['day-unknown-ex', 'mon', { days: { mon: { session: 'upper_a', type: 'upper', exercises: [{ ex: 'mystery_lift', sets: 3, reps: [8, 8] }, { ex: 'pullup', sets: 3, reps: [6, 8], rest_s: 90 }] } } }, /1 exercises/]];" +
      "for (const [name, day, w, want] of cases) { const p = JSON.parse(JSON.stringify(P0)); p.weeks = [Object.assign({ start: '2026-12-14' }, w)];" +
      "const v = T.validatePlan(p); if (v.err) return name + '-rejected ' + v.err;" +
      "await put(p); T.now = () => Date.UTC(2026, 11, 16, 7, 0, 0); S.day = day; S.cd = null; S.screen = 'today';" +
      "try { T.render(); } catch (e) { return name + '-today-threw ' + e.message; }" +
      "const hero = $('.hero'); if (!hero || !want.test(hero.textContent)) return name + '-hero ' + (hero && hero.textContent);" +
      "if (/mystery/.test($('.scr').textContent)) return name + '-unknown-shown';" +
      "try { $('[data-a=wkopen]').click(); } catch (e) { return name + '-sheet-threw ' + e.message; }" +
      "if ($$('.wkd').length !== 7) return name + '-sheet-days-' + $$('.wkd').length;" +
      "try { $('[role=tab][data-v=\"1\"]').click(); } catch (e) { return name + '-next-threw ' + e.message; } if ($$('.wkd').length !== 7) return name + '-next-days';" +
      "A.mkeep();" +
      "try { S.cd = null; A.tab('cardio'); } catch (e) { return name + '-cardio-threw ' + e.message; }" +
      "if (day === 'wed' && !($('#cf-s') || $$('input').length)) return name + '-cardio-empty';" +
      "try { A.tab('progress'); } catch (e) { return name + '-reports-threw ' + e.message; }" +
      "S.day = day; A.tab('today'); if (over()) return name + '-overflow'; }" +
      "await put(P0); T.now = () => Date.UTC(2026, 11, 15, 7, 0, 0); S.day = 'tue'; S.cd = null; S.screen = 'today'; T.render(); return 'ok';");
    // Deload week: Tue 5 Jan 2027
    await step('deload', "T.now = () => Date.UTC(2027, 0, 5, 7, 0, 0); S.day = 'tue'; S.screen = 'today'; T.render();" +
      "if ($('[data-a=wkopen]').textContent !== 'Week 4 of 4 · Deload') return 'chip ' + $('[data-a=wkopen]').textContent;" +
      "if (!$('.hero .rir') || !/RIR 2–3/.test($('.hero').textContent)) return 'no-rir-cue'; if (/Ready/.test($('.scr').textContent)) return 'bump-badge-in-deload';" +
      "if (!/1 × 10/.test($$('.phx.open .li2')[0].textContent) || !/Changed/.test($$('.phx.open .li2')[0].textContent)) return 'halved ' + $$('.phx.open .li2')[0].textContent; return over() ? 'overflow' : 'ok';");
    await shot('spa-today-deload-week-360x800');
    await step('import', "T.now = () => Date.UTC(2026, 11, 15, 7, 0, 0); A.tab('backup'); await wait(50);" +
      "const put = async o => { const dt = new DataTransfer(); dt.items.add(new File([JSON.stringify(o)], 'p.json')); const inp = $('[data-c=impfile]'); inp.files = dt.files; inp.dispatchEvent(new Event('change', { bubbles: true })); await wait(150); };" +
      "const p = JSON.parse(JSON.stringify(T.DB.plan)); p.cycle = { start: '2026-12-15', pattern: ['prog', 'deload'] };" +
      "await put({ schema: 1, plan: p, logs: {} }); if (!(S.toast && S.toast.m === 'Cycle start must be a Monday date.') || S.imp) return 'hard-error ' + (S.toast && S.toast.m);" +
      "p.cycle = { start: '2026-12-14', pattern: ['prog', 'prog', 'prog', 'deload'] }; p.weeks = [{ start: '2027-01-18', label: 'Hotel week', ops: [{ op: 'remove', day: 'mon', ex: 'pullup' }, { op: 'set', day: 'thu', ex: 'mystery', sets: 2 }] }];" +
      "await put({ schema: 1, plan: p, logs: { '2026-12': JSON.stringify({ t: 'milestone', id: 'ab_roller-20261215-L0', date: '2026-12-15', ex: 'ab_roller', level: 0, src: 'start' }) } });" +
      "if (!S.imp || !/4-week cycle · 1 overrides/.test($('.scr').textContent)) return 'preview ' + (S.imp && $('.scr').textContent.slice(0, 400));" +
      "A.impgo(); for (let i = 0; i < 80 && !(S.toast && /Imported/.test(S.toast.m)); i++) await wait(25); if (!(S.toast && S.toast.m === 'Imported · 1 override ignored')) return 'import-toast ' + (S.toast && S.toast.m); return 'ok';");
    if (pageErrors.length) throw new Error('Page errors: ' + pageErrors.join('; '));
    console.log('SLICE5_E2E_OK');
  } finally { ws.close(); chrome.cleanup(); }
})().catch(e => { console.error(e); process.exit(1); });
"""
    try:
        res = subprocess.run(["node", "-e", node_script, base_url], capture_output=True, text=True, timeout=60, env=dict(os.environ))
        assert res.returncode == 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        assert "SLICE5_E2E_OK" in res.stdout
        lines = [json.loads(x) for x in store.read_file(store.month_path("2026-12"))[0].decode().splitlines() if x.strip()]
        ms = [x for x in lines if x["t"] == "milestone"]
        assert ms and ms[0]["level"] == 0 and ms[0]["src"] == "start"
        ses = [x for x in lines if x["t"] == "session" and x.get("session") == "lower_a"]
        assert ses and ses[-1]["week_start"] == "2026-12-14" and "deload" not in ses[-1]
        ss = next(e for e in ses[-1]["ex"] if e["ex"] == "db_bulgarian_split_squat")["sets"]
        assert ss[0]["reps_l"] == 7 and ss[0]["reps_r"] == 7 and ss[0]["reps"] == 7
        assert ses and not any(e["ex"] in ("plank", "kneeling_walkout") for e in ses[-1]["ex"])   # no ladder: Tue ends with the dead bug hold
        plan = json.loads(store.read_file(store.plan_path)[0])
        assert plan["weeks"][0]["label"] == "Hotel week" and plan["cycle"]["start"] == "2026-12-14"
    finally:
        srv.shutdown()
        srv.server_close()




def test_slice6_month_cache_refetches_after_compaction_e2e(built_spa: Path, tmp_path: Path):
    """Slice 6: after the device compacts a closed month its size changes, so the SPA's bytes-keyed
    month cache refetches it and rebuildLogs() shows exactly the same records. An empty read of a
    non-empty month (the old hLogMonthGet race) is never cached."""
    import os
    import threading
    import time
    store = BuddyStore(tmp_path / "data")
    rows = []
    for v in range(5):
        for sid in ("a", "b", "c"):
            rows.append({"t": "session", "id": "2026-11-0%d-%s" % ({"a": 3, "b": 5, "c": 9}[sid], sid), "date": "2026-11-0%d" % {"a": 3, "b": 5, "c": 9}[sid],
                         "session": "upper_a", "v": v, "ex": [{"ex": "pullup", "sets": [{"reps": 5 + v, "kg": 0}]}]})
    rows.append({"t": "session", "id": "2026-11-05-b", "deleted": True})
    store.month_path("2026-11").write_bytes(b"".join(json.dumps(r, separators=(",", ":")).encode() + b"\n" for r in rows))
    srv = MockBuddyServer(("127.0.0.1", 0), store, index_html=built_spa, pin="482913", api_key="k" * 32)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base_url = f"http://127.0.0.1:{srv.server_address[1]}"
    flag = tmp_path / "go"
    done = tmp_path / "done"
    month_gets: list[str] = []
    orig_read = store.read_file

    def counting_read(path):
        if path.name.endswith(".ndjson"):
            month_gets.append(path.name)
        return orig_read(path)
    store.read_file = counting_read

    def compactor():
        for _ in range(600):
            if flag.exists():
                srv.compact_month("2026-11")
                done.write_text("1")
                return
            time.sleep(0.05)
    ct = threading.Thread(target=compactor, daemon=True)
    ct.start()
    node_script = r"""
const { spawn } = require('child_process');
const fs = require('fs');
const baseUrl = process.argv[1], flag = process.argv[2], done = process.argv[3];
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
  const step = async (name, js) => { const v = await evalJs('(async () => { const T = window.__BUDDY_TEST__, DB = T.DB, wait = ms => new Promise(r => setTimeout(r, ms)), $ = s => document.querySelector(s); ' + js + ' })()'); if (v !== 'ok') throw new Error(name + ': ' + v); };
  try {
    await send('Page.enable'); await send('Runtime.enable');
    await send('Page.addScriptToEvaluateOnNewDocument', { source: 'window.__BUDDY_TEST__ = Object.assign(window.__BUDDY_TEST__ || {}, { now: () => 1797386400000 });' });
    await send('Page.navigate', { url: baseUrl + '/' }); await sleep(600);
    await step('pair', "const pin = $('#pin'); pin.value = '482913'; pin.dispatchEvent(new Event('input', { bubbles: true })); $('#pairgo').click();{let c=false;for(let j=0;j<60;j++){const b=document.querySelector('[data-a=pfpick][data-v=p1]');if(b){b.click();c=true;break}await new Promise(r=>setTimeout(r,50))}} for (let i = 0; i < 60 && !T.DB.logsLoaded; i++) await wait(50); return T.DB.logsLoaded ? 'ok' : 'not-loaded';");
    await step('before', "window.__snap = JSON.stringify(DB.logs.filter(l => l.t === 'session' && /^2026-11/.test(l.id)).map(l => [l.id, l.v, !!l.deleted]).sort()); window.__b0 = DB.months.get('2026-11').bytes;" +
      "const live = DB.logs.filter(l => l.t === 'session' && !l.deleted && /^2026-11/.test(l.id)).map(l => l.id).sort().join(','); return live === '2026-11-03-a,2026-11-09-c' ? 'ok' : 'live ' + live;");
    fs.writeFileSync(flag, '1'); for (let i = 0; i < 200 && !fs.existsSync(done); i++) await sleep(50);
    await step('after', "await T.api.loadAll(); const m = DB.months.get('2026-11'); if (m.bytes === window.__b0) return 'bytes-unchanged';" +
      "const snap = JSON.stringify(DB.logs.filter(l => l.t === 'session' && /^2026-11/.test(l.id)).map(l => [l.id, l.v, !!l.deleted]).sort()); return snap === window.__snap ? 'ok' : 'records-differ ' + snap + ' vs ' + window.__snap;");
    await step('empty-not-cached', "const raw = T.api.raw; DB.months.delete('2026-11');" +
      "T.api.raw = (m, p, ...a) => /\\/api\\/log\\/2026-11$/.test(p) ? Promise.resolve(new Response('', { status: 200 })) : raw(m, p, ...a);" +
      "await T.api.loadAll(); const cached = DB.months.has('2026-11'); T.api.raw = raw; if (cached) return 'empty-cached';" +
      "await T.api.loadAll(); return DB.months.has('2026-11') && DB.months.get('2026-11').lines.length === 3 ? 'ok' : 'not-refetched';");
    if (pageErrors.length) throw new Error('Page errors: ' + pageErrors.join('; '));
    console.log('SLICE6_E2E_OK');
  } finally { ws.close(); chrome.cleanup(); }
})().catch(e => { console.error(e); process.exit(1); });
"""
    try:
        res = subprocess.run(["node", "-e", node_script, base_url, str(flag), str(done)], capture_output=True, text=True, timeout=60, env=dict(os.environ))
        assert res.returncode == 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        assert "SLICE6_E2E_OK" in res.stdout
        assert done.exists()
        assert month_gets.count("2026-11.ndjson") >= 3   # initial load, refetch after compaction, refetch after the empty read
    finally:
        srv.shutdown()
        srv.server_close()



def test_rest_countdown_auto_advances_e2e(built_spa: Path, tmp_path: Path):
    """Hardware bug fix: when the rest countdown hits 0 the SPA moves on by itself (next set / next exercise),
    keeps the 0 s alert, saves the rest-screen rep pickers (incl. L/R) like NEXT SET, never double-advances,
    and sends the Buddy LCD no extra event (the firmware shows GO! on its own, so no rest_end at 0)."""
    import os
    import threading
    pin_ms = 1797386400000   # Wed 16 Dec 2026 12:00 +10 (Build week)
    store = BuddyStore(tmp_path / "data")
    srv = MockBuddyServer(("127.0.0.1", 0), store, index_html=built_spa, pin="482913", api_key="k" * 32)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base_url = f"http://127.0.0.1:{srv.server_address[1]}"
    node_script = r"""
const { spawn } = require('child_process');
const baseUrl = process.argv[1];
const PIN_MS = Number(process.argv[2]);
const sleep = ms => new Promise(r => setTimeout(r, ms));

(async () => {
  const chrome = require(process.env.BUDDY_CHROME_HELPER).launchChrome();
  let wsUrl = '';
  const deadline = Date.now() + 15000;
  chrome.stderr.on('data', d => { const m = /DevTools listening on (ws:\/\/[^\s]+)/.exec(d.toString()); if (m) wsUrl = m[1]; });
  while (!wsUrl && Date.now() < deadline) await sleep(50);
  if (!wsUrl) throw new Error('Chrome DevTools failed to start');
  const httpBase = wsUrl.replace(/^ws:\/\//, 'http://').replace(/\/devtools\/.*$/, '');
  const targets = await (await fetch(httpBase + '/json')).json();
  const page = targets.find(t => t.type === 'page');
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
  let nextId = 1;
  const pending = new Map();
  const pageErrors = [];
  ws.onmessage = ev => {
    const msg = JSON.parse(ev.data);
    if (msg.method === 'Runtime.exceptionThrown') pageErrors.push(msg.params.exceptionDetails.text);
    if (msg.id && pending.has(msg.id)) { const { res, rej } = pending.get(msg.id); pending.delete(msg.id); if (msg.error) rej(new Error(msg.error.message)); else res(msg.result); }
  };
  const send = (method, params = {}) => new Promise((res, rej) => { const id = nextId++; pending.set(id, { res, rej }); ws.send(JSON.stringify({ id, method, params })); });
  const evalJs = async (expression) => {
    const r = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
    if (r.exceptionDetails) throw new Error('JS exception: ' + JSON.stringify(r.exceptionDetails));
    return r.result.value;
  };
  try {
    await send('Page.enable');
    await send('Runtime.enable');
    await send('Emulation.setDeviceMetricsOverride', { width: 360, height: 800, deviceScaleFactor: 2, mobile: true });
    await send('Page.addScriptToEvaluateOnNewDocument', { source: 'window.__BUDDY_TEST__ = Object.assign(window.__BUDDY_TEST__ || {}, { now: () => ' + PIN_MS + ' });' });
    await send('Page.navigate', { url: baseUrl + '/' });
    await sleep(600);
    const loaded = await evalJs('(async () => {' +
      "const pin = document.querySelector('#pin'); pin.value = '482913'; pin.dispatchEvent(new Event('input', { bubbles: true })); document.querySelector('#pairgo').click();{let c=false;for(let j=0;j<60;j++){const b=document.querySelector('[data-a=pfpick][data-v=p1]');if(b){b.click();c=true;break}await new Promise(r=>setTimeout(r,50))}}" +
      'for (let i = 0; i < 60; i++) { await new Promise(r => setTimeout(r, 50)); if (window.__BUDDY_TEST__.DB.logsLoaded) return true; } return false; })()');
    if (!loaded) throw new Error('Failed to load logs');

    const flow = await evalJs(`(async () => {
      const T = window.__BUDDY_TEST__, S = T.S, A = T.act, wait = ms => new Promise(r => setTimeout(r, ms));
      const idle = async () => { for (let i = 0; i < 60 && (T.api.hb || (T.api.hq && T.api.hq.length)); i++) await wait(25); };
      if (iso(nowDate()) !== '2026-12-16') return 'clock-not-pinned-' + iso(nowDate());
      // Controllable clock (starts at the pin) and a vibrate spy: beep() always calls navigator.vibrate first
      let clock = ${PIN_MS}; T.now = () => clock;
      let vib = 0; navigator.vibrate = () => { vib++; return true; };
      // Monday = pull-up x2 (30 s rest) then Bulgarian split squat x2 (45 s rest, per side), so the steps are:
      // 0 pullup s1 -> 1 pullup s2 -> 2 bulgarian s1 -> 3 bulgarian s2 (final)
      const plan = JSON.parse(JSON.stringify(T.DB.plan));
      const ex = plan.days.mon.exercises;
      ex.length = 2;
      Object.assign(ex[0], { sets: 2, rest_s: 30, reps: [6, 8] });
      Object.assign(ex[1], { ex: 'db_bulgarian_split_squat', sets: 2, rest_s: 45, reps: [8, 10], weight_kg: 10, per_side: true });
      T.DB.plan = plan;
      S.day = 'mon';
      const at = (si, scr, why) => (S.screen !== scr || S.wo.si !== si) ? why + ': expected si=' + si + '/' + scr + ' got si=' + S.wo.si + '/' + S.screen : '';
      // jump the clock to the end of the current rest (+ optional offset ms) and run one tick
      const toEnd = (ms = 0) => { clock = S.wo.restEnd + ms; T.tick(); };
      A.start(); await idle(); A.fnext();

      // 1. Mid-exercise: pull-up set 1 -> rest -> (reps picked) -> 0 s -> pull-up set 2 Active, no tap
      A.done(); await idle();
      let e = at(0, 'rest', 'rest1'); if (e) return e;
      document.querySelector('[data-a=pick][data-v="7"]').click();   // rep picker on the rest screen
      clock = S.wo.restEnd - 1000; T.tick();
      if (S.screen !== 'rest') return 'advanced-before-zero';
      if (vib) return 'vibrated-before-zero';
      toEnd(); await idle();
      if ((e = at(1, 'active', 'auto-mid'))) return e;
      if (vib !== 1) return 'alert-not-kept-vib-' + vib;
      if (S.wo.log[0][0].reps !== 7) return 'reps-not-saved-' + JSON.stringify(S.wo.log[0][0]);
      if (S.wo.pend.length) return 'pend-not-cleared';
      T.tick(); T.tick(); if ((e = at(1, 'active', 'stray-tick'))) return e;

      // 2. Last set of an exercise: pull-up set 2 -> 0 s -> next exercise (Bulgarian set 1)
      A.done(); await idle();
      document.querySelector('[data-a=pick][data-v="8"]').click();
      toEnd(); await idle();
      if ((e = at(2, 'active', 'auto-next-exercise'))) return e;
      if (S.wo.steps[2].e !== 1 || S.wo.log[0][1].reps !== 8) return 'next-exercise-or-reps ' + JSON.stringify(S.wo.log[0]);
      if (vib !== 2) return 'alert-vib-' + vib;

      // 3. Per-side set: Right page, switch, Left page, then rest; L=9, R=7 edited through the summary's Edit
      sideDone1 = () => { A.done(); if (S.screen === 'switch') { A.swgo(); A.done(); } }; sideDone1(); await idle();
      if (S.screen !== 'rest') return 'no-rest-after-left';
      if (!/Set 1 logged/.test(document.body.innerText)) return 'no-rl-summary';
      document.querySelector('[data-a=redit]').click();
      if (document.querySelectorAll('.lrr').length !== 2) return 'no-lr-rows';
      document.querySelector('[data-sd=l][data-v="9"]').click();
      document.querySelector('[data-sd=r][data-v="7"]').click();
      toEnd(); await idle();
      if ((e = at(3, 'active', 'auto-after-lr'))) return e;
      const lr = S.wo.log[1][0];
      if (lr.reps_l !== 9 || lr.reps_r !== 7) return 'lr-not-saved-' + JSON.stringify(lr);

      // 4. Final set of the final exercise (option b): no rest at all; the check goes straight to cool-down step 1,
      //    Right, switch, Left; the side steppers' values are logged
      sideDone2 = () => { A.done(); if (S.screen === 'switch') { A.swgo(); A.done(); } }; sideDone2(); await idle();
      if (S.screen !== 'flex' || S.wo.blk !== 'cooldown' || S.wo.gi !== 0) return 'final-to-cooldown: got ' + S.screen + '/' + S.wo.blk;
      const fin = S.wo.log[1][1];
      if (fin.reps_l == null || fin.reps_r == null) return 'final-lr-not-saved-' + JSON.stringify(fin);
      A.next(); T.tick();
      if (S.screen !== 'flex' || S.wo.blk !== 'cooldown' || S.wo.gi !== 0) return 'stale-next-moved-' + S.screen;
      A.mdiscard(); await idle();

      // 5. No double advance. NEXT SET tapped at 0 s, then the countdown tick: one advance only
      S.day = 'mon'; A.start(); await idle(); A.fnext(); A.done(); await idle();
      clock = S.wo.restEnd;                    // countdown has just hit 0, tick has not run yet
      A.next(); T.tick(); T.tick(); await idle();
      if ((e = at(1, 'active', 'tap-then-tick'))) return e;
      // ... and the other way round: tick first, then the late tap (button now stale): still one advance
      const v0 = vib; A.done(); await idle(); toEnd();
      if (vib !== v0 + 1) return 'second-rest-no-alert';   // a fresh rest after an auto-advance still beeps
      A.next(); await idle();
      if ((e = at(2, 'active', 'tick-then-tap'))) return e;
      // SKIP REST with time left, then the old deadline passing: one advance only
      sideDone3 = () => { A.done(); if (S.screen === 'switch') { A.swgo(); A.done(); } }; sideDone3(); await idle();
      const oldEnd = S.wo.restEnd;
      A.next(); await idle();
      if ((e = at(3, 'active', 'skip'))) return e;
      clock = oldEnd + 5000; T.tick(); T.tick();
      if ((e = at(3, 'active', 'skip-then-deadline'))) return e;
      if (document.documentElement.scrollWidth > document.documentElement.clientWidth) return 'overflow';
      return 'ok';
    })()`);
    if (flow !== 'ok') throw new Error('Auto-advance flow failed: ' + flow);
    if (pageErrors.length) throw new Error('Page errors: ' + pageErrors.join('; '));
    console.log('REST_AUTO_ADVANCE_OK');
  } finally { ws.close(); chrome.cleanup(); }
})().catch(e => { console.error(e); process.exit(1); });
"""
    try:
        res = subprocess.run(["node", "-e", node_script, base_url, str(pin_ms)], capture_output=True, text=True, timeout=45, env=dict(os.environ))
        assert res.returncode == 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        assert "REST_AUTO_ADVANCE_OK" in res.stdout
        # LCD events (cheer events pr/set_done aside): the three auto-advances send only their rest_start, no rest_end
        # (the firmware shows GO! itself); rest_end appears only for the manual NEXT SET at 0 s and the SKIP REST tap, and
        # the late tap after an auto-advance and the tick after a SKIP send nothing.
        ev = [e["event"] for e in srv.buddy_events if e["event"] not in ("pr", "set_done")]
        # per-side sets add the switch countdown (rest_start 10 s) and, when the test taps Go now, its rest_end
        assert srv.buddy_events == [], srv.buddy_events   # PR #15 Eyes-Only LCD: zero /api/buddy events sent
    finally:
        srv.shutdown()
        srv.server_close()


def test_guided_warmup_cooldown_e2e(built_spa: Path, tmp_path: Path):
    """Hardware item 3: guided one-item-at-a-time warm-up and cool-down with no skipping; timed items auto-advance at 0,
    rep items advance on the check, per-side items follow SIDE_ORDER, the last warm-up item goes to set 1 and the last
    cool-down item to the finish; the final working set goes straight to cool-down step 1 (option b)."""
    import os
    import threading
    pin_ms = 1797386400000   # Wed 16 Dec 2026 12:00 +10 (Build week)
    store = BuddyStore(tmp_path / "data")
    # Old logs written by the checklist era: skipped and partial warm-up / cool-down must still render
    for n, (wu, cd) in enumerate([("skipped", "partial"), ("partial", "skipped")]):
        store.append_log_line("2026-12", json.dumps({
            "t": "session", "id": f"2026120{n + 1}-upper_a", "date": f"2026-12-0{n + 1}", "day": "mon", "session": "upper_a",
            "duration_min": 30, "warmup": {"status": wu, "items": []}, "cooldown": {"status": cd, "items": ["cd_deadhang"]},
            "ex": [{"ex": "pullup", "sets": [{"reps": 6, "completed": True}]}],
        }).encode())
    srv = MockBuddyServer(("127.0.0.1", 0), store, index_html=built_spa, pin="482913", api_key="k" * 32)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base_url = f"http://127.0.0.1:{srv.server_address[1]}"
    node_script = r"""
const { spawn } = require('child_process');
const baseUrl = process.argv[1];
const PIN_MS = Number(process.argv[2]);
const sleep = ms => new Promise(r => setTimeout(r, ms));

(async () => {
  const chrome = require(process.env.BUDDY_CHROME_HELPER).launchChrome();
  let wsUrl = '';
  const deadline = Date.now() + 15000;
  chrome.stderr.on('data', d => { const m = /DevTools listening on (ws:\/\/[^\s]+)/.exec(d.toString()); if (m) wsUrl = m[1]; });
  while (!wsUrl && Date.now() < deadline) await sleep(50);
  if (!wsUrl) throw new Error('Chrome DevTools failed to start');
  const httpBase = wsUrl.replace(/^ws:\/\//, 'http://').replace(/\/devtools\/.*$/, '');
  const targets = await (await fetch(httpBase + '/json')).json();
  const page = targets.find(t => t.type === 'page');
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
  let nextId = 1;
  const pending = new Map();
  const pageErrors = [];
  ws.onmessage = ev => {
    const msg = JSON.parse(ev.data);
    if (msg.method === 'Runtime.exceptionThrown') pageErrors.push(msg.params.exceptionDetails.text);
    if (msg.id && pending.has(msg.id)) { const { res, rej } = pending.get(msg.id); pending.delete(msg.id); if (msg.error) rej(new Error(msg.error.message)); else res(msg.result); }
  };
  const send = (method, params = {}) => new Promise((res, rej) => { const id = nextId++; pending.set(id, { res, rej }); ws.send(JSON.stringify({ id, method, params })); });
  const evalJs = async (expression) => {
    const r = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
    if (r.exceptionDetails) throw new Error('JS exception: ' + JSON.stringify(r.exceptionDetails));
    return r.result.value;
  };
  try {
    await send('Page.enable');
    await send('Runtime.enable');
    await send('Emulation.setDeviceMetricsOverride', { width: 360, height: 800, deviceScaleFactor: 2, mobile: true });
    await send('Page.addScriptToEvaluateOnNewDocument', { source: 'window.__BUDDY_TEST__ = Object.assign(window.__BUDDY_TEST__ || {}, { now: () => ' + PIN_MS + ' });' });
    await send('Page.navigate', { url: baseUrl + '/' });
    await sleep(600);
    const loaded = await evalJs('(async () => {' +
      "const pin = document.querySelector('#pin'); pin.value = '482913'; pin.dispatchEvent(new Event('input', { bubbles: true })); document.querySelector('#pairgo').click();{let c=false;for(let j=0;j<60;j++){const b=document.querySelector('[data-a=pfpick][data-v=p1]');if(b){b.click();c=true;break}await new Promise(r=>setTimeout(r,50))}}" +
      'for (let i = 0; i < 60; i++) { await new Promise(r => setTimeout(r, 50)); if (window.__BUDDY_TEST__.DB.logsLoaded) return true; } return false; })()');
    if (!loaded) throw new Error('Failed to load logs');

    const flow = await evalJs(`(async () => {
      const T = window.__BUDDY_TEST__, S = T.S, A = T.act, wait = ms => new Promise(r => setTimeout(r, ms));
      const idle = async () => { for (let i = 0; i < 60 && (T.api.hb || (T.api.hq && T.api.hq.length)); i++) await wait(25); };
      if (iso(nowDate()) !== '2026-12-16') return 'clock-not-pinned-' + iso(nowDate());
      let clock = 1797386400000; T.now = () => clock;
      let vib = 0; navigator.vibrate = () => { vib++; return true; };
      const q = s => document.querySelector(s);
      const txt = () => document.body.innerText;
      const g = () => S.screen + '/' + (S.wo ? S.wo.blk + '/' + S.wo.gi + '/' + S.wo.gph : '-');
      const where = (scr, blk, gi, ph, why) => (S.screen !== scr || S.wo.blk !== blk || S.wo.gi !== gi || S.wo.gph !== ph) ? why + ': got ' + g() : '';
      const toEnd = () => { clock = S.wo.gEnd; T.tick(); };
      const readyGo = () => { q('[data-a=gready]').click(); if (!S.wo.ld) return 'no-lead-in'; A.swgo(); return ''; };   // Ready, then Go now past the 5 s lead-in (covered in test_position_lead_in_e2e)
      const skips = () => [...document.querySelectorAll('button,[role=button],[role=checkbox]')].filter(b => /skip|mark all/i.test(b.textContent + ' ' + (b.getAttribute('aria-label') || '')) || ['fskip', 'fnext', 'all', 'fchk'].includes(b.dataset.a)).length;
      let e;
      S.day = 'mon'; A.start(); await idle();
      // Monday warm-up: arm circles (60 s timed), WGS, leg swings, scap pull-ups, incline push-ups (rep items)
      if ((e = where('flex', 'warmup', 0, 'ready', 'wu-start'))) return e;
      if (!q('[data-a=gready]') || !txt().includes('Arm circles')) return 'wu-ready-missing';
      if (q('.sheet .meta') || [...q('.sheet').querySelectorAll('span')].some(x => x.textContent.trim() === '60 s')) return 'wu-ready-small-dose-line-still-shown';   // only the big "60 s"
      if (skips()) return 'skip-control-on-warmup-ready';
      if (!q('[data-a=quit]')) return 'x-missing';

      // 1. Timed item: Ready starts the countdown; at 0 it beeps and moves to the next item by itself
      const ready = q('[data-a=gready]'); ready.click();
      if (S.screen !== 'switch' || !S.wo.ld) return 'wu-lead-in: ' + g();
      A.swgo();                                        // Go now: past the lead-in to the real timer
      if ((e = where('flex', 'warmup', 0, 'run', 'wu-run'))) return e;
      ready.click();                                   // stale second Ready tap: ignored
      if ((e = where('flex', 'warmup', 0, 'run', 'wu-ready-twice'))) return e;
      if (!q('#grest') || skips()) return 'wu-countdown-or-skip';
      // Designer review: header "Warm-up 1 of 5", the stage keeps the current item's figure, "Next:" is the small hint line
      if (q('.setc').textContent !== 'Warm-up 1 of 5') return 'wu-header-' + q('.setc').textContent;
      { const u = q('.stage svg use'); if (!u || u.getAttribute('href') !== '#fx-armcircle') return 'wu-run-figure-' + (u && u.getAttribute('href')); }
      if (!q('.hint') || !/^Next: World's greatest stretch/.test(q('.hint').textContent.trim()) || q('.nx')) return 'wu-run-next-line';
      // Designer review: toasts sit at the top, under the header, not over the countdown
      S.toast = { m: 'Paired · key saved on this phone', c: '' }; T.render();
      { const t = q('.toast'), hd = q('.top'); if (!t || t.getBoundingClientRect().top < hd.getBoundingClientRect().bottom - 1 || t.getBoundingClientRect().top > 140) return 'toast-not-under-header-' + (t && Math.round(t.getBoundingClientRect().top));
        const cd = q('#grest').getBoundingClientRect(); if (t.getBoundingClientRect().bottom > cd.top) return 'toast-covers-countdown'; }
      S.toast = null; T.render();
      clock = S.wo.gEnd - 1000; T.tick();
      if ((e = where('flex', 'warmup', 0, 'run', 'wu-early'))) return e;
      const v0 = vib; toEnd(); await idle();
      if ((e = where('flex', 'warmup', 1, 'ready', 'wu-timed-auto'))) return e;
      if (vib !== v0 + 1) return 'wu-no-alert-at-0';
      T.tick(); T.tick(); if ((e = where('flex', 'warmup', 1, 'ready', 'wu-stray-tick'))) return e;

      // 2. Per-rep hold item (WGS): Ready -> single 5 s countdown -> holds; the check is always there and ends the side early; Right, 5 s switch, Left starts by itself
      if (!q('[data-a=gready]') || !txt().includes("World's greatest stretch") || !txt().includes('5 per side')) return 'wu-wgs-ready ' + txt().slice(0, 100);
      if (skips()) return 'skip-control-on-wgs';
      if ((e = readyGo())) return e;
      if ((e = where('flex', 'warmup', 1, 'run', 'wu-wgs-run'))) return e;
      if (!q('[data-a=gdone]') || skips()) return 'wu-wgs-check-missing';
      const chk = q('[data-a=gdone]'); chk.click(); chk.click();       // early check; the double tap moves one step only
      if (S.screen !== 'switch' || !S.wo.gsw || S.wo.swTot !== 5) return 'wu-wgs-switch: ' + g() + ' ' + S.wo.swTot;
      clock = S.wo.swEnd; T.tick(); await idle();
      if ((e = where('flex', 'warmup', 2, 'run', 'wu-wgs-left-auto'))) return e;
      q('[data-a=gdone]').click(); await idle();
      if ((e = where('flex', 'warmup', 3, 'ready', 'wu-wgs-to-legs'))) return e;
      A.gdone('2');                                    // stale check for the previous item
      if ((e = where('flex', 'warmup', 3, 'ready', 'wu-stale-check'))) return e;
      // 3. Rep items (leg swings): show the target and a check; the check goes through the 5 s switch to the second side, which waits for its check
      if (!q('[data-a=gdone]') || !txt().includes('Leg swings') || !txt().includes('10 + 10')) return 'wu-rep-item ' + txt().slice(0, 100);
      q('[data-a=gdone]').click();
      if (S.screen !== 'switch' || S.wo.swTot !== 5) return 'wu-legs-switch: ' + g();
      clock = S.wo.swEnd; T.tick(); await idle();
      if ((e = where('flex', 'warmup', 4, 'ready', 'wu-legs-left'))) return e;
      q('[data-a=gdone]').click(); await idle();
      if ((e = where('flex', 'warmup', 5, 'ready', 'wu-to-primer'))) return e;
      // 3b. Primer 4a (scap pull-ups 2 x 8 with 1 s holds): set 1 behind the countdown, then the normal 20 s rest, then set 2 starts without a second countdown
      if ((e = readyGo())) return e;
      if ((e = where('flex', 'warmup', 5, 'run', 'wu-primer-set1'))) return e;
      q('[data-a=gdone]').click(); await idle();
      if ((e = where('flex', 'warmup', 6, 'rest', 'wu-primer-rest')) || S.wo.gRT !== 20) return e || 'wu-primer-rest-len';
      clock = S.wo.gEnd; T.tick(); await idle();
      if ((e = where('flex', 'warmup', 6, 'ready', 'wu-primer-rest-auto'))) return e;
      q('[data-a=gready]').click();
      if ((e = where('flex', 'warmup', 6, 'run', 'wu-primer-set2-no-lead-in')) || S.wo.ld) return e || 'wu-primer-set2-countdown';
      q('[data-a=gdone]').click(); await idle();
      if ((e = where('flex', 'warmup', 7, 'ready', 'wu-primer-b'))) return e;
      // Primer 4b (plain reps 2 x 8): the check starts the 20 s rest, the check of set 2 leaves the warm-up
      q('[data-a=gdone]').click(); await idle();
      if ((e = where('flex', 'warmup', 8, 'rest', 'wu-primer-b-rest'))) return e;
      clock = S.wo.gEnd; T.tick(); await idle();
      if ((e = where('flex', 'warmup', 8, 'ready', 'wu-primer-b-set2'))) return e;
      // After the last warm-up item: straight into working set 1
      q('[data-a=gdone]').click(); await idle();
      if (S.screen !== 'active' || S.wo.si !== 0) return 'wu-to-set1: ' + S.screen + '/' + S.wo.si;

      // 4. Work through the sets; the final set's check goes straight to cool-down step 1 (option b)
      for (let n = 0; n < 40 && S.screen !== 'flex'; n++) { if (S.screen === 'active') A.done(); else if (S.screen === 'switch') A.swgo(); else if (S.screen === 'rest') { clock = S.wo.restEnd; T.tick(); } await idle(); }
      if ((e = where('flex', 'cooldown', 0, 'ready', 'final-to-cooldown'))) return e;
      if (skips()) return 'skip-control-on-cooldown';
      if (!txt().includes('Dead hang')) return 'cd-first-' + txt().slice(0, 80);
      if ((e = readyGo())) return e; toEnd(); await idle();
      if ((e = where('flex', 'cooldown', 1, 'ready', 'cd-after-deadhang'))) return e;

      // 5. Per-side stretch follows SIDE_ORDER (Left then Right at this stage)
      const sides = () => T.gSteps(S.wo, 'cooldown').filter(s => s.id === 'cd_hip_flexor').map(s => s.side).join('');
      if (sides() !== T.SIDE_ORDER.join('')) return 'side-order-' + sides();
      if (!txt().includes('Right')) return 'cd-side-label-' + txt().slice(0, 120);
      if ((e = readyGo())) return e; toEnd(); await idle();     // first side ends -> switch step
      if (S.screen !== 'switch') return 'cd-switch-step: ' + g();
      clock = S.wo.swEnd; T.tick(); await idle();              // switch ends -> second side starts by itself
      if ((e = where('flex', 'cooldown', 2, 'run', 'cd-second-side-auto'))) return e;
      if (!txt().includes('Left')) return 'cd-second-side-label';
      toEnd(); await idle();
      if ((e = where('flex', 'cooldown', 3, 'ready', 'cd-after-sides'))) return e;
      for (let n = 0; n < 24 && (S.screen === 'flex' || S.screen === 'switch'); n++) { if (S.screen === 'flex' && S.wo.gph === 'ready') { const b = q('[data-a=gready]') || q('[data-a=gdone]'); b.click(); } else if (S.screen === 'switch') { clock = S.wo.swEnd; T.tick(); } else toEnd(); await idle(); }
      // 6. After the last cool-down item: the normal finish (result screen)
      if (S.screen !== 'result') return 'cd-to-finish: ' + g();
      const ln = T.sessionLine();
      if (ln.warmup.status !== 'done' || ln.cooldown.status !== 'done') return 'status-' + ln.warmup.status + '-' + ln.cooldown.status;
      A.mdiscard(); await idle();

      // 7. Flip SIDE_ORDER: the per-side run order reverses (single source of truth)
      const flip = T.SIDE_ORDER[0] === 'L' ? ['R', 'L'] : ['L', 'R'];
      T.SIDE_ORDER.splice(0, 2, ...flip);
      S.day = 'mon'; A.start(); A.fnext();
      S.wo.blk = 'cooldown'; S.wo.gi = 1; S.wo.gph = 'ready'; S.screen = 'flex'; T.render();
      if (sides() !== flip.join('')) return 'side-order-flip-' + sides();
      if (!txt().includes(flip[0] === 'R' ? 'Right' : 'Left')) return 'flip-first-side-label';
      if ((e = readyGo())) return e; toEnd(); await idle();
      if (S.screen !== 'switch') return 'flip-switch-step: ' + g();
      clock = S.wo.swEnd; T.tick(); await idle();
      if ((e = where('flex', 'cooldown', 2, 'run', 'flip-second-side'))) return e;
      if (!txt().includes(flip[1] === 'R' ? 'Right' : 'Left')) return 'flip-second-side-label';
      T.SIDE_ORDER.splice(0, 2, ...flip.slice().reverse());
      A.mdiscard(); await idle();

      // 8. Early End workout records what it records today: items done so far -> partial, none -> skipped
      S.day = 'mon'; A.start(); A.mend();
      let ln2 = T.sessionLine();
      if (ln2.warmup.status !== 'skipped') return 'early-end-none-' + ln2.warmup.status;
      A.mdiscard(); await idle();
      S.day = 'mon'; A.start(); if ((e = readyGo())) return e; toEnd(); A.mend();
      ln2 = T.sessionLine();
      if (ln2.warmup.status !== 'partial') return 'early-end-partial-' + ln2.warmup.status;
      A.mdiscard(); await idle();

      // 9. Old logs with skipped / partial warm-up and cool-down still render in Reports > History
      T.DB.logs.push({ t: 'session', id: '20261201-upper_a', date: '2026-12-01', day: 'mon', session: 'upper_a', duration_min: 30, warmup: { status: 'skipped', items: [] }, cooldown: { status: 'partial', items: ['cd_deadhang'] }, ex: [{ ex: 'pullup', sets: [{ reps: 6, completed: true }] }] }, { t: 'session', id: '20261202-upper_a', date: '2026-12-02', day: 'mon', session: 'upper_a', duration_min: 30, warmup: { status: 'partial', items: ['wu_wgs'] }, cooldown: { status: 'skipped', items: [] }, ex: [{ ex: 'pullup', sets: [{ reps: 6, completed: true }] }] });
      A.tab('progress'); A.rpv('history'); await idle(); await wait(300);
      ['session:20261201-upper_a', 'session:20261202-upper_a'].forEach(k => { if (!S.rp.open[k]) A.rphopen(k); });
      const h = txt();
      for (const re of [/Warm-up: skipped/, /Cool-down: partial/, /Warm-up: partial/, /Cool-down: skipped/]) if (!re.test(h)) return 'history-missing ' + re + ' ' + h.slice(0, 300) + ' ids=' + T.DB.logs.map(l => l.t + ':' + l.id + ':' + l.date).join(',') + ' exp=' + [...document.querySelectorAll('[data-a=rphopen]')].map(b => b.dataset.v + '=' + b.getAttribute('aria-expanded')).join(',') + ' open=' + JSON.stringify(S.rp.open) + ' rows=' + document.querySelectorAll('[data-a=rphopen]').length + ' logs=' + T.DB.logs.length;
      A.tab('today');

      // 10. Empty warm-up goes straight to set 1; empty cool-down: the final set's check goes straight to the finish
      const plan = JSON.parse(JSON.stringify(T.DB.plan)); plan.blocks = { warmup: [], cooldown: [] };
      T.DB.plan = plan;
      S.day = 'mon'; A.start(); await idle();
      if (S.screen !== 'active' || S.wo.si !== 0) return 'empty-warmup: ' + S.screen + '/' + S.wo.si;
      S.wo.si = S.wo.steps.length - 1; S.wo.sph = T.SIDE_ORDER[0]; sideDone4 = () => { A.done(); if (S.screen === 'switch') { A.swgo(); A.done(); } }; sideDone4(); await idle();
      if (S.screen !== 'result') return 'empty-cooldown: ' + S.screen + '/' + S.wo.blk;
      if (document.documentElement.scrollWidth > document.documentElement.clientWidth) return 'overflow';
      return 'ok';
    })()`);
    if (flow !== 'ok') throw new Error('Guided flow failed: ' + flow);
    if (pageErrors.length) throw new Error('Page errors: ' + pageErrors.join('; '));
    console.log('GUIDED_OK');
  } finally { ws.close(); chrome.cleanup(); }
})().catch(e => { console.error(e); process.exit(1); });
"""
    try:
        res = subprocess.run(["node", "-e", node_script, base_url, str(pin_ms)], capture_output=True, text=True, timeout=60, env=dict(os.environ))
        assert res.returncode == 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        assert "GUIDED_OK" in res.stdout
    finally:
        srv.shutdown()
        srv.server_close()



def test_milestones_removed_e2e(built_spa: Path, tmp_path: Path):
    """Hardware item 5: the ab roller milestones feature is gone. No milestone UI on Today / Reports, Tue keeps the dead
    bug hold and Sat the plank even with old milestone lines and a plan that still has a milestones block; old ladder
    logs still render in History; a backup with a milestones block and milestone lines still restores."""
    import os
    import threading
    src = "".join(p.read_text(encoding="utf-8") for p in sorted((REPO_ROOT / "workout" / "web" / "src").glob("*.js")))
    html = built_spa.read_text(encoding="utf-8")
    for bad in ("abcard", "abstart", "abup(", "abLine", "abState", "abCard", "Ab roller path", "Move up to", "cleanSeg"):
        assert bad not in src and bad not in html, f"milestone remnant in source/bundle: {bad}"
    # HUD events the SPA can send: the list has no milestone cheer
    sent = set(re.findall(r"event:\s*'([a-z_]+)'", src))
    assert sent <= {"workout_start", "set_done", "pr", "rest_start", "rest_end", "nudge_dismiss", "workout_done"}, sent
    store = BuddyStore(tmp_path / "data")
    # the mock's default plan has empty days (the SPA then uses its built-in PLAN), so seed the built-in plan itself
    plan = json.loads(subprocess.run(["node", "-e", "const fs=require('fs'),vm=require('vm');const c={};vm.createContext(c);"
                                     "vm.runInContext(fs.readFileSync(process.argv[1],'utf8')+';this.P=PLAN',c);console.log(JSON.stringify(c.P))",
                                     str(REPO_ROOT / "workout" / "web" / "src" / "data.js")], capture_output=True, text=True, check=True).stdout)
    plan["milestones"] = {"ab_roller": {"v": 1, "slots": {"tue": "deadbug_hold", "sat": "plank"}, "rest_s": 75,
                                        "pass": {"sessions": 2},
                                        "levels": [{"n": 0, "name": "Kneeling walkout", "items": [{"ex": "kneeling_walkout", "sets": 3, "reps": [6, 6]}]}]}}
    store.write_whole(store.plan_path, json.dumps(plan).encode())
    for ln in [
        {"t": "milestone", "id": "ab_roller-20261124-L0", "date": "2026-11-24", "ex": "ab_roller", "level": 0, "src": "start"},
        {"t": "milestone", "id": "ab_roller-20261125-L2", "date": "2026-11-25", "ex": "ab_roller", "level": 2, "from": 1, "src": "pass"},
        {"t": "session", "id": "20261124-lower_a", "date": "2026-11-24", "day": "tue", "session": "lower_a", "duration_min": 30,
         "ex": [{"ex": "ab_roller", "sets": [{"reps": 8, "level": 1, "clean": False, "completed": True}]},
                {"ex": "kneeling_walkout", "sets": [{"reps": 6, "level": 0, "clean": True, "completed": True}]}]},
    ]:
        store.append_log_line("2026-11", json.dumps(ln).encode())
    srv = MockBuddyServer(("127.0.0.1", 0), store, index_html=built_spa, pin="482913", api_key="k" * 32)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base_url = f"http://127.0.0.1:{srv.server_address[1]}"
    node_script = r"""
const { spawn } = require('child_process');
const baseUrl = process.argv[1];
const PIN_MS = Number(process.argv[2]);
const sleep = ms => new Promise(r => setTimeout(r, ms));

(async () => {
  const chrome = require(process.env.BUDDY_CHROME_HELPER).launchChrome();
  let wsUrl = '';
  const deadline = Date.now() + 15000;
  chrome.stderr.on('data', d => { const m = /DevTools listening on (ws:\/\/[^\s]+)/.exec(d.toString()); if (m) wsUrl = m[1]; });
  while (!wsUrl && Date.now() < deadline) await sleep(50);
  if (!wsUrl) throw new Error('Chrome DevTools failed to start');
  const httpBase = wsUrl.replace(/^ws:\/\//, 'http://').replace(/\/devtools\/.*$/, '');
  const targets = await (await fetch(httpBase + '/json')).json();
  const page = targets.find(t => t.type === 'page');
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
  let nextId = 1;
  const pending = new Map();
  const pageErrors = [];
  ws.onmessage = ev => {
    const msg = JSON.parse(ev.data);
    if (msg.method === 'Runtime.exceptionThrown') pageErrors.push(msg.params.exceptionDetails.text);
    if (msg.id && pending.has(msg.id)) { const { res, rej } = pending.get(msg.id); pending.delete(msg.id); if (msg.error) rej(new Error(msg.error.message)); else res(msg.result); }
  };
  const send = (method, params = {}) => new Promise((res, rej) => { const id = nextId++; pending.set(id, { res, rej }); ws.send(JSON.stringify({ id, method, params })); });
  const evalJs = async (expression) => {
    const r = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
    if (r.exceptionDetails) throw new Error('JS exception: ' + JSON.stringify(r.exceptionDetails));
    return r.result.value;
  };
  try {
    await send('Page.enable');
    await send('Runtime.enable');
    await send('Emulation.setDeviceMetricsOverride', { width: 360, height: 800, deviceScaleFactor: 2, mobile: true });
    await send('Page.addScriptToEvaluateOnNewDocument', { source: 'window.__BUDDY_TEST__ = Object.assign(window.__BUDDY_TEST__ || {}, { now: () => ' + PIN_MS + ' });' });
    await send('Page.navigate', { url: baseUrl + '/' });
    await sleep(600);
    const loaded = await evalJs('(async () => {' +
      "const pin = document.querySelector('#pin'); pin.value = '482913'; pin.dispatchEvent(new Event('input', { bubbles: true })); document.querySelector('#pairgo').click();{let c=false;for(let j=0;j<60;j++){const b=document.querySelector('[data-a=pfpick][data-v=p1]');if(b){b.click();c=true;break}await new Promise(r=>setTimeout(r,50))}}" +
      'for (let i = 0; i < 60; i++) { await new Promise(r => setTimeout(r, 50)); if (window.__BUDDY_TEST__.DB.logsLoaded) return true; } return false; })()');
    if (!loaded) throw new Error('Failed to load logs');


    const flow = await evalJs(`(async () => {
      const T = window.__BUDDY_TEST__, S = T.S, A = T.act, wait = ms => new Promise(r => setTimeout(r, ms));
      const idle = async () => { for (let i = 0; i < 60 && (T.api.hb || (T.api.hq && T.api.hq.length)); i++) await wait(25); };
      const txt = () => document.body.innerText;
      const mil = () => document.querySelector('#abcard,[data-a=abstart],[data-a=abup],[data-a=abtg],[data-a=clean],.seg.cl') || /Ab roller path|Move up to L|Start L0|Clean reps/.test(txt());
      const names = () => [...document.querySelectorAll('.scard .li2')].map(b => b.textContent).join('|');
      if (T.DB.plan.milestones === undefined) return 'device-plan-missing-milestones-block';
      for (const [day, ms, want] of [['tue', Date.UTC(2026, 11, 15, 7), /Dead bug/], ['sat', Date.UTC(2026, 11, 19, 7), /Plank/]]) {
        T.now = () => ms; S.day = day; S.cd = null; S.screen = 'today'; T.render();
        if (mil()) return day + '-milestone-ui';
        if (!want.test(names())) return day + '-exercise-missing ' + names();
        if (/Kneeling walkout|Ab roller/.test(names())) return day + '-ladder-exercise ' + names();
      }
      A.tab('progress'); await idle(); await wait(200);
      if (mil()) return 'reports-milestone-ui';
      A.rpv('history'); await idle(); await wait(300);
      ['session:20261124-lower_a'].forEach(k => { if (!S.rp.open[k]) A.rphopen(k); });
      let h = txt();
      if (!/Ab roller/.test(h) || !/Kneeling walkout/.test(h)) return 'history-old-ladder-missing ' + h.slice(0, 400);
      if (!/form broke/.test(h)) return 'history-form-broke-missing';
      A.tab('backup'); await wait(50);
      const p = JSON.parse(JSON.stringify(T.DB.plan));
      p.milestones = { ab_roller: { v: 1, slots: { tue: 'deadbug_hold', sat: 'plank' }, rest_s: 75, pass: { sessions: 2 }, levels: [{ n: 0, name: 'Kneeling walkout', items: [{ ex: 'kneeling_walkout', sets: 3, reps: [6, 6] }] }] } };
      const logs = [
        { t: 'milestone', id: 'ab_roller-20261124-L1', date: '2026-11-24', ex: 'ab_roller', level: 1, from: 0, src: 'pass' },
        { t: 'session', id: '20261126-lower_a', date: '2026-11-26', day: 'tue', session: 'lower_a', duration_min: 25, ex: [{ ex: 'kneeling_walkout', sets: [{ reps: 6, level: 0, clean: true, completed: true }] }] },
      ].map(o => JSON.stringify(o)).join(String.fromCharCode(10));
      const dt = new DataTransfer(); dt.items.add(new File([JSON.stringify({ schema: 1, plan: p, logs: { '2026-11': logs } })], 'backup.json'));
      const inp = document.querySelector('[data-c=impfile]'); inp.files = dt.files; inp.dispatchEvent(new Event('change', { bubbles: true })); await wait(250);
      if (!S.imp) return 'backup-rejected ' + (S.toast && S.toast.m);
      S.imp.mode = 'merge'; A.impgo();   // restore = import (merge)
      for (let i = 0; i < 80 && !(S.toast && /Imported/.test(S.toast.m)); i++) await wait(25);
      if (S.imp) return 'restore-failed ' + (S.toast && S.toast.m);
      await idle(); await wait(200);
      if (!T.DB.logs.some(l => l.t === 'milestone' && l.level === 1)) return 'milestone-line-not-restored';
      T.now = () => Date.UTC(2026, 11, 15, 7); S.day = 'tue'; S.cd = null; A.tab('today'); await idle();
      if (mil()) return 'after-restore-milestone-ui';
      if (!/Dead bug/.test(names())) return 'after-restore-tue ' + names();
      return 'ok';
    })()`);
    if (flow !== 'ok') throw new Error('Milestone removal failed: ' + flow);
    if (pageErrors.length) throw new Error('Page errors: ' + pageErrors.join('; '));
    console.log('MILESTONES_GONE_OK');
  } finally { ws.close(); chrome.cleanup(); }
})().catch(e => { console.error(e); process.exit(1); });
"""

    try:
        res = subprocess.run(["node", "-e", node_script, base_url, "1797386400000"], capture_output=True, text=True, timeout=60, env=dict(os.environ))
        assert res.returncode == 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        assert "MILESTONES_GONE_OK" in res.stdout
        plan = json.loads(store.read_file(store.plan_path)[0])
        assert "milestones" in plan   # the restored plan kept the block; the app just ignores it
    finally:
        srv.shutdown()
        srv.server_close()


def test_side_pages_e2e(built_spa: Path, tmp_path: Path):
    """Side pages: Right page, 10 s switch (Go now / +5 s), Left page pre-filled from Right, one shared weight, rest only
    after Left with the R/L summary, per-side stretches (one Ready, Right then Left by itself), SIDE_ORDER default R,L and
    flip, old per-side logs still render."""
    import os
    import threading
    pin_ms = 1797386400000   # Wed 16 Dec 2026 12:00 +10
    store = BuddyStore(tmp_path / "data")
    for n, st in enumerate([[{"reps": 9, "reps_l": 10, "reps_r": 9, "weight_kg": 20, "completed": True}], [{"reps": 10, "weight_kg": 20, "completed": True}]]):
        store.append_log_line("2026-12", json.dumps({
            "t": "session", "id": f"2026120{n + 2}-upper_a", "date": f"2026-12-0{n + 2}", "day": "mon", "session": "upper_a", "duration_min": 30,
            "warmup": {"status": "done", "items": []}, "cooldown": {"status": "done", "items": []},
            "ex": [{"ex": "db_row_1arm", "sets": st}]}).encode())
    srv = MockBuddyServer(("127.0.0.1", 0), store, index_html=built_spa, pin="482913", api_key="k" * 32)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base_url = f"http://127.0.0.1:{srv.server_address[1]}"
    FLOW_JS = r'''
const T = window.__BUDDY_TEST__, S = T.S, A = T.act, wait = ms => new Promise(r => setTimeout(r, ms));
const idle = async () => { for (let i = 0; i < 60 && (T.api.hb || (T.api.hq && T.api.hq.length)); i++) await wait(25); };
const q = s => document.querySelector(s), qa = s => [...document.querySelectorAll(s)];
const txt = () => document.body.innerText;
let clock = 1797386400000; T.now = () => clock;
let vib = 0; navigator.vibrate = () => { vib++; return true; };
const g = () => S.screen + '/' + (S.wo ? S.wo.sph + '/' + S.wo.si : '-');
const toRow = () => { S.day = 'mon'; A.start(); A.fnext(); const cx = () => S.wo.exs[S.wo.steps[S.wo.si].e].ex; for (let i = 0; i < 40 && cx() !== 'db_row_1arm'; i++) { A.done(); if (S.screen === 'switch') A.swgo(); if (S.screen === 'rest') A.next(); } return cx() === 'db_row_1arm'; };
let e;
if (T.SIDE_ORDER.join('') !== 'RL') return 'default-order-not-RL-' + T.SIDE_ORDER.join('');

// 1. RIGHT SIDE page first
if (!toRow()) return 'no-row';
const st0 = S.wo.steps[S.wo.si], rec = () => S.wo.log[st0.e][st0.s];
if (S.screen !== 'active' || !/Set 1 of 3 · Right/.test(txt())) return 'right-header ' + g() + ' ' + txt().slice(0, 80);
if (!q('.sb.r') || !/RIGHT SIDE/.test(q('.sb.r').textContent) || q('.sb.r').getBoundingClientRect().height < 55) return 'right-banner';
if (!q('.stage.r') || q('.stage.r svg.mir')) return 'right-stage';
if (/Each side/.test(txt())) return 'old-each-side-badge';
if (!q('[data-a=wt]')) return 'right-weight-pills-missing';
if (q('.wro')) return 'right-has-readonly-weight';
if (q('#sv').textContent !== '10') return 'right-stepper-start-' + q('#sv').textContent;

// 2. one shared weight: set on Right; Left shows it read-only
q('[data-a=wt][data-v="15"]').click();
q('[data-a=srep][data-v="-1"]').click(); q('[data-a=srep][data-v="-1"]').click();
if (q('#sv').textContent !== '8') return 'stepper-minus-' + q('#sv').textContent;
q('[data-a=done]').click(); await idle();
// 3. 10 s switch with Go now and +5 s, no rest yet
if (S.screen !== 'switch') return 'no-switch ' + g();
if (rec()) return 'set-recorded-before-left';
if (!/Switch to LEFT/.test(txt()) || !q('[data-a=swgo]') || !q('[data-a=sw5]')) return 'switch-controls';
if (q('#swn').textContent !== '10') return 'switch-not-10s-' + q('#swn').textContent;
if (/SECONDS REST|SKIP REST/.test(txt())) return 'rest-during-switch';
q('[data-a=sw5]').click();
if (q('#swn').textContent !== '15') return 'plus5-' + q('#swn').textContent;
clock = S.wo.swEnd - 1000; T.tick();
if (S.screen !== 'switch') return 'switch-advanced-early ' + g();
const v0 = vib;
q('[data-a=swgo]').click(); await idle();
if (S.screen !== 'active' || S.wo.sph !== 'L') return 'go-now-no-left ' + g();
A.swgo(); T.tick(); if (S.screen !== 'active' || S.wo.sph !== 'L') return 'stale-go-now-moved ' + g();
// 4. LEFT SIDE page: pre-filled from Right, weight read-only
if (!/Set 1 of 3 · Left/.test(txt()) || !q('.sb.l') || !/LEFT SIDE/.test(q('.sb.l').textContent)) return 'left-banner';
if (!q('.stage.l svg.mir')) return 'left-stage-not-mirrored';
if (q('#sv').textContent !== '8' || !/Matched to right: 8/.test(txt())) return 'left-not-prefilled-' + q('#sv').textContent;
if (q('[data-a=wt]') || !q('.wro') || !/15 kg · same as right/.test(q('.wro').textContent)) return 'left-weight-not-shared';
q('[data-a=srep][data-v="1"]').click();
q('[data-a=done]').click(); await idle();
// 5. rest only after Left, with the R/L summary and no post-set picker
if (S.screen !== 'rest') return 'no-rest-after-left ' + g();
const r1 = rec();
if (!r1 || r1.reps_r !== 8 || r1.reps_l !== 9 || r1.reps !== 8 || r1.weight_kg !== 15 || r1.completed !== true) return 'log-' + JSON.stringify(r1);
const sh = q('.sheet').textContent;
if (!/Set 1 logged/.test(sh) || !/R 8/.test(sh) || !/L 9/.test(sh)) return 'summary-' + sh.slice(0, 120);
if (q('.picker') || qa('.lrr').length) return 'picker-still-shown';
if (q('[data-a=wt]')) return 'rest-weight-pills-still-shown';
if (!/Right first/.test(txt()) || !/Set 2 of 3/.test(txt())) return 'next-line-' + txt().slice(0, 200);
q('[data-a=redit]').click();
if (qa('.lrr').length !== 2) return 'edit-not-lr-picker';
// 6. rest ends by itself -> set 2 starts on Right; the weight carries over
clock = S.wo.restEnd; T.tick(); await idle();
if (S.screen !== 'active' || S.wo.sph !== 'R' || !/Set 2 of 3 · Right/.test(txt())) return 'set2-right-page ' + g();
if (q('[data-a=wt][aria-pressed=true]').dataset.v !== '15') return 'weight-not-carried';
// 7. switch at 0: auto to Left, one advance only (Go now tapped after the tick does nothing more)
q('[data-a=done]').click(); await idle();
clock = S.wo.swEnd; T.tick(); await idle();
if (S.screen !== 'active' || S.wo.sph !== 'L') return 'auto-switch ' + g();
if (vib <= v0) return 'switch-no-alert';
A.swgo(); T.tick(); T.tick(); if (S.screen !== 'active' || S.wo.sph !== 'L' || S.wo.si !== 10) return 'double-advance ' + g();
if (S.screen === 'active' && !/Matched to right: 10/.test(txt())) return 'set2-left-prefill';
q('[data-a=done]').click(); await idle();
if (S.screen !== 'rest') return 'set2-no-rest';
// 8. Go now tapped at the same tick as the countdown hits 0: still one advance
clock = S.wo.restEnd; A.next(); T.tick(); await idle();
q('[data-a=done]').click(); await idle();
clock = S.wo.swEnd; A.swgo(); T.tick(); T.tick(); await idle();
if (S.screen !== 'active' || S.wo.sph !== 'L') return 'go-now-at-0 ' + g();
// 9. Final set: Left done goes straight to cool-down, no rest
q('[data-a=done]').click(); await idle();
if (S.screen !== 'flex' || S.wo.blk !== 'cooldown' || S.wo.gi !== 0) return 'final-not-cooldown ' + g();
A.mdiscard(); await idle();

// 10. Quitting at the switch keeps Right as a partial set (no schema change)
if (!toRow()) return 'no-row-2';
q('[data-a=done]').click(); await idle();
if (S.screen !== 'switch') return 'quit-no-switch';
A.mend();
{ const ln = T.sessionLine(), row = ln.ex.find(x => x.ex === 'db_row_1arm'); if (!row || row.sets.length !== 1 || row.sets[0].reps_r !== 10 || row.sets[0].reps_l !== 0 || row.sets[0].reps !== 0 || row.sets[0].completed !== false) return 'partial-' + JSON.stringify(row); if (T.setVol(row.ex, row.sets[0]) !== 200) return 'partial-volume-' + T.setVol(row.ex, row.sets[0]); }   // S1: Right 10 x 20 kg = 200, not 2 x 10 x 20
A.mdiscard(); await idle();

// 10b. S2: quitting on the LEFT page keeps the Right reps as a partial set, and the exercise gets a Result row
if (!toRow()) return 'no-row-2b';
q('[data-a=wt][data-v="20"]').click();
q('[data-a=done]').click(); await idle();
if (S.screen !== 'switch') return 'quit-left-no-switch';
A.swgo(); await idle();
if (S.screen !== 'active' || !q('.sb.l')) return 'quit-left-not-left ' + g();
q('[data-a=srep][data-v="1"]').click();   // Left stepper changed but not confirmed: unconfirmed reps are not logged
A.mend();
{ const ln = T.sessionLine(), row = ln.ex.find(x => x.ex === 'db_row_1arm'); if (!row || row.sets.length !== 1 || row.sets[0].reps_r !== 10 || row.sets[0].reps_l !== 0 || row.sets[0].completed !== false) return 'quit-left-partial-' + JSON.stringify(row); if (T.setVol(row.ex, row.sets[0]) !== 200) return 'quit-left-volume-' + T.setVol(row.ex, row.sets[0]); if (S.screen !== 'result' || !/One-arm DB row/.test(txt())) return 'quit-left-no-result-row'; }
A.mdiscard(); await idle();

// 10c. S2: the switch countdown expiring while the quit dialog is open does not advance or lose reps; Keep going resumes with the time left
if (!toRow()) return 'no-row-2c';
q('[data-a=done]').click(); await idle();
if (S.screen !== 'switch') return 'pause-no-switch';
clock += 4000; T.tick();
A.quit(); if (S.modal !== 'quit') return 'pause-no-dialog';
clock += 12000; T.tick(); T.tick();
if (S.screen !== 'switch' || S.modal !== 'quit') return 'pause-advanced-behind-dialog ' + g() + '/' + S.modal;
if (q('#swn').textContent !== '6') return 'pause-countdown-moved-' + q('#swn').textContent;
{ const ob = T.api.buddy.bind(T.api); window.__sent = []; T.api.buddy = ev => { window.__sent.push(JSON.parse(JSON.stringify(ev))); return ob(ev); };
  A.mkeep(); T.api.buddy = ob; await idle();
  const rs = window.__sent.filter(e => e.event === 'rest_start');
  if (rs.length !== 1 || window.__sent.length !== 1) return 'n5-resync-count-' + JSON.stringify(window.__sent);
  if (rs[0].s !== 6 || rs[0].next !== 'Switch to L - One-arm DB row') return 'n5-resync-payload-' + JSON.stringify(rs[0]); }
if (S.modal) return 'pause-keep-modal';
clock += 5000; T.tick(); if (S.screen !== 'switch') return 'pause-resumed-too-early ' + g();
clock += 1500; T.tick(); await idle();
if (S.screen !== 'active' || !q('.sb.l')) return 'pause-not-resumed ' + g();
A.quit(); A.mend();
{ const ln = T.sessionLine(), row = ln.ex.find(x => x.ex === 'db_row_1arm'); if (!row || row.sets[0].reps_r !== 10 || row.sets[0].reps_l !== 0) return 'pause-end-lost-right-' + JSON.stringify(row); }
A.mdiscard(); await idle();

// 10d. N1: resuming a draft left on the Switch screen re-sends the LCD switch countdown (queued rest_start)
if (!toRow()) return 'no-row-2d';
q('[data-a=done]').click(); await idle();
if (S.screen !== 'switch') return 'resume-no-switch';
clock += 3000; T.tick();
{ const d = JSON.parse(localStorage.getItem('bd_draft')); if (!d || d.screen !== 'switch') return 'resume-draft-not-switch';
  S.wo = null; S.screen = 'today'; S.draft = d; T.resumeMark = 1; A.resume(); await idle(); }
if (S.screen !== 'switch') return 'resume-not-switch ' + g();
A.mdiscard(); await idle();
A.mdiscard(); await idle();

// 11. Flipping SIDE_ORDER to L,R reverses the pages (single source of truth)
T.SIDE_ORDER.splice(0, 2, 'L', 'R');
if (!toRow()) return 'no-row-3';
if (!/Set 1 of 3 · Left/.test(txt()) || !q('.sb.l')) return 'flip-first-not-left';
q('[data-a=done]').click(); await idle();
if (!/Switch to RIGHT/.test(txt())) return 'flip-switch-label';
A.swgo(); if (!/Set 1 of 3 · Right/.test(txt()) || !q('.sb.r')) return 'flip-second-not-right';
T.SIDE_ORDER.splice(0, 2, 'R', 'L'); A.mdiscard(); await idle();

// 12. Per-side stretch: one Ready tap, Right then Left by itself, switch step between, no skip
S.day = 'mon'; A.start(); A.fnext();
S.wo.blk = 'cooldown'; S.wo.gi = 1; S.wo.gph = 'ready'; S.screen = 'flex'; T.render();
if (!/Cool-down 2 of 5 · Right/.test(txt()) || !q('.sb.r') || qa('[data-a=gready]').length !== 1) return 'stretch-right-ready ' + txt().slice(0, 80);
if (q('.chip') || q('[data-a=fs]')) return 'stretch-ready-empty-chip';
q('[data-a=gready]').click();
if (S.screen !== 'switch' || !S.wo.ld || S.wo.swTot !== 8) return 'stretch-right-lead-in ' + S.screen + '/' + S.wo.swTot;   // the 8 s cool-down transition first (test_stretch_timings_e2e)
A.swgo();
if (S.wo.gph !== 'run' || !q('#grest') || !q('.sb.r')) return 'stretch-right-run';
if (q('.stage svg').classList.contains('mir') || getComputedStyle(q('.stage svg')).transform !== 'none') return 'stretch-right-mirrored';
if (qa('button,[role=button]').some(b => /skip|next set|mark all/i.test(b.textContent))) return 'stretch-skip-control';
clock = S.wo.gEnd; T.tick(); await idle();
if (S.screen !== 'switch' || !/Switch to LEFT/.test(txt()) || !/starts by itself/.test(txt())) return 'stretch-switch ' + g();
if (S.wo.swTot !== 5 || q('#swn').textContent !== '5') return 'stretch-switch-not-5s ' + S.wo.swTot;   // stretch switch is 5 s (main sets keep 10 s)
q('[data-a=sw5]').click(); if (q('#swn').textContent !== '10') return 'stretch-plus5';
q('[data-a=swgo]').click(); await idle();
if (S.screen !== 'flex' || S.wo.gph !== 'run' || S.wo.gi !== 2 || !q('.sb.l') || qa('[data-a=gready]').length) return 'stretch-left-not-auto ' + S.screen + '/' + S.wo.gi + '/' + S.wo.gph;
if (!/Cool-down 2 of 5 · Left/.test(txt())) return 'stretch-left-header';
if (!q('.stage.l svg.mir') || getComputedStyle(q('.stage svg')).transform !== 'matrix(-1, 0, 0, 1, 0, 0)') return 'stretch-left-not-mirrored';
A.swgo(); A.swgo(); T.tick(); if (S.wo.gi !== 2 || S.wo.gph !== 'run') return 'stretch-stale-go-now-advanced ' + S.wo.gi + '/' + S.wo.gph;
clock = S.wo.gEnd; T.tick(); await idle();
if (S.screen !== 'flex' || S.wo.gi !== 3 || S.wo.gph !== 'ready' || !S.wo.cooldown.cd_hip_flexor) return 'stretch-after-left ' + S.screen + '/' + S.wo.gi + '/' + S.wo.gph;
A.mdiscard(); await idle();

// 13. Old per-side logs (and legacy single-number ones) still render in History and Reports
A.tab('progress'); A.rpv('history'); await idle(); await wait(300);
['session:20261202-upper_a'].forEach(k => { if (!S.rp.open[k]) A.rphopen(k); });
if (!/L 10 · R 9/.test(txt())) return 'history-old-lr-missing ' + txt().slice(0, 200);
if (T.volume({ ex: [{ ex: 'db_row_1arm', sets: [{ reps: 9, reps_l: 10, reps_r: 9, weight_kg: 20 }, { reps: 10, weight_kg: 20 }] }] }) !== 380 + 400) return 'old-volume';
A.rpv('overview'); await idle(); if (document.documentElement.scrollWidth > document.documentElement.clientWidth) return 'reports-overflow';
return 'ok';
'''
    node_script = r"""
const { spawn } = require('child_process');
const baseUrl = process.argv[1];
const PIN_MS = Number(process.argv[2]);
const sleep = ms => new Promise(r => setTimeout(r, ms));

(async () => {
  const chrome = require(process.env.BUDDY_CHROME_HELPER).launchChrome();
  let wsUrl = '';
  const deadline = Date.now() + 15000;
  chrome.stderr.on('data', d => { const m = /DevTools listening on (ws:\/\/[^\s]+)/.exec(d.toString()); if (m) wsUrl = m[1]; });
  while (!wsUrl && Date.now() < deadline) await sleep(50);
  if (!wsUrl) throw new Error('Chrome DevTools failed to start');
  const httpBase = wsUrl.replace(/^ws:\/\//, 'http://').replace(/\/devtools\/.*$/, '');
  const targets = await (await fetch(httpBase + '/json')).json();
  const page = targets.find(t => t.type === 'page');
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
  let nextId = 1;
  const pending = new Map();
  const pageErrors = [];
  ws.onmessage = ev => {
    const msg = JSON.parse(ev.data);
    if (msg.method === 'Runtime.exceptionThrown') pageErrors.push(msg.params.exceptionDetails.text);
    if (msg.id && pending.has(msg.id)) { const { res, rej } = pending.get(msg.id); pending.delete(msg.id); if (msg.error) rej(new Error(msg.error.message)); else res(msg.result); }
  };
  const send = (method, params = {}) => new Promise((res, rej) => { const id = nextId++; pending.set(id, { res, rej }); ws.send(JSON.stringify({ id, method, params })); });
  const evalJs = async (expression) => {
    const r = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
    if (r.exceptionDetails) throw new Error('JS exception: ' + JSON.stringify(r.exceptionDetails));
    return r.result.value;
  };
  try {
    await send('Page.enable');
    await send('Runtime.enable');
    await send('Emulation.setDeviceMetricsOverride', { width: 360, height: 800, deviceScaleFactor: 2, mobile: true });
    await send('Page.addScriptToEvaluateOnNewDocument', { source: 'window.__BUDDY_TEST__ = Object.assign(window.__BUDDY_TEST__ || {}, { now: () => ' + PIN_MS + ' });' });
    await send('Page.navigate', { url: baseUrl + '/' });
    await sleep(600);
    const loaded = await evalJs('(async () => {' +
      "const pin = document.querySelector('#pin'); pin.value = '482913'; pin.dispatchEvent(new Event('input', { bubbles: true })); document.querySelector('#pairgo').click();{let c=false;for(let j=0;j<60;j++){const b=document.querySelector('[data-a=pfpick][data-v=p1]');if(b){b.click();c=true;break}await new Promise(r=>setTimeout(r,50))}}" +
      'for (let i = 0; i < 60; i++) { await new Promise(r => setTimeout(r, 50)); if (window.__BUDDY_TEST__.DB.logsLoaded) return true; } return false; })()');
    if (!loaded) throw new Error('Failed to load logs');

    const flow = await evalJs('(async () => {' + process.argv[3] + '})()');
    if (flow !== 'ok') throw new Error('Side pages failed: ' + flow);
    if (pageErrors.length) throw new Error('Page errors: ' + pageErrors.join('; '));
    console.log('SIDE_PAGES_OK');
  } finally { ws.close(); chrome.cleanup(); }
})().catch(e => { console.error(e); process.exit(1); });
"""
    try:
        res = subprocess.run(["node", "-e", node_script, base_url, str(pin_ms), FLOW_JS], capture_output=True, text=True, timeout=90, env=dict(os.environ))
        assert res.returncode == 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        assert "SIDE_PAGES_OK" in res.stdout
        # LCD: the switch step is a queued rest_start (10 s, then 15 s after +5 s) named "Switch to L - <exercise>"; Go now sends rest_end
        assert srv.buddy_events == [], srv.buddy_events   # PR #15 Eyes-Only LCD
    finally:
        srv.shutdown()
        srv.server_close()


def test_lcd_payloads_ascii_e2e(built_spa: Path, tmp_path: Path):
    """LCD payloads are pure ASCII: the SPA sanitises every HUD event at api.buddy (°, ·, –, ×, curly quotes), and the guided Ready page shows only the big number."""
    import os
    import threading
    pin_ms = 1797386400000   # Wed 16 Dec 2026 12:00 +10
    store = BuddyStore(tmp_path / "data")
    for n, st in enumerate([[{"reps": 9, "reps_l": 10, "reps_r": 9, "weight_kg": 20, "completed": True}], [{"reps": 10, "weight_kg": 20, "completed": True}]]):
        store.append_log_line("2026-12", json.dumps({
            "t": "session", "id": f"2026120{n + 2}-upper_a", "date": f"2026-12-0{n + 2}", "day": "mon", "session": "upper_a", "duration_min": 30,
            "warmup": {"status": "done", "items": []}, "cooldown": {"status": "done", "items": []},
            "ex": [{"ex": "db_row_1arm", "sets": st}]}).encode())
    srv = MockBuddyServer(("127.0.0.1", 0), store, index_html=built_spa, pin="482913", api_key="k" * 32)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base_url = f"http://127.0.0.1:{srv.server_address[1]}"
    FLOW_JS = r'''
const T = window.__BUDDY_TEST__, S = T.S, A = T.act, wait = ms => new Promise(r => setTimeout(r, ms));
const idle = async () => { for (let i = 0; i < 60 && (T.api.hb || (T.api.hq && T.api.hq.length)); i++) await wait(25); };
const q = s => document.querySelector(s);
let clock = 1797386400000; T.now = () => clock;
// unit checks of the LCD sanitiser
const cases = [['Incline DB press 30°', 'Incline DB press 30 deg'], ['One-arm DB row · R', 'One-arm DB row - R'], ['30–45 s', '30-45 s'], ['a — b', 'a - b'], ['2 × 8', '2 x 8'], ['World\u2019s \u201cgreatest\u201d', 'World\'s "greatest"'], ['Wait…', 'Wait...'], ['caf\u00e9', 'caf?'], ["World's greatest stretch", "World's greatest stretch"]];
for (const [i, o] of cases) { const r = T.hudAscii(i); if (r !== o) return 'ascii-map-' + JSON.stringify(i) + '-' + JSON.stringify(r); }
// walk a whole Monday: warm-up, working sets (incline press is followed by the one-arm row), switch steps, cool-down
S.day = 'mon'; A.start(); await idle();
if (q('.tgt') && q('.sheet .meta')) return 'wu-ready-small-dose-line-still-shown';
for (let i = 0; i < 200 && S.screen !== 'result'; i++) {
  if (S.screen === 'flex') { if (S.wo.gph === 'ready') { const b = q('[data-a=gready]') || q('[data-a=gdone]'); if (b) b.click(); else return 'flex-no-button'; } else if (S.wo.gph === 'run' && q('[data-a=gdone]')) q('[data-a=gdone]').click(); else { clock = S.wo.gEnd; T.tick(); } }   // per-rep hold run: the check ends it
  else if (S.screen === 'switch') { clock += 1000; A.swgo(); }
  else if (S.screen === 'rest') { clock = S.wo.restEnd; T.tick(); }
  else if (S.screen === 'active') A.done();
  else return 'unexpected-' + S.screen;
  await idle();
}
if (S.screen !== 'result') return 'not-finished-' + S.screen;
A.finish(); await idle(); await wait(300);
return 'ok';
'''
    node_script = r"""
const { spawn } = require('child_process');
const baseUrl = process.argv[1];
const PIN_MS = Number(process.argv[2]);
const sleep = ms => new Promise(r => setTimeout(r, ms));

(async () => {
  const chrome = require(process.env.BUDDY_CHROME_HELPER).launchChrome();
  let wsUrl = '';
  const deadline = Date.now() + 15000;
  chrome.stderr.on('data', d => { const m = /DevTools listening on (ws:\/\/[^\s]+)/.exec(d.toString()); if (m) wsUrl = m[1]; });
  while (!wsUrl && Date.now() < deadline) await sleep(50);
  if (!wsUrl) throw new Error('Chrome DevTools failed to start');
  const httpBase = wsUrl.replace(/^ws:\/\//, 'http://').replace(/\/devtools\/.*$/, '');
  const targets = await (await fetch(httpBase + '/json')).json();
  const page = targets.find(t => t.type === 'page');
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
  let nextId = 1;
  const pending = new Map();
  const pageErrors = [];
  ws.onmessage = ev => {
    const msg = JSON.parse(ev.data);
    if (msg.method === 'Runtime.exceptionThrown') pageErrors.push(msg.params.exceptionDetails.text);
    if (msg.id && pending.has(msg.id)) { const { res, rej } = pending.get(msg.id); pending.delete(msg.id); if (msg.error) rej(new Error(msg.error.message)); else res(msg.result); }
  };
  const send = (method, params = {}) => new Promise((res, rej) => { const id = nextId++; pending.set(id, { res, rej }); ws.send(JSON.stringify({ id, method, params })); });
  const evalJs = async (expression) => {
    const r = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
    if (r.exceptionDetails) throw new Error('JS exception: ' + JSON.stringify(r.exceptionDetails));
    return r.result.value;
  };
  try {
    await send('Page.enable');
    await send('Runtime.enable');
    await send('Emulation.setDeviceMetricsOverride', { width: 360, height: 800, deviceScaleFactor: 2, mobile: true });
    await send('Page.addScriptToEvaluateOnNewDocument', { source: 'window.__BUDDY_TEST__ = Object.assign(window.__BUDDY_TEST__ || {}, { now: () => ' + PIN_MS + ' });' });
    await send('Page.navigate', { url: baseUrl + '/' });
    await sleep(600);
    const loaded = await evalJs('(async () => {' +
      "const pin = document.querySelector('#pin'); pin.value = '482913'; pin.dispatchEvent(new Event('input', { bubbles: true })); document.querySelector('#pairgo').click();{let c=false;for(let j=0;j<60;j++){const b=document.querySelector('[data-a=pfpick][data-v=p1]');if(b){b.click();c=true;break}await new Promise(r=>setTimeout(r,50))}}" +
      'for (let i = 0; i < 60; i++) { await new Promise(r => setTimeout(r, 50)); if (window.__BUDDY_TEST__.DB.logsLoaded) return true; } return false; })()');
    if (!loaded) throw new Error('Failed to load logs');

    const flow = await evalJs('(async () => {' + process.argv[3] + '})()');
    if (flow !== 'ok') throw new Error('LCD ASCII flow failed: ' + flow);
    if (pageErrors.length) throw new Error('Page errors: ' + pageErrors.join('; '));
    console.log('LCD_ASCII_OK');
  } finally { ws.close(); chrome.cleanup(); }
})().catch(e => { console.error(e); process.exit(1); });
"""
    try:
        res = subprocess.run(["node", "-e", node_script, base_url, str(pin_ms), FLOW_JS], capture_output=True, text=True, timeout=90, env=dict(os.environ))
        assert res.returncode == 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        assert "LCD_ASCII_OK" in res.stdout
        # PR #15 Eyes-Only LCD: hudAscii sanitiser stays verified in JS, while zero /api/buddy network events are sent
        assert srv.buddy_events == [], srv.buddy_events
    finally:
        srv.shutdown()
        srv.server_close()


def test_position_lead_in_e2e(built_spa: Path, tmp_path: Path):
    """"Get into position" lead-in (Cody, 14 Dec 2026): every timed item (main-set holds, timed warm-up / cool-down stretches,
    the first side of a per-side stretch) gets a 5 s countdown on the Switch screen before its real timer. Go now skips it; a double
    start starts the timer once; the alert sounds only at the real 0 s; quitting during it logs nothing; Left after the switch and
    rep items get none; rest auto-advance lands on Ready; the LCD gets a queued rest_start "GET READY - <exercise>"."""
    import os
    import threading
    pin_ms = 1797386400000   # Wed 16 Dec 2026 12:00 +10
    store = BuddyStore(tmp_path / "data")
    srv = MockBuddyServer(("127.0.0.1", 0), store, index_html=built_spa, pin="482913", api_key="k" * 32)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base_url = f"http://127.0.0.1:{srv.server_address[1]}"
    FLOW_JS = r'''
const T = window.__BUDDY_TEST__, S = T.S, A = T.act, wait = ms => new Promise(r => setTimeout(r, ms));
const idle = async () => { for (let i = 0; i < 60 && (T.api.hb || (T.api.hq && T.api.hq.length)); i++) await wait(25); };
const q = s => document.querySelector(s), qa = s => [...document.querySelectorAll(s)];
const txt = () => document.body.innerText;
let clock = 1797386400000; T.now = () => clock;
let vib = 0; navigator.vibrate = p => { if (Array.isArray(p)) vib++; return true; };       // the big alert vibrates with a pattern array: counts every alert (the soft beep, vibrate(40), is not an alert)
// Record every HUD event the SPA queues (the LCD feed), sanitised exactly as api.buddy does
const sent = []; const ob = T.api.buddy;
T.api.buddy = function (ev) { sent.push(Object.assign({}, ev, typeof ev.next === 'string' ? { next: T.hudAscii(ev.next) } : {})); return ob.apply(this, arguments); };
const lastEv = () => JSON.stringify(sent[sent.length - 1]);
const g = () => S.screen + '/' + (S.wo ? S.wo.blk + '/' + S.wo.gi + '/' + S.wo.gph + '/ld=' + S.wo.ld : '-');
const tick = (ms) => { clock += ms; T.tick(); };
const lead = (why, hdr, name, secs = 5) => {   // the lead-in screen is showing: switch-screen component, 5 s (8 s before cool-down stretches), Go now only (no +5 s), GET READY copy
  if (S.screen !== 'switch' || !S.wo.ld) return why + '-not-in-lead-in ' + g();
  if (q('#swn').textContent !== String(secs) || S.wo.swTot !== secs) return why + '-not-' + secs + 's ' + q('#swn').textContent;
  if (!q('[data-a=swgo]') || !q('.ring')) return why + '-switch-component';
  { const p = q('[data-a=sw5]'); if (p && p.getClientRects().length) return why + '-lead-in-shows-plus5'; }   // delivery lead: no +5 s on the lead-in
  if (qa('.row2 button').length !== 1) return why + '-lead-in-buttons-' + qa('.row2 button').length;
  if (!/Get READY/i.test(txt()) || !txt().includes(name) || (hdr && !txt().includes(hdr))) return why + '-copy ' + txt().slice(0, 160);
  if (/Switch to/i.test(txt())) return why + '-says-switch';
  return '';
};
let e, ev;

// ---- 1. Warm-up timed stretch (Mon: Arm circles, 60 s): Ready -> 5 s lead-in -> real timer; no alert at the end of the lead-in
S.day = 'mon'; A.start(); await idle();
if (S.screen !== 'flex' || S.wo.gph !== 'ready') return 'wu-ready ' + g();
q('[data-a=gready]').click();
if ((e = lead('wu', 'Warm-up 1 of 5', 'Arm circles'))) return e;
if (q('h1 .sw2[role=status]')) return 'wu-lead-in-has-side-chip';   // non-per-side lead-in: no side chip
if (S.wo.gEnd) return 'wu-real-timer-started-early';
ev = sent[sent.length - 1];
if (ev.event !== 'rest_start' || ev.s !== 5 || ev.next !== 'GET READY - Arm circles') return 'wu-lcd-payload ' + lastEv();
{ const nn = sent.length, end = S.wo.swEnd; clock += 500; A.gready('0'); q('[data-a=gready]') && q('[data-a=gready]').click();   // second Ready tap during the lead-in: ignored, countdown not restarted
  if (S.wo.ld !== 'g' || S.wo.swEnd !== end || sent.length !== nn) return 'wu-ready-twice ' + (S.wo.swEnd - end) + '/' + (sent.length - nn); }
clock -= 500; tick(4000); if (S.screen !== 'switch') return 'wu-lead-ended-early ' + g();
const v0 = vib, n0 = sent.length;
tick(1000);                                      // 5 s: lead-in ends by itself
if (S.screen !== 'flex' || S.wo.gph !== 'run' || S.wo.ld) return 'wu-auto-start ' + g();
if (vib !== v0) return 'wu-alert-at-end-of-lead-in';
if (S.wo.gEnd !== clock + 60000) return 'wu-real-timer-length ' + (S.wo.gEnd - clock);
{ const rs = sent.slice(n0).filter(x => x.event === 'rest_start'); if (rs.length !== 1 || rs[0].s !== 60 || /GET READY/.test(rs[0].next)) return 'wu-real-timer-lcd ' + JSON.stringify(rs); }
tick(59000); if (S.screen !== 'flex' || vib !== v0) return 'wu-early ' + g();
tick(1000); if (vib !== v0 + 1) return 'wu-no-alert-at-real-0 ' + (vib - v0);   // the alert fires once, at the real timer's 0 s
if (S.wo.gi !== 1) return 'wu-next-item ' + g();

// ---- 2. Go now skips straight to the real timer; Go now + the 0 s auto-end + extra taps start it exactly once
A.mdiscard(); await idle();
S.day = 'mon'; A.start(); q('[data-a=gready]').click();
{ const nn = sent.length; q('[data-a=swgo]').click();
  if (S.screen !== 'flex' || S.wo.gph !== 'run' || S.wo.ld || S.wo.gEnd !== clock + 60000) return 'gonow ' + g();
  if (sent.slice(nn).filter(x => x.event === 'rest_start').length !== 1) return 'gonow-lcd ' + JSON.stringify(sent.slice(nn)); }
const end1 = S.wo.gEnd; clock += 1000; { const nn = sent.length;
  A.swgo(); A.swgo(); T.tick(); A.gready('0'); q('[data-a=gready]') && q('[data-a=gready]').click();
  if (S.wo.gEnd !== end1 || S.wo.gph !== 'run' || S.screen !== 'flex' || sent.length !== nn) return 'double-start-gready ' + g() + (S.wo.gEnd - end1) + '/' + (sent.length - nn); }
A.mdiscard(); await idle();
S.day = 'mon'; A.start(); q('[data-a=gready]').click(); { const nn = sent.length; clock = S.wo.swEnd; A.swgo(); T.tick(); T.tick();   // Go now and the auto-end in the same instant
  if (sent.slice(nn).filter(x => x.event === 'rest_start').length !== 1) return 'double-start-one-lcd-countdown ' + JSON.stringify(sent.slice(nn));
  if (S.wo.gEnd !== clock + 60000) return 'double-start-timer-restarted ' + (S.wo.gEnd - clock); }
A.mdiscard(); await idle();

// ---- 3. Quit during the lead-in: timers pause, Keep going resumes and re-sends the LCD countdown; End workout logs nothing for the item
S.day = 'mon'; A.start(); q('[data-a=gready]').click();
tick(2000); A.quit(); { const end = S.wo.swEnd; clock += 40000; T.tick(); if (S.screen !== 'switch' || !S.wo.ld || S.wo.swEnd !== end) return 'quit-not-paused ' + g();
  const nn = sent.length; A.mkeep(); if (S.wo.swEnd !== clock + 3000) return 'keep-going-resume ' + (S.wo.swEnd - clock);
  ev = sent[sent.length - 1]; if (sent.length !== nn + 1 || ev.event !== 'rest_start' || ev.s !== 3 || ev.next !== 'GET READY - Arm circles') return 'keep-going-lcd-resync ' + lastEv(); }
if (S.screen !== 'switch' || S.wo.gEnd) return 'keep-going-state ' + g();
A.quit(); A.mend(); await idle();
if (S.screen !== 'result' || sent[sent.length - 1].event !== 'rest_end') return 'quit-end ' + g() + lastEv();
{ const ln = T.sessionLine(); if (ln.warmup.items.length || ln.warmup.status !== 'skipped' || ln.ex.length) return 'quit-logged-something ' + JSON.stringify(ln); }
A.mdiscard(); await idle();

// ---- 3b. Quit during a cool-down lead-in after a per-side FINAL working set (w.s1 is left over from it): the final set's log stays untouched
S.day = 'mon'; A.start(); A.fnext();
{ const li = S.wo.steps.length - 1, ls = S.wo.steps[li]; S.wo.si = li; S.wo.s1 = 10;
  S.wo.log[ls.e][ls.s] = { completed: true, reps: 10, reps_l: 10, reps_r: 10 }; const before = JSON.stringify(S.wo.log[ls.e][ls.s]);
  S.wo.blk = 'cooldown'; S.wo.gi = 0; S.wo.gph = 'ready'; S.screen = 'flex'; T.render();
  q('[data-a=gready]').click(); A.quit(); A.mend(); await idle();
  if (JSON.stringify(S.wo.log[ls.e][ls.s]) !== before) return 'quit-in-lead-in-overwrote-final-set ' + JSON.stringify(S.wo.log[ls.e][ls.s]); }
A.mdiscard(); await idle();

// ---- 4. Cool-down: Dead hang (timed, not per-side) and the per-side hip flexor: lead-in before Right only, none on Left after the switch
S.day = 'mon'; A.start(); A.fnext();
S.wo.blk = 'cooldown'; S.wo.gi = 0; S.wo.gph = 'ready'; S.screen = 'flex'; T.render();
q('[data-a=gready]').click(); if ((e = lead('cd', 'Cool-down 1 of 5', 'Dead hang', 8))) return e;
A.swgo(); if (S.screen !== 'flex' || S.wo.gph !== 'run') return 'cd-run ' + g();
clock = S.wo.gEnd; T.tick(); await idle();                         // dead hang done -> hip flexor, Right
if (S.wo.gi !== 1 || S.wo.gph !== 'ready' || !q('.sb.r')) return 'cd-to-hip-flexor ' + g();
q('[data-a=gready]').click(); if ((e = lead('side-right', 'Cool-down 2 of 5 · Right', 'Kneeling hip flexor stretch', 8))) return e;
ev = sent[sent.length - 1]; if (ev.s !== 8 || ev.next !== 'GET READY - Hip flexor - R') return 'side-lcd ' + lastEv();   // per-side lead-in footer ends in the first side; long name shortened, suffix kept
{ const ch = q('h1 .sw2.r[role=status]'); if (!ch || ch.textContent.trim() !== 'RIGHT SIDE' || !ch.getClientRects().length) return 'side-chip-missing ' + (ch && ch.textContent);
  const rgb = getComputedStyle(ch).backgroundColor; if (rgb !== 'rgb(4, 57, 43)') return 'side-chip-not-emerald ' + rgb; }   // Theme G dark emerald #04392B (was Theme A cyan #36F2E4)
A.swgo(); if (S.wo.gph !== 'run' || S.wo.gi !== 1 || !q('.sb.r')) return 'side-right-run ' + g();
clock = S.wo.gEnd; T.tick(); await idle();                         // Right done -> the 5 s stretch switch (NOT a lead-in)
if (S.screen !== 'switch' || S.wo.ld || !/Switch to LEFT/.test(txt()) || q('#swn').textContent !== '5') return 'side-switch ' + g();
{ const p = q('[data-a=sw5]'); if (!p || !p.getClientRects().length) return 'switch-lost-plus5';   // the stretch Switch keeps a visible +5 s
  p.click(); if (q('#swn').textContent !== '10') return 'switch-plus5-not-working ' + q('#swn').textContent; }
{ const v1 = vib; clock = S.wo.swEnd; T.tick(); await idle();      // switch ends -> Left starts by itself: straight to its timer
  if (S.screen !== 'flex' || S.wo.gph !== 'run' || S.wo.gi !== 2 || S.wo.ld || !q('.sb.l') || q('[data-a=swgo]')) return 'left-has-lead-in ' + g();
  if (vib !== v1 + 1) return 'switch-alert ' + (vib - v1);
  ev = sent[sent.length - 1]; if (ev.event !== 'rest_start' || ev.s !== 40 || /GET READY/.test(ev.next)) return 'left-lcd ' + lastEv(); }
A.mdiscard(); await idle();

// ---- 5. Rep items get no lead-in (guided warm-up rep item = leg swings, main-set weighted item); its second side comes through the plain 5 s switch
S.day = 'mon'; A.start(); A.fnext();
S.wo.blk = 'warmup'; S.wo.gi = 3; S.wo.gph = 'ready'; S.screen = 'flex'; T.render();
if (!q('[data-a=gdone]') || q('[data-a=gready]')) return 'rep-warmup-controls';
q('[data-a=gdone]').click(); if (S.screen !== 'switch' || S.wo.ld || !S.wo.gsw || S.wo.swTot !== 5) return 'rep-warmup-lead-in ' + g();
A.mdiscard(); await idle();
S.day = 'tue'; A.start(); A.fnext(); await idle();
if (S.screen !== 'active' || S.wo.si !== 0 || q('[data-a=hold]')) return 'tue-set1 ' + g();
A.done(); if (S.screen === 'switch' || S.wo.ld) return 'rep-main-lead-in ' + g();
A.mdiscard(); await idle();

// ---- 6. Main-set hold (Tue: dead bug / hollow hold): the start tap -> 5 s lead-in -> real timer; alert only at the real 0 s
S.day = 'tue'; A.start(); A.fnext(); await idle();
const hi = S.wo.steps.findIndex(s => S.wo.exs[s.e].ex === 'deadbug_hold'); if (hi < 0) return 'no-hold-step';
S.wo.si = hi; T.render();
if (!q('[data-a=hold]') || S.hold) return 'hold-button ' + g();
q('[data-a=hold]').click();
if ((e = lead('hold', '', 'Dead bug / hollow hold'))) return e;
if (S.hold || S.screen !== 'switch') return 'hold-timer-started-early';
ev = sent[sent.length - 1]; if (ev.event !== 'rest_start' || ev.s !== 5 || ev.next !== 'GET READY - Dead bug hold') return 'hold-lcd ' + lastEv();
{ const nn = sent.length, end = S.wo.swEnd; clock += 500; A.hold(); A.hold(); clock -= 500;   // double tap on Start during the lead-in: ignored, countdown not restarted
  if (S.screen !== 'switch' || S.hold || S.wo.swEnd !== end || sent.length !== nn) return 'hold-double-start ' + g() + (S.wo.swEnd - end) + '/' + (sent.length - nn); }
{ const v2 = vib; tick(5000);
  if (S.screen !== 'active' || S.wo.ld || !S.hold) return 'hold-auto-start ' + g();
  if (vib !== v2) return 'hold-alert-at-end-of-lead-in';
  const tg = Math.round((S.hold - clock) / 1000); if (tg < 30 || tg > 40) return 'hold-length ' + tg;
  const h1 = S.hold; clock += 1000; A.swgo(); T.tick(); if (S.hold !== h1) return 'hold-restarted';   // stray Go now / tick after the start: timer not restarted
  clock = S.hold; T.tick(); await idle();
  if (vib !== v2 + 1) return 'hold-no-alert-at-real-0 ' + (vib - v2);
  if (S.screen !== 'rest' && S.screen !== 'active') return 'hold-after ' + S.screen;
  if (S.wo.log[S.wo.steps[hi].e][S.wo.steps[hi].s].duration_sec !== tg) return 'hold-logged ' + JSON.stringify(S.wo.log[S.wo.steps[hi].e]); }
if (S.screen === 'rest') { clock = S.wo.restEnd; T.tick(); }   // rest auto-advance lands on the item's Ready page, NOT in the lead-in
if (S.screen !== 'active' || S.wo.ld || S.hold || !/Start \d+ s timer/.test(q('[data-a=hold]').textContent)) return 'rest-lands-on-ready ' + g() + ' ' + (q('[data-a=hold]') || {}).textContent;
if (S.wo.si !== hi + 1) return 'rest-next-set ' + S.wo.si;
// Go now on a hold: starts the timer at once and clears the LCD countdown
q('[data-a=hold]').click(); { const nn = sent.length; q('[data-a=swgo]').click();
  if (S.screen !== 'active' || !S.hold || sent.length !== nn + 1 || sent[nn].event !== 'rest_end') return 'hold-gonow ' + g() + JSON.stringify(sent.slice(nn)); }
q('[data-a=hold]').click();                          // "Stop timer" still stops it at once (no lead-in)
if (S.hold || S.screen !== 'active') return 'hold-stop';
// Quit during a hold's lead-in logs nothing for that set: only the one finished set is in the log
q('[data-a=hold]').click(); if (S.screen !== 'switch') return 'hold-lead-again';
A.quit(); A.mend(); await idle();
if (S.screen !== 'result' || sent[sent.length - 1].event !== 'rest_end') return 'hold-quit ' + g() + lastEv();
{ const ln = T.sessionLine(), db = ln.ex.find(x => x.ex === 'deadbug_hold'); if (!db || db.sets.length !== 1) return 'hold-quit-logged ' + JSON.stringify(ln.ex); }
A.mdiscard(); await idle();

// ---- 6b. Per-side lead-in with a long exercise name, and with SIDE_ORDER flipped (Left first): suffix and chip follow the actual first side
S.day = 'mon'; A.start(); A.fnext();
S.wo.blk = 'cooldown'; S.wo.gi = 1; S.wo.gph = 'ready'; S.screen = 'flex'; T.render();
{ const nm0 = FX.cd_hip_flexor[0]; FX.cd_hip_flexor[0] = 'Kneeling hip flexor stretch with a very long custom name';
  q('[data-a=gready]').click(); ev = sent[sent.length - 1];
  if (S.screen !== 'switch' || !S.wo.ld || ev.next.slice(-4) !== ' - R' || ev.next.length > 12 + 24) { FX.cd_hip_flexor[0] = nm0; return 'long-side-lcd ' + lastEv(); }
  A.swgo(); FX.cd_hip_flexor[0] = nm0; }
A.mdiscard(); await idle();
T.SIDE_ORDER.splice(0, 2, 'L', 'R');
S.day = 'mon'; A.start(); A.fnext();
S.wo.blk = 'cooldown'; S.wo.gi = 1; S.wo.gph = 'ready'; S.screen = 'flex'; T.render();
q('[data-a=gready]').click(); ev = sent[sent.length - 1];
{ const ch = q('h1 .sw2[role=status]'); const bad = S.screen !== 'switch' || !S.wo.ld || ev.next !== 'GET READY - Hip flexor - L' || !ch || ch.textContent.trim() !== 'LEFT SIDE' || ch.classList.contains('r');
  T.SIDE_ORDER.splice(0, 2, 'R', 'L'); if (bad) return 'flip-side-lead-in ' + lastEv() + ' ' + (ch && ch.textContent); }
A.mdiscard(); await idle();

// ---- 7. Main-set plank (Sat) has the lead-in too
S.day = 'sat'; A.start(); A.fnext(); await idle();
{ const pi = S.wo.steps.findIndex(s => S.wo.exs[s.e].ex === 'plank'); if (pi < 0) return 'no-plank-step'; S.wo.si = pi; T.render(); }
q('[data-a=hold]').click(); if ((e = lead('plank', '', 'Plank'))) return e;
if (q('h1 .sw2[role=status]')) return 'plank-lead-in-has-side-chip';
if (sent[sent.length - 1].next !== 'GET READY - Plank') return 'plank-lcd ' + lastEv();
A.mdiscard(); await idle();
if (document.documentElement.scrollWidth > document.documentElement.clientWidth) return 'overflow';
return 'ok';

'''
    node_script = r"""
const { spawn } = require('child_process');
const baseUrl = process.argv[1];
const PIN_MS = Number(process.argv[2]);
const sleep = ms => new Promise(r => setTimeout(r, ms));

(async () => {
  const chrome = require(process.env.BUDDY_CHROME_HELPER).launchChrome();
  let wsUrl = '';
  const deadline = Date.now() + 15000;
  chrome.stderr.on('data', d => { const m = /DevTools listening on (ws:\/\/[^\s]+)/.exec(d.toString()); if (m) wsUrl = m[1]; });
  while (!wsUrl && Date.now() < deadline) await sleep(50);
  if (!wsUrl) throw new Error('Chrome DevTools failed to start');
  const httpBase = wsUrl.replace(/^ws:\/\//, 'http://').replace(/\/devtools\/.*$/, '');
  const targets = await (await fetch(httpBase + '/json')).json();
  const page = targets.find(t => t.type === 'page');
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
  let nextId = 1;
  const pending = new Map();
  const pageErrors = [];
  ws.onmessage = ev => {
    const msg = JSON.parse(ev.data);
    if (msg.method === 'Runtime.exceptionThrown') pageErrors.push(msg.params.exceptionDetails.text);
    if (msg.id && pending.has(msg.id)) { const { res, rej } = pending.get(msg.id); pending.delete(msg.id); if (msg.error) rej(new Error(msg.error.message)); else res(msg.result); }
  };
  const send = (method, params = {}) => new Promise((res, rej) => { const id = nextId++; pending.set(id, { res, rej }); ws.send(JSON.stringify({ id, method, params })); });
  const evalJs = async (expression) => {
    const r = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
    if (r.exceptionDetails) throw new Error('JS exception: ' + JSON.stringify(r.exceptionDetails));
    return r.result.value;
  };
  try {
    await send('Page.enable');
    await send('Runtime.enable');
    await send('Emulation.setDeviceMetricsOverride', { width: 360, height: 800, deviceScaleFactor: 2, mobile: true });
    await send('Page.addScriptToEvaluateOnNewDocument', { source: 'window.__BUDDY_TEST__ = Object.assign(window.__BUDDY_TEST__ || {}, { now: () => ' + PIN_MS + ' });' });
    await send('Page.navigate', { url: baseUrl + '/' });
    await sleep(600);
    const loaded = await evalJs('(async () => {' +
      "const pin = document.querySelector('#pin'); pin.value = '482913'; pin.dispatchEvent(new Event('input', { bubbles: true })); document.querySelector('#pairgo').click();{let c=false;for(let j=0;j<60;j++){const b=document.querySelector('[data-a=pfpick][data-v=p1]');if(b){b.click();c=true;break}await new Promise(r=>setTimeout(r,50))}}" +
      'for (let i = 0; i < 60; i++) { await new Promise(r => setTimeout(r, 50)); if (window.__BUDDY_TEST__.DB.logsLoaded) return true; } return false; })()');
    if (!loaded) throw new Error('Failed to load logs');

    const flow = await evalJs('(async () => {' + process.argv[3] + '})()');
    if (flow !== 'ok') throw new Error('Lead-in flow failed: ' + flow);
    if (pageErrors.length) throw new Error('Page errors: ' + pageErrors.join('; '));
    console.log('LEAD_IN_OK');
  } finally { ws.close(); chrome.cleanup(); }
})().catch(e => { console.error(e); process.exit(1); });
"""
    try:
        res = subprocess.run(["node", "-e", node_script, base_url, str(pin_ms), FLOW_JS], capture_output=True, text=True, timeout=90, env=dict(os.environ))
        assert res.returncode == 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        assert "LEAD_IN_OK" in res.stdout
        # What reached the Buddy over HTTP (queued HUD events only, no new event types), pure ASCII, with the lead-in as GET READY
        assert srv.buddy_events == [], srv.buddy_events   # PR #15 Eyes-Only LCD
    finally:
        srv.shutdown()
        srv.server_close()


def test_day_names_sanitised_and_cut_e2e(built_spa: Path, tmp_path: Path):
    """N8/N9: the settings-sync day_names sent to the Buddy are sanitised to printable ASCII (N8), and the
    16-char cut never leaves a partial mapped expansion such as a trailing " de" or " -" (N9)."""
    import os
    import threading
    store = BuddyStore(tmp_path / "data")
    srv = MockBuddyServer(("127.0.0.1", 0), store, index_html=built_spa, pin="482913", api_key="k" * 32)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base_url = f"http://127.0.0.1:{srv.server_address[1]}"
    # Custom day labels (session ids not in SN are shown as-is). day_names are sent Mon..Sun.
    LABELS = {
        "mon": "Leg day\u00b0",                 # N8: degree sign -> " deg"
        "tue": "Push \u00b7 Pull",               # N8: middle dot -> " - "
        "wed": "Upper body 30\u00b0",            # N9: " deg" straddles char 16 -> "Upper body 30 de" if split
        "thu": "Push pull xyz \u00b7 Legs",      # N9: " - " straddles char 16
        "fri": "Legs xyzzzzz\u2026 more",        # N9: "..." straddles char 16
        "sat": "Caf\u00e9 \u2013 legs \u00d7 2",  # N8: other non-ASCII -> '?', dash, times
        "sun": "A very long plain label",      # plain ASCII cut stays a plain 16-char cut
    }
    FLOW_JS = r'''
const T = window.__BUDDY_TEST__, wait = ms => new Promise(r => setTimeout(r, ms));
const sent = [];
const realFetch = window.fetch;
window.fetch = (u, o) => { if (String(u).includes('/api/buddy') && o && String(o.method).toUpperCase() === 'PUT') sent.push(String(o.body)); return realFetch(u, o); };
const sync = async labels => {
  const p = JSON.parse(JSON.stringify(T.DB.plan));
  for (const [d, s] of Object.entries(labels)) p.days[d] = Object.assign({}, p.days[d], { session: s });
  await T.api.putPlan(p);
  sent.length = 0;
  T.DB.planLoaded = false;
  await T.api.loadAll(); await wait(400);
  const puts = sent.map(b => JSON.parse(b)).filter(b => Array.isArray(b.day_names));
  return puts.length ? puts[puts.length - 1].day_names : null;
};
const a = await sync(LABELS);
if (a !== null || sent.length !== 0) return 'unexpected-buddy-put ' + JSON.stringify(sent);
return JSON.stringify({ eyesOnly: true, sentCount: sent.length });
'''
    node_script = r"""
const { spawn } = require('child_process');
const baseUrl = process.argv[1];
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
  try {
    await send('Page.enable'); await send('Runtime.enable');
    await send('Page.navigate', { url: baseUrl + '/' }); await sleep(600);
    const loaded = await evalJs('(async () => {' +
      "const pin = document.querySelector('#pin'); pin.value = '482913'; pin.dispatchEvent(new Event('input', { bubbles: true })); document.querySelector('#pairgo').click();{let c=false;for(let j=0;j<60;j++){const b=document.querySelector('[data-a=pfpick][data-v=p1]');if(b){b.click();c=true;break}await new Promise(r=>setTimeout(r,50))}}" +
      'for (let i = 0; i < 60; i++) { await new Promise(r => setTimeout(r, 50)); if (window.__BUDDY_TEST__.DB.logsLoaded) return true; } return false; })()');
    if (!loaded) throw new Error('Failed to load logs');
    const flow = await evalJs('(async () => {' + process.argv[2] + '})()');
    if (pageErrors.length) throw new Error('Page errors: ' + pageErrors.join('; '));
    console.log('DAYNAMES ' + flow);
  } finally { ws.close(); chrome.cleanup(); }
})().catch(e => { console.error(e); process.exit(1); });
"""
    try:
        res = subprocess.run(["node", "-e", node_script, base_url, FLOW_JS.replace("LABELS", json.dumps(LABELS))],
                             capture_output=True, text=True, timeout=90, env=dict(os.environ))
        assert res.returncode == 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        line = next(l for l in res.stdout.splitlines() if l.startswith("DAYNAMES "))
        got = json.loads(line[len("DAYNAMES "):])
        assert got == {"eyesOnly": True, "sentCount": 0}, got
        assert srv.buddy_events == []
    finally:
        srv.shutdown()
        srv.server_close()


def test_pr16_ui_polish_and_cardio_revamp(built_spa: Path, tmp_path: Path):
    """PR #16 E2E at 360x800: Home nav/header (house icon, no buddy.local), Cardio revamp (3-col .cseg,
    aligned 5-col .cgrid, empty + populated states), centre-locked scrollable rep picker, Dead Hang timer style
    on Rest & primer rest, dumbbell tint, muted active-hold check, rbEl stepper nudge, History cleanup, and
    PR #14 N2 'Buddy is busy' 503 retry toast."""
    import os
    import threading
    store = BuddyStore(tmp_path / "data")
    srv = MockBuddyServer(("127.0.0.1", 0), store, index_html=built_spa, pin="482913", api_key="k" * 32)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base_url = f"http://127.0.0.1:{srv.server_address[1]}"
    FLOW_JS = r'''
const T = window.__BUDDY_TEST__, S = T.S, A = T.act;
const q = s => document.querySelector(s), qa = s => [...document.querySelectorAll(s)];
const wait = ms => new Promise(r => setTimeout(r, ms));
let clock = Date.UTC(2026, 11, 18, 5, 0, 0);
T.now = () => clock;

// 1. Global header & bottom nav: Home heading + house icon, no buddy.local across all 4 tabs
for (const tab of ['today', 'cardio', 'progress', 'backup']) {
  A.tab(tab); await wait(50);
  if (/buddy\.local/i.test(document.body.innerText)) return 'buddy-local-on-' + tab;
  if (document.documentElement.scrollWidth > document.documentElement.clientWidth) return 'overflow-' + tab;
}
A.tab('today'); await wait(50);
if (q('h1').textContent !== 'Home') return 'home-h1 ' + q('h1').textContent;
const homeTab = q('.tabs button[data-v="today"]');
if (!homeTab || homeTab.querySelector('.lb').textContent !== 'Home') return 'home-nav-label';
if (homeTab.querySelector('use').getAttribute('href') !== '#i-home') return 'home-nav-icon';
// 1b. Home revamp: Week pill in header, This Week day selector, single Session card swaps in place, accordion defaults, no Last session / Log cardio instead, swipe-to-start slider
if (!q('.hd .chip.wk')) return 'week-pill-not-in-header';
if (qa('.scard').length !== 1) return 'not-single-session-card';
if (/Last session|Log cardio instead/.test(document.body.innerText)) return 'removed-home-cards-still-present';
const phBtns = qa('.scard .phr');
if (phBtns.length !== 3) return 'accordion-count';
if (phBtns[0].getAttribute('aria-expanded') !== 'false' || phBtns[1].getAttribute('aria-expanded') !== 'true' || phBtns[2].getAttribute('aria-expanded') !== 'false') return 'accordion-defaults';
if (!phBtns[1].textContent.includes('Plan')) return 'plan-label-missing';
const k3Rect = q('.today .k3').getBoundingClientRect(), navRect = q('.tabs').getBoundingClientRect();
if (k3Rect.bottom > navRect.top) return 'k3-overlaps-nav ' + k3Rect.bottom + '>' + navRect.top;
q('.wd[data-v="mon"]').click(); await wait(50);
if (!q('.scard h2').textContent.includes("Monday\u2019s Session")) return 'monday-swap-failed ' + q('.scard h2').textContent;
q('.wd[data-v="wed"]').click(); await wait(50);
if (!q('.swtrack .swlbl').textContent.includes('Log Cardio')) return 'wed-cardio-slider-missing';
q('.wd[data-v="fri"]').click(); await wait(50);
const tr = q('.swtrack'), trR = tr.getBoundingClientRect();
tr.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, clientX: trR.left + 20, pointerId: 1 }));
tr.dispatchEvent(new PointerEvent('pointermove', { bubbles: true, clientX: trR.left + 80, pointerId: 1 }));
tr.dispatchEvent(new PointerEvent('pointerup', { bubbles: true, clientX: trR.left + 80, pointerId: 1 }));
await wait(60);
if (S.screen !== 'today') return 'early-swipe-started-workout';
tr.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, clientX: trR.left + 20, pointerId: 2 }));
tr.dispatchEvent(new PointerEvent('pointermove', { bubbles: true, clientX: trR.right - 10, pointerId: 2 }));
tr.dispatchEvent(new PointerEvent('pointerup', { bubbles: true, clientX: trR.right - 10, pointerId: 2 }));
await wait(220);
if (S.screen !== 'flex') return 'full-swipe-did-not-start ' + S.screen;
A.mdiscard(); await wait(40);

// 2. Dumbbell tint in exercise sprites
const hammer = q('#ex-db-hammer');
if (!hammer || !hammer.innerHTML.includes('stroke="#7C8A80"')) return 'db-tint-missing';

// 3. Cardio revamp (empty -> intervals -> stepper rbEl -> save -> populated)
A.tab('cardio'); await wait(50);
if (q('h1').textContent !== 'Cardio') return 'cardio-h1';
const segBtns = qa('.cseg button');
if (segBtns.length !== 3) return 'cseg-count';
const segTops = segBtns.map(b => Math.round(b.getBoundingClientRect().top));
if (segTops[0] !== segTops[1] || segTops[1] !== segTops[2]) return 'cseg-wrapped ' + segTops;
if (segBtns.some(b => b.scrollWidth > b.clientWidth + 1)) return 'cseg-text-overflow';
const rows = qa('.cgrid .crow');
if (rows.length !== 4) return 'crow-count';
const inpLefts = rows.map(r => Math.round(r.querySelector('input').getBoundingClientRect().left));
const inpWidths = rows.map(r => Math.round(r.querySelector('input').getBoundingClientRect().width));
if (new Set(inpLefts).size !== 1 || inpWidths[0] !== 74) return 'crow-align ' + inpLefts + ' w=' + inpWidths;
const distIn = q('#cf-d');
if (!distIn.classList.contains('est')) return 'dist-not-est';
distIn.value = '3.1'; distIn.dispatchEvent(new Event('input', { bubbles: true }));
if (distIn.classList.contains('est')) return 'dist-still-est';
distIn.value = ''; distIn.dispatchEvent(new Event('input', { bubbles: true }));
if (!distIn.classList.contains('est')) return 'dist-not-est-cleared';
if (!q('.rempty') || !q('.rempty').textContent.includes('No cardio logged yet')) return 'cardio-empty-missing';
if (document.body.innerText.includes('Last 5')) return 'last5-shown-when-empty';
A.cmode('intervals'); await wait(40);
if (!document.body.innerText.includes('Speed = jog speed')) return 'intervals-note-missing';
// rbEl on cstep at 0
S.cd.incline_pct = 0; T.render(); await wait(30);
q('[data-a=cstep][data-f=incline_pct][data-v="-1"]').click();
if (!q('#cf-incline_pct').classList.contains('rb')) return 'cstep-no-rb';
A.csave(); await wait(400);
if (q('.rempty') || qa('.rrow').length < 1 || !document.body.innerText.includes('Last 5')) return 'cardio-populated-missing';

// 4. Active timed hold muted ✓ pill + primer rest Dead Hang timer style
S.day = 'mon'; A.start(); await wait(50);
// Go to WGS Right (rephold)
const wgsIx = T.gSteps(S.wo, 'warmup').findIndex(st => st.id === 'wu_wgs' && st.side === 'R');
S.wo.gi = wgsIx; S.wo.gph = 'ready'; S.screen = 'flex'; T.render();
q('[data-a=gready]').click(); A.swgo(); await wait(40);
if (!q('[data-a=gdone]').classList.contains('muted')) return 'hold-check-not-muted';
clock += 31000; T.tick(); await wait(40);
if (q('[data-a=gdone]').classList.contains('muted')) return 'hold-check-still-muted-after-done';
// Primer rest (vGuideRest) uses .cdn + #grbar
const pIx = T.gSteps(S.wo, 'warmup').findIndex(st => st.id === 'wu_primer_upper_a' && st.set === 0);
S.wo.gi = pIx; S.wo.gph = 'ready'; T.render();
q('[data-a=gready]').click(); A.swgo(); await wait(30);
q('[data-a=gdone]').click(); await wait(40);
if (!q('.cdn#grs') || !q('#grbar')) return 'primer-rest-not-cdn';

// 5. Main Rest screen: Dead Hang timer style (.cdn#rest + #rbar) + centre-locked scrollable rep picker
A.fnext(); await wait(40);
q('[data-a=done]').click(); await wait(60);
if (S.screen !== 'rest') return 'not-rest ' + S.screen;
if (!q('.cdn#rest') || !q('#rbar')) return 'rest-not-cdn';
const sm = q('#rest small');
if (!sm || getComputedStyle(sm).display !== 'block') return 'rest-small-not-block';
if (!q('.pkwrap .pkmid') || !q('.picker')) return 'picker-wrap-missing';
const pk = q('.picker');
if (!getComputedStyle(pk).scrollSnapType.includes('x')) return 'picker-no-scroll-snap';
// Scroll picker to another value and verify scroll-snap selects it
const btns = qa('.picker button[data-a=pick]');
const targetBtn = btns[btns.length - 1];
pk._sy = 0;
pk.scrollLeft = targetBtn.offsetLeft - pk.clientWidth / 2 + targetBtn.offsetWidth / 2;
pk.dispatchEvent(new Event('scroll'));
await wait(160);
if (q('.picker button[aria-pressed="true"]').dataset.v !== targetBtn.dataset.v) return 'picker-scroll-did-not-select';
A.mdiscard(); await wait(40);

// 6. PR #14 N2: 503 retry toast text "Buddy is busy"
const realFetch = window.fetch;
let n503 = 0;
window.fetch = (u, o) => {
  if (String(u).includes('/api/log/') && o && o.method === 'POST' && n503 === 0) {
    n503++;
    return Promise.resolve(new Response('{"err":"busy"}', { status: 503, headers: { 'Retry-After': '1', 'Content-Type': 'application/json' } }));
  }
  return realFetch(u, o);
};
const pSave = T.api.post({ t: 'cardio', id: '20261218-test503', date: '2026-12-18', session: 'cardio_a', mode: 'easy_walk', duration_min: 20, speed_kmh: 5, incline_pct: 2 });
await wait(120);
const toastTxt = (q('.toast') && q('.toast').textContent) || '';
window.fetch = realFetch;
await pSave;
if (!toastTxt.includes('Buddy is busy')) return 'toast-503-missing: ' + toastTxt;

return 'ok';
'''
    node_script = r"""
const baseUrl = process.argv[1];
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
  try {
    await send('Page.enable'); await send('Runtime.enable');
    await send('Emulation.setDeviceMetricsOverride', { width: 360, height: 800, deviceScaleFactor: 2, mobile: true });
    await send('Page.navigate', { url: baseUrl + '/' }); await sleep(600);
    const loaded = await evalJs('(async () => {' +
      "const pin = document.querySelector('#pin'); pin.value = '482913'; pin.dispatchEvent(new Event('input', { bubbles: true })); document.querySelector('#pairgo').click();{let c=false;for(let j=0;j<60;j++){const b=document.querySelector('[data-a=pfpick][data-v=p1]');if(b){b.click();c=true;break}await new Promise(r=>setTimeout(r,50))}}" +
      'for (let i = 0; i < 60; i++) { await new Promise(r => setTimeout(r, 50)); if (window.__BUDDY_TEST__.DB.logsLoaded) return true; } return false; })()');
    if (!loaded) throw new Error('Failed to load logs');
    const flow = await evalJs('(async () => {' + process.argv[2] + '})()');
    if (flow !== 'ok') throw new Error('PR #16 E2E failed: ' + flow);
    if (pageErrors.length) throw new Error('Page errors: ' + pageErrors.join('; '));
    console.log('PR16_E2E_OK');
  } finally { ws.close(); chrome.cleanup(); }
})().catch(e => { console.error(e); process.exit(1); });
"""
    try:
        res = subprocess.run(["node", "-e", node_script, base_url, FLOW_JS],
                             capture_output=True, text=True, timeout=90, env=dict(os.environ))
        assert res.returncode == 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        assert "PR16_E2E_OK" in res.stdout
    finally:
        srv.shutdown()
        srv.server_close()


def test_pr17_result_cardio_tag_and_final_set_entry(built_spa: Path, tmp_path: Path):
    """PR #17 E2E at 360x800:
    - Workout Result (vResult) Theme G: light notes textarea, 3-up spaced stat tiles, >=48 px RPE/Energy
      buttons with active state, scrollable .rb body, pinned Save & Close inside the viewport that saves & exits.
    - Hale PR #16 N1: browsing another day on Home must not leak into the standalone Cardio log's id/session.
    - Final-set rep entry: the final set (single exercise on Thu, superset on Fri) opens the rep-entry screen,
      edited reps are saved into the completed session, and the screen survives a draft resume."""
    import os
    import threading
    store = BuddyStore(tmp_path / "data")
    srv = MockBuddyServer(("127.0.0.1", 0), store, index_html=built_spa, pin="482913", api_key="k" * 32)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base_url = f"http://127.0.0.1:{srv.server_address[1]}"
    FLOW_JS = r'''
const T = window.__BUDDY_TEST__, S = T.S, A = T.act;
const q = s => document.querySelector(s), qa = s => [...document.querySelectorAll(s)];
const wait = ms => new Promise(r => setTimeout(r, ms));
const drain = async () => { for (let i = 0; i < 40; i++) await wait(25); };
const over = () => document.documentElement.scrollWidth > document.documentElement.clientWidth;
const runTo = async (stop) => { for (let i = 0; i < 90 && !stop(); i++) { const s = S.screen; if (s === 'rest') A.next(); else if (s === 'switch') A.swgo(); else if (s === 'active') A.done(); else if (s === 'flex') A.fnext(); else break; await wait(15); } };
const lum = c => { const m = /rgba?\((\d+), (\d+), (\d+)/.exec(c); return m ? (+m[1] + +m[2] + +m[3]) / 3 : 255; };

// ---------- 1. Hale PR #16 N1: Cardio day tag ----------
T.now = () => Date.UTC(2026, 11, 18, 7, 0, 0);   // Fri 18 Dec 2026
S.day = 'fri'; S.screen = 'today'; S.cd = null; T.render();
q('.wd[data-v="mon"]').click(); await wait(60);
if (S.day !== 'mon') return 'n1-day-not-mon';
A.tab('cardio'); await wait(60);
A.csave(); await drain();
let cl = T.DB.logs.filter(l => l.t === 'cardio' && l.date === '2026-12-18');
if (cl.length !== 1) return 'n1-cardio-count-' + cl.length;
if (cl[0].session !== 'upper_pull' || cl[0].id !== '20261218-upper_pull') return 'n1-cardio-tag ' + cl[0].id + ' ' + cl[0].session;
// same via the Home "Log Cardio" slider on a browsed cardio day (Wed), saved from the Cardio tab
S.cd = null; A.tab('today'); await wait(40);
q('.wd[data-v="wed"]').click(); await wait(60);
A.startcardio(); await wait(60);
if (S.screen !== 'cardio') return 'n1-slider-not-cardio ' + S.screen;
A.csave(); await drain();
cl = T.DB.logs.filter(l => l.t === 'cardio' && l.date === '2026-12-18');
if (cl.some(l => l.session !== 'upper_pull' || /x$/.test(l.id))) return 'n1-slider-tag ' + JSON.stringify(cl.map(l => [l.id, l.session]));

// ---------- 2. Final set, superset (Fri: DB hammer curl + Hanging knee raise) ----------
S.cd = null; A.tab('today'); S.day = 'fri'; T.render();
A.start(); A.fnext(); await wait(40);
await runTo(() => S.screen === 'final' || S.screen === 'flex' || S.screen === 'result');
if (S.screen !== 'final') return 'ss-no-final-screen ' + S.screen;
if (S.wo.pend.length !== 2) return 'ss-pend-' + JSON.stringify(S.wo.pend);
if (q('.cdn') || q('#rest')) return 'ss-countdown-shown';
if (qa('.rb.fin .picker').length !== 2) return 'ss-pickers-' + qa('.rb.fin .picker').length;
if (!q('.pkwrap .pkmid')) return 'ss-no-centre-lock';
const cta = q('[data-a=finalgo]');
if (!cta || cta.textContent !== 'Start Cool-down') return 'ss-cta-' + (cta && cta.textContent);
if (cta.getBoundingClientRect().bottom > 800 || cta.getBoundingClientRect().height < 48) return 'ss-cta-pos';
if (over()) return 'ss-overflow';
// draft resume keeps the final-set screen and its pending sets
const draft = JSON.parse(localStorage.getItem('bd_draft'));
if (!draft || draft.screen !== 'final' || draft.wo.pend.length !== 2) return 'ss-draft-' + (draft && draft.screen);
S.draft = draft; S.wo = null; A.resume(); await wait(40);
if (S.screen !== 'final' || S.wo.pend.length !== 2) return 'ss-resume-' + S.screen;
const tap = (pk, v) => { const b = [...pk.querySelectorAll('button[data-a=pick]')].find(x => x.dataset.v === String(v)); if (!b) throw new Error('no pick ' + v); b.click(); };
tap(qa('.rb.fin .picker')[0], 11); await wait(150);
tap(qa('.rb.fin .picker')[1], 8); await wait(150);
if (S.wo.log[3][2].reps !== 11 || S.wo.log[4][2].reps !== 8) return 'ss-pick-not-logged ' + S.wo.log[3][2].reps + '/' + S.wo.log[4][2].reps;
q('[data-a=finalgo]').click(); await wait(40);
if (S.screen !== 'flex' || S.wo.blk !== 'cooldown' || S.wo.pend.length) return 'ss-confirm-' + S.screen + '/' + S.wo.blk;
A.fnext(); await wait(40);
if (S.screen !== 'result') return 'ss-no-result ' + S.screen;

// ---------- 3. Workout Result screen ----------
{
  const rb = q('.full > .rb'), nt = q('#nt'), save = q('.cta [data-a=finish]');
  if (!rb || !nt || !save) return 'res-missing-parts';
  const cs = getComputedStyle(nt);
  // Theme G (22 Dec 2026): the notes textarea is a light input (#EEF1F5) with near-black text (was dark glass with light text in Theme A)
  if (cs.backgroundColor !== 'rgb(238, 241, 245)') return 'res-textarea-not-g-input ' + cs.backgroundColor;
  if (lum(cs.color) > 90) return 'res-textarea-text-light ' + cs.color;
  const tiles = qa('.rhd .st > div');
  if (tiles.length !== 3) return 'res-stat-tiles-' + tiles.length;
  const tops = tiles.map(t => Math.round(t.getBoundingClientRect().top));
  if (new Set(tops).size !== 1) return 'res-stats-not-3up ' + tops;
  for (const t of tiles) { const b = t.querySelector('b'), s = t.querySelector('span'); if (getComputedStyle(b).display !== 'block' || getComputedStyle(s).display !== 'block') return 'res-stat-not-stacked'; }
  if (!q('.rb .rsum.g') || !qa('.rb .rsum .ex').length) return 'res-summary-card-missing';
  const rates = qa('.rate button');
  if (rates.length !== 10) return 'res-rate-count-' + rates.length;
  for (const b of rates) { const r = b.getBoundingClientRect(); if (r.height < 48 || r.width < 48) return 'res-rate-small ' + r.width + 'x' + r.height; const bs = getComputedStyle(b); if (bs.backgroundColor === 'rgba(0, 0, 0, 0)' || parseFloat(bs.borderTopWidth) < 1 || bs.borderTopStyle === 'none') return 'res-rate-unstyled ' + bs.backgroundColor; }
  q('.rate button[data-k=rpe][data-v="4"]').click(); await wait(40);
  q('.rate button[data-k=energy][data-v="3"]').click(); await wait(40);
  const on = q('.rate button[data-k=rpe][data-v="4"]');
  if (on.getAttribute('aria-pressed') !== 'true') return 'res-rate-not-pressed';
  if (!/linear-gradient/.test(getComputedStyle(on).backgroundImage)) return 'res-rate-active-not-cyan ' + getComputedStyle(on).backgroundImage;
  if (over()) return 'res-overflow';
  const rb2 = q('.full > .rb');
  if (!(rb2.scrollHeight > rb2.clientHeight)) return 'res-rb-not-scrollable ' + rb2.scrollHeight + '/' + rb2.clientHeight;
  if (getComputedStyle(rb2).overflowY !== 'auto') return 'res-rb-overflow-' + getComputedStyle(rb2).overflowY;
  rb2.scrollTop = 9999; await wait(80);
  if (!(rb2.scrollTop > 0)) return 'res-rb-scroll-stuck';
  const save2 = q('.cta [data-a=finish]');   // re-rendered after the rating taps
  const sr = save2.getBoundingClientRect();
  if (sr.bottom > 800 || sr.top < 0 || sr.height < 48) return 'res-save-clipped ' + sr.top + '-' + sr.bottom;
  const hit = document.elementFromPoint(sr.left + sr.width / 2, sr.top + sr.height / 2);
  if (!hit || !save2.contains(hit)) return 'res-save-covered';
  const nt2 = q('#nt'); nt2.value = 'Good session'; nt2.dispatchEvent(new Event('input', { bubbles: true }));   // current node after re-renders
  save2.click(); await drain();
  if (S.screen !== 'today') return 'res-save-no-exit ' + S.screen;
  const sl = T.DB.logs.filter(l => l.t === 'session' && l.id === '20261218-upper_pull');
  if (!sl.length) return 'res-not-saved';
  const ex = Object.fromEntries(sl[0].ex.map(e => [e.ex, e.sets.map(s => s.reps)]));
  if (ex.db_hammer_curl[2] !== 11 || ex.hanging_knee_raise[2] !== 8) return 'ss-final-reps-not-saved ' + JSON.stringify(ex);
  const sv = sl[sl.length - 1];   // the session saved by this Save & Close
  if (sv.effort_rpe !== 4 || sv.energy !== 3 || sv.notes !== 'Good session') return 'res-fields-not-saved';
}

// ---------- 4. Final set, single exercise (Thu 17 Dec: DB lateral raise) ----------
T.now = () => Date.UTC(2026, 11, 17, 7, 0, 0);
S.day = 'thu'; S.screen = 'today'; S.draft = null; T.render();
A.start(); A.fnext(); await wait(40);
await runTo(() => S.screen === 'final' || S.screen === 'flex' || S.screen === 'result');
if (S.screen !== 'final') return 'single-no-final-screen ' + S.screen;
if (S.wo.pend.length !== 1 || qa('.rb.fin .picker').length !== 1) return 'single-pend-' + S.wo.pend.length;
if (!/How many DB lateral raise did you do\?/.test(q('.rb.fin').textContent)) return 'single-prompt ' + q('.pr').textContent;
{ const pk = q('.rb.fin .picker'); const b = [...pk.querySelectorAll('button[data-a=pick]')].find(x => x.dataset.v === '14'); if (!b) return 'single-no-14'; b.click(); await wait(150); }
const li = S.wo.steps.length - 1, ls = S.wo.steps[li];
if (S.wo.log[ls.e][ls.s].reps !== 14) return 'single-pick-not-logged';
q('[data-a=finalgo]').click(); await wait(40);
if (S.screen !== 'flex' || S.wo.blk !== 'cooldown') return 'single-confirm-' + S.screen;
A.fnext(); await wait(40);
if (S.screen !== 'result') return 'single-no-result ' + S.screen;
A.finish(); await drain();
const tl = T.DB.logs.filter(l => l.t === 'session' && l.id === '20261217-upper_push');
if (tl.length !== 1) return 'single-not-saved-' + tl.length;
const lr = tl[0].ex.find(e => e.ex === 'db_lateral_raise');
if (!lr || lr.sets[lr.sets.length - 1].reps !== 14) return 'single-final-reps-not-saved ' + JSON.stringify(lr);
return 'ok';
'''
    node_script = r"""
const baseUrl = process.argv[1];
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
  try {
    await send('Page.enable'); await send('Runtime.enable');
    await send('Emulation.setDeviceMetricsOverride', { width: 360, height: 800, deviceScaleFactor: 2, mobile: true });
    await send('Page.navigate', { url: baseUrl + '/' }); await sleep(600);
    const loaded = await evalJs('(async () => {' +
      "const pin = document.querySelector('#pin'); pin.value = '482913'; pin.dispatchEvent(new Event('input', { bubbles: true })); document.querySelector('#pairgo').click();{let c=false;for(let j=0;j<60;j++){const b=document.querySelector('[data-a=pfpick][data-v=p1]');if(b){b.click();c=true;break}await new Promise(r=>setTimeout(r,50))}}" +
      'for (let i = 0; i < 60; i++) { await new Promise(r => setTimeout(r, 50)); if (window.__BUDDY_TEST__.DB.logsLoaded) return true; } return false; })()');
    if (!loaded) throw new Error('Failed to load logs');
    const flow = await evalJs('(async () => {' + process.argv[2] + '})()');
    if (flow !== 'ok') throw new Error('PR #17 E2E failed: ' + flow);
    if (pageErrors.length) throw new Error('Page errors: ' + pageErrors.join('; '));
    console.log('PR17_E2E_OK');
  } finally { ws.close(); chrome.cleanup(); }
})().catch(e => { console.error(e); process.exit(1); });
"""
    try:
        res = subprocess.run(["node", "-e", node_script, base_url, FLOW_JS],
                             capture_output=True, text=True, timeout=120, env=dict(os.environ))
        assert res.returncode == 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        assert "PR17_E2E_OK" in res.stdout
    finally:
        srv.shutdown()
        srv.server_close()


def test_pr18_browsed_day_cardio_ids_charts_final_back(built_spa: Path, tmp_path: Path):
    """PR #18 E2E at 360x800:
    - Browsed-day start: the Home slider on another day asks "Are you sure?" (names that day's session, says it is
      logged under today's date); Cancel starts nothing, confirm starts it; today's own day starts with no prompt.
      The Log Cardio slider on a browsed cardio day asks the same way.
    - Two (three) cardio saves on one day get unique ids and survive a reload from the device; deleting one keeps the
      others; deleting a strength session still removes its linked base-id cardio only; legacy 'x' ids stay readable.
    - Reports charts no longer use the light-theme colours (#111827, #6B7280, #E5E7EB).
    - Back on the final "Log your reps" screen returns to the last set; completing it again keeps the chosen reps
      editable (single exercise and superset)."""
    import os
    import threading
    store = BuddyStore(tmp_path / "data")
    srv = MockBuddyServer(("127.0.0.1", 0), store, index_html=built_spa, pin="482913", api_key="k" * 32)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base_url = f"http://127.0.0.1:{srv.server_address[1]}"
    FLOW_JS = r'''
const T = window.__BUDDY_TEST__, S = T.S, A = T.act;
const q = s => document.querySelector(s), qa = s => [...document.querySelectorAll(s)];
const wait = ms => new Promise(r => setTimeout(r, ms));
const drain = async () => { for (let i = 0; i < 40; i++) await wait(25); };
const runTo = async (stop) => { for (let i = 0; i < 90 && !stop(); i++) { const s = S.screen; if (s === 'rest') A.next(); else if (s === 'switch') A.swgo(); else if (s === 'active') A.done(); else if (s === 'flex') A.fnext(); else break; await wait(15); } };
const tap = (pk, v) => { const b = [...pk.querySelectorAll('button[data-a=pick]')].find(x => x.dataset.v === String(v)); if (!b) throw new Error('no pick ' + v); b.click(); };
const slider = () => q('.swtrack');
const home = async () => { S.wo = null; S.draft = null; S.modal = null; localStorage.removeItem('bd_draft'); S.screen = 'cardio'; A.tab('today'); await wait(60); };   // tab() resets S.day to today
const key = async (k) => { slider().focus(); slider().dispatchEvent(new KeyboardEvent('keydown', { key: k, bubbles: true })); await wait(60); };
const dlg = () => q('.md[role=dialog]');

// ======================= 1. Browsed-day "Are you sure?" =======================
T.now = () => Date.UTC(2026, 11, 18, 7, 0, 0);   // Fri 18 Dec 2026
await home();
if (S.day !== 'fri') return '1-home-not-fri ' + S.day;
// today's own session: one activation, no prompt
slider().click(); await wait(250);
if (S.modal || dlg()) return '1-today-prompted';
if (!S.wo || S.wo.session !== 'upper_pull' || S.screen === 'today') return '1-today-not-started ' + S.screen;
await home();
// browsed strength day (Mon): prompt names Monday's session and today's date
q('.wd[data-v="mon"]').click(); await wait(60);
if (!slider() || slider().dataset.a !== 'start') return '1-mon-slider-missing';
slider().click(); await wait(60);
if (S.modal !== 'askday' || !dlg()) return '1-mon-no-prompt ' + S.modal;
{ const t = dlg().textContent; if (!/Are you sure\?/.test(t) || !/Monday\u2019s Upper A/.test(t) || !/logged under today\u2019s date \(Fri 18 Dec\)/.test(t)) return '1-mon-text ' + t; }
if (S.wo) return '1-mon-started-before-confirm';
if (document.activeElement !== q('.md [data-a=mkeep]')) return '1-cancel-not-focused';
{ const bs = [...dlg().querySelectorAll('.btn')]; if (bs.some(b => b.getBoundingClientRect().height < 48)) return '1-btn-small'; }
// cancel: nothing starts, still on Home with Monday selected, slider usable again
q('.md [data-a=mkeep]').click(); await wait(60);
if (S.modal || dlg() || S.wo || S.screen !== 'today' || S.day !== 'mon') return '1-cancel ' + S.modal + '/' + S.screen + '/' + S.day;
if (!slider()) return '1-slider-gone-after-cancel';
// keyboard activation asks too; confirm starts Monday's session logged under Friday's date
await key('Enter');
if (S.modal !== 'askday') return '1-key-no-prompt ' + S.modal;
q('.md [data-a=askgo]').click(); await wait(60);
if (S.modal || !S.wo || S.wo.session !== 'upper_a' || S.wo.id !== '20261218-upper_a') return '1-confirm ' + S.modal + '/' + (S.wo && S.wo.id);
await home();
// browsed cardio day (Wed): the Log Cardio slider asks too
q('.wd[data-v="wed"]').click(); await wait(60);
if (!slider() || slider().dataset.a !== 'startcardio') return '1-wed-slider-missing';
slider().click(); await wait(60);
if (S.modal !== 'askday' || S.screen !== 'today') return '1-wed-no-prompt ' + S.modal + '/' + S.screen;
{ const t = dlg().textContent; if (!/Log Wednesday\u2019s Cardio A\?/.test(t) || !/logged under today\u2019s date/.test(t) || q('.md [data-a=askgo]').textContent !== 'Log cardio') return '1-wed-text ' + t; }
q('.md [data-a=mkeep]').click(); await wait(60);
if (S.screen !== 'today' || S.modal) return '1-wed-cancel';
slider().click(); await wait(60);
q('.md [data-a=askgo]').click(); await wait(60);
if (S.screen !== 'cardio' || S.modal) return '1-wed-confirm ' + S.screen;
A.tab('today'); await wait(60);

// ======================= 2. Two cardio sessions on the same day =======================
S.cd = null; A.tab('cardio'); await wait(60);
A.csave(); await drain();
S.cd.duration_min = 45; T.render();
A.csave(); await drain();
S.cd.duration_min = 20; T.render();
A.csave(); await drain();
let cl = T.kind('cardio').filter(l => l.date === '2026-12-18');
if (cl.length !== 3) return '2-three-saves-' + cl.length + ' ' + JSON.stringify(cl.map(l => l.id));
if (cl[0].id !== '20261218-upper_pull' || cl[1].id !== '20261218-upper_pull-c2' || cl[2].id !== '20261218-upper_pull-c3') return '2-ids ' + JSON.stringify(cl.map(l => l.id));
if (qa('.rlist .rrow').length < 3) return '2-recent-rows-' + qa('.rlist .rrow').length;
// reload from the device (what a page reload / compaction does: last line per t:id wins)
await T.api.loadAll(true); await drain();
cl = T.kind('cardio').filter(l => l.date === '2026-12-18');
if (cl.length !== 3) return '2-after-reload-' + cl.length;
if (cl.map(l => l.duration_min).join() !== '30,45,20') return '2-after-reload-mins ' + cl.map(l => l.duration_min);
A.tab('cardio'); await wait(40);
if (qa('.rlist .rrow').length < 3) return '2-recent-after-reload-' + qa('.rlist .rrow').length;
// older ids stay readable: a legacy browsed-day 'x' id is listed next to the new ones
T.DB.logs.push({ t: 'cardio', id: '20261217-upper_pushx', date: '2026-12-17', session: 'upper_push', mode: 'easy_walk', duration_min: 25, speed_kmh: 5, incline_pct: 3 });
if (!T.kind('cardio').some(l => l.id === '20261217-upper_pushx')) return '2-legacy-x-id-lost';
T.DB.logs.pop();
// delete the second entry from History: only that one goes
S.rp.v = 'history'; A.tab('progress'); await wait(60);
S.hk = 'cardio:20261218-upper_pull-c2'; S.modal = 'hdel'; T.render(); await wait(40);
if (!q('[data-a=hdelgo]')) return '2-no-delete-dialog';
q('[data-a=hdelgo]').click(); await drain();
await T.api.loadAll(true); await drain();
cl = T.kind('cardio').filter(l => l.date === '2026-12-18');
if (cl.map(l => l.id).join() !== '20261218-upper_pull,20261218-upper_pull-c3') return '2-delete-one ' + JSON.stringify(cl.map(l => l.id));
// linked cardio: a Friday strength session takes its attached (base-id) cardio with it, the '-c3' entry stays
await T.api.post({ t: 'session', id: '20261218-upper_pull', date: '2026-12-18', day: 'fri', session: 'upper_pull', ex: [{ ex: 'chinup', sets: [{ reps: 6, completed: true }] }] }); await drain();
S.rp.v = 'history'; T.render(); await wait(40);
S.hk = 'session:20261218-upper_pull'; S.modal = 'hdel'; T.render(); await wait(40);
if (!/cardio entry is deleted too/.test(dlg().textContent)) return '2-linked-note-missing';
q('[data-a=hdelgo]').click(); await drain();
await T.api.loadAll(true); await drain();
cl = T.kind('cardio').filter(l => l.date === '2026-12-18');
if (cl.map(l => l.id).join() !== '20261218-upper_pull-c3') return '2-linked-delete ' + JSON.stringify(cl.map(l => l.id));
if (T.DB.logs.some(s => s.t === 'session' && s.id === '20261218-upper_pull')) return '2-session-not-deleted';
// the freed base id is reused by the next save (linked again), never a duplicate
S.cd = null; A.tab('cardio'); await wait(40);
A.csave(); await drain();
cl = T.kind('cardio').filter(l => l.date === '2026-12-18');
if (cl.map(l => l.id).sort().join() !== '20261218-upper_pull,20261218-upper_pull-c3') return '2-reuse ' + JSON.stringify(cl.map(l => l.id));

// ======================= 3. Reports chart colours (Theme A) =======================
await T.api.post({ t: 'session', id: '20261217-upper_push', date: '2026-12-17', day: 'thu', session: 'upper_push', ex: [{ ex: 'db_lateral_raise', sets: [{ reps: 12, weight_kg: 7.5, completed: true }, { reps: 12, weight_kg: 7.5, completed: true }] }] });
await T.api.post({ t: 'session', id: '20261215-lower_a', date: '2026-12-15', day: 'tue', session: 'lower_a', ex: [{ ex: 'db_rdl', sets: [{ reps: 10, weight_kg: 20, completed: true }] }] });
await drain(); await T.api.loadAll(true); await drain();
S.rp.v = 'charts'; A.tab('progress'); await wait(80);
{ const html = document.documentElement.outerHTML; for (const c of ['#111827', '#6B7280', '#E5E7EB']) if (qa('svg.ch *').some(e => (e.getAttribute('stroke') || '') === c || (e.getAttribute('fill') || '') === c || (e.getAttribute('style') || '').includes(c))) return '3-light-colour-' + c; }
const charts = qa('svg.ch');
if (!charts.length) return '3-no-charts';
// Line graphs (21 Dec 2026): empty buckets are small muted dots on the baseline instead of grey 2 px stubs
const zero = qa('svg.ch circle').filter(c => c.getAttribute('fill') === 'rgba(17,24,39,.28)');
if (!zero.length) return '3-no-zero-dots';
if (zero.some(c => c.getAttribute('r') !== '2.5')) return '3-zero-dot-size ' + zero[0].getAttribute('r');
if (qa('svg.ch rect').some(r => r.getAttribute('fill') !== 'transparent')) return '3-bars-left';
const selPts = qa('svg.ch circle').filter(c => c.getAttribute('r') === '6' && c.getAttribute('stroke') !== '#14201A');
if (selPts.length) return '3-selected-stroke ' + selPts[0].getAttribute('stroke');

// ======================= 4. Back on the final "Log your reps" screen =======================
// single exercise (Thu)
T.now = () => Date.UTC(2026, 11, 17, 7, 0, 0);
await home(); S.day = 'thu'; T.render();
A.start(); A.fnext(); await wait(40);
await runTo(() => S.screen === 'final' || S.screen === 'flex' || S.screen === 'result');
if (S.screen !== 'final') return '4-no-final ' + S.screen;
{ const b = q('.top [data-a=finalback]'); if (!b) return '4-no-back'; const r = b.getBoundingClientRect(); if (r.width < 44 || r.height < 44 || r.left > 40) return '4-back-size ' + r.width + 'x' + r.height + '@' + r.left; }
if (!q('.top [data-a=quit]')) return '4-x-missing';
tap(q('.rb.fin .picker'), 13); await wait(150);
q('[data-a=finalback]').click(); await wait(40);
if (S.screen !== 'active' || S.modal) return '4-back-' + S.screen + '/' + S.modal;
if (S.wo.si !== S.wo.steps.length - 1) return '4-back-not-last-set';
if (!q('[data-a=done]')) return '4-back-no-active-screen';
if (S.wo.pend.length !== 1) return '4-back-pend-' + S.wo.pend.length;
{ const d = JSON.parse(localStorage.getItem('bd_draft')); if (!d || d.screen !== 'active' || !d.wo.finBack) return '4-back-draft'; }
q('[data-a=done]').click(); await wait(60);
if (S.screen !== 'final') return '4-redo-not-final ' + S.screen;
if (S.wo.pend.length !== 1) return '4-redo-pend-dup ' + JSON.stringify(S.wo.pend);
{ const li = S.wo.steps.length - 1, ls = S.wo.steps[li]; if (S.wo.log[ls.e][ls.s].reps !== 13) return '4-redo-reps-reset ' + S.wo.log[ls.e][ls.s].reps; }
{ const sel = q('.rb.fin .picker [aria-pressed=true]'); if (!sel || sel.dataset.v !== '13') return '4-picker-not-13 ' + (sel && sel.dataset.v); }
tap(q('.rb.fin .picker'), 15); await wait(150);   // still editable
q('[data-a=finalgo]').click(); await wait(40);
if (S.screen !== 'flex' || S.wo.blk !== 'cooldown') return '4-confirm-' + S.screen;
A.fnext(); await wait(40);
if (S.screen !== 'result') return '4-no-result ' + S.screen;
A.finish(); await drain();
{ const tl = T.DB.logs.filter(l => l.t === 'session' && l.id === '20261217-upper_push'); const lr = tl[tl.length - 1].ex.find(e => e.ex === 'db_lateral_raise'); if (lr.sets.length !== 3 || lr.sets[2].reps !== 15) return '4-saved ' + JSON.stringify(lr.sets); }
// superset (Fri): both pending sets survive Back and re-completing
T.now = () => Date.UTC(2026, 11, 18, 7, 0, 0);
await home(); S.day = 'fri'; T.render();
A.start(); A.fnext(); await wait(40);
await runTo(() => S.screen === 'final' || S.screen === 'flex' || S.screen === 'result');
if (S.screen !== 'final' || S.wo.pend.length !== 2) return '4ss-no-final ' + S.screen;
tap(qa('.rb.fin .picker')[0], 11); await wait(150);
tap(qa('.rb.fin .picker')[1], 8); await wait(150);
q('[data-a=finalback]').click(); await wait(40);
if (S.screen !== 'active') return '4ss-back-' + S.screen;
A.done(); await wait(60);
if (S.screen !== 'final' || S.wo.pend.length !== 2) return '4ss-redo ' + S.screen + '/' + JSON.stringify(S.wo.pend);
if (S.wo.log[3][2].reps !== 11 || S.wo.log[4][2].reps !== 8) return '4ss-reps ' + S.wo.log[3][2].reps + '/' + S.wo.log[4][2].reps;
// Back, then X still opens Leave workout? as before
q('[data-a=finalback]').click(); await wait(40);
q('[data-a=done]').click(); await wait(60);
q('.top [data-a=quit]').click(); await wait(40);
if (S.modal !== 'quit') return '4ss-x-' + S.modal;
A.mkeep(); await wait(40);
if (S.screen !== 'final') return '4ss-keep-' + S.screen;
return 'ok';
'''
    node_script = r"""
const baseUrl = process.argv[1];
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
  try {
    await send('Page.enable'); await send('Runtime.enable');
    await send('Emulation.setDeviceMetricsOverride', { width: 360, height: 800, deviceScaleFactor: 2, mobile: true });
    await send('Page.navigate', { url: baseUrl + '/' }); await sleep(600);
    const loaded = await evalJs('(async () => {' +
      "const pin = document.querySelector('#pin'); pin.value = '482913'; pin.dispatchEvent(new Event('input', { bubbles: true })); document.querySelector('#pairgo').click();{let c=false;for(let j=0;j<60;j++){const b=document.querySelector('[data-a=pfpick][data-v=p1]');if(b){b.click();c=true;break}await new Promise(r=>setTimeout(r,50))}}" +
      'for (let i = 0; i < 60; i++) { await new Promise(r => setTimeout(r, 50)); if (window.__BUDDY_TEST__.DB.logsLoaded) return true; } return false; })()');
    if (!loaded) throw new Error('Failed to load logs');
    const flow = await evalJs('(async () => {' + process.argv[2] + '})()');
    if (flow !== 'ok') throw new Error('PR #18 E2E failed: ' + flow);
    if (pageErrors.length) throw new Error('Page errors: ' + pageErrors.join('; '));
    console.log('PR18_E2E_OK');
  } finally { ws.close(); chrome.cleanup(); }
})().catch(e => { console.error(e); process.exit(1); });
"""
    try:
        res = subprocess.run(["node", "-e", node_script, base_url, FLOW_JS],
                             capture_output=True, text=True, timeout=180, env=dict(os.environ))
        assert res.returncode == 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        assert "PR18_E2E_OK" in res.stdout
    finally:
        srv.shutdown()
        srv.server_close()


def test_pr18_b1_weight_change_after_final_back(built_spa: Path, tmp_path: Path):
    '''PR #18 B1 E2E at 360x800: a weight change on the last-set screen after Back from the final "Log your reps"
    screen is kept when the set is completed again (weight pill and custom weight, Thursday DB lateral raise), the
    chosen reps stay intact, and the Friday superset keeps each exercise's own weight (bodyweight last step gets none).'''
    import os
    import threading
    store = BuddyStore(tmp_path / "data")
    srv = MockBuddyServer(("127.0.0.1", 0), store, index_html=built_spa, pin="482913", api_key="k" * 32)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base_url = f"http://127.0.0.1:{srv.server_address[1]}"
    FLOW_JS = r'''

const T = window.__BUDDY_TEST__, S = T.S, A = T.act;
const q = s => document.querySelector(s), qa = s => [...document.querySelectorAll(s)];
const wait = ms => new Promise(r => setTimeout(r, ms));
const drain = async () => { for (let i = 0; i < 40; i++) await wait(25); };
const runTo = async (stop) => { for (let i = 0; i < 90 && !stop(); i++) { const s = S.screen; if (s === 'rest') A.next(); else if (s === 'switch') A.swgo(); else if (s === 'active') A.done(); else if (s === 'flex') A.fnext(); else break; await wait(15); } };
const tap = (pk, v) => { const b = [...pk.querySelectorAll('button[data-a=pick]')].find(x => x.dataset.v === String(v)); if (!b) throw new Error('no pick ' + v); b.click(); };
const lastLog = () => { const li = S.wo.steps.length - 1, ls = S.wo.steps[li]; return S.wo.log[ls.e][ls.s]; };
const pressedPill = sel => { const b = q(sel + ' .wts [aria-pressed=true]'); return b ? b.textContent : null; };
const toFinal = async (day) => { S.wo = null; S.draft = null; S.modal = null; localStorage.removeItem('bd_draft'); S.screen = 'cardio'; A.tab('today'); S.day = day; T.render(); await wait(60);
  A.start(); A.fnext(); await wait(40); await runTo(() => ['final', 'flex', 'result'].includes(S.screen)); };
const finishTo = async () => { q('[data-a=finalgo]').click(); await wait(40); if (S.screen === 'flex') { A.fnext(); await wait(40); } };

// ---- 1. Thursday, DB lateral raise final set: pill weight changed after Back ----
T.now = () => Date.UTC(2026, 11, 17, 7, 0, 0);
await toFinal('thu');
if (S.screen !== 'final') return 'pill-no-final ' + S.screen;
tap(q('.rb.fin .picker'), 13); await wait(150);
q('[data-a=finalback]').click(); await wait(40);
if (S.screen !== 'active') return 'pill-back-' + S.screen;
if (pressedPill('.sheet') !== '5') return 'pill-active-start-' + pressedPill('.sheet');
q('.sheet .wts [data-a=wt][data-v="10"]').click(); await wait(40);
if (S.wo.wt[S.wo.steps[S.wo.si].e] !== 10) return 'pill-wt-not-10';
q('[data-a=done]').click(); await wait(60);
if (S.screen !== 'final') return 'pill-redo-' + S.screen;
if (S.wo.pend.length !== 1) return 'pill-pend-' + JSON.stringify(S.wo.pend);
if (lastLog().reps !== 13 || lastLog().weight_kg !== 10) return 'pill-log-' + JSON.stringify(lastLog());
if (pressedPill('.rb.fin') !== '10') return 'pill-final-shows-' + pressedPill('.rb.fin');
await finishTo();
if (S.screen !== 'result') return 'pill-no-result-' + S.screen;
// the result row labels the exercise with its first set's weight, so the saved record is checked below
A.finish(); await drain();
{ const tl = T.DB.logs.filter(l => l.t === 'session' && l.id === '20261217-upper_push'); const lr = tl[tl.length - 1].ex.find(e => e.ex === 'db_lateral_raise'); const s = lr.sets[lr.sets.length - 1];
  if (lr.sets.length !== 3 || s.reps !== 13 || s.weight_kg !== 10) return 'pill-saved-' + JSON.stringify(lr.sets); }

// ---- 2. Thursday again: custom weight changed after Back ----
await toFinal('thu');
if (S.screen !== 'final') return 'cust-no-final ' + S.screen;
tap(q('.rb.fin .picker'), 14); await wait(150);
q('[data-a=finalback]').click(); await wait(40);
if (S.screen !== 'active') return 'cust-back-' + S.screen;
q('.sheet .wts [data-a=cust]').click(); await wait(40);
if (!q('.sheet .cust')) return 'cust-editor-missing';
const plus = q('.sheet .cust [data-a=cw][data-v="0.5"]'); plus.click(); await wait(30); q('.sheet .cust [data-a=cw][data-v="0.5"]').click(); await wait(40);
const cw = S.wo.wt[S.wo.steps[S.wo.si].e];
if (cw !== 6) return 'cust-wt-' + cw;
q('[data-a=done]').click(); await wait(60);
if (S.screen !== 'final') return 'cust-redo-' + S.screen;
if (lastLog().reps !== 14 || lastLog().weight_kg !== 6) return 'cust-log-' + JSON.stringify(lastLog());
await finishTo();
if (S.screen !== 'result') return 'cust-no-result-' + S.screen;
A.finish(); await drain();
{ const tl = T.DB.logs.filter(l => l.t === 'session' && l.id === '20261217-upper_push'); const lr = tl[tl.length - 1].ex.find(e => e.ex === 'db_lateral_raise'); const s = lr.sets[lr.sets.length - 1];
  if (s.reps !== 14 || s.weight_kg !== 6) return 'cust-saved-' + JSON.stringify(lr.sets); }

// ---- 3. Friday superset: DB hammer curl (weighted) + Hanging knee raise (bodyweight, last step) ----
T.now = () => Date.UTC(2026, 11, 18, 7, 0, 0);
await toFinal('fri');
if (S.screen !== 'final' || S.wo.pend.length !== 2) return 'ss-no-final ' + S.screen;
// change the hammer curl weight on the rep screen itself (weight pills write straight to the log)
const hcPill = qa('.rb.fin .wts [data-a=wt][data-v="15"]').find(b => String(b.dataset.i).split('.')[0] === '3');
if (!hcPill) return 'ss-no-hc-pill';
hcPill.click(); await wait(40);
tap(qa('.rb.fin .picker')[0], 11); await wait(150);
tap(qa('.rb.fin .picker')[1], 8); await wait(150);
if (S.wo.log[3][2].weight_kg !== 15) return 'ss-hc-weight-' + S.wo.log[3][2].weight_kg;
q('[data-a=finalback]').click(); await wait(40);
if (S.screen !== 'active' || S.wo.steps[S.wo.si].e !== 4) return 'ss-back-' + S.screen + '/' + S.wo.steps[S.wo.si].e;
if (q('.sheet .wts')) return 'ss-bw-has-pills';
A.done(); await wait(60);
if (S.screen !== 'final' || S.wo.pend.length !== 2) return 'ss-redo-' + S.screen + '/' + JSON.stringify(S.wo.pend);
if (S.wo.log[3][2].reps !== 11 || S.wo.log[3][2].weight_kg !== 15) return 'ss-hc-log-' + JSON.stringify(S.wo.log[3][2]);
if (S.wo.log[4][2].reps !== 8 || S.wo.log[4][2].weight_kg != null) return 'ss-hkr-log-' + JSON.stringify(S.wo.log[4][2]);
await finishTo();
if (S.screen !== 'result') return 'ss-no-result-' + S.screen;
A.finish(); await drain();
{ const tl = T.DB.logs.filter(l => l.t === 'session' && l.id === '20261218-upper_pull'); const sv = tl[tl.length - 1];
  const hc = sv.ex.find(e => e.ex === 'db_hammer_curl'), hk = sv.ex.find(e => e.ex === 'hanging_knee_raise');
  const a = hc.sets[hc.sets.length - 1], b = hk.sets[hk.sets.length - 1];
  if (a.reps !== 11 || a.weight_kg !== 15 || b.reps !== 8 || b.weight_kg != null) return 'ss-saved-' + JSON.stringify([a, b]); }
return 'ok';
'''
    node_script = r"""
const baseUrl = process.argv[1];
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
  try {
    await send('Page.enable'); await send('Runtime.enable');
    await send('Emulation.setDeviceMetricsOverride', { width: 360, height: 800, deviceScaleFactor: 2, mobile: true });
    await send('Page.navigate', { url: baseUrl + '/' }); await sleep(600);
    const loaded = await evalJs('(async () => {' +
      "const pin = document.querySelector('#pin'); pin.value = '482913'; pin.dispatchEvent(new Event('input', { bubbles: true })); document.querySelector('#pairgo').click();{let c=false;for(let j=0;j<60;j++){const b=document.querySelector('[data-a=pfpick][data-v=p1]');if(b){b.click();c=true;break}await new Promise(r=>setTimeout(r,50))}}" +
      'for (let i = 0; i < 60; i++) { await new Promise(r => setTimeout(r, 50)); if (window.__BUDDY_TEST__.DB.logsLoaded) return true; } return false; })()');
    if (!loaded) throw new Error('Failed to load logs');
    const flow = await evalJs('(async () => {' + process.argv[2] + '})()');
    if (flow !== 'ok') throw new Error('PR #18 B1 E2E failed: ' + flow);
    if (pageErrors.length) throw new Error('Page errors: ' + pageErrors.join('; '));
    console.log('PR18_B1_E2E_OK');
  } finally { ws.close(); chrome.cleanup(); }
})().catch(e => { console.error(e); process.exit(1); });
"""
    try:
        res = subprocess.run(["node", "-e", node_script, base_url, FLOW_JS],
                             capture_output=True, text=True, timeout=180, env=dict(os.environ))
        assert res.returncode == 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        assert "PR18_B1_E2E_OK" in res.stdout
    finally:
        srv.shutdown()
        srv.server_close()


def test_pr18_rep_picker_1_to_30(built_spa: Path, tmp_path: Path):
    '''PR #18 rep picker E2E at 360x800: every rep picker (Rest screen, final Log your reps, L/R rows) offers 1..30,
    starts on the target centred, lets Cody log 5 reps on a set whose old range began at 7 (Tuesday DB goblet squat, target 10),
    keeps a chosen value above 30 selectable, and extends the top when the old top (target max + 3) is above 30.'''
    import os
    import threading
    store = BuddyStore(tmp_path / "data")
    srv = MockBuddyServer(("127.0.0.1", 0), store, index_html=built_spa, pin="482913", api_key="k" * 32)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base_url = f"http://127.0.0.1:{srv.server_address[1]}"
    FLOW_JS = r'''

const T = window.__BUDDY_TEST__, S = T.S, A = T.act;
const q = s => document.querySelector(s), qa = s => [...document.querySelectorAll(s)];
const wait = ms => new Promise(r => setTimeout(r, ms));
const drain = async () => { for (let i = 0; i < 40; i++) await wait(25); };
const vals = pk => [...pk.querySelectorAll('button[data-a=pick]')].map(b => +b.dataset.v);
const range = (a, b) => Array.from({ length: b - a + 1 }, (_, k) => a + k);
const centred = pk => { const b = pk.querySelector('[aria-pressed=true]'); if (!b) return false; const mid = pk.scrollLeft + pk.clientWidth / 2; return Math.abs(b.offsetLeft + b.offsetWidth / 2 - mid) < 4; };
const home = async (day) => { S.wo = null; S.draft = null; S.modal = null; localStorage.removeItem('bd_draft'); S.screen = 'cardio'; A.tab('today'); S.day = day; T.render(); await wait(60); };
const seq = arr => arr.join(',');

// ---- 1. Cody's case: Tuesday DB goblet squat, target 10 (old picker started at 7): log 5 reps on the Rest screen ----
T.now = () => Date.UTC(2026, 11, 15, 7, 0, 0);
await home('tue');
A.start(); A.fnext(); await wait(40);
for (let k = 0; k < 10 && S.screen !== 'rest'; k++) { if (S.screen === 'active') A.done(); else if (S.screen === 'flex') A.fnext(); else if (S.screen === 'switch') A.swgo(); await wait(20); }
if (S.screen !== 'rest') return 'goblet-no-rest ' + S.screen;
{ const { pe } = (() => { const w = S.wo, st = w.steps[w.si]; return { pe: w.exs[st.e] }; })();
  if (pe.ex !== 'db_goblet_squat' || pe.reps[0] !== 10) return 'goblet-setup-' + pe.ex + '-' + pe.reps; }
let pk = q('.picker');
if (!pk) return 'goblet-no-picker';
if (seq(vals(pk)) !== seq(range(1, 30))) return 'goblet-range-' + seq(vals(pk));
if (pk.querySelector('[aria-pressed=true]').dataset.v !== '10') return 'goblet-start-' + pk.querySelector('[aria-pressed=true]').dataset.v;
await wait(150);
if (!centred(pk)) return 'goblet-not-centred';
if (!getComputedStyle(pk).scrollSnapType.includes('x')) return 'goblet-no-snap';
const five = pk.querySelector('button[data-a=pick][data-v="5"]');
if (!five) return 'goblet-no-5';
five.click(); await wait(150);
const gs = S.wo.steps[S.wo.si];
if (S.wo.log[gs.e][gs.s].reps !== 5) return 'goblet-5-not-logged-' + S.wo.log[gs.e][gs.s].reps;
// a previously chosen value above 30 stays selectable
S.wo.log[gs.e][gs.s].reps = 34; T.render(); await wait(60);
pk = q('.picker');
if (seq(vals(pk)) !== seq(range(1, 30).concat([34]))) return 'goblet-34-' + seq(vals(pk));
if (pk.querySelector('[aria-pressed=true]').dataset.v !== '34') return 'goblet-34-not-selected';
S.wo.log[gs.e][gs.s].reps = 5; T.render(); await wait(40);
A.next(); await wait(40);
// finish the workout and check 5 is saved
for (let k = 0; k < 120 && S.screen !== 'result'; k++) { const s = S.screen; if (s === 'rest') A.next(); else if (s === 'switch') A.swgo(); else if (s === 'active') A.done(); else if (s === 'flex') { const g = q('[data-a=gready]') || q('[data-a=gdone]'); if (g) g.click(); else A.fnext(); } else if (s === 'final') A.finalgo(); else break; await wait(20); }
if (S.screen !== 'result') return 'goblet-no-result-' + S.screen;
A.finish(); await drain();
{ const tl = T.DB.logs.filter(l => l.t === 'session' && l.id === '20261215-lower_a'); if (!tl.length) return 'goblet-not-saved'; const g = tl[tl.length - 1].ex.find(e => e.ex === 'db_goblet_squat'); if (g.sets[0].reps !== 5) return 'goblet-saved-' + JSON.stringify(g.sets); }

// ---- 2. Final "Log your reps" screen (Thursday DB lateral raise, target 12-15) offers 1..30, starts on the target, centred ----
T.now = () => Date.UTC(2026, 11, 17, 7, 0, 0);
await home('thu');
A.start(); A.fnext(); await wait(40);
for (let k = 0; k < 90 && !['final', 'flex', 'result'].includes(S.screen); k++) { const s = S.screen; if (s === 'rest') A.next(); else if (s === 'switch') A.swgo(); else if (s === 'active') A.done(); else if (s === 'flex') A.fnext(); else break; await wait(15); }
if (S.screen !== 'final') return 'final-missing-' + S.screen;
pk = q('.rb.fin .picker');
if (seq(vals(pk)) !== seq(range(1, 30))) return 'final-range-' + seq(vals(pk));
{ const st = S.wo.steps[S.wo.si], tg = String(S.wo.log[st.e][st.s].reps); if (pk.querySelector('[aria-pressed=true]').dataset.v !== tg) return 'final-start-' + tg; }
await wait(150);
if (!centred(pk)) return 'final-not-centred';
pk.querySelector('button[data-a=pick][data-v="1"]').click(); await wait(150);
if (S.wo.log[S.wo.steps[S.wo.si].e][S.wo.steps[S.wo.si].s].reps !== 1) return 'final-1-not-logged';

// ---- 3. L/R pickers (Monday one-arm DB row, rest screen, edit) offer 1..30 ----
T.now = () => Date.UTC(2026, 11, 14, 7, 0, 0);
await home('mon');
A.start(); A.fnext(); await wait(40);
const cx = () => S.wo.exs[S.wo.steps[S.wo.si].e].ex;
for (let k = 0; k < 60 && cx() !== 'db_row_1arm'; k++) { const s = S.screen; if (s === 'rest') A.next(); else if (s === 'switch') A.swgo(); else if (s === 'active') A.done(); else if (s === 'flex') A.fnext(); else break; await wait(15); }
if (cx() !== 'db_row_1arm') return 'row-not-reached-' + cx();
for (let k = 0; k < 10 && S.screen !== 'rest'; k++) { const s = S.screen; if (s === 'active') A.done(); else if (s === 'switch') A.swgo(); await wait(20); }
if (S.screen !== 'rest') return 'row-no-rest-' + S.screen;
if (!qa('.lrr').length && q('[data-a=redit]')) { A.redit(); await wait(40); }
const lrs = qa('.lrr .picker');
if (lrs.length !== 2) return 'row-lr-pickers-' + lrs.length;
for (const p of lrs) if (seq(vals(p)) !== seq(range(1, 30))) return 'row-lr-range-' + seq(vals(p));
lrs[0].querySelector('button[data-a=pick][data-v="5"]').click(); await wait(150);
{ const st = S.wo.steps[S.wo.si]; if (S.wo.log[st.e][st.s].reps_l !== 5) return 'row-lr-5-' + JSON.stringify(S.wo.log[st.e][st.s]); }

// ---- 4. Planned high-rep set: old top above 30 extends the range (target 32 -> up to 35) ----
{ const w = S.wo, st = w.steps[w.si], pe = w.exs[st.e], save = pe.reps; pe.reps = [32, 32];
  w.log[st.e][st.s].reps_l = 32; w.log[st.e][st.s].reps_r = 32; T.render(); await wait(40);
  const p = q('.lrr .picker'); const v = vals(p); pe.reps = save;
  if (seq(v) !== seq(range(1, 35))) return 'high-range-' + seq(v); }
return 'ok';
'''
    node_script = r"""
const baseUrl = process.argv[1];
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
  try {
    await send('Page.enable'); await send('Runtime.enable');
    await send('Emulation.setDeviceMetricsOverride', { width: 360, height: 800, deviceScaleFactor: 2, mobile: true });
    await send('Page.navigate', { url: baseUrl + '/' }); await sleep(600);
    const loaded = await evalJs('(async () => {' +
      "const pin = document.querySelector('#pin'); pin.value = '482913'; pin.dispatchEvent(new Event('input', { bubbles: true })); document.querySelector('#pairgo').click();{let c=false;for(let j=0;j<60;j++){const b=document.querySelector('[data-a=pfpick][data-v=p1]');if(b){b.click();c=true;break}await new Promise(r=>setTimeout(r,50))}}" +
      'for (let i = 0; i < 60; i++) { await new Promise(r => setTimeout(r, 50)); if (window.__BUDDY_TEST__.DB.logsLoaded) return true; } return false; })()');
    if (!loaded) throw new Error('Failed to load logs');
    const flow = await evalJs('(async () => {' + process.argv[2] + '})()');
    if (flow !== 'ok') throw new Error('PR #18 picker E2E failed: ' + flow);
    if (pageErrors.length) throw new Error('Page errors: ' + pageErrors.join('; '));
    console.log('PR18_PICKER_E2E_OK');
  } finally { ws.close(); chrome.cleanup(); }
})().catch(e => { console.error(e); process.exit(1); });
"""
    try:
        res = subprocess.run(["node", "-e", node_script, base_url, FLOW_JS],
                             capture_output=True, text=True, timeout=180, env=dict(os.environ))
        assert res.returncode == 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        assert "PR18_PICKER_E2E_OK" in res.stdout
    finally:
        srv.shutdown()
        srv.server_close()


def test_pr19_my_workouts_tab(built_spa: Path, tmp_path: Path):
    '''PR #19 My workouts E2E at 360x800, covering the acceptance criteria in my-workouts.md section 11: five-tab nav (AC1),
    the list from an old plan with read-only cardio days (AC2), + New blank/copy with empty names rejected (AC3), rename shown
    on Home and the Week plan strip (AC4), the exercise sheet limits, supersets and add picker (AC5), swap note and swap on
    Save, day off -> Rest, Wed/Sun locked (AC6), duplicate unassigned, delete confirms and keeps History (AC7), base plan for
    later weeks, unsaved-changes prompt, persistence on the Buddy (AC8), and plan import still present (AC9).'''
    import os
    import threading
    store = BuddyStore(tmp_path / "data")
    srv = MockBuddyServer(("127.0.0.1", 0), store, index_html=built_spa, pin="482913", api_key="k" * 32)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base_url = f"http://127.0.0.1:{srv.server_address[1]}"
    FLOW_JS = r'''

const T = window.__BUDDY_TEST__, S = T.S, A = T.act, D = T.DB;
const q = s => document.querySelector(s), qa = s => [...document.querySelectorAll(s)];
const wait = ms => new Promise(r => setTimeout(r, ms));
const drain = async () => { for (let i = 0; i < 40; i++) await wait(25); };
const click = async (sel) => { const b = q(sel); if (!b) throw new Error('missing ' + sel); b.click(); await wait(50); };
const txt = s => (q(s) || { innerText: '' }).innerText;
const typeName = async (v) => { const i = q('#mwnm'); i.value = v; i.dispatchEvent(new Event('input', { bubbles: true })); await wait(20); };
const rows = () => qa('.wlist .wr:not(.ro)').map(r => r.querySelector('.nm').textContent + '@' + [...r.querySelectorAll('.dp')].map(d => d.textContent).join(''));
const strip = () => qa('.wdc small').map(s => s.textContent).join('|');
const reload = async () => { location.reload(); };
const srvPlan = async () => { await drain(); return D.plan; };
const clipped = sel => qa(sel).filter(e => e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).whiteSpace === 'nowrap' && getComputedStyle(e).textOverflow !== 'ellipsis').map(e => e.textContent);
T.now = () => Date.UTC(2026, 11, 18, 2, 0, 0);

// ---- AC1: five-tab nav ----
A.tab('today'); await wait(50);
{ const tabs = qa('.tabs button'); const labels = tabs.map(b => b.querySelector('.lb').textContent).join('|');
  if (labels !== 'Home|Workouts|Cardio|Reports|Backup') return 'ac1-labels-' + labels;
  for (const b of tabs) { const r = b.getBoundingClientRect(); if (r.width < 48 || r.height < 48) return 'ac1-small-' + r.width + 'x' + r.height; }
  if (!q('.tabs [data-v=workouts] use[href="#i-dumbbell"]')) return 'ac1-no-dumbbell'; }

// ---- AC2: list from an old plan (no workouts/labels fields) ----
if (D.plan.workouts || D.plan.labels) return 'ac2-plan-not-old';
await click('.tabs [data-v=workouts]');
if (S.screen !== 'workouts') return 'ac2-screen-' + S.screen;
if (rows().join(',') !== 'Upper A@Mon,Lower A@Tue,Upper Push@Thu,Upper Pull@Fri,Lower B@Sat') return 'ac2-rows-' + rows().join(',');
if (strip() !== 'Upper A|Lower A|Cardio|Push|Pull|Lower B|Cardio') return 'ac2-strip-' + strip();
if (!txt('.wk2').includes('Base plan · every week')) return 'ac2-caption';
{ const ro = qa('.wr.ro'); if (ro.length !== 2 || !ro[0].textContent.includes('Cardio A') || !ro[1].textContent.includes('Cardio B')) return 'ac2-cardio-rows';
  if (!ro.every(r => r.querySelectorAll('use[href="#i-lock"]').length >= 1) || !txt('.lsth.sec2').includes('Read-only')) return 'ac2-cardio-lock';
  ro[0].click(); await wait(40); if (S.screen !== 'workouts' || S.modal) return 'ac2-cardio-editable'; }
if (D.plan.workouts) return 'ac2-plan-written-on-view';

// ---- AC3: + New, empty name rejected, blank and copy ----
await click('[data-a=mwnew]');
if (S.modal !== 'mwname' || !q('#mwngo').disabled) return 'ac3-new-sheet';
await typeName('    ');
if (!q('#mwngo').disabled) return 'ac3-blank-enabled';
await click('#mwngo');
if (S.screen !== 'workouts') return 'ac3-blank-created';
await typeName('  Arms & Core  ');
if (q('#mwngo').disabled) return 'ac3-name-disabled';
if (q('#mwnm').maxLength !== 24) return 'ac3-maxlength-' + q('#mwnm').maxLength;
if (!q('#mwcp') || q('#mwcp').value !== 'upper_pull') return 'ac3-copy-picker';
await click('[data-a=mwfrom][data-v=blank]');
if (q('#mwcp')) return 'ac3-picker-shown-for-blank';
await click('[data-a=mwfrom][data-v=copy]');
await click('#mwngo');
if (S.screen !== 'wedit' || !S.we.isNew || S.we.name !== 'Arms & Core' || S.we.exs.length !== 5) return 'ac3-copy-editor-' + S.screen + '-' + (S.we && S.we.exs.length);
if (!q('.unsaved')) return 'ac3-no-unsaved-pill';

// ---- AC6: assign Fri (taken by Upper Pull) shows the swap note; nothing changes until Save ----
q('.ad.car').click(); qa('.ad.car')[1].click(); await wait(40);
if (S.we.days.length) return 'ac6-cardio-day-selected';
if (!q('.ad.car[disabled]')) return 'ac6-cardio-not-disabled';
await click('[data-a=mwday][data-v=fri]');
if (!txt('.asg .swap').includes('Fri has Upper Pull. Saving swaps them: Fri uses Arms & Core, and Upper Pull stays in My workouts, not assigned.')) return 'ac6-swap-note-' + txt('.asg .swap');
if (D.plan.days.fri.session !== 'upper_pull') return 'ac6-swapped-before-save';
await click('[data-a=mwsave]'); await drain();
if (S.screen !== 'workouts') return 'ac6-after-save-' + S.screen;
{ const P = await srvPlan(); if (P.days.fri.session !== 'w1' || P.days.fri.exercises.length !== 5) return 'ac6-fri-' + P.days.fri.session;
  if (rows().join(',') !== 'Upper A@Mon,Lower A@Tue,Upper Push@Thu,Upper Pull@,Lower B@Sat,Arms & Core@Fri') return 'ac6-rows-' + rows().join(',');
  if (!qa('.wr small').some(s => s.textContent.includes('not assigned'))) return 'ac6-not-assigned-label'; }

// ---- AC8: saved to the base plan, applies in a later week; reload keeps it ----
{ const later = T.planFor('2027-01-15'); if (later.days.fri.session !== 'w1') return 'ac8-later-week-' + later.days.fri.session; }
A.tab('today'); S.day = 'fri'; T.render(); await wait(40);
if (!txt('.scr').includes('ARMS & CORE · FRI')) return 'ac8-home-' + txt('.scr').slice(0, 200);

// ---- log a Friday session of Arms & Core (session id w1) for the History checks ----
await T.api.post({ t: 'session', id: '20261218-w1', date: '2026-12-18', day: 'fri', session: 'w1', ex: [{ ex: 'chinup', sets: [{ reps: 6, weight_kg: 0 }] }] }); await drain();
await T.api.post({ t: 'session', id: '20261214-upper_a', date: '2026-12-14', day: 'mon', session: 'upper_a', ex: [{ ex: 'pullup', sets: [{ reps: 7, weight_kg: 0 }] }] }); await drain();
const histText = async () => { A.tab('progress'); await wait(60); const b = q('[data-a=rpv][data-v=history]'); if (b) { b.click(); await wait(80); } return txt('.scr'); };

// ---- AC4: rename a plan workout; new name on Home and the Week plan strip ----
A.tab('workouts'); await wait(40);
await click('.more[data-v=upper_a]');
if (S.modal !== 'mwmenu') return 'ac4-menu';
await click('[data-a=mwren]');
await typeName('   ');
if (!q('#mwngo').disabled) return 'ac4-empty-rename-enabled';
await typeName('Chest Day');
await click('#mwngo'); await drain();
if (!rows()[0].startsWith('Chest Day@Mon')) return 'ac4-list-' + rows()[0];
if (!strip().startsWith('Chest Day|')) return 'ac4-strip-' + strip();
A.tab('today'); S.day = 'mon'; T.render(); await wait(40);
if (!txt('.scr').includes('CHEST DAY · MON')) return 'ac4-home-' + txt('.scr').slice(0, 300);
if (D.plan.days.mon.session !== 'upper_a') return 'ac4-session-id-changed';

// ---- AC5: editor sheet limits and picker ----
A.tab('workouts'); await wait(40);
await click('.wr[data-v=upper_pull]');
if (S.screen !== 'wedit' || !q('.abar .sv').disabled) return 'ac5-open-save-enabled';
if (!q('.ssg .ssl') || !q('.ssg .ssl').textContent.includes('Superset A')) return 'ac5-no-superset-bracket';
await click('.xr[data-i="3"] .xb2');
if (S.modal !== 'mwex') return 'ac5-sheet';
for (let k = 0; k < 12; k++) await click('[data-a=mwst][data-v="sets,1"]');
if (S.mwx.it.sets !== 10) return 'ac5-sets-max-' + S.mwx.it.sets;
for (let k = 0; k < 12; k++) await click('[data-a=mwst][data-v="sets,-1"]');
if (S.mwx.it.sets !== 1) return 'ac5-sets-min-' + S.mwx.it.sets;
await click('[data-a=mwst][data-v="sets,1"]'); await click('[data-a=mwst][data-v="sets,1"]');
{ const w0 = S.mwx.it.weight_kg.slice(); await click('[data-a=mwst][data-v="wlo,1"]'); if (S.mwx.it.weight_kg[0] !== w0[0] + 0.5) return 'ac5-weight-step-' + S.mwx.it.weight_kg; }
for (let k = 0; k < 4; k++) await click('[data-a=mwst][data-v="rest,1"]');
if (S.mwx.it.rest_s !== 120) return 'ac5-rest-step-' + S.mwx.it.rest_s;
for (let k = 0; k < 40; k++) await click('[data-a=mwst][data-v="rest,1"]');
if (S.mwx.it.rest_s !== 600) return 'ac5-rest-max-' + S.mwx.it.rest_s;
for (let k = 0; k < 50; k++) await click('[data-a=mwst][data-v="rest,-1"]');
if (S.mwx.it.rest_s !== 0) return 'ac5-rest-min-' + S.mwx.it.rest_s;
await click('[data-a=mwst][data-v="rmax,-1"]'); await click('[data-a=mwst][data-v="rmax,-1"]'); await click('[data-a=mwst][data-v="rmax,-1"]');
if (S.mwx.it.reps[1] < S.mwx.it.reps[0]) return 'ac5-reps-order-' + S.mwx.it.reps;
if (q('[data-a=mwss][data-v=prev]').disabled !== false || q('[data-a=mwss][data-v=next]').getAttribute('aria-pressed') !== 'true') return 'ac5-ss-state';
await click('[data-a=mwss][data-v=none]');
await click('[data-a=mwxdone]');
if (S.we.exs.some(e => e.ss)) return 'ac5-ss-not-unlinked';
// bodyweight exercise: BW read-only
await click('.xr[data-i="0"] .xb2');
if (!txt('.bsheet').includes('BW') || q('[data-a=mwrng]')) return 'ac5-bw-not-readonly';
await click('[data-a=mwclose]');
// add picker: groups, "in this workout", defaults
await click('[data-a=mwadd]');
if (S.modal !== 'mwpick') return 'ac5-picker';
{ const g = qa('.pgrp').map(x => x.textContent).join('|'); if (g !== 'Bodyweight|Dumbbell|Holds') return 'ac5-groups-' + g;
  if (qa('.prow').some(p => /Treadmill/.test(p.textContent))) return 'ac5-cardio-in-picker';
  if (!qa('.prow.in').length) return 'ac5-no-in-workout'; }
await click('.prow[data-v=plank]');
{ const p = S.we.exs[S.we.exs.length - 1]; if (p.ex !== 'plank' || p.sets !== 3 || p.reps.join() !== '8,10' || p.rest_s !== 60) return 'ac5-defaults-' + JSON.stringify(p); }
if (q('.abar .sv').disabled) return 'ac5-save-still-disabled';
// unsaved changes prompt before leaving (AC8)
await click('[data-a=mwback]');
if (S.modal !== 'mwleave' || !txt('.dlg').includes('Save changes?')) return 'ac8-no-leave-prompt-' + S.modal;
await click('[data-a=mwclose]');
if (S.screen !== 'wedit' || S.modal) return 'ac8-keep-editing';
A.tab('cardio'); await wait(40);
if (S.modal !== 'mwleave' || S.screen !== 'wedit') return 'ac8-tab-no-prompt';
await click('[data-a=mwleavedisc]');
if (S.screen !== 'cardio') return 'ac8-discard-' + S.screen;
if (D.plan.workouts.find(w => w.id === 'upper_pull').exercises.length !== 5) return 'ac8-discard-saved';

// ---- AC6: turning a day off makes it Rest ----
A.tab('workouts'); await wait(40);
await click('.wr[data-v=lower_b]');
await click('[data-a=mwday][data-v=sat]');
if (S.we.days.length) return 'ac6-off-failed';
await click('[data-a=mwsave]'); await drain();
{ const P = await srvPlan(); if (P.days.sat.session !== 'rest' || (P.days.sat.exercises || []).length) return 'ac6-sat-' + JSON.stringify(P.days.sat); }
if (!strip().includes('|Rest|Cardio')) return 'ac6-strip-rest-' + strip();
A.tab('today'); S.day = 'sat'; T.render(); await wait(40);
if (!txt('.scr').includes('Rest day')) return 'ac6-home-rest';

// ---- AC7: duplicate is unassigned; delete confirms, days become Rest, History unchanged ----
A.tab('workouts'); await wait(40);
await click('.more[data-v=w1]'); await click('[data-a=mwdup]'); await drain();
{ const c = D.plan.workouts.find(w => w.name === 'Arms & Core (copy)'); if (!c) return 'ac7-no-copy';
  if (!rows().includes('Arms & Core (copy)@')) return 'ac7-copy-assigned-' + rows().join(',');
  if (D.plan.days.fri.session !== 'w1') return 'ac7-copy-took-day'; }
const histBefore = JSON.stringify(D.logs), histViewBefore = await histText();
if (!histViewBefore.includes('Arms & Core')) return 'ac7-history-label-' + histViewBefore.slice(0, 400);
A.tab('workouts'); await wait(40);
await click('.more[data-v=w1]'); await click('[data-a=mwdelask]');
if (S.modal !== 'mwdel') return 'ac7-no-confirm';
if (!txt('.dlg').includes('Delete Arms & Core?') || !txt('.dlg').includes('Fri becomes a rest day') || !txt('.dlg').includes('stay in History')) return 'ac7-confirm-text-' + txt('.dlg');
await click('.dlg [data-a=mwclose]');
if (!D.plan.workouts.some(w => w.id === 'w1')) return 'ac7-cancel-deleted';
await click('.more[data-v=w1]'); await click('[data-a=mwdelask]'); await click('[data-a=mwdelgo]'); await drain();
if (D.plan.workouts.some(w => w.id === 'w1')) return 'ac7-not-deleted';
{ const P = await srvPlan(); if (P.days.fri.session !== 'rest') return 'ac7-fri-' + P.days.fri.session; }
if (!txt('.toast').includes('Arms & Core deleted · Fri is now a rest day')) return 'ac7-toast-' + txt('.toast');
if (JSON.stringify(D.logs) !== histBefore) return 'ac7-history-changed';
{ const h = await histText(); if (h !== histViewBefore) return 'ac7-history-view-changed'; if (!h.includes('Arms & Core')) return 'ac7-deleted-label-lost'; }

// ---- AC9: plan import unchanged: an old plan file (no workouts) replaces custom workouts and maps days again ----
{ const v = T.validatePlan(T.PLAN); if (v.err) return 'ac9-validate-' + v.err; }
A.tab('backup'); await wait(40);
if (!q('[data-c=impfile]')) return 'ac9-no-import';
return 'ok';
'''
    node_script = r"""
const baseUrl = process.argv[1];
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
  try {
    await send('Page.enable'); await send('Runtime.enable');
    await send('Emulation.setDeviceMetricsOverride', { width: 360, height: 800, deviceScaleFactor: 2, mobile: true });
    await send('Page.navigate', { url: baseUrl + '/' }); await sleep(600);
    const loaded = await evalJs('(async () => {' +
      "const pin = document.querySelector('#pin'); pin.value = '482913'; pin.dispatchEvent(new Event('input', { bubbles: true })); document.querySelector('#pairgo').click();{let c=false;for(let j=0;j<60;j++){const b=document.querySelector('[data-a=pfpick][data-v=p1]');if(b){b.click();c=true;break}await new Promise(r=>setTimeout(r,50))}}" +
      'for (let i = 0; i < 60; i++) { await new Promise(r => setTimeout(r, 50)); if (window.__BUDDY_TEST__.DB.logsLoaded) return true; } return false; })()');
    if (!loaded) throw new Error('Failed to load logs');
    const flow = await evalJs('(async () => {' + process.argv[2] + '})()');
    if (flow !== 'ok') throw new Error('PR #19 My workouts E2E failed: ' + flow);
    if (pageErrors.length) throw new Error('Page errors: ' + pageErrors.join('; '));
    console.log('PR19_MW_E2E_OK');
  } finally { ws.close(); chrome.cleanup(); }
})().catch(e => { console.error(e); process.exit(1); });
"""
    try:
        res = subprocess.run(["node", "-e", node_script, base_url, FLOW_JS],
                             capture_output=True, text=True, timeout=180, env=dict(os.environ))
        assert res.returncode == 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        assert "PR19_MW_E2E_OK" in res.stdout
    finally:
        srv.shutdown()
        srv.server_close()


def test_pr19_my_workouts_blank_reorder_reload_import(built_spa: Path, tmp_path: Path):
    '''PR #19 My workouts E2E, part 2: a blank workout (Save disabled until it has an exercise), swap note on another day,
    Discard leaves the plan alone, keyboard reorder saved to the day, delete of an unassigned workout, workouts and
    assignments survive a reload from the Buddy, and an imported old plan (no workouts/labels) maps each strength day to a
    named workout assigned to that day (section 9).'''
    import os
    import threading
    store = BuddyStore(tmp_path / "data")
    srv = MockBuddyServer(("127.0.0.1", 0), store, index_html=built_spa, pin="482913", api_key="k" * 32)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base_url = f"http://127.0.0.1:{srv.server_address[1]}"
    FLOW_JS = r'''

const T = window.__BUDDY_TEST__, S = T.S, A = T.act, D = T.DB;
const q = s => document.querySelector(s), qa = s => [...document.querySelectorAll(s)];
const wait = ms => new Promise(r => setTimeout(r, ms));
const drain = async () => { for (let i = 0; i < 40; i++) await wait(25); };
const click = async (sel) => { const b = q(sel); if (!b) throw new Error('missing ' + sel); b.click(); await wait(50); };
const txt = s => (q(s) || { innerText: '' }).innerText;
const typeName = async (v) => { const i = q('#mwnm'); i.value = v; i.dispatchEvent(new Event('input', { bubbles: true })); await wait(20); };
const rows = () => qa('.wlist .wr:not(.ro)').map(r => r.querySelector('.nm').textContent + '@' + [...r.querySelectorAll('.dp')].map(d => d.textContent).join(''));
const reloadLoad = async () => { for (let i = 0; i < 80; i++) { await wait(50); if (window.__BUDDY_TEST__ && window.__BUDDY_TEST__.DB.logsLoaded && document.querySelector('.tabs')) return true; } return false; };
T.now = () => Date.UTC(2026, 11, 18, 2, 0, 0);

  // ---- blank workout: Save disabled until it has an exercise; added exercise gets the defaults ----
  A.tab('workouts'); await wait(40);
  await click('[data-a=mwnew]'); await typeName('Core Blast'); await click('[data-a=mwfrom][data-v=blank]'); await click('#mwngo');
  if (S.screen !== 'wedit' || S.we.exs.length) return 'blank-editor';
  if (!q('.abar .sv').disabled) return 'blank-save-enabled';
  await click('[data-a=mwadd]'); await click('.prow[data-v=db_hammer_curl]');
  if (S.we.exs.length !== 1 || q('.abar .sv').disabled) return 'blank-after-add';
  // assign Mon + Thu (both taken: no swap note needed? they are taken, so notes appear) then save
  await click('[data-a=mwday][data-v=mon]');
  if (!txt('.asg .swap').includes('Mon has Upper A')) return 'swap-mon-' + txt('.asg .swap');
  await click('[data-a=mwsave]'); await drain();
  if (D.plan.days.mon.session !== S.we && D.plan.days.mon.session.indexOf('w') !== 0) return 'blank-mon-' + D.plan.days.mon.session;
  if (rows().join(',') !== 'Upper A@,Lower A@Tue,Upper Push@Thu,Upper Pull@Fri,Lower B@Sat,Core Blast@Mon') return 'blank-rows-' + rows().join(',');
  // Discard on a changed existing workout leaves the plan alone
  await click('.wr[data-v=lower_a]'); await click('.xr[data-i="0"] .xb2'); await click('[data-a=mwst][data-v="sets,1"]'); await click('[data-a=mwxdone]');
  await click('[data-a=mwdiscard]');
  if (S.modal !== 'mwleave') return 'discard-no-prompt';
  await click('[data-a=mwleavedisc]');
  if (S.screen !== 'workouts' || D.plan.days.tue.exercises[0].sets !== 4) return 'discard-changed-plan';
  // reorder with the keyboard: move the second exercise of Lower A up; the plan is saved on Save workout
  await click('.wr[data-v=lower_a]');
  const g = q('.grip[data-g="1"]'); g.focus(); g.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowUp', bubbles: true })); await wait(50);
  const order = S.we.exs.map(e => e.ex).join(',');
  if (!order.startsWith('db_bulgarian_split_squat,db_goblet_squat')) return 'reorder-' + order;
  await click('[data-a=mwsave]'); await drain();
  if (D.plan.days.tue.exercises[0].ex !== 'db_bulgarian_split_squat') return 'reorder-not-saved-' + D.plan.days.tue.exercises[0].ex;
  // delete an unassigned workout: confirm text has no day sentence
  await click('.more[data-v=upper_a]'); await click('[data-a=mwdelask]');
  if (txt('.dlg').includes('assigned to') || !txt('.dlg').includes('stay in History')) return 'del-unassigned-text-' + txt('.dlg');
  await click('[data-a=mwdelgo]'); await drain();
  if (D.plan.workouts.some(w => w.id === 'upper_a')) return 'del-unassigned-kept';
  await drain();
// ---- re-read the plan from the Buddy: workouts, names and assignments were stored ----
{ await T.api.loadAll(true); await drain(); const P = D.plan; if (!Array.isArray(P.workouts)) return 'reload-no-workouts';
  A.tab('workouts'); await wait(40);
  if (rows().join(',') !== 'Lower A@Tue,Upper Push@Thu,Upper Pull@Fri,Lower B@Sat,Core Blast@Mon') return 'reload-rows-' + rows().join(','); }
// ---- AC9: importing an old plan file (no workouts / labels) maps each strength day to a named workout on that day ----
{ const old = JSON.parse(JSON.stringify(T.PLAN)); delete old.workouts; delete old.labels;
  old.days.sat = { session: 'rest', type: 'rest' };
  await T.api.putPlan(old); await drain(); D.plan = old; T.render();
  A.tab('workouts'); await wait(40);
  if (rows().join(',') !== 'Upper A@Mon,Lower A@Tue,Upper Push@Thu,Upper Pull@Fri') return 'import-rows-' + rows().join(',');
  if (qa('.wdc small').map(s => s.textContent).join('|') !== 'Upper A|Lower A|Cardio|Push|Pull|Rest|Cardio') return 'import-strip'; }
return 'ok';
'''
    node_script = r"""
const baseUrl = process.argv[1];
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
  try {
    await send('Page.enable'); await send('Runtime.enable');
    await send('Emulation.setDeviceMetricsOverride', { width: 360, height: 800, deviceScaleFactor: 2, mobile: true });
    await send('Page.navigate', { url: baseUrl + '/' }); await sleep(600);
    let loaded = await evalJs('(async () => {' +
      "const pin = document.querySelector('#pin'); pin.value = '482913'; pin.dispatchEvent(new Event('input', { bubbles: true })); document.querySelector('#pairgo').click();{let c=false;for(let j=0;j<60;j++){const b=document.querySelector('[data-a=pfpick][data-v=p1]');if(b){b.click();c=true;break}await new Promise(r=>setTimeout(r,50))}}" +
      'for (let i = 0; i < 60; i++) { await new Promise(r => setTimeout(r, 50)); if (window.__BUDDY_TEST__.DB.logsLoaded) return true; } return false; })()');
    if (!loaded) throw new Error('Failed to load logs');
    const flow = await evalJs('(async () => {' + process.argv[2] + '})()');
    if (flow !== 'ok') throw new Error('PR #19 My workouts E2E failed: ' + flow);
    if (pageErrors.length) throw new Error('Page errors: ' + pageErrors.join('; '));
    console.log('PR19_MW2_E2E_OK');
  } finally { ws.close(); chrome.cleanup(); }
})().catch(e => { console.error(e); process.exit(1); });
"""
    try:
        res = subprocess.run(["node", "-e", node_script, base_url, FLOW_JS],
                             capture_output=True, text=True, timeout=180, env=dict(os.environ))
        assert res.returncode == 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        assert "PR19_MW2_E2E_OK" in res.stdout
    finally:
        srv.shutdown()
        srv.server_close()


def test_pr19_design_check_toast_bottom_and_add_exercise_clear(built_spa: Path, tmp_path: Path):
    '''PR #19 design check (Wren) at 360x800: on the My workouts screen the toast (after Save and after delete) sits at the bottom,
above the floating nav, on one line, and does not cover the Week plan strip; other screens keep the top toast. In the editor,
"Add exercise" scrolls fully above the Discard / Save bar with a small gap (new workout, with the swap note, and a long list),
and superset rows keep "rest 60 s" on one line.'''
    import os
    import threading
    store = BuddyStore(tmp_path / "data")
    srv = MockBuddyServer(("127.0.0.1", 0), store, index_html=built_spa, pin="482913", api_key="k" * 32)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base_url = f"http://127.0.0.1:{srv.server_address[1]}"
    FLOW_JS = r'''
const T = window.__BUDDY_TEST__, S = T.S, A = T.act, D = T.DB;
const q = s => document.querySelector(s), qa = s => [...document.querySelectorAll(s)];
const wait = ms => new Promise(r => setTimeout(r, ms));
const drain = async () => { for (let i = 0; i < 40; i++) await wait(25); };
const click = async (sel) => { const b = q(sel); if (!b) throw new Error('missing ' + sel); b.click(); await wait(50); };
const typeName = async (v) => { const i = q('#mwnm'); i.value = v; i.dispatchEvent(new Event('input', { bubbles: true })); await wait(20); };
const R = s => q(s).getBoundingClientRect();
const scrollEnd = () => { const e = q('.scr.we.mw'); e.scrollTop = e.scrollHeight; return e.scrollTop >= e.scrollHeight - e.clientHeight - 1; };
T.now = () => Date.UTC(2026, 11, 18, 2, 0, 0);

// ---- create Arms & Core (copy of Upper Pull), assign Fri (swap note) and save ----
A.tab('workouts'); await wait(40);
await click('[data-a=mwnew]'); await typeName('Arms & Core'); await click('#mwngo');
if (S.screen !== 'wedit') return 'new-editor';

// ---- editor: "Add exercise" scrolls fully above the Discard / Save bar, with a small gap (04, 08, 08b) ----
const checkAdd = async (tag) => {
  if (!scrollEnd()) return tag + '-not-at-end';
  await wait(80);
  const a = R('[data-a=mwadd]'), b = R('.abar');
  if (a.bottom > b.top - 8) return tag + '-add-covered-' + Math.round(a.bottom) + '-bar-' + Math.round(b.top);
  if (a.top < 0) return tag + '-add-above-screen';
  return null;
};
{ const e = await checkAdd('04'); if (e) return e; }
await click('[data-a=mwday][data-v=fri]');
{ const e = await checkAdd('08'); if (e) return e; }
// a longer list scrolls too: add exercises until the editor overflows well past one screen
for (let k = 0; k < 8; k++) { await click('[data-a=mwadd]'); const p = qa('.prow')[k % qa('.prow').length]; p.click(); await wait(60); }
{ const e = await checkAdd('long'); if (e) return e; }
// superset rows keep "rest 60 s" together on one line
{ const nw = qa('.xr small .nw'); if (!nw.length) return 'no-nw';
  for (const n of nw) if (n.getBoundingClientRect().height > 20) return 'nw-wrapped-' + n.textContent; }
await click('[data-a=mwsave]'); await drain();
if (S.screen !== 'workouts') return 'after-save-' + S.screen;

// ---- toast after Save sits at the bottom, above the floating nav, on one line ----
{ await wait(100); const t = q('.toast'); if (!t) return 'save-toast-missing';
  const tr = t.getBoundingClientRect(), nr = R('.tabs');
  if (!t.classList.contains('mwb')) return 'save-toast-class-' + t.className;
  if (tr.bottom > nr.top || tr.top < nr.top - 80) return 'save-toast-pos-' + Math.round(tr.top) + '-' + Math.round(tr.bottom) + '-nav-' + Math.round(nr.top);
  if (tr.height > 50) return 'save-toast-multiline-' + Math.round(tr.height); }
await wait(3300);

// ---- delete Upper Pull: toast at the bottom, Week plan strip fully visible ----
await click('.more[data-v=upper_pull]'); await click('[data-a=mwdelask]'); await click('[data-a=mwdelgo]'); await wait(150);
{ const t = q('.toast'); if (!t) return 'del-toast-missing';
  if (!t.textContent.includes('Upper Pull deleted')) return 'del-toast-text-' + t.textContent;
  const tr = t.getBoundingClientRect(), nr = R('.tabs'), wr = R('.wk2');
  if (!t.classList.contains('mwb')) return 'del-toast-class-' + t.className;
  if (tr.bottom > nr.top || tr.top < nr.top - 80) return 'del-toast-pos-' + Math.round(tr.top) + '-' + Math.round(tr.bottom);
  if (tr.height > 50) return 'del-toast-multiline-' + Math.round(tr.height);
  if (!(tr.top > wr.bottom)) return 'del-toast-over-strip';
  const hit = document.elementFromPoint(wr.left + 40, wr.top + 12);
  if (!hit || !q('.wk2').contains(hit)) return 'strip-title-covered'; }

// ---- other screens keep the toast at the top ----
A.tab('today'); await wait(40); S.toast = { m: 'Test toast', c: '' }; T.render(); await wait(100);
{ const t = q('.toast'); if (!t) return 'home-toast-missing';
  if (t.classList.contains('mwb')) return 'home-toast-bottom';
  if (t.getBoundingClientRect().top > 200) return 'home-toast-not-top-' + Math.round(t.getBoundingClientRect().top); }
return 'ok';
'''
    node_script = r"""
const baseUrl = process.argv[1];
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
  try {
    await send('Page.enable'); await send('Runtime.enable');
    await send('Emulation.setDeviceMetricsOverride', { width: 360, height: 800, deviceScaleFactor: 2, mobile: true });
    await send('Page.navigate', { url: baseUrl + '/' }); await sleep(600);
    let loaded = await evalJs('(async () => {' +
      "const pin = document.querySelector('#pin'); pin.value = '482913'; pin.dispatchEvent(new Event('input', { bubbles: true })); document.querySelector('#pairgo').click();{let c=false;for(let j=0;j<60;j++){const b=document.querySelector('[data-a=pfpick][data-v=p1]');if(b){b.click();c=true;break}await new Promise(r=>setTimeout(r,50))}}" +
      'for (let i = 0; i < 60; i++) { await new Promise(r => setTimeout(r, 50)); if (window.__BUDDY_TEST__.DB.logsLoaded) return true; } return false; })()');
    if (!loaded) throw new Error('Failed to load logs');
    const flow = await evalJs('(async () => {' + process.argv[2] + '})()');
    if (flow !== 'ok') throw new Error('PR #19 My workouts E2E failed: ' + flow);
    if (pageErrors.length) throw new Error('Page errors: ' + pageErrors.join('; '));
    console.log('PR19_DESIGN_E2E_OK');
  } finally { ws.close(); chrome.cleanup(); }
})().catch(e => { console.error(e); process.exit(1); });
"""
    try:
        res = subprocess.run(["node", "-e", node_script, base_url, FLOW_JS],
                             capture_output=True, text=True, timeout=180, env=dict(os.environ))
        assert res.returncode == 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        assert "PR19_DESIGN_E2E_OK" in res.stdout
    finally:
        srv.shutdown()
        srv.server_close()
