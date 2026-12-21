#pragma once
// Profiles instead of pairing (KD-20). Storage layout (Sage SAA-5):
//   /data/profiles.json        {"v":1,"next":N,"profiles":[{"id":"p1","name":"Cody","color":0,"origin":true},...]}
//                              written LAST by the migration: its presence is the "migrated" marker.
//   /data/meta.json            device-level (unchanged)
//   /data/p/<id>/plan.json     that profile's plan incl. My workouts
//   /data/p/<id>/log/*.ndjson  that profile's sessions, cardio, body stats, milestones
// Ids p<N> are never reused ("next" only grows), so a browser that remembers a deleted profile can
// never land in a newer profile that got the same id. No JSON parser: profiles.json is only ever
// written by this file, so it is read back with small string scans.
// Included by buddy_store.h after the atomic-write helpers.

static const int PROF_MAX = 8;            // Reed default (Sage suggested 4-8)
static const size_t PROF_NAME_MAX = 16;   // characters (code points), fits the header chip
static const char *PROF_FILE = "/data/profiles.json";
static const char *PROF_FIRST_NAME = "Cody";

struct Prof { char id[8]; char name[PROF_NAME_MAX * 4 + 1]; uint8_t color; bool origin; };
static Prof g_profs[PROF_MAX];
static int g_prof_n = 0;
static uint32_t g_prof_next = 1;
static bool g_prof_ready = false;
// Directory of the profile the store helpers work on. Only the httpd task changes it, and only
// right before a store call while it holds g_fs_mutex; compaction and the LCD scan pass ids explicitly.
static char g_prof_cur[8] = "p1";

static bool profIdOk(const char *id) {
  if (!id || id[0] != 'p' || !id[1] || strlen(id) > 6) return false;
  if (id[1] == '0') return false;
  for (const char *p = id + 1; *p; p++) if (*p < '0' || *p > '9') return false;
  return true;
}
static int profFind(const char *id) {
  if (!profIdOk(id)) return -1;
  for (int i = 0; i < g_prof_n; i++) if (strcmp(g_profs[i].id, id) == 0) return i;
  return -1;
}
static void profPlanPath(const char *id, char *out, size_t n) { snprintf(out, n, "/data/p/%.7s/plan.json", id); }
static void profLogDir(const char *id, char *out, size_t n) { snprintf(out, n, "/data/p/%.7s/log", id); }
static const char *storeLogDirCur() { static char d[40]; profLogDir(g_prof_cur, d, sizeof(d)); return d; }
static void storePlanPath(char *out, size_t n) { profPlanPath(g_prof_cur, out, n); }
static void storeLogPath(char *out, size_t n, const char *month) { snprintf(out, n, "/data/p/%.7s/log/%.7s.ndjson", g_prof_cur, month); }

// Name: valid UTF-8, no control chars, no '"' or '\\' (kept raw inside JSON), 1..16 characters after trim.
static bool profNameOk(const char *s) {
  size_t chars = 0;
  for (const uint8_t *p = (const uint8_t *)s; *p;) {
    uint8_t c = *p;
    int extra = c < 0x80 ? 0 : (c & 0xE0) == 0xC0 ? 1 : (c & 0xF0) == 0xE0 ? 2 : (c & 0xF8) == 0xF0 ? 3 : -1;
    if (extra < 0 || c < 0x20 || c == 0x7F || c == '"' || c == '\\') return false;
    p++;
    for (int i = 0; i < extra; i++, p++) if ((*p & 0xC0) != 0x80) return false;
    chars++;
  }
  return chars >= 1 && chars <= PROF_NAME_MAX;
}

static String profReadFile(const char *path) {
  String s;
  File f = LittleFS.open(path, "r");
  if (!f) return s;
  while (f.available() && s.length() < 4096) s += (char)f.read();
  f.close();
  return s;
}

// Reads "key":"..." (no escapes are ever written) starting at `from`. Returns end index or -1.
static int profJsonStr(const String &j, int from, const char *key, char *out, size_t n) {
  String k = String("\"") + key + "\":\"";
  int a = j.indexOf(k, from);
  if (a < 0) return -1;
  a += k.length();
  int b = j.indexOf('"', a);
  if (b < 0 || (size_t)(b - a) >= n) return -1;
  memcpy(out, j.c_str() + a, b - a);
  out[b - a] = '\0';
  return b + 1;
}

