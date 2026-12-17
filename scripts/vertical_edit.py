#!/usr/bin/env python3
"""Vertical version (9:16) for social media: vertical_edit.py <out.mp4> [--preview] [--only p08,p62] [--numbers] [--crf 18]
                                                               [--tail N] [--fade s] [--format 9:16|4:5|1:1]
                                                               [--outro <vertical image or video>]
                                                               [--outro-duration s] [--outro-in s]

Same edit as the horizontal one (cuts.timeline: in-point, speed, reverse), but the window is vertical: the full
height of the clip and the strip of width that fits in 9:16 (32 % of the width). Where that strip falls is set by
plan/vertical.json, per shot:
  - a number x from 0 to 1: the window's centre across the clip's width (0.5 = centred), fixed;
  - [a, b]: smooth horizontal pan from a (first frame of the cut) to b (last);
  - [[p, x], ...]: pan by keys, p from 0 to 1 along the cut;
  - {"x": <any of the above>, "width": f}: f from 0.32 to 1 is the part of the clip's width that is shown;
    if it does not fit in 9:16 at full height, the strip is fitted to the width and goes over a blurred background of
    the same shot (for what cannot be split);
  - {"own": "<fast vertical clip>", "own_final": "<its 2K version>", "in": s}: the shot has a take filmed vertically
    only for this version (e.g. the title shot) and goes full screen, with no crop.
With no entry, centred. Rule: fixed crops or pans, always smooth and in a single direction, never abrupt.
--format 4:5 (1080x1350) or 1:1 (1080x1080) makes the version for the Instagram/Facebook wall with the same "x"
(the window is wider, so what fitted in 9:16 fits here too).

--preview uses the fast clips (comes out at 720x1280); without it, the 2K final versions (comes out at 1080x1920) and
it refuses if any is missing. --numbers writes each shot's id at the top left (review, not for publishing).
For the short clips (--only): --tail N lengthens the last shot N frames with more footage of its take, so the last
sung word ends inside the clip (a verse's final syllable often falls in the next shot: in the example project, a
chorus's last syllable ran from 98.87 to 99.30 s and the shot ended at 98.85); --fade s fades the sound over the
last s seconds (short, 0.05: a long one eats that syllable). --outro <vertical image or video> adds an outro (the
vertical title) after the last shot, of --outro-duration seconds (2.25), with the music carrying on underneath;
an image slowly pulls away, a video starts from --outro-in seconds. It prints the second the outro starts at
("outro from <s> s"), which is where social_clip.py removes the logo (--logo-until).
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import common
import cuts
import final_edit as fe

ROOT = cuts.ROOT
FPS = cuts.FPS
FORMATS = {"9:16": (9 / 16, {True: (720, 1280), False: (1080, 1920)}),
           "4:5": (4 / 5, {True: (720, 900), False: (1080, 1350)}),
           "1:1": (1.0, {True: (720, 720), False: (1080, 1080)})}
ASPECT, OUT_SIZE = FORMATS["9:16"]                       # OUT_SIZE: preview, final
CLIP = {True: (cuts.W, cuts.H), False: (fe.FINAL_W, fe.FINAL_H)}


def read_vertical():
    try:
        return json.loads((ROOT / "plan" / "vertical.json").read_text())
    except OSError:
        return {}


def framing(entry):
    """(keys [[p, x], ...] or fixed x, width) of a vertical.json entry."""
    width = None
    if isinstance(entry, dict):
        width = entry.get("width")
        entry = entry.get("x", 0.5)
    if entry is None:
        entry = 0.5
    if not isinstance(entry, list):
        return max(0.0, min(1.0, float(entry))), width
    if len(entry) == 2 and not isinstance(entry[0], list):
        entry = [[0, entry[0]], [1, entry[1]]]
    keys = sorted([max(0.0, min(1.0, float(p))), max(0.0, min(1.0, float(x)))] for p, x in entry)
    if keys[0][0] > 0:
        keys.insert(0, [0.0, keys[0][1]])
    if keys[-1][0] < 1:
        keys.append([1.0, keys[-1][1]])
    return keys, width


def x_expression(x, n):
    """The window's centre (0 to 1) as an ffmpeg expression over the cut's frame "n", smoothed between keys."""
    if not isinstance(x, list):
        return f"{x:.5f}"
    keys = [(round(p * (n - 1)), v) for p, v in x]
    expr = f"{keys[-1][1]:.5f}"
    for (fa, va), (fb, vb) in reversed(list(zip(keys, keys[1:]))):
        if fb <= fa:
            continue
        u = f"((n-{fa})/{fb - fa})"
        expr = f"if(lt(n,{fb}),{va:.5f}+({vb - va:.5f})*{u}*{u}*(3-2*{u}),{expr})"
    return expr


def window(x, width, n, preview):
    """The piece of graph that takes the clip (already at its size) to the vertical frame; enters at [c], leaves at [v]."""
    cw, ch = CLIP[preview]
    ow, oh = OUT_SIZE[preview]
    base = ch * ASPECT                             # width of the 9:16 strip at full height
    w = round(max(base, min(cw, (width or 0) * cw)) / 2) * 2
    px = f"clip(({x_expression(x, n)})*{cw}-{w / 2:.1f},0,{cw - w})"
    if w <= base + 2:                              # full height: crop and resize
        return (f"[c]format=yuv444p,crop={w}:{ch}:'{px}':0:exact=1,"
                f"scale={ow}:{oh}:flags=lanczos[v]")
    height = round(ow * ch / w / 2) * 2            # wider strip: fitted to the width, over a blurred background
    w_f = round(base / 2) * 2
    return (f"[c]split[c1][c2];"
            f"[c1]crop={w_f}:{ch}:{(cw - w_f) // 2}:0,scale={ow // 4}:{oh // 4},gblur=sigma=12,"
            f"scale={ow}:{oh}:flags=bicubic,eq=brightness=-0.12:saturation=0.9[f];"
            f"[c2]format=yuv444p,crop={w}:{ch}:'{px}':0:exact=1,scale={ow}:{height}:flags=lanczos[b];"
            f"[f][b]overlay=0:{(oh - height) // 2}:format=auto[v]")


def command(pid, r, source, target, preview, crf, x, width, sings, number, own=None):
    base = [*common.NICE, cuts.FFMPEG, "-hide_banner", "-loglevel", "error", "-y"]
    cw, ch = CLIP[preview]
    ow, oh = OUT_SIZE[preview]
    n = r["n"]
    tail = (f"trim=end_frame={n},tpad=stop_mode=clone:stop_duration={n / FPS:.3f},"
            f"trim=end_frame={n},setpts=PTS-STARTPTS")
    kind = r.get("type", "clip")
    if kind == "black":
        inp = ["-f", "lavfi", "-i", f"color=c=black:s={cw}x{ch}:r={FPS}"]
        pre = f"fps={FPS}"
    elif kind == "still":
        inp = ["-loop", "1", "-framerate", str(FPS), "-i", str(ROOT / r["source"])]
        pre = f"fps={FPS},scale={cw}:{ch}:force_original_aspect_ratio=increase:flags=lanczos,crop={cw}:{ch}"
    else:
        start = r["in"] if preview else max(r["in"], (fe.SKIP_START_SUNG if sings else fe.SKIP_START) / FPS)
        inp = ["-ss", f"{start:.3f}", "-i", str(source)]
        speed, reverse = r["speed"], r["reverse"]
        fast = f"setpts=PTS/{speed}," if speed != 1 else ""
        if reverse:
            fast = f"trim=duration={reverse:.3f},reverse,setpts=PTS-STARTPTS," + fast
        pre = f"{fast}fps={FPS},scale={cw}:{ch}:flags=lanczos"
    if own is not None:                          # own vertical take: full screen
        skip = 0 if preview else fe.SKIP_START / FPS
        inp = ["-ss", f"{max(float(own.get('in', 0)), skip):.3f}", "-i", str(source)]
        graph = (f"[0:v]fps={FPS},scale={ow}:{oh}:force_original_aspect_ratio=increase:flags=lanczos,"
                 f"crop={ow}:{oh}[v]")
    else:
        graph = f"[0:v]{pre}[c];{window(x, width, n, preview)}"
    if number is not None:
        inp += ["-loop", "1", "-framerate", str(FPS), "-t", f"{n / FPS + 1:.3f}", "-i", str(number)]
        m = round(oh * 0.02)
        graph += f";[1:v]format=rgba[r];[v][r]overlay={m}:{m}:format=auto[w]"
    graph += f";[{'w' if number is not None else 'v'}]{cuts.FORMAT},{tail}[o]"
    enc = list(cuts.ENCODING)
    enc[enc.index("-preset") + 1] = "veryfast" if preview else "slow"
    enc[enc.index("-crf") + 1] = str(crf)
    return base + inp + ["-filter_complex", graph, "-map", "[o]", "-frames:v", str(n)] + enc + [str(target)]


def outro_command(source, target, n, preview, crf, start):
    """The outro: an image (slowly pulls away, from 106 % to 100 %) or a vertical video, full screen, n frames."""
    ow, oh = OUT_SIZE[preview]
    base = [*common.NICE, cuts.FFMPEG, "-hide_banner", "-loglevel", "error", "-y"]
    enc = list(cuts.ENCODING)
    enc[enc.index("-preset") + 1] = "veryfast" if preview else "slow"
    enc[enc.index("-crf") + 1] = str(crf)
    if source.suffix.lower() in (".png", ".jpg", ".jpeg"):
        inp = ["-loop", "1", "-framerate", str(FPS), "-i", str(source)]
        vf = (f"scale={ow * 2}:{oh * 2}:force_original_aspect_ratio=increase:flags=lanczos,crop={ow * 2}:{oh * 2},"
              f"zoompan=z='1.06-0.06*on/{max(n - 1, 1)}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={ow}x{oh}:fps={FPS},"
              f"{cuts.FORMAT}")
    else:
        inp = ["-ss", f"{start:.3f}", "-i", str(source)]
        vf = (f"fps={FPS},scale={ow}:{oh}:force_original_aspect_ratio=increase:flags=lanczos,crop={ow}:{oh},{cuts.FORMAT},"
              f"trim=end_frame={n},tpad=stop_mode=clone:stop_duration={n / FPS:.3f},trim=end_frame={n},setpts=PTS-STARTPTS")
    return base + inp + ["-vf", vf, "-frames:v", str(n)] + enc + [str(target)]


def main(args):
    global ASPECT, OUT_SIZE
    op = {a: args[i + 1] for i, a in enumerate(args) if a in ("--crf", "--only", "--tail", "--fade", "--outro", "--outro-duration",
                                                              "--outro-in", "--format")}
    if op.get("--format", "9:16") not in FORMATS:
        sys.exit(f"--format: one of {', '.join(FORMATS)}")
    ASPECT, OUT_SIZE = FORMATS[op.get("--format", "9:16")]
    preview, numbers = "--preview" in args, "--numbers" in args
    free = [a for i, a in enumerate(args) if not a.startswith("--") and (i == 0 or args[i - 1] not in op)]
    out = Path(free[0]).resolve()
    crf = op.get("--crf", "21" if preview else "17")
    only = op["--only"].split(",") if "--only" in op else None
    if out.exists():
        sys.exit(f"{out} already exists")
    timeline = cuts.timeline(ROOT)
    done, _ = ({}, []) if preview else fe.finals_up_to_date()
    if only:
        ids = [pid for pid, _ in timeline]
        timeline = timeline[ids.index(only[0]): ids.index(only[-1]) + 1]
    vertical = read_vertical()
    owns = {pid: e for pid, e in vertical.items() if isinstance(e, dict) and e.get("own")}
    missing = [pid for pid, r in timeline if r.get("type") == "clip" and not preview and pid not in done and pid not in owns]
    missing += [pid for pid, _ in timeline if pid in owns
                and not (ROOT / owns[pid]["own" if preview else "own_final"]).is_file()]
    if missing:
        sys.exit(f"missing the take ({len(missing)}): {' '.join(missing)}")
    if "--tail" in op and timeline:
        timeline = timeline[:-1] + [(timeline[-1][0], dict(timeline[-1][1], n=timeline[-1][1]["n"] + int(op["--tail"])))]
    shots = {str(p["id"]): p for p in cuts.read_shots(ROOT)}
    start = round(float(shots[only[0]]["start"]) * FPS) / FPS if only else 0
    total = sum(r["n"] for _, r in timeline) / FPS
    outro = Path(op["--outro"]).resolve() if "--outro" in op else None
    outro_frames = round(float(op.get("--outro-duration", 2.25)) * FPS) if outro else 0
    outro_start = total
    total += outro_frames / FPS
    with tempfile.TemporaryDirectory(prefix="vertical_edit_") as tmp:
        tmp = Path(tmp)
        listing = []
        for pid, r in timeline:
            target = tmp / f"{pid}.mp4"
            own = owns.get(pid)
            if own:
                source = ROOT / own["own" if preview else "own_final"]
            else:
                # black gaps (no shot) have no source
                source = ROOT / r.get("source", "") if preview or r.get("type") != "clip" else done[pid]
            x, width = framing(vertical.get(pid))
            number = fe.number_png(pid, OUT_SIZE[preview][1] * 0.5, tmp / f"{pid}.png") if numbers else None
            sings = bool((shots.get(pid) or {}).get("lipsync"))
            subprocess.run(command(pid, r, source, target, preview, crf, x, width, sings, number, own), check=True)
            listing.append(f"file '{Path(target).as_posix()}'\n")
            print(pid, flush=True)
        if outro:
            skip = 0 if preview else fe.SKIP_START / FPS
            subprocess.run(outro_command(outro, tmp / "outro.mp4", outro_frames, preview, crf,
                                         max(float(op.get("--outro-in", 0)), skip)), check=True)
            listing.append(f"file '{Path(tmp / 'outro.mp4').as_posix()}'\n")
            print(f"outro from {outro_start:.3f} s", flush=True)
        (tmp / "list.txt").write_text("".join(listing))
        fade = float(op.get("--fade", 0))
        sound = ["-af", f"afade=t=in:d=0.015,afade=t=out:st={total - fade:.3f}:d={fade}"] if fade else []
        subprocess.run([*common.NICE, cuts.FFMPEG, "-hide_banner", "-loglevel", "error", "-n", "-f", "concat", "-safe", "0",
                        "-i", str(tmp / "list.txt"), "-ss", f"{start:.3f}", "-t", f"{total:.3f}",
                        "-i", str(common.audio_path("song", ROOT)), "-map", "0:v", "-map", "1:a",
                        "-c:v", "copy"] + sound + ["-c:a", "aac", "-b:a", "256k", "-t", f"{total:.3f}", "-movflags", "+faststart",
                                                   str(out)], check=True)
    print(f"done: {out} ({out.stat().st_size / 1e6:.0f} MB, {total:.2f} s)")


if __name__ == "__main__":
    main(sys.argv[1:])
