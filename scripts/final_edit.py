#!/usr/bin/env python3
"""Final edit with music: final_edit.py <out.mp4> [--crf 15] [--preview] [--only p08,p62] [--no-title] [--numbers]

Same edit as the viewer (cuts.timeline: in-point, speed, reverse, "lift"), but every shot comes from its 2K final
version (shots/final/<id>.mp4, project.json "final": 2560x1440) and the frame has the edit's aspect ("aspect":
2560x1072 at 2.39:1; 2560x1440 at 16:9).
The crop window is the same part of the image as in the viewer: the final clip is the fast one stretched from
1344x768 to 2560x1440 (not exactly the same aspect), so the equivalent strip is cropped (1054 px high) and taken to
1072, which undoes that stretch.
Overlaid cards (optional, plan/cards.json): one transparent PNG per shot (title.py), with fade in and out:
{"p08": {"png": "edit/title-p08.png", "in": 1.1, "fade": 0.5, "out": 3.1, "fade_out": 0.45}}.
In the example project they were dropped (the title looked better in 3D inside the shot): use them only if the user
wants them.
It refuses to edit if any shot lacks its final version or it is not the one of the clip chosen now
(plan/final-jobs.json); --preview uses the fast clips at 1344x562, to try the edit and the cards.
--numbers writes each shot's id at the top left (review video, not for publishing).
--only edits only those shots (from the first to the last of the list), with the stretch of song that corresponds.

Importable API (used as `fe` by vertical_edit, crop_review, studio_logo_fit, trailer, ...): ROOT, FINAL, FPS, W, H
(final frame), FINAL_W, FINAL_H (final clips), SKIP_START, SKIP_START_SUNG, CARDS, finals_up_to_date(),
shot_filter(r, preview), number_png(pid, height, target), command(...).
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import common
import cuts

ROOT = cuts.ROOT
FINAL = ROOT / "shots" / "final"
FPS = cuts.FPS
_VIDEO = common.project(ROOT)["video"]
FINAL_W, FINAL_H = (int(v) for v in _VIDEO["final"])                   # final clips (2560x1440)
W = FINAL_W                                                            # final frame
H = min(FINAL_H, round(FINAL_W / float(_VIDEO["aspect"]) / 2) * 2)     # 1072 at 2.39:1
SKIP_START = int(_VIDEO["skip_start"])              # first frames of each final clip that are not used (distorted)
SKIP_START_SUNG = int(_VIDEO["skip_start_sung"])    # with singing, one less: frame 2 hardly shows and the mouth drifts less
# cards: shot -> PNG (canvas of the frame), and in seconds of the shot: in, fade in, out, fade out
CARDS = common.read_json(ROOT / "plan" / "cards.json", {}) or {}


def finals_up_to_date():
    """({shot: path} of the final versions matching the clip chosen now, list of the ones missing)."""
    jobs = json.loads((ROOT / "plan" / "final-jobs.json").read_text())
    done, missing = {}, []
    for t in jobs:
        path = FINAL / f"{t['name']}__{t['seed']}.mp4"
        (done.__setitem__(t["_shot"], path) if path.is_file() else missing.append(t["_shot"]))
    return done, missing


def shot_filter(r, preview):
    n = r["n"]
    w, h = (cuts.W, cuts.BAND_H) if preview else (W, H)
    tail = (f"trim=end_frame={n},tpad=stop_mode=clone:stop_duration={n / FPS:.3f},"
            f"trim=end_frame={n},setpts=PTS-STARTPTS")
    if r.get("type") == "still":
        return (f"fps={FPS},scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h},"
                f"{cuts.FORMAT},{tail}")
    if r.get("type") == "black":
        return f"{cuts.FORMAT},{tail}"
    speed, reverse = r["speed"], r["reverse"]
    fast = f"setpts=PTS/{speed}," if speed != 1 else ""
    if reverse:
        fast = f"trim=duration={reverse:.3f},reverse,setpts=PTS-STARTPTS," + fast
    if r.get("zoom"):            # smooth push-in (cuts.zoom_window)
        if preview:
            window = cuts.zoom_filter(r["zoom"], n, cuts.W, cuts.H, cuts.BAND_H)
        else:
            height = round(cuts.BAND_H / cuts.H * FINAL_H / 2) * 2
            window = cuts.zoom_filter(r["zoom"], n, FINAL_W, FINAL_H, height) + f",scale={W}:{H}:flags=lanczos"
        return f"{fast}fps={FPS},{window},{cuts.FORMAT},{tail}"
    up = r.get("lift") or 0   # on the 768-high clip; fixed or pan (cuts.lift)
    if preview:
        window = (f"scale={cuts.W}:{cuts.H}:flags=lanczos,"
                  + cuts.crop_window(up, n, cuts.W, cuts.H, cuts.BAND_H))
    else:
        height = round(cuts.BAND_H / cuts.H * FINAL_H / 2) * 2
        window = (f"scale={FINAL_W}:{FINAL_H}:flags=lanczos," + cuts.crop_window(up, n, FINAL_W, FINAL_H, height)
                  + f",scale={W}:{H}:flags=lanczos")
    return f"{fast}fps={FPS},{window},{cuts.FORMAT},{tail}"


def number_png(pid, height, target):
    """The shot's id as a transparent PNG (dark box, light letters), for --numbers."""
    from PIL import Image, ImageDraw
    size = round(height * 0.065)
    font = common.load_font(size)
    text = pid.upper()
    box = font.getbbox(text)
    m = round(size * 0.35)
    im = Image.new("RGBA", (box[2] - box[0] + 2 * m, box[3] - box[1] + 2 * m), (0, 0, 0, 150))
    ImageDraw.Draw(im).text((m - box[0], m - box[1]), text, font=font, fill=(255, 255, 255, 235))
    im.save(target)
    return target


