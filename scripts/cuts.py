#!/usr/bin/env python3
"""Per-shot cuts for the viewer's animatic: cuts.py [ids...] [--force] [--all]

For each shot in plan/shots.json whose source is a video (the chosen shots/clips/<id>.mp4, or the most recent
candidate <id>__*.mp4) it makes edit/cuts/<id>.mp4: video only, 24 fps, exactly round(end*24) - round(start*24)
frames, with the same per-shot filter as final_edit.py (in-point, speed and reverse from plan/edit.json, crop to the
edit's aspect; "lift" moves the crop window vertically, fixed or panning: see lift()). The cuts of all the shots add
up to exactly the song's timeline. Next to each cut, <id>.json stores the "recipe" it was made with; a cut is stale
if today's recipe differs from the stored one.
The cuts cover the whole song with no gaps: a shot with only a frame gives n frames of that image, one with nothing
gives black, and the gaps in the timeline are filled with black (_gap-<frame>).
All are encoded with the same parameters so they can be joined without re-encoding: edit/cuts/all.mp4 is the join
(concat demuxer, -c copy) of all the cuts in order, with all.json as its recipe.
Without ids it handles every shot; prints one line per shot. --force renders again; --all also builds the continuous
file (only if all the cuts are up to date).

Public API (used by the other scripts and by viewer_server.py): ROOT, FPS, W, H, BAND_H, ASPECT, FORMAT, ENCODING,
FFMPEG, SONG_DURATION, read_json, read_shots, read_edit, timeline, recipe, up_to_date, stale, cut_path, recipe_path,
cuts_dir, all_path, all_up_to_date, build_all, render, ffmpeg_command, cut_filter, crop_window, zoom_filter,
zoom_window, lift, decide, frame_count, clip_source, still_source.
"""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

ROOT = common.root()
FFMPEG = common.FFMPEG
_VIDEO = common.project(ROOT)["video"]
FPS = int(_VIDEO["fps"])
W, H = (int(v) for v in _VIDEO["fast"])               # fast clips (1344x768)
ASPECT = float(_VIDEO["aspect"])                       # 2.39 widescreen; 1.7778 = 16:9 (no bars)
BAND_H = min(H, round(W / ASPECT / 2) * 2)             # height of the edit's window in the fast clip (562 at 2.39:1)
GOP = 12
FILTER_VERSION = 2  # bump it if the filter or the encoding changes: invalidates every cut
CLIP_EXT = ".mp4"
STILL_EXT = ".png"
SONG_DURATION = common.song_duration(ROOT)  # the server passes its own; this one is only for the command line
TIMESCALE = 12288      # same timescale in every cut, so the join does not drift
ALL_NAME = "all"


def cuts_dir(root: Path) -> Path:
    return root / "edit" / "cuts"


read_json = common.read_json  # (path, default=None)


def read_shots(root: Path) -> list[dict]:
    """The shots of plan/shots.json, read again every time."""
    data = read_json(root / "plan" / "shots.json")
    if isinstance(data, dict):
        data = data.get("shots")
    return [p for p in data if isinstance(p, dict) and p.get("id")] if isinstance(data, list) else []


def read_edit(root: Path) -> dict:
    data = read_json(root / "plan" / "edit.json")
    return data if isinstance(data, dict) else {}


def clip_source(root: Path, pid: str) -> Path | None:
    """The chosen clip, or the most recent candidate; None if the shot has no video."""
    clips = root / "shots" / "clips"
    chosen = clips / f"{pid}{CLIP_EXT}"
    if chosen.is_file():
        return chosen
    candidates = []
    for path in clips.glob(f"{pid}__*{CLIP_EXT}"):
        try:
            candidates.append((path.stat().st_mtime, path))
        except OSError:
            continue
    return max(candidates)[1] if candidates else None


def frame_count(shot: dict) -> int:
    """Frames of the cut, with the same boundary rule as the final edit and t0 = 0."""
    return round(float(shot["end"]) * FPS) - round(float(shot["start"]) * FPS)


def decide(entry) -> tuple[float, float, float | None]:
    """(in, speed, reverse) of an edit.json entry: a number or a dict."""
    if isinstance(entry, dict):
        reverse = entry.get("reverse")
        return (float(entry.get("in", 0)), float(entry.get("speed", 1)),
                float(reverse) if reverse else None)
    return float(entry or 0), 1.0, None


