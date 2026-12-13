"""Slice 5 plan-v2 pure logic (planFor, deload, weeks[] ops, ladder pass rule, L/R volume, validation).

Runs data.js + plan.js from the SPA source in a Node vm with tiny stubs for the app1 helpers they call.
Cases follow Sage's phase2/plan-v2.md §E.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "workout" / "web" / "src"

NODE = r"""
const vm = require('vm'), fs = require('fs'), D = process.argv[1] + '/';
const ctx = { window: {}, console };
vm.createContext(ctx);
const STUB = [
  "const DB = { plan: PLAN, logs: [] };",
  "const clamp = (v, a, b) => Math.max(a, Math.min(b, v));",
  "const CM = { zone2_walk: 'Zone 2 walk', intervals: 'Intervals', easy_walk: 'Easy walk' };",
  "const kind = t => { const m = new Map(); DB.logs.forEach(l => { if (l.t === t) m.set(l.id, l) }); return [...m.values()].filter(x => !x.deleted && x.date).sort((a, b) => a.date < b.date ? -1 : 1) };",
  "const sess = () => kind('session').filter(s => s.ex);",
  "this.T = { DB, PLAN, planFor, validatePlan, abState, abPass, setVol, wkTxt, dis, clone, snm };"
].join('\n');
vm.runInContext(fs.readFileSync(D + 'data.js', 'utf8') + fs.readFileSync(D + 'plan.js', 'utf8') + '\n' + STUB, ctx);
const T = ctx.T, P = T.planFor;
let n = 0;
const ok = (c, m) => { n++; if (!c) { console.error('FAIL ' + m); process.exit(1); } };
const ex = (d, day, id) => P(d).days[day].exercises.find(e => e.ex === id);
const setPlan = p => { T.DB.plan = p; };
const base = () => T.clone(T.PLAN);
const mon = i => new Date(Date.UTC(2027, 0, 4 + 7 * i)).toISOString().slice(0, 10);

// --- cycle ---
ok(T.wkTxt(P('2026-12-14')) === 'Week 1 of 4 · Build', 'dec14 build1 ' + T.wkTxt(P('2026-12-14')));
ok(P('2026-12-20').weekStart === '2026-12-14' && P('2026-12-20').weekNo === 1, 'sunday belongs to monday week');
ok(P('2026-12-28').weekNo === 3 && !P('2026-12-28').deload, 'week 3 build');
ok(P('2027-01-04').deload && P('2027-01-04').weekNo === 4 && T.wkTxt(P('2027-01-04')) === 'Week 4 of 4 · Deload', 'first deload 4 Jan 2027');
ok(P('2027-01-10').deload && !P('2027-01-11').deload && P('2027-01-11').weekNo === 1, 'deload then week 1');
ok(P('2027-02-01').deload && P('2027-03-01').deload, 'deload repeats');
ok(P('2026-12-13').weekNo === 0 && !P('2026-12-13').deload, 'before cycle.start: base plan, no chip');
ok(P('2027-12-31').weekStart === '2027-12-27', 'year boundary monday');
// --- deload transform ---
const dl = '2027-01-05';
ok(ex(dl, 'mon', 'pullup').sets === 2 && ex(dl, 'tue', 'db_goblet_squat').sets === 2 && ex(dl, 'thu', 'db_bench_flat').sets === 2, 'ceil(0.5x): 3->2, 4->2');
ok(JSON.stringify(ex(dl, 'mon', 'pullup').reps) === '[6,8]' && ex(dl, 'mon', 'db_incline_press').weight_kg === 15, 'reps/weights unchanged');
ok(ex(dl, 'mon', 'pullup').rir === '2-3', 'rir cue');
ok(P(dl).days.sun.cardio.mode === 'easy_walk' && P(dl).days.sun.cardio.duration_min === 30 && P(dl).days.wed.cardio.mode === 'easy_walk', 'cardio -> easy walk, same duration');
ok(P(dl).diff.mon.some(d => d.ex === 'pullup' && /3 → 2 sets/.test(d.t)), 'deload counts as changed');
{ const p = base(); p.days.mon.exercises[0].sets = 1; setPlan(p); ok(ex(dl, 'mon', 'pullup').sets === 1, 'min 1 set'); }
// R-N1 (Hale PR #5): a plan PUT straight to /api/plan with huge set counts is clamped to the import max (10)
{ const p = base(); p.days.mon.exercises[0].sets = 1e9; setPlan(p); ok(ex('2026-12-14', 'mon', 'pullup').sets === 10, 'whole-day sets 1e9 -> 10 got ' + ex('2026-12-14', 'mon', 'pullup').sets);
  p.weeks = [{ start: '2026-12-14', ops: [{ op: 'set', day: 'tue', ex: 'db_goblet_squat', sets: 5e7 }] }]; setPlan(T.clone(p));
  ok(ex('2026-12-14', 'tue', 'db_goblet_squat').sets === 10, 'set op 5e7 -> 10'); }
