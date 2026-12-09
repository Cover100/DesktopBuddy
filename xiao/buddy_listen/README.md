# buddy_listen: jelly eyes + offline wake word + voice commands

Jelly blob eyes (same renderer as ../jelly_eyes, a copy of jelly_core.h lives here) plus Espressif
ESP-SR running fully offline on the XIAO ESP32-S3 Plus: WakeNet for the wake word, MultiNet 7 English
for commands. No Wi-Fi, no cloud.

| Say | Eyes |
|---|---|
| "Hi ESP" (wake word) | surprised perk-up + chirp, then curious "listening" look for 5 s |
| "go to sleep" | sleepy |
| "wake up" | neutral |
| "are you happy" / "be happy" | happy |
| "be angry" | angry |
| "whats up" / "what is up" | curious |
| (nothing within 5 s) | back to the mood it had before the wake word |

The button (GPIO3) still steps through moods by hand.

## 1. Arduino IDE Tools settings (exact)

Core: **esp32 by Espressif Systems 4.0.0** (Boards Manager). This sketch is built against 4.0.0 (ESP-SR 2.6.2); older 3.x cores use a different ESP-SR API.

| Tools menu | Set to |
|---|---|
| Board | **ESP32S3 Dev Module** (esp32 > ESP32S3 Dev Module). Not "XIAO_ESP32S3_PLUS": that entry has no ESP SR partition scheme and does not flash the model |
| USB CDC On Boot | **Enabled** (otherwise Serial Monitor shows nothing) |
| CPU Frequency | 240MHz (WiFi) |
| Flash Mode | QIO 80MHz |
| Flash Size | **16MB (128Mb)** |
| Partition Scheme | **ESP SR 16M (3MB APP/6MB SPIFFS/3.9MB MODEL)** |
| PSRAM | **OPI PSRAM** (the Plus has 8 MB octal PSRAM; ESP-SR needs it) |
| USB Mode | Hardware CDC and JTAG |
| Upload Mode | UART0 / Hardware CDC |
| Arduino Runs On / Events Run On | Core 1 (defaults) |
| Everything else | default |

arduino-cli equivalent:

    arduino-cli compile --upload -p <port> --fqbn "esp32:esp32:esp32s3:FlashSize=16M,PartitionScheme=esp_sr_16,PSRAM=opi,CDCOnBoot=cdc,FlashMode=qio,USBMode=hwcdc,CPUFreq=240" xiao/buddy_listen

Libraries: Adafruit ST7735 and ST7789 Library, Adafruit GFX Library (ESP_SR and ESP_I2S ship with the core).

## 2. One-time model install (srmodels.bin)

The speech models are a separate 3.3 MB image (model/srmodels.bin) flashed to the "model" partition at
0xC10000. With the partition scheme above, **every Upload flashes it automatically**, but core 4.0.0 forgot to
ship the file, so copy it into the core once:

| OS | Copy model/srmodels.bin to |
|---|---|
| Windows | %LOCALAPPDATA%\Arduino15\packages\esp32\tools\esp32s3-libs\4.0.0\esp_sr\srmodels.bin |
| macOS | ~/Library/Arduino15/packages/esp32/tools/esp32s3-libs/4.0.0/esp_sr/srmodels.bin |
| Linux | ~/.arduino15/packages/esp32/tools/esp32s3-libs/4.0.0/esp_sr/srmodels.bin |

(create the esp_sr folder). After that the build copies it next to the sketch binary (because the sketch
includes ESP_SR.h) and the uploader writes it at 0xC10000, which makes the first upload about 3.3 MB larger and slower.
If you skip this step, the upload fails with a missing srmodels.bin file. If you update the core, copy it again.
If the model partition is empty, Serial prints "no speech models found" and the eyes go sad.