def lift(entry):
    """How much the 2.39:1 crop window moves up from the centre, in pixels of the 768-high clip; negative moves down.

    "lift" key of the edit.json entry; limited to what the clip leaves (+-103 px at 2.39:1). Three forms:
      - a number: fixed window (returns an integer);
      - [a, b]: vertical pan from a (first frame of the cut) to b (last);
      - [[p, v], ...]: pan by keys, p from 0 to 1 along the cut, v the lift at that point.
    Pans return [[p, v], ...] with p increasing, starting at 0 and ending at 1; smoothed between keys."""
    if not isinstance(entry, dict):
        return 0
    margin = (H - BAND_H) // 2
    limit = lambda v: max(-margin, min(margin, int(round(float(v)))))
    up = entry.get("lift") or 0
    if not isinstance(up, list):
        return limit(up)
    if len(up) == 2 and not isinstance(up[0], list):
        up = [[0, up[0]], [1, up[1]]]
    keys = sorted([max(0.0, min(1.0, float(p))), limit(v)] for p, v in up)
    if not keys:
        return 0
    if keys[0][0] > 0:
        keys.insert(0, [0.0, keys[0][1]])
    if keys[-1][0] < 1:
        keys.append([1.0, keys[-1][1]])
    if all(v == keys[0][1] for _, v in keys):
        return keys[0][1]
    return keys


def lift_expression(up: list, n: int) -> str:
    """The lift of a pan as an ffmpeg expression over the cut's frame number "n" (smoothed between keys)."""
    keys = [(round(p * (n - 1)), v) for p, v in up]
    expr = str(keys[-1][1])
    for (fa, va), (fb, vb) in reversed(list(zip(keys, keys[1:]))):
        if fb <= fa:
            continue
        u = f"((n-{fa})/{fb - fa})"
        expr = f"if(lt(n,{fb}),{va}+({vb - va})*{u}*{u}*(3-2*{u}),{expr})"
    return expr


