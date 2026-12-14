'use strict';
// Shared headless-Chrome launcher for the node E2E / screenshot scripts (box disk rule: leftover Chrome
// profiles once filled the box). Every Chrome gets its OWN temp --user-data-dir. cleanup() kills the whole
// Chrome process group and removes exactly that profile directory; it is idempotent and also runs on process
// exit, so a script that throws before its try/finally (or calls process.exit) still leaves nothing behind.
// Usage:  const chrome = require(process.env.BUDDY_CHROME_HELPER).launchChrome([extra flags]);
//         try { ... } finally { chrome.cleanup(); }
const { spawn } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');

const live = new Set();
function killAndRemove(c) {
  if (c.cleaned) return;
  c.cleaned = true;
  live.delete(c);
  try { process.kill(-c.pid, 'SIGKILL'); } catch (e) { try { c.kill('SIGKILL'); } catch (e2) { /* already gone */ } }
  // Chrome's children can still hold files for a moment after SIGKILL: retry the removal of OUR profile dir only
  try { fs.rmSync(c.profileDir, { recursive: true, force: true, maxRetries: 20, retryDelay: 50 }); } catch (e) { /* reported by the pytest leftover check */ }
}
function launchChrome(extraArgs) {
  const root = process.env.BUDDY_CHROME_PROFILE_ROOT || os.tmpdir();
  const profileDir = fs.mkdtempSync(path.join(root, 'buddy-chrome-'));
  const args = ['--headless=new', '--no-sandbox', '--disable-gpu', '--remote-debugging-port=0', '--user-data-dir=' + profileDir,
    '--no-first-run', '--no-default-browser-check', '--disable-background-networking', '--disable-component-update', '--disable-sync', '--disable-default-apps', '--disable-extensions', '--metrics-recording-only', '--mute-audio'].concat(extraArgs || [], ['about:blank']);
  // detached = own process group, so cleanup() can kill Chrome's helper processes together with the browser
  const chrome = spawn('google-chrome', args, { stdio: ['ignore', 'pipe', 'pipe'], detached: true });
  chrome.profileDir = profileDir;
  chrome.cleanup = () => killAndRemove(chrome);
  live.add(chrome);
  return chrome;
}
process.on('exit', () => { for (const c of [...live]) killAndRemove(c); });
for (const sig of ['SIGINT', 'SIGTERM', 'SIGHUP']) process.on(sig, () => process.exit(128));
module.exports = { launchChrome };
