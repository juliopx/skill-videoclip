"""What the videoclip skill scripts share: project root, machine and project settings, ffmpeg, "nice" and a file
lock that works on Linux, macOS and Windows.

Project root (in this order):
  1. --root <folder> on the command line of any script (removed from sys.argv when this module is imported);
  2. the VIDEOCLIP_ROOT variable;
  3. the first folder, from the current one upwards, that has plan/project.json;
  4. the current folder.

Machine settings (in this order): environment variables, <skill>/config.json (copy of config.example.json),
defaults. Project settings: <project>/plan/project.json (template in templates/project.example.json).
Standard library only.
"""
from __future__ import annotations

import contextlib
import copy
import json
import os
import shutil
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
IS_WINDOWS = os.name == "nt"

# --root <folder>: removed from sys.argv so each script's argument parser does not see it
if "--root" in sys.argv[1:]:
    _i = sys.argv.index("--root")
    if _i + 1 < len(sys.argv):
        os.environ["VIDEOCLIP_ROOT"] = str(Path(sys.argv[_i + 1]).expanduser().resolve())
        del sys.argv[_i:_i + 2]


# --------------------------------------------------------------------------- root and settings

def root() -> Path:
    """The videoclip project folder."""
    env = os.environ.get("VIDEOCLIP_ROOT")
    if env:
        return Path(env).expanduser().resolve()
    current = Path.cwd().resolve()
    for folder in [current, *current.parents]:
        if (folder / "plan" / "project.json").is_file():
            return folder
    return current


