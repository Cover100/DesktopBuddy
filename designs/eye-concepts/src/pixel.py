from common import *

MOODS = ["neutral", "happy", "sad", "surprised", "sleepy", "angry", "sparkle"]
CELL = 10   # pixel block size on the 320x240 screen -> 32 x 24 grid

# sprites: rows of strings. # = cyan, + = mid tint, . = dim tint, ' ' = black
SPR = {
"neutral": [
"  ######  ",
" ######## ",
"##########",
"##########",
"##########",
"##########",
"##########",
" ######## ",
"  ######  ",
],
"happy": [
"   ####   ",
"  ######  ",
" ###  ### ",
"###    ###",
"##      ##",
],
"sad_l": [   # drooping arch, outer (left) end hangs low
"      ####",
"    ######",
"  #####  #",
"####      ",
"##        ",
],
"surprised": [
"   ####   ",
"  #    #  ",
" #      # ",
"#        #",
"#        #",
"#        #",
" #      # ",
"  #    #  ",
"   ####   ",
],
"sleepy": [
"##########",
"##########",
],
"angry_l": [
"##        ",
"####      ",
"######    ",
"########  ",
"##########",
" #########",
"  ########",
"   ###### ",
"    ####  ",
],
"sparkle": [
"  ######  ",
" ######## ",
"##########",
"##########",
"##########",
"##########",
"##########",
" ######## ",
"  ######  ",
],
}
# sparkle: a 4-point twinkle
TWINKLE_BIG = [
"   .   ",
"   +   ",
"  +#+  ",
".+#+#.",
"  +#+  ",
"   +   ",
"   .   ",
]
TWINKLE_SMALL = [
"  .  ",
" +#+ ",
"  .  ",
]
DOT = ["#"]
DIMDOT = ["."]

def mirror(rows):
    return [r[::-1] for r in rows]

COL = {"#": CYAN, "+": MID, ".": GLOW}

class Pix:
    def __init__(self):
        self.g = {}
    def put(self, x, y, ch):
        if ch != " " and 0 <= x < 32 and 0 <= y < 24:
            self.g[(x, y)] = ch
    def sprite(self, rows, x, y):
        for j, r in enumerate(rows):
            for i, ch in enumerate(r):
                self.put(x + i, y + j, ch)
    def render(self):
        img = Image.new("RGB", (W, H), BLACK)
        d = ImageDraw.Draw(img)
        for (x, y), ch in self.g.items():
            d.rectangle([x * CELL, y * CELL, x * CELL + CELL - 1, y * CELL + CELL - 1], fill=COL[ch])
        return img

def sprite_for(mood, side):
    if mood == "angry":
        return SPR["angry_l"] if side == 0 else mirror(SPR["angry_l"])
    if mood == "sad":
        return SPR["sad_l"] if side == 0 else mirror(SPR["sad_l"])
    return SPR[mood]

def centre_sprite(p, rows, cx, cy, dx=0, dy=0):
    w = max(len(r) for r in rows); h = len(rows)
    p.sprite(rows, int(round(cx - w / 2 + dx)), int(round(cy - h / 2 + dy)))

# ambient dust motes (grid coords) and their twinkle phase
MOTES = [(3, 4, 0.0), (28, 3, 1.7), (16, 2, 3.1), (2, 19, 4.2), (29, 20, 2.3), (15, 21, 5.0)]

def render(mood, t=0.0, gx=0, gy=0, blink=(False, False), sparkle=0.0, mote_boost=1.0):
    p = Pix()
    for side, ex in enumerate((9.5, 22.5)):
        rows = sprite_for(mood, side)
        if blink[side]:
            rows = SPR["sleepy"]
        dy = 0
        if mood == "sleepy":
            dy = 2
        centre_sprite(p, rows, ex, 12, gx, gy + dy)
    # floating dust motes drifting slowly up
    for i, (mx, my, ph) in enumerate(MOTES):
        yy = my - (t * 0.6 + ph) % 3
        tw = (math.sin(t * 2.2 + ph) + 1) / 2
        ch = "+" if tw > 0.55 * mote_boost else "."
        p.put(int(mx), int(round(yy)), ch)
    if mood == "sparkle" or sparkle > 0:
        # big twinkles near the eyes
        s = sparkle if sparkle > 0 else 1.0
        for (tx, ty, ph) in ((2, 7, 0), (29, 8, 2.0), (16, 20, 4.0), (16, 3, 1.0)):
            v = (math.sin(t * 3.0 + ph) + 1) / 2 * s
            if v > 0.66:
                centre_sprite(p, TWINKLE_BIG, tx, ty)
            elif v > 0.33:
                centre_sprite(p, TWINKLE_SMALL, tx, ty)
            else:
                p.put(tx, ty, ".")
    return p.render()
