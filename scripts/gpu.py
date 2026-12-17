#!/usr/bin/env python3
"""One GPU job at a time: local lock, wait for the service to answer, run, and (optionally) free the VRAM.

  gpu.py run [--service comfy|acemusic|none] [--wait 600] [--free] [--for "text"] -- <command ...>
  gpu.py status

Replaces any reservation system: on a PC with a single GPU it is enough that two heavy jobs do not overlap.
  - The lock is a file (default ~/.videoclip/gpu.lock; "gpu_lock" in config.json or VIDEOCLIP_GPU_LOCK).
    If another job holds it, this one waits its turn. Who holds it is written inside, for `gpu.py status`.
  - --service comfy waits until ComfyUI answers on /system_stats; acemusic, until ACE Music says "ready" on /api/info.
  - --free, when done, asks ComfyUI to unload its models (POST /free): useful if ACE Music or another program that
    needs the VRAM runs next. ACE Music frees its own with `acemusic service stop`.
It does not start or stop ComfyUI: the user does that (or their own script). Exit code: the command's; 3 if the
service does not answer in time.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

LOCK = Path(str(common.setting("VIDEOCLIP_GPU_LOCK", "gpu_lock", "~/.videoclip/gpu.lock"))).expanduser()


def responds(service: str) -> bool:
    try:
        if service == "comfy":
            with urllib.request.urlopen(common.COMFY_URL + "/system_stats", timeout=5) as r:
                return r.status == 200
        if service == "acemusic":
            with urllib.request.urlopen(common.ACEMUSIC_URL + "/api/info", timeout=5) as r:
                return json.loads(r.read() or b"{}").get("readiness") == "ready"
    except (OSError, ValueError):
        return False
    return True


def free_comfy() -> None:
    data = json.dumps({"unload_models": True, "free_memory": True}).encode()
    req = urllib.request.Request(common.COMFY_URL + "/free", data=data, headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=30).read()
        print("[gpu] ComfyUI: models unloaded", file=sys.stderr)
    except OSError as e:
        print(f"[gpu] warning: could not free ComfyUI ({e})", file=sys.stderr)


def run(args: list[str]) -> int:
    if "--" not in args:
        print(__doc__, file=sys.stderr)
        return 2
    cut = args.index("--")
    opts, cmd = args[:cut], args[cut + 1:]
    service = opts[opts.index("--service") + 1] if "--service" in opts else "comfy"
    wait = float(opts[opts.index("--wait") + 1]) if "--wait" in opts else 600
    purpose = opts[opts.index("--for") + 1] if "--for" in opts else " ".join(cmd)[:80]
    if not cmd:
        print("missing command after --", file=sys.stderr)
        return 2
    t0 = time.time()
    try:
        with common.lock(LOCK, block=False) as f:
            return _inside(f, service, wait, purpose, cmd, "--free" in opts, t0)
    except BlockingIOError:
        print(f"[gpu] the GPU is busy ({_holder()}); waiting for my turn...", file=sys.stderr)
    with common.lock(LOCK) as f:
        return _inside(f, service, wait, purpose, cmd, "--free" in opts, t0)


def _inside(f, service, wait, purpose, cmd, free, t0) -> int:
    f.seek(0)
    f.truncate()
    f.write(json.dumps({"pid": os.getpid(), "for": purpose, "since": datetime.now().isoformat(timespec="seconds")}))
    f.flush()
    if service != "none":
        while not responds(service):
            if time.time() - t0 > wait:
                print(f"[gpu] {service} does not answer after {wait:.0f} s: is it running? (see references/01-setup.md)",
                      file=sys.stderr)
                return 3
            time.sleep(3)
        print(f"[gpu] {service} ready after {time.time() - t0:.0f} s", file=sys.stderr)
    try:
        code = subprocess.run(cmd).returncode
    except KeyboardInterrupt:
        code = 130
    if free and service == "comfy":
        free_comfy()
    print(f"[gpu] command finished with code {code} in {(time.time() - t0) / 60:.1f} min", file=sys.stderr)
    return code


def _holder() -> str:
    try:
        d = json.loads(LOCK.read_text() or "{}")
        return f"{d.get('for', '?')}, since {d.get('since', '?')}"
    except (OSError, ValueError):
        return "another job"


def status() -> int:
    try:
        with common.lock(LOCK, block=False):
            print("free")
    except BlockingIOError:
        print("busy: " + _holder())
    for s in ("comfy", "acemusic"):
        print(f"{s}: {'responds' if responds(s) else 'does not respond'}")
    return 0


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["run"]:
        sys.exit(run(a[1:]))
    if a[:1] == ["status"]:
        sys.exit(status())
    print(__doc__, file=sys.stderr)
    sys.exit(2)
