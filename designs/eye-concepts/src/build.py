import sys, os
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from common import *
from anim import *
import jelly, shapes, orbit, oneeye, pixel
from sheet import mood_sheet, frame_border
from PIL import ImageFont, ImageDraw

OUT = os.path.normpath(os.path.join(HERE, ".."))   # PNGs/GIFs land in designs/eye-concepts/
os.makedirs(OUT, exist_ok=True)

def P(mood, **kw):
    p = jelly.params(mood); p.update(kw); return p

def lerp_params(a, b, u):
    out = {}
    for k in set(a) | set(b):
        va, vb = a.get(k, jelly.BASE.get(k, 0.0)), b.get(k, jelly.BASE.get(k, 0.0))
        out[k] = lerp(va, vb, u)
    return out

def glance(t, period=2.3, amp=12, phase=0.0):
    # ease-ish back and forth with holds: use a smooth triangle via sin^3
    s = math.sin(TAU * t / period + phase)
    return amp * math.copysign(abs(s) ** 0.6, s)

# ---------------- 1. jelly ----------------
J_TL = Timeline([("neutral", 2.4), ("happy", 1.8), ("curious", 1.6)], blink_len=0.26, idle_blinks=[1.2])
def jelly_frame(t):
    mood, op, tr = J_TL.at(t)
    if tr:
        before, after, u = tr
        extra = lerp_params(P(before), P(after), smooth(u))
        mood_draw = before   # geometry comes from extra
    else:
        extra = None
        mood_draw = mood
    gx = glance(t, 2.6, 13)
    gy = 2 * math.sin(TAU * t / 3.1)
    # breathing
    br = math.sin(TAU * t / 1.9)
    sx = 1 + 0.025 * br
    sy = 1 - 0.025 * br
    bounce = [0.0, 0.0]
    if mood == "happy":
        # bounce: two-beat hop, alternating squash & stretch
        b = abs(math.sin(TAU * t / 0.6))
        bounce = [-14 * b, -14 * abs(math.sin(TAU * t / 0.6 + 0.35))]
        sy *= 1 + 0.10 * b
        sx *= 1 - 0.06 * b
    if mood == "curious":
        gx *= 0.4
    # blink: jelly squashes; slight overshoot on reopen
    bl = (op, op)
    return jelly.render(mood_draw, t=t, gx=gx, gy=gy, sx=sx, sy=sy, bounce=tuple(bounce), blink=bl, extra=extra).out()

# ---------------- 2. shape-shifters ----------------
S_TL = Timeline([("neutral", 2.0), ("happy", 1.6), ("love", 1.8)], blink_len=0.4, idle_blinks=[1.0])
def shapes_frame(t):
    mood, op, tr = S_TL.at(t)
    gx = glance(t, 2.8, 10)
    gy = 2 * math.sin(TAU * t / 3.3)
    bounce = 0.0
    s = 1.0
    if mood == "love":
        pulse = (math.sin(TAU * t / 0.7) + 1) / 2
        s = 1 + 0.07 * pulse ** 2
    if mood == "happy":
        bounce = -5 * abs(math.sin(TAU * t / 0.8))
    if tr:
        before, after, u = tr
        # morph: squash flat into a line, swap shape at the middle, spring back open
        m = after if u >= 0.5 else before
        sq = max(op, 0.06)
        wide = 1 + 0.12 * (1 - sq)
        return shapes.render(m, t=t, gx=gx, gy=gy, s=s * wide, squish=sq, bounce=bounce).out()
    return shapes.render(mood, t=t, gx=gx, gy=gy, s=s, squish=op, bounce=bounce).out()

# ---------------- 3. orbit ----------------
O_TL = Timeline([("neutral", 2.2), ("happy", 1.5), ("confused", 1.8)], blink_len=0.26, idle_blinks=[1.1])
O_SPEED = {"neutral": 0.22, "happy": 0.45, "confused": 0.25, "sad": 0.1, "sleepy": 0.06, "surprised": 0.3, "angry": 0.3}
def orbit_angle(t):
    # integrate speed across the timeline so the moon never jumps
    n = 200
    dt = t / n
    acc = 0.0
    for i in range(n):
        tt = (i + 0.5) * dt
        m, _, _ = O_TL.at(tt)
        acc += O_SPEED[m] * dt
    return acc
def orbit_frame(t):
    mood, op, tr = O_TL.at(t)
    ang = orbit_angle(t) + 0.80
    pulse = 1.0
    if mood == "happy":
        pulse = 1 + 0.03 * math.sin(TAU * t / 0.5)
    if tr:
        before, after, u = tr
        # ring squashes shut like a blink, swap mood at the middle
        m = after if u >= 0.5 else before
        return orbit.render(m, t=t, ang=ang, open_=max(op, 0.08)).out()
    return orbit.render(mood, t=t, ang=ang, open_=max(op, 0.08), pulse=pulse).out()