// R-N2: session label falls back to the raw name; prototype names are not looked up
ok(T.snm('upper_a') === 'Upper A' && T.snm('my_custom') === 'my_custom' && T.snm('constructor') === 'constructor' && T.snm(undefined) === '', 'snm fallback');
ok(P('2026-12-15').diff.mon.length === 0, 'build week = same as base');
// --- weeks[] entries ---
{ const p = base(); p.weeks = [
    { start: '2027-01-04', label: 'Hotel week deluxe!', deload: false, days: { wed: { session: 'cardio_a', type: 'cardio', cardio: { mode: 'easy_walk', duration_min: 30, speed_kmh: [5, 6], incline_pct: [0, 2] } } },
      ops: [{ op: 'set', day: 'mon', ex: 'pullup', sets: 2 },
            { op: 'replace', day: 'fri', ex: 'hanging_knee_raise', with: { ex: 'deadbug_hold', sets: 3, reps: [30, 40], rest_s: 60 } },
            { op: 'add', day: 'sat', item: { ex: 'plank', sets: 2, reps: [40, 40], rest_s: 60 }, at: 'end' },
            { op: 'add', day: 'mon', item: { ex: 'chinup', sets: 2, reps: [5, 7], rest_s: 90 }, at: 'after:pullup' },
            { op: 'remove', day: 'tue', ex: 'deadbug_hold' },
            { op: 'cardio', day: 'sun', duration_min: 20 },
            { op: 'set', day: 'thu', ex: 'nope', sets: 2 }] },
    { start: '2027-01-18', span: 2, deload: true },
    { start: '2027-03-08', new_block: true, label: 'Block 2' },
    { start: '2027-05-03', ops: [{ op: 'set', day: 'mon', ex: 'pullup', sets: 5 }] },
    { start: '2027-05-03', ops: [{ op: 'set', day: 'mon', ex: 'pullup', sets: 4 }] }];
  setPlan(p);
  const w = P('2027-01-06');
  ok(!w.deload && w.weekNo === 4 && T.wkTxt(w) === 'Week 4 of 4 · Hotel week del', 'deload:false overrides; label <=14 ' + T.wkTxt(w));
  ok(ex('2027-01-06', 'mon', 'pullup').sets === 2, 'op set');
  ok(w.days.mon.exercises[1].ex === 'chinup', 'op add after:');
  const fri = w.days.fri.exercises; ok(fri[4].ex === 'deadbug_hold' && fri[4].ss === 'g1', 'op replace keeps position + superset tag');
  ok(w.days.sat.exercises[w.days.sat.exercises.length - 1].ex === 'plank' && w.days.sat.exercises.filter(e => e.ex === 'plank').length === 2, 'op add end');
  ok(!w.days.tue.exercises.some(e => e.ex === 'deadbug_hold'), 'op remove');
  ok(w.days.sun.cardio.duration_min === 20 && w.days.sun.cardio.mode === 'intervals', 'op cardio patch');
  ok(JSON.stringify(w.days.wed.cardio.incline_pct) === '[0,2]', 'whole-day replacement');
  ok(w.warn === 1, 'unmatched op skipped + counted ' + w.warn);
  ok(w.diff.fri.some(d => d.t === 'Hanging knee raise → Dead bug / hollow hold') && w.diff.tue.some(d => /removed/.test(d.t)), 'diff texts ' + JSON.stringify(w.diff.fri));
  ok(P('2027-01-12').weekNo === 1 && !P('2027-01-12').diff.mon.length, 'entry does not leak into next week');
  ok(P('2027-01-18').deload && P('2027-01-25').deload && !P('2027-02-08').deload, 'span 2 explicit deload');
  ok(P('2027-03-08').weekNo === 1 && T.wkTxt(P('2027-03-08')) === 'Week 1 of 4 · Block 2' && P('2027-03-29').deload, 'new_block re-anchors');
  ok(ex('2027-05-04', 'mon', 'pullup').sets === 4, 'duplicate start: last wins');
  const v = T.validatePlan(p); ok(!v.err && v.warn === 2 && v.n === 5 && v.cyc === 4, 'soft errors counted ' + JSON.stringify(v));
}
setPlan(base());
// --- M1 (Hale PR #5): malformed weeks[] entries never reach the renderer ---
const CATX = { mystery_lift: 0, ghost: 0 };
const m1 = [
  ['cardio op scalar speed', { ops: [{ op: 'cardio', day: 'wed', speed_kmh: 5 }] }],
  ['cardio op incline null', { ops: [{ op: 'cardio', day: 'wed', incline_pct: null }] }],
  ['whole-day cardio no speed/incline', { days: { wed: { session: 'cardio_a', type: 'cardio', cardio: { mode: 'zone2_walk' } } } }],
  ['whole-day unknown ex', { days: { mon: { session: 'upper_a', type: 'upper', exercises: [{ ex: 'mystery_lift', sets: 3, reps: [8, 8] }, { ex: 'pullup', sets: 3, reps: [6, 8], rest_s: 90 }] } } }],
  ['whole-day cardio null fields', { days: { sun: { session: 'cardio_b', type: 'cardio', cardio: { mode: 'intervals', speed_kmh: null, incline_pct: 'x', duration_min: -1 } } } }],
  ['whole-day exercises not a list / junk items', { days: { tue: { session: 'lower_a', exercises: 'nope' }, fri: { session: 'upper_pull', exercises: [null, 5, { sets: 2 }] } } }],
  ['scalar reps via set op', { ops: [{ op: 'set', day: 'mon', ex: 'pullup', reps: 7 }] }],
  ['day override not an object', { days: { mon: 'rest', tue: ['x'] } }]];
