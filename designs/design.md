# Desktop Buddy — early design spec

2-inch SparkFun ST7789 panel (LCD-27501), 240×320 portrait, RGB565, on an **ESP32-S3-DevKitC-1 N16R8**. Art is drawn 1:1 at native pixels, then previewed at 3× nearest-neighbour. The character is **Peek (style A)** — chosen by the user. Styles B (Pip) and C (Nub) are not chosen; they stay in `styles/` only as a record of the options.

Hardware in the sections below still documents the earlier DevKitC / PowerBoost concept (Sage's `spec-v2.md` and `dimensions.md`, 2 December 2026). **The current build is ESP-only** — Seeed XIAO ESP32-S3 Plus, no Pi, no PowerBoost, no DevKitC — see [ESP-only enclosure](#esp-only-enclosure-concept-pending-spec-v4). Figures marked **est.** are estimated or from a secondary source. Measure the parts when they arrive.

The user has decided: a wake word from day one (ESP-IDF + ESP-SR WakeNet), a LiPo with load-sharing so the desk unit stays on while charging, standalone operation (no Home Assistant), and a case printed on a home FDM printer. The wake word is a configurable value; the default is “Hi, ESP”, unconfirmed by the user. A 6 mm tactile is the talk / cancel / mute control.

## Palette

Eight colours, defined once and snapped to RGB565. Every screen PNG is quantised to this set with no dithering. The same values are exported as `final/palette.h`.

| Name | Role | Source | RGB565 hex | Snapped RGB |
|---|---|---|---|---|
| VOID | Background (keeps backlight glow low) | `#0B0E12` | `0x0862` | `#080C10` (8, 12, 16) |
| SLATE | Sockets, chrome, icon tracks, status bars | `#24303A` | `0x2187` | `#213039` (33, 48, 57) |
| CREAM | Eye whites, primary type, closed-eye arcs | `#E8E4D8` | `0xEF3B` | `#EFE7DE` (239, 231, 222) |
| AMBER | Listening glow, accents, progress, 'Sunny' | `#F0B43A` | `0xF5A7` | `#F7B639` (247, 182, 57) |
| TEAL | Thinking dots, rain, status LED (Pip) | `#3CB8A4` | `0x3DD4` | `#39BAA5` (57, 186, 165) |
| ROSE | Blush, error eye fill, soft alert | `#E07870` | `0xE3CE` | `#E77973` (231, 121, 115) |
| MIST | Secondary type, sleepy Z, cloud, high/low | `#8A96A0` | `0x8CB4` | `#8C96A5` (140, 150, 165) |
| CRIMSON | Error outline and codes, timer-done bar | `#E04040` | `0xE208` | `#E74142` (231, 65, 66) |

Background is Void (`#080C10`), so the 2-inch backlight can stay dim on a desk at night.

## Style options

**A — Peek (chosen).** Two large rounded-rectangle eyes, nothing else. Sockets in Slate, whites in Cream, Void pupils with a Cream highlight. Emotion is carried by lids, pupil offset, a short Amber glow, Teal dots, a floating Z, or a Rose/Crimson error tint. Cheap to animate and still reads at 0.36 scale in a UI corner.

**B — Pip (not chosen).** A round-bot: Slate head, Mist visor, Teal LED, circular eyes, Rose blush, small mouth.

**C — Nub (not chosen).** A small creature with Rose inner ears, a Mist belly and a Cream smile. More expensive to draw and it does not shrink as cleanly into a UI corner.

## States (Peek, final)

Geometry is shared across every frame (see coordinates below). Timing is for the ESP32-S3; it is not motion-tested on hardware. With 8 MB of PSRAM, in-between frames are affordable, but wake-word (ESP-SR / WakeNet) still wants cheap redraws, so only lids, pupils, glow, dots, Z and a short code line move.

| State | Frames | Timing | Mode | What moves |
|---|---|---|---|---|
| Idle | `idle-1` open, `idle-2` half-blink, `idle-3` closed slit, `idle-4` glance right | Open hold 3000 ms; half 60 ms; closed 70 ms; half 60 ms back to open. Every few cycles, glance 1200 ms, then open. | Loop | Eye interiors |
| Wake | `wake-1..3` eye-pop (pupils grow, slight squash), then a short Amber hint | 80 / 120 / 100 ms (≈ 300 ms one-shot) | One-shot → listening | Eyes + 5 px glow on the last frame |
| Listening | `listening-1..3` Amber glow 4 / 8 / 5 px, pupils slightly larger | 280 ms per frame, ≈ 840 ms cycle | Loop until the utterance ends | Eyes + 8 px outset |
| Thinking | `thinking-1..4` one, two, three, then two Teal dots; pupils up-right | 300 ms per frame | Loop until the response is ready | Eyes + a band at y≈254 |
| Speaking | `speaking-1..3` vertical squash 1.00 / 0.86 / 1.10 | 140 ms per frame | Loop while TTS plays | Eye boxes |
| Happy | `happy-1` soft squint, `happy-2` closed Cream arcs | 180 ms, then hold 800 ms | One-shot → idle | Eye boxes |
| Sleepy | `sleepy-1..3` top lid 0.52 / 0.62 / 0.72, one then two then three Zs | 1400 ms per frame | Loop, then may switch to the dim-clock UI | Eyes + a 64×64 Z region |
| Error | `error-1..2` pulse the E1 template; `error-E1`…`error-E6` are the Sage v1 codes (X-eyes, code, a short line, a hint) | 500 ms pulse on the code colour | Loop until a short press retries or dismisses | Eyes + a 240×80 band at the bottom |
| Charging (face) | `charging-1` relaxed lids | Held while the charging UI is up | Hold | Eyes (subtle) |
| Low battery (face) | `low-battery-1` droopy lids | Held while the low-battery UI is up | Hold | Eyes |

Error visuals use one template: Peek X-eyes, the code plus tag, a short ASCII line, and a hint. Copy:

| Code | Tag | Line | Hint |
|---|---|---|---|
| E1 | MIC | Can't hear: mic not found | Check the I2S mic |
| E2 | SPK | Can't speak: speaker problem | Check the amp |
| E3 | WIFI | No Wi-Fi | Check the network |
| E4 | SERVER | Can't reach my brain | Voice server offline |
| E5 | BATT | Battery problem | Charge or check the 1000C |
| E6 | WAKE | Wake word didn't load | Reflash the wake model |

### Transitions

```
idle --wake-word (default "Hi, ESP", configurable, unconfirmed)--> wake --~300 ms--> listening
idle / sleepy / sleep --short press (talk; skips wake word)--> listening
listening / thinking / speaking --short press (cancel)--> idle
thinking --response ready--> speaking --TTS end--> idle
                             speaking --positive / timer done--> happy --~1 s--> idle
idle --60 s--> sleep UI (dim clock)   [sleepy face may lead in]
sleep --10 min on battery (est.)--> backlight off (wake word still armed unless muted)
sleepy / sleep / backlight-off --wake-word or USB--> wake
backlight-off --short press--> listening
any --long press ~1 s--> toggle mute (Rose slash in the status strip)
any --fault E1-E6--> error --short press / retry--> idle
any --USB in--> charging UI
any --battery <= 15%--> low-battery UI
low-battery --PowerBoost LBO at 3.2 V--> shutdown UI (then off)
charging --unplug, battery ok--> idle
```

The mic is armed whenever the wake word is running (Mist mic in the status strip). It turns Teal once listening starts. A **long press (~1 s)** on the 6 mm button toggles mute; a persistent Rose mic-with-slash stays in the strip (`ui/time-muted.png`). A **short press** is talk or cancel and skips the wake word, going straight to listening (or back to idle if already in a turn). The EN-to-GND power slide (signal only) turns the buddy off and is not a mute.

### Face coordinates (full-screen, scale 1)

- Canvas: 240×320, background Void.
- Face centre: (120, 148).
- Each eye: 78×94, corner radius 22. Gap 18.
- Left eye origin: (33, 101). Right eye origin: (129, 101).
- Default pupil radius 16, highlight radius 4.
- Listening glow: Amber rounded rect, 4–8 px outset.
- Thinking dots: three 12 px circles, 22 px centres, band at y=254.
- Error template: 16 px Mono Bold code at (120, 232), then a wrapped 16 px Bold line (max 216 px) and a wrapped hint, centred.

## UI screens

All interactive screens share a **28 px status strip**: Wi-Fi (left), a mic icon (armed = Mist, active = Teal, muted = Rose with a slash, off = hidden), a 16 px Bold title, and a 4-level battery (right) with an Amber bolt when charging. Peek peeks at **centre (52, 286), scale 0.36**.

Type is DejaVu: **Mono Bold 68** for the clock and timer, **Mono Bold 72** for the weather temperature, **Bold 20** for the date / condition / alerts, **Bold 16** for secondary lines. On the ESP32-S3, swap DejaVu for a compact digit atlas — these files are the layout reference.

| Screen | File | Layout |
|---|---|---|
| Time | `ui/time.png` | Strip "Wednesday", Wi-Fi 3, battery 3, mic armed. Clock `14:32` at y=128, Amber rule, `2 Dec 2026`. Peek glances right. |
| Time, muted | `ui/time-muted.png` | Same as time, with the persistent Rose mic-with-slash in the strip. |
| Weather | `ui/weather.png` | Strip "Weather". 64×64 sun at (88, 44). `29°`, `Sunny`, `H 32°    L 24°`. Sample December Brisbane values. |
| Timer running | `ui/timer-running.png` | Strip "Timer". `04:12` left of 10:00, Amber bar at 58% elapsed. Peek with a small listen glow. |
| Timer done | `ui/timer-done.png` | Crimson strip. `00:00`, `Time's up`, full Crimson bar, happy-arc peek. |
| Charging | `ui/charging.png` | Strip "Charging" with a charging battery. Large battery + bolt, `On charge`. Relaxed peek. Daily charge is the PowerBoost micro-USB, not a USB-C legend. |
| Low battery | `ui/low-battery.png` | Crimson strip, sliver of fill, `Low battery` / `Please charge`. Droopy peek. Shown at **15%**. |
| Sleep / dim clock | `ui/sleep.png` | After **60 s** idle. No bright strip — only a tiny battery. Mist `14:32` and `2 Dec`, sleepy peek. Firmware should also PWM-dim the backlight. Backlight off after **10 min** on battery (**est.**); the wake word stays armed unless muted. |
| Shutdown | `ui/shutdown.png` | PowerBoost **LBO at 3.2 V**. Sleepy Peek, Mist `Battery empty, turning off`. Nothing bright. Save state, then off. |

Weather icons are 64×64 primitive sprites on Void: `icon-sun`, `icon-cloud`, `icon-rain`, `icon-storm`.

## Memory and implementation notes (ESP32-S3-WROOM-1-N16R8)

- 8 MB **PSRAM**. One 240×320 RGB565 framebuffer is 240×320×2 = **150,400 bytes**. Two buffers are about 301 KB, which is comfortable in PSRAM, so a full double-buffered frame is fine. Dirty-rect updates are still worth doing so the CPU stays free for the wake word.
- 16 MB **flash** is plenty for this 8-colour set, the eye/UI primitives, a digit atlas and a few 64×64 icons.
- Drive the ST7789 over SPI with **DMA**. Prefer **double buffering** in PSRAM, or a single PSRAM frame plus dirty rects, and flip at vsync if the panel allows it.
- **SRAM versus PSRAM DMA caveat.** ESP32-S3 SPI DMA cannot always read PSRAM safely without a bounce buffer: PSRAM shares bandwidth with the CPU (and, on some hook-ups, with flash). Typical pattern: keep the full frame in PSRAM, copy each line or a small dirty band into an **internal-SRAM** DMA buffer, then kick the SPI transfer. Invalidate/write-back the cache before a DMA read if you ever point DMA at PSRAM directly. Do not let a wake-word ISR fight a large uncached PSRAM blit.
- **Wake word (ESP-IDF + ESP-SR WakeNet).** The wake word is configurable. The default is “Hi, ESP”, **unconfirmed by the user**. Do not use ESPHome for this standalone build (spec-v2). WakeNet needs CPU and internal-RAM headroom. Keep redraws cheap: Peek is still just rounded rects, discs and lids, even though a full frame now fits. Avoid animation work during the detection window; the wake one-shot is only three short frames.
- **Battery and idle timing.** The panel backlight is the main draw. Dim to `ui/sleep.png` (low PWM) after **60 s** idle. After **10 min** on battery (**est.**), turn the backlight off; the wake word stays armed unless the mic is muted. Warn at **15%** with `ui/low-battery.png`. On the PowerBoost **LBO at 3.2 V**, show `ui/shutdown.png`, save state, and power off. The cell is a **2000 mAh** 3.7 V LiPo (CE04378) with load-sharing on the PowerBoost 1000C, so the buddy stays on while charging. Sage's runtime is **est. 7–14 hours** with the display and wake word on, not measured.
- Internal SRAM still holds: DMA line buffer, I2S mic/amp rings (16 kHz 16-bit mono is 3.2 KB per 100 ms), WakeNet working memory, and the stack. Do not put those in PSRAM.
- Clock digits: a 40×56 1-bit atlas is still a good idea, even with 16 MB flash, so type stays sharp without TrueType.

## Enclosure (FDM, two-part shell)

Concept: `enclosure/enclosure-concept.png`, labelled **concept, pending parts in hand**. The earlier Pico W sketch is kept as `enclosure/enclosure-concept-picow.png`. Little-TV / robot-head, two printed parts (front bezel/body and rear lid), mild ≈12° desk tilt (drawn upright). **Derived overall size ≈ 74 × 110 × 36 mm (W × H × D), est.** The body grew 10 mm versus the previous 100 mm shell so the WROOM-1 PCB antenna can sit in a **≥ 15 mm (est.)** plastic-only keep-out above the LCD, with nothing over or under it. The 6 mm button moved off the top (it would have sat over the antenna) onto the front, right of the LCD, below the keep-out. Mechanical figures follow Sage's `dimensions.md`. Anything Sage marked EST is written **est.** on the drawing.

| Part | Size | Source / note | Placement |
|---|---|---|---|
| Overall body | ≈ 74 × 110 × 36 mm | Derived, **est.** | Desk, screen facing the user. Height is the body; the cap is no longer proud of the top. |
| Front shell + rear lid | Walls 2.0 mm, 0.3 mm fit **est.**, 1 mm rabbet | **est.**, FDM | Split around 14 mm from the front; 4× **M3** heat-set inserts (no M2.5 in the kit) |
| ESP32-S3-DevKitC-1 N16R8 | PCB **62.74 × 25.40 mm** | Espressif drawing | Printed **slotted clips / cradle**, shims or a parametric note until the board is measured (headers yes/no, USB type). Antenna at the pin-1 (top) end, in a **≥ 15 mm (est.)** keep-out from all metal (speaker magnet, LiPo, PowerBoost, heat-set inserts and screws). No metallic paint or filament near it, and nothing directly over or under it. Rear **Ø 2 mm (est.)** pin-access holes for **BOOT** and **RST**, for flashing. |
| DevKit stack height | **est. 11–13 mm** with headers; PCB **est. 1.6 mm** | Sage EST | Confirm whether the Phipps board ships with headers |
| DevKit USB | Official v1.1: two Micro-USB on the bottom short edge, centres **est. 6.0** and **19.4** from a long edge | Sage; Phipps may ship USB-C | Rear **service plate**, cut for the larger (USB-C) option. Marked **confirm on received board** |
| SparkFun LCD-27501 | PCBA **36.00 × 63.20**, glass **35.70 × 51.20 × 2.20**, AA **30.60 × 40.80**, 4× Ø **2.00** holes on **30.00 × 57.20** centres, 12.00 mm header tail | Datasheet / Sage, ±0.20 | Bezel opens to the AA plus a little clearance and covers the 2.55 mm side glass. 4× **M2** into inserts, not into the glass. Stack **est. 5–8 mm** |
| INMP441 (CE10259) | Chip **4.72 × 3.76 × 1.0**, bottom port. Breakout **est. 14–16 × 20–22 × 3** | TDK; breakout unpublished | Ø **1.0–2.0 mm** hole, short sealed channel, open-cell foam only, far from the speaker. Measure the breakout on arrival |
| MAX98357A (DFR0954) | **18.00 × 18.00**, R1, PCB 1.60, 7.10 at the PH2.0 | Core / Sage drawing | Printed pocket in the chin (Ø 0.9 holes, not M2) |
| Oval speaker (ADA3923) | **30 × 20 × 5** | Adafruit | Printed pocket, no screws. Rear-firing. Grille: many holes **est. Ø 1.0–1.5**, **20–30 %** open, shallow front cavity, **sealed back volume**. Magnet kept out of the 15 mm antenna keep-out, and off the mic. |
| LiPo 3.7 V 2000 mAh (CE04378) | **56 × 56 × 5.8** | Core / Sage | Flat in the lower rear pocket, **est. +1–2 mm** swell on thickness, no crush, JST strain-relieved, clear of the antenna and screw tips |
| PowerBoost 1000C (ADA2465) | Assembled 23 × 45 × 10 with USB-A; **leave the USB-A unsoldered**. PCB **est. 22.86 × 36.2**, **est. 7–8** thick with micro-USB | Adafruit + Sage EST | Daily **charge port** is the on-board micro-USB, brought to a rear/side hole. 2× **M2** (hole positions **est.** — measure before cutting inserts). Heat-walled from the cell |
| Charge LEDs | Yellow charge, green done, red low-battery | Adafruit | Printed Y/G/R light pipes to jewels in the chin |
| Tactile button (ADA367) | **6.0 × 6.0 × 5.0**, travel **est. 0.25** | Core / Sage | Front, right of the LCD, **below the antenna keep-out** (it cannot sit on the top centre). Printed cap + plunger with a **hard stop**. Short press = talk / cancel; long press ~1 s = mute. |
| EN slide (Pololu 1408) | **est. ~10 × 6 × 4** | Sage EST, measure the pack | Recessed in the lid. **EN-to-GND power slide (signal only):** ties PowerBoost EN to GND (EN low = boost off = buddy off). Logic-level, microamps; the 5 V / 1 A path never passes through it and charging still works with EN low. 0.3 A rating is ample (Sage, 2 Dec). |
| Openings | Charge: PowerBoost micro-USB with plug-body clearance. DevKit: service plate sized for USB-C | Sage §11 | Two rear openings. No USB-A hole |
| Vents | Modest slots | Sage §12 | Near the DevKit and the 1000C, not into the speaker cavity or the mic channel |

Print: front shell on its front face, lid on its outer rear face, so the window, ledge and grille need no supports on a typical 0.4 mm nozzle / 0.2 mm layer profile. Chamfer the USB openings and the button tunnel.

Fasteners: **M2** for the LCD and the PowerBoost, **M3** for the case halves, lid and any cradle screws. The Core heat-set kit (CE10192) has M2, M3, M4, M5, M6 — **no M2.5**. The kit is inserts only; matching button-head screws (6–12 mm) are not in the approval order.

Stacked order, front to back: button cap → front shell → LCD (M2) → mic + foam → DevKit in a cradle → amp in a pocket → PowerBoost 1000C (M2) → LiPo → speaker → rear lid (M3).


The 4× M3 case screws sit **below the 15 mm keep-out**, not in the top corners of the lid. The approved **swappable rear service plate** (USB-C sized, covering both DevKit ports) is kept. Confirm the connector on the received board.

### Caliper checklist (measure on arrival)

Keep the DevKit cradle and all mounts **adjustable** until these are measured: slotted clips, shims, or a parametric note in the CAD.

- INMP441 outline and port position
- DevKit USB type (Micro-USB or USB-C)
- Headers yes or no
- PowerBoost hole positions
- LCD stack height
- Slide switch outline

### Open questions / flags

1. Resolved (Sage, 2 Dec): the Pololu 1408 stays as the EN-to-GND power slide (signal only). The front button, right of the LCD, is confirmed; keep its leads and any metal at least 15 mm from the antenna zone.
2. The default wake word “Hi, ESP” is still **unconfirmed by the user**.
3. Please run the caliper checklist when the parts arrive; the drawing stays a concept until then.

## File list

- `styles/style-a.png`, `style-b.png`, `style-c.png` (+ `@3x`) and `styles-compare.png` — B and C are not chosen
- `states/` — idle-1..4, wake-1..3, listening, thinking, speaking, happy, sleepy, error-1..2, error-E1…error-E6, charging-1, low-battery-1 (+ `@3x`), `states-sheet.png` and `error-sheet.png`
- `ui/` — time, time-muted, weather, timer-running, timer-done, charging, low-battery, sleep, shutdown, weather icons, `ui-sheet.png`
- `final/states/` and `final/ui/` — native 240×320 (or 64×64 icons) PNGs for Kit
- `final/assets.json` — names, sizes, frames, timing (60 s dim, 10 min backlight off est., 15%, LBO 3.2 V), wake word, error codes, transitions
- `final/palette.h` — RGB565 `#define`s
- `enclosure/enclosure-esp-only.png` — current ESP-only FDM concept (XIAO Plus)
- `enclosure/enclosure-esp-only.md` — short dimensions note for that drawing
- `enclosure/enclosure-concept.png` — earlier DevKitC / PowerBoost concept, kept
- `enclosure/enclosure-concept-picow.png` — previous Pico W sketch, kept
- `design.md` (this file)

## ESP-only enclosure (concept, pending parts in hand)

Follows Sage's `spec-v4-esp-only.md` case brief (2 December 2026). No Pi, no PowerBoost, no DevKitC. The board is a **Seeed XIAO ESP32-S3 Plus** (21 × 17.8 mm, USB-C on a short edge, onboard LiPo charger, BAT pads). The existing 2" SparkFun ST7789 (LCD-27501), INMP441, MAX98357A and ADA3923 oval speaker stay. The case is as compact as the brief's **≈ 60 × 80 × 30 mm** shell around the screen, printed with M2/M3 heat-set inserts (no M2.5). LCD figures assume the owned panel matches `dimensions.md`; the user is re-measuring.

Concept: `enclosure/enclosure-esp-only.png` and `enclosure/enclosure-esp-only.md`, labelled **concept, pending parts in hand**. Peek's rounded front and on-screen eyes are kept. The earlier DevKitC drawing remains at `enclosure/enclosure-concept.png` as a record.

**Derived overall size ≈ 60 × 80 × 30 mm (W × H × D), est.** (Sage §8). Stack: 2 mm front + LCD ~6 mm + battery 6 mm + electronics plane ~10 mm + 2 mm rear ≈ 26 mm + slack = 30 mm. Drawn upright; the brief allows a ~10° rear tilt or a flat foot.

| Part | Size | Source / note | Placement |
|---|---|---|---|
| Overall body | ≈ 60 × 80 × 30 mm | Sage §8, **est.** | Portrait desk unit. Two-part: front bezel + rear shell. Walls 2.0 mm. Split ≈ 8 mm from the front. |
| Fasteners | M2 / M3 heat-set inserts | Sage: in the **rear shell** | Screws from the front. 4× **M2** posts on the LCD 30.0 × 57.2 pattern. No M2.5. |
| Seeed XIAO ESP32-S3 Plus | **21 × 17.8 mm**, USB-C overhang **~1.5 mm** | Seeed / Sage | Lower-back. **USB-C down, centred** on the bottom edge. Cutout **11 × 5 mm**, 1 mm flare for the plug overmould. Onboard charger ~100–110 mA. BAT pads: negative nearest USB-C, positive away (confirm silk). 8 MB PSRAM, 16 MB flash. |
| Antenna | Stick-on, cable **est. ~10 cm** | Sage ASSUMPTION that one ships in the box | Stuck inside the **top rear wall** (plastic, away from the battery and the speaker magnet). Cable slot in the rear shell. |
| SparkFun LCD-27501 | PCBA **36.00 × 63.20**, AA **30.60 × 40.80**, 4× Ø **2.00** on **30.00 × 57.20** | `dimensions.md` / Sage; user re-measuring | Window **31 × 41** (AA + 0.4). LCD **high**. Stack **~6 mm** incl. pins/wires. 4× M2 posts. |
| INMP441 (CE10259) | Pinhole **Ø 1.5**. Board **est. ~14 × 14 × 3** | Sage ASSUMPTION on the breakout | Top-front, **centred above the screen**, **≥ 10 mm** from the speaker |
| MAX98357A (DFR0954) | **18.00 × 18.00**, 7.10 at the PH2.0 | Sage / Core | Beside the speaker, not inside the gasketed volume |
| Oval speaker (ADA3923) | **30 × 20 × 5** | Sage BOM | Faces a **bottom-rear** grille **~20 × 12**, Ø 1.5 hole array, **gasket ring** |
| LiPo CE04377 | **51 × 34 × 6 mm, 1100 mAh**, 21 g, JST-PH | Sage, VERIFIED on the product page | Flat behind the LCD, 1 mm lip + foam tape, **≥ 5 mm** from the antenna. Pigtail POLOLU-1116. |
| 6 mm tact | 6 mm, 2 mm clearance hole + printed cap | Sage; from the parts bin | **Top edge** (brief also allows upper-right side). Label **wake / alarm stop**. |
| Slide switch (Pololu 1408) | Slot **15 × 5**, cap ≤ 2 mm proud | Sage BOM; 0.3 A caveat in §2 | Right side, **lower third**, in the **BAT+** lead. Off isolates the cell; USB still powers the board. Sage notes POLOLU-2810 if the 0.3 A rating is tight. |
| Reset | Optional back pinhole | Sage: if there is room | XIAO BOOT / RST are not otherwise exposed |
| Vents | None | Sage: heat < 1 W | — |

Stacked order, front to back: front bezel → LCD (M2) → mic → LiPo (behind the LCD) → electronics plane (XIAO, speaker, amp) → rear shell (antenna, grille, inserts).

### ESP-only caliper checklist

- Existing 2" ST7789 against `dimensions.md` (the user is re-measuring)
- XIAO USB-C overhang; confirm a stick-on antenna is in the box
- INMP441 board outline and port
- Slide switch outline in the 15 × 5 slot
- LiPo CE04377 51 × 34 × 6

### Where the brief is silent

- A window onto the XIAO charge LED is not specified; none is drawn.
- The 6 mm tact is drawn on the top edge (the brief also allows the upper-right side).
- Stance is drawn upright with a flat-foot sketch (the brief also allows a ~10° rear tilt).

