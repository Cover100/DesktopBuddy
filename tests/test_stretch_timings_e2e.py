"""E2E tests for the stretch timings (ticket #13, Finn's stretch-timings.md): item types and cues, per-rep holds with soft beeps,
timed items, the combined 5 s / 8 s transition countdowns (never two back to back), the 5 s stretch switch vs the 10 s main-set
switch, primers with the normal 20 s rest, the arm-circles cue change, and old logs. Each flow runs in headless Chrome through
tests/e2e_page.cjs (own temp profile, killed and removed in finally; conftest checks nothing is left behind)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "workout"))

from mock_server import BuddyStore, MockBuddyServer  # noqa: E402

@pytest.fixture(scope="module")
def built_spa() -> Path:
    res = subprocess.run(["node", str(HERE.parent / "workout" / "web" / "src" / "build.mjs")], cwd=str(HERE.parent), capture_output=True, text=True, check=True)
    assert "raw" in res.stdout and "gzip" in res.stdout
    return HERE.parent / "workout" / "web" / "dist" / "index.html"


# Finn's numbers and cue text, exactly (the phone keeps the "·"; the LCD sanitiser turns it into " - ")
EXPECT = {
    "wu_arm_circles_passthru": {"ty": "timed", "s": 60, "cue": "Circles 30 s, then pass-throughs 30 s"},
    "wu_wgs": {"ty": "rephold", "side": 1, "reps": 5, "hold": [["Elbow drop", 3], ["Rotation", 3]], "cue": "Hold 3 s each position · 5 per side"},
    "wu_leg_swings": {"ty": "reps", "side": 1, "cue": "10 front + 10 side, hold support"},
    "wu_primer_upper_a": {"ty": "rephold", "reps": 8, "sets": 2, "rest": 20, "hold": [["Squeeze at top", 1]], "cue": "Arms straight · squeeze 1 s at top"},
    "wu_primer_upper_b": {"ty": "reps", "reps": 8, "sets": 2, "rest": 20, "cue": "Easy reps · 2 s down"},
    "wu_primer_lower_a": {"ty": "reps", "reps": 8, "sets": 2, "rest": 20, "cue": "3 s down · stand tall"},
    "wu_primer_lower_b": {"ty": "rephold", "reps": 8, "sets": 2, "rest": 20, "hold": [["Pause at bottom", 1]], "cue": "Hips back · flat back · 1 s pause"},
    "cd_deadhang": {"ty": "timed", "s": 30, "cue": "Relax shoulders · breathe slowly"},
    "cd_hip_flexor": {"ty": "timed", "s": 40, "side": 1, "cue": "Squeeze glute · tuck pelvis"},
    "cd_hamstring": {"ty": "timed", "s": 40, "side": 1, "cue": "Hinge at hips · soft knee"},
    "cd_figure4": {"ty": "timed", "s": 40, "side": 1, "cue": "Ankle over knee · sit back"},
    "cd_calf": {"ty": "timed", "s": 30, "side": 1, "cue": "Heel down · lean into wall"},
}

# Shared start of every flow: clock, buzz recorder (soft beep = vibrate(number), big alert = vibrate([pattern])), LCD event recorder
PRE = r'''
const S = T.S, A = T.act, wait = ms => new Promise(r => setTimeout(r, ms)), q = s => document.querySelector(s), qa = s => [...document.querySelectorAll(s)], txt = () => document.body.innerText;
const idle = async () => { for (let i = 0; i < 60 && (T.api.hb || T.api.hq.length); i++) await wait(25); };
let clock = 1797386400000; T.now = () => clock;
const buzz = []; navigator.vibrate = p => { buzz.push(p); return true; };
const soft = () => buzz.filter(p => typeof p === 'number').length, big = () => buzz.filter(Array.isArray).length;
const sent = []; const ob = T.api.buddy; T.api.buddy = function (ev) { sent.push(Object.assign({}, ev, typeof ev.next === 'string' ? { next: T.hudAscii(ev.next) } : {})); return ob.apply(this, arguments); };
const tick = ms => { clock += ms; T.tick(); };
const g = () => S.screen + '/' + (S.wo ? S.wo.blk + '/' + S.wo.gi + '/' + S.wo.gph + '/ld=' + S.wo.ld : '-');
const goto = (blk, gi, ph) => { S.wo.blk = blk; S.wo.gi = gi; S.wo.gph = ph || 'ready'; S.screen = 'flex'; T.render(); };
const stepIx = (blk, id, side, set) => T.gSteps(S.wo, blk).findIndex(s => s.id === id && (!side || s.side === side) && (set == null || s.set === set));
const noSkip = () => qa('button,[role=button]').some(b => /skip|mark all/i.test(b.textContent + ' ' + (b.getAttribute('aria-label') || '')) && b.dataset.a !== 'grskip');
// Walk the guided block one state at a time, recording a token per state; the walker presses what a person would (Ready, the check, Go now is never used)
const walk = async (stop) => { const tk = []; for (let n = 0; n < 120 && !stop(); n++) { const w = S.wo;
  if (S.screen === 'switch') { tk.push((w.ld ? 'lead' : 'sw') + w.swTot); clock = w.swEnd; T.tick(); }
  else if (S.screen === 'flex') { const st = T.gSteps(w, w.blk)[w.gi], nm = st.id.replace(/^(wu_primer_|wu_|cd_)/, '') + (st.side || '') + (st.sets > 1 ? '#' + (st.set + 1) : '');
    if (w.gph === 'ready') { tk.push('rdy:' + nm); if (st.ty === 'reps') A.gdone(w.gi + ''); else A.gready(w.gi + ''); }
    else if (w.gph === 'rest') { tk.push('rest:' + w.gRT); clock = w.gEnd; T.tick(); }
    else if (st.ty === 'rephold') { tk.push('hold:' + nm); A.gdone(w.gi + ''); }
    else { tk.push('run:' + nm + ':' + Math.round((w.gEnd - clock) / 1000)); clock = w.gEnd; T.tick(); } }
  else return 'unexpected-' + S.screen + ' ' + tk.join(' ');
  await idle(); } return tk; };
'''


def run_flow(built_spa: Path, tmp_path: Path, flow: str, day_logs=None) -> tuple[str, list[dict]]:
    """Run flow (the body of an async function with T, shot() and PRE in scope) in headless Chrome against the mock server; returns (stdout, LCD events)."""
    store = BuddyStore(tmp_path / "data")
    for ln in day_logs or []:
        store.append_log_line(ln["date"][:7], json.dumps(ln).encode())
    srv = MockBuddyServer(("127.0.0.1", 0), store, index_html=built_spa, pin="482913", api_key="k" * 32)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    fl = tmp_path / "flow.js"
    fl.write_text(PRE + flow.replace("__EXPECT__", json.dumps(EXPECT)))
    try:
        res = subprocess.run(["node", str(HERE / "e2e_page.cjs"), f"http://127.0.0.1:{srv.server_address[1]}", str(fl)],
                             capture_output=True, text=True, timeout=90, env=dict(os.environ))
        assert res.returncode == 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        assert "E2E_PAGE_OK" in res.stdout
        return res.stdout, list(srv.buddy_events)
    finally:
        srv.shutdown()
        srv.server_close()


def test_item_numbers_cues_today_history(built_spa: Path, tmp_path: Path):
    """Data: every warm-up, primer and cool-down item has Finn's type, numbers and cue; the item page, Today and History show that cue; old logs still render."""
    old = [  # checklist-era logs: ids that may no longer exist, every status
        {"t": "session", "id": "20261201-upper_a", "date": "2026-12-01", "day": "mon", "session": "upper_a", "duration_min": 30,
         "warmup": {"status": "partial", "items": ["wu_wgs", "wu_band_pullapart"]}, "cooldown": {"status": "skipped", "items": []},
         "ex": [{"ex": "pullup", "sets": [{"reps": 6, "completed": True}]}]},
        {"t": "session", "id": "20261202-upper_a", "date": "2026-12-02", "day": "mon", "session": "upper_a", "duration_min": 30,
         "warmup": {"status": "done", "items": ["wu_arm_circles_passthru", "wu_wgs", "wu_leg_swings", "wu_primer_upper_a", "wu_primer_upper_b"]},
         "cooldown": {"status": "done", "items": ["cd_deadhang", "cd_hip_flexor", "cd_hamstring", "cd_figure4", "cd_calf"]},
         "ex": [{"ex": "pullup", "sets": [{"reps": 6, "completed": True}]}]},
    ]
    flow = r'''
const EXP = __EXPECT__;
for (const [id, e] of Object.entries(EXP)) { const x = T.GX[id]; if (!x) return 'missing-' + id;
  for (const k of Object.keys(e)) if (JSON.stringify(x[k] === 1 ? 1 : x[k]) !== JSON.stringify(e[k])) return id + '.' + k + '=' + JSON.stringify(x[k]); }
if (T.primer('cardio').join() !== T.primer('lower').join() || T.primer('cardio')[0] !== 'wu_primer_lower_a') return 'cardio-days-use-lower-primers';
// the item page shows the cue under the name, for every item (Mon upper primers, Tue lower primers)
for (const day of ['mon', 'tue']) { S.day = day; A.start(); await idle();
  for (const blk of ['warmup', 'cooldown']) for (const st of T.gSteps(S.wo, blk)) { const ix = stepIx(blk, st.id, st.side, st.set); goto(blk, ix);
    const c = q('#gcue'); if (!c || c.textContent !== EXP[st.id].cue) return 'item-page-cue ' + st.id + ' ' + (c && c.textContent); }
  A.mdiscard(); await idle(); }
// Today: name, cue and dose of every item (Mon upper)
S.day = 'mon'; A.tab('today'); T.render(); await wait(100);
const today = txt();
for (const [id, dose] of [['wu_arm_circles_passthru', '60 s'], ['wu_wgs', '5 per\u00a0side'], ['wu_leg_swings', '10 + 10 per\u00a0side'], ['wu_primer_upper_a', '2 × 8'], ['wu_primer_upper_b', '2 × 8'], ['cd_deadhang', '30 s'], ['cd_hip_flexor', '40 s each side'], ['cd_hamstring', '40 s each side'], ['cd_figure4', '40 s each side'], ['cd_calf', '30 s each side']])
  if (!today.includes(EXP[id].cue) || !today.includes(dose)) return 'today-missing ' + id + ' ' + dose;
// History: the new log shows each item's name + cue; the old one with a retired id still renders (its id shown as it is)
A.tab('progress'); A.rpv('history'); await idle(); await wait(300);
['session:20261201-upper_a', 'session:20261202-upper_a'].forEach(k => { if (!S.rp.open[k]) A.rphopen(k); });
const h = txt();
for (const id of Object.keys(EXP).filter(i => !/lower/.test(i))) if (!h.includes(EXP[id].cue)) return 'history-cue-missing ' + id;
if (!h.includes('wu_band_pullapart') || !/Warm-up: partial/.test(h) || !/Cool-down: skipped/.test(h) || !/Warm-up: done/.test(h)) return 'history-old-log ' + h.slice(0, 200);
if (document.documentElement.scrollWidth > document.documentElement.clientWidth) return 'overflow';
return 'ok';
'''
    run_flow(built_spa, tmp_path, flow, old)


