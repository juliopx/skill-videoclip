#!/usr/bin/env python3
"""Exports the whole current edit, with music, lightly compressed: export.py <out.mp4> [crf]

Same edit as the viewer (cuts.timeline: in-point, speed, reverse, crop to the edit's aspect), but every shot is cut
again from the original clip with a low CRF and the slow preset, instead of reusing the viewer's cuts
(CRF 20, veryfast). Audio: the song ("song" in project.json) as AAC at 320 kb/s. Does not touch edit/cuts.
It is the review version with the fast clips; the good one is final_edit.py.
"""
import subprocess
import sys
import tempfile
from pathlib import Path

import common
import cuts

ROOT = cuts.ROOT


def main(args):
    out = Path(args[0]).resolve()
    crf = args[1] if len(args) > 1 else "14"
    if out.exists():
        sys.exit(f"{out} already exists")
    timeline = cuts.timeline(ROOT)
    with tempfile.TemporaryDirectory(prefix="export_") as tmp:
        tmp = Path(tmp)
        listing = []
        for pid, r in timeline:
            target = tmp / f"{pid}.mp4"
            command = cuts.ffmpeg_command(ROOT, r, target)
            command[command.index("-preset") + 1] = "slow"
            command[command.index("-crf") + 1] = crf
            subprocess.run(command, check=True)
            listing.append(f"file '{Path(target).as_posix()}'\n")
            print(pid, r.get("source", r.get("type")), flush=True)
        (tmp / "list.txt").write_text("".join(listing))
        subprocess.run([*common.NICE, cuts.FFMPEG, "-hide_banner", "-loglevel", "error", "-n", "-f", "concat", "-safe", "0",
                        "-i", str(tmp / "list.txt"), "-i", str(common.audio_path("song", ROOT)), "-map", "0:v", "-map", "1:a",
                        "-c:v", "copy", "-c:a", "aac", "-b:a", "320k", "-shortest", "-movflags", "+faststart", str(out)],
                       check=True)
    print(f"done: {out} ({out.stat().st_size / 1e6:.0f} MB)")


if __name__ == "__main__":
    main(sys.argv[1:])
