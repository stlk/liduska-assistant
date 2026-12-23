"""Builds docs/navod.html from docs/navod.src.html.

Replaces {{screen:NAME}} with pixel-exact SVG renders of the assistant's screens. The face
geometry mirrors the display lambda in liduska-assistant.yaml; keep them in step.

usage: build_letter.py <repo root> <font dir with Roboto@400/700 TTFs>
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H = 128, 64
root, font_dir = Path(sys.argv[1]), Path(sys.argv[2])

# w, h, r, lid_out, lid_in, lid_bot, eye y, mouth width, mouth offset, hollow, mouth, gaze
FACES = {
    "neutral": (18, 26, 5, 0, 0, 0, 0, 13, 0, False, "bar", (0, 0)),
    "happy": (22, 22, 11, 0, 0, 0.55, 0, 13, 0, False, "smile", (0, 0)),
    "sad": (18, 22, 5, 0.35, 0, 0, 2, 13, 0, False, "frown", (0, 0)),
    "angry": (20, 22, 5, 0, 0.4, 0, 0, 9, 0, False, "bar", (0, 0)),
    "surprised": (26, 26, 9, 0, 0, 0, 0, 9, 0, True, "round", (0, 0)),
    "sleepy": (22, 3, 1, 0, 0, 0, 0, 7, 0, False, "bar", (0, 2)),
    "thinking": (16, 22, 5, 0, 0, 0, 0, 9, 3, False, "bar", (10, -5)),
}


def canvas():
    im = Image.new("1", (W, H), 0)
    return im, ImageDraw.Draw(im)


def face(name, glance=(0, 0), caption=None, progress=None):
    w, h, r, lo, li, lb, eye_y, mw, mo, hollow, mouth, gaze = FACES[name]
    gx, gy = gaze[0] + glance[0], gaze[1] + glance[1]
    im, d = canvas()

    def circ(x, y, rad, c):
        d.ellipse((x - rad, y - rad, x + rad, y + rad), fill=c)

    def rbox(x, y, bw, bh, br, c):
        if bw <= 0 or bh <= 0:
            return
        br = max(0, min(br, (bw - 1) // 2, (bh - 1) // 2))
        d.rectangle((x + br, y, x + bw - br - 1, y + bh - 1), fill=c)
        d.rectangle((x, y + br, x + bw - 1, y + bh - br - 1), fill=c)
        if br:
            for cx, cy in ((x + br, y + br), (x + bw - 1 - br, y + br), (x + br, y + bh - 1 - br), (x + bw - 1 - br, y + bh - 1 - br)):
                circ(cx, cy, br, c)

    def eye(cx, cy, left):
        eh = round(h * 0.55) if left and name == "thinking" else h  # squint, as in the firmware
        x0, y0 = cx - w // 2, cy + (h - eh) // 2 - eh // 2
        rbox(x0, y0, w, eh, r, 1)
        if hollow:
            rbox(x0 + 5, y0 + 5, w - 10, h - 10, max(1, r - 4), 0)
        outer, inner = (x0 - 1, x0 + w) if left else (x0 + w, x0 - 1)
        if lo:
            d.polygon([(outer, y0 - 1), (inner, y0 - 1), (outer, y0 + int(lo * h))], fill=0)
        if li:
            d.polygon([(inner, y0 - 1), (outer, y0 - 1), (inner, y0 + int(li * h))], fill=0)
        if lb:
            rad = int(w * 0.8)
            circ(cx, y0 + h - int(lb * h) + rad, rad, 0)

    eye(40 + gx, 26 + gy + eye_y, True)
    eye(88 + gx, 26 + gy + eye_y, False)
    mx, my = 64 + int(gx / 3), 51 + int(gy / 3)
    if caption:  # what Claude is doing, in place of the mouth
        d.fontmode = "1"
        bold = ImageFont.truetype(str(font_dir / "Roboto@700@False@v1.ttf"), 12)
        d.text((64, min(my - 8, 50 if progress is None else 46)), caption, font=bold, fill=1, anchor="ma")
    elif mouth == "smile":
        for x in range(-9, 10):
            d.line((mx + x, my + 1 - x * x // 16, mx + x, my + 3 - x * x // 16), fill=1)
    elif mouth == "frown":
        for x in range(-7, 8):
            d.line((mx + x, my - 2 + x * x // 12, mx + x, my + x * x // 12), fill=1)
    elif mouth == "round":
        rbox(mx - 4, my - 3, 9, 8, 4, 1)
    else:
        rbox(mx + mo - mw // 2, my - 1, mw, 3, 1, 1)
    if name == "thinking":
        for i in range(3):
            circ(110 + i * 7, 7, 2, 1)
    return im if progress is None else with_progress(im, progress)


def usage(rows):
    im, d = canvas()
    d.fontmode = "1"
    bold = ImageFont.truetype(str(font_dir / "Roboto@700@False@v1.ttf"), 12)
    body = ImageFont.truetype(str(font_dir / "Roboto@400@False@v1.ttf"), 12)
    for y, (label, pct, reset) in zip((0, 36), rows):
        d.text((0, y), label, font=bold, fill=1)
        d.text((127, y), f"{pct} % · {reset}", font=body, fill=1, anchor="ra")
        d.rectangle((0, y + 16, 127, y + 23), outline=1)
        d.rectangle((2, y + 18, 1 + 124 * pct // 100, y + 21), fill=1)
    return im


def message(title, lines, progress=None):
    im, d = canvas()
    d.fontmode = "1"
    bold = ImageFont.truetype(str(font_dir / "Roboto@700@False@v1.ttf"), 12)
    body = ImageFont.truetype(str(font_dir / "Roboto@400@False@v1.ttf"), 12)
    y = 0
    if title:
        d.text((0, 0), title, font=bold, fill=1)
        d.line((0, 14, 127, 14), fill=1)
        y = 17
    for line in lines:
        d.text((0, y), line, font=body, fill=1)
        y += 13
    if progress is not None:
        d.rectangle((0, 61, 127, 63), outline=1)
        d.rectangle((0, 61, int(128 * progress / 100) - 1, 63), fill=1)
    return im


def heart():
    im, d = canvas()
    cx, cy, r = 64, 30, 14
    d.ellipse((cx - 2 * r, cy - r * 1.6, cx, cy + r * 0.4), fill=1)
    d.ellipse((cx, cy - r * 1.6, cx + 2 * r, cy + r * 0.4), fill=1)
    d.polygon([(cx - 2 * r + 0.6, cy - r * 0.3), (cx + 2 * r - 0.6, cy - r * 0.3), (cx, cy + r * 2.1)], fill=1)
    return im


def with_progress(im, p):
    d = ImageDraw.Draw(im)
    d.rectangle((0, 61, 127, 63), outline=1)
    d.rectangle((0, 61, int(128 * p / 100) - 1, 63), fill=1)
    return im


def svg(im):
    px = im.load()
    rects = []
    for y in range(H):
        x = 0
        while x < W:
            if px[x, y]:
                start = x
                while x < W and px[x, y]:
                    x += 1
                rects.append(f'<rect x="{start}" y="{y}" width="{x - start}" height="1"/>')
            else:
                x += 1
    return (f'<svg class="px" viewBox="0 0 {W} {H}" shape-rendering="crispEdges" aria-hidden="true">'
            + "".join(rects) + "</svg>")


screens = {name: face(name) for name in FACES}
screens["message"] = message("Testy", ["142 prošlo,", "3 selhaly.", "Mrkneš na to?"])
screens["progress"] = face("thinking", caption="Bash · 0:42", progress=60)
screens["usage"] = usage([("5 h", 33, "do 21:00"), ("Týden", 73, "pá 9:00")])
screens["heart"] = heart()
screens["hello"] = message("Ahoj Liduško!", ["Jsem tvoje nová", "asistentka a od", "dneška tu bydlím."])

src = (root / "docs/navod.src.html").read_text()
for name, im in screens.items():
    src = src.replace("{{screen:" + name + "}}", svg(im))
(root / "docs/navod.html").write_text(src)

# Contact sheet of all moods for the README
S, GAP = 2, 10
names = list(FACES)
sheet = Image.new("RGB", (4 * (W * S + GAP) + GAP, 2 * (H * S + GAP) + GAP), (251, 247, 239))
for i, name in enumerate(names + ["heart"]):
    tile = Image.new("RGB", (W, H), (12, 19, 34))
    tile.paste((168, 212, 255), mask=screens[name].convert("L"))
    sheet.paste(tile.resize((W * S, H * S), Image.NEAREST), (GAP + (i % 4) * (W * S + GAP), GAP + (i // 4) * (H * S + GAP)))
sheet.save(root / "docs/faces.png")
print("wrote docs/navod.html, docs/faces.png")