def test_wgs_per_rep_holds(built_spa: Path, tmp_path: Path):
    """WGS: 5 reps per side x 2 holds (3 s elbow drop + 3 s rotation) = 10 soft beeps per side, rep counter + position label, a ring, no big alert, the check
    always there (also right after the last hold and mid-hold), one queued LCD item label (no per-hold LCD flood)."""
    flow = r'''
S.day = 'mon'; A.start(); await idle(); goto('warmup', stepIx('warmup', 'wu_wgs', 'R'));
if (!q('[data-a=gready]') || !txt().includes('5 per side')) return 'ready-page ' + txt().slice(0, 80);
q('[data-a=gready]').click(); if (!S.wo.ld || S.wo.swTot !== 5) return 'lead-in ' + g();
const n0 = sent.length; A.swgo(); await idle();
if (S.wo.gph !== 'run' || !q('#hringp') || !q('[data-a=gdone]') || noSkip()) return 'run ' + g();
const lab = () => q('#hpos').textContent + ' | ' + q('#hsub').textContent + ' | ' + q('#hrep').textContent;
const ringCol = () => q('#hringp').getAttribute('stroke');
const want = (t, pos, rep, n) => { if (!lab().includes(pos) || !lab().includes('Rep ' + rep + ' of 5') || soft() !== n || big()) return 'at-' + t + 's: ' + lab() + ' soft=' + soft() + ' big=' + big(); return ''; };
let e;
if ((e = want(0, 'Elbow drop | Position 1 of 2 · 3 s', 1, 0))) return e;
if (q('#hn').textContent !== '3') return 'ring-number-0 ' + q('#hn').textContent;
if (q('#gcue')) return 'cue-footer-on-hold-page';   // designer review: the cue stays on the item page only
if (ringCol() !== '#56BDF0') return 'ring-not-sky-on-right ' + ringCol();
if (q('#hpos').getClientRects()[0].height > 40) return 'position-name-wrapped';
tick(1000); if (q('#hn').textContent !== '2' || soft() !== 0) return 'ring-number-1 ' + q('#hn').textContent;
tick(2000); if ((e = want(3, 'Rotation | Position 2 of 2 · 3 s', 1, 1))) return e;
tick(3000); if ((e = want(6, 'Elbow drop | Position 1 of 2 · 3 s', 2, 2))) return e;
for (let t = 7; t <= 30; t++) tick(1000);       // second by second: a beep at the end of each of the 10 holds
if (soft() !== 10 || big()) return 'ten-soft-beeps ' + soft() + '/' + big();
if (!/All 5 reps done/.test(txt()) || !q('#hrep').textContent.includes('5 of 5') || S.screen !== 'flex' || S.wo.gph !== 'run') return 'after-last-hold ' + txt().slice(0, 120);
if (!q('[data-a=gdone]') || noSkip()) return 'check-after-last-hold';
tick(5000); T.tick(); if (soft() !== 10 || S.wo.gi !== stepIx('warmup', 'wu_wgs', 'R')) return 'moved-by-itself ' + soft() + g();    // waits for the check
if (sent.slice(n0).filter(x => x.event === 'rest_start').length !== 1 || sent.slice(n0).filter(x => x.event === 'rest_start')[0].next !== 'HOLD R - WGS x5 - R') return 'lcd-one-label ' + JSON.stringify(sent.slice(n0));   // one event, HOLD treatment
q('[data-a=gdone]').click(); await idle();
if (S.screen !== 'switch' || S.wo.swTot !== 5 || S.wo.ld) return 'switch-5s ' + g();
if (sent[sent.length - 1].event !== 'rest_start' || sent[sent.length - 1].next !== 'Switch to L - WGS') return 'switch-lcd ' + JSON.stringify(sent[sent.length - 1]);
// Left side starts by itself after the switch; mid-hold early check: the check ends the side at once (3 holds in = 3 beeps), no skip anywhere
clock = S.wo.swEnd; T.tick(); await idle();
if (S.screen !== 'flex' || S.wo.gph !== 'run' || !q('.sb.l')) return 'left-auto ' + g();
if (ringCol() !== '#F5B43C') return 'ring-not-amber-on-left ' + ringCol();
if (sent[sent.length - 1].next !== 'HOLD L - WGS x5 - L') return 'left-hold-lcd ' + JSON.stringify(sent[sent.length - 1]);
const b0 = soft(); tick(1000); tick(3000); tick(1000);   // t=5: one hold finished, in the 2nd
if (soft() !== b0 + 1) return 'left-first-beep ' + (soft() - b0);
q('[data-a=gdone]').click(); await idle();
if (S.wo.gi !== stepIx('warmup', 'wu_leg_swings', 'R') || S.screen !== 'flex' || S.wo.gph !== 'ready') return 'early-check-next ' + g();
if (!S.wo.warmup.wu_wgs) return 'wgs-not-marked-done';
return 'ok';
'''
    stdout, ev = run_flow(built_spa, tmp_path, flow)
    assert not [e for e in ev if e.get("next", "").startswith("WGS") and e["event"] != "rest_start"]


