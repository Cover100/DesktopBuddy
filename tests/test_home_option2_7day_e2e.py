"""End-to-end tests for Home Option 2 layout, 4-week cycle removal, 7-day plan with Abs & Core, and migration."""
from __future__ import annotations

import json
import os
import subprocess
import threading
import sys
from pathlib import Path

import pytest

REPO_ROOT_INIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT_INIT / "workout"))
from mock_server import MockBuddyServer, BuddyStore  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def built_spa() -> Path:
    p = REPO_ROOT / "workout" / "web" / "dist" / "index.html"
    assert p.exists(), f"Missing built SPA at {p}"
    return p


def _run_node_e2e(base_url: str, flow_js: str) -> None:
    node_script = r"""
const baseUrl = process.argv[1];
const flowJs = process.argv[2];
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
      "const pin = document.querySelector('#pin'); pin.value = '482913'; pin.dispatchEvent(new Event('input', { bubbles: true })); document.querySelector('#pairgo').click();{for(let j=0;j<60;j++){const b=document.querySelector('[data-a=pfpick][data-v=p1]');if(b){b.click();break}await new Promise(r=>setTimeout(r,50))}}" +
      'for (let i = 0; i < 60; i++) { await new Promise(r => setTimeout(r, 50)); if (window.__BUDDY_TEST__ && window.__BUDDY_TEST__.DB.logsLoaded) return true; } return false; })()');
    if (!loaded) throw new Error('Failed to load logs');
    const out = await evalJs('(async () => {' + flowJs + '})()');
    if (out !== 'ok') throw new Error('Flow failed: ' + out);
    // Also verify 320px width has zero overflow on Home (Tue & Sat)
    await send('Emulation.setDeviceMetricsOverride', { width: 320, height: 800, deviceScaleFactor: 2, mobile: true });
    await sleep(80);
    const ov320 = await evalJs("(() => { const T = window.__BUDDY_TEST__; for (const d of ['mon','tue','wed','thu','fri','sat','sun']) { T.S.screen='today'; T.S.day=d; T.render(); if (document.documentElement.scrollWidth > document.documentElement.clientWidth) return 'overflow-320-' + d; } return 'ok'; })()");
    if (ov320 !== 'ok') throw new Error(ov320);
    if (pageErrors.length) throw new Error('Page errors: ' + pageErrors.join('; '));
    console.log('HOME_OPT2_7DAY_OK');
  } finally { ws.close(); chrome.cleanup(); }
})().catch(e => { console.error(e); process.exit(1); });
"""
    res = subprocess.run(["node", "-e", node_script, base_url, flow_js],
                         capture_output=True, text=True, timeout=180, env=dict(os.environ))
    assert res.returncode == 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
    assert "HOME_OPT2_7DAY_OK" in res.stdout


