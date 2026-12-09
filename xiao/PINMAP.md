# Desktop Buddy on XIAO ESP32-S3 Plus - breadboard pin map (standard pins only)

Avoid D6/D7 (GPIO43/44, serial debug). Extra pads D11-D19 are for the PCB later.

| Part            | Part pin | XIAO pin | GPIO |
|-----------------|----------|----------|------|
| LCD (ST7789V)   | VCC      | 3V3      | -    |
|                 | GND      | GND      | -    |
|                 | DIN/MOSI | D10      | 9    |
|                 | CLK      | D8       | 7    |
|                 | CS       | D1       | 2    |
|                 | DC       | D9       | 8    |
|                 | RST      | 3V3 (tied high) | - |
|                 | BL       | 3V3 (always on) | - |
| Mic (INMP441)   | VDD      | 3V3      | -    |
|                 | GND, L/R | GND      | -    |
|                 | SCK      | D3       | 4    |
|                 | WS       | D4       | 5    |
|                 | SD       | D0       | 1    |
| Amp (MAX98357A) | VIN      | 5V       | -    |
|                 | GND      | GND      | -    |
|                 | BCLK     | D3 (shared with mic SCK) | 4 |
|                 | LRC      | D4 (shared with mic WS)  | 5 |
|                 | DIN      | D5       | 6    |
| Button          | one leg  | D2       | 3    |
|                 | other    | GND      | -    |

Spare: D6, D7 (avoid), plus all D11-D19 on the PCB.
