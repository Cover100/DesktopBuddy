#pragma once
// Slice 7: secure OTA firmware update (Sage phase2/ota.md). Included by buddy_web.h after the shared
// helpers (sendJson, requireAuth, readBodyAlloc, checkWriteGate) and before startHttpServer().
//
//  POST /api/ota/arm  {"size":N,"sha256":"<64 hex>"}   paired key; 120 s single-use preflight
//  POST /api/ota      raw .bin body (application/octet-stream) paired key; must match the arm
//
// Design notes (see ota.md):
//  - esp_ota_* directly (not Update.h): esp_ota_get_next_update_partition() only ever returns the
//    inactive app0/app1 slot, so the esp_sr model, NVS, LittleFS and the bootloader are never written.
//  - The upload is streamed in 4 KB chunks straight to flash inside the httpd task (as hLogMonthPut
//    streams), hashed with PSA SHA-256 as it goes. Nothing is buffered whole.
//  - Checked before esp_ota_set_boot_partition(): image magic, chip id, app descriptor magic,
//    project_name == running image's, the buddy_workout image tag (Arduino's project_name is the
//    generic "arduino-lib-builder", so the tag is what tells buddy_workout from buddy_listen),
//    total bytes == armed size, whole-image SHA-256 == armed digest, esp_ota_end() image verify.
//  - Rollback: verifyRollbackLater() returns true so the core does not auto-mark the new image valid.
//    otaHealthTick() marks it valid only after the health gate passes; otherwise it rolls back by the
//    180 s deadline (or on the 3rd boot attempt, NVS counter).
#include <esp_ota_ops.h>
#include <esp_app_desc.h>
#include <esp_partition.h>
#include <esp_timer.h>
#include <Preferences.h>
#if __has_include(<psa/crypto.h>)
#include <psa/crypto.h>
#define OTA_PSA 1
#else
#include <mbedtls/sha256.h>
#define OTA_PSA 0
#endif

// Makes sure the tag string is present in every buddy_workout image (otaTagFeed also references it).
__attribute__((used)) static const char g_ota_img_tag[] = OTA_IMG_TAG;

#ifndef BUDDY_OTA_FORCE_UNHEALTHY   // device test D-rollback: build with -DBUDDY_OTA_FORCE_UNHEALTHY=1
#define BUDDY_OTA_FORCE_UNHEALTHY 0
#endif

#define OTA_CHUNK 4096
static bool g_ota_pending_verify = false;   // set by otaBootInit(), read by hOtaArm (N4) and otaHealthTick

static void otaSetErr(const char *e) {
  strncpy(g_ota_last_err, e, sizeof(g_ota_last_err) - 1);
  g_ota_last_err[sizeof(g_ota_last_err) - 1] = '\0';
}

static esp_timer_handle_t g_ota_reboot_timer = nullptr;
static void otaRebootCb(void *) { esp_restart(); }
static void otaScheduleReboot(uint32_t ms) {
  if (!g_ota_reboot_timer) {
    esp_timer_create_args_t a = {};
    a.callback = otaRebootCb;
    a.name = "ota_reboot";
    if (esp_timer_create(&a, &g_ota_reboot_timer) != ESP_OK) { esp_restart(); return; }
  }
  esp_timer_start_once(g_ota_reboot_timer, (uint64_t)ms * 1000ULL);
}

static void otaSendErr(httpd_req_t *req, int e) {
  switch (e) {
    case OTA_E_BAD_BODY:      sendJson(req, "400 Bad Request", "{\"err\":\"bad_body\"}"); break;
    case OTA_E_TOO_BIG:       sendJson(req, "413 Payload Too Large", "{\"err\":\"too_big\"}"); break;
    case OTA_E_VOICE:         httpd_resp_set_hdr(req, "Retry-After", "6");
                              sendJson(req, "503 Service Unavailable", "{\"err\":\"voice_listening\"}"); break;
    case OTA_E_BUSY:          httpd_resp_set_hdr(req, "Retry-After", "3");
                              sendJson(req, "503 Service Unavailable", "{\"err\":\"busy\"}"); break;
    case OTA_E_SETUP:         sendJson(req, "403 Forbidden", "{\"err\":\"setup_mode\"}"); break;
    case OTA_E_IN_PROGRESS:   sendJson(req, "409 Conflict", "{\"err\":\"in_progress\"}"); break;
    case OTA_E_RATE:          httpd_resp_set_hdr(req, "Retry-After", "10");
                              sendJson(req, "429 Too Many Requests", "{\"err\":\"rate\"}"); break;
    case OTA_E_NOT_ARMED:     sendJson(req, "403 Forbidden", "{\"err\":\"not_armed\"}"); break;
    case OTA_E_EXPIRED:       sendJson(req, "403 Forbidden", "{\"err\":\"arm_expired\"}"); break;
    case OTA_E_SIZE_MISMATCH: sendJson(req, "400 Bad Request", "{\"err\":\"size_mismatch\"}"); break;
    default:                  sendJson(req, "500 Internal Server Error", "{\"err\":\"internal\"}"); break;
  }
}

