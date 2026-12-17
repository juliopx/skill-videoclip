---
name: videoclip
description: Make a complete AI music video from the user's song, locally on an NVIDIA GPU - ComfyUI with MiniMax H3 (image and video with lipsync) and ACE Music (music) - from installing everything on a clean PC to publishing - interview, song analysis and aligned lyrics, concept art and character sheets, storyboard, clips and lipsync, 2K version, edit, vertical 9:16, square and 4:5, trailer, clips for Shorts/Reels/TikTok, 3D title and logo, covers and thumbnails, subtitles, copies for each platform and a web progress viewer with notes. Use it whenever the user wants to make, continue or fix an AI music video, animate a song or give it visuals, generate shots or characters with H3 or ComfyUI, make a character sing (lipsync), create or redo music with ACE Music, edit, crop or go vertical with a music video, make a trailer, short clips, covers/thumbnails or subtitles for a song, or prepare its launch on YouTube and social media.
---

# AI music video

Knowledge, scripts and a viewer to take a song to a published music video with local models. It all comes from a
real, finished project (a comic Nordic-fantasy song: 139.9 s, 63 shots, live action at 2.39:1, vertical version,
trailer and social clips) and is generalised for any song.

## Before you start

1. If **`user.md`** exists next to this file, read it: their machines, GPU, where they keep projects, platforms and
   tastes. It overrides the defaults. If it does not exist, offer to create it from `user.example.md`.
2. If **`config.json`** does not exist, copy it from `config.example.json` and set the ComfyUI URL (default
   `http://127.0.0.1:8188`), the ACE Music one and the model names. `VIDEOCLIP_*` variables win over it.
3. Is the machine ready? `python3 scripts/gpu.py status` says whether ComfyUI and ACE Music answer. If nothing is
   installed: **[references/01-setup.md](references/01-setup.md)**.
4. Is there a project already? Look for `plan/project.json` and read `viewer/status.json` and `notes.py pending` to
   see where it was left. If not, create it: `python3 scripts/new_project.py <folder> --title "..." --audio song.wav`.

All scripts find the project through `--root`, `VIDEOCLIP_ROOT` or the current folder. They are called as
`python3 <skill>/scripts/<script>.py` (on Windows, `python`). Standard library only, except Pillow (cards, sheets)
and the analysis libraries (01).

## Rules that are never skipped

