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
})();
