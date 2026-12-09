# Voice detector test - tells your voice apart from a steady fan
# Only needs the INMP441 mic: SCK-GP2  WS-GP3  SD-GP4  L/R-GND  VDD-3V3
import time, micropython
from array import array
from machine import I2S, Pin

RATE = 8000
N = 256            # samples per chunk (32 ms) - keep at 256
K = 2.0            # how far above the background counts as "loud"
RHYTHM = 2.5       # how much the level must rise and fall (syllables) to count as speech
MIN_LOUD = 4       # loud chunks needed in the last half second
WIN = 16           # chunks in the rhythm window (about 0.5 s)

mic = I2S(1, sck=Pin(2), ws=Pin(3), sd=Pin(4), mode=I2S.RX,
          bits=32, format=I2S.MONO, rate=RATE, ibuf=8000)
buf = bytearray(N * 4)
st = array('i', [0, 0])    # filter memory: previous input, previous output

@micropython.viper
def hp_level(b: ptr32, n: int, s: ptr32) -> int:
    # High-pass filter at ~300 Hz (removes fan hum), then average loudness
    xp = s[0]
    yp = s[1]
    total = 0
    for i in range(n):
        x = b[i] >> 16                 # 32-bit mic sample -> 16-bit
        if x > 32767:
            x -= 65536
        y = (207 * (yp + x - xp)) >> 8
        xp = x
        yp = y
        if y < 0:
            total -= y
        else:
            total += y
    s[0] = xp
    s[1] = yp
    return total >> 8                  # divide by 256 samples

def read_level():
    mic.readinto(buf)
    return hp_level(buf, N, st)

mic.readinto(bytearray(4000))          # skip start-up noise
print("Stay quiet for 2 s (fan on is fine) - learning the background...")
cal = sorted(read_level() for _ in range(60))
floor = max(1, cal[30])
print("Background:", floor)
print("Now talk, then try clapping. Ctrl+C to stop.\n")

hist = [floor] * WIN
voice_until = time.ticks_ms()
count = 0
while True:
    lv = read_level()
    hist.pop(0)
    hist.append(lv)
    loud = 0
    for h in hist:
        if h > floor * K:
            loud += 1
    lo = min(hist)
    rhythm = max(hist) / (lo if lo > 0 else 1)
    now = time.ticks_ms()
    if loud >= MIN_LOUD and rhythm > RHYTHM:
        voice_until = time.ticks_add(now, 600)    # hold "voice" for 0.6 s
    voice = time.ticks_diff(voice_until, now) > 0

    if not voice:      # keep learning the background: drops fast, rises slowly
        floor += (lv - floor) * (0.1 if lv < floor else 0.005)
        if floor < 1:
            floor = 1

    count += 1
    if count % 4 == 0:     # print about 8 times a second
        print("level {:6d}  background {:6d}  rhythm {:5.1f}  loud {:2d}/16   {}".format(
            lv, int(floor), rhythm, loud, "VOICE <<<" if voice else "-"))