def test_primer_holds_and_rest(built_spa: Path, tmp_path: Path):
    """Scap pull-ups (Mon) and hip hinges (Tue): 2 x 8, 1 s hold per rep (8 soft beeps a set), then the normal 20 s rest, set 2 straight from the rest
    (no second countdown), the check always there. Plain-reps primers use the same rest."""
    flow = r'''
let e;
const primer = async (day, id, lcd, pos) => {
  S.day = day; A.start(); await idle(); goto('warmup', stepIx('warmup', id, null, 0));
  q('[data-a=gready]').click(); if (!S.wo.ld || S.wo.swTot !== 5) return id + '-lead-in ' + g();
  A.swgo(); await idle(); const b0 = soft(), g0 = big();
  if (!txt().includes('Rep 1 of 8') || !txt().includes(pos) || q('#hsub').textContent !== 'Hold 1 s' || !q('[data-a=gdone]')) return id + '-run-page ' + txt().slice(0, 100);
  for (let i = 0; i < 8; i++) tick(1000);
  if (soft() - b0 !== 8 || big() !== g0 || !txt().includes('All 8 reps done') || !q('[data-a=gdone]')) return id + '-set1-beeps ' + (soft() - b0);
  q('[data-a=gdone]').click(); await idle();
  if (S.wo.gph !== 'rest' || S.wo.gRT !== 20 || Math.round((S.wo.gEnd - clock) / 1000) !== 20) return id + '-rest ' + g() + S.wo.gRT;
  const rs = sent[sent.length - 1]; if (rs.event !== 'rest_start' || rs.s !== 20) return id + '-rest-lcd ' + JSON.stringify(rs);
  if (!txt().includes('SECONDS REST')) return id + '-rest-look';
  clock = S.wo.gEnd; T.tick(); await idle(); const bg = big();
  if (S.wo.gph !== 'ready' || S.wo.ld || S.screen !== 'flex') return id + '-rest-auto ' + g();
  q('[data-a=gready]').click(); await idle();
  if (S.wo.gph !== 'run' || S.wo.ld || S.screen !== 'flex') return id + '-set2-has-countdown ' + g();      // the rest was its countdown
  const b1 = soft(); for (let i = 0; i < 8; i++) tick(1000);
  if (soft() - b1 !== 8 || !txt().includes('Rep 8 of 8') && !txt().includes('8 of 8')) return id + '-set2-beeps ' + (soft() - b1);
  const nxt = stepIx('warmup', id, null, 1) + 1; q('[data-a=gdone]').click(); await idle();
  if (S.wo.gi !== nxt && S.screen !== 'active') return id + '-after-set2 ' + g();   // next warm-up item, or the first set when it was the last one
  A.mdiscard(); await idle(); return '';
};
if ((e = await primer('mon', 'wu_primer_upper_a', 'Scap pull-ups', 'Squeeze at top'))) return e;
if ((e = await primer('tue', 'wu_primer_lower_b', 'Hip hinges', 'Pause at bottom'))) return e;
if (!sent.some(x => x.next === 'Scap pull-ups x8') && !sent.some(x => /^Scap pull-ups/.test(x.next || ''))) return 'scap-lcd-label ' + JSON.stringify(sent.filter(x => x.next).map(x => x.next));
if (!sent.some(x => /^Hip hinges/.test(x.next || ''))) return 'hinge-lcd-label';
// plain-reps primer (Mon 4b): the check starts the 20 s rest
S.day = 'mon'; A.start(); await idle(); goto('warmup', stepIx('warmup', 'wu_primer_upper_b', null, 0));
q('[data-a=gdone]').click(); await idle(); if (S.wo.gph !== 'rest' || S.wo.gRT !== 20) return 'reps-primer-rest ' + g();
return 'ok';
'''
    run_flow(built_spa, tmp_path, flow)


