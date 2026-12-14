#pragma once
// LittleFS storage layer for Desktop Buddy Workout Tracker (architecture.md §8, §10).
// Mounts strictly by partition label "spiffs" (6 MB LittleFS in esp_sr_16 partition table).
// Atomic writes via .tmp -> .bak rename + boot recovery; CRC32 ETags; zero JSON parsing.

#include <Arduino.h>
#include <LittleFS.h>
#include <esp_rom_crc.h>
#include <freertos/semphr.h>
#include <esp_heap_caps.h>
#include "buddy_compact_core.h"   // line filter for history delete + seed cleanup (host-tested)

static const size_t MAX_PLAN_BYTES = 64 * 1024;
static const size_t MAX_META_BYTES = 8 * 1024;
static const size_t MAX_LOG_LINE_BYTES = 8 * 1024;
static const size_t MAX_LOG_MONTH_PUT_BYTES = 256 * 1024;

static SemaphoreHandle_t g_fs_mutex = nullptr;
static bool g_fs_ok = false;
static void storeDropSeedLines();

static inline bool isValidMonthStr(const char *m) {
  if (!m || strlen(m) != 7) return false;
  for (int i = 0; i < 7; i++) {
    if (i == 4) { if (m[i] != '-') return false; }
    else if (m[i] < '0' || m[i] > '9') return false;
  }
  int mo = (m[5] - '0') * 10 + (m[6] - '0');
  return mo >= 1 && mo <= 12;
}

static void formatCrc32Hex(uint32_t crc, char out[11]) {
  snprintf(out, 11, "\"%08lx\"", (unsigned long)crc);
}

static bool computeFileEtag(const char *path, char out[11]) {
  File f = LittleFS.open(path, "r");
  if (!f) {
    formatCrc32Hex(0, out);
    return false;
  }
  uint32_t crc = 0;
  uint8_t buf[512];
  while (f.available()) {
    size_t n = f.read(buf, sizeof(buf));
    if (n > 0) crc = esp_rom_crc32_le(crc, buf, n);
  }
  f.close();
  formatCrc32Hex(crc, out);
  return true;
}

static void recoverDir(const char *dirPath) {
  File dir = LittleFS.open(dirPath);
  if (!dir || !dir.isDirectory()) return;
  File f = dir.openNextFile();
  while (f) {
    String name = f.name();
    f.close();
    String full = name.startsWith("/") ? name : (String(dirPath) + "/" + name);
    if (full.endsWith(".tmp")) {
      Serial.printf("[fs] removing stale tmp: %s\n", full.c_str());
      LittleFS.remove(full);
    } else if (full.endsWith(".bak")) {
      String orig = full.substring(0, full.length() - 4);
      if (!LittleFS.exists(orig)) {
        Serial.printf("[fs] restoring bak -> %s\n", orig.c_str());
        LittleFS.rename(full, orig);
      } else {
        LittleFS.remove(full);
      }
    }
    f = dir.openNextFile();
  }
  dir.close();
}

static bool storeInit(bool allowFirstFormat) {
  if (!g_fs_mutex) g_fs_mutex = xSemaphoreCreateMutex();
  // Mount strictly by partition label "spiffs" (architecture.md §3, §8).
  // Never auto-format on transient mount failure once data has been initialized.
  g_fs_ok = LittleFS.begin(false, "/fs", 8, "spiffs");
  if (!g_fs_ok && allowFirstFormat) {
    Serial.println("[fs] First-boot format of LittleFS partition 'spiffs'...");
    g_fs_ok = LittleFS.begin(true, "/fs", 8, "spiffs");
  }
  if (!g_fs_ok) {
    Serial.println("[fs] ERROR: LittleFS mount failed on label 'spiffs'");
    return false;
  }
  if (!LittleFS.exists("/data")) LittleFS.mkdir("/data");
  if (!LittleFS.exists("/data/log")) LittleFS.mkdir("/data/log");
  recoverDir("/data");
  recoverDir("/data/log");

  // Ensure default meta.json exists
  if (!LittleFS.exists("/data/meta.json")) {
    File f = LittleFS.open("/data/meta.json", "w");
    if (f) {
      f.print("{\"schema_version\":1,\"units\":\"kg\",\"device_name\":\"Desktop Buddy\"}");
      f.close();
    }
  }
  // Ensure empty plan.json exists (SPA seeds default plan on first load if empty)
  if (!LittleFS.exists("/data/plan.json")) {
    File f = LittleFS.open("/data/plan.json", "w");
    if (f) {
      f.print("{}");
      f.close();
    }
  }
  storeDropSeedLines();   // Part A: old seeded baseline records go away once, idempotently
  Serial.printf("[fs] LittleFS 'spiffs' ready: used %u / total %u bytes\n",
                (unsigned)LittleFS.usedBytes(), (unsigned)LittleFS.totalBytes());
  return true;
}

