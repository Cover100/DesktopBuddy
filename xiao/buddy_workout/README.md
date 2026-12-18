# buddy_workout — Desktop Buddy Firmware + Local Workout Tracker

Combines JELLY eyes + speaker chirp with the self-hosted Local Workout Tracker Web App (`workout/web/`). Voice (ESP-SR) has been removed so the Buddy can host multiple personal apps. The separate `xiao/buddy_listen` sketch still has voice and is unchanged.

## Build Settings (Arduino IDE / arduino-cli)
- **Board:** `ESP32S3 Dev Module`
- **Flash Size:** `16MB (128Mb)`
- **Partition Scheme:** `Custom` (`custom`), using the sketch's `partitions.csv`: 3 MB `app0`/`app1`, 9.875 MB LittleFS `spiffs` at `0x610000`, `nvs`/`otadata`/`coredump` unchanged, no model partition
- **Erase All Flash Before Sketch Upload:** `Disabled` (otherwise NVS and LittleFS are wiped)
- **PSRAM:** `OPI PSRAM`
- **USB CDC On Boot:** `Enabled`

CLI compile command:
```bash
arduino-cli compile \
  --fqbn "esp32:esp32:esp32s3:FlashSize=16M,PartitionScheme=custom,PSRAM=opi,CDCOnBoot=cdc,FlashMode=qio,USBMode=hwcdc,CPUFreq=240" \
  xiao/buddy_workout
```

To rebuild `web_bundle.h` after editing `workout/web/src/`:
```bash
node workout/web/src/build.mjs
python3 workout/bundle_to_progmem.py workout/web/dist/index.html -o xiao/buddy_workout/web_bundle.h
```

## On-Device Verification Checklist (T0–T7)
- **T0 (Boot & Heap):** Serial 115200 shows `LittleFS 'spiffs' ready` (no format line), boot eyes NEUTRAL, `esp_http_server started on Core 1`, and internal free heap > 60 KB.
- **T1 (Wi-Fi Provisioning):** First boot (or 8s GPIO3 hold) starts SoftAP `Buddy-Setup`, captive portal saves SSID/pass to NVS and reboots onto home Wi-Fi.
- **T2 (Pairing & mDNS):** Hold GPIO3 3s → LCD shows `buddy.local`, IP, and 6-digit PIN. Phone pairs via `POST /api/pair`; 5 bad PINs trigger 60s `429` lockout.
- **T3 (SPA Load & Cache):** `http://buddy.local` loads offline (<30 KB gz), second reload returns `304 Not Modified`.
- **T4 (Write gates):** Saves are only refused with 503 while an OTA update is armed/running (`ota`, Retry-After 30) or a month file is compacting (`busy`, Retry-After 3); the phone auto-retries and succeeds. Writes are never refused because of voice any more.
- **T5 (Power-Loss Persistence):** Log a workout, unplug USB power, replug — workout is still present in `/data/log/YYYY-MM.ndjson`.
- **T6 (Backup & Restore):** Download full JSON backup + CSV from Backup tab; re-import in merge mode cleanly.
- **T7 (Buddy Reaction):** Finish a workout → Buddy shows HAPPY eyes + celebratory chirp via `POST /api/react`.
- **T8 (Slice 4 LCD HUD):** Complete a set → rest countdown (7-segment seconds, teal bar, "Next: …") within ±1 s of the phone; Skip Rest clears it at once; last 3 s turn amber; 0 → "REST OVER / GO!" for 1.5 s. Un-rested set → 1.0 s squint + hop; PR → 2.0 s hop + stars + "NEW PR!".
- **T9 (Slice 4 nudge):** With a synced clock, a training day and nothing logged, "Workout time?" shows at 16:00/16:45/17:30/18:15 for 60 s each (never ≥19:00). Button short press snoozes 45 min; starting a workout, logging a session, or "Skip today" stops it for the day. Backup → "Buddy screen" toggles persist across reboot (NVS).

## Voice removal / partition change (one-time USB flash)
The first voice-free build must be flashed over **USB**: OTA only writes the inactive app slot and never the partition table.
1. Export a full backup first (Backup tab: JSON + CSV).
2. Flash over USB with **Erase All Flash Before Sketch Upload: Disabled** and Partition Scheme `Custom`. (Note: with `PartitionScheme=custom`, `arduino-cli` reports sketch % against the full 16 MB flash rather than the 3 MB `app0`/`app1` slot, so check the raw byte size against 3,145,728 B.)
3. Check: LittleFS mounts on `spiffs` without a format line; Wi-Fi reconnects without setup; the phone key still works; history, plan and settings are unchanged; `/api/status` `fs.total` is about 9.8 MB (was about 6 MB).
