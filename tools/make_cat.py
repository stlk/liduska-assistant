import math, sys
from PIL import Image, ImageDraw
out = sys.argv[1]
W, H, N = 128, 64, 24

def heart(d, cx, cy, s):
    r = s / 4
    d.ellipse((cx - 2 * r, cy - r, cx, cy + r), fill=255)
    d.ellipse((cx, cy - r, cx + 2 * r, cy + r), fill=255)
    d.polygon([(cx - 2 * r + 0.5, cy + r * 0.3), (cx + 2 * r - 0.5, cy + r * 0.3), (cx, cy + 2.4 * r)], fill=255)

for i in range(N):
    im = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(im)
    cx, cy = 46, 38
    cy += round(math.sin(i / N * 2 * math.pi) * 1.5)
    twitch = 3 if i in (14, 15) else 0
    d.polygon([(cx - 24, cy - 8), (cx - 20, cy - 30), (cx - 6, cy - 16)], outline=255, width=2)
    d.polygon([(cx + 24, cy - 8), (cx + 20 + twitch, cy - 30 + twitch), (cx + 6, cy - 16)], outline=255, width=2)
    d.ellipse((cx - 28, cy - 22, cx + 28, cy + 22), fill=0, outline=255, width=2)
    for ex in (cx - 11, cx + 11):
        if i in (5, 6):
            d.line((ex - 5, cy - 3, ex + 5, cy - 3), fill=255, width=2)
        else:
            d.arc((ex - 6, cy - 8, ex + 6, cy + 2), 200, 340, fill=255, width=2)
    for bx in (cx - 18, cx + 18):
        for k in range(3):
            d.point((bx - 2 + 2 * k, cy + 6), fill=255)
    d.polygon([(cx - 2, cy + 3), (cx + 2, cy + 3), (cx, cy + 5)], fill=255)
    d.arc((cx - 6, cy + 2, cx, cy + 9), 0, 180, fill=255, width=1)
    d.arc((cx, cy + 2, cx + 6, cy + 9), 0, 180, fill=255, width=1)
    for dy in (-1, 3):
        d.line((cx - 34, cy + 2 + dy * 2, cx - 20, cy + 4 + dy), fill=255)
        d.line((cx + 20, cy + 4 + dy, cx + 34, cy + 2 + dy * 2), fill=255)
    for k in range(3):
        t = ((i / N) + k / 3) % 1
        heart(d, 96 + 10 * math.sin(t * 2 * math.pi + k) + (k - 1) * 8, 58 - t * 60, 6 + 6 * math.sin(t * math.pi))
    im.save(f"{out}/f{i:02}.png")
