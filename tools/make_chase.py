import math, sys
from PIL import Image, ImageDraw
out = sys.argv[1]
W, H, N, G = 128, 64, 32, 55  # G = ground line

def cloud(d, x, y):
    # Outline of three merged puffs: fill white, then carve the inside black
    puffs = ((0, 1, 4), (6, -2, 5), (12, 1, 4))
    for dx, dy, r in puffs:
        d.ellipse((x + dx - r, y + dy - r, x + dx + r, y + dy + r), fill=255)
    d.rectangle((x, y + 1, x + 12, y + 5), fill=255)
    for dx, dy, r in puffs:
        d.ellipse((x + dx - r + 1, y + dy - r + 1, x + dx + r - 1, y + dy + r - 1), fill=0)
    d.rectangle((x + 1, y + 1, x + 11, y + 4), fill=0)

for i in range(N):
    im = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(im)

    # parallax: clouds 2 px/frame (period 64), ground 4 px/frame (periods 32/64)
    for k in range(3):
        cloud(d, (k * 64 - 2 * i) % 192 - 32, 9 + 4 * (k % 2))
    d.line((0, G, W, G), fill=255, width=1)
    for k in range(6):
        x = (k * 32 - 4 * i) % 160 - 16
        d.point((x, G + 4), fill=255); d.point((x + 9, G + 6), fill=255); d.line((x + 18, G + 3, x + 20, G + 3), fill=255)
    for k in range(4):
        x = (k * 64 + 20 - 4 * i) % 192 - 32
        d.line((x, G, x - 2, G - 4), fill=255); d.line((x + 2, G, x + 2, G - 5), fill=255); d.line((x + 4, G, x + 6, G - 4), fill=255)

    # cat, galloping in place (4-frame cycle)
    ph = (i % 4) / 4 * 2 * math.pi
    cx = 40
    by = G - 1 + round(-1.5 * abs(math.sin(ph)))  # bob
    d.ellipse((cx - 15, by - 20, cx + 11, by - 9), fill=255)               # body
    hx, hy = cx + 14, by - 20
    d.ellipse((hx - 7, hy - 7, hx + 7, hy + 7), fill=255)                   # head
    d.polygon([(hx - 6, hy - 3), (hx - 4, hy - 12), (hx + 1, hy - 6)], fill=255)  # ears
    d.polygon([(hx + 1, hy - 6), (hx + 5, hy - 12), (hx + 7, hy - 2)], fill=255)
    d.ellipse((hx + 2, hy - 3, hx + 4, hy - 1), fill=0)                     # eye
    d.line((hx + 6, hy + 2, hx + 7, hy + 2), fill=0)                        # mouth
    tw = math.sin(ph) * 4                                                   # tail
    d.line([(cx - 14, by - 16), (cx - 20, by - 22), (cx - 22 + tw, by - 29), (cx - 19 + tw, by - 33)], fill=255, width=2, joint="curve")
    for hip, shift in ((cx + 6, 0), (cx + 2, 0.6), (cx - 10, math.pi), (cx - 6, math.pi + 0.6)):
        a = math.sin(ph + shift) * 0.7
        d.line((hip, by - 11, hip + 9 * math.sin(a), by - 11 + 10 * math.cos(a)), fill=255, width=2)
    if i % 4 == 0:  # dust puff behind
        d.ellipse((cx - 26, G - 4, cx - 22, G), outline=255)
    if i % 4 == 1:
        d.ellipse((cx - 32, G - 6, cx - 27, G - 1), outline=255)

    # ball: runs ahead, bounces twice per loop, spins
    bx = 96 + 6 * math.sin(2 * math.pi * i / N)
    r = 5
    bcy = G - r - 1 - 16 * abs(math.sin(math.pi * i / 16))
    d.ellipse((bx - r, bcy - r, bx + r, bcy + r), fill=255)
    ang = -i * 0.6
    d.line((bx - r * math.cos(ang), bcy - r * math.sin(ang), bx + r * math.cos(ang), bcy + r * math.sin(ang)), fill=0, width=2)
    sh = max(2, 6 - (G - r - bcy) / 4)                                       # shadow shrinks in the air
    d.line((bx - sh, G + 2, bx + sh, G + 2), fill=255)

    im.save(f"{out}/f{i:02}.png")
