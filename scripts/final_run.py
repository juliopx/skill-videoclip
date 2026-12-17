#!/usr/bin/env python3
"""Generates the final version (fast + 2K) shot by shot: final_run.py

Each shot goes in its own GPU turn (gpu.py run), so a correction asked for in the meantime queues right behind the
shot in progress. Before each shot it recomputes plan/final-jobs.json (final_jobs.py), so if a shot changes its
chosen clip only that one is redone. It can be stopped and launched again: what is done is skipped.

  shots/final/<id>-<hash>__<seed>.mp4   each final clip (those of earlier recipes are not deleted)
  shots/final/<id>.mp4                  link to the shot's current final clip
  shots/final/run.log                   one line per shot
  shots/final/PAUSE                     if it exists, stops before the next shot
  shots/final/DEFERRED.txt              shots left for the end (one per line)
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

ROOT = common.root()
HERE = Path(__file__).resolve().parent
FINAL = ROOT / "shots" / "final"
JOBS = ROOT / "plan" / "final-jobs.json"
LOOSE = ROOT / "plan" / "final"
STATUS = ROOT / "viewer" / "status.json"
MAX_FAILURES = 2


def log(text):
    line = f"{time.strftime('%Y-%m-%d %H:%M')} {text}"
    with (FINAL / "run.log").open("a", encoding="utf-8") as f:
        f.write(line + "\n")
    print(line, flush=True)


def output(t):
    return FINAL / f"{t['name']}__{t['seed']}.mp4"


def link(t):
    target = FINAL / f"{t['_shot']}.mp4"
    if target.exists() and target.samefile(output(t)):
        return  # already points there (renaming over the same file does nothing and would leave the temporary)
    tmp = FINAL / f".{t['_shot']}.tmp-link"
    tmp.unlink(missing_ok=True)
    os.link(output(t), tmp)
    os.replace(tmp, target)


def phase(done, total, note=""):
    """Leaves the progress in the viewer's status (phase "final"), without touching the rest."""
    try:
        e = json.loads(STATUS.read_text(encoding="utf-8"))
        phases = e.setdefault("phases", [])
        f = next((x for x in phases if x.get("id") == "final"), None)
        if f is None:
            f = {"id": "final", "name": "Final 2K version"}
            phases.append(f)
        f["status"] = "done" if done == total else "in_progress"
        f["note"] = f"{done} of {total} shots regenerated in fast + 2K." + (" " + note if note else "")
        tmp = STATUS.with_suffix(".json.tmp-final")
        tmp.write_text(json.dumps(e, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, STATUS)
    except (OSError, ValueError) as err:
        log(f"warning: could not update the viewer status ({err})")


def deferred():
    """Shots left for the end (one per line in shots/final/DEFERRED.txt; # = comment).

    It saves spending half an hour of 2K on a shot whose clip is going to be redone: remove it from the list and it
    goes back to its place."""
    try:
        lines = (FINAL / "DEFERRED.txt").read_text().splitlines()
    except OSError:
        return set()
    return {l.split("#")[0].strip() for l in lines} - {""}


def main():
    FINAL.mkdir(parents=True, exist_ok=True)
    LOOSE.mkdir(parents=True, exist_ok=True)
    failures = {}
    while True:
        if (FINAL / "PAUSE").exists():
            log("PAUSE: stopping before the next shot")
            return
        r = subprocess.run([sys.executable, str(HERE / "final_jobs.py")], capture_output=True, text=True)
        if r.returncode:
            log("warning: final_jobs.py reports errors, carrying on with the previous list: "
                + r.stdout.strip().splitlines()[-1][:300])
        jobs = json.loads(JOBS.read_text(encoding="utf-8"))
        for t in jobs:
            if output(t).exists():
                link(t)
        done = sum(output(t).exists() for t in jobs)
        pending = [t for t in jobs if not output(t).exists() and failures.get(t["name"], 0) < MAX_FAILURES]
        pending.sort(key=lambda t: t["_shot"] in deferred())  # deferred ones go last (stable order)
        if not pending:
            failed = [t["_shot"] for t in jobs if not output(t).exists()]
            phase(done, len(jobs), ("Failed: " + ", ".join(failed) + ".") if failed else "")
            log(f"END: {done} of {len(jobs)} done" + (f"; failed: {failed}" if failed else ""))
            return
        t = pending[0]
        phase(done, len(jobs), f"In progress: {t['_shot']}.")
        loose = LOOSE / f"{t['name']}.json"
        loose.write_text(json.dumps([t], ensure_ascii=False, indent=1), encoding="utf-8")
        start = time.time()
        r = subprocess.run([sys.executable, str(HERE / "gpu.py"), "run", "--service", "comfy", "--for",
                            f"final 2K version: {t['_shot']}",
                            "--", sys.executable, str(HERE / "h3.py"), "videos", str(loose), str(FINAL)],
                           capture_output=True, text=True)
        minutes = (time.time() - start) / 60
        if output(t).exists():
            link(t)
            log(f"{t['_shot']} ok in {minutes:.0f} min ({output(t).name})")
        else:
            failures[t["name"]] = failures.get(t["name"], 0) + 1
            tail = (r.stdout + r.stderr).strip().splitlines()[-6:]
            log(f"{t['_shot']} FAILURE {failures[t['name']]} after {minutes:.0f} min (code {r.returncode}): "
                + " | ".join(tail)[:900])
            time.sleep(60)


if __name__ == "__main__":
    main()
