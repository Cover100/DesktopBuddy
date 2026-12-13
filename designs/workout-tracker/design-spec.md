# Desktop Buddy Workout Tracker: UI/UX design spec (Slice 0)

Owner: Wren (Designer) · Aligned 1:1 with `architecture.md` §5–§11 · Prototype: `slice0/index.html` (source in `slice0/src/`, rebuild with `node slice0/src/build.mjs`)
Previews (360×800): `slice0/previews/*.png`. Demo hash states: `index.html#demo=active|rest|result|warmup|cooldown|pair|cardio|progress|backup`.

## 0. Principles (Cody's 5 locked decisions)
1. **Simple and obvious:** one primary action per screen (one Sky Blue pill), clean hierarchy, no clutter. Tab bar only outside a workout.
2. **Pairing:** Buddy-Setup SoftAP, 6-digit LCD PIN, `X-Buddy-Key` (§12). Screen in §3.0.
3. **Rest alert:** `navigator.vibrate([200,80,200])` plus a Web Audio 880 Hz beep (0.25 s, no audio files) at 0 s, with a mute toggle (§3.4).
4. **Flexibility:** per-stretch 30/45 s countdown, one-tap check, skippable (§3.2).
5. **Backup in MVP:** JSON + CSV export and browser-side JSON import (§3.8). **Bump hint in MVP:** `bump()` badge (§4).

## 1. Visual tokens
| Token | Value |
|---|---|
| Upper surface / ink / muted / soft / line | `#FFFFFF` / `#111827` / `#6B7280` / `#F3F4F6` / `#E5E7EB` |
| Dark bottom sheet | gradient `#1C1C1E → #000000`, `border-radius:28px 28px 0 0` |
| Result header | `#2C2C2E`, `border-radius:0 0 28px 28px` |
| Primary CTA / active picker circle | `#56BDF0`, pressed `#3CA5DC`, white text, 56 px tall pill |
| Secondary pill on dark | `#FFFFFF` bg, `#111827` text (`SKIP REST`), 48 px |
| Icon tile | 48×48, radius 10, `#242426`, white SVG silhouette |
| Pills on dark (weights) | `#2C2C2E`, 48 px, selected = Sky Blue |
| Destructive / warning | `#EF4444` (discard) / `#F59E0B` banner (draft) |
| Type | system sans stack, `font-variant-numeric:tabular-nums`; targets 64 px/800, rest countdown 104 px/800 |
| Touch / safe area | every tappable ≥ 48×48 (chips 44 px min with 48 px row), `env(safe-area-inset-*)` on top/bottom |
| Layout | full-bleed on phones; centred max-width 430 px frame on desktop |

**Contrast gap (flag):** white on `#56BDF0` is about 2.2:1 (below 3:1 for large text). Kept as requested to match Cody's refs. Mitigations: bold ≥18 px labels, icon plus label, 56 px size. Option if Cody wants AA: text `#111827` on the blue (about 9:1).

## 2. Navigation
Tabs (Today, Cardio, Progress, Backup) are hidden on Pair, Warm-up/Cool-down, Active, Rest and Result. A workout is entered only through **Start Workout**; `X` opens a confirm sheet (Keep going / End now & see result / Discard).

