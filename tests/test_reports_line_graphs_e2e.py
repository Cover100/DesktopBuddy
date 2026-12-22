"""Reports > Charts: Training and Cardio are line graphs with points (Cody, 21 Dec 2026).

Checks at 360x800 on the mock server, with the clock pinned to Mon 21 Dec 2026:
- full data: Training (Volume, Sessions) and Cardio (Minutes, Distance, Pace) draw an emerald polyline (cyan #36F2E4 in Theme A)
  with a point per bucket that has data, and no bars; tapping a point still updates the readout.
- empty: the existing empty messages (and Log cardio) are unchanged.
- single entry: one point with "1 entry · log another to see a trend"; the line runs along 0 for
  totals, and Pace shows just the point (no line down to 0 /km).
- one bucket in the range (All, logged this week): the point is centred.
- Exercise progression and Body trend stay line charts.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from workout.mock_server import BuddyStore, MockBuddyServer  # noqa: E402

KEY = "k" * 32


def _session(d: dt.date, w: float) -> dict:
    return {"t": "session", "id": d.isoformat() + "-upper_a", "date": d.isoformat(), "day": d.strftime("%a").lower(),
            "session": "upper_a", "duration_min": 38,
            "ex": [{"ex": "db_bench_flat", "sets": [{"reps": 10, "weight_kg": w, "completed": True}] * 3},
                   {"ex": "pullup", "sets": [{"reps": 7, "completed": True}] * 3}]}


def _cardio(d: dt.date, mins: int, spd: float, dist: float) -> dict:
    return {"t": "cardio", "id": d.isoformat() + "-cardio", "date": d.isoformat(), "session": "cardio",
            "mode": "zone2_walk", "duration_min": mins, "speed_kmh": spd, "incline_pct": 2, "distance_km": dist}


def _full() -> list[dict]:
    # 12-week block from Mon 28 Sep 2026; no training in the weeks of 2 Nov and 30 Nov
    base, out = dt.date(2026, 9, 28), []
    weights = [15, 15, 17.5, 17.5, 17.5, 20, 0, 20, 20, 22.5, 0, 22.5]
    for w, kg in enumerate(weights):
        if not kg:
            continue
        for off in ([0, 2, 4] if w % 3 else [0, 3]):
            out.append(_session(base + dt.timedelta(weeks=w, days=off), kg))
    for w, off, m, s, dk in [(0, 1, 30, 5.5, 2.8), (1, 3, 35, 6.0, 3.5), (2, 0, 25, 8.0, 3.3), (3, 5, 40, 5.5, 3.7),
                            (4, 2, 30, 9.0, 4.5), (5, 1, 45, 6.0, 4.5), (7, 4, 30, 5.0, 2.5), (8, 0, 35, 8.5, 5.0),
                            (9, 2, 40, 6.5, 4.3), (10, 6, 25, 5.5, 2.3), (11, 0, 30, 9.5, 4.8)]:
        out.append(_cardio(base + dt.timedelta(weeks=w, days=off), m, s, dk))
    out += [{"t": "body", "id": "2026-11-14-body", "date": "2026-11-14", "weight_kg": 79.1},
            {"t": "body", "id": "2026-12-12-body", "date": "2026-12-12", "weight_kg": 78.4}]
    return out


DATA = {
    "full": _full(),
    "single": [_session(dt.date(2026, 12, 17), 20), _cardio(dt.date(2026, 12, 19), 30, 6.0, 3.0)],
    "onebucket": [_session(dt.date(2026, 12, 21), 20), _cardio(dt.date(2026, 12, 21), 30, 6.0, 3.0)],
    "empty": [],
}

NODE = r'''
const baseUrl = process.argv[1], flow = process.argv[2];
const sleep = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const chrome = require(process.env.BUDDY_CHROME_HELPER).launchChrome();
  let wsUrl = ''; const deadline = Date.now() + 15000;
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
    // Pin "today" to Mon 21 Dec 2026 before any page script runs
    await send('Page.addScriptToEvaluateOnNewDocument', { source: 'window.__BUDDY_TEST__ = Object.assign(window.__BUDDY_TEST__ || {}, { now: () => ' + Date.UTC(2026, 11, 21, 2, 0) + ' });' });
    await send('Page.navigate', { url: baseUrl + '/' }); await sleep(600);
    const loaded = await evalJs(`(async () => {
      const pin = document.querySelector('#pin'); pin.value = '482913'; pin.dispatchEvent(new Event('input', { bubbles: true }));
      document.querySelector('#pairgo').click();
      for (let j = 0; j < 60; j++) { const b = document.querySelector('[data-a=pfpick][data-v=p1]'); if (b) { b.click(); break; } await new Promise(r => setTimeout(r, 50)); }
      for (let i = 0; i < 60; i++) { await new Promise(r => setTimeout(r, 50)); if (window.__BUDDY_TEST__ && window.__BUDDY_TEST__.DB.logsLoaded) return true; }
      return false; })()`);
    if (!loaded) throw new Error('Failed to load logs');
    const res = await evalJs('(async () => {' + flow + '})()');
    if (pageErrors.length) throw new Error('Page errors: ' + pageErrors.join('; '));
    console.log('RESULT ' + JSON.stringify(res));
  } finally { ws.close(); chrome.cleanup(); }
})().catch(e => { console.error(e); process.exit(1); });
'''

# Runs in the page. Returns a description of each Reports chart.
FLOW = r'''
const S = window.__BUDDY_TEST__.S;
const q = s => document.querySelector(s), qa = s => [...document.querySelectorAll(s)];
const wait = ms => new Promise(r => setTimeout(r, ms));
const card = title => qa('.card.sec').find(c => { const h = c.querySelector('h2'); return h && h.textContent.trim() === title; });
const info = title => {
  const c = card(title); if (!c) return {missing: true};
  const svg = c.querySelector('svg.ch');
  if (!svg) { const e = c.querySelector('.empty'); return {empty: e ? e.textContent.trim() : null}; }
  const polys = [...svg.querySelectorAll('polyline')];
  return {
    bars: [...svg.querySelectorAll('rect')].filter(r => r.getAttribute('fill') !== 'transparent').length,
    lines: polys.length,
    lineStroke: polys.map(p => p.getAttribute('stroke')),
    pts: [...svg.querySelectorAll('circle')].map(p => ({cx: +p.getAttribute('cx'), cy: +p.getAttribute('cy'), fill: p.getAttribute('fill'), r: p.getAttribute('r')})),
    hits: svg.querySelectorAll('[data-a=chpick]').length,
    labels: [...svg.querySelectorAll('text')].map(t => t.textContent),
    note: [...c.querySelectorAll('.mut.sm')].map(e => e.textContent.trim()).filter(t => t.startsWith('1 entry')),
    readout: (c.querySelector('.rpill') || {}).textContent || '',
  };
};
const click = async sel => { const b = q(sel); if (!b) return false; b.click(); await wait(250); return true; };
S.rp.v = 'charts'; S.rp.r = RANGE; window.__BUDDY_TEST__.render();
await click('[data-a=tab][data-v=progress]'); await wait(400);
const out = {};
out.trVol = info('Training');
await click('[data-a=rptr][data-v=sess]'); out.trSess = info('Training');
await click('[data-a=rptr][data-v=vol]');
out.cdMin = info('Cardio');
await click('[data-a=rpcm][data-v=dist]'); out.cdDist = info('Cardio');
await click('[data-a=rpcm][data-v=pace]'); out.cdPace = info('Cardio');
await click('[data-a=rpcm][data-v=min]');
out.ex = info('Exercise progression'); out.bd = info('Body composition');
// tap the first bucket of Training: the readout should follow
const hit = card('Training') && card('Training').querySelector('[data-a=chpick][data-v="0"]');
if (hit) { hit.dispatchEvent(new MouseEvent('click', {bubbles: true})); await wait(200); out.trPick0 = info('Training').readout; }
out.scrollW = document.documentElement.scrollWidth;
return out;
'''


def _run(tmp_path: Path, scenario: str, rng: str = "12w") -> dict:
    subprocess.run(["node", str(REPO_ROOT / "workout" / "web" / "src" / "build.mjs")], cwd=REPO_ROOT, check=True, capture_output=True)
    store = BuddyStore(tmp_path / "data")
    for rec in DATA[scenario]:
        store.append_log_line(rec["date"][:7], json.dumps(rec).encode())
    srv = MockBuddyServer(("127.0.0.1", 0), store, index_html=REPO_ROOT / "workout" / "web" / "dist" / "index.html",
                          pin="482913", api_key=KEY)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        env = dict(os.environ)
        res = subprocess.run(["node", "-e", NODE, f"http://127.0.0.1:{srv.server_address[1]}", FLOW.replace("RANGE", json.dumps(rng))],
                             capture_output=True, text=True, timeout=180, env=env, cwd=REPO_ROOT / "tests")
    finally:
        srv.shutdown()
        srv.server_close()
    assert res.returncode == 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
    line = next(l for l in res.stdout.splitlines() if l.startswith("RESULT "))
    return json.loads(line[len("RESULT "):])


def _is_line_with_points(c: dict, buckets: int | None = None) -> None:
    assert not c.get("missing") and "empty" not in c, c
    assert c["bars"] == 0, f"bars still drawn: {c}"
    assert c["lines"] >= 1 and all(s == "#04392B" for s in c["lineStroke"]), c
    data_pts = [p for p in c["pts"] if p["fill"] == "#04392B"]
    assert data_pts, f"no points on the line: {c}"
    if buckets is not None:
        assert c["hits"] == buckets, c


def test_full_data_training_and_cardio_are_lines_with_points(tmp_path: Path):
    r = _run(tmp_path, "full")
    for k in ("trVol", "trSess", "cdMin", "cdDist", "cdPace"):
        _is_line_with_points(r[k], buckets=12)
    # totals: every bucket gets a marker (data point or muted 0 dot)
    for k in ("trVol", "trSess", "cdMin", "cdDist"):
        assert len(r[k]["pts"]) == 12, r[k]
        assert r[k]["lines"] == 1, r[k]
    # two gap weeks in Training
    assert sum(p["fill"] != "#04392B" for p in r["trVol"]["pts"]) >= 2, r["trVol"]
    # pace: the two weeks without cardio are gaps, so the line is in two pieces and no 0 /km markers
    assert r["cdPace"]["lines"] == 2, r["cdPace"]
    assert len(r["cdPace"]["pts"]) == 10 and all(p["fill"] == "#04392B" for p in r["cdPace"]["pts"]), r["cdPace"]
    # tapping a bucket still moves the readout
    assert r["trPick0"].startswith("W/c 5 Oct"), r["trPick0"]
    # unchanged line charts
    for k in ("ex", "bd"):
        assert r[k]["lines"] == 1 and r[k]["bars"] == 0, r[k]
    assert r["scrollW"] <= 360, r["scrollW"]


def test_empty_states_unchanged(tmp_path: Path):
    r = _run(tmp_path, "empty")
    assert r["trVol"].get("empty") == "No sessions in this range yet", r["trVol"]
    assert r["cdMin"].get("empty") == "No cardio sessions in this range yetLog cardio", r["cdMin"]


def test_single_entry_shows_one_point(tmp_path: Path):
    r = _run(tmp_path, "single")
    for k in ("trVol", "trSess", "cdMin", "cdDist"):
        _is_line_with_points(r[k], buckets=12)
        assert sum(p["fill"] == "#04392B" for p in r[k]["pts"]) == 1, r[k]
        assert r[k]["note"] == ["1 entry · log another to see a trend"], r[k]
    pace = r["cdPace"]
    assert pace["bars"] == 0 and pace["lines"] == 0 and len(pace["pts"]) == 1, pace
    assert pace["note"] == ["1 entry · log another to see a trend"], pace


def test_single_bucket_range_centres_the_point(tmp_path: Path):
    r = _run(tmp_path, "onebucket", rng="all")
    for k in ("trVol", "trSess", "cdMin", "cdDist", "cdPace"):
        c = r[k]
        assert c["bars"] == 0 and c["hits"] == 1 and len(c["pts"]) == 1, (k, c)
