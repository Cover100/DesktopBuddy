# Desktop Buddy - expressive eyes demo
# Waveshare 2" LCD (ST7789V) on Pico W, same wiring as face_demo.py:
# VCC-3V3  GND-GND  DIN-GP15  CLK-GP14  CS-GP13  DC-GP9  RST-GP8  BL-GP7
import time, math
from array import array
from machine import Pin, SPI
import framebuf
from random import getrandbits

W, H = 320, 240
EW, EH = 140, 140                  # size of one eye's drawing area
EYES_X = (90, 230)                 # eye centres on screen
EYES_Y = 120
R = 60                             # eye radius
P = 38                             # pupil radius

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
    cmd(0x01); time.sleep_ms(150)
    cmd(0x11); time.sleep_ms(120)
    cmd(0x3A, b'\x55')
    cmd(0x36, b'\x70')
    cmd(0x21)
    cmd(0x13)
    cmd(0x29); time.sleep_ms(50)
    bl(1)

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
    return ((c & 0xFF) << 8) | (c >> 8)

BLACK = 0
EYE = colour(50, 230, 255)        # eye colour - change this to try others
WHITE = colour(255, 255, 255)

buf = bytearray(EW * EH * 2)
fb = framebuf.FrameBuffer(buf, EW, EH, framebuf.RGB565)
CX, CY = EW // 2, EH // 2

def rnd(a, b):
    return a + getrandbits(16) % (b - a + 1)

def draw_eye(px, py, openness, mood, right):
    """px, py: pupil offset. openness: 0 closed .. 1 open. right: mirror lids."""
    fb.fill(BLACK)
    pr = P - 10 if mood == "surprised" else P
    er = R + 4 if mood == "surprised" else R
    ry = int(er * openness)
    if ry < 4:                                   # closed: a soft line
        fb.fill_rect(CX - er, CY - 2, er * 2, 4, EYE)
        return
    k = ry / er
    fb.ellipse(CX, CY, er, ry, EYE, True)                          # solid eye
    fb.ellipse(CX + px, CY + int(py * k), pr, max(1, int(pr * k)), BLACK, True)
    hx, hy = CX + px - pr // 3, CY + int((py - pr // 3) * k)
    fb.ellipse(hx, hy, pr // 3, max(1, int(pr // 3 * k)), WHITE, True)
    fb.ellipse(CX + px + pr // 4, CY + int((py + pr // 6) * k),
               pr // 9, max(1, int(pr // 9 * k)), WHITE, True)

    # eyelids for moods (drawn in black over the eye)
    top = CY - ry
    inner = EW if not right else 0              # side nearest the nose
    outer = 0 if not right else EW
    if mood == "happy":       # cheeks push up: smiling arc
        fb.ellipse(CX, CY + ry + 18, er + 14, int(ry * 0.95), BLACK, True)
    elif mood == "sleepy":    # heavy top lids
        fb.fill_rect(0, 0, EW, top + int(ry * 0.9), BLACK)
    elif mood == "angry":     # lids slope down toward the nose
        fb.poly(0, 0, array('h', [outer, 0, inner, 0, inner, top + int(ry * 1.0),
                                  outer, top + int(ry * 0.15)]), BLACK, True)
    elif mood == "sad":       # lids slope down toward the outside
        fb.poly(0, 0, array('h', [outer, 0, inner, 0, inner, top + int(ry * 0.15),
                                  outer, top + int(ry * 1.0)]), BLACK, True)

def show(px, py, openness, mood):
    for i, ex in enumerate(EYES_X):
        draw_eye(px, py, openness, mood, i == 1)
        blit(buf, ex - EW // 2, EYES_Y - EH // 2, EW, EH)

MOODS = ("neutral", "happy", "surprised", "sleepy", "angry", "sad")

def main():
    init()
    clear()
    print("Eyes demo running - Ctrl+C to stop")
    mood_i, mood_t = 0, time.ticks_ms()
    print("Mood:", MOODS[0])
    px = py = 0.0
    tx = ty = 0
    look_t = time.ticks_ms()
    blink_at = time.ticks_add(time.ticks_ms(), rnd(1500, 4000))
    while True:
        now = time.ticks_ms()
        if time.ticks_diff(now, mood_t) > 4000:          # next mood every 4 s
            mood_i = (mood_i + 1) % len(MOODS)
            mood_t = now
            print("Mood:", MOODS[mood_i])
        if time.ticks_diff(now, look_t) > rnd(900, 2200):  # glance somewhere new
            tx, ty = rnd(-16, 16), rnd(-12, 12)
            look_t = now
        px += (tx - px) * 0.35                           # smooth eye movement
        py += (ty - py) * 0.35
        openness = 1.0
        d = time.ticks_diff(now, blink_at)
        if d >= 0:                                       # blink: ~180 ms
            if d < 180:
                openness = abs(d - 90) / 90
            else:
                blink_at = time.ticks_add(now, rnd(2000, 5000))
        show(int(px), int(py), openness, MOODS[mood_i])

if __name__ == "__main__":
    main()
