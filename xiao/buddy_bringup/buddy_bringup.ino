// Desktop Buddy bring-up for XIAO ESP32-S3 Plus
// Checks the screen (blinking eyes), speaker (startup beep) and mic (level in Serial Monitor).
// Board: "XIAO_ESP32S3_PLUS" (or "XIAO_ESP32S3"), USB CDC On Boot: Enabled
// Libraries: Adafruit ST7735 and ST7789 Library, Adafruit GFX Library
#include <SPI.h>
#include <Adafruit_GFX.h>
#include <Adafruit_ST7789.h>
#include <ESP_I2S.h>

// LCD
#define TFT_SCK  7
#define TFT_MOSI 9
#define TFT_CS   2
#define TFT_DC   8
// I2S (mic and amp share clock lines)
#define I2S_BCLK 4
#define I2S_WS   5
#define AMP_DIN  6
#define MIC_SD   1
#define BUTTON   3

Adafruit_ST7789 tft(&SPI, TFT_CS, TFT_DC, -1);
I2SClass i2s;

const int EW = 100, EH = 120;              // one eye
const int EYE_X[2] = {90, 230}, EYE_Y = 120;
GFXcanvas16 eye(EW, EH);

void drawEyes(float openness, int lookX, int lookY) {
  int h = max(6, (int)(EH * 0.8f * openness));
  eye.fillScreen(ST77XX_BLACK);
  eye.fillRoundRect(10 + lookX, (EH - h) / 2 + lookY, EW - 20, h, min(h / 2, 30), ST77XX_CYAN);
  for (int i = 0; i < 2; i++)
    tft.drawRGBBitmap(EYE_X[i] - EW / 2, EYE_Y - EH / 2, eye.getBuffer(), EW, EH);
}

void beep(int freq, int ms) {
  const int rate = 16000;
  int32_t buf[256];
  int total = rate * ms / 1000, phase = 0, period = rate / freq;
  while (total > 0) {
    int n = min(total, 256);
    for (int i = 0; i < n; i++) {
      buf[i] = (phase < period / 2 ? 1 : -1) * (1 << 27);   // gentle square wave
      if (++phase >= period) phase = 0;
    }
    i2s.write((uint8_t *)buf, n * 4);
    total -= n;
  }
}

int micLevel() {
  int32_t buf[256];
  size_t got = i2s.readBytes((char *)buf, sizeof(buf));
  int n = got / 4;
  if (n == 0) return 0;
  long long sum = 0, mean = 0;
  for (int i = 0; i < n; i++) mean += buf[i] >> 14;
  mean /= n;
  for (int i = 0; i < n; i++) sum += llabs((long long)(buf[i] >> 14) - mean);
  return (int)(sum / n);
}

void setup() {
  Serial.begin(115200);
  pinMode(BUTTON, INPUT_PULLUP);
  SPI.begin(TFT_SCK, -1, TFT_MOSI, TFT_CS);
  tft.init(240, 320);
  tft.setRotation(1);                       // landscape 320x240
  tft.setSPISpeed(40000000);
  tft.fillScreen(ST77XX_BLACK);

  i2s.setPins(I2S_BCLK, I2S_WS, AMP_DIN, MIC_SD);
  if (!i2s.begin(I2S_MODE_STD, 16000, I2S_DATA_BIT_WIDTH_32BIT, I2S_SLOT_MODE_MONO)) {
    Serial.println("I2S failed to start");
  }
  beep(880, 120);
  beep(1320, 120);
  Serial.println("Buddy bring-up running. Talk near the mic, press the button to beep.");
}

void loop() {
  static uint32_t blinkAt = millis() + 3000, lookAt = 0, printAt = 0;
  static int lx = 0, ly = 0;
  uint32_t now = millis();

  float open = 1.0f;
  if ((int32_t)(now - blinkAt) >= 0) {
    uint32_t d = now - blinkAt;
    if (d < 180) open = fabsf((float)d - 90) / 90;
    else blinkAt = now + random(2000, 5000);
  }
  if (now > lookAt) { lx = random(-8, 9); ly = random(-8, 9); lookAt = now + random(900, 2200); }
  drawEyes(open, lx, ly);

  int lv = micLevel();
  if (now > printAt) { Serial.printf("mic level %6d\n", lv); printAt = now + 500; }
  if (digitalRead(BUTTON) == LOW) beep(660, 150);
}
