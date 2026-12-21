#pragma once
// Slice 6: monthly NDJSON log compaction task (Sage phase2/compaction.md). Firmware glue only: the
// rules live in buddy_compact_core.h (host-tested). Rewrites one closed month per run:
//   pass 1  stream the file, index the last line per t:id in PSRAM, quarantine junk
//   pass 2  write <month>.ndjson.tmp in 4 KB chunks (15 ms yield + abort check between chunks)
//   verify  size, '\n' count and CRC32 of the .tmp (up to 3 tries)
//   commit  storeCommitTmp(): orig -> .bak, .tmp -> orig, drop .bak; NVS marker cmp_YYYYMM = new size
// Never runs while serving HTTP recently / in Wi-Fi setup; writes get 503 busy meanwhile.
// The API contract is untouched: /api/log keeps {m,bytes}; a changed size makes the SPA refetch the month.
#include <Preferences.h>
#include "buddy_compact_core.h"

static const uint32_t CMP_TICK_MS = 60000;
static const uint32_t CMP_CHUNK = 4096;
static const uint32_t CMP_STACK = 6144;
static TaskHandle_t g_cmp_task = nullptr;
static volatile uint8_t g_cmp_failures = 0;   // verify/commit failures this boot; 3 => give up until reboot

enum { CMPR_DONE = 0, CMPR_ABORT = 1, CMPR_FAIL = 2 };

static bool cmpAbortNow(uint32_t http0) {
  // Slice 7: an OTA arm (or upload) also aborts a running compaction
  return otaActive() || cmpShouldAbort(g_softap_active, http0, g_http_seq);
}

// Pass 2 + verify. Caller holds g_fs_mutex. Returns CMPR_*.
static int cmpWriteTmp(const char *path, const char *tmp, const CmpEntry *e, uint32_t m, uint32_t outBytes,
                       uint8_t *wbuf, char *line, uint32_t http0) {
  File src = LittleFS.open(path, "r");
  File dst = LittleFS.open(tmp, "w");
  if (!src || !dst) { if (src) src.close(); if (dst) dst.close(); LittleFS.remove(tmp); return CMPR_FAIL; }
  uint32_t fill = 0, crc = 0, total = 0;
  bool ok = true;
  for (uint32_t i = 0; i < m && ok; i++) {
    if (!src.seek(e[i].off) || src.read((uint8_t *)line, e[i].len) != e[i].len) { ok = false; break; }
    line[e[i].len] = '\n';
    uint32_t left = e[i].len + 1u, at = 0;
    while (left && ok) {
      uint32_t k = CMP_CHUNK - fill < left ? CMP_CHUNK - fill : left;
      memcpy(wbuf + fill, line + at, k); fill += k; at += k; left -= k;
      if (fill == CMP_CHUNK) {
        ok = dst.write(wbuf, fill) == fill;
        crc = esp_rom_crc32_le(crc, wbuf, fill); total += fill; fill = 0;
        vTaskDelay(pdMS_TO_TICKS(15));               // let Wi-Fi / httpd / render breathe
        if (cmpAbortNow(http0)) { src.close(); dst.close(); LittleFS.remove(tmp); return CMPR_ABORT; }
      }
    }
  }
  if (ok && fill) { ok = dst.write(wbuf, fill) == fill; crc = esp_rom_crc32_le(crc, wbuf, fill); total += fill; }
  dst.flush(); dst.close(); src.close();
  if (!ok || total != outBytes) { LittleFS.remove(tmp); return CMPR_FAIL; }
  // Verify what actually landed on flash before the original is touched.
  File v = LittleFS.open(tmp, "r");
  if (!v || v.size() != outBytes) { if (v) v.close(); LittleFS.remove(tmp); return CMPR_FAIL; }
  uint32_t vcrc = 0, nl = 0;
  while (v.available()) {
    size_t n = v.read(wbuf, CMP_CHUNK);
    if (!n) break;
    vcrc = esp_rom_crc32_le(vcrc, wbuf, n);
    for (size_t j = 0; j < n; j++) nl += wbuf[j] == '\n';
    if (cmpAbortNow(http0)) { v.close(); LittleFS.remove(tmp); return CMPR_ABORT; }   // N4
  }
  v.close();
  if (vcrc != crc || nl != m) { LittleFS.remove(tmp); return CMPR_FAIL; }
  return CMPR_DONE;
}

