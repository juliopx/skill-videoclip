# 12 · The project: folders, names, timings and common failures

## Folders

`python3 scripts/new_project.py <folder> --title "My Song" --audio song.wav` creates:

```
<project>/
  audio/            song.wav (48 kHz, edit), song.mp3 (viewer), vocals.wav, instrumental.wav, trailer/
  analysis/         analysis.json, REPORT.md, view-*.png, lyrics-aligned.json, LYRICS.md, lyrics.srt
  plan/             project.json, interview.md, treatment.md, lyrics.txt, sheets.json, shots.json,
                    edit.json, vertical.json, trailer.json, trailer-music.json, short-clips.json, boards.json,
                    titles.json (viewer titles), cards.json (optional), *-jobs*.json (generated jobs)
  concepts/         assembled boards (jpg)
  shots/
    concepts/       <code>-<name>__<seed>.png
    storyboard/     <id>__<seed>.png  and  <id>.png (chosen, hard link)
    clips/          <id>__<seed>.mp4  and  <id>.mp4 (chosen);  guides/<id>.wav
    final/          <id>-<hash>__<seed>.mp4, <id>.mp4 (current), run.log, previews/
    vertical/       takes filmed vertically; final/ their 2K versions
    experiments/    technique tests (by folder)
  edit/             cuts/ (the viewer's animatic), vertical/, trailer/, final.mp4, notes.md
  artwork/          thumbnails, covers, cards; downloads.json (the ones the viewer offers)
  deliveries/       what is published or sent (master, copies, subtitles)
  viewer/           status.json, notes.json, cache/
```

The scripts find the project through `--root`, the `VIDEOCLIP_ROOT` variable, or by climbing from the current folder
to one with `plan/project.json`.

## `plan/project.json`

What changes from one music video to the next (template in `templates/project.example.json`): `title`, `short_title`
(cards), `audio` paths, `song` (duration, bar, sections, markers), `video` (`fps` 24, `fast` [1344, 768], `final`
[2560, 1440], `aspect` 2.39 or 1.7778, `skip_start` 3, `skip_start_sung` 2), concept categories, `comfy.prefix` (the
prefix of the files in ComfyUI's output), `title_font` (path to a TTF/OTF font; if missing, a system one is looked
up) and the `text` block (the on-screen call-to-action lines: `call`, `watch`, `search`).

## Names and rules

- **`<id>__<seed>`** for every generated take. Each seed, one file. The chosen one is a **hard link** without a seed
  (`pick.py`). Concept revisions carry `-r2`, `-r3`.
- **Nothing is ever deleted.** What is discarded stays (sometimes it comes back, and it is the project's memory). The
  scripts do not overwrite outputs: to repeat, use another name or another seed. Before overwriting a plan JSON, copy
  the previous one (`edit.before-pans.json`).
- Shot ids: `p01`…; inserted ones `p47b`. Own vertical takes: `p40v`.
- Batch job files: `plan/clips-batch-<what>.json`, `plan/storyboard-jobs-<what>.json`. They stay: they are the exact
  recipe of each take.
- Write every decision of the user in `plan/interview.md` and what changes in each edit in `edit/notes.md`.

## Estimates (RTX 3090 24 GB, example project: 139.9 s, 63 shots)

| Phase | GPU | Time |
|---|---|---|
| Analysis + vocals + lyrics | CPU | 15-30 min |
| Concepts (26 × 1-3 seeds) | H3-Image | 10-30 min per round |
| Storyboard (63 × 3 seeds) | H3-Image | ~1.5-2 h per round; fixes extra |
| Fast clips (63, plus repeats ≈ ×2) | H3 video | ~4.5 h per full pass; about 10 h in total |
| 2K (66 shots) | H3 video + upscaler | ~33 h |
| Trailer, clips, covers, deliveries | CPU (ffmpeg) | hours of work, little machine |

Realistic schedule: 1-2 weeks with the user reviewing daily. The GPU is the bottleneck: always keep a batch running
while the user reviews the previous one, and launch the long ones at night.

**Disk**: fast clip 1-4 MB; 2K clip 15-40 MB; a project like the example, 20-60 GB with all the takes.

**VRAM**: image ~21 GB of model + text; video with KJNodes and `--reserve-vram 3` fits in 24 GB; ACE Music does not fit
at the same time as ComfyUI. With less than 24 GB, see the model variants in 01.

## Common failures and what to do

| Symptom | Probable cause | What to do |
|---|---|---|
| `h3.py` does nothing with a job | `<id>__<seed>` already exists | Another seed (it skips what exists without warning). |
| CUDA out of memory | VRAM occupied (ACE, browser), no KJNodes, no `--reserve-vram` | 01; `gpu.py run --free`. |
| The face or clothes change between shots | Sheet without that trait written, or reference not passed | Trait in the `description` of `sheets.json`; the shot should cite the sheet. |
| The gesture comes out wrong (hands, objects) | The text asks for something the frame does not allow | Change the frame (the instant before) — 05, 06 and [complex-shots.md](complex-shots.md). |
| Everyone copies one pose | Pose or place reference in the video | Only in the image; `remove` in the video. |
| They move their mouths without singing | Missing "No one speaks" | `clips_jobs.py` adds it to every shot without `lipsync`. |
| The action starts late | The model stays still at the start | "From the very first instant…"; or a later `in`. |
| The wrong person sings, or the mouth is late | `who` wrong in the aligned lyrics; offset | Fix `lyrics-aligned.json`; advance `in` by 1-2 frames. |
| Frozen background crowd | H3 limitation | `extra_subjects`; 2K improves it a bit; accept it. |
| Fire flashes, white streaks | "Living fire", sweat | Do not ask for it (06). |
| Bands or framing jumps in the vertical | Back-and-forth pans, windows that jump | Fixed or one smooth pan (09). |
| First 2K frames shrunk | 7:4 guide vs 16:9 latent | `skip_start` (07). |
| The messaging copy does not go through | Over ~30 MB | `deliveries.py light --mb 25`. |
| The viewer does not show something | Name outside the pattern or folder outside the whitelist | 11. |
| The last syllable was cut in a clip | Long fade or ending mid-word | `tail` and fade ≤ 0.15 s (10). |

## How to work with the user

- **One question at a time**, with a recommendation. Decide the technical side yourself and say so; ask about the
  creative side.
- **Show in context** (with music, with the neighbouring shots) and in the viewer.
- **What they like is not touched**: before changing an approved shot, save the chosen one and check that what they
  liked is still there.
- **Do not invent actions** the music does not ask for, nor camera effects nobody asked for.
- **Tell the time**: before launching a long batch, say how long it will take and when the GPU will be busy.
- **Plan B**: if a hard idea does not work in 2-3 rounds, propose the simple alternative that already works and keep
  the hard one as an experiment (`shots/experiments/`).
