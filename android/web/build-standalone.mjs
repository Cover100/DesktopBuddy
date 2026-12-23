import fs from 'fs';
import path from 'path';
import zlib from 'zlib';
import { fileURLToPath } from 'url';
import { sprite, SYM, ICO } from '../../workout/web/src/sprite.mjs';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(__dirname, '../..');
const srcDir = path.join(rootDir, 'workout', 'web', 'src');
const assetsDir = path.join(rootDir, 'android', 'app', 'src', 'main', 'assets');

const readSrc = f => fs.readFileSync(path.join(srcDir, f), 'utf8');
const readWeb = f => fs.readFileSync(path.join(__dirname, f), 'utf8');

const appFiles = ['data.js', 'plan.js', 'app1.js', 'app2.js', 'app3.js', 'ota.js', 'app4.js', 'profiles.js'];
let app5 = readSrc('app5.js');
const initMarker = '(function init(){';
const initIdx = app5.indexOf(initMarker);
if (initIdx < 0) {
  throw new Error('Could not find init marker in workout/web/src/app5.js');
}

const standaloneApi = readWeb('standalone-api.js');
const standaloneUi = readWeb('standalone-ui.js');
const standaloneCss = readWeb('standalone.css');

// Inject standaloneApi before data.js (intercepts fetch + skips pairing),
// and inject standaloneUi right before init() in app5.js so overrides are active at boot.
let js = [
  standaloneApi,
  ...appFiles.map(readSrc),
  app5.slice(0, initIdx),
  standaloneUi,
  app5.slice(initIdx),
].join('\n');
js = js.replace('//@TEST@', '');

const css = readSrc('style.css') + '\n' + standaloneCss;
const sp = sprite();

const html = '<!doctype html><html lang="en"><head>' +
  '<meta charset="utf-8">' +
  '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">' +
  '<meta name="theme-color" content="#F3F7F3">' +
  '<title>Form</title>' +
  '<link rel="icon" href="data:,">' +
  '<style>' + css + '</style>' +
  '</head><body>' + sp + '<div class="app" id="app"></div><script>' + js + '<\/script></body></html>';

fs.mkdirSync(assetsDir, { recursive: true });
const outPath = path.join(assetsDir, 'index.html');
fs.writeFileSync(outPath, html);
console.log(outPath, 'raw', html.length, 'gzip', zlib.gzipSync(html, { level: 9 }).length, 'symbols', Object.keys(SYM).length, 'icons', Object.keys(ICO).length);
