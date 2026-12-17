#!/usr/bin/env python3
"""A short vertical clip for social media, start to finish: short_clip.py <name> [--preview]

Edits the stretch (vertical_edit.py), adds the vertical title at the end with the music fading out, and puts the
cards on it (social_clip.py): logo at the top until the title comes in, the lyrics verse by verse and, in the
"social" version, the YouTube line; the "shorts" one goes without it. Two files come out in edit/vertical/:
clip-<name>-shorts.mp4 and clip-<name>-social.mp4 (with "-test" if --preview, at 720x1280 with the fast clips;
without it, 1080x1920 with the 2K versions, and it refuses if any is missing). It overwrites nothing: if they
already exist, it refuses.

The recipes are in plan/short-clips.json (template in templates/short-clips.example.json):
  {"vertical_title": {"preview": "shots/vertical/<id>v__<seed>.mp4", "final": "shots/vertical/final/<id>v-final__<seed>.mp4"},
   "clips": {"<name>": {"a": "p41", "b": "p48", "tail": 11, "outro": true}, ...}}
a and b: first and last shot; "tail": frames the last shot is lengthened so the verse ends inside (the final syllable
often falls in the next shot); "outro": whether it ends with the closing title (if not, "fade" in s, and it is best to
end on a pause in the song itself).

Calls other scripts: vertical_edit.py (--only --tail --crf --preview --outro --outro-duration --fade; it prints
"outro from <s> s") and social_clip.py <base.mp4> <out.mp4> [--lyrics <start s>] [--logo-until <s>] [--call <s>]
[--no-call] (it prints lines starting with "  lyrics" and "done").
"""
import re
import subprocess
import sys
from pathlib import Path

import common
import cuts

ROOT = cuts.ROOT
HERE = Path(__file__).resolve().parent
_RECIPES = common.read_json(ROOT / "plan" / "short-clips.json", {}) or {}
RECIPES = _RECIPES.get("clips", {})
TITLE = {True: (_RECIPES.get("vertical_title") or {}).get("preview"), False: (_RECIPES.get("vertical_title") or {}).get("final")}
OUTRO_DURATION, OUTRO_FADE = 2.25, 2.0
CALL_BEFORE_OUTRO = 3.38        # the YouTube line comes in this long before the title and stays over it


def main(args):
    name, preview = args[0], "--preview" in args
    if name not in RECIPES:
        sys.exit(f"no recipe \"{name}\" in plan/short-clips.json (there are: {', '.join(RECIPES) or 'none'})")
    r = RECIPES[name]
    if r.get("outro") and not TITLE[preview]:
        sys.exit("missing vertical_title in plan/short-clips.json")
    suffix = "-test" if preview else ""
    folder = ROOT / "edit" / "vertical"
    outs = {v: folder / f"clip-{name}-{v}{suffix}.mp4" for v in ("shorts", "social")}
    if any(s.exists() for s in outs.values()):
        sys.exit("already exists: " + ", ".join(str(s) for s in outs.values() if s.exists()))
    base = folder / "bases" / f"base-{name}{suffix}.mp4"
    base.parent.mkdir(parents=True, exist_ok=True)
    if base.exists():
        sys.exit(f"{base} already exists")
    cmd = [sys.executable, str(HERE / "vertical_edit.py"), str(base), "--only", f"{r['a']},{r['b']}", "--tail", str(r.get("tail", 0)),
           "--crf", "12"]
    if preview:
        cmd.append("--preview")
    if r.get("outro"):
        cmd += ["--outro", str(ROOT / TITLE[preview]), "--outro-duration", str(OUTRO_DURATION), "--fade", str(OUTRO_FADE)]
    else:
        cmd += ["--fade", str(r.get("fade", 0.05))]
    text = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout
    shots = {str(p["id"]): p for p in cuts.read_shots(ROOT)}
    start = round(float(shots[r["a"]]["start"]) * cuts.FPS) / cuts.FPS
    cards = ["--lyrics", f"{start:.4f}"]
    call = []
    if r.get("outro"):
        since = float(re.search(r"outro from ([\d.]+) s", text).group(1))
        cards += ["--logo-until", f"{since:.3f}"]
        call = ["--call", f"{OUTRO_DURATION + CALL_BEFORE_OUTRO:.2f}"]
    for version, extra in (("shorts", ["--no-call"]), ("social", call)):
        end = subprocess.run([sys.executable, str(HERE / "social_clip.py"), str(base), str(outs[version])] + cards + extra,
                             check=True, capture_output=True, text=True).stdout
        print("\n".join(l for l in end.splitlines() if l.startswith(("  lyrics", "done")) and (version == "shorts" or l.startswith("done"))),
              flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
