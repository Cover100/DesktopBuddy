#pragma once
// Slice 7: secure OTA, pure logic (Sage phase2/ota.md §2-§5). No Arduino / IDF / FreeRTOS here:
// host-compiled by tests/host/ota_core_test.c. Covers the arm preflight state machine (120 s, single
// use, size + SHA-256), arm body parsing, the image header checks done on the first bytes of the upload,
// the image tag scan, constant-time digest compare, the post-update health gate and the boot counter.
#include <stdint.h>
#include <stddef.h>
#include <string.h>

#define OTA_ARM_TTL_MS 120000u      // arm expires after 120 s (§3)
#define OTA_ARM_GAP_MS 10000u       // arm rate limit: 1 per 10 s (T10)
#define OTA_MIN_SIZE (64u * 1024u)  // smaller than any real app image
#define OTA_HDR_NEED 112u           // bytes needed for the header checks (project_name ends at 112)
#define OTA_CHIP_ESP32S3 0x0009u    // esp_chip_id_t ESP_CHIP_ID_ESP32S3
#define OTA_DESC_MAGIC 0xABCD5432u  // esp_app_desc_t.magic_word at image offset 32
// Arduino builds carry the core's project_name ("arduino-lib-builder") for every sketch, so it cannot tell
// buddy_workout from buddy_listen (verified on this build). The firmware embeds this tag string and the
// upload must contain it (scanned while streaming); see buddy_ota.h.
#define OTA_IMG_TAG "DBUDDY-IMG:buddy_workout:v1"
#define OTA_TAG_LEN (sizeof(OTA_IMG_TAG) - 1)

typedef struct {
  int armed;
  uint32_t size;
  uint8_t sha[32];
  uint32_t armedAt;
  int hasLast;          // a previous arm exists (rate limit)
  uint32_t lastArmAt;
} OtaArm;

enum {
  OTA_OK = 0,
  OTA_E_BAD_BODY,       // 400
  OTA_E_TOO_BIG,        // 413
  OTA_E_VOICE,          // 503 Retry-After 6
  OTA_E_BUSY,           // 503 Retry-After 3 (compaction)
  OTA_E_SETUP,          // 403 (SoftAP setup mode)
  OTA_E_IN_PROGRESS,    // 409
  OTA_E_RATE,           // 429
  OTA_E_NOT_ARMED,      // 403
  OTA_E_EXPIRED,        // 403
  OTA_E_SIZE_MISMATCH,  // 400
};

static inline int otaHexNib(char c) {
  if (c >= '0' && c <= '9') return c - '0';
  if (c >= 'a' && c <= 'f') return c - 'a' + 10;
  if (c >= 'A' && c <= 'F') return c - 'A' + 10;
  return -1;
}
// 64 hex chars -> 32 bytes. Returns 1 on success.
static inline int otaParseHex32(const char *h, uint8_t out[32]) {
  if (!h) return 0;
  for (int i = 0; i < 32; i++) {
    int a = otaHexNib(h[2 * i]), b = a < 0 ? -1 : otaHexNib(h[2 * i + 1]);
    if (a < 0 || b < 0) return 0;
    out[i] = (uint8_t)(a << 4 | b);
  }
  return otaHexNib(h[64]) < 0;   // exactly 64 hex digits
}
// Body {"size":N,"sha256":"<64 hex>"} without a JSON parser (same style as hPair / hTime).
static inline int otaParseArmBody(const char *b, uint32_t *size, uint8_t sha[32]) {
  if (!b) return 0;
  const char *p = strstr(b, "\"size\"");
  if (!p) return 0;
  p += 6;
  while (*p == ' ' || *p == ':') p++;
  if (*p < '0' || *p > '9') return 0;
  uint64_t v = 0;
  while (*p >= '0' && *p <= '9') { v = v * 10 + (uint64_t)(*p - '0'); if (v > 0xFFFFFFFFull) return 0; p++; }
  const char *q = strstr(b, "\"sha256\"");
  if (!q) return 0;
  q += 8;
  while (*q == ' ' || *q == ':') q++;
  if (*q != '"') return 0;
  q++;
  const char *e = strchr(q, '"');
  if (!e || e - q != 64) return 0;
  if (!otaParseHex32(q, sha)) return 0;
  *size = (uint32_t)v;
  return 1;
}

typedef struct { int voice, compacting, softap, inProgress; } OtaGates;

