#!/usr/bin/env python3
"""Video jobs (one clip per shot) for h3.py: the six-section prompt, the references, the chosen first frame and, in
sung shots, the piece of vocals that guides the mouth.

  clips_jobs.py [--out plan/clips-jobs.json] [--guides] [--seed 11] [id ...]   (no ids: all shots)

Reads plan/sheets.json (the sheets, as storyboard_jobs.py, plus their voice and pronouns), plan/shots.json and, for
singing, analysis/lyrics-aligned.json (vocals.py align). Each shot in shots.json carries "video":
  {"f": "what is seen in the first frame (looked at in the chosen image, not in the prompt)",
   "s": "one-sentence summary", "a": "the action, with @KEY, @F (the first frame) and @SING (the singing)",
   "c": "STATIC" | "slow:<movement>" | "tracking:<movement>" | "drone:<movement>" | free text,
   "snd": "ambient sound", optional: "m" (music), "hands": false (no human hands), "aerial": true,
   "card": "sentence that replaces the text prohibition" (the title shot), "remove": [keys],
   "extra_subjects": [keys the frame did not use but must be animated, e.g. a background group]}
and optionally "lipsync": ["KEY", ...] (who sings on screen) and "seed".
--guides cuts the vocal pieces (audio/vocals.wav) into shots/clips/guides/<id>.wav for the lipsync shots.
Checks before writing anything: 17k+5 frames covering the shot, the six sections once, <Picture N> and
<Subject N> consistent with the references, no stray @, no forbidden word, singing only where there is lipsync.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
import storyboard_jobs as sj  # noqa: E402

ROOT = common.root()
_VIDEO = common.project(ROOT)["video"]
FPS = int(_VIDEO["fps"])
W, H = (int(v) for v in _VIDEO["fast"])
BASE_FRAMES = 124           # 5.17 s: every shot lasting <= 4.9 s
BASE_DURATION = 4.9
MARGIN = 0.25               # seconds beyond the shot duration in the long ones
SEED = 11
SECTIONS = ("subject_definitions:", "summary:", "retention_analysis:", "detailed_description:",
            "overall_soundscape:", "non_diegetic_music:")
STATIC = "The camera is completely static, locked off on a tripod, with no zoom, no push-in and no cut."
FINGERS = "Every hand always has five normal fingers."
NO_VOICE = "No one speaks; there is no dialogue."
NO_REFS = {"place", "pose"}
GROUPS = {"group"}
CREATURES = {"creature"}
ALLOWED = ["no push-in", "never clasped behind the back"]
FORBIDDEN = ["push-in", "push in", "at attention", "drill", "at ease", "clasped"]


def closing(card=None):
    return ((card or "No text, titles or captions appear at any moment.") + " No new people, creatures or objects appear; the place "
            "and the light stay as in @F. The main action stays in the middle horizontal band of the frame.")


def slow(mov):
    return (f"The camera makes one single extremely slow, smooth, barely perceptible {mov}, with no zoom and no cut; "
            "it is the only camera movement.")


def tracking(mov):
    return (f"The camera travels slowly and steadily {mov} during the whole shot: one single smooth, continuous, clearly "
            "visible dolly movement on rails, with no zoom, no shake and no cut.")


def drone(mov):
    return f"The drone makes one single slow, smooth, steady {mov}, with no zoom and no cut."


def camera(c: str) -> str:
    if not c or c == "STATIC":
        return STATIC
    for prefix, f in (("slow:", slow), ("tracking:", tracking), ("drone:", drone)):
        if c.startswith(prefix):
            return f(c[len(prefix):].strip())
    return c


# --------------------------------------------------------------------------- singing

def fragments_in_window(verses, t0, t1, eps=0.02):
    """Words of each verse inside [t0, t1]; and the first word cut by the end, if any."""
    frags, cut = [], None
    for v in verses:
        inside = [w for w in v["words"] if w["start"] >= t0 - eps and w["end"] <= t1 + eps]
        if inside:
            frags.append({"who": v["who"], "start": inside[0]["start"], "end": inside[-1]["end"],
                          "text": " ".join(w["word"] for w in inside)})
        for w in v["words"]:
            if cut is None and w["start"] < t1 - eps and w["end"] > t1 + eps:
                cut = {"who": v["who"], "word": w["word"]}
    return frags, cut


def vocalisations(stretches, t0, t1, low=265):
    """Stretches of voice without lyrics (not the synth ones) that fall in the window."""
    out = []
    for t in stretches:
        if "not a human voice" in t.get("description", "") or t["end"] <= t0 or t["start"] >= t1 or not t.get("median_f0"):
            continue
        out.append({"who": "low" if t["median_f0"] < low else "high", "start": max(t["start"], t0),
                    "end": min(t["end"], t1), "text": None})
    return out


def who_sings(sheets: dict) -> dict:
    """vocals.py label (the --names ones, "low"/"high", "both", "unsure") -> sheet keys."""
    singers = {k: h for k, h in sheets["sheets"].items() if h.get("sings")}
    table = {}
    for k, h in singers.items():
        table.setdefault(h["sings"], []).append(k)
        table.setdefault("low" if h.get("register") == "low" else "high", []).append(k)
    everyone = list(singers)
    table["both"] = everyone
    table["unsure"] = everyone
    return table


def singing(singers, subjects, frags, cut, t1, sheets, language):
    """Sentences of the sung block. singers: on-screen keys in order; subjects: key -> <Subject k>."""
    table = sheets["sheets"]
    who = who_sings(sheets)
    label = {k: "S%d" % (i + 1) for i, k in enumerate(singers)}
    he, his = ("they", "their") if len(singers) > 1 else tuple(table[singers[0]].get("pronouns") or ("they", "their"))
    groups = []  # joins consecutive verses of the same cast with a short pause
    for f in frags:
        cast = who.get(f["who"], singers)
        on, off = [k for k in cast if k in singers], [k for k in cast if k not in singers]
        key = (tuple(on), tuple(off), f["text"] is None)
        if groups and groups[-1]["key"] == key and f["start"] - groups[-1]["end"] < 0.6 and f["text"]:
            groups[-1]["texts"].append(f["text"])
            groups[-1]["end"] = f["end"]
        else:
            groups.append({"key": key, "on": on, "off": off, "start": f["start"], "end": f["end"],
                           "texts": [f["text"]] if f["text"] else []})
    s3 = "" if he == "they" else "s"
    mouth = "mouths" if he == "they" else "mouth"
    sentences, prev_end, last_on = [], None, False
    for g in groups:
        if prev_end is not None and g["start"] - prev_end >= 0.6:
            sentences.append(f"There is a short pause in which {he} breathe{s3}.")
        then = "Then " if prev_end is not None else ""
        off_voice = " and ".join(table[k].get("voice", "a voice") for k in g["off"]) or "a voice"
        if g["on"]:
            names = " and ".join(f"{subjects[k]} ({label[k]})" for k in g["on"])
            verb = "sing together" if len(g["on"]) > 1 else "sings"
            voices = " and ".join(table[k].get("voice", "a singing voice") for k in g["on"])
            together = f", together with an off-screen {off_voice}" if g["off"] else ""
            if g["texts"]:
                sentences.append(f"{then}{names} {verb} in {voices}{together}, the mouth shaping every syllable "
                                 f"clearly, <d>[{language}] {', '.join(g['texts'])}</d>")
            else:
                sentences.append(f"{then}{names} {verb} a soft, wordless held vowel in {voices}{together}, the mouth open and still.")
            sentences += [f"Meanwhile {subjects[k]} keeps {(table[k].get('pronouns') or ['', 'their'])[1]} lips closed, listening."
                          for k in singers if k not in g["on"]]
        else:
            lyric = f"«{', '.join(g['texts'])}»" if g["texts"] else "a soft wordless vowel"
            sentences.append(f"Then an off-screen {off_voice} sings {lyric}, while {he} keep{s3} {his} lips closed, listening, "
                             "breathing calmly.")
        prev_end, last_on = g["end"], bool(g["on"])
    if not frags:
        sentences.append(f"{he.capitalize()} keep{s3} {his} {mouth} closed, breathing calmly.")
    if cut and any(k in singers for k in who.get(cut["who"], [])):
        sentences.append(f"As the shot ends, {he} open{s3} {his} {mouth} to begin the next word.")
    elif last_on and t1 - prev_end >= 0.6:
        sentences.append(f"Then {he} close{s3} {his} {mouth} and hold{s3} still, breathing, until the end of the shot.")
    return " ".join(sentences)


# --------------------------------------------------------------------------- job

def frame_count(duration):
    """Clip frames: 124 (5.17 s) for short shots; in long ones, the first 17k+5 that covers shot + margin."""
    if duration <= BASE_DURATION:
        return BASE_FRAMES
    k = 0
    while (17 * k + 5) / FPS < duration + MARGIN:
        k += 1
    return 17 * k + 5


def ref_keys(shot, sheets):
    """Sheets the frame used (per storyboard_jobs.build), without places or poses, plus the extra subjects."""
    table = sheets["sheets"]
    v = shot.get("video") or {}
    built = sj.build(shot["id"], shot.get("image", ""), sheets)
    remove = set(v.get("remove") or [])
    keys = [k for k in built["keys"] if table[k].get("file") and table[k].get("type") not in NO_REFS and k not in remove]
    return keys + [k for k in (v.get("extra_subjects") or []) if k not in keys]


def definition(k, i, table):
    desc = table[k]["description"].format(n="<Picture %d>" % i)
    return f"<Subject {i}> {'are' if table[k].get('type') in GROUPS else 'is'} {desc}."


def retention(k, i, table):
    kind = table[k].get("type")
    if kind == "object":
        what = "shape, colours and materials stay identical; it stays one single rigid, intact object"
    elif kind in CREATURES:
        what = "body, skin, colours and proportions stay identical"
    elif kind in GROUPS:
        what = "clothes and objects stay identical"
    else:
        what = "face, hair, clothes, build and every object stay identical"
    return f"<Subject {i}> (appears in [Shot 1]): fully_preserved - {what}."


def job(shot, lyrics, guides, sheets, seed):
    pid, m = shot["id"], shot["video"]
    table = sheets["sheets"]
    keys = ref_keys(shot, sheets)
    n = frame_count(float(shot["end"]) - float(shot["start"]))
    subjects = {k: "<Subject %d>" % (i + 1) for i, k in enumerate(keys)}
    first = "<Picture %d>" % (len(keys) + 1)

    def put(text):
        for k in sorted(table, key=len, reverse=True):
            text = text.replace("@" + k, subjects.get(k) or table[k].get("short") or "the same")
        return text.replace("@F", first)

    action = m["a"]
    lipsync = shot.get("lipsync")
    if lipsync:
        singers = [lipsync] if isinstance(lipsync, str) else list(lipsync)
        t0, t1 = float(shot["start"]), float(shot["start"]) + n / FPS
        frags, cut = fragments_in_window(lyrics.get("verses", []), t0, t1)
        frags = sorted(frags + vocalisations(lyrics.get("vocals_without_lyrics", []), t0, t1), key=lambda f: f["start"])
        action = action.replace("@SING", singing(singers, subjects, frags, cut, t1, sheets, sheets.get("sung_language", "English")))
    else:
        action += " " + NO_VOICE
    if m.get("hands", True):
        action += " " + FINGERS
    kind = "single continuous aerial drone shot" if m.get("aerial") else "single continuous live-action shot"
    mode = "[keyframe completion + reference generation]" if keys else "[keyframe completion]"
    defs = [definition(k, i + 1, table) for i, k in enumerate(keys)]
    defs.append(f"{first} is the first frame of [Shot 1], showing {m['f']}.")
    ret = [retention(k, i + 1, table) for i, k in enumerate(keys)]
    ret.append(f"{first} ([Shot 1] first frame): fully_preserved - composition, place, light and background.")
    music = m.get("m") or (sheets.get("music_vocal") if lipsync else None) or sheets.get("music") or "A soft instrumental bed."
    prompt = "\n\n".join([
        "subject_definitions:\n" + "\n".join(defs),
        f"summary:\n{mode} The target video is a {kind} that begins from {first}: {m['s']}",
        "retention_analysis:\n" + "\n".join(ret),
        f"detailed_description:\n{sheets.get('video_style', '')}\n[Shot 1] The shot begins from {first}. {action} "
        f"{camera(m.get('c', 'STATIC'))} {closing(m.get('card'))}",
        f"overall_soundscape:\n{m.get('snd', 'Quiet ambient sound.')}",
        f"non_diegetic_music:\n{music}",
    ])
    t = {"name": pid, "prompt": put(prompt), "refs": [str(ROOT / table[k]["file"]) for k in keys],
         "first_frame": str(ROOT / "shots" / "storyboard" / f"{pid}.png")}
    if m.get("last_frame"):
        t["last_frame"] = str(ROOT / m["last_frame"])
    if lipsync and guides:
        t["guide_audio"] = str(cut_guide(pid, float(shot["start"]), n / FPS))
    t.update({"width": W, "height": H, "frames": n, "seed": int(shot.get("seed") or seed)})
    return t


def cut_guide(pid, start, duration):
    target = ROOT / "shots" / "clips" / "guides" / f"{pid}.wav"
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([common.FFMPEG, "-nostdin", "-loglevel", "error", "-n", "-ss", f"{start:.3f}", "-t", f"{duration:.4f}",
                        "-i", str(common.audio_path("vocals", ROOT)), str(target)], check=True)
    return target


def check(jobs, shots, guides):
    errors = []
    by_id = {p["id"]: p for p in shots}
    for t in jobs:
        pid, pr, n = t["name"], t["prompt"], t["frames"]
        for path in t["refs"] + [t["first_frame"]] + ([t["last_frame"]] if t.get("last_frame") else []):
            if not Path(path).exists():
                errors.append(f"{pid}: {path} does not exist")
        dur = float(by_id[pid]["end"]) - float(by_id[pid]["start"])
        if (n - 5) % 17 or n != frame_count(dur) or n / FPS < dur:
            errors.append(f"{pid}: {n} frames is not 17k+5 or does not cover {dur:.2f} s")
        for s in SECTIONS:
            if pr.count(s) != 1:
                errors.append(f"{pid}: section {s} appears {pr.count(s)} times")
        nref = len(t["refs"])
        nimg = nref + 1 + (1 if t.get("last_frame") else 0)
        imgs = {int(x) for x in re.findall(r"<Picture (\d+)>", pr)}
        subs = {int(x) for x in re.findall(r"<Subject (\d+)>", pr)}
        defs = pr.split("summary:")[0]
        if not imgs <= set(range(1, nimg + 1)) or not set(range(1, nref + 2)) <= imgs:
            errors.append(f"{pid}: Picture {sorted(imgs)} with {nref} refs")
        if subs != set(range(1, nref + 1)):
            errors.append(f"{pid}: Subject {sorted(subs)} with {nref} refs")
        if nimg > sj.MAX_REFS:
            errors.append(f"{pid}: {nimg} images (maximum {sj.MAX_REFS})")
        for i in range(1, nref + 1):
            if f"<Subject {i}> is" not in defs and f"<Subject {i}> are" not in defs:
                errors.append(f"{pid}: <Subject {i}> not defined")
        if f"<Picture {nref + 1}> is the first frame" not in defs:
            errors.append(f"{pid}: first frame not defined")
        if "@" in pr:
            errors.append(f"{pid}: a @ marker is left")
        clean = pr.lower()
        for ok in ALLOWED:
            clean = clean.replace(ok, "")
        for bad in FORBIDDEN:
            if bad in clean:
                errors.append(f"{pid}: contains '{bad}'")
        if by_id[pid].get("lipsync"):
            if "<d>[" not in pr and "closed" not in pr:
                errors.append(f"{pid}: lipsync without sung text")
            if guides and not Path(t.get("guide_audio", "")).exists():
                errors.append(f"{pid}: audio guide missing")
        elif "<d>" in pr:
            errors.append(f"{pid}: dialogue in a shot without lipsync")
    return errors


def summary_table(jobs, shots):
    by_id = {p["id"]: p for p in shots}
    print(f"{'id':5} {'sec':>5} {'frm':>4} {'refs':>4} {'sings':14} action")
    for t in jobs:
        p = by_id[t["name"]]
        action = t["prompt"].split("[Shot 1] The shot begins from ")[1].split(". ", 1)[-1]
        sings = p.get("lipsync") or ""
        print(f"{t['name']:5} {float(p['end']) - float(p['start']):5.2f} {t['frames']:4} {len(t['refs']):4} "
              f"{','.join(sings) if isinstance(sings, list) else sings:14} {action[:60]}")


def main(args):
    out, guides, seed = ROOT / "plan" / "clips-jobs.json", False, SEED
    while args and args[0].startswith("--"):
        if args[0] == "--out":
            out, args = Path(args[1]), args[2:]
        elif args[0] == "--seed":
            seed, args = int(args[1]), args[2:]
        elif args[0] == "--guides":
            guides, args = True, args[1:]
        else:
            sys.exit(f"unknown option: {args[0]}")
    sheets, shots = sj.read_sheets(ROOT), sj.read_shots(ROOT)
    lyrics = common.read_json(ROOT / "analysis" / "lyrics-aligned.json", {}) or {}
    unknown = set(args) - {p["id"] for p in shots}
    if unknown:
        sys.exit(f"unknown shots: {sorted(unknown)}")
    chosen = [p for p in shots if (not args or p["id"] in args)]
    no_video = [p["id"] for p in chosen if not p.get("video")]
    if no_video:
        sys.exit("shots without \"video\" in plan/shots.json: " + " ".join(no_video))
    jobs = [job(p, lyrics, guides, sheets, seed) for p in chosen]
    errors = check(jobs, shots, guides)
    summary_table(jobs, shots)
    if errors:
        print("\n".join(["ERRORS:"] + errors))
        sys.exit(1)
    out.write_text(json.dumps(jobs, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(jobs)} jobs in {out}; checks OK")


if __name__ == "__main__":
    main(sys.argv[1:])
