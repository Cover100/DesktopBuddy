#pragma once
// LittleFS storage layer for Desktop Buddy Workout Tracker (architecture.md §8, §10).
// Mounts strictly by partition label "spiffs" (6 MB LittleFS in esp_sr_16 partition table).
// Atomic writes via .tmp -> .bak rename + boot recovery; CRC32 ETags; zero JSON parsing.

#include <Arduino.h>
#include <LittleFS.h>
#include <esp_rom_crc.h>
#include <freertos/semphr.h>

static const size_t MAX_PLAN_BYTES = 64 * 1024;
static const size_t MAX_META_BYTES = 8 * 1024;
static const size_t MAX_LOG_LINE_BYTES = 8 * 1024;
static const size_t MAX_LOG_MONTH_PUT_BYTES = 256 * 1024;

static SemaphoreHandle_t g_fs_mutex = nullptr;
static bool g_fs_ok = false;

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