for (const [name, w] of m1) {
  const p = base(); p.weeks = [Object.assign({ start: '2026-12-14' }, w)]; setPlan(p);
  for (const d of ['2026-12-14', '2026-12-16', '2026-12-20', '2027-01-06']) {
    const r = P(d);
    for (const k of ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']) {
      const day = r.days[k]; ok(day && typeof day === 'object', name + ' day ' + k);
      if (day.cardio !== undefined) { const c = day.cardio; ok(Array.isArray(c.speed_kmh) && Array.isArray(c.incline_pct) && typeof c.duration_min === 'number', name + ' cardio shape ' + k + ' ' + JSON.stringify(c)); }
      if (day.exercises !== undefined) { ok(Array.isArray(day.exercises), name + ' exercises list ' + k);
        day.exercises.forEach(e => ok(e && typeof e.ex === 'string' && !CATX[e.ex] && Array.isArray(e.reps) && e.reps.length === 2 && Number.isInteger(e.sets), name + ' item ' + JSON.stringify(e))); }
    }
  }
}
const VW = w => { const p = base(); p.weeks = [Object.assign({ start: '2026-12-14' }, w)]; return T.validatePlan(p); };
{ const p = base(); p.weeks = [{ start: '2026-12-14', ops: [{ op: 'cardio', day: 'wed', speed_kmh: 5 }] }]; setPlan(p);
  ok(JSON.stringify(P('2026-12-16').days.wed.cardio.speed_kmh) === '[5,5]', 'scalar speed -> [5,5] ' + JSON.stringify(P('2026-12-16').days.wed.cardio));
  ok(JSON.stringify(P('2026-12-16').days.wed.cardio.incline_pct) === '[6,10]', 'incline kept');
  const v = VW(p.weeks[0]); ok(!v.err && v.warn === 0, 'scalar speed is usable, not counted ' + JSON.stringify(v)); }
{ const p = base(); p.weeks = [{ start: '2026-12-14', ops: [{ op: 'cardio', day: 'wed', incline_pct: null }] }]; setPlan(p);
  ok(JSON.stringify(P('2026-12-16').days.wed.cardio.incline_pct) === '[6,10]', 'null incline -> base');
  const v = VW(p.weeks[0]); ok(!v.err && v.warn === 1, 'null incline soft-counted ' + JSON.stringify(v)); }
{ const w = { days: { mon: { session: 'upper_a', type: 'upper', exercises: [{ ex: 'mystery_lift', sets: 3, reps: [8, 8] }, { ex: 'pullup', sets: 3, reps: [6, 8], rest_s: 90 }] } } };
  const p = base(); p.weeks = [Object.assign({ start: '2026-12-14' }, w)]; setPlan(p);
  ok(P('2026-12-14').days.mon.exercises.map(e => e.ex).join() === 'pullup', 'unknown id dropped, known kept');
  const v = VW(w); ok(!v.err && v.warn === 1, 'unknown id in whole-day override is soft, counted ' + JSON.stringify(v)); }
{ const w = { days: { wed: { session: 'cardio_a', type: 'cardio', cardio: { mode: 'zone2_walk' } } } };
  const p = base(); p.weeks = [Object.assign({ start: '2026-12-14' }, w)]; setPlan(p);
  const c = P('2026-12-16').days.wed.cardio; ok(JSON.stringify(c.speed_kmh) === '[5,6]' && JSON.stringify(c.incline_pct) === '[6,10]' && c.duration_min === 30, 'missing speed/incline -> base ' + JSON.stringify(c));
  const v = VW(w); ok(!v.err && v.warn === 1, 'missing cardio fields soft-counted ' + JSON.stringify(v)); }
