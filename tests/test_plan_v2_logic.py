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
  "this.T = { DB, PLAN, planFor, validatePlan, migratePlan, isOldDefaultPlan, setVol, wkTxt, clone, snm };"
].join('\n');
vm.runInContext(fs.readFileSync(D + 'data.js', 'utf8') + fs.readFileSync(D + 'plan.js', 'utf8') + '\n' + STUB, ctx);
const T = ctx.T, P = T.planFor;
let n = 0;
const ok = (c, m) => { n++; if (!c) { console.error('FAIL ' + m); process.exit(1); } };
const ex = (d, day, id) => P(d).days[day].exercises.find(e => e.ex === id);
const setPlan = p => { T.DB.plan = p; };
const base = () => T.clone(T.PLAN);
const mon = i => new Date(Date.UTC(2027, 0, 4 + 7 * i)).toISOString().slice(0, 10);

// --- 4-week cycle removed; weekly plan repeats ---
ok(!T.PLAN.cycle, 'default PLAN has no cycle');
ok(P('2026-12-14').weekNo === 0 && P('2026-12-14').of === 0 && !P('2026-12-14').deload, 'dec14 no cycle');
ok(P('2026-12-20').weekStart === '2026-12-14' && P('2026-12-20').weekNo === 0, 'sunday belongs to monday week');
ok(!P('2027-01-04').deload && P('2027-01-04').weekNo === 0, 'week 4 does not auto-deload');
ok(P('2027-12-31').weekStart === '2027-12-27', 'year boundary monday');
// Legacy saved plan with cycle field loads cleanly and ignores the 4-week cycle
{ const p = base(); p.cycle = { start: '2026-12-14', pattern: ['prog', 'prog', 'prog', 'deload'] };
  ok(!T.validatePlan(p).err && T.validatePlan(p).cyc === 0, 'legacy cycle validates cleanly');
  setPlan(p);
  ok(P('2027-01-04').weekNo === 0 && !P('2027-01-04').deload, 'legacy cycle ignored by planFor');
  setPlan(T.PLAN); }