static esp_err_t hOtaArm(httpd_req_t *req) {
  if (!requireAuth(req)) return ESP_OK;
  size_t len = 0;
  char *body = (char *)readBodyAlloc(req, 256, &len);
  if (!body) { otaSendErr(req, OTA_E_BAD_BODY); return ESP_OK; }
  uint32_t size = 0;
  uint8_t sha[32];
  bool ok = otaParseArmBody(body, &size, sha);
  free(body);
  if (!ok) { otaSendErr(req, OTA_E_BAD_BODY); return ESP_OK; }
  const esp_partition_t *next = esp_ota_get_next_update_partition(nullptr);
  if (!next) { sendJson(req, "500 Internal Server Error", "{\"err\":\"no_ota_slot\"}"); return ESP_OK; }
  if (g_ota_pending_verify) {   // N4: esp_ota_begin refuses while this image is pending verify
    httpd_resp_set_hdr(req, "Retry-After", "30");
    sendJson(req, "409 Conflict", "{\"err\":\"pending\"}");
    return ESP_OK;
  }
  OtaGates g = {g_voice_listening ? 1 : 0, g_compacting ? 1 : 0, g_softap_active ? 1 : 0,
                g_ota_phase >= OTA_PH_RECEIVING ? 1 : 0};
  // A running compaction sees this request's httpStamp() (requireAuth) and aborts within one chunk;
  // the arm itself answers 503 busy + Retry-After 3 and the SPA re-arms (ota.md §6).
  int e = otaArmTry(&g_ota_arm, millis(), &g, size, sha, next->size);
  if (e != OTA_OK) { otaSendErr(req, e); return ESP_OK; }
  g_ota_phase = OTA_PH_ARMED;
  g_ota_last_err[0] = '\0';
  char out[96];
  snprintf(out, sizeof(out), "{\"ok\":true,\"expires_in\":%u,\"slot\":\"%s\"}",
           (unsigned)(OTA_ARM_TTL_MS / 1000), next->label);
  sendJson(req, "200 OK", out);
  return ESP_OK;
}

// One recv with the same 6-timeout tolerance as readBodyAlloc (recv_wait_timeout is 5 s).
static int otaRecv(httpd_req_t *req, uint8_t *buf, size_t want) {
  for (int timeouts = 0;;) {
    int n = httpd_req_recv(req, (char *)buf, want);
    if (n == HTTPD_SOCK_ERR_TIMEOUT) { if (++timeouts >= 6) return -1; continue; }
    return n > 0 ? n : -1;
  }
}

