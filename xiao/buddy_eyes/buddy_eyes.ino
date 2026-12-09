// Desktop Buddy - expressive eyes for XIAO ESP32-S3 Plus
// C++ port of pico/eyes_demo.py: solid single-colour cyan round eyes with pupils,
// highlights and mood eyelids (neutral, happy, surprised, sleepy, angry, sad),
// random blinking and glancing. Moods cycle every 4 s; the button jumps to the next mood.
//
// Board: "XIAO_ESP32S3_Plus", USB CDC On Boot: Enabled
// Libraries: Adafruit ST7735 and ST7789 Library, Adafruit GFX Library
// Display setup identical to xiao/buddy_bringup/buddy_bringup.ino (verified on the breadboard).

#include <SPI.h>
#include <Adafruit_GFX.h>
#include <Adafruit_ST7789.h>

// LCD
#define TFT_SCK  7
#define TFT_MOSI 9
#define TFT_CS   2
#define TFT_DC   8
// TFT_RST: -1 (tied to 3V3), TFT_BL: tied to 3V3

// Button (D2)
#define BUTTON   3

// Reserved for later (I2S mic + amp, not used in this sketch):
// #define I2S_BCLK 4   // mic SCK / amp BCLK (shared)
// #define I2S_WS   5   // mic WS  / amp LRC  (shared)
// #define AMP_DIN  6
// #define MIC_SD   1

Adafruit_ST7789 tft(&SPI, TFT_CS, TFT_DC, -1);

// ---- geometry (same as eyes_demo.py) ----
const int W = 320, H = 240;
const int EW = 140, EH = 140;              // size of one eye's drawing area
const int EYES_X[2] = {90, 230};           // eye centres on screen
const int EYES_Y = 120;
const int R = 60;                          // eye radius
const int P = 38;                          // pupil radius
const int CX = EW / 2, CY = EH / 2;

GFXcanvas16 eyeL(EW, EH);
GFXcanvas16 eyeR(EW, EH);

uint16_t BLACK, EYE_COL, WHITE;

enum Mood { NEUTRAL, HAPPY, SURPRISED, SLEEPY, ANGRY, SAD, MOOD_COUNT };
const char *MOOD_NAMES[MOOD_COUNT] = {"neutral", "happy", "surprised", "sleepy", "angry", "sad"};

// Python-style floor division (//) for the highlight offsets
static inline int floordiv(int a, int b) {
  int q = a / b;
  if ((a % b != 0) && ((a < 0) != (b < 0))) q--;
  return q;
}

static inline long rnd(long a, long b) {   // inclusive, like eyes_demo.rnd()
  return random(a, b + 1);
}

// ---------------------------------------------------------------------------
// MicroPython framebuf rasterisers, reimplemented so the shapes match the Pico
// pixel for pixel (Adafruit's own fillEllipse / fillTriangle round differently).
// ---------------------------------------------------------------------------

static void hspan(GFXcanvas16 &c, int x, int y, int w, uint16_t col) {
  if (w > 0) c.writeFastHLine(x, y, w, col);   // clipped by GFXcanvas16
}

// framebuf ellipse, filled
static void fbEllipse(GFXcanvas16 &c, int cx, int cy, int xr, int yr, uint16_t col) {
  if (xr == 0 && yr == 0) { c.drawPixel(cx, cy, col); return; }
  int two_a = 2 * xr * xr;
  int two_b = 2 * yr * yr;
  int x = xr, y = 0;
  int xchange = yr * yr * (1 - 2 * xr);
  int ychange = xr * xr;
  int err = 0;
  int stopx = two_b * xr;
  int stopy = 0;
  while (stopx >= stopy) {
    hspan(c, cx, cy - y, x + 1, col);
    hspan(c, cx - x, cy - y, x + 1, col);
    hspan(c, cx - x, cy + y, x + 1, col);
    hspan(c, cx, cy + y, x + 1, col);
    y += 1;
    stopy += two_a;
    err += ychange;
    ychange += two_a;
    if ((2 * err + xchange) > 0) {
      x -= 1;
      stopx -= two_b;
      err += xchange;
      xchange += two_b;
    }
  }
  x = 0;
  y = yr;
  xchange = yr * yr;
  ychange = xr * xr * (1 - 2 * yr);
  err = 0;
  stopx = 0;
  stopy = two_a * yr;
  while (stopx <= stopy) {
    hspan(c, cx, cy - y, x + 1, col);
    hspan(c, cx - x, cy - y, x + 1, col);
    hspan(c, cx - x, cy + y, x + 1, col);
    hspan(c, cx, cy + y, x + 1, col);
    x += 1;
    stopx += two_b;
    err += xchange;
    xchange += two_b;
    if ((2 * err + ychange) > 0) {
      y -= 1;
      stopy -= two_a;
      err += ychange;
      ychange += two_a;
    }
  }
}