- **Talk to the user in the user's own language**; this skill is written in English, the conversation is not.
- **Licences before installing.** Ask where the user lives and whether the use is commercial, and check each model's
  licence on its model card. MiniMax H3's licence excludes the EU, UK, South Korea and the US; EU-usable alternatives
  are in [references/01-setup.md](references/01-setup.md#licences-and-eu-usable-alternatives).
- **One question at a time**, with your recommendation. You decide the technical side and say so; the user decides
  the creative and product side.
- **Image first, video after**: a shot is fixed in its frame, not by rewriting the video text.
- **Fast first, 2K last**: everything is decided with fast clips; the 2K repeats exactly the approved clip.
- **Nothing is ever deleted** and no output is overwritten: each take is `<id>__<seed>`; the chosen one is a hard link.
- **One GPU job at a time**, always with `gpu.py run`. ComfyUI and ACE Music do not fit together in 24 GB.
- **Show in context** (with the music and the neighbouring shots), in the viewer; do not send loose drafts.
- **What the user likes is protected** and **no effects nobody asked for** (pushes, shakes) are added: propose them.
- **Fixed framings or smooth one-direction pans**, never jumps; what makes the joke is never cropped out.
- **Say how long** each batch takes before launching it and when the GPU will be busy.

## Phases

| # | Phase | Output | Read |
|---|---|---|---|
| 0 | Setup (once per PC) | ComfyUI + H3, ACE Music, ffmpeg, Python | [01-setup](references/01-setup.md) |
| 1 | Interview | `plan/interview.md`, the style "bible" | [02-interview](references/02-interview.md) |
| 2 | Song | `analysis/` (beats, meter, sections, accents), isolated vocals, aligned lyrics, who sings; new music if needed | [03-audio-and-music](references/03-audio-and-music.md) |
| 3 | Concepts and sheets | `shots/concepts/`, `plan/sheets.json` | [04-concepts-and-sheets](references/04-concepts-and-sheets.md) |
| 4 | Treatment and storyboard | `plan/shots.json`, `shots/storyboard/` | [05-storyboard](references/05-storyboard.md) |
| 5 | Clips and lipsync | `shots/clips/` | [06-clips-and-lipsync](references/06-clips-and-lipsync.md) |
| - | Hard shots (multi-step gags, effects, crossing objects, hands) | Method and a solved case | [complex-shots](references/complex-shots.md) |
| 6 | Edit | `plan/edit.json`, animatic in the viewer | [08-edit](references/08-edit.md) |
| 7 | Final 2K version | `shots/final/`, `edit/final.mp4` | [07-final-quality](references/07-final-quality.md) |
| 8 | Vertical, square, 4:5 | `plan/vertical.json`, `edit/vertical/` | [09-vertical](references/09-vertical.md) |
| 9 | Release | 3D title, logo, trailer, social clips, covers, subtitles, deliveries, texts, AI disclosure | [10-release](references/10-release.md) |
| ∞ | Viewer and notes (from the start) | `viewer/status.json`, `viewer/notes.json` | [11-viewer-and-notes](references/11-viewer-and-notes.md) |
| ∞ | Folders, names, timings, pitfalls | - | [12-project-and-pitfalls](references/12-project-and-pitfalls.md) |

Read the phase's reference **before** starting it; there is no need to read them all at the start. With a shot that
does not work out in two rounds, read `complex-shots.md`.

Start the viewer as soon as the project exists (`viewer_server.py`) and keep `viewer/status.json` up to date: it is
where the user follows the work and leaves notes. Check `notes.py pending` at the start of every session and after
every batch.

## Scripts

| Script | For |
|---|---|
| `new_project.py` | Creates the folders, the `plan/` templates and the viewer state; prepares the audio |
| `gpu.py` | GPU lock: `run [--service comfy\|acemusic\|none] [--free] [--for "text"] -- <command>`, `status` |
| `h3.py` | ComfyUI client for H3: `images` and `videos` from a jobs JSON (with optional 2K) |
| `analyze.py`, `vocals.py` | Song analysis; isolated vocals (`separate`), aligned lyrics (`align`), who sings, .srt/.vtt subtitles (`subtitles`) |
| `music.py`, `music_trim.py` | ACE Music variants; shorten a piece keeping its ending |
| `boards.py`, `contact_sheet.py` | Character boards; contact sheets of candidates |
| `storyboard_jobs.py`, `clips_jobs.py` | Frame jobs and clip jobs from `shots.json` and `sheets.json` |
| `pick.py` | Marks the chosen take (hard link) |
| `sync_check.py`, `frames.py` | Lipsync measure; frames of a clip |
| `cuts.py`, `export.py` | Per-shot animatic (used by the viewer); review edit with music |
| `final_jobs.py`, `final_run.py`, `final_preview.py` | 2K pass with the recipe recorded in each clip |
| `final_edit.py`, `final_with_logo.py` | Final 2K edit; studio logo in front |
| `vertical_edit.py`, `crop_review.py` | Vertical 9:16, 4:5 and 1:1; contact sheets of the crops |
| `trailer.py`, `short_clip.py`, `social_clip.py` | Trailer; social clips with logo, lyrics and call to action |
| `title.py`, `cover*.py`, `studio_logo_fit.py` | Golden title card, covers and thumbnails, logo fit |
| `deliveries.py` | Copies for YouTube (2K/4K), social and messaging; review per platform |
| `viewer_server.py`, `notes.py` | Web progress viewer and the user's notes |

Templates for every JSON in `plan/` are in `templates/*.example.json` (each with a `_help` key).

## If something is unclear

- Data only the user knows (lyrics, rights, release date, logo): ask for it, one at a time.
- A platform figure (maximum length, safe zones, upload options): check it in the official help before trusting it;
  they change often.
- Something this skill does not cover: propose how to do it, try it in `shots/experiments/` and, if it works, note
  it in the project.
