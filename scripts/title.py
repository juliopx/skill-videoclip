#!/usr/bin/env python3
"""Title card for the edit (transparent PNG): title.py <out.png> [canvas_width canvas_height title_width cy]

Same font as the cover (the project's title font, spaced capitals, gold with a gradient), without rules and with a
soft shadow instead of the background darkening. Canvas 2560x1072 by default, that of the final edit;
title_width and cy are fractions of the canvas (0.46 and 0.5 by default). The text is "short_title" from
plan/project.json.
Note: in the example project a flat title overlaid on the picture was dropped as tacky; this card is for social logos,
cards and covers. The video's title goes in 3D, inside a shot (references/10-release.md).
plan/cards.json (read by final_edit.py) maps a shot id to {"png", "in", "fade", "out", "fade_out"}: the PNG made
here (or any transparent one), when it comes in (s), the fade-in (s), when it goes out (s) and the fade-out (s).
"""
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

import cover


def main(args):
    out = Path(args[0])
    w, h = (int(args[1]), int(args[2])) if len(args) > 2 else (2560, 1072)
    width = float(args[3]) if len(args) > 3 else 0.46
    cy = float(args[4]) if len(args) > 4 else 0.5
    path, index = cover.FONTS["title"]
    size = 300
    m = cover.spaced_text(ImageFont.truetype(path, size, index=index), cover.TITLE, size * 0.16)
    scale = width * w / m.width
    m = m.resize((int(m.width * scale), int(m.height * scale)), Image.LANCZOS)
    tx, ty = (w - m.width) // 2, int(cy * h - m.height / 2)
    layer = Image.new("L", (w, h), 0)
    layer.paste(m, (tx, ty))

    k = max(3, int(w / 2560 * 5) | 1)
    shadow = layer.filter(ImageFilter.MaxFilter(k * 2 + 1)).filter(ImageFilter.GaussianBlur(w / 2560 * 22))
    edge = layer.filter(ImageFilter.MaxFilter(k))
    gold = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(gold)
    top, mid, bottom = (255, 246, 210), (242, 202, 104), (186, 128, 38)
    for y in range(h):
        t = min(max((y - ty) / max(m.height, 1), 0), 1)
        a, b, u = (top, mid, t / 0.55) if t < 0.55 else (mid, bottom, (t - 0.55) / 0.45)
        d.line([(0, y), (w, y)], fill=tuple(int(a[i] + (b[i] - a[i]) * u) for i in range(3)))

    def rgba(color, alpha):
        return Image.merge("RGBA", (*Image.new("RGB", (w, h), color).split(), alpha))

    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    img = Image.alpha_composite(img, rgba((0, 0, 0), shadow.point(lambda v: int(v * 0.6))))
    img = Image.alpha_composite(img, rgba((34, 20, 6), edge.point(lambda v: int(v * 0.9))))
    img = Image.alpha_composite(img, Image.merge("RGBA", (*gold.split(), layer)))
    shine = ImageChops.subtract(layer, ImageChops.offset(layer, 0, max(1, k // 2))).filter(ImageFilter.GaussianBlur(1))
    img = Image.alpha_composite(img, rgba((255, 252, 235), shine.point(lambda v: int(v * 0.6))))
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    print(out, img.size)


if __name__ == "__main__":
    main(sys.argv[1:])
