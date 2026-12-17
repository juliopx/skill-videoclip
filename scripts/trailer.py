#!/usr/bin/env python3
"""Trailer with free cuts: trailer.py <out.mp4> [--plan plan/trailer.json] [--preview] [--vertical] [--crf 15]
                                         [--music <wav>] [--no-music]

Unlike final_edit.py it does not follow the song's timeline: it assembles what the plan says, in that order, and puts
other music on it. It reuses the edit's framings (plan/edit.json) and the vertical's (plan/vertical.json).

plan (JSON): {"music": "audio/trailer/x.wav", "music_start": 0, "call": 2.5, "cuts": [...]}; each cut is
  {"shot": "p41", "in": 0.4, "duration": 1.2}   a piece of the shot from "in" (seconds of the clip); optional:
        "speed", "lift" (as in edit.json), "x" (as in vertical.json), "fade_in"/"fade_out" (fades, s)
  {"black": 0.5}                                black
  {"card": "LINE 1|LINE 2", "duration": 1.5}   gold card on black ("|" separates lines); "fade_in"/"fade_out"
  {"image": "path.png", "image_v": "path-vertical.png", "duration": 1.5}   an image (e.g. a 3D card from H3) at full
        frame, cropped without distortion and slowly zooming in; "image_v" is the one for the vertical format
  {"video": "path.mp4", "video_v": "path-vertical.mp4", "in": 0, "duration": 1.5}   a loose video (an animated card),
        at full frame and cropped without distortion; optional "speed"
"call": final seconds with the "FULL MUSIC VIDEO ON YOUTUBE" line (text.call in plan/project.json; 0 = none).
--preview uses the fast clips (1344x562 or 720x1280); without it, the 2K finals (2560x1072 or 1080x1920).
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

import common
import cover
import cuts
import final_edit as fe
import social_clip
import vertical_edit as ve

ROOT, FPS = cuts.ROOT, cuts.FPS
CALL_CY = {False: 0.885, True: 0.87}       # horizontal, vertical (fraction of the height)
CALL_WIDTH = {False: 0.62, True: 1.0}      # width of the canvas the call is drawn on (fraction of the frame)
GOLD = ((255, 246, 210), (242, 202, 104), (186, 128, 38))


def frame_size(preview, vertical):
    if vertical:
        return ve.OUT_SIZE[preview]
    return (cuts.W, cuts.BAND_H) if preview else (fe.W, fe.H)


def encoding(preview, crf):
    enc = list(cuts.ENCODING)
    enc[enc.index("-preset") + 1] = "veryfast" if preview else "slow"
    enc[enc.index("-crf") + 1] = str(crf)
    return enc


def card_png(text, w, h, vertical, target):
    """Gold card (same font as the title) centred on black, one or several lines."""
    path, index = cover.FONTS["title"]
    lines = [l.strip() for l in text.split("|")]
    size = round((w * 0.085) if vertical else (h * 0.105))
    max_w = w * (0.84 if vertical else 0.72)
    masks = [cover.spaced_text(ImageFont.truetype(path, size, index=index), l, size * 0.2) for l in lines]
    scale = min(1.0, max_w / max(m.width for m in masks))
    if scale < 1:
        masks = [m.resize((round(m.width * scale), round(m.height * scale)), Image.LANCZOS) for m in masks]
    line_h = max(m.height for m in masks)
    step = round(line_h * 1.75)
    y0 = round(h / 2 - (step * (len(masks) - 1) + line_h) / 2)
    layer = Image.new("L", (w, h), 0)
    gold = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(gold)
    for i, m in enumerate(masks):
        y = y0 + i * step
        layer.paste(m, ((w - m.width) // 2, y + (line_h - m.height)))
        for yy in range(y, y + line_h + 1):
            t = (yy - y) / max(line_h, 1)
            a, b, u = (GOLD[0], GOLD[1], t / 0.55) if t < 0.55 else (GOLD[1], GOLD[2], (t - 0.55) / 0.45)
            d.line([(0, yy), (w, yy)], fill=tuple(int(a[k] + (b[k] - a[k]) * u) for k in range(3)))
    halo = layer.filter(ImageFilter.GaussianBlur(w * 0.012)).point(lambda v: int(v * 0.35))
    img = Image.new("RGB", (w, h), (0, 0, 0))
    img.paste(Image.new("RGB", (w, h), (150, 96, 30)), (0, 0), halo)
    img.paste(gold, (0, 0), layer)
    img.save(target)
    return target


def call_png(w, h, vertical, target):
    """The clips' YouTube line, in the lower third of the frame."""
    call_w = round(w * CALL_WIDTH[vertical] / 2) * 2
    social_clip.call_png(call_w, h, target, cy=CALL_CY[vertical])
    if call_w != w:
        canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        canvas.paste(Image.open(target), ((w - call_w) // 2, 0))
        canvas.save(target)
    return target


def with_fades(command, n, fade_in, fade_out):
    """Adds fades from/to black to a fe.command / ve.command command (-vf or -filter_complex ending in [o])."""
    f = ""
    if fade_in:
        f += f",fade=t=in:st=0:d={fade_in:.3f}"
    if fade_out:
        f += f",fade=t=out:st={max(n / FPS - fade_out, 0):.3f}:d={fade_out:.3f}"
    if not f:
        return command
    command = list(command)
    if "-vf" in command:
        i = command.index("-vf") + 1
        command[i] += f
    else:
        i = command.index("-filter_complex") + 1
        assert command[i].endswith("[o]")
        command[i] = command[i][:-3] + f + "[o]"
    return command


def image_command(png, target, n, w, h, preview, crf, fade_in, fade_out):
    """A full-frame image that zooms in very slowly (from 100 % to 104 %)."""
    vf = (f"scale={w * 2}:{h * 2}:force_original_aspect_ratio=increase:flags=lanczos,crop={w * 2}:{h * 2},"
          f"zoompan=z='1+0.04*on/{max(n - 1, 1)}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={w}x{h}:fps={FPS},"
          f"{cuts.FORMAT}")
    base = [*common.NICE, cuts.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-loop", "1", "-framerate", str(FPS),
            "-i", str(png), "-vf", vf, "-frames:v", str(n)] + encoding(preview, crf) + [str(target)]
    return with_fades(base, n, fade_in, fade_out)


def main(args):
    op = {a: args[i + 1] for i, a in enumerate(args) if a in ("--crf", "--plan", "--music")}
    preview, vertical, no_music = "--preview" in args, "--vertical" in args, "--no-music" in args
    free = [a for i, a in enumerate(args) if not a.startswith("--") and (i == 0 or args[i - 1] not in op)]
    out = Path(free[0]).resolve()
    if out.exists():
        sys.exit(f"already exists: {out}")
    plan = json.loads(Path(op.get("--plan", ROOT / "plan" / "trailer.json")).read_text())
    crf = op.get("--crf", "20" if preview else "15")
    w, h = frame_size(preview, vertical)
    timeline = dict(cuts.timeline(ROOT))
    verticals = ve.read_vertical()
    done, _ = ({}, []) if preview else fe.finals_up_to_date()
    missing = sorted({c["shot"] for c in plan["cuts"] if "shot" in c and not preview and c["shot"] not in done
                      and not (vertical and isinstance(verticals.get(c["shot"]), dict) and verticals[c["shot"]].get("own"))})
    if missing:
        sys.exit("no up-to-date final version: " + " ".join(missing))
    total = 0
    with tempfile.TemporaryDirectory(prefix="trailer_") as tmp:
        tmp = Path(tmp)
        concat = []
        for i, c in enumerate(plan["cuts"]):
            target = tmp / f"{i:03d}.mp4"
            fade_in, fade_out = float(c.get("fade_in", 0)), float(c.get("fade_out", 0))
            if "shot" in c:
                pid = c["shot"]
                r = dict(timeline[pid])
                n = max(1, round(float(c["duration"]) * FPS))
                r.update(n=n, **{"in": float(c.get("in", r["in"]))}, speed=float(c.get("speed", r["speed"])))
                if "lift" in c:
                    r["lift"] = cuts.lift({"lift": c["lift"]})
                elif isinstance(r.get("lift"), list):   # a pan made for the whole shot: here, its midpoint
                    r["lift"] = round(sum(v for _, v in r["lift"]) / len(r["lift"]))
                if vertical:
                    v = verticals.get(pid)
                    own = v if isinstance(v, dict) and v.get("own") else None
                    if own:
                        source = ROOT / (own["own"] if preview else own.get("own_final", own["own"]))
                    else:
                        source = ROOT / r["source"] if preview else done[pid]
                    x, width = ve.framing(c["x"] if "x" in c else v)
                    if isinstance(x, list) and "x" not in c:   # a pan of the whole shot: its midpoint
                        x = sum(p[1] for p in x) / len(x)
                    command = ve.command(pid, r, source, target, preview, crf, x, width, False, None, own)
                else:
                    source = ROOT / r["source"] if preview else done[pid]
                    command = fe.command(pid, r, source, target, preview, crf, None)
                command = with_fades(command, n, fade_in, fade_out)
                what = f"{pid} from {r['in']:.2f}"
            elif "black" in c:
                n = max(1, round(float(c["black"]) * FPS))
                command = [*common.NICE, cuts.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi",
                           "-i", f"color=c=black:s={w}x{h}:r={FPS}", "-vf", cuts.FORMAT, "-frames:v", str(n)] \
                    + encoding(preview, crf) + [str(target)]
                what = "black"
            elif "image" in c:
                n = max(1, round(float(c["duration"]) * FPS))
                img = ROOT / (c.get("image_v", c["image"]) if vertical else c["image"])
                command = image_command(img, target, n, w, h, preview, crf, fade_in, fade_out)
                what = f"image {img.name}"
            elif "video" in c:
                n = max(1, round(float(c["duration"]) * FPS))
                vid = ROOT / (c.get("video_v", c["video"]) if vertical else c["video"])
                speed = float(c.get("speed", 1))
                vf = (f"setpts=PTS/{speed},fps={FPS},scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,"
                      f"crop={w}:{h},{cuts.FORMAT},trim=end_frame={n},tpad=stop_mode=clone:stop_duration={n / FPS:.3f},"
                      f"trim=end_frame={n},setpts=PTS-STARTPTS")
                command = [*common.NICE, cuts.FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
                           "-ss", f"{float(c.get('in', 0)):.3f}", "-i", str(vid), "-an", "-vf", vf, "-frames:v", str(n)] \
                    + encoding(preview, crf) + [str(target)]
                command = with_fades(command, n, fade_in, fade_out)
                what = f"video {vid.name}"
            else:
                n = max(1, round(float(c["duration"]) * FPS))
                png = card_png(c["card"], w, h, vertical, tmp / f"{i:03d}.png")
                command = image_command(png, target, n, w, h, preview, crf, fade_in, fade_out)
                what = "card \"" + c["card"] + "\""
            subprocess.run(command, check=True)
            print(f"{total / FPS:6.2f}  {n / FPS:5.2f}  {what}", flush=True)
            total += n
            concat.append(f"file '{Path(target).as_posix()}'\n")
        dur = total / FPS
        (tmp / "list.txt").write_text("".join(concat))
        base = [*common.NICE, cuts.FFMPEG, "-hide_banner", "-loglevel", "error", "-n", "-f", "concat", "-safe", "0",
                "-i", str(tmp / "list.txt")]
        call = float(plan.get("call", 0))
        inputs, graph, video = [], [], "0:v"
        if call > 0:
            png = call_png(w, h, vertical, tmp / "call.png")
            inputs += ["-loop", "1", "-framerate", str(FPS), "-t", f"{dur + 1:.3f}", "-i", str(png)]
            t0 = dur - call
            graph.append(f"[1:v]format=rgba,fade=t=in:st={t0:.3f}:d=0.4:alpha=1[ll];"
                         f"[0:v][ll]overlay=0:0:format=auto:enable='gte(t,{t0:.3f})',{cuts.FORMAT}[v]")
            video = "[v]"
        music = None if no_music else op.get("--music", plan.get("music"))
        k = 2 if call > 0 else 1
        if music:
            inputs += ["-ss", f"{float(plan.get('music_start', 0)):.3f}", "-t", f"{dur:.3f}", "-i", str(ROOT / music)]
            graph.append(f"[{k}:a]afade=t=out:st={max(dur - 0.6, 0):.3f}:d=0.6[a]")
        else:
            inputs += ["-f", "lavfi", "-t", f"{dur:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
            graph.append(f"[{k}:a]anull[a]")
        enc_v = ["-c:v", "copy"] if video == "0:v" else [x for x in encoding(preview, crf) if x != "-an"]
        subprocess.run(base + inputs + ["-filter_complex", ";".join(graph), "-map", video, "-map", "[a]"] + enc_v
                       + ["-c:a", "aac", "-b:a", "320k", "-t", f"{dur:.3f}", "-movflags", "+faststart", str(out)], check=True)
    print(f"done: {out} ({out.stat().st_size / 1e6:.1f} MB, {dur:.2f} s, {w}x{h})")


if __name__ == "__main__":
    main(sys.argv[1:])
