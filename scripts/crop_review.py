#!/usr/bin/env python3
"""Contact sheets to review the framing of the vertical version (or 4:5, 1:1) without editing any video.

  crop_review.py <out_folder> [--preview] [--only p04,p08,...] [--format 9:16|4:5|1:1]

For each shot (one row) it takes five frames of the stretch that is used (at 2, 27, 50, 73 and 98 % of the cut),
darkens what falls outside the window plan/vertical.json gives at that moment and marks the window with a red box.
This shows at a glance whether anything important (the face, the gag's hand, the object that tells the story) leaves
the frame at some point in a pan, and whether a pan goes back and forth (forbidden: fixed, or a single smooth
movement in one direction).
Writes <folder>/framing-NN.jpg (6 shots per sheet) and info.json (id, start in the edit, duration, framing).
With --preview it uses the fast clips; without it, the up-to-date 2K final versions. Shots with their own vertical
take, stills and blacks only appear in info.json.
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
import cuts  # noqa: E402
import final_edit as fe  # noqa: E402
import vertical_edit as ve  # noqa: E402

FPS = cuts.FPS
TW, TH = 384, 216
PS = [0.02, 0.27, 0.5, 0.73, 0.98]


def x_at(x, p):
    """The window's centre at moment p (0 to 1), with the same smooth curve as vertical_edit."""
    if not isinstance(x, list):
        return x
    for (pa, va), (pb, vb) in zip(x, x[1:]):
        if pa <= p <= pb and pb > pa:
            u = (p - pa) / (pb - pa)
            return va + (vb - va) * u * u * (3 - 2 * u)
    return x[-1][1]


def main(args):
    op = {a: args[i + 1] for i, a in enumerate(args) if a in ("--only", "--format")}
    free = [a for i, a in enumerate(args) if not a.startswith("--") and (i == 0 or args[i - 1] not in op)]
    if not free:
        sys.exit(__doc__)
    out = Path(free[0]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    preview = "--preview" in args
    aspect = ve.FORMATS[op.get("--format", "9:16")][0]
    only = set(op["--only"].split(",")) if "--only" in op else None
    root = cuts.ROOT
    timeline = cuts.timeline(root)
    done, _ = ({}, []) if preview else fe.finals_up_to_date()
    vertical = ve.read_vertical()
    shots = {str(p["id"]): p for p in cuts.read_shots(root)}
    rows, info, t0 = [], [], 0.0
    with tempfile.TemporaryDirectory(prefix="crop_review_") as tmp:
        tmp = Path(tmp)
        for pid, r in timeline:
            n = r["n"]
            dur = n / FPS
            if only and pid not in only:
                t0 += dur
                continue
            v_entry = vertical.get(pid)
            if r.get("type") != "clip" or (isinstance(v_entry, dict) and v_entry.get("own")):
                info.append({"id": pid, "start": round(t0, 2), "duration": round(dur, 2), "type": r.get("type"),
                             "framing": "own" if isinstance(v_entry, dict) and v_entry.get("own") else None})
                t0 += dur
                continue
            if not preview and pid not in done:
                info.append({"id": pid, "start": round(t0, 2), "duration": round(dur, 2), "type": "clip",
                             "framing": "no final version"})
                t0 += dur
                continue
            sings = bool((shots.get(pid) or {}).get("lipsync"))
            start = r["in"] if preview else max(r["in"], (fe.SKIP_START_SUNG if sings else fe.SKIP_START) / FPS)
            speed, reverse = r["speed"], r["reverse"]
            x, width = ve.framing(v_entry)
            source = root / r["source"] if preview else done[pid]
            row = Image.new("RGB", (TW * len(PS), TH + 22), (20, 20, 20))
            ImageDraw.Draw(row).text((4, 4), f"{pid}  {t0:.2f}s  dur {dur:.2f}  x={v_entry}", fill=(255, 255, 0))
            for k, p in enumerate(PS):
                ts = start + reverse * (1 - p) if reverse else start + p * dur * speed
                f = tmp / f"{pid}_{k}.png"
                subprocess.run([common.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{ts:.3f}", "-i", str(source),
                                "-frames:v", "1", "-vf", f"scale={TW}:{TH}", str(f)], check=True)
                im = Image.open(f).convert("RGB")
                base = (TH * aspect) / TW
                w = max(base, width or 0)
                cx = x_at(x, p) * TW
                left = max(0, min(TW - w * TW, cx - w * TW / 2))
                right = left + w * TW
                mask = Image.new("L", im.size, 150)
                ImageDraw.Draw(mask).rectangle([left, 0, right, TH], fill=0)
                im = Image.composite(Image.new("RGB", im.size, (0, 0, 0)), im, mask)
                ImageDraw.Draw(im).rectangle([left, 0, right - 1, TH - 1], outline=(255, 60, 60), width=2)
                row.paste(im, (k * TW, 22))
            rows.append(row)
            info.append({"id": pid, "start": round(t0, 2), "duration": round(dur, 2), "type": "clip", "framing": v_entry})
            t0 += dur
    for i in range(0, len(rows), 6):
        group = rows[i:i + 6]
        sheet = Image.new("RGB", (TW * len(PS), sum(f.height for f in group)))
        y = 0
        for f in group:
            sheet.paste(f, (0, y))
            y += f.height
        sheet.save(out / f"framing-{i // 6:02d}.jpg", quality=82)
    (out / "info.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(rows)} shots in {(len(rows) + 5) // 6} sheets, in {out}")


if __name__ == "__main__":
    main(sys.argv[1:])