## 3. Screens
### 3.0 Pair (first run, or Backup → Re-pair)
Title "Pair with your Buddy"; 3 numbered steps: join Wi-Fi `Buddy-Setup` (first setup only), open `buddy.local` (if it fails, type the IP shown on the Buddy), enter the 6-digit PIN. One numeric input (`inputmode=numeric`, `autocomplete=one-time-code`, 32 px, letter-spaced), `Pair` pill disabled until 6 digits. Wrong PIN: "Wrong PIN · N tries left" (role=alert). 5 failures: input disabled, "Too many tries. Wait 60 s" (matches `POST /api/pair` lockout). Success stores the key (`localStorage`, sent as `X-Buddy-Key`) and goes to Today. Hint: hold the Buddy button 3 s to show the PIN again. Demo PIN in prototype: 482913.
### 3.1 Today
Header (date, `buddy.local` status pill; shows "Saving n" while the queue is non-empty); draft banner if `bd_draft` exists (Resume / Discard); dark hero card (session name, exercise count, ~min estimate + 10 min flexibility, 48 px silhouettes, bump badges, **Start Workout**); week strip + streak; plan list (tile, name, `sets × range · load`, `↻ last`, bump badge); last-session card; "Log cardio instead". Cardio days show a cardio hero with **Log cardio**.
### 3.2 Warm-up / Cool-down (§6)
Header with block name; collapse chip ("3/5 · Partial") and **Mark all done**; rows: 32 px check circle, 48 px tile, name, dose. Items with a timer show a `30 s`/`45 s` chip (toggles) and a `▶ 30 s` pill (per-side items: `▶ Left`, `▶ Right`). Running pill shows m:ss, tapping stops it. At 0: vibrate and beep (same alert rules as rest), item auto-checks (per-side: after both). **Check/skip:** tapping the check is the one-tap done; leaving a row unchecked is a skip; the list never blocks. `Skip warm-up`/`Skip cool-down` skips the block. Block status = `done` (all) / `partial` (some) / `skipped` (none), shown live. Warm-up = `plan.blocks.warmup` + primer by day type (upper: 2 upper primers; lower and cardio: 2 lower primers). Cool-down: Dead hang or Lat/chest stretch (chip pair, pick one). CTA: **Start workout** / **Finish · see results**.
### 3.3 Active Exercise (Ref 3)
Top bar: set `x/y`, grey pill progress with % and a tiny silhouette marker, elapsed timer, `X`. Grey `#F3F4F6` rounded-top card with a large dark silhouette; superset pill ("Superset B ⇄ A") top-left. Dark sheet: name, "Each side" badge, bump badge, huge target (`8x`; weighted `15 kg × 8`; hold `40 s`), meta line (Range, ★ PB, ↻ last, per hand), weight pills 5/10/15/20/25 + `…` (custom stepper 0.5 kg, hidden by default) for weighted, `▶ Start n s timer` for holds, full-width blue ✓ pill. Target rule: last same-set reps + 1, clamped to the range (BW above range: last + 1); no history: range minimum.
### 3.4 Rest + logger (Ref 2)
Top bar as above. White area: `Next:` + 72 px tile + exercise + "Set n of m · range" + ★ PB + ↻ last. Dark sheet: 104 px countdown seconds, white **SKIP REST** pill, prompt "How many X did you do?", horizontal snap picker (selected = blue circle, defaults to the logged value), weight pills for weighted moves, 48 px bell toggle (mute alert sound; stored in `bd_mute`; vibration stays). At 0: alert fires once and the pill becomes blue **NEXT SET**. Superset: A→B goes straight on (no rest); one shared rest, picker shows an A row and a B row. Last set: "Last set done" + **COOL-DOWN**. Hold exercises use a seconds picker (step 5). RPE/energy/notes live on Result, not per set (schema has no per-set fields).
### 3.5 Result (Ref 1)
Dark rounded-bottom header: title, session · date, 3 stat tiles (kg volume = reps × kg × 2 for per-hand loads, completion %, duration). Body: Workout notes (0/500, `textContent` only), exercise rows (tile, name, `kg · 7x 6x 6x`, bold total; "(2 of 3)" if incomplete), Effort RPE 1–5, Energy 1–5 (tap again to clear), warm-up/cool-down status chips, collapsible log-line JSON, sticky **Save & Close** (appends one `session` line via the queue).
### 3.6 Cardio (§7)
Segmented mode (Zone 2 walk / Intervals / Easy walk), steppers + number inputs for duration (5), speed (0.1), incline (1), optional distance (placeholder estimate), Save, recent list. Pre-filled from `plan.json` midpoint.
### 3.7 Progress (§9)
Stats row (weekly kg, sessions n/7, avg RPE); week grid (done / partial / none, flexibility dot) + streak; per-exercise progression chart (select; weighted: Top weight / Volume toggle; baseline dashed line or hollow first point; ★ PR marker); **Ready to bump** list (max 4 + "+n more"); body-comp chart (Weight + BF % dual axis, or Lean mass toggle) with 5 latest values and **Log** sheet; 8 benchmark cards (pull-up, dip, push-up, body row vs baseline; bench, incline, goblet, RDL best kg × reps).
### 3.8 Backup (§10)
LittleFS meter (warns at 80 %); **Export all (JSON)** `buddy-backup-YYYYMMDD.json` = `{schema:1,exported_at,plan,meta,logs:{"YYYY-MM":ndjson}}`; Plan only; CSV sessions (`date,session,exercise,set,reps,weight_kg,duration_sec,completed,rpe`); CSV body. Import: file picker, summary (sessions, date range, plan version), **Merge** default (union by `t+id`, later wins) or **Replace all**, which opens a confirm sheet and auto-downloads a backup first. Device card: paired status + Re-pair, alert-sound toggle, 503 simulator and demo-day select (prototype only; remove in production).

