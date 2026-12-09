// Desktop Buddy - buddy_listen: JELLY eyes + offline wake word + voice commands (ESP-SR)
// XIAO ESP32-S3 Plus, ST7789 320x240, INMP441 I2S mic, MAX98357A amp.
//
// Say the wake word ("Hi ESP" by default). The eyes perk up (surprised -> curious), an optional chirp
// plays, then the buddy listens for LISTEN_MS for one of these commands:
//   "go to sleep"                 -> sleepy
//   "wake up"                     -> neutral
//   "are you happy" / "be happy"  -> happy
//   "be angry"                    -> angry
//   "whats up" / "what is up"     -> curious
// A recognised command sets the mood (it stays until the next command). Silence -> back to the mood
// it had before the wake word. Button (GPIO3) still steps through moods by hand.
// Serial 115200 prints WAKE / CMD (with MultiNet probability) / TIMEOUT events, fps and mic level.
//
// IMPORTANT build settings (see README.md in this folder):
//   Board "ESP32S3 Dev Module" (NOT the XIAO entry: it has no ESP SR partition scheme),
//   Flash Size 16MB, Partition Scheme "ESP SR 16M (3MB APP/6MB SPIFFS/3.9MB MODEL)", PSRAM "OPI PSRAM",
//   USB CDC On Boot "Enabled". One-time: copy model/srmodels.bin into the core (README step 2).
//
// Libraries: Adafruit ST7735 and ST7789 Library, Adafruit GFX Library. ESP_SR / ESP_I2S come with the core.

#include <SPI.h>
#include <Adafruit_GFX.h>
#include <Adafruit_ST7789.h>
#include <ESP_I2S.h>
#include <ESP_SR.h>        // not used directly: including it makes the IDE copy srmodels.bin and flash it to 0xC10000
#include "esp_heap_caps.h"
#include "buddy_sr.h"

// ============================ TUNABLES ============================
// --- voice ---
const int      LISTEN_MS       = 5000;  // command window after the wake word
const float    WAKE_THRESHOLD  = 0.0f;  // 0 = model default (~0.63). Raise (e.g. 0.75) if it wakes by itself
const float    CMD_THRESHOLD   = 0.0f;  // 0 = MultiNet default
const float    CMD_MIN_PROB    = 0.0f;  // ignore commands reported below this probability (0 = accept all)
const float    MIC_GAIN        = 16.0f; // digital gain on the mic's top 16 bits (16 = ">> 12" of the raw 32-bit word)
const bool     CHIRP_ON_WAKE   = true;  // little rising beep through the amp on wake
const float    CHIRP_VOLUME    = 0.08f; // 0..1 of full scale
const uint32_t PERK_MS         = 450;   // how long the "surprised" perk-up shows before the curious listening look
const bool     PRINT_MIC_LEVEL = true;  // add the AFE input level to the fps line

// --- eyes (same as jelly_eyes) ---
#define EYE_R 50
#define EYE_G 230
#define EYE_B 255
const float WOBBLE_SCALE = 1.0f;
const float WOBBLE_SPEED = 1.0f;
const float GLANCE_AMP     = 13.0f;
const float GLANCE_PERIOD  = 2.6f;
const float GLANCE_BIAS    = 0.6f;
const float BOB_AMP        = 2.0f;
const float BOB_PERIOD     = 3.1f;
const float BREATH_AMP     = 0.025f;
const float BREATH_PERIOD  = 1.9f;
const float BOUNCE_HEIGHT  = 14.0f;
const float BOUNCE_PERIOD  = 0.6f;
const uint32_t BLINK_MS     = 260;
const uint32_t BLINK_MIN_MS = 2000;
const uint32_t BLINK_MAX_MS = 5000;
const float    BLINK_CLOSED = 0.94f;
const uint32_t FPS_REPORT_MS = 3000;
const size_t   FB_INTERNAL_RESERVE = 48 * 1024;  // keep this much internal RAM free, else frame buffer goes to PSRAM
// ==================================================================

