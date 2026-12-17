#!/usr/bin/env python3
"""Image jobs (the starting frame of each shot) for h3.py, from plan/sheets.json and plan/shots.json.

  storyboard_jobs.py [--out plan/storyboard-jobs.json] [--seeds 11,42,77] [id ...]   (no ids: all shots)

plan/sheets.json (template in templates/sheets.example.json):
  {"image_style": "style prefix of all the frames", "image_suffix": "suffix (a single photo, no text...)",
   "image_size": [2688, 1536],
   "sheets": {"KEEPER": {"file": "shots/concepts/p01-keeper__11.png",
                         "description": "the man from the character sheet {n} (same face, ...)",
                         "short": "the man", "type": "person"}, ...}}
  - {n} is where the image goes (<Picture k>); with "file": null the description goes alone, without an image
    (lights, stretches);
  - "type": person | group | creature | object | place | pose. Those of type place and pose are only for the image:
    clips_jobs.py does not pass them to the video (the model copies the place or the pose instead of using them).
plan/shots.json: each shot carries "image": the frame text with @KEY where each sheet goes. The first time a key
appears its description is put and its image is added as a reference; the next times, its "short".
Up to 9 references per job (H3 limit). Checks that the images exist and that no stray @ is left.

Importable API (used by clips_jobs.py as `sj`): MAX_REFS, read_sheets(root), read_shots(root),
build(pid, text, sheets, seeds=(11,), root) -> {"name", "size", "seeds", "refs", "keys", "prompt"}.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

ROOT = common.root()
MAX_REFS = 9


def read_sheets(root: Path = ROOT) -> dict:
    data = common.read_json(root / "plan" / "sheets.json")
    if not isinstance(data, dict) or not isinstance(data.get("sheets"), dict):
        sys.exit("missing plan/sheets.json with {\"sheets\": {...}} (template in templates/sheets.example.json)")
    return data


def read_shots(root: Path = ROOT) -> list[dict]:
    data = common.read_json(root / "plan" / "shots.json")
    if isinstance(data, dict):
        data = data.get("shots")
    if not isinstance(data, list):
        sys.exit("missing plan/shots.json (template in templates/shots.example.json)")
    return [p for p in data if isinstance(p, dict) and p.get("id")]


def build(pid: str, text: str, sheets: dict, seeds=(11,), root: Path = ROOT) -> dict:
    """The image job of a shot: replaces each @KEY and collects the references in order of appearance."""
    table = sheets["sheets"]
    keys, refs = [], []

    def substitute(m):
        k = m.group(1)
        if k not in table:
            raise SystemExit(f"{pid}: @{k} is not in plan/sheets.json")
        if k not in keys:
            keys.append(k)
            if not table[k].get("file"):
                return table[k]["description"]
            refs.append(k)
            return table[k]["description"].format(n="{%d}" % (len(refs) - 1))
        return table[k].get("short") or "the same"

    body = re.sub(r"@([A-Z][A-Z0-9_]*)", substitute, text.replace("{", "{{").replace("}", "}}"))
    return {"name": pid, "size": list(sheets.get("image_size") or [2688, 1536]), "seeds": list(seeds),
            "refs": [str(root / table[k]["file"]) for k in refs], "keys": keys,
            "prompt": sheets.get("image_style", "") + body + sheets.get("image_suffix", "")}


def main(args):
    out, seeds = ROOT / "plan" / "storyboard-jobs.json", (11,)
    while args and args[0].startswith("--"):
        if args[0] == "--out":
            out = Path(args[1])
        elif args[0] == "--seeds":
            seeds = tuple(int(x) for x in args[1].split(","))
        else:
            sys.exit(f"unknown option: {args[0]}")
        args = args[2:]
    sheets, shots = read_sheets(), read_shots()
    unknown = set(args) - {p["id"] for p in shots}
    if unknown:
        sys.exit(f"unknown shots: {sorted(unknown)}")
    errors, jobs = [], []
    for p in shots:
        if args and p["id"] not in args:
            continue
        if not p.get("image"):
            errors.append(f"{p['id']}: no \"image\" text")
            continue
        t = build(p["id"], p["image"], sheets, p.get("image_seeds") or seeds)
        for r in t["refs"]:
            if not Path(r).exists():
                errors.append(f"{p['id']}: {r} does not exist")
        if len(t["refs"]) > MAX_REFS:
            errors.append(f"{p['id']}: {len(t['refs'])} references (maximum {MAX_REFS})")
        if "@" in t["prompt"]:
            errors.append(f"{p['id']}: a @ is left in the text")
        t["prompt"].format(*["<Picture %d>" % (i + 1) for i in range(len(t["refs"]))])
        del t["keys"]
        jobs.append(t)
    if errors:
        sys.exit("\n".join(["ERRORS:"] + errors))
    out.write_text(json.dumps(jobs, ensure_ascii=False, indent=1), encoding="utf-8")
    print(len(jobs), "jobs in", out, "; refs per shot:", [len(t["refs"]) for t in jobs])


if __name__ == "__main__":
    main(sys.argv[1:])