static bool profLoad() {
  g_prof_n = 0; g_prof_next = 1; g_prof_ready = false;
  String j = profReadFile(PROF_FILE);
  if (!j.length()) return false;
  int nx = j.indexOf("\"next\":");
  if (nx >= 0) g_prof_next = (uint32_t)strtoul(j.c_str() + nx + 7, nullptr, 10);
  int at = 0;
  while (g_prof_n < PROF_MAX) {
    Prof p; memset(&p, 0, sizeof(p));
    int e = profJsonStr(j, at, "id", p.id, sizeof(p.id));
    if (e < 0) break;
    int e2 = profJsonStr(j, e, "name", p.name, sizeof(p.name));
    if (e2 < 0) break;
    int c = j.indexOf("\"color\":", e2);
    p.color = c >= 0 ? (uint8_t)constrain(atoi(j.c_str() + c + 8), 0, 4) : 0;
    int o = j.indexOf("\"origin\":", e2);
    int end = j.indexOf('}', e2);
    p.origin = o >= 0 && end >= 0 && o < end && j.startsWith("true", o + 9);
    at = end >= 0 ? end : e2;
    if (!profIdOk(p.id) || !profNameOk(p.name)) continue;
    g_profs[g_prof_n++] = p;
    uint32_t num = (uint32_t)strtoul(p.id + 1, nullptr, 10) + 1;
    if (num > g_prof_next) g_prof_next = num;
  }
  // A readable file with an empty list is valid: every profile was deleted (B1). It stays migrated,
  // so no profile is recreated. Only a file that is not a profiles.json (no "profiles" array, or
  // entries but none readable) counts as unreadable and is rebuilt by profMigrate().
  int pa = j.indexOf("\"profiles\":");
  int lb = pa >= 0 ? j.indexOf('[', pa) : -1;
  int rb = lb >= 0 ? j.indexOf(']', lb) : -1;
  bool emptyList = rb >= 0 && j.substring(lb + 1, rb).indexOf('{') < 0;
  g_prof_ready = g_prof_n > 0 || emptyList;
  if (g_prof_ready && g_prof_n == 0 && nx < 0) {
    // Older file without "next" and no profiles left: ids of leftover profile dirs are never reused.
    File pd = LittleFS.open("/data/p");
    if (pd && pd.isDirectory()) {
      File f = pd.openNextFile();
      while (f) {
        String nm = f.name(); f.close();
        int sl = nm.lastIndexOf('/'); String b = sl >= 0 ? nm.substring(sl + 1) : nm;
        if (profIdOk(b.c_str())) { uint32_t n2 = (uint32_t)strtoul(b.c_str() + 1, nullptr, 10) + 1; if (n2 > g_prof_next) g_prof_next = n2; }
        f = pd.openNextFile();
      }
      pd.close();
    } else if (pd) pd.close();
  }
  return g_prof_ready;
}

static bool profSave() {
  String j = "{\"v\":1,\"next\":" + String((unsigned long)g_prof_next) + ",\"profiles\":[";
  for (int i = 0; i < g_prof_n; i++) {
    if (i) j += ",";
    j += "{\"id\":\"" + String(g_profs[i].id) + "\",\"name\":\"" + String(g_profs[i].name) + "\",\"color\":" + String(g_profs[i].color);
    if (g_profs[i].origin) j += ",\"origin\":true";
    j += "}";
  }
  j += "]}";
  return storeWriteAtomic(PROF_FILE, (const uint8_t *)j.c_str(), j.length(), nullptr);
}

// Moves `from` to `to` unless `to` already exists (then a leftover `from` is dropped only if identical
// in size is not checked: the destination wins, it is the copy the new firmware has been using).
static void profMoveIfNeeded(const String &from, const String &to) {
  if (!LittleFS.exists(from)) return;
  if (LittleFS.exists(to)) { Serial.printf("[prof] migration: %s already at %s, dropping legacy copy\n", from.c_str(), to.c_str()); LittleFS.remove(from); return; }
  if (!LittleFS.rename(from, to)) Serial.printf("[prof] migration: rename %s -> %s failed\n", from.c_str(), to.c_str());
}

