#!/usr/bin/env python3
"""Isolated vocals, lyrics aligned with per-word times, who sings each verse, and subtitles.

  vocals.py separate [--audio audio/song.wav] [--cpu]
        Demucs htdemucs_ft in two stems: audio/vocals.wav and audio/instrumental.wav (paths from plan/project.json).
        Takes seconds on GPU; a few minutes with --cpu (does not compete with ComfyUI for VRAM).
  vocals.py align --lyrics plan/lyrics.txt [--language en] [--windows plan/vocal-windows.json] [--low 265] [--high 295]
                 [--names man,woman] [--model large-v3] [--cpu] [--force]
        Forced alignment (stable-ts + faster-whisper) of the lyrics on the isolated vocals, refined with the vocal
        energy; who sings each verse by pitch (librosa.pyin): below --low Hz the first name, above --high the second,
        "both" if there is a lot of both, "unsure" if unknown. Writes analysis/lyrics-aligned.json and
        analysis/LYRICS.md. With --windows ([{"name", "window": [a, b], "lines": [...]}], one per sung section)
        it aligns section by section: much more reliable on songs with choirs, echoes or long intros.
  vocals.py subtitles [--format srt|vtt] [--offset 0] [--out analysis/lyrics.srt]
        Subtitles of the aligned lyrics (one verse per block) to upload as a YouTube subtitle track
        (or to burn in with ffmpeg). --offset adds seconds (e.g. the studio logo in front of the video).

lyrics.txt: one verse per line; empty lines and those starting with "[" (labels such as [Chorus]) are ignored.
Needs (in the analysis Python): demucs, stable-ts, faster-whisper, librosa, soundfile, numpy.
Always check the result by listening: alignment fails on held syllables, choirs and shouts (see references/03).

analysis/lyrics-aligned.json schema (read by the viewer and social_clip.py):
  {"verses": [{"section", "n", "lyric_text", "start", "end", "forced_start", "forced_end",
               "words": [{"word", "start", "end"}], "who", "confidence", "median_f0"}],
   "vocals_without_lyrics": [{"start", "end", "median_f0", "description"}],
   "stretches_without_vocals": [{"start", "end"}]}
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

ROOT = common.root()
OUTPUT = ROOT / "analysis" / "lyrics-aligned.json"


def opt(args, flag, default=None):
    return args[args.index(flag) + 1] if flag in args else default


# --------------------------------------------------------------------------- separate

def separate(args):
    audio = Path(opt(args, "--audio", common.audio_path("song", ROOT)))
    vocals = common.audio_path("vocals", ROOT)
    inst = vocals.with_name("instrumental.wav")
    if vocals.exists():
        sys.exit(f"{vocals} already exists (rename it if you want to redo it)")
    tmp = ROOT / "analysis" / "raw" / "demucs"
    command = [sys.executable, "-m", "demucs", "-n", "htdemucs_ft", "--two-stems", "vocals", "--int24", "-o", str(tmp), str(audio)]
    if "--cpu" in args:
        command[3:3] = ["-d", "cpu", "-j", "4"]
    subprocess.run(command, check=True)
    folder = tmp / "htdemucs_ft" / audio.stem
    vocals.parent.mkdir(parents=True, exist_ok=True)
    os.replace(folder / "vocals.wav", vocals)
    os.replace(folder / "no_vocals.wav", inst)
    print(f"done: {vocals} and {inst}")


# --------------------------------------------------------------------------- align

def lines_of(path: Path) -> list[str]:
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("["):
            out.append(line)
    return out


def align(args):
    if "--cpu" in args:
        os.environ["CUDA_VISIBLE_DEVICES"] = ""
    import numpy as np
    import soundfile as sf
    import librosa
    import stable_whisper

    lyrics = Path(opt(args, "--lyrics", ROOT / "plan" / "lyrics.txt"))
    language = opt(args, "--language", "en")
    low, high = float(opt(args, "--low", 265)), float(opt(args, "--high", 295))
    name_low, name_high = (opt(args, "--names", "man,woman")).split(",")
    if OUTPUT.exists() and "--force" not in args:
        sys.exit(f"{OUTPUT} already exists (--force to redo it; the previous one is kept as .previous.json)")
    vocals_path = common.audio_path("vocals", ROOT)
    x, sr = sf.read(vocals_path)
    mono = x.mean(1) if x.ndim > 1 else x
    y16 = librosa.resample(mono.astype("float32"), orig_sr=sr, target_sr=16000)
    device = "cpu" if "--cpu" in args else "cuda"
    model = stable_whisper.load_faster_whisper(opt(args, "--model", "large-v3"), device=device,
                                               compute_type="int8" if device == "cpu" else "float16")
    windows_path = opt(args, "--windows")
    if windows_path:
        windows = json.loads(Path(windows_path).read_text(encoding="utf-8"))
    else:
        windows = [{"name": "song", "window": [0, len(mono) / sr], "lines": lines_of(lyrics)}]
    verses = []
    for v in windows:
        a, b = v["window"]
        chunk = y16[int(a * 16000):int(b * 16000)]
        res = model.align(chunk, "\n".join(v["lines"]), language=language, original_split=True)
        for n, seg in enumerate(res.segments, 1):
            words = [{"word": w.word.strip(), "start": round(w.start + a, 2), "end": round(w.end + a, 2)} for w in seg.words]
            if not words:
                continue
            verses.append({"section": v["name"], "n": n, "lyric_text": seg.text.strip(),
                           "start": words[0]["start"], "end": words[-1]["end"], "words": words})
        print(f"{v['name']}: {len(res.segments)} verses", flush=True)

    # vocal energy every 50 ms and pitch every 10 ms
    h = int(sr * 0.05)
    k = len(mono) // h
    db = 20 * np.log10(np.sqrt((mono[:k * h].reshape(k, h) ** 2).mean(1)) + 1e-9)
    y22 = librosa.resample(mono.astype("float32"), orig_sr=sr, target_sr=22050)
    f0, _, _ = librosa.pyin(y22, fmin=70, fmax=1000, sr=22050, frame_length=2048, hop_length=220)

    def db_at(t):
        return db[min(max(int(t / 0.05), 0), len(db) - 1)]

    # refinement: the verse starts at the biggest energy rise near its start and ends when it falls 18 dB below its peak
    for i, v in enumerate(verses):
        a, b = v["start"], v["end"]
        i0, i1 = int(max(a - .15, 0) / .05), int((a + .15) / .05)
        seg = db[i0:i1 + 1]
        if len(seg) > 2:
            d = np.diff(seg)
            j = int(np.argmax(d))
            if d[j] > 6 and (i == 0 or (i0 + j + 1) * .05 > verses[i - 1]["end"]):
                a = (i0 + j + 1) * .05
        peak = db[int(a / .05):int(b / .05) + 1].max() if b > a else db_at(a)
        limit = verses[i + 1]["start"] if i + 1 < len(verses) else b + .3
        for j in range(int(max(b - .2, 0) / .05), min(int((b + .3) / .05), int(limit / .05)) + 1):
            if db[min(j, len(db) - 1)] < peak - 18:
                b = j * .05
                break
        v["forced_start"], v["forced_end"] = v["start"], v["end"]
        v["start"], v["end"] = round(a, 2), round(max(b, a + .3), 2)

        pitch = f0[int(v["start"] / 0.01):int(v["end"] / 0.01)]
        pitch = pitch[~np.isnan(pitch)]
        sung = pitch[pitch < 560]
        if len(sung) < 5:
            who, conf = "unsure", 0.2
        else:
            lo = float((sung < low).mean())
            hi = float((sung >= high).mean())
            if lo >= .25 and hi >= .25:
                who, conf = "both", 0.6
            elif lo >= .75:
                who, conf = name_low, round(min(0.95, .55 + .4 * lo), 2)
            elif hi >= .75:
                who, conf = name_high, round(min(0.95, .55 + .4 * hi), 2)
            else:
                who, conf = "unsure", 0.3
        v.update(who=who, confidence=conf, median_f0=round(float(np.median(sung)), 1) if len(sung) else None)

    # stretches with voice that are not lyrics (vocalisations, "aaah", echoes) and stretches without voice
    covered = np.zeros(len(db), bool)
    for v in verses:
        covered[int(max(v["start"] - .25, 0) / .05):int((v["end"] + .25) / .05) + 1] = True

    def stretches(mask, minimum):
        out, s = [], None
        for j, active in enumerate(mask):
            if active and s is None:
                s = j
            if not active and s is not None:
                out.append([s * .05, j * .05]); s = None
        if s is not None:
            out.append([s * .05, len(mask) * .05])
        merged = []
        for a, b in out:
            if merged and a - merged[-1][1] < .3:
                merged[-1][1] = b
            else:
                merged.append([a, b])
        return [t for t in merged if t[1] - t[0] >= minimum]

    no_lyrics = []
    for a, b in stretches((db > -35) & ~covered, .5):
        t = f0[int(a / .01):int(b / .01)]
        t = t[~np.isnan(t)]
        med = float(np.median(t)) if len(t) else None
        desc = ("steady high pitch >560 Hz: probably a synth in the vocal stem, not a human voice" if med and med >= 560
                else "pitched voice without lyrics (vocalisation, \"aaah\", echo)" if med else "noise or breath without pitch")
        no_lyrics.append({"start": round(a, 2), "end": round(b, 2), "median_f0": round(med, 1) if med else None, "description": desc})
    result = {"verses": verses, "vocals_without_lyrics": no_lyrics,
              "stretches_without_vocals": [{"start": round(a, 2), "end": round(b, 2)} for a, b in stretches(db < -45, .5)]}
    if OUTPUT.exists():
        os.replace(OUTPUT, OUTPUT.with_suffix(".previous.json"))
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    md = ["# Aligned lyrics", "", "Times in seconds of the song. Check by listening: alignment fails on held syllables.", "",
          "| section | # | start-end | who (conf.) | f0 | verse |", "|---|---|---|---|---|---|"]
    md += [f"| {v['section']} | {v['n']} | {v['start']:.2f}-{v['end']:.2f} | {v['who']} ({v['confidence']}) | "
           f"{v['median_f0'] or '-'} | {v['lyric_text']} |" for v in verses]
    md += ["", "## Vocals without lyrics", ""] + [f"- {t['start']:.2f}-{t['end']:.2f}: {t['description']}" for t in no_lyrics]
    (ROOT / "analysis" / "LYRICS.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"done: {OUTPUT} ({len(verses)} verses)")


# --------------------------------------------------------------------------- subtitles

def timestamp(t: float, vtt: bool) -> str:
    t = max(t, 0.0)
    h, m, s = int(t // 3600), int(t % 3600 // 60), t % 60
    ms = int(round((s - int(s)) * 1000))
    sep = "." if vtt else ","
    return f"{h:02d}:{m:02d}:{int(s):02d}{sep}{ms:03d}"


def subtitles(args):
    fmt = opt(args, "--format", "srt")
    vtt = fmt == "vtt"
    offset = float(opt(args, "--offset", 0))
    target = Path(opt(args, "--out", ROOT / "analysis" / f"lyrics.{fmt}"))
    if target.exists():
        sys.exit(f"{target} already exists")
    verses = json.loads(OUTPUT.read_text(encoding="utf-8"))["verses"]
    blocks = []
    for i, v in enumerate(verses):
        end = float(v["end"]) + 0.6                                   # the verse lingers a bit after being sung...
        if i + 1 < len(verses):
            end = min(end, float(verses[i + 1]["start"]) - 0.05)     # ...without stepping on the next one
        text = v["lyric_text"].strip()
        blocks.append((float(v["start"]) + offset, end + offset, text[:1].upper() + text[1:]))
    if vtt:
        body = "WEBVTT\n\n" + "\n".join(f"{timestamp(a, True)} --> {timestamp(b, True)}\n{t}\n" for a, b, t in blocks)
    else:
        body = "\n".join(f"{n}\n{timestamp(a, False)} --> {timestamp(b, False)}\n{t}\n" for n, (a, b, t) in enumerate(blocks, 1))
    target.write_text(body, encoding="utf-8")
    print(f"done: {target} ({len(blocks)} verses)")


if __name__ == "__main__":
    a = sys.argv[1:]
    commands = {"separate": separate, "align": align, "subtitles": subtitles}
    if not a or a[0] not in commands:
        print(__doc__)
        sys.exit(2)
    commands[a[0]](a[1:])
