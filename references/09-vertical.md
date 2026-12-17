# 09 · Vertical (9:16), square and 4:5 versions

The vertical version reuses the same shots: from each 16:9 clip a **vertical strip** (full height, 32% of the width) is
taken and brought to 1080×1920. Where that strip falls in each shot is stated by `plan/vertical.json`. Nothing new is
generated on the GPU except for a shot that needs it (the title, for example).

## Golden rule

**Fixed crops or pans that are always smooth and in a single direction. Never jumps, never back and forth.** A pan
sweeps the whole shot slowly (from the face to the hand, from the left portal to the right one); if two separate things
must be shown and the shot is short, better to pick one or open the window (`width`).

## `plan/vertical.json`

```json
{"p01": 0.5,
 "p02": 0.46,
 "p03": [0.35, 0.6],
 "p04": [[0, 0.5], [0.35, 0.5], [0.75, 0.27], [1, 0.27]],
 "p05": {"x": 0.5, "width": 0.6},
 "p40": {"own": "shots/vertical/p40v__11.mp4", "own_final": "shots/vertical/final/p40v-final__11.mp4", "in": 0.2}}
```

| Form | What it does |
|---|---|
| number `x` (0-1) | Centre of the window across the clip's width; fixed. 0.5 = centred. With no entry, centred. |
| `[a, b]` | Smooth pan from a (the cut's first frame) to b (the last). |
| `[[p, x], …]` | Keys with p from 0 to 1 (still, then travels, then still…). Smoothed between keys. |
| `{"x": …, "width": f}` | Shows a wider strip (f from 0.32 to 1) fitted to the width, over a blurred background of the shot itself. For what cannot be split (two characters looking at each other). |
| `{"own", "own_final", "in"}` | The shot has a take **filmed vertically** just for this version (full screen). It is generated as one more clip with a vertical frame (1696×2528) and video at 768×1344. |

Each shot's stretch (in, speed, reverse) is the same as in the horizontal edit.

## Reviewing the framing without editing: contact sheets

```
python3 scripts/crop_review.py review/vertical [--preview] [--only p04,p08]
```

Per shot, a row with five frames of the stretch used (at 2, 27, 50, 73 and 98%), what is outside the window darkened
and the window marked with a red box. Six shots per sheet (`framing-00.jpg`…). In one pass you can see:
- whether something important leaves the frame at some point in the pan (look at the first and last frame);
- whether a pan goes back and forth (forbidden);
- whether a fixed window cuts someone in half.

This is how the example's 63 shots were reviewed and 13 were corrected without editing a single video. Show the user
the sheets with the changes you propose, or the edited vertical directly if they have delegated the judgement to you.

## Editing

```
python3 scripts/vertical_edit.py edit/vertical/vertical.mp4 [--preview] [--only p08,p20] [--numbers]
python3 scripts/vertical_edit.py edit/vertical/square.mp4 --format 1:1      # 1080x1080
python3 scripts/vertical_edit.py edit/vertical/feed.mp4 --format 4:5        # 1080x1350
```

- Without `--preview` it uses the 2K clips (output 1080×1920) and refuses if any is missing; with `--preview`, the fast
  ones (720×1280), for review.
- `--format 4:5` or `1:1` reuses the same `x` values: the window is wider, so what fitted in 9:16 fits.
- For short clips: `--only a,b`, `--tail N` (lengthens the last shot by N frames so the last sung syllable ends
  inside), `--fade s` (audio fade at the end; short, 0.05-0.15, or it eats the syllable), `--outro <vertical image or
  video>` with `--outro-duration 2.25` (the vertical title at the end, with the music continuing underneath). It
  prints the second at which the outro starts (to remove the logo at the top from there, see 10).

## Lyrics on the full vertical

`social_clip.py <vertical.mp4> <out.mp4> --full --lyrics 0` burns the lyrics verse by verse in the bottom third (77.5%
of the height), with no logo at the top, and removes each verse at most 1 s after it is sung (the full video has long
instrumental interludes). `--final-youtube 4` adds a 4 s end card on black: the golden title, "WATCH IT ON YOUTUBE" with
the red button and `Search "<title>"` (these texts come from the `text` block of `plan/project.json`). See 10 for the
short clips.

## Pitfalls

- A pan from one face to another in a 1 s shot makes people dizzy: fix the window on the one who speaks or open with
  `width`.
- The first frame of a pan is the one seen most at the cut: make it start where the action is.
- The vertical inherits the horizontal's `in`; if the vertical needs another stretch, change it in `edit.json` and
  check that the horizontal is still fine (or accept the compromise).
- Shots with text (the title) almost never fit in a strip: give them their own vertical take.
