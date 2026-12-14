// Desktop Buddy - buddy_workout: JELLY eyes + offline voice (ESP-SR) + Local Workout Tracker Web App
// XIAO ESP32-S3 Plus, ST7789 320x240, INMP441 I2S mic, MAX98357A amp.
//
// Boot order (architecture.md §3):
//   1. LCD init (ST7789 320x240)
//   2. I2S + ESP-SR (WakeNet + MultiNet on Core 0)
//   3. WiFi.mode(WIFI_STA) (reserves Wi-Fi internal RAM before framebuffer decision)
//   4. Framebuffer allocation (FB_INTERNAL_RESERVE = 64 KB -> PSRAM if internal RAM tight)
//   5. LittleFS mount strictly by label "spiffs" + .tmp/.bak boot recovery
//   6. Core 1 esp_http_server (prio 2, 4 sockets) serving PROGMEM gzipped SPA & REST API
//   7. WiFi.begin() non-blocking + mDNS buddy.local + NTP AEST-10 (or SoftAP Buddy-Setup)
//
// Controls (GPIO3):
//   - Short press: step through JELLY moods (or dismiss PIN/IP overlay)
//   - Hold 3 s:    show IP / buddy.local / 6-digit pairing PIN overlay for 15 s
//   - Hold 8 s:    enter SoftAP "Buddy-Setup" Wi-Fi provisioning mode
//
// Build settings (see README.md):
//   Board: "ESP32S3 Dev Module", FlashSize: 16M, PartitionScheme: esp_sr_16,
//   PSRAM: opi, CDCOnBoot: cdc, FlashMode: qio, USBMode: hwcdc, CPUFreq: 240.

#include <SPI.h>
#include <Adafruit_GFX.h>
#include <Adafruit_ST7789.h>
#include <ESP_I2S.h>
#include <ESP_SR.h>        // ensures srmodels.bin is flashed to the model partition
#include "esp_heap_caps.h"
#include "buddy_sr.h"
#include "buddy_web.h"   // also pulls in buddy_hud.h (Slice 4 pure HUD logic)
#include "buddy_compact.h"   // Slice 6 monthly log compaction task

// ============================ TUNABLES ============================
const int      LISTEN_MS           = 5000;
const float    WAKE_THRESHOLD      = 0.0f;
const float    CMD_THRESHOLD       = 0.0f;
const float    CMD_MIN_PROB        = 0.0f;
const float    MIC_GAIN            = 16.0f;
const bool     CHIRP_ON_WAKE       = true;
const float    CHIRP_VOLUME        = 0.08f;
const uint32_t PERK_MS             = 450;
const bool     PRINT_MIC_LEVEL     = true;

#define EYE_R 50
#define EYE_G 230
#define EYE_B 255
const float WOBBLE_SCALE           = 1.0f;
const float WOBBLE_SPEED           = 1.0f;
const float GLANCE_AMP             = 13.0f;
const float GLANCE_PERIOD          = 2.6f;
const float GLANCE_BIAS            = 0.6f;
const float BOB_AMP                = 2.0f;
const float BOB_PERIOD             = 3.1f;
const float BREATH_AMP             = 0.025f;
const float BREATH_PERIOD          = 1.9f;
const float BOUNCE_HEIGHT          = 14.0f;
const float BOUNCE_PERIOD          = 0.6f;
const uint32_t BLINK_MS            = 260;
const uint32_t BLINK_MIN_MS        = 2000;
const uint32_t BLINK_MAX_MS        = 5000;
const float    BLINK_CLOSED        = 0.94f;
const uint32_t FPS_REPORT_MS       = 3000;
const size_t   FB_INTERNAL_RESERVE = 64 * 1024;  // architecture.md §3: 64 KB reserve with Wi-Fi + httpd
// ==================================================================

// Hardware pinmap (unchanged from xiao/PINMAP.md)
#define TFT_SCK  7
#define TFT_MOSI 9
#define TFT_CS   2
#define TFT_DC   8
#define BUTTON   3
#define I2S_BCLK 4
#define I2S_WS   5
#define AMP_DIN  6
#define MIC_SD   1
#define SAMPLE_RATE 16000

#include "jelly_core.h"

// ---- voice commands ----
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
static volatile uint32_t micMuteUntil = 0;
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
    float x = (float)(micRaw[i] >> 8);
    hpY = x - hpX + 0.995f * hpY;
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
  const int total = SAMPLE_RATE * 140 / 1000;
  for (;;) {
    ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
    micMuteUntil = millis() + 140 + 120;
    float ph = 0;
    for (int done = 0; done < total;) {
      int n = min(240, total - done);
      for (int i = 0; i < n; i++) {
        float u = (float)(done + i) / total;
        float f = 900.0f + 1500.0f * u * u;
        ph += TAU_F * f / SAMPLE_RATE;
        if (ph > TAU_F) ph -= TAU_F;
        float env = sinf(3.14159265f * u);
        buf[i] = (int32_t)(sinf(ph) * env * CHIRP_VOLUME * 2147483647.0f);
      }
      i2s.write((const uint8_t *)buf, n * sizeof(int32_t));
      done += n;
    }
    memset(buf, 0, sizeof(buf));
    i2s.write((const uint8_t *)buf, sizeof(buf));
  }
}

// ============================ eyes & overlay state ============================
static int moodIdx = NEUTRAL, moodBeforeWake = NEUTRAL;
static Params curP, fromP, toP;
static bool transActive = false;
static uint32_t transT0 = 0;
static uint32_t blinkStart = 0, nextBlink = 0;
static Box prevBox[2];
static bool srOk = false, listening = false;
static uint32_t perkUntil = 0;
static uint32_t reactRevertAt = 0;
static int moodBeforeReact = NEUTRAL;
static uint32_t overlayUntil = 0;
static bool overlayDrawn = false;