// Shared atomic commit (storeWriteAtomic + Slice 6 compaction): <path>.tmp is already written and
// verified by the caller, who holds g_fs_mutex. orig -> .bak, .tmp -> orig, then drop .bak.
// A power cut at any step is repaired by recoverDir() at boot (compaction.md §5 crash table).
static bool storeCommitTmp(const char *path) {
  String sPath(path);
  String tmpPath = sPath + ".tmp";
  String bakPath = sPath + ".bak";
  bool hadOrig = LittleFS.exists(sPath);
  if (hadOrig) {
    LittleFS.remove(bakPath);
    if (!LittleFS.rename(sPath, bakPath)) {
      LittleFS.remove(tmpPath);
      return false;
    }
  }
  if (!LittleFS.rename(tmpPath, sPath)) {
    if (hadOrig) LittleFS.rename(bakPath, sPath);
    LittleFS.remove(tmpPath);
    return false;
  }
  if (hadOrig) LittleFS.remove(bakPath);
  return true;
}

// Atomic write: write .tmp -> flush/close -> rename target to .bak -> rename .tmp to target -> remove .bak
static bool storeWriteAtomic(const char *path, const uint8_t *data, size_t len, char etagOut[11]) {
  if (!g_fs_ok) return false;
  String sPath(path);
  String tmpPath = sPath + ".tmp";

  File f = LittleFS.open(tmpPath, "w");
  if (!f) return false;
  size_t written = f.write(data, len);
  f.flush();
  f.close();
  if (written != len) {
    LittleFS.remove(tmpPath);
    return false;
  }

  if (!storeCommitTmp(path)) return false;

  if (etagOut) {
    uint32_t crc = esp_rom_crc32_le(0, data, len);
    formatCrc32Hex(crc, etagOut);
  }
  return true;
}

static bool storeAppendLogLine(const char *month, const uint8_t *line, size_t len) {
  if (!g_fs_ok || !isValidMonthStr(month) || len == 0 || len > MAX_LOG_LINE_BYTES) return false;
  // Reject embedded newlines (NDJSON invariant: one compact JSON object per line)
  for (size_t i = 0; i < len; i++) {
    if (line[i] == '\n' || line[i] == '\r') return false;
  }
  // Guard against torn NDJSON lines when flash is nearly full
  size_t total = LittleFS.totalBytes();
  size_t used = LittleFS.usedBytes();
  if (total <= used || (total - used) < (len + 4096u)) return false;
  char path[40];
  snprintf(path, sizeof(path), "/data/log/%s.ndjson", month);
  // Hale PR #6 M1: a month restored from an older backup can end without '\n'; start a new line first,
  // otherwise the appended record is glued onto the last one and both are lost to the SPA.
  bool needNl = false;
  if (LittleFS.exists(path)) {
    File r = LittleFS.open(path, "r");
    if (r && r.size() > 0 && r.seek(r.size() - 1)) needNl = r.read() != '\n';
    if (r) r.close();
  }
  File f = LittleFS.open(path, "a");
  if (!f) return false;
  if (needNl && f.write((const uint8_t *)"\n", 1) != 1) { f.close(); return false; }
  size_t w1 = f.write(line, len);
  size_t w2 = f.write((const uint8_t *)"\n", 1);
  f.flush();
  f.close();
  return (w1 == len && w2 == 1);
}

static String storeListMonthsJson() {
  String out = "[";
  if (!g_fs_ok) return "[]";
  File dir = LittleFS.open("/data/log");
  if (!dir || !dir.isDirectory()) return "[]";
  bool first = true;
  File f = dir.openNextFile();
  while (f) {
    String name = f.name();
    size_t sz = f.size();
    f.close();
    int slash = name.lastIndexOf('/');
    String base = slash >= 0 ? name.substring(slash + 1) : name;
    if (base.endsWith(".ndjson") && base.length() == 14) {
      String mo = base.substring(0, 7);
      if (isValidMonthStr(mo.c_str())) {
        if (!first) out += ",";
        first = false;
        out += "{\"m\":\"";
        out += mo;
        out += "\",\"bytes\":";
        out += String((unsigned long)sz);
        out += "}";
      }
    }
    f = dir.openNextFile();
  }
  dir.close();
  out += "]";
  return out;
}

