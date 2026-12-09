"""Compare the C++ renderer (jelly_core.h, host build) with the Python generator (jelly.py).
Usage:  python3 compare.py            (needs numpy, pillow and a C++ compiler: g++, clang++ or 'python -m ziglang c++')
"""
import os, subprocess, sys, shutil
import numpy as np
from PIL import Image
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, ".."))
import jelly
from common import smooth

def lerp_params(a, b, u):
    return {k: a.get(k, 0.0) + (b.get(k, 0.0) - a.get(k, 0.0)) * u for k in set(a) | set(b)}

MOODS = jelly.MOODS
cases = []   # (m1, m2, u, t, gx, gy, sx, sy, bL, bR, blink)
for m in MOODS:
    cases.append((m, m, 0, 0.3, 0, 0, 1, 1, 0, 0, 1.0))
for m in MOODS:
    cases.append((m, m, 0, 1.7, 10, 1.5, 1.02, 0.98, -6, -9, 1.0))     # glance + breathing + hop offsets
for m in ("neutral", "happy", "sad", "curious", "angry"):
    for b in (0.6, 0.3, 0.06):
        cases.append((m, m, 0, 0.9, -8, 0, 1, 1, 0, 0, b))              # blink stages (squash into a puddle)
for a, b in (("neutral", "happy"), ("happy", "sad"), ("sad", "angry"), ("angry", "curious"), ("curious", "sleepy"), ("sleepy", "surprised")):
    for u in (0.2, 0.5, 0.8):
        cases.append((a, b, u, 2.2, 0, 0, 1, 1, 0, 0, 0.7))             # mid-blend frames

def cc():
    for c in (["g++"], ["clang++"], [sys.executable, "-m", "ziglang", "c++"]):
        if shutil.which(c[0]) or c[0] == sys.executable:
            r = subprocess.run(c + ["--version"], capture_output=True)
            if r.returncode == 0: return c
    raise SystemExit("no C++ compiler found")

exe = os.path.join(here, "harness_bin")
subprocess.check_call(cc() + ["-O2", "-o", exe, os.path.join(here, "harness.cpp")])
inp = "\n".join(" ".join(str(x) for x in c) for c in cases) + "\n"
frames = os.path.join(here, "frames.bin")
subprocess.run([exe, frames], input=inp.encode(), check=True)
raw = np.fromfile(frames, dtype=np.uint16).reshape(len(cases), 240, 320)

def to_rgb(v):
    r = (v >> 11) & 31; g = (v >> 5) & 63; b = v & 31
    return np.stack([r * 255 // 31, g * 255 // 63, b * 255 // 31], -1).astype(np.int16)

worst = []
tot_mean = 0
for i, (m1, m2, u, t, gx, gy, sx, sy, bl, br, blink) in enumerate(cases):
    extra = lerp_params(jelly.params(m1), jelly.params(m2), smooth(u)) if u > 0 else None
    ref = np.asarray(jelly.render(m1, t=t, gx=gx, gy=gy, sx=sx, sy=sy, bounce=(bl, br), blink=(blink, blink), extra=extra).out()).astype(np.int16)
    got = to_rgb(raw[i])
    d = np.abs(ref - got).max(-1)
    mean = d.mean(); bad = (d > 96).mean() * 100
    # coverage mismatch: pixels that are far from each other in luminance-ish terms
    worst.append((bad, mean, i, m1, m2, u, blink))
    tot_mean += mean
    if i < 7 or bad > 0.15:
        print(f"{i:3d} {m1:>9}->{m2:<9} u={u:.1f} blink={blink:.2f}  mean|diff|={mean:.3f}  pixels off by >96: {bad:.3f}%")
worst.sort(reverse=True)
print("cases:", len(cases), " avg mean|diff|: %.3f" % (tot_mean / len(cases)), " worst >96 pixels: %.3f%% (case %d)" % (worst[0][0], worst[0][2]))
# a visual: ref | C++ | diff for a few cases
pick = [0, 2, 9, 13, len(cases) - 6, len(cases) - 2]
rows = []
for i in pick:
    m1, m2, u, t, gx, gy, sx, sy, bl, br, blink = cases[i]
    extra = lerp_params(jelly.params(m1), jelly.params(m2), smooth(u)) if u > 0 else None
    ref = np.asarray(jelly.render(m1, t=t, gx=gx, gy=gy, sx=sx, sy=sy, bounce=(bl, br), blink=(blink, blink), extra=extra).out()).astype(np.int16)
    got = to_rgb(raw[i])
    diff = np.clip(np.abs(ref - got) * 3, 0, 255)
    rows.append(np.concatenate([ref, got, diff], 1).astype(np.uint8))
Image.fromarray(np.concatenate(rows, 0)).save(os.path.join(here, "compare.png"))
os.remove(frames)
os.remove(exe)
