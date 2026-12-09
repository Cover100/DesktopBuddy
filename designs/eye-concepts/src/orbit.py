from common import *

MOODS = ["neutral", "happy", "sad", "surprised", "sleepy", "angry", "confused"]
# orbit angle in turns (0 = right, 0.25 = bottom, 0.5 = left, 0.75 = top)
CFG = {
 "neutral":   dict(rx=60, ry=60, t=9,  dot=14, orb=36, speed=0.22),
 "happy":     dict(rx=62, ry=58, t=9,  dot=14, orb=34, speed=0.35),
 "sad":       dict(rx=58, ry=58, t=9,  dot=13, orb=34, speed=0.10),
 "surprised": dict(rx=68, ry=68, t=8,  dot=11, orb=42, speed=0.30),
 "sleepy":    dict(rx=64, ry=40, t=9,  dot=13, orb=22, speed=0.06),
 "angry":     dict(rx=60, ry=58, t=10, dot=14, orb=34, speed=0.30),
 "confused":  dict(rx=60, ry=60, t=9,  dot=14, orb=34, speed=0.25),
}

def ring_shape(cv, cx, cy, rx, ry, t, c, lid=None):
    cv.ring(cx, cy, rx, ry, t, c)

def draw_orbit(cv, mood, cx, cy, side, t, ang, gx=0.0, gy=0.0, open_=1.0, pulse=1.0):
    c = CFG[mood]
    nose = 1 if side == 0 else -1
    rx, ry = c["rx"] * pulse, c["ry"] * pulse * open_
    cv.ring(cx, cy, rx, ry, c["t"], CYAN)
    # moon position on its orbit (an ellipse inside the ring)
    a = ang * TAU
    ox = c["orb"] * math.cos(a) * (rx / c["rx"])
    oy = c["orb"] * math.sin(a) * (ry / c["ry"])
    if mood == "sad":   # moon sits low, swaying a little
        ox = c["orb"] * 0.55 * math.sin(t * TAU * 0.25 + side)
        oy = c["orb"] * 0.85 * (ry / c["ry"])
    if mood == "confused":
        # wobble: radial jitter + sideways figure-8
        wob = 7 * math.sin(t * TAU * 1.6 + side * 2.0)
        ox += wob * math.cos(a + 1.57)
        oy += 5 * math.sin(t * TAU * 2.3 + side)
    if mood == "surprised":   # moon pulled to the centre
        ox *= 0.25; oy *= 0.25
    mx, my = cx + ox + gx * 0.4, cy + oy + gy * 0.4
    dr = c["dot"]
    if open_ < 0.999:
        dr *= max(open_, 0.5)
    # soft glow halo (dim tint), then moon
    cv.circle(mx, my, dr + 7, GLOW)
    cv.circle(mx, my, dr, CYAN)
    if mood == "angry":   # slanted brow above the ring, low toward the nose
        xo, xi = cx - nose * (rx * 0.95), cx + nose * (rx * 0.55)
        yo, yi = cy - ry - 14, cy - ry + 4
        cv.stroke([(xo, yo), (xi, yi)], 11)
    if mood == "happy":   # little blush dash under each ring
        cv.rrect(cx - 20, cy + ry + 11, cx + 20, cy + ry + 20, 4.5, MID)

def render(mood, t=0.0, ang=None, gx=0.0, gy=0.0, open_=1.0, pulse=1.0, ang2=None):
    pass
    cv = Canvas()
    c = CFG[mood]
    if ang is None:
        ang = t * c["speed"]
    for side, ex in enumerate((92, 228)):
        a = ang if (side == 0 or ang2 is None) else ang2
        if mood == "confused" and side == 1 and ang2 is None:
            a = ang + 0.5
        draw_orbit(cv, mood, ex, 120, side, t, a, gx, gy, open_, pulse)
    return cv
