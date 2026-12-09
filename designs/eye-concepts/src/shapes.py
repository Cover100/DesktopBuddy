from common import *

MOODS = ["neutral", "happy", "sad", "surprised", "sleepy", "angry", "love"]

def arc_band(cv, cx, cy, rx, ry, a0, a1, t, c=CYAN, n=48):
    """thick elliptical arc band from angle a0 to a1 (radians, screen coords), with round caps"""
    outer, inner = [], []
    for i in range(n + 1):
        a = a0 + (a1 - a0) * i / n
        outer.append((cx + (rx + t / 2) * math.cos(a), cy + (ry + t / 2) * math.sin(a)))
        inner.append((cx + (rx - t / 2) * math.cos(a), cy + (ry - t / 2) * math.sin(a)))
    cv.poly(outer + inner[::-1], c)
    for a in (a0, a1):
        cv.circle(cx + rx * math.cos(a), cy + ry * math.sin(a), t / 2, c)

def star(cx, cy, R, r, rot0=-math.pi / 2, points=5, round_k=0.0):
    pts = []
    for i in range(points * 2):
        a = rot0 + i * math.pi / points
        rr = R if i % 2 == 0 else r
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    return pts

def heart(cx, cy, s):
    pts = []
    n = 80
    for i in range(n):
        t = i * TAU / n
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        pts.append((cx + x * s / 16, cy - y * s / 16))
    return pts

def rounded_poly(pts, r):
    return pts

def draw_shape(cv, mood, cx, cy, side, s=1.0, t=0.0, squish=1.0):
    nose = 1 if side == 0 else -1
    if mood == "neutral":
        cv.ellipse(cx, cy, 54 * s, 58 * s * squish)
    elif mood == "surprised":
        cv.ring(cx, cy, 50 * s, 56 * s * squish, 17 * s)
    elif mood == "happy":
        # ^ ^ : upper arc of an ellipse, thick, rounded caps
        arc_band(cv, cx, cy + 26 * s, 58 * s, 50 * s * squish, math.radians(205), math.radians(335), 24 * s)
    elif mood == "sad":
        # drooping arch: an upper arc whose outer end hangs lower (outer corner droops)
        tmp = Canvas()
        arc_band(tmp, cx, cy + 24 * s, 58 * s, 48 * s * squish, math.radians(205), math.radians(335), 24 * s)
        ang = math.radians(24) * (-nose)   # rotate so the outer end goes down
        r = tmp.img.rotate(-math.degrees(ang), center=(cx * SS, cy * SS), resample=Image.BICUBIC)
        cv.img.paste(r, (0, 0), r.convert("L").point(lambda v: 255 if v > 40 else 0))
    elif mood == "sleepy":
        cv.rrect(cx - 56 * s, cy + 6 * s - 9 * s * squish, cx + 56 * s, cy + 6 * s + 9 * s * squish, 9 * s * squish)
    elif mood == "angry":
        # thick slanted bar, low toward the nose, with rounded ends
        L = 58 * s
        xo, xi = cx - nose * L, cx + nose * L * 0.86
        yo, yi = cy - 32 * s, cy + 20 * s
        cv.stroke([(xo, yo), (xi, yi)], 26 * s * squish)
    elif mood == "love":
        cv.poly(heart(cx, cy + 4 * s, 60 * s))

def render(mood, t=0.0, gx=0.0, gy=0.0, s=1.0, squish=1.0, blink=1.0, bounce=0.0, blend=None):
    """blend=(moodB, alpha): cross-dissolve between two shapes (morph on a black background)"""
    cv = Canvas()
    for side, ex in enumerate((92, 228)):
        draw_shape(cv, mood, ex + gx, 120 + gy + bounce, side, s, t, squish * blink)
    if blend and blend[1] > 0:
        other = Canvas()
        for side, ex in enumerate((92, 228)):
            draw_shape(other, blend[0], ex + gx, 120 + gy + bounce, side, s, t, squish * blink)
        cv.img = Image.blend(cv.img, other.img, blend[1])
    return cv
