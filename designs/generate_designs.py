#!/usr/bin/env python3
"""Desktop Buddy — early UI/UX design assets (240x320, 8-colour RGB565)."""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path("/workspace/desktop-buddy/designs")
STYLES = ROOT / "styles"
STATES = ROOT / "states"
UI = ROOT / "ui"
ENCL = ROOT / "enclosure"
FINAL = ROOT / "final"
W, H = 240, 320

FONT_SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"


# ---------------------------------------------------------------------------
# Palette — source hex, then snapped to RGB565 so PNGs match the panel
# ---------------------------------------------------------------------------

def rgb_to_rgb565(r: int, g: int, b: int) -> int:
    return ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)


def rgb565_to_rgb(c: int) -> tuple[int, int, int]:
    r5, g6, b5 = (c >> 11) & 0x1F, (c >> 5) & 0x3F, c & 0x1F
    r = (r5 << 3) | (r5 >> 2)
    g = (g6 << 2) | (g6 >> 4)
    b = (b5 << 3) | (b5 >> 2)
    return (r, g, b)


def snap_hex(hx: str) -> tuple[int, int, int]:
    hx = hx.lstrip("#")
    r, g, b = int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16)
    return rgb565_to_rgb(rgb_to_rgb565(r, g, b))


def hex_of(rgb: tuple[int, int, int]) -> str:
    return "#{:02X}{:02X}{:02X}".format(*rgb)


RAW = {
    "VOID": "#0B0E12",
    "SLATE": "#24303A",
    "CREAM": "#E8E4D8",
    "AMBER": "#F0B43A",
    "TEAL": "#3CB8A4",
    "ROSE": "#E07870",
    "MIST": "#8A96A0",
    "CRIMSON": "#E04040",
}

PALETTE: dict[str, tuple[int, int, int]] = {k: snap_hex(v) for k, v in RAW.items()}
PALETTE_ORDER = ["VOID", "SLATE", "CREAM", "AMBER", "TEAL", "ROSE", "MIST", "CRIMSON"]
PALETTE_RGB = [PALETTE[k] for k in PALETTE_ORDER]
PALETTE_565 = {k: rgb_to_rgb565(*PALETTE[k]) for k in PALETTE_ORDER}

VOID = PALETTE["VOID"]
SLATE = PALETTE["SLATE"]
CREAM = PALETTE["CREAM"]
AMBER = PALETTE["AMBER"]
TEAL = PALETTE["TEAL"]
ROSE = PALETTE["ROSE"]
MIST = PALETTE["MIST"]
CRIMSON = PALETTE["CRIMSON"]


def font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size)


def new_screen(color=VOID) -> Image.Image:
    return Image.new("RGB", (W, H), color)


def quantize(im: Image.Image) -> Image.Image:
    pal = Image.new("P", (1, 1))
    flat: list[int] = []
    for c in PALETTE_RGB:
        flat.extend(c)
    flat.extend([0, 0, 0] * (256 - len(PALETTE_RGB)))
    pal.putpalette(flat)
    return im.convert("RGB").quantize(palette=pal, dither=Image.Dither.NONE).convert("RGB")


def save_pair(im: Image.Image, path: Path, quant: bool = True) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    out = quantize(im) if quant else im.convert("RGB")
    out.save(path)
    preview = out.resize((out.width * 3, out.height * 3), Image.Resampling.NEAREST)
    preview.save(path.with_name(path.stem + "@3x.png"))


def text_bbox(draw: ImageDraw.ImageDraw, text: str, fnt) -> tuple[int, int, int, int]:
    return draw.textbbox((0, 0), text, font=fnt)


def draw_centered(
    draw: ImageDraw.ImageDraw,
    cx: int,
    cy: int,
    text: str,
    fnt,
    fill,
    anchor_cy: bool = True,
) -> tuple[int, int, int, int]:
    b = text_bbox(draw, text, fnt)
    tw, th = b[2] - b[0], b[3] - b[1]
    x = int(cx - (b[2] + b[0]) / 2)
    y = int(cy - (b[3] + b[1]) / 2) if anchor_cy else int(cy - b[1])
    draw.text((x, y), text, font=fnt, fill=fill)
    return (x, y, tw, th)


def rounded_caps_line(draw, a, b, fill, width: int) -> None:
    draw.line([a, b], fill=fill, width=width)
    r = max(1, width // 2)
    for x, y in (a, b):
        draw.ellipse((x - r, y - r, x + r, y + r), fill=fill)


# ---------------------------------------------------------------------------
# Style A — Peek (minimal eyes)
# ---------------------------------------------------------------------------

# Geometry is shared by the full-screen face and (scaled) UI peek.
A_EYE_W, A_EYE_H, A_EYE_R, A_GAP = 78, 94, 22, 18
A_CX, A_CY = 120, 148
A_PUPIL_R = 16
A_HIGHLIGHT_R = 4


def a_eye_boxes(cx=A_CX, cy=A_CY, scale=1.0):
    ew, eh, gap = int(A_EYE_W * scale), int(A_EYE_H * scale), int(A_GAP * scale)
    ly = int(cy - eh / 2)
    lx = int(cx - gap / 2 - ew)
    rx = int(cx + gap / 2)
    return (lx, ly, ew, eh), (rx, ly, ew, eh)


def _eye_mask(w, h, r) -> Image.Image:
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w - 1, h - 1), radius=r, fill=255)
    return m


def _paste_masked(base: Image.Image, sprite: Image.Image, mask: Image.Image, xy) -> None:
    base.paste(sprite, xy, mask)