static esp_err_t hOtaUpload(httpd_req_t *req) {
  // Every early reject leaves the body unread, so close the socket instead of draining megabytes.
  httpd_resp_set_hdr(req, "Connection", "close");
  if (!requireAuth(req)) return ESP_FAIL;
  if (g_voice_listening) { otaSendErr(req, OTA_E_VOICE); return ESP_FAIL; }    // voice wins (§6)
  if (g_softap_active) { otaSendErr(req, OTA_E_SETUP); return ESP_FAIL; }
  if (g_ota_phase >= OTA_PH_RECEIVING) { otaSendErr(req, OTA_E_IN_PROGRESS); return ESP_FAIL; }
  uint8_t want[32];
  uint32_t size = 0;
  int e = otaUploadGate(&g_ota_arm, millis(), (uint32_t)req->content_len, want, &size);   // consumes the arm
  if (e != OTA_OK) { g_ota_phase = OTA_PH_IDLE; otaSendErr(req, e); return ESP_FAIL; }
  const esp_partition_t *next = esp_ota_get_next_update_partition(nullptr);
  if (!next || size > next->size) { g_ota_phase = OTA_PH_IDLE; otaSendErr(req, OTA_E_TOO_BIG); return ESP_FAIL; }

  uint8_t *buf = (uint8_t *)malloc(OTA_CHUNK);
  if (!buf) { g_ota_phase = OTA_PH_IDLE; sendJson(req, "500 Internal Server Error", "{\"err\":\"oom\"}"); return ESP_FAIL; }

  g_ota_size = size;
  g_ota_bytes = 0;
  g_ota_phase = OTA_PH_RECEIVING;     // LCD shows "Updating", voice events dropped, other writes 503
  bool sleepWas = WiFi.getSleep();
  WiFi.setSleep(false);               // throughput; restored on failure (reboot on success)

  esp_ota_handle_t h = 0;
  bool begun = false;
  const char *err = nullptr;
  const char *status = "400 Bad Request";
  OtaTagScan tag = {0, 0};
#if OTA_PSA
  psa_hash_operation_t sh = PSA_HASH_OPERATION_INIT;
  psa_hash_setup(&sh, PSA_ALG_SHA_256);
#else
  mbedtls_sha256_context sh;
  mbedtls_sha256_init(&sh);
  mbedtls_sha256_starts(&sh, 0);
#endif

  // N3: OTA_WITH_SEQUENTIAL_WRITES erases the inactive slot sector by sector as data is written, so the
  // progress bar doesn't sit at 0% during a multi-second full erase. The write sequence is unchanged.
  // 1) first 512 bytes: header checks before anything touches flash
  size_t hdr = 0;
  while (hdr < 512) {
    int n = otaRecv(req, buf + hdr, 512 - hdr);
    if (n < 0) { err = "recv"; status = "408 Request Timeout"; break; }
    hdr += (size_t)n;
  }
  if (!err) {
    int hc = otaCheckHeader(buf, hdr, esp_app_get_description()->project_name);
    if (hc != OTA_IMG_OK) { err = otaImgErr(hc); status = "422 Unprocessable Entity"; }
  }
  if (!err) {
    if (esp_ota_begin(next, OTA_WITH_SEQUENTIAL_WRITES, &h) != ESP_OK) { err = "ota_begin"; status = "500 Internal Server Error"; }
    else begun = true;
  }
  // 2) stream: hash + tag scan + write, 4 KB at a time
  size_t pending = hdr;
  while (!err) {
    if (pending) {
#if OTA_PSA
      psa_hash_update(&sh, buf, pending);
#else
      mbedtls_sha256_update(&sh, buf, pending);
#endif
      otaTagFeed(&tag, buf, pending);
      if (esp_ota_write(h, buf, pending) != ESP_OK) { err = "flash_write"; status = "500 Internal Server Error"; break; }
      g_ota_bytes = g_ota_bytes + (uint32_t)pending;
      pending = 0;
    }
    if (g_ota_bytes >= size) break;
    size_t w = size - g_ota_bytes;
    if (w > OTA_CHUNK) w = OTA_CHUNK;
    int n = otaRecv(req, buf, w);
    if (n < 0) { err = "recv"; status = "408 Request Timeout"; break; }
    pending = (size_t)n;
  }
  free(buf);
  uint8_t got[32];
  size_t glen = 0;
#if OTA_PSA
  if (psa_hash_finish(&sh, got, sizeof(got), &glen) != PSA_SUCCESS) glen = 0;
#else
  mbedtls_sha256_finish(&sh, got);
  mbedtls_sha256_free(&sh);
  glen = 32;
#endif
  // 3) whole-image checks, then and only then switch the boot slot
  if (!err && g_ota_bytes != size) { err = "short_body"; }
  if (!err && (glen != 32 || !otaDigestEq(got, want))) { err = "sha_mismatch"; status = "422 Unprocessable Entity"; }
  if (!err && !otaTagComplete(&tag)) { err = "bad_image"; status = "422 Unprocessable Entity"; }   // marker missing (or only partial at the end)
  if (!err) {
    esp_err_t r = esp_ota_end(h);   // runs esp_image_verify() on the written slot
    begun = false;
    if (r != ESP_OK) { err = "image_verify"; status = "422 Unprocessable Entity"; }
  }
  if (!err && esp_ota_set_boot_partition(next) != ESP_OK) { err = "set_boot"; status = "500 Internal Server Error"; }

  if (err) {
    if (begun) esp_ota_abort(h);
    otaSetErr(err);
    g_ota_phase = OTA_PH_IDLE;
    g_ota_fail_at = millis() | 1;   // LCD shows "Update failed" briefly
    WiFi.setSleep(sleepWas);
    char out[64];
    snprintf(out, sizeof(out), "{\"err\":\"%s\"}", err);
    sendJson(req, status, out);
    return ESP_FAIL;
  }
  {   // fresh boot counter for the new image (§5)
    Preferences p;
    if (p.begin("buddy_ota", false)) { p.putUChar("tries", 0); p.end(); }
  }
  g_ota_phase = OTA_PH_DONE;          // LCD: "Rebooting"
  char out[96];
  snprintf(out, sizeof(out), "{\"ok\":true,\"rebooting\":true,\"slot\":\"%s\"}", next->label);
  sendJson(req, "200 OK", out);
  otaScheduleReboot(1500);            // let the response flush first
  return ESP_OK;
}