def command(pid, r, source, target, preview, crf, card, sings=False, number=None):
    base = [*common.NICE, cuts.FFMPEG, "-hide_banner", "-loglevel", "error", "-y"]
    w, h = (cuts.W, cuts.BAND_H) if preview else (W, H)
    kind = r.get("type", "clip")
    if kind == "still":
        inp = ["-loop", "1", "-framerate", str(FPS), "-i", str(ROOT / r["source"])]
    elif kind == "black":
        inp = ["-f", "lavfi", "-i", f"color=c=black:s={w}x{h}:r={FPS}"]
    else:
        # 2K clips start distorted: frame 0 is the guide frame with its own aspect (7:4) and the rest is the latent
        # stretched to 16:9, so frames 0 and 1 look taller (up to 2 %) and the image "shrinks" at the start.
        # Frame 2 keeps a remainder (about 5 px) and from 3 on it is stable.
        start = r["in"] if preview else max(r["in"], (SKIP_START_SUNG if sings else SKIP_START) / FPS)
        inp = ["-ss", f"{start:.3f}", "-i", str(source)]
    enc = list(cuts.ENCODING)
    enc[enc.index("-preset") + 1] = "veryfast" if preview else "slow"
    enc[enc.index("-crf") + 1] = str(crf)
    if card is None and number is not None:   # --numbers: the shot's id at the top left
        margin = round(h * 0.03)
        graph = (f"[0:v]{shot_filter(r, preview)}[v];[1:v]format=rgba[r];"
                 f"[v][r]overlay={margin}:{margin}:format=auto,{cuts.FORMAT},trim=end_frame={r['n']}[o]")
        return (base + inp + ["-loop", "1", "-framerate", str(FPS), "-t", f"{r['n'] / FPS + 1:.3f}", "-i", str(number),
                              "-filter_complex", graph, "-map", "[o]", "-frames:v", str(r["n"])] + enc + [str(target)])
    if card is None:
        return base + inp + ["-vf", shot_filter(r, preview), "-frames:v", str(r["n"])] + enc + [str(target)]
    t = card
    graph = (f"[0:v]{shot_filter(r, preview)}[v];"
             f"[1:v]scale={w}:{h}:flags=lanczos,format=rgba,"
             f"fade=t=in:st={t['in']}:d={t['fade']}:alpha=1,"
             f"fade=t=out:st={t['out']}:d={t['fade_out']}:alpha=1[r];"
             f"[v][r]overlay=0:0:format=auto,{cuts.FORMAT},trim=end_frame={r['n']}[o]")
    return (base + inp + ["-loop", "1", "-framerate", str(FPS), "-t", f"{r['n'] / FPS + 1:.3f}", "-i", str(ROOT / t["png"]),
                          "-filter_complex", graph, "-map", "[o]", "-frames:v", str(r["n"])] + enc + [str(target)])


