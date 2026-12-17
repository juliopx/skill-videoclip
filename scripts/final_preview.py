#!/usr/bin/env python3
"""2K preview, with music, of the finished final shots that have not been shown yet: final_preview.py [--wait]

Reads shots/final/run.log ("<id> ok" lines), subtracts the ones already shown (shots/final/previews/shown.json)
and edits the new ones with final_edit.py (--crf 18, so they fit in a chat upload: check the size limit): one file
per stretch followed in the timeline, shots/final/previews/final-<first>[-<last>].mp4. Prints "stretch <file> <start>
<end>" for each one. --wait edits nothing: it waits (polling the log) until some new shot exists and exits.
"""
import json
import subprocess
import sys
import time
from pathlib import Path

import cuts

ROOT = cuts.ROOT
PREVIEWS = ROOT / "shots" / "final" / "previews"
SHOWN = PREVIEWS / "shown.json"


def finished():
    """Shots whose CURRENT final clip exists (the one of today's recipe in plan/final-jobs.json): if a shot changes its
    chosen clip it stops counting as finished until it is regenerated, even if the log keeps its old "ok"."""
    final = ROOT / "shots" / "final"
    # the list is recomputed here: otherwise a shot whose chosen clip just changed still looks finished with its old recipe
    subprocess.run([sys.executable, str(Path(__file__).with_name("final_jobs.py"))], capture_output=True)
    jobs = json.loads((ROOT / "plan" / "final-jobs.json").read_text())
    return [t["_shot"] for t in jobs if (final / f"{t['name']}__{t['seed']}.mp4").exists()]


def shown():
    return json.loads(SHOWN.read_text()) if SHOWN.exists() else []


def main(args):
    if "--wait" in args:
        # finished() recomputes the recipes (about 5 s of CPU): only called when the log changes, not every minute
        log = ROOT / "shots" / "final" / "run.log"
        mark = None
        while True:
            now = log.stat().st_mtime if log.exists() else 0
            if now != mark:
                mark = now
                if set(finished()) - set(shown()):
                    break
            time.sleep(30)
        print("new:", " ".join(sorted(set(finished()) - set(shown()))))
        return
    shots = sorted(cuts.read_shots(ROOT), key=lambda p: float(p["start"]))
    order = [str(p["id"]) for p in shots]
    by_id = {str(p["id"]): p for p in shots}
    done, already = set(finished()), shown()
    new = [i for i, pid in enumerate(order) if pid in done and pid not in already]
    stretches = []
    for i in new:
        (stretches[-1].append(i) if stretches and stretches[-1][-1] == i - 1 else stretches.append([i]))
    PREVIEWS.mkdir(parents=True, exist_ok=True)
    for stretch in stretches:
        a, b = order[stretch[0]], order[stretch[-1]]
        out = PREVIEWS / (f"final-{a}.mp4" if a == b else f"final-{a}-{b}.mp4")
        n = 2
        while out.exists():  # a redone shot is shown again: the previous preview is kept
            out = out.with_name(f"{out.stem.split('-v')[0]}-v{n}.mp4"); n += 1
        subprocess.run([sys.executable, str(Path(__file__).with_name("final_edit.py")), str(out), "--crf", "18", "--only", f"{a},{b}"],
                       check=True, stdout=subprocess.DEVNULL)
        already += [order[i] for i in stretch]
        SHOWN.write_text(json.dumps(already))
        print("stretch", out, by_id[a]["start"], by_id[b]["end"], f"{out.stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__":
    main(sys.argv[1:])