// ---- History delete + seed cleanup: atomic line-filter rewrite of month files ----
// Same commit path as storeWriteAtomic and compaction: write + verify <path>.tmp, then storeCommitTmp()
// (orig -> .bak, .tmp -> orig, drop .bak). A power cut at any point leaves the old file or the new one;
// recoverDir() at boot drops a stale .tmp and restores a lone .bak. Every caller holds g_fs_mutex, the
// same lock as append, PUT, month reads (backup export) and the compaction task.

struct StoreEmitCtx { File *f; uint32_t crc; };
static int storeEmitLine(const char *l, size_t n, void *ctx) {
  StoreEmitCtx *c = (StoreEmitCtx *)ctx;
  if (n && c->f->write((const uint8_t *)l, n) != n) return 0;
  if (c->f->write((const uint8_t *)"\n", 1) != 1) return 0;
  c->crc = esp_rom_crc32_le(c->crc, (const uint8_t *)l, n);
  c->crc = esp_rom_crc32_le(c->crc, (const uint8_t *)"\n", 1);
  return 1;
}

// Streams one file through a filter. false = read failure or filter error (over-long line / write).
static bool storeFilterPass(const char *path, CmpFilter *flt) {
  File src = LittleFS.open(path, "r");
  if (!src) return false;
  uint8_t chunk[512];
  while (src.available() && !flt->err) {
    size_t n = src.read(chunk, sizeof(chunk));
    if (!n) break;
    cmpFilterFeed(flt, (const char *)chunk, n);
  }
  src.close();
  cmpFilterEnd(flt);
  return !flt->err;
}

// Pass 2 + verify + commit. expect* come from pass 1 (the file cannot change: g_fs_mutex is held).
static bool storeFilterRewrite(const char *path, CmpDropFn drop, void *dctx, char *line,
                               uint32_t expectDropped, uint32_t expectBytes) {
  String tmp = String(path) + ".tmp";
  File dst = LittleFS.open(tmp, "w");
  if (!dst) return false;
  StoreEmitCtx ec = { &dst, 0 };
  CmpFilter f;
  memset(&f, 0, sizeof(f));
  f.drop = drop; f.dctx = dctx; f.emit = storeEmitLine; f.ectx = &ec; f.buf = line;
  bool ok = storeFilterPass(path, &f);
  dst.flush();
  dst.close();
  ok = ok && f.dropped == expectDropped && f.outBytes == expectBytes;
  if (ok) {   // verify what actually landed on flash before the original is touched
    File v = LittleFS.open(tmp, "r");
    uint32_t crc = 0;
    ok = v && v.size() == expectBytes;
    uint8_t buf[512];
    while (ok && v.available()) {
      size_t n = v.read(buf, sizeof(buf));
      if (!n) break;
      crc = esp_rom_crc32_le(crc, buf, n);
    }
    if (v) v.close();
    ok = ok && crc == ec.crc;
  }
  if (!ok) { LittleFS.remove(tmp); return false; }
  return storeCommitTmp(path);
}

