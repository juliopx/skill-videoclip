#!/usr/bin/env python3
"""Delivery copies of an already edited video, with each site's settings. Never overwrites the output.

  deliveries.py youtube <in.mp4> <out.mp4>          master to upload to YouTube (high quality H.264, AAC 48 kHz)
  deliveries.py 4k      <in.mp4> <out.mp4>          the master upscaled to 3840 wide (see below for why)
  deliveries.py social  <in.mp4> <out.mp4>          vertical/square for Reels, TikTok, Shorts (1080 wide)
  deliveries.py light   <in.mp4> <out.mp4> [--mb 25] [--width 1280]   copy for messaging (fits in ~25 MB)
  deliveries.py review  <in.mp4>                    prints size, duration, codecs and per-platform warnings

All: yuv420p, BT.709, "faststart" (the index at the start: it begins playing before the whole file is downloaded),
stereo AAC audio at 48 kHz. Each platform's figures change: what "review" says is indicative, check it in their help.
  - youtube: CRF 16, preset slow, high profile, half-second GOP, 2 B-frames, audio 384 kb/s (what YouTube recommends).
  - 4k: YouTube gives more bitrate (and a better codec) to videos uploaded in 4K, so a 2K master upscaled to 4K looks
    better on YouTube than the 2K uploaded as is. For nothing else.
  - social: 1080 wide, CRF 18 capped at 12 Mb/s, audio 256 kb/s. The apps recompress: give them quality to spare.
  - light: two passes at the rate that fits in --mb megabytes (audio 128 kb/s), scaled to --width (vertical: the height).
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

COMMON_V = ["-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
            "-movflags", "+faststart"]
# Indicative (December 2026); check before publishing.
LIMITS = {
    "YouTube Shorts": {"max_s": 180, "note": "vertical or square; up to 3 min"},
    "Instagram Reels": {"max_s": 180, "note": "9:16; the cover is cropped to 4:5 on the profile"},
    "TikTok": {"max_s": 600, "note": "uploaded from the phone; 9:16"},
    "Messaging (WhatsApp and similar)": {"max_mb": 100, "note": "from about 16-30 MB they recompress or send it as a document"},
}


def probe(path: Path) -> dict:
    out = subprocess.run([common.FFPROBE, "-v", "error", "-show_entries",
                          "format=duration,size,bit_rate:stream=codec_type,codec_name,width,height,sample_rate,channels,r_frame_rate",
                          "-of", "json", str(path)], capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def duration(path: Path) -> float:
    return float(probe(path)["format"]["duration"])


def dims(path: Path) -> tuple[int, int]:
    v = next(s for s in probe(path)["streams"] if s["codec_type"] == "video")
    return int(v["width"]), int(v["height"])


def ffmpeg(args: list[str]) -> None:
    subprocess.run(common.nice([common.FFMPEG, "-hide_banner", "-loglevel", "error", *args]), check=True)


def youtube(source: Path, out: Path, scale: str | None = None) -> None:
    vf = ["-vf", scale] if scale else []
    ffmpeg(["-n", "-i", str(source), *vf, "-c:v", "libx264", "-preset", "slow", "-crf", "16", "-profile:v", "high",
            "-g", "12", "-bf", "2", *COMMON_V, "-c:a", "aac", "-b:a", "384k", "-ar", "48000", "-ac", "2", str(out)])


def social(source: Path, out: Path) -> None:
    w, h = dims(source)
    scale = [] if w == 1080 else ["-vf", "scale=1080:-2:flags=lanczos"]
    ffmpeg(["-n", "-i", str(source), *scale, "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-maxrate", "12M",
            "-bufsize", "24M", "-profile:v", "high", "-g", "48", *COMMON_V, "-c:a", "aac", "-b:a", "256k", "-ar", "48000",
            "-ac", "2", str(out)])


def light(source: Path, out: Path, mb: float, width: int) -> None:
    dur = duration(source)
    audio = 128_000
    video = int(mb * 8e6 * 0.94 / dur) - audio
    if video < 300_000:
        sys.exit(f"{mb} MB is not enough for {dur:.0f} s at decent quality; raise --mb or trim")
    w, h = dims(source)
    scale = f"scale={width}:-2:flags=lanczos" if w >= h else f"scale=-2:{width}:flags=lanczos"
    with tempfile.TemporaryDirectory(prefix="light_") as tmp:
        passlog = str(Path(tmp) / "pass")
        base = ["-i", str(source), "-vf", scale, "-c:v", "libx264", "-preset", "slow", "-b:v", str(video),
                "-passlogfile", passlog, *COMMON_V]
        ffmpeg(["-y", *base, "-pass", "1", "-an", "-f", "mp4", str(Path(tmp) / "null.mp4")])
        ffmpeg(["-n", *base, "-pass", "2", "-c:a", "aac", "-b:a", str(audio), "-ar", "48000", "-ac", "2", str(out)])


def review(source: Path) -> None:
    d = probe(source)
    dur = float(d["format"]["duration"])
    mb = int(d["format"]["size"]) / 1e6
    vertical = False
    print(f"{source.name}: {dur:.2f} s, {mb:.1f} MB, {int(d['format'].get('bit_rate', 0)) / 1e6:.1f} Mb/s")
    for s in d["streams"]:
        if s["codec_type"] == "video":
            print(f"  video {s['codec_name']} {s['width']}x{s['height']} at {s.get('r_frame_rate')}")
            vertical = s["height"] > s["width"]
        elif s["codec_type"] == "audio":
            print(f"  audio {s['codec_name']} {s.get('sample_rate')} Hz, {s.get('channels')} channels")
            if s.get("sample_rate") != "48000":
                print("  warning: the audio is not at 48 kHz")
    for site, lim in LIMITS.items():
        if "max_s" in lim and dur > lim["max_s"]:
            print(f"  warning: {site}: over {lim['max_s']} s ({lim['note']})")
        if "max_mb" in lim and mb > lim["max_mb"]:
            print(f"  warning: {site}: over {lim['max_mb']} MB ({lim['note']})")
    if mb > 30:
        print("  warning: over 30 MB: it may not get through chat; make a \"light\" copy")
    if not vertical and dur <= 180:
        print("  note: horizontal; for Shorts/Reels/TikTok use the vertical version")


def main(a: list[str]) -> None:
    if len(a) < 2 or a[0] not in ("youtube", "4k", "social", "light", "review"):
        sys.exit(__doc__)
    source = Path(a[1]).resolve()
    if a[0] == "review":
        return review(source)
    out = Path(a[2]).resolve()
    if out.exists():
        sys.exit(f"already exists: {out}")
    if a[0] == "youtube":
        youtube(source, out)
    elif a[0] == "4k":
        youtube(source, out, "scale=3840:-2:flags=lanczos")
    elif a[0] == "social":
        social(source, out)
    else:
        mb = float(a[a.index("--mb") + 1]) if "--mb" in a else 25.0
        width = int(a[a.index("--width") + 1]) if "--width" in a else 1280
        light(source, out, mb, width)
    review(out)


if __name__ == "__main__":
    main(sys.argv[1:])