def test_home_option2_abscore_and_cycle_removal_e2e(built_spa: Path, tmp_path: Path):
    store = BuddyStore(tmp_path / "data")
    srv = MockBuddyServer(("127.0.0.1", 0), store, index_html=built_spa, pin="482913", api_key="k" * 32)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base_url = f"http://127.0.0.1:{srv.server_address[1]}"
    flow = r"""
const T = window.__BUDDY_TEST__, S = T.S, A = T.act;
const q = s => document.querySelector(s), qa = s => [...document.querySelectorAll(s)];
const wait = ms => new Promise(r => setTimeout(r, ms));
const txt = () => document.body.innerText;
let clock = Date.UTC(2026, 11, 19, 7, 0, 0); // Sat 19 Dec 2026
T.now = () => clock;

// 1. No 4-week cycle UI anywhere on Home
S.screen = 'today'; S.day = 'tue'; T.render();
if (q('[data-a=wkopen]') || /Week \d+ of 4/.test(txt())) return 'week-cycle-ui-present';
if (q('.scard .tiles') || q('.scard .phr')) return 'old-home-markup-present';

// 2. Option 2 block chips: side-by-side equal width, 10 min each, expandable
const bps = qa('.hp-blocks .hp-bp');
if (bps.length !== 2) return 'bp-count-' + bps.length;
const r0 = bps[0].getBoundingClientRect(), r1 = bps[1].getBoundingClientRect();
if (Math.abs(r0.top - r1.top) > 2 || Math.abs(r0.width - r1.width) > 4) return 'bp-not-side-by-side';
if (!/Warm-up/.test(bps[0].textContent) || !/10 min/.test(bps[0].textContent)) return 'wu-chip-' + bps[0].textContent;
if (!/Cool-down/.test(bps[1].textContent) || !/10 min/.test(bps[1].textContent)) return 'cd-chip-' + bps[1].textContent;
// Today's Session subtitle shows total duration (~45 min) on one line
const sub = q('.hero .sm.mut');
if (!sub || !/3 exercises · ~\d+ min/.test(sub.textContent)) return 'tue-sub-' + (sub && sub.textContent);
if (sub.getBoundingClientRect().height > 26) return 'sub-wrapped-' + sub.getBoundingClientRect().height;
// Expand Warm-up chip, collapse it, then expand & collapse Cool-down chip
bps[0].click(); await wait(30);
if (!q('.hp-bp[data-v=wu].open') || !q('.hp-exp.open')) return 'wu-expand-failed';
q('.hp-bp[data-v=wu]').click(); await wait(30);
if (q('.hp-exp.open')) return 'wu-collapse-failed';
q('.hp-bp[data-v=cd]').click(); await wait(30);
if (!q('.hp-bp[data-v=cd].open') || !q('.hp-exp.open')) return 'cd-expand-failed';
q('.hp-bp[data-v=cd]').click(); await wait(30);
if (q('.hp-exp.open')) return 'cd-collapse-failed';

// 3. Option 2 exercise rows: 34x34 icon tile, name, sub, pill
const rows = qa('.hp-rows .hp-row');
if (rows.length !== 3) return 'tue-rows-' + rows.length;
const ic = rows[0].querySelector('.hp-ic').getBoundingClientRect();
if (Math.round(ic.width) !== 34 || Math.round(ic.height) !== 34) return 'ic-size-' + ic.width + 'x' + ic.height;
if (!rows[0].querySelector('.hp-pill') || !/4×10/.test(rows[0].querySelector('.hp-pill').textContent)) return 'pill-' + rows[0].textContent;

// 4. Saturday Abs & Core: 5 exercises, Warm-up/Cool-down 10 min, per-side Side plank with 5 s switch
S.day = 'sat'; T.render();
if (!/Abs & Core/.test(q('.hero .cap').textContent)) return 'sat-cap-' + q('.hero .cap').textContent;
if (qa('.hp-rows .hp-row').length !== 5) return 'sat-rows-' + qa('.hp-rows .hp-row').length;
A.start(); await wait(40);
if (S.screen !== 'flex' || S.wo.blk !== 'warmup' || !/Wrist rolls/.test(txt())) return 'sat-wu-start-' + S.screen;
A.fnext(); await wait(40);
// Advance past Hanging knee raise (3 sets) to Side plank
const curEx = () => S.wo.exs[S.wo.steps[S.wo.si].e].ex;
for (let i = 0; i < 20 && curEx() !== 'side_plank'; i++) {
  if (S.screen === 'active') A.done();
  else if (S.screen === 'rest') A.next();
  await wait(15);
}
if (curEx() !== 'side_plank') return 'no-side-plank-' + curEx();
if (!q('.sb.r') || !/RIGHT SIDE/.test(q('.sb.r').textContent)) return 'sp-no-right-banner';
if (!/Hips stacked/.test(txt())) return 'sp-no-cue';
// Start Right side timer -> 5 s lead-in -> 40 s hold -> 5 s switch -> Left side mirrored & auto-running
q('[data-a=hold]').click(); await wait(20);
if (S.screen !== 'switch' || !S.wo.ld) return 'sp-no-lead-in';
A.swgo(); await wait(20);
if (S.screen !== 'active' || S.wo.sph !== 'R' || !S.hold) return 'sp-right-not-running';
clock = S.hold; T.tick(); await wait(30);
if (S.screen !== 'switch' || S.wo.swTot !== 5) return 'sp-switch-not-5s-' + S.screen + '/' + (S.wo && S.wo.swTot);
clock = S.wo.swEnd; T.tick(); await wait(30);
if (S.screen !== 'active' || S.wo.sph !== 'L' || !q('.sb.l') || !q('.stage.l svg.mir')) return 'sp-left-not-mirrored';
if (!S.hold) return 'sp-left-not-auto-started';
clock = S.hold; T.tick(); await wait(30);
if (S.screen !== 'rest') return 'sp-after-left-' + S.screen;
A.mdiscard(); await wait(30);

// 5. Friday Lower B primer (Hip hinges = wu_primer_lower_b) is plain reps (no 5 s lead-in)
S.day = 'fri'; T.render();
A.start(); await wait(40);
const hhIx = T.gSteps(S.wo, 'warmup').findIndex(st => st.id === 'wu_primer_lower_b' && st.set === 0);
if (hhIx < 0) return 'no-hip-hinges-step';
S.wo.gi = hhIx; S.wo.gph = 'ready'; S.screen = 'flex'; T.render();
if (!q('[data-a=gdone]') || q('[data-a=gready]')) return 'hip-hinges-not-plain-reps';
q('[data-a=gdone]').click(); await wait(30);
if (S.screen !== 'flex' || S.wo.gph !== 'rest' || S.wo.gRT !== 20) return 'hip-hinges-rest-' + S.screen + '/' + S.wo.gph + '/' + S.wo.gRT;
A.mdiscard(); await wait(30);

return 'ok';
"""
    try:
        _run_node_e2e(base_url, flow)
    finally:
        srv.shutdown()
        srv.server_close()