def read_json(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def machine_config() -> dict:
    """<skill>/config.json (this machine's settings: ComfyUI URL, ACE Music URL, ffmpeg, GPU lock)."""
    data = read_json(SKILL / "config.json", {})
    return data if isinstance(data, dict) else {}


def setting(var: str, key: str, default=None):
    """Environment variable > config.json > default."""
    if os.environ.get(var):
        return os.environ[var]
    value = machine_config().get(key)
    return default if value in (None, "") else value


COMFY_URL = str(setting("VIDEOCLIP_COMFY_URL", "comfy_url", "http://127.0.0.1:8188")).rstrip("/")
ACEMUSIC_URL = str(setting("VIDEOCLIP_ACEMUSIC_URL", "acemusic_url", "http://127.0.0.1:23765")).rstrip("/")


def _program(var: str, key: str, name: str) -> str:
    value = setting(var, key)
    if value:
        return str(value)
    return shutil.which(name) or name


FFMPEG = _program("VIDEOCLIP_FFMPEG", "ffmpeg", "ffmpeg")
FFPROBE = _program("VIDEOCLIP_FFPROBE", "ffprobe", "ffprobe")
ACEMUSIC = _program("VIDEOCLIP_ACEMUSIC", "acemusic", "acemusic")


# Project defaults; plan/project.json completes or replaces them (merged key by key).
PROJECT_DEFAULTS = {
    "title": "Music video",
    "short_title": "MUSIC VIDEO",
    "audio": {"song": "audio/song.wav", "listen": "audio/song.mp3", "vocals": "audio/vocals.wav"},
    "song": {"duration": None, "bar": None, "sections": [], "markers": []},
    "video": {
        "fps": 24,
        "fast": [1344, 768],            # fast pass (H3, 4-step turbo)
        "final": [2560, 1440],          # size of the second pass (latent upscale)
        "aspect": 2.39,                 # aspect of the horizontal edit (2.39 widescreen, 1.7778 = 16:9)
        "skip_start": 3,                # first frames of each final clip that are not used (see references/07)
        "skip_start_sung": 2,
    },
    "concepts": {"categories": [
        {"prefix": "p", "id": "characters", "name": "Characters"},
        {"prefix": "e", "id": "environments", "name": "Environments"},
        {"prefix": "o", "id": "objects", "name": "Objects"},
    ]},
    "comfy": {"prefix": "vc_"},
    "title_font": None,                 # path to a .ttf/.otf for cards and covers; if missing, one is searched for
    # Text burned into videos and images; {title} is replaced by the project title.
    "text": {
        "call": "FULL MUSIC VIDEO ON YOUTUBE",
        "watch": "WATCH IT ON YOUTUBE",
        "search": "Search \"{title}\"",
    },
}


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def project(r: Path | None = None) -> dict:
    """plan/project.json merged with the defaults. Read again on every call."""
    r = r or root()
    data = read_json(r / "plan" / "project.json", {})
    p = _merge(PROJECT_DEFAULTS, data if isinstance(data, dict) else {})
    if not p["song"].get("duration"):
        analysis = read_json(r / "analysis" / "analysis.json", {}) or {}
        if analysis.get("duration_s"):
            p["song"]["duration"] = float(analysis["duration_s"])
    return p


def song_duration(r: Path | None = None) -> float:
    return float(project(r)["song"].get("duration") or 0.0)


def audio_path(key: str, r: Path | None = None) -> Path:
    """Absolute path of a project audio: "song" (wav for editing), "listen" (viewer mp3), "vocals"."""
    r = r or root()
    return r / project(r)["audio"][key]


# --------------------------------------------------------------------------- processes

NICE = ["nice", "-n", "10"] if (not IS_WINDOWS and shutil.which("nice")) else []


def nice(cmd: list[str], level: int = 10) -> list[str]:
    """Prepend "nice -n level" where it exists (not on Windows)."""
    if not IS_WINDOWS and shutil.which("nice"):
        return ["nice", "-n", str(level)] + list(cmd)
    return list(cmd)


# --------------------------------------------------------------------------- file lock

@contextlib.contextmanager
def lock(path: Path, block: bool = True):
    """Exclusive lock between processes on a file (fcntl on POSIX, msvcrt on Windows).
    With block=False it raises BlockingIOError if another process holds it."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+") as f:
        if IS_WINDOWS:
            import msvcrt
            f.seek(0)
            mode = msvcrt.LK_LOCK if block else msvcrt.LK_NBLCK
            while True:
                try:
                    msvcrt.locking(f.fileno(), mode, 1)
                    break
                except OSError:
                    if not block:
                        raise BlockingIOError(str(path))
            try:
                yield f
            finally:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | (0 if block else fcntl.LOCK_NB))
            try:
                yield f
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)


# --------------------------------------------------------------------------- fonts

FONT_CANDIDATES = [
    # macOS
    ("/System/Library/Fonts/Optima.ttc", 1), ("/System/Library/Fonts/Supplemental/Georgia.ttf", 0),
    ("/System/Library/Fonts/Helvetica.ttc", 0),
    # Windows
    ("C:/Windows/Fonts/georgiab.ttf", 0), ("C:/Windows/Fonts/georgia.ttf", 0), ("C:/Windows/Fonts/arialbd.ttf", 0),
    # Linux
    ("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf", 0), ("/usr/share/fonts/TTF/DejaVuSerif-Bold.ttf", 0),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 0), ("/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf", 0),
]


def title_font(r: Path | None = None) -> tuple[str | None, int]:
    """(path, index) of the font for cards and covers: the one in project.json or the first that exists here."""
    try:
        own = project(r).get("title_font")
    except Exception:
        own = None
    if own:
        path = Path(own)
        if not path.is_absolute():
            path = (r or root()) / path
        return str(path), 0
    for path, index in FONT_CANDIDATES:
        if Path(path).is_file():
            return path, index
    return None, 0


def load_font(size: int, r: Path | None = None):
    """Pillow ImageFont with the title font (or Pillow's default if there is none)."""
    from PIL import ImageFont
    path, index = title_font(r)
    if path:
        try:
            return ImageFont.truetype(path, size, index=index)
        except OSError:
            pass
    return ImageFont.load_default(size)
