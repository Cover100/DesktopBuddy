// ---------- Form Standalone Local Storage Backend (100% offline on-device) ----------
(function(){
  'use strict';
  window.__FORM_STANDALONE__ = true;

  const LS_KEY = 'form_store_v1';
  const PROF_MAX = 8;
  const MONTH_RE = /^\d{4}-(?:0[1-9]|1[0-2])$/;

  // Pre-seed pairing key so the pairing screen is always skipped on Form.
  try {
    localStorage.setItem('bd_key', 'form-local');
    localStorage.setItem('bd_profiles_seen', '1');
  } catch (e) {}

  function defaultMeta() {
    return { schema_version: 1, device_name: 'Form', units: 'kg', rest_default_s: 60 };
  }

  function defaultState() {
    return {
      v: 1,
      nextId: 2,
      profiles: [{ id: 'p1', name: 'Cody', color: 0, origin: true }],
      data: {
        p1: { plan: {}, meta: defaultMeta(), logs: {} }
      }
    };
  }

  function readRaw() {
    if (window.FormStore && typeof window.FormStore.readState === 'function') {
      try {
        const s = window.FormStore.readState();
        if (s && s.length > 2) return s;
      } catch (e) {}
    }
    try {
      return localStorage.getItem(LS_KEY) || '';
    } catch (e) {
      return '';
    }
  }

  function writeRaw(str) {
    let ok = false;
    if (window.FormStore && typeof window.FormStore.writeState === 'function') {
      try {
        ok = !!window.FormStore.writeState(str);
      } catch (e) {}
    }
    try {
      localStorage.setItem(LS_KEY, str);
      ok = true;
    } catch (e) {}
    return ok;
  }

  function loadState() {
    const raw = readRaw();
    if (raw) {
      try {
        const parsed = JSON.parse(raw);
        if (parsed && typeof parsed === 'object' && Array.isArray(parsed.profiles) && parsed.data && typeof parsed.data === 'object') {
          if (typeof parsed.nextId !== 'number' || parsed.nextId < 1) {
            let mx = 1;
            for (const p of parsed.profiles) {
              const m = /^p(\d+)$/.exec(String(p.id || ''));
              if (m) mx = Math.max(mx, parseInt(m[1], 10) + 1);
            }
            parsed.nextId = mx;
          }
          return parsed;
        }
      } catch (e) {}
    }
    const fresh = defaultState();
    writeRaw(JSON.stringify(fresh));
    return fresh;
  }

  let state = loadState();

  function persist() {
    writeRaw(JSON.stringify(state));
  }

  function etagOf(str) {
    let h = 2166136261 >>> 0;
    for (let i = 0; i < str.length; i++) {
      h ^= str.charCodeAt(i);
      h = Math.imul(h, 16777619) >>> 0;
    }
    return '"' + h.toString(16).padStart(8, '0') + '"';
  }

  function utf8Bytes(str) {
    try { return new TextEncoder().encode(str).length; } catch (e) { return str.length; }
  }

  function jsonResp(obj, status, extraHeaders) {
    const body = typeof obj === 'string' ? obj : JSON.stringify(obj);
    const headers = Object.assign({ 'Content-Type': 'application/json' }, extraHeaders || {});
    return new Response(body, { status: status || 200, headers });
  }

  function textResp(txt, status, contentType) {
    return new Response(txt, {
      status: status || 200,
      headers: { 'Content-Type': contentType || 'text/plain; charset=utf-8' }
    });
  }

  function profileStats(pid) {
    const pd = state.data[pid];
    if (!pd || !pd.logs) return { workouts: 0, last: null };
    const seen = new Set();
    let last = null;
    for (const nd of Object.values(pd.logs)) {
      if (typeof nd !== 'string') continue;
      for (const line of nd.split('\n')) {
        const s = line.trim();
        if (!s) continue;
        try {
          const o = JSON.parse(s);
          if (!o || o.src === 'baseline' || (o.t === 'session' && o.id === '20261213-baseline')) continue;
          if (o.t === 'session' || o.t === 'cardio') {
            seen.add(o.t + ':' + o.id);
            if (typeof o.date === 'string' && (!last || o.date > last)) last = o.date;
          }
        } catch (e) {}
      }
    }
    return { workouts: seen.size, last };
  }

  function profilesPayload() {
    return {
      v: 1,
      max: PROF_MAX,
      profiles: state.profiles.map(p => {
        const st = profileStats(p.id);
        return {
          id: p.id,
          name: p.name,
          color: p.color | 0,
          origin: !!p.origin,
          workouts: st.workouts,
          last: st.last
        };
      })
    };
  }

  function getHeader(headers, name) {
    if (!headers) return '';
    const low = name.toLowerCase();
    if (typeof headers.get === 'function') return headers.get(name) || headers.get(low) || '';
    for (const k of Object.keys(headers)) {
      if (k.toLowerCase() === low) return headers[k] || '';
    }
    return '';
  }

  function profileIdFrom(opts) {
    const h = getHeader(opts && opts.headers, 'X-Buddy-Profile');
    if (h) return h;
    return (state.profiles[0] && state.profiles[0].id) || 'p1';
  }

  function ensureProfileData(pid) {
    if (!state.profiles.some(p => p.id === pid)) return null;
    if (!state.data[pid]) state.data[pid] = { plan: {}, meta: defaultMeta(), logs: {} };
    if (!state.data[pid].logs || typeof state.data[pid].logs !== 'object') state.data[pid].logs = {};
    if (!state.data[pid].meta || typeof state.data[pid].meta !== 'object') state.data[pid].meta = defaultMeta();
    return state.data[pid];
  }

  function handleApi(urlStr, opts) {
    const method = ((opts && opts.method) || 'GET').toUpperCase();
    const u = new URL(urlStr, 'https://appassets.androidplatform.net');
    const path = u.pathname;
    const bodyStr = opts && opts.body != null ? String(opts.body) : '';

    if (path === '/api/ping' || path === '/api/health') {
      return jsonResp({ ok: true });
    }
    if (path === '/api/pair' && method === 'POST') {
      return jsonResp({ ok: true, key: 'form-local' });
    }
    if (path === '/api/time' && method === 'POST') {
      return jsonResp({ ok: true });
    }
    if (path === '/api/status' && method === 'GET') {
      const used = utf8Bytes(JSON.stringify(state));
      return jsonResp({
        ok: true,
        fw: 'form-android-2.0.0',
        time_ok: true,
        rssi: 0,
        fs: { used, total: 6291456 },
        ota: null
      });
    }

    if (path === '/api/profiles') {
      if (method === 'GET') {
        return jsonResp(profilesPayload());
      }
      if (method === 'POST') {
        let req;
        try { req = JSON.parse(bodyStr || '{}'); } catch (e) { return jsonResp({ err: 'bad_json' }, 400); }
        const op = req.op;
        if (op === 'create') {
          if (state.profiles.length >= PROF_MAX) return jsonResp({ err: 'profile_limit' }, 409);
          const nm = String(req.name || '').trim().slice(0, 16);
          if (!nm) return jsonResp({ err: 'bad_name' }, 400);
          const id = 'p' + (state.nextId++);
          const color = (req.color | 0) % 5;
          state.profiles.push({ id, name: nm, color: color < 0 ? 0 : color, origin: false });
          state.data[id] = { plan: {}, meta: defaultMeta(), logs: {} };
          persist();
          return jsonResp(Object.assign({ ok: true, id }, profilesPayload()));
        }
        if (op === 'update' || op === 'rename') {
          const p = state.profiles.find(x => x.id === req.id);
          if (!p) return jsonResp({ err: 'profile_not_found' }, 404);
          const nm = String(req.name || '').trim().slice(0, 16);
          if (!nm) return jsonResp({ err: 'bad_name' }, 400);
          p.name = nm;
          if (req.color != null) p.color = ((req.color | 0) % 5 + 5) % 5;
          persist();
          return jsonResp(Object.assign({ ok: true, id: p.id }, profilesPayload()));
        }
        if (op === 'delete') {
          const idx = state.profiles.findIndex(x => x.id === req.id);
          if (idx < 0) return jsonResp({ err: 'profile_not_found' }, 404);
          state.profiles.splice(idx, 1);
          delete state.data[req.id];
          persist();
          return jsonResp(Object.assign({ ok: true }, profilesPayload()));
        }
        return jsonResp({ err: 'unknown_op' }, 400);
      }
    }

    const pid = profileIdFrom(opts);
    const pd = ensureProfileData(pid);
    if (!pd) return jsonResp({ err: 'profile_not_found' }, 404);

    if (path === '/api/plan') {
      if (method === 'GET') {
        const s = JSON.stringify(pd.plan || {});
        return jsonResp(s, 200, { ETag: etagOf(s) });
      }
      if (method === 'PUT') {
        let p;
        try { p = JSON.parse(bodyStr); } catch (e) { return jsonResp({ err: 'bad_json' }, 400); }
        pd.plan = p;
        persist();
        const s = JSON.stringify(pd.plan);
        return jsonResp({ ok: true }, 200, { ETag: etagOf(s) });
      }
    }

    if (path === '/api/meta') {
      if (method === 'GET') {
        const s = JSON.stringify(pd.meta || defaultMeta());
        return jsonResp(s, 200, { ETag: etagOf(s) });
      }
      if (method === 'PUT') {
        let m;
        try { m = JSON.parse(bodyStr); } catch (e) { return jsonResp({ err: 'bad_json' }, 400); }
        pd.meta = m;
        persist();
        const s = JSON.stringify(pd.meta);
        return jsonResp({ ok: true }, 200, { ETag: etagOf(s) });
      }
    }

    if (path === '/api/log') {
      if (method === 'GET') {
        const out = Object.keys(pd.logs)
          .filter(m => MONTH_RE.test(m) && pd.logs[m] && pd.logs[m].length > 0)
          .sort()
          .map(m => ({ m, bytes: utf8Bytes(pd.logs[m]) }));
        return jsonResp(out);
      }
      if (method === 'DELETE') {
        const t = u.searchParams.get('t') || '';
        const rid = u.searchParams.get('id') || '';
        if (!t || !rid) return jsonResp({ err: 'bad_query' }, 400);
        let dropped = 0;
        for (const m of Object.keys(pd.logs)) {
          const lines = (pd.logs[m] || '').split('\n').filter(Boolean);
          const kept = [];
          for (const ln of lines) {
            let drop = false;
            try {
              const o = JSON.parse(ln);
              if (o && o.id === rid && (o.t === t || (t === 'session' && o.t === 'cardio'))) {
                drop = true;
                dropped++;
              }
            } catch (e) {}
            if (!drop) kept.push(ln);
          }
          if (kept.length) pd.logs[m] = kept.join('\n') + '\n';
          else delete pd.logs[m];
        }
        persist();
        return jsonResp({ ok: true, deleted: dropped });
      }
    }

    const logMatch = /^\/api\/log\/(\d{4}-(?:0[1-9]|1[0-2]))$/.exec(path);
    if (logMatch) {
      const month = logMatch[1];
      if (method === 'GET') {
        const nd = pd.logs[month];
        if (!nd) return textResp('', 404);
        return textResp(nd, 200, 'application/x-ndjson');
      }
      if (method === 'POST') {
        const clean = bodyStr.replace(/[\r\n]+/g, ' ').trim();
        if (!clean) return jsonResp({ err: 'empty' }, 400);
        try { JSON.parse(clean); } catch (e) { return jsonResp({ err: 'bad_json' }, 400); }
        const cur = pd.logs[month] || '';
        pd.logs[month] = (cur && !cur.endsWith('\n') ? cur + '\n' : cur) + clean + '\n';
        persist();
        return jsonResp({ ok: true });
      }
      if (method === 'PUT') {
        const trimmed = bodyStr.trim();
        if (!trimmed) {
          delete pd.logs[month];
        } else {
          pd.logs[month] = trimmed.endsWith('\n') ? trimmed : trimmed + '\n';
        }
        persist();
        return jsonResp({ ok: true });
      }
    }

    return jsonResp({ err: 'not_found' }, 404);
  }

  const origFetch = window.fetch ? window.fetch.bind(window) : null;
  window.fetch = function(input, init) {
    const urlStr = typeof input === 'string' ? input : (input && input.url) || '';
    if (urlStr.startsWith('/api/') || urlStr.includes('://appassets.androidplatform.net/api/')) {
      try {
        return Promise.resolve(handleApi(urlStr, init));
      } catch (e) {
        return Promise.reject(e);
      }
    }
    return origFetch ? origFetch(input, init) : Promise.reject(new Error('Network unavailable'));
  };

  window.__FORM_STORE_API__ = {
    reload() { state = loadState(); return state; },
    dump() { return state; }
  };
})();