// POST /api/ota/arm decision. On OTA_OK the arm is stored (replacing any previous one).
static inline int otaArmTry(OtaArm *a, uint32_t now, const OtaGates *g, uint32_t size, const uint8_t sha[32], uint32_t slotSize) {
  if (g->softap) return OTA_E_SETUP;
  if (g->voice) return OTA_E_VOICE;
  if (g->inProgress) return OTA_E_IN_PROGRESS;
  if (g->compacting) return OTA_E_BUSY;
  if (size < OTA_MIN_SIZE) return OTA_E_BAD_BODY;
  if (size > slotSize) return OTA_E_TOO_BIG;
  if (a->hasLast && (uint32_t)(now - a->lastArmAt) < OTA_ARM_GAP_MS) return OTA_E_RATE;
  a->armed = 1; a->size = size; memcpy(a->sha, sha, 32); a->armedAt = now;
  a->hasLast = 1; a->lastArmAt = now;
  return OTA_OK;
}
static inline int otaArmValid(const OtaArm *a, uint32_t now) {
  return a->armed && (uint32_t)(now - a->armedAt) < OTA_ARM_TTL_MS;
}
// POST /api/ota gate. The arm is consumed on the first attempt, whatever happens next (single use, T3).
static inline int otaUploadGate(OtaArm *a, uint32_t now, uint32_t contentLen, uint8_t shaOut[32], uint32_t *sizeOut) {
  if (!a->armed) return OTA_E_NOT_ARMED;
  int expired = (uint32_t)(now - a->armedAt) >= OTA_ARM_TTL_MS;
  a->armed = 0;
  if (expired) return OTA_E_EXPIRED;
  if (contentLen != a->size) return OTA_E_SIZE_MISMATCH;
  memcpy(shaOut, a->sha, 32);
  *sizeOut = a->size;
  return OTA_OK;
}

enum { OTA_IMG_OK = 0, OTA_IMG_SHORT, OTA_IMG_MAGIC, OTA_IMG_CHIP, OTA_IMG_DESC, OTA_IMG_PROJECT };
// Header checks on the first bytes of the upload (§3): image magic 0xE9, chip id (LE at 12-13), app
// descriptor magic at offset 32, project_name (offset 80, 32 bytes) equal to the running image's.
static inline int otaCheckHeader(const uint8_t *b, size_t n, const char *runningProject) {
  if (n < OTA_HDR_NEED) return OTA_IMG_SHORT;
  if (b[0] != 0xE9) return OTA_IMG_MAGIC;
  if ((uint16_t)(b[12] | b[13] << 8) != OTA_CHIP_ESP32S3) return OTA_IMG_CHIP;
  uint32_t m = (uint32_t)b[32] | (uint32_t)b[33] << 8 | (uint32_t)b[34] << 16 | (uint32_t)b[35] << 24;
  if (m != OTA_DESC_MAGIC) return OTA_IMG_DESC;
  char proj[33];
  memcpy(proj, b + 80, 32); proj[32] = '\0';
  if (!runningProject || strcmp(proj, runningProject) != 0) return OTA_IMG_PROJECT;
  return OTA_IMG_OK;
}
static inline const char *otaImgErr(int e) {
  switch (e) {
    case OTA_IMG_SHORT: return "short_image";
    case OTA_IMG_MAGIC: return "bad_magic";
    case OTA_IMG_CHIP: return "wrong_chip";
    case OTA_IMG_DESC: return "bad_descriptor";
    case OTA_IMG_PROJECT: return "wrong_project";
    default: return "ok";
  }
}

// Streaming search for OTA_IMG_TAG across chunk boundaries (KMP; the tag has no long self-overlap).
typedef struct { uint32_t matched; int found; } OtaTagScan;
static inline void otaTagFeed(OtaTagScan *t, const uint8_t *d, size_t n) {
  static const char tag[] = OTA_IMG_TAG;
  for (size_t i = 0; i < n && !t->found; i++) {
    while (t->matched && (char)d[i] != tag[t->matched]) {
      // fall back: longest proper prefix of tag[0..matched) that is also a suffix (computed naively, tag is short)
      uint32_t k = t->matched - 1;
      while (k && memcmp(tag, tag + (t->matched - k), k) != 0) k--;
      t->matched = k;
    }
    if ((char)d[i] == tag[t->matched]) t->matched++;
    if (t->matched == OTA_TAG_LEN) t->found = 1;
  }
}

static inline int otaDigestEq(const uint8_t *a, const uint8_t *b) {   // constant time
  uint8_t d = 0;
  for (int i = 0; i < 32; i++) d |= (uint8_t)(a[i] ^ b[i]);
  return d == 0;
}
static inline uint8_t otaPct(uint32_t done, uint32_t size) {
  if (!size) return 0;
  uint64_t p = (uint64_t)done * 100u / size;
  return (uint8_t)(p > 100 ? 100 : p);
}

// ---- rollback-safe boot (§5) ----
typedef struct { int fsOk, httpdOk, srOk, wifiOk; uint32_t frames, uptimeMs; } OtaHealth;
static inline int otaHealthOk(const OtaHealth *h) {
  return h->fsOk && h->httpdOk && h->srOk && h->wifiOk && h->frames >= 100u && h->uptimeMs >= 20000u;
}
// Boot of a PENDING_VERIFY image: the NVS try counter is incremented first; more than 2 tries => roll back.
static inline int otaBootShouldRollback(uint32_t triesAfterIncrement) { return triesAfterIncrement > 2u; }
#define OTA_DEADLINE_MS 180000u
