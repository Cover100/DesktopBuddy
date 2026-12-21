#pragma once
// Wi-Fi STA/SoftAP, NVS auth/PIN, mDNS, NTP, and Core 1 esp_http_server for Desktop Buddy.
// Follows architecture.md §3, §5, §6, §9, §12. Zero JSON parser in firmware; no CORS; no DELETE.

#include <Arduino.h>
#include <WiFi.h>
#include <ESPmDNS.h>
#include <DNSServer.h>
#include <Preferences.h>
#include <esp_http_server.h>
#include <esp_ota_ops.h>
#include <esp_random.h>
#include <sys/time.h>
#include "buddy_store.h"
#include "buddy_pair_show.h"   // auto pairing PIN timing logic
#include "web_bundle.h"
#include "buddy_hud.h"
#include "buddy_ota_core.h"

#if __has_include("../wifi_secrets.h")
#include "../wifi_secrets.h"
#endif

// Slice 7: build stamp so a re-flashed image of the same version is still distinguishable in /api/status
#define BUDDY_FW_VERSION "buddy_workout-1.2.0+" __DATE__ " " __TIME__

// Reaction events pushed from HTTP handler to loop() (lock-free FreeRTOS queue)
enum BuddyReactEvent : uint8_t {
  REACT_NONE = 0,
  REACT_WORKOUT_DONE = 1,
  REACT_PR = 2,
  REACT_CHIRP = 3,
};

static QueueHandle_t g_react_queue = nullptr;
// Slice 4 HUD: handlers only xQueueSend() HudEvent here; loop() drains it and draws (never tft/fb here).
static QueueHandle_t g_hud_queue = nullptr;
static HudEvent g_hud_rest_slot;           // N-R2: latest rest event when the queue is full (g_hud_mux)
static uint8_t g_hud_rest_has = 0;
static HudSettings g_hud_cfg = {1, 1, 1, 0, 0x7F, {{0}}};
static volatile int32_t g_last_workout_ymd = 0;   // set when a session/cardio line is appended
static volatile bool g_hud_rescan = false;        // history delete: loop() re-reads today's log for the nudge
static portMUX_TYPE g_hud_mux = portMUX_INITIALIZER_UNLOCKED;   // guards g_hud_cfg (httpd vs loop)
static volatile bool g_time_ok = false;
// Slice 6 compaction: busy flag (writes -> 503 busy), activity stamps used by the trigger / abort checks.
static volatile bool g_compacting = false;
static volatile uint32_t g_last_http_ms = 0, g_http_seq = 0;   // stamped by every request (requireAuth/hRoot/hPing)
static volatile uint32_t g_cmp_last_epoch = 0, g_cmp_saved_bytes = 0;
// Slice 7 OTA state, shared by the httpd handlers (buddy_ota.h) and loop() (LCD, compaction).
enum { OTA_PH_IDLE = 0, OTA_PH_ARMED = 1, OTA_PH_RECEIVING = 2, OTA_PH_DONE = 3 };
static volatile uint8_t g_ota_phase = OTA_PH_IDLE;
static volatile uint32_t g_ota_bytes = 0, g_ota_size = 0, g_ota_fail_at = 0;
static OtaArm g_ota_arm;                 // httpd task only (single-threaded handlers)
static char g_ota_last_err[24] = "";
// True while an update is armed (unexpired) or being written/rebooted: other writes, reactions and
// compaction stand down (ota.md §6).
static inline bool otaActive() {
  uint8_t p = g_ota_phase;
  return p >= OTA_PH_RECEIVING || (p == OTA_PH_ARMED && otaArmValid(&g_ota_arm, millis()));
}
static inline void httpStamp() { g_last_http_ms = millis(); g_http_seq = g_http_seq + 1; }

static Preferences g_prefs;
static httpd_handle_t g_httpd = nullptr;
static DNSServer g_dns;
static bool g_softap_active = false;
static bool g_mdns_started = false;

static char g_wifi_ssid[64] = "";
static char g_wifi_pass[64] = "";
static char g_api_key[40] = "";
static char g_pair_pin[8] = "";
static char g_ap_pass[12] = "";
static uint32_t g_softap_started_at = 0;
static const uint32_t SOFTAP_TIMEOUT_MS = 10u * 60u * 1000u;

static int g_pair_failures = 0;
static uint32_t g_pair_lockout_until = 0;

// ---- helpers ----
static void generateHexKey(char out[33]) {
  static const char HEXC[] = "0123456789abcdef";
  uint8_t raw[16];
  esp_fill_random(raw, sizeof(raw));
  for (int i = 0; i < 16; i++) {
    out[i * 2] = HEXC[(raw[i] >> 4) & 0xF];
    out[i * 2 + 1] = HEXC[raw[i] & 0xF];
  }
  out[32] = '\0';
}

static void generateSixDigitPin(char out[7]) {
  uint32_t v = esp_random() % 1000000u;
  snprintf(out, 7, "%06lu", (unsigned long)v);
}

static void generateSoftApPass(char out[9]) {
  static const char ALPH[] = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789";
  uint8_t raw[8];
  esp_fill_random(raw, sizeof(raw));
  for (int i = 0; i < 8; i++) out[i] = ALPH[raw[i] % (sizeof(ALPH) - 1)];
  out[8] = '\0';
}

static bool constTimeEq(const char *a, const char *b) {
  size_t la = strlen(a), lb = strlen(b);
  if (la != lb || la == 0) return false;
  uint8_t diff = 0;
  for (size_t i = 0; i < la; i++) diff |= (uint8_t)(a[i] ^ b[i]);
  return diff == 0;
}

static void loadNvsConfig() {
  g_prefs.begin("buddy", false);
  String ssid = g_prefs.getString("ssid", "");
  String pass = g_prefs.getString("pass", "");
  String key = g_prefs.getString("key", "");
  String pin = g_prefs.getString("pin", "");

#ifdef BUDDY_WIFI_SSID
  if (ssid.length() == 0 && strlen(BUDDY_WIFI_SSID) > 0) {
    ssid = BUDDY_WIFI_SSID;
#ifdef BUDDY_WIFI_PASSWORD
    pass = BUDDY_WIFI_PASSWORD;
#endif
  }
#elif defined(WIFI_SSID)
  if (ssid.length() == 0 && strlen(WIFI_SSID) > 0) {
    ssid = WIFI_SSID;
#ifdef WIFI_PASS
    pass = WIFI_PASS;
#endif
  }
#endif

  if (key.length() < 16) {
    generateHexKey(g_api_key);
    g_prefs.putString("key", g_api_key);
  } else {
    strlcpy(g_api_key, key.c_str(), sizeof(g_api_key));
  }

  if (pin.length() != 6) {
    generateSixDigitPin(g_pair_pin);
    g_prefs.putString("pin", g_pair_pin);
  } else {
    strlcpy(g_pair_pin, pin.c_str(), sizeof(g_pair_pin));
  }

  strlcpy(g_wifi_ssid, ssid.c_str(), sizeof(g_wifi_ssid));
  strlcpy(g_wifi_pass, pass.c_str(), sizeof(g_wifi_pass));
  g_prefs.end();

  Serial.printf("[net] NVS loaded: ssid='%s' (PIN shown on LCD)\n",
                g_wifi_ssid[0] ? g_wifi_ssid : "(none)");
}