// --- 7-day rotation with Abs & Core ---
ok(P('2026-12-22').days.mon.session === 'upper_push' && P('2026-12-22').days.mon.exercises.length === 4, 'mon upper_push 4 ex');
ok(P('2026-12-22').days.tue.session === 'lower_a' && P('2026-12-22').days.tue.exercises.length === 3, 'tue lower_a 3 ex');
ok(P('2026-12-22').days.thu.session === 'upper_pull' && P('2026-12-22').days.thu.exercises.length === 4, 'thu upper_pull 4 ex');
ok(P('2026-12-22').days.fri.session === 'lower_b' && P('2026-12-22').days.fri.exercises.length === 3, 'fri lower_b 3 ex');
ok(P('2026-12-22').days.sat.session === 'abs_core' && P('2026-12-22').days.sat.exercises.length === 5, 'sat abs_core 5 ex');
ok(ex('2026-12-22', 'sat', 'side_plank').per_side === true && ex('2026-12-22', 'sat', 'side_plank').reps[0] === 40, 'side_plank 40s per side');
ok(T.snm('abs_core') === 'Abs & Core', 'snm abs_core');
// --- migration: fresh, unmodified old default, and custom-edited plans ---
ok(T.migratePlan({}) === T.PLAN && T.migratePlan(null) === T.PLAN, 'fresh profile gets new PLAN');
{ const oldDef = {
    schema: 2, version: '2026-12-14-w1',
    cycle: { start: '2026-12-14', pattern: ['prog', 'prog', 'prog', 'deload'] },
    days: {
      mon: { session: 'upper_a', type: 'upper', exercises: [{ ex: 'pullup', sets: 3, reps: [6, 8], rest_s: 90, load: 'bw' }, { ex: 'dip_parallel', sets: 3, reps: [8, 10], rest_s: 90, load: 'bw' }, { ex: 'db_incline_press', sets: 3, reps: [8, 10], rest_s: 60, weight_kg: 15 }, { ex: 'db_row_1arm', sets: 3, reps: [10, 10], rest_s: 60, weight_kg: 20, per_side: true }] },
      tue: { session: 'lower_a', type: 'lower', exercises: [{ ex: 'db_goblet_squat', sets: 4, reps: [10, 10], rest_s: 90, weight_kg: 25 }, { ex: 'db_bulgarian_split_squat', sets: 3, reps: [8, 10], rest_s: 90, weight_kg: 10, per_side: true }, { ex: 'db_rdl', sets: 3, reps: [10, 10], rest_s: 90, weight_kg: 20 }, { ex: 'deadbug_hold', sets: 3, reps: [30, 40], rest_s: 60 }] },
      wed: { session: 'cardio_a', type: 'cardio', cardio: { mode: 'zone2_walk', duration_min: 30, speed_kmh: [5, 6], incline_pct: [6, 10] } },
      thu: { session: 'upper_push', type: 'upper', exercises: [{ ex: 'db_bench_flat', sets: 4, reps: [8, 10], rest_s: 90, weight_kg: 20 }, { ex: 'db_ohp_seated', sets: 3, reps: [8, 10], rest_s: 90, weight_kg: 15 }, { ex: 'pushup_deficit', sets: 3, reps: [8, 12], rest_s: 60, load: 'bw' }, { ex: 'db_lateral_raise', sets: 3, reps: [12, 15], rest_s: 60, weight_kg: [5, 10] }] },
      fri: { session: 'upper_pull', type: 'upper', exercises: [{ ex: 'chinup', sets: 4, reps: [5, 7], rest_s: 90, load: 'bw' }, { ex: 'db_row_chest_supported', sets: 3, reps: [10, 12], rest_s: 60, weight_kg: 15 }, { ex: 'body_row', sets: 3, reps: [6, 8], rest_s: 60, load: 'bw' }, { ex: 'db_hammer_curl', sets: 3, reps: [10, 12], rest_s: 60, weight_kg: [10, 15], ss: 'g1' }, { ex: 'hanging_knee_raise', sets: 3, reps: [10, 12], rest_s: 60, ss: 'g1' }] },
      sat: { session: 'lower_b', type: 'lower', exercises: [{ ex: 'db_rdl', sets: 4, reps: [8, 10], rest_s: 90, weight_kg: [20, 25] }, { ex: 'db_reverse_lunge', sets: 3, reps: [10, 10], rest_s: 90, weight_kg: 15, per_side: true }, { ex: 'hip_thrust_bench', sets: 3, reps: [12, 12], rest_s: 90, weight_kg: [20, 25] }, { ex: 'plank', sets: 3, reps: [40, 40], rest_s: 60 }] },
      sun: { session: 'cardio_b', type: 'cardio', cardio: { mode: 'intervals', duration_min: 30, speed_kmh: [8, 8], incline_pct: [1, 1] } }
    }
  };
  ok(T.isOldDefaultPlan(oldDef) && T.migratePlan(oldDef) === T.PLAN, 'unmodified old default migrates to new 7-day PLAN');
  const editedWt = T.clone(oldDef); editedWt.days.tue.exercises[0].weight_kg = 30;
  ok(!T.isOldDefaultPlan(editedWt) && T.migratePlan(editedWt) === editedWt, 'weight edit preserved');
  const withLbl = T.clone(oldDef); withLbl.labels = { upper_a: 'My Upper' };
  ok(!T.isOldDefaultPlan(withLbl) && T.migratePlan(withLbl) === withLbl, 'custom labels preserved');
  const withWo = T.clone(oldDef); withWo.workouts = [{ id: 'custom1', name: 'Arms', exercises: [] }];
  ok(!T.isOldDefaultPlan(withWo) && T.migratePlan(withWo) === withWo, 'custom workouts preserved');
}
// R-N1 (Hale PR #5): a plan PUT straight to /api/plan with huge set counts is clamped to the import max (10)
{ const p = base(); p.days.mon.exercises[0].sets = 1e9; setPlan(p); ok(ex('2026-12-14', 'mon', 'db_bench_flat').sets === 10, 'whole-day sets 1e9 -> 10');
  p.weeks = [{ start: '2026-12-14', ops: [{ op: 'set', day: 'tue', ex: 'db_goblet_squat', sets: 5e7 }] }]; setPlan(T.clone(p));
  ok(ex('2026-12-14', 'tue', 'db_goblet_squat').sets === 10, 'set op 5e7 -> 10'); }
