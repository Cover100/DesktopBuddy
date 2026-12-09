from common import *

MOODS = ["neutral", "happy", "sad", "surprised", "sleepy", "angry", "curious"]
# w,h half-sizes; n superellipse exponent; pear = heavier bottom; lean = shear by glance
BASE = dict(w=54, h=60, n=2.3, pear=0.07, lean=0.0, tilt=0.0, wob=0.03,
            cheek=0.0, droptip=0.0, dropdx=0.0, toplid=0.0, dy=0.0, scale2=1.0, dx2=0.0)
M = {
 "neutral":   {},
 "happy":     dict(w=58, h=58, cheek=0.48),
 "sad":       dict(w=48, h=58, droptip=1.0, tilt=0.06, dy=-2),
 "surprised": dict(w=45, h=70, n=2.1, wob=0.015),
 "sleepy":    dict(w=62, h=25, n=2.6, wob=0.015, dy=18),
 "angry":     dict(w=54, h=54, toplid=1.0),
 "curious":   dict(asym=1.0),
}

def params(mood):
    p = dict(BASE); p.update(M[mood]); return p

def outline(cx, cy, w, h, p, t, side, droptip=0.0):
    ph = t * TAU * 0.6 + side * 2.1
    pts = []
    N = 96
    e = 2.0 / p["n"]
    for i in range(N):
        a = i * TAU / N
        ca, sa = math.cos(a), math.sin(a)
        x = math.copysign(abs(ca) ** e, ca) * w
        y = math.copysign(abs(sa) ** e, sa) * h
        wob = 1 + p["wob"] * math.sin(3 * a + ph) + 0.45 * p["wob"] * math.sin(5 * a - 1.3 * ph)
        x *= wob; y *= wob
        if sa > 0:
            x *= 1 + p["pear"] * sa
        # teardrop: pinch the lower part toward a rounded tip slightly off-centre
        if droptip > 0 and sa > 0:
            x = x * (1 - 0.30 * droptip * sa ** 3) + droptip * p["dropdx"] * 22 * sa ** 2
            y += droptip * 10 * sa ** 3
        x += p["lean"] * (-y)
        pts.append((cx + x, cy + y))
    return pts

def draw_blob(cv, cx, cy, p, t, side, blink=1.0):
    w = p["w"]
    h = p["h"] * blink
    pts = outline(cx, cy, w, h, p, t, side, p["droptip"])
    tilt = p["tilt"] * blink
    if side == 1:
        tilt = -tilt
    pts = rot(pts, cx, cy, tilt)
    cv.poly(pts, CYAN)
    nose = 1 if side == 0 else -1          # +x is toward the nose for the left blob
    if p["cheek"] > 0 and blink > 0.3:      # happy: soft upward smile at the bottom
        c = p["cheek"]
        cv.ellipse(cx, cy + h * (1.0 + 0.95 - c * 1.2), w * 1.15, h * 0.72, BLACK)
    if p["toplid"] > 0 and blink > 0.3:    # angry: slanted lid, low toward the nose
        k = p["toplid"]
        top = cy - h
        big = 220
        xo, xi = cx - nose * big, cx + nose * big
        yo = top + h * (0.42 * k)      # == 0.42/k at k=1; this form stays sane while blending
        yi = top + h * (1.18 * k)
        cv.poly([(xo, yo), (xi, yi), (xi, top - 120), (xo, top - 120)], BLACK)
    if p["droptip"] > 0 and blink > 0.4:    # a rounded drip swelling from the bottom, slightly off-centre
        d = p["droptip"]
        dxs = cx + (6 if side == 0 else -6)
        top_y = cy + h * 0.55
        ln = 40 * d
        cv.poly([(dxs - 15 * d, top_y), (dxs + 15 * d, top_y), (dxs + 12 * d, top_y + ln), (dxs - 12 * d, top_y + ln)], CYAN)
        cv.ellipse(dxs, top_y + ln, 13 * d, 15 * d, CYAN)

def render(mood, t=0.0, gx=0.0, gy=0.0, sx=1.0, sy=1.0, bounce=(0.0, 0.0), blink=(1.0, 1.0), extra=None):
    p = params(mood)
    if extra: p.update(extra)
    cv = Canvas()
    for side, ex in enumerate((90, 230)):
        q = dict(p)
        q["w"] = p["w"] * sx
        q["h"] = p["h"] * sy
        q["lean"] = p["lean"] + gx * 0.010
        a = p.get("asym", 0.0)
        if a:
            # left blob tall & leaning in, right blob shorter, rounder, sitting lower
            if side == 0:
                q["h"] *= 1 + 0.08 * a; q["tilt"] = -0.20 * a
            else:
                q["h"] *= 1 - 0.20 * a; q["w"] *= 1 + 0.06 * a; q["tilt"] = 0.10 * a
        cx = ex + gx
        cy = 120 + gy + p["dy"] + bounce[side]
        if a and side == 1:
            cy += 12 * a
        if blink[side] < 1.0:
            # squash down toward the bottom when blinking (jelly settles)
            cy += q["h"] * (1 - blink[side]) * 0.55
        draw_blob(cv, cx, cy, q, t, side, blink[side])
    return cv