static void saveWifiCreds(const char *ssid, const char *pass) {
  g_prefs.begin("buddy", false);
  g_prefs.putString("ssid", ssid);
  g_prefs.putString("pass", pass);
  g_prefs.end();
  strlcpy(g_wifi_ssid, ssid, sizeof(g_wifi_ssid));
  strlcpy(g_wifi_pass, pass, sizeof(g_wifi_pass));
}

static bool nvsFsInitialized() {
  g_prefs.begin("buddy", true);
  bool v = g_prefs.getBool("fs_init", false);
  g_prefs.end();
  return v;
}

static void nvsMarkFsInitialized() {
  g_prefs.begin("buddy", false);
  g_prefs.putBool("fs_init", true);
  g_prefs.end();
}

// ---- Slice 4 HUD settings (NVS namespace "buddy") ----
static int32_t hudTodayYmd() {
  if (!g_time_ok) return 0;
  return hudLocalFromEpoch((int64_t)time(nullptr)).ymd;
}

static void loadHudSettings() {
  g_prefs.begin("buddy", true);
  HudSettings s;
  s.rest = g_prefs.getUChar("hud_rest", 1) ? 1 : 0;
  s.cheer = g_prefs.getUChar("hud_cheer", 1) ? 1 : 0;
  s.nudge = g_prefs.getUChar("hud_nudge", 1) ? 1 : 0;
  s.quiet_ymd = g_prefs.getInt("hud_quiet", 0);
  s.days = g_prefs.getUChar("hud_days", 0x7F) & 0x7F;
  memset(s.names, 0, sizeof(s.names));
  String nm = g_prefs.getString("hud_names", "");   // "Upper A|Lower A|...|Cardio B" (Mon..Sun)
  g_prefs.end();
  int idx = 0, at = 0;
  for (int i = 0; i <= (int)nm.length() && idx < 7; i++) {
    if (i == (int)nm.length() || nm[i] == '|') {
      int len = i - at;
      if (len > HUD_NAME_MAX) len = HUD_NAME_MAX;
      memcpy(s.names[idx], nm.c_str() + at, len);
      s.names[idx][len] = '\0';
      idx++;
      at = i + 1;
    }
  }
  portENTER_CRITICAL(&g_hud_mux);
  g_hud_cfg = s;
  portEXIT_CRITICAL(&g_hud_mux);
}

static void saveHudSettings(const HudSettings &s) {
  g_prefs.begin("buddy", false);
  g_prefs.putUChar("hud_rest", s.rest);
  g_prefs.putUChar("hud_cheer", s.cheer);
  g_prefs.putUChar("hud_nudge", s.nudge);
  g_prefs.putInt("hud_quiet", s.quiet_ymd);
  g_prefs.putUChar("hud_days", s.days);
  char nm[7 * (HUD_NAME_MAX + 1)];
  nm[0] = '\0';
  for (int i = 0; i < 7; i++) { if (i) strlcat(nm, "|", sizeof(nm)); strlcat(nm, s.names[i], sizeof(nm)); }
  g_prefs.putString("hud_names", nm);
  g_prefs.end();
}

static HudSettings hudCfgSnapshot() {
  portENTER_CRITICAL(&g_hud_mux);
  HudSettings s = g_hud_cfg;
  portEXIT_CRITICAL(&g_hud_mux);
  return s;
}

static void hudSettingsJson(char *buf, size_t n) {
  HudSettings s = hudCfgSnapshot();
  int32_t today = hudTodayYmd();
  int k = snprintf(buf, n, "{\"rest\":%s,\"cheer\":%s,\"nudge\":%s,\"quiet_today\":%s,\"days\":%u,\"day_names\":[",
                   s.rest ? "true" : "false", s.cheer ? "true" : "false", s.nudge ? "true" : "false",
                   (today > 0 && s.quiet_ymd == today) ? "true" : "false", (unsigned)s.days);
  for (int i = 0; i < 7 && k > 0 && (size_t)k < n; i++)   // names were sanitised (no quote/backslash)
    k += snprintf(buf + k, n - k, "%s\"%s\"", i ? "," : "", s.names[i]);
  if (k > 0 && (size_t)k < n) snprintf(buf + k, n - k, "]}");
}

// ---- HTTP helpers ----
static esp_err_t sendJson(httpd_req_t *req, const char *status, const char *json) {
  httpd_resp_set_status(req, status);
  httpd_resp_set_type(req, "application/json");
  httpd_resp_set_hdr(req, "Cache-Control", "no-store");
  return httpd_resp_send(req, json, HTTPD_RESP_USE_STRLEN);
}

// Device key (pairing): every data and admin route needs the key a device got from POST /api/pair with the
// 6-digit PIN shown on the LCD. Profiles (Cody, 21 Dec 12:30): a new device enters the PIN once, then picks a profile.
static bool requireAuth(httpd_req_t *req) {
  httpStamp();   // any request aborts a running compaction within one chunk (Slice 6)
  char hdr[48] = "";
  if (httpd_req_get_hdr_value_str(req, "X-Buddy-Key", hdr, sizeof(hdr)) != ESP_OK) {
    sendJson(req, "401 Unauthorized", "{\"err\":\"unauthorized\"}");
    return false;
  }
  if (!constTimeEq(hdr, g_api_key)) {
    sendJson(req, "401 Unauthorized", "{\"err\":\"unauthorized\"}");
    return false;
  }
  return true;
}

