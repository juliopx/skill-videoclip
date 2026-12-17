#!/usr/bin/env python3
"""Music with ACE Music (ACE-Music-V1-Flash) on this PC: variants of a piece (trailer, intro, short version...).

  music.py <plan/trailer-music.json> <output_dir> [variant no. ...]

Without numbers, generates the variants that do not exist yet in the folder (<name>-NN.wav). Uses the `acemusic`
command line (installed with ACE Music; "acemusic" in config.json or VIDEOCLIP_ACEMUSIC if it is not on the PATH)
against the local service (VIDEOCLIP_ACEMUSIC_URL / "acemusic_url", default http://127.0.0.1:23765; if it does not
answer, run it inside `gpu.py run --service acemusic` after `acemusic service start`).

Variants file (template in templates/music.example.json):
  {"name": "trailer-music", "duration": 0,
   "variants": [{"seed": 101, "style": "Orchestral epic chorus, ...", "lyrics": "[Instrumental]"},
                {"seed": 102, "style": "...", "duration": 30},
                {"seed": 103, "style": "...", "cover": "audio/trailer/demo.wav"},
                {"retake": 1, "at": 12.5, "seed": 104}]}
  - "duration" 0 (or missing) lets ACE Music choose the length: that way it really closes the piece (a fixed
    duration cuts it mid-phrase). To shorten afterwards without losing the ending: music_trim.py.
  - "cover": redoes a demo (pasted pieces, another version) in a single performance: it sounds like one piece, not a splice.
  - "retake": redoes variant no. "retake" from second "at", keeping what came before.
  - "lyrics": text with section tags ([Verse], [Chorus]...) or "[Instrumental]".
Each variant leaves its .wav (48 kHz stereo) and a .json with what was requested. Exit code 1 if any fails.
Batches of about 10 variants: listening to them takes longer than generating them.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

ROOT = common.root()


def ace(args: list[str], **kw) -> subprocess.CompletedProcess:
    env = dict(__import__("os").environ, ACEMUSIC_HOST=common.ACEMUSIC_URL)
    return subprocess.run([common.ACEMUSIC, *args], env=env, **kw)


def id_from_seed(seed: int) -> str | None:
    """The ACE Music library id of the last song generated with that seed (to retake it)."""
    r = ace(["list", "--json", "--limit", "0"], capture_output=True, text=True)
    try:
        data = json.loads(r.stdout or "[]")
    except ValueError:
        return None
    rows = data if isinstance(data, list) else next((v for v in data.values() if isinstance(v, list)), [])

    def seeds(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k == "seed":
                    yield v
                else:
                    yield from seeds(v)
        elif isinstance(x, list):
            for v in x:
                yield from seeds(v)

    ids = [f.get("id") for f in rows if isinstance(f, dict) and seed in list(seeds(f))]
    return ids[-1] if ids else None


def main(args):
    if len(args) < 2:
        sys.exit(__doc__)
    plan, folder = Path(args[0]), Path(args[1])
    requested = {int(a) for a in args[2:]}
    data = json.loads(plan.read_text(encoding="utf-8"))
    name = data.get("name", plan.stem)
    folder.mkdir(parents=True, exist_ok=True)
    code = 0
    for i, v in enumerate(data["variants"], 1):
        if requested and i not in requested:
            continue
        output = folder / f"{name}-{i:02d}.wav"
        if output.exists():
            print(f"[music] {output.name}: already exists, skipping")
            continue
        if "retake" in v:
            source = data["variants"][int(v["retake"]) - 1]
            ident = id_from_seed(int(source["seed"]))
            if not ident:
                print(f"[music] {output.name}: cannot find variant {v['retake']} in ACE Music", file=sys.stderr)
                code = 1
                continue
            command = ["retake", ident, "--at", str(v["at"]), "--seed", str(v["seed"]), "-q", "-o", str(output)]
        else:
            lyrics = folder / f"{name}-{i:02d}.lyrics.txt"
            lyrics.write_text(v.get("lyrics", "[Instrumental]") + "\n", encoding="utf-8")
            command = ["run", v["style"], "--lyrics-file", str(lyrics), "--seed", str(v["seed"]), "-q", "-o", str(output)]
            duration = v.get("duration", data.get("duration")) or 0
            if duration:
                command += ["--duration", str(duration)]
            if v.get("cover"):
                command += ["--cover", str((ROOT / v["cover"]) if not Path(v["cover"]).is_absolute() else v["cover"])]
        print(f"[music] {output.name}: generating", flush=True)
        r = ace(command)
        if r.returncode or not output.exists():
            print(f"[music] {output.name}: FAILED (code {r.returncode})", file=sys.stderr)
            code = 1
            continue
        output.with_suffix(".json").write_text(json.dumps(v, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"[music] {output.name}: done")
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
