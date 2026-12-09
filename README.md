# Desktop Buddy

A small desk companion with an LCD face (animated eyes), a microphone and a speaker. It listens for an offline wake word and responds to fixed voice commands, and can fetch Spotify and weather info over Wi-Fi.

## Final design

- **ESP-only** on a **Seeed XIAO ESP32-S3 Plus** (no Raspberry Pi, no co-processor).
- **Offline wake word and fixed voice commands** using Espressif's speech recognition library (**ESP-SR**), written in C++ (Arduino or ESP-IDF).
- **Spotify and weather over Wi-Fi**.
- **Zero running costs** (no paid cloud services).

Peripherals: Waveshare 2" ST7789V LCD (320x240, landscape), INMP441 I2S MEMS mic, MAX98357A I2S amplifier + speaker, a tactile button, and a LiPo battery.

## Pico W prototype results

Before the XIAO arrived, the peripherals were proven on a Raspberry Pi Pico W (MicroPython):

- **Amp, mic, speaker and ST7789 LCD all proven working.** The speaker volume was described as "amazing", with a little crackle at times.
- **Eyes:** solid single-colour cyan eyes (round ring style), with moods: neutral, happy, surprised, sleepy, angry and sad, plus blinking and looking around.
- **Voice detection:** a simple energy/rhythm-based speech detector (high-pass filtered level, adaptive noise floor, rhythm check) that drives idle / listening / sleepy states and plays a reply clip.

## Folder layout

```
pico/                     MicroPython prototypes for the Pico W
  face_demo.py            first LCD demo (idle line + talking pulse)
  eyes_demo.py            solid cyan eyes with moods, blink, look-around
  buddy_demo.py           voice-triggered demo (listening/sleepy states, reply clip)
  voice_test.py           standalone voice-detector test
  play_wav.py             WAV player
  hello.wav, hello_soft.wav   16 kHz mono 16-bit reply clips
  hello.mp3               source TTS clip
  sim/                    PIL simulator mocks of machine/framebuf + render.py
    eyes_preview.png      rendered sheet of the eye moods
xiao/                     XIAO ESP32-S3 Plus build
  PINMAP.md               breadboard pin map (standard pins only)
  buddy_bringup/
    buddy_bringup.ino     bring-up sketch: blinking eyes, startup beeps, mic level
  buddy_eyes/             C++ port of the Pico round eyes (6 moods, button = next mood)
  jelly_eyes/             chosen eye design: wobbly jelly blobs, 7 moods (jelly_eyes.ino + jelly_core.h)
  buddy_listen/           jelly eyes + offline wake word ("Hi ESP") + voice commands via ESP-SR (see its README for Tools settings + model install)
designs/                  design spec, face/UI art, enclosure concepts
  eye-concepts/           5 eye-style proofs of concept (mood sheets, GIFs, overview);
                          src/ = the Python generators + jelly_host_test (checks the C++ against the renders)
  design.md               early design spec
  generate_designs.py     script that generated the face/UI art
  final/, states/, ui/, styles/, enclosure/
```

## Building the XIAO sketch

1. Install **Arduino IDE 2**.
2. In Boards Manager, install the **esp32 by Espressif** package. If it's not listed, add this URL under *File > Preferences > Additional boards manager URLs*:
   `https://espressif.github.io/arduino-esp32/package_esp32_index.json`
3. In Library Manager, install **Adafruit ST7735 and ST7789 Library** and **Adafruit GFX Library**.
4. Open `xiao/buddy_bringup/buddy_bringup.ino`.
5. Select board **XIAO_ESP32S3_PLUS** and set **USB CDC On Boot: Enabled**.
6. Wire the parts as in `xiao/PINMAP.md`, then upload.
7. Expected: the eyes blink on the LCD, two startup beeps play, and the Serial Monitor (115200 baud) prints a mic level that changes when you talk. Pressing the button plays a beep.

If the upload fails, hold **BOOT** while plugging the board in.