## 4. Progression hint (client-side, ~20 lines)
`bump(planEx)`: last session of that exercise, every set completed and at or above the top of the range → weighted "Ready to bump +5 kg" (if load + 5 ≤ 25, else "+1–2 reps"), BW "+1–2 reps", hold "+5–10 s". Shown on Active, Today (hero chips and plan rows) and Progress.

## 5. Resilience (§11)
* **Draft:** `localStorage.bd_draft` saved on every state change; Today shows a Resume/Discard banner.
* **Single-flight queue:** `api.post` queues writes, 1 in flight; writes happen at session save, cardio save and body save only.
* **503 voice window:** toast "Buddy is listening – saving again in 6 s…" (amber) and automatic retry per `Retry-After: 6`; data stays queued; "Saving n" pill on headers.
* Zero external resources; text rendered with `textContent`/escaped; 1 HTML request.

## 6. SVG symbol map (all 36 in the sprite, `viewBox 0 0 64 64`, `currentColor`)
§5: ex-pullup, ex-chinup, ex-dip, ex-pushup-bars, ex-pushup-incline, ex-bodyrow, ex-db-incline-press, ex-db-bench, ex-db-ohp, ex-db-lateral, ex-db-row-1arm, ex-db-row-incline, ex-db-hammer, ex-goblet, ex-bulgarian, ex-rdl, ex-lunge, ex-hipthrust, ex-knee-raise, ex-deadbug, ex-plank, ex-ab-roller (disabled, hidden from lists), ex-treadmill, ex-treadmill-run.
§6: fx-armcircle, fx-wgs, fx-legswing, fx-scap-pullup, fx-bwsquat, fx-hinge, fx-deadhang, fx-latstretch, fx-hipflexor, fx-hamstring, fx-fig4, fx-calf (wu_primer_upper_b reuses ex-pushup-incline).
Plus 19 UI icons (24 px, `i-*`). Shared CSS: `.ic` (stroke 4.5, round caps) and `.i` (stroke 2.3).

## 7. Acceptance criteria (Kit / Hale)
1. Single `index.html`, 0 external requests, ≤ 60 KB gz (prototype 25.9 KB), sprite ≤ 25 KB (13.0 KB raw).
2. No horizontal scroll at 360×800 and 390×844; all tap targets ≥ 48 px; `aria-label` on icon buttons; pickers/checkboxes have roles/aria-pressed.
3. Today → Start → Warm-up → each set ✓ → Rest (SKIP REST works, countdown 0 alerts once) → Cool-down → Result → Save & Close writes exactly one `session` line matching §8 (`id`, `date`, `ex[].sets[]`, `warmup/cooldown {status,items}`).
4. Hold timer 30/45 s per stretch, one per side where `/ side`; auto-check on finish; manual check always works.
5. Weighted sets offer only 5/10/15/20/25 plus hidden custom (0.5 step); volume = reps × kg × 2 for hand loads.
6. Superset: A and B alternate, one rest after B, logger shows both rows.
7. Mute toggle silences the beep only; reload keeps it.
8. Wrong PIN ×5 locks the field for 60 s; correct PIN stores the key and later API calls send `X-Buddy-Key`.
9. Import: merge is the default, replace-all needs the confirm sheet and downloads a backup first; invalid file shows a toast and changes nothing.
10. 503 during a save: toast, retry after 6 s, no duplicate line; reload mid-workout shows the draft banner.
11. Bump badge appears only when all sets of the last session hit the top of the range.
12. Safari iOS and Samsung Internet: tested manually (T6).

## 8. Gaps / questions
* **Sage:** §7 says `energy_soreness`, §8 example uses `energy`; prototype writes `energy` (1–5) and no separate soreness. Confirm.
* **Sage:** BW charts use best set reps; reps may exceed the plan range (double progression). Confirm that logging above range is allowed.
* **Sage/Kit:** `dev-mock.js` was not needed; the prototype has an in-page mock API (`api`, `DB`) Kit can replace with real fetch calls. Per-side items use one timer per side but log one `items` entry.
* **Cody (via Reed):** OK with white-on-Sky-Blue contrast, or switch CTA text to dark?
* Demo history and the demo clock (Thu 4 Feb 2027) are fake; baseline 13 Dec 2026 values are real.
* kcal is not in the schema, so Result shows volume instead.
