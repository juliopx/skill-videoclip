"""8 frames spread over a clip -> PNG, and (optional --mouth) a JPEG montage of enlarged mouth crops.
usage: python scripts/frames.py <clip.mp4> <png_dir> [--mouth montage.jpg [boxes.json]]
Boxes: {"frame": [cx, cy, half_width, half_height]} in clip pixels; the defaults are from an example at 1344x768."""
import json, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
import numpy as np
from PIL import Image
sys.argv_ = sys.argv
clip, d = sys.argv[1], Path(sys.argv[2]); d.mkdir(parents=True, exist_ok=True)
n = int(subprocess.run([common.FFPROBE, "-v", "error", "-count_frames", "-select_streams", "v", "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", clip], capture_output=True, text=True).stdout)
idx = [round(i * (n - 1) / 7) for i in range(8)]
sel = "+".join(f"eq(n\\,{i})" for i in idx)
subprocess.run([common.FFMPEG, "-v", "error", "-y", "-i", clip, "-vf", f"select='{sel}'", "-vsync", "0", str(d / "f%02d.png")], check=True)
if "--mouth" in sys.argv:
    out = sys.argv[sys.argv.index("--mouth") + 1]
    cj = sys.argv.index("--mouth") + 2
    boxes = json.loads(Path(sys.argv[cj]).read_text()) if len(sys.argv) > cj else {"0": [683, 336, 55, 30], "35": [676, 362, 70, 38], "70": [691, 409, 100, 55], "123": [675, 485, 130, 75]}
    ks = sorted(int(k) for k in boxes); tiles = []
    for j, i in enumerate(idx):
        c = [np.interp(i, ks, [boxes[str(k)][m] for k in ks]) for m in range(4)]
        cx, cy, hw, hh = c[0], c[1], c[2] * 1.5, c[2] * 1.5 * 0.65
        im = Image.open(d / f"f{j + 1:02d}.png").crop((int(cx - hw), int(cy - hh), int(cx + hw), int(cy + hh))).resize((300, 195))
        tiles.append(im)
    m = Image.new("RGB", (300 * 8, 195)); [m.paste(t, (300 * k, 0)) for k, t in enumerate(tiles)]; m.save(out, quality=92)
print("frames", idx)
