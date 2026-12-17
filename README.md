# videoclip

A skill for coding agents (Claude Code, OpenCode) that makes a **complete AI music video from a song**, with local
models on a PC with an NVIDIA GPU: ComfyUI with **MiniMax H3** (image and video with lipsync) and **ACE Music**
(music). It covers everything from installing on a clean PC to publishing: interview, song analysis and aligned
lyrics, concept art and character sheets, storyboard, clips and lipsync, 2K pass, edit, vertical, square and 4:5
versions, trailer, clips for Shorts/Reels/TikTok, title and logo, covers, subtitles, copies for each platform and a
web progress viewer with notes.

All the documentation for the agent is in [SKILL.md](SKILL.md) and [references/](references/). Everything specific
to a user goes in `user.md` (copy of [user.example.md](user.example.md)) and the machine settings in `config.json`
(copy of [config.example.json](config.example.json)); neither is uploaded to the repo. The skill is written in
English; the agent talks to the user in the user's own language.

## Installation

Claude Code (macOS, Linux):

```bash
git clone https://github.com/juliopx/skill-videoclip.git skill-videoclip
mkdir -p ~/.claude/skills
ln -s "$PWD/skill-videoclip" ~/.claude/skills/videoclip
cp skill-videoclip/user.example.md skill-videoclip/user.md             # and fill it in
cp skill-videoclip/config.example.json skill-videoclip/config.json     # ComfyUI URL, models...
```

On Windows, the skills folder is `%USERPROFILE%\.claude\skills`: clone the repo there under the name `videoclip` (or
create a link with `mklink /D`).

**OpenCode** reads skills from `~/.config/opencode/skills/<name>/SKILL.md` (and also from `~/.claude/skills/`).
Link or clone the same way into `~/.config/opencode/skills/videoclip`. The skill loads by itself when the request
matches its description; you can also ask for it by name ("use the videoclip skill").

What has to be installed on the GPU PC (driver, ComfyUI, H3 models, ACE Music, ffmpeg, Python) is described step by
step in [references/01-setup.md](references/01-setup.md). The agent can guide you from scratch.

## Requirements

- NVIDIA GPU with 24 GB (tested with an RTX 3090; with 16 GB, smaller variants, untested), 64 GB of RAM, ~150 GB of
  disk. Windows or Linux for the GPU; the edit, the scripts and the viewer also work on macOS.
- ComfyUI with the MiniMax H3 nodes (v0.46 or later). Optional custom node: ComfyUI-KJNodes (lowers the VRAM peak;
  it can be disabled with `"chunk_ff": false`).
- Python 3.11+, ffmpeg. Pillow for cards and covers; librosa, demucs and stable-ts for the song analysis.

## Contents

- `SKILL.md`: the process, the rules and which reference to read in each phase.
- `references/`: setup, interview, audio and music, concepts, storyboard, clips and lipsync, final quality, edit,
  vertical, release, viewer, project and pitfalls, and complex shots (with a solved case).
- `scripts/`: 35 Python scripts (ComfyUI client for H3, GPU lock, analysis, edit, vertical, trailer, social clips,
  covers, deliveries, viewer...). See the table in [SKILL.md](SKILL.md#scripts).
- `templates/`: templates for the project JSON files and the viewer page (`templates/viewer/`).
- `tests/`: viewer tests (`python3 -m unittest discover -s tests`).

## Model licences

The skill ships no models. MiniMax H3 is published under the *MiniMax H3 Community License*; ACE Music, under its own
licence for the weights; the H3 latent upscaler used here, under Apache-2.0. Read them before publishing or using the
result commercially. **MiniMax H3's licence excludes the European Union, the United Kingdom, South Korea and the
United States**: if you live in one of those places, check the section
[Licences and EU-usable alternatives](references/01-setup.md#licences-and-eu-usable-alternatives) before installing
anything. The scripts only build H3 graphs, so an alternative model means new ComfyUI workflows.