// a malformed base day already on the device
{ const p = base(); p.days.wed.cardio.speed_kmh = 5; p.days.mon.exercises.push({ ex: 'ghost', sets: 3 }); p.days.tue = 'x'; setPlan(p);
  ok(JSON.stringify(P('2026-12-16').days.wed.cardio.speed_kmh) === '[5,5]', 'base scalar speed normalised');
  ok(!P('2026-12-14').days.mon.exercises.some(e => e.ex === 'ghost'), 'base unknown id dropped');
  ok(Array.isArray(P('2026-12-15').days.tue.exercises) && P('2026-12-15').days.tue.exercises.length === 4, 'non-object base day -> built-in'); }
setPlan(base());
// --- ab roller ladder ---
ok(T.dis('ab_roller') && !P('2026-12-15').days.tue.exercises.some(e => e.lad), 'not started: Tue/Sat unchanged, ab roller disabled');
ok(T.abState().started === false, 'not started state');
T.DB.logs.push({ t: 'milestone', id: 'ab_roller-20261215-L0', date: '2026-12-15', ts: '2026-12-15T17:00:00+10:00', ex: 'ab_roller', level: 0, src: 'start' });
{ const tue = P('2026-12-15').days.tue.exercises, sat = P('2026-12-15').days.sat.exercises;
  ok(!tue.some(e => e.ex === 'deadbug_hold') && tue.slice(-2).map(e => e.ex).join() === 'plank,kneeling_walkout' && tue.slice(-2).every(e => e.rest_s === 75 && e.lad && e.level === 0), 'L0 injected on Tue');
  ok(sat.filter(e => e.ex === 'plank').length === 1 && sat[sat.length - 1].ex === 'kneeling_walkout', 'Sat replaces plank with L0 items');
  ok(!P('2026-12-15').diff.tue.length && !P('2026-12-15').diff.sat.length, 'ladder rows not tagged Changed');
  ok(P(dl).days.tue.exercises.find(e => e.ex === 'kneeling_walkout').sets === 2, 'deload applies to ladder too'); }
