"""Regression test for the Get READY screen bug (Cody, 20 Dec 2026): PR #19 styled the My workouts "Weight range" toggle
with a bare `.sw` rule, but `.sw` is also the body of the Switch / Get READY (lead-in) screens (`<div class="nx sw">`).
The toggle's 46 px width and cyan background then squeezed every Get READY and Switch screen into a cyan vertical bar.

Checks, at 360x800 in headless Chrome, the layout geometry of every screen that uses `.nx.sw`:
  - warm-up Get READY: arm circles (timed), WGS Right (per-side per-rep hold), scapular pull-up primer (per-rep hold)
  - cool-down Get READY: dead hang (timed), kneeling hip flexor Right (per-side timed)
  - main-set hold Get READY (Dead bug / hollow hold), main-set Switch (one-arm row), cool-down stretch Switch
and that the My workouts toggle still renders as a small 46x28 pill."""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from test_stretch_timings_e2e import built_spa, run_flow  # noqa: E402,F401  (built_spa is the module-scoped build fixture)

FLOW = r'''
const R = el => { const b = el.getBoundingClientRect(); return { x: b.x, y: b.y, w: b.width, h: b.height, r: b.right, b: b.bottom }; };
const bad = [];
const check = async (name) => {
  await wait(150);
  const nx = q('.nx.sw'); if (S.screen !== 'switch' || !nx) return name + ':not-on-switch-screen ' + g();
  const vw = innerWidth, cs = getComputedStyle(nx), n = R(nx);
  // the body fills the screen width (the bug made it the toggle's 46 px)
  if (n.w < vw - 1) bad.push(name + ':body-width-' + Math.round(n.w) + '-of-' + vw);
  // and has no toggle pill background
  if (cs.backgroundImage !== 'none') bad.push(name + ':body-background-' + cs.backgroundImage.slice(0, 40));
  // heading "Get READY" / "Switch to LEFT" on one line, across the screen
  const h1 = nx.querySelector('h1'), hr = R(h1);
  if (hr.w < vw * 0.6) bad.push(name + ':heading-width-' + Math.round(hr.w));
  if (hr.h > 50) bad.push(name + ':heading-wrapped-' + Math.round(hr.h));
  // exercise card: wide, laid out as a row (icon beside the name)
  const card = nx.querySelector('.nextcard'), cr = R(card);
  if (cr.w < vw * 0.6) bad.push(name + ':card-width-' + Math.round(cr.w));
  const h2 = card.querySelector('h2'), h2r = R(h2), sub = card.querySelector('.sm'), sr = R(sub);
  if (sr.h > 40) bad.push(name + ':sub-stacked-' + Math.round(sr.h));
  if (h2r.h > 60) bad.push(name + ':name-stacked-' + Math.round(h2r.h));
  // countdown ring below the card, centred
  const ring = nx.querySelector('.swring .ring'), rr = R(ring);
  if (rr.y < cr.b - 1) bad.push(name + ':ring-overlaps-card');
  if (Math.abs((rr.x + rr.r) / 2 - vw / 2) > 2) bad.push(name + ':ring-off-centre');
  // nothing inside the body sticks out past the screen edge
  for (const el of nx.querySelectorAll('h1,.nextcard,.nextcard *,.swring,.mut')) { const b = R(el); if (b.w && (b.r > vw + 1 || b.x < -1)) { bad.push(name + ':overflow-' + (el.className || el.tagName)); break; } }
  // the orange Go now button is at the bottom
  const go = q('[data-a=swgo]'); if (!go || R(go).b < innerHeight - 120) bad.push(name + ':go-now-missing');
  await shot(name);
  return '';
};
const seen = [];
const lead = async (name) => { const e = await check(name); if (e) return e; seen.push(name + (S.wo.ld ? '' : ':no-lead')); return ''; };
// warm-up
S.day = 'mon'; A.start(); await idle();
goto('warmup', 0); A.gready(S.wo.gi + ''); await idle(); { const e = await lead('wu-arm-circles'); if (e) return e; }
A.mdiscard(); await idle();
S.day = 'mon'; A.start(); await idle();
goto('warmup', stepIx('warmup', 'wu_wgs', 'R')); A.gready(S.wo.gi + ''); await idle(); { const e = await lead('wu-wgs-right'); if (e) return e; }
A.mdiscard(); await idle();
S.day = 'mon'; A.start(); await idle();
goto('warmup', stepIx('warmup', 'wu_primer_upper_a', null, 0)); A.gready(S.wo.gi + ''); await idle(); { const e = await lead('wu-primer'); if (e) return e; }
// cool-down
A.mdiscard(); await idle();
S.day = 'mon'; A.start(); await idle();
goto('cooldown', 0); A.gready('0'); await idle(); { const e = await lead('cd-dead-hang'); if (e) return e; }
A.mdiscard(); await idle();
S.day = 'mon'; A.start(); await idle();
goto('cooldown', stepIx('cooldown', 'cd_hip_flexor', 'R')); A.gready(S.wo.gi + ''); await idle(); { const e = await lead('cd-hip-flexor-right'); if (e) return e; }
// cool-down stretch switch: let the lead-in and the Right hold run out
clock = S.wo.swEnd; T.tick(); await idle(); if (S.wo.gEnd) { clock = S.wo.gEnd; T.tick(); } await idle();
if (S.screen !== 'switch' || S.wo.ld) return 'cd-switch-not-reached ' + g();
{ const e = await check('cd-hip-flexor-switch'); if (e) return e; }
// main-set Switch (one-arm DB row)
A.mdiscard(); await idle();
S.day = 'mon'; A.start(); await idle();
S.wo.si = S.wo.steps.findIndex(s => S.wo.exs[s.e].ex === 'db_row_1arm'); S.wo.sph = null; S.screen = 'active'; T.render(); A.done(); await idle();
if (S.screen !== 'switch' || S.wo.ld) return 'main-switch-not-reached ' + g();
{ const e = await check('main-switch'); if (e) return e; }
// main-set hold Get READY (first day with a hold exercise)
A.mdiscard(); await idle();
let found = false;
for (const day of ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']) { S.day = day; A.start(); await idle();
  const k = S.wo.steps.findIndex(s => CAT[S.wo.exs[s.e].ex][1] === 'hold');
  if (k >= 0) { S.wo.si = k; S.wo.sph = null; S.screen = 'active'; T.render(); A.hold(); await idle(); found = true; break; }
  A.mdiscard(); await idle(); }
if (!found) return 'no-main-hold';
{ const e = await lead('main-hold'); if (e) return e; }
A.mdiscard(); await idle();
// My workouts: the Weight range toggle keeps its 46x28 pill look
A.tab('workouts'); await wait(60);
q('.wr[data-v=upper_pull]').click(); await wait(60);
q('.xr[data-i="3"] .xb2').click(); await wait(60);
const tg = q('.rngtog span'); if (!tg) return 'toggle-missing ' + S.modal;
const tr = R(tg); if (Math.abs(tr.w - 46) > 1 || Math.abs(tr.h - 28) > 1) bad.push('toggle-size-' + Math.round(tr.w) + 'x' + Math.round(tr.h));
if (!tg.classList.contains('mwtog')) bad.push('toggle-class-' + tg.className);
await shot('mw-weight-range-toggle');
if (seen.some(s => s.endsWith(':no-lead'))) return 'lead-missing ' + seen.join(' ');
if (seen.length !== 6) return 'lead-count ' + seen.join(' ');
return bad.length ? 'layout ' + bad.join(' ') : 'ok';
'''


def test_get_ready_and_switch_screens_keep_full_width_layout(built_spa: Path, tmp_path: Path):
    """Every Get READY (lead-in) and Switch screen lays out across the full 360 px width: no 46 px cyan toggle bar, heading on
    one line, exercise card as a wide row; the My workouts Weight range toggle is still a 46x28 pill."""
    run_flow(built_spa, tmp_path, FLOW)