# ---------------- 4. one big eye ----------------
E_TL = Timeline([("neutral", 2.2), ("happy", 1.6), ("curious", 1.7)], blink_len=0.26, idle_blinks=[1.1])
def oneeye_frame(t):
    mood, op, tr = E_TL.at(t)
    gx = glance(t, 2.7, 16)
    sx = 1 + 0.02 * math.sin(TAU * t / 2.0)
    sy = 1 - 0.03 * math.sin(TAU * t / 2.0)
    tilt = None
    if mood == "curious":
        tilt = -0.20 + 0.05 * math.sin(TAU * t / 1.3)   # inquisitive wobble tilt
    if mood == "happy":
        b = abs(math.sin(TAU * t / 0.6))
        sy *= 1 - 0.10 * b
        sx *= 1 + 0.05 * b
    return oneeye.render(mood, t=t, gx=gx, sx=sx, sy=sy, tilt=tilt, blink=op).out()

# ---------------- 5. pixel spirit ----------------
X_TL = Timeline([("neutral", 2.2), ("happy", 1.6), ("sparkle", 1.8)], blink_len=0.2, idle_blinks=[1.1])
def pixel_frame(t):
    mood, op, tr = X_TL.at(t)
    step = int(t * 2.0) % 4
    gx = [0, 1, 0, -1][step]
    blink = op < 0.5
    gy = 0
    if mood == "happy":
        gy = -1 if int(t * 4) % 2 == 0 else 0
    sp = 1.0 if mood == "sparkle" else 0.0
    return pixel.render(mood, t=t, gx=gx, gy=gy, blink=(blink, blink), sparkle=sp)

CONCEPTS = [
 ("1-jelly-blobs", "Jelly blobs", jelly, jelly_frame),
 ("2-shape-shifters", "Shape-shifters", shapes, shapes_frame),
 ("3-orbit-eyes", "Orbit eyes", orbit, orbit_frame),
 ("4-one-big-eye", "One big eye", oneeye, oneeye_frame),
 ("5-pixel-spirit", "Pixel spirit", pixel, pixel_frame),
]

DUR = 5.4
def build_gifs():
    n = int(round(DUR * FPS))
    for slug, name, mod, fn in CONCEPTS:
        frames = [fn(i / FPS) for i in range(n)]
        save_gif(frames, f"{OUT}/{slug}.gif")
        print(slug, os.path.getsize(f"{OUT}/{slug}.gif") // 1024, "KB")

if __name__ == "__main__":
    build_gifs()

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
ORBIT_ANG = dict(neutral=0.80, happy=0.75, sad=0, surprised=0, sleepy=0.0, angry=0.55, confused=0.62)

def static_frame(slug, mod, mood):
    if slug == "3-orbit-eyes":
        return mod.render(mood, t=0.4, ang=ORBIT_ANG[mood]).out()
    if slug == "5-pixel-spirit":
        return mod.render(mood, t=0.3, sparkle=1.0 if mood == "sparkle" else 0)
    return mod.render(mood, t=0.3).out()

def build_sheets():
    for slug, name, mod, fn in CONCEPTS:
        fr = {m: static_frame(slug, mod, m) for m in mod.MOODS}
        mood_sheet(fr, mod.MOODS).save(f"{OUT}/{slug}-moods.png")

def build_overview():
    pad = 16; lab_top = 40; lab = 26
    tw, th = 320, 240
    cols = len(CONCEPTS)
    Wd = cols * tw + (cols + 1) * pad
    Hd = lab_top + 2 * (th + lab) + 3 * pad
    sheet = Image.new("RGB", (Wd, Hd), (18, 19, 22))
    d = ImageDraw.Draw(sheet)
    ft = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 22)
    fs = ImageFont.truetype(FONT, 15)
    for c, (slug, name, mod, fn) in enumerate(CONCEPTS):
        cx = pad + c * (tw + pad)
        bb = d.textbbox((0, 0), name, font=ft)
        d.text((cx + tw / 2 - (bb[2] - bb[0]) / 2, pad + 4), name, font=ft, fill=(225, 228, 232))
        for r, m in enumerate(("neutral", "happy")):
            cy = lab_top + pad + r * (th + lab + pad)
            sheet.paste(frame_border(static_frame(slug, mod, m).copy()), (cx, cy))
            bb = d.textbbox((0, 0), m, font=fs)
            d.text((cx + tw / 2 - (bb[2] - bb[0]) / 2, cy + th + 5), m, font=fs, fill=(140, 146, 154))
    sheet.save(f"{OUT}/overview.png")

if __name__ == "__main__":
    build_sheets()
    build_overview()
