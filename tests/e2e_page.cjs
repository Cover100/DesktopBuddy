'use strict';
// Generic headless-Chrome page runner for E2E flows and screenshots (own temp profile via chrome_helper.cjs, killed + removed in finally).
//   node tests/e2e_page.cjs <baseUrl> <flow.js> [pinMs] [shotsDir]
// <flow.js> is the body of an async function evaluated IN THE PAGE after pairing (it has T = window.__BUDDY_TEST__ and
// shot(name) -> Promise: with a shotsDir, saves a 360x800 PNG <shotsDir>/<name>.png). It must return 'ok'. Prints E2E_PAGE_OK.
const fs = require('fs');
const { launchChrome } = require(process.env.BUDDY_CHROME_HELPER);
const sleep = ms => new Promise(r => setTimeout(r, ms));
const [baseUrl, flowFile, pinArg, shotsDir] = process.argv.slice(2);
const PIN_MS = Number(pinArg || 1797386400000);
(async () => {
  const chrome = launchChrome();
  let wsUrl = '';
  chrome.stderr.on('data', d => { const m = /DevTools listening on (ws:\/\/[^\s]+)/.exec(d.toString()); if (m) wsUrl = m[1]; });
  try {
    for (let i = 0; !wsUrl && i < 300; i++) await sleep(50);
    if (!wsUrl) throw new Error('Chrome DevTools failed to start');
    const httpBase = wsUrl.replace(/^ws:\/\//, 'http://').replace(/\/devtools\/.*$/, '');
    const page = (await (await fetch(httpBase + '/json')).json()).find(t => t.type === 'page');
    const ws = new WebSocket(page.webSocketDebuggerUrl);
    await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
    let nextId = 1; const pending = new Map(), pageErrors = [];
    const send = (method, params = {}) => new Promise((res, rej) => { const id = nextId++; pending.set(id, { res, rej }); ws.send(JSON.stringify({ id, method, params })); });
    const evalJs = async (expression) => { const r = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true }); if (r.exceptionDetails) throw new Error('JS exception: ' + JSON.stringify(r.exceptionDetails)); return r.result.value; };
    ws.onmessage = async ev => {
      const msg = JSON.parse(ev.data);
      if (msg.method === 'Runtime.exceptionThrown') pageErrors.push(msg.params.exceptionDetails.text + ' ' + JSON.stringify(msg.params.exceptionDetails.exception && msg.params.exceptionDetails.exception.description));
      if (msg.method === 'Runtime.bindingCalled' && msg.params.name === '__shotBinding') {
        const name = msg.params.payload;
        if (shotsDir) { await sleep(120); const r = await send('Page.captureScreenshot', { format: 'png' }); fs.writeFileSync(shotsDir + '/' + name + '.png', Buffer.from(r.data, 'base64')); }
        await send('Runtime.evaluate', { expression: 'window.__shotRes && window.__shotRes[' + JSON.stringify(name) + '] && window.__shotRes[' + JSON.stringify(name) + ']()' });
      }
      if (msg.id && pending.has(msg.id)) { const { res, rej } = pending.get(msg.id); pending.delete(msg.id); if (msg.error) rej(new Error(msg.error.message)); else res(msg.result); }
    };
    await send('Page.enable'); await send('Runtime.enable');
    await send('Runtime.addBinding', { name: '__shotBinding' });
    await send('Emulation.setDeviceMetricsOverride', { width: 360, height: 800, deviceScaleFactor: 2, mobile: true });
    await send('Page.addScriptToEvaluateOnNewDocument', { source: 'window.__BUDDY_TEST__ = Object.assign(window.__BUDDY_TEST__ || {}, { now: () => ' + PIN_MS + ' });' });
    await send('Page.navigate', { url: baseUrl + '/' });
    await sleep(600);
    const loaded = await evalJs("(async () => { const pin = document.querySelector('#pin'); pin.value = '482913'; pin.dispatchEvent(new Event('input', { bubbles: true })); document.querySelector('#pairgo').click();{let c=false;for(let j=0;j<60;j++){const b=document.querySelector('[data-a=pfpick][data-v=p1]');if(b){b.click();c=true;break}await new Promise(r=>setTimeout(r,50))}}" +
      "for (let i = 0; i < 100; i++) { await new Promise(r => setTimeout(r, 50)); if (window.__BUDDY_TEST__.DB.logsLoaded) return true; } return false; })()");
    if (!loaded) throw new Error('Failed to load logs');
    const flow = fs.readFileSync(flowFile, 'utf8');
    const out = await evalJs('(async () => { const T = window.__BUDDY_TEST__; window.__shotRes = {}; const shot = name => new Promise(res => { window.__shotRes[name] = res; window.__shotBinding(name); });' + flow + '\n})()');
    if (out !== 'ok') throw new Error('Flow failed: ' + out);
    if (pageErrors.length) throw new Error('Page errors: ' + pageErrors.join('; '));
    console.log('E2E_PAGE_OK');
    ws.close();
  } finally { chrome.cleanup(); }
})().catch(e => { console.error(e); process.exit(1); });