// ---- profile selection ----
// The SPA names the profile with the X-Buddy-Profile header (or ?p= for links). Without either, a
// request comes from a cached pre-profiles page or an old queued write and maps to p1, the profile that
// holds all pre-profiles data. An unknown or deleted id is 404 profile_not_found, never another profile.
static bool profSelect(httpd_req_t *req) {
  char id[12] = "";
  bool given = httpd_req_get_hdr_value_str(req, "X-Buddy-Profile", id, sizeof(id)) == ESP_OK && id[0];
  if (!given) {
    char q[96] = "";
    given = httpd_req_get_url_query_str(req, q, sizeof(q)) == ESP_OK && httpd_query_key_value(q, "p", id, sizeof(id)) == ESP_OK && id[0];
  }
  if (!g_prof_ready) { sendJson(req, "500 Internal Server Error", "{\"err\":\"fs_unavailable\"}"); return false; }
  if (!given) {
    if (profFind("p1") < 0) { sendJson(req, "404 Not Found", "{\"err\":\"profile_not_found\"}"); return false; }
    strlcpy(g_prof_cur, "p1", sizeof(g_prof_cur));
    return true;
  }
  if (profFind(id) < 0) { sendJson(req, "404 Not Found", "{\"err\":\"profile_not_found\"}"); return false; }
  strlcpy(g_prof_cur, id, sizeof(g_prof_cur));
  return true;
}


static bool checkWriteGate(httpd_req_t *req, bool fsWriter = true) {
  if (otaActive()) {                 // Slice 7: no log/plan/HUD writes while an update is armed or running
    httpd_resp_set_hdr(req, "Retry-After", "30");
    sendJson(req, "503 Service Unavailable", "{\"err\":\"ota\"}");
    return false;
  }
  // N1: /api/buddy POST/PUT only touch the HUD queue / NVS, never LittleFS: exempt from busy
  if (fsWriter && g_compacting) {   // Slice 6: a month file is being rewritten; GETs simply wait on g_fs_mutex
    httpd_resp_set_hdr(req, "Retry-After", "3");
    sendJson(req, "503 Service Unavailable", "{\"err\":\"busy\"}");
    return false;
  }
  return true;
}

static uint8_t *readBodyAlloc(httpd_req_t *req, size_t maxBytes, size_t *outLen, bool *timedOut = nullptr) {
  if (timedOut) *timedOut = false;
  size_t total = req->content_len;
  if (total == 0 || total > maxBytes) return nullptr;
  uint8_t *buf = (uint8_t *)((total > 8192)
    ? heap_caps_malloc(total + 1, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT)
    : malloc(total + 1));
  if (!buf) buf = (uint8_t *)malloc(total + 1);
  if (!buf) return nullptr;

  size_t got = 0;
  int timeouts = 0;
  while (got < total) {
    int r = httpd_req_recv(req, (char *)buf + got, total - got);
    if (r <= 0) {
      if (r == HTTPD_SOCK_ERR_TIMEOUT) {
        if (++timeouts <= 2) continue;
        if (timedOut) *timedOut = true;
      }
      free(buf);
      return nullptr;
    }
    timeouts = 0;
    got += (size_t)r;
  }
  buf[got] = '\0';
  *outLen = got;
  return buf;
}

// URL-decode helper for SoftAP /setup form
static void urlDecode(const char *src, char *dst, size_t dstSize) {
  size_t di = 0;
  for (size_t i = 0; src[i] && di + 1 < dstSize; i++) {
    if (src[i] == '+') {
      dst[di++] = ' ';
    } else if (src[i] == '%' && src[i + 1] && src[i + 2]) {
      char hex[3] = {src[i + 1], src[i + 2], 0};
      dst[di++] = (char)strtol(hex, nullptr, 16);
      i += 2;
    } else {
      dst[di++] = src[i];
    }
  }
  dst[di] = '\0';
}

// ---- Route handlers ----
static esp_err_t hRoot(httpd_req_t *req) {
  httpStamp();
  if (g_softap_active) {
    const char *html =
      "<!doctype html><html><head><meta name='viewport' content='width=device-width,initial-scale=1'>"
      "<title>Buddy Wi-Fi Setup</title><style>body{font-family:sans-serif;max-width:360px;margin:24px auto;padding:0 16px}"
      "input,button{width:100%;padding:12px;margin:8px 0;font-size:16px;box-sizing:border-box}"
      "button{background:#111827;color:#fff;border:0;border-radius:8px;font-weight:700}</style></head>"
      "<body><h2>Desktop Buddy Wi-Fi Setup</h2><form method='POST' action='/setup'>"
      "<label>Wi-Fi Name (SSID)</label><input name='ssid' required maxlength='63'>"
      "<label>Password</label><input name='pass' type='password' maxlength='63'>"
      "<button type='submit'>Save &amp; Reboot</button></form></body></html>";
    httpd_resp_set_type(req, "text/html; charset=utf-8");
    return httpd_resp_send(req, html, HTTPD_RESP_USE_STRLEN);
  }
  char inm[32] = "";
  char etag[24];
  snprintf(etag, sizeof(etag), "\"%s\"", WEB_BUNDLE_ETAG);
  if (httpd_req_get_hdr_value_str(req, "If-None-Match", inm, sizeof(inm)) == ESP_OK) {
    if (strcmp(inm, etag) == 0 || strcmp(inm, WEB_BUNDLE_ETAG) == 0) {
      httpd_resp_set_status(req, "304 Not Modified");
      httpd_resp_set_hdr(req, "ETag", etag);
      return httpd_resp_send(req, nullptr, 0);
    }
  }
  httpd_resp_set_type(req, "text/html; charset=utf-8");
  httpd_resp_set_hdr(req, "Content-Encoding", "gzip");
  httpd_resp_set_hdr(req, "ETag", etag);
  httpd_resp_set_hdr(req, "Cache-Control", "no-cache");
  return httpd_resp_send(req, (const char *)WEB_BUNDLE_GZ, WEB_BUNDLE_GZ_LEN);
}

static esp_err_t hSetupPost(httpd_req_t *req) {
  if (!g_softap_active) return sendJson(req, "403 Forbidden", "{\"err\":\"setup_disabled\"}");
  size_t len = 0;
  bool timedOut = false;
  uint8_t *body = readBodyAlloc(req, 512, &len, &timedOut);
  if (timedOut) return sendJson(req, "408 Request Timeout", "{\"err\":\"timeout\"}");
  if (!body) return sendJson(req, "400 Bad Request", "{\"err\":\"bad_body\"}");
  char ssid[64] = "", pass[64] = "";
  char *pSsid = strstr((char *)body, "ssid=");
  if (pSsid) {
    pSsid += 5;
    char *amp = strchr(pSsid, '&');
    if (amp) *amp = '\0';
    urlDecode(pSsid, ssid, sizeof(ssid));
    if (amp) *amp = '&';
  }
  char *pPass = strstr((char *)body, "pass=");
  if (pPass) {
    pPass += 5;
    char *amp = strchr(pPass, '&');
    if (amp) *amp = '\0';
    urlDecode(pPass, pass, sizeof(pass));
  }
  free(body);
  if (ssid[0] == '\0') return sendJson(req, "400 Bad Request", "{\"err\":\"missing_ssid\"}");
  saveWifiCreds(ssid, pass);
  httpd_resp_set_type(req, "text/html; charset=utf-8");
  httpd_resp_send(req, "<!doctype html><html><body><h3>Saved! Rebooting Buddy onto your Wi-Fi...</h3></body></html>", HTTPD_RESP_USE_STRLEN);
  delay(600);
  ESP.restart();
  return ESP_OK;
}

