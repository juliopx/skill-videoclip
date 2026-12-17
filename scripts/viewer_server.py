#!/usr/bin/env python3
"""Music video progress viewer: a web page to review concepts, storyboard, clips and edit, and to leave notes.

  python3 scripts/viewer_server.py [--root <project>] [--port 8792] [--lan]

A single process, standard library only (plus ffmpeg/ffprobe for thumbnails and cuts):
  /              the page (templates/viewer/index.html, viewer.css, viewer.js of the skill)
  /f/<path>      project files, read only (whitelist, with Range; ?download=1 as an attachment)
  /m/<path>?w=N  JPEG thumbnail (an image or the first frame of an mp4), cached in <project>/viewer/cache
  /api/status    status computed on the fly by scanning the project + <project>/viewer/status.json
  edit/cuts/<id>.mp4  per-shot cuts for the animatic, made in the background (cuts.py)
  /api/notes     the user's notes for the agent (GET lists, POST adds,
                 POST /api/notes/<id>/delete removes one not yet handled); <project>/viewer/notes.json

Listens on 127.0.0.1; with --lan (or VIEWER_HOST=0.0.0.0) on every interface, to review from a phone on the home
network. It has no users or passwords: never open it to the internet.
Environment variables: VIEWER_ROOT (or VIDEOCLIP_ROOT), VIEWER_PORT, VIEWER_HOST. Song settings (duration, bar,
sections, markers, concept categories): plan/project.json.
"""
from __future__ import annotations

import contextlib
import gzip
import hashlib
import json
import mimetypes
import os
import re
import secrets
import subprocess
import sys
import threading
import time
from datetime import datetime
from email.utils import formatdate, parsedate_to_datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
if "--port" in sys.argv[1:] and __name__ == "__main__":
    _i = sys.argv.index("--port")
    os.environ["VIEWER_PORT"] = sys.argv[_i + 1]
    del sys.argv[_i:_i + 2]
if "--lan" in sys.argv[1:] and __name__ == "__main__":
    os.environ.setdefault("VIEWER_HOST", "0.0.0.0")
    sys.argv.remove("--lan")
import common  # noqa: E402
import cuts  # noqa: E402  (per-shot cuts of the animatic)

ROOT = Path(os.environ.get("VIEWER_ROOT") or common.root()).resolve()
VIEWER_DIR = common.SKILL / "templates" / "viewer"
PORT = int(os.environ.get("VIEWER_PORT") or common.machine_config().get("viewer_port") or 8792)
HOST = os.environ.get("VIEWER_HOST") or common.machine_config().get("viewer_host") or "127.0.0.1"
FFMPEG = common.FFMPEG
FFPROBE = common.FFPROBE

STATUS_CACHE_SECONDS = 4
SOURCE_SETTLE_SECONDS = 5  # a clip modified less than this ago is still being written
CUT_ATTEMPTS = 2  # the first one and one retry per recipe
THUMB_WIDTHS = (160, 320, 480, 640, 960, 1280, 1600, 1920)
SEND_CHUNK = 64 * 1024
IMAGE_EXT = {".png", ".jpg", ".jpeg"}
VIDEO_EXT = {".mp4", ".m4v", ".mov"}
STATIC_FILES = {"index.html", "viewer.css", "viewer.js"}


def listen_audio(root: Path) -> str:
    """Relative path of the audio the viewer plays ("listen" in plan/project.json, a light mp3)."""
    return str(common.project(root)["audio"]["listen"]).replace("\\", "/")


# Whitelist: top folder -> function that decides whether a relative (POSIX) path is served.
FOLDER_RULES = {
    "shots": lambda rel: True,
    "concepts": lambda rel: True,
    "edit": lambda rel: True,
    "plan": lambda rel: True,
    "audio": lambda rel: rel == listen_audio(CURRENT_ROOT[0]),
    "analysis": lambda rel: Path(rel).suffix.lower() in {".png", ".md", ".json"},
    "artwork": lambda rel: Path(rel).suffix.lower() in IMAGE_EXT,
    "deliveries": lambda rel: Path(rel).suffix.lower() in IMAGE_EXT | VIDEO_EXT | {".srt", ".vtt", ".txt", ".md"},
}
CURRENT_ROOT = [ROOT]   # the root being resolved against (the tests use several)

INVALID_RANGE = "invalid"

SONG_DURATION = common.song_duration(ROOT)


def song(root: Path) -> dict:
    """Duration, bar, sections and markers of the song (plan/project.json, read again every time)."""
    s = common.project(root)["song"]
    return {"duration": float(s.get("duration") or 0), "bar": s.get("bar"),
            "sections": s.get("sections") or [], "markers": s.get("markers") or []}


# Small words stay lowercase inside a derived title (only the first word is capitalised); proper names go in
# plan/titles.json ({"p07-captain-nora": "Captain Nora"}).
SMALL_WORDS = {
    "a", "an", "the", "of", "and", "or", "in", "on", "at", "to", "with", "without", "for", "from", "by",
}


def categories(root: Path) -> list[dict]:
    """[{prefix, id, name}] from plan/project.json, plus "boards" and "other" at the end."""
    found = [c for c in common.project(root)["concepts"]["categories"] if isinstance(c, dict) and c.get("id")]
    return found + [{"prefix": None, "id": "boards", "name": "Boards"}, {"prefix": None, "id": "other", "name": "Other"}]


