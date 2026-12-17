#!/usr/bin/env python3
"""Concept boards to show the user: several images in two columns, each with its caption.

  boards.py [plan/boards.json]

plan/boards.json: {"01-characters": {"title": "The characters", "images": [["shots/concepts/p01-keeper__11.png", "The keeper"], ...]}, ...}
Produces concepts/<name>.jpg (the viewer shows them as "Boards"). If a light copy shots/concepts/prev/<name>.jpg
of the image exists, that one is used. It does not overwrite an existing board: rename it if you want to redo it.
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

ROOT = common.root()
W, GAP, CAP, HEAD = 1200, 24, 64, 120


def light(path: Path) -> Path:
    preview = path.parent / "prev" / (path.stem + ".jpg")
    return preview if preview.is_file() else path


def main(args):
    file = Path(args[0]) if args else ROOT / "plan" / "boards.json"
    boards = common.read_json(file)
    if not isinstance(boards, dict):
        sys.exit(f"cannot read {file}")
    project_title = common.project(ROOT)["short_title"]
    out_dir = ROOT / "concepts"
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, board in boards.items():
        out = out_dir / f"{name}.jpg"
        if out.exists():
            print(f"{out} already exists, skipping")
            continue
        tiles = []
        for rel, caption in board["images"]:
            im = Image.open(light(ROOT / rel)).convert("RGB")
            im = im.resize((W, round(im.height * W / im.width)), Image.LANCZOS)
            tiles.append((im, caption))
        rows = [tiles[i:i + 2] for i in range(0, len(tiles), 2)]
        H = HEAD + sum(max(t[0].height for t in f) + CAP + GAP for f in rows) + GAP
        sheet = Image.new("RGB", (2 * W + 3 * GAP, H), (18, 18, 20))
        d = ImageDraw.Draw(sheet)
        d.text((GAP, 34), f"{project_title}  ·  {board.get('title', name)}", font=common.load_font(46), fill=(226, 200, 140))
        y = HEAD
        for f in rows:
            height = max(t[0].height for t in f)
            for i, (im, caption) in enumerate(f):
                x = GAP + i * (W + GAP)
                sheet.paste(im, (x, y))
                d.text((x + 4, y + im.height + 12), caption, font=common.load_font(34), fill=(235, 235, 235))
            y += height + CAP + GAP
        sheet.save(out, quality=88)
        print(out, sheet.size, out.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main(sys.argv[1:])