// LCD
#define TFT_SCK  7
#define TFT_MOSI 9
#define TFT_CS   2
#define TFT_DC   8
#define BUTTON   3
// I2S: mic and amp share BCLK/WS
#define I2S_BCLK 4
#define I2S_WS   5
#define AMP_DIN  6
#define MIC_SD   1
#define SAMPLE_RATE 16000

#include "jelly_core.h"

// ---- commands ----
enum { CMD_SLEEP, CMD_WAKEUP, CMD_HAPPY, CMD_ANGRY, CMD_WHATSUP, CMD_COUNT };
static const bsr_cmd_t COMMANDS[] = {
  {CMD_SLEEP,   "go to sleep"},
  {CMD_WAKEUP,  "wake up"},
  {CMD_HAPPY,   "are you happy"},
  {CMD_HAPPY,   "be happy"},
  {CMD_ANGRY,   "be angry"},
  {CMD_WHATSUP, "whats up"},
  {CMD_WHATSUP, "what is up"},
};
static const int CMD_MOOD[CMD_COUNT] = {SLEEPY, NEUTRAL, HAPPY, ANGRY, CURIOUS};
static const char *CMD_NAME[CMD_COUNT] = {"go to sleep", "wake up", "be happy", "be angry", "whats up"};

static inline float blinkCurve(float u) {
  if (u < 0 || u > 1) return 1.0f;
  return 1.0f - BLINK_CLOSED * sinf(3.14159265f * u);
}

Adafruit_ST7789 tft(&SPI, TFT_CS, TFT_DC, -1);
I2SClass i2s;

// ================= audio: mic -> AFE, chirp -> amp =================
// INMP441 (L/R=GND) sends 24-bit two's-complement samples MSB-aligned in a 32-bit LEFT slot.
// AFE wants 16 kHz mono int16. Per sample: s24 = raw >> 8, DC-blocking high-pass, then
// out = s24 / 256 * MIC_GAIN (i.e. top 16 bits times the gain), saturated to int16.
static volatile uint32_t micMuteUntil = 0;   // zeros go to the AFE while the chirp plays
static volatile uint32_t micClips = 0;
static int32_t *micRaw = nullptr;
static int micRawN = 0;
static float hpX = 0, hpY = 0;

