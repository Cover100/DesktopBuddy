# Desktop Buddy - eyes react to your voice (not your fan), then the buddy talks back
# Needs on the Pico: eyes_demo.py and hello_soft.wav (or hello.wav)
# Same wiring as before (amp, mic and LCD all connected)
import time, micropython
from array import array
from machine import I2S, Pin
from eyes_demo import init, clear, draw_eye, blit, buf, EYES_X, EYES_Y, EW, EH, rnd

WAV = "hello_soft.wav"
QUIET_MS = 1200    # silence after you stop before the buddy replies
SLEEP_MS = 20000   # gets sleepy after this long with no voice
K = 2.0            # how far above the background counts as "loud"
RHYTHM = 2.5       # how much the level must rise and fall to count as speech
MIN_LOUD = 4       # loud chunks needed in the window
WIN = 16           # chunks in the rhythm window
N = 256            # samples per mic chunk - keep at 256

mic_buf = bytearray(N * 4)
st = array('i', [0, 0])

@micropython.viper
def hp_level(b: ptr32, n: int, s: ptr32) -> int:
    xp = s[0]
    yp = s[1]
    total = 0
    for i in range(n):
        x = b[i] >> 16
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
    return total >> 8

def mic_on():
    m = I2S(1, sck=Pin(2), ws=Pin(3), sd=Pin(4), mode=I2S.RX,
            bits=32, format=I2S.MONO, rate=8000, ibuf=8000)
    m.readinto(bytearray(4000))
    st[0] = 0
    st[1] = 0
    return m

def read_level(m):
    m.readinto(mic_buf)
    return hp_level(mic_buf, N, st)

def show(px, py, openness, mood, dy=0):
    for i, ex in enumerate(EYES_X):
        draw_eye(px, py, openness, mood, i == 1)
        blit(buf, ex - EW // 2, EYES_Y - EH // 2 + dy, EW, EH)

def speak():
    try:
        f = open(WAV, "rb")
    except OSError:
        f = open("hello.wav", "rb")
    f.read(12)
    while True:
        cid = f.read(4)
        size = int.from_bytes(f.read(4), "little")
        if cid == b"data":
            break
        f.read(size)
    spk = I2S(0, sck=Pin(10), ws=Pin(11), sd=Pin(12), mode=I2S.TX,
              bits=16, format=I2S.MONO, rate=16000, ibuf=16000)
    chunk = bytearray(2048)
    mv = memoryview(chunk)
    t0 = time.ticks_ms()
    while True:
        n = f.readinto(chunk)
        if not n:
            break
        spk.write(mv[:n])
        t = time.ticks_diff(time.ticks_ms(), t0)
        show(0, 0, 1.0, "happy", 4 if (t // 140) % 2 else -2)
    f.close()
    time.sleep_ms(300)
    spk.deinit()
    show(0, 0, 1.0, "neutral")

def main():
    init()
    clear()
    mic = mic_on()
    print("Learning the background - stay quiet for 2 s (fan on is fine)...")
    show(0, 0, 0.0, "neutral")
    cal = sorted(read_level(mic) for _ in range(60))
    floor = max(1, cal[30])
    print("Background:", floor, "- talk to it! Ctrl+C to stop")

    hist = [floor] * WIN
    state = "idle"
    now = time.ticks_ms()
    last_voice = look_t = print_t = now
    blink_at = time.ticks_add(now, rnd(1500, 4000))
    px = py = 0.0
    tx = ty = 0
    while True:
        now = time.ticks_ms()
        lv = read_level(mic)
        hist.pop(0)
        hist.append(lv)
        loud = 0
        for h in hist:
            if h > floor * K:
                loud += 1
        lo = min(hist)
        rhythm = max(hist) / (lo if lo > 0 else 1)
        voice = loud >= MIN_LOUD and rhythm > RHYTHM
        if voice:
            last_voice = now
            state = "listening"
        elif state != "listening":
            floor += (lv - floor) * (0.1 if lv < floor else 0.005)
            if floor < 1:
                floor = 1
        quiet = time.ticks_diff(now, last_voice)

        if time.ticks_diff(now, print_t) > 500:
            print("level {:6d}  background {:6d}  rhythm {:5.1f}  {}".format(
                lv, int(floor), rhythm, state))
            print_t = now

        if state == "listening" and quiet > QUIET_MS:
            mic.deinit()                 # stop listening so it doesn't hear itself
            speak()
            mic = mic_on()
            hist = [int(floor)] * WIN
            state = "idle"
            last_voice = time.ticks_ms()
            continue
        if state == "idle" and quiet > SLEEP_MS:
            state = "sleepy"
        if state == "sleepy" and voice:
            state = "listening"

        mood = {"idle": "neutral", "listening": "surprised", "sleepy": "sleepy"}[state]
        if state == "listening":
            tx, ty = 0, 0
        elif time.ticks_diff(now, look_t) > rnd(900, 2200):
            tx, ty = rnd(-16, 16), rnd(-12, 12)
            look_t = now
        px += (tx - px) * 0.35
        py += (ty - py) * 0.35

        openness = 1.0
        d = time.ticks_diff(now, blink_at)
        if d >= 0:
            if d < 180:
                openness = abs(d - 90) / 90
            else:
                blink_at = time.ticks_add(now, rnd(2000, 5000))
        show(int(px), int(py), openness, mood)

main()