def test_transitions_switches_and_no_double_countdown(built_spa: Path, tmp_path: Path):
    """Walk the whole Monday warm-up and cool-down like a person: one combined countdown before each guided item (5 s warm-up, 8 s cool-down, Go now only),
    never two back to back, none before a primer's second set or a Left side, 5 s switches between sides, 10 s on a main set; per-item durations."""
    flow = r'''
S.day = 'mon'; A.start(); await idle();
const wu = await walk(() => S.screen === 'active'); if (!Array.isArray(wu)) return wu;
const wuWant = ['rdy:arm_circles_passthru', 'lead5', 'run:arm_circles_passthru:60',
  'rdy:wgsR', 'lead5', 'hold:wgsR', 'sw5', 'hold:wgsL', 'rdy:leg_swingsR', 'sw5', 'rdy:leg_swingsL',
  'rdy:upper_a#1', 'lead5', 'hold:upper_a#1', 'rest:20', 'rdy:upper_a#2', 'hold:upper_a#2',
  'rdy:upper_b#1', 'rest:20', 'rdy:upper_b#2'];
if (wu.join(' ') !== wuWant.join(' ')) return 'warmup-walk ' + wu.join(' ');
// main set: the per-side switch stays 10 s (one-arm row), the stretch switch is 5 s
S.wo.si = S.wo.steps.findIndex(s => S.wo.exs[s.e].ex === 'db_row_1arm'); S.wo.sph = null; T.render(); A.done(); await idle();
if (S.screen !== 'switch' || S.wo.swTot !== 10 || S.wo.ld || q('#swn').textContent !== '10') return 'main-switch-10 ' + g() + S.wo.swTot;
A.mdiscard(); await idle();
S.day = 'mon'; A.start(); await idle(); goto('cooldown', 0);
const cd = await walk(() => S.screen === 'result'); if (!Array.isArray(cd)) return cd;
const cdWant = ['rdy:deadhang', 'lead8', 'run:deadhang:30'];
for (const [id, s] of [['hip_flexor', 40], ['hamstring', 40], ['figure4', 40], ['calf', 30]]) cdWant.push('rdy:' + id + 'R', 'lead8', 'run:' + id + 'R:' + s, 'sw5', 'run:' + id + 'L:' + s);
if (cd.join(' ') !== cdWant.join(' ')) return 'cooldown-walk ' + cd.join(' ');
// never two countdowns back to back, and every countdown is followed by the item's own timer
const all = wu.concat(cd);
for (let i = 0; i < all.length - 1; i++) if (/^(lead|sw)\d/.test(all[i]) && /^(lead|sw)\d/.test(all[i + 1])) return 'double-countdown ' + all[i] + ' ' + all[i + 1];
for (let i = 0; i < all.length; i++) if (/^lead/.test(all[i]) && !/^(run|hold)/.test(all[i + 1])) return 'lead-not-followed-by-timer ' + all[i + 1];
// the lead-in/transition has Go now and no +5 s; a stretch switch keeps +5 s
S.day = 'mon'; A.start(); await idle(); goto('cooldown', 0); A.gready('0');
if (S.screen !== 'switch' || !S.wo.ld || q('[data-a=sw5]') && q('[data-a=sw5]').getClientRects().length || !q('[data-a=swgo]')) return 'transition-controls';
return 'ok';
'''
    run_flow(built_spa, tmp_path, flow)