def main(args):
    op = {a: args[i + 1] for i, a in enumerate(args) if a in ("--crf", "--only")}
    preview, no_title, numbers = "--preview" in args, "--no-title" in args, "--numbers" in args
    free = [a for i, a in enumerate(args) if not a.startswith("--") and (i == 0 or args[i - 1] not in op)]
    out = Path(free[0]).resolve()
    crf = op.get("--crf", "20" if preview else "15")
    only = op["--only"].split(",") if "--only" in op else None
    if out.exists():
        sys.exit(f"{out} already exists")
    timeline = cuts.timeline(ROOT)
    done, _ = ({}, []) if preview else finals_up_to_date()
    if only:
        ids = [pid for pid, _ in timeline]
        timeline = timeline[ids.index(only[0]): ids.index(only[-1]) + 1]
    missing = [pid for pid, r in timeline if r.get("type") == "clip" and not preview and pid not in done]
    if missing:
        sys.exit(f"no up-to-date final version ({len(missing)}): {' '.join(missing)}")
    start = 0
    if only:
        shots = {str(p["id"]): p for p in cuts.read_shots(ROOT)}
        start = round(float(shots[only[0]]["start"]) * FPS) / FPS
    total = sum(r["n"] for _, r in timeline) / FPS
    lipsync = {str(p["id"]): p.get("lipsync") for p in cuts.read_shots(ROOT)}
    with tempfile.TemporaryDirectory(prefix="final_edit_") as tmp:
        tmp = Path(tmp)
        listing = []
        for pid, r in timeline:
            target = tmp / f"{pid}.mp4"
            # black gaps (no shot) have no source
            source = ROOT / r.get("source", "") if preview or r.get("type") != "clip" else done[pid]
            card = None if no_title else CARDS.get(pid)
            number = number_png(pid, cuts.BAND_H if preview else H, tmp / f"{pid}.png") if numbers else None
            subprocess.run(command(pid, r, source, target, preview, crf, card, bool(lipsync.get(pid)), number), check=True)
            listing.append(f"file '{Path(target).as_posix()}'\n")
            print(pid, Path(source).name if r.get("type") != "black" else "black", "+ card" if card else "", flush=True)
        (tmp / "list.txt").write_text("".join(listing))
        subprocess.run([*common.NICE, cuts.FFMPEG, "-hide_banner", "-loglevel", "error", "-n", "-f", "concat", "-safe", "0",
                        "-i", str(tmp / "list.txt"), "-ss", f"{start:.3f}", "-t", f"{total:.3f}",
                        "-i", str(common.audio_path("song", ROOT)), "-map", "0:v", "-map", "1:a",
                        "-c:v", "copy", "-c:a", "aac", "-b:a", "320k", "-t", f"{total:.3f}", "-movflags", "+faststart", str(out)],
                       check=True)
    print(f"done: {out} ({out.stat().st_size / 1e6:.0f} MB, {total:.2f} s)")


if __name__ == "__main__":
    main(sys.argv[1:])