def test_plan_migration_unmodified_vs_custom_e2e(built_spa: Path, tmp_path: Path):
    old_default = {
        "version": "2026-12-08",
        "cycle": {"start": "2026-12-14", "pattern": ["prog", "prog", "prog", "deload"]},
        "days": {
            "mon": {"session": "upper_a", "type": "upper", "exercises": [
                {"ex": "pullup", "sets": 3, "reps": [6, 8], "weight_kg": None, "rest_s": 90},
                {"ex": "dip_parallel", "sets": 3, "reps": [8, 10], "weight_kg": None, "rest_s": 90},
                {"ex": "db_incline_press", "sets": 3, "reps": [8, 10], "weight_kg": 15, "rest_s": 90},
                {"ex": "db_row_1arm", "sets": 3, "reps": [10, 10], "weight_kg": 20, "rest_s": 75, "each_side": True},
            ]},
            "tue": {"session": "lower_a", "type": "lower", "exercises": [
                {"ex": "db_goblet_squat", "sets": 4, "reps": [10, 10], "weight_kg": 25, "rest_s": 90},
                {"ex": "db_bulgarian_split_squat", "sets": 3, "reps": [8, 10], "weight_kg": 10, "rest_s": 90, "each_side": True},
                {"ex": "db_rdl", "sets": 3, "reps": [10, 10], "weight_kg": 20, "rest_s": 90},
                {"ex": "deadbug_hold", "sets": 3, "reps": [30, 40], "weight_kg": None, "rest_s": 60, "unit": "sec"},
            ]},
            "wed": {"session": "cardio_a", "type": "cardio", "cardio": {"mode": "zone2_walk", "duration_min": 30, "speed_kmh": [5, 6], "incline_pct": [6, 10]}},
            "thu": {"session": "upper_push", "type": "upper", "exercises": [
                {"ex": "db_bench_flat", "sets": 4, "reps": [8, 10], "weight_kg": 20, "rest_s": 90},
                {"ex": "db_ohp_seated", "sets": 3, "reps": [8, 10], "weight_kg": 15, "rest_s": 90},
                {"ex": "pushup_deficit", "sets": 3, "reps": [8, 12], "weight_kg": None, "rest_s": 75},
                {"ex": "db_lateral_raise", "sets": 3, "reps": [12, 15], "weight_kg": [5, 10], "rest_s": 60},
            ]},
            "fri": {"session": "upper_pull", "type": "upper", "exercises": [
                {"ex": "chinup", "sets": 4, "reps": [5, 7], "weight_kg": None, "rest_s": 90},
                {"ex": "db_row_chest_supported", "sets": 3, "reps": [10, 12], "weight_kg": 15, "rest_s": 75},
                {"ex": "body_row", "sets": 3, "reps": [6, 8], "weight_kg": None, "rest_s": 75},
                {"ex": "db_hammer_curl", "sets": 3, "reps": [10, 12], "weight_kg": [10, 15], "rest_s": 60, "ss": "A"},
                {"ex": "hanging_knee_raise", "sets": 3, "reps": [10, 12], "weight_kg": None, "rest_s": 60, "ss": "A"},
            ]},
            "sat": {"session": "lower_b", "type": "lower", "exercises": [
                {"ex": "db_rdl", "sets": 4, "reps": [8, 10], "weight_kg": [20, 25], "rest_s": 90},
                {"ex": "db_reverse_lunge", "sets": 3, "reps": [10, 10], "weight_kg": 15, "rest_s": 75, "each_side": True},
                {"ex": "hip_thrust_bench", "sets": 3, "reps": [12, 12], "weight_kg": [20, 25], "rest_s": 90},
                {"ex": "plank", "sets": 3, "reps": [40, 40], "weight_kg": None, "rest_s": 60, "unit": "sec"},
            ]},
            "sun": {"session": "cardio_b", "type": "cardio", "cardio": {"mode": "intervals", "duration_min": 30}},
        },
    }

    # Case A: unmodified old default -> migrates to new 7-day plan, logs untouched
    store_a = BuddyStore(tmp_path / "data_a")
    store_a.write_whole(store_a.plan_path, json.dumps(old_default).encode())
    store_a.append_log_line("2026-12", json.dumps({"t": "session", "id": "20261214-upper_a", "date": "2026-12-14", "day": "mon", "session": "upper_a", "ex": [{"ex": "pullup", "sets": [{"reps": 7, "completed": True}]}]}).encode())
    srv_a = MockBuddyServer(("127.0.0.1", 0), store_a, index_html=built_spa, pin="482913", api_key="k" * 32)
    threading.Thread(target=srv_a.serve_forever, daemon=True).start()
    try:
        _run_node_e2e(f"http://127.0.0.1:{srv_a.server_address[1]}", r"""
const T = window.__BUDDY_TEST__;
if (T.DB.plan.days.mon.session !== 'upper_push') return 'not-migrated-mon-' + T.DB.plan.days.mon.session;
if (T.DB.plan.days.sat.session !== 'abs_core') return 'not-migrated-sat-' + T.DB.plan.days.sat.session;
if (T.DB.plan.cycle) return 'cycle-kept-after-migrate';
if (!T.DB.logs.some(l => l.id === '20261214-upper_a')) return 'logs-lost';
return 'ok';
""")
    finally:
        srv_a.shutdown()
        srv_a.server_close()

    # Case B: custom-edited old plan -> preserved intact
    custom = json.loads(json.dumps(old_default))
    custom["days"]["mon"]["exercises"][0]["sets"] = 5
    store_b = BuddyStore(tmp_path / "data_b")
    store_b.write_whole(store_b.plan_path, json.dumps(custom).encode())
    srv_b = MockBuddyServer(("127.0.0.1", 0), store_b, index_html=built_spa, pin="482913", api_key="k" * 32)
    threading.Thread(target=srv_b.serve_forever, daemon=True).start()
    try:
        _run_node_e2e(f"http://127.0.0.1:{srv_b.server_address[1]}", r"""
const T = window.__BUDDY_TEST__;
if (T.DB.plan.days.mon.session !== 'upper_a') return 'custom-overwritten-' + T.DB.plan.days.mon.session;
if (T.DB.plan.days.mon.exercises[0].sets !== 5) return 'custom-sets-lost-' + T.DB.plan.days.mon.exercises[0].sets;
return 'ok';
""")
    finally:
        srv_b.shutdown()
        srv_b.server_close()