// Compacts one month. Caller set g_compacting and holds g_fs_mutex.
static int cmpMonth(const char *pid, const char *mo, uint32_t size, Preferences &nvs, const char *mkey, uint32_t http0) {
  uint32_t t0 = millis();
  char path[40], tmp[48], rejp[40];
  snprintf(path, sizeof(path), "/data/p/%.7s/log/%s.ndjson", pid, mo);
  snprintf(tmp, sizeof(tmp), "%s.tmp", path);
  snprintf(rejp, sizeof(rejp), "/data/p/%.7s/log/%s.rej", pid, mo);
  CmpEntry *idx = (CmpEntry *)heap_caps_malloc(CMP_MAX_LINES * sizeof(CmpEntry), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
  char *line = (char *)heap_caps_malloc(CMP_MAX_LINE + 1, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
  char *rej = (char *)heap_caps_malloc(CMP_REJ_CAP, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
  uint8_t *wbuf = (uint8_t *)heap_caps_malloc(CMP_CHUNK, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
  int res = CMPR_FAIL;
  if (!idx || !line || !rej || !wbuf) { Serial.printf("[compact] %s: skipped, no PSRAM\n", mo); res = CMPR_ABORT; goto out; }
  {
    CmpPass1 s; memset(&s, 0, sizeof(s));
    s.idx = idx; s.cap = CMP_MAX_LINES; s.rej = rej; s.rejCap = CMP_REJ_CAP; s.buf = line;
    File f = LittleFS.open(path, "r");
    if (!f) goto out;
    while (f.available()) {
      size_t n = f.read(wbuf, CMP_CHUNK);
      if (!n) break;
      cmpFeed(&s, (const char *)wbuf, n);
      if (cmpAbortNow(http0)) { f.close(); res = CMPR_ABORT; goto out; }
    }
    f.close();
    cmpFeedEnd(&s);
    if (s.skip == CMP_SKIP_ESCAPED) {   // escaped t/id or key: untouched, recorded as SKIPPED at this size
      char skey[16]; snprintf(skey, sizeof(skey), "s%.6s_%.4s%.2s", pid + 1, mo, mo + 5);   // s<profile no>_YYYYMM
      Serial.printf("[compact] %s: skipped (escaped key) at %lu B, retried if the size changes\n", mo, (unsigned long)size);
      nvs.putUInt(skey, size); res = CMPR_DONE; goto out;
    }
    if (s.skip) {   // too many lines: leave the file alone, remember its size
      Serial.printf("[compact] %s: skipped (too many lines)\n", mo);
      nvs.putUInt(mkey, size); res = CMPR_DONE; goto out;
    }
    uint32_t m = cmpSelect(idx, s.n);
    uint32_t ob = cmpOutBytes(idx, m);
    if (!cmpShouldRewrite(s.lines, s.blanks, s.cr, s.noNl, m, cmpInOrder(idx, m), s.rejects, size, ob)) {
      nvs.putUInt(mkey, size); res = CMPR_DONE; goto out;    // nothing worth a flash write
    }
    for (int attempt = 0; attempt < 3; attempt++) {
      res = cmpWriteTmp(path, tmp, idx, m, ob, wbuf, line, http0);
      if (res != CMPR_FAIL) break;
    }
    if (res != CMPR_DONE) goto out;
    if (!storeCommitTmp(path)) { res = CMPR_FAIL; goto out; }
    if (s.rejLen) {   // quarantine for forensics (never read back by the SPA, never listed by /api/log)
      // N3: append so rejects from earlier runs of this month are kept; capped at CMP_REJ_CAP in total.
      File r = LittleFS.open(rejp, "a");
      if (r) {
        size_t have = r.size();
        if (have < CMP_REJ_CAP) { uint32_t k = cmpRejFit(rej, s.rejLen, (uint32_t)(CMP_REJ_CAP - have)); if (k) r.write((const uint8_t *)rej, k); }   // N7: whole lines
        r.close();
      }
    }
    nvs.putUInt(mkey, ob);
    g_cmp_last_epoch = (uint32_t)time(nullptr);
    g_cmp_saved_bytes = size > ob ? size - ob : 0;
    Serial.printf("[compact] %s: %lu->%lu B, %lu->%lu lines, %lu rejected, %lu ms, stack free %u\n", mo,
                  (unsigned long)size, (unsigned long)ob, (unsigned long)s.lines, (unsigned long)m,
                  (unsigned long)s.rejects, (unsigned long)(millis() - t0), (unsigned)uxTaskGetStackHighWaterMark(nullptr));
  }
out:
  if (idx) heap_caps_free(idx);
  if (line) heap_caps_free(line);
  if (rej) heap_caps_free(rej);
  if (wbuf) heap_caps_free(wbuf);
  return res;
}

static void compactTaskFn(void *) {
  uint32_t http0 = g_http_seq;
  g_compacting = true;   // set before the mutex: new writes get 503 busy, in-flight ones finish first
  if (xSemaphoreTake(g_fs_mutex, pdMS_TO_TICKS(2000)) == pdTRUE) {
    Preferences nvs;
    nvs.begin("cmp", false);
    int32_t today = hudTodayYmd();
    uint32_t total = LittleFS.totalBytes(), used = LittleFS.usedBytes();
    uint32_t freeB = total > used ? total - used : 0;
    // Profiles: scan every profile's log dir; markers carry the profile number (cmp_<n>_YYYYMM, NVS keys
    // <= 15 chars), so one profile's marker never skips another profile's month.
    char pick[8] = ""; uint32_t pickSize = 0; char mkey[16] = ""; char pickProf[8] = "";
    for (int pi = 0; pi < g_prof_n && !pick[0]; pi++) {
    const char *pid = g_profs[pi].id;
    char ldir[40]; profLogDir(pid, ldir, sizeof(ldir));
    File dir = LittleFS.open(ldir);
    if (dir && dir.isDirectory()) {
      File f = dir.openNextFile();
      while (f && !pick[0]) {            // first eligible month; the next tick handles the next one
        String name = f.name();
        uint32_t sz = f.size();
        f.close();
        int slash = name.lastIndexOf('/');
        String base = slash >= 0 ? name.substring(slash + 1) : name;
        if (base.endsWith(".ndjson") && base.length() == 14 && isValidMonthStr(base.substring(0, 7).c_str())) {
          int y = base.substring(0, 4).toInt(), mo = base.substring(5, 7).toInt();
          char key[16]; snprintf(key, sizeof(key), "c%s_%04d%02d", pid + 1, y, mo);
          char skey[16]; snprintf(skey, sizeof(skey), "s%s_%04d%02d", pid + 1, y, mo);
          if (cmpEligible(cmpMonthClosed(y, mo, today), g_time_ok, sz, nvs.getUInt(key, 0), nvs.getUInt(skey, 0), freeB)) {
            memcpy(pick, base.c_str(), 7); pick[7] = '\0'; pickSize = sz; strcpy(mkey, key); strcpy(pickProf, pid);
          }
        }
        if (!pick[0]) f = dir.openNextFile();
      }
      dir.close();
    } else if (dir) dir.close();
    }
    if (pick[0] && !cmpAbortNow(http0)) {
      int r = cmpMonth(pickProf, pick, pickSize, nvs, mkey, http0);
      if (r == CMPR_FAIL) { g_cmp_failures = g_cmp_failures + 1; Serial.printf("[compact] %s: failed, original kept\n", pick); }
      else if (r == CMPR_ABORT) Serial.printf("[compact] %s: aborted (activity), retry later\n", pick);
    }
    nvs.end();
    xSemaphoreGive(g_fs_mutex);
  }
  g_compacting = false;
  g_cmp_task = nullptr;
  vTaskDelete(nullptr);
}

// Called from loop(); checks the trigger at most once a minute and starts the one-shot task.
static void compactTick(uint32_t now, bool overlay, bool reactPending) {
  if (otaActive()) return;   // Slice 7: never start compaction while an update is armed or running
  static uint32_t last = 0;
  if (now - last < CMP_TICK_MS) return;
  last = now;
  if (!g_fs_ok || g_cmp_task) return;
  CmpTrigger t;
  memset(&t, 0, sizeof(t));
  t.softap = g_softap_active;
  t.overlay = overlay;
  t.reactPending = reactPending;
  t.compacting = g_compacting;
  t.timeOk = g_time_ok;
  t.gaveUp = g_cmp_failures >= 3;
  t.msSinceHttp = now - g_last_http_ms;
  t.largestInternal = heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
  t.localMinutes = g_time_ok ? hudLocalFromEpoch((int64_t)time(nullptr)).minutes : -1;
  if (!cmpTriggerOk(&t)) return;
  xTaskCreatePinnedToCore(compactTaskFn, "compact", CMP_STACK, nullptr, 1, &g_cmp_task, 1);
}