static void startMood(int m, uint32_t now) {
  if (m == moodIdx && !transActive) return;
  fromP = curP;
  toP = moodParams(m);
  moodIdx = m;
  transActive = true;
  transT0 = now;
  Serial.printf("Mood: %s\n", MOOD_NAMES[m]);
}

static void drawInfoOverlay() {
  tft.fillScreen(ST77XX_BLACK);
  tft.setTextWrap(false);
  tft.setTextColor(ST77XX_CYAN);
  tft.setTextSize(2);
  tft.setCursor(16, 18);
  tft.print(g_softap_active ? "Wi-Fi Setup Mode" : "Desktop Buddy");

  tft.setTextColor(ST77XX_WHITE);
  tft.setTextSize(2);
  if (g_softap_active) {
    tft.setCursor(16, 62);
    tft.print("Wi-Fi: Buddy-Setup");
    tft.setCursor(16, 92);
    tft.printf("Pass:  %s", g_ap_pass);
    tft.setCursor(16, 130);
    tft.print("Open:  192.168.4.1");
  } else {
    tft.setCursor(16, 62);
    tft.print("URL:  buddy.local");
    tft.setCursor(16, 92);
    tft.printf("IP:   %s", WiFi.status() == WL_CONNECTED ? WiFi.localIP().toString().c_str() : "Connecting...");
    tft.setTextColor(ST77XX_YELLOW);
    tft.setTextSize(3);
    tft.setCursor(16, 142);
    tft.printf("PIN: %s", g_pair_pin);
  }
  tft.setTextColor(0x8410); // light grey
  tft.setTextSize(1);
  tft.setCursor(16, 212);
  tft.print("Short press to close | Hold 8s for Wi-Fi setup");
  overlayDrawn = true;
}

static void showOverlay(uint32_t ms) {
  overlayUntil = millis() + ms;
  overlayDrawn = false;
}

