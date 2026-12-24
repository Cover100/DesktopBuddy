// ---------- Form Standalone UI Overrides (Branding + Settings + Option 1 Bottom Sheets) ----------
(function(){
  'use strict';
  if (!window.__FORM_STANDALONE__) return;

  // Helper: Option 1 Modern Bottom Sheet (docked white sheet, top grab handle, lighter dark-emerald scrim)
  window.formSheet = function(h, extraCls) {
    return '<div class="ov form-ov" data-a="noop"><div class="md fs-sheet xf' + (extraCls ? ' ' + extraCls : '') + '" role="dialog" aria-modal="true"><div class="grab"></div>' + h + '</div></div>';
  };

  // Override Settings: keep Profile + Backup (Export & Import) only; drop LittleFS, Device card, and OTA
  window.vSettings = function() {
    const v = S.setv === 'backup' ? 'backup' : 'profile';
    const im = S.imp;
    return '<div class="scr st">' + hdr('Settings') +
      '<div class="rsticky"><div class="seg" role="tablist" aria-label="Settings view"><button data-a="setv" data-v="profile" aria-pressed="' + (v === 'profile') + '">Profile</button><button data-a="setv" data-v="backup" aria-pressed="' + (v === 'backup') + '">Backup</button></div></div>' +
      (v === 'profile'
        ? pfCard()
        : '<div class="card sec"><h2>Export</h2><p class="mut sm" style="margin:2px 0 12px">' + esc(pfPoss(pfName())) + ' Form workouts, history and plan. ' + (S.lastBackup ? 'Last: ' + esc(S.lastBackup) : 'No backup downloaded yet.') + '</p>' +
          '<button class="btn" data-a="xfull">' + ic('i-backup', 22) + 'Export ' + esc(pfPoss(pfName())) + ' data (JSON)</button>' +
          '<div class="g2" style="margin-top:10px"><button class="btn sec sm2" data-a="xplan">Plan only</button><button class="btn sec sm2" data-a="xcsv">CSV · sessions</button></div>' +
          '<button class="btn sec sm2" style="margin-top:10px" data-a="xbody">CSV · body stats</button></div>' +
          '<div class="card sec"><h2>Import &amp; Restore</h2><p class="mut sm" style="margin:2px 0 12px">Import a Form or Buddy JSON backup into <b style="color:#14201A">' + esc(pfPoss(pfName())) + '</b> profile. Nothing changes until you confirm.</p>' +
          '<label class="btn out sm2" style="cursor:pointer">' + ic('i-up', 22) + 'Choose backup file<input type="file" accept="application/json,.json" data-c="impfile" class="sr"></label>' +
          (im ? '<div style="margin-top:14px;background:var(--soft);border-radius:16px;padding:12px"><b>' + esc(im.name) + '</b><div class="sm mut">' + (im.n ? im.n + ' sessions · ' + sd(im.from) + ' → ' + sd(im.to) : 'Plan only') + ' · plan ' + esc(im.pv) + (im.nov ? ' · ' + im.nov + ' overrides' : '') + '</div>' +
            '<div class="seg" style="margin-top:10px"><button data-a="impmode" data-v="merge" aria-pressed="' + (im.mode === 'merge') + '">Merge (default)</button><button data-a="impmode" data-v="replace" aria-pressed="' + (im.mode === 'replace') + '">Replace all</button></div>' +
            '<button class="btn' + (im.mode === 'replace' ? ' red' : '') + '" style="margin-top:12px" data-a="impgo">' + (im.mode === 'replace' ? 'Replace everything…' : 'Import and merge') + '</button></div>' : '') +
          '</div>'
      ) + '</div>' + tabs();
  };

  // Override Profiles picker: Form copy (no buddy.local / Wi-Fi)
  window.vProfiles = function() {
    PF.sheet = 0;
    const only = PF.list.length === 1 && PF.list[0].origin && !PF.gone;
    return '<div class="scr pfpick"><div class="pflogo">' + ic('i-users', 28) + '</div><div class="cap">Form</div><h1>Who’s <em>training?</em></h1>' +
      '<div class="pflead">Pick your profile.</div>' +
      (PF.gone ? '<div class="pfnote amber" role="alert">' + ic('i-alert', 18) + '<span><b>' + esc(PF.gone) + (PF.gone === 'That' ? '' : '’s') + ' profile was deleted.</b> Choose another profile or add a new one.</span></div>' : '') +
      '<div class="pflist">' + PF.list.map((p, i) => pfRow(p, { sug: only && i === 0, tag: only && i === 0 })).join('') + pfAddRow() + '</div>' +
      (only ? '<div class="pfnote">' + ic('i-info', 18) + '<span>Everything saved in Form is kept in <b>' + esc(PF.list[0].name) + '</b>. You can rename it from Settings.</span></div>' : '') +
      '<button class="pfrem" role="checkbox" aria-checked="' + PF.rem + '" data-a="pfrem"><span class="pfbox' + (PF.rem ? ' on' : '') + '">' + (PF.rem ? ic('i-check', 18) : '') + '</span>Remember my choice on this phone</button>' +
      '<p class="pffoot">Each profile keeps its own workouts, history and plan on this phone.</p></div>';
  };

  // Override pfBoot: skip pairing completely, launch straight into Home (p1 on first launch)
  window.pfBoot = async function() {
    loadQ();
    if (!api.key()) api.setKey('form-local');
    try { await pfFetch(); } catch (e) { return; }
    PF.err = 0;
    const sv = pfSaved();
    if (sv) {
      const p = pfById(sv.id);
      if (!p) { PF.gone = sv.name || 'That'; lsSet('bd_profile', null); pfShowPicker(); return; }
      if (PF.rem) { await pfOpen(p); return; }
      pfShowPicker();
      return;
    }
    const first = pfById('p1') || PF.list[0];
    if (first && PF.rem) {
      await pfOpen(first);
      return;
    }
    pfShowPicker();
  };

  // Override Option 1 Modern Bottom Sheets across ALL dialogs
  window.modal = function() {
    const m = S.modal;
    if (!m) return '';
    if (m === 'askday') {
      const day = planFor(iso(nowDate())).days[S.day] || PLAN.days[S.day] || {};
      const card = S.ask === 'startcardio';
      const dn = DNF[DOW.indexOf(S.day)];
      const title = card ? ('Log ' + esc(dn) + '’s cardio?') : ('Start ' + esc(dn) + '’s workout?');
      const sub = esc(snm(day.session) || (card ? 'Cardio' : 'Workout')) + ' will be logged under today’s date (' + esc(fd(iso(nowDate()))) + ').';
      return formSheet(
        '<h2>' + title + '</h2><p>' + sub + '</p>' +
        '<div class="fs-row"><button class="fs-sec" data-a="mkeep" data-af="1">Cancel</button><button class="fs-pri" data-a="askgo">' + (card ? 'Log cardio' : 'Start workout') + '</button></div>'
      );
    }
    if (m === 'quit') {
      return formSheet(
        '<h2>Leave workout?</h2><p>Your sets so far stay saved on this phone until you save or discard.</p>' +
        '<div class="fs-stack">' +
          '<button class="fs-pri" data-a="mkeep">Keep going</button>' +
          (S.screen !== 'result'
            ? '<button class="fs-sec" data-a="mend">End now &amp; see result</button>'
            : '<button class="fs-sec" data-a="mkeep">Back to result</button>') +
          '<button class="fs-del" data-a="mdiscard">Discard workout</button>' +
        '</div>'
      );
    }
    if (m === 'hmenu' || m === 'hdel') {
      const it = histItem(S.hk);
      if (!it) return '';
      const nm = esc(it.t === 'session' ? snm(it.session) || 'Workout' : CM[it.mode] || it.mode || 'Cardio') + ' · ' + esc(fd(it.date));
      if (m === 'hmenu') {
        return formSheet(
          '<h2>' + nm + '</h2><p>Strength and cardio workouts can be removed from your history.</p>' +
          '<div class="fs-stack"><button class="fs-sec" data-a="mkeep" data-af="1">Cancel</button><button class="fs-del" data-a="hdelask">Delete workout</button></div>'
        );
      }
      return formSheet(
        '<h2 id="hdt">Delete this workout?</h2><p>' + nm + '. ' + (it.t === 'session' && kind('cardio').some(c => c.id === it.id) ? 'Its cardio entry is deleted too. ' : '') + 'This can’t be undone.</p>' +
        '<div class="fs-stack"><button class="fs-pri" data-a="mkeep" data-af="1">Cancel</button><button class="fs-del" data-a="hdelgo">Delete workout</button></div>'
      );
    }
    if (m === 'replace') {
      return formSheet(
        '<h2>Replace all Form data?</h2><p>All logs and the plan in Form will be overwritten by the file. A backup of your current data downloads first.</p>' +
        '<div class="fs-stack"><button class="fs-sec" data-a="mkeep" data-af="1">Cancel</button><button class="fs-del" data-a="impreplace">Download backup &amp; replace</button></div>'
      );
    }
    if (m === 'body') {
      const b = kind('body').pop() || {};
      const fl = [['weight_kg', 'Weight', 'kg'], ['body_fat_pct', 'Body fat', '%'], ['subcutaneous_fat_kg', 'Subcut. fat', 'kg'], ['lean_mass_kg', 'Lean mass', 'kg'], ['visceral_fat', 'Visceral', '']];
      return formSheet(
        '<h2>Log body stats</h2>' +
        fl.map(f => '<div class="fld"><label for="b-' + f[0] + '">' + f[1] + '</label><input class="in" id="b-' + f[0] + '" inputmode="decimal" value="' + esc(b[f[0]] ?? '') + '"><small>' + f[2] + '</small></div>').join('') +
        '<div class="fs-row" style="margin-top:18px"><button class="fs-sec" data-a="mkeep">Cancel</button><button class="fs-pri" data-a="bsave">Save</button></div>'
      );
    }
    return '';
  };

  // Override profile confirmation dialogs to Option 1 Modern Bottom Sheets with Form copy
  window.pfDelDlg = function() {
    const c = pfCur(), n = c ? c.name : 'this';
    return formSheet(
      '<h2>Delete ' + esc(pfPoss(n)) + ' profile?</h2>' +
      '<p>' + esc(pfPoss(n)) + ' workouts, history and plan are deleted from Form. Other profiles are not changed. Export a backup first if you want to keep them.</p>' +
      '<div class="fs-stack"><button class="fs-pri" data-a="pfdelexp">Export backup first</button><button class="fs-sec" data-a="pfclose" data-af="1">Cancel</button><button class="fs-del" data-a="pfdelgo">Delete profile</button></div>'
    );
  };
  window.pfAskDlg = function() {
    return formSheet(
      '<h2>Switch profile?</h2><p>Save or discard this workout before switching? Keeping it saves it as an unfinished workout in ' + esc(pfPoss(pfName())) + ' profile.</p>' +
      '<div class="fs-stack"><button class="fs-pri" data-a="pfswkeep">Keep workout &amp; switch</button><button class="fs-sec" data-a="pfclose" data-af="1">Cancel</button><button class="fs-del" data-a="pfswdisc">Discard workout &amp; switch</button></div>'
    );
  };

  // Override Workouts editor confirmation dialogs to Option 1 Modern Bottom Sheets
  window.mwModal = function() {
    const m = S.modal;
    if (m === 'mwname') return nameSheet();
    if (m === 'mwmenu') return menuSheet();
    if (m === 'mwex') return exSheet();
    if (m === 'mwpick') return pickSheet();
    if (m === 'mwdel') {
      const w = wfind(S.mwid);
      if (!w) return '';
      const ds = wdays(w.id, w);
      return formSheet(
        '<h2>Delete ' + esc(w.name) + '?</h2><p>' +
        (ds.length ? 'It’s assigned to <b style="color:#14201A">' + joinDays(ds) + '</b>. After deleting, ' + joinDays(ds) + (ds.length > 1 ? ' become rest days' : ' becomes a rest day') + ' until you assign another workout. ' : '') +
        'Workouts you already logged stay in History.</p>' +
        '<div class="fs-stack"><button class="fs-sec" data-a="mwclose" data-af="1">Cancel</button><button class="fs-del" data-a="mwdelgo">Delete workout</button></div>'
      );
    }
    if (m === 'mwleave') {
      return formSheet(
        '<h2>Save changes?</h2><p>You changed ' + esc(S.we ? S.we.name : 'this workout') + '. If you leave without saving, those changes are lost.</p>' +
        '<div class="fs-stack"><button class="fs-pri" data-a="mwleavesave"' + (S.we && S.we.exs.length ? '' : ' disabled') + '>Save workout</button><button class="fs-sec" data-a="mwclose" data-af="1">Keep editing</button><button class="fs-del" data-a="mwleavedisc">Discard changes</button></div>'
      );
    }
    if (m === 'mwrm') {
      const x = S.mwx;
      if (!x) return '';
      return formSheet(
        '<h2>Remove ' + esc(exN(x.it.ex)) + '?</h2><p>It is removed from this workout when you save.</p>' +
        '<div class="fs-stack"><button class="fs-sec" data-a="mwexback" data-af="1">Cancel</button><button class="fs-del" data-a="mwxrmgo">Remove exercise</button></div>'
      );
    }
    return null;
  };

  // Override export filenames to Form branding + clean replace-mode month clearing
  Object.assign(act, {
    xfull() {
      const d = iso(nowDate()).replace(/-/g, '');
      dl('form-backup-' + d + '.json', backup(false));
      S.lastBackup = iso(nowDate());
      lsSet('bd_last_backup', S.lastBackup);
      toast('Backup downloaded');
    },
    xplan() {
      const d = iso(nowDate()).replace(/-/g, '');
      dl('form-plan-' + d + '.json', backup(true));
      toast('Plan downloaded');
    },
    xcsv() {
      const d = iso(nowDate()).replace(/-/g, '');
      const r = [['date', 'session', 'exercise', 'set', 'reps', 'weight_kg', 'duration_sec', 'completed', 'rpe', 'reps_l', 'reps_r', 'level', 'clean']];
      sess().forEach(s => s.ex.forEach(e => e.sets.forEach((x, i) => r.push([s.date, s.session, e.ex, i + 1, x.reps ?? '', x.weight_kg ?? '', x.duration_sec ?? '', x.completed !== false, s.effort_rpe ?? '', x.reps_l ?? '', x.reps_r ?? '', x.level ?? '', x.clean ?? '']))));
      dl('form-sessions-' + d + '.csv', csv(r), 'text/csv');
      toast('CSV downloaded');
    },
    xbody() {
      const d = iso(nowDate()).replace(/-/g, '');
      const r = [['date', 'weight_kg', 'body_fat_pct', 'subcutaneous_fat_kg', 'lean_mass_kg', 'visceral_fat']];
      kind('body').forEach(b => r.push([b.date, b.weight_kg, b.body_fat_pct, b.subcutaneous_fat_kg, b.lean_mass_kg, b.visceral_fat]));
      dl('form-body-' + d + '.csv', csv(r), 'text/csv');
      toast('CSV downloaded');
    },
    impreplace() {
      dl('form-backup-before-replace-' + iso(nowDate()).replace(/-/g, '') + '.json', backup(false));
      S.modal = null;
      const oldMonths = [...DB.months.keys()];
      applyImp();
      const kept = new Set(Object.keys(monthLogs()));
      oldMonths.forEach(m => { if (!kept.has(m)) api.putMonth(m, ''); });
    }
  });

  // ---------- v2.0.1: Form branding for save / failure toasts ----------
  // The shared SPA says "Saved to Buddy · …", "not saved to Buddy", "Buddy kept previous data".
  // Rewrite only the toast text in the standalone bundle (workout/web/src stays untouched).
  const formToastText = m => (typeof m === 'string' ? m.replace(/\bBuddy\b/g, 'Form') : m);
  const sharedToast = toast;
  toast = function(m, c, ms) { return sharedToast(formToastText(m), c, ms); };

  // ---------- v2.0.1: horizontal swipe to switch between the 5 top-level tabs ----------
  const SWIPE_TABS = ['today', 'workouts', 'cardio', 'progress', 'settings'];
  const SWIPE_MIN_DX = 60;      // px
  const SWIPE_DOMINANCE = 1.5;  // |dx| must exceed |dy| * 1.5
  let swipeStart = null;

  function swipeBlockedTarget(t) {
    if (!(t instanceof Element)) return true;
    // Slide-to-start control on Home (Start Workout / Log Cardio)
    if (t.closest('[data-swipe], .swtrack')) return true;
    // Text entry
    if (t.closest('input, textarea, select, [contenteditable]:not([contenteditable="false"])')) return true;
    // Horizontally scrollable ancestors (e.g. horizontal pickers)
    for (let el = t; el && el !== document.body; el = el.parentElement) {
      const ox = getComputedStyle(el).overflowX;
      if ((ox === 'auto' || ox === 'scroll') && el.scrollWidth > el.clientWidth + 1) return true;
    }
    return false;
  }

  function swipeAllowed() {
    if (SWIPE_TABS.indexOf(S.screen) < 0) return false;          // active workout / editor / other views
    if (S.modal) return false;                                   // bottom-sheet modals
    if (document.querySelector('.ov, .bsheet, .dlg, .pfpick')) return false; // any open dialog / picker
    return !!document.querySelector('.tabs');
  }

  document.addEventListener('touchstart', e => {
    swipeStart = null;
    if (e.touches.length !== 1) return;                          // ignore multi-touch
    if (!swipeAllowed() || swipeBlockedTarget(e.target)) return;
    const t = e.touches[0];
    swipeStart = { x: t.clientX, y: t.clientY, screen: S.screen };
  }, { passive: true, capture: true });

  document.addEventListener('touchmove', e => {
    if (swipeStart && e.touches.length > 1) swipeStart = null;   // pinch / second finger cancels
  }, { passive: true, capture: true });

  document.addEventListener('touchcancel', () => { swipeStart = null; }, { passive: true, capture: true });

  document.addEventListener('touchend', e => {
    const st = swipeStart;
    swipeStart = null;
    if (!st || !e.changedTouches.length) return;
    if (!swipeAllowed() || S.screen !== st.screen) return;
    const t = e.changedTouches[0];
    const dx = t.clientX - st.x, dy = t.clientY - st.y;
    if (Math.abs(dx) <= SWIPE_MIN_DX || Math.abs(dx) <= Math.abs(dy) * SWIPE_DOMINANCE) return;
    const i = SWIPE_TABS.indexOf(S.screen);
    const j = dx < 0 ? i + 1 : i - 1;                            // swipe left -> next tab; clamped, no wrap
    if (j < 0 || j >= SWIPE_TABS.length) return;
    act.tab(SWIPE_TABS[j]);
    const app = document.getElementById('app');
    if (app) {
      app.classList.remove('fs-swipe-next', 'fs-swipe-prev');
      void app.offsetWidth;
      app.classList.add(dx < 0 ? 'fs-swipe-next' : 'fs-swipe-prev');
    }
  }, { passive: true, capture: true });

  // ---------- v2.0.3: Option 1 Dark Emerald Completed Card + Same-Day Lockout ----------
  const todayIsoStr = () => iso(nowDate());
  const sessForDate = ds => sess().filter(s => s && s.date === ds).pop() || null;
  const cardioForDate = ds => kind('cardio').filter(c => c && c.date === ds).pop() || null;
  const todaySess = () => sessForDate(todayIsoStr());
  const todayCardio = () => cardioForDate(todayIsoStr());
  const todayIsCardioDay = () => {
    const now = nowDate(), tk = DOW[now.getDay()];
    const day = planFor(iso(now)).days[tk] || PLAN.days[tk] || {};
    return !!day.cardio;
  };
  const todayWorkoutLocked = () => !!todaySess();
  const todayCardioLocked = () => todayIsCardioDay() && !!todayCardio();

  function fmtClockTime(isoStr, addSec) {
    if (!isoStr || typeof isoStr !== 'string') return '';
    const m = isoStr.match(/T(\d{2}):(\d{2})/) || isoStr.match(/^(\d{2}):(\d{2})/);
    if (!m) return '';
    const baseMin = parseInt(m[1], 10) * 60 + parseInt(m[2], 10);
    const deltaMin = Number.isFinite(Number(addSec)) && Number(addSec) > 0 ? Math.round(Number(addSec) / 60) : 0;
    const total = ((baseMin + deltaMin) % 1440 + 1440) % 1440;
    const h24 = Math.floor(total / 60), mm = total % 60;
    const h12 = h24 % 12 || 12;
    return h12 + ':' + p2(mm) + ' ' + (h24 >= 12 ? 'PM' : 'AM');
  }

  function fmtLoggedWeight(cat, w) {
    if (!cat || cat[1] === 'bw' || cat[1] === 'hold' || w == null || !(Number(w) > 0)) return 'BW';
    return fk(Number(w)) + ' kg' + (cat[3] ? '/side' : (cat[2] === 'hand' ? '/hand' : ''));
  }

  function fmtLoggedExRow(e) {
    const cat = CAT[e.ex];
    const name = cat ? exLabel(e) : e.ex;
    const ico = cat ? cat[4] : 'ex-dumbbell';
    const isHold = !!(cat && cat[1] === 'hold');
    const rawSets = Array.isArray(e.sets) ? e.sets.filter(Boolean) : [];
    const doneSets = rawSets.filter(s => s.completed !== false);
    const sets = doneSets.length ? doneSets : rawSets;

    const ws = sets.map(s => Number(s.weight_kg)).filter(v => Number.isFinite(v) && v > 0);
    const uniqW = [...new Set(ws.map(v => fk(v)))];
    let wStr = 'BW';
    if (uniqW.length === 1) {
      wStr = fmtLoggedWeight(cat, ws[0]);
    } else if (uniqW.length > 1) {
      const unit = cat && cat[3] ? '/side' : (cat && cat[2] === 'hand' ? '/hand' : '');
      wStr = fk(Math.min(...ws)) + '–' + fk(Math.max(...ws)) + ' kg' + unit;
    }

    const repTokens = sets.map(s => {
      if (isHold) return Number.isFinite(Number(s.duration_sec)) ? Math.round(Number(s.duration_sec)) + 's' : '–';
      if (s.reps_l != null || s.reps_r != null) {
        const rl = s.reps_l != null ? Math.round(Number(s.reps_l)) : null;
        const rr = s.reps_r != null ? Math.round(Number(s.reps_r)) : null;
        if (rl != null && rr != null && rl === rr) return String(rl);
        return (rl != null ? rl : '–') + '/' + (rr != null ? rr : '–');
      }
      return Number.isFinite(Number(s.reps)) ? String(Math.round(Number(s.reps))) : '–';
    });
    const sub = repTokens.length ? (wStr + ' · ' + repTokens.join(', ')) : wStr;

    const n = sets.length;
    const vals = [];
    sets.forEach(s => {
      if (isHold) {
        if (Number.isFinite(Number(s.duration_sec))) vals.push(Number(s.duration_sec));
      } else if (s.reps_l != null || s.reps_r != null) {
        if (Number.isFinite(Number(s.reps_l))) vals.push(Number(s.reps_l));
        if (Number.isFinite(Number(s.reps_r))) vals.push(Number(s.reps_r));
      } else if (Number.isFinite(Number(s.reps))) {
        vals.push(Number(s.reps));
      }
    });
    let pillTxt = 'Done';
    if (n > 0 && vals.length) {
      const mn = Math.round(Math.min(...vals)), mx = Math.round(Math.max(...vals));
      const u = isHold ? 's' : '';
      pillTxt = mn === mx ? (n + '×' + mn + u) : (n + '×' + mn + '–' + mx + u);
    } else if (n > 0) {
      pillTxt = n + ' set' + (n === 1 ? '' : 's');
    }

    return '<div class="hp-row">' +
      '<span class="hp-ic">' + ic(ico, 23, 'ic') + '</span>' +
      '<div class="hp-main">' +
        '<div class="hp-name">' + esc(name) + '</div>' +
        '<div class="hp-sub">' + esc(sub) + '</div>' +
      '</div>' +
      '<span class="hp-pill fs-done-pill">' + ic('i-check', 12) + esc(pillTxt) + '</span>' +
    '</div>';
  }

  function lockedFooter(msg) {
    return '<div class="fs-done-foot" role="status">' +
      '<span class="fs-done-msg">' + ic('i-check', 16) + '<span>' + esc(msg) + '</span></span>' +
      '<button type="button" class="fs-done-rep" data-a="tab" data-v="progress">Reports <span aria-hidden="true">›</span></button>' +
    '</div>';
  }

  function renderCompletedStrengthCard(log, day, k, title, isToday, xf) {
    const exList = Array.isArray(log.ex) ? log.ex : [];
    const nEx = exList.length;
    const durM = Number.isFinite(Number(log.duration_min)) && Number(log.duration_min) > 0
      ? Math.round(Number(log.duration_min))
      : (Number.isFinite(Number(log.duration_sec)) && Number(log.duration_sec) > 0 ? Math.max(1, Math.round(Number(log.duration_sec) / 60)) : null);
    const loggedAt = log.logged_at
      ? fmtClockTime(log.logged_at, 0)
      : (log.started_at ? fmtClockTime(log.started_at, Number(log.duration_sec) || (durM ? durM * 60 : 0)) : '');
    const subParts = [
      nEx + ' exercise' + (nEx === 1 ? '' : 's'),
      durM ? durM + ' min' : '',
      loggedAt ? 'Logged ' + loggedAt : ''
    ].filter(Boolean);

    const wuDone = !!(log.warmup && (log.warmup.status === 'done' || (log.warmup.status === 'part' && log.warmup.items && log.warmup.items.length)));
    const cdDone = !!(log.cooldown && (log.cooldown.status === 'done' || (log.cooldown.status === 'part' && log.cooldown.items && log.cooldown.items.length)));
    const wuM = log.warmup && Number(log.warmup.duration_min) > 0 ? Math.round(Number(log.warmup.duration_min)) : fxMins(day.type, 'warmup');
    const cdM = log.cooldown && Number(log.cooldown.duration_min) > 0 ? Math.round(Number(log.cooldown.duration_min)) : fxMins(day.type, 'cooldown');

    const footMsg = isToday ? 'Done for today' : ('Completed · ' + fd(log.date));
    const sessLabel = snm(log.session || day.session) || 'Workout';

    return '<div class="g hero scard fs-done-card' + xf + '">' +
      '<div class="fs-done-hd">' +
        '<div class="cap">' + esc(sessLabel) + ' · ' + DN[DOW.indexOf(k)] + '</div>' +
        '<span class="fs-done-badge">' + ic('i-check', 13) + 'Completed</span>' +
      '</div>' +
      '<h2>' + title + '</h2>' +
      '<div class="sm mut fs-done-sub">' + esc(subParts.join(' · ')) + '</div>' +
      '<div class="hp-blocks fs-done-mob">' +
        '<div class="hp-bp fs-mob-chip' + (wuDone ? ' done' : ' skip') + '">' + (wuDone ? ic('i-check', 13) : '') + '<span>Warm-up</span><small>· ' + (wuDone ? wuM + ' min' : 'skipped') + '</small></div>' +
        '<div class="hp-bp fs-mob-chip' + (cdDone ? ' done' : ' skip') + '">' + (cdDone ? ic('i-check', 13) : '') + '<span>Cool-down</span><small>· ' + (cdDone ? cdM + ' min' : 'skipped') + '</small></div>' +
      '</div>' +
      '<div class="hp-rows fs-done-rows">' + exList.map(fmtLoggedExRow).join('') + '</div>' +
      lockedFooter(footMsg) +
    '</div>';
  }

  function renderCompletedCardioCard(cLog, day, k, title, isToday, xf) {
    const modeLabel = CM[cLog.mode] || (cLog.mode === 'intervals' ? 'Jog / walk intervals' : cLog.mode === 'easy_walk' ? 'Easy walk' : 'Zone 2 walk');
    const durM = Number.isFinite(Number(cLog.duration_min)) && Number(cLog.duration_min) > 0 ? Math.round(Number(cLog.duration_min)) : 30;
    const distStr = Number.isFinite(Number(cLog.distance_km)) && Number(cLog.distance_km) > 0 ? Number(cLog.distance_km).toFixed(1) + ' km' : '';
    const speedStr = Number.isFinite(Number(cLog.speed_kmh)) && Number(cLog.speed_kmh) > 0 ? fk(Number(cLog.speed_kmh)) + ' km/h' : '';
    const incStr = Number.isFinite(Number(cLog.incline_pct)) ? fk(Number(cLog.incline_pct)) + '% incline' : '';
    const subParts = [modeLabel, durM + ' min', distStr].filter(Boolean);
    const rowSub = [speedStr, incStr, distStr].filter(Boolean).join(' · ') || 'Logged cardio';
    const footMsg = isToday ? 'Done for today' : ('Completed · ' + fd(cLog.date));
    const sessLabel = snm(cLog.session || day.session) || 'Cardio';

    return '<div class="g hero scard fs-done-card fs-done-cardio' + xf + '">' +
      '<div class="fs-done-hd">' +
        '<div class="cap">' + esc(sessLabel) + ' · ' + DN[DOW.indexOf(k)] + '</div>' +
        '<span class="fs-done-badge">' + ic('i-check', 13) + 'Completed</span>' +
      '</div>' +
      '<h2>' + title + '</h2>' +
      '<div class="sm mut fs-done-sub">' + esc(subParts.join(' · ')) + '</div>' +
      '<div class="hp-rows fs-done-rows">' +
        '<div class="hp-row">' +
          '<span class="hp-ic">' + ic(cLog.mode === 'intervals' ? 'ex-treadmill-run' : 'ex-treadmill', 23, 'ic') + '</span>' +
          '<div class="hp-main">' +
            '<div class="hp-name">' + esc(modeLabel) + '</div>' +
            '<div class="hp-sub">' + esc(rowSub) + '</div>' +
          '</div>' +
          '<span class="hp-pill fs-done-pill">' + ic('i-check', 12) + esc(durM + ' min') + '</span>' +
        '</div>' +
      '</div>' +
      lockedFooter(footMsg) +
    '</div>';
  }

  // Override vToday: Option 1 Dark Emerald Completed Card + locked footer when completed
  window.vToday = function() {
    const now = nowDate(), todayK = DOW[now.getDay()], k = S.day;
    const wk = planFor(iso(now)), day = wk.days[k] || PLAN.days[k] || { session: 'rest', type: 'rest' };
    const isC = !!day.cardio, chg = new Set((wk.diff[k] || []).map(x => x.ex));
    // Hide a leftover unfinished-workout banner once today's strength workout OR today's cardio is completed
    const todayDone = todayWorkoutLocked() || todayCardioLocked();
    const dr = todayDone ? null : S.draft;
    const exs = day.exercises || [], wc = weekCells();
    const wd = wc.filter(c => c.st === 'done' || c.st === 'part').length;
    const cell = wc.find(c => c.k === k);
    const isToday = k === todayK;
    const selDs = isToday ? todayIsoStr() : (cell ? cell.ds : null);
    const daySess = selDs ? sessForDate(selDs) : null;
    const dayCardio = selDs ? cardioForDate(selDs) : null;

    let h = '<div class="scr today">' + hdr('Home');
    const rir = wk.deload ? '<div class="sm rir">RIR 2–3 · stay 2–3 reps from failure</div>' : '';
    if (dr) {
      h += '<div class="banner" role="alert">' + ic('i-alert', 24) + '<div class="sp"><b>Unfinished ' + esc(snm(dr.wo.session)) + '</b><span class="sm">Saved on this phone · ' + Math.max(1, Math.round((clk() - dr.at) / 60000)) + ' min ago</span></div><button data-a="resume">Resume</button><button class="g" data-a="discard">Discard</button></div>';
    }
    h += '<div class="g wcard"><div class="row"><h2 class="sp" style="font-size:15px">This <em>Week</em></h2><span class="mut sm" style="font-weight:700">' + wd + ' of 5 done</span></div>' + weekHtml(wc) + '</div>';

    const title = (isToday ? 'Today' : DNF[DOW.indexOf(k)]) + '’s <em>Session</em>';
    const xf = S._daySwap ? ' xf' : '';
    S._daySwap = 0;

    if (daySess) {
      h += renderCompletedStrengthCard(daySess, day, k, title, isToday, xf);
    } else if (isC && dayCardio) {
      h += renderCompletedCardioCard(dayCardio, day, k, title, isToday, xf);
    } else if (isC) {
      const c = day.cardio;
      const logged = cell && (cell.st === 'done' || cell.st === 'part');
      const foot = todayCardioLocked() ? lockedFooter('Today’s cardio done') : swSlider('startcardio', 'Log Cardio', 'Log cardio');
      h += '<div class="g hero scard' + xf + '"><div class="row"><div class="cap sp">' + esc(snm(day.session)) + ' · ' + DN[DOW.indexOf(k)] + '</div>' + (logged ? '<span class="pill ok" style="height:24px;font-size:11.5px;padding:0 9px">Logged</span>' : '') + '</div><h2>' + title + '</h2><div class="sm mut" style="margin-top:2px">' + (c.mode === 'intervals' ? 'Jog / walk intervals' : c.mode === 'easy_walk' ? 'Easy walk' : 'Incline walk') + ' · ' + c.duration_min + ' min · ' + c.speed_kmh.join('–') + ' km/h · ' + c.incline_pct.join('–') + ' % incline</div><div class="tiles">' + tile(c.mode === 'intervals' ? 'ex-treadmill-run' : 'ex-treadmill', 42) + '</div>' + foot + '</div>';
    } else if (!exs.length) {
      h += '<div class="g hero scard' + xf + '"><div class="cap">REST · ' + k.toUpperCase() + '</div><h2>' + title + '</h2><div class="sm mut" style="margin-top:4px">Rest day — recover and get ready for the next session.</div></div>';
    } else {
      const est = Math.round(exs.reduce((a, e) => a + e.sets * (e.rest_s + 40) / 60, 0) / 5) * 5;
      const bs = exs.map(e => [e, bump(e)]).filter(x => x[1]);
      const wu = fxItems(day.type, 'warmup'), cd = fxItems(day.type, 'cooldown');
      const wuM = fxMins(day.type, 'warmup'), cdM = fxMins(day.type, 'cooldown');
      const po = S.phOpen || { wu: false, cd: false };
      const expBlk = (key, lbl, ids) => '<div class="phx hp-exp' + (po[key] ? ' open' : '') + '"><div><div class="hp-eb"><div class="hp-eh">' + lbl + '</div>' + ids.map(id => '<div class="li2"><span>' + esc(FX[id][0]) + '</span><small>' + esc(FX[id][1]) + '</small></div>').join('') + '</div></div></div>';
      const rows = exs.map(e => '<div class="hp-row"><span class="hp-ic">' + ic(CAT[e.ex][4], 23, 'ic') + '</span><div class="hp-main"><div class="hp-name">' + esc(exLabel(e)) + (chg.has(e.ex) ? ' <span class="tag">Changed</span>' : '') + '</div><div class="hp-sub">' + esc(homeSub(e)) + '</div></div><span class="hp-pill">' + esc(homePill(e)) + '</span></div>').join('');
      const foot = todayWorkoutLocked() ? lockedFooter('Today’s workout done') : swSlider('start', 'Start Workout', 'Start workout');
      h += '<div class="g hero scard' + xf + '"><div class="cap">' + esc(snm(day.session)) + ' · ' + DN[DOW.indexOf(k)] + '</div><h2>' + title + '</h2><div class="sm mut">' + exs.length + ' exercises · ~' + (est + wuM + cdM) + ' min</div>' + rir + (bs.length ? '<div style="margin:8px 0 0;display:flex;gap:6px;flex-wrap:wrap">' + bs.map(x => '<span class="badge">' + ic('i-bolt', 14) + CAT[x[0].ex][0].split(' ').slice(-2).join(' ') + ' · ' + x[1].replace('Ready to bump ', '').replace('Ready: ', '') + '</span>').join('') + '</div>' : '') + '<div class="hp-blocks"><button class="hp-bp' + (po.wu ? ' open' : '') + '" data-a="phtg" data-v="wu" aria-expanded="' + !!po.wu + '"><span>Warm-up</span><small>· ' + wuM + ' min</small></button><button class="hp-bp' + (po.cd ? ' open' : '') + '" data-a="phtg" data-v="cd" aria-expanded="' + !!po.cd + '"><span>Cool-down</span><small>· ' + cdM + ' min</small></button></div>' + expBlk('wu', 'Warm-up · ' + wu.length + ' items', wu) + expBlk('cd', 'Cool-down · ' + cd.length + ' stretches', cd) + '<div class="hp-rows">' + rows + '</div>' + foot + '</div>';
    }

    h += todayKpis(wc);
    return h + '</div>' + tabs();
  };

  // Override vWorkouts: show clear completed-today indicator on today's day chip & assigned workout
  window.vWorkouts = function() {
    const list = wlist(), days = baseDays();
    const todayK = DOW[nowDate().getDay()];
    const strDone = todayWorkoutLocked(), cardDone = todayCardioLocked();
    const anyDone = strDone || cardDone;
    let h = '<div class="scr mw">' + hdr('Workouts', '<button class="newb" data-a="mwnew">' + ic('i-plus', 20) + 'New</button>');
    h += '<div class="g wk2"><div class="twh"><h2>Week <em>plan</em></h2><span class="cnt">' + (anyDone ? 'Today completed' : 'Repeats every week') + '</span></div><div class="wstrip">' + WDAYS.map(k => {
      const d = days[k] || {};
      const isTDone = k === todayK && ((d.cardio && cardDone) || (!d.cardio && strDone));
      if (isTDone) return '<div class="wdc fs-wdc-done" aria-label="' + dname(k) + ', completed today"><b>' + dLbl(k) + '</b><small>' + ic('i-check', 10) + ' Done</small></div>';
      if (d.cardio) return '<div class="wdc car"><b>' + dLbl(k) + '</b><small>Cardio</small></div>';
      if (!isStrDay(d)) return '<div class="wdc rest"><b>' + dLbl(k) + '</b><small>Rest</small></div>';
      const t = shortN(wlab(d.session));
      return '<div class="wdc"><b>' + dLbl(k) + '</b><small' + (t.length > 7 ? ' class="lng"' : '') + '>' + esc(t) + '</small></div>';
    }).join('') + '</div></div>';
    h += '<div class="lsth"><h2>Strength <em>workouts</em></h2><span class="cnt">' + list.length + ' workout' + (list.length === 1 ? '' : 's') + '</span></div><div class="g wlist">';
    h += list.length ? list.map(w => {
      const ds = wdays(w.id, w), ex = w.exercises[0];
      const doneToday = strDone && ds.includes(todayK);
      return '<div class="wr" data-a="mwopen" data-v="' + esc(w.id) + '" role="button" tabindex="0"><span class="tile" style="--s:36px">' + ic(ex && CAT[ex.ex] ? CAT[ex.ex][4] : 'ex-dumbbell', 24, 'ic') + '</span><div><b class="nm">' + esc(w.name) + '</b><small>' + (w.exercises.length ? exCount(w.exercises) : 'No exercises') + (ds.length ? '' : ' · not assigned') + '</small></div>' +
        (doneToday ? '<span class="dp fs-wk-done">' + ic('i-check', 12) + 'Done today</span>' : (ds.length ? '<span class="dp">' + ds.map(dLbl).join(' · ') + '</span>' : '<span></span>')) +
        '<button class="more" data-a="mwmenu" data-v="' + esc(w.id) + '" aria-label="More for ' + esc(w.name) + '">' + ic('i-more', 20) + '</button></div>';
    }).join('') : '<p class="lnote">No strength workouts yet. Tap + New to create one.</p>';
    h += '</div><div class="lsth sec2"><h2>Cardio <em>days</em></h2><span class="cnt">Read-only</span></div><div class="g wlist">';
    h += WDAYS.filter(isCardDay).map(k => {
      const d = days[k], c = d.cardio || {};
      const doneToday = cardDone && k === todayK;
      return '<div class="wr ro"><span class="tile" style="--s:36px">' + ic(c.mode === 'intervals' ? 'ex-treadmill-run' : 'ex-treadmill', 24, 'ic') + '</span><div><b class="nm">' + esc(snm(d.session)) + '</b><small>' + esc(c.mode === 'intervals' ? 'Intervals' : c.mode === 'easy_walk' ? 'Easy walk' : 'Zone 2 walk') + ' · ' + (+c.duration_min || 30) + ' min</small></div>' +
        (doneToday ? '<span class="dp fs-wk-done">' + ic('i-check', 12) + 'Done today</span>' : '<span class="dp car">' + ic('i-lock', 12) + dLbl(k) + '</span>') +
        '<span class="more" aria-label="' + esc(snm(d.session)) + ' is read-only">' + ic('i-lock', 20) + '</span></div>';
    }).join('');
    return h + '</div></div>' + tabs();
  };

  // Belt-and-suspenders lockout across ALL workout start entry points
  const LOCK_MSG = 'Today’s workout is already completed';
  const LOCK_CARDIO_MSG = 'Today’s cardio is already completed';
  const origStartWorkout = startWorkout;
  window.startWorkout = function() {
    if (todayWorkoutLocked()) { toast(LOCK_MSG); return; }
    return origStartWorkout.apply(this, arguments);
  };
  const origActStart = act.start;
  const origActStartCardio = act.startcardio;
  const origActSliderGo = act.sliderGo;
  const origActAskGo = act.askgo;
  const origActResume = act.resume;
  Object.assign(act, {
    start() {
      if (todayWorkoutLocked()) { toast(LOCK_MSG); render(); return; }
      return origActStart.apply(this, arguments);
    },
    startcardio() {
      if (todayCardioLocked()) { toast(LOCK_CARDIO_MSG); render(); return; }
      return origActStartCardio.apply(this, arguments);
    },
    sliderGo(a) {
      if (a === 'start' && todayWorkoutLocked()) { toast(LOCK_MSG); render(); return; }
      if (a === 'startcardio' && todayCardioLocked()) { toast(LOCK_CARDIO_MSG); render(); return; }
      return origActSliderGo.apply(this, arguments);
    },
    askgo() {
      if (S.ask === 'start' && todayWorkoutLocked()) { S.modal = null; S.ask = null; toast(LOCK_MSG); render(); return; }
      if (S.ask === 'startcardio' && todayCardioLocked()) { S.modal = null; S.ask = null; toast(LOCK_CARDIO_MSG); render(); return; }
      return origActAskGo.apply(this, arguments);
    },
    resume() {
      if (todayWorkoutLocked() || todayCardioLocked()) { S.draft = null; save(); toast(todayWorkoutLocked() ? LOCK_MSG : LOCK_CARDIO_MSG); render(); return; }
      return origActResume.apply(this, arguments);
    }
  });
})();
