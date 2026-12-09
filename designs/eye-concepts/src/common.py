import math
from PIL import Image, ImageDraw

SS = 3
W, H = 320, 240
CYAN = (50, 230, 255)
BLACK = (0, 0, 0)
def tint(f):  # dimmer tint of the same cyan
    return tuple(int(round(c * f)) for c in CYAN)
GLOW = tint(0.38)
MID = tint(0.65)

TAU = 2 * math.pi

class Canvas:
    def __init__(self):
        self.img = Image.new("RGB", (W * SS, H * SS), BLACK)
        self.d = ImageDraw.Draw(self.img)
    def P(self, pts):
        return [(x * SS, y * SS) for x, y in pts]
    def poly(self, pts, c=CYAN):
        self.d.polygon(self.P(pts), fill=c)
    def ellipse(self, cx, cy, rx, ry, c=CYAN):
        self.d.ellipse(self.P([(cx - rx, cy - ry), (cx + rx, cy + ry)]), fill=c)
    def circle(self, cx, cy, r, c=CYAN):
        self.ellipse(cx, cy, r, r, c)
    def ring(self, cx, cy, rx, ry, t, c=CYAN):
        self.ellipse(cx, cy, rx, ry, c)
        if rx - t > 0.5 and ry - t > 0.5:
            self.ellipse(cx, cy, rx - t, ry - t, BLACK)
    def rrect(self, x0, y0, x1, y1, r, c=CYAN):
        self.d.rounded_rectangle(self.P([(x0, y0), (x1, y1)]), radius=r * SS, fill=c)
    def stroke(self, pts, w, c=CYAN):
        self.d.line(self.P(pts), fill=c, width=int(round(w * SS)), joint="curve")
        for x, y in (pts[0], pts[-1]):
            self.circle(x, y, w / 2, c)
    def out(self, resample=Image.LANCZOS):
        return self.img.resize((W, H), resample)

def rot(pts, cx, cy, ang):
    s, c = math.sin(ang), math.cos(ang)
    return [(cx + (x - cx) * c - (y - cy) * s, cy + (x - cx) * s + (y - cy) * c) for x, y in pts]

def lerp(a, b, t):
    return a + (b - a) * t

def smooth(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)