static int fillMic(void *, int16_t *out, int n) {
  if (micRawN < n) {
    free(micRaw);
    micRaw = (int32_t *)heap_caps_malloc(n * sizeof(int32_t), MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    micRawN = micRaw ? n : 0;
    if (!micRaw) return -1;
  }
  size_t want = n * sizeof(int32_t), got = 0;
  while (got < want) {
    size_t r = i2s.readBytes((char *)micRaw + got, want - got);
    if (r == 0) return -1;
    got += r;
  }
  const bool mute = (int32_t)(micMuteUntil - millis()) > 0;
  const float k = MIC_GAIN / 256.0f;
  for (int i = 0; i < n; i++) {
    float x = (float)(micRaw[i] >> 8);         // signed 24-bit
    hpY = x - hpX + 0.995f * hpY;              // DC blocker (~13 Hz corner at 16 kHz)
    hpX = x;
    float v = hpY * k;
    if (v > 32767.0f) { v = 32767.0f; micClips = micClips + 1; }
    else if (v < -32768.0f) { v = -32768.0f; micClips = micClips + 1; }
    out[i] = mute ? 0 : (int16_t)v;
  }
  return n;
}

static TaskHandle_t chirpTask = nullptr;
static void chirpLoop(void *) {
  static int32_t buf[240];
  const int total = SAMPLE_RATE * 140 / 1000;  // 140 ms rising "bwip"
  for (;;) {
    ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
    micMuteUntil = millis() + 140 + 120;       // mute the mic for the chirp + DMA tail
    float ph = 0;
    for (int done = 0; done < total;) {
      int n = min(240, total - done);
      for (int i = 0; i < n; i++) {
        float u = (float)(done + i) / total;
        float f = 900.0f + 1500.0f * u * u;     // 900 -> 2400 Hz sweep
        ph += TAU_F * f / SAMPLE_RATE;
        if (ph > TAU_F) ph -= TAU_F;
        float env = sinf(3.14159265f * u);      // soft in/out, no clicks
        buf[i] = (int32_t)(sinf(ph) * env * CHIRP_VOLUME * 2147483647.0f);
      }
      i2s.write((const uint8_t *)buf, n * sizeof(int32_t));
      done += n;
    }
    memset(buf, 0, sizeof(buf));
    i2s.write((const uint8_t *)buf, sizeof(buf));
  }
}

// ============================ eyes state ============================
static int moodIdx = NEUTRAL, moodBeforeWake = NEUTRAL;
static Params curP, fromP, toP;
static bool transActive = false;
static uint32_t transT0 = 0;
static uint32_t blinkStart = 0, nextBlink = 0;
static Box prevBox[2];
static bool srOk = false, listening = false;
static uint32_t perkUntil = 0;

static void startMood(int m, uint32_t now) {
  if (m == moodIdx && !transActive) return;
  fromP = curP;
  toP = moodParams(m);
  moodIdx = m;
  transActive = true;
  transT0 = now;
  Serial.printf("Mood: %s\n", MOOD_NAMES[m]);
}

static bool buttonPressed() {
  static bool stable = HIGH, lastRead = HIGH;
  static uint32_t changedAt = 0;
  bool r = digitalRead(BUTTON);
  uint32_t now = millis();
  if (r != lastRead) { lastRead = r; changedAt = now; }
  if (r != stable && now - changedAt >= 30) { stable = r; return stable == LOW; }
  return false;
}

static inline void fillBox(const Box &b, uint16_t col) {
  if (boxIsEmpty(b)) return;
  for (int y = b.y0; y <= b.y1; y++) {
    uint16_t *row = fb + y * SCR_W;
    for (int x = b.x0; x <= b.x1; x++) row[x] = col;
  }
}

static void blit(const Box &b) {
  if (boxIsEmpty(b)) return;
  int w = b.x1 - b.x0 + 1, h = b.y1 - b.y0 + 1;
  tft.startWrite();
  tft.setAddrWindow(b.x0, b.y0, w, h);
  for (int y = b.y0; y <= b.y1; y++) tft.writePixels(fb + y * SCR_W + b.x0, w);
  tft.endWrite();
}

static void printHeap(const char *tag) {
  Serial.printf("[heap %s] internal free %u (largest %u), PSRAM free %u\n", tag,
                (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
                (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
                (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM));
}

void setup() {
  Serial.begin(115200);
  delay(300);
  Serial.println("\nbuddy_listen starting");
  pinMode(BUTTON, INPUT_PULLUP);

  SPI.begin(TFT_SCK, -1, TFT_MOSI, TFT_CS);
  tft.init(240, 320);
  tft.setRotation(1);
  tft.setSPISpeed(40000000);
  tft.fillScreen(ST77XX_BLACK);
  C_BG = tft.color565(0, 0, 0);
  C_EYE = tft.color565(EYE_R, EYE_G, EYE_B);

  if (!psramFound()) Serial.println("WARNING: no PSRAM. Set Tools > PSRAM > \"OPI PSRAM\" (ESP-SR needs it).");
  printHeap("boot");

  // I2S full duplex: TX -> amp (GPIO6), RX <- mic (GPIO1), 16 kHz, 32-bit, mono LEFT slot
  i2s.setPins(I2S_BCLK, I2S_WS, AMP_DIN, MIC_SD);
  if (!i2s.begin(I2S_MODE_STD, SAMPLE_RATE, I2S_DATA_BIT_WIDTH_32BIT, I2S_SLOT_MODE_MONO, I2S_STD_SLOT_LEFT)) {
    Serial.println("I2S failed to start");
  } else {
    if (CHIRP_ON_WAKE) xTaskCreatePinnedToCore(chirpLoop, "chirp", 3072, nullptr, 3, &chirpTask, 1);
    bsr_config_t cfg = {};
    cfg.fill = fillMic;
    cfg.cmds = COMMANDS;
    cfg.n_cmds = sizeof(COMMANDS) / sizeof(COMMANDS[0]);
    cfg.listen_ms = LISTEN_MS;
    cfg.wake_threshold = WAKE_THRESHOLD;
    cfg.cmd_threshold = CMD_THRESHOLD;
    cfg.feed_core = 0;     // audio work on core 0; the eyes (loop) keep core 1 to themselves
    cfg.detect_core = 0;
    char wn[32] = "", ww[64] = "";
    uint32_t t0 = millis();
    esp_err_t e = bsr_start(&cfg, wn, sizeof(wn), ww, sizeof(ww));
    srOk = (e == ESP_OK);
    if (srOk) {
      Serial.printf("ESP-SR ready in %lu ms: wake word '%s' (%s), %u command phrases, feed chunk %d samples\n",
                    (unsigned long)(millis() - t0), ww, wn, (unsigned)cfg.n_cmds, bsr_feed_chunk());
      for (auto &c : COMMANDS) Serial.printf("  cmd %d: \"%s\" -> %s\n", c.command_id, c.phrase, MOOD_NAMES[CMD_MOOD[c.command_id]]);
    } else {
      Serial.printf("ESP-SR failed to start (%s). Eyes run without voice. Check README: PSRAM, partition, srmodels.bin\n", esp_err_to_name(e));
    }
  }
  printHeap("after SR");

  const size_t fbBytes = SCR_W * SCR_H * 2;
  bool inPsram = false;
  if (heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT) >= fbBytes + FB_INTERNAL_RESERVE)
    fb = (uint16_t *)heap_caps_malloc(fbBytes, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
  if (!fb) { fb = (uint16_t *)heap_caps_malloc(fbBytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT); inPsram = fb != nullptr; }
  if (!fb) { Serial.println("Frame buffer allocation failed"); while (true) delay(1000); }
  Serial.printf("Frame buffer (%u bytes) in %s\n", (unsigned)fbBytes, inPsram ? "PSRAM" : "internal RAM");
  printHeap("after fb");
  for (int i = 0; i < SCR_W * SCR_H; i++) fb[i] = C_BG;
  coreInit();
  gWobbleScale = WOBBLE_SCALE;
  gWobbleSpeed = WOBBLE_SPEED;

  randomSeed(esp_random());
  curP = moodParams(srOk ? NEUTRAL : SAD);
  moodIdx = srOk ? NEUTRAL : SAD;
  fromP = toP = curP;
  prevBox[0] = prevBox[1] = boxEmpty();
  nextBlink = millis() + random(BLINK_MIN_MS, BLINK_MAX_MS + 1);
  Serial.printf("Mood: %s\n", MOOD_NAMES[moodIdx]);
}

static void handleVoice(uint32_t now) {
  bsr_event_t e;
  while (bsr_get_event(&e, 0)) {
    if (e.type == BSR_EVT_WAKE) {
      if (!listening) moodBeforeWake = moodIdx;
      listening = true;
      perkUntil = now + PERK_MS;
      startMood(SURPRISED, now);
      if (chirpTask) xTaskNotifyGive(chirpTask);
      Serial.printf("WAKE  word %d (model %d)  level %.1f dBFS  -> listening %d ms\n",
                    e.wake_word_index, e.wake_model_index, e.volume_db, LISTEN_MS);
    } else if (e.type == BSR_EVT_COMMAND) {
      listening = false; perkUntil = 0;
      bool known = e.command_id >= 0 && e.command_id < CMD_COUNT;
      if (known && e.prob >= CMD_MIN_PROB) {
        Serial.printf("CMD   id %d \"%s\" (heard \"%s\")  prob %.3f  -> %s\n", e.command_id, CMD_NAME[e.command_id],
                      e.text, e.prob, MOOD_NAMES[CMD_MOOD[e.command_id]]);
        startMood(CMD_MOOD[e.command_id], now);
      } else {
        Serial.printf("CMD   id %d (heard \"%s\") prob %.3f ignored\n", e.command_id, e.text, e.prob);
        startMood(moodBeforeWake, now);
      }
    } else {
      listening = false; perkUntil = 0;
      Serial.println("TIMEOUT  no command heard -> back to idle");
      startMood(moodBeforeWake, now);
    }
  }
  if (listening && perkUntil && (int32_t)(now - perkUntil) >= 0) {   // perk-up over: curious listening look
    perkUntil = 0;
    startMood(CURIOUS, now);
  }
}

void loop() {
  static uint32_t fpsT0 = 0, frames = 0, renderUs = 0, blitUs = 0;
  uint32_t now = millis();
  if (fpsT0 == 0) fpsT0 = now;

  if (srOk) handleVoice(now);
  if (buttonPressed()) startMood((moodIdx + 1) % MOOD_COUNT, now);

  float blink = 1.0f;
  if (transActive) {
    float u = (float)(now - transT0) / BLINK_MS;
    if (u >= 1.0f) { curP = toP; transActive = false; }
    else { curP = lerpParams(fromP, toP, smooth01(u)); blink = blinkCurve(u); }
  }
  if (blinkStart == 0 && now >= nextBlink && !listening) blinkStart = now;
  if (blinkStart != 0) {
    float u = (float)(now - blinkStart) / BLINK_MS;
    if (u >= 1.0f) { blinkStart = 0; nextBlink = now + random(BLINK_MIN_MS, BLINK_MAX_MS + 1); }
    else { float o = blinkCurve(u); if (o < blink) blink = o; }
  }

  double t = now / 1000.0;
  float s = sinf(TAU_F * frac1(t / GLANCE_PERIOD));
  float gx = GLANCE_AMP * copysignf(powf(fabsf(s), GLANCE_BIAS), s) * curP.glance;
  float gy = BOB_AMP * sinf(TAU_F * frac1(t / BOB_PERIOD));
  float br = sinf(TAU_F * frac1(t / BREATH_PERIOD));
  float sx = 1.0f + BREATH_AMP * br, sy = 1.0f - BREATH_AMP * br;
  float bL = 0, bR = 0;
  if (curP.bounce > 0.001f) {
    float ph = frac1(t / BOUNCE_PERIOD);
    float b = fabsf(sinf(TAU_F * ph));
    bL = -BOUNCE_HEIGHT * b * curP.bounce;
    bR = -BOUNCE_HEIGHT * fabsf(sinf(TAU_F * ph + 0.35f)) * curP.bounce;
    sy *= 1.0f + 0.10f * b * curP.bounce;
    sx *= 1.0f - 0.06f * b * curP.bounce;
  }

  uint32_t t0 = micros();
  fillBox(prevBox[0], C_BG);
  fillBox(prevBox[1], C_BG);
  Box cur[2];
  renderBlobs(curP, t, gx, gy, sx, sy, bL, bR, blink, cur);
  uint32_t t1 = micros();
  Box send0 = boxUnion(cur[0], prevBox[0]), send1 = boxUnion(cur[1], prevBox[1]);
  prevBox[0] = cur[0]; prevBox[1] = cur[1];
  if (boxTouch(send0, send1)) blit(boxUnion(send0, send1));
  else { blit(send0); blit(send1); }
  uint32_t t2 = micros();

  renderUs += t1 - t0; blitUs += t2 - t1; frames++;
  if (now - fpsT0 >= FPS_REPORT_MS) {
    Serial.printf("fps %.1f  (render %lu us, blit %lu us)", frames * 1000.0f / (now - fpsT0),
                  (unsigned long)(renderUs / frames), (unsigned long)(blitUs / frames));
    if (PRINT_MIC_LEVEL && srOk) Serial.printf("  | mic %.1f dBFS, clips %lu", bsr_volume_db(), (unsigned long)micClips);
    Serial.println();
    fpsT0 = now; frames = renderUs = blitUs = 0; micClips = 0;
  }
}