def crop_window(up, n: int, width: int, clip_h: int, height: int) -> str:
    """The crop filter of the edit's window (2.39:1) on a clip "clip_h" high (768 in the viewer, 1440 in the final).

    "up" is what lift() returns. With a pan, the crop is done in 4:4:4 and with exact=1 so the window moves one
    pixel at a time and not two."""
    k = clip_h / H
    limit = clip_h - height
    if not isinstance(up, list):
        y = min(max(round(((H - BAND_H) // 2 - (up or 0)) * k), 0), limit)
        return f"crop={width}:{height}:0:{y}"
    y = f"clip(({(H - BAND_H) // 2}-({lift_expression(up, n)}))*{k:.6f},0,{limit})"
    return f"format=yuv444p,crop={width}:{height}:0:'{y}':exact=1"


def zoom_window(entry):
    """"zoom" key of edit.json: a push-in (or pull-out) of the 2.39:1 window. Two forms:

      {"from": [cx, cy, z], "to": [cx, cy, z]}                from start to end of the cut, smoothed
      {"keys": [[f, cx, cy, z, curve], ...], "hit": [f, px]}  by keys, f = frame of the cut

    cx, cy: centre of the window as a fraction of the width and height of the whole clip; z: magnification (1 = the
    usual window, full width). "curve" says how that key is reached from the previous one: "lin", "smooth"
    (default), "out" (starts fast and brakes: a shove) or "in" (starts slow). "hit": a vertical jolt of px pixels
    (over 768 high) that dies out in a few frames, from frame f. Everything is limited to what the clip leaves.
    With "zoom", "lift" is not used. Returns None if there is none."""
    if not isinstance(entry, dict) or not entry.get("zoom"):
        return None
    z = entry["zoom"]
    hit = z.get("hit")
    margin = (abs(float(hit[1])) + 2) / H if hit else 0.0

    def clean(v):
        cx, cy, k = (float(x) for x in v)
        k = max(1.0, min(4.0, k))
        mx, my = 0.5 / k, BAND_H / H / (2 * k) + margin
        if my > 0.5:
            my = 0.5
        return [round(max(mx, min(1 - mx, cx)), 5), round(max(my, min(1 - my, cy)), 5), round(k, 5)]

    if "keys" not in z:
        return {"from": clean(z["from"]), "to": clean(z["to"])}
    keys = sorted([int(c[0])] + clean(c[1:4]) + [c[4] if len(c) > 4 else "smooth"] for c in z["keys"])
    if any(c[4] not in CURVES for c in keys):
        raise ValueError("unknown curve")
    out = {"keys": keys}
    if hit:
        out["hit"] = [int(hit[0]), float(hit[1])]
    return out


CURVES = {"lin": "{u}", "smooth": "({u}*{u}*(3-2*{u}))", "out": "(1-(1-{u})*(1-{u})*(1-{u}))", "in": "({u}*{u}*{u})"}


def zoom_filter(zoom: dict, n: int, w: int, h: int, height: int) -> str:
    """From the clip (any size) to the 2.39:1 window of w x height with the push-in of zoom_window().

    The clip is enlarged to double (so the movement does not go in pixel jumps) and padded above and below,
    because zoompan moves a view with the aspect of its input and the strip can reach the edge of the clip.
    In zoompan, "on" is the output frame, from 0."""
    s = 2
    sw, sh = w * s, h * s
    p = ((h - height) // 2 + 3) // 2 * 2
    if "keys" in zoom:
        keys = [list(c) for c in zoom["keys"]]
    else:
        keys = [[0] + list(zoom["from"]) + ["smooth"], [max(n - 1, 1)] + list(zoom["to"]) + ["smooth"]]

    def val(i):
        expr = f"{keys[-1][i]:.5f}"
        for a, b in reversed(list(zip(keys, keys[1:]))):
            if b[0] <= a[0]:
                continue
            u = f"((on-{a[0]})/{b[0] - a[0]})"
            expr = f"if(lt(on,{b[0]}),{a[i]:.5f}+({b[i] - a[i]:.5f})*{CURVES[b[4]].format(u=u)},{expr})"
        return f"if(lt(on,{keys[0][0]}),{keys[0][i]:.5f},{expr})"

    y = val(2)
    if zoom.get("hit"):
        fh, px = zoom["hit"]
        y = f"({y}+if(gte(on,{fh}),{px / H:.5f}*exp(-(on-{fh})/2.2)*cos(PI*(on-{fh})/1.6),0))"
    return (f"scale={sw}:{sh}:flags=lanczos,pad={sw}:{sh + 2 * p * s}:0:{p * s}:black,"
            f"zoompan=z='{val(3)}':x='({val(1)})*iw-iw/zoom/2':y='{p * s}+({y})*{sh}-ih/zoom/2'"
            f":d=1:s={w}x{h + 2 * p}:fps={FPS},crop={w}:{height}:0:{(h + 2 * p - height) // 2}")


def still_source(root: Path, pid: str) -> Path | None:
    """The chosen frame (storyboard/<id>.png) or the most recent candidate."""
    folder = root / "shots" / "storyboard"
    chosen = folder / f"{pid}{STILL_EXT}"
    if chosen.is_file():
        return chosen
    candidates = []
    for path in folder.glob(f"{pid}__*{STILL_EXT}"):
        try:
            candidates.append((path.stat().st_mtime, path))
        except OSError:
            continue
    return max(candidates)[1] if candidates else None


def _with_source(root: Path, kind: str, source: Path, n: int) -> dict | None:
    try:
        st = source.stat()
    except OSError:
        return None
    return {"version": FILTER_VERSION, "type": kind, "source": source.relative_to(root).as_posix(),
            "mtime_ns": st.st_mtime_ns, "bytes": st.st_size, "n": n}


def recipe(root: Path, shot: dict, edit: dict) -> dict | None:
    """What determines the content of a shot's cut: clip, still frame or black."""
    try:
        n = frame_count(shot)
    except (KeyError, TypeError, ValueError):
        return None
    if n <= 0:
        return None
    pid = str(shot["id"])
    source = clip_source(root, pid)
    if source is not None:
        r = _with_source(root, "clip", source, n)
        try:
            start, speed, reverse = decide(edit.get(pid, 0))
        except (TypeError, ValueError):
            return None
        if r is not None:
            r.update({"in": start, "speed": speed, "reverse": reverse})
            try:
                up = lift(edit.get(pid, 0))
            except (TypeError, ValueError):
                return None
            if up:  # only if there is one: the other cuts' recipes do not change
                r["lift"] = up
            try:
                zoom = zoom_window(edit.get(pid, 0))
            except (KeyError, TypeError, ValueError):
                return None
            if zoom:
                r["zoom"] = zoom
        return r
    still = still_source(root, pid)
    if still is not None:
        return _with_source(root, "still", still, n)
    return {"version": FILTER_VERSION, "type": "black", "n": n}


def gap_recipe(n: int) -> dict:
    return {"version": FILTER_VERSION, "type": "black", "n": n}


def timeline(root: Path, duration: float = SONG_DURATION) -> list[tuple[str, dict]]:
    """[(id, recipe)] in order, with no gaps: the shots and, between them, black fills _gap-<frame>.

    Frame boundary round(t*24), the same as the cuts, so everything adds up to round(duration*24)."""
    edit = read_edit(root)
    shots = sorted(read_shots(root), key=lambda p: float(p.get("start") or 0))
    out, cursor = [], 0
    for shot in shots:
        try:
            start, end = round(float(shot["start"]) * FPS), round(float(shot["end"]) * FPS)
        except (KeyError, TypeError, ValueError):
            continue
        if start > cursor:
            out.append((f"_gap-{cursor}", gap_recipe(start - cursor)))
        r = recipe(root, shot, edit)
        if r is not None:
            out.append((str(shot["id"]), r))
        cursor = max(cursor, end)
    total = round(duration * FPS)
    if total > cursor:
        out.append((f"_gap-{cursor}", gap_recipe(total - cursor)))
    return out


def cut_path(root: Path, pid: str) -> Path:
    return cuts_dir(root) / f"{pid}.mp4"


def recipe_path(root: Path, pid: str) -> Path:
    return cuts_dir(root) / f"{pid}.json"


def up_to_date(root: Path, pid: str, current: dict | None) -> bool:
    """The cut exists and was made with exactly today's recipe."""
    return (current is not None and cut_path(root, pid).is_file()
            and read_json(recipe_path(root, pid)) == current)


def stale(root: Path, ids: list[str] | None = None,
          duration: float = SONG_DURATION) -> list[tuple[str, dict]]:
    """[(id, recipe)] of the cuts (shots and gaps) that are missing or stale."""
    return [(pid, r) for pid, r in timeline(root, duration)
            if (not ids or pid in ids) and not up_to_date(root, pid, r)]


def fingerprint(r: dict) -> str:
    """Short hash of a recipe, for the continuous file's recipe."""
    return hashlib.sha1(json.dumps(r, sort_keys=True).encode()).hexdigest()[:16]


def all_recipe(root: Path, duration: float = SONG_DURATION) -> dict:
    return {"version": FILTER_VERSION,
            "cuts": [[pid, fingerprint(r)] for pid, r in timeline(root, duration)]}


def all_path(root: Path) -> Path:
    return cuts_dir(root) / f"{ALL_NAME}.mp4"


def all_up_to_date(root: Path, duration: float = SONG_DURATION) -> bool:
    """The continuous file exists, all the cuts are up to date and the list matches."""
    line = timeline(root, duration)
    if not line or not all_path(root).is_file():
        return False
    if not all(up_to_date(root, pid, r) for pid, r in line):
        return False
    expected = {"version": FILTER_VERSION, "cuts": [[pid, fingerprint(r)] for pid, r in line]}
    return read_json(recipe_path(root, ALL_NAME)) == expected


FORMAT = "setsar=1,format=yuv420p"


def cut_filter(r: dict) -> str:
    """The filter of a cut. Clip: the final edit's (with 2.39:1 bars); still: scaled and cropped at the centre."""
    n = r["n"]
    tail = (f"trim=end_frame={n},tpad=stop_mode=clone:stop_duration={n / FPS:.3f},"
            f"trim=end_frame={n},setpts=PTS-STARTPTS")
    if r.get("type") == "still":
        return (f"fps={FPS},scale={W}:{BAND_H}:force_original_aspect_ratio=increase:flags=lanczos,"
                f"crop={W}:{BAND_H},{FORMAT},{tail}")
    if r.get("type") == "black":
        return f"{FORMAT},{tail}"
    speed, reverse = r["speed"], r["reverse"]
    fast = f"setpts=PTS/{speed}," if speed != 1 else ""
    if reverse:
        fast = f"trim=duration={reverse:.3f},reverse,setpts=PTS-STARTPTS," + fast
    up = r.get("lift") or 0
    if r.get("zoom"):
        return f"{fast}fps={FPS},{zoom_filter(r['zoom'], n, W, H, BAND_H)},{FORMAT},{tail}"
    window = crop_window(up, n, W, H, BAND_H) if up else f"crop={W}:{BAND_H}"
    return f"{fast}fps={FPS},scale={W}:{H}:flags=lanczos,{window},{FORMAT},{tail}"


ENCODING = ["-an", "-r", str(FPS), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-g", str(GOP),
            "-bf", "0", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
            "-color_range", "tv", "-video_track_timescale", str(TIMESCALE),
            "-movflags", "+faststart", "-f", "mp4"]


def ffmpeg_command(root: Path, r: dict, target: Path, ffmpeg: str = FFMPEG) -> list[str]:
    base = common.nice([ffmpeg, "-hide_banner", "-loglevel", "error", "-y"])
    kind = r.get("type", "clip")
    if kind == "still":
        source = ["-loop", "1", "-framerate", str(FPS), "-i", str(root / r["source"])]
    elif kind == "black":
        source = ["-f", "lavfi", "-i", f"color=c=black:s={W}x{BAND_H}:r={FPS}"]
    else:
        source = ["-ss", f"{r['in']:.3f}", "-i", str(root / r["source"])]
    return base + source + ["-vf", cut_filter(r), "-frames:v", str(r["n"])] + ENCODING + [str(target)]


def _with_lock(root: Path, action) -> None:
    """One ffmpeg at a time, also between processes."""
    folder = cuts_dir(root)
    folder.mkdir(parents=True, exist_ok=True)
    with common.lock(folder / ".ffmpeg.lock"):
        action()


def _publish(root: Path, name: str, command, r: dict, timeout: int) -> None:
    """Runs command(target) into a temporary file and publishes it with its recipe, atomically."""
    folder = cuts_dir(root)
    temp = folder / f".{name}.{os.getpid()}.tmp.mp4"
    temp_recipe = folder / f".{name}.{os.getpid()}.tmp.json"

    def do():
        try:
            subprocess.run(command(temp), capture_output=True, timeout=timeout, check=True)
            temp_recipe.write_text(json.dumps(r, sort_keys=True), encoding="utf-8")
            os.replace(temp, folder / f"{name}.mp4")
            os.replace(temp_recipe, folder / f"{name}.json")
        except subprocess.CalledProcessError as e:
            raise RuntimeError((e.stderr or b"").decode(errors="replace").strip()[-400:] or "ffmpeg failed")
        finally:
            temp.unlink(missing_ok=True)
            temp_recipe.unlink(missing_ok=True)

    _with_lock(root, do)


def render(root: Path, pid: str, r: dict, ffmpeg: str = FFMPEG, timeout: int = 600) -> None:
    """Renders a cut and its recipe atomically."""
    _publish(root, pid, lambda target: ffmpeg_command(root, r, target, ffmpeg), r, timeout)


def build_all(root: Path, duration: float = SONG_DURATION, ffmpeg: str = FFMPEG,
              timeout: int = 600) -> bool:
    """Joins all the cuts (-c copy) into all.mp4. Only if all are up to date and it is missing or stale.

    Returns True if it built it."""
    line = timeline(root, duration)
    if not line or any(not up_to_date(root, pid, r) for pid, r in line) or all_up_to_date(root, duration):
        return False
    new_recipe = {"version": FILTER_VERSION, "cuts": [[pid, fingerprint(r)] for pid, r in line]}
    folder = cuts_dir(root)
    listing = folder / f".{ALL_NAME}.{os.getpid()}.tmp.txt"
    listing.write_text("".join(f"file '{Path(cut_path(root, pid).as_posix()).as_posix()}'\n" for pid, _ in line),
                       encoding="utf-8")
    try:
        _publish(root, ALL_NAME, lambda target: common.nice([
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0",
            "-i", str(listing), "-c", "copy", "-an", "-movflags", "+faststart", "-f", "mp4", str(target)]),
            new_recipe, timeout)
    finally:
        listing.unlink(missing_ok=True)
    return True


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    force = "--force" in argv
    ids = [a for a in argv if not a.startswith("--")]
    for pid, r in timeline(ROOT):
        if ids and pid not in ids:
            continue
        if not force and up_to_date(ROOT, pid, r):
            print(f"{pid}: up to date ({r['n']} frames, {r['type']})")
            continue
        try:
            render(ROOT, pid, r)
            print(f"{pid}: rendered ({r['n']} frames, {r['type']})")
        except (RuntimeError, OSError, subprocess.SubprocessError) as e:
            print(f"{pid}: ERROR {e}")
    if "--all" in argv:
        try:
            print("all.mp4: " + ("built" if build_all(ROOT) else "up to date or with pending cuts"))
        except (RuntimeError, OSError, subprocess.SubprocessError) as e:
            print(f"all.mp4: ERROR {e}")


if __name__ == "__main__":
    main()