// R-N2: session label falls back to the raw name; prototype names are not looked up
ok(T.snm('upper_a') === 'Upper A' && T.snm('my_custom') === 'my_custom' && T.snm('constructor') === 'constructor' && T.snm(undefined) === '', 'snm fallback');
ok(P('2026-12-15').diff.mon.length === 0, 'normal week = same as base');
// --- weeks[] entries ---
{ const p = base(); p.weeks = [
    { start: '2027-01-04', label: 'Hotel week deluxe!', deload: false, days: { wed: { session: 'cardio_a', type: 'cardio', cardio: { mode: 'easy_walk', duration_min: 30, speed_kmh: [5, 6], incline_pct: [0, 2] } } },
      ops: [{ op: 'set', day: 'thu', ex: 'pullup', sets: 2 },
            { op: 'replace', day: 'sat', ex: 'hanging_knee_raise', with: { ex: 'deadbug_hold', sets: 3, reps: [30, 40], rest_s: 60 } },
            { op: 'add', day: 'fri', item: { ex: 'plank', sets: 2, reps: [40, 40], rest_s: 60 }, at: 'end' },
            { op: 'add', day: 'thu', item: { ex: 'chinup', sets: 2, reps: [5, 7], rest_s: 90 }, at: 'after:pullup' },
            { op: 'remove', day: 'tue', ex: 'db_rdl' },
            { op: 'cardio', day: 'sun', duration_min: 20 },
            { op: 'set', day: 'mon', ex: 'nope', sets: 2 }] },
    { start: '2027-01-18', span: 2, deload: true },
    { start: '2027-03-08', label: 'Block 2' },
    { start: '2027-05-03', ops: [{ op: 'set', day: 'thu', ex: 'pullup', sets: 5 }] },
    { start: '2027-05-03', ops: [{ op: 'set', day: 'thu', ex: 'pullup', sets: 4 }] }];
  setPlan(p);
  const w = P('2027-01-06');
  ok(!w.deload && w.weekNo === 0 && T.wkTxt(w) === 'Hotel week del', 'deload:false overrides; label <=14 ' + T.wkTxt(w));
  ok(ex('2027-01-06', 'thu', 'pullup').sets === 2, 'op set');
  ok(w.days.thu.exercises[1].ex === 'chinup', 'op add after:');
  const sat = w.days.sat.exercises; ok(sat[0].ex === 'deadbug_hold', 'op replace keeps position');
  ok(w.days.fri.exercises[w.days.fri.exercises.length - 1].ex === 'plank', 'op add end');
  ok(!w.days.tue.exercises.some(e => e.ex === 'db_rdl'), 'op remove');
  ok(w.days.sun.cardio.duration_min === 20 && w.days.sun.cardio.mode === 'intervals', 'op cardio patch');
  ok(JSON.stringify(w.days.wed.cardio.incline_pct) === '[0,2]', 'whole-day replacement');
  ok(w.warn === 1, 'unmatched op skipped + counted ' + w.warn);
  ok(w.diff.sat.some(d => d.t === 'Hanging knee raise → Dead bug / hollow hold') && w.diff.tue.some(d => /removed/.test(d.t)), 'diff texts ' + JSON.stringify(w.diff.sat));
  ok(P('2027-01-12').weekNo === 0 && !P('2027-01-12').diff.thu.length, 'entry does not leak into next week');
  ok(P('2027-01-18').deload && P('2027-01-25').deload && !P('2027-02-08').deload, 'span 2 explicit deload');
  ok(ex('2027-05-04', 'thu', 'pullup').sets === 4, 'duplicate start: last wins');
  const v = T.validatePlan(p); ok(!v.err && v.warn === 2 && v.n === 5 && v.cyc === 0, 'soft errors counted ' + JSON.stringify(v));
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
  ok(Array.isArray(P('2026-12-15').days.tue.exercises) && P('2026-12-15').days.tue.exercises.length === 3, 'non-object base day -> built-in'); }
setPlan(base());
// --- ab roller milestones removed (hardware item 5): no ladder, no slot swap ---
ok(['abState', 'abPass', 'dis'].every(k => T[k] === undefined), 'ladder helpers removed');
ok(T.PLAN.milestones === undefined, 'built-in plan has no milestones block');
T.DB.logs.push({ t: 'milestone', id: 'ab_roller-20261215-L0', date: '2026-12-15', ts: '2026-12-15T17:00:00+10:00', ex: 'ab_roller', level: 0, src: 'start' });
T.DB.logs.push({ t: 'milestone', id: 'ab_roller-20261216-L1', date: '2026-12-16', ts: '2026-12-16T17:00:00+10:00', ex: 'ab_roller', level: 1, from: 0, src: 'pass' });
{ const p = base(); p.milestones = { ab_roller: { v: 1, slots: { tue: 'deadbug_hold', sat: 'plank' }, levels: [{ n: 0, items: [{ ex: 'kneeling_walkout', sets: 3, reps: [6, 6] }] }] } }; setPlan(p);
  for (const ds of ['2026-12-15', '2027-01-05']) {
    const tue = P(ds).days.tue.exercises, sat = P(ds).days.sat.exercises;
    ok(tue[tue.length - 1].ex === 'db_rdl' && !tue.some(e => e.lad || e.ex === 'kneeling_walkout'), 'Tue keeps its exercises ' + ds);
    ok(sat[sat.length - 1].ex === 'plank' && !sat.some(e => e.lad || e.ex === 'kneeling_walkout'), 'Sat keeps the plank ' + ds);
  }
  ok(T.validatePlan(p).err === undefined, 'plan with a milestones block still validates');
  setPlan(base()); }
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
ok(V({ cycle: { start: '2026-12-14', pattern: ['prog', 'prog', 'prog', 'deload'] } }) === '', 'legacy cycle accepted');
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
