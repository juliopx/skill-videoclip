#!/usr/bin/env python3
"""Jobs of the final version: every shot as chosen in the edit, redone in fast + 2K.

  final_jobs.py [--out plan/final-jobs.json] [ids ...]

It does not rebuild the prompt: it reads the recipe ComfyUI left recorded inside the chosen clip itself
(prompt, seed, frames, images and guide audio, with their hash) and adds the 2K second pass to it.
This way the first pass comes out the same as the clip the user approved, even if the shot's prompt or image
changed later. It checks that the rebuilt graph is identical to the recorded one.

Final quality tested: fast + 2K (4 turbo steps + latent upscale to the project.json "final" size, 2560x1440).
Clip output: shots/final/<id>-<hash>__<seed>.mp4; final_run.py launches them, shot by shot.
"""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

import h3

ROOT = common.root()
UPSCALE = [int(v) for v in common.project(ROOT)["video"]["final"]]
IMAGE_FOLDERS = ["shots/concepts", "shots/storyboard"]


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def image_index():
    """hash -> path. If several have the same content it prefers the name with a seed (the <id>.png link can change)."""
    index = {}
    for folder in IMAGE_FOLDERS:
        for f in sorted((ROOT / folder).glob("*.png")):
            h = file_hash(f)
            if h not in index or ("__" in f.name and "__" not in index[h].name):
                index[h] = f
    return index


def source(pid):
    """The clip the viewer is using for the shot."""
    cut = ROOT / "edit" / "cuts" / f"{pid}.json"
    if cut.exists():
        c = json.loads(cut.read_text())
        if c.get("type") == "clip":
            return ROOT / c["source"]
    chosen = ROOT / "shots" / "clips" / f"{pid}.mp4"
    if chosen.exists():
        return chosen
    candidates = sorted((ROOT / "shots" / "clips").glob(f"{pid}__*.mp4"))
    return candidates[0] if len(candidates) == 1 else None


def recorded_graph(clip):
    out = subprocess.run([common.FFPROBE, "-v", "error", "-show_entries", "format_tags=prompt", "-of", "default=nw=1:nk=1", str(clip)],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def clean(g):
    """Without hashes and with the guides renamed by their order in the chain: old clips number them 60, 62, 64
    and new ones 70, 71, 72 (changed when the second pass was added); the graph is the same."""
    g = {k: {a: b for a, b in v.items() if a != "is_changed"} for k, v in g.items()}
    guides = sorted((k for k, v in g.items() if v["class_type"] == "MiniMaxH3AddGuide"), key=int)
    name = {k: f"guide{i}" for i, k in enumerate(guides)}

    def ref(x):
        return [name.get(x[0], x[0]), x[1]] if isinstance(x, list) and len(x) == 2 and isinstance(x[0], str) else x

    return {name.get(k, k): {**v, "inputs": {a: ref(b) for a, b in v["inputs"].items()}} for k, v in g.items()}


def job(pid, images, errors):
    clip = source(pid)
    if clip is None:
        errors.append(f"{pid}: no chosen clip")
        return None
    g = recorded_graph(clip)
    node = g["8"]["inputs"]

    def image(n):
        h = g[n]["is_changed"][0]
        if h not in images:
            errors.append(f"{pid}: cannot find the image {g[n]['inputs']['image']} ({h[:12]})")
            return None
        return str(images[h])

    loads = sorted((k for k in g if g[k]["class_type"] == "LoadImage" and int(k) >= 100), key=int)
    first = image("59") if "59" in g else None
    last = image("61") if "61" in g else None
    n_refs = len(loads) - (1 if first else 0) - (1 if last else 0)
    t = {"name": pid, "prompt": node["prompt"], "refs": [image(k) for k in loads[:n_refs]]}
    if first:
        t["first_frame"] = first
    if last:
        t["last_frame"] = last
    audio = None
    if "63" in g:
        audio = g["63"]["inputs"]["audio"]
        guide_name = audio[len(h3.PREFIX):-len("_guide.wav")]
        guide = ROOT / "shots" / "clips" / "guides" / f"{guide_name}.wav"
        if not guide.exists():
            errors.append(f"{pid}: missing the audio guide {guide.name}")
        elif file_hash(h3.audio_to_32k(guide)) != g["63"]["is_changed"][0]:
            errors.append(f"{pid}: the audio guide {guide.name} is no longer the clip's")
        t["guide_audio"] = str(guide)
    t.update({"width": node["width"], "height": node["height"], "frames": node["length"],
              "seed": g["9"]["inputs"]["noise_seed"]})
    if "2" not in g:
        t["turbo"] = False
    t["steps"] = g["12"]["inputs"]["steps"]
    t["sampler"] = g["11"]["inputs"]["sampler_name"]
    if "30" in g:
        errors.append(f"{pid}: the chosen clip already has a second pass")
    if None in t["refs"] or (("59" in g) and not first) or (("61" in g) and not last):
        return None

    # the graph h3.py would build with this job (without the upscale) has to be the one recorded in the clip
    uploads = [g[k]["inputs"]["image"] for k in loads]
    p = g["59"]["inputs"]["image"] if first else None
    u = g["61"]["inputs"]["image"] if last else None
    rebuilt = clean(h3.video_graph(t, uploads, p, u, audio))
    recorded = clean(g)
    rebuilt["17"]["inputs"]["filename_prefix"] = recorded["17"]["inputs"]["filename_prefix"]  # the output name does not matter
    if rebuilt != recorded:
        different = sorted(k for k in set(rebuilt) | set(recorded) if rebuilt.get(k) != recorded.get(k))
        errors.append(f"{pid}: the rebuilt graph does not match the clip's (nodes {different})")
    t["upscale"] = UPSCALE
    t["_source"] = str(clip.relative_to(ROOT))
    # the name carries the recipe's hash: if the shot changes clip, image or prompt another file comes out
    # (h3.py skips the ones that already exist) and the previous one is kept
    t["_shot"] = pid
    t["name"] = f"{pid}-{hashlib.sha1(json.dumps(recorded, sort_keys=True).encode()).hexdigest()[:8]}"
    return t


def main(args):
    out = ROOT / "plan" / "final-jobs.json"
    if args[:1] == ["--out"]:
        out, args = Path(args[1]), args[2:]
    shots = json.loads((ROOT / "plan" / "shots.json").read_text(encoding="utf-8"))
    unknown = set(args) - {p["id"] for p in shots}
    if unknown:
        sys.exit(f"unknown shots: {sorted(unknown)}")
    images = image_index()
    errors, jobs = [], []
    print(f"{'id':5} {'source':28} {'seed':>7} {'frm':>4} {'refs':>4} guide  first frame")
    for p in shots:
        if args and p["id"] not in args:
            continue
        t = job(p["id"], images, errors)
        if t:
            jobs.append(t)
            print(f"{t['_shot']:5} {t['_source']:28} {t['seed']:7} {t['frames']:4} {len(t['refs']):4} "
                  f"{'yes' if t.get('guide_audio') else 'no':5}  {Path(t.get('first_frame', '-')).name}")
    if errors:
        print("\n".join(["ERRORS:"] + errors))
        sys.exit(1)
    out.write_text(json.dumps(jobs, ensure_ascii=False, indent=1))
    frames = sum(t["frames"] for t in jobs)
    print(f"{len(jobs)} jobs in {out}; graphs identical to those of the chosen clips. "
          f"Estimate at 30 min per 124-frame shot: {frames / 124 * 0.5:.1f} h")


if __name__ == "__main__":
    main(sys.argv[1:])
