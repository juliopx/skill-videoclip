# 08 · Edit

The edit is not made in an editor: it is a file, `plan/edit.json`, that says for each shot **which stretch of the clip
is used and how it is framed**. With it, the viewer renders the animatic by itself (cuts per shot), and the scripts
produce the version with music, the final 2K one and the vertical one. Changing the edit regenerates nothing on the
GPU: it is the cheapest fix there is.

## The timeline

- Each shot takes `round(end*24) - round(start*24)` frames of the song (`shots.json`). Gaps are filled with black
  (`_gap-<frame>`); everything adds up to exactly the song's duration.
- The source of each shot: the chosen clip (`shots/clips/<id>.mp4`), or the most recent candidate, or, if there is no
  clip, the chosen frame as a still image, or black.
- `cuts.py` (and the viewer, in the background) generates `edit/cuts/<id>.mp4` with its recipe `<id>.json`; a cut is
  stale when its recipe changes. `edit/cuts/all.mp4` is the join without re-encoding (`concat -c copy`) once all of
  them are up to date. All are encoded the same way (libx264, GOP 12, no B-frames, BT.709, timescale 12288) so they
  can be joined without re-encoding.

## `plan/edit.json`

```json
{"p01": 0.4,
 "p02": {"in": 0.2, "lift": 40},
 "p03": {"in": 1.0, "speed": 1.5, "zoom": {"from": [0.5, 0.5, 1.0], "to": [0.45, 0.45, 1.15]}},
 "p04": {"in": 0.0, "reverse": 2.0},
 "p05": {"in": 0.6, "lift": [60, -32]}}
```

| Key | What it does |
|---|---|
| number / `in` | Second of the clip where the shot starts (0 if missing). |
| `speed` | 1.5 = 50% faster (the shot consumes `duration × speed` seconds of clip). |
| `reverse` | Seconds of clip played backwards from `in`. For a gesture the model does better in reverse (an object that falls apart → one that forms). |
| `lift` | Moves the crop window vertically, in pixels out of 768 high (± the margin the clip leaves: ±103 at 2.39:1). Positive goes up. `[a, b]`: pan from a to b; `[[p, v], …]`: keys with p from 0 to 1. Smoothed between keys. |
| `zoom` | `{"from": [cx, cy, z], "to": [cx, cy, z]}`: smooth push from start to end (centre as fractions of the clip, z = magnification). Or `{"keys": [[f, cx, cy, z, curve], …]}` with curves `lin`, `smooth`, `out`, `in`. With `zoom`, `lift` is not used. |

There is also `"hit": [f, px]` (vertical shake at frame f) for keyed zooms: **it was rejected in the example
project**. Do not use it unless the user asks.

## How to choose the stretch

1. Look at the clip and locate the action **in frames**: where the gesture starts, where the hit, the smile or the
   useful end is. `frames.py` or a strip:
   `ffmpeg -i clip.mp4 -vf "select='not(mod(n\,15))',scale=640:-2,tile=4x2" -frames:v 1 strip.jpg`.
2. The stretch used is `[in, in + shot_duration × speed]`. Check that the important part falls inside **before**
   showing it (once a cut landed just before the smile the user loved).
3. Hits: the impact frame should coincide with the sound; a cut right on the hit does not read. If the action arrives
   late, raise `in`; do not move the song's cuts.
4. Speed up only as far as it does not show (×1.5-×2 depending on the shot): speed gives itself away in smoke, steam,
   flames and clothing.

## Framing in widescreen (2.39:1)

Clips are generated at 16:9 and the edit is 2.39:1: a strip 562 of 768 high is cropped (1072 of 1440 at 2K), that is,
**only 13 to 87% of the height is visible**. With 16:9 (`"aspect": 1.7778`) nothing is cropped.

- What makes the joke or tells the story is **never cropped** (in the example, the scratching hand outranked the
  heads and hats).
- First try a fixed window (`lift`), looking at the first and last frame of the stretch.
- If it does not all fit, a **slow vertical pan in a single direction** that sweeps it (`[60, -32]`: starts on the
  face and goes down to the hand). On very short shots the pan shows quickly: offer to leave it fixed.
- Zoom: only smooth and continuous ones (`from`/`to`). Added pushes and shakes were rejected.
- The viewer shows the cut already cropped; to review several at once, `final_edit.py --preview --numbers`.

## Outputs

| Script | What it produces |
|---|---|
| `cuts.py [ids] [--force] [--all]` | The viewer's cuts (normally the viewer does it by itself). |
| `export.py out.mp4 [crf]` | The current edit with the fast clips and the song, low compression (review). |
| `final_edit.py out.mp4 [--preview] [--only p08,p20] [--numbers] [--crf 15]` | The edit with the 2K clips (2560×1072 frame at 2.39:1), music as AAC 320 kb/s. Refuses if any 2K is missing or is not the chosen clip's. `--preview`: with the fast ones at 1344×562. `--only a,b`: one stretch with its piece of song. `--numbers`: each shot's id in a corner (for review). |
| `final_with_logo.py final.mp4 wide-logo.mp4 out.mp4` | The studio logo in front, without re-encoding the music video (10). |

Overlaid cards (optional, `plan/cards.json`): `final_edit.py` can put a transparent PNG over a shot with fades. In the
example, flat titles were dropped: the title goes in 3D inside a shot (10).

## Reviewing with the user

- **Do not send MP4 drafts for every change**: the viewer builds the animatic by itself and plays it with the song,
  with changes between shots that do not jump. Send them the link to the shot (`/?note=shot/p07`).
- Always show a shot **in context**: with the music and the shots before and after.
- One correction per round, and say what changed and what is left.

## Pitfalls

- After changing a chosen clip, the viewer's cut is redone by itself; the 2K version is not: run `final_jobs.py`
  again.
- Paths in `concat` lists are written with forward slashes (Windows included).
- `final_edit.py` and `vertical_edit.py` skip the first frames of the 2K clips (07).
- On macOS with zsh, ffmpeg filters with brackets (`[0:v]`) must be quoted in the terminal; the scripts do not have
  that problem.
