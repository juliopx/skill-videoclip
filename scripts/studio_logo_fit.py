#!/usr/bin/env python3
"""Fits a studio logo clip (1344x768 or 2560x1440, black background) into the trailer's frames without cropping the name:
studio_logo_fit.py <clip.mp4>  ->  <clip>-wide.mp4 (the final edit's frame, 2560x1072 at 2.39:1) and
<clip>-vertical.mp4 (1080x1920).
The whole clip is pasted over black with faded edges, so the halo's box does not show."""
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

import common
import cuts
import final_edit as fe


def mask(w, h, sides, top, bottom, blur, target):
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).rectangle([sides, top, w - sides, h - bottom], fill=255)
    m.filter(ImageFilter.GaussianBlur(blur)).save(target)
    return target


def fit(clip, target, canvas, pre, size, pos, mask_png):
    w, h = canvas
    graph = (f"[0:v]{pre}scale={size[0]}:{size[1]}:flags=lanczos,format=gbrp[c];[1:v]format=gray[m];[c][m]alphamerge[ca];"
             f"color=black:s={w}x{h}:r={cuts.FPS}[b];[b][ca]overlay={pos[0]}:{pos[1]}:shortest=1,format=yuv420p[o]")
    subprocess.run([*common.NICE, cuts.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", str(clip), "-loop", "1",
                    "-i", str(mask_png), "-filter_complex", graph, "-map", "[o]", "-map", "0:a?", "-c:v", "libx264", "-preset", "slow",
                    "-crf", "14", "-c:a", "copy", "-shortest", str(target)], check=True)
    print(target)


def main(clip):
    clip = Path(clip).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        # wide: the whole clip at 94 % of the height, centred
        height = round(fe.H * 0.94 / 2) * 2
        size = (round(height * 1.75 / 2) * 2, height)
        m = mask(*size, 76, -300, -300, 34, tmp / "mw.png")   # only the sides fade: the halo leaves the frame at the top, none at the bottom
        fit(clip, clip.with_name(clip.stem + "-wide.mp4"), (fe.W, fe.H), "", size, ((fe.W - size[0]) // 2, 0), m)
        # vertical: the clip's central square at full width
        size = (1080, 1080)
        m = mask(*size, 50, 150, -300, 48, tmp / "mv.png")
        fit(clip, clip.with_name(clip.stem + "-vertical.mp4"), (1080, 1920), "crop=ih:ih,", size, (0, (1920 - 1080) // 2), m)


if __name__ == "__main__":
    main(sys.argv[1])