// Auto pairing PIN: GET /api/ping?pair=1 from an unpaired browser on the pairing screen asks loop() to show
// the PIN on the LCD (buddy_pair_show.h). The response is unchanged and never contains the PIN.
static volatile uint32_t g_pair_show_req = 0;   // bumped by hPing, handled by loop()
static volatile uint32_t g_pair_show_done = 0;  // bumped by hPair after a successful pairing

static esp_err_t hPing(httpd_req_t *req) {
  httpStamp();
  char q[64] = "", v[4] = "";
  if (httpd_req_get_url_query_str(req, q, sizeof(q)) == ESP_OK &&
      httpd_query_key_value(q, "pair", v, sizeof(v)) == ESP_OK && strcmp(v, "1") == 0 && !g_softap_active) {
    g_pair_show_req = g_pair_show_req + 1;
  }
  return sendJson(req, "200 OK", "{\"ok\":true}");
}

static esp_err_t hHealth(httpd_req_t *req) {
  char buf[160];
  snprintf(buf, sizeof(buf), "{\"ok\":true,\"fw\":\"%s\",\"fs_ok\":%s}",
           BUDDY_FW_VERSION, g_fs_ok ? "true" : "false");
  return sendJson(req, "200 OK", buf);
}

static esp_err_t hPair(httpd_req_t *req) {
  uint32_t now = millis();
  if (g_pair_lockout_until && (int32_t)(g_pair_lockout_until - now) > 0) {
    uint32_t rem = (g_pair_lockout_until - now + 999) / 1000;
    char ra[12];
    snprintf(ra, sizeof(ra), "%lu", (unsigned long)rem);
    httpd_resp_set_hdr(req, "Retry-After", ra);
    return sendJson(req, "429 Too Many Requests", "{\"err\":\"locked\"}");
  }
  size_t len = 0;
  uint8_t *body = readBodyAlloc(req, 128, &len);
  if (!body) return sendJson(req, "400 Bad Request", "{\"err\":\"bad_body\"}");

  // Extract 6-digit PIN without a JSON parser: find "pin" then next 6 digits
  char gotPin[7] = "";
  char *p = strstr((char *)body, "\"pin\"");
  if (p) {
    p += 5;
    while (*p && (*p < '0' || *p > '9')) p++;
    int i = 0;
    while (i < 6 && p[i] >= '0' && p[i] <= '9') { gotPin[i] = p[i]; i++; }
    gotPin[i] = '\0';
  }
  free(body);

  if (constTimeEq(gotPin, g_pair_pin)) {
    g_pair_failures = 0;
    g_pair_lockout_until = 0;
    g_pair_show_done = g_pair_show_done + 1;   // auto pairing PIN: loop() clears the overlay
    char resp[96];
    snprintf(resp, sizeof(resp), "{\"key\":\"%s\"}", g_api_key);
    return sendJson(req, "200 OK", resp);
  }
  g_pair_failures++;
  if (g_pair_failures >= 5) {
    g_pair_failures = 0;
    g_pair_lockout_until = millis() + 60000u;
    httpd_resp_set_hdr(req, "Retry-After", "60");
    return sendJson(req, "429 Too Many Requests", "{\"err\":\"locked\"}");
  }
  return sendJson(req, "401 Unauthorized", "{\"err\":\"invalid_pin\"}");
}