// framebuf poly, filled (integer scanline fill, alienryderflex style)
static void fbPolyFill(GFXcanvas16 &c, const int16_t *pts, int n, uint16_t col) {
  int ymin = 32767, ymax = -32768;
  for (int i = 0; i < n; i++) {
    int py = pts[i * 2 + 1];
    ymin = min(ymin, py);
    ymax = max(ymax, py);
  }
  for (int row = ymin; row <= ymax; row++) {
    int nodes[8];
    int nn = 0;
    int px1 = pts[0], py1 = pts[1];
    int i = n * 2 - 1;
    do {
      int py2 = pts[i--];
      int px2 = pts[i--];
      if (py1 != py2 && ((py1 > row && py2 <= row) || (py1 <= row && py2 > row))) {
        nodes[nn++] = (32 * px1 + 32 * (px2 - px1) * (row - py1) / (py2 - py1) + 16) / 32;
      } else if (row == max(py1, py2)) {
        if (py1 < py2) c.drawPixel(px2, py2, col);
        else if (py2 < py1) c.drawPixel(px1, py1, col);
        else c.drawLine(px1, py1, px2, py2, col);
      }
      px1 = px2;
      py1 = py2;
    } while (i >= 0);
    if (!nn) continue;
    i = 0;
    while (i < nn - 1) {
      if (nodes[i] > nodes[i + 1]) {
        int t = nodes[i]; nodes[i] = nodes[i + 1]; nodes[i + 1] = t;
        if (i) i--;
      } else i++;
    }
    for (i = 0; i + 1 < nn; i += 2)
      hspan(c, nodes[i], row, (nodes[i + 1] - nodes[i]) + 1, col);
  }
}

// ---------------------------------------------------------------------------
// Eye drawing - direct port of eyes_demo.draw_eye()
// px, py: pupil offset. openness: 0 closed .. 1 open. right: mirror lids.
// ---------------------------------------------------------------------------
void drawEye(GFXcanvas16 &c, int px, int py, float openness, Mood mood, bool right) {
  c.fillScreen(BLACK);
  int pr = (mood == SURPRISED) ? P - 10 : P;
  int er = (mood == SURPRISED) ? R + 4 : R;
  int ry = (int)(er * openness);
  if (ry < 4) {                                   // closed: a soft line
    c.fillRect(CX - er, CY - 2, er * 2, 4, EYE_COL);
    return;
  }
  float k = (float)ry / er;
  fbEllipse(c, CX, CY, er, ry, EYE_COL);                                   // solid eye
  fbEllipse(c, CX + px, CY + (int)(py * k), pr, max(1, (int)(pr * k)), BLACK);
  int hx = CX + px - floordiv(pr, 3), hy = CY + (int)((py - floordiv(pr, 3)) * k);
  fbEllipse(c, hx, hy, floordiv(pr, 3), max(1, (int)(floordiv(pr, 3) * k)), WHITE);
  fbEllipse(c, CX + px + floordiv(pr, 4), CY + (int)((py + floordiv(pr, 6)) * k),
            floordiv(pr, 9), max(1, (int)(floordiv(pr, 9) * k)), WHITE);

  // eyelids for moods (drawn in black over the eye)
  int top = CY - ry;
  int inner = right ? 0 : EW;                     // side nearest the nose
  int outer = right ? EW : 0;
  if (mood == HAPPY) {          // cheeks push up: smiling arc
    fbEllipse(c, CX, CY + ry + 18, er + 14, (int)(ry * 0.95f), BLACK);
  } else if (mood == SLEEPY) {  // heavy top lids
    int h = top + (int)(ry * 0.9f);
    if (h > 0) c.fillRect(0, 0, EW, h, BLACK);
  } else if (mood == ANGRY) {   // lids slope down toward the nose
    int16_t pts[8] = {(int16_t)outer, 0, (int16_t)inner, 0, (int16_t)inner, (int16_t)(top + (int)(ry * 1.0f)),
                      (int16_t)outer, (int16_t)(top + (int)(ry * 0.15f))};
    fbPolyFill(c, pts, 4, BLACK);
  } else if (mood == SAD) {     // lids slope down toward the outside
    int16_t pts[8] = {(int16_t)outer, 0, (int16_t)inner, 0, (int16_t)inner, (int16_t)(top + (int)(ry * 0.15f)),
                      (int16_t)outer, (int16_t)(top + (int)(ry * 1.0f))};
    fbPolyFill(c, pts, 4, BLACK);
  }
}