# --------------------------------------------------------------------------- paths

def resolve_path(root: Path, rel: str) -> Path | None:
    """Absolute path of a servable file, or None if it is not allowed."""
    if not rel or "\x00" in rel or rel.startswith("/") or "\\" in rel:
        return None
    parts = rel.split("/")
    if any(p in ("", ".", "..") or p.startswith(".") for p in parts):
        return None
    CURRENT_ROOT[0] = root
    rule = FOLDER_RULES.get(parts[0])
    if rule is None or len(parts) < 2 or not rule(rel):
        return None
    base = (root / parts[0]).resolve()
    try:
        real = (root / rel).resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    if not real.is_relative_to(base) or not real.is_file():
        return None
    return real


def parse_range(header: str | None, size: int):
    """Parses a single-range Range header.

    Returns inclusive (start, end), None if it is ignored, or INVALID_RANGE."""
    if not header or not header.startswith("bytes=") or "," in header:
        return None
    m = re.fullmatch(r"bytes=(\d*)-(\d*)", header.strip())
    if not m or (m.group(1) == "" and m.group(2) == ""):
        return None
    if m.group(1) == "":
        suffix = int(m.group(2))
        if suffix == 0:
            return INVALID_RANGE
        return (max(0, size - suffix), size - 1)
    start = int(m.group(1))
    end = int(m.group(2)) if m.group(2) else size - 1
    if start >= size or end < start:
        return INVALID_RANGE
    return (start, min(end, size - 1))


# --------------------------------------------------------------------------- helpers

def read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def image_size(path: Path):
    """Width and height from the header only (PNG or JPEG); None if unknown."""
    try:
        with path.open("rb") as f:
            head = f.read(26)
            if head[:8] == b"\x89PNG\r\n\x1a\n" and head[12:16] == b"IHDR":
                return int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")
            if head[:2] != b"\xff\xd8":
                return None
            f.seek(2)
            while True:
                marker = f.read(2)
                if len(marker) < 2 or marker[0] != 0xFF:
                    return None
                if marker[1] in (0xD8, 0x01) or 0xD0 <= marker[1] <= 0xD7:
                    continue
                length = int.from_bytes(f.read(2), "big")
                if marker[1] in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    data = f.read(5)
                    return int.from_bytes(data[3:5], "big"), int.from_bytes(data[1:3], "big")
                f.seek(length - 2, 1)
    except OSError:
        return None


_ffmpeg_lock = threading.Lock()
_probe_cache: dict[tuple, dict] = {}


def probe_video(path: Path) -> dict:
    """Duration and size of a video with ffprobe, cached by path+mtime."""
    try:
        st = path.stat()
    except OSError:
        return {}
    key = (str(path), st.st_mtime_ns, st.st_size)
    if key in _probe_cache:
        return _probe_cache[key]
    info: dict = {}
    with _ffmpeg_lock:
        try:
            out = subprocess.run(
                [FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries",
                 "stream=width,height:format=duration", "-of", "json", str(path)],
                capture_output=True, timeout=20, check=False).stdout
            data = json.loads(out or b"{}")
            stream = (data.get("streams") or [{}])[0]
            info = {"w": stream.get("width"), "h": stream.get("height"),
                    "duration": round(float(data.get("format", {}).get("duration", 0) or 0), 3)}
        except (OSError, ValueError, subprocess.SubprocessError):
            info = {}
    _probe_cache[key] = info  # a half-written file changes mtime and is probed again
    return info


def describe_file(root: Path, path: Path, known_size=None) -> dict:
    st = path.stat()
    ext = path.suffix.lower()
    item = {
        "path": path.relative_to(root).as_posix(),
        "name": path.name,
        "mtime": int(st.st_mtime),
        "bytes": st.st_size,
        "type": "video" if ext in VIDEO_EXT else "image" if ext in IMAGE_EXT else "other",
    }
    if item["type"] == "image":
        dims = tuple(known_size) if known_size else image_size(path)
        if dims:
            item["w"], item["h"] = dims
    elif item["type"] == "video":
        item.update({k: v for k, v in probe_video(path).items() if v})
    return item


def list_files(folder: Path, extensions) -> list[Path]:
    try:
        return sorted(p for p in folder.iterdir()
                      if p.is_file() and not p.name.startswith(".")
                      and p.suffix.lower() in extensions)
    except OSError:
        return []


# --------------------------------------------------------------------------- concepts

def split_revision(name: str) -> tuple[str, int]:
    m = re.fullmatch(r"(.+)-r(\d+)", name)
    return (m.group(1), int(m.group(2))) if m else (name, 1)


def readable_title(name: str, titles: dict) -> str:
    base, _ = split_revision(name)
    for key in (name, base):
        if isinstance(titles.get(key), str):
            return titles[key]
    words = re.sub(r"^[a-z]?\d+-", "", base).split("-")  # drop the code: p07-, e01-, 01-
    out = []
    for i, word in enumerate(w for w in words if w):
        if i == 0:
            text = word[:1].upper() + word[1:]
        elif word.lower() in SMALL_WORDS:
            text = word.lower()
        else:
            text = word
        out.append(text)
    return " ".join(out) or name