def draw_style_a(
    im: Image.Image,
    *,
    cx=A_CX,
    cy=A_CY,
    scale=1.0,
    lid_top=0.0,
    lid_bot=0.0,
    pupil_ox=0.0,
    pupil_oy=0.0,
    pupil_r=None,
    glow=0,
    squash=1.0,
    mode="normal",  # normal | happy | error
    blink_line=True,
) -> None:
    """Draw two chunky rounded-rect eyes. lid_* are 0..1 of eye height covered."""
    draw = ImageDraw.Draw(im)
    (lx, ly, ew, eh), (rx, _, _, _) = a_eye_boxes(cx, cy, scale)
    # vertical squash about the eye centre
    if squash != 1.0:
        new_h = max(6, int(eh * squash))
        ly = ly + (eh - new_h) // 2
        eh = new_h
    radius = max(3, int(A_EYE_R * scale * (0.7 + 0.3 * min(1.0, squash))))
    pr = int((A_PUPIL_R if pupil_r is None else pupil_r) * scale)
    hr = max(1, int(A_HIGHLIGHT_R * scale))
    glow_px = int(round(glow * scale))

    for ex in (lx, rx):
        if glow_px > 0 and mode != "happy":
            gx, gy = ex - glow_px, ly - glow_px
            draw.rounded_rectangle(
                (gx, gy, ex + ew - 1 + glow_px, ly + eh - 1 + glow_px),
                radius=radius + glow_px,
                fill=AMBER,
            )

        if mode == "happy":
            # Thick upward-bowed arcs (closed happy eyes).
            # Minimum stroke 7 so the 0.36 UI peek still reads on a 2" panel.
            pad = max(1, int(3 * scale))
            width = max(7, int(11 * scale))
            box = (
                ex + pad,
                ly + int(eh * 0.18),
                ex + ew - 1 - pad,
                ly + int(eh * 0.96),
            )
            draw.arc(box, start=200, end=340, fill=CREAM, width=width)
            x0, y0, x1, y1 = box
            ecx, ecy = (x0 + x1) / 2, (y0 + y1) / 2
            rx, ry = (x1 - x0) / 2, (y1 - y0) / 2
            cap_r = max(2, width // 2)
            for deg in (200, 340):
                a = math.radians(deg)
                px = int(round(ecx + rx * math.cos(a)))
                py = int(round(ecy + ry * math.sin(a)))
                draw.ellipse((px - cap_r, py - cap_r, px + cap_r, py + cap_r), fill=CREAM)
            continue

        # Eye white on a slightly larger slate socket when there's no glow
        if glow_px == 0:
            sock = max(1, int(2 * scale))
            draw.rounded_rectangle(
                (ex - sock, ly - sock, ex + ew - 1 + sock, ly + eh - 1 + sock),
                radius=radius + sock,
                fill=SLATE,
            )

        eye = Image.new("RGB", (ew, eh), VOID)
        ed = ImageDraw.Draw(eye)
        fill = ROSE if mode == "error" else CREAM
        # A light cream eye; error uses a rose fill as the warning tint
        ed.rounded_rectangle((0, 0, ew - 1, eh - 1), radius=radius, fill=fill)

        if mode == "error":
            # Rounded-cap X
            inset_x = max(6, int(ew * 0.22))
            inset_y = max(6, int(eh * 0.22))
            width = max(4, int(8 * scale))
            rounded_caps_line(
                ed, (inset_x, inset_y), (ew - 1 - inset_x, eh - 1 - inset_y), VOID, width
            )
            rounded_caps_line(
                ed, (ew - 1 - inset_x, inset_y), (inset_x, eh - 1 - inset_y), VOID, width
            )
        else:
            pcx = ew / 2 + pupil_ox * scale
            pcy = eh / 2 + pupil_oy * scale
            ed.ellipse(
                (pcx - pr, pcy - pr, pcx + pr, pcy + pr),
                fill=VOID,
            )
            # highlight, upper-left of pupil
            hx = pcx - pr * 0.35
            hy = pcy - pr * 0.40
            ed.ellipse((hx - hr, hy - hr, hx + hr, hy + hr), fill=CREAM)

        # Lids: cover top / bottom with background, then keep the eye shape
        mask = _eye_mask(ew, eh, radius)
        if lid_top > 0 or lid_bot > 0:
            lid = ImageDraw.Draw(mask)
            top_h = int(eh * lid_top)
            bot_h = int(eh * lid_bot)
            if top_h > 0:
                lid.rectangle((0, 0, ew, top_h), fill=0)
            if bot_h > 0:
                lid.rectangle((0, eh - bot_h, ew, eh), fill=0)
            # a thin cream closed-lid line on a nearly shut blink
            visible = eh - top_h - bot_h
            if blink_line and 0 < visible <= max(3, int(6 * scale)):
                mid = top_h + visible // 2
                lid.rectangle((int(ew * 0.18), mid - 1, int(ew * 0.82), mid + 1), fill=255)
                # restore a cream slit: paint slit onto eye then keep mask open there
                ed.rectangle(
                    (int(ew * 0.18), mid - 1, int(ew * 0.82), mid + 1),
                    fill=CREAM if mode != "error" else ROSE,
                )

        _paste_masked(im, eye, mask, (ex, ly))

        if mode == "error":
            # Crimson outline around the socket
            ow = max(2, int(3 * scale))
            draw.rounded_rectangle(
                (ex - ow, ly - ow, ex + ew - 1 + ow, ly + eh - 1 + ow),
                radius=radius + ow,
                outline=CRIMSON,
                width=ow,
            )


def draw_z(draw: ImageDraw.ImageDraw, x, y, size, fill, width=None) -> None:
    """A chunky handwritten Z, drawn with lines (not a font)."""
    w = width or max(2, size // 6)
    draw.line([(x, y), (x + size, y)], fill=fill, width=w)
    draw.line([(x + size, y), (x, y + size)], fill=fill, width=w)
    draw.line([(x, y + size), (x + size, y + size)], fill=fill, width=w)
    r = max(1, w // 2)
    for px, py in (
        (x, y),
        (x + size, y),
        (x, y + size),
        (x + size, y + size),
    ):
        draw.ellipse((px - r, py - r, px + r, py + r), fill=fill)


def draw_thinking_dots(draw, cx, y, count, r=6, gap=18, fill=TEAL, total=3) -> None:
    total_w = total * (2 * r) + (total - 1) * (gap - 2 * r)
    x0 = int(cx - total_w / 2)
    for i in range(total):
        x = x0 + i * gap
        color = fill if i < count else SLATE
        draw.ellipse((x, y, x + 2 * r, y + 2 * r), fill=color)


# ---------------------------------------------------------------------------
# Style B — Pip (round-bot)
# ---------------------------------------------------------------------------

def draw_style_b(im: Image.Image, *, smile=0.0, lid=0.0, blush=True, led=TEAL) -> None:
    draw = ImageDraw.Draw(im)
    cx, cy, rad = 120, 158, 102
    # head
    draw.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=SLATE)
    # visor line
    draw.arc(
        (cx - rad + 8, cy - rad + 8, cx + rad - 8, cy + rad - 8),
        start=200,
        end=340,
        fill=MIST,
        width=3,
    )
    # forehead status LED
    draw.ellipse((cx - 6, cy - 58, cx + 6, cy - 46), fill=led)
    # eyes
    er = 26
    for ex in (cx - 36, cx + 36):
        ey = cy - 8
        # lid by shrinking the visible cream circle from the top
        draw.ellipse((ex - er, ey - er, ex + er, ey + er), fill=CREAM)
        if lid > 0:
            # cover top portion with slate
            cover_h = int(2 * er * lid)
            # clip by overdrawing a slate rect, then redraw slate head... messy.
            # Use a mask instead below — placeholder overdraw:
            pass
        pr = 12
        draw.ellipse((ex - pr, ey - pr + int(4 * lid), ex + pr, ey + pr + int(4 * lid)), fill=VOID)
        hr = 3
        draw.ellipse((ex - 6 - hr, ey - 7 - hr, ex - 6 + hr, ey - 7 + hr), fill=CREAM)
        if lid > 0.15:
            # top lid as a slate chord
            lid_box = (ex - er - 1, ey - er - 1, ex + er + 1, ey - er + int(2 * er * lid))
            # We'll redo eyes with masks for a clean lid.
    # Redraw eyes cleanly with masks so lids work
    er = 26
    for ex in (cx - 36, cx + 36):
        ey = cy - 8
        size = 2 * er + 2
        sprite = Image.new("RGB", (size, size), SLATE)
        sd = ImageDraw.Draw(sprite)
        sd.ellipse((1, 1, size - 2, size - 2), fill=CREAM)
        pr = 12
        pcy = size / 2 + int(4 * lid)
        sd.ellipse((size / 2 - pr, pcy - pr, size / 2 + pr, pcy + pr), fill=VOID)
        sd.ellipse((size / 2 - 6 - 3, size / 2 - 7 - 3, size / 2 - 6 + 3, size / 2 - 7 + 3), fill=CREAM)
        mask = Image.new("L", (size, size), 0)
        md = ImageDraw.Draw(mask)
        md.ellipse((1, 1, size - 2, size - 2), fill=255)
        if lid > 0:
            md.rectangle((0, 0, size, int(size * lid)), fill=0)
        _paste_masked(im, sprite, mask, (int(ex - size / 2), int(ey - size / 2)))
    # blush
    if blush:
        for bx in (cx - 64, cx + 64):
            draw.ellipse((bx - 9, cy + 22, bx + 9, cy + 36), fill=ROSE)
    # mouth — small rounded opening, smile pulls the arc down
    mw, mh = 28, 8 + int(6 * smile)
    my = cy + 44
    draw.rounded_rectangle(
        (cx - mw // 2, my, cx + mw // 2, my + mh),
        radius=mh // 2 + 1,
        fill=VOID,
    )


# ---------------------------------------------------------------------------
# Style C — Nub (small creature with ears)
# ---------------------------------------------------------------------------

def draw_style_c(im: Image.Image, *, lid=0.0, smile=True, pupil_oy=0) -> None:
    draw = ImageDraw.Draw(im)
    # body (lower torso)
    draw.rounded_rectangle((46, 210, 194, 306), radius=40, fill=SLATE)
    # belly
    draw.ellipse((78, 230, 162, 300), fill=MIST)
    # head
    hx0, hy0, hx1, hy1 = 40, 86, 200, 246
    draw.rounded_rectangle((hx0, hy0, hx1, hy1), radius=70, fill=SLATE)
    # ears — chunky rounded ovals, inner rose
    for ex, flip in ((58, 1), (182, -1)):
        ear = (
            ex - 28,
            28,
            ex + 28,
            120,
        )
        draw.ellipse(ear, fill=SLATE)
        inner = (
            ex - 14,
            48,
            ex + 14,
            108,
        )
        draw.ellipse(inner, fill=ROSE)
    # redraw head over the ear roots so they sit "behind" the brow
    draw.rounded_rectangle((hx0, hy0, hx1, hy1), radius=70, fill=SLATE)
    # eyes
    er = 22
    for ex in (88, 152):
        ey = 156
        size = 2 * er + 2
        sprite = Image.new("RGB", (size, size), SLATE)
        sd = ImageDraw.Draw(sprite)
        sd.ellipse((1, 1, size - 2, size - 2), fill=CREAM)
        pr = 10
        pcy = size / 2 + pupil_oy
        sd.ellipse((size / 2 - pr, pcy - pr, size / 2 + pr, pcy + pr), fill=VOID)
        sd.ellipse((size / 2 - 5 - 3, size / 2 - 6 - 3, size / 2 - 5 + 3, size / 2 - 6 + 3), fill=CREAM)
        mask = Image.new("L", (size, size), 0)
        md = ImageDraw.Draw(mask)
        md.ellipse((1, 1, size - 2, size - 2), fill=255)
        if lid > 0:
            md.rectangle((0, 0, size, int(size * lid)), fill=0)
        _paste_masked(im, sprite, mask, (int(ex - size / 2), int(ey - size / 2)))
    # tiny nose
    draw.ellipse((114, 182, 126, 192), fill=ROSE)
    # mouth
    if smile:
        draw.arc((102, 188, 138, 216), start=20, end=160, fill=CREAM, width=4)
    else:
        draw.arc((102, 196, 138, 214), start=200, end=340, fill=CREAM, width=4)


# ---------------------------------------------------------------------------
# Weather icons (64x64, primitives)
# ---------------------------------------------------------------------------

ICON = 64


def icon_base() -> Image.Image:
    return Image.new("RGB", (ICON, ICON), VOID)


def draw_icon_sun(im=None) -> Image.Image:
    im = im or icon_base()
    d = ImageDraw.Draw(im)
    cx, cy, r = 32, 32, 14
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=AMBER)
    # 8 chunky rays
    for ang in range(8):
        import math

        a = math.radians(ang * 45)
        x0 = cx + int(math.cos(a) * 20)
        y0 = cy + int(math.sin(a) * 20)
        x1 = cx + int(math.cos(a) * 29)
        y1 = cy + int(math.sin(a) * 29)
        rounded_caps_line(d, (x0, y0), (x1, y1), AMBER, 4)
    return im


def draw_icon_cloud(im=None, y_off=0, color=CREAM) -> Image.Image:
    im = im or icon_base()
    d = ImageDraw.Draw(im)
    # three overlapping ellipses + a base stadium
    cy = 30 + y_off
    d.ellipse((8, cy - 6, 36, cy + 20), fill=color)
    d.ellipse((22, cy - 16, 52, cy + 16), fill=color)
    d.ellipse((36, cy - 4, 58, cy + 20), fill=color)
    d.rounded_rectangle((10, cy + 4, 56, cy + 22), radius=8, fill=color)
    return im


def draw_icon_rain() -> Image.Image:
    im = draw_icon_cloud(y_off=-6, color=MIST)
    d = ImageDraw.Draw(im)
    for x in (18, 32, 46):
        rounded_caps_line(d, (x, 44), (x - 3, 58), TEAL, 3)
    return im


def draw_icon_storm() -> Image.Image:
    im = draw_icon_cloud(y_off=-8, color=MIST)
    d = ImageDraw.Draw(im)
    # chunky bolt
    bolt = [(30, 36), (24, 48), (30, 48), (22, 62), (38, 46), (31, 46), (36, 36)]
    d.polygon(bolt, fill=AMBER)
    return im


# ---------------------------------------------------------------------------
# State frames (Style A)
# ---------------------------------------------------------------------------

def frame_idle_1() -> Image.Image:
    im = new_screen()
    draw_style_a(im)
    return im


def frame_idle_2() -> Image.Image:
    # mid / almost-closed blink, lids meet in the middle
    im = new_screen()
    draw_style_a(im, lid_top=0.46, lid_bot=0.46)
    return im


def frame_idle_3() -> Image.Image:
    # living glance to the right
    im = new_screen()
    draw_style_a(im, pupil_ox=8, pupil_oy=2)
    return im


def frame_listening_1() -> Image.Image:
    im = new_screen()
    draw_style_a(im, glow=4, pupil_r=18)
    return im


def frame_listening_2() -> Image.Image:
    im = new_screen()
    draw_style_a(im, glow=8, pupil_r=19)
    return im


def frame_listening_3() -> Image.Image:
    im = new_screen()
    draw_style_a(im, glow=5, pupil_r=18, pupil_oy=-2)
    return im


def frame_thinking(count: int) -> Image.Image:
    im = new_screen()
    draw_style_a(im, pupil_ox=4, pupil_oy=-8, pupil_r=14)
    d = ImageDraw.Draw(im)
    # dots sit under the eyes, in a dirty-rect band
    draw_thinking_dots(d, A_CX, 254, count, r=6, gap=22, fill=TEAL, total=3)
    return im


def frame_speaking(squash: float) -> Image.Image:
    im = new_screen()
    draw_style_a(im, squash=squash, pupil_r=16)
    return im


def frame_happy_1() -> Image.Image:
    im = new_screen()
    draw_style_a(im, lid_top=0.28, lid_bot=0.08, pupil_oy=-4, pupil_r=15)
    return im


def frame_happy_2() -> Image.Image:
    im = new_screen()
    draw_style_a(im, mode="happy")
    return im


def frame_sleepy(lid: float, z_phase: int) -> Image.Image:
    im = new_screen()
    draw_style_a(im, lid_top=lid, lid_bot=0.06, pupil_oy=6, pupil_r=13)
    d = ImageDraw.Draw(im)
    # floating z's, upper right — three sizes, phase raises / stacks them
    zs = [
        (168, 64, 12),
        (184, 42, 16),
        (202, 22, 20),
    ]
    # draw up to z_phase of them (1..3)
    for i, (x, y, sz) in enumerate(zs):
        if i < z_phase:
            draw_z(d, x, y, sz, MIST if i < 2 else CREAM, width=3 if i < 2 else 4)
    return im


def draw_wrapped_centered(draw, cx, y, text, fnt, fill, max_width=216, leading=18) -> int:
    """Centre wrapped text. Returns the y of the last line."""
    def width(s):
        bb = draw.textbbox((0, 0), s, font=fnt)
        return bb[2] - bb[0]

    if width(text) <= max_width:
        lines = [text]
    elif ": " in text:
        left, right = text.split(": ", 1)
        lines = [f"{left}:", right]
    else:
        words = text.split()
        lines, cur = [], ""
        for w in words:
            trial = w if not cur else f"{cur} {w}"
            if width(trial) <= max_width:
                cur = trial
            else:
                if cur:
                    lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
    for i, line in enumerate(lines):
        draw_centered(draw, cx, y + i * leading, line, fnt, fill)
    return y + (len(lines) - 1) * leading if lines else y


ERROR_CODES = [
    {"code": "E1", "tag": "MIC", "line": "Can't hear: mic not found", "hint": "Check the I2S mic"},
    {"code": "E2", "tag": "SPK", "line": "Can't speak: speaker problem", "hint": "Check the amp"},
    {"code": "E3", "tag": "WIFI", "line": "No Wi-Fi", "hint": "Check the network"},
    {"code": "E4", "tag": "SERVER", "line": "Can't reach my brain", "hint": "Voice server offline"},
    {"code": "E5", "tag": "BATT", "line": "Battery problem", "hint": "Charge or check the 1000C"},
    {"code": "E6", "tag": "WAKE", "line": "Wake word didn't load", "hint": "Reflash the wake model"},
]


def frame_error(pulse: bool, spec=None) -> Image.Image:
    """Peek X-eyes plus Sage's v1 code, a short line and a hint."""
    if spec is None:
        spec = ERROR_CODES[0]
    im = new_screen()
    draw_style_a(im, mode="error")
    d = ImageDraw.Draw(im)
    color = CRIMSON if pulse else ROSE
    draw_centered(d, 120, 232, f"{spec['code']}  {spec['tag']}", font(FONT_MONO, 16), color)
    y = draw_wrapped_centered(d, 120, 256, spec["line"], font(FONT_BOLD, 16), CREAM, 216, 18)
    draw_wrapped_centered(d, 120, y + 20, spec["hint"], font(FONT_BOLD, 16), MIST, 216, 18)
    return im


# Additional Peek frames (wake, charging, low battery, smoother blink)

def frame_idle_half() -> Image.Image:
    """Mid-blink, for a smoother close."""
    im = new_screen()
    draw_style_a(im, lid_top=0.28, lid_bot=0.18)
    return im


def frame_wake(pop: float, glow: int = 0) -> Image.Image:
    """Eye-pop when the wake word is heard. pop 0..1, then hand off to listening."""
    im = new_screen()
    draw_style_a(
        im,
        pupil_r=16 + int(5 * pop),
        squash=1.0 + 0.14 * pop,
        glow=glow,
        pupil_oy=int(-3 * pop),
    )
    return im


def frame_charging() -> Image.Image:
    """Calm, slightly relaxed face for the charging screen."""
    im = new_screen()
    draw_style_a(im, lid_top=0.14, lid_bot=0.04, pupil_oy=2)
    return im


def frame_low_battery() -> Image.Image:
    """Droopy lids; the UI carries the warning copy."""
    im = new_screen()
    draw_style_a(im, lid_top=0.42, lid_bot=0.08, pupil_r=13, pupil_oy=5)
    return im


def draw_wifi_icon(d, x, y, bars=3, color=CREAM) -> None:
    """Chunky 16×16 Wi-Fi: a dot plus two arcs."""
    d.ellipse((x + 6, y + 12, x + 10, y + 16), fill=color if bars >= 1 else SLATE)
    if bars >= 2:
        d.arc((x + 3, y + 6, x + 13, y + 16), start=200, end=340, fill=color, width=2)
    if bars >= 3:
        d.arc((x + 0, y + 1, x + 16, y + 17), start=200, end=340, fill=color, width=2)


def draw_battery_icon(d, x, y, level=3, charging=False) -> None:
    """Battery body 20×11 plus a 2 px nub. level is 0..4."""
    d.rounded_rectangle((x, y, x + 20, y + 11), radius=2, outline=CREAM, width=1)
    d.rectangle((x + 20, y + 3, x + 22, y + 8), fill=CREAM)
    inner = max(0, min(4, level))
    if inner > 0:
        fill = CRIMSON if inner <= 1 and not charging else (AMBER if charging else TEAL)
        fw = int(16 * (inner / 4))
        d.rectangle((x + 2, y + 2, x + 2 + max(1, fw), y + 9), fill=fill)
    if charging:
        # small amber bolt
        bolt = [(x + 10, y - 1), (x + 7, y + 6), (x + 10, y + 6), (x + 8, y + 13), (x + 14, y + 5), (x + 11, y + 5)]
        d.polygon(bolt, fill=AMBER)


def draw_mic_dot(d, x, y, mode="armed") -> None:
    """12x16 mic in the status strip.

    armed = wake-word on (Mist); active = listening (Teal);
    muted = Rose mic plus a slash; off = hidden.
    """
    if mode == "off":
        return
    if mode == "muted":
        color = ROSE
    elif mode == "active":
        color = TEAL
    else:
        color = MIST
    # capsule body + yoke + stem
    d.rounded_rectangle((x + 3, y, x + 9, y + 9), radius=3, fill=color)
    d.arc((x + 1, y + 3, x + 11, y + 13), start=0, end=180, fill=color, width=2)
    d.line([(x + 6, y + 13), (x + 6, y + 15)], fill=color, width=2)
    d.line([(x + 3, y + 15), (x + 9, y + 15)], fill=color, width=2)
    if mode == "muted":
        rounded_caps_line(d, (x, y + 16), (x + 12, y), ROSE, 2)


def draw_status_strip(
    d,
    title: str,
    *,
    wifi=3,
    battery=3,
    charging=False,
    mic="armed",
    cap=SLATE,
    title_fill=MIST,
) -> None:
    """28 px cap: Wi-Fi, mic (or mute slash), title, battery. Shared by the UI screens."""
    d.rectangle((0, 0, W, 28), fill=cap)
    draw_wifi_icon(d, 6, 6, bars=wifi, color=CREAM if cap != CRIMSON else CREAM)
    draw_mic_dot(d, 28, 6, mode=mic)
    draw_centered(d, 120, 14, title, font(FONT_BOLD, 16), title_fill)
    draw_battery_icon(d, 210, 8, level=battery, charging=charging)


# ---------------------------------------------------------------------------
# UI screens
# ---------------------------------------------------------------------------

def peek_face(im: Image.Image, mode="normal", **kwargs) -> None:
    """Small Style A face in the bottom-left corner."""
    # scale 0.36 → eyes ~28x34, pair ~63 wide
    draw_style_a(im, cx=52, cy=286, scale=0.36, mode=mode, **kwargs)


def screen_time() -> Image.Image:
    im = new_screen()
    d = ImageDraw.Draw(im)
    draw_status_strip(d, "Wednesday", wifi=3, battery=3, mic="armed")
    draw_centered(d, 120, 128, "14:32", font(FONT_MONO, 68), CREAM)
    d.rounded_rectangle((40, 172, 200, 176), radius=2, fill=AMBER)
    draw_centered(d, 120, 204, "2 Dec 2026", font(FONT_BOLD, 20), MIST)
    peek_face(im, pupil_ox=4)
    return im


def screen_weather() -> Image.Image:
    im = new_screen()
    d = ImageDraw.Draw(im)
    draw_status_strip(d, "Weather", wifi=3, battery=3, mic="armed")
    sun = draw_icon_sun()
    im.paste(sun, (88, 44))
    draw_centered(d, 120, 150, "29°", font(FONT_MONO, 72), CREAM)
    draw_centered(d, 120, 204, "Sunny", font(FONT_BOLD, 20), AMBER)
    draw_centered(d, 120, 232, "H 32°    L 24°", font(FONT_BOLD, 16), MIST)
    peek_face(im)
    return im


def screen_timer_running() -> Image.Image:
    im = new_screen()
    d = ImageDraw.Draw(im)
    draw_status_strip(d, "Timer", wifi=3, battery=3, mic="armed")
    draw_centered(d, 120, 120, "04:12", font(FONT_MONO, 68), CREAM)
    draw_centered(d, 120, 168, "left of 10:00", font(FONT_BOLD, 16), MIST)
    tx0, ty, tx1, th = 28, 200, 212, 16
    d.rounded_rectangle((tx0, ty, tx1, ty + th), radius=8, fill=SLATE)
    fill_w = int((tx1 - tx0) * 0.58)
    d.rounded_rectangle((tx0, ty, tx0 + max(16, fill_w), ty + th), radius=8, fill=AMBER)
    peek_face(im, glow=3, pupil_r=18)
    return im


def screen_timer_done() -> Image.Image:
    im = new_screen()
    d = ImageDraw.Draw(im)
    draw_status_strip(d, "Timer", wifi=3, battery=3, mic="armed", cap=CRIMSON, title_fill=CREAM)
    draw_centered(d, 120, 120, "00:00", font(FONT_MONO, 68), CREAM)
    draw_centered(d, 120, 168, "Time's up", font(FONT_BOLD, 20), AMBER)
    tx0, ty, tx1, th = 28, 200, 212, 16
    d.rounded_rectangle((tx0, ty, tx1, ty + th), radius=8, fill=CRIMSON)
    peek_face(im, mode="happy")
    return im


def screen_charging() -> Image.Image:
    im = new_screen()
    d = ImageDraw.Draw(im)
    draw_status_strip(d, "Charging", wifi=3, battery=2, charging=True, mic="armed", cap=SLATE, title_fill=AMBER)
    # large battery graphic
    bx, by, bw, bh = 70, 56, 100, 52
    d.rounded_rectangle((bx, by, bx + bw, by + bh), radius=8, outline=CREAM, width=3)
    d.rectangle((bx + bw, by + 14, bx + bw + 10, by + bh - 14), fill=CREAM)
    d.rounded_rectangle((bx + 8, by + 8, bx + 8 + 54, by + bh - 8), radius=4, fill=AMBER)
    # bolt
    bolt = [(118, 58), (104, 86), (116, 86), (110, 114), (138, 80), (124, 80)]
    d.polygon(bolt, fill=CREAM)
    draw_centered(d, 120, 140, "Charging", font(FONT_BOLD, 20), AMBER)
    draw_centered(d, 120, 168, "On charge", font(FONT_BOLD, 16), MIST)
    peek_face(im, lid_top=0.14, lid_bot=0.04, pupil_oy=2)
    return im


def screen_low_battery() -> Image.Image:
    im = new_screen()
    d = ImageDraw.Draw(im)
    draw_status_strip(d, "Battery", wifi=3, battery=0, mic="armed", cap=CRIMSON, title_fill=CREAM)
    bx, by, bw, bh = 70, 56, 100, 52
    d.rounded_rectangle((bx, by, bx + bw, by + bh), radius=8, outline=CREAM, width=3)
    d.rectangle((bx + bw, by + 14, bx + bw + 10, by + bh - 14), fill=CREAM)
    # a sliver of crimson
    d.rounded_rectangle((bx + 8, by + 8, bx + 20, by + bh - 8), radius=4, fill=CRIMSON)
    draw_centered(d, 120, 140, "Low battery", font(FONT_BOLD, 20), CREAM)
    draw_centered(d, 120, 168, "Please charge", font(FONT_BOLD, 16), MIST)
    peek_face(im, lid_top=0.42, lid_bot=0.08, pupil_r=13, pupil_oy=5)
    return im


def screen_sleep() -> Image.Image:
    """Dim clock for battery saving. Mist type, no bright cap, sleepy peek."""
    im = new_screen()
    d = ImageDraw.Draw(im)
    # no full status cap — just a tiny battery in the corner, backlight should also be PWM-dimmed
    draw_battery_icon(d, 210, 8, level=2, charging=False)
    draw_centered(d, 120, 128, "14:32", font(FONT_MONO, 68), MIST)
    draw_centered(d, 120, 200, "2 Dec", font(FONT_BOLD, 16), MIST)
    peek_face(im, lid_top=0.62, lid_bot=0.08, pupil_r=12, pupil_oy=5)
    return im


def screen_time_muted() -> Image.Image:
    """Time screen with the persistent Rose mute icon in the status strip."""
    im = new_screen()
    d = ImageDraw.Draw(im)
    draw_status_strip(d, "Wednesday", wifi=3, battery=3, mic="muted")
    draw_centered(d, 120, 128, "14:32", font(FONT_MONO, 68), CREAM)
    d.rounded_rectangle((40, 172, 200, 176), radius=2, fill=AMBER)
    draw_centered(d, 120, 204, "2 Dec 2026", font(FONT_BOLD, 20), MIST)
    peek_face(im, pupil_ox=4)
    return im


def screen_shutdown() -> Image.Image:
    """PowerBoost LBO at 3.2 V: save-and-shutdown. Nothing bright."""
    im = new_screen()
    d = ImageDraw.Draw(im)
    draw_centered(d, 120, 116, "Battery empty,", font(FONT_BOLD, 20), MIST)
    draw_centered(d, 120, 144, "turning off", font(FONT_BOLD, 20), MIST)
    peek_face(im, lid_top=0.62, lid_bot=0.08, pupil_r=12, pupil_oy=5)
    return im



# ---------------------------------------------------------------------------
# Contact sheets
# ---------------------------------------------------------------------------

SHEET_BG = (18, 20, 24)
SHEET_FG = (232, 228, 216)
SHEET_DIM = (138, 150, 160)
SHEET_RULE = (44, 50, 58)


def _sheet_font(size, bold=True):
    return font(FONT_BOLD if bold else FONT_SANS, size)


def contact_sheet(
    cells: list[tuple[Image.Image | None, str]],
    cols: int,
    title: str,
    subtitle: str = "",
    scale: int = 2,
    label_h: int = 36,
    pad: int = 16,
    header_h: int = 88,
) -> Image.Image:
    rows = (len(cells) + cols - 1) // cols
    cw, ch = W * scale, H * scale
    width = pad + cols * (cw + pad)
    height = header_h + pad + rows * (ch + label_h + pad)
    im = Image.new("RGB", (width, height), SHEET_BG)
    d = ImageDraw.Draw(im)
    d.text((pad, 16), title, font=_sheet_font(28), fill=SHEET_FG)
    if subtitle:
        d.text((pad, 52), subtitle, font=_sheet_font(16, bold=False), fill=SHEET_DIM)

    for i, (src, label) in enumerate(cells):
        r, c = divmod(i, cols)
        x = pad + c * (cw + pad)
        y = header_h + pad + r * (ch + label_h + pad)
        d.rounded_rectangle((x - 2, y - 2, x + cw + 1, y + ch + 1), radius=4, outline=SHEET_RULE, width=2)
        if src is not None:
            tile = quantize(src).resize((cw, ch), Image.Resampling.NEAREST)
            im.paste(tile, (x, y))
        else:
            d.rectangle((x, y, x + cw, y + ch), fill=(12, 14, 16))
        d.text((x, y + ch + 8), label, font=_sheet_font(16), fill=SHEET_FG)
    return im


def palette_chip_row(im: Image.Image, x, y, chip=28, gap=10) -> None:
    d = ImageDraw.Draw(im)
    fnt = _sheet_font(12)
    for i, name in enumerate(PALETTE_ORDER):
        cx = x + i * (chip + gap + 64)
        rgb = PALETTE[name]
        d.rounded_rectangle((cx, y, cx + chip, y + chip), radius=4, fill=rgb, outline=SHEET_RULE)
        d.text((cx + chip + 6, y + 6), name.title(), font=fnt, fill=SHEET_FG)


# ---------------------------------------------------------------------------
# Enclosure concept sketch
# ---------------------------------------------------------------------------

# Sketch palette (not constrained to the 8 screen colours)
PAPER = (244, 239, 230)
INK = (22, 26, 30)
PENCIL = (70, 76, 82)
DIM = (110, 116, 122)
ACCENT = (20, 110, 108)  # teal ink for dimensions
SOFT = (210, 200, 186)
SCREEN = (12, 16, 20)
BRASSISH = (200, 168, 80)


def arrow_dim(draw, a, b, text, font_, color=ACCENT, offset=0, axis="h") -> None:
    """Simple dimension: two end ticks, a line, a label."""
    draw.line([a, b], fill=color, width=1)
    if axis == "h":
        for x, y in (a, b):
            draw.line([(x, y - 5), (x, y + 5)], fill=color, width=1)
        mx, my = (a[0] + b[0]) // 2, a[1] - 8 + offset
    else:
        for x, y in (a, b):
            draw.line([(x - 5, y), (x + 5, y)], fill=color, width=1)
        mx, my = a[0] + 8 + offset, (a[1] + b[1]) // 2
    bb = draw.textbbox((0, 0), text, font=font_)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    if axis == "h":
        draw.text((mx - tw // 2, my - th), text, font=font_, fill=color)
    else:
        draw.text((mx, my - th // 2), text, font=font_, fill=color)


def rr(draw, box, radius, **kwargs):
    draw.rounded_rectangle(box, radius=radius, **kwargs)


def dashed_rect(draw, box, color, width=1, dash=6, gap=4):
    x0, y0, x1, y1 = [int(v) for v in box]
    segs = []
    # top, right, bottom, left
    for (ax, ay, bx, by) in (
        (x0, y0, x1, y0),
        (x1, y0, x1, y1),
        (x1, y1, x0, y1),
        (x0, y1, x0, y0),
    ):
        length = max(abs(bx - ax), abs(by - ay))
        if length == 0:
            continue
        dx = (bx - ax) / length
        dy = (by - ay) / length
        pos = 0
        on = True
        while pos < length:
            run = min(dash if on else gap, length - pos)
            if on:
                sx, sy = ax + dx * pos, ay + dy * pos
                ex, ey = ax + dx * (pos + run), ay + dy * (pos + run)
                draw.line([(sx, sy), (ex, ey)], fill=color, width=width)
            pos += run
            on = not on


def hatch_box(draw, box, color, step=10):
    x0, y0, x1, y1 = [int(v) for v in box]
    # light fill first is the caller's job
    span = (x1 - x0) + (y1 - y0)
    for i in range(-span, span, step):
        # diagonal down-right, clipped to box
        # line: y = (x - (x0 + i)) + y0
        pts = []
        # intersect with each edge
        candidates = [
            (x0, y0 + (x0 - (x0 + i))),
            (x1, y0 + (x1 - (x0 + i))),
            (x0 + i + (y0 - y0), y0),
            (x0 + i + (y1 - y0), y1),
        ]
        # simpler: from left-shifted start
        ax, ay = x0 + i, y0
        bx, by = x0 + i + (y1 - y0), y1
        # clip to [x0,x1]
        def clip(x, y, x2, y2):
            # Liang-style on x and y
            if x > x2:
                x, y, x2, y2 = x2, y2, x, y
            dx, dy = x2 - x, y2 - y
            # clip x to [x0,x1]
            if x2 < x0 or x > x1:
                return None
            if x < x0:
                t = (x0 - x) / dx if dx else 0
                x, y = x0, y + t * dy
                dx, dy = x2 - x, y2 - y
            if x2 > x1:
                t = (x1 - x) / dx if dx else 0
                x2, y2 = x1, y + t * dy
            if y > y2:
                x, y, x2, y2 = x2, y2, x, y
            dy, dx = y2 - y, x2 - x
            if y2 < y0 or y > y1:
                return None
            if y < y0:
                t = (y0 - y) / dy if dy else 0
                y, x = y0, x + t * dx
                dy, dx = y2 - y, x2 - x
            if y2 > y1:
                t = (y1 - y) / dy if dy else 0
                y2, x2 = y1, x + t * dx
            return (x, y, x2, y2)
        c = clip(ax, ay, bx, by)
        if c:
            draw.line([(c[0], c[1]), (c[2], c[3])], fill=color, width=1)


def make_enclosure() -> Image.Image:
    """FDM two-part shell from Sage's dimensions.md / spec-v2. EST marked 'est.'"""
    im = Image.new("RGB", (2400, 1960), PAPER)
    d = ImageDraw.Draw(im)
    title_f = font(FONT_BOLD, 28)
    h2 = font(FONT_BOLD, 18)
    body = font(FONT_SANS, 14)
    small = font(FONT_SANS, 12)
    dim_f = font(FONT_SANS, 12)

    d.text((48, 22), "Desktop Buddy  —  enclosure concept  (ESP32-S3, FDM)", font=title_f, fill=INK)
    d.text((48, 56), "CONCEPT, PENDING PARTS IN HAND.    Two-part printed shell (front bezel/body + rear lid).    Scale 5 px / mm.    Views upright; housing sits at a mild ≈12° desk tilt.", font=body, fill=DIM)
    d.text((48, 74), "Sizes from Sage's dimensions.md / spec-v2, or a published drawing.    Figures marked  est.  are estimated or from a secondary source — measure the parts when they arrive.", font=body, fill=DIM)

    S = 5
    # Derived overall, all est.: 74 x 110 x 36 mm (W x H x D)
    # Body grew +10 mm so the WROOM antenna sits in a 15 mm plastic-only keep-out
    # above the LCD, with nothing over or under it. The 6 mm cap is on the front.
    BW, BH, BD = 74, 110, 36
    KEEP = 15  # antenna keep-out, est. mm
    TOP_BEZEL = 20  # LCD starts below the keep-out
    KO = (180, 80, 60)
    KO_FILL = (232, 214, 200)
    FILL = (236, 230, 220)
    SHELL = (226, 220, 208)
    LIP = (210, 200, 184)
    CAVITY = (200, 210, 208)
    BATT = (196, 186, 164)

    # =====================================================================
    # FRONT
    # =====================================================================
    fx, fy = 90, 200
    fw, fh = BW * S, BH * S  # 350 x 460
    d.text((fx, fy - 86), "Front", font=h2, fill=INK)

    rr(d, (fx, fy, fx + fw, fy + fh), radius=32, outline=INK, width=3, fill=FILL)

    # Antenna keep-out: top 15 mm, plastic only
    d.rectangle((fx + 8, fy + 4, fx + fw - 8, fy + KEEP * S), fill=KO_FILL)
    hatch_box(d, (fx + 8, fy + 4, fx + fw - 8, fy + KEEP * S), KO, step=12)
    dashed_rect(d, (fx + 8, fy + 4, fx + fw - 8, fy + KEEP * S), KO, width=2, dash=8, gap=5)
    d.text((fx + 14, fy + 8), "antenna keep-out  ≥ 15 mm  est.", font=small, fill=KO)
    d.text((fx + 14, fy + 22), "plastic only · no metal, no metallic", font=small, fill=KO)
    d.text((fx + 14, fy + 36), "paint or filament · nothing over / under", font=small, fill=KO)

    # LCD PCB 36.00 x 63.20, starts below the 20 mm top bezel (keep-out is 15)
    mw, mh = int(36.00 * S), int(63.20 * S)
    mx = fx + (fw - mw) // 2
    my = fy + TOP_BEZEL * S
    rr(d, (mx, my, mx + mw, my + mh), radius=3, outline=DIM, width=1)
    # glass 35.70 x 51.20, tail is 12 mm at the bottom
    gw, gh = int(35.70 * S), int(51.20 * S)
    gx = mx + (mw - gw) // 2
    gy = my  # glass at the top of the PCB; tail hangs down
    aw, ah = int(30.60 * S), int(40.80 * S)
    ax = gx + (gw - aw) // 2
    ay = gy + int(((51.20 - 40.80) / 2) * S)  # 5.2 mm if centred on the glass — est.
    rr(d, (ax, ay, ax + aw, ay + ah), radius=3, outline=INK, width=2, fill=SCREEN)

    # Peek eyes
    eye_w, eye_h, gap = 40, 50, 10
    esx = ax + (aw - (eye_w * 2 + gap)) // 2
    esy = ay + (ah - eye_h) // 2
    for i_eye in range(2):
        ex = esx + i_eye * (eye_w + gap)
        rr(d, (ex, esy, ex + eye_w, esy + eye_h), radius=11, fill=(232, 228, 216))
        pcx, pcy, pr = ex + eye_w // 2, esy + eye_h // 2, 11
        d.ellipse((pcx - pr, pcy - pr, pcx + pr, pcy + pr), fill=SCREEN)

    # Four M2 holes, centres 30.00 x 57.20, inset 3.00 from each PCBA edge
    hx0 = mx + int(3.00 * S)
    hy0 = my + int(3.00 * S)
    hdx, hdy = int(30.00 * S), int(57.20 * S)
    for ix, iy in ((0, 0), (hdx, 0), (0, hdy), (hdx, hdy)):
        cx, cy = hx0 + ix, hy0 + iy
        d.ellipse((cx - 3, cy - 3, cx + 3, cy + 3), outline=ACCENT, width=1)
    d.text((mx + mw + 8, my + mh - 36), "4× M2 holes  Ø 2.00", font=small, fill=ACCENT)
    d.text((mx + mw + 8, my + mh - 22), "centres  30.00 × 57.20", font=small, fill=ACCENT)

    # 6 mm cap on the front, right cheek, below the keep-out
    # (cannot sit on the top centre — that would be over the WROOM)
    cap_s = 8 * S
    cap_x = mx + mw + int(2.5 * S)
    cap_y = fy + 28 * S
    rr(d, (cap_x, cap_y, cap_x + cap_s, cap_y + cap_s), radius=6, outline=INK, width=2, fill=SOFT)
    d.text((fx + fw + 14, my + 110), "6 mm cap, front, below keep-out", font=small, fill=PENCIL)
    d.text((fx + fw + 14, my + 124), "hard stop, 0.25 mm travel  est.", font=small, fill=PENCIL)
    d.text((fx + fw + 14, my + 138), "short = talk/cancel; long ~1 s = mute", font=small, fill=PENCIL)

    # Mic in the left cheek, below the keep-out, offset from the antenna
    pin_x, pin_y, pin_r = fx + 8 * S, fy + 28 * S, max(2, int(0.75 * S))
    d.ellipse((pin_x - pin_r, pin_y - pin_r, pin_x + pin_r, pin_y + pin_r), fill=INK)
    d.text((fx + 6, pin_y + 10), "mic port", font=small, fill=PENCIL)
    d.text((fx + 6, pin_y + 24), "Ø 1.0–2.0", font=small, fill=PENCIL)
    d.text((fx + 6, pin_y + 38), "below keep-out", font=small, fill=PENCIL)

    lx = fx + fw + 14
    d.line([(mx + mw, my + 8), (lx - 4, my + 8)], fill=PENCIL, width=1)
    d.text((lx, my + 20), "SparkFun LCD-27501", font=small, fill=PENCIL)
    d.text((lx, my + 34), "PCBA  36.00 × 63.20", font=small, fill=PENCIL)
    d.text((lx, my + 48), "glass  35.70 × 51.20 × 2.20", font=small, fill=PENCIL)
    d.text((lx, my + 62), "AA  30.60 × 40.80  (bezel covers 2.55)", font=small, fill=PENCIL)
    d.text((lx, my + 76), "tail  12.00  (header); stack  est. 5–8 mm", font=small, fill=PENCIL)
    d.text((lx, my + 90), "starts below the 15 mm keep-out", font=small, fill=KO)

    # light-pipe jewels in the lower bezel (Y / G / R)
    jy = fy + fh - 8 * S
    jx0 = fx + fw // 2 - 16
    for i_j, col in enumerate(((230, 190, 70), (120, 170, 110), (180, 80, 80))):
        jx = jx0 + i_j * 16
        d.ellipse((jx - 4, jy - 4, jx + 4, jy + 4), outline=INK, width=1, fill=col)
    d.text((fx + 10, jy - 8), "Y/G/R light pipes", font=small, fill=PENCIL)

    d.text((fx + 10, fy + fh - 22), "chin  ≈ 27 mm   speaker + 1000C behind", font=small, fill=PENCIL)

    arrow_dim(d, (fx, fy + fh + 24), (fx + fw, fy + fh + 24), "≈ 74 mm wide  est.", dim_f, axis="h")
    dim_x = fx + fw + 230
    d.line([(dim_x, fy), (dim_x, fy + fh)], fill=ACCENT, width=1)
    d.line([(dim_x - 5, fy), (dim_x + 5, fy)], fill=ACCENT, width=1)
    d.line([(dim_x - 5, fy + fh), (dim_x + 5, fy + fh)], fill=ACCENT, width=1)
    mid_y = (fy + fy + fh) // 2
    bb = d.textbbox((0, 0), "≈ 110 mm tall  est.", font=dim_f)
    d.text((dim_x - 10 - (bb[2] - bb[0]), mid_y - 8), "≈ 110 mm tall  est.", font=dim_f, fill=ACCENT)

    # =====================================================================
    # SIDE  (section)
    # =====================================================================
    sx = dim_x + 60
    sy = fy
    sd, sh = BD * S, BH * S  # 180 x 460
    d.text((sx, sy - 86), "Side  (section, shown upright)", font=h2, fill=INK)

    split = sx + 14 * S
    rr(d, (sx, sy, sx + sd, sy + sh), radius=14, outline=INK, width=3, fill=FILL)
    d.line([(split, sy + 8), (split, sy + sh - 8)], fill=ACCENT, width=2)
    d.text((split + 4, sy + 6 + KEEP * S), "split", font=small, fill=ACCENT)

    d.line([(sx + 2 * S, sy + 4), (sx + 2 * S, sy + sh - 4)], fill=DIM, width=1)

    # Keep-out band across the top, full depth: plastic only, nothing over or under
    d.rectangle((sx + 2, sy + 2, sx + sd - 2, sy + KEEP * S), fill=KO_FILL)
    hatch_box(d, (sx + 2, sy + 2, sx + sd - 2, sy + KEEP * S), KO, step=10)
    dashed_rect(d, (sx + 2, sy + 2, sx + sd - 2, sy + KEEP * S), KO, width=2, dash=8, gap=5)
    d.text((sx + 6, sy + 4), "keep-out  ≥ 15 mm  est.", font=small, fill=KO)

    # LCD stack est. 5–8, use 7 mm in the drawing; starts below the keep-out
    lcd_y0, lcd_h, lcd_t = sy + TOP_BEZEL * S, int(63.20 * S), 7 * S
    d.rectangle((sx + 2 * S, lcd_y0, sx + 2 * S + lcd_t, lcd_y0 + lcd_h), fill=SCREEN, outline=INK)
    d.text((sx + 2 * S, lcd_y0 - 14), "LCD", font=small, fill=PENCIL)
    d.line([(sx + 2 * S, lcd_y0), (sx + int(3.2 * S), lcd_y0)], fill=INK, width=2)

    # 6 mm button in the front wall, below the keep-out
    by_btn = sy + 28 * S
    rr(d, (sx + 2 * S - 6, by_btn, sx + 2 * S + 6 * S, by_btn + 8 * S), radius=5, outline=INK, width=2, fill=SOFT)
    d.text((sx - 4, by_btn + 8 * S + 2), "cap", font=small, fill=PENCIL)

    # DevKit in a cradle, antenna at the pin-1 (top) end, in the keep-out
    dk_h, dk_t = int(62.74 * S), 12 * S
    dk_y = sy + 2 * S
    dk_x = sx + 2 * S + lcd_t + int(1.5 * S)
    d.rectangle((dk_x, dk_y, dk_x + dk_t, dk_y + dk_h), outline=ACCENT, width=2)
    # antenna region at the top of the module
    d.rectangle((dk_x, dk_y, dk_x + dk_t, dk_y + 8 * S), outline=KO, width=2)
    d.text((dk_x + 2, dk_y + 2), "ANT", font=small, fill=KO)
    # slotted clips on the header sides (adjustable until caliper)
    for clip_x, slot_x in ((dk_x - 5, dk_x - 4), (dk_x + dk_t, dk_x + dk_t + 1)):
        d.rectangle((clip_x, dk_y + 22 * S, clip_x + 5, dk_y + dk_h - 8 * S), fill=SHELL, outline=INK)
        d.rectangle((slot_x, dk_y + 24 * S, slot_x + 3, dk_y + 36 * S), fill=PAPER, outline=INK)
        d.rectangle((slot_x, dk_y + 40 * S, slot_x + 3, dk_y + 52 * S), fill=PAPER, outline=INK)
    d.text((dk_x + 4, dk_y + dk_h // 2 + 20), "S3", font=small, fill=ACCENT)

    # LiPo 56 x 56 x 5.8, swell est. +1–2 on thickness → 8 mm pocket.
    # Starts at 28 mm from the top so it stays 15 mm below the antenna (~y 2–10).
    lipo_t, lipo_h = 8 * S, 56 * S
    lipo_x = dk_x + dk_t + int(1.5 * S)
    lipo_y = sy + 28 * S
    d.rectangle((lipo_x, lipo_y, lipo_x + lipo_t, lipo_y + lipo_h), fill=BATT, outline=INK, width=2)

    # PowerBoost in the chin, 8 mm in depth, 22.86 mm in height, walled off from the cell
    pb_h, pb_t = int(22.86 * S), 8 * S
    pb_x = lipo_x
    pb_y = sy + sh - 2 * S - pb_h
    d.rectangle((pb_x, pb_y, pb_x + pb_t, pb_y + pb_h), outline=INK, width=1, fill=SHELL)

    # speaker cavity in the chin, 20 mm high, sealed back volume, shallow front
    sp_h, sp_t = 20 * S, 5 * S
    sp_x = sx + sd - 2 * S - sp_t - 8
    sp_y = sy + sh - 2 * S - sp_h
    d.rounded_rectangle((sp_x - 8, sp_y - 4, sx + sd - 2 * S, sy + sh - 2 * S), radius=6, outline=INK, width=1, fill=CAVITY)
    d.rectangle((sp_x, sp_y, sp_x + sp_t, sp_y + sp_h), outline=INK, width=2, fill=SOFT)

    d.line([(sx + sd - 2 * S, sy + 4), (sx + sd - 2 * S, sy + sh - 4)], fill=DIM, width=1)

    # Charge micro-USB (PowerBoost) at rear-bottom
    d.rectangle((sx + sd - 2, sy + sh - 12 * S, sx + sd + 8, sy + sh - 12 * S + 6 * S), outline=INK, width=2, fill=PAPER)
    d.text((sx + sd + 10, sy + sh - 12 * S), "charge", font=small, fill=PENCIL)
    d.text((sx + sd + 10, sy + sh - 12 * S + 14), "micro-USB", font=small, fill=PENCIL)

    # mic channel in the left/front cheek, below keep-out (shown as a short run)
    d.line([(sx + 8, sy + 28 * S), (sx + 8, sy + 32 * S), (sx + 2 * S + 8, sy + 32 * S)], fill=INK, width=2)

    # letters
    d.text((sx + 2 * S + 1, lcd_y0 + 10), "A", font=small, fill=(240, 240, 240))
    d.text((dk_x + 2, dk_y + 14 * S), "B", font=small, fill=ACCENT)
    d.text((lipo_x, lipo_y + 8), "C", font=small, fill=INK)
    d.text((pb_x, pb_y + 2), "D", font=small, fill=INK)
    d.text((sp_x - 10, sp_y), "E", font=small, fill=INK)

    arrow_dim(d, (sx, sy + sh + 26), (sx + sd, sy + sh + 26), "≈ 36 mm deep  est.", dim_f, axis="h")
    d.line([(sx + sd + 28, sy), (sx + sd + 28, sy + sh)], fill=ACCENT, width=1)
    d.line([(sx + sd + 23, sy), (sx + sd + 33, sy)], fill=ACCENT, width=1)
    d.line([(sx + sd + 23, sy + sh), (sx + sd + 33, sy + sh)], fill=ACCENT, width=1)
    d.text((sx + sd + 36, sy + sh // 2 - 8), "≈ 110 mm body  est.", font=dim_f, fill=ACCENT)

    d.text((sx, sy + sh + 48), "≈12° desk tilt (not drawn).  Walls 2.0 mm,  0.3 mm clearance  est.", font=small, fill=PENCIL)
    legend = [
        "A  LCD stack  est. 5–8 mm, ledge, 4× M2;",
        "    starts below the 15 mm keep-out",
        "B  DevKitC-1 slotted clips (no holes).",
        "    Antenna at the pin-1 (top) end in the",
        "    ≥ 15 mm  est. keep-out; nothing over",
        "    or under it.  Stack  est. 11–13 mm.",
        "    No metallic paint or filament near it.",
        "C  LiPo 56×56×5.8, from 28 mm, clear of",
        "    the keep-out;  est. +1–2 mm swell",
        "D  PowerBoost 1000C, USB-A unsoldered",
        "E  Oval speaker, sealed back volume",
    ]
    for i_l, line in enumerate(legend):
        d.text((sx, sy + sh + 68 + i_l * 15), line, font=small, fill=PENCIL)

    # =====================================================================
    # REAR  (the lid)
    # =====================================================================
    rx = sx + sd + 210
    ry = fy
    rw, rh = BW * S, BH * S  # 350 x 460
    d.text((rx, ry - 86), "Rear  (lid)", font=h2, fill=INK)
    rr(d, (rx, ry, rx + rw, ry + rh), radius=32, outline=INK, width=3, fill=FILL)

    # 4 M3 screw heads — top pair sits below the 15 mm keep-out, not in the top corners
    m3_top = ry + KEEP * S + 18
    for px, py in (
        (rx + 16, m3_top),
        (rx + rw - 16, m3_top),
        (rx + 16, ry + rh - 16),
        (rx + rw - 16, ry + rh - 16),
    ):
        d.ellipse((px - 7, py - 7, px + 7, py + 7), outline=INK, width=1)
        d.ellipse((px - 2, py - 2, px + 2, py + 2), fill=INK)
    d.text((rx + 28, m3_top - 18), "M3  (4×, into heat-set inserts, below keep-out)", font=small, fill=PENCIL)

    # Keep-out band at the top of the lid (antenna lives in the top, nothing over it)
    d.rectangle((rx + 8, ry + 4, rx + rw - 8, ry + KEEP * S), fill=KO_FILL)
    hatch_box(d, (rx + 8, ry + 4, rx + rw - 8, ry + KEEP * S), KO, step=12)
    dashed_rect(d, (rx + 8, ry + 4, rx + rw - 8, ry + KEEP * S), KO, width=2, dash=8, gap=5)
    d.text((rx + 20, ry + 8), "antenna keep-out  ≥ 15 mm  est.  ·  nothing over / under", font=small, fill=KO)

    # vents near DevKit / PowerBoost, not into speaker or mic, not in the keep-out
    for i in range(5):
        vx = rx + 30 + i * 24
        vy = ry + KEEP * S + 36
        d.rounded_rectangle((vx, vy, vx + 16, vy + 5), radius=2, outline=INK, width=1)
    d.text((rx + 16, ry + KEEP * S + 20), "vents  (DevKit + 1000C; not into speaker or mic)", font=small, fill=PENCIL)

    # speaker grille: many small 1.0–1.5 mm holes, 20–30% open, over 30x20
    gx, gy, gw, gh = rx + (rw - 30 * S) // 2, ry + rh - 18 * S - 20 * S, 30 * S, 20 * S
    d.ellipse((gx, gy, gx + gw, gy + gh), outline=INK, width=2)
    # grid of small holes
    for row in range(7):
        for col in range(11):
            hx = gx + 8 + col * 6
            hy = gy + 8 + row * 6
            # stay inside the ellipse roughly
            cx, cy = gx + gw / 2, gy + gh / 2
            if ((hx - cx) / (gw / 2 - 4)) ** 2 + ((hy - cy) / (gh / 2 - 4)) ** 2 <= 1:
                d.ellipse((hx - 1, hy - 1, hx + 1, hy + 1), fill=INK)
    d.text((rx + 16, gy - 18), "grille  30×20  ·  holes  est. Ø 1.0–1.5  ·  20–30 % open", font=small, fill=PENCIL)

    # Charge micro-USB (PowerBoost) — left
    u1x, uy = rx + 16, ry + rh - 14 * S
    d.rounded_rectangle((u1x, uy, u1x + 10 * S, uy + 6 * S), radius=3, outline=INK, width=2, fill=PAPER)

    # DevKit service opening — swappable plate, sized for USB-C
    u2x = rx + 16 + 12 * S + 12
    d.rounded_rectangle((u2x, uy - 4, u2x + 18 * S, uy + 6 * S + 4), radius=4, outline=ACCENT, width=2, fill=PAPER)
    # two port ghosts inside the plate
    d.rounded_rectangle((u2x + 6, uy + 4, u2x + 6 + 12 * 3, uy + 4 + 5 * S), radius=2, outline=INK, width=1)
    d.rounded_rectangle((u2x + 48, uy + 4, u2x + 48 + 12 * 3, uy + 4 + 5 * S), radius=2, outline=INK, width=1)
    d.text((u2x + 4, uy + 8), "service plate", font=small, fill=ACCENT)

    # recessed slide switch
    swx, swy = rx + rw - 18 * S, ry + rh - 26 * S
    d.rounded_rectangle((swx, swy, swx + 12 * S, swy + 8 * S), radius=3, outline=INK, width=2, fill=SHELL)
    d.rectangle((swx + 6, swy + 8, swx + 20, swy + 8 * S - 8), fill=INK)
    d.text((swx + 12 * S + 8, swy + 2), "EN", font=small, fill=PENCIL)

    # LED pipes (jewels; the label sits by the charge port so it clears BOOT/RST)
    d.ellipse((rx + rw // 2 - 4, ry + rh - 8 * S - 4, rx + rw // 2 + 4, ry + rh - 8 * S + 4), outline=INK, width=1, fill=SOFT)
    d.text((rx + 16, ry + rh - 8 * S - 8), "Y/G/R pipes", font=small, fill=PENCIL)

    # BOOT and RST pin-access holes, Ø 2 mm est., just above the service plate
    boot_x = u2x + 16
    rst_x = boot_x + 40
    hole_y = uy - 16
    for hx, label in ((boot_x, "BOOT"), (rst_x, "RST")):
        d.ellipse((hx - 5, hole_y - 5, hx + 5, hole_y + 5), outline=INK, width=2, fill=PAPER)
        d.text((hx - 12, hole_y - 18), label, font=small, fill=PENCIL)
    d.text((boot_x - 4, hole_y - 32), "pin holes  Ø 2 mm  est.  (flashing)", font=small, fill=PENCIL)

    d.text((rx, ry + rh + 8), "Charge: PowerBoost micro-USB.", font=small, fill=PENCIL)
    d.text((rx, ry + rh + 22), "DevKit ×2: USB-C-sized service plate (approved).", font=small, fill=ACCENT)
    d.text((rx, ry + rh + 36), "Confirm on received board.  BOOT / RST pin holes beside it.", font=small, fill=ACCENT)
    d.text((rx, ry + rh + 50), "EN: recessed EN-to-GND power slide (signal only),  est. 10×6×4.", font=small, fill=PENCIL)
    arrow_dim(d, (rx, ry + rh + 98), (rx + rw, ry + rh + 98), "≈ 74 mm  est.", dim_f, axis="h")

    # =====================================================================
    # TOP
    # =====================================================================
    tx, ty = fx, fy + fh + 300
    d.text((tx, ty - 28), "Top", font=h2, fill=INK)
    tw, td = BW * S, BD * S  # 350 x 180
    rr(d, (tx, ty, tx + tw, ty + td), radius=18, outline=INK, width=3, fill=FILL)
    d.line([(tx + 8, ty + 14 * S), (tx + tw - 8, ty + 14 * S)], fill=ACCENT, width=2)
    d.text((tx + 10, ty + 14 * S + 4), "split  (front ↓, lid ↑)", font=small, fill=ACCENT)

    # WROOM antenna at the rear (pin-1), 15 mm keep-out from all metal
    ant_w, ant_d = 25 * S, 8 * S
    ant_x = tx + (tw - ant_w) // 2
    ant_y = ty + 6
    ko = KEEP * S
    k0x, k0y = max(tx + 6, ant_x - ko), ty + 4
    k1x, k1y = min(tx + tw - 6, ant_x + ant_w + ko), min(ty + td - 6, ant_y + ant_d + ko)
    d.rectangle((k0x, k0y, k1x, k1y), fill=KO_FILL)
    hatch_box(d, (k0x, k0y, k1x, k1y), KO, step=10)
    dashed_rect(d, (k0x, k0y, k1x, k1y), KO, width=2, dash=8, gap=5)
    d.rectangle((ant_x, ant_y, ant_x + ant_w, ant_y + ant_d), outline=KO, width=2)
    d.text((ant_x + 4, ant_y + 2), "WROOM ant.", font=small, fill=KO)

    # mic at the front-left, below/offset from the keep-out
    mxp, myp = tx + 10 * S, ty + td - 6 * S
    d.ellipse((mxp - 3, myp - 3, mxp + 3, myp + 3), fill=INK)
    d.text((mxp + 8, myp - 8), "mic port  (front-left, offset)", font=small, fill=PENCIL)
    d.text((tx + tw // 2 - 16, ty + td + 6), "front", font=small, fill=DIM)
    d.text((tx + tw // 2 - 14, ty - 16), "rear", font=small, fill=DIM)
    d.rectangle((tx + 16, ty - 2, tx + 16 + 10 * S, ty + 6), outline=INK, width=1, fill=PAPER)
    d.text((tx + 20 + 10 * S, ty - 2), "charge", font=small, fill=PENCIL)
    d.text((tx + 8, ty + td - 18), "button is on the front, not on the top", font=small, fill=PENCIL)
    arrow_dim(d, (tx, ty + td + 28), (tx + tw, ty + td + 28), "≈ 74 mm  est.", dim_f, axis="h")
    d.text((tx, ty + td + 52), "Antenna keep-out  ≥ 15 mm  est. from all metal.", font=small, fill=KO)
    d.text((tx, ty + td + 66), "No metallic paint or filament; nothing over or under it.", font=small, fill=KO)
    d.line([(tx + tw + 20, ty), (tx + tw + 20, ty + td)], fill=ACCENT, width=1)
    d.line([(tx + tw + 15, ty), (tx + tw + 25, ty)], fill=ACCENT, width=1)
    d.line([(tx + tw + 15, ty + td), (tx + tw + 25, ty + td)], fill=ACCENT, width=1)
    d.text((tx + tw + 28, ty + td // 2 - 8), "≈ 36 mm  est.", font=dim_f, fill=ACCENT)

    # =====================================================================
    # STACK + FDM + SOURCES
    # =====================================================================
    ex0, ey0 = 1540, 118
    d.text((ex0, ey0 - 26), "Stacked order  (front → back)", font=h2, fill=INK)
    layers = [
        ("1  Button cap + plunger", "6×6×5 mm tactile on the front, below the keep-out, hard stop"),
        ("2  Front shell", "2 mm walls, AA window + ledge, mic channel, M3 bosses"),
        ("3  SparkFun LCD-27501", "PCBA 36.00×63.20  ·  AA 30.60×40.80  ·  4× M2"),
        ("4  INMP441 + foam", "At the 1.0–2.0 mm port  ·  breakout  est. 14–16×20–22×3"),
        ("5  ESP32-S3-DevKitC-1 N16R8", "62.74×25.40  ·  slotted clips  ·  antenna at top in the 15 mm keep-out"),
        ("6  MAX98357A amp", "18.00×18.00, R1  ·  printed pocket  ·  Ø 0.9, not M2"),
        ("7  PowerBoost 1000C  ADA2465", "PCB  est. 22.86×36.2  ·  2× M2  ·  USB-A left unsoldered"),
        ("8  LiPo  3.7 V 2000 mAh  CE04378", "56×56×5.8  ·  pocket + est. +1–2 mm swell  ·  JST relief"),
        ("9  Oval speaker  ADA3923", "30×20×5  ·  printed pocket, no screws  ·  sealed back volume"),
        ("10  Rear lid", "Grille, vents, charge micro-USB, service plate, BOOT/RST holes, EN slide, M3"),
    ]
    box_w, box_h, step = 800, 52, 58
    for i, (name, note) in enumerate(layers):
        y = ey0 + i * step
        fill = FILL if i % 2 == 0 else SHELL
        rr(d, (ex0, y, ex0 + box_w, y + box_h), radius=10, outline=INK, width=2, fill=fill)
        d.text((ex0 + 12, y + 6), name, font=h2, fill=INK)
        d.text((ex0 + 12, y + 28), note, font=body, fill=PENCIL)
        if i < len(layers) - 1:
            d.line([(ex0 + 22, y + box_h), (ex0 + 22, y + step)], fill=ACCENT, width=1)

    fy0 = ey0 + 10 * step + 14
    rr(d, (ex0, fy0, ex0 + 800, fy0 + 248), radius=12, outline=DIM, width=1, fill=(238, 233, 224))
    d.text((ex0 + 14, fy0 + 8), "FDM notes  (home printer,  est.  0.4 mm nozzle / 0.2 mm layer)", font=h2, fill=INK)
    fdm = [
        "• Front shell: print on the front face. Window and ledge are steps; no supports.",
        "• Rear lid: print on the outer rear face so the grille holes stand vertical; no supports.",
        "• Walls 2.0 mm. Mating faces 0.3 mm clearance  est.  and a 1 mm rabbet.",
        "• Case halves: 4× M3 heat-set inserts in the front shell, screws from the lid.",
        "• LCD: 4× M2 through Ø 2.00 into inserts (not into the glass). PowerBoost: 2× M2.",
        "• No M2.5 in the kit. DevKit has no holes — slotted clips / shims, parametric until caliper.",
        "• Antenna keep-out ≥ 15 mm est. from all metal. No metallic paint or filament; nothing over or under it.",
        "• Chamfer the USB openings and the button tunnel. Cap has a hard stop so it cannot rip the switch.",
        "• Speaker back-volume is sealed; vents stay out of it and out of the mic channel.",
    ]
    for i, line in enumerate(fdm):
        d.text((ex0 + 14, fy0 + 34 + i * 22), line, font=body, fill=PENCIL)

    ay0 = fy0 + 264
    rr(d, (ex0, ay0, ex0 + 800, ay0 + 510), radius=12, outline=DIM, width=1, fill=(238, 233, 224))
    d.text((ex0 + 14, ay0 + 8), "Parts from Sage's dimensions.md  /  spec-v2    (est. = estimated)", font=h2, fill=INK)
    notes = [
        "Board: ESP32-S3-DevKitC-1 N16R8, PCB 62.74 × 25.40 (Espressif). No mounting holes. Two USB",
        "    receptacles on the bottom short edge, centres  est.  6.0 and 19.4 from a long edge. Official",
        "    v1.1 is Micro-USB; Phipps may ship USB-C — service plate is sized for USB-C, confirm on",
        "    the received board. Stack  est.  11–13 mm with headers. Antenna at the pin-1 (top) end in a",
        "    ≥ 15 mm  est. keep-out from all metal; no metallic paint or filament; nothing over or under it.",
        "    Rear Ø 2 mm  est.  pin-access holes for BOOT and RST (flashing).",
        "LCD: SparkFun LCD-27501 / ZJY200S0800TG01. PCBA 36.00 × 63.20, glass 35.70 × 51.20 × 2.20,",
        "    AA 30.60 × 40.80, 4× Ø 2.00 holes on 30.00 × 57.20 centres. Stack  est.  5–8 mm. Tolerance ±0.20.",
        "Mic: TDK INMP441 chip 4.72 × 3.76 × 1.0, bottom port. Breakout (CE10259)  est.  14–16 × 20–22 × 3;",
        "    measure on arrival. Port Ø 1.0–2.0, short sealed channel, open-cell foam only.",
        "Amp: MAX98357A DFR0954, 18.00 × 18.00, R1, 1.60 thick, 7.10 at the PH2.0. Printed pocket.",
        "Speaker: ADA3923, 30 × 20 × 5, no bosses. Grille  est.  Ø 1.0–1.5, 20–30 % open, shallow front.",
        "LiPo: Core CE04378 3.7 V 2000 mAh, 56 × 56 × 5.8, JST-PH. Pocket  est.  +1–2 mm swell, no crush.",
        "PowerBoost 1000C ADA2465: assembled 23 × 45 × 10 with USB-A — leave the jack unsoldered.",
        "    PCB  est.  22.86 × 36.2,  est.  7–8 thick with micro-USB. Charge on that micro-USB. 2× M2  est.",
        "Slide (Pololu 1408) recessed,  est.  10 × 6 × 4; EN-to-GND power slide (signal only).",
        "Tactile 6.0 × 6.0 × 5.0 on the front, below the keep-out, travel  est.  0.25.",
        "Overall  ≈ 74 × 110 × 36 mm  (W × H × D),  est., derived from the parts above.",
        "M2/M3 screws are not in the heat-set kit — use a pack on the bench or add one at checkout.",
    ]
    for i, line in enumerate(notes):
        d.text((ex0 + 14, ay0 + 34 + i * 22), line, font=body, fill=PENCIL)

    d.text(
        (48, 1930),
        "Desktop Buddy  ·  ESP32-S3 FDM concept, pending parts in hand  ·  not a manufacturing drawing  ·  2026-12-02  ·  "
        "Pico W sketch kept as enclosure-concept-picow.png",
        font=small,
        fill=DIM,
    )
    return im


def make_enclosure_esp_only() -> Image.Image:
    """FDM two-part shell from Sage's spec-v4-esp-only.md case brief (2 Dec 2026)."""
    im = Image.new("RGB", (2400, 1680), PAPER)
    d = ImageDraw.Draw(im)
    title_f = font(FONT_BOLD, 28)
    h2 = font(FONT_BOLD, 18)
    body = font(FONT_SANS, 14)
    small = font(FONT_SANS, 12)
    dim_f = font(FONT_SANS, 12)

    d.text((48, 18), "Desktop Buddy  —  ESP-only enclosure concept  (XIAO ESP32-S3 Plus, FDM)", font=title_f, fill=INK)
    d.text((48, 52), "CONCEPT, PENDING PARTS IN HAND.    From Sage's spec-v4-esp-only.md case brief (2 Dec 2026).    Two-part shell (front bezel + rear shell).    Scale 6 px / mm.", font=body, fill=DIM)
    d.text((48, 70), "Drawn upright; rear tilted ~10° or a flat foot.    LCD figures assume the existing panel matches dimensions.md — the user is re-measuring.    est.  = Sage EST / ASSUMPTION.", font=body, fill=DIM)

    S = 6
    # Sage §8: Outer ≈ 60 W × 80 H × 30 D mm (EST)
    BW, BH, BD = 60, 80, 30
    TOP_BEZEL = 9  # body top to window; LCD sits high
    KO = (180, 80, 60)
    KO_FILL = (232, 214, 200)
    FILL = (236, 230, 220)
    SHELL = (226, 220, 208)
    CAVITY = (200, 210, 208)
    BATT = (196, 186, 164)
    XIAO_C = (180, 198, 196)
    GASKET = (160, 150, 140)

    # =====================================================================
    # FRONT
    # =====================================================================
    fx, fy = 80, 155
    fw, fh = BW * S, BH * S  # 360 x 480
    d.text((fx, fy - 36), "Front", font=h2, fill=INK)

    rr(d, (fx, fy, fx + fw, fy + fh), radius=28, outline=INK, width=3, fill=FILL)

    # 6 mm tact cap on the top edge, slightly right of centre (mic is centred on the front)
    cap_w, cap_h = 8 * S, 4 * S
    cap_x = fx + fw // 2 + 8 * S
    cap_y = fy - 10
    rr(d, (cap_x, cap_y, cap_x + cap_w, cap_y + cap_h + 6), radius=5, outline=INK, width=2, fill=SOFT)

    # LCD window 31 x 41, high
    ww, wh = 31 * S, 41 * S
    wx = fx + (fw - ww) // 2
    wy = fy + TOP_BEZEL * S
    # PCB 36.00 x 63.20; glass at the top of the PCB, AA centred on the glass
    mw, mh = int(36.00 * S), int(63.20 * S)
    # window = AA + 0.4, so window top is 0.2 mm above AA; AA is 5.2 mm down the glass
    pcb_top = wy - int((5.2 - 0.2) * S)
    mx = fx + (fw - mw) // 2
    my = pcb_top
    rr(d, (mx, my, mx + mw, my + mh), radius=3, outline=DIM, width=1)
    aw, ah = int(30.60 * S), int(40.80 * S)
    ax = wx + (ww - aw) // 2
    ay = wy + int(0.2 * S)
    rr(d, (ax, ay, ax + aw, ay + ah), radius=3, outline=INK, width=2, fill=SCREEN)

    # Peek eyes
    eye_w, eye_h, gap = 52, 64, 14
    esx = ax + (aw - (eye_w * 2 + gap)) // 2
    esy = ay + (ah - eye_h) // 2
    for i_eye in range(2):
        ex = esx + i_eye * (eye_w + gap)
        rr(d, (ex, esy, ex + eye_w, esy + eye_h), radius=14, fill=(232, 228, 216))
        pcx, pcy, pr = ex + eye_w // 2, esy + eye_h // 2, 14
        d.ellipse((pcx - pr, pcy - pr, pcx + pr, pcy + pr), fill=SCREEN)

    # Four M2 posts, centres 30.00 x 57.20, inset 3.00 from each PCBA edge
    hx0 = mx + int(3.00 * S)
    hy0 = my + int(3.00 * S)
    hdx, hdy = int(30.00 * S), int(57.20 * S)
    for ix, iy in ((0, 0), (hdx, 0), (0, hdy), (hdx, hdy)):
        cx, cy = hx0 + ix, hy0 + iy
        d.ellipse((cx - 5, cy - 5, cx + 5, cy + 5), outline=ACCENT, width=1)
        d.ellipse((cx - 2, cy - 2, cx + 2, cy + 2), outline=ACCENT, width=1)

    # Mic pinhole Ø1.5, top-front, centred above the screen
    pin_x, pin_y = fx + fw // 2, fy + int(4.5 * S)
    pin_r = max(2, int(0.75 * S))
    d.ellipse((pin_x - pin_r, pin_y - pin_r, pin_x + pin_r, pin_y + pin_r), fill=INK)

    lx = fx + fw + 16
    d.line([(mx + mw, wy + 8), (lx - 6, wy + 8)], fill=PENCIL, width=1)
    d.text((lx, wy + 0), "SparkFun LCD-27501", font=small, fill=PENCIL)
    d.text((lx, wy + 14), "window  31 × 41  (AA + 0.4)", font=small, fill=PENCIL)
    d.text((lx, wy + 28), "AA  30.60 × 40.80", font=small, fill=PENCIL)
    d.text((lx, wy + 42), "PCBA  36.00 × 63.20", font=small, fill=PENCIL)
    d.text((lx, wy + 56), "glass  35.70 × 51.20 × 2.20", font=small, fill=PENCIL)
    d.text((lx, wy + 70), "LCD high; stack  ~6 mm", font=small, fill=PENCIL)
    d.text((lx, wy + 84), "re-measure vs dimensions.md", font=small, fill=KO)

    d.text((lx, my + mh - 34), "4× M2 posts  Ø 2.00", font=small, fill=ACCENT)
    d.text((lx, my + mh - 20), "centres  30.00 × 57.20", font=small, fill=ACCENT)

    d.text((fx + 12, fy + fh - 22), "chin  ≈ 13 mm   USB-C centred on the bottom", font=small, fill=PENCIL)

    arrow_dim(d, (fx, fy + fh + 28), (fx + fw, fy + fh + 28), "≈ 60 mm wide  est.", dim_f, axis="h")
    d.text((fx, fy + fh + 46), "Mic pinhole  Ø 1.5, top-front, centred above the screen,  ≥ 10 mm from the speaker.", font=small, fill=PENCIL)
    d.text((fx, fy + fh + 60), "6 mm tact on the top edge, printed cap  ·  wake / alarm stop.", font=small, fill=PENCIL)

    dim_x = fx - 16
    d.line([(dim_x, fy), (dim_x, fy + fh)], fill=ACCENT, width=1)
    d.line([(dim_x - 5, fy), (dim_x + 5, fy)], fill=ACCENT, width=1)
    d.line([(dim_x - 5, fy + fh), (dim_x + 5, fy + fh)], fill=ACCENT, width=1)
    mid_y = (fy + fy + fh) // 2
    d.text((6, mid_y - 16), "≈ 80 mm", font=dim_f, fill=ACCENT)
    d.text((6, mid_y + 0), "tall  est.", font=dim_f, fill=ACCENT)

    # =====================================================================
    # SIDE  (section)
    # =====================================================================
    sx = fx + fw + 230
    sy = fy
    sd, sh = BD * S, BH * S  # 180 x 480
    d.text((sx, sy - 36), "Side  (section, shown upright)", font=h2, fill=INK)

    # Front bezel is thin (2 mm wall + ~6 mm LCD pocket); rear shell holds the rest.
    # Split just behind the LCD, ≈ 8 mm from the front.
    split = sx + 8 * S
    rr(d, (sx, sy, sx + sd, sy + sh), radius=14, outline=INK, width=3, fill=FILL)
    d.line([(split, sy + 8), (split, sy + sh - 8)], fill=ACCENT, width=2)
    d.text((split + 4, sy + 8 + 10 * S), "split", font=small, fill=ACCENT)

    d.line([(sx + 2 * S, sy + 4), (sx + 2 * S, sy + sh - 4)], fill=DIM, width=1)
    d.line([(sx + sd - 2 * S, sy + 4), (sx + sd - 2 * S, sy + sh - 4)], fill=DIM, width=1)

    # Antenna on the inside of the top rear wall (plastic)
    ant_box = (sx + sd - 2 * S - 4, sy + 4, sx + sd - 4, sy + 8 * S)
    d.rectangle(ant_box, fill=KO_FILL)
    hatch_box(d, ant_box, KO, step=8)
    dashed_rect(d, ant_box, KO, width=2, dash=6, gap=4)
    d.text((sx + sd + 10, sy + 6), "antenna", font=small, fill=KO)
    d.text((sx + sd + 10, sy + 20), "stick-on,", font=small, fill=KO)
    d.text((sx + sd + 10, sy + 34), "top rear wall", font=small, fill=KO)

    # LCD ~6 mm, starts high
    lcd_t = 6 * S
    lcd_y0, lcd_h = my, mh  # same vertical placement as the front
    d.rectangle((sx + 2 * S, lcd_y0, sx + 2 * S + lcd_t, lcd_y0 + lcd_h), fill=SCREEN, outline=INK)
    d.text((sx + 2 * S + 2, lcd_y0 + 8), "LCD", font=small, fill=(240, 240, 240))
    d.text((sx + 2 * S + 2, lcd_y0 + 22), "A", font=small, fill=(240, 240, 240))

    # Battery 51 x 34 x 6, flat behind the LCD, on a 1 mm lip; ≥5 mm from the antenna
    lipo_t, lipo_h = 6 * S, 34 * S
    lipo_x = sx + 2 * S + lcd_t + int(1 * S)  # 1 mm lip
    lipo_y = sy + 12 * S  # 12 mm from the top: 8 mm antenna band + ≥5 mm, minus overlap of the band
    # antenna occupies the top rear ~8 mm; 12 mm start gives ≥4 mm in Y plus the pack is forward of the rear wall
    # Sage: keep ≥5 mm from the XIAO antenna (the stick-on at the top rear). Start at 13 mm to be safe.
    lipo_y = sy + 13 * S
    d.rectangle((lipo_x, lipo_y, lipo_x + lipo_t, lipo_y + lipo_h), fill=BATT, outline=INK, width=2)
    d.text((lipo_x + 2, lipo_y + 8), "C", font=small, fill=INK)
    d.text((lipo_x + 2, lipo_y + 22), "LiPo", font=small, fill=INK)

    # Electronics plane ~10 mm at the rear: XIAO lower, speaker against the rear wall
    # Speaker 5 mm thick, facing the bottom-rear grille
    sp_h, sp_t = 20 * S, 5 * S
    sp_x = sx + sd - 2 * S - sp_t
    sp_y = sy + sh - 8 * S - sp_h
    d.rounded_rectangle(
        (sp_x - 6, sp_y - 4, sx + sd - 2 * S + 2, sp_y + sp_h + 4),
        radius=5, outline=INK, width=1, fill=CAVITY,
    )
    d.rectangle((sp_x, sp_y, sp_x + sp_t, sp_y + sp_h), outline=INK, width=2, fill=SOFT)
    # gasket ring hint
    d.rectangle((sp_x + sp_t - 2, sp_y + 8, sx + sd - 2, sp_y + sp_h - 8), outline=GASKET, width=2)
    d.text((sp_x - 12, sp_y + 4), "E", font=small, fill=INK)

    # XIAO in the lower-back electronics plane, USB-C down
    xiao_t, xiao_h = 5 * S, 21 * S
    xiao_x = sx + 2 * S + lcd_t + lipo_t + int(2 * S)
    # keep it in the rear plane; if that overshoots, slide it left against the battery
    xiao_x_max = sp_x - xiao_t - 2
    if xiao_x > xiao_x_max:
        xiao_x = max(lipo_x + lipo_t + 2, xiao_x_max)
    xiao_y = sy + sh - 2 * S - xiao_h
    d.rectangle((xiao_x, xiao_y, xiao_x + xiao_t, xiao_y + xiao_h), fill=XIAO_C, outline=ACCENT, width=2)
    d.text((xiao_x + 2, xiao_y + 6), "B", font=small, fill=ACCENT)

    # USB-C out the bottom edge, centred in the front view; here it leaves the bottom
    d.rectangle((xiao_x - 2, sy + sh - 2, xiao_x + xiao_t + 4, sy + sh + 8), outline=INK, width=2, fill=PAPER)
    d.text((sx + sd + 10, sy + sh - 18), "USB-C", font=small, fill=PENCIL)
    d.text((sx + sd + 10, sy + sh - 4), "11 × 5 cutout", font=small, fill=PENCIL)
    d.text((sx + sd + 10, sy + sh + 10), "centred,", font=small, fill=PENCIL)
    d.text((sx + sd + 10, sy + sh + 24), "1 mm flare", font=small, fill=PENCIL)

    # 6 mm button on the top edge
    rr(d, (sx + 2 * S, sy - 10, sx + 2 * S + 6 * S, sy + 8), radius=4, outline=INK, width=2, fill=SOFT)

    # slide switch, right wall, lower third — this side
    sw_y = sy + int(BH * 2 / 3 * S)  # lower third starts ~53 mm
    d.rounded_rectangle((sx + sd - 6, sw_y, sx + sd + 8, sw_y + 15 * S), radius=3, outline=INK, width=2, fill=SHELL)
    d.rectangle((sx + sd - 2, sw_y + 10, sx + sd + 4, sw_y + 15 * S - 10), fill=INK)
    d.text((sx + sd + 10, sw_y + 8), "slide", font=small, fill=PENCIL)
    d.text((sx + sd + 10, sw_y + 22), "15 × 5 slot", font=small, fill=PENCIL)
    d.text((sx + sd + 10, sw_y + 36), "BAT+ lead", font=small, fill=PENCIL)
    d.text((sx + sd + 10, sw_y + 50), "≤ 2 mm proud", font=small, fill=PENCIL)

    # optional small flat foot
    d.polygon(
        [(sx - 2, sy + sh), (sx + 16, sy + sh + 8), (sx + sd - 8, sy + sh + 8), (sx + sd + 2, sy + sh)],
        outline=DIM,
    )
    d.text((sx, sy + sh + 12), "flat foot  (or rear tilted ~10°)", font=small, fill=DIM)

    arrow_dim(d, (sx, sy + sh + 48), (sx + sd, sy + sh + 48), "≈ 30 mm deep  est.", dim_f, axis="h")
    d.line([(sx + sd + 86, sy), (sx + sd + 86, sy + sh)], fill=ACCENT, width=1)
    d.line([(sx + sd + 81, sy), (sx + sd + 91, sy)], fill=ACCENT, width=1)
    d.line([(sx + sd + 81, sy + sh), (sx + sd + 91, sy + sh)], fill=ACCENT, width=1)
    d.text((sx + sd + 94, sy + sh // 2 - 8), "≈ 80 mm  est.", font=dim_f, fill=ACCENT)

    legend = [
        "A  LCD stack  ~6 mm (incl. pins/wires),",
        "    ledge, 4× M2 posts; LCD high",
        "B  XIAO ESP32-S3 Plus  21 × 17.8,",
        "    lower-back. USB-C down, centred.",
        "    Onboard LiPo charger  ~100 mA.",
        "C  LiPo  CE04377  51 × 34 × 6, 1100 mAh,",
        "    on a 1 mm lip + foam tape;",
        "    ≥ 5 mm from the antenna",
        "D  MAX98357A  18.00 × 18.00, beside",
        "    the speaker, not in the gasketed volume",
        "E  Oval speaker  ADA3923  30 × 20 × 5,",
        "    faces a gasketed bottom-rear grille",
        "    ~20 × 12,  Ø 1.5 hole array",
        "Walls 2.0 mm.  No vents  (heat < 1 W).",
        "Inserts (M2/M3) are in the rear shell.",
    ]
    for i_l, line in enumerate(legend):
        d.text((sx, sy + sh + 70 + i_l * 15), line, font=small, fill=PENCIL)

    # =====================================================================
    # REAR  (shell, exterior + ghosted internals)
    # =====================================================================
    rx = sx + sd + 210
    ry = fy
    rw, rh = BW * S, BH * S  # 360 x 480
    d.text((rx, ry - 36), "Rear  (shell)", font=h2, fill=INK)
    rr(d, (rx, ry, rx + rw, ry + rh), radius=28, outline=INK, width=3, fill=FILL)

    # Stick-on antenna on the inside of the top rear wall + cable slot
    d.rectangle((rx + 8, ry + 4, rx + rw - 8, ry + 8 * S), fill=KO_FILL)
    hatch_box(d, (rx + 8, ry + 4, rx + rw - 8, ry + 8 * S), KO, step=10)
    dashed_rect(d, (rx + 8, ry + 4, rx + rw - 8, ry + 8 * S), KO, width=2, dash=6, gap=4)
    d.text((rx + 16, ry + 8), "antenna  (stick-on, inside top rear wall)", font=small, fill=KO)
    d.text((rx + 16, ry + 24), "plastic only  ·  away from battery and speaker magnet", font=small, fill=KO)
    # cable slot
    slot_x = rx + 16
    slot_y = ry + 8 * S - 2
    d.rounded_rectangle((slot_x, slot_y, slot_x + 16 * S, slot_y + 8), radius=2, outline=KO, width=1, fill=PAPER)

    # 4 M3 into heat-set inserts in the rear shell, below the antenna band
    m3_top = ry + 8 * S + 18
    for px, py in (
        (rx + 18, m3_top),
        (rx + rw - 18, m3_top),
        (rx + 18, ry + rh - 16),
        (rx + rw - 18, ry + rh - 16),
    ):
        d.ellipse((px - 7, py - 7, px + 7, py + 7), outline=INK, width=1)
        d.ellipse((px - 2, py - 2, px + 2, py + 2), fill=INK)

    # ghost battery 51 x 34, ≥5 mm below the antenna band (band is 8 mm; 13 mm start)
    batt_w, batt_h = 51 * S, 34 * S
    batt_rx = rx + (rw - batt_w) // 2
    batt_ry = ry + 13 * S
    dashed_rect(d, (batt_rx, batt_ry, batt_rx + batt_w, batt_ry + batt_h), DIM, width=1, dash=5, gap=4)
    d.text((batt_rx + 8, batt_ry + 8), "LiPo  CE04377  51 × 34 × 6", font=small, fill=DIM)
    d.text((batt_rx + 8, batt_ry + 22), "1100 mAh  ·  ≥ 5 mm from antenna", font=small, fill=DIM)
    d.text((batt_rx + 8, batt_ry + 36), "1 mm lip + foam tape", font=small, fill=DIM)

    # speaker grille at the bottom-rear: ~20 x 12, Ø1.5 hole array, gasket
    gww, ghh = 20 * S, 12 * S
    # speaker slightly left of centre so the amp can sit to its right
    gx = rx + (rw - (30 * S + 8 + 18 * S)) // 2
    gy = ry + rh - 10 * S - ghh
    # gasket ring around the grille
    d.rounded_rectangle((gx - 6, gy - 6, gx + gww + 6, gy + ghh + 6), radius=6, outline=GASKET, width=2)
    d.rounded_rectangle((gx, gy, gx + gww, gy + ghh), radius=4, outline=INK, width=2)
    for row in range(5):
        for col in range(9):
            hx = gx + 10 + col * 12
            hy = gy + 8 + row * 12
            if gx + 6 < hx < gx + gww - 6 and gy + 6 < hy < gy + ghh - 6:
                d.ellipse((hx - 2, hy - 2, hx + 2, hy + 2), fill=INK)
    # speaker outline (30 x 20) ghosted around the smaller grille
    sp_rx = gx + gww // 2 - 15 * S
    sp_ry = gy + ghh // 2 - 10 * S
    dashed_rect(d, (sp_rx, sp_ry, sp_rx + 30 * S, sp_ry + 20 * S), PENCIL, width=1, dash=5, gap=4)

    # amp beside the speaker (to the right)
    amp_s = 18 * S
    amp_rx = sp_rx + 30 * S + 8
    amp_ry = sp_ry + 4
    dashed_rect(d, (amp_rx, amp_ry, amp_rx + amp_s, amp_ry + amp_s), PENCIL, width=1, dash=5, gap=4)
    d.text((amp_rx + 6, amp_ry + 8), "D  amp", font=small, fill=PENCIL)
    d.text((amp_rx + 6, amp_ry + 22), "18 × 18", font=small, fill=PENCIL)

    # XIAO lower-back, USB-C centred on the bottom edge
    xiao_rw, xiao_rh = int(17.8 * S), 21 * S
    xiao_rx = rx + (rw - xiao_rw) // 2
    xiao_ry = ry + rh - 2 * S - xiao_rh
    # don't draw a full dashed board over the grille — just a centred hint at the bottom
    # The board stands behind / in front of the speaker in Z. Show only the USB end.
    usb_w, usb_h = 11 * S, 5 * S
    usb_cx = rx + rw // 2
    d.rounded_rectangle(
        (usb_cx - usb_w // 2, ry + rh - 4, usb_cx + usb_w // 2, ry + rh + 6),
        radius=3, outline=INK, width=2, fill=PAPER,
    )

    # optional reset pinhole, back, if there's room — left of the lower M3, clear of the grille
    rst_px, rst_py = rx + 40, ry + rh - 36
    d.ellipse((rst_px - 3, rst_py - 3, rst_px + 3, rst_py + 3), outline=INK, width=1, fill=PAPER)

    rlx = rx + rw + 16
    d.text((rlx, m3_top - 8), "M3  (4×, inserts", font=small, fill=PENCIL)
    d.text((rlx, m3_top + 6), "in the rear shell)", font=small, fill=PENCIL)
    d.text((rlx, m3_top + 22), "cable slot in the", font=small, fill=KO)
    d.text((rlx, m3_top + 36), "antenna band,  est.", font=small, fill=KO)
    d.text((rlx, m3_top + 50), "~10 cm pigtail", font=small, fill=KO)
    d.text((rlx, gy - 24), "grille  ~20 × 12", font=small, fill=PENCIL)
    d.text((rlx, gy - 10), "Ø 1.5 hole array", font=small, fill=PENCIL)
    d.text((rlx, gy + 4), "gasket ring", font=small, fill=PENCIL)
    d.text((rlx, gy + 18), "speaker  30 × 20 × 5", font=small, fill=PENCIL)
    d.text((rlx, gy + 44), "USB-C  11 × 5,", font=small, fill=PENCIL)
    d.text((rlx, gy + 58), "centred, 1 mm flare", font=small, fill=PENCIL)
    d.text((rlx, rst_py - 8), "optional reset hole", font=small, fill=PENCIL)
    d.text((rlx, rst_py + 6), "BOOT / RST hidden", font=small, fill=PENCIL)

    arrow_dim(d, (rx, ry + rh + 28), (rx + rw, ry + rh + 28), "≈ 60 mm  est.", dim_f, axis="h")

    # =====================================================================
    # BOTTOM  (USB-C centred + switch + bottom-rear grille)
    # =====================================================================
    bx, by = fx, fy + fh + 114
    d.text((bx, by - 28), "Bottom", font=h2, fill=INK)
    bw, bd = BW * S, BD * S  # 360 x 180
    rr(d, (bx, by, bx + bw, by + bd), radius=16, outline=INK, width=3, fill=FILL)
    # Front edge at by+bd, rear at by.
    split_y = by + bd - 8 * S  # split ≈ 8 mm from the front (behind the LCD)
    d.line([(bx + 8, split_y), (bx + bw - 8, split_y)], fill=ACCENT, width=2)
    d.text((bx + 20, split_y - 16), "split  (lid / rear shell ↑, bezel ↓)", font=small, fill=ACCENT)

    # USB-C 11 x 5, centred, in the rear-shell bottom (XIAO is in the lower-back)
    # XIAO thickness 5 mm in the rear electronics plane, near the rear wall.
    # From the rear (by): 2 mm wall + ~2.5 mm to the connector centre.
    usb_cx = bx + bw // 2
    usb_from_rear = 2 + 2.5
    usb_cy = by + int(usb_from_rear * S)
    usbw, usbh = 11 * S, 5 * S
    d.rounded_rectangle(
        (usb_cx - usbw // 2, usb_cy - usbh // 2, usb_cx + usbw // 2, usb_cy + usbh // 2),
        radius=3, outline=INK, width=2, fill=PAPER,
    )
    # 1 mm flare hint
    d.rounded_rectangle(
        (usb_cx - usbw // 2 - 6, usb_cy - usbh // 2 - 4, usb_cx + usbw // 2 + 6, usb_cy + usbh // 2 + 4),
        radius=4, outline=DIM, width=1,
    )
    d.text((bx + 50, usb_cy - 8), "USB-C", font=small, fill=PENCIL)

    # bottom-rear grille also visible on the bottom face, toward the rear
    bgw, bgh = 20 * S, int(5 * S)  # foreshortened 12 mm rear face, show a sliver on the bottom
    # actually the grille is on the rear face, not the bottom face. Don't draw a second grille
    # on the bottom — just a note. (Speaker faces the bottom-rear of the rear wall.)

    # slide switch on the right wall, lower third — visible on the right edge
    swx = bx + bw - 4
    swy = by + bd // 2 - int(7.5 * S)
    d.rounded_rectangle((swx - 8, swy, swx + 6, swy + 15 * S), radius=3, outline=INK, width=2, fill=SHELL)
    d.rectangle((swx - 2, swy + 10, swx + 2, swy + 15 * S - 10), fill=INK)

    d.text((bx + 8, by + 4), "rear", font=small, fill=DIM)
    d.text((bx + 8, by + bd - 18), "front", font=small, fill=DIM)
    arrow_dim(d, (bx, by + bd + 24), (bx + bw, by + bd + 24), "≈ 60 mm  est.", dim_f, axis="h")
    d.line([(bx + bw + 18, by), (bx + bw + 18, by + bd)], fill=ACCENT, width=1)
    d.line([(bx + bw + 13, by), (bx + bw + 23, by)], fill=ACCENT, width=1)
    d.line([(bx + bw + 13, by + bd), (bx + bw + 23, by + bd)], fill=ACCENT, width=1)
    d.text((bx + bw + 26, by + bd // 2 - 8), "≈ 30 mm  est.", font=dim_f, fill=ACCENT)

    d.text((bx, by + bd + 44), "USB-C  11 × 5, centred, 1 mm flare for the overmould.", font=small, fill=PENCIL)
    d.text((bx, by + bd + 58), "Slide: right side, lower third, 15 × 5 slot,  ≤ 2 mm proud.", font=small, fill=PENCIL)
    d.text((bx, by + bd + 72), "In the BAT+ lead.  Off isolates the cell; USB still powers the board.", font=small, fill=PENCIL)
    d.text((bx, by + bd + 86), "Grille is on the rear wall (bottom-rear), not this face.  No vents.", font=small, fill=PENCIL)

    # =====================================================================
    # NOTES column
    # =====================================================================
    ex0, ey0 = 1610, 124
    d.text((ex0, ey0 - 28), "Stacked order  (front → back)    Sage §8", font=h2, fill=INK)
    layers = [
        ("1  Front bezel", "2 mm wall, 31×41 window, mic Ø1.5, 6 mm cap on the top edge"),
        ("2  SparkFun LCD-27501", "PCBA 36.00×63.20  ·  window 31×41  ·  4× M2 posts on 30.0×57.2"),
        ("3  INMP441 + channel", "Pinhole Ø1.5, top-front, centred above the screen  ·  board  est.  ~14×14×3"),
        ("4  LiPo  CE04377  51 × 34 × 6  1100 mAh", "Flat behind the LCD, 1 mm lip + foam tape,  ≥ 5 mm from the antenna"),
        ("5  Electronics plane  ~10 mm", "XIAO lower-back, USB-C down centred  ·  speaker + amp at the bottom-rear"),
        ("6  Rear shell", "Stick-on antenna + cable slot, gasketed grille, M2/M3 inserts, optional reset pinhole"),
    ]
    box_w, box_h, step = 740, 44, 50
    for i, (name, note) in enumerate(layers):
        y = ey0 + i * step
        fill = FILL if i % 2 == 0 else SHELL
        rr(d, (ex0, y, ex0 + box_w, y + box_h), radius=8, outline=INK, width=2, fill=fill)
        d.text((ex0 + 12, y + 4), name, font=h2, fill=INK)
        d.text((ex0 + 12, y + 24), note, font=body, fill=PENCIL)
        if i < len(layers) - 1:
            d.line([(ex0 + 22, y + box_h), (ex0 + 22, y + step)], fill=ACCENT, width=1)

    fy0 = ey0 + 6 * step + 10
    rr(d, (ex0, fy0, ex0 + 740, fy0 + 192), radius=12, outline=DIM, width=1, fill=(238, 233, 224))
    d.text((ex0 + 14, fy0 + 8), "FDM notes  (home printer,  est.  0.4 mm nozzle / 0.2 mm layer)", font=h2, fill=INK)
    fdm = [
        "• Front bezel: print on the front face. Window and ledge are steps; no supports.",
        "• Rear shell: print on the outer rear face so the grille holes stand vertical; no supports.",
        "• Walls 2.0 mm. Mating faces 0.3 mm clearance  est.  and a 1 mm rabbet. Split ≈ 8 mm from the front.",
        "• Heat-set inserts (M2 / M3) live in the rear shell; screws come from the front. No M2.5 in the kit.",
        "• Chamfer the 11 × 5 USB-C cutout and add a 1 mm flare for the plug overmould.",
        "• Speaker volume is gasketed to the grille; no vents  (Sage: heat < 1 W).",
        "• Antenna is a stick-on on the inside of the top rear wall — no metallic paint or filament there.",
    ]
    for i, line in enumerate(fdm):
        d.text((ex0 + 14, fy0 + 32 + i * 22), line, font=body, fill=PENCIL)

    ay0 = fy0 + 208
    rr(d, (ex0, ay0, ex0 + 740, ay0 + 390), radius=12, outline=DIM, width=1, fill=(238, 233, 224))
    d.text((ex0 + 14, ay0 + 8), "Parts from Sage's spec-v4-esp-only.md    (EST / ASSUMPTION marked  est.)", font=h2, fill=INK)
    notes = [
        "Board: Seeed XIAO ESP32-S3 Plus, 21 × 17.8 mm (Seeed). USB-C on a short edge, ~1.5 mm overhang.",
        "    Onboard charger  ~100–110 mA. BAT pads: negative nearest USB-C, positive away — confirm silk.",
        "    8 MB PSRAM, 16 MB flash. Stick-on antenna assumed to ship in the box (Sage ASSUMPTION).",
        "LCD: SparkFun LCD-27501, PCBA 36.00 × 63.20, AA 30.60 × 40.80, holes 30.00 × 57.20 Ø2 M2.",
        "    Window 31 × 41. Stack ~6 mm incl. pins/wires. Assumes the owned panel matches dimensions.md;",
        "    the user is re-measuring. Tolerance ±0.20.",
        "Mic: INMP441 (CE10259). Pinhole Ø 1.5, top-front, centred above the screen,  ≥ 10 mm from the",
        "    speaker. Breakout  est.  ~14 × 14 × 3 (Sage ASSUMPTION).",
        "Amp: MAX98357A DFR0954, 18.00 × 18.00, 7.10 at the PH2.0. Beside the speaker.",
        "Speaker: ADA3923, 30 × 20 × 5. Bottom-rear grille  ~20 × 12, Ø 1.5 array, gasket ring.",
        "LiPo: CE04377, 3.7 V 1100 mAh, 51 × 34 × 6, 21 g, JST-PH, protection. Pigtail POLOLU-1116.",
        "Slide: Pololu 1408, right side lower third, 15 × 5 slot, in the BAT+ lead. Sage flags the 0.3 A",
        "    rating (peaks may exceed it) and notes POLOLU-2810 as a cheap fix if it runs warm.",
        "Button: 6 mm tact on the top edge, 2 mm clearance hole + printed cap; wake / alarm stop.",
        "Overall  ≈ 60 × 80 × 30 mm  (W × H × D),  est.  (Sage §8).  No Pi, no PowerBoost, no DevKitC.",
    ]
    for i, line in enumerate(notes):
        d.text((ex0 + 14, ay0 + 32 + i * 18), line, font=small, fill=PENCIL)

    d.text(
        (48, 1644),
        "Desktop Buddy  ·  ESP-only FDM concept, pending parts in hand  ·  not a manufacturing drawing  ·  2026-12-02  ·  "
        "Sage spec-v4-esp-only.md  ·  DevKitC concept kept as enclosure-concept.png",
        font=small,
        fill=DIM,
    )
    return im


def write_enclosure_esp_only_md() -> None:
    text = """# Desktop Buddy — ESP-only enclosure dimensions

Concept drawing: `enclosure-esp-only.png`. All units mm. Follows Sage's **spec-v4-esp-only.md** case brief (2 December 2026). **est.** means Sage marked EST or ASSUMPTION, or a derived figure. Labelled **concept, pending parts in hand**. Not a manufacturing drawing. The user is re-measuring the existing 2\" LCD against `dimensions.md`.

Peek's rounded front and on-screen eyes are kept. Home FDM, M2/M3 heat-set inserts (no M2.5).

## Overall (Sage §8, est.)

| | |
| --- | --- |
| Outer size (W × H × D) | **≈ 60 × 80 × 30** |
| Walls | 2.0 |
| Split | Two-part: front bezel + rear shell, ≈ 8 from the front (behind the LCD) |
| Stance | Rear tilted ~10° **or** a flat foot (drawn upright, a flat foot is sketched) |
| Fasteners | M2/M3 heat-set inserts in the **rear shell**; screws from the front. 4× M2 posts on the LCD 30.0 × 57.2 pattern. No M2.5. |

How the size is built (Sage): 2 front + LCD ~6 + battery 6 + electronics plane ~10 + 2 rear ⇒ ~26 + slack = **30** deep. Width and height are the brief's 60 × 80, which comfortably wrap the 36 × 63.2 LCD, the 51 × 34 battery, and a centred USB-C.

## Layout (from the case brief)

- **Front:** LCD window **31 × 41** (AA 30.60 × 40.80 + 0.4 clearance), LCD high. 4× M2 posts on **30.0 × 57.2**. Mic pinhole **Ø 1.5**, top-front, centred above the screen, **≥ 10 mm** from the speaker.
- **Button:** one 6 mm tact on the **top edge** (the brief also allows upper-right side; the drawing uses the top edge), 2 mm clearance hole + printed cap, labelled **wake / alarm stop**.
- **Behind the LCD:** LiPo **CE04377, 51 × 34 × 6, 1100 mAh**, flat on a 1 mm lip + foam tape, **≥ 5 mm** from the antenna.
- **Bottom / back-lower:** speaker **ADA3923, 30 × 20 × 5**, facing a **bottom-rear** grille (~20 × 12, Ø 1.5 hole array) with a **gasket ring** so sound does not leak back. MAX98357A (18 × 18) beside it.
- **XIAO:** lower-back, USB-C pointing **down out the bottom edge, centred**. Cutout **11 × 5**, 1 mm flare for the plug overmould. Onboard charger (~100–110 mA). Switch in the **BAT+** lead (cell → switch → BAT pad and amp VIN). Off isolates the cell; USB still powers the board. Pads: negative nearest USB-C, positive away — confirm silk.
- **Antenna:** stick-on, inside the **top rear wall** (plastic, away from the battery and the speaker magnet). Cable slot for the pigtail (**est.** ~10 cm). Sage ASSUMPTION: a small stick-on antenna ships in the box.
- **Switch:** right side, **lower third**, **15 × 5** slot, cap protrudes ≤ 2 mm. Pololu 1408. Sage already flags the 0.3 A rating and notes POLOLU-2810 as a fix if it runs warm.
- **BOOT / RST:** not exposed. A small **optional reset pinhole** is shown on the back, as the brief allows if there is room.
- **No vents** (heat < 1 W).

## Caliper checklist (Sage + the user's LCD re-measure)

- Existing 2\" ST7789 against `dimensions.md` (PCBA, AA, hole pattern, stack height)
- XIAO USB-C overhang and stick-on antenna (confirm it is in the box)
- INMP441 board outline and port (brief: ~14 × 14 × 3, ASSUMPTION)
- Slide switch outline in the 15 × 5 slot
- LiPo CE04377 51 × 34 × 6

## Where the brief is silent

- A window onto the XIAO charge LED is not specified; none is drawn.
- The brief allows the 6 mm tact on the top edge *or* the upper-right side; the drawing uses the top edge.
- The brief allows a ~10° rear tilt *or* a flat foot; the drawing is upright with a flat-foot sketch.
"""
    (ENCL / "enclosure-esp-only.md").write_text(text)


def palette_table_md() -> str:
    lines = [
        "| Name | Role | Source | RGB565 hex | Snapped RGB |",
        "|---|---|---|---|---|",
    ]
    roles = {
        "VOID": "Background (keeps backlight glow low)",
        "SLATE": "Sockets, chrome, icon tracks, status bars",
        "CREAM": "Eye whites, primary type, closed-eye arcs",
        "AMBER": "Listening glow, accents, progress, 'Sunny'",
        "TEAL": "Thinking dots, rain, status LED (Pip)",
        "ROSE": "Blush, error eye fill, soft alert",
        "MIST": "Secondary type, sleepy Z, cloud, high/low",
        "CRIMSON": "Error outline and codes, timer-done bar",
    }
    for name in PALETTE_ORDER:
        rgb = PALETTE[name]
        c565 = PALETTE_565[name]
        lines.append(
            f"| {name} | {roles[name]} | `{RAW[name]}` | `0x{c565:04X}` | `{hex_of(rgb)}` {rgb} |"
        )
    return "\n".join(lines)


def write_palette_h(path: Path) -> None:
    lines = [
        "/* Desktop Buddy palette — 8 colours, snapped to RGB565.",
        " * Generated by generate_designs.py. Do not hand-edit.",
        " */",
        "#ifndef DESKTOP_BUDDY_PALETTE_H",
        "#define DESKTOP_BUDDY_PALETTE_H",
        "",
        "#include <stdint.h>",
        "",
    ]
    for i, name in enumerate(PALETTE_ORDER):
        rgb = PALETTE[name]
        c565 = PALETTE_565[name]
        lines.append(
            f"#define DB_{name:<8}  0x{c565:04X}u  /* {hex_of(rgb)}  RGB{rgb}  index {i} */"
        )
    lines += [
        "",
        f"#define DB_PALETTE_COUNT  {len(PALETTE_ORDER)}",
        "",
        "static const uint16_t DB_PALETTE[DB_PALETTE_COUNT] = {",
    ]
    for name in PALETTE_ORDER:
        lines.append(f"    DB_{name},")
    lines += [
        "};",
        "",
        "#endif /* DESKTOP_BUDDY_PALETTE_H */",
        "",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines))


def write_assets_json(path: Path, state_meta: dict, ui_names: list[str]) -> None:
    import json

    palette = []
    for i, name in enumerate(PALETTE_ORDER):
        palette.append(
            {
                "index": i,
                "name": name,
                "source_hex": RAW[name],
                "rgb": list(PALETTE[name]),
                "rgb565": f"0x{PALETTE_565[name]:04X}",
            }
        )
    doc = {
        "canvas": [W, H],
        "format": "RGB565",
        "character": "peek",
        "wake_word": {
            "default": "Hi, ESP",
            "configurable": True,
            "confirmed_by_user": False,
        },
        "timing": {
            "idle_to_dim_ms": 60000,
            "backlight_off_on_battery_ms": 600000,
            "backlight_off_note": "est.",
            "mute_long_press_ms": 1000,
            "low_battery_percent": 15,
            "shutdown_lbo_volts": 3.2,
        },
        "palette": palette,
        "states": state_meta,
        "errors": ERROR_CODES,
        "ui": {
            name: {"file": f"ui/{name}.png", "size": [W, H]}
            if not name.startswith("icon-")
            else {"file": f"ui/{name}.png", "size": [64, 64]}
            for name in ui_names
        },
        "transitions": [
            {"from": "idle", "to": "wake", "on": "wake-word (default 'Hi, ESP', configurable, unconfirmed)"},
            {"from": "idle", "to": "listening", "on": "short press (talk; skips wake word)"},
            {"from": "sleepy", "to": "listening", "on": "short press (talk; skips wake word)"},
            {"from": "sleep", "to": "listening", "on": "short press (talk; skips wake word)"},
            {"from": "listening", "to": "idle", "on": "short press (cancel)"},
            {"from": "thinking", "to": "idle", "on": "short press (cancel)"},
            {"from": "speaking", "to": "idle", "on": "short press (cancel)"},
            {"from": "any", "to": "muted", "on": "long press ~1 s (toggle mic); Rose slash in the status strip"},
            {"from": "muted", "to": "unmuted", "on": "long press ~1 s (toggle mic)"},
            {"from": "wake", "to": "listening", "on": "one-shot end (~300 ms)"},
            {"from": "listening", "to": "thinking", "on": "utterance end"},
            {"from": "thinking", "to": "speaking", "on": "response ready"},
            {"from": "speaking", "to": "idle", "on": "TTS end"},
            {"from": "speaking", "to": "happy", "on": "positive / timer done"},
            {"from": "happy", "to": "idle", "on": "one-shot end (~1 s)"},
            {"from": "idle", "to": "sleep", "on": "idle 60 s — dim clock UI"},
            {"from": "idle", "to": "sleepy", "on": "optional lead-in face before the dim clock"},
            {"from": "sleepy", "to": "sleep", "on": "switch to dim clock UI"},
            {"from": "sleep", "to": "backlight-off", "on": "10 min on battery (est.); wake word still armed unless muted"},
            {"from": "sleepy", "to": "wake", "on": "wake-word"},
            {"from": "sleep", "to": "wake", "on": "wake-word or USB"},
            {"from": "backlight-off", "to": "wake", "on": "wake-word, short press or USB"},
            {"from": "any", "to": "error", "on": "fault (E1-E6)"},
            {"from": "error", "to": "idle", "on": "short press / retry"},
            {"from": "any", "to": "charging", "on": "USB connected (charging UI)"},
            {"from": "any", "to": "low-battery", "on": "battery <= 15%"},
            {"from": "low-battery", "to": "shutdown", "on": "PowerBoost LBO at 3.2 V"},
            {"from": "charging", "to": "idle", "on": "unplug, battery ok"},
        ],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2) + "\n")


def write_design_md() -> None:
    text = f"""# Desktop Buddy — early design spec

2-inch SparkFun ST7789 panel (LCD-27501), 240×320 portrait, RGB565, on an **ESP32-S3-DevKitC-1 N16R8**. Art is drawn 1:1 at native pixels, then previewed at 3× nearest-neighbour. The character is **Peek (style A)** — chosen by the user. Styles B (Pip) and C (Nub) are not chosen; they stay in `styles/` only as a record of the options.

Hardware in the sections below still documents the earlier DevKitC / PowerBoost concept (Sage's `spec-v2.md` and `dimensions.md`, 2 December 2026). **The current build is ESP-only** — Seeed XIAO ESP32-S3 Plus, no Pi, no PowerBoost, no DevKitC — see [ESP-only enclosure](#esp-only-enclosure-concept-pending-spec-v4). Figures marked **est.** are estimated or from a secondary source. Measure the parts when they arrive.

The user has decided: a wake word from day one (ESP-IDF + ESP-SR WakeNet), a LiPo with load-sharing so the desk unit stays on while charging, standalone operation (no Home Assistant), and a case printed on a home FDM printer. The wake word is a configurable value; the default is “Hi, ESP”, unconfirmed by the user. A 6 mm tactile is the talk / cancel / mute control.

## Palette

Eight colours, defined once and snapped to RGB565. Every screen PNG is quantised to this set with no dithering. The same values are exported as `final/palette.h`.

{palette_table_md()}

Background is Void (`{hex_of(VOID)}`), so the 2-inch backlight can stay dim on a desk at night.

## Style options

**A — Peek (chosen).** Two large rounded-rectangle eyes, nothing else. Sockets in Slate, whites in Cream, Void pupils with a Cream highlight. Emotion is carried by lids, pupil offset, a short Amber glow, Teal dots, a floating Z, or a Rose/Crimson error tint. Cheap to animate and still reads at 0.36 scale in a UI corner.

**B — Pip (not chosen).** A round-bot: Slate head, Mist visor, Teal LED, circular eyes, Rose blush, small mouth.

**C — Nub (not chosen).** A small creature with Rose inner ears, a Mist belly and a Cream smile. More expensive to draw and it does not shrink as cleanly into a UI corner.

## States (Peek, final)

Geometry is shared across every frame (see coordinates below). Timing is for the ESP32-S3; it is not motion-tested on hardware. With 8 MB of PSRAM, in-between frames are affordable, but wake-word (ESP-SR / WakeNet) still wants cheap redraws, so only lids, pupils, glow, dots, Z and a short code line move.

| State | Frames | Timing | Mode | What moves |
|---|---|---|---|---|
| Idle | `idle-1` open, `idle-2` half-blink, `idle-3` closed slit, `idle-4` glance right | Open hold 3000 ms; half 60 ms; closed 70 ms; half 60 ms back to open. Every few cycles, glance 1200 ms, then open. | Loop | Eye interiors |
| Wake | `wake-1..3` eye-pop (pupils grow, slight squash), then a short Amber hint | 80 / 120 / 100 ms (≈ 300 ms one-shot) | One-shot → listening | Eyes + 5 px glow on the last frame |
| Listening | `listening-1..3` Amber glow 4 / 8 / 5 px, pupils slightly larger | 280 ms per frame, ≈ 840 ms cycle | Loop until the utterance ends | Eyes + 8 px outset |
| Thinking | `thinking-1..4` one, two, three, then two Teal dots; pupils up-right | 300 ms per frame | Loop until the response is ready | Eyes + a band at y≈254 |
| Speaking | `speaking-1..3` vertical squash 1.00 / 0.86 / 1.10 | 140 ms per frame | Loop while TTS plays | Eye boxes |
| Happy | `happy-1` soft squint, `happy-2` closed Cream arcs | 180 ms, then hold 800 ms | One-shot → idle | Eye boxes |
| Sleepy | `sleepy-1..3` top lid 0.52 / 0.62 / 0.72, one then two then three Zs | 1400 ms per frame | Loop, then may switch to the dim-clock UI | Eyes + a 64×64 Z region |
| Error | `error-1..2` pulse the E1 template; `error-E1`…`error-E6` are the Sage v1 codes (X-eyes, code, a short line, a hint) | 500 ms pulse on the code colour | Loop until a short press retries or dismisses | Eyes + a 240×80 band at the bottom |
| Charging (face) | `charging-1` relaxed lids | Held while the charging UI is up | Hold | Eyes (subtle) |
| Low battery (face) | `low-battery-1` droopy lids | Held while the low-battery UI is up | Hold | Eyes |

Error visuals use one template: Peek X-eyes, the code plus tag, a short ASCII line, and a hint. Copy:

| Code | Tag | Line | Hint |
|---|---|---|---|
| E1 | MIC | Can't hear: mic not found | Check the I2S mic |
| E2 | SPK | Can't speak: speaker problem | Check the amp |
| E3 | WIFI | No Wi-Fi | Check the network |
| E4 | SERVER | Can't reach my brain | Voice server offline |
| E5 | BATT | Battery problem | Charge or check the 1000C |
| E6 | WAKE | Wake word didn't load | Reflash the wake model |

### Transitions

```
idle --wake-word (default "Hi, ESP", configurable, unconfirmed)--> wake --~300 ms--> listening
idle / sleepy / sleep --short press (talk; skips wake word)--> listening
listening / thinking / speaking --short press (cancel)--> idle
thinking --response ready--> speaking --TTS end--> idle
                             speaking --positive / timer done--> happy --~1 s--> idle
idle --60 s--> sleep UI (dim clock)   [sleepy face may lead in]
sleep --10 min on battery (est.)--> backlight off (wake word still armed unless muted)
sleepy / sleep / backlight-off --wake-word or USB--> wake
backlight-off --short press--> listening
any --long press ~1 s--> toggle mute (Rose slash in the status strip)
any --fault E1-E6--> error --short press / retry--> idle
any --USB in--> charging UI
any --battery <= 15%--> low-battery UI
low-battery --PowerBoost LBO at 3.2 V--> shutdown UI (then off)
charging --unplug, battery ok--> idle
```

The mic is armed whenever the wake word is running (Mist mic in the status strip). It turns Teal once listening starts. A **long press (~1 s)** on the 6 mm button toggles mute; a persistent Rose mic-with-slash stays in the strip (`ui/time-muted.png`). A **short press** is talk or cancel and skips the wake word, going straight to listening (or back to idle if already in a turn). The EN-to-GND power slide (signal only) turns the buddy off and is not a mute.

### Face coordinates (full-screen, scale 1)

- Canvas: 240×320, background Void.
- Face centre: (120, 148).
- Each eye: 78×94, corner radius 22. Gap 18.
- Left eye origin: (33, 101). Right eye origin: (129, 101).
- Default pupil radius 16, highlight radius 4.
- Listening glow: Amber rounded rect, 4–8 px outset.
- Thinking dots: three 12 px circles, 22 px centres, band at y=254.
- Error template: 16 px Mono Bold code at (120, 232), then a wrapped 16 px Bold line (max 216 px) and a wrapped hint, centred.

## UI screens

All interactive screens share a **28 px status strip**: Wi-Fi (left), a mic icon (armed = Mist, active = Teal, muted = Rose with a slash, off = hidden), a 16 px Bold title, and a 4-level battery (right) with an Amber bolt when charging. Peek peeks at **centre (52, 286), scale 0.36**.

Type is DejaVu: **Mono Bold 68** for the clock and timer, **Mono Bold 72** for the weather temperature, **Bold 20** for the date / condition / alerts, **Bold 16** for secondary lines. On the ESP32-S3, swap DejaVu for a compact digit atlas — these files are the layout reference.

| Screen | File | Layout |
|---|---|---|
| Time | `ui/time.png` | Strip "Wednesday", Wi-Fi 3, battery 3, mic armed. Clock `14:32` at y=128, Amber rule, `2 Dec 2026`. Peek glances right. |
| Time, muted | `ui/time-muted.png` | Same as time, with the persistent Rose mic-with-slash in the strip. |
| Weather | `ui/weather.png` | Strip "Weather". 64×64 sun at (88, 44). `29°`, `Sunny`, `H 32°    L 24°`. Sample December Brisbane values. |
| Timer running | `ui/timer-running.png` | Strip "Timer". `04:12` left of 10:00, Amber bar at 58% elapsed. Peek with a small listen glow. |
| Timer done | `ui/timer-done.png` | Crimson strip. `00:00`, `Time's up`, full Crimson bar, happy-arc peek. |
| Charging | `ui/charging.png` | Strip "Charging" with a charging battery. Large battery + bolt, `On charge`. Relaxed peek. Daily charge is the PowerBoost micro-USB, not a USB-C legend. |
| Low battery | `ui/low-battery.png` | Crimson strip, sliver of fill, `Low battery` / `Please charge`. Droopy peek. Shown at **15%**. |
| Sleep / dim clock | `ui/sleep.png` | After **60 s** idle. No bright strip — only a tiny battery. Mist `14:32` and `2 Dec`, sleepy peek. Firmware should also PWM-dim the backlight. Backlight off after **10 min** on battery (**est.**); the wake word stays armed unless muted. |
| Shutdown | `ui/shutdown.png` | PowerBoost **LBO at 3.2 V**. Sleepy Peek, Mist `Battery empty, turning off`. Nothing bright. Save state, then off. |

Weather icons are 64×64 primitive sprites on Void: `icon-sun`, `icon-cloud`, `icon-rain`, `icon-storm`.

## Memory and implementation notes (ESP32-S3-WROOM-1-N16R8)

- 8 MB **PSRAM**. One 240×320 RGB565 framebuffer is 240×320×2 = **150,400 bytes**. Two buffers are about 301 KB, which is comfortable in PSRAM, so a full double-buffered frame is fine. Dirty-rect updates are still worth doing so the CPU stays free for the wake word.
- 16 MB **flash** is plenty for this 8-colour set, the eye/UI primitives, a digit atlas and a few 64×64 icons.
- Drive the ST7789 over SPI with **DMA**. Prefer **double buffering** in PSRAM, or a single PSRAM frame plus dirty rects, and flip at vsync if the panel allows it.
- **SRAM versus PSRAM DMA caveat.** ESP32-S3 SPI DMA cannot always read PSRAM safely without a bounce buffer: PSRAM shares bandwidth with the CPU (and, on some hook-ups, with flash). Typical pattern: keep the full frame in PSRAM, copy each line or a small dirty band into an **internal-SRAM** DMA buffer, then kick the SPI transfer. Invalidate/write-back the cache before a DMA read if you ever point DMA at PSRAM directly. Do not let a wake-word ISR fight a large uncached PSRAM blit.
- **Wake word (ESP-IDF + ESP-SR WakeNet).** The wake word is configurable. The default is “Hi, ESP”, **unconfirmed by the user**. Do not use ESPHome for this standalone build (spec-v2). WakeNet needs CPU and internal-RAM headroom. Keep redraws cheap: Peek is still just rounded rects, discs and lids, even though a full frame now fits. Avoid animation work during the detection window; the wake one-shot is only three short frames.
- **Battery and idle timing.** The panel backlight is the main draw. Dim to `ui/sleep.png` (low PWM) after **60 s** idle. After **10 min** on battery (**est.**), turn the backlight off; the wake word stays armed unless the mic is muted. Warn at **15%** with `ui/low-battery.png`. On the PowerBoost **LBO at 3.2 V**, show `ui/shutdown.png`, save state, and power off. The cell is a **2000 mAh** 3.7 V LiPo (CE04378) with load-sharing on the PowerBoost 1000C, so the buddy stays on while charging. Sage's runtime is **est. 7–14 hours** with the display and wake word on, not measured.
- Internal SRAM still holds: DMA line buffer, I2S mic/amp rings (16 kHz 16-bit mono is 3.2 KB per 100 ms), WakeNet working memory, and the stack. Do not put those in PSRAM.
- Clock digits: a 40×56 1-bit atlas is still a good idea, even with 16 MB flash, so type stays sharp without TrueType.

## Enclosure (FDM, two-part shell)

Concept: `enclosure/enclosure-concept.png`, labelled **concept, pending parts in hand**. The earlier Pico W sketch is kept as `enclosure/enclosure-concept-picow.png`. Little-TV / robot-head, two printed parts (front bezel/body and rear lid), mild ≈12° desk tilt (drawn upright). **Derived overall size ≈ 74 × 110 × 36 mm (W × H × D), est.** The body grew 10 mm versus the previous 100 mm shell so the WROOM-1 PCB antenna can sit in a **≥ 15 mm (est.)** plastic-only keep-out above the LCD, with nothing over or under it. The 6 mm button moved off the top (it would have sat over the antenna) onto the front, right of the LCD, below the keep-out. Mechanical figures follow Sage's `dimensions.md`. Anything Sage marked EST is written **est.** on the drawing.

| Part | Size | Source / note | Placement |
|---|---|---|---|
| Overall body | ≈ 74 × 110 × 36 mm | Derived, **est.** | Desk, screen facing the user. Height is the body; the cap is no longer proud of the top. |
| Front shell + rear lid | Walls 2.0 mm, 0.3 mm fit **est.**, 1 mm rabbet | **est.**, FDM | Split around 14 mm from the front; 4× **M3** heat-set inserts (no M2.5 in the kit) |
| ESP32-S3-DevKitC-1 N16R8 | PCB **62.74 × 25.40 mm** | Espressif drawing | Printed **slotted clips / cradle**, shims or a parametric note until the board is measured (headers yes/no, USB type). Antenna at the pin-1 (top) end, in a **≥ 15 mm (est.)** keep-out from all metal (speaker magnet, LiPo, PowerBoost, heat-set inserts and screws). No metallic paint or filament near it, and nothing directly over or under it. Rear **Ø 2 mm (est.)** pin-access holes for **BOOT** and **RST**, for flashing. |
| DevKit stack height | **est. 11–13 mm** with headers; PCB **est. 1.6 mm** | Sage EST | Confirm whether the Phipps board ships with headers |
| DevKit USB | Official v1.1: two Micro-USB on the bottom short edge, centres **est. 6.0** and **19.4** from a long edge | Sage; Phipps may ship USB-C | Rear **service plate**, cut for the larger (USB-C) option. Marked **confirm on received board** |
| SparkFun LCD-27501 | PCBA **36.00 × 63.20**, glass **35.70 × 51.20 × 2.20**, AA **30.60 × 40.80**, 4× Ø **2.00** holes on **30.00 × 57.20** centres, 12.00 mm header tail | Datasheet / Sage, ±0.20 | Bezel opens to the AA plus a little clearance and covers the 2.55 mm side glass. 4× **M2** into inserts, not into the glass. Stack **est. 5–8 mm** |
| INMP441 (CE10259) | Chip **4.72 × 3.76 × 1.0**, bottom port. Breakout **est. 14–16 × 20–22 × 3** | TDK; breakout unpublished | Ø **1.0–2.0 mm** hole, short sealed channel, open-cell foam only, far from the speaker. Measure the breakout on arrival |
| MAX98357A (DFR0954) | **18.00 × 18.00**, R1, PCB 1.60, 7.10 at the PH2.0 | Core / Sage drawing | Printed pocket in the chin (Ø 0.9 holes, not M2) |
| Oval speaker (ADA3923) | **30 × 20 × 5** | Adafruit | Printed pocket, no screws. Rear-firing. Grille: many holes **est. Ø 1.0–1.5**, **20–30 %** open, shallow front cavity, **sealed back volume**. Magnet kept out of the 15 mm antenna keep-out, and off the mic. |
| LiPo 3.7 V 2000 mAh (CE04378) | **56 × 56 × 5.8** | Core / Sage | Flat in the lower rear pocket, **est. +1–2 mm** swell on thickness, no crush, JST strain-relieved, clear of the antenna and screw tips |
| PowerBoost 1000C (ADA2465) | Assembled 23 × 45 × 10 with USB-A; **leave the USB-A unsoldered**. PCB **est. 22.86 × 36.2**, **est. 7–8** thick with micro-USB | Adafruit + Sage EST | Daily **charge port** is the on-board micro-USB, brought to a rear/side hole. 2× **M2** (hole positions **est.** — measure before cutting inserts). Heat-walled from the cell |
| Charge LEDs | Yellow charge, green done, red low-battery | Adafruit | Printed Y/G/R light pipes to jewels in the chin |
| Tactile button (ADA367) | **6.0 × 6.0 × 5.0**, travel **est. 0.25** | Core / Sage | Front, right of the LCD, **below the antenna keep-out** (it cannot sit on the top centre). Printed cap + plunger with a **hard stop**. Short press = talk / cancel; long press ~1 s = mute. |
| EN slide (Pololu 1408) | **est. ~10 × 6 × 4** | Sage EST, measure the pack | Recessed in the lid. **EN-to-GND power slide (signal only):** ties PowerBoost EN to GND (EN low = boost off = buddy off). Logic-level, microamps; the 5 V / 1 A path never passes through it and charging still works with EN low. 0.3 A rating is ample (Sage, 2 Dec). |
| Openings | Charge: PowerBoost micro-USB with plug-body clearance. DevKit: service plate sized for USB-C | Sage §11 | Two rear openings. No USB-A hole |
| Vents | Modest slots | Sage §12 | Near the DevKit and the 1000C, not into the speaker cavity or the mic channel |

Print: front shell on its front face, lid on its outer rear face, so the window, ledge and grille need no supports on a typical 0.4 mm nozzle / 0.2 mm layer profile. Chamfer the USB openings and the button tunnel.

Fasteners: **M2** for the LCD and the PowerBoost, **M3** for the case halves, lid and any cradle screws. The Core heat-set kit (CE10192) has M2, M3, M4, M5, M6 — **no M2.5**. The kit is inserts only; matching button-head screws (6–12 mm) are not in the approval order.

Stacked order, front to back: button cap → front shell → LCD (M2) → mic + foam → DevKit in a cradle → amp in a pocket → PowerBoost 1000C (M2) → LiPo → speaker → rear lid (M3).


The 4× M3 case screws sit **below the 15 mm keep-out**, not in the top corners of the lid. The approved **swappable rear service plate** (USB-C sized, covering both DevKit ports) is kept. Confirm the connector on the received board.

### Caliper checklist (measure on arrival)

Keep the DevKit cradle and all mounts **adjustable** until these are measured: slotted clips, shims, or a parametric note in the CAD.

- INMP441 outline and port position
- DevKit USB type (Micro-USB or USB-C)
- Headers yes or no
- PowerBoost hole positions
- LCD stack height
- Slide switch outline

### Open questions / flags

1. Resolved (Sage, 2 Dec): the Pololu 1408 stays as the EN-to-GND power slide (signal only). The front button, right of the LCD, is confirmed; keep its leads and any metal at least 15 mm from the antenna zone.
2. The default wake word “Hi, ESP” is still **unconfirmed by the user**.
3. Please run the caliper checklist when the parts arrive; the drawing stays a concept until then.

## File list

- `styles/style-a.png`, `style-b.png`, `style-c.png` (+ `@3x`) and `styles-compare.png` — B and C are not chosen
- `states/` — idle-1..4, wake-1..3, listening, thinking, speaking, happy, sleepy, error-1..2, error-E1…error-E6, charging-1, low-battery-1 (+ `@3x`), `states-sheet.png` and `error-sheet.png`
- `ui/` — time, time-muted, weather, timer-running, timer-done, charging, low-battery, sleep, shutdown, weather icons, `ui-sheet.png`
- `final/states/` and `final/ui/` — native 240×320 (or 64×64 icons) PNGs for Kit
- `final/assets.json` — names, sizes, frames, timing (60 s dim, 10 min backlight off est., 15%, LBO 3.2 V), wake word, error codes, transitions
- `final/palette.h` — RGB565 `#define`s
- `enclosure/enclosure-esp-only.png` — current ESP-only FDM concept (XIAO Plus)
- `enclosure/enclosure-esp-only.md` — short dimensions note for that drawing
- `enclosure/enclosure-concept.png` — earlier DevKitC / PowerBoost concept, kept
- `enclosure/enclosure-concept-picow.png` — previous Pico W sketch, kept
- `design.md` (this file)

## ESP-only enclosure (concept, pending parts in hand)

Follows Sage's `spec-v4-esp-only.md` case brief (2 December 2026). No Pi, no PowerBoost, no DevKitC. The board is a **Seeed XIAO ESP32-S3 Plus** (21 × 17.8 mm, USB-C on a short edge, onboard LiPo charger, BAT pads). The existing 2" SparkFun ST7789 (LCD-27501), INMP441, MAX98357A and ADA3923 oval speaker stay. The case is as compact as the brief's **≈ 60 × 80 × 30 mm** shell around the screen, printed with M2/M3 heat-set inserts (no M2.5). LCD figures assume the owned panel matches `dimensions.md`; the user is re-measuring.

Concept: `enclosure/enclosure-esp-only.png` and `enclosure/enclosure-esp-only.md`, labelled **concept, pending parts in hand**. Peek's rounded front and on-screen eyes are kept. The earlier DevKitC drawing remains at `enclosure/enclosure-concept.png` as a record.

**Derived overall size ≈ 60 × 80 × 30 mm (W × H × D), est.** (Sage §8). Stack: 2 mm front + LCD ~6 mm + battery 6 mm + electronics plane ~10 mm + 2 mm rear ≈ 26 mm + slack = 30 mm. Drawn upright; the brief allows a ~10° rear tilt or a flat foot.

| Part | Size | Source / note | Placement |
|---|---|---|---|
| Overall body | ≈ 60 × 80 × 30 mm | Sage §8, **est.** | Portrait desk unit. Two-part: front bezel + rear shell. Walls 2.0 mm. Split ≈ 8 mm from the front. |
| Fasteners | M2 / M3 heat-set inserts | Sage: in the **rear shell** | Screws from the front. 4× **M2** posts on the LCD 30.0 × 57.2 pattern. No M2.5. |
| Seeed XIAO ESP32-S3 Plus | **21 × 17.8 mm**, USB-C overhang **~1.5 mm** | Seeed / Sage | Lower-back. **USB-C down, centred** on the bottom edge. Cutout **11 × 5 mm**, 1 mm flare for the plug overmould. Onboard charger ~100–110 mA. BAT pads: negative nearest USB-C, positive away (confirm silk). 8 MB PSRAM, 16 MB flash. |
| Antenna | Stick-on, cable **est. ~10 cm** | Sage ASSUMPTION that one ships in the box | Stuck inside the **top rear wall** (plastic, away from the battery and the speaker magnet). Cable slot in the rear shell. |
| SparkFun LCD-27501 | PCBA **36.00 × 63.20**, AA **30.60 × 40.80**, 4× Ø **2.00** on **30.00 × 57.20** | `dimensions.md` / Sage; user re-measuring | Window **31 × 41** (AA + 0.4). LCD **high**. Stack **~6 mm** incl. pins/wires. 4× M2 posts. |
| INMP441 (CE10259) | Pinhole **Ø 1.5**. Board **est. ~14 × 14 × 3** | Sage ASSUMPTION on the breakout | Top-front, **centred above the screen**, **≥ 10 mm** from the speaker |
| MAX98357A (DFR0954) | **18.00 × 18.00**, 7.10 at the PH2.0 | Sage / Core | Beside the speaker, not inside the gasketed volume |
| Oval speaker (ADA3923) | **30 × 20 × 5** | Sage BOM | Faces a **bottom-rear** grille **~20 × 12**, Ø 1.5 hole array, **gasket ring** |
| LiPo CE04377 | **51 × 34 × 6 mm, 1100 mAh**, 21 g, JST-PH | Sage, VERIFIED on the product page | Flat behind the LCD, 1 mm lip + foam tape, **≥ 5 mm** from the antenna. Pigtail POLOLU-1116. |
| 6 mm tact | 6 mm, 2 mm clearance hole + printed cap | Sage; from the parts bin | **Top edge** (brief also allows upper-right side). Label **wake / alarm stop**. |
| Slide switch (Pololu 1408) | Slot **15 × 5**, cap ≤ 2 mm proud | Sage BOM; 0.3 A caveat in §2 | Right side, **lower third**, in the **BAT+** lead. Off isolates the cell; USB still powers the board. Sage notes POLOLU-2810 if the 0.3 A rating is tight. |
| Reset | Optional back pinhole | Sage: if there is room | XIAO BOOT / RST are not otherwise exposed |
| Vents | None | Sage: heat < 1 W | — |

Stacked order, front to back: front bezel → LCD (M2) → mic → LiPo (behind the LCD) → electronics plane (XIAO, speaker, amp) → rear shell (antenna, grille, inserts).

### ESP-only caliper checklist

- Existing 2" ST7789 against `dimensions.md` (the user is re-measuring)
- XIAO USB-C overhang; confirm a stick-on antenna is in the box
- INMP441 board outline and port
- Slide switch outline in the 15 × 5 slot
- LiPo CE04377 51 × 34 × 6

### Where the brief is silent

- A window onto the XIAO charge LED is not specified; none is drawn.
- The 6 mm tact is drawn on the top edge (the brief also allows the upper-right side).
- Stance is drawn upright with a flat-foot sketch (the brief also allows a ~10° rear tilt).

"""
    (ROOT / "design.md").write_text(text)


# ---------------------------------------------------------------------------
# Build everything
# ---------------------------------------------------------------------------

# State timing used by the sheet, the manifest and design.md
STATE_META = {
    "idle": {
        "frames": ["idle-1", "idle-2", "idle-3", "idle-4"],
        "sequence": ["idle-1", "idle-2", "idle-3", "idle-2", "idle-1"],
        "timing_ms": [3000, 60, 70, 60, 3000],
        "glance": {"frame": "idle-4", "timing_ms": 1200, "every_n_cycles": 3},
        "loop": True,
        "size": [W, H],
    },
    "wake": {
        "frames": ["wake-1", "wake-2", "wake-3"],
        "timing_ms": [80, 120, 100],
        "loop": False,
        "next": "listening",
        "size": [W, H],
    },
    "listening": {
        "frames": ["listening-1", "listening-2", "listening-3"],
        "timing_ms": [280, 280, 280],
        "loop": True,
        "size": [W, H],
    },
    "thinking": {
        "frames": ["thinking-1", "thinking-2", "thinking-3", "thinking-4"],
        "timing_ms": [300, 300, 300, 300],
        "loop": True,
        "size": [W, H],
    },
    "speaking": {
        "frames": ["speaking-1", "speaking-2", "speaking-3"],
        "timing_ms": [140, 140, 140],
        "loop": True,
        "size": [W, H],
    },
    "happy": {
        "frames": ["happy-1", "happy-2"],
        "timing_ms": [180, 800],
        "loop": False,
        "next": "idle",
        "size": [W, H],
    },
    "sleepy": {
        "frames": ["sleepy-1", "sleepy-2", "sleepy-3"],
        "timing_ms": [1400, 1400, 1400],
        "loop": True,
        "size": [W, H],
    },
    "error": {
        "frames": ["error-1", "error-2"],
        "timing_ms": [500, 500],
        "loop": True,
        "size": [W, H],
        "note": "error-1/2 pulse the E1 template; use error-E1..error-E6 for the Sage v1 codes",
        "codes": [f"error-{c['code']}" for c in ERROR_CODES],
    },
    "charging": {
        "frames": ["charging-1"],
        "timing_ms": [0],
        "loop": False,
        "size": [W, H],
    },
    "low-battery": {
        "frames": ["low-battery-1"],
        "timing_ms": [0],
        "loop": False,
        "size": [W, H],
    },
}


def save_final(im: Image.Image, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    quantize(im).save(path)


def main() -> None:
    for p in (STYLES, STATES, UI, ENCL, FINAL / "states", FINAL / "ui"):
        p.mkdir(parents=True, exist_ok=True)

    print("Palette (snapped to RGB565):")
    for name in PALETTE_ORDER:
        rgb = PALETTE[name]
        print(f"  {name:8} {RAW[name]} -> {hex_of(rgb)}  0x{PALETTE_565[name]:04X}  {rgb}")

    # --- styles (B and C kept as a record, not chosen) ---
    a = frame_idle_1()
    b = new_screen()
    draw_style_b(b)
    c = new_screen()
    draw_style_c(c)
    save_pair(a, STYLES / "style-a.png")
    save_pair(b, STYLES / "style-b.png")
    save_pair(c, STYLES / "style-c.png")

    compare = contact_sheet(
        [
            (a, "A  Peek   —  chosen"),
            (b, "B  Pip   —  not chosen"),
            (c, "C  Nub   —  not chosen"),
        ],
        cols=3,
        title="Desktop Buddy  ·  face style options",
        subtitle="240×320  ·  8-colour RGB565  ·  shown at 2×  ·  Style A Peek is the chosen character",
        scale=2,
        header_h=120,
    )
    palette_chip_row(compare, 16, 82, chip=22, gap=8)
    compare.save(STYLES / "styles-compare.png")

    # --- states ---
    state_frames: list[tuple[str, Image.Image]] = [
        ("idle-1", frame_idle_1()),
        ("idle-2", frame_idle_half()),
        ("idle-3", frame_idle_2()),          # closed slit (legacy mid-blink geometry)
        ("idle-4", frame_idle_3()),          # glance
        ("wake-1", frame_wake(0.35, glow=0)),
        ("wake-2", frame_wake(1.00, glow=3)),
        ("wake-3", frame_wake(0.40, glow=5)),
        ("listening-1", frame_listening_1()),
        ("listening-2", frame_listening_2()),
        ("listening-3", frame_listening_3()),
        ("thinking-1", frame_thinking(1)),
        ("thinking-2", frame_thinking(2)),
        ("thinking-3", frame_thinking(3)),
        ("thinking-4", frame_thinking(2)),
        ("speaking-1", frame_speaking(1.00)),
        ("speaking-2", frame_speaking(0.86)),
        ("speaking-3", frame_speaking(1.10)),
        ("happy-1", frame_happy_1()),
        ("happy-2", frame_happy_2()),
        ("sleepy-1", frame_sleepy(0.52, 1)),
        ("sleepy-2", frame_sleepy(0.62, 2)),
        ("sleepy-3", frame_sleepy(0.72, 3)),
        ("error-1", frame_error(True)),
        ("error-2", frame_error(False)),
        ("charging-1", frame_charging()),
        ("low-battery-1", frame_low_battery()),
    ]
    for spec in ERROR_CODES:
        state_frames.append((f"error-{spec['code']}", frame_error(True, spec)))
    for name, im in state_frames:
        save_pair(im, STATES / f"{name}.png")
        save_final(im, FINAL / "states" / f"{name}.png")

    # drop leftover idle names if any older run left them — not required
    by_state = {
        "idle": ["idle-1", "idle-2", "idle-3", "idle-4"],
        "wake": ["wake-1", "wake-2", "wake-3"],
        "listening": ["listening-1", "listening-2", "listening-3"],
        "thinking": ["thinking-1", "thinking-2", "thinking-3", "thinking-4"],
        "speaking": ["speaking-1", "speaking-2", "speaking-3"],
        "happy": ["happy-1", "happy-2"],
        "sleepy": ["sleepy-1", "sleepy-2", "sleepy-3"],
        "error": ["error-1", "error-2"],
        "charging": ["charging-1"],
        "low battery": ["low-battery-1"],
    }
    lookup = {n: im for n, im in state_frames}
    cells: list[tuple[Image.Image | None, str]] = []
    for state, names in by_state.items():
        row = [(lookup[n], n) for n in names]
        while len(row) < 4:
            row.append((None, ""))
        cells.extend(row)

    states_sheet = contact_sheet(
        cells,
        cols=4,
        title="Desktop Buddy  ·  Peek (chosen)  ·  final states",
        subtitle="Key frames at 2×  ·  wake is a 300 ms one-shot into listening  ·  timing is in final/assets.json",
        scale=2,
    )
    states_sheet.save(STATES / "states-sheet.png")
    states_sheet.save(FINAL / "states-sheet.png")

    error_cells = [(lookup[f"error-{c['code']}"], f"error-{c['code']}") for c in ERROR_CODES]
    error_sheet = contact_sheet(
        error_cells,
        cols=3,
        title="Desktop Buddy  ·  Peek  ·  error codes E1–E6",
        subtitle="X-eyes, code, a short line, a hint  ·  2× nearest-neighbour  ·  Sage v1 codes",
        scale=2,
        header_h=100,
    )
    error_sheet.save(STATES / "error-sheet.png")
    error_sheet.save(FINAL / "error-sheet.png")

    # --- UI ---
    time_s = screen_time()
    muted_s = screen_time_muted()
    weather_s = screen_weather()
    timer_s = screen_timer_running()
    done_s = screen_timer_done()
    charge_s = screen_charging()
    low_s = screen_low_battery()
    sleep_s = screen_sleep()
    shut_s = screen_shutdown()
    icons = {
        "icon-sun": draw_icon_sun(),
        "icon-cloud": draw_icon_cloud(),
        "icon-rain": draw_icon_rain(),
        "icon-storm": draw_icon_storm(),
    }
    ui_map = {
        "time": time_s,
        "time-muted": muted_s,
        "weather": weather_s,
        "timer-running": timer_s,
        "timer-done": done_s,
        "charging": charge_s,
        "low-battery": low_s,
        "sleep": sleep_s,
        "shutdown": shut_s,
    }
    for name, im in ui_map.items():
        save_pair(im, UI / f"{name}.png")
        save_final(im, FINAL / "ui" / f"{name}.png")
    for name, im in icons.items():
        save_pair(im, UI / f"{name}.png")
        save_final(im, FINAL / "ui" / f"{name}.png")

    ui_sheet = contact_sheet(
        [
            (time_s, "time"),
            (muted_s, "time muted"),
            (weather_s, "weather"),
            (timer_s, "timer running"),
            (done_s, "timer done"),
            (charge_s, "charging"),
            (low_s, "low battery"),
            (sleep_s, "sleep / dim clock"),
            (shut_s, "shutdown"),
        ],
        cols=3,
        title="Desktop Buddy  ·  UI screens  ·  Peek",
        subtitle="Status strip with Wi-Fi, mic (armed / active / muted) and a 4-level battery  ·  2× nearest-neighbour",
        scale=2,
        header_h=100,
    )
    icon_scale = 3
    extra_h = 64 * icon_scale + 70
    wide = Image.new("RGB", (ui_sheet.width, ui_sheet.height + extra_h), SHEET_BG)
    wide.paste(ui_sheet, (0, 0))
    d = ImageDraw.Draw(wide)
    y = ui_sheet.height + 8
    d.text((16, y), "Weather icons  ·  64×64 primitives, shown at 3×", font=_sheet_font(18), fill=SHEET_FG)
    x = 16
    y += 30
    for name, im in icons.items():
        tile = quantize(im).resize((64 * icon_scale, 64 * icon_scale), Image.Resampling.NEAREST)
        d.rounded_rectangle((x - 2, y - 2, x + tile.width + 1, y + tile.height + 1), outline=SHEET_RULE, width=2)
        wide.paste(tile, (x, y))
        d.text((x, y + tile.height + 8), name.replace("icon-", ""), font=_sheet_font(16), fill=SHEET_FG)
        x += tile.width + 36
    wide.save(UI / "ui-sheet.png")
    wide.save(FINAL / "ui-sheet.png")

    # --- enclosure: do not touch the archived Pico W sketch ---
    enc = make_enclosure()
    enc.save(ENCL / "enclosure-concept.png")
    enc4 = make_enclosure_esp_only()
    enc4.save(ENCL / "enclosure-esp-only.png")
    write_enclosure_esp_only_md()

    write_design_md()
    write_palette_h(FINAL / "palette.h")
    ui_names = list(ui_map.keys()) + list(icons.keys())
    write_assets_json(FINAL / "assets.json", STATE_META, ui_names)

    print("\nWrote:")
    for p in sorted(ROOT.rglob("*")):
        if p.is_file():
            print(f"  {p}  ({p.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
