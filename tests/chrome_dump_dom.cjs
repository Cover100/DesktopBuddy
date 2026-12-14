'use strict';
// node tests/chrome_dump_dom.cjs <url> [settle-ms]: prints the page's DOM (document.documentElement.outerHTML) after load.
// Replaces "google-chrome --dump-dom", which never exits when Chrome runs with its own fresh --user-data-dir.
const { launchChrome } = require(process.env.BUDDY_CHROME_HELPER);
const sleep = ms => new Promise(r => setTimeout(r, ms));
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
    let id = 1; const pending = new Map();
    ws.onmessage = ev => { const m = JSON.parse(ev.data); if (m.id && pending.has(m.id)) { pending.get(m.id)(m.result); pending.delete(m.id); } };
    const send = (method, params = {}) => new Promise(res => { const i = id++; pending.set(i, res); ws.send(JSON.stringify({ id: i, method, params })); });
    await send('Page.enable');
    await send('Page.navigate', { url: process.argv[2] });
    await sleep(Number(process.argv[3] || 800));
    const r = await send('Runtime.evaluate', { expression: 'document.documentElement.outerHTML', returnByValue: true });
    process.stdout.write(r.result.value);
    ws.close();
  } finally { chrome.cleanup(); }
})().catch(e => { console.error(e); process.exit(1); });