T.DB.logs.push({ t: 'milestone', id: 'ab_roller-20261216-L1', date: '2026-12-16', ts: '2026-12-16T17:00:00+10:00', ex: 'ab_roller', level: 1, from: 0, src: 'pass' });
ok(!T.dis('ab_roller') && ex('2026-12-15', 'tue', 'ab_roller').var === 'k_partial_wall', 'current level = latest line');
const ls = (id, date, sets, extra) => Object.assign({ t: 'session', id, date, session: 'lower_a', ex: [{ ex: 'ab_roller', sets }] }, extra || {});
const good = () => [1, 2, 3].map(() => ({ reps: 8, completed: true, level: 1, clean: true }));
T.DB.logs.push(ls('s1', '2026-12-19', good()));
ok(T.abState().k === 1 && !T.abState().passed && T.abPass() === '', '1 of 2');
T.DB.logs.push({ t: 'session', id: 's2', date: '2026-12-21', session: 'upper_a', ex: [{ ex: 'pullup', sets: [{ reps: 6 }] }] });
ok(T.abState().k === 1, 'skipped (non-ladder) session neither passes nor resets');
const broke = good(); broke[2].clean = false;
T.DB.logs.push(ls('s3', '2026-12-22', broke));
ok(T.abState().k === 0, 'clean:false set fails the session and resets the streak');
T.DB.logs.push(ls('s4', '2026-12-26', good()));
T.DB.logs.push(ls('s5', '2027-01-05', [{ reps: 3, level: 1 }], { deload: true }));
ok(T.abState().k === 1, 'deload session ignored (pauses streak)');
T.DB.logs.push(ls('s6', '2027-01-12', good()));
ok(T.abState().passed && T.abPass() === 'Level passed · move up to L2', 'passes across a deload week');
ok(T.abState(ls('s7', '2027-01-13', [{ reps: 8, level: 1 }])).k === 0, 'extra (Result) session considered');
T.DB.logs.push({ t: 'milestone', id: 'ab_roller-20270113-L5', date: '2027-01-13', ts: 'x', ex: 'ab_roller', level: 5, from: 1, src: 'manual' });
T.DB.logs.push(ls('s8', '2027-01-14', [1, 2, 3].map(() => ({ reps: 5, level: 5 }))), ls('s9', '2027-01-16', [1, 2, 3].map(() => ({ reps: 5, level: 5 }))));
ok(T.abState().goal && T.abPass() === 'Goal reached', 'L5 passed = goal reached');
T.DB.logs.push({ t: 'milestone', id: 'ab_roller-20270113-L5', date: '2027-01-13', ex: 'ab_roller', level: 5, deleted: true });
ok(T.abState().n === 1, 'tombstone undoes a milestone line');
// --- L/R volume (§B) ---
ok(T.setVol('db_bulgarian_split_squat', { reps: 9, reps_l: 10, reps_r: 9, weight_kg: 10 }) === 380, 'split squat (10+9)x10x2');
ok(T.setVol('db_row_1arm', { reps: 9, reps_l: 10, reps_r: 9, weight_kg: 20 }) === 380, 'one-arm row (10+9)x20x1');
ok(T.setVol('db_bulgarian_split_squat', { reps: 10, weight_kg: 10 }) === 400, 'legacy per-side 2 x reps');
ok(T.setVol('db_goblet_squat', { reps: 10, weight_kg: 25 }) === 250, 'goblet unchanged x1');
ok(T.setVol('db_reverse_lunge', { reps: 0, reps_l: 0, reps_r: 8, weight_kg: 15 }) === 240, 'failed side 0 allowed');
ok(T.setVol('plank', { duration_sec: 40 }) === 0 && T.setVol('pullup', { reps: 8 }) === 0, 'holds and BW add 0');
ok(T.setVol('db_rdl', { reps: 'x', weight_kg: null }) === 0 && T.setVol('nope', {}) === 0 && T.setVol('db_rdl', null) === 0, 'no NaN');
// --- validation (§C4 hard errors) ---
const V = patch => T.validatePlan(Object.assign(base(), patch)).err || '';
ok(V({}) === '', 'built-in plan valid');
ok(V({ schema: 3 }) === 'Plan version not supported.', 'schema');
ok(V({ cycle: { start: '2026-12-15', pattern: ['prog', 'deload'] } }) === 'Cycle start must be a Monday date.', 'cycle start');
ok(V({ cycle: { start: '2026-12-14', pattern: ['deload', 'deload'] } }) === "Cycle pattern isn't valid." && V({ cycle: { start: '2026-12-14', pattern: ['prog'] } }) === "Cycle pattern isn't valid.", 'pattern');
ok(V({ weeks: {} }) === 'Weeks must be a list.', 'weeks list');
ok(V({ weeks: Array.from({ length: 26 }, (_, i) => ({ start: mon(i) })) }) === '', '26 entries ok');
ok(V({ weeks: Array.from({ length: 27 }, (_, i) => ({ start: mon(i) })) }) === 'Too many week overrides (max 26).', '27 rejected');
ok(V({ weeks: [{ start: '2027-01-05' }] }) === 'Override 1: start must be a Monday date.', 'entry start');
ok(V({ weeks: [{ start: '2027-02-29' }] }) === 'Override 1: start must be a Monday date.', 'impossible date');
ok(V({ weeks: [{ start: '2027-01-04', span: 13 }] }) === "Override 2027-01-04: span can't be more than 12 weeks.", 'span');
ok(V({ weeks: [{ start: '2027-01-04', ops: Array.from({ length: 41 }, () => ({ op: 'remove', day: 'mon', ex: 'pullup' })) }] }) === 'Override 2027-01-04: too many changes (max 40).', 'ops cap');
ok(V({ weeks: [{ start: '2027-01-04', ops: [{ op: 'swap', day: 'mon' }] }] }) === "Override 2027-01-04: unknown change 'swap'.", 'unknown op');
ok(V({ weeks: [{ start: '2027-01-04', ops: [{ op: 'set', day: 'mon', ex: 'pullup', sets: 11 }] }] }) === 'Override 2027-01-04, Mon: Pull-up has an invalid sets.', 'sets range');
ok(V({ weeks: [{ start: '2027-01-04', ops: [{ op: 'set', day: 'mon', ex: 'pullup', reps: [9, 8] }] }] }) === 'Override 2027-01-04, Mon: Pull-up has an invalid reps.', 'reps lo<=hi');
ok(V({ weeks: [{ start: '2027-01-04', ops: [{ op: 'add', day: 'tue', item: { ex: 'db_rdl', weight_kg: 120 } }] }] }) === 'Override 2027-01-04, Tue: DB Romanian deadlift has an invalid weight.', 'weight range');
ok(V({ weeks: [{ start: '2027-01-04', ops: [{ op: 'replace', day: 'fri', ex: 'chinup', with: { ex: 'pullup', rest_s: 601 } }] }] }) === 'Override 2027-01-04, Fri: Pull-up has an invalid rest.', 'rest range');
ok(V({ weeks: [{ start: '2027-01-04', days: { funday: {} } }] }) === "Override 2027-01-04: unknown day 'funday'.", 'unknown day');
console.log('PLAN_V2_LOGIC_OK ' + n);
"""


def test_plan_v2_pure_logic():
    res = subprocess.run(["node", "-e", NODE, str(SRC)], capture_output=True, text=True, timeout=30)
    assert res.returncode == 0, res.stdout + res.stderr
    assert "PLAN_V2_LOGIC_OK" in res.stdout
