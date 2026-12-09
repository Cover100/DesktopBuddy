import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
from PIL import Image

FPS = 15

def blink_curve(u):
    """u in 0..1 over the blink; returns openness 1 open .. ~0.06 closed"""
    if u < 0 or u > 1: return 1.0
    return 1.0 - 0.94 * math.sin(math.pi * u)

class Timeline:
    """segments: list of (mood, duration) in order; loops. Mood switches happen at segment
    boundaries, hidden inside a blink. idle_blinks: extra blink centre times."""
    def __init__(self, segments, blink_len=0.28, idle_blinks=()):
        self.segs = segments
        self.blink_len = blink_len
        self.starts = []
        acc = 0.0
        for m, d in segments:
            self.starts.append(acc); acc += d
        self.total = acc
        self.idle_blinks = list(idle_blinks)

    def cdist(self, x, y):
        d = (x - y) % self.total
        if d > self.total / 2: d -= self.total
        return d

    def at(self, t):
        """returns (mood_before, mood_after, transition_progress 0..1 or None, openness)"""
        t = t % self.total
        idx = 0
        for i, st in enumerate(self.starts):
            if t >= st: idx = i
        mood = self.segs[idx][0]
        half = self.blink_len / 2
        openness = 1.0
        trans = None
        # boundary at start of this segment (switch from previous) and end (switch to next)
        for b, before, after in ((self.starts[idx], self.segs[idx - 1][0], mood),
                                 (self.starts[(idx + 1) % len(self.segs)], mood, self.segs[(idx + 1) % len(self.segs)][0])):
            d = self.cdist(t, b)
            if abs(d) <= half:
                openness = min(openness, blink_curve((d + half) / self.blink_len))
                trans = (before, after, (d + half) / self.blink_len)
        for ib in self.idle_blinks:
            d = self.cdist(t, ib)
            if abs(d) <= half:
                openness = min(openness, blink_curve((d + half) / self.blink_len))
        if trans:
            before, after, u = trans
            return (after if u >= 0.5 else before), openness, (before, after, u)
        return mood, openness, None

def save_gif(frames, path, fps=FPS):
    allimg = Image.new("RGB", (W, H * len(frames)))
    for i, f in enumerate(frames):
        allimg.paste(f, (0, i * H))
    pal = allimg.quantize(colors=48, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    q = [f.quantize(palette=pal, dither=Image.Dither.NONE) for f in frames]
    q[0].save(path, save_all=True, append_images=q[1:], duration=int(round(1000 / fps)), loop=0, optimize=True)
