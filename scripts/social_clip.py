#!/usr/bin/env python3
"""Cards for a short vertical clip for social media: social_clip.py <in.mp4> <out.mp4> [--call 3.4] [--no-call]
                                       [--logo-until s] [--lyrics s] [--crf 18] [--call-text "..."]
                                       [--full] [--final-youtube s]

Puts the logo (the gold title lettering, title.py) at the top for the whole clip and, in the last seconds (--call), the
call to watch the full music video on YouTube. Everything inside the zone the apps do not cover: the logo below the
top bar (centre at 10.5 % of the height) and the call on a line right under it (16 %), because lower down it covered
the action of the shot and further down are the apps' own texts and buttons.
--logo-until s removes the logo at that second (when the closing title comes in, which already says the name).
--lyrics s writes the lyrics, verse by verse, in the bottom third (s = second of the song where the clip starts: the
start of the first shot, rounded to a frame). --no-call leaves only the logo (for YouTube Shorts, where the call is
redundant). --call-text "..." changes the call (default: "text.call" in plan/project.json, "FULL MUSIC VIDEO ON
YOUTUBE"). It does not touch the sound. It refuses to overwrite the output.
--full is for the whole music video in vertical: no logo at the top, and each verse goes away at most 1 s after it is
sung (the full video has long instrumental interludes, where a hanging verse is annoying). --final-youtube s adds
s seconds of a card on black at the end, fading in: the gold title, "text.watch" with the red button and "text.search"
below (the video with the lyrics and a final part saying how to watch it on YouTube).
The card title is "title" in plan/project.json; the font is the project's title font (common.title_font).
Prints "  lyrics <a>-<b>  <verse>" per verse and a final "done: ..." line (short_clip.py parses them).
Also importable (trailer.py): CALL_CY (vertical centre of the call line) and call_png(w, h, target, text=None, cy=None).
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
import title

TEXT = common.project()["text"]
LOGO_CY, LOGO_WIDTH = 0.105, 0.52
CALL_CY = 0.158
LYRICS_CY = 0.775
FADE = 0.35


def call_png(w, h, target, text=None, cy=None, size=0.034):
    """The call, on one line under the logo: a play button and the spaced white text. Full canvas, transparent."""
    text = text or TEXT["call"]
    cy = CALL_CY if cy is None else cy
    path, index = cover.FONTS["title"]
    t1 = round(w * size)
    line = cover.spaced_text(ImageFont.truetype(path, t1, index=index), text, t1 * 0.13)
    bh = round(line.height * 1.5)
    bw = round(bh * 1.42)
    gap = round(w * 0.018)
    x = (w - (bw + gap + line.width)) // 2
    cy = round(cy * h)
    white, red = Image.new("L", (w, h), 0), Image.new("L", (w, h), 0)
    ImageDraw.Draw(red).rounded_rectangle([x, cy - bh // 2, x + bw, cy - bh // 2 + bh], radius=round(bh * 0.3), fill=255)
    cx, r = x + bw / 2, bh * 0.24
    ImageDraw.Draw(white).polygon([(cx - r * 0.8, cy - r), (cx - r * 0.8, cy + r), (cx + r * 1.1, cy)], fill=255)
    white.paste(line, (x + bw + gap, cy - line.height // 2), line)
    everything = Image.eval(Image.merge("RGB", (white, red, red)).convert("L"), lambda v: 255 if v > 8 else 0)
    shadow = everything.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(w * 0.012))
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    for color, layer in (((0, 0, 0), shadow.point(lambda v: int(v * 0.8))), ((214, 32, 32), red), ((255, 255, 255), white)):
        img = Image.alpha_composite(img, Image.merge("RGBA", (*Image.new("RGB", (w, h), color).split(), layer)))
    img.save(target)


def lyric_lines(song_start, duration, until, limit=None):
    """[(from, to, text)] in clip seconds: each verse of analysis/lyrics-aligned.json from when it starts being sung
    until the next one starts. With an outro (until), there are no lyrics over the outro: the last verse holds until it
    and one that would only peek in (under 0.6 s) is dropped."""
    verses = json.loads((cuts.ROOT / "analysis" / "lyrics-aligned.json").read_text())["verses"]
    clip_end = until if until is not None else duration
    inside = [(float(v["start"]) - song_start, v["lyric_text"].strip(), float(v["end"]) - song_start) for v in verses]
    inside = [(max(t, 0.0), x, e) for t, x, e in inside if -0.3 <= t < clip_end - 0.6]
    lines = []
    for i, (t, x, e) in enumerate(inside):
        end = inside[i + 1][0] if i + 1 < len(inside) else clip_end
        if limit is not None:                     # full video: the verse goes at most "limit" s after being sung
            end = min(end, e + limit)
        lines.append((t, end, x[0].upper() + x[1:]))
    return lines


def lyric_png(w, h, text, target):
    """One verse of the lyrics, on a centred line at 77.5 % of the height: below the action and above the apps' texts;
    at most 74 % of the width, so it does not run under the buttons on the right."""
    path, index = cover.FONTS["title"]
    t = round(w * 0.066)
    font = ImageFont.truetype(path, t, index=index)
    if font.getlength(text) > w * 0.74:
        font = ImageFont.truetype(path, round(t * w * 0.74 / font.getlength(text)), index=index)
    box = font.getbbox(text)
    layer = Image.new("L", (w, h), 0)
    ImageDraw.Draw(layer).text(((w - (box[2] - box[0])) / 2 - box[0], LYRICS_CY * h - (box[3] + box[1]) / 2), text,
                               font=font, fill=255)
    shadow = layer.filter(ImageFilter.MaxFilter(7)).filter(ImageFilter.GaussianBlur(w * 0.012))
    edge = layer.filter(ImageFilter.MaxFilter(5))
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    for color, mask in (((0, 0, 0), shadow.point(lambda v: int(v * 0.85))), ((20, 12, 4), edge.point(lambda v: int(v * 0.9))),
                        ((255, 248, 226), layer)):
        img = Image.alpha_composite(img, Image.merge("RGBA", (*Image.new("RGB", (w, h), color).split(), mask)))
    img.save(target)


def youtube_card_png(w, h, target):
    """The final card (full canvas, transparent): the gold title, the call with the red button and how to find it."""
    title.main([str(target), str(w), str(h), "0.78", "0.40"])
    img = Image.open(target).convert("RGBA")
    watch_png = target.with_name("card-call.png")
    call_png(w, h, watch_png, TEXT["watch"], 0.53, 0.05)
    img = Image.alpha_composite(img, Image.open(watch_png).convert("RGBA"))
    path, index = cover.FONTS["title"]
    t = round(w * 0.048)
    font = ImageFont.truetype(path, t, index=index)
    text = TEXT["search"].replace("{title}", common.project()["title"])
    box = font.getbbox(text)
    layer = Image.new("L", (w, h), 0)
    ImageDraw.Draw(layer).text(((w - (box[2] - box[0])) / 2 - box[0], 0.60 * h - (box[3] + box[1]) / 2), text,
                               font=font, fill=255)
    img = Image.alpha_composite(img, Image.merge("RGBA", (*Image.new("RGB", (w, h), (236, 226, 200)).split(), layer)))
    img.save(target)


def main(args):
    op = {a: args[i + 1] for i, a in enumerate(args) if a in ("--call", "--crf", "--logo-until", "--lyrics", "--final-youtube",
                                                              "--call-text")}
    call_text = op.get("--call-text", TEXT["call"])
    free = [a for i, a in enumerate(args) if not a.startswith("--") and (i == 0 or args[i - 1] not in op)]
    source, out = Path(free[0]).resolve(), Path(free[1]).resolve()
    if out.exists():
        sys.exit(f"already exists: {out}")
    probe = subprocess.run([common.FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries",
                            "stream=width,height:format=duration", "-of", "csv=p=0", str(source)],
                           capture_output=True, text=True, check=True)
    data = probe.stdout.split()
    w, h = (int(v) for v in data[0].split(",")[:2])
    dur = float(data[1])
    call_from = max(0.0, dur - float(op.get("--call", 3.4)))
    until = float(op["--logo-until"]) if "--logo-until" in op else None
    full = "--full" in args
    extra = float(op.get("--final-youtube", 0))
    half = 0.5 / cuts.FPS
    with tempfile.TemporaryDirectory(prefix="social_clip_") as tmp:
        tmp = Path(tmp)
        title.main([str(tmp / "logo.png"), str(w), str(h), str(LOGO_WIDTH), str(LOGO_CY)])
        # layers: (png, pre-filter, overlay condition)
        layers = [] if full else [(tmp / "logo.png", "format=rgba,colorchannelmixer=aa=0.94",
                                   f"lt(t,{until - half:.4f})" if until is not None else None)]
        if "--no-call" not in args and not full:
            call_png(w, h, tmp / "call.png", call_text)
            layers.append((tmp / "call.png", f"format=rgba,fade=t=in:st={call_from:.3f}:d={FADE}:alpha=1",
                           f"gte(t,{call_from:.3f})"))
        verses = lyric_lines(float(op["--lyrics"]), dur, until, 1.0 if full else None) if "--lyrics" in op else []
        for i, (a, b, text) in enumerate(verses):
            lyric_png(w, h, text, tmp / f"lyric{i}.png")
            layers.append((tmp / f"lyric{i}.png", "format=rgba", f"between(t,{a - half:.4f},{b - half:.4f})"))
        if extra:
            youtube_card_png(w, h, tmp / "card.png")
            layers.append((tmp / "card.png", f"format=rgba,fade=t=in:st={dur + 0.3:.3f}:d=0.9:alpha=1", f"gte(t,{dur:.3f})"))
        inputs, graph, prev = [], [], "0:v"
        if extra:                                  # black behind the last frame for the card
            graph.append(f"[0:v]tpad=stop_duration={extra:.3f}:stop_mode=add:color=black[v0]")
            prev = "v0"
        total = dur + extra
        for i, (png, flt, when) in enumerate(layers, start=1):
            inputs += ["-loop", "1", "-framerate", str(cuts.FPS), "-t", f"{total + 1:.3f}", "-i", str(png)]
            cond = f":enable='{when}'" if when else ""
            graph.append(f"[{i}:v]{flt}[c{i}];[{prev}][c{i}]overlay=0:0:format=auto{cond}[v{i}]")
            prev = f"v{i}"
        graph.append(f"[{prev}]{cuts.FORMAT}[o]")
        enc = [c for c in cuts.ENCODING if c != "-an"]
        enc[enc.index("-preset") + 1] = "slow"
        enc[enc.index("-crf") + 1] = op.get("--crf", "18")
        subprocess.run([*common.NICE, cuts.FFMPEG, "-hide_banner", "-loglevel", "error", "-n", "-i", str(source)] + inputs
                       + ["-filter_complex", ";".join(graph), "-map", "[o]", "-map", "0:a"]
                       + (["-af", f"apad=whole_dur={total:.3f}", "-c:a", "aac", "-b:a", "320k"] if extra else ["-c:a", "copy"])
                       + ["-t", f"{total:.3f}"]
                       + enc + ["-movflags", "+faststart", str(out)], check=True)
    for a, b, text in verses:
        print(f"  lyrics {a:6.2f}-{b:6.2f}  {text}")
    print(f"done: {out} ({out.stat().st_size / 1e6:.1f} MB, {dur + extra:.2f} s)")


if __name__ == "__main__":
    main(sys.argv[1:])