// One-time migration of the pre-profiles layout into p1 "Cody". Every step is idempotent and
// profiles.json is written last, so a power cut at any point resumes on the next boot.
static void profMigrate() {
  if (LittleFS.exists(PROF_FILE)) {
    if (profLoad()) return;
    // Unreadable list (never written by this firmware): keep it aside for inspection, then rebuild from what is on flash.
    Serial.println("[prof] profiles.json unreadable, keeping it as profiles.json.bad");
    LittleFS.remove("/data/profiles.json.bad");
    LittleFS.rename(PROF_FILE, "/data/profiles.json.bad");
  }
  Serial.println("[prof] migrating existing data into profile p1 (Cody)");
  LittleFS.mkdir("/data/p");
  LittleFS.mkdir("/data/p/p1");
  LittleFS.mkdir("/data/p/p1/log");
  recoverDir("/data/p/p1");
  recoverDir("/data/p/p1/log");
  profMoveIfNeeded("/data/plan.json", "/data/p/p1/plan.json");
  if (LittleFS.exists("/data/log")) {
    // collect names first: never rename inside a directory walk
    String names[300]; int nn = 0;
    File dir = LittleFS.open("/data/log");
    if (dir && dir.isDirectory()) {
      File f = dir.openNextFile();
      while (f && nn < 300) {
        String nm = f.name(); f.close();
        int slash = nm.lastIndexOf('/');
        names[nn++] = slash >= 0 ? nm.substring(slash + 1) : nm;
        f = dir.openNextFile();
      }
      if (f) f.close();
      dir.close();
    }
    for (int i = 0; i < nn; i++) profMoveIfNeeded("/data/log/" + names[i], "/data/p/p1/log/" + names[i]);
    LittleFS.rmdir("/data/log");   // only succeeds once empty
  }
  if (!LittleFS.exists("/data/p/p1/plan.json")) {
    File f = LittleFS.open("/data/p/p1/plan.json", "w");
    if (f) { f.print("{}"); f.close(); }
  }
  // A cut earlier migration may already have moved data; ids of profile dirs that exist are never reused.
  g_prof_n = 1; g_prof_next = 2;
  File pd = LittleFS.open("/data/p");
  if (pd && pd.isDirectory()) {
    File f = pd.openNextFile();
    while (f) {
      String nm = f.name(); f.close();
      int s = nm.lastIndexOf('/'); String b = s >= 0 ? nm.substring(s + 1) : nm;
      if (profIdOk(b.c_str())) { uint32_t nx = (uint32_t)strtoul(b.c_str() + 1, nullptr, 10) + 1; if (nx > g_prof_next) g_prof_next = nx; }
      f = pd.openNextFile();
    }
    pd.close();
  } else if (pd) pd.close();
  memset(&g_profs[0], 0, sizeof(Prof));
  strcpy(g_profs[0].id, "p1"); strcpy(g_profs[0].name, PROF_FIRST_NAME); g_profs[0].color = 0; g_profs[0].origin = true;
  if (profSave()) { g_prof_ready = true; Serial.println("[prof] migration done"); }
  else Serial.println("[prof] migration: could not write profiles.json, retried next boot");
}

// Boot: legacy recovery already ran in storeInit(). Finish or skip the migration, then recover every
// profile directory and make sure each listed profile has its plan and log directory.
static void profBoot() {
  profMigrate();
  if (!g_prof_ready) profLoad();
  for (int i = 0; i < g_prof_n; i++) {
    char d[32], l[40], p[40];
    snprintf(d, sizeof(d), "/data/p/%.7s", g_profs[i].id);
    profLogDir(g_profs[i].id, l, sizeof(l));
    profPlanPath(g_profs[i].id, p, sizeof(p));
    if (!LittleFS.exists(d)) LittleFS.mkdir(d);
    if (!LittleFS.exists(l)) LittleFS.mkdir(l);
    recoverDir(d);
    recoverDir(l);
    if (!LittleFS.exists(p)) { File f = LittleFS.open(p, "w"); if (f) { f.print("{}"); f.close(); } }
  }
  if (profFind(g_prof_cur) < 0 && g_prof_n > 0) strlcpy(g_prof_cur, g_profs[0].id, sizeof(g_prof_cur));
  recoverDir("/data");
}