// Removes every line drop() matches from one month file. Caller holds g_fs_mutex.
// Returns lines removed (0 = file not touched at all), or -1 on error (original kept).
static int storeFilterMonthChecked(const char *path, CmpDropFn drop, void *dctx, bool write);
static int storeFilterMonth(const char *path, CmpDropFn drop, void *dctx) {
  return storeFilterMonthChecked(path, drop, dctx, true);
}
// write=false: count only (pass 1 of a two-pass operation), never rewrite.
static int storeFilterMonthChecked(const char *path, CmpDropFn drop, void *dctx, bool write) {
  if (!g_fs_ok || !LittleFS.exists(path)) return 0;
  char *line = (char *)heap_caps_malloc(CMP_MAX_LINE + 1, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
  if (!line) line = (char *)malloc(CMP_MAX_LINE + 1);
  if (!line) return -1;
  int res = -1;
  CmpFilter a;
  memset(&a, 0, sizeof(a));
  a.drop = drop; a.dctx = dctx; a.buf = line;     // pass 1: count only, nothing written
  if (storeFilterPass(path, &a)) {
    if (a.dropped == 0) {
      res = 0;                                    // idempotent: no match, no flash write
    } else if (!write) {
      res = (int)a.dropped;                       // count only
    } else {
      File f = LittleFS.open(path, "r");
      size_t sz = f ? f.size() : 0;
      if (f) f.close();
      size_t total = LittleFS.totalBytes(), used = LittleFS.usedBytes();
      if (total > used && total - used >= sz + 4096u &&
          storeFilterRewrite(path, drop, dctx, line, a.dropped, a.outBytes)) res = (int)a.dropped;
    }
  }
  free(line);   // heap_caps_malloc memory is released with free() too
  return res;
}

// Month files in /data/log as "YYYY-MM". Static list: every caller holds g_fs_mutex.
static char g_store_months[240][8];   // 20 years
static int storeListMonthFiles() {
  int nm = 0;
  File dir = LittleFS.open("/data/log");
  if (!dir || !dir.isDirectory()) return 0;
  File f = dir.openNextFile();
  while (f && nm < 240) {       // collect names first: never rename inside a directory walk
    String name = f.name();
    f.close();
    int slash = name.lastIndexOf('/');
    String base = slash >= 0 ? name.substring(slash + 1) : name;
    if (base.endsWith(".ndjson") && base.length() == 14 && isValidMonthStr(base.substring(0, 7).c_str())) {
      memcpy(g_store_months[nm], base.c_str(), 7); g_store_months[nm][7] = '\0'; nm++;
    }
    f = dir.openNextFile();
  }
  if (f) f.close();
  dir.close();
  return nm;
}

// Runs storeFilterMonth over every month file (a session can span a month boundary, and older
// duplicates can sit in any month). Caller holds g_fs_mutex. Returns total lines removed.
static int storeFilterAllMonths(CmpDropFn drop, void *dctx, int *monthsTouched, bool *err) {
  int nm = storeListMonthFiles();
  *monthsTouched = 0; *err = false;
  int removed = 0;
  for (int i = 0; i < nm; i++) {
    char path[40];
    snprintf(path, sizeof(path), "/data/log/%.7s.ndjson", g_store_months[i]);
    int r = storeFilterMonth(path, drop, dctx);
    if (r < 0) { *err = true; Serial.printf("[fs] filter %s failed, original kept\n", path); }
    else if (r > 0) { removed += r; (*monthsTouched)++; }
  }
  return removed;
}

// Delete a workout (Reports update): the session's lines plus the cardio entries attached to it
// (cmpDropWorkout: cardio whose id equals the session id). Caller holds g_fs_mutex, so both passes see the
// same files. Pass 1 counts the session's own lines in every month; if there are none nothing is written
// (unknown id -> 404), so attached cardio never goes without its workout. Pass 2 rewrites, in one filter
// pass per month, every month that holds the session or its cardio (a session can span a month boundary,
// and its cardio can be logged in another month). *primary = session lines removed.
static int storeDeleteWorkout(const char *id, int *primary, int *monthsTouched, bool *err) {
  CmpWorkoutDel k = { id, 0, 1 };
  *primary = 0; *monthsTouched = 0; *err = false;
  int nm = storeListMonthFiles(), removed = 0;
  for (int pass = 0; pass < 2; pass++) {
    for (int i = 0; i < nm; i++) {
      char path[40];
      snprintf(path, sizeof(path), "/data/log/%.7s.ndjson", g_store_months[i]);
      int r = storeFilterMonthChecked(path, cmpDropWorkout, &k, pass == 1);
      if (r < 0) { *err = true; Serial.printf("[fs] delete %s failed, original kept\n", path); }
      else if (pass == 1 && r > 0) { removed += r; (*monthsTouched)++; }
    }
    if (*err) return 0;
    if (pass == 0) {
      if (k.primary == 0) return 0;               // unknown session: nothing written
      k.tally = 0;
    }
  }
  *primary = (int)k.primary;
  return removed;
}

// Part A (Cody starts fresh): drop the old seeded baseline records at boot. Explicit marker only
// (cmpIsSeedLine), never by date; real lines are copied byte-for-byte. Idempotent: once clean, no
// file is rewritten again.
static void storeDropSeedLines() {
  if (!g_fs_ok || !g_fs_mutex) return;
  xSemaphoreTake(g_fs_mutex, portMAX_DELAY);
  int touched = 0;
  bool err = false;
  int n = storeFilterAllMonths(cmpIsSeedLine, nullptr, &touched, &err);
  xSemaphoreGive(g_fs_mutex);
  if (n || err) Serial.printf("[fs] seed cleanup: %d baseline line(s) removed from %d month(s)%s\n", n, touched, err ? ", errors" : "");
}