// Button state: returns 1 = short press, 2 = 3s hold, 3 = 8s hold
static int pollButton(uint32_t now) {
  static bool stable = HIGH, lastRead = HIGH;
  static uint32_t changedAt = 0, downAt = 0;
  static bool fired3s = false, fired8s = false;
  bool r = digitalRead(BUTTON);
  if (r != lastRead) { lastRead = r; changedAt = now; }
  if (r != stable && now - changedAt >= 30) {
    stable = r;
    if (stable == LOW) {
      downAt = now;
      fired3s = false;
      fired8s = false;
    } else {
      if (!fired3s && !fired8s) return 1;
    }
  }
  if (stable == LOW) {
    uint32_t held = now - downAt;
    if (!fired8s && held >= 8000) { fired8s = true; return 3; }
    if (!fired3s && held >= 3000) { fired3s = true; return 2; }
  }
  return 0;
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

// ======================= Slice 4: LCD HUD (rest overlay, cheers, nudge) =======================
// Wren's hud-design.md. Everything below runs only from loop(); the /api/buddy handler just
// xQueueSend()s a HudEvent (buddy_web.h) and never touches tft or fb.
// Priority: PIN/IP overlay > voice > rest overlay (incl. GO!) > cheer > nudge > idle eyes.
#define C_CREAM 0xEF3B
#define C_TEAL  0x3DD4
#define C_AMBER 0xF5A7
#define C_GOLD  0xFEAB   // #FFD65C (spec table lists 0xFEB7, which decodes to a pink #FFD6BD)
#define C_MIST  0x8CB4
#define C_TRACK 0x2187
#define C_SKY   0x55FE   // Sky Blue #56BDF0: RIGHT side (same as the phone's Right colour)

enum { HUD_IDLE, HUD_REST, HUD_GO, HUD_NUDGE };
static int hudScreen = HUD_IDLE;            // full-screen HUD currently on the LCD (IDLE = eyes)
// rest countdown (runs on millis() even while voice hides it)
static bool restActive = false, restGo = false;
static uint32_t restEnd = 0, restTotal = 0, goUntil = 0;
static char restNext[HUD_NEXT_MAX + 1] = "";
static int restDrawnN = 0, restDrawnDig[3] = {-1, -1, -1}, restDrawnBar = -1;
static bool restDrawnAmber = false;
static uint8_t restSwitch = 0;             // switch-sides step: 1 = to LEFT, 2 = to RIGHT (header "SWITCH TO LEFT", amber digits and bar); 3 = "GET READY" lead-in (same amber look); 4/5 = per-rep hold run: static "HOLD" header, 4 = Right / no side (Sky Blue), 5 = Left (amber)
// cheers
static int cheerKind = 0;                    // 0 none, 1 set done, 2 PR
static uint32_t cheerT0 = 0;
static bool cheerBack = false, cheerTextOn = false;
static Box starBox = {SCR_W, SCR_H, -1, -1};
static int pendingCheer = 0;
static uint32_t pendingCheerAt = 0;
// nudge
static uint32_t nudgeUntil = 0, snoozeUntil = 0, nudgeCheckAt = 0;
static bool snoozed = false;
static uint8_t nudgeShownMask = 0;
static int32_t nudgeShownYmd = 0, suppressYmd = 0, scannedYmd = 0;

static void hudText(const char *s, int cx, int cy, int size, uint16_t col) {
  int w = (int)strlen(s) * 6 * size - size, h = 7 * size;
  tft.setTextWrap(false);
  tft.setTextSize(size);
  tft.setTextColor(col);
  tft.setCursor(cx - w / 2, cy - h / 2);
  tft.print(s);
}

// One 7-segment glyph in the box (x, top, w, h) with stroke T. Only segments that differ from 'prev'
// are touched (prev < 0 = full draw), so a 10 -> 9 tick costs a few small rects (spec §2 partial redraw).
static void hudSegGlyph(int x, int top, int w, int h, int T, int mask, int prev, uint16_t col) {
  const int L = x, R = x + w, TOP = top, BOT = top + h, MID = top + h / 2, rr = T / 3;
  uint8_t on = (uint8_t)mask, was = prev >= 0 ? (uint8_t)prev : 0;
  for (int sgm = 0; sgm < 7; sgm++) {
    bool a = (on >> sgm) & 1, b = (was >> sgm) & 1;
    if (prev >= 0 && a == b) continue;
    if (!a && !b) continue;
    uint16_t c = a ? col : C_BG;
    switch (sgm) {
      case 0: tft.fillRoundRect(L + 3, TOP, R - L - 6, T, rr, c); break;                     // a
      case 1: tft.fillRoundRect(R - T, TOP + 3, T, MID - TOP + T / 2 - 3, rr, c); break;     // b
      case 2: tft.fillRoundRect(R - T, MID - T / 2, T, BOT - MID + T / 2 - 3, rr, c); break; // c
      case 3: tft.fillRoundRect(L + 3, BOT - T, R - L - 6, T, rr, c); break;                 // d
      case 4: tft.fillRoundRect(L, MID - T / 2, T, BOT - MID + T / 2 - 3, rr, c); break;     // e
      case 5: tft.fillRoundRect(L, TOP + 3, T, MID - TOP + T / 2 - 3, rr, c); break;         // f
      default: tft.fillRoundRect(L + 3, MID - T / 2, R - L - 6, T, rr, c); break;            // g
    }
  }
  // segments overlap at the corners: repaint lit ones a cleared neighbour may have nicked
  if (prev >= 0 && (was & ~on)) hudSegGlyph(x, top, w, h, T, mask, -1, col);
}

// Rest digit d in the 84 px tabular cell at x: 68x124 glyph, 18 px strokes (Wren decision 5).
static void hudSegDigit(int x, int d, int prev, uint16_t col) {
  hudSegGlyph(x + 8, 48, 68, 124, 18, d >= 0 ? HUD_SEG[d] : 0, prev >= 0 ? HUD_SEG[prev] : -1, col);
}

static void hudRestBar(int w, uint16_t col) {
  tft.fillRoundRect(24, 190, 272, 10, 5, C_TRACK);
  if (w > 0) tft.fillRoundRect(24, 190, w, 10, 5, col);
}

// "Next: <name>" centred at text size 2; names that don't fit in 312 px end in a drawn "…" (N-R4, hudFitNext).
// go = the GO! frame: after a switch it names what starts now ("One-arm DB row · LEFT") instead of "Next: …".
static void hudNextLine(int cy, bool go) {
  if (!restNext[0]) return;
  char nm[HUD_NEXT_MAX + 10];
  if (restSwitch == 1 || restSwitch == 2) snprintf(nm, sizeof(nm), "%s - %s", restNext, go ? (restSwitch == 2 ? "RIGHT" : "LEFT") : (restSwitch == 2 ? "R" : "L"));
  else snprintf(nm, sizeof(nm), "%s", restNext);
  bool pfx = !(go && restSwitch) && restSwitch != 3 && restSwitch < 4;   // "Next: " prefix, except on the switch GO! frame and the lead-in (just the exercise name)
  int ell = 0, k;
  if (pfx) k = hudFitNext(nm, HUD_NEXT_MAX_PX, &ell);
  else { k = (int)strlen(nm); const int avail = (HUD_NEXT_MAX_PX + 2) / 12;   // no "Next: " prefix: all 26 cells are free
    if (k > avail) { ell = 1; k = avail - 1; } }
  char b[48];
  snprintf(b, sizeof(b), pfx ? "Next: %.*s" : "%.*s", k, nm);
  int chars = (int)strlen(b), w = (chars + ell) * 12 - 2, x0 = 160 - w / 2;
  tft.setTextWrap(false);
  tft.setTextSize(2);
  tft.setTextColor(C_CREAM);
  tft.setCursor(x0, cy - 7);
  tft.print(b);
  if (ell) for (int i = 0; i < 3; i++) tft.fillRect(x0 + chars * 12 + i * 4, cy + 5, 2, 2, C_CREAM);
}

static void hudRestDraw(uint32_t now, bool full) {
  uint32_t secs = hudRestSecondsLeft(now, restEnd);
  int32_t leftMs = (int32_t)(restEnd - now);
  int bar = hudRestBarW(leftMs > 0 ? (uint32_t)leftMs : 0, restTotal);
  bool hold = restSwitch >= 4;                          // per-rep hold run: static HOLD screen (no countdown, no bar)
  bool amber = !hold && (secs <= 3 || restSwitch);
  uint16_t col = hold ? (restSwitch == 5 ? C_AMBER : C_SKY) : amber ? C_AMBER : C_CREAM;
  int xs[3], dig[3];
  int n = hudDigitCells(secs, xs, dig);
  if (amber != restDrawnAmber || n != restDrawnN) full = true;   // colour/width change: redraw once
  if (full) {
    tft.fillScreen(C_BG);
    hudText(hold ? "HOLD" : !restSwitch ? "REST" : restSwitch == 3 ? "GET READY" : restSwitch == 2 ? "SWITCH TO RIGHT" : "SWITCH TO LEFT", 160, 17, 2, hold ? col : amber ? C_AMBER : C_MIST);
    hudNextLine(220, false);
    if (!hold) {   // HOLD: digits left blank (the phone counts the holds); the footer names the item, e.g. "WGS x5 - R"
      for (int i = 0; i < n; i++) hudSegDigit(xs[i], dig[i], -1, col);
      hudRestBar(bar, amber ? C_AMBER : C_TEAL);
    }
    hudScreen = HUD_REST;
  } else if (!hold) {
    for (int i = 0; i < n; i++) if (dig[i] != restDrawnDig[i]) hudSegDigit(xs[i], dig[i], restDrawnDig[i], col);
    if (bar != restDrawnBar) {
      if (bar < restDrawnBar) tft.fillRect(24 + bar, 190, restDrawnBar - bar, 10, C_TRACK);
      if (bar > 0) tft.fillRoundRect(24, 190, bar, 10, 5, amber ? C_AMBER : C_TEAL);
    }
  }
  restDrawnN = n; restDrawnAmber = amber; restDrawnBar = bar;
  for (int i = 0; i < 3; i++) restDrawnDig[i] = i < n ? dig[i] : -1;
}

static void hudGoDraw() {
  tft.fillScreen(C_BG);
  hudText(restSwitch == 3 ? "HOLD NOW" : restSwitch ? "SWITCHED" : "REST OVER", 160, 18, 2, C_TEAL);
  // "GO!" as 90 px segment glyphs with 16 px strokes (G = a,c,d,e,f; O = 0; ! = bar + dot)
  hudSegGlyph(77, 68, 60, 90, 16, 0x3D, -1, C_TEAL);
  tft.fillRoundRect(77 + 30, 68 + 45 - 8, 30, 16, 5, C_TEAL);   // G's inner bar
  hudSegGlyph(149, 68, 60, 90, 16, 0x3F, -1, C_TEAL);
  tft.fillRoundRect(227, 68, 16, 62, 5, C_TEAL);
  tft.fillRoundRect(227, 68 + 90 - 16, 16, 16, 5, C_TEAL);
  hudNextLine(206, true);
  tft.fillRoundRect(24, 228, 272, 8, 4, C_TEAL);
  hudScreen = HUD_GO;
}

static uint32_t nudgeBlinkAt = 0;
static bool nudgeClosed = false;
static void hudNudgeEyes(bool closed) {   // gentle eyes, JELLY neutral at ~0.7x; closed = slow blink
  tft.fillRect(116 - 38, 64 - 42, 164, 84, C_BG);
  for (int cx = 116; cx <= 204; cx += 88) {
    if (closed) tft.fillRoundRect(cx - 38, 60, 76, 8, 4, C_EYE);
    else tft.fillRoundRect(cx - 38, 64 - 42, 76, 84, 34, C_EYE);
  }
}

// One slow blink every ~5 s while the nudge shows (Wren decision 2: optional, ~2 small rects per blink).
static void hudNudgeBlink(uint32_t now) {
  if ((int32_t)(now - nudgeBlinkAt) < 0) return;
  nudgeClosed = !nudgeClosed;
  hudNudgeEyes(nudgeClosed);
  nudgeBlinkAt = now + (nudgeClosed ? 160u : 5000u);
}

static void hudNudgeDraw(int wday) {
  static const char *DAYS[7] = {"Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"};
  tft.fillScreen(C_BG);
  hudNudgeEyes(false);
  nudgeClosed = false;
  nudgeBlinkAt = millis() + 5000u;
  HudSettings cfg = hudCfgSnapshot();
  const char *nm = cfg.names[hudDayNameIndex(wday)];
  hudText("Workout time?", 160, 142, 4, C_CREAM);
  char b[32];
  snprintf(b, sizeof(b), "%s - ~30 min", nm[0] ? nm : DAYS[wday % 7]);
  hudText(b, 160, 180, 2, C_TEAL);
  hudText("Start on your phone", 160, 216, 2, C_MIST);
  hudScreen = HUD_NUDGE;
}

// Back to the eyes: clear the LCD; the next frame re-blits the eye boxes from fb.
static void hudLeaveScreen() {
  if (hudScreen == HUD_IDLE) return;
  tft.fillScreen(C_BG);
  hudScreen = HUD_IDLE;
  restDrawnN = 0;
}

static void hudStarPoly(float cx, float cy, float r, uint16_t col) {
  Pt q[10];
  for (int i = 0; i < 10; i++) {
    float a = -1.5707963f + i * 0.6283185f, rr = (i & 1) ? r * 0.45f : r;
    q[i].x = cx + rr * cosf(a); q[i].y = cy + rr * sinf(a);
  }
  fillPoly(q, 10, col);
}

static void hudEndCheerExtras() {
  if (!boxIsEmpty(starBox)) { fillBox(starBox, C_BG); blit(starBox); starBox = boxEmpty(); }
  if (cheerTextOn) { tft.fillRect(0, 202, SCR_W, 26, C_BG); cheerTextOn = false; }
}

static void hudStartCheer(int kind, uint32_t now) {
  if (cheerKind == 2 && kind == 1) return;   // PR wins over a set-done cheer
  if (cheerKind) hudEndCheerExtras();
  cheerKind = kind;
  cheerT0 = now;
  cheerBack = false;
  fromP = curP;
  toP = moodParams(HAPPY);   // squint (cheek 0.48) without HAPPY's continuous bounce
  toP.bounce = 0;
  transActive = true;
  transT0 = now;
  reactRevertAt = 0;
}

static void hudCancelCheer() {
  if (!cheerKind) return;
  hudEndCheerExtras();
  cheerKind = 0;
}

// Per-frame cheer update; returns the shared vertical hop offset for both eyes.
static float hudCheerStep(uint32_t now) {
  if (!cheerKind) return 0.0f;
  uint32_t t = now - cheerT0, dur = cheerKind == 2 ? HUD_CHEER_PR_MS : HUD_CHEER_SET_MS;
  if (!cheerBack && t + BLINK_MS >= dur) {   // blink + morph back to the exact prior mood
    cheerBack = true;
    fromP = curP; toP = moodParams(moodIdx); transActive = true; transT0 = now;
    if (cheerKind == 2) hudEndCheerExtras();
  }
  if (t >= dur) { hudCancelCheer(); return 0.0f; }
  return hudCheerOffset(cheerKind == 2, t);
}

// PR extras drawn after the eyes each frame (stars into fb, text straight to the LCD below the eyes).
static void hudCheerOverlay(uint32_t now) {
  if (cheerKind != 2 || cheerBack) return;
  uint32_t t = now - cheerT0;
  if (t < 300) return;
  bool swap = t >= 550 && t < 900 && ((t / 100) & 1);   // one twinkle: swap GOLD/AMBER
  uint16_t a = swap ? C_GOLD : C_AMBER, g = swap ? C_AMBER : C_GOLD;
  Box old = starBox;
  gBox = boxEmpty();
  hudStarPoly(160, 40, 20, a);
  hudStarPoly(30, 52, 11, g);
  hudStarPoly(290, 52, 11, g);
  hudStarPoly(44, 196, 8, a);
  hudStarPoly(276, 196, 8, a);
  starBox = boxUnion(old, gBox);
  if (boxIsEmpty(old)) blit(starBox);
  else { blit(Box{140, 20, 180, 60}); blit(Box{19, 41, 41, 63}); blit(Box{279, 41, 301, 63}); blit(Box{36, 188, 52, 204}); blit(Box{268, 188, 284, 204}); }
  if (!cheerTextOn) { hudText("NEW PR!", 160, 214, 3, C_AMBER); cheerTextOn = true; }
}

static void hudQueueCheer(int kind, uint32_t now) {
  if (restActive) {   // a cheer during the rest overlay waits for it to end (PR wins)
    if (kind > pendingCheer) { pendingCheer = kind; pendingCheerAt = now; }
    return;
  }
  if (listening) return;
  hudStartCheer(kind, now);
}

static void hudApplyEvent(const HudEvent &ev, const HudSettings &cfg, uint32_t now) {
  switch (ev.type) {
    case HUD_EV_REST_START:
      if (!cfg.rest) break;
      restActive = true; restGo = false;
      restTotal = (uint32_t)ev.seconds * 1000u;
      restEnd = now + restTotal;
      memcpy(restNext, ev.next, sizeof(restNext));
      restSwitch = ev.sw;
      restDrawnN = 0;                            // force a full redraw (replaces any rest)
      if (hudScreen == HUD_NUDGE) { hudLeaveScreen(); nudgeUntil = 0; }
      if (hudScreen == HUD_GO) hudScreen = HUD_IDLE;
      if (cheerKind != 2) hudCancelCheer();   // a PR cheer finishes first; the clock already runs
      Serial.printf("[hud] rest %us next '%s'\n", (unsigned)ev.seconds, restNext);
      break;
    case HUD_EV_REST_END:
      if (restActive && !restGo) { restActive = false; if (!listening) hudLeaveScreen(); }   // skip: no GO!
      break;
    case HUD_EV_SET_DONE: if (cfg.cheer) hudQueueCheer(1, now); break;
    case HUD_EV_PR:       if (cfg.cheer) hudQueueCheer(2, now); break;
    case HUD_EV_WORKOUT_START:
    case HUD_EV_NUDGE_DISMISS:
      suppressYmd = hudTodayYmd();
      if (hudScreen == HUD_NUDGE) hudLeaveScreen();
      nudgeUntil = 0;
      break;
    default: break;
  }
}

static void hudDrainEvents(uint32_t now) {
  if (!g_hud_queue) return;
  HudSettings cfg = hudCfgSnapshot();
  HudEvent ev;
  while (xQueueReceive(g_hud_queue, &ev, 0) == pdTRUE) hudApplyEvent(ev, cfg, now);
  // N-R2: a rest event that found the queue full waits in the latest-rest slot; it is newer than anything queued.
  // Known limit (Hale N3): if the slot filled while the queue was full and a newer rest event was queued after space freed,
  // the older slot event is applied last. Needs 8+ backlogged events, so it is left as is.
  portENTER_CRITICAL(&g_hud_mux);
  int got = hudRestSlotTake(&g_hud_rest_slot, &g_hud_rest_has, &ev);
  portEXIT_CRITICAL(&g_hud_mux);
  if (got) hudApplyEvent(ev, cfg, now);
}

// Read today's month file once a day so a reboot does not forget an already-logged workout.
static bool hudScanTodayLog(int32_t ymd) {
  if (!g_fs_ok || ymd <= 0) return true;
  char path[40];
  snprintf(path, sizeof(path), "/data/log/%04ld-%02ld.ndjson", (long)(ymd / 10000), (long)((ymd / 100) % 100));
  static char line[1024];
  // N2: never block loop() (LCD) behind a compaction run; on timeout the caller retries next second.
  if (xSemaphoreTake(g_fs_mutex, pdMS_TO_TICKS(100)) != pdTRUE) return false;
  if (LittleFS.exists(path)) {
    File f = LittleFS.open(path, "r");
    while (f && f.available()) {
      size_t n = f.readBytesUntil('\n', line, sizeof(line) - 1);
      line[n] = '\0';
      if (hudWorkoutYmdFromLine(line) == ymd) { g_last_workout_ymd = hudLoggedTodayUpdate(g_last_workout_ymd, ymd, ymd); break; }
    }
    if (f) f.close();
  }
  xSemaphoreGive(g_fs_mutex);
  return true;
}

// Returns true when a full-screen HUD owns the LCD this frame (loop() then skips the eyes).
static bool hudUpdate(uint32_t now) {
  if (listening) {                       // voice outranks rest/cheer/nudge; rest keeps counting
    hudCancelCheer();
    if (hudScreen == HUD_NUDGE) nudgeUntil = 0;
    hudLeaveScreen();
    return false;
  }
  if (restActive && !hudRestOverlayDeferred(restActive, restGo, cheerKind)) {
    if (!restGo && restSwitch < 4 && (int32_t)(now - restEnd) >= 0) { restGo = true; goUntil = now + HUD_GO_MS; hudGoDraw(); }   // a HOLD screen stays until the phone's rest_end or the next countdown
    if (restGo) {
      if ((int32_t)(now - goUntil) >= 0) { restActive = false; restGo = false; hudLeaveScreen(); }
      else { if (hudScreen != HUD_GO) hudGoDraw(); return true; }
    } else {
      hudRestDraw(now, hudScreen != HUD_REST);
      return true;
    }
  }
  if (pendingCheer) {
    if (now - pendingCheerAt <= 3000u) hudStartCheer(pendingCheer, now);
    pendingCheer = 0;
  }
  if (hudScreen == HUD_NUDGE) {
    if ((int32_t)(now - nudgeUntil) >= 0) hudLeaveScreen();
    else { hudNudgeBlink(now); return true; }
  }
  if (snoozed && (int32_t)(now - snoozeUntil) >= 0) snoozed = false;
  if ((int32_t)(now - nudgeCheckAt) >= 0) {   // nudge decision once a second
    nudgeCheckAt = now + 1000u;
    HudSettings cfg = hudCfgSnapshot();
    if (g_time_ok && cfg.nudge) {
      HudLocal lt = hudLocalFromEpoch((int64_t)time(nullptr));
      if (g_hud_rescan) { g_hud_rescan = false; scannedYmd = 0; }   // a workout was deleted: re-read today
      bool scanBusy = false;   // N2/N5: lock busy -> no stale-date decision this tick, retry next second
      if (hudNudgeSlot(lt.minutes) >= 0 && scannedYmd != lt.ymd) { if (hudScanTodayLog(lt.ymd)) scannedYmd = lt.ymd; else scanBusy = true; }
      HudNudgeIn in = {1, 1, lt.minutes, lt.wday, lt.ymd, cfg.days, cfg.quiet_ymd, g_last_workout_ymd,
                       suppressYmd, nudgeShownMask, nudgeShownYmd, snoozed ? 1 : 0, cheerKind == 0 ? 1 : 0};
      int slot = scanBusy ? -1 : hudNudgeDue(&in);
      if (slot >= 0) {
        if (nudgeShownYmd != lt.ymd) { nudgeShownYmd = lt.ymd; nudgeShownMask = 0; }
        nudgeShownMask |= (uint8_t)(1u << slot);
        nudgeUntil = now + HUD_NUDGE_SHOW_MS;
        hudNudgeDraw(lt.wday);
        Serial.printf("[hud] nudge slot %d\n", slot);
        return true;
      }
    }
  }
  return false;
}

void setup() {
  otaBootInit();   // Slice 7: arm the 180 s rollback deadline before anything (Wi-Fi, SR, LCD) can hang
  Serial.begin(115200);
  delay(300);
  otaLogBoot();   // Slice 7 N6: deferred boot lines from otaBootInit()
  Serial.println("\nbuddy_workout starting (" BUDDY_FW_VERSION ")");
  pinMode(BUTTON, INPUT_PULLUP);
  g_react_queue = xQueueCreate(8, sizeof(BuddyReactEvent));
  g_hud_queue = xQueueCreate(HUD_QUEUE_LEN, sizeof(HudEvent));   // Slice 4 HUD events

  // 1. LCD init
  SPI.begin(TFT_SCK, -1, TFT_MOSI, TFT_CS);
  tft.init(240, 320);
  tft.setRotation(1);
  tft.setSPISpeed(40000000);
  tft.fillScreen(ST77XX_BLACK);
  tft.cp437(true);
  C_BG = tft.color565(0, 0, 0);
  C_EYE = tft.color565(EYE_R, EYE_G, EYE_B);

  if (!psramFound()) Serial.println("WARNING: no PSRAM. Set PSRAM=opi (ESP-SR needs it).");
  printHeap("boot");

  // 2. I2S + ESP-SR on Core 0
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
    cfg.feed_core = 0;
    cfg.detect_core = 0;
    char wn[32] = "", ww[64] = "";
    uint32_t t0 = millis();
    esp_err_t e = bsr_start(&cfg, wn, sizeof(wn), ww, sizeof(ww));
    srOk = (e == ESP_OK);
    if (srOk) {
      Serial.printf("ESP-SR ready in %lu ms: wake word '%s' (%s), %u commands, chunk %d\n",
                    (unsigned long)(millis() - t0), ww, wn, (unsigned)cfg.n_cmds, bsr_feed_chunk());
    } else {
      Serial.printf("ESP-SR failed (%s). Running without voice.\n", esp_err_to_name(e));
    }
  }
  printHeap("after SR");

  // 3. Wi-Fi mode BEFORE framebuffer decision (architecture.md §3)
  loadNvsConfig();
  loadHudSettings();
  WiFi.mode(WIFI_STA);
  printHeap("after WiFi.mode");

  // 4. Framebuffer allocation (64 KB internal reserve)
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

  // 5. LittleFS mount strictly by label "spiffs" + boot recovery
  if (storeInit(!nvsFsInitialized())) nvsMarkFsInitialized();
  printHeap("after fs");

  // 6. Core 1 esp_http_server
  startHttpServer();
  printHeap("after httpd");

  // 7. Non-blocking Wi-Fi STA connect (or SoftAP if no SSID stored)
  startWifiNonBlocking();
  if (g_softap_active) showOverlay(600000u);

  randomSeed(esp_random());
  curP = moodParams(srOk ? NEUTRAL : SAD);
  moodIdx = srOk ? NEUTRAL : SAD;
  fromP = toP = curP;
  prevBox[0] = prevBox[1] = boxEmpty();
  nextBlink = millis() + random(BLINK_MIN_MS, BLINK_MAX_MS + 1);
  Serial.printf("Mood: %s\n", MOOD_NAMES[moodIdx]);
}

