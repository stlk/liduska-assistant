"""Generates the sample animations in examples/."""
import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw

out = Path(sys.argv[1])
W, H = 128, 64


def heart(d, cx, cy, s):
    # Two circles and a triangle make a heart of size s
    r = s * 0.3
    d.ellipse((cx - 2 * r, cy - r * 1.6, cx, cy + r * 0.4), fill=255)
    d.ellipse((cx, cy - r * 1.6, cx + 2 * r, cy + r * 0.4), fill=255)
    d.polygon([(cx - 2 * r + 0.6, cy - r * 0.3), (cx + 2 * r - 0.6, cy - r * 0.3), (cx, cy + r * 2.1)], fill=255)


frames = []
for i in range(12):
    im = Image.new("L", (W, H), 0)
    s = 40 + 10 * max(0, math.sin(i / 12 * 2 * math.pi)) ** 3
    heart(ImageDraw.Draw(im), W / 2, H / 2 - 2, s)
    frames.append(im)
frames[0].save(out / "heart.gif", save_all=True, append_images=frames[1:], duration=80, loop=0)

frames = []
for i in range(16):
    im = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(im)
    for k in range(3):
        y = 34 - 6 * math.sin((i / 16 + k / 3) * 2 * math.pi)
        d.ellipse((40 + k * 20, y, 48 + k * 20, y + 8), fill=255)
    frames.append(im)
frames[0].save(out / "loading.gif", save_all=True, append_images=frames[1:], duration=60, loop=0)
