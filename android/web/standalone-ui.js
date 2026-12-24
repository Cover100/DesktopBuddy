// ---------- Form Standalone UI Overrides (Branding + Settings Hub + Simplified Reports + Option 1 Bottom Sheets) ----------
(function(){
  'use strict';
  if (!window.__FORM_STANDALONE__) return;

  // Helper: Option 1 Modern Bottom Sheet (docked white sheet, top grab handle, lighter dark-emerald scrim)
  window.formSheet = function(h, extraCls) {
    return '<div class="ov form-ov" data-a="noop"><div class="md fs-sheet xf' + (extraCls ? ' ' + extraCls : '') + '" role="dialog" aria-modal="true"><div class="grab"></div>' + h + '</div></div>';
  };

  // ---------- v2.1.0: 4-Tab Flush Docked Bottom Bar ----------
  const FORM_TABS = [
    ['today', 'Home', 'i-home'],
    ['cardio', 'Cardio', 'i-cardio'],
    ['progress', 'Reports', 'i-chart'],
    ['settings', 'Settings', 'i-gear']
  ];
  function formTabs(activeKey) {
    const cur = activeKey || (S.screen === 'workouts' ? 'settings' : S.screen);
    return '<nav class="tabs" aria-label="Main">' +
      FORM_TABS.map(([k, l, i]) =>
        '<button data-a="tab" data-v="' + k + '"' + (cur === k ? ' aria-current="page"' : '') + '>' +
          '<span class="nc">' + ic(i, 22) + '</span>' +
          '<span class="lb">' + l + '</span>' +
        '</button>'
      ).join('') +
      '</nav>';
  }
  window.formTabs = formTabs;

  // Wrap vCardio so its bottom nav uses the 4-tab bar (workout/web/src stays untouched)
  const origVCardio = vCardio;
  window.vCardio = function() {
    return origVCardio().replace(/<nav class="tabs"[\s\S]*?<\/nav>/, formTabs('cardio'));
  };

  // ---------- v2.1.0: Settings Sub-View + Android Back Gesture Navigation ----------
  S.setSub = null;
  S._weditReturn = 'workouts';

  function pushSubHistory(sub) {
    try {
      if (!history.state || history.state.formSub !== sub) {
        history.pushState({ formSub: sub }, '');
      }
    } catch (e) {}
  }

  function returnToSettingsHub() {
    S.screen = 'settings';
    S.setSub = null;
    S.modal = null;
    render();
  }

  function returnFromWEdit() {
    const dest = S._weditReturn === 'settings' ? 'settings' : 'workouts';
    S.screen = dest;
    if (dest === 'settings') S.setSub = null;
    S.modal = null;
    render();
  }

  window.addEventListener('popstate', () => {
    if (S.modal) {
      S.modal = null;
      render();
      return;
    }
    if (S.screen === 'wedit') {
      weLeave(returnFromWEdit);
      if (S.modal === 'mwleave') pushSubHistory('wedit');
      return;
    }
    if (S.screen === 'workouts' || (S.screen === 'settings' && S.setSub)) {
      returnToSettingsHub();
    }
  });

  // Wrap weOpen so entering the workout editor pushes a history entry for Android back gesture
  const origWeOpen = weOpen;
  window.weOpen = function() {
    const r = origWeOpen.apply(this, arguments);
    pushSubHistory('wedit');
    return r;
  };

  // ---------- v2.1.0: Settings Option 1 — Clean Settings Hub & Sub-Views ----------
  function renderSettingsBackBar() {
    return '<div class="fs-sub-top"><button class="fs-back-link" data-a="setback" aria-label="Back to Settings">' +
      ic('i-back', 16) + '<span>Settings</span></button></div>';
  }

  function renderBackupSubView() {
    const im = S.imp;
    return '<div class="scr st fs-sub">' + renderSettingsBackBar() + hdr('Backup &amp; restore') +
      '<div class="card sec"><h2>Export</h2><p class="mut sm" style="margin:2px 0 12px">' + esc(pfPoss(pfName())) + ' Form workouts, history and plan. ' + (S.lastBackup ? 'Last: ' + esc(S.lastBackup) : 'No backup downloaded yet.') + '</p>' +
        '<button class="btn" data-a="xfull">' + ic('i-backup', 22) + 'Export ' + esc(pfPoss(pfName())) + ' data (JSON)</button>' +
        '<div class="g2" style="margin-top:10px"><button class="btn sec sm2" data-a="xplan">Plan only</button><button class="btn sec sm2" data-a="xcsv">CSV · sessions</button></div>' +
        '<button class="btn sec sm2" style="margin-top:10px" data-a="xbody">CSV · body stats</button></div>' +
      '<div class="card sec"><h2>Import &amp; Restore</h2><p class="mut sm" style="margin:2px 0 12px">Import a Form or Buddy JSON backup into <b style="color:#14201A">' + esc(pfPoss(pfName())) + '</b> profile. Nothing changes until you confirm.</p>' +
        '<label class="btn out sm2" style="cursor:pointer">' + ic('i-up', 22) + 'Choose backup file<input type="file" accept="application/json,.json" data-c="impfile" class="sr"></label>' +
        (im ? '<div style="margin-top:14px;background:var(--soft);border-radius:16px;padding:12px"><b>' + esc(im.name) + '</b><div class="sm mut">' + (im.n ? im.n + ' sessions · ' + sd(im.from) + ' → ' + sd(im.to) : 'Plan only') + ' · plan ' + esc(im.pv) + (im.nov ? ' · ' + im.nov + ' overrides' : '') + '</div>' +
          '<div class="seg" style="margin-top:10px"><button data-a="impmode" data-v="merge" aria-pressed="' + (im.mode === 'merge') + '">Merge (default)</button><button data-a="impmode" data-v="replace" aria-pressed="' + (im.mode === 'replace') + '">Replace all</button></div>' +
          '<button class="btn' + (im.mode === 'replace' ? ' red' : '') + '" style="margin-top:12px" data-a="impgo">' + (im.mode === 'replace' ? 'Replace everything…' : 'Import and merge') + '</button></div>' : '') +
      '</div></div>' + formTabs('settings');
  }

  function renderAccountSubView() {
    return '<div class="scr st fs-sub">' + renderSettingsBackBar() + hdr('Account') + pfCard() + '</div>' + formTabs('settings');
  }

  window.vSettings = function() {
    if (S.setSub === 'account') return renderAccountSubView();
    if (S.setSub === 'backup') return renderBackupSubView();

    const days = baseDays();
    const strCount = WDAYS.filter(k => isStrDay(days[k] || {})).length;
    const cardCount = WDAYS.filter(k => !!(days[k] && days[k].cardio)).length;
    const planSummary = strCount + ' strength · ' + cardCount + ' cardio ' + (cardCount === 1 ? 'day' : 'days');
    const profName = pfName() || 'Profile';
    const profCount = PF.list.length || 1;
    const profSub = 'Active profile · ' + profCount + ' ' + (profCount === 1 ? 'profile' : 'profiles');

    const strip = WDAYS.map(k => {
      const d = days[k] || {};
      if (d.cardio) {
        return '<div class="fs-wd car"><b>' + dLbl(k) + '</b><small>Cardio</small></div>';
      }
      if (!isStrDay(d)) {
        return '<div class="fs-wd rest"><b>' + dLbl(k) + '</b><small>Rest</small></div>';
      }
      const lbl = shortN(wlab(d.session));
      return '<div class="fs-wd"><b>' + dLbl(k) + '</b><small' + (lbl.length > 7 ? ' class="lng"' : '') + '>' + esc(lbl) + '</small></div>';
    }).join('');

    return '<div class="scr st fs-hub">' + hdr('Settings') +
      '<div class="fs-sec-lbl">TRAINING</div>' +
      '<div class="card fs-set-card">' +
        '<div class="fs-tr-hd">' +
          '<div class="fs-card-title">Workouts &amp; Plan</div>' +
          '<button class="fs-new-pill" data-a="mwnew">' + ic('i-plus', 15) + '<span>New</span></button>' +
        '</div>' +
        '<div class="fs-card-sub">Week plan · ' + esc(planSummary) + '</div>' +
        '<div class="fs-wstrip" aria-label="Week plan">' + strip + '</div>' +
        '<div class="fs-set-div"></div>' +
        '<button class="fs-set-row" data-a="setsub" data-v="workouts">' +
          '<span class="fs-ico-box">' + ic('i-dumbbell', 20) + '</span>' +
          '<span class="fs-row-txt"><b class="fs-row-t">Manage workouts</b><small class="fs-row-s">' + esc(planSummary) + '</small></span>' +
          '<span class="fs-row-chev">' + ic('i-chev', 18) + '</span>' +
        '</button>' +
      '</div>' +

      '<div class="fs-sec-lbl">ACCOUNT</div>' +
      '<div class="card fs-set-card fs-set-card-tight">' +
        '<button class="fs-set-row" data-a="setsub" data-v="account">' +
          '<span class="fs-av" aria-hidden="true">' + esc(pfInit(profName)) + '</span>' +
          '<span class="fs-row-txt"><b class="fs-row-t">' + esc(profName) + '</b><small class="fs-row-s">' + esc(profSub) + '</small></span>' +
          '<span class="fs-sw-pill">' + ic('i-users', 15) + '<span>Switch</span></span>' +
          '<span class="fs-row-chev">' + ic('i-chev', 18) + '</span>' +
        '</button>' +
      '</div>' +

      '<div class="fs-sec-lbl">DATA</div>' +
      '<div class="card fs-set-card fs-set-card-tight">' +
        '<button class="fs-set-row" data-a="setsub" data-v="backup">' +
          '<span class="fs-ico-box">' + ic('i-backup', 20) + '</span>' +
          '<span class="fs-row-txt"><b class="fs-row-t">Backup &amp; restore</b><small class="fs-row-s">Export or import JSON</small></span>' +
          '<span class="fs-row-chev">' + ic('i-chev', 18) + '</span>' +
        '</button>' +
      '</div>' +
    '</div>' + formTabs('settings');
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

  // Helper: look up any history item (strength, cardio, or body) by key
  function histAnyItem(k) {
    return [...sess(), ...kind('cardio'), ...kind('body')].find(x => x.t + ':' + x.id === k) || null;
  }

  // Override Option 1 Modern Bottom Sheets across ALL dialogs (+ v2.1.0 timeframe picker & history detail sheet)
  window.modal = function() {
    const m = S.modal;
    if (!m) return '';
    if (m === 'rptf') {
      const opts = [
        ['4w', '4W', 'Last 4 weeks'],
        ['12w', '12W', 'Last 12 weeks'],
        ['6m', '6M', 'Last 6 months'],
        ['ytd', 'YTD', 'Year to date · 1 Jan – today'],
        ['all', 'All', 'All time']
      ];
      return formSheet(
        '<h2>Time range</h2><p>Applies across Overview, Exercises and History.</p>' +
        '<div class="fs-tf-list">' + opts.map(([k, short, desc]) =>
          '<button class="fs-tf-opt' + (S.rp.r === k ? ' on' : '') + '" data-a="rpr" data-v="' + k + '" aria-pressed="' + (S.rp.r === k) + '">' +
            '<span><b>' + short + '</b><small>' + desc + '</small></span>' +
            (S.rp.r === k ? ic('i-check', 18) : '') +
          '</button>'
        ).join('') + '</div>' +
        '<button class="fs-sec" style="margin-top:12px" data-a="mkeep" data-af="1">Cancel</button>'
      );
    }
    if (m === 'hdetail') {
      const it = histAnyItem(S.hk);
      if (!it) return '';
      const title = it.t === 'session' ? (snm(it.session) || 'Workout') : it.t === 'cardio' ? (CM[it.mode] || it.mode || 'Cardio') : 'Body check-in';
      const sub = fd(it.date) + ' · ' + histHeadline(it);
      return formSheet(
        '<h2>' + esc(title) + '</h2><p style="margin-bottom:14px">' + esc(sub) + '</p>' +
        '<div class="fs-hdet-body">' + histDetail(it, S.rp.fl.ex) + '</div>' +
        '<div class="fs-stack" style="margin-top:16px">' +
          (it.t !== 'body' ? '<button class="fs-pri" data-a="heditopen">Edit workout</button>' : '') +
          '<button class="fs-sec" data-a="mkeep" data-af="1">Close</button>' +
          (it.t !== 'body' ? '<button class="fs-del" data-a="hdelask">Delete workout</button>' : '') +
        '</div>'
      );
    }
    if (m === 'hedit') {
      return renderHistoryEditSheet();
    }
    if (m === 'askday') {
      const info = selectedDayInfo();
      const day = info.day || {};
      const card = S.ask === 'startcardio';
      const dn = DNF[DOW.indexOf(S.day)];
      const title = card ? ('Log ' + esc(dn) + '’s cardio?') : ('Start ' + esc(dn) + '’s workout?');
      const targetDs = info.isPast ? info.ds : iso(nowDate());
      const sub = info.isPast
        ? (esc(snm(day.session) || (card ? 'Cardio' : 'Workout')) + ' will be logged under ' + esc(fd(targetDs)) + '.')
        : (esc(snm(day.session) || (card ? 'Cardio' : 'Workout')) + ' will be logged under today’s date (' + esc(fd(targetDs)) + ').');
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

  // Override export filenames to Form branding + clean replace-mode month clearing + v2.1.0 actions
  const origActTab = act.tab;
  const origActMwNew = act.mwnew;
  const origActMwOpen = act.mwopen;
  Object.assign(act, {
    tab(v) {
      if (v === 'settings') S.setSub = null;
      else S.setSub = null;
      return origActTab.call(this, v);
    },
    setsub(v) {
      S.modal = null;
      if (v === 'workouts') {
        S.screen = 'workouts';
        S.setSub = null;
        pushSubHistory('workouts');
      } else if (v === 'account' || v === 'backup') {
        S.screen = 'settings';
        S.setSub = v;
        pushSubHistory(v);
      } else {
        S.screen = 'settings';
        S.setSub = null;
      }
      render();
    },
    setback() {
      if (history.state && history.state.formSub) {
        history.back();
        return;
      }
      returnToSettingsHub();
    },
    setv(v) {
      act.setsub(v === 'backup' ? 'backup' : 'account');
    },
    mwnew() {
      S._weditReturn = S.screen === 'settings' ? 'settings' : 'workouts';
      return origActMwNew.apply(this, arguments);
    },
    mwopen(v) {
      S._weditReturn = 'workouts';
      return origActMwOpen.apply(this, arguments);
    },
    mwback() { weLeave(returnFromWEdit); },
    mwdiscard() { weLeave(returnFromWEdit); },
    mwsave() { if (!weSave()) return; S.we = null; returnFromWEdit(); toast('Workout saved'); },
    mwleavesave() { const go = S.mwgo; S.mwgo = null; if (!weSave()) return; S.we = null; S.modal = null; (go || returnFromWEdit)(); toast('Workout saved'); },
    mwleavedisc() { const go = S.mwgo; S.mwgo = null; S.we = null; S.modal = null; (go || returnFromWEdit)(); },
    rptfopen() { S.modal = 'rptf'; render(); },
    rpr(v) { S.rp.r = v; S.rp.sel = {}; if (S.modal === 'rptf') S.modal = null; render(); },
    rpv(v) { S.rp.v = v; S.modal = null; render(); },
    rptr(v) { S.rp.tr = v; delete S.rp.sel.tr; render(); },
    rphsheet(v) { S.hk = v; S.modal = 'hdetail'; render(); },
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
  const formToastText = m => (typeof m === 'string' ? m.replace(/\bBuddy\b/g, 'Form') : m);
  const sharedToast = toast;
  toast = function(m, c, ms) { return sharedToast(formToastText(m), c, ms); };

  // ---------- v2.1.0: horizontal swipe across the 4 top-level tabs ----------
  const SWIPE_TABS = ['today', 'cardio', 'progress', 'settings'];
  const SWIPE_MIN_DX = 60;      // px
  const SWIPE_DOMINANCE = 1.5;  // |dx| must exceed |dy| * 1.5
  let swipeStart = null;

  function swipeBlockedTarget(t) {
    if (!(t instanceof Element)) return true;
    if (t.closest('[data-swipe], .swtrack')) return true;
    if (t.closest('input, textarea, select, [contenteditable]:not([contenteditable="false"])')) return true;
    for (let el = t; el && el !== document.body; el = el.parentElement) {
      const ox = getComputedStyle(el).overflowX;
      if ((ox === 'auto' || ox === 'scroll') && el.scrollWidth > el.clientWidth + 1) return true;
    }
    return false;
  }

  function swipeAllowed() {
    if (SWIPE_TABS.indexOf(S.screen) < 0) return false;          // active workout / Manage workouts / editor
    if (S.screen === 'settings' && S.setSub) return false;       // inside Settings sub-view (Account / Backup)
    if (S.modal) return false;                                   // bottom-sheet modals
    if (document.querySelector('.ov, .bsheet, .dlg, .pfpick')) return false;
    return !!document.querySelector('.tabs');
  }

  document.addEventListener('touchstart', e => {
    swipeStart = null;
    if (e.touches.length !== 1) return;
    if (!swipeAllowed() || swipeBlockedTarget(e.target)) return;
    const t = e.touches[0];
    swipeStart = { x: t.clientX, y: t.clientY, screen: S.screen };
  }, { passive: true, capture: true });

  document.addEventListener('touchmove', e => {
    if (swipeStart && e.touches.length > 1) swipeStart = null;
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
    const j = dx < 0 ? i + 1 : i - 1;
    if (j < 0 || j >= SWIPE_TABS.length) return;
    act.tab(SWIPE_TABS[j]);
    const app = document.getElementById('app');
    if (app) {
      app.classList.remove('fs-swipe-next', 'fs-swipe-prev');
      void app.offsetWidth;
      app.classList.add(dx < 0 ? 'fs-swipe-next' : 'fs-swipe-prev');
    }
  }, { passive: true, capture: true });

  // ---------- v2.1.0: Simplified Reports — Option 1: 3-Way Focused Sub-Tabs ----------
  const TF_LABELS = { '4w': '4W', '12w': '12W', '6m': '6M', 'ytd': 'YTD', 'all': 'All' };

  // v2.2.2: Year to date = local 1 Jan 00:00 of the current year through today (local calendar dates,
  // never UTC). Buckets follow the same weekly / fortnightly steps as the other ranges, aligned to
  // Mondays but clipped to [1 Jan, today] so a prior-year 31 Dec can never leak into the first bucket.
  function makeYtdRange() {
    const nd = nowDate();
    const today = new Date(nd.getFullYear(), nd.getMonth(), nd.getDate());
    const jan1 = new Date(nd.getFullYear(), 0, 1);
    const startIso = iso(jan1), todayIso = iso(today);
    const days = Math.max(1, Math.round((today - jan1) / 864e5) + 1);
    const mode = Math.ceil(days / 7) <= 16 ? 'wk' : 'fn';
    const step = mode === 'fn' ? 14 : 7;
    const buckets = [];
    for (let d = monOf(jan1); d <= today; d = addD(d, step)) {
      const bs = d < jan1 ? jan1 : d;
      let be = addD(d, step - 1);
      if (be > today) be = today;
      const sI = iso(bs), eI = iso(be);
      buckets.push({ s: sI, e: eI, lb: sdY(sI, false), rl: (mode === 'fn' ? '2w ' : 'W/c ') + sdY(sI, false), cur: todayIso >= sI && todayIso <= eI });
    }
    // Elapsed weeks since 1 Jan, never below 1 (sessions/wk is safe on 1–2 Jan).
    const weeks = Math.max(1, Math.round(days / 7));
    return { rk: 'ytd', startIso, endIso: todayIso, todayIso, weeks, spanYr: false, label: sdY(startIso, false) + ' – ' + sdY(todayIso, false), buckets };
  }
  // PRs computed from sessions dated within [from, to] only, so a record set outside the range
  // (e.g. prior-year 31 Dec) never hides or replaces this range's own records.
  function prsWithin(from, to) {
    const saved = DB.logs;
    try {
      DB.logs = saved.filter(l => l && typeof l.date === 'string' && l.date >= from && l.date <= to);
      return allPRs();
    } finally {
      DB.logs = saved;
    }
  }
  function pbTxtWithin(ex, from, to) {
    const saved = DB.logs;
    try {
      DB.logs = saved.filter(l => l && typeof l.date === 'string' && l.date >= from && l.date <= to);
      return pbTxt(ex);
    } finally {
      DB.logs = saved;
    }
  }
  const baseMakeRange = makeRange;
  makeRange = function(rk) { return rk === 'ytd' ? makeYtdRange() : baseMakeRange(rk); };


  function calcDeltaPct(pts) {
    const active = pts.filter(p => p.has && p.v > 0);
    if (active.length < 2) return null;
    const mid = Math.floor(active.length / 2);
    const first = active.slice(0, mid).reduce((a, p) => a + p.v, 0) / mid;
    const second = active.slice(mid).reduce((a, p) => a + p.v, 0) / (active.length - mid);
    if (!(first > 0)) return null;
    const pct = Math.round(((second - first) / first) * 100);
    if (!Number.isFinite(pct)) return null;
    return (pct > 0 ? '+' : pct < 0 ? '−' : '') + Math.abs(pct) + '%';
  }

  function renderOverviewLineChart(pts, ariaLabel) {
    const nonEmpty = pts.filter(p => p.has && p.v > 0);
    if (!nonEmpty.length) {
      return '<div class="empty fs-ov-empty"><span>No data in this range yet</span></div>';
    }
    const W = 358, H = 166, L = 12, R = 12, T = 16, B = 28, pw = W - L - R, ph = H - T - B;
    const n = pts.length;
    const vals = pts.map(p => (p.has && p.v > 0) ? p.v : 0);
    const hi = Math.max(...vals, 1) * 1.16;
    const cx = i => n === 1 ? L + pw / 2 : L + (i / (n - 1)) * pw;
    const yi = v => T + ph - (v / hi) * ph;

    let si = S.rp.sel.tr;
    if (si == null || si < 0 || si >= n) {
      si = n - 1;
      for (let i = n - 1; i >= 0; i--) { if (pts[i].has && pts[i].v > 0) { si = i; break; } }
    }
    const showReadout = S.rp.sel.tr != null && pts[si];

    let g = '<defs><linearGradient id="fs-tr-grad" x1="0" y1="0" x2="0" y2="1">' +
      '<stop offset="0%" stop-color="#04392B" stop-opacity="0.16"/>' +
      '<stop offset="100%" stop-color="#04392B" stop-opacity="0.01"/>' +
      '</linearGradient></defs>';

    for (let k = 0; k <= 3; k++) {
      const y = (T + (ph * k) / 3).toFixed(1);
      g += '<line x1="' + L + '" x2="' + (W - R) + '" y1="' + y + '" y2="' + y + '" stroke="rgba(4,57,43,.09)" stroke-width="1"/>';
    }

    if (n >= 2) {
      const linePts = pts.map((p, i) => cx(i).toFixed(1) + ',' + yi(vals[i]).toFixed(1)).join(' ');
      const areaPts = cx(0).toFixed(1) + ',' + (T + ph).toFixed(1) + ' ' + linePts + ' ' + cx(n - 1).toFixed(1) + ',' + (T + ph).toFixed(1);
      g += '<polygon points="' + areaPts + '" fill="url(#fs-tr-grad)"/>';
      g += '<polyline fill="none" stroke="#04392B" stroke-width="2.6" stroke-linejoin="round" stroke-linecap="round" points="' + linePts + '"/>';
    }

    const hitW = Math.max(22, pw / Math.max(1, n));
    pts.forEach((p, i) => {
      const x = cx(i), y = yi(vals[i]), sel = i === si;
      if (sel) {
        g += '<circle cx="' + x.toFixed(1) + '" cy="' + y.toFixed(1) + '" r="5.5" fill="#FFFFFF" stroke="#04392B" stroke-width="2.6"/>';
      } else if (p.has && p.v > 0) {
        g += '<circle cx="' + x.toFixed(1) + '" cy="' + y.toFixed(1) + '" r="3.6" fill="#FFFFFF" stroke="#04392B" stroke-width="2"/>';
      } else {
        g += '<circle cx="' + x.toFixed(1) + '" cy="' + y.toFixed(1) + '" r="2.6" fill="#FFFFFF" stroke="rgba(4,57,43,.32)" stroke-width="1.6"/>';
      }
      g += '<rect x="' + (x - hitW / 2).toFixed(1) + '" y="' + T + '" width="' + hitW.toFixed(1) + '" height="' + (ph + B) + '" fill="transparent" style="cursor:pointer" data-a="chpick" data-c="tr" data-v="' + i + '"/>';
    });

    // Clean X-axis labels (month labels when spanning >= 2 months, otherwise sparse bucket labels)
    const months = [];
    let lastMo = '';
    pts.forEach((p, i) => {
      const mo = p.s ? MN[dd(p.s).getMonth()] : p.lb;
      if (mo !== lastMo) { months.push({ i, lb: mo }); lastMo = mo; }
    });
    const xTicks = months.length >= 2 && months.length <= 5
      ? months
      : pickXIdxs(n).slice(0, 4).map(i => ({ i, lb: pts[i].lb }));
    xTicks.forEach((tk, idx) => {
      const anc = xTicks.length === 1 ? 'middle' : idx === 0 ? 'start' : idx === xTicks.length - 1 ? 'end' : 'middle';
      const tx = xTicks.length === 1 ? cx(tk.i) : idx === 0 ? L + 4 : idx === xTicks.length - 1 ? W - R - 4 : cx(tk.i);
      g += '<text x="' + tx.toFixed(1) + '" y="' + (H - 6) + '" text-anchor="' + anc + '" class="fs-ch-xl">' + esc(tk.lb) + '</text>';
    });

    return (showReadout ? '<div class="fs-tr-readout"><span class="rpill">' + esc(pts[si].rl) + ' · ' + esc(pts[si].vf) + '</span></div>' : '') +
      '<svg class="ch fs-ov-ch" viewBox="0 0 ' + W + ' ' + H + '" width="100%" role="img" aria-label="' + esc(ariaLabel) + '">' + g + '</svg>';
  }

  function renderReportsOverview(rg) {
    const R = S.rp;
    const allS = sess(), allC = kind('cardio'), allB = kind('body');
    const hiIso = rg.todayIso || rg.endIso;   // YTD ends today; other ranges end on Sunday of this week
    const inS = allS.filter(s => s.date >= rg.startIso && s.date <= hiIso);
    const inC = allC.filter(c => c.date >= rg.startIso && c.date <= hiIso);

    const totSess = inS.length + inC.length;
    const spw = (totSess / rg.weeks).toFixed(1);
    let flSum = 0, flTot = 0;
    inS.forEach(s => {
      ['warmup', 'cooldown'].forEach(k => {
        if (s[k] && s[k].status) {
          flTot++;
          if (s[k].status === 'done') flSum += 1;
          else if (s[k].status === 'partial') flSum += 0.5;
        }
      });
    });
    const flPct = flTot ? Math.round((flSum / flTot) * 100) + '%' : '–';

    // 1. 3 stat tiles
    let h = '<div class="k3 fs-rp-k3">' +
      '<div class="g k"><div class="kt"><span class="ki">' + ic('i-bolt', 14) + '</span><b>' + streak() + '</b></div><small>day streak</small></div>' +
      '<div class="g k"><div class="kt"><span class="ki">' + ic('i-check', 14) + '</span><b>' + spw + '</b></div><small>sessions/wk</small></div>' +
      '<div class="g k"><div class="kt"><span class="ki">' + ic('i-redo', 14) + '</span><b>' + flPct + '</b></div><small>flexibility</small></div>' +
    '</div>';

    // 2. Unified Training chart card (Volume | Sessions | Cardio)
    const trMode = (R.tr === 'sess' || R.tr === 'cardio') ? R.tr : 'vol';
    const trPts = rg.buckets.map(b => {
      const bs = inS.filter(s => s.date >= b.s && s.date <= b.e);
      const bc = inC.filter(c => c.date >= b.s && c.date <= b.e);
      if (trMode === 'sess') {
        const cnt = bs.length + bc.length;
        return { s: b.s, lb: b.lb, rl: b.rl, v: cnt, has: cnt > 0, cur: b.cur, vf: cnt + (cnt === 1 ? ' session' : ' sessions') };
      }
      if (trMode === 'cardio') {
        const mins = Math.round(bc.reduce((a, c) => a + (fin(Number(c.duration_min)) ? Number(c.duration_min) : 0), 0));
        return { s: b.s, lb: b.lb, rl: b.rl, v: mins, has: mins > 0, cur: b.cur, vf: mins + ' min' };
      }
      const vol = Math.round(bs.reduce((a, s) => a + volume(s), 0));
      return { s: b.s, lb: b.lb, rl: b.rl, v: vol, has: vol > 0, cur: b.cur, vf: nf(vol) + ' kg' };
    });

    let headline = '0 kg';
    if (trMode === 'vol') {
      headline = nf(Math.round(inS.reduce((a, s) => a + volume(s), 0))) + ' kg';
    } else if (trMode === 'sess') {
      headline = totSess + (totSess === 1 ? ' session' : ' sessions');
    } else {
      const cMin = Math.round(inC.reduce((a, c) => a + (fin(Number(c.duration_min)) ? Number(c.duration_min) : 0), 0));
      headline = nf(cMin) + ' min';
    }
    const delta = calcDeltaPct(trPts);

    h += '<div class="card fs-rp-card">' +
      '<div class="fs-tr-top">' +
        '<h2>Training</h2>' +
        '<div class="fs-tr-seg" role="tablist" aria-label="Training metric">' +
          '<button data-a="rptr" data-v="vol" aria-pressed="' + (trMode === 'vol') + '">Volume</button>' +
          '<button data-a="rptr" data-v="sess" aria-pressed="' + (trMode === 'sess') + '">Sessions</button>' +
          '<button data-a="rptr" data-v="cardio" aria-pressed="' + (trMode === 'cardio') + '">Cardio</button>' +
        '</div>' +
      '</div>' +
      '<div class="fs-tr-meta">' +
        '<div class="fs-tr-val"><b>' + esc(headline) + '</b>' + (delta ? '<span class="fs-delta">' + esc(delta) + '</span>' : '') + '</div>' +
        '<span class="fs-tr-rng">' + esc(rg.label) + '</span>' +
      '</div>' +
      renderOverviewLineChart(trPts, 'Training ' + trMode + ', ' + rg.rk) +
    '</div>';

    // 3. 2-row Highlights card (Latest PR + Body weight)
    const prs = R.r === 'ytd' ? prsWithin(rg.startIso, hiIso) : allPRs();
    const latestPr = prs.slice().sort((a, b) => (a.date > b.date ? -1 : a.date < b.date ? 1 : 0))[0] || null;
    const prText = latestPr ? ((CAT[latestPr.ex] ? CAT[latestPr.ex][0] : latestPr.ex) + ' · ' + latestPr.val) : 'No PRs yet';

    const wLogs = allB.filter(b => b && b.weight_kg != null && b.weight_kg !== '' && fin(Number(b.weight_kg)));
    const inW = wLogs.filter(b => b.date >= rg.startIso && b.date <= hiIso);
    // YTD shows the latest weigh-in of this year (never a prior-year one); other ranges keep the overall latest.
    const lastW = R.r === 'ytd' ? (inW.length ? inW[inW.length - 1] : null) : (wLogs.length ? wLogs[wLogs.length - 1] : null);
    let bwValHtml = '<b>Log body weight</b>';
    if (lastW) {
      let deltaTxt = '';
      if (inW.length >= 2) {
        const diff = +(Number(inW[inW.length - 1].weight_kg) - Number(inW[0].weight_kg)).toFixed(1);
        const tfLbl = TF_LABELS[R.r] || '12W';
        deltaTxt = ' <span class="fs-bw-d">· ' + (diff > 0 ? '+' : diff < 0 ? '−' : '') + Math.abs(diff) + ' kg in ' + esc(tfLbl) + '</span>';
      }
      bwValHtml = '<b>' + esc(fk(Number(lastW.weight_kg))) + ' kg</b>' + deltaTxt;
    }

    h += '<div class="card fs-hi-card">' +
      '<button class="fs-hi-row" data-a="rpv" data-v="exercises">' +
        '<span class="fs-ico-box">' + ic('i-star', 19) + '</span>' +
        '<span class="fs-hi-txt"><small>Latest PR</small><b>' + esc(prText) + '</b></span>' +
        (latestPr ? '<span class="fs-pr-pill">PR</span>' : '') +
        '<span class="fs-row-chev">' + ic('i-chev', 16) + '</span>' +
      '</button>' +
      '<div class="fs-set-div"></div>' +
      '<button class="fs-hi-row" data-a="bodyopen">' +
        '<span class="fs-ico-box">' + ic('i-cal', 19) + '</span>' +
        '<span class="fs-hi-txt"><small>Body weight</small><span class="fs-hi-bw">' + bwValHtml + '</span></span>' +
        '<span class="fs-row-chev">' + ic('i-chev', 16) + '</span>' +
      '</button>' +
    '</div>';

    return h;
  }

  function renderReportsExercises(rg) {
    const R = S.rp;
    const hiIso = rg.todayIso || rg.endIso;
    const allS = R.r === 'ytd' ? sess().filter(s => s.date >= rg.startIso && s.date <= hiIso) : sess();
    const loggedEx = [];
    for (let i = allS.length - 1; i >= 0; i--) {
      (allS[i].ex || []).forEach(e => {
        if (e && e.ex && CAT[e.ex] && loggedEx.indexOf(e.ex) < 0) loggedEx.push(e.ex);
      });
    }
    const exList = loggedEx.length ? loggedEx : ['pullup'];
    const ex = (R.ex && exList.indexOf(R.ex) >= 0) ? R.ex : exList[0];
    const mDefs = exMetricDefs(ex), m = R.exm[ex] || mDefs[0][0];

    const allExPts = [];
    allS.forEach(s => {
      const e = (s.ex || []).find(x => x.ex === ex);
      if (!e) return;
      const v = exPointVal(ex, e.sets, m);
      if (v == null) return;
      allExPts.push({ date: s.date, x: dd(s.date).getTime(), v, lb: sdY(s.date, rg.spanYr), rl: sdY(s.date, rg.spanYr), vf: fmtExVal(ex, m, v) });
    });
    const exPts = allExPts.filter(p => p.date >= rg.startIso && p.date <= hiIso);
    const hl = [];
    const b0 = baseFor(ex), b0p = b0 && allExPts.find(p => p.date === b0.date);
    if (b0p) hl.push({ y: b0p.v, t: 'baseline ' + b0p.vf });
    let prPt = null;
    exPts.forEach(p => { if (!prPt || p.v > prPt.v) prPt = p; });

    let h = '<div class="card sec"><h2>Exercise progression</h2>' +
      '<div class="mut sm" style="margin:2px 0 8px">' + esc(rg.label) + '</div>' +
      '<select class="in" style="margin:4px 0 8px" data-c="rpex" aria-label="Exercise">' +
        exList.map(k => '<option value="' + esc(k) + '"' + (k === ex ? ' selected' : '') + '>' + esc(CAT[k][0]) + '</option>').join('') +
      '</select>' +
      (mDefs.length === 2
        ? '<div class="seg" style="margin-bottom:6px">' + mDefs.map(([k, l]) => '<button data-a="rpexm" data-ex="' + esc(ex) + '" data-v="' + k + '" aria-pressed="' + (m === k) + '">' + l + '</button>').join('') + '</div>'
        : mDefs.length > 2
          ? '<div class="chips" style="margin-bottom:6px">' + mDefs.map(([k, l]) => '<button class="chip" data-a="rpexm" data-ex="' + esc(ex) + '" data-v="' + k + '" aria-pressed="' + (m === k) + '">' + l + '</button>').join('') + '</div>'
          : '') +
      chart({ cid: 'ex', kind: 'line', pts: exPts, hl, pr: prPt, int: m !== 'maxw', empty: 'No ' + CAT[ex][0] + ' entries in this range yet', a: CAT[ex][0] + ' progression' + (prPt ? ', best ' + prPt.vf : '') }) +
      '<div class="row sm" style="margin-top:8px"><span class="pill">' + ic('i-star', 14) + ' PB ' + (R.r === 'ytd' ? pbTxtWithin(ex, rg.startIso, hiIso) : pbTxt(ex)) + '</span><span class="mut">Last ' + lastTxt(ex) + '</span></div>' +
    '</div>';

    const prs = R.r === 'ytd' ? prsWithin(rg.startIso, hiIso) : allPRs(), shownPrs = R.prAll ? prs : prs.slice(0, 8);
    h += '<div class="card sec"><h2>Personal records</h2>' +
      (prs.length
        ? shownPrs.map(p =>
            '<div class="ex">' + tile(CAT[p.ex] ? CAT[p.ex][4] : 'i-bolt', 38) +
              '<div class="sp"><b>' + esc(CAT[p.ex] ? CAT[p.ex][0] : p.ex) + '</b></div>' +
              '<div style="text-align:right"><b>' + esc(p.val) + '</b><small class="mut" style="display:block;font-size:12px">' + esc(sd(p.date)) + '</small></div>' +
            '</div>'
          ).join('') +
          (prs.length > 8 ? '<button class="btn sec sm2" style="margin-top:10px" data-a="rppr">' + (R.prAll ? 'Show less' : 'Show all (' + prs.length + ')') + '</button>' : '')
        : '<p class="mut sm" style="margin-top:8px">' + (R.r === 'ytd' && allPRs().length ? 'No records set this year yet.' : 'No records yet. Finish a workout to set your first.') + '</p>') +
    '</div>';

    h += readyCard();
    return h;
  }

  function renderReportsHistory(rg) {
    const R = S.rp, fl = R.fl;
    const all = [...sess(), ...kind('cardio'), ...kind('body')]
      .sort((a, b) => a.date > b.date ? -1 : a.date < b.date ? 1 : String(a.id) > String(b.id) ? -1 : 1);
    const hiIso = rg.todayIso || rg.endIso;
    const inRange = R.r === 'all' ? all : all.filter(x => x.date >= rg.startIso && x.date <= hiIso);
    const allEx = [...new Set(sess().flatMap(s => (s.ex || []).map(e => e.ex)))].filter(Boolean);

    let rows = inRange;
    if (fl.t !== 'all') rows = rows.filter(x => x.t === fl.t);
    if ((fl.t === 'all' || fl.t === 'session') && fl.ex) {
      rows = rows.filter(x => x.t === 'session' && (x.ex || []).some(e => e.ex === fl.ex));
    }

    let h = '<div class="chips" role="group" aria-label="Filter by type">' +
      [['all', 'All'], ['session', 'Strength'], ['cardio', 'Cardio'], ['body', 'Body']].map(([k, l]) =>
        '<button class="chip" data-a="rpft" data-v="' + k + '" aria-pressed="' + (fl.t === k) + '">' + l + '</button>'
      ).join('') + '</div>';
    if (fl.t === 'all' || fl.t === 'session') {
      h += '<select class="in" style="margin-top:10px" data-c="rpfex" aria-label="Filter by exercise"><option value="">All exercises</option>' +
        allEx.map(k => '<option value="' + esc(k) + '"' + (fl.ex === k ? ' selected' : '') + '>' + esc(CAT[k] ? CAT[k][0] : k) + '</option>').join('') +
      '</select>';
    }

    if (!rows.length) {
      const msg = !all.length ? 'No history yet' : (fl.ex ? 'Nothing matches' : 'No sessions in this range');
      return h + '<div class="empty"><span>' + esc(msg) + '</span>' +
        ((fl.t !== 'all' || fl.ex) ? '<button class="btn sec" data-a="rpclear">Clear filters</button>' : (R.r !== 'all' && all.length ? '<button class="btn sec" data-a="rpr" data-v="all">Show all time</button>' : '')) +
      '</div>';
    }

    const shown = rows.slice(0, R.n);
    let lastM = '';
    shown.forEach(it => {
      const mKey = (it.date || '').slice(0, 7);
      if (mKey !== lastM) {
        lastM = mKey;
        const d = dd(it.date);
        h += '<div class="cap mhdr">' + esc(MNF[d.getMonth()] + ' ' + d.getFullYear()) + '</div>';
      }
      const key = it.t + ':' + it.id;
      const isBase = isBaseSess(it);
      const ico = it.t === 'session'
        ? (it.ex && it.ex[0] && CAT[it.ex[0].ex] ? CAT[it.ex[0].ex][4] : 'i-bolt')
        : it.t === 'cardio'
          ? (it.mode === 'intervals' ? 'ex-treadmill-run' : 'ex-treadmill')
          : 'i-chart';
      const title = it.t === 'session' ? (snm(it.session) || 'Workout') : it.t === 'cardio' ? (CM[it.mode] || it.mode || 'Cardio') : 'Body check-in';
      const sub = fd(it.date) + ' · ' + (it.t === 'session' ? 'Strength' : it.t === 'cardio' ? 'Cardio' : 'Body');
      h += '<div class="hrow"><button class="hbtn" data-a="rphsheet" data-v="' + esc(key) + '"' + (it.t !== 'body' ? ' data-lp="' + esc(key) + '"' : '') + '>' +
        tile(ico, 32) +
        '<div class="sp" style="min-width:0"><div class="row" style="gap:8px;justify-content:space-between"><b style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">' + esc(title) + '</b><b style="font-size:13px;white-space:nowrap;flex:none">' + esc(histHeadline(it)) + '</b></div>' +
        '<div class="row" style="gap:6px;margin-top:2px"><span class="mut sm">' + esc(sub) + '</span>' + (isBase ? '<span class="badge" style="height:20px;font-size:11px;padding:0 6px">Baseline</span>' : '') + '</div></div>' +
        '<span class="chev">' + ic('i-chev', 18) + '</span></button></div>';
    });
    if (rows.length > R.n) {
      h += '<button class="btn sec" style="margin-top:8px" data-a="rpmore">Load more (' + (rows.length - R.n) + ' left)</button>';
    }
    return h;
  }

  window.vProgress = function() {
    const R = S.rp;
    const rv = (R.v === 'exercises' || R.v === 'history') ? R.v : 'overview';
    const rg = makeRange(R.r);
    const tfLbl = TF_LABELS[R.r] || '12W';
    const tfBtn = '<button class="fs-tf-pill" data-a="rptfopen" aria-haspopup="dialog" aria-label="Time range ' + esc(tfLbl) + '"><span>' + esc(tfLbl) + '</span>' + ic('i-chev', 14, 'i fs-tf-chev') + '</button>';

    return '<div class="scr rp fs-rp">' + hdr('Reports', tfBtn) +
      '<div class="fs-rp-seg" role="tablist" aria-label="Reports view">' +
        '<button data-a="rpv" data-v="overview" aria-pressed="' + (rv === 'overview') + '">Overview</button>' +
        '<button data-a="rpv" data-v="exercises" aria-pressed="' + (rv === 'exercises') + '">Exercises</button>' +
        '<button data-a="rpv" data-v="history" aria-pressed="' + (rv === 'history') + '">History</button>' +
      '</div>' +
      (rv === 'overview' ? renderReportsOverview(rg) : rv === 'exercises' ? renderReportsExercises(rg) : renderReportsHistory(rg)) +
    '</div>' + formTabs('progress');
  };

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
    return '<div class="fs-done-foot">' +
      '<span class="fs-done-msg">' + ic('i-check', 16) + esc(msg || 'Done for today') + '</span>' +
      '<button class="fs-done-rep" data-a="tab" data-v="progress">Reports <span aria-hidden="true">›</span></button>' +
    '</div>';
  }

  function renderCompletedStrengthCard(s, day, k, title, isToday, xf) {
    const loggedExs = Array.isArray(s.ex) ? s.ex : [];
    const sessLbl = snm(s.session || day.session || 'Workout');
    const durMin = Number(s.duration_min) > 0
      ? Math.round(Number(s.duration_min))
      : (Number(s.duration_sec) > 0 ? Math.max(1, Math.round(Number(s.duration_sec) / 60)) : 0);
    const loggedAt = fmtClockTime(s.ended_at || s.logged_at || s.started_at, s.ended_at || s.logged_at ? 0 : s.duration_sec);

    const parts = [loggedExs.length + ' ' + (loggedExs.length === 1 ? 'exercise' : 'exercises')];
    if (durMin > 0) parts.push(durMin + ' min');
    if (loggedAt) parts.push('Logged ' + loggedAt);

    const wuStatus = s.warmup && s.warmup.status;
    const cdStatus = s.cooldown && s.cooldown.status;
    const wuMin = (s.warmup && Number(s.warmup.min) > 0) ? Math.round(Number(s.warmup.min)) : fxMins(day.type || 'upper', 'warmup');
    const cdMin = (s.cooldown && Number(s.cooldown.min) > 0) ? Math.round(Number(s.cooldown.min)) : fxMins(day.type || 'upper', 'cooldown');
    const chipHtml = (lbl, mins, st) => {
      const done = st === 'done' || st === 'partial';
      const skip = st === 'skipped';
      return '<span class="hp-bp fs-mob-chip' + (done ? ' done' : skip ? ' skip' : '') + '">' +
        (done ? ic('i-check', 13) : '') +
        '<span>' + lbl + '</span><small>· ' + (skip ? 'skipped' : mins + ' min') + '</small></span>';
    };

    const heading = isToday ? 'Today’s <em>Session</em>' : title;
    const rows = loggedExs.map(fmtLoggedExRow).join('');
    const footMsg = isToday ? 'Done for today' : 'Completed';

    return '<div class="g hero scard fs-done-card' + xf + '">' +
      '<div class="fs-done-hd">' +
        '<div class="cap">' + esc(sessLbl) + ' · ' + DN[DOW.indexOf(k)] + '</div>' +
        '<span class="fs-done-badge">' + ic('i-check', 12) + 'Completed</span>' +
      '</div>' +
      '<h2>' + heading + '</h2>' +
      '<div class="sm fs-done-sub">' + esc(parts.join(' · ')) + '</div>' +
      '<div class="hp-blocks fs-done-mob">' +
        chipHtml('Warm-up', wuMin, wuStatus) +
        chipHtml('Cool-down', cdMin, cdStatus) +
      '</div>' +
      (rows ? '<div class="hp-rows">' + rows + '</div>' : '') +
      lockedFooter(footMsg) +
    '</div>';
  }

  function renderCompletedCardioCard(c, day, k, title, isToday, xf) {
    const sessLbl = snm(c.session || day.session || 'Cardio');
    const modeLbl = CM[c.mode] || (c.mode === 'intervals' ? 'Intervals' : c.mode === 'easy_walk' ? 'Easy walk' : 'Zone 2 walk');
    const durMin = Number(c.duration_min) > 0 ? Math.round(Number(c.duration_min)) : 0;
    const spd = Number(c.speed_kmh) > 0 ? fk(Number(c.speed_kmh)) + ' km/h' : '';
    const inc = Number.isFinite(Number(c.incline_pct)) ? fk(Number(c.incline_pct)) + '% incline' : '';
    const dist = Number(c.distance_km) > 0
      ? Number(c.distance_km).toFixed(1) + ' km'
      : (Number(c.speed_kmh) > 0 && durMin > 0 ? '≈ ' + (Number(c.speed_kmh) * durMin / 60).toFixed(1) + ' km' : '');
    const subParts = [modeLbl];
    if (durMin > 0) subParts.push(durMin + ' min');
    if (dist) subParts.push(dist);
    const detailSub = [spd, inc].filter(Boolean).join(' · ') || modeLbl;
    const ico = c.mode === 'intervals' ? 'ex-treadmill-run' : 'ex-treadmill';
    const heading = isToday ? 'Today’s <em>Cardio</em>' : title;
    const footMsg = isToday ? 'Done for today' : 'Completed';

    return '<div class="g hero scard fs-done-card fs-done-cardio' + xf + '">' +
      '<div class="fs-done-hd">' +
        '<div class="cap">' + esc(sessLbl) + ' · ' + DN[DOW.indexOf(k)] + '</div>' +
        '<span class="fs-done-badge">' + ic('i-check', 12) + 'Completed</span>' +
      '</div>' +
      '<h2>' + heading + '</h2>' +
      '<div class="sm fs-done-sub">' + esc(subParts.join(' · ')) + '</div>' +
      '<div class="hp-rows">' +
        '<div class="hp-row">' +
          '<span class="hp-ic">' + ic(ico, 23, 'ic') + '</span>' +
          '<div class="hp-main">' +
            '<div class="hp-name">' + esc(modeLbl) + '</div>' +
            '<div class="hp-sub">' + esc(detailSub) + '</div>' +
          '</div>' +
          '<span class="hp-pill fs-done-pill">' + ic('i-check', 12) + esc(durMin ? durMin + ' min' : 'Done') + '</span>' +
        '</div>' +
      '</div>' +
      lockedFooter(footMsg) +
    '</div>';
  }

  // Override vToday to render Option 1 Dark Emerald Completed Card + locked footer + 4-tab bar
  window.vToday = function() {
    const now = nowDate(), todayK = DOW[now.getDay()], k = S.day;
    const wk = planFor(iso(now));
    const day = wk.days[k] || PLAN.days[k] || { session: 'rest', type: 'rest' };
    const isC = !!day.cardio;
    const chg = new Set((wk.diff[k] || []).map(x => x.ex));
    const dr = S.draft;
    const exs = day.exercises || [];
    const wc = weekCells();
    const cell = wc.find(c => c.k === k);
    const dayDs = cell ? cell.ds : iso(now);
    const isToday = k === todayK;
    const daySess = sessForDate(dayDs);
    const dayCardio = cardioForDate(dayDs);
    const rir = wk.deload ? '<div class="sm rir">RIR 2–3 · stay 2–3 reps from failure</div>' : '';

    let h = '<div class="scr today">' + hdr('Home');
    if (dr && !(todayWorkoutLocked() || todayCardioLocked())) {
      h += '<div class="banner" role="alert">' + ic('i-alert', 24) + '<div class="sp"><b>Unfinished ' + esc(snm(dr.wo.session)) + '</b><span class="sm">Saved on this phone · ' + Math.max(1, Math.round((clk() - dr.at) / 60000)) + ' min ago</span></div><button data-a="resume">Resume</button><button class="g" data-a="discard">Discard</button></div>';
    }
    const wd = wc.filter(c => c.st === 'done' || c.st === 'part').length;
    h += '<div class="g wcard"><div class="row"><h2 class="sp" style="font-size:15px">This <em>Week</em></h2><span class="mut sm" style="font-weight:700">' + wd + ' of 5 done</span></div>' + weekHtml(wc) + '</div>';

    const title = isToday ? 'Today’s <em>Workout</em>' : DNF[DOW.indexOf(k)] + '’s <em>Workout</em>';
    const xf = S._daySwap ? ' xf' : '';
    S._daySwap = 0;

    if (daySess) {
      h += renderCompletedStrengthCard(daySess, day, k, title, isToday, xf);
    } else if (isC && dayCardio) {
      h += renderCompletedCardioCard(dayCardio, day, k, title, isToday, xf);
    } else if (isC) {
      const c = day.cardio;
      const logged = cell && (cell.st === 'done' || cell.st === 'part');
      const isPastDay = !isToday && cell && !cell.future;
      const foot = (!isPastDay && todayCardioLocked()) ? lockedFooter('Today’s cardio done') : swSlider('startcardio', 'Log Cardio', 'Log cardio');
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
      const isPastDay = !isToday && cell && !cell.future;
      const foot = (!isPastDay && todayWorkoutLocked()) ? lockedFooter('Today’s workout done') : swSlider('start', 'Start Workout', 'Start workout');
      h += '<div class="g hero scard' + xf + '"><div class="cap">' + esc(snm(day.session)) + ' · ' + DN[DOW.indexOf(k)] + '</div><h2>' + title + '</h2><div class="sm mut">' + exs.length + ' exercises · ~' + (est + wuM + cdM) + ' min</div>' + rir + (bs.length ? '<div style="margin:8px 0 0;display:flex;gap:6px;flex-wrap:wrap">' + bs.map(x => '<span class="badge">' + ic('i-bolt', 14) + CAT[x[0].ex][0].split(' ').slice(-2).join(' ') + ' · ' + x[1].replace('Ready to bump ', '').replace('Ready: ', '') + '</span>').join('') + '</div>' : '') + '<div class="hp-blocks"><button class="hp-bp' + (po.wu ? ' open' : '') + '" data-a="phtg" data-v="wu" aria-expanded="' + !!po.wu + '"><span>Warm-up</span><small>· ' + wuM + ' min</small></button><button class="hp-bp' + (po.cd ? ' open' : '') + '" data-a="phtg" data-v="cd" aria-expanded="' + !!po.cd + '"><span>Cool-down</span><small>· ' + cdM + ' min</small></button></div>' + expBlk('wu', 'Warm-up · ' + wu.length + ' items', wu) + expBlk('cd', 'Cool-down · ' + cd.length + ' stretches', cd) + '<div class="hp-rows">' + rows + '</div>' + foot + '</div>';
    }

    h += todayKpis(wc);
    return h + '</div>' + formTabs('today');
  };

  // Override vWorkouts: Settings -> Manage workouts sub-view with back link, same-day lockout badges, and 4-tab bar
  window.vWorkouts = function() {
    const list = wlist(), days = baseDays();
    const todayK = DOW[nowDate().getDay()];
    const strDone = todayWorkoutLocked(), cardDone = todayCardioLocked();
    const anyDone = strDone || cardDone;
    let h = '<div class="scr mw fs-sub">' + renderSettingsBackBar() + hdr('Workouts', '<button class="newb" data-a="mwnew">' + ic('i-plus', 20) + 'New</button>');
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
    return h + '</div></div>' + formTabs('settings');
  };

  // ---------- v2.2.0: #3 Clean Resume & Active Duration, #4 History Edit & Past-Day Dates, #5 Emerald Hero Recap, #6 Repeat Last & Flex Skip ----------

  function selectedDayInfo() {
    const now = nowDate(), todayK = DOW[now.getDay()], k = S.day || todayK;
    const wc = weekCells();
    const cell = wc.find(c => c.k === k) || null;
    const ds = cell ? cell.ds : iso(now);
    const isToday = k === todayK;
    const isPast = !isToday && !!cell && !cell.future;
    const isFuture = !isToday && !!cell && !!cell.future;
    const wk = planFor(iso(now));
    const day = wk.days[k] || PLAN.days[k] || { session: 'rest', type: 'rest' };
    return { k, ds, isToday, isPast, isFuture, day };
  }

  function isSelectedStrengthLocked() {
    const info = selectedDayInfo();
    if (info.isPast) return !!sessForDate(info.ds);
    return todayWorkoutLocked();
  }

  function isSelectedCardioLocked() {
    const info = selectedDayInfo();
    if (info.isPast) return !!(info.day && info.day.cardio && cardioForDate(info.ds));
    return todayCardioLocked();
  }

  function isDraftLocked(dr) {
    if (!dr || !dr.wo) return todayWorkoutLocked() || todayCardioLocked();
    const ds = dr.wo.startDate || (dr.wo.started ? String(dr.wo.started).slice(0, 10) : todayIsoStr());
    if (ds !== todayIsoStr()) return !!sessForDate(ds);
    return todayWorkoutLocked() || todayCardioLocked();
  }

  // --- #3 Active training duration only + paused resume + original start date ---
  const WORKOUT_SCREENS = new Set(['flex', 'active', 'rest', 'switch', 'final']);

  function isActivelyTraining(w) {
    return !!(w && !w._paused && !document.hidden && S.modal !== 'quit' && WORKOUT_SCREENS.has(S.screen));
  }

  function activeDurationMs(w) {
    if (!w) return 0;
    const base = typeof w._actMs === 'number' && Number.isFinite(w._actMs) ? w._actMs : Math.max(0, clk() - (w.t0 || clk()));
    if (w._actLast != null && isActivelyTraining(w)) {
      const dt = clk() - w._actLast;
      if (dt > 0 && dt < 30000) return base + dt;
    }
    return base;
  }

  function syncActiveTime(w) {
    if (!w) return;
    if (typeof w._actMs !== 'number' || !Number.isFinite(w._actMs)) {
      w._actMs = Math.max(0, clk() - (w.t0 || clk()));
    }
    if (isActivelyTraining(w)) {
      if (w._actLast != null) {
        const dt = clk() - w._actLast;
        if (dt > 0 && dt < 30000) w._actMs += dt;
      }
      w._actLast = clk();
    } else {
      w._actLast = null;
    }
    w.t0 = clk() - w._actMs;
    const el = document.getElementById('el');
    if (el) el.textContent = mmss(w._actMs / 1000);
  }

  setInterval(() => {
    if (S.wo) syncActiveTime(S.wo);
  }, 250);

  document.addEventListener('visibilitychange', () => {
    if (!S.wo) return;
    if (document.hidden) {
      if (S.wo._actLast != null) {
        const dt = clk() - S.wo._actLast;
        if (dt > 0 && dt < 30000) S.wo._actMs = (S.wo._actMs || 0) + dt;
      }
      S.wo._actLast = null;
      S.wo.t0 = clk() - (S.wo._actMs || 0);
      save();
    } else if (isActivelyTraining(S.wo)) {
      S.wo._actLast = clk();
      S.wo.t0 = clk() - (S.wo._actMs || 0);
    }
  });

  window.addEventListener('pagehide', () => {
    if (!S.wo) return;
    if (S.wo._actLast != null) {
      const dt = clk() - S.wo._actLast;
      if (dt > 0 && dt < 30000) S.wo._actMs = (S.wo._actMs || 0) + dt;
    }
    S.wo._actLast = null;
    S.wo.t0 = clk() - (S.wo._actMs || 0);
    save();
  });

  // Suppress beeps while paused so a resumed draft never fires an expired-timer beep
  const origBeep = beep;
  window.beep = function() {
    if (S.wo && S.wo._paused) return;
    return origBeep.apply(this, arguments);
  };

  // Snapshot active duration and remaining timer ms on every draft save
  const origSave = save;
  window.save = function() {
    const w = S.wo;
    if (w) {
      syncActiveTime(w);
      if (S.screen === 'rest' && !w._paused && w.restEnd != null) {
        w._remRest = Math.max(0, w.restEnd - clk());
      }
      if (S.screen === 'switch' && !w._paused && w.swEnd != null) {
        w._remSw = Math.max(0, w.swEnd - clk());
      }
      if (S.screen === 'flex' && !w._paused && w.gEnd != null) {
        w._remG = Math.max(0, w.gEnd - clk());
      }
    }
    return origSave.apply(this, arguments);
  };

  // Override sessionLine so date = original start date (even past midnight) and duration = active time only
  const origSessionLine = sessionLine;
  window.sessionLine = function() {
    const w = S.wo;
    if (w) syncActiveTime(w);
    const ln = origSessionLine.apply(this, arguments);
    if (w) {
      const startDate = w.startDate || (w.started ? String(w.started).slice(0, 10) : iso(nowDate()));
      ln.date = startDate;
      const actSec = Math.max(1, Math.round(activeDurationMs(w) / 1000));
      ln.duration_sec = actSec;
      ln.duration_min = Math.max(1, Math.round(actSec / 60));
      if (w._savedId) ln.id = w._savedId;
    }
    return ln;
  };

  function unpauseWorkout(silent) {
    const w = S.wo;
    if (!w || !w._paused) return;
    w._paused = false;
    w._actLast = clk();
    w.t0 = clk() - (w._actMs || 0);
    if (S.screen === 'rest') {
      const rem = typeof w._pauseRem === 'number' ? w._pauseRem : 0;
      w.restEnd = clk() + Math.max(1000, rem);
      w.beeped = rem <= 0 ? 1 : 0;
      delete w._pauseRem;
    }
    save();
    if (!silent) render();
  }

  function pausedBannerHtml() {
    if (!S.wo || !S.wo._paused) return '';
    return '<div class="fs-pause-bar" role="status" aria-live="polite">' +
      '<span class="fs-pause-txt"><b>Paused</b> · Picked up right where you left off</span>' +
      '<button class="fs-pause-btn" data-a="unpause">Resume</button>' +
    '</div>';
  }

  // --- #4 Helper: persist an updated log record to DB.logs, DB.months, and local FormStore ---
  function updateLogRecord(updated) {
    const idx = DB.logs.findIndex(l => l && l.t === updated.t && l.id === updated.id);
    if (idx >= 0) DB.logs[idx] = updated;
    else DB.logs.push(updated);
    const month = (updated.date || iso(nowDate())).slice(0, 7);
    const monthLines = DB.logs.filter(l => l && (l.date || '').slice(0, 7) === month);
    const ndjson = monthLines.map(l => JSON.stringify(l).replace(/[\r\n]+/g, ' ')).join('\n');
    const p = api.putMonth(month, ndjson);
    DB.months.set(month, { lines: monthLines, bytes: -1 });
    return p;
  }

  function ensureResultSaved() {
    const w = S.wo;
    if (!w) return null;
    w._actLast = null;
    syncActiveTime(w);
    const ln = sessionLine();
    if (!w._savedId) {
      w._savedId = ln.id;
      w._savedDate = ln.date;
      api.post(ln).catch(() => {});
    }
    return ln;
  }

  // Wrap leaveBlock so finishing cool-down auto-saves the session before entering Result
  const origLeaveBlock = leaveBlock;
  window.leaveBlock = function() {
    const w = S.wo;
    const wasCooldown = w && w.blk === 'cooldown';
    const r = origLeaveBlock.apply(this, arguments);
    if (wasCooldown && S.screen === 'result' && S.wo) {
      ensureResultSaved();
    }
    return r;
  };

  // --- #4 History Edit Bottom Sheet ---
  function renderHistoryEditSheet() {
    const he = S.hedit;
    if (!he || !he.orig) return '';
    const it = he.orig;
    if (it.t === 'cardio') {
      const c = he.cardio;
      return formSheet(
        '<h2>Edit Cardio</h2><p style="margin-bottom:14px">' + esc(fd(it.date)) + '</p>' +
        '<div class="fs-hedit-body">' +
          '<div class="fs-he-field"><label>Mode</label><div class="cseg" role="group">' +
            Object.keys(CM).map(k => '<button data-a="hecmode" data-v="' + k + '" aria-pressed="' + (c.mode === k) + '">' + CM[k] + '</button>').join('') +
          '</div></div>' +
          '<div class="fs-he-grid">' +
            '<label class="fs-he-in"><span>Minutes</span><input type="number" inputmode="decimal" step="1" min="1" max="300" data-he="cd_dur" value="' + esc(c.duration_min) + '"></label>' +
            '<label class="fs-he-in"><span>Speed (km/h)</span><input type="number" inputmode="decimal" step="0.5" min="0" max="40" data-he="cd_spd" value="' + esc(c.speed_kmh) + '"></label>' +
            '<label class="fs-he-in"><span>Incline (%)</span><input type="number" inputmode="decimal" step="0.5" min="0" max="30" data-he="cd_inc" value="' + esc(c.incline_pct) + '"></label>' +
            '<label class="fs-he-in"><span>Distance (km)</span><input type="number" inputmode="decimal" step="0.1" min="0" max="100" data-he="cd_dist" value="' + esc(c.distance_km) + '"></label>' +
          '</div>' +
        '</div>' +
        '<div class="fs-row" style="margin-top:16px">' +
          '<button class="fs-sec" data-a="heditcancel">Cancel</button>' +
          '<button class="fs-pri" data-a="heditsave">Save changes</button>' +
        '</div>'
      );
    }

    const title = snm(it.session) || 'Workout';
    let exHtml = '';
    he.ex.forEach((e, ei) => {
      const cat = CAT[e.ex];
      const name = cat ? cat[0] : e.ex;
      const typ = cat ? cat[1] : 'rw';
      const isRw = typ === 'rw';
      const isHold = typ === 'hold';
      exHtml += '<div class="fs-he-ex"><div class="fs-he-exnm">' + esc(name) + '</div>';
      (e.sets || []).forEach((st, si) => {
        const wVal = st.weight_kg != null ? st.weight_kg : '';
        const rVal = isHold ? (st.duration_sec != null ? st.duration_sec : '') : (st.reps != null ? st.reps : '');
        const lr = isSideSet(e, st);
        const repInput = (key, side, val) =>
          '<label class="fs-he-num' + (side ? ' fs-he-side' : '') + '">' +
          (side ? '<small class="fs-he-sd">' + side + '</small>' : '') +
          '<input type="number" inputmode="numeric" step="1" min="0" max="999" data-he="' + key + '" data-ei="' + ei + '" data-si="' + si + '" aria-label="' + esc(name) + ' set ' + (si + 1) + (side ? ' ' + (side === 'L' ? 'left' : 'right') + ' reps' : isHold ? ' seconds' : ' reps') + '" value="' + esc(val) + '">' +
          (side ? '' : '<small>' + (isHold ? 'sec' : 'reps') + '</small>') + '</label>';
        exHtml += '<div class="fs-he-set' + (lr ? ' fs-he-lr' : '') + '">' +
          '<span class="fs-he-slbl">Set ' + (si + 1) + '</span>' +
          (isRw ? '<label class="fs-he-num"><input type="number" inputmode="decimal" step="0.5" min="0" max="500" data-he="w" data-ei="' + ei + '" data-si="' + si + '" aria-label="' + esc(name) + ' set ' + (si + 1) + ' weight kg" value="' + esc(wVal) + '"><small>kg</small></label>' : '') +
          (lr
            ? repInput('rl', 'L', st.reps_l != null ? st.reps_l : (st.reps != null ? st.reps : '')) +
              repInput('rr', 'R', st.reps_r != null ? st.reps_r : (st.reps != null ? st.reps : ''))
            : repInput(isHold ? 'd' : 'r', '', rVal)) +
        '</div>';
      });
      exHtml += '</div>';
    });

    const rateRow = (k, lbl, lo, hi, val) =>
      '<div class="fs-he-rate"><div class="fs-res-lbl">' + lbl + '</div>' +
      '<div class="fs-res-btns" role="group" aria-label="' + lbl + '">' +
        [1, 2, 3, 4, 5].map(n => '<button type="button" data-a="herate" data-k="' + k + '" data-v="' + n + '" aria-pressed="' + (val === n) + '">' + n + '</button>').join('') +
      '</div>' +
      '<div class="fs-res-caps"><span>' + lo + '</span><span>' + hi + '</span></div></div>';

    return formSheet(
      '<h2>Edit ' + esc(title) + '</h2><p style="margin-bottom:12px">' + esc(fd(it.date)) + ' · Update weights, reps or notes</p>' +
      '<div class="fs-hedit-body">' +
        exHtml +
        rateRow('effort_rpe', 'EFFORT (RPE 1–5)', '1 · Easy', '5 · Max effort', he.effort_rpe) +
        rateRow('energy', 'ENERGY (1–5)', '1 · Low', '5 · High', he.energy) +
        '<div class="fs-he-rate"><div class="fs-res-lbl">WORKOUT NOTES</div>' +
          '<textarea class="fs-res-ta" data-he="notes" maxlength="500" placeholder="How did it feel?" aria-label="Workout notes">' + esc(he.notes || '') + '</textarea>' +
        '</div>' +
      '</div>' +
      '<div class="fs-row" style="margin-top:14px">' +
        '<button class="fs-sec" data-a="heditcancel">Cancel</button>' +
        '<button class="fs-pri" data-a="heditsave">Save changes</button>' +
      '</div>'
    );
  }

  // Live input listener for History Edit modal fields
  APP.addEventListener('input', e => {
    const el = e.target;
    if (!el || !el.dataset || !el.dataset.he || !S.hedit) return;
    const k = el.dataset.he;
    if (k === 'notes') {
      S.hedit.notes = el.value;
      return;
    }
    if (k.startsWith('cd_') && S.hedit.cardio) {
      const map = { cd_dur: 'duration_min', cd_spd: 'speed_kmh', cd_inc: 'incline_pct', cd_dist: 'distance_km' };
      S.hedit.cardio[map[k]] = el.value;
      return;
    }
    const ei = parseInt(el.dataset.ei, 10), si = parseInt(el.dataset.si, 10);
    const st = S.hedit.ex[ei] && S.hedit.ex[ei].sets[si];
    if (!st) return;
    if (k === 'w') st.weight_kg = el.value;
    else if (k === 'd') st.duration_sec = el.value;
    else if (k === 'r') st.reps = el.value;
    else if (k === 'rl') st.reps_l = el.value;
    else if (k === 'rr') st.reps_r = el.value;
  });

  // Per-side set (History Edit): logged L/R reps, or a per-side exercise logged as a single reps value
  function isSideSet(e, st) {
    const cat = CAT[e.ex];
    if (cat && cat[1] === 'hold') return false;
    return st.reps_l != null || st.reps_r != null || isLR(e.ex);
  }

  // Strict whole-number check: blank / whitespace / non-integer / out of 0–999 -> null
  function parseRepCount(raw) {
    if (raw == null) return null;
    const s = String(raw).trim();
    if (!/^\d+$/.test(s)) return null;
    const n = Number(s);
    return n >= 0 && n <= 999 ? n : null;
  }

  // --- #5 Post-Workout Summary — Option 1: Emerald Hero Recap ---
  function prevBestExcluding(exId, excludeId) {
    let b = null;
    sess().forEach(s => {
      if (!s || s.id === excludeId) return;
      (s.ex || []).forEach(e => {
        if (e.ex !== exId) return;
        (e.sets || []).forEach(r => {
          if (!r || r.completed === false) return;
          const v = Number(r.duration_sec != null ? r.duration_sec : r.reps);
          const w = wOf(exId, r);
          if (!Number.isFinite(v)) return;
          if (!b || w > b.w || (w === b.w && v > b.v)) b = { w, v };
        });
      });
    });
    return b;
  }

  function sessionNewPRs(ln) {
    const out = [];
    if (!ln || !Array.isArray(ln.ex)) return out;
    ln.ex.forEach(e => {
      const prev = prevBestExcluding(e.ex, ln.id);
      if (!prev) return;
      let top = null;
      (e.sets || []).forEach(r => {
        if (!r || r.completed === false) return;
        const v = Number(r.duration_sec != null ? r.duration_sec : r.reps);
        const w = wOf(e.ex, r);
        if (!Number.isFinite(v)) return;
        if (!top || w > top.w || (w === top.w && v > top.v)) top = { w, v, r };
      });
      if (!top) return;
      if (top.w > prev.w || (top.w === prev.w && top.v > prev.v)) {
        const cat = CAT[e.ex];
        const nm = cat ? cat[0] : e.ex;
        const isHold = cat && cat[1] === 'hold';
        const isRw = cat && cat[1] === 'rw';
        const nSets = (e.sets || []).filter(s => s && s.completed !== false).length;
        const detail = isHold
          ? (Math.round(top.v) + 's')
          : (isRw && top.w > 0 ? (fk(top.w) + ' kg × ' + Math.round(top.v)) : (nSets + '×' + Math.round(top.v) + ' BW'));
        out.push({ ex: e.ex, label: nm + ' · ' + detail });
      }
    });
    return out;
  }

  function sessionVolDelta(ln) {
    const curVol = volume(ln);
    if (!(curVol > 0)) return null;
    const prior = sess()
      .filter(s => s && s.id !== ln.id && s.session === ln.session)
      .sort((a, b) => String(a.date || '').localeCompare(String(b.date || '')))
      .pop();
    if (!prior) return null;
    const prevVol = volume(prior);
    if (!(prevVol > 0)) return null;
    const pct = Math.round(((curVol - prevVol) / prevVol) * 100);
    if (!Number.isFinite(pct) || pct === 0) return null;
    return (pct > 0 ? '+' : '−') + Math.abs(pct) + '%';
  }

  window.vResult = function() {
    const w = S.wo;
    if (!w) return '';
    const ln = sessionLine();
    const sessNm = snm(w.session) || 'Workout';
    const dayIdx = DOW.indexOf(w.day);
    const dayShort = dayIdx >= 0 ? DN[dayIdx].toUpperCase() : String(w.day || '').toUpperCase();
    const exCount = (ln.ex || []).length;
    const setCount = (ln.ex || []).reduce((a, e) => a + (e.sets ? e.sets.length : 0), 0);
    const loggedAt = fmtClockTime(ln.started_at, ln.duration_sec) || fmtClockTime(w.started, ln.duration_sec);
    const durStr = mmss(ln.duration_sec || 0);
    const vol = volume(ln);
    const volDelta = sessionVolDelta(ln);
    const wuSt = (ln.warmup && ln.warmup.status) || 'skipped';
    const cdSt = (ln.cooldown && ln.cooldown.status) || 'skipped';
    const flexDone = wuSt === 'done' && cdSt === 'done';
    const flexSkip = wuSt === 'skipped' && cdSt === 'skipped';
    const flexLabel = flexDone ? (ic('i-check', 16) + '<span>Done</span>') : flexSkip ? '<span>Skipped</span>' : '<span>Partial</span>';
    const prsList = sessionNewPRs(ln);

    const statusChip = (lbl, st) => {
      const ok = st === 'done' || st === 'partial';
      const stTxt = st === 'done' ? 'done' : st === 'partial' ? 'partial' : 'skipped';
      return '<div class="fs-res-chip' + (ok ? ' ok' : ' skip') + '">' +
        (ok ? ic('i-check', 13) : '') +
        '<b>' + lbl + '</b><span>· ' + stTxt + '</span></div>';
    };

    const rateGroup = (k, lbl, lo, hi, val) =>
      '<div class="fs-res-grp">' +
        '<div class="fs-res-lbl">' + lbl + '</div>' +
        '<div class="fs-res-btns" role="group" aria-label="' + lbl + '">' +
          [1, 2, 3, 4, 5].map(n => '<button type="button" data-a="rate" data-k="' + k + '" data-v="' + n + '" aria-pressed="' + (val === n) + '">' + n + '</button>').join('') +
        '</div>' +
        '<div class="fs-res-caps"><span>' + lo + '</span><span>' + hi + '</span></div>' +
      '</div>';

    return '<div class="full fs-res">' +
      '<div class="fs-res-hd">' +
        '<div class="fs-res-htxt">' +
          '<h1>Workout <em>Result</em></h1>' +
          '<div class="fs-res-sub">' + esc(sessNm) + ' · ' + esc(fd(ln.date)) + '</div>' +
        '</div>' +
        '<button class="fs-res-x" data-a="resclose" aria-label="Close workout summary">' + ic('i-x', 22) + '</button>' +
      '</div>' +

      '<div class="fs-res-hero">' +
        '<div class="fs-res-htop">' +
          '<span class="fs-res-eye">' + esc(sessNm.toUpperCase()) + ' · ' + esc(dayShort) + '</span>' +
          '<span class="fs-res-done">' + ic('i-check', 13) + 'Completed</span>' +
        '</div>' +
        '<h2 class="fs-res-title">Session <em>Complete</em></h2>' +
        '<div class="fs-res-meta">' + exCount + ' ' + (exCount === 1 ? 'exercise' : 'exercises') + ' · ' + setCount + ' ' + (setCount === 1 ? 'set' : 'sets') + (loggedAt ? ' · Logged ' + esc(loggedAt) : '') + '</div>' +
        '<div class="fs-res-tiles">' +
          '<div class="fs-res-tile"><b>' + esc(durStr) + '</b><span>duration</span></div>' +
          '<div class="fs-res-tile"><b>' + esc(nf(vol)) + '</b><span class="fs-res-vrow">kg volume' + (volDelta ? '<i class="fs-res-dpill">' + esc(volDelta) + '</i>' : '') + '</span></div>' +
          '<div class="fs-res-tile"><b class="fs-res-flx">' + flexLabel + '</b><span>flexibility</span></div>' +
        '</div>' +
        (prsList.length
          ? '<div class="fs-res-prs"><div class="fs-res-prh">★ ' + prsList.length + ' NEW ' + (prsList.length === 1 ? 'PR' : 'PRS') + '</div>' +
            '<div class="fs-res-prlist">' + prsList.map(p => '<span class="fs-res-prpill">★ ' + esc(p.label) + '</span>').join('') + '</div></div>'
          : '') +
        '<div class="fs-res-chips">' + statusChip('Warm-up', wuSt) + statusChip('Cool-down', cdSt) + '</div>' +
      '</div>' +

      '<div class="fs-res-feel">' +
        '<div class="fs-res-fh"><h3>How did it <em>feel?</em></h3><span>Optional</span></div>' +
        rateGroup('rpe', 'EFFORT (RPE 1–5)', '1 · Easy', '5 · Max effort', w.rpe) +
        rateGroup('energy', 'ENERGY (1–5)', '1 · Low', '5 · High', w.energy) +
        '<div class="fs-res-grp">' +
          '<div class="fs-res-lbl">WORKOUT NOTES</div>' +
          '<textarea id="nt" class="fs-res-ta" data-i="notes" maxlength="500" placeholder="How did it feel?" aria-label="Workout notes">' + esc(w.notes || '') + '</textarea>' +
        '</div>' +
      '</div>' +

      '<button class="fs-res-cta" data-a="finish">Save &amp; Close</button>' +
    '</div>';
  };

  // --- #6 Cardio "Repeat last" chip + past-day target banner ---
  const origVCardioV21 = window.vCardio;
  window.vCardio = function() {
    let html = origVCardioV21();
    const lastCardio = kind('cardio').slice(-1)[0] || null;
    if (lastCardio) {
      const chip = '<button class="fs-repeat-chip" data-a="crepeat" aria-label="Repeat last cardio session">' + ic('i-redo', 14) + '<span>Repeat last</span></button>';
      html = html.replace(/(<div class="hd th"><div class="hl">[\s\S]*?<\/h1><\/div>)/, '$1' + chip);
    }
    if (S.cd && S.cd._targetDate && S.cd._targetDate !== todayIsoStr()) {
      const pill = '<div class="fs-cd-date-pill"><span>Logging for <b>' + esc(fd(S.cd._targetDate)) + '</b></span><button type="button" data-a="cdclear" aria-label="Reset to today">Today</button></div>';
      html = html.replace('<div class="g ccard">', pill + '<div class="g ccard">');
    }
    return html;
  };

  // --- #6 Warm-up / Cool-down top bar: compact "1 of N" counter + subtle "Skip" control ---
  window.gTop = function(w, b, k, n) {
    const pct = Math.round(k / Math.max(1, n) * 100);
    const st = gSteps(w, b)[k];
    const items = blockItems(w, b);
    const ix = st ? Math.max(0, items.indexOf(st.id)) : Math.min(k, Math.max(0, items.length - 1));
    const blkLbl = b === 'warmup' ? 'Warm-up' : 'Cool-down';
    return '<div class="top fs-ftop">' +
      '<span class="setc fs-flex-cnt" aria-label="' + blkLbl + ' ' + (ix + 1) + ' of ' + items.length + '">' + (ix + 1) + ' of ' + items.length + '</span>' +
      '<div class="pbar" role="progressbar" aria-valuenow="' + pct + '" aria-valuemin="0" aria-valuemax="100"><i style="width:' + pct + '%"></i><b>' + pct + '%</b></div>' +
      '<span class="el" id="el">' + mmss(activeDurationMs(w) / 1000) + '</span>' +
      '<button class="fs-flex-skip" data-a="flexskip" aria-label="Skip ' + blkLbl.toLowerCase() + '">Skip</button>' +
      '<button class="xb" data-a="quit" aria-label="Close workout">' + ic('i-x', 24) + '</button>' +
    '</div>';
  };

  // Wrap vFlex, vActive, vRest, vFinal so per-side flex gets compact "1 of N" + Skip, and paused banner shows cleanly
  const origVFlex = vFlex;
  window.vFlex = function() {
    let html = origVFlex.apply(this, arguments);
    const w = S.wo;
    if (w) {
      const b = w.blk, items = blockItems(w, b), st = gSteps(w, b)[w.gi];
      const ix = st ? Math.max(0, items.indexOf(st.id)) : 0;
      const blkLbl = b === 'warmup' ? 'Warm-up' : 'Cool-down';
      // Inject compact step counter + Skip on per-side stretches that render via sideTop
      if (html.indexOf('data-a="flexskip"') < 0) {
        html = html.replace(
          /<button class="xb" data-a="quit"/,
          '<span class="fs-flex-cnt" aria-label="' + blkLbl + ' ' + (ix + 1) + ' of ' + items.length + '">' + (ix + 1) + ' of ' + items.length + '</span>' +
          '<button class="fs-flex-skip" data-a="flexskip" aria-label="Skip ' + blkLbl.toLowerCase() + '">Skip</button>' +
          '<button class="xb" data-a="quit"'
        );
      }
      if (w._paused) {
        html = html.replace('<div class="full">', '<div class="full">' + pausedBannerHtml());
      }
    }
    return html;
  };

  const origVActive = vActive;
  window.vActive = function() {
    let html = origVActive.apply(this, arguments);
    if (S.wo && S.wo._paused) {
      html = html.replace('<div class="full">', '<div class="full">' + pausedBannerHtml());
    }
    return html;
  };

  const origVRest = vRest;
  window.vRest = function() {
    let html = origVRest.apply(this, arguments);
    const w = S.wo;
    if (w && w._paused) {
      const remS = Math.max(0, Math.ceil((w._pauseRem || 0) / 1000));
      html = html.replace(/<div class="cdn" id="rest">[^<]*/, '<div class="cdn" id="rest-paused">' + remS);
      html = html.replace('<div class="full">', '<div class="full">' + pausedBannerHtml());
    }
    return html;
  };

  const origVFinal = vFinal;
  window.vFinal = function() {
    let html = origVFinal.apply(this, arguments);
    if (S.wo && S.wo._paused) {
      html = html.replace('<div class="full">', '<div class="full">' + pausedBannerHtml());
    }
    return html;
  };

  // --- Belt-and-suspenders lockout + Past-day real-date start + Clean Resume + v2.2.0 actions ---
  const LOCK_MSG = 'Today’s workout is already completed';
  const LOCK_CARDIO_MSG = 'Today’s cardio is already completed';
  const PAST_LOCK_MSG = 'That day’s workout is already completed';
  const PAST_CARDIO_LOCK_MSG = 'That day’s cardio is already completed';

  const origStartWorkout = startWorkout;
  window.startWorkout = function() {
    const info = selectedDayInfo();
    if (isSelectedStrengthLocked()) {
      toast(info.isPast ? PAST_LOCK_MSG : LOCK_MSG);
      return;
    }
    const r = origStartWorkout.apply(this, arguments);
    if (S.wo) {
      const nd = nowDate();
      const targetDs = info.isPast ? info.ds : iso(nd);
      S.wo.startDate = targetDs;
      S.wo.id = targetDs.replace(/-/g, '') + '-' + S.wo.session;
      S.wo.started = targetDs + 'T' + p2(nd.getHours()) + ':' + p2(nd.getMinutes()) + ':' + p2(nd.getSeconds()) + '+10:00';
      S.wo._actMs = 0;
      S.wo._actLast = clk();
      S.wo._paused = false;
      S.wo.t0 = clk();
      save();
    }
    return r;
  };

  const origActStart = act.start;
  const origActStartCardio = act.startcardio;
  const origActSliderGo = act.sliderGo;
  const origActAskGo = act.askgo;
  const origActMend = act.mend;
  const origActDone = act.done;
  const origActGready = act.gready;
  const origActGdone = act.gdone;
  const origActNext = act.next;
  const origActFinalgo = act.finalgo;
  const origActHold = act.hold;
  const origActTabV22 = act.tab;

  Object.assign(act, {
    tab(v) {
      if (v === 'cardio' && S.cd) {
        delete S.cd._targetDate;
        delete S.cd._targetSession;
      }
      return origActTabV22.apply(this, arguments);
    },
    start() {
      const info = selectedDayInfo();
      if (isSelectedStrengthLocked()) { toast(info.isPast ? PAST_LOCK_MSG : LOCK_MSG); render(); return; }
      return origActStart.apply(this, arguments);
    },
    startcardio() {
      const info = selectedDayInfo();
      if (isSelectedCardioLocked()) { toast(info.isPast ? PAST_CARDIO_LOCK_MSG : LOCK_CARDIO_MSG); render(); return; }
      const r = origActStartCardio.apply(this, arguments);
      if (S.cd) {
        if (info.isPast) {
          S.cd._targetDate = info.ds;
          S.cd._targetSession = info.day.session || 'cardio_a';
        } else {
          delete S.cd._targetDate;
          delete S.cd._targetSession;
        }
        render();
      }
      return r;
    },
    sliderGo(a) {
      const info = selectedDayInfo();
      if (a === 'start' && isSelectedStrengthLocked()) { toast(info.isPast ? PAST_LOCK_MSG : LOCK_MSG); render(); return; }
      if (a === 'startcardio' && isSelectedCardioLocked()) { toast(info.isPast ? PAST_CARDIO_LOCK_MSG : LOCK_CARDIO_MSG); render(); return; }
      return origActSliderGo.apply(this, arguments);
    },
    askgo() {
      const info = selectedDayInfo();
      if (S.ask === 'start' && isSelectedStrengthLocked()) { S.modal = null; S.ask = null; toast(info.isPast ? PAST_LOCK_MSG : LOCK_MSG); render(); return; }
      if (S.ask === 'startcardio' && isSelectedCardioLocked()) { S.modal = null; S.ask = null; toast(info.isPast ? PAST_CARDIO_LOCK_MSG : LOCK_CARDIO_MSG); render(); return; }
      return origActAskGo.apply(this, arguments);
    },
    resume() {
      if (!S.draft || !S.draft.wo) return;
      if (isDraftLocked(S.draft)) {
        S.draft = null;
        save();
        toast(todayWorkoutLocked() ? LOCK_MSG : LOCK_CARDIO_MSG);
        render();
        return;
      }
      const draftAt = S.draft.at || clk();
      const w = S.draft.wo;
      S.wo = w;
      S.screen = S.draft.screen;
      S.draft = null;
      S.hold = null;

      // Preserve active training time only (never count closed-app / overnight gaps)
      if (typeof w._actMs !== 'number' || !Number.isFinite(w._actMs)) {
        w._actMs = Math.max(0, Math.min(draftAt - (w.t0 || draftAt), 4 * 3600 * 1000));
      }
      w._actLast = null;
      w._paused = true;
      w.t0 = clk() - w._actMs;

      // Resume paused on the exact set/stretch without expired-timer beep or auto-advance
      if (S.screen === 'flex') {
        if (w.gi == null) w.gi = 0;
        w.gph = 'ready';
        w.gEnd = null;
        w.hT0 = null;
      } else if (S.screen === 'switch') {
        if (w.ld === 'g') {
          w.ld = 0; S.screen = 'flex'; w.gph = 'ready';
        } else if (w.ld === 'hold') {
          w.ld = 0; S.screen = 'active';
        } else if (w.gsw) {
          w.gsw = 0; S.screen = 'flex'; w.gph = 'ready';
        } else {
          w.sph = SIDE_ORDER[1]; w.sv = w.s1; S.screen = 'active';
        }
        w.swEnd = null;
      } else if (S.screen === 'rest') {
        if (w.si >= w.steps.length - 1) {
          afterFinalSet();
          w.gph = 'ready';
        } else {
          const rem = typeof w._remRest === 'number'
            ? Math.max(0, w._remRest)
            : Math.max(0, (w.restEnd || draftAt) - draftAt);
          w._pauseRem = rem;
          w.restEnd = clk() + 3600 * 1000; // prevents tick() expiry / beep / auto-advance while paused
          w.beeped = 0;
        }
      }
      save();
      render();
    },
    unpause() {
      unpauseWorkout(false);
    },
    done() {
      if (S.wo && S.wo._paused) unpauseWorkout(true);
      return origActDone.apply(this, arguments);
    },
    gready() {
      if (S.wo && S.wo._paused) unpauseWorkout(true);
      return origActGready.apply(this, arguments);
    },
    gdone() {
      if (S.wo && S.wo._paused) unpauseWorkout(true);
      return origActGdone.apply(this, arguments);
    },
    next() {
      if (S.wo && S.wo._paused) unpauseWorkout(true);
      return origActNext.apply(this, arguments);
    },
    finalgo() {
      if (S.wo && S.wo._paused) unpauseWorkout(true);
      return origActFinalgo.apply(this, arguments);
    },
    hold() {
      if (S.wo && S.wo._paused) unpauseWorkout(true);
      return origActHold.apply(this, arguments);
    },
    flexskip() {
      const w = S.wo;
      if (!w || S.screen !== 'flex') return;
      if (w._paused) unpauseWorkout(true);
      w.gph = 'ready';
      w.gEnd = null;
      w.gsw = 0;
      w.ld = 0;
      w.hT0 = null;
      w[w.blk + 'Skipped'] = true;
      leaveBlock();
      save();
      render();
    },
    mend() {
      const r = origActMend.apply(this, arguments);
      if (S.screen === 'result' && S.wo) {
        ensureResultSaved();
        render();
      }
      return r;
    },
    finish() {
      const w = S.wo;
      if (!w) return;
      const ln = sessionLine();
      const alreadySaved = !!w._savedId;
      S.wo = null;
      S.screen = 'today';
      if (ln.date) {
        const dObj = dd(ln.date);
        if (dObj && !isNaN(dObj.getTime())) S.day = DOW[dObj.getDay()];
      }
      save();
      const req = alreadySaved ? updateLogRecord(ln) : api.post(ln);
      req.then(() => {
        toast(('Saved to Form · ' + snm(ln.session)).replace(/ /g, ' '));
        api.react({ event: 'workout_done', session: ln.session });
      }).catch(err => {
        if (!alreadySaved) DB.logs = DB.logs.filter(x => x !== ln);
        toast('Save failed (' + err.message + ') — not saved to Form', 't503', 5000);
        render();
      });
      render();
    },
    resclose() {
      const w = S.wo;
      if (w) {
        const ln = sessionLine();
        if (w._savedId) {
          updateLogRecord(ln).catch(() => {});
        } else {
          api.post(ln).catch(() => {});
        }
        if (ln.date) {
          const dObj = dd(ln.date);
          if (dObj && !isNaN(dObj.getTime())) S.day = DOW[dObj.getDay()];
        }
      }
      S.wo = null;
      S.modal = null;
      S.screen = 'today';
      save();
      render();
    },
    csave() {
      pulseEl('[data-a="csave"]');
      const c = S.cd, nd = nowDate();
      const targetDs = c._targetDate || iso(nd);
      const dk = DOW[dd(targetDs).getDay()];
      const day = planFor(targetDs).days[dk] || PLAN.days[dk] || { session: 'cardio_a' };
      const sessKey = c._targetSession || day.session;
      const ln = {
        t: 'cardio',
        id: cardioId(targetDs.replace(/-/g, '') + '-' + sessKey),
        date: targetDs,
        session: sessKey,
        mode: c.mode,
        duration_min: +c.duration_min,
        speed_kmh: +c.speed_kmh,
        incline_pct: +c.incline_pct
      };
      if (c.distance_km !== '' && c.distance_km != null) ln.distance_km = +c.distance_km;
      delete c._targetDate;
      delete c._targetSession;
      api.post(ln).then(() => {
        toast('Cardio saved');
        api.react({ event: 'workout_done', session: ln.session });
        render();
      }).catch(err => {
        DB.logs = DB.logs.filter(x => x !== ln);
        toast('Cardio save failed (' + err.message + ')', 't503', 5000);
        render();
      });
      toast('Saving…');
    },
    cdclear() {
      if (S.cd) {
        delete S.cd._targetDate;
        delete S.cd._targetSession;
      }
      render();
    },
    crepeat() {
      const last = kind('cardio').slice(-1)[0];
      if (!last) return;
      initCd();
      S.cd.mode = CM[last.mode] ? last.mode : 'zone2_walk';
      S.cd.duration_min = Number(last.duration_min) || 30;
      S.cd.speed_kmh = Number(last.speed_kmh) || 5.5;
      S.cd.incline_pct = Number(last.incline_pct) || 0;
      S.cd.distance_km = last.distance_km != null && Number.isFinite(Number(last.distance_km)) ? Number(last.distance_km) : '';
      toast('Filled from last cardio');
      render();
    },
    heditopen() {
      const it = histAnyItem(S.hk);
      if (!it || it.t === 'body') return;
      if (it.t === 'cardio') {
        S.hedit = {
          key: S.hk,
          orig: it,
          cardio: {
            mode: CM[it.mode] ? it.mode : 'zone2_walk',
            duration_min: it.duration_min != null ? it.duration_min : 30,
            speed_kmh: it.speed_kmh != null ? it.speed_kmh : 5.5,
            incline_pct: it.incline_pct != null ? it.incline_pct : 0,
            distance_km: it.distance_km != null ? it.distance_km : ''
          }
        };
      } else {
        S.hedit = {
          key: S.hk,
          orig: it,
          ex: clone(it.ex || []),
          effort_rpe: Number(it.effort_rpe) >= 1 ? Math.round(Number(it.effort_rpe)) : null,
          energy: Number(it.energy) >= 1 ? Math.round(Number(it.energy)) : null,
          notes: it.notes || ''
        };
      }
      S.modal = 'hedit';
      render();
    },
    heditcancel() {
      S.hedit = null;
      S.modal = 'hdetail';
      render();
    },
    hecmode(v) {
      if (S.hedit && S.hedit.cardio && CM[v]) {
        S.hedit.cardio.mode = v;
        render();
      }
    },
    herate(v, el) {
      if (!S.hedit) return;
      const k = el.dataset.k, n = +v;
      S.hedit[k] = S.hedit[k] === n ? null : n;
      render();
    },
    heditsave() {
      const he = S.hedit;
      if (!he || !he.orig) return;
      const orig = he.orig;
      if (orig.t === 'cardio') {
        const c = he.cardio;
        const dur = Number(c.duration_min), spd = Number(c.speed_kmh), inc = Number(c.incline_pct);
        if (!Number.isFinite(dur) || dur <= 0 || dur > 600 || !Number.isFinite(spd) || spd < 0 || spd > 50 || !Number.isFinite(inc) || inc < 0 || inc > 40) {
          toast('Check cardio numbers');
          return;
        }
        const updated = Object.assign({}, orig, {
          mode: c.mode,
          duration_min: dur,
          speed_kmh: spd,
          incline_pct: inc
        });
        if (c.distance_km !== '' && c.distance_km != null) {
          const dk = Number(c.distance_km);
          if (!Number.isFinite(dk) || dk < 0 || dk > 200) { toast('Check distance'); return; }
          updated.distance_km = dk;
        } else {
          delete updated.distance_km;
        }
        S.hedit = null;
        S.modal = null;
        updateLogRecord(updated).then(() => toast('Workout updated')).catch(err => toast('Update failed (' + err.message + ')', 't503', 5000));
        render();
        return;
      }

      // Strength session validation & save
      const cleanEx = [];
      for (const e of he.ex) {
        const cat = CAT[e.ex];
        const typ = cat ? cat[1] : 'rw';
        const isRw = typ === 'rw';
        const isHold = typ === 'hold';
        const cleanSets = [];
        for (const st of (e.sets || [])) {
          const sCopy = Object.assign({}, st);
          if (isRw) {
            const wv = Number(st.weight_kg);
            if (!Number.isFinite(wv) || wv < 0 || wv > 500) { toast('Enter a valid weight (0–500 kg)'); return; }
            sCopy.weight_kg = +wv.toFixed(2);
          }
          if (isHold) {
            const dv = Number(st.duration_sec);
            if (!Number.isFinite(dv) || dv < 0 || dv > 999) { toast('Enter valid seconds (0–999)'); return; }
            sCopy.duration_sec = Math.round(dv);
          } else if (isSideSet(e, st)) {
            // Per-side: keep L and R independent; reps = lower of the two
            const l = parseRepCount(st.reps_l != null ? st.reps_l : st.reps);
            const r = parseRepCount(st.reps_r != null ? st.reps_r : st.reps);
            if (l == null || r == null) { toast('Enter valid left and right reps (0–999)'); return; }
            sCopy.reps_l = l;
            sCopy.reps_r = r;
            sCopy.reps = Math.min(l, r);
          } else {
            const rInt = parseRepCount(st.reps);
            if (rInt == null) { toast('Enter valid reps (0–999)'); return; }
            sCopy.reps = rInt;
          }
          cleanSets.push(sCopy);
        }
        cleanEx.push({ ex: e.ex, sets: cleanSets });
      }
      const updated = Object.assign({}, orig, {
        ex: cleanEx,
        effort_rpe: he.effort_rpe || null,
        energy: he.energy || null,
        notes: String(he.notes || '').slice(0, 500)
      });
      S.hedit = null;
      S.modal = null;
      updateLogRecord(updated).then(() => toast('Workout updated')).catch(err => toast('Update failed (' + err.message + ')', 't503', 5000));
      render();
    }
  });

  // ---------- v2.2.1: per-set rep goal = max historical reps for that set index (current profile) ----------
  // Old target() used last session's same set + 1, clamped to the plan range. Now the big "<N> x"
  // indicator and the rest/final-set picker default show the best reps ever logged at that set index
  // across the current profile's saved sessions. No history for that exercise/index -> plan range[0].
  // Hold (timed) exercises keep the old target.
  const isRepEx = ex => !!CAT[ex] && CAT[ex][1] !== 'hold';
  const repNum = v => { if (v == null || v === '') return null; const n = Number(v); return Number.isFinite(n) ? n : null; };
  // Reps of one logged set for side 'l' | 'r' | null (combined). Legacy fallbacks:
  // a side missing reps_l/reps_r uses reps; a combined record without reps uses min(reps_l, reps_r).
  function setRepsFor(x, side) {
    if (side === 'l') return repNum(x.reps_l != null ? x.reps_l : x.reps);
    if (side === 'r') return repNum(x.reps_r != null ? x.reps_r : x.reps);
    if (x.reps != null) return repNum(x.reps);
    const l = repNum(x.reps_l), r = repNum(x.reps_r);
    if (l == null) return r;
    if (r == null) return l;
    return Math.min(l, r);
  }
  // Max reps logged at set index i for exercise ex (side optional). sess() is the current profile's
  // saved, non-deleted sessions, so profiles stay isolated. The session being logged now never counts.
  // Non-positive / invalid / not-completed entries are ignored. Returns null when there is no history.
  function histMaxSetReps(ex, i, side) {
    const curId = S.wo && S.wo.id, today = iso(nowDate());
    let best = null;
    sess().forEach(s => {
      if (s.id === curId || s.date > today) return;
      (s.ex || []).forEach(e => {
        if (!e || e.ex !== ex) return;
        const x = (e.sets || [])[i];
        if (!x || x.completed === false) return;
        const v = setRepsFor(x, side || null);
        if (v == null || v <= 0) return;
        if (best == null || v > best) best = v;
      });
    });
    return best;
  }
  function setGoal(pe, s, side) {
    if (!pe || !CAT[pe.ex] || !isRepEx(pe.ex)) return target(pe, s);
    const m = histMaxSetReps(pe.ex, s, side);
    if (m == null) return Math.max(1, Math.round(Number(pe.reps[0]) || 1));
    return Math.max(1, Math.round(m));
  }
  // Side key ('l'/'r') of the side currently shown on a per-side set page
  const curSideKey = w => String(sideCur(w)).toLowerCase();

  // Per-side set pages: the stepper starts on this side's per-set max (first side at set start,
  // second side after the switch) instead of the old target / matching the first side.
  const origSideReset221 = sideReset;
  window.sideReset = function(w) {
    const r = origSideReset221.apply(this, arguments);
    try {
      if (w && S.wo === w && w.steps && w.steps[w.si]) {
        const st = w.steps[w.si], pe = w.exs[st.e];
        if (sideMode(w, pe)) w.sv = setGoal(pe, st.s, curSideKey(w));
      }
    } catch (e) { /* keep old behaviour on unexpected state */ }
    return r;
  };
  const origAdvanceSwitch221 = advanceSwitch;
  window.advanceSwitch = function() {
    const r = origAdvanceSwitch221.apply(this, arguments);
    const w = S.wo;
    if (w && !w.gsw && S.screen === 'active' && w.steps[w.si]) {
      const st = w.steps[w.si], pe = w.exs[st.e];
      if (sideMode(w, pe) && sideCur(w) === SIDE_ORDER[1]) { w.sv = setGoal(pe, st.s, curSideKey(w)); save(); render(); }
    }
    return r;
  };

  // Non-per-side sets: the default reps written when the set is completed feed the rest / final-set
  // picker, so replace the old target default with this set's goal. doneStep is captured by the tap
  // handler table (act.done) at load, so hook finishSet (called by name) instead, before it records
  // the set and renders the rest / final-set screen.
  const origFinishSet221 = finishSet;
  window.finishSet = function(rec) {
    const w = S.wo;
    if (w && rec && S.screen === 'active' && w.steps[w.si] && !w.finBack) {
      const st = w.steps[w.si], pe = w.exs[st.e];
      if (!sideMode(w, pe) && isRepEx(pe.ex) && rec.reps != null) rec.reps = setGoal(pe, st.s, null);
    }
    return origFinishSet221.apply(this, arguments);
  };

  // Active exercise screen: show this set's goal in the big "<N> x" (or "kg × N") indicator.
  const prevVActive221 = vActive;
  window.vActive = function() {
    let html = prevVActive221.apply(this, arguments);
    const w = S.wo;
    if (!w || S.screen !== 'active' || !w.steps[w.si]) return html;
    const st = w.steps[w.si], pe = w.exs[st.e];
    if (!isRepEx(pe.ex)) return html;
    if (sideActive()) {
      const old = target(pe, st.s), g = setGoal(pe, st.s, curSideKey(w));
      if (old !== g) html = html.replace('Target ' + old + ' reps · this side only', 'Target ' + g + ' reps · this side only');
      // Second side no longer copies the first side's reps, so only say "Matched to" when it really matches.
      if (sideCur(w) === SIDE_ORDER[1] && w.s1 != null && w.sv !== w.s1) {
        html = html.replace('Matched to ' + SIDE_NAME[SIDE_ORDER[0]].toLowerCase() + ': ' + w.s1, 'Target ' + w.sv + ' reps · this side only');
      }
      return html;
    }
    const old = target(pe, st.s), g = setGoal(pe, st.s, null);
    if (old === g) return html;
    if (CAT[pe.ex][1] === 'rw') {
      html = html.replace('<span style="font-size:36px;color:#5B675F">×</span><span>' + old + '</span>', '<span style="font-size:36px;color:#5B675F">×</span><span>' + g + '</span>');
    } else {
      html = html.replace('<div class="tgt"><span>' + old + '</span><small>x</small></div>', '<div class="tgt"><span>' + g + '</span><small>x</small></div>');
    }
    return html;
  };
})();
