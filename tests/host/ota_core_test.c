// Slice 7 host unit tests for buddy_ota_core.h (arm state, body parsing, header checks, tag scan, health).
#include <stdio.h>
#include "../../xiao/buddy_workout/buddy_ota_core.h"

static int fails = 0;
#define CHECK(c) do { if (!(c)) { printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); fails++; } } while (0)

static void mkImage(uint8_t *b, size_t n, uint8_t magic, uint16_t chip, uint32_t desc, const char *proj) {
  memset(b, 0, n);
  b[0] = magic; b[12] = (uint8_t)chip; b[13] = (uint8_t)(chip >> 8);
  b[32] = (uint8_t)desc; b[33] = (uint8_t)(desc >> 8); b[34] = (uint8_t)(desc >> 16); b[35] = (uint8_t)(desc >> 24);
  strncpy((char *)b + 48, "1088015", 32);
  strncpy((char *)b + 80, proj, 32);
}

int main(void) {
  const char *H = "0123456789abcdef0123456789ABCDEF0123456789abcdef0123456789abcdef";
  uint8_t sha[32], sha2[32];
  CHECK(otaParseHex32(H, sha) && sha[0] == 0x01 && sha[15] == 0xEF && sha[31] == 0xef);
  CHECK(!otaParseHex32("zz23456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef", sha2));
  CHECK(!otaParseHex32("0123", sha2));
  uint32_t sz = 0;
  char body[200];
  snprintf(body, sizeof body, "{\"size\":1893392,\"sha256\":\"%s\"}", H);
  CHECK(otaParseArmBody(body, &sz, sha2) && sz == 1893392 && otaDigestEq(sha, sha2));
  snprintf(body, sizeof body, "{\"sha256\": \"%s\", \"size\": 70000}", H);
  CHECK(otaParseArmBody(body, &sz, sha2) && sz == 70000);
  CHECK(!otaParseArmBody("{\"size\":100}", &sz, sha2));
  CHECK(!otaParseArmBody("{\"size\":-5,\"sha256\":\"00\"}", &sz, sha2));
  snprintf(body, sizeof body, "{\"size\":99999999999,\"sha256\":\"%s\"}", H);
  CHECK(!otaParseArmBody(body, &sz, sha2));
  snprintf(body, sizeof body, "{\"size\":70000,\"sha256\":\"%sab\"}", H);   // 66 hex
  CHECK(!otaParseArmBody(body, &sz, sha2));

  // arm state machine
  OtaArm a; memset(&a, 0, sizeof a);
  OtaGates g = {0, 0, 0, 0};
  const uint32_t SLOT = 0x300000;
  CHECK(otaArmTry(&a, 1000, &g, 1000, sha, SLOT) == OTA_E_BAD_BODY);         // < 64 KB
  CHECK(otaArmTry(&a, 1000, &g, SLOT + 1, sha, SLOT) == OTA_E_TOO_BIG);
  g.voice = 1; CHECK(otaArmTry(&a, 1000, &g, 200000, sha, SLOT) == OTA_E_VOICE); g.voice = 0;
  g.compacting = 1; CHECK(otaArmTry(&a, 1000, &g, 200000, sha, SLOT) == OTA_E_BUSY); g.compacting = 0;
  g.softap = 1; CHECK(otaArmTry(&a, 1000, &g, 200000, sha, SLOT) == OTA_E_SETUP); g.softap = 0;
  g.inProgress = 1; CHECK(otaArmTry(&a, 1000, &g, 200000, sha, SLOT) == OTA_E_IN_PROGRESS); g.inProgress = 0;
  CHECK(!a.armed);
  CHECK(otaArmTry(&a, 1000, &g, 200000, sha, SLOT) == OTA_OK && a.armed && otaArmValid(&a, 1000));
  CHECK(otaArmTry(&a, 5000, &g, 200000, sha, SLOT) == OTA_E_RATE);           // 1 per 10 s
  CHECK(otaArmTry(&a, 11000, &g, 200000, sha, SLOT) == OTA_OK);
  uint8_t got[32]; uint32_t gsz = 0;
  CHECK(otaUploadGate(&a, 12000, 199999, got, &gsz) == OTA_E_SIZE_MISMATCH && !a.armed);   // consumed
  CHECK(otaUploadGate(&a, 12001, 200000, got, &gsz) == OTA_E_NOT_ARMED);                   // single use
  CHECK(otaArmTry(&a, 30000, &g, 200000, sha, SLOT) == OTA_OK);
  CHECK(otaUploadGate(&a, 30000 + OTA_ARM_TTL_MS, 200000, got, &gsz) == OTA_E_EXPIRED && !a.armed);
  CHECK(otaArmTry(&a, 200000, &g, 200000, sha, SLOT) == OTA_OK && !otaArmValid(&a, 200000 + OTA_ARM_TTL_MS));
  CHECK(otaUploadGate(&a, 200000 + OTA_ARM_TTL_MS - 1, 200000, got, &gsz) == OTA_OK && gsz == 200000 && otaDigestEq(got, sha));
  CHECK(otaUploadGate(&a, 200001, 200000, got, &gsz) == OTA_E_NOT_ARMED);
  // millis() wrap: arm just before the 32-bit wrap stays valid
  CHECK(otaArmTry(&a, 0xFFFFFF00u, &g, 200000, sha, SLOT) == OTA_OK && otaArmValid(&a, 0x00001000u));

  // image header
  uint8_t img[256];
  mkImage(img, sizeof img, 0xE9, 9, OTA_DESC_MAGIC, "arduino-lib-builder");
  CHECK(otaCheckHeader(img, sizeof img, "arduino-lib-builder") == OTA_IMG_OK);
  CHECK(otaCheckHeader(img, 100, "arduino-lib-builder") == OTA_IMG_SHORT);
  CHECK(otaCheckHeader(img, sizeof img, "other") == OTA_IMG_PROJECT);
  mkImage(img, sizeof img, 0xE8, 9, OTA_DESC_MAGIC, "arduino-lib-builder");
  CHECK(otaCheckHeader(img, sizeof img, "arduino-lib-builder") == OTA_IMG_MAGIC);
  mkImage(img, sizeof img, 0xE9, 0x0005, OTA_DESC_MAGIC, "arduino-lib-builder");   // ESP32-C3
  CHECK(otaCheckHeader(img, sizeof img, "arduino-lib-builder") == OTA_IMG_CHIP);
  mkImage(img, sizeof img, 0xE9, 9, 0x12345678, "arduino-lib-builder");           // bootloader / merged / partitions
  CHECK(otaCheckHeader(img, sizeof img, "arduino-lib-builder") == OTA_IMG_DESC);
  CHECK(!strcmp(otaImgErr(OTA_IMG_CHIP), "wrong_chip"));

  // tag scan across chunk boundaries
  static uint8_t big[5000];
  memset(big, 'D', sizeof big);
  memcpy(big + 4090, OTA_IMG_TAG, OTA_TAG_LEN);
  for (size_t cut = 1; cut < 64; cut++) {
    OtaTagScan t = {0, 0};
    for (size_t o = 0; o < sizeof big; o += cut) otaTagFeed(&t, big + o, o + cut > sizeof big ? sizeof big - o : cut);
    if (!t.found) { printf("tag not found cut %zu\n", cut); fails++; }
  }
  memset(big, 'D', sizeof big);
  memcpy(big + 100, OTA_IMG_TAG, OTA_TAG_LEN - 1);   // truncated tag only
  { OtaTagScan t = {0, 0}; otaTagFeed(&t, big, sizeof big); CHECK(!t.found); }
  { OtaTagScan t = {0, 0}; const char *s = "DBUDDY-DBUDDY-IMG:buddy_workout:v1"; otaTagFeed(&t, (const uint8_t *)s, strlen(s)); CHECK(t.found); }

  uint8_t x[32] = {0}, y[32] = {0}; y[31] = 1;
  CHECK(otaDigestEq(x, x) && !otaDigestEq(x, y));
  CHECK(otaPct(0, 100) == 0 && otaPct(50, 200) == 25 && otaPct(300, 200) == 100 && otaPct(5, 0) == 0);

  OtaHealth h = {1, 1, 1, 1, 100, 20000};
  CHECK(otaHealthOk(&h));
  h.wifiOk = 0; CHECK(!otaHealthOk(&h)); h.wifiOk = 1;
  h.srOk = 0; CHECK(!otaHealthOk(&h)); h.srOk = 1;
  h.fsOk = 0; CHECK(!otaHealthOk(&h)); h.fsOk = 1;
  h.frames = 99; CHECK(!otaHealthOk(&h)); h.frames = 100;
  h.uptimeMs = 19999; CHECK(!otaHealthOk(&h));
  CHECK(!otaBootShouldRollback(1) && !otaBootShouldRollback(2) && otaBootShouldRollback(3));

  if (fails) { printf("%d failure(s)\n", fails); return 1; }
  printf("ota core: all checks passed\n");
  return 0;
}