// ---- rollback-safe boot ----
// Tell the Arduino core NOT to mark a freshly booted OTA image valid by itself (esp32-hal-misc.c).
extern "C" bool verifyRollbackLater() { return true; }

static bool g_ota_rolled_back = false;   // the previous boot rolled back from a bad image
static uint32_t g_ota_loop_beats = 0;

static esp_timer_handle_t g_ota_deadline_timer = nullptr;
// Set by otaLogBoot() once Serial.begin has run. otaRollback() is also reached from otaBootInit()
// (3rd-boot path), which runs before Serial.begin, so it must not print there.
static bool g_ota_serial_ready = false;
static void otaRollback(const char *why) {
  // Follow-up 1: before Serial.begin just skip the line. No deferral is needed: a successful rollback
  // reboots immediately (RAM is lost anyway), and skipping adds no delay or blocking to the rollback.
  if (g_ota_serial_ready) Serial.printf("OTA: %s, rolling back\n", why);
  Preferences p;
  if (p.begin("buddy_ota", false)) { p.putBool("rolled", true); p.end(); }
  esp_ota_mark_app_invalid_rollback_and_reboot();
}
// Runs in the esp_timer task (not loop()): fires 180 s after reset if the new image is still
// pending verify. Independent of a hung loop() or a hang while connecting to Wi-Fi.
static void otaDeadlineCb(void *) {
  if (g_ota_pending_verify) otaRollback("health check not passed by the 180 s deadline");
}

// Call once at the very start of setup(), BEFORE Wi-Fi connect begins (Sage check 2, PR #7):
// detects PENDING_VERIFY, bumps the NVS try counter and arms the 180 s rollback deadline timer.
static char g_ota_boot_slot[8] = "";
static uint8_t g_ota_boot_tries = 0;
static uint32_t g_ota_boot_left_ms = 0;
// N6 (Hale PR #7): otaBootInit runs before Serial.begin, so its log lines are printed here instead.
static void otaLogBoot() {
  g_ota_serial_ready = true;   // follow-up 1: Serial is up from here on (rollback lines may print)
  if (!g_ota_pending_verify) return;
  Serial.printf("OTA: pending verify on %s (try %u)\n", g_ota_boot_slot, g_ota_boot_tries);
  if (g_ota_deadline_timer) Serial.printf("OTA: rollback deadline armed (%lu ms left)\n", (unsigned long)g_ota_boot_left_ms);
}