// Slice 7 LCD: "Updating..." + progress bar while an image is written, "Rebooting" after, a short
// "Update failed" on error. Returns true while it owns the screen. Redraws only when the % changes.
#define OTA_FAIL_SHOW_MS 5000u
static void otaLcdDots(int x, int y, uint16_t col) {   // drawn ellipsis (the GFX font has none)
  for (int i = 0; i < 3; i++) tft.fillRect(x + i * 6, y, 3, 3, col);
}
static bool otaLcdTick(uint32_t now) {
  static int8_t drawnPct = -1;
  static uint8_t drawnMode = 0;   // 0 none, 1 updating, 2 rebooting, 3 failed
  uint8_t ph = g_ota_phase;
  uint8_t mode = ph == OTA_PH_RECEIVING ? 1 : ph == OTA_PH_DONE ? 2
               : (g_ota_fail_at && now - g_ota_fail_at < OTA_FAIL_SHOW_MS) ? 3 : 0;
  if (mode == 0) {
    if (drawnMode) {   // hand the screen back to the eyes/HUD
      drawnMode = 0; drawnPct = -1; g_ota_fail_at = 0;
      tft.fillScreen(ST77XX_BLACK);
      prevBox[0] = prevBox[1] = boxEmpty();
      hudScreen = HUD_IDLE; nudgeUntil = 0; restDrawnN = 0;
    }
    return false;
  }
  int pct = otaPct(g_ota_bytes, g_ota_size);
  if (mode == drawnMode && (mode != 1 || pct == drawnPct)) return true;
  const uint16_t TEAL = 0x3DD4, CREAM = 0xEF3B, MIST = 0x8CB4, TRACK = 0x2187, AMBER = 0xF5A7;
  if (mode != drawnMode) {
    tft.fillScreen(ST77XX_BLACK);
    tft.setTextWrap(false);
    if (mode == 1) {
      hudText("Updating", 160 - 9, 62, 3, CREAM);
      otaLcdDots(160 + 9 * 8 - 9 + 4, 71, CREAM);
      hudText("Do not unplug", 160, 200, 2, MIST);
    } else if (mode == 2) {
      hudText("Rebooting", 160, 110, 3, TEAL);
      hudText("Back in a moment", 160, 160, 2, MIST);
    } else {
      hudText("Update failed", 160, 100, 3, AMBER);
      hudText("Nothing was changed", 160, 150, 2, MIST);
    }
    drawnMode = mode;
    drawnPct = -1;
  }
  if (mode == 1) {
    tft.fillRoundRect(30, 104, 260, 22, 11, TRACK);
    int w = 260 * pct / 100;
    if (w >= 22) tft.fillRoundRect(30, 104, w, 22, 11, TEAL);
    char b[8];
    snprintf(b, sizeof(b), "%d%%", pct);
    tft.fillRect(100, 140, 120, 30, ST77XX_BLACK);
    hudText(b, 160, 155, 3, CREAM);
    drawnPct = pct;
  }
  return true;
}