def concept_category(base: str, root: Path | None = None) -> str:
    """The category from the name's prefix (p07-... -> the one with prefix "p"). A prefix can carry a number cap
    ("up_to": p01-p06 in one category and p07 onwards in another) by putting the capped one first in the list."""
    m = re.match(r"([a-z]+)(\d+)", base)
    if not m:
        return "other"
    letter, number = m.group(1), int(m.group(2))
    for c in categories(root or ROOT):
        if c.get("prefix") == letter and number <= int(c.get("up_to") or 10 ** 9):
            return c["id"]
    return "other"


def read_concepts(root: Path) -> dict:
    folder = root / "shots" / "concepts"
    titles = read_json(root / "plan" / "titles.json") or {}
    meta: dict[str, dict] = {}
    order: list[str] = []
    for json_path in sorted((root / "plan").glob("concepts*.json"), key=lambda r: (r.name != "concepts.json", r.name)):
        jobs = read_json(json_path)
        for job in jobs if isinstance(jobs, list) else []:
            if isinstance(job, dict) and job.get("name"):
                meta[job["name"]] = job
                order.append(split_revision(job["name"])[0])

    versions: dict[str, dict] = {}
    for path in list_files(folder, IMAGE_EXT):
        name, _, seed = path.stem.partition("__")
        job = meta.get(name, {})
        version = versions.setdefault(name, {
            "name": name,
            "revision": split_revision(name)[1],
            "prompt": job.get("prompt", ""),
            "files": [],
        })
        item = describe_file(root, path, job.get("size"))
        item["seed"] = seed
        version["files"].append(item)

    by_base: dict[str, dict] = {}
    for name, version in versions.items():
        base = split_revision(name)[0]
        group = by_base.setdefault(base, {
            "base": base,
            "title": readable_title(base, titles),
            "category": concept_category(base, root),
            "versions": [],
        })
        group["versions"].append(version)

    def sort_key(base):
        return (order.index(base) if base in order else len(order), base)

    groups: dict[str, list] = {c["id"]: [] for c in categories(root)}
    for base in sorted(by_base, key=sort_key):
        group = by_base[base]
        group["versions"].sort(key=lambda v: -v["revision"])
        groups[group["category"]].append(group)

    for path in list_files(root / "concepts", IMAGE_EXT):
        item = describe_file(root, path)
        item["seed"] = ""
        groups["boards"].append({
            "base": path.stem,
            "title": readable_title(path.stem.replace("_", "-"), titles),
            "category": "boards",
            "versions": [{"name": path.stem, "revision": 1, "prompt": "", "files": [item]}],
        })
    return groups


# --------------------------------------------------------------------------- experiments

def read_experiments(root: Path) -> list[dict]:
    """Groups of experiments: the top folder and every subfolder with images or videos."""
    folder = root / "shots" / "experiments"
    groups = []
    if not folder.is_dir():
        return groups
    for dirpath, dirnames, _ in os.walk(folder):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        current = Path(dirpath)
        files = list_files(current, IMAGE_EXT | VIDEO_EXT)
        if not files:
            continue
        items = [describe_file(root, f) for f in files]
        rel = current.relative_to(folder).as_posix()
        if rel == ".":
            items.sort(key=lambda i: (-i["mtime"], i["name"]))
        groups.append({
            "folder": "" if rel == "." else rel,
            "items": items,
            "mtime": max(i["mtime"] for i in items),
        })
    return groups


# --------------------------------------------------------------------------- storyboard

def shot_status(frame_candidates, chosen_frame, clip_candidates, chosen_clip) -> str:
    if chosen_clip:
        return "clip_chosen"
    if clip_candidates:
        return "clip_candidate"
    if chosen_frame:
        return "frame_chosen"
    if frame_candidates:
        return "frame_candidate"
    return "no_frame"


def _index_by_id(root: Path, folder: Path, extensions):
    """{id: {"chosen": item|None, "candidates": [items]}} from <id>.ext and <id>__<seed>.ext."""
    index: dict[str, dict] = {}
    for path in list_files(folder, extensions):
        ident, sep, seed = path.stem.partition("__")
        slot = index.setdefault(ident, {"chosen": None, "candidates": []})
        item = describe_file(root, path)
        if sep:
            item["seed"] = seed
            slot["candidates"].append(item)
        else:
            slot["chosen"] = item
    return index


def describe_cut(root: Path, path: Path) -> dict | None:
    """describe_file + a "version" unique per build (mtime_ns and size) to bust the browser cache."""
    try:
        item = describe_file(root, path)
        st = path.stat()
    except OSError:
        return None
    item["version"] = f"{st.st_mtime_ns}-{st.st_size}"
    return item


def read_continuous_edit(root: Path) -> dict | None:
    """edit/cuts/all.mp4 if it exists with today's format; `up_to_date` says whether it has the latest cuts.

    A stale one is still offered: the player keeps going with it, without falling back to shot-by-shot mode,
    until the worker finishes the new one (`version` changes and the player swaps it in).
    """
    path = cuts.all_path(root)
    recipe = read_json(cuts.recipe_path(root, cuts.ALL_NAME))
    if not path.is_file() or not isinstance(recipe, dict) or recipe.get("version") != cuts.FILTER_VERSION:
        return None
    info = describe_cut(root, path)
    if info is not None:
        info["up_to_date"] = cuts.all_up_to_date(root, song(root)["duration"])
    return info


