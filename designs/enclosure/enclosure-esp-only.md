# Desktop Buddy — ESP-only enclosure dimensions

Concept drawing: `enclosure-esp-only.png`. All units mm. Follows Sage's **spec-v4-esp-only.md** case brief (2 December 2026). **est.** means Sage marked EST or ASSUMPTION, or a derived figure. Labelled **concept, pending parts in hand**. Not a manufacturing drawing. The user is re-measuring the existing 2" LCD against `dimensions.md`.

Peek's rounded front and on-screen eyes are kept. Home FDM, M2/M3 heat-set inserts (no M2.5).

## Overall (Sage §8, est.)

| | |
| --- | --- |
| Outer size (W × H × D) | **≈ 60 × 80 × 30** |
| Walls | 2.0 |
| Split | Two-part: front bezel + rear shell, ≈ 8 from the front (behind the LCD) |
| Stance | Rear tilted ~10° **or** a flat foot (drawn upright, a flat foot is sketched) |
| Fasteners | M2/M3 heat-set inserts in the **rear shell**; screws from the front. 4× M2 posts on the LCD 30.0 × 57.2 pattern. No M2.5. |

How the size is built (Sage): 2 front + LCD ~6 + battery 6 + electronics plane ~10 + 2 rear ⇒ ~26 + slack = **30** deep. Width and height are the brief's 60 × 80, which comfortably wrap the 36 × 63.2 LCD, the 51 × 34 battery, and a centred USB-C.

## Layout (from the case brief)

- **Front:** LCD window **31 × 41** (AA 30.60 × 40.80 + 0.4 clearance), LCD high. 4× M2 posts on **30.0 × 57.2**. Mic pinhole **Ø 1.5**, top-front, centred above the screen, **≥ 10 mm** from the speaker.
- **Button:** one 6 mm tact on the **top edge** (the brief also allows upper-right side; the drawing uses the top edge), 2 mm clearance hole + printed cap, labelled **wake / alarm stop**.
- **Behind the LCD:** LiPo **CE04377, 51 × 34 × 6, 1100 mAh**, flat on a 1 mm lip + foam tape, **≥ 5 mm** from the antenna.
- **Bottom / back-lower:** speaker **ADA3923, 30 × 20 × 5**, facing a **bottom-rear** grille (~20 × 12, Ø 1.5 hole array) with a **gasket ring** so sound does not leak back. MAX98357A (18 × 18) beside it.
- **XIAO:** lower-back, USB-C pointing **down out the bottom edge, centred**. Cutout **11 × 5**, 1 mm flare for the plug overmould. Onboard charger (~100–110 mA). Switch in the **BAT+** lead (cell → switch → BAT pad and amp VIN). Off isolates the cell; USB still powers the board. Pads: negative nearest USB-C, positive away — confirm silk.
- **Antenna:** stick-on, inside the **top rear wall** (plastic, away from the battery and the speaker magnet). Cable slot for the pigtail (**est.** ~10 cm). Sage ASSUMPTION: a small stick-on antenna ships in the box.
- **Switch:** right side, **lower third**, **15 × 5** slot, cap protrudes ≤ 2 mm. Pololu 1408. Sage already flags the 0.3 A rating and notes POLOLU-2810 as a fix if it runs warm.
- **BOOT / RST:** not exposed. A small **optional reset pinhole** is shown on the back, as the brief allows if there is room.
- **No vents** (heat < 1 W).

## Caliper checklist (Sage + the user's LCD re-measure)

- Existing 2" ST7789 against `dimensions.md` (PCBA, AA, hole pattern, stack height)
- XIAO USB-C overhang and stick-on antenna (confirm it is in the box)
- INMP441 board outline and port (brief: ~14 × 14 × 3, ASSUMPTION)
- Slide switch outline in the 15 × 5 slot
- LiPo CE04377 51 × 34 × 6

## Where the brief is silent

- A window onto the XIAO charge LED is not specified; none is drawn.
- The brief allows the 6 mm tact on the top edge *or* the upper-right side; the drawing uses the top edge.
- The brief allows a ~10° rear tilt *or* a flat foot; the drawing is upright with a flat-foot sketch.
