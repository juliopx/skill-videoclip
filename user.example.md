# User data (example)

Copy this file as `user.md` in the same folder and fill it in. `user.md` is not uploaded to the repo (.gitignore).
The skill reads it at the start: everything that belongs to your machine and your way of working goes here. The
settings the scripts read (ComfyUI URL, model names, viewer port) go in `config.json` (copy of `config.example.json`).

## Machines
- GPU PC: Windows 11 | Linux (distribution), GPU (e.g. RTX 3090 24 GB), RAM (e.g. 64 GB)
- ComfyUI: folder (e.g. `C:\ComfyUI_windows_portable` or `~/ComfyUI`), version, URL (`http://localhost:8188` or
  `http://192.168.1.x:8188` if the scripts run on another PC)
- How ComfyUI is started: `run_nvidia_gpu.bat` | `python main.py --reserve-vram 3` | service
- ACE Music: installed yes | no; service URL (`http://127.0.0.1:23765`)
- PC where the scripts and the viewer run (if different): system, projects folder
- ffmpeg: on the PATH | path
- Hours when the GPU may be busy: e.g. "yes at night; no from 9 to 18, I game/work then"

## Projects
- Projects folder: e.g. `~/videoclips/<song>`
- Where to leave the deliveries for the user: e.g. `<project>/deliveries`
- How the viewer is watched: on this PC | from the phone over the home network (`--lan`)

## Publishing
- Platforms: YouTube, YouTube Shorts, Instagram, TikTok...
- Channel or artist name, studio logo or mascot (file path)
- Font for the cards (TTF/OTF), if there is one of their own
- Language of the songs and working language

## Preferences
- Usual visual style (e.g. "real-looking image, anamorphic, grain, nothing that looks like an illustration")
- What they dislike (e.g. "flat superimposed titles", "camera push-ins")
- How they prefer to review (shot by shot, in blocks, only the edit)
