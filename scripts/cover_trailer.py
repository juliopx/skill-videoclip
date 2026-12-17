#!/usr/bin/env python3
"""Trailer cover (YouTube thumbnail, 1920x1080) from a 2K frame and a few lines of gold text:
cover_trailer.py <frame.png> <out.jpg> --lines "TRAILER:0.13|DECEMBER 17:0.05" [--x 0.5] [--y 0.86]
                 [--crop cx,cy,zoom] [--shadow bottom|left|right|none] [--size 1920x1080]

Each line is "TEXT:height", with the letter height as a fraction of the image height; they are centred at (x, y), one
under the other. Same font and same gold as the trailer cards (the project's title font).
Without --lines, only the reframed frame (a cover with no text). --size for other formats (1080x1920, 1080x1080...)."""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

import cover

W, H = 1920, 1080
GOLD = ((255, 247, 214), (244, 206, 110), (190, 132, 40))


def frame_image(img, crop):
    cx, cy, zoom = crop
    w, h = img.size
    scale = max(W / w, H / h) * zoom
    img = img.resize((round(w * scale), round(h * scale)), Image.LANCZOS)
    x = min(max(round(img.width * cx - W / 2), 0), img.width - W)
    y = min(max(round(img.height * cy - H / 2), 0), img.height - H)
    return img.crop((x, y, x + W, y + H))


def darken(img, where):
    if where == "none":
        return img
    m = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(m)
    for i in range(256):
        t = i / 255
        if where == "bottom":
            y = H - round(H * 0.45 * (1 - t))                   # t=0 top of the band (nothing), t=1 very bottom (darkest)
            d.line([(0, y), (W, y)], fill=round(200 * t ** 1.5), width=3)
        else:
            x = round(W * 0.66 * (1 - t))                       # t=1 at the edge (darkest)
            x = x if where == "left" else W - x
            d.line([(x, 0), (x, H)], fill=round(150 * t ** 1.4), width=6)
    m = m.filter(ImageFilter.GaussianBlur(6))
    return Image.composite(Image.new("RGB", (W, H), (4, 6, 12)), img, m)


def compose(img, lines, x, y):
    path, index = cover.FONTS["title"]
    masks = []
    for text, height in lines:
        size = round(H * height / 0.70)                    # the capital of Optima takes ~0.70 of the body
        m = cover.spaced_text(ImageFont.truetype(path, size, index=index), text, size * 0.16)
        masks.append(m.crop(m.getbbox()))
    gaps = [round(H * 0.035)] * (len(masks) - 1)
    total_h = sum(m.height for m in masks) + sum(gaps)
    layer = Image.new("L", (W, H), 0)
    gold = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(gold)
    yy = round(H * y - total_h / 2)
    for i, m in enumerate(masks):
        if m.width > W * 0.94:
            m = m.resize((round(W * 0.94), round(m.height * W * 0.94 / m.width)), Image.LANCZOS)
        layer.paste(m, (round(W * x - m.width / 2), yy))
        for k in range(m.height + 1):
            t = k / max(m.height, 1)
            a, b, u = (GOLD[0], GOLD[1], t / 0.5) if t < 0.5 else (GOLD[1], GOLD[2], (t - 0.5) / 0.5)
            d.line([(0, yy + k), (W, yy + k)], fill=tuple(int(a[c] + (b[c] - a[c]) * u) for c in range(3)))
        yy += m.height + (gaps[i] if i < len(gaps) else 0)
    edge = layer.filter(ImageFilter.MaxFilter(7))
    shadow = edge.filter(ImageFilter.GaussianBlur(16)).point(lambda v: min(255, int(v * 1.5)))
    img = Image.composite(Image.new("RGB", (W, H), (0, 0, 0)), img, shadow.point(lambda v: int(v * 0.85)))
    img = Image.composite(Image.new("RGB", (W, H), (38, 22, 6)), img, edge)
    return Image.composite(gold, img, layer)


def main(args):
    global W, H
    op = {a: args[i + 1] for i, a in enumerate(args) if a.startswith("--")}
    if "--size" in op:
        W, H = (int(v) for v in op["--size"].lower().split("x"))
    free = [a for i, a in enumerate(args) if not a.startswith("--") and (i == 0 or not args[i - 1].startswith("--"))]
    img = Image.open(free[0]).convert("RGB")
    crop = tuple(float(v) for v in op.get("--crop", "0.5,0.5,1").split(","))
    lines = ([(t.rsplit(":", 1)[0], float(t.rsplit(":", 1)[1])) for t in op["--lines"].split("|")]
             if "--lines" in op else [])
    img = frame_image(img, crop)
    if lines:
        img = darken(img, op.get("--shadow", "bottom"))
        img = compose(img, lines, float(op.get("--x", 0.5)), float(op.get("--y", 0.86)))
    img.save(free[1], quality=94)
    print(free[1])


if __name__ == "__main__":
    main(sys.argv[1:])
