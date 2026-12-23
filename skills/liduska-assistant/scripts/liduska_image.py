#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["pillow>=10"]
# ///
"""Convert images or animations to the assistant's 128x64 1-bit frames and upload them.

Inputs: a PNG/JPG/GIF/WebP (animated GIF/WebP keep their timing), several files,
or a folder of frames (sorted by name). The device reports how many frames fit in
its RAM (/liduska/info); longer animations are evenly thinned to fit, keeping their
duration.
"""
import argparse
import json
import os
import socket
import sys
import urllib.error
import urllib.request
from pathlib import Path

from PIL import Image, ImageOps, ImageSequence

W, H = 128, 64
FRAME_BYTES = W * H // 8
MAX_FPS = 30


def base_url():
    host = os.environ.get("LIDUSKA_HOST", "liduska-assistant.local")
    name, _, port = host.partition(":")
    try:
        # IPv4 only: macOS waits ~5 s for an IPv6 answer to .local names that the board never sends
        name = socket.getaddrinfo(name, None, socket.AF_INET)[0][4][0]
    except OSError:
        pass
    return "http://" + name + (":" + port if port else "")


def fetch_info():
    with urllib.request.urlopen(base_url() + "/liduska/info", timeout=8) as r:
        return json.load(r)


def load_frames(paths):
    """Returns (frames, durations_ms); durations are None for still files."""
    files = []
    for p in map(Path, paths):
        if p.is_dir():
            files += sorted(f for f in p.iterdir() if f.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"})
        else:
            files.append(p)
    frames, durations = [], []
    for f in files:
        im = Image.open(f)
        for fr in ImageSequence.Iterator(im):
            frames.append(fr.convert("RGBA"))
            durations.append(fr.info.get("duration") or im.info.get("duration"))
    if not frames:
        sys.exit("no frames found")
    return frames, durations


def to_mono(im, fit, invert, dither, threshold):
    # Transparent areas become black (pixel off)
    bg = Image.new("RGBA", im.size, (0, 0, 0, 255))
    im = Image.alpha_composite(bg, im).convert("L")
    if fit == "cover":
        im = ImageOps.fit(im, (W, H), Image.LANCZOS)
    elif fit == "stretch":
        im = im.resize((W, H), Image.LANCZOS)
    else:
        im = ImageOps.contain(im, (W, H), Image.LANCZOS)
        canvas = Image.new("L", (W, H), 0)
        canvas.paste(im, ((W - im.width) // 2, (H - im.height) // 2))
        im = canvas
    if invert:
        im = ImageOps.invert(im)
    if dither:
        return im.convert("1")  # Floyd-Steinberg
    return im.point(lambda v: 255 if v >= threshold else 0).convert("1")


def pack(mono):
    # PIL "1" mode tobytes(): row-major, MSB = leftmost pixel, 1 = white = pixel on
    data = mono.tobytes()
    assert len(data) == FRAME_BYTES
    return data


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("inputs", nargs="+", help="image files, an animated GIF/WebP, or a folder of frames")
    ap.add_argument("--fps", type=float, help="playback speed (default: from the GIF, else 8)")
    ap.add_argument("--seconds", type=int, default=0, help="show for this long, then back to the face (0 = until cleared; a still stays 10 minutes at most)")
    ap.add_argument("--once", action="store_true", help="play once and hold the last frame")
    ap.add_argument("--fit", choices=["contain", "cover", "stretch"], default="contain")
    ap.add_argument("--invert", action="store_true", help="swap light and dark")
    ap.add_argument("--dither", action="store_true", help="dither instead of a hard threshold (photos)")
    ap.add_argument("--threshold", type=int, default=128, help="0-255, pixels at or above light up")
    ap.add_argument("--max-frames", type=int, help="override the device's allowed_frames (with --preview)")
    ap.add_argument("--preview", metavar="PNG", help="write a contact sheet instead of uploading")
    args = ap.parse_args()

    frames, durations = load_frames(args.inputs)

    if args.fps:
        fps = args.fps
    elif len(frames) > 1 and all(durations):
        # Frames of uneven length: resample the timeline at the shortest frame's rate
        fps = min(MAX_FPS, 1000 / min(durations))
        total = sum(durations)
        n = max(1, round(total * fps / 1000))
        ends, t = [], 0
        for d in durations:
            t += d
            ends.append(t)
        frames = [frames[next(i for i, e in enumerate(ends) if e > k * 1000 / fps)] for k in range(n)]
    else:
        fps = 8

    if args.preview:
        limit = args.max_frames or 48
    else:
        try:
            info = fetch_info()
        except (urllib.error.URLError, OSError) as e:
            sys.exit(f"Display not reachable at {base_url()}: {e}")
        limit = info["allowed_frames"]
    if limit < 1:
        sys.exit("device has no memory free for frames right now")

    # Thin out evenly to fit, slowing fps by the same factor so the duration stays
    if len(frames) > limit:
        step = len(frames) / limit
        frames = [frames[int(i * step)] for i in range(limit)]
        fps /= step
        print(f"thinned to {limit} frames (device limit)", file=sys.stderr)
    fps = max(1, min(MAX_FPS, round(fps)))

    mono = [to_mono(f, args.fit, args.invert, args.dither, args.threshold) for f in frames]

    if args.preview:
        cols = min(len(mono), 6)
        rows = (len(mono) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * (W * 2 + 8), rows * (H * 2 + 8)), (40, 40, 40))
        for i, m in enumerate(mono):
            tile = Image.new("RGB", (W, H), (10, 14, 30))
            tile.paste((150, 200, 255), mask=m.convert("L"))
            sheet.paste(tile.resize((W * 2, H * 2), Image.NEAREST), ((i % cols) * (W * 2 + 8) + 4, (i // cols) * (H * 2 + 8) + 4))
        sheet.save(args.preview)
        print(f"{len(mono)} frame(s) at {fps} fps -> {args.preview}")
        return

    body = b"".join(pack(m) for m in mono)
    query = f"fps={fps}&seconds={args.seconds}&loop={0 if args.once else 1}"
    req = urllib.request.Request(base_url() + "/liduska/image?" + query, data=body, method="POST",
                                 headers={"Content-Type": "application/octet-stream"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            state = json.load(r)
    except urllib.error.HTTPError as e:
        sys.exit(f"upload refused ({e.code}): {e.read().decode(errors='replace')}")
    except (urllib.error.URLError, OSError) as e:
        sys.exit(f"Display not reachable at {base_url()}: {e}")
    print(f"showing {state['frames']} frame(s) at {state['fps']} fps; {state['free_heap']} B heap free")


if __name__ == "__main__":
    main()
