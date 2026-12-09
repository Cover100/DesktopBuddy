// Desktop Buddy - JELLY BLOB eyes for XIAO ESP32-S3 Plus
// C++ port of the "Jelly blobs" concept (designs/eye-concepts/src/jelly.py + build.py).
// Two soft wobbly cyan blobs that squash/stretch, lean when glancing, drip when sad, bounce when
// happy, and blink down into a flat puddle. Mood changes cross-blend inside a blink.
// Moods (auto-cycle every MOOD_HOLD_MS, button on GPIO3 = next mood):
//   neutral, happy, sad (with drip), surprised, sleepy, angry, curious
//
// Board: "XIAO_ESP32S3_Plus", USB CDC On Boot: Enabled. PSRAM is NOT needed (default "Disabled" is fine):
// the 320x240 frame buffer (150 KB) is allocated in internal RAM.
// Libraries: Adafruit ST7735 and ST7789 Library, Adafruit GFX Library
//
// Drawing: whole frame is rendered into one RGB565 buffer with 4x-vertical / exact-horizontal
// anti-aliased polygon fills, then only the dirty rectangle around each eye is pushed over SPI.

#include <SPI.h>
#include <Adafruit_GFX.h>
#include <Adafruit_ST7789.h>
#include "esp_heap_caps.h"

// ============================ TUNABLES ============================
// Colours (the whole look is one cyan on black)
#define EYE_R 50
#define EYE_G 230
#define EYE_B 255

// Wobble (the jelly shimmer). Per-mood wobble amount lives in the mood table below;
// these scale it globally.
const float WOBBLE_SCALE = 1.0f;     // 0 = rigid blobs, 1 = as rendered, 2 = very jelly
const float WOBBLE_SPEED = 1.0f;     // 1 = as rendered (about 0.6 wobble cycles/s)

// Idle life
const float GLANCE_AMP     = 13.0f;  // px the blobs slide left/right (they also lean 0.010 shear per px)
const float GLANCE_PERIOD  = 2.6f;   // s per left-right glance cycle
const float GLANCE_BIAS    = 0.6f;   // exponent <1 holds each look a little before swinging back
const float BOB_AMP        = 2.0f;   // px slow vertical drift
const float BOB_PERIOD     = 3.1f;   // s
const float BREATH_AMP     = 0.025f; // squash/stretch of breathing (2.5%)
const float BREATH_PERIOD  = 1.9f;   // s
const float BOUNCE_HEIGHT  = 14.0f;  // px, happy hop
const float BOUNCE_PERIOD  = 0.6f;   // s per hop

// Blinks
const uint32_t BLINK_MS     = 260;   // length of a blink (also used for mood-change blends)
const uint32_t BLINK_MIN_MS = 2000;  // random gap between idle blinks
const uint32_t BLINK_MAX_MS = 5000;
const float    BLINK_CLOSED = 0.94f; // 1 - this = remaining openness at the bottom of a blink (0.06)

// Demo
const uint32_t MOOD_HOLD_MS = 4000;  // auto-advance mood this often
const uint32_t FPS_REPORT_MS = 3000; // print measured fps to Serial this often
// ==================================================================

// LCD (identical to buddy_bringup / buddy_eyes)
#define TFT_SCK  7
#define TFT_MOSI 9
#define TFT_CS   2
#define TFT_DC   8
// TFT_RST: -1 (tied to 3V3), TFT_BL: tied to 3V3

// Button (D2). Works with nothing connected: the internal pull-up keeps it HIGH.
#define BUTTON   3

// Reserved for later (I2S mic + amp, not used here):
// #define I2S_BCLK 4
// #define I2S_WS   5
// #define AMP_DIN  6
// #define MIC_SD   1

#include "jelly_core.h"

static inline float blinkCurve(float u) {              // 1 open .. 0.06 closed .. 1 open over u = 0..1
  if (u < 0 || u > 1) return 1.0f;
  return 1.0f - BLINK_CLOSED * sinf(3.14159265f * u);
}

Adafruit_ST7789 tft(&SPI, TFT_CS, TFT_DC, -1);

// ---- state ----
static int moodIdx = NEUTRAL;
static Params curP, fromP, toP;
static bool transActive = false;
static uint32_t transT0 = 0, moodT0 = 0;
static uint32_t blinkStart = 0, nextBlink = 0;
static Box prevBox[2];

static void startMood(int m, uint32_t now) {
  fromP = curP;                                        // blend from whatever is on screen right now
  toP = moodParams(m);
  moodIdx = m;
  transActive = true;
  transT0 = now;
  moodT0 = now;
  Serial.printf("Mood: %s\n", MOOD_NAMES[m]);
}