static void handleVoice(uint32_t now) {
  bsr_event_t e;
  if (g_ota_phase >= OTA_PH_RECEIVING) {   // Slice 7: bytes are flowing; drop wake/commands until reboot
    while (bsr_get_event(&e, 0)) {}
    return;
  }
  while (bsr_get_event(&e, 0)) {
    if (e.type == BSR_EVT_WAKE) {
      if (!listening) moodBeforeWake = moodIdx;
      listening = true;
      g_voice_listening = true;
      g_last_wake_ms = now;            // Slice 6: compaction waits >= 60 s after a wake and aborts on one
      g_wake_seq = g_wake_seq + 1;
      perkUntil = now + PERK_MS;
      startMood(SURPRISED, now);
      if (chirpTask) xTaskNotifyGive(chirpTask);
      Serial.printf("WAKE  word %d  level %.1f dBFS  -> listening %d ms\n",
                    e.wake_word_index, e.volume_db, LISTEN_MS);
    } else if (e.type == BSR_EVT_COMMAND) {
      listening = false;
      g_voice_listening = false;
      perkUntil = 0;
      bool known = e.command_id >= 0 && e.command_id < CMD_COUNT;
      if (known && e.prob >= CMD_MIN_PROB) {
        Serial.printf("CMD   id %d \"%s\" prob %.3f -> %s\n",
                      e.command_id, CMD_NAME[e.command_id], e.prob, MOOD_NAMES[CMD_MOOD[e.command_id]]);
        startMood(CMD_MOOD[e.command_id], now);
      } else {
        startMood(moodBeforeWake, now);
      }
    } else {
      listening = false;
      g_voice_listening = false;
      perkUntil = 0;
      Serial.println("TIMEOUT -> back to idle");
      startMood(moodBeforeWake, now);
    }
  }
  if (listening && perkUntil && (int32_t)(now - perkUntil) >= 0) {
    perkUntil = 0;
    startMood(CURIOUS, now);
  }
}

