import os
import sys
from PIL import Image, ImageDraw, ImageFont
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BORDER = (70, 76, 84)
LABEL = (140, 146, 154)

def frame_border(img):
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, img.width - 1, img.height - 1], outline=BORDER, width=1)
    return img

def mood_sheet(frames, moods, cols=4, pad=14, lab=24):
    tw, th = 320, 240
    rows = (len(moods) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * tw + (cols + 1) * pad, rows * (th + lab) + (rows + 1) * pad), (18, 19, 22))
    d = ImageDraw.Draw(sheet)
    f = ImageFont.truetype(FONT, 15)
    for i, m in enumerate(moods):
        cx = pad + (i % cols) * (tw + pad)
        cy = pad + (i // cols) * (th + lab + pad)
        sheet.paste(frame_border(frames[m].copy()), (cx, cy))
        bb = d.textbbox((0, 0), m, font=f)
        d.text((cx + tw / 2 - (bb[2] - bb[0]) / 2, cy + th + 5), m, font=f, fill=LABEL)
    return sheet