def read_cut(root: Path, shot: dict, edit: dict) -> dict | None:
    """The shot's cut (edit/cuts/<id>.mp4) if it exists and was made with today's recipe."""
    ident = str(shot["id"])
    if not cuts.up_to_date(root, ident, cuts.recipe(root, shot, edit)):
        return None
    return describe_cut(root, cuts.cut_path(root, ident))


def read_storyboard(root: Path) -> dict:
    data = read_json(root / "plan" / "shots.json")
    if isinstance(data, dict):
        data = data.get("shots")
    planned = [p for p in data if isinstance(p, dict) and p.get("id")] if isinstance(data, list) else []
    frames = _index_by_id(root, root / "shots" / "storyboard", IMAGE_EXT)
    clips = _index_by_id(root, root / "shots" / "clips", VIDEO_EXT)
    empty = {"chosen": None, "candidates": []}
    edit = cuts.read_edit(root)
    shots = []
    for original in planned:
        shot = dict(original)
        ident = str(shot["id"])
        f, c = frames.get(ident, empty), clips.get(ident, empty)
        shot.update({
            "frames": f["candidates"], "chosen_frame": f["chosen"],
            "clips": c["candidates"], "chosen_clip": c["chosen"],
            "status": shot_status(f["candidates"], f["chosen"], c["candidates"], c["chosen"]),
            "cut": read_cut(root, shot, edit),
        })
        shots.append(shot)
    shots.sort(key=lambda p: float(p.get("start") or 0))
    return {"exists": bool(planned), "shots": shots}


# --------------------------------------------------------------------------- song

def read_song(root: Path) -> dict:
    data = read_json(root / "analysis" / "lyrics-aligned.json") or {}
    verses = []
    for v in data.get("verses", []) if isinstance(data, dict) else []:
        try:
            verses.append({
                "section": v.get("section"),
                "text": v.get("lyric_text") or v.get("heard_text") or "",
                "start": float(v["start"]),
                "end": float(v["end"]),
                "who": v.get("who") or "unsure",
                "words": [[w.get("word", ""), float(w["start"]), float(w["end"])]
                          for w in v.get("words", []) if "start" in w and "end" in w],
            })
        except (KeyError, TypeError, ValueError):
            continue
    rel = listen_audio(root)
    audio = root / rel
    song_data = song(root)
    return {
        "audio": rel if audio.is_file() else None,
        "expected_audio": rel,
        "audio_mtime": int(audio.stat().st_mtime) if audio.is_file() else 0,
        **song_data,
        "verses": sorted(verses, key=lambda v: v["start"]),
    }


# --------------------------------------------------------------------------- edit

def read_edits(root: Path) -> tuple[list, str]:
    folder = root / "edit"
    items = [describe_file(root, r) for r in list_files(folder, VIDEO_EXT)]
    items.sort(key=lambda i: -i["mtime"])
    try:
        notes = (folder / "notes.md").read_text(encoding="utf-8")
    except OSError:
        notes = ""
    return items, notes


def read_covers(root: Path) -> list:
    """The covers offered for download: artwork/downloads.json, [{"path": "artwork/x.jpg", "title": "..."}]."""
    entries = read_json(root / "artwork" / "downloads.json")
    items = []
    for entry in entries if isinstance(entries, list) else []:
        rel = str(entry.get("path", "")) if isinstance(entry, dict) else ""
        if not rel.startswith("artwork/") or resolve_path(root, rel) is None:
            continue
        item = describe_file(root, root / rel)
        item["title"] = str(entry.get("title") or Path(rel).stem)
        items.append(item)
    return items


# --------------------------------------------------------------------------- status