static void handleReactions(uint32_t now) {
  if (!g_react_queue) return;
  BuddyReactEvent ev;
  while (xQueueReceive(g_react_queue, &ev, 0) == pdTRUE) {
    if (ev == REACT_WORKOUT_DONE || ev == REACT_PR) {
      if (!reactRevertAt) moodBeforeReact = moodIdx;
      startMood(HAPPY, now);
      reactRevertAt = now + 3500;
      if (chirpTask) xTaskNotifyGive(chirpTask);
      Serial.printf("[react] %s -> HAPPY + chirp\n", ev == REACT_PR ? "PR" : "workout_done");
    } else if (ev == REACT_CHIRP) {
      if (chirpTask) xTaskNotifyGive(chirpTask);
    }
  }
  if (reactRevertAt && !listening && !cheerKind && (int32_t)(now - reactRevertAt) >= 0) {
    reactRevertAt = 0;
    startMood(moodBeforeReact, now);
  }
}

void loop() {
  static uint32_t fpsT0 = 0, frames = 0, renderUs = 0, blitUs = 0;
  uint32_t now = millis();
  if (fpsT0 == 0) fpsT0 = now;

  pollNetwork();
  otaHealthTick(now, srOk, WiFi.status() == WL_CONNECTED);   // S1 (Hale PR #7): SoftAP setup mode is NOT Wi-Fi OK (ota.md §5.3: STA + IP)
  if (srOk) handleVoice(now);
  if (otaLcdTick(now)) { delay(20); return; }   // Slice 7: "Updating..." owns the LCD
  handleReactions(now);
  compactTick(now, overlayUntil != 0,
              reactRevertAt != 0 || (g_react_queue && uxQueueMessagesWaiting(g_react_queue)));

  int btn = pollButton(now);
  if (btn == 1 && hudScreen == HUD_NUDGE && !overlayUntil) {   // short press while nudging: snooze 45 min
    snoozed = true;
    snoozeUntil = now + HUD_SNOOZE_MS;
    nudgeUntil = 0;
    hudLeaveScreen();
  } else if (btn == 1) {
    if (overlayUntil && !g_softap_active) {
      overlayUntil = 0;
      tft.fillScreen(ST77XX_BLACK);
      prevBox[0] = prevBox[1] = boxEmpty();
    } else {
      startMood((moodIdx + 1) % MOOD_COUNT, now);
    }
  } else if (btn == 2) {
    showOverlay(15000u);
  } else if (btn == 3) {
    enterSoftApSetup();
    showOverlay(600000u);
  }

  // PIN/IP info overlay mode
  if (overlayUntil) {
    if (!g_softap_active && (int32_t)(now - overlayUntil) >= 0) {
      overlayUntil = 0;
      tft.fillScreen(ST77XX_BLACK);
      prevBox[0] = prevBox[1] = boxEmpty();
    } else {
      if (!overlayDrawn) drawInfoOverlay();
      if (hudScreen != HUD_IDLE) { hudScreen = HUD_IDLE; nudgeUntil = 0; restDrawnN = 0; }   // overlay painted over it
      delay(20);
      return;
    }
  }

  // Slice 4 HUD (below the PIN overlay, above cheers/nudge/eyes)
  hudDrainEvents(now);
  if (hudUpdate(now)) { delay(20); return; }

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
  float gy = BOB_AMP * sinf(TAU_F * frac1(t / BOB_PERIOD)) + hudCheerStep(now);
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
  if (cheerKind == 1) {   // set-done squint: flatten the eye tops on the hop frames (Wren decision 6)
    for (int sd = 0; sd < 2; sd++) {
      int rows = hudSquintRows(0, now - cheerT0, cur[sd].y1 - cur[sd].y0 + 1);
      if (rows > 0) { Box b = cur[sd]; b.y1 = b.y0 + rows - 1; fillBox(b, C_BG); }
    }
  }
  uint32_t t1 = micros();
  Box send0 = boxUnion(cur[0], prevBox[0]), send1 = boxUnion(cur[1], prevBox[1]);
  prevBox[0] = cur[0]; prevBox[1] = cur[1];
  if (boxTouch(send0, send1)) blit(boxUnion(send0, send1));
  else { blit(send0); blit(send1); }
  hudCheerOverlay(now);
  uint32_t t2 = micros();

  renderUs += t1 - t0; blitUs += t2 - t1; frames++;
  if (now - fpsT0 >= FPS_REPORT_MS) {
    Serial.printf("fps %.1f (render %lu us, blit %lu us) | int %u B",
                  frames * 1000.0f / (now - fpsT0),
                  (unsigned long)(renderUs / frames),
                  (unsigned long)(blitUs / frames),
                  (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT));
    if (PRINT_MIC_LEVEL && srOk) Serial.printf(" | mic %.1f dBFS, clips %lu", bsr_volume_db(), (unsigned long)micClips);
    Serial.println();
    fpsT0 = now; frames = renderUs = blitUs = 0; micClips = 0;
  }
}
