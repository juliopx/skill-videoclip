#!/usr/bin/env python3
"""Puts the studio logo in front of the final music video, without re-encoding the music video's picture:
final_with_logo.py <final.mp4> <wide-logo.mp4> <out.mp4> [--no-sound] [--level -8]

The logo (at the final edit's frame size, the one studio_logo_fit.py makes) is encoded like the edit's pieces and
glued in front; it fades to black at the end. The sound is the logo clip's own (lowered "--level" dB, or silence
with --no-sound) followed by the whole song ("song" in project.json), encoded once."""
import subprocess
import sys
import tempfile
from pathlib import Path

import common
import cuts

ROOT, FPS = cuts.ROOT, cuts.FPS
FADE_OUT = 0.4


def main(args):
    free = [a for a in args if not a.startswith("--") and not a.lstrip("-").replace(".", "").isdigit()]
    final, logo, out = (Path(a).resolve() for a in free[:3])
    level = float(args[args.index("--level") + 1]) if "--level" in args else -8.0
    if out.exists():
        sys.exit(f"{out} already exists")
    n = int(subprocess.run([common.FFPROBE, "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries", "stream=nb_read_frames",
                            "-of", "csv=p=0", str(logo)], capture_output=True, text=True, check=True).stdout.strip())
    dur = n / FPS
    total = float(subprocess.run([common.FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(final)],
                                 capture_output=True, text=True, check=True).stdout.strip())
    enc = list(cuts.ENCODING)
    enc[enc.index("-preset") + 1] = "slow"
    enc[enc.index("-crf") + 1] = "15"
    with tempfile.TemporaryDirectory(prefix="withlogo_") as tmp:
        tmp = Path(tmp)
        piece = tmp / "logo.mp4"
        subprocess.run([*common.NICE, cuts.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", str(logo), "-an",
                        "-vf", f"fps={FPS},{cuts.FORMAT},fade=t=out:st={dur - FADE_OUT:.3f}:d={FADE_OUT:.3f}", "-frames:v", str(n)]
                       + enc + [str(piece)], check=True)
        video_only = tmp / "final.mp4"
        subprocess.run([cuts.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", str(final), "-an", "-c:v", "copy", str(video_only)],
                       check=True)
        (tmp / "list.txt").write_text(f"file '{Path(piece).as_posix()}'\nfile '{Path(video_only).as_posix()}'\n")
        if "--no-sound" in args:
            a0 = ["-f", "lavfi", "-t", f"{dur:.4f}", "-i", "anullsrc=r=48000:cl=stereo"]
            f0 = "[1:a]anull[a0]"
        else:
            a0 = ["-i", str(logo)]
            f0 = (f"[1:a]aresample=48000,aformat=channel_layouts=stereo,volume={level}dB,apad,atrim=0:{dur:.4f},"
                  f"afade=t=out:st={dur - 0.5:.3f}:d=0.5[a0]")
        graph = f0 + ";[2:a]aresample=48000,aformat=channel_layouts=stereo[a1];[a0][a1]concat=n=2:v=0:a=1[a]"
        subprocess.run([*common.NICE, cuts.FFMPEG, "-hide_banner", "-loglevel", "error", "-n", "-f", "concat", "-safe", "0",
                        "-i", str(tmp / "list.txt")] + a0 + ["-t", f"{total:.3f}", "-i", str(common.audio_path("song", ROOT)),
                        "-filter_complex", graph, "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "320k",
                        "-t", f"{dur + total:.3f}", "-movflags", "+faststart", str(out)], check=True)
    print(f"done: {out} ({out.stat().st_size / 1e6:.0f} MB, {dur + total:.2f} s)")


if __name__ == "__main__":
    main(sys.argv[1:])