def _mtimes(obj):
    if isinstance(obj, dict):
        if "mtime" in obj and "path" in obj:
            yield obj["mtime"]
        for value in obj.values():
            yield from _mtimes(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from _mtimes(value)


def compute_status(root: Path) -> dict:
    status = read_json(root / "viewer" / "status.json")
    concepts = read_concepts(root)
    storyboard = read_storyboard(root)
    edits, notes = read_edits(root)
    experiments = read_experiments(root)
    shots = storyboard["shots"]
    counters = {
        "concepts": sum(len(g) for c, g in concepts.items() if c != "boards"),
        "concept_images": sum(len(v["files"]) for g in concepts.values() for c in g for v in c["versions"]),
        "experiments": sum(len(g["items"]) for g in experiments),
        "shots": len(shots),
        "with_frame": sum(1 for p in shots if p["frames"] or p["chosen_frame"]),
        "with_chosen_frame": sum(1 for p in shots if p["chosen_frame"]),
        "with_clip": sum(1 for p in shots if p["clips"] or p["chosen_clip"]),
        "with_chosen_clip": sum(1 for p in shots if p["chosen_clip"]),
        "edits": len(edits),
        "log": len((status or {}).get("log", []) if isinstance(status, dict) else []),
    }
    project = common.project(root)
    result = {
        "generated": int(time.time()),
        "project": {"title": project.get("title"), "aspect": project["video"]["aspect"],
                    "categories": [{"id": c["id"], "name": c.get("name", c["id"])} for c in categories(root)]},
        "status": status if isinstance(status, dict) else None,
        "song": read_song(root),
        "concepts": concepts,
        "experiments": experiments,
        "storyboard": storyboard,
        "edits": edits,
        "continuous_edit": read_continuous_edit(root),
        "edit_notes": notes,
        "covers": read_covers(root),
        "counters": counters,
    }
    result["last_file"] = max(_mtimes([concepts, experiments, storyboard, edits, result["covers"]]), default=0)
    return result


class CutsWorker:
    """A single background thread that renders the stale cuts, one at a time.

    It is woken with wake() when the status is recomputed; it never blocks the caller. ffmpeg runs
    under nice and with a file lock (cuts.render), so it never overlaps cuts.py either. It does not use
    _ffmpeg_lock: a render takes seconds, and the status requests, which probe videos under that lock,
    must not wait for it."""

    def __init__(self, root: Path):
        self.root = root
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._again = False
        self._attempts: dict[str, int] = {}  # id + recipe -> attempts made

    def wake(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                self._again = True
                return
            self._thread = threading.Thread(target=self._loop, name="cuts", daemon=True)
            self._thread.start()

    def _loop(self) -> None:
        while True:
            with self._lock:
                self._again = False
            try:
                self.run_pass()
            except Exception as e:  # the thread must not die with a broken pass
                sys.stderr.write(f"cuts: pass failed: {e}\n")
            with self._lock:
                if not self._again:
                    return

    def run_pass(self) -> int:
        """Renders the stale cuts that are ready; returns how many it rendered."""
        done = 0
        duration = song(self.root)["duration"]
        for ident, recipe in cuts.stale(self.root, None, duration):
            key = ident + json.dumps(recipe, sort_keys=True)
            if time.time() - recipe.get("mtime_ns", 0) / 1e9 < SOURCE_SETTLE_SECONDS:
                continue
            if self._attempts.get(key, 0) >= CUT_ATTEMPTS:
                continue
            self._attempts[key] = self._attempts.get(key, 0) + 1
            try:
                cuts.render(self.root, ident, recipe, FFMPEG)
                done += 1
            except (RuntimeError, OSError, subprocess.SubprocessError) as e:
                sys.stderr.write(f"cuts: {ident} failed ({self._attempts[key]}/{CUT_ATTEMPTS}): {e}\n")
        self._build_all()
        return done

    def _build_all(self) -> None:
        """Joins the cuts into all.mp4 once every one is up to date; same single retry per recipe."""
        duration = song(self.root)["duration"]
        key = "all" + json.dumps(cuts.all_recipe(self.root, duration), sort_keys=True)
        if cuts.all_up_to_date(self.root, duration) or self._attempts.get(key, 0) >= CUT_ATTEMPTS:
            return
        if any(not cuts.up_to_date(self.root, i, r) for i, r in cuts.timeline(self.root, duration)):
            return
        self._attempts[key] = self._attempts.get(key, 0) + 1
        try:
            cuts.build_all(self.root, duration, FFMPEG)
        except (RuntimeError, OSError, subprocess.SubprocessError) as e:
            sys.stderr.write(f"cuts: all.mp4 failed ({self._attempts[key]}/{CUT_ATTEMPTS}): {e}\n")


class StatusCache:
    def __init__(self, root: Path, worker: CutsWorker | None = None):
        self.root = root
        self.worker = worker
        self._lock = threading.Lock()
        self._moment = 0.0
        self._body = b""
        self._etag = ""

    def get(self) -> tuple[bytes, str]:
        with self._lock:
            if time.monotonic() - self._moment > STATUS_CACHE_SECONDS:
                data = compute_status(self.root)
                stamp = dict(data, generated=0)
                self._etag = '"' + hashlib.sha1(json.dumps(stamp, sort_keys=True).encode()).hexdigest()[:20] + '"'
                self._body = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
                self._moment = time.monotonic()
                if self.worker is not None:
                    self.worker.wake()
            return self._body, self._etag


# --------------------------------------------------------------------------- notes

VERDICTS = ("ok", "change")
MAX_NOTE_TEXT = 2000
MAX_NOTE_BODY = 8 * 1024
NOTE_FILE_PATTERN = r"[\w./ -]{1,200}"   # \w is Unicode: accented and non-Latin file names are allowed
RE_NOTE_FILE = re.compile(NOTE_FILE_PATTERN)
RE_NOTE_KEY = re.compile(rf"general|shot/[A-Za-z0-9][A-Za-z0-9_-]{{0,30}}|section/[a-z0-9_-]{{1,40}}|file/{NOTE_FILE_PATTERN}")
RE_DELETE_NOTE = re.compile(r"/api/notes/([0-9a-f]{6})/delete")

_notes_lock = threading.Lock()


class NoteError(Exception):
    """A validation or state failure with its matching HTTP code."""

    def __init__(self, code: HTTPStatus, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def notes_path(root: Path) -> Path:
    return root / "viewer" / "notes.json"


@contextlib.contextmanager
def notes_lock(root: Path):
    """One thread at a time in this process and one process at a time (the server and notes.py)."""
    with _notes_lock:
        with common.lock(root / "viewer" / ".notes.lock"):
            yield


def read_notes(root: Path) -> list[dict]:
    try:
        text = notes_path(root).read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    except OSError as e:
        raise NoteError(HTTPStatus.INTERNAL_SERVER_ERROR, f"Cannot read the notes: {e}")
    try:
        notes = json.loads(text)
    except ValueError:
        notes = None
    if not isinstance(notes, list):
        raise NoteError(HTTPStatus.INTERNAL_SERVER_ERROR, "viewer/notes.json is damaged; left untouched")
    return notes


def save_notes(root: Path, notes: list[dict]) -> None:
    """Atomic write: temporary file in the same folder and os.replace. Call it holding the lock."""
    target = notes_path(root)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(f".notes.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        with temp.open("w", encoding="utf-8") as f:
            f.write(json.dumps(notes, ensure_ascii=False, indent=2) + "\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, target)
    finally:
        temp.unlink(missing_ok=True)


def validate_note(body) -> dict:
    """Checks the JSON of a new note and returns its fields, cleaned."""
    bad = HTTPStatus.BAD_REQUEST
    if not isinstance(body, dict):
        raise NoteError(bad, "The body must be a JSON object")
    key = body.get("key")
    if not isinstance(key, str) or ".." in key or not RE_NOTE_KEY.fullmatch(key):
        raise NoteError(bad, "invalid key")
    file = body.get("file")
    if file is not None and (not isinstance(file, str) or ".." in file
                             or not RE_NOTE_FILE.fullmatch(file)):
        raise NoteError(bad, "invalid file")
    text = body.get("text")
    if text is None:
        text = ""
    if not isinstance(text, str):
        raise NoteError(bad, "text must be a string")
    text = text.strip()
    if len(text) > MAX_NOTE_TEXT:
        raise NoteError(bad, f"The text is longer than {MAX_NOTE_TEXT} characters")
    verdict = body.get("verdict")
    if verdict is not None and (not isinstance(verdict, str) or verdict not in VERDICTS):
        raise NoteError(bad, "invalid verdict")
    if not text and verdict is None:
        raise NoteError(bad, "The note is empty: write something or pick a verdict")
    return {"key": key, "file": file, "text": text, "verdict": verdict}


def create_note(root: Path, body) -> dict:
    fields = validate_note(body)
    with notes_lock(root):
        notes = read_notes(root)
        used = {n.get("id") for n in notes if isinstance(n, dict)}
        ident = secrets.token_hex(3)
        while ident in used:
            ident = secrets.token_hex(3)
        note = {"id": ident, **fields, "date": datetime.now().astimezone().isoformat(timespec="seconds"),
                "handled": False, "answer": None}
        notes.append(note)
        save_notes(root, notes)
    return note


def _find_note(notes: list[dict], ident: str) -> dict:
    for note in notes:
        if isinstance(note, dict) and note.get("id") == ident:
            return note
    raise NoteError(HTTPStatus.NOT_FOUND, f"There is no note {ident}")


def delete_note(root: Path, ident: str) -> None:
    """Only what nobody has handled yet can be deleted (undoing a note just written)."""
    with notes_lock(root):
        notes = read_notes(root)
        note = _find_note(notes, ident)
        if note.get("handled"):
            raise NoteError(HTTPStatus.CONFLICT, "The note is already handled and cannot be deleted")
        notes.remove(note)
        save_notes(root, notes)


def answer_note(root: Path, ident: str, answer: str) -> dict:
    answer = (answer or "").strip()
    if not answer:
        raise NoteError(HTTPStatus.BAD_REQUEST, "The answer is empty")
    with notes_lock(root):
        notes = read_notes(root)
        note = _find_note(notes, ident)
        note["answer"] = answer
        note["handled"] = True
        save_notes(root, notes)
    return note


def handle_notes(root: Path, idents: list[str]) -> list[dict]:
    """Marks several notes as handled without an answer; if one is missing none is touched."""
    with notes_lock(root):
        notes = read_notes(root)
        chosen = [_find_note(notes, i) for i in idents]
        for note in chosen:
            note["handled"] = True
        save_notes(root, notes)
    return chosen


# --------------------------------------------------------------------------- thumbnails

def normalized_width(value: str | None) -> int:
    try:
        wanted = int(value or 640)
    except ValueError:
        wanted = 640
    return next((w for w in THUMB_WIDTHS if w >= wanted), THUMB_WIDTHS[-1])


def light_source(path: Path, width: int) -> Path:
    """If a light copy exists in prev/, large enough and up to date, use it."""
    if path.parent.name != "concepts" or path.suffix.lower() != ".png":
        return path
    preview = path.parent / "prev" / (path.stem + ".jpg")
    try:
        if preview.stat().st_mtime >= path.stat().st_mtime:
            dims = image_size(preview)
            if dims and dims[0] >= width:
                return preview
    except OSError:
        pass
    return path


def thumbnail(root: Path, path: Path, width: int) -> Path | None:
    st = path.stat()
    key = hashlib.sha1(f"{path.relative_to(root)}|{st.st_mtime_ns}|{st.st_size}|{width}".encode()).hexdigest()
    cache = root / "viewer" / "cache"
    target = cache / f"{key}.jpg"
    if target.is_file():
        return target
    with _ffmpeg_lock:
        if target.is_file():
            return target
        cache.mkdir(parents=True, exist_ok=True)
        temp = target.with_suffix(f".{threading.get_ident()}.tmp.jpg")
        source = light_source(path, width)
        command = common.nice([FFMPEG, "-v", "error", "-y"])
        if path.suffix.lower() in VIDEO_EXT:
            command += ["-ss", "0.05"]
        command += ["-i", str(source), "-frames:v", "1",
                    "-vf", f"scale='min({width},iw)':-2:flags=lanczos", "-q:v", "4", str(temp)]
        try:
            subprocess.run(command, capture_output=True, timeout=60, check=True)
            os.replace(temp, target)
        except (OSError, subprocess.SubprocessError):
            temp.unlink(missing_ok=True)
            return None
    return target


# --------------------------------------------------------------------------- HTTP

CONTENT_TYPES = {
    ".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime", ".mp3": "audio/mpeg",
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".json": "application/json; charset=utf-8", ".md": "text/markdown; charset=utf-8",
    ".txt": "text/plain; charset=utf-8", ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
}
COMPRESSIBLE = {".json", ".md", ".txt", ".html", ".css", ".js"}


def content_type(path: Path) -> str:
    return CONTENT_TYPES.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        # A phone that closes the tab halfway through a video is not a server error.
        if isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            return
        super().handle_error(request, client_address)


class Handler(BaseHTTPRequestHandler):
    server_version = "VideoclipViewer/1.0"
    protocol_version = "HTTP/1.1"
    timeout = 60  # closes idle keep-alive connections so threads do not pile up
    status_cache: StatusCache
    root: Path
    _body_read = False

    def log_message(self, format, *args):  # short log, without media requests
        if self.path.startswith("/api/") or "error" in format.lower():
            return
        if not self.path.startswith(("/m/", "/f/")):
            sys.stderr.write("%s %s\n" % (self.address_string(), format % args))

    def do_HEAD(self):
        self._serve(head=True)

    def do_GET(self):
        self._serve(head=False)

    def _serve(self, head: bool):
        url = urlsplit(self.path)
        route = unquote(url.path)
        try:
            if route in ("/", "/index.html"):
                return self._static("index.html", head)
            if route.lstrip("/") in STATIC_FILES:
                return self._static(route.lstrip("/"), head)
            if route == "/api/status":
                return self._api(head)
            if route == "/api/notes":
                return self._notes(head)
            if route.startswith("/f/"):
                return self._file(route[3:], head, download="download" in parse_qs(url.query))
            if route.startswith("/m/"):
                return self._thumbnail(route[3:], parse_qs(url.query), head)
            self._error(HTTPStatus.NOT_FOUND)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_POST(self):
        route = unquote(urlsplit(self.path).path)
        try:
            delete = RE_DELETE_NOTE.fullmatch(route)
            if route == "/api/notes" or delete:
                return self._write_note(delete.group(1) if delete else None)
            self._error_json(HTTPStatus.NOT_FOUND, "Not found")
        except (BrokenPipeError, ConnectionResetError):
            pass

    # -- responses

    def _close_if_unread(self):
        # A response that did not read the body would leave garbage on the keep-alive connection.
        if self.command == "POST" and not self._body_read:
            self.send_header("Connection", "close")

    def _error(self, code: HTTPStatus, extra: dict | None = None):
        body = f"{code.value} {code.phrase}\n".encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self._close_if_unread()
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, code: HTTPStatus, obj):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self._close_if_unread()
        self.end_headers()
        self.wfile.write(body)

    def _error_json(self, code: HTTPStatus, message: str):
        self._json(code, {"error": message, "status": code.value})

    def _not_modified(self, etag: str, mtime: float | None = None) -> bool:
        wanted = self.headers.get("If-None-Match")
        if wanted is not None:
            return etag in [e.strip() for e in wanted.split(",")]
        since = self.headers.get("If-Modified-Since")
        if since and mtime is not None:
            try:
                return int(mtime) <= parsedate_to_datetime(since).timestamp()
            except (TypeError, ValueError):
                return False
        return False

    def _send_bytes(self, body: bytes, kind: str, cache: str, etag: str, head: bool,
                    compressible: bool = False):
        if self._not_modified(etag):
            self.send_response(HTTPStatus.NOT_MODIFIED)
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", cache)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        gz = compressible and len(body) > 1024 and "gzip" in self.headers.get("Accept-Encoding", "")
        if gz:
            body = gzip.compress(body, compresslevel=6)
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("ETag", etag)
        self.send_header("Vary", "Accept-Encoding")
        self.send_header("X-Content-Type-Options", "nosniff")
        if gz:
            self.send_header("Content-Encoding", "gzip")
        self.end_headers()
        if not head:
            self.wfile.write(body)

    def _static(self, name: str, head: bool):
        path = VIEWER_DIR / name
        try:
            body = path.read_bytes()
        except OSError:
            return self._error(HTTPStatus.NOT_FOUND)
        etag = '"' + hashlib.sha1(body).hexdigest()[:16] + '"'
        self._send_bytes(body, content_type(path), "no-cache", etag, head, compressible=True)

    def _api(self, head: bool):
        body, etag = self.status_cache.get()
        self._send_bytes(body, "application/json; charset=utf-8", "no-store", etag, head,
                         compressible=True)

    def _notes(self, head: bool):
        try:
            body = json.dumps(read_notes(self.root), ensure_ascii=False, separators=(",", ":")).encode()
        except NoteError as e:
            return self._error_json(e.code, e.message)
        etag = '"' + hashlib.sha1(body).hexdigest()[:20] + '"'
        self._send_bytes(body, "application/json; charset=utf-8", "no-store", etag, head)

    def _read_json_body(self, allow_empty: bool):
        """The JSON body of a POST, or raises NoteError. Requires Content-Type and a reasonable size."""
        kind = self.headers.get("Content-Type", "").split(";")[0].strip().lower()
        if kind != "application/json":
            raise NoteError(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "Content-Type must be application/json")
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            raise NoteError(HTTPStatus.LENGTH_REQUIRED, "Missing Content-Length")
        if length < 0 or length > MAX_NOTE_BODY:
            raise NoteError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, f"The body is larger than {MAX_NOTE_BODY} bytes")
        raw = self.rfile.read(length)
        self._body_read = True
        if not raw.strip() and allow_empty:
            return None
        try:
            return json.loads(raw.decode("utf-8"))
        except ValueError:
            raise NoteError(HTTPStatus.BAD_REQUEST, "The body is not valid JSON")

    def _same_origin(self) -> bool:
        origin = self.headers.get("Origin")
        return origin is None or urlsplit(origin).netloc == self.headers.get("Host", "\0")

    def _write_note(self, ident: str | None):
        """POST /api/notes (ident None: create) or /api/notes/<id>/delete."""
        try:
            if not self._same_origin():
                raise NoteError(HTTPStatus.FORBIDDEN, "Request from another origin")
            body = self._read_json_body(allow_empty=ident is not None)
            if ident is None:
                return self._json(HTTPStatus.CREATED, create_note(self.root, body))
            delete_note(self.root, ident)
            self._json(HTTPStatus.OK, {"ok": True, "id": ident})
        except NoteError as e:
            self._error_json(e.code, e.message)

    def _file(self, rel: str, head: bool, download: bool = False):
        """Serves a project file. With ?download=1 it is sent as an attachment, so the browser saves it instead
        of opening it (on iPhone, Safari plays a video inline even when the link has `download`)."""
        path = resolve_path(self.root, rel)
        if path is None:
            return self._error(HTTPStatus.NOT_FOUND)
        st = path.stat()
        etag = f'"{st.st_mtime_ns:x}-{st.st_size:x}"'
        cache = "public, max-age=300"
        if path.suffix.lower() in COMPRESSIBLE and st.st_size < 4 * 1024 * 1024:
            return self._send_bytes(path.read_bytes(), content_type(path), "no-cache", etag, head,
                                    compressible=True)
        if self._not_modified(etag, st.st_mtime):
            self.send_response(HTTPStatus.NOT_MODIFIED)
            self.send_header("ETag", etag)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        size = st.st_size
        byte_range = parse_range(self.headers.get("Range"), size)
        if byte_range == INVALID_RANGE:
            return self._error(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE,
                               {"Content-Range": f"bytes */{size}"})
        if_range = self.headers.get("If-Range")
        if byte_range and if_range and if_range != etag:
            byte_range = None
        start, end = byte_range if byte_range else (0, size - 1)
        length = end - start + 1 if size else 0
        self.send_response(HTTPStatus.PARTIAL_CONTENT if byte_range else HTTPStatus.OK)
        self.send_header("Content-Type", "application/octet-stream" if download else content_type(path))
        if download:
            self.send_header("Content-Disposition", f'attachment; filename="{path.name}"')
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("ETag", etag)
        self.send_header("Last-Modified", formatdate(st.st_mtime, usegmt=True))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        if byte_range:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if head or not length:
            return
        with path.open("rb") as f:
            f.seek(start)
            remaining = length
            while remaining > 0:
                chunk = f.read(min(SEND_CHUNK, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)

    def _thumbnail(self, rel: str, query: dict, head: bool):
        path = resolve_path(self.root, rel)
        if path is None or path.suffix.lower() not in IMAGE_EXT | VIDEO_EXT:
            return self._error(HTTPStatus.NOT_FOUND)
        width = normalized_width((query.get("w") or [None])[0])
        target = thumbnail(self.root, path, width)
        if target is None:
            return self._error(HTTPStatus.SERVICE_UNAVAILABLE, {"Retry-After": "10"})
        body = target.read_bytes()
        cache = ("public, max-age=31536000, immutable" if query.get("v")
                 else "public, max-age=600")
        self._send_bytes(body, "image/jpeg", cache, '"' + target.stem[:20] + '"', head)


def main():
    Handler.root = ROOT
    Handler.status_cache = StatusCache(ROOT, CutsWorker(ROOT))
    server = Server((HOST, PORT), Handler)
    sys.stderr.write(f"Viewer at http://{'localhost' if HOST in ('127.0.0.1', 'localhost') else HOST}:{PORT}/  root={ROOT}\n")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
