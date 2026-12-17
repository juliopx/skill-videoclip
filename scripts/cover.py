#!/usr/bin/env python3
"""Music video cover with the title in gold lettering: cover.py <image> <out.jpg> [options]

  --y 0.80       vertical centre of the title (fraction of the height)
  --x 0.50       horizontal centre of the title
  --width 0.72   width of the title (fraction of the width)
  --crop cx,cy,zoom      framing of the image (centre as fractions and magnification >= 1)
  --size 1920x1080       output size (1920x1080 YouTube; 1280x720 light thumbnail; 1080x1920 vertical;
                         1080x1080 square; 1080x1350 4:5)
  --title "TEXT"         default: "short_title" from plan/project.json
The font is "title_font" from plan/project.json or the first serif/sans found on the system (common.py).

Importable API (used by title.py, cover_trailer.py, trailer.py, social_clip.py): FONTS (any key gives the project's
title font as (path, index)), TITLE (the short title) and spaced_text(font, text, spacing).
"""
import sys
from collections import defaultdict
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

W, H = 1920, 1080
TITLE = common.project()["short_title"]


def _font(_key=None):
    path, index = common.title_font()
    if not path:
        raise SystemExit("no font found for the cards: set \"title_font\" in plan/project.json")
    return path, index


# any key (scripts ask for "title") gives the project's title font
FONTS = defaultdict(_font)


def spaced_text(font, text, spacing):
    """L mask of the text with spacing between letters."""
    widths = [font.getlength(c) for c in text]
    total = int(sum(widths) + spacing * (len(text) - 1))
    ascent, descent = font.getmetrics()
    mask = Image.new("L", (total + 8, ascent + descent + 8), 0)
    d = ImageDraw.Draw(mask)
    x = 4
    for c, w in zip(text, widths):
        # the hyphen is centred on the height of the capitals
        d.text((x, 4 - (font.size * 0.085 if c == "-" else 0)), c, font=font, fill=255)
        x += w + spacing
    return mask.crop(mask.getbbox())


def main(args):
    global W, H, TITLE
    image, out = Path(args[0]), Path(args[1])
    op = dict(zip(args[2::2], args[3::2]))
    if "--size" in op:
        W, H = (int(v) for v in op["--size"].lower().split("x"))
    TITLE = op.get("--title", TITLE)
    cy, cx, width = float(op.get("--y", 0.80)), float(op.get("--x", 0.5)), float(op.get("--width", 0.72))
    path, index = FONTS["title"]
    rx, ry, zoom = (float(v) for v in op.get("--crop", "0.5,0.5,1").split(","))

    base = Image.open(image).convert("RGB")
    w, h = base.size
    cw, ch = w / zoom, w / zoom * H / W
    x0 = min(max(rx * w - cw / 2, 0), w - cw)
    y0 = min(max(ry * h - ch / 2, 0), h - ch)
    base = base.crop((int(x0), int(y0), int(x0 + cw), int(y0 + ch))).resize((W, H), Image.LANCZOS)

    # soft darkening behind the title, so it reads when small
    shade = Image.new("L", (W, H), 0)
    ds = ImageDraw.Draw(shade)
    ds.ellipse((cx * W - width * W * 0.75, cy * H - H * 0.26, cx * W + width * W * 0.75, cy * H + H * 0.26), fill=150)
    shade = shade.filter(ImageFilter.GaussianBlur(120))
    base = Image.composite(Image.new("RGB", (W, H), (8, 6, 4)), base, shade)

    # title: spaced capitals, gold with a vertical gradient, dark edge and shadow
    size = 300
    font = ImageFont.truetype(path, size, index=index)
    m = spaced_text(font, TITLE, size * 0.10)
    scale = width * W / m.width
    m = m.resize((int(m.width * scale), int(m.height * scale)), Image.LANCZOS)
    tx, ty = int(cx * W - m.width / 2), int(cy * H - m.height / 2)

    layer = Image.new("L", (W, H), 0)
    layer.paste(m, (tx, ty))
    edge = layer.filter(ImageFilter.MaxFilter(9))
    halo = layer.filter(ImageFilter.MaxFilter(15)).filter(ImageFilter.GaussianBlur(18))
    base = Image.composite(Image.new("RGB", (W, H), (0, 0, 0)), base, halo.point(lambda v: int(v * 0.85)))
    base = Image.composite(Image.new("RGB", (W, H), (38, 22, 6)), base, edge)

    gold = Image.new("RGB", (W, H))
    dg = ImageDraw.Draw(gold)
    top, mid, bottom = (255, 244, 200), (240, 196, 92), (176, 118, 30)
    for y in range(H):
        t = min(max((y - ty) / max(m.height, 1), 0), 1)
        a, b, u = (top, mid, t / 0.55) if t < 0.55 else (mid, bottom, (t - 0.55) / 0.45)
        dg.line([(0, y), (W, y)], fill=tuple(int(a[i] + (b[i] - a[i]) * u) for i in range(3)))
    base = Image.composite(gold, base, layer)
    # fine highlight on the top edge of the letters
    shine = ImageChops.subtract(layer, ImageChops.offset(layer, 0, 3)).filter(ImageFilter.GaussianBlur(1))
    base = Image.composite(Image.new("RGB", (W, H), (255, 252, 235)), base, shine.point(lambda v: int(v * 0.7)))

    # rules on both sides of the title
    d = ImageDraw.Draw(base)
    yl = ty + m.height + int(H * 0.035)
    for x1, x2 in ((tx + m.width * 0.08, tx + m.width * 0.44), (tx + m.width * 0.56, tx + m.width * 0.92)):
        d.line([(x1, yl), (x2, yl)], fill=(226, 186, 96), width=3)
    r = 7
    d.polygon([(cx * W, yl - r), (cx * W + r, yl), (cx * W, yl + r), (cx * W - r, yl)], fill=(240, 205, 120))

    out.parent.mkdir(parents=True, exist_ok=True)
    base.save(out, quality=92, subsampling=0)
    print(out, f"{out.stat().st_size / 1e6:.2f} MB")


if __name__ == "__main__":
    main(sys.argv[1:])