static bool buttonPressed() {                          // debounced, active low
  static bool stable = HIGH, lastRead = HIGH;
  static uint32_t changedAt = 0;
  bool r = digitalRead(BUTTON);
  uint32_t now = millis();
  if (r != lastRead) { lastRead = r; changedAt = now; }
  if (r != stable && now - changedAt >= 30) {
    stable = r;
    return stable == LOW;
  }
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

void setup() {
  Serial.begin(115200);
  pinMode(BUTTON, INPUT_PULLUP);

  SPI.begin(TFT_SCK, -1, TFT_MOSI, TFT_CS);
  tft.init(240, 320);
  tft.setRotation(1);                                  // landscape 320x240
  tft.setSPISpeed(40000000);
  tft.fillScreen(ST77XX_BLACK);

  C_BG = tft.color565(0, 0, 0);
  C_EYE = tft.color565(EYE_R, EYE_G, EYE_B);

  fb = (uint16_t *)heap_caps_malloc(SCR_W * SCR_H * 2, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
  if (!fb) fb = (uint16_t *)malloc(SCR_W * SCR_H * 2);
  if (!fb) {
    Serial.println("Frame buffer allocation failed");
    while (true) delay(1000);
  }
  for (int i = 0; i < SCR_W * SCR_H; i++) fb[i] = C_BG;
  coreInit();
  gWobbleScale = WOBBLE_SCALE;
  gWobbleSpeed = WOBBLE_SPEED;

  randomSeed(esp_random());
  curP = moodParams(NEUTRAL);
  fromP = toP = curP;
  prevBox[0] = prevBox[1] = boxEmpty();
  uint32_t now = millis();
  moodT0 = now;
  nextBlink = now + random(BLINK_MIN_MS, BLINK_MAX_MS + 1);
  Serial.println("Jelly eyes running");
  Serial.printf("Mood: %s\n", MOOD_NAMES[moodIdx]);
}

void loop() {
  static uint32_t fpsT0 = 0, frames = 0, renderUs = 0, blitUs = 0;
  uint32_t now = millis();
  if (fpsT0 == 0) fpsT0 = now;

  // ---- mood logic: button = next mood now; otherwise every MOOD_HOLD_MS ----
  if (buttonPressed()) startMood((moodIdx + 1) % MOOD_COUNT, now);
  else if (now - moodT0 >= MOOD_HOLD_MS) startMood((moodIdx + 1) % MOOD_COUNT, now);

  float blink = 1.0f;
  if (transActive) {                                   // blend params while the eyes are shut
    float u = (float)(now - transT0) / BLINK_MS;
    if (u >= 1.0f) { curP = toP; transActive = false; }
    else { curP = lerpParams(fromP, toP, smooth01(u)); blink = blinkCurve(u); }
  }
  if (blinkStart == 0 && now >= nextBlink) blinkStart = now;   // idle blink begins
  if (blinkStart != 0) {
    float u = (float)(now - blinkStart) / BLINK_MS;
    if (u >= 1.0f) {
      blinkStart = 0;
      nextBlink = now + random(BLINK_MIN_MS, BLINK_MAX_MS + 1);
    } else {
      float o = blinkCurve(u);
      if (o < blink) blink = o;                        // overlaps with a mood-change blink: take the shut-er one
    }
  }

  // ---- idle life (same formulas as build.jelly_frame) ----
  double t = now / 1000.0;
  float s = sinf(TAU_F * frac1(t / GLANCE_PERIOD));
  float gx = GLANCE_AMP * copysignf(powf(fabsf(s), GLANCE_BIAS), s) * curP.glance;
  float gy = BOB_AMP * sinf(TAU_F * frac1(t / BOB_PERIOD));
  float br = sinf(TAU_F * frac1(t / BREATH_PERIOD));
  float sx = 1.0f + BREATH_AMP * br, sy = 1.0f - BREATH_AMP * br;
  float bL = 0, bR = 0;
  if (curP.bounce > 0.001f) {                          // happy hop, alternating squash & stretch
    float ph = frac1(t / BOUNCE_PERIOD);
    float b = fabsf(sinf(TAU_F * ph));
    bL = -BOUNCE_HEIGHT * b * curP.bounce;
    bR = -BOUNCE_HEIGHT * fabsf(sinf(TAU_F * ph + 0.35f)) * curP.bounce;
    sy *= 1.0f + 0.10f * b * curP.bounce;
    sx *= 1.0f - 0.06f * b * curP.bounce;
  }

  // ---- render into the frame buffer ----
  uint32_t t0 = micros();
  fillBox(prevBox[0], C_BG);
  fillBox(prevBox[1], C_BG);
  Box cur[2];
  renderBlobs(curP, t, gx, gy, sx, sy, bL, bR, blink, cur);
  uint32_t t1 = micros();

  // ---- push only what changed (each eye's old+new bounds; merged if they touch) ----
  Box send0 = boxUnion(cur[0], prevBox[0]), send1 = boxUnion(cur[1], prevBox[1]);
  prevBox[0] = cur[0]; prevBox[1] = cur[1];
  if (boxTouch(send0, send1)) blit(boxUnion(send0, send1));
  else { blit(send0); blit(send1); }
  uint32_t t2 = micros();

  renderUs += t1 - t0; blitUs += t2 - t1; frames++;
  if (now - fpsT0 >= FPS_REPORT_MS) {
    Serial.printf("fps %.1f  (render %lu us, blit %lu us per frame)\n",
                  frames * 1000.0f / (now - fpsT0), (unsigned long)(renderUs / frames),
                  (unsigned long)(blitUs / frames));
    fpsT0 = now; frames = renderUs = blitUs = 0;
  }
}
