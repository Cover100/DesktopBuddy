# buddy_workout — Desktop Buddy Firmware + Local Workout Tracker

Combines JELLY eyes + offline ESP-SR voice commands (`xiao/buddy_listen`) with the self-hosted Local Workout Tracker Web App (`workout/web/`).

## Build Settings (Arduino IDE / arduino-cli)
- **Board:** `ESP32S3 Dev Module`
- **Flash Size:** `16MB (128Mb)`
- **Partition Scheme:** `ESP SR 16M (3MB APP/6MB SPIFFS/3.9MB MODEL)` (`esp_sr_16`)
- **PSRAM:** `OPI PSRAM`
- **USB CDC On Boot:** `Enabled`

CLI compile command:
```bash
arduino-cli compile \
  --fqbn "esp32:esp32:esp32s3:FlashSize=16M,PartitionScheme=esp_sr_16,PSRAM=opi,CDCOnBoot=cdc,FlashMode=qio,USBMode=hwcdc,CPUFreq=240" \
  xiao/buddy_workout
```

To rebuild `web_bundle.h` after editing `workout/web/src/`:
```bash
node workout/web/src/build.mjs
python3 workout/bundle_to_progmem.py workout/web/dist/index.html -o xiao/buddy_workout/web_bundle.h
```

## On-Device Verification Checklist (T0–T7)
- **T0 (Boot & Heap):** Serial 115200 shows `ESP-SR ready`, `LittleFS 'spiffs' ready`, `esp_http_server started on Core 1`, and internal free heap > 60 KB.
- **T1 (Wi-Fi Provisioning):** First boot (or 8s GPIO3 hold) starts SoftAP `Buddy-Setup`, captive portal saves SSID/pass to NVS and reboots onto home Wi-Fi.
- **T2 (Pairing & mDNS):** Hold GPIO3 3s → LCD shows `buddy.local`, IP, and 6-digit PIN. Phone pairs via `POST /api/pair`; 5 bad PINs trigger 60s `429` lockout.
- **T3 (SPA Load & Cache):** `http://buddy.local` loads offline (<30 KB gz), second reload returns `304 Not Modified`.
- **T4 (Voice + HTTP Coexistence):** Say `"Hi ESP"` while saving a workout — write returns `503 Retry-After: 6`, phone auto-retries after voice window closes and succeeds; eyes stay smooth.
- **T5 (Power-Loss Persistence):** Log a workout, unplug USB power, replug — workout is still present in `/data/log/YYYY-MM.ndjson`.
- **T6 (Backup & Restore):** Download full JSON backup + CSV from Backup tab; re-import in merge mode cleanly.
- **T7 (Buddy Reaction):** Finish a workout → Buddy shows HAPPY eyes + celebratory chirp via `POST /api/react`.
- **T8 (Slice 4 LCD HUD):** Complete a set → rest countdown (7-segment seconds, teal bar, "Next: …") within ±1 s of the phone; Skip Rest clears it at once; last 3 s turn amber; 0 → "REST OVER / GO!" for 1.5 s. Say "Hi ESP" during rest → voice eyes, `POST /api/buddy` returns 503, rest resumes at the right number. Un-rested set → 1.0 s squint + hop; PR → 2.0 s hop + stars + "NEW PR!".
- **T9 (Slice 4 nudge):** With a synced clock, a training day and nothing logged, "Workout time?" shows at 16:00/16:45/17:30/18:15 for 60 s each (never ≥19:00). Button short press snoozes 45 min; starting a workout, logging a session, or "Skip today" stops it for the day. Backup → "Buddy screen" toggles persist across reboot (NVS).
