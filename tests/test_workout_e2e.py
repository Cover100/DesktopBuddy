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
        "/api/react",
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
        chrome = subprocess.run(
            [
                "google-chrome",
                "--headless=new",
                "--no-sandbox",
                "--disable-gpu",
                "--dump-dom",
                f"{base_url}/",
            ],
            capture_output=True,
            text=True,
            timeout=20,
        )
        assert chrome.returncode == 0, chrome.stderr
        assert "Pair with your Buddy" in chrome.stdout
        assert "Buddy-Setup" in chrome.stdout
        assert 'id="pin"' in chrome.stdout
    finally:
        srv.shutdown()
        srv.server_close()


def test_headless_chrome_e2e_m1_through_m5(built_spa: Path, tmp_path: Path):
    """Real headless Chrome (Node v24 native WebSocket CDP) E2E covering M1-M5."""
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

    node_script = r"""
const { spawn } = require('child_process');
const baseUrl = process.argv[1];

async function sleep(ms) { return new Promise(r => setTimeout(r, ms)); }

(async () => {
  const chrome = spawn('google-chrome', [
    '--headless=new', '--no-sandbox', '--disable-gpu',
    '--remote-debugging-port=0', 'about:blank'
  ], { stdio: ['ignore', 'pipe', 'pipe'] });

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
    await send('Page.navigate', { url: baseUrl + '/' });
    await sleep(600);

    // Pair via UI
    const paired = await evalJs(`(async () => {
      const pin = document.querySelector('#pin');
      pin.value = '482913';
      pin.dispatchEvent(new Event('input', { bubbles: true }));
      document.querySelector('#pairgo').click();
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
        hasBaseline: progTxt.includes('71.7 kg'),
        xssFired: !!window.__XSS,
        hasEscapedPayload: cardioTxt.includes('<img src=x')
      };
    })()`);
    if (!afterReload.hasBaseline) throw new Error('M2 failed: baseline lost after reload');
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
    chrome.kill('SIGKILL');
  }
})().catch(e => { console.error(e); process.exit(1); });
"""
    try:
        res = subprocess.run(
            ["node", "-e", node_script, base_url],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert res.returncode == 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        assert "E2E_ALL_OK" in res.stdout
    finally:
        srv.shutdown()
        srv.server_close()