def test_arm_circles_cue_changes_at_30s(built_spa: Path, tmp_path: Path):
    """Arm circles: a 60 s timer in two halves; the cue stays "Circles 30 s, then pass-throughs 30 s" and its bold half moves at 30 s, marked by exactly one soft beep (the per-hold beep, not the big alert; delivery lead Q6); the big completion alert sounds only at 60 s."""
    flow = r'''
S.day = 'mon'; A.start(); await idle();
A.gready('0'); A.swgo(); await idle();
const c = () => q('#gcue'), b = () => c().querySelector('b').textContent;
if (S.wo.gEnd !== clock + 60000 || c().dataset.ph !== '0' || b() !== 'Circles 30 s') return 'start ' + c().innerHTML;
const full = c().textContent; if (full !== 'Circles 30 s, then pass-throughs 30 s') return 'cue-text ' + full;
const n = soft(), nb = big();
for (let t = 1; t <= 29; t++) tick(1000);
if (c().dataset.ph !== '0' || b() !== 'Circles 30 s') return 'at-29 ' + c().innerHTML;
if (soft() !== n || big() !== nb) return 'beep-before-30 soft=' + (soft() - n) + ' big=' + (big() - nb);
tick(1000);
if (c().dataset.ph !== '1' || b() !== 'pass-throughs 30 s' || c().textContent !== full) return 'at-30 ' + c().innerHTML;
if (soft() !== n + 1 || big() !== nb || buzz[buzz.length - 1] !== 40) return 'soft-beeps-at-cue-change soft=' + (soft() - n) + ' big=' + (big() - nb) + ' last=' + JSON.stringify(buzz[buzz.length - 1]);   // exactly one soft beep (vibrate(40))
for (let t = 31; t <= 59; t++) tick(1000);
if (soft() !== n + 1 || big() !== nb) return 'extra-beep-31-59 soft=' + (soft() - n) + ' big=' + (big() - nb);
if (S.wo.gi !== 0 || S.wo.gph !== 'run') return 'before-60 ' + g();
tick(1000); await idle(); if (S.wo.gi !== 1 || big() !== nb + 1 || soft() !== n + 1) return 'at-60 ' + g() + ' big=' + (big() - nb) + ' soft=' + (soft() - n);   // the completion alert, once, at 60 s; no extra soft beep
tick(3000); if (big() !== nb + 1 || soft() !== n + 1) return 'beep-after-60';
return 'ok';
'''
    run_flow(built_spa, tmp_path, flow)