static const char *otaStateName();
static const char *otaPhaseName();
static esp_err_t hStatus(httpd_req_t *req) {
  if (!requireAuth(req)) return ESP_OK;
  char buf[640];
  const esp_partition_t *run = esp_ota_get_running_partition();
  const esp_partition_t *nxt = esp_ota_get_next_update_partition(nullptr);
  IPAddress ip = WiFi.localIP();
  snprintf(buf, sizeof(buf),
           "{\"fw\":\"%s\",\"uptime_s\":%lu,\"heap_internal\":%u,\"heap_psram\":%u,"
           "\"fs\":{\"used\":%u,\"total\":%u},\"rssi\":%d,\"time_ok\":%s,\"ip\":\"%u.%u.%u.%u\","
           "\"compact\":{\"last_epoch\":%lu,\"saved_bytes\":%lu},"
           "\"ota\":{\"state\":\"%s\",\"slot\":\"%s\",\"next\":\"%s\",\"phase\":\"%s\",\"bytes\":%lu,\"size\":%lu,\"last_err\":\"%s\"}}",
           BUDDY_FW_VERSION,
           (unsigned long)(millis() / 1000),
           (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
           (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM),
           (unsigned)(g_fs_ok ? LittleFS.usedBytes() : 0),
           (unsigned)(g_fs_ok ? LittleFS.totalBytes() : 0),
           (int)WiFi.RSSI(),
           g_time_ok ? "true" : "false",
           ip[0], ip[1], ip[2], ip[3],
           (unsigned long)g_cmp_last_epoch, (unsigned long)g_cmp_saved_bytes,
           otaStateName(), run ? run->label : "?", nxt ? nxt->label : "?", otaPhaseName(),
           (unsigned long)g_ota_bytes, (unsigned long)g_ota_size, g_ota_last_err);
  return sendJson(req, "200 OK", buf);
}

static esp_err_t hTime(httpd_req_t *req) {
  if (!requireAuth(req)) return ESP_OK;
  size_t len = 0;
  uint8_t *body = readBodyAlloc(req, 128, &len);
  if (!body) return sendJson(req, "400 Bad Request", "{\"err\":\"bad_body\"}");
  char *p = strstr((char *)body, "epoch_ms");
  uint64_t ms = 0;
  if (p) {
    while (*p && (*p < '0' || *p > '9')) p++;
    ms = strtoull(p, nullptr, 10);
  }
  free(body);
  if (ms < 1700000000000ULL) return sendJson(req, "400 Bad Request", "{\"err\":\"invalid_time\"}");
  struct timeval tv;
  tv.tv_sec = (time_t)(ms / 1000ULL);
  tv.tv_usec = (suseconds_t)((ms % 1000ULL) * 1000ULL);
  settimeofday(&tv, nullptr);
  g_time_ok = true;
  return sendJson(req, "200 OK", "{\"ok\":true}");
}

// emptyIfMissing: a missing file is "200, empty body" (log months). The exists check, the ETag and the
// read all happen under g_fs_mutex, so a concurrent .tmp/.bak rename can never surface as an empty 200
// that the SPA would cache (Slice 6 race fix).
static esp_err_t serveFileWithEtag(httpd_req_t *req, const char *path, const char *ctype, bool emptyIfMissing = false) {
  if (!g_fs_ok) return sendJson(req, "500 Internal Server Error", "{\"err\":\"fs_unavailable\"}");
  xSemaphoreTake(g_fs_mutex, portMAX_DELAY);
  if (!LittleFS.exists(path)) {
    if (emptyIfMissing) {
      httpd_resp_set_type(req, ctype);
      httpd_resp_set_hdr(req, "Cache-Control", "no-cache");
      esp_err_t r = httpd_resp_send(req, "", 0);
      xSemaphoreGive(g_fs_mutex);
      return r;
    }
    xSemaphoreGive(g_fs_mutex);
    return sendJson(req, "404 Not Found", "{\"err\":\"not_found\"}");
  }
  char etag[11];
  computeFileEtag(path, etag);
  char inm[24] = "";
  if (httpd_req_get_hdr_value_str(req, "If-None-Match", inm, sizeof(inm)) == ESP_OK && strcmp(inm, etag) == 0) {
    xSemaphoreGive(g_fs_mutex);
    httpd_resp_set_status(req, "304 Not Modified");
    httpd_resp_set_hdr(req, "ETag", etag);
    return httpd_resp_send(req, nullptr, 0);
  }
  File f = LittleFS.open(path, "r");
  if (!f) {
    xSemaphoreGive(g_fs_mutex);
    return sendJson(req, "500 Internal Server Error", "{\"err\":\"open_failed\"}");
  }
  httpd_resp_set_type(req, ctype);
  httpd_resp_set_hdr(req, "ETag", etag);
  httpd_resp_set_hdr(req, "Cache-Control", "no-cache");
  char chunk[1024];
  while (f.available()) {
    size_t n = f.readBytes(chunk, sizeof(chunk));
    if (n > 0 && httpd_resp_send_chunk(req, chunk, n) != ESP_OK) {
      f.close();
      xSemaphoreGive(g_fs_mutex);
      return ESP_FAIL;
    }
  }
  f.close();
  xSemaphoreGive(g_fs_mutex);
  return httpd_resp_send_chunk(req, nullptr, 0);
}

static esp_err_t putFileWithIfMatch(httpd_req_t *req, const char *path, size_t maxBytes, bool ndjson = false) {
  if (!requireAuth(req)) return ESP_OK;
  if (!checkWriteGate(req)) return ESP_OK;
  if (req->content_len == 0) return sendJson(req, "400 Bad Request", "{\"err\":\"empty_body\"}");
  if (req->content_len > maxBytes) return sendJson(req, "413 Payload Too Large", "{\"err\":\"payload_too_large\"}");
  size_t len = 0;
  bool timedOut = false;
  uint8_t *body = readBodyAlloc(req, maxBytes, &len, &timedOut);
  if (timedOut) return sendJson(req, "408 Request Timeout", "{\"err\":\"timeout\"}");
  if (!body) return sendJson(req, "400 Bad Request", "{\"err\":\"read_failed\"}");

  xSemaphoreTake(g_fs_mutex, portMAX_DELAY);
  char ifm[24] = "";
  if (httpd_req_get_hdr_value_str(req, "If-Match", ifm, sizeof(ifm)) == ESP_OK && LittleFS.exists(path)) {
    char curEtag[11];
    computeFileEtag(path, curEtag);
    if (strcmp(ifm, curEtag) != 0) {
      xSemaphoreGive(g_fs_mutex);
      free(body);
      return sendJson(req, "412 Precondition Failed", "{\"err\":\"etag_mismatch\"}");
    }
  }
  // Hale PR #6 M1: NDJSON months are stored ending in '\n' (older backups restore months without it).
  // readBodyAlloc reserves len + 1 bytes, so there is room for the extra byte.
  if (ndjson && len > 0 && body[len - 1] != '\n') body[len++] = '\n';
  char newEtag[11] = "";
  bool ok = storeWriteAtomic(path, body, len, newEtag);
  xSemaphoreGive(g_fs_mutex);
  free(body);
  if (!ok) return sendJson(req, "500 Internal Server Error", "{\"err\":\"write_failed\"}");
  httpd_resp_set_hdr(req, "ETag", newEtag);
  return sendJson(req, "200 OK", "{\"ok\":true}");
}

static esp_err_t hPlanGet(httpd_req_t *req) {
  if (!requireAuth(req)) return ESP_OK;
  if (!profSelect(req)) return ESP_OK;
  char path[40]; storePlanPath(path, sizeof(path));
  return serveFileWithEtag(req, path, "application/json");
}
static esp_err_t hPlanPut(httpd_req_t *req) {
  if (!requireAuth(req)) return ESP_OK;
  if (!profSelect(req)) return ESP_OK;
  char path[40]; storePlanPath(path, sizeof(path));
  return putFileWithIfMatch(req, path, MAX_PLAN_BYTES);
}

static esp_err_t hMetaGet(httpd_req_t *req) {
  if (!requireAuth(req)) return ESP_OK;
  return serveFileWithEtag(req, "/data/meta.json", "application/json");
}
static esp_err_t hMetaPut(httpd_req_t *req) { return putFileWithIfMatch(req, "/data/meta.json", MAX_META_BYTES); }

static esp_err_t hLogList(httpd_req_t *req) {
  if (!requireAuth(req)) return ESP_OK;
  if (!profSelect(req)) return ESP_OK;
  xSemaphoreTake(g_fs_mutex, portMAX_DELAY);
  String json = storeListMonthsJson();
  xSemaphoreGive(g_fs_mutex);
  return sendJson(req, "200 OK", json.c_str());
}

static bool extractMonthFromUri(const char *uri, char out[8]) {
  // Expected: /api/log/YYYY-MM (optionally followed by ?query)
  const char *prefix = "/api/log/";
  if (strncmp(uri, prefix, strlen(prefix)) != 0) return false;
  const char *p = uri + strlen(prefix);
  for (int i = 0; i < 7; i++) {
    if (!p[i] || p[i] == '?' || p[i] == '/') return false;
    out[i] = p[i];
  }
  out[7] = '\0';
  if (p[7] != '\0' && p[7] != '?') return false;
  return isValidMonthStr(out);
}

static esp_err_t hLogMonthGet(httpd_req_t *req) {
  if (!requireAuth(req)) return ESP_OK;
  char mo[8];
  if (!extractMonthFromUri(req->uri, mo)) return sendJson(req, "400 Bad Request", "{\"err\":\"bad_month\"}");
  if (!profSelect(req)) return ESP_OK;
  char path[48]; storeLogPath(path, sizeof(path), mo);
  // Slice 6 race fix: the existence check is never done unlocked here; it runs under g_fs_mutex inside.
  return serveFileWithEtag(req, path, "application/x-ndjson", true);
}

static esp_err_t hLogMonthPost(httpd_req_t *req) {
  if (!requireAuth(req)) return ESP_OK;
  if (!checkWriteGate(req)) return ESP_OK;
  char mo[8];
  if (!extractMonthFromUri(req->uri, mo)) return sendJson(req, "400 Bad Request", "{\"err\":\"bad_month\"}");
  if (!profSelect(req)) return ESP_OK;
  if (req->content_len == 0) return sendJson(req, "400 Bad Request", "{\"err\":\"empty_line\"}");
  if (req->content_len > MAX_LOG_LINE_BYTES) return sendJson(req, "413 Payload Too Large", "{\"err\":\"line_too_large\"}");
  size_t len = 0;
  bool timedOut = false;
  uint8_t *body = readBodyAlloc(req, MAX_LOG_LINE_BYTES, &len, &timedOut);
  if (timedOut) return sendJson(req, "408 Request Timeout", "{\"err\":\"timeout\"}");
  if (!body) return sendJson(req, "400 Bad Request", "{\"err\":\"bad_line\"}");
  xSemaphoreTake(g_fs_mutex, portMAX_DELAY);
  bool ok = storeAppendLogLine(mo, body, len);
  xSemaphoreGive(g_fs_mutex);
  if (ok) {   // Slice 4: a logged workout silences today's nudge (plain int store, read by loop())
    g_last_workout_ymd = hudLoggedTodayUpdate(g_last_workout_ymd, hudWorkoutYmdFromLine((const char *)body), hudTodayYmd());
  }
  free(body);
  if (!ok) return sendJson(req, "400 Bad Request", "{\"err\":\"append_failed\"}");
  return sendJson(req, "201 Created", "{\"ok\":true}");
}

static esp_err_t hLogMonthPut(httpd_req_t *req) {
  char mo[8];
  if (!extractMonthFromUri(req->uri, mo)) return sendJson(req, "400 Bad Request", "{\"err\":\"bad_month\"}");
  if (!requireAuth(req)) return ESP_OK;   // before profSelect: an unpaired device learns nothing about profile ids
  if (!profSelect(req)) return ESP_OK;
  char path[48]; storeLogPath(path, sizeof(path), mo);
  return putFileWithIfMatch(req, path, MAX_LOG_MONTH_PUT_BYTES, true);
}

static esp_err_t hReactPost(httpd_req_t *req) {
  if (!requireAuth(req)) return ESP_OK;
  size_t len = 0;
  uint8_t *body = readBodyAlloc(req, 256, &len);
  BuddyReactEvent ev = REACT_WORKOUT_DONE;
  if (body) {
    if (strstr((char *)body, "\"pr\"")) ev = REACT_PR;
    else if (strstr((char *)body, "\"chirp\"")) ev = REACT_CHIRP;
    free(body);
  }
  if (g_react_queue && !otaActive()) xQueueSend(g_react_queue, &ev, 0);   // Slice 7: no reactions during OTA
  return sendJson(req, "200 OK", "{\"ok\":true}");
}

// ---- Slice 4: /api/buddy (LCD HUD events + settings) ----
// POST: auth -> 503 write gate (OTA / compacting) -> validate (400) -> enqueue only. Never draws.
static esp_err_t hBuddyPost(httpd_req_t *req) {
  if (!requireAuth(req)) return ESP_OK;
  if (!checkWriteGate(req, false)) return ESP_OK;   // N1
  if (req->content_len == 0) return sendJson(req, "400 Bad Request", "{\"err\":\"empty_body\"}");
  if (req->content_len > HUD_BODY_MAX) return sendJson(req, "413 Payload Too Large", "{\"err\":\"payload_too_large\"}");
  size_t len = 0;
  bool timedOut = false;
  uint8_t *body = readBodyAlloc(req, HUD_BODY_MAX, &len, &timedOut);
  if (timedOut) return sendJson(req, "408 Request Timeout", "{\"err\":\"timeout\"}");
  if (!body) return sendJson(req, "400 Bad Request", "{\"err\":\"bad_body\"}");
  HudEvent ev;
  int ok = hudParseEvent((const char *)body, &ev);
  free(body);
  if (!ok) return sendJson(req, "400 Bad Request", "{\"err\":\"bad_event\"}");
  // Queue full: cheers/nudge events are dropped (spec §5); rest events coalesce into the latest-rest slot (N-R2).
  if (!g_hud_queue) return sendJson(req, "200 OK", "{\"ok\":true,\"queued\":false}");
  if (xQueueSend(g_hud_queue, &ev, 0) != pdTRUE) {
    if (!hudRestOverflow(ev.type)) return sendJson(req, "200 OK", "{\"ok\":true,\"queued\":false}");
    portENTER_CRITICAL(&g_hud_mux);
    hudRestSlotStore(&g_hud_rest_slot, &g_hud_rest_has, &ev);
    portEXIT_CRITICAL(&g_hud_mux);
  }
  return sendJson(req, "200 OK", "{\"ok\":true,\"queued\":true}");
}

static esp_err_t hBuddyGet(httpd_req_t *req) {
  if (!requireAuth(req)) return ESP_OK;
  char buf[320];
  hudSettingsJson(buf, sizeof(buf));
  return sendJson(req, "200 OK", buf);
}

// PUT: any subset of {rest,cheer,nudge,quiet_today,days}. NVS write, so it honours the write gate.
static esp_err_t hBuddyPut(httpd_req_t *req) {
  if (!requireAuth(req)) return ESP_OK;
  if (!checkWriteGate(req, false)) return ESP_OK;   // N1
  if (req->content_len == 0) return sendJson(req, "400 Bad Request", "{\"err\":\"empty_body\"}");
  if (req->content_len > HUD_PUT_MAX) return sendJson(req, "413 Payload Too Large", "{\"err\":\"payload_too_large\"}");
  size_t len = 0;
  uint8_t *body = readBodyAlloc(req, HUD_PUT_MAX, &len);
  if (!body) return sendJson(req, "400 Bad Request", "{\"err\":\"bad_body\"}");
  HudSettings s = hudCfgSnapshot();
  int ok = hudApplySettings((const char *)body, &s, hudTodayYmd());
  free(body);
  if (!ok) return sendJson(req, "400 Bad Request", "{\"err\":\"bad_settings\"}");
  saveHudSettings(s);
  portENTER_CRITICAL(&g_hud_mux);
  g_hud_cfg = s;
  portEXIT_CRITICAL(&g_hud_mux);
  char buf[320];
  hudSettingsJson(buf, sizeof(buf));
  return sendJson(req, "200 OK", buf);
}

// History delete (Reports -> History long-press): DELETE /api/log?t=session|cardio&id=<id>.
// Auth is requireAuth(), exactly as the OTA routes; the write gate is the one every log writer uses
// (503 while OTA / compacting). All month files are filtered under g_fs_mutex, the lock
// append, PUT, month reads and compaction hold, so no rewrite can interleave with any of them.
static esp_err_t hLogDelete(httpd_req_t *req) {
  if (!requireAuth(req)) return ESP_OK;
  if (!checkWriteGate(req)) return ESP_OK;
  if (!profSelect(req)) return ESP_OK;
  char q[96] = "", t[12] = "", id[48] = "";
  if (httpd_req_get_url_query_str(req, q, sizeof(q)) != ESP_OK ||
      httpd_query_key_value(q, "t", t, sizeof(t)) != ESP_OK ||
      httpd_query_key_value(q, "id", id, sizeof(id)) != ESP_OK || !cmpDeleteArgsOk(t, id))
    return sendJson(req, "400 Bad Request", "{\"err\":\"bad_record\"}");
  CmpKeyMatch key = { t, id };
  int months = 0, primary = 0;
  bool err = false, workout = strcmp(t, "session") == 0;
  xSemaphoreTake(g_fs_mutex, portMAX_DELAY);
  // t=session also removes the cardio attached to the workout (same id), in the same locked operation
  int removed = workout ? storeDeleteWorkout(id, &primary, &months, &err) : storeFilterAllMonths(cmpDropKey, &key, &months, &err);
  xSemaphoreGive(g_fs_mutex);
  if (removed > 0) { g_last_workout_ymd = 0; g_hud_rescan = true; }   // nudge: re-derive "logged today"
  if (err) return sendJson(req, "500 Internal Server Error", "{\"err\":\"write_failed\"}");
  if (!removed || (workout && !primary)) return sendJson(req, "404 Not Found", "{\"err\":\"not_found\"}");
  char buf[80];
  snprintf(buf, sizeof(buf), "{\"ok\":true,\"removed\":%d,\"months\":%d,\"cardio\":%d}", removed, months, workout ? removed - primary : 0);
  return sendJson(req, "200 OK", buf);
}

// GET /api/profiles: the profile list with workout counts (device key required).
static esp_err_t hProfilesGet(httpd_req_t *req) {
  if (!requireAuth(req)) return ESP_OK;
  if (!g_prof_ready) return sendJson(req, "500 Internal Server Error", "{\"err\":\"fs_unavailable\"}");
  xSemaphoreTake(g_fs_mutex, portMAX_DELAY);
  String json = profListJson();
  xSemaphoreGive(g_fs_mutex);
  return sendJson(req, "200 OK", json.c_str());
}

// POST /api/profiles: {"op":"create","name":"Alex","color":2} | {"op":"update","id":"p2","name":..,"color":..}
// | {"op":"delete","id":"p2"}. One route for every profile change keeps the handler count within 24.
static esp_err_t hProfilesPost(httpd_req_t *req) {
  if (!requireAuth(req)) return ESP_OK;
  if (!checkWriteGate(req)) return ESP_OK;
  if (!g_prof_ready) return sendJson(req, "500 Internal Server Error", "{\"err\":\"fs_unavailable\"}");
  size_t len = 0;
  uint8_t *body = readBodyAlloc(req, 512, &len);
  if (!body) return sendJson(req, "400 Bad Request", "{\"err\":\"bad_body\"}");
  String j((const char *)body);
  free(body);
  char op[12] = "", id[12] = "", name[PROF_NAME_MAX * 4 + 1] = "";
  profJsonStr(j, 0, "op", op, sizeof(op));
  bool hasId = profJsonStr(j, 0, "id", id, sizeof(id)) >= 0;
  bool hasName = profJsonStr(j, 0, "name", name, sizeof(name)) >= 0;
  int c = j.indexOf("\"color\":");
  int color = c >= 0 ? atoi(j.c_str() + c + 8) : -1;
  if (hasName) {   // trim spaces
    String t(name); t.trim(); strlcpy(name, t.c_str(), sizeof(name));
  }
  if (color < -1 || color > 4) return sendJson(req, "400 Bad Request", "{\"err\":\"bad_color\"}");
  xSemaphoreTake(g_fs_mutex, portMAX_DELAY);
  if (strcmp(op, "create") == 0) {
    if (!hasName || !profNameOk(name)) { xSemaphoreGive(g_fs_mutex); return sendJson(req, "400 Bad Request", "{\"err\":\"bad_name\"}"); }
    int idx = profCreate(name, color < 0 ? g_prof_n % 5 : color);
    xSemaphoreGive(g_fs_mutex);
    if (idx == -2) return sendJson(req, "409 Conflict", "{\"err\":\"profile_limit\"}");
    if (idx < 0) return sendJson(req, "500 Internal Server Error", "{\"err\":\"write_failed\"}");
    String out = profListJson();
    httpd_resp_set_status(req, "201 Created");
    httpd_resp_set_type(req, "application/json");
    httpd_resp_set_hdr(req, "Cache-Control", "no-store");
    return httpd_resp_send(req, out.c_str(), out.length());
  }
  int idx = hasId ? profFind(id) : -1;
  if (idx < 0) { xSemaphoreGive(g_fs_mutex); return sendJson(req, "404 Not Found", "{\"err\":\"profile_not_found\"}"); }
  if (strcmp(op, "update") == 0) {
    if (hasName && !profNameOk(name)) { xSemaphoreGive(g_fs_mutex); return sendJson(req, "400 Bad Request", "{\"err\":\"bad_name\"}"); }
    Prof old = g_profs[idx];
    if (hasName) strlcpy(g_profs[idx].name, name, sizeof(g_profs[idx].name));
    if (color >= 0) g_profs[idx].color = (uint8_t)color;
    bool ok = profSave();
    if (!ok) g_profs[idx] = old;
    xSemaphoreGive(g_fs_mutex);
    if (!ok) return sendJson(req, "500 Internal Server Error", "{\"err\":\"write_failed\"}");
  } else if (strcmp(op, "delete") == 0) {
    bool ok = profDelete(idx);
    if (ok) { g_last_workout_ymd = 0; g_hud_rescan = true; }
    xSemaphoreGive(g_fs_mutex);
    if (!ok) return sendJson(req, "500 Internal Server Error", "{\"err\":\"write_failed\"}");
  } else {
    xSemaphoreGive(g_fs_mutex);
    return sendJson(req, "400 Bad Request", "{\"err\":\"bad_op\"}");
  }
  xSemaphoreTake(g_fs_mutex, portMAX_DELAY);
  String out = profListJson();
  xSemaphoreGive(g_fs_mutex);
  return sendJson(req, "200 OK", out.c_str());
}

#include "buddy_ota.h"   // Slice 7 handlers + rollback-safe boot (needs the helpers above)

static void startHttpServer() {
  if (g_httpd) return;
  httpd_config_t cfg = HTTPD_DEFAULT_CONFIG();
  cfg.core_id = 1;                // Core 1 keeps Wi-Fi on Core 0 (architecture.md §3)
  cfg.task_priority = 2;          // Priority 2 (kept as before)
  cfg.max_open_sockets = 4;       // Lean internal RAM footprint
  cfg.lru_purge_enable = true;    // Evict stale phone keep-alive sockets
  cfg.recv_wait_timeout = 5;
  cfg.send_wait_timeout = 5;
  cfg.stack_size = 8192;
  cfg.max_uri_handlers = 24;       // 24 routes registered (profiles), 0 spare
  cfg.uri_match_fn = httpd_uri_match_wildcard;

  if (httpd_start(&g_httpd, &cfg) != ESP_OK) {
    Serial.println("[http] ERROR: httpd_start failed");
    return;
  }

  const httpd_uri_t routes[] = {
    {"/",           HTTP_GET,  hRoot,         nullptr},
    {"/setup",      HTTP_POST, hSetupPost,    nullptr},
    {"/api/ping",   HTTP_GET,  hPing,         nullptr},
    {"/api/health", HTTP_GET,  hHealth,       nullptr},
    {"/api/pair",   HTTP_POST, hPair,         nullptr},
    {"/api/status", HTTP_GET,  hStatus,       nullptr},
    {"/api/time",   HTTP_POST, hTime,         nullptr},
    {"/api/plan",   HTTP_GET,  hPlanGet,      nullptr},
    {"/api/plan",   HTTP_PUT,  hPlanPut,      nullptr},
    {"/api/meta",   HTTP_GET,  hMetaGet,      nullptr},
    {"/api/meta",   HTTP_PUT,  hMetaPut,      nullptr},
    {"/api/log",    HTTP_GET,  hLogList,      nullptr},
    {"/api/log/*",  HTTP_GET,  hLogMonthGet,  nullptr},
    {"/api/log/*",  HTTP_POST, hLogMonthPost, nullptr},
    {"/api/log/*",  HTTP_PUT,  hLogMonthPut,  nullptr},
    {"/api/log",    HTTP_DELETE, hLogDelete,  nullptr},   // history delete, paired key
    {"/api/react",  HTTP_POST, hReactPost,    nullptr},
    {"/api/buddy",  HTTP_POST, hBuddyPost,    nullptr},
    {"/api/buddy",  HTTP_GET,  hBuddyGet,     nullptr},
    {"/api/buddy",  HTTP_PUT,  hBuddyPut,     nullptr},
    {"/api/ota/arm", HTTP_POST, hOtaArm,      nullptr},   // Slice 7, valid arm
    {"/api/ota",    HTTP_POST, hOtaUpload,    nullptr},   // Slice 7, valid arm
    {"/api/profiles", HTTP_GET,  hProfilesGet,  nullptr},   // profiles list
    {"/api/profiles", HTTP_POST, hProfilesPost, nullptr},   // profiles create / update / delete
  };
  static_assert(sizeof(routes) / sizeof(routes[0]) <= 24, "raise cfg.max_uri_handlers");
  for (const auto &r : routes) httpd_register_uri_handler(g_httpd, &r);
  Serial.println("[http] esp_http_server started on Core 1 (prio 2, 4 sockets)");
}

static void enterSoftApSetup() {
  generateSoftApPass(g_ap_pass);
  g_softap_active = true;
  g_softap_started_at = millis();
  WiFi.disconnect(true);
  WiFi.mode(WIFI_AP);
  WiFi.softAP("Buddy-Setup", g_ap_pass);
  g_dns.start(53, "*", WiFi.softAPIP());
  Serial.printf("[net] SoftAP 'Buddy-Setup' active at %s (password shown on LCD)\n",
                WiFi.softAPIP().toString().c_str());
}

static void startWifiNonBlocking() {
  if (g_wifi_ssid[0] == '\0') {
    enterSoftApSetup();
    return;
  }
  WiFi.setHostname("buddy");
  WiFi.begin(g_wifi_ssid, g_wifi_pass);
  Serial.printf("[net] Connecting to Wi-Fi '%s'...\n", g_wifi_ssid);
}

static void pollNetwork() {
  if (g_softap_active) {
    g_dns.processNextRequest();
    if (g_wifi_ssid[0] != '\0' && (millis() - g_softap_started_at) >= SOFTAP_TIMEOUT_MS) {
      Serial.println("[net] SoftAP setup timed out; returning to Wi-Fi STA");
      g_dns.stop();
      WiFi.softAPdisconnect(true);
      g_softap_active = false;
      WiFi.mode(WIFI_STA);
      g_mdns_started = false;
      WiFi.begin(g_wifi_ssid, g_wifi_pass);
    }
    return;
  }
  if (WiFi.status() == WL_CONNECTED && !g_mdns_started) {
    g_mdns_started = true;
    if (MDNS.begin("buddy")) {
      MDNS.addService("http", "tcp", 80);
      Serial.printf("[net] Connected! http://buddy.local or http://%s\n",
                    WiFi.localIP().toString().c_str());
    } else {
      Serial.printf("[net] Connected! http://%s (mDNS failed)\n",
                    WiFi.localIP().toString().c_str());
    }
    configTzTime("AEST-10", "pool.ntp.org", "time.google.com");
  }
  if (!g_time_ok && time(nullptr) > 1700000000) {
    g_time_ok = true;
    Serial.println("[net] NTP clock synced (AEST-10)");
  }
}