static void otaBootInit() {
  const esp_partition_t *run = esp_ota_get_running_partition();
  esp_ota_img_states_t st;
  if (run && esp_ota_get_state_partition(run, &st) == ESP_OK && st == ESP_OTA_IMG_PENDING_VERIFY) {
    g_ota_pending_verify = true;
    Preferences p;
    uint8_t tries = 0;
    if (p.begin("buddy_ota", false)) { tries = p.getUChar("tries", 0) + 1; p.putUChar("tries", tries); p.end(); }
    strncpy(g_ota_boot_slot, run->label, sizeof(g_ota_boot_slot) - 1);
    g_ota_boot_tries = tries;   // N6: logged later by otaLogBoot(), after Serial.begin
    if (otaBootShouldRollback(tries)) otaRollback("too many boot tries");
    esp_timer_create_args_t a = {};
    a.callback = otaDeadlineCb;
    a.name = "ota_deadline";
    a.dispatch_method = ESP_TIMER_TASK;
    if (esp_timer_create(&a, &g_ota_deadline_timer) == ESP_OK) {
      uint32_t now = millis();
      uint32_t left = now < OTA_DEADLINE_MS ? OTA_DEADLINE_MS - now : 1;   // 180 s counted from reset
      esp_timer_start_once(g_ota_deadline_timer, (uint64_t)left * 1000ULL);
      g_ota_boot_left_ms = left;
    }
  }
  const esp_partition_t *bad = esp_ota_get_last_invalid_partition();
  Preferences q;
  if (q.begin("buddy_ota", true)) { g_ota_rolled_back = q.getBool("rolled", false); q.end(); }
  if (bad && !g_ota_pending_verify) g_ota_rolled_back = true;
}

// From loop(): marks the image valid once healthy. Backup for the esp_timer deadline: if that timer
// could not be created, loop() rolls back at 180 s itself.
static void otaHealthTick(uint32_t now, bool srOk, bool wifiOk) {
  g_ota_loop_beats++;
  if (!g_ota_pending_verify) return;
  OtaHealth hs = {g_fs_ok ? 1 : 0, g_httpd ? 1 : 0, srOk ? 1 : 0, wifiOk ? 1 : 0, g_ota_loop_beats, now};
  if (!BUDDY_OTA_FORCE_UNHEALTHY && otaHealthOk(&hs)) {
    // N1/S2: clear the flag BEFORE marking valid, so a deadline callback firing in this gap sees
    // "not pending" and can't roll back a healthy image. The timer is stopped only AFTER mark-valid
    // succeeds; on failure the flag is restored and the timer keeps running, so the 180 s deadline
    // still rolls back if mark-valid keeps failing (the loop() fallback only covers a missing timer).
    g_ota_pending_verify = false;
    if (esp_ota_mark_app_valid_cancel_rollback() == ESP_OK) {
      if (g_ota_deadline_timer) esp_timer_stop(g_ota_deadline_timer);
      Preferences p;
      if (p.begin("buddy_ota", false)) { p.putUChar("tries", 0); p.putBool("rolled", false); p.end(); }
      Serial.println("OTA: new image marked valid");
    } else {
      g_ota_pending_verify = true;   // retry next loop; the deadline timer is normally still armed
      // Follow-up 2: if the one-shot deadline fired inside the gap above (flag clear, so it did
      // nothing), it is no longer active and the restored flag would have no deadline. Re-arm it for
      // the time left until 180 s from reset (at least 1 s). Chosen over a loop() fallback because the
      // timer also covers a hung loop(), and this branch returns before the loop() fallback anyway.
      if (g_ota_deadline_timer && !esp_timer_is_active(g_ota_deadline_timer)) {
        uint32_t left = otaDeadlineRearmMs(now);   // same clock as the loop() fallback
        esp_timer_start_once(g_ota_deadline_timer, (uint64_t)left * 1000ULL);
      }
    }
    return;
  }
  if (g_ota_deadline_timer == nullptr && now >= OTA_DEADLINE_MS) otaRollback("health check failed by deadline");
}

static const char *otaStateName() {
  if (g_ota_pending_verify) return "pending";
  if (g_ota_rolled_back) return "rolled_back";
  return "valid";
}
static const char *otaPhaseName() {
  uint8_t p = g_ota_phase;
  if (p == OTA_PH_ARMED && !otaArmValid(&g_ota_arm, millis())) return "idle";
  return p == OTA_PH_ARMED ? "armed" : p == OTA_PH_RECEIVING ? "receiving" : p == OTA_PH_DONE ? "rebooting" : "idle";
}