def test_designer_review_labels_beeps_and_lcd_names(built_spa: Path, tmp_path: Path):
    """Designer review of 9e5f14b: hold page label (big position name + small "Position n of m" line, no cue footer), a soft beep + vibrate at every
    position / rep change, "5 per side" / "40 s each side" with a non-breaking space (phone, Today), short lcd_name on every LCD payload,
    no trailing ".", the main-set switch still "Switch to L - One-arm DB row", the side letter always present, one HOLD event per per-rep hold item."""
    flow = r'''
let e;
const nb = '\u00a0';
S.day = 'mon'; A.tab('today'); T.render(); await wait(100);
const today = txt();
if (!today.includes('5 per' + nb + 'side') || !today.includes('40 s each' + nb + 'side') || !today.includes('30 s each' + nb + 'side') || /\d \/ side/.test(today)) return 'today-dose-labels ' + JSON.stringify(today.slice(today.indexOf('Warm-up'), today.indexOf('Warm-up') + 400));
S.day = 'mon'; A.start(); await idle();
goto('warmup', stepIx('warmup', 'wu_wgs', 'R'));
if (!q('#gcue')) return 'cue-missing-on-item-page';
q('[data-a=gready]').click();
if (!txt().includes('5 per' + nb + 'side') || /\d \/ side/.test(txt())) return 'lead-in-dose ' + txt().slice(0, 200);
A.swgo(); await idle();
if (q('#hpos').textContent !== 'Elbow drop' || q('#hsub').textContent !== 'Position 1 of 2 · 3 s') return 'hold-label ' + q('#hpos').textContent + '/' + q('#hsub').textContent;
if (q('#gcue') || txt().includes('Hold 3 s each position')) return 'cue-footer-on-hold-page';
if (q('#hringp').getAttribute('stroke') !== '#56BDF0') return 'ring-right';
const b0 = soft(), v0 = buzz.length;
tick(3000);
if (soft() !== b0 + 1 || buzz.length !== v0 + 1 || buzz[buzz.length - 1] !== 40) return 'position-change-beep ' + (soft() - b0) + '/' + (buzz.length - v0);
if (q('#hpos').textContent !== 'Rotation' || q('#hsub').textContent !== 'Position 2 of 2 · 3 s') return 'hold-label-2 ' + q('#hpos').textContent + '/' + q('#hsub').textContent;
tick(3000);
if (soft() !== b0 + 2 || buzz.length !== v0 + 2 || buzz[buzz.length - 1] !== 40) return 'rep-change-beep ' + (soft() - b0);
if (q('#hpos').textContent !== 'Elbow drop' || !q('#hrep').textContent.includes('Rep 2 of 5')) return 'rep2-label';
for (let t = 0; t < 24; t++) tick(1000);
if (soft() !== b0 + 10 || buzz.length !== v0 + 10 || big()) return 'ten-beeps-and-vibrates ' + (soft() - b0) + '/' + (buzz.length - v0) + '/' + big();
if (q('#hpos').textContent !== 'All 5 reps done' || q('#hsub').textContent !== '') return 'done-label ' + q('#hpos').textContent;
A.mdiscard(); await idle();
S.day = 'tue'; A.start(); await idle(); goto('warmup', stepIx('warmup', 'wu_primer_lower_b', null, 0));
q('[data-a=gready]').click(); A.swgo(); await idle();
if (q('#hpos').textContent !== 'Pause at bottom' || q('#hsub').textContent !== 'Hold 1 s' || q('#gcue')) return 'hinge-label ' + q('#hpos').textContent + '/' + q('#hsub').textContent;
const h0 = soft(); for (let i = 0; i < 8; i++) tick(1000);
if (soft() !== h0 + 8) return 'hinge-beeps ' + (soft() - h0);
A.mdiscard(); await idle();
S.day = 'mon'; A.start(); await idle(); goto('cooldown', stepIx('cooldown', 'cd_hip_flexor', 'R'));
if (!/40\s*s each\s+side/.test(txt())) return 'cooldown-ready-dose ' + txt().slice(0, 200);   // Ready page: big "40" + "s each side"
q('[data-a=gready]').click();
if (!txt().includes('40 s each' + nb + 'side') || /\d \/ side/.test(txt())) return 'cooldown-transition-dose ' + txt().slice(0, 200);
A.swgo(); await idle(); clock = S.wo.gEnd; T.tick(); await idle();
if (S.screen !== 'switch' || !txt().includes('40 s each' + nb + 'side') || /\d \/ side/.test(txt())) return 'stretch-switch-dose ' + txt().slice(0, 200);
A.mdiscard(); await idle(); sent.length = 0;
S.day = 'mon'; A.start(); await idle();
const wu = await walk(() => S.screen === 'active'); if (!Array.isArray(wu)) return wu;
for (let n = 0; n < 60 && S.screen !== 'flex'; n++) { if (S.screen === 'active') A.done(); else if (S.screen === 'switch') A.swgo(); else if (S.screen === 'rest') { clock = S.wo.restEnd; T.tick(); } await idle(); }
const cd = await walk(() => S.screen === 'result'); if (!Array.isArray(cd)) return cd;
const nx = sent.filter(x => typeof x.next === 'string').map(x => x.next);
if (!nx.includes('Switch to L - One-arm DB row')) return 'main-switch-regression ' + JSON.stringify(nx);
if (!nx.includes('Switch to L - Hip flexor')) return 'stretch-switch-name ' + JSON.stringify(nx);
for (const n of nx) {
  if (/[.]$/.test(n) || /\.\s-\s[RL]$/.test(n)) return 'trailing-period ' + n;
  if (/Kneeling|World|pass-throughs|greatest|band/.test(n)) return 'long-name-on-lcd ' + n;
}
for (const n of nx.filter(n => /^GET READY - (Hip flexor|Hamstring|Figure-four|Calf stretch|WGS|Leg swings)/.test(n))) if (!/ - [RL]$/.test(n)) return 'lead-in-without-side ' + n;
for (const n of nx.filter(n => /^HOLD/.test(n))) if (!/^HOLD( [RL] - .+ - [RL]| - .+ x\d)$/.test(n)) return 'hold-label-shape ' + n;
if (nx.filter(n => /^HOLD/.test(n)).length !== 4) return 'hold-events ' + JSON.stringify(nx.filter(n => /^HOLD/.test(n)));
return 'ok';
'''
    run_flow(built_spa, tmp_path, flow)


