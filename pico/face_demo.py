# Desktop Buddy face demo - Waveshare 2" LCD (ST7789V) on Pico W
# Wiring: VCC-3V3  GND-GND  DIN-GP15  CLK-GP14  CS-GP13  DC-GP9  RST-GP8  BL-GP7
import time, math
from machine import Pin, SPI
import framebuf

W, H = 320, 240          # landscape
SH = 80                  # height of the face strip we redraw
Y0 = (H - SH) // 2

spi = SPI(1, baudrate=40_000_000, polarity=0, phase=0,
          sck=Pin(14), mosi=Pin(15))
cs = Pin(13, Pin.OUT, value=1)
dc = Pin(9, Pin.OUT, value=0)
rst = Pin(8, Pin.OUT, value=1)
bl = Pin(7, Pin.OUT, value=0)

def cmd(c, data=None):
    cs(0); dc(0); spi.write(bytes([c]))
    if data:
        dc(1); spi.write(data)
    cs(1)

def init():
    rst(0); time.sleep_ms(50); rst(1); time.sleep_ms(150)
    cmd(0x01); time.sleep_ms(150)   # software reset
    cmd(0x11); time.sleep_ms(120)   # wake up
    cmd(0x3A, b'\x55')              # 16-bit colour
    cmd(0x36, b'\x70')              # landscape orientation
    cmd(0x21)                       # colour inversion (this panel needs it)
    cmd(0x13)
    cmd(0x29); time.sleep_ms(50)    # display on
    bl(1)                           # backlight on

def window(x0, y0, x1, y1):
    cmd(0x2A, bytes([x0 >> 8, x0 & 255, x1 >> 8, x1 & 255]))
    cmd(0x2B, bytes([y0 >> 8, y0 & 255, y1 >> 8, y1 & 255]))
    cmd(0x2C)

def blit(buf, x, y, w, h):
    window(x, y, x + w - 1, y + h - 1)
    cs(0); dc(1); spi.write(buf); cs(1)

def clear():
    rows = bytearray(W * 2 * 8)
    window(0, 0, W - 1, H - 1)
    cs(0); dc(1)
    for _ in range(H // 8):
        spi.write(rows)
    cs(1)

def colour(r, g, b):
    c = ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)
    return ((c & 0xFF) << 8) | (c >> 8)   # byte-swap for the display

GLOW_FAR = colour(0, 35, 45)
GLOW_NEAR = colour(0, 110, 130)
CYAN = colour(0, 255, 255)
CORE = colour(170, 255, 255)

buf = bytearray(W * SH * 2)
fb = framebuf.FrameBuffer(buf, W, SH, framebuf.RGB565)
CX, CY = W // 2, SH // 2
LINE_LEN = 220

def draw_line(thick):
    x0 = CX - LINE_LEN // 2
    top = CY - thick // 2
    fb.fill_rect(x0 - 6, top - 6, LINE_LEN + 12, thick + 12, GLOW_FAR)
    fb.fill_rect(x0 - 3, top - 3, LINE_LEN + 6, thick + 6, GLOW_NEAR)
    fb.fill_rect(x0, top, LINE_LEN, thick, CYAN)
    fb.fill_rect(x0, CY - 1, LINE_LEN, 2, CORE)

def draw_pulse(r):
    fb.ellipse(CX, CY, r + 7, r + 7, GLOW_FAR, True)
    fb.ellipse(CX, CY, r + 3, r + 3, GLOW_NEAR, True)
    fb.ellipse(CX, CY, r, r, CYAN, True)
    fb.ellipse(CX, CY, r // 2, r // 2, CORE, True)

init()
clear()
print("Face demo running - Ctrl+C to stop")
t0 = time.ticks_ms()
while True:
    t = time.ticks_diff(time.ticks_ms(), t0) / 1000
    fb.fill(0)
    if (t % 8) < 4:
        # idle: slow breathing line
        draw_line(6 + int(2 * math.sin(t * 2)))
    else:
        # talking: round pulse swelling in the middle, speech-like rhythm
        level = abs(math.sin(t * 7)) * 0.6 + abs(math.sin(t * 11.3)) * 0.4
        draw_line(6)
        draw_pulse(8 + int(level * 24))
    blit(buf, 0, Y0, W, SH)
