#!/usr/bin/env python3
"""Create the folder of a music video project with its structure and the plan/ templates.

  new_project.py <folder> [--title "My song"] [--audio path/to/song.wav]

Creates the folders (audio, analysis, plan, concepts, shots/{concepts,storyboard,clips,final,vertical,experiments},
edit, artwork, deliveries, viewer), copies the templates from templates/*.example.json into plan/ (without
overwriting anything) and writes viewer/status.json. With --audio it copies the song to audio/song-original.<ext>
and makes audio/song.wav (48 kHz, for editing) and audio/song.mp3 (for the viewer) with ffmpeg. Never deletes or
overwrites anything that already exists.
"""
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

FOLDERS = ["audio", "analysis", "plan", "concepts", "shots/concepts", "shots/storyboard", "shots/clips/guides",
           "shots/final", "shots/vertical/final", "shots/experiments", "edit/vertical", "artwork", "deliveries", "viewer"]
# template name (templates/<name>.example.json) -> file in plan/
TEMPLATES = {"project": "project.json", "sheets": "sheets.json", "shots": "shots.json", "edit": "edit.json",
             "vertical": "vertical.json", "trailer": "trailer.json", "music": "trailer-music.json",
             "short-clips": "short-clips.json", "boards": "boards.json"}
PHASES = [("interview", "Interview"), ("music", "Music and analysis"), ("concepts", "Concepts and sheets"),
          ("storyboard", "Storyboard"), ("clips", "Clips and lipsync"), ("edit", "Edit"), ("final", "Final 2K version"),
          ("vertical", "Vertical"), ("release", "Trailer, social clips and covers")]


def main(args):
    if not args or args[0].startswith("--"):
        sys.exit(__doc__)
    root = Path(args[0]).expanduser().resolve()
    title = args[args.index("--title") + 1] if "--title" in args else root.name
    for folder in FOLDERS:
        (root / folder).mkdir(parents=True, exist_ok=True)
    templates = common.SKILL / "templates"
    for name, target in TEMPLATES.items():
        source, final = templates / f"{name}.example.json", root / "plan" / target
        if source.is_file() and not final.exists():
            text = source.read_text(encoding="utf-8")
            if name == "project":
                data = json.loads(text)
                data["title"], data["short_title"] = title, title.upper()
                text = json.dumps(data, ensure_ascii=False, indent=1) + "\n"
            final.write_text(text, encoding="utf-8")
    status = root / "viewer" / "status.json"
    if not status.exists():
        now = datetime.now().astimezone().isoformat(timespec="minutes")
        status.write_text(json.dumps({"title": f"{title} - music video", "now": "Project created.", "updated": now,
                                      "phases": [{"id": i, "name": n, "status": "pending", "note": ""} for i, n in PHASES],
                                      "log": [{"time": now, "text": "Project created."}]},
                                     ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if "--audio" in args:
        audio = Path(args[args.index("--audio") + 1]).expanduser().resolve()
        original = root / "audio" / f"song-original{audio.suffix.lower()}"
        if not original.exists():
            shutil.copy2(audio, original)
        for target, codec in ((root / "audio" / "song.wav", ["-c:a", "pcm_s24le", "-ar", "48000"]),
                              (root / "audio" / "song.mp3", ["-c:a", "libmp3lame", "-b:a", "192k"])):
            if not target.exists():
                subprocess.run([common.FFMPEG, "-hide_banner", "-loglevel", "error", "-n", "-i", str(original), *codec,
                                str(target)], check=True)
    print(f"project ready in {root}")
    print(f"  viewer: python3 {common.SKILL / 'scripts' / 'viewer_server.py'} --root {root}")


if __name__ == "__main__":
    main(sys.argv[1:])
