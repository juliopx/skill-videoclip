#!/usr/bin/env python3
"""Contact sheet of storyboard frames to review them: contact_sheet.py <out.jpg> <id> [<id>...]

<id> is a shot (p07: takes the most recent take shots/storyboard/p07__*.png) or a specific take (p07__42).
Each thumbnail carries its id at the top left. Two columns of 700x400.
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

R = common.root() / "shots" / "storyboard"


def main(out, ids):
    w, h, cols = 700, 400, 2
    sh = Image.new("RGB", (cols * w, ((len(ids) + cols - 1) // cols) * h))
    d = ImageDraw.Draw(sh)
    for i, pid in enumerate(ids):
        fs = sorted(R.glob(pid + "__*.png"), key=lambda p: p.stat().st_mtime) if "__" not in pid else [R / (pid + ".png")]
        if not fs or not fs[-1].exists():
            continue
        x, y = (i % cols) * w, (i // cols) * h
        sh.paste(Image.open(fs[-1]).convert("RGB").resize((w, h)), (x, y))
        d.rectangle((x, y, x + 90, y + 18), fill=(0, 0, 0))
        d.text((x + 4, y + 3), fs[-1].stem if "__" in pid else pid, fill=(255, 220, 120))
    sh.save(out, quality=85)
    print(out)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2:])