def test_late_check_clears_lcd_hold_b1(built_spa: Path, tmp_path: Path):
    """B1: a late check (after the whole hold window has passed) must still send rest_end, so the LCD leaves its static HOLD screen.
    WGS Left, and Scap pull-ups set 2 (single-sided, last primer set)."""
    flow = r'''
const lcd = [];   // LCD state model: rest_start shows its screen (HOLD when next starts with HOLD), rest_end clears it
const ob2 = T.api.buddy; T.api.buddy = function (ev) { if (ev.event === 'rest_start') lcd.push(/^HOLD/.test(ev.next || '') ? 'HOLD' : 'other'); else if (ev.event === 'rest_end') lcd.push('clear'); return ob2.apply(this, arguments); };
const state = () => { let s = 'clear'; for (const x of lcd) s = x === 'clear' ? 'clear' : x; return s; };
let e;
// WGS Left
S.day = 'mon'; A.start(); await idle(); goto('warmup', stepIx('warmup', 'wu_wgs', 'L'));
q('[data-a=gready]').click(); A.swgo(); await idle();
for (let t = 0; t < 35; t++) tick(1000);            // past 31 s
if (state() !== 'HOLD' || !txt().includes('All 5 reps done')) return 'wgs-not-on-hold ' + state();
let n = sent.length; q('[data-a=gdone]').click(); await idle();
if (!sent.slice(n).some(x => x.event === 'rest_end')) return 'wgs-late-check-no-rest-end ' + JSON.stringify(sent.slice(n));
if (state() === 'HOLD') return 'wgs-lcd-stuck-on-hold';
if (S.wo.gi !== stepIx('warmup', 'wu_leg_swings', 'R')) return 'wgs-late-check-next ' + g();
A.mdiscard(); await idle();
// Scap pull-ups set 2
S.day = 'mon'; A.start(); await idle(); goto('warmup', stepIx('warmup', 'wu_primer_upper_a', null, 1));
q('[data-a=gready]').click(); if (S.wo.ld) A.swgo(); await idle();
if (S.wo.gph !== 'run') return 'scap-set2-run ' + g();
for (let t = 0; t < 12; t++) tick(1000);            // 8 x 1 s holds, then past the end
if (state() !== 'HOLD') return 'scap-not-on-hold ' + state();
n = sent.length; q('[data-a=gdone]').click(); await idle();
if (!sent.slice(n).some(x => x.event === 'rest_end')) return 'scap-late-check-no-rest-end ' + JSON.stringify(sent.slice(n));
if (state() === 'HOLD') return 'scap-lcd-stuck-on-hold';
return 'ok';
'''
    run_flow(built_spa, tmp_path, flow)