// Workout count (distinct session ids, last line wins, deleted skipped) and last workout date.
static void profStats(const char *id, int *count, char last[11]) {
  *count = 0; last[0] = '\0';
  char dir[40]; profLogDir(id, dir, sizeof(dir));
  // ids -> deleted flag, kept small: 64-char ids
  static const int CAP = 600;
  char (*ids)[44] = (char (*)[44])heap_caps_malloc(CAP * 44, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
  bool *del = (bool *)heap_caps_malloc(CAP, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
  int n = 0;
  File d = LittleFS.open(dir);
  if (d && d.isDirectory()) {
    File f = d.openNextFile();
    while (f) {
      String nm = f.name();
      if (nm.endsWith(".ndjson")) {
        String line;
        while (f.available()) {
          char c = (char)f.read();
          if (c != '\n') { if (line.length() < MAX_LOG_LINE_BYTES) line += c; continue; }
          if (line.indexOf("\"t\":\"session\"") >= 0) {
            char sid[44] = "", dt[11] = "";
            profJsonStr(line, 0, "id", sid, sizeof(sid));
            profJsonStr(line, 0, "date", dt, sizeof(dt));
            bool deleted = line.indexOf("\"deleted\":true") >= 0;
            int k = -1;
            for (int i = 0; ids && i < n; i++) if (strcmp(ids[i], sid) == 0) { k = i; break; }
            if (k < 0 && ids && del && n < CAP) { k = n++; strlcpy(ids[k], sid, 44); }
            if (k >= 0) del[k] = deleted;
            if (!deleted && strlen(dt) == 10 && strcmp(dt, last) > 0) strcpy(last, dt);
          }
          line = "";
        }
      }
      f.close();
      f = d.openNextFile();
    }
    d.close();
  } else if (d) d.close();
  if (del) for (int i = 0; i < n; i++) if (!del[i]) (*count)++;
  if (ids) heap_caps_free(ids);
  if (del) heap_caps_free(del);
}

static String profListJson() {
  String out = "{\"v\":1,\"max\":" + String(PROF_MAX) + ",\"profiles\":[";
  for (int i = 0; i < g_prof_n; i++) {
    int cnt = 0; char last[11];
    profStats(g_profs[i].id, &cnt, last);
    if (i) out += ",";
    out += "{\"id\":\"" + String(g_profs[i].id) + "\",\"name\":\"" + String(g_profs[i].name) + "\",\"color\":" + String(g_profs[i].color);
    out += String(",\"origin\":") + (g_profs[i].origin ? "true" : "false");
    out += ",\"workouts\":" + String(cnt);
    if (last[0]) out += ",\"last\":\"" + String(last) + "\"";
    out += "}";
  }
  out += "]}";
  return out;
}

// Creates a profile with an empty plan ({}: the SPA shows the built-in default plan) and no history.
// Returns the new index, -2 when full, -1 on write error.
static int profCreate(const char *name, int color) {
  if (g_prof_n >= PROF_MAX) return -2;
  Prof p; memset(&p, 0, sizeof(p));
  snprintf(p.id, sizeof(p.id), "p%lu", (unsigned long)g_prof_next);
  strlcpy(p.name, name, sizeof(p.name));
  p.color = (uint8_t)constrain(color, 0, 4);
  char d[32], l[40], pp[40];
  snprintf(d, sizeof(d), "/data/p/%.7s", p.id);
  profLogDir(p.id, l, sizeof(l));
  profPlanPath(p.id, pp, sizeof(pp));
  if (!LittleFS.exists(d)) LittleFS.mkdir(d);
  if (!LittleFS.exists(l)) LittleFS.mkdir(l);
  File f = LittleFS.open(pp, "w");
  if (!f) return -1;
  f.print("{}"); f.close();
  g_profs[g_prof_n] = p;
  g_prof_n++;
  g_prof_next++;
  if (!profSave()) { g_prof_n--; g_prof_next--; return -1; }
  return g_prof_n - 1;
}

static void profRemoveDir(const char *dir) {
  String names[300]; int nn = 0;
  File d = LittleFS.open(dir);
  if (d && d.isDirectory()) {
    File f = d.openNextFile();
    while (f && nn < 300) { String nm = f.name(); f.close(); int s = nm.lastIndexOf('/'); names[nn++] = s >= 0 ? nm.substring(s + 1) : nm; f = d.openNextFile(); }
    if (f) f.close();
    d.close();
  } else if (d) d.close();
  for (int i = 0; i < nn; i++) LittleFS.remove(String(dir) + "/" + names[i]);
  LittleFS.rmdir(dir);
}

// Deletes one profile: first its entry leaves profiles.json (so it is gone even if power fails during
// the file removal), then its files. Caller holds g_fs_mutex.
static bool profDelete(int idx) {
  Prof gone = g_profs[idx];
  for (int i = idx; i < g_prof_n - 1; i++) g_profs[i] = g_profs[i + 1];
  g_prof_n--;
  if (!profSave()) { for (int i = g_prof_n; i > idx; i--) g_profs[i] = g_profs[i - 1]; g_profs[idx] = gone; g_prof_n++; return false; }
  char d[32], l[40];
  snprintf(d, sizeof(d), "/data/p/%.7s", gone.id);
  profLogDir(gone.id, l, sizeof(l));
  profRemoveDir(l);
  profRemoveDir(d);
  if (strcmp(g_prof_cur, gone.id) == 0 && g_prof_n > 0) strlcpy(g_prof_cur, g_profs[0].id, sizeof(g_prof_cur));
  return true;
}