model/srmodels.bin = wn9_hiesp + mn7_en + fst + vadnet1_medium from espressif/esp-sr 2.6.2, packed with
esp-sr's own model/movemodel.py and the core's sdkconfig (the same set the core's ESP-SR libs were built for).

## 3. Changing the wake word

Built-in English wake words that come free with ESP-SR (WakeNet 9 models in esp-sr/model/wakenet_model; each needs a repack):
Hi ESP (wn9_hiesp, the default), Alexa (wn9_alexa), Computer (wn9_computer_tts), Jarvis (wn9_jarvis_tts),
Mycroft (wn9_mycroft_tts), Sophia (wn9_sophia_tts), Hey Willow (wn9_heywillow_tts), Hey Wanda (wn9_heywanda_tts),
Hey Printer (wn9_heyprinter_tts), Hey Kira (wn9_heykira_tts3), Hey Ivy (wn9_heyivy_tts2), Hey Ily (wn9_heyily_tts2),
Hi Joy (wn9_hijoy_tts), Hi Jason (wn9_hijason_tts2), Hi Andy (wn9_hiandy_tts2), Hi Fairy (wn9_hifairy_tts2),
Hi Jolly (wn9_hijolly_tts2), Hi Telly (wn9_hitelly_tts), Hi Wall-E (wn9_hiwalle_tts2), Hi Stack Chan (wn9_histackchan_tts3),
Hi M Five (wn9_himfive), Astrolabe (wn9_astrolabe_tts), BlueChip (wn9_bluechip_tts2).
("_tts" models were trained on synthetic speech; Espressif says to test them in your own room first. Only Hi ESP has been compile-tested here.)

    python3 model/make_srmodels.py --wake wn9_jarvis_tts      # writes model/srmodels.bin
    # then copy it into the core again (step 2) and Upload

The sketch needs no changes: it uses whichever wake model is in the image and prints its name at boot.

## 4. Mic conversion (INMP441 -> ESP-SR)

I2S runs full duplex on one port: BCLK GPIO4, WS GPIO5, mic SD GPIO1 (RX), amp DIN GPIO6 (TX), 16 kHz,
32-bit slots, mono, LEFT slot (L/R tied to GND). The INMP441 puts a 24-bit signed sample MSB-first
in each 32-bit word. The AFE wants 16 kHz mono int16 ("M" input format), so for each sample:

1. s24 = raw32 >> 8 (arithmetic shift keeps the sign)
2. DC blocker: y = x - x_prev + 0.995 * y_prev
3. out = y / 256 * MIC_GAIN, saturated to int16. With MIC_GAIN = 16 this is the top 16 bits times 16 (= raw32 >> 12)

The fps line on Serial shows the AFE input level and clip count every 3 s. Speech at arm's length should
land around -40 to -20 dBFS with 0 clips. Raise MIC_GAIN if it's quieter than that, lower it if it clips.
While the wake chirp plays, the mic feed is replaced by silence (about 260 ms) so the chirp can't trigger anything.

## 5. Serial output (115200)

    ESP-SR ready in 1400 ms: wake word 'Hi,ESP' (wn9_hiesp), 7 command phrases, feed chunk 512 samples
    WAKE  word 1 (model 1)  level -31.2 dBFS  -> listening 5000 ms
    CMD   id 2 "be happy" (heard "be happy")  prob 0.912  -> happy
    TIMEOUT  no command heard -> back to idle
    fps 24.8  (render 21000 us, blit 17000 us)  | mic -58.3 dBFS, clips 0

(The numbers above are only an illustration, not from a real run.) WakeNet doesn't expose a confidence
score: you only get "detected", plus the word index and the input level. MultiNet gives a probability for each command.

## 6. How it's laid out / risks

* buddy_sr.c/.h is a trimmed fork of the core's esp32-hal-sr.c. It exposes the probability, the wake info and
  thresholds, uses our own mic callback, and does the wake -> command -> wake switching inside the detect task.
  Both audio tasks run on **core 0** (feed prio 6, detect prio 5). The eyes keep loop() on **core 1** to themselves, so the eyes' fps
  should stay close to jelly_eyes. Not yet tested on hardware. If the log shows AFE "ringbuffer" warnings, core 0 is overloaded
  (audio frames are being dropped), which would show up as missed wake words.
* RAM: AFE/WakeNet/MultiNet buffers are asked to go to PSRAM (AFE_MEMORY_ALLOC_MORE_PSRAM). The 150 KB frame
  buffer goes in internal RAM if at least 48 KB would still be free afterwards, otherwise PSRAM (slower rendering).
  The boot log prints which one it used and the heap numbers.
* Tunables at the top of the .ino: LISTEN_MS, WAKE_THRESHOLD, CMD_THRESHOLD, CMD_MIN_PROB, MIC_GAIN, CHIRP_ON_WAKE,
  CHIRP_VOLUME, PERK_MS.
* MultiNet English commands are turned into phonemes on the device (flite G2P). Short phrases like "wake up"
  and "be angry" can get mixed up. If one is unreliable, add another phrasing for the same id in COMMANDS[].
