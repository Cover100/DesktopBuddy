from common import *

MOODS = ["neutral", "happy", "sad", "surprised", "sleepy", "angry", "curious"]

def pill_poly(cx, cy, hw, hh, n=2.0, N=120):
    pts = []
    e = 2.0 / n
    for i in range(N):
        a = i * TAU / N
        ca, sa = math.cos(a), math.sin(a)
        pts.append((cx + math.copysign(abs(ca) ** e, ca) * hw, cy + math.copysign(abs(sa) ** e, sa) * hh))
    return pts

CFG = {
 "neutral":   dict(hw=118, hh=62, n=2.6),
 "happy":     dict(hw=124, hh=60, n=2.6),
 "sad":       dict(hw=112, hh=52, n=2.6),
 "surprised": dict(hw=78,  hh=84, n=2.0),
 "sleepy":    dict(hw=120, hh=24, n=3.2),
 "angry":     dict(hw=116, hh=58, n=2.8),
 "curious":   dict(hw=112, hh=64, n=2.4),
}

def render(mood, t=0.0, gx=0.0, gy=0.0, sx=1.0, sy=1.0, tilt=None, pulse=1.0, blink=1.0, look=0.0, bend=None):
    c = CFG[mood]
    cv = Canvas()
    hw = c["hw"] * sx * pulse
    hh = c["hh"] * sy * pulse * blink
    cx, cy = 160 + gx, 120 + gy
    if bend is None:
        bend = {"sad": 0, "happy": -6}.get(mood, 0) * blink
    if blink < 1:
        cy += c["hh"] * (1 - blink) * 0.5
    pts = pill_poly(cx, cy, hw, hh, c["n"])
    tl = tilt
    if mood == "curious" and tl is None:
        tl = -0.20
    if mood == "sad" and tl is None:
        tl = 0.0
    if tl:
        pts = rot(pts, cx, cy, tl)
    if bend:
        pts = [(x, y + bend * ((x - cx) / max(hw, 1)) ** 2) for x, y in pts]
    if mood == "sad":
        # left end sags lower, right end lifts: a drooping, heavy look; plus a fat drip hanging from the low end
        pts = [(x, y + 26 * blink * (-(x - cx) / max(hw, 1)) + 8 * blink * ((x - cx) / max(hw, 1)) ** 2) for x, y in pts]
    cv.poly(pts, CYAN)
    if mood == "sad" and blink > 0.25:
        dxs = cx - hw * 0.70
        # bottom edge at dxs
        u = (dxs - cx) / hw
        by = cy + 26 * blink * (-u) + 8 * blink * u * u
        ey = by + hh * 0.62
        cv.poly([(dxs - 13, ey - 20), (dxs + 13, ey - 20), (dxs + 12, ey + 20), (dxs - 12, ey + 20)], CYAN)
        cv.ellipse(dxs, ey + 20, 13, 15, CYAN)

    if mood == "happy" and blink > 0.3:
        # bottom pushed up into a wide smile: black ellipse overlapping the lower part
        cv.ellipse(cx, cy + hh + 44, hw * 1.15, 62, BLACK)
    if mood == "angry" and blink > 0.3:
        # a sharp V notch cut from the top centre -> furrowed
        top = cy - hh
        cv.poly([(cx - hw - 20, top - 10), (cx, top + hh * 0.62), (cx + hw + 20, top - 10),
                 (cx + hw + 20, top - 80), (cx - hw - 20, top - 80)], BLACK)
    if mood == "sleepy":
        pass
    # inner "glint" - a small dim? no: use nothing, keep solid. But a glance needs a cue:
    return cv