void show(int px, int py, float openness, Mood mood) {
  drawEye(eyeL, px, py, openness, mood, false);
  tft.drawRGBBitmap(EYES_X[0] - EW / 2, EYES_Y - EH / 2, eyeL.getBuffer(), EW, EH);
  drawEye(eyeR, px, py, openness, mood, true);
  tft.drawRGBBitmap(EYES_X[1] - EW / 2, EYES_Y - EH / 2, eyeR.getBuffer(), EW, EH);
}

// ---------------------------------------------------------------------------
// Animation state
// ---------------------------------------------------------------------------
Mood mood = NEUTRAL;
uint32_t moodT = 0;

float px = 0, py = 0;
int tx = 0, ty = 0;
uint32_t lookT = 0, lookStepT = 0;
uint32_t blinkAt = 0;

// eyes_demo eases the pupil 35% of the way to the target once per loop pass.
// The Pico's loop rate is dominated by the SPI blit of two 140x140 eyes, so the
// ESP32 paces the easing at the same ~30 ms per step to keep the same speed.
const uint32_t LOOK_STEP_MS = 30;

void setMood(Mood m, uint32_t now) {
  mood = m;
  moodT = now;
  Serial.printf("Mood: %s\n", MOOD_NAMES[mood]);
}

// debounced button, active low
bool buttonPressed() {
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

void setup() {
  Serial.begin(115200);
  pinMode(BUTTON, INPUT_PULLUP);

  SPI.begin(TFT_SCK, -1, TFT_MOSI, TFT_CS);
  tft.init(240, 320);
  tft.setRotation(1);                       // landscape 320x240
  tft.setSPISpeed(40000000);
  tft.fillScreen(ST77XX_BLACK);

  BLACK   = tft.color565(0, 0, 0);
  EYE_COL = tft.color565(50, 230, 255);     // same as eyes_demo EYE
  WHITE   = tft.color565(255, 255, 255);

  if (!eyeL.getBuffer() || !eyeR.getBuffer()) Serial.println("Eye canvas allocation failed");

  randomSeed(esp_random());
  uint32_t now = millis();
  moodT = lookT = lookStepT = now;
  blinkAt = now + rnd(1500, 4000);
  Serial.println("Eyes demo running");
  Serial.printf("Mood: %s\n", MOOD_NAMES[mood]);
}

void loop() {
  uint32_t now = millis();

  if (buttonPressed()) {                                   // button: next mood now
    setMood((Mood)((mood + 1) % MOOD_COUNT), now);
  } else if (now - moodT > 4000) {                         // next mood every 4 s
    setMood((Mood)((mood + 1) % MOOD_COUNT), now);
  }

  if (now - lookT > (uint32_t)rnd(900, 2200)) {            // glance somewhere new
    tx = rnd(-16, 16);
    ty = rnd(-12, 12);
    lookT = now;
  }
  while (now - lookStepT >= LOOK_STEP_MS) {                // smooth eye movement
    px += (tx - px) * 0.35f;
    py += (ty - py) * 0.35f;
    lookStepT += LOOK_STEP_MS;
  }

  float openness = 1.0f;
  int32_t d = (int32_t)(now - blinkAt);
  if (d >= 0) {                                            // blink: ~180 ms
    if (d < 180) {
      openness = fabsf((float)d - 90) / 90;
    } else {
      blinkAt = now + rnd(2000, 5000);
    }
  }

  show((int)px, (int)py, openness, mood);
}
