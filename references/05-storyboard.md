# 05 · Treatment and storyboard

From the song analysis and the interview comes the list of shots (`plan/shots.json`) and, for each one, its
**starting frame**: a still image made with H3-Image that fixes composition, characters, light and place. The video
clip (06) starts from that image, so **a shot is fixed here**, not by rewriting the video text.

## 1. Treatment

`plan/treatment.md`: the story section by section of the song (intro, verses, choruses...), in short prose. What
happens, who appears, where, with what light. Where the joke comes in and how it grows. Show it to the user before
splitting it into shots; it is cheap to change here.

## 2. Splitting into shots

Each shot: `{"id", "start", "end", "section", "title", "description", "camera", "image", "video", "lipsync"?}`.

- **Cuts on the music**: on bar starts, on the analysis accents, on vocal entrances. A cut that falls exactly on a
  hit does not read: cut a hair earlier (about 0.3 s) and let the impact land inside the shot.
- **Duration**: H3 generates clips of **17k+5 frames** at 24 fps. 124 frames = 5.17 s is the standard: it works for
  any shot up to 4.9 s (the good stretch is chosen later when editing). Longer shots: the next 17k+5 that covers the
  shot + 0.25 s (209 = 8.7 s...). Longer = more VRAM and more time.
- **Pace**: in the example, 63 shots in 139.9 s (average 2.2 s). Choruses with faster cuts; intros and endings with
  long shots and aerials.
- **Ids**: `p01`, `p02`... in order. To insert one between two, `p47b` (the tools accept it). If you remove one,
  remove it from `shots.json` (and from the jobs), do not leave orphan ids.
- **Singers**: lipsync shots carry `"lipsync": ["KEY"]` (who sings on screen). Choose shots where the mouth is clearly
  visible and the voice sings a whole phrase.

## 3. The frame text (`"image"`)

In English, with `@KEY` where each sheet goes (`plan/sheets.json`, see 04). `storyboard_jobs.py` puts the fixed
description and the reference image the first time and the short form the following times, and adds the common style
and closing.

```
"image": "Close-up of @KEEPER on the lighthouse gallery at night, the lamp glowing behind him. @NIGHT"
```

Rules that worked:
- **The instant before the action.** The frame is the starting pose: the arm still relaxed, the portal not yet open,
  the mouth closed. Hands mid-action (scratching, grabbing something from behind) come out badly in a still image;
  the gesture is asked for in the video.
- **Light continuity**: one light description per stretch (`NIGHT`, `DAWN`...) reused in all consecutive shots.
- **The action in the middle band**: the 2.39:1 widescreen edit crops top and bottom and **only keeps 13 to 87 % of
  the height** of the 16:9 clip. Heads, hands and the joke's object inside that band (or it will be panned, see 08).
- **Left and right** confuse the model. Better "the hand closest to the camera / the far one", "in profile looking
  to the right of the frame".
- **Concrete quantities** ("about twenty centimetres of arm", "a hand's width from"), not "a little".
- Backgrounds with people: H3 leaves them almost still in the video (accepted limitation). If they must move, declare
  them as video subjects (`"extra_subjects"`, see 06).

## 4. Generating

```
python3 scripts/storyboard_jobs.py --seeds 11,42,77 [p07 p08]      # plan/storyboard-jobs.json
python3 scripts/gpu.py run --for "storyboard r1" -- python3 scripts/h3.py images plan/storyboard-jobs.json shots/storyboard
```

Default size 2688×1536 (`image_size` in `sheets.json`). Three seeds per shot in the first round; in the fixes, new
seeds (existing ones are skipped). For batches of fixes, `--out plan/storyboard-jobs-r2.json` and launch only
those shots.

## 5. Choosing

The chosen one is `shots/storyboard/<id>.png`, a **hard link** to the take (`<id>__<seed>.png`): it takes no space and
the take stays there.

```
python3 scripts/pick.py storyboard p07 42
```

The viewer marks the shot as "frame chosen".

Review with the user: in the viewer, Storyboard section (candidates per shot, "OK / change" notes), or a contact
sheet `contact_sheet.py out.jpg p07 p08 p09`. Look at the frame **against the 2.39:1 crop** (the viewer can show it
with bars) and against the vertical one if there will be a 9:16 version.

## 6. Fixes

- Change **the minimum** of the text and relaunch with new seeds. Keep the previous text (a comment or `_before`).
- A gesture that comes out wrong in the clip is fixed **by changing the frame** (show the previous instant, or another
  posture), not by adding sentences to the video.
- If the user approves something "acceptable", save it as chosen before trying to improve it.

## Timings

Frame with references: 20-45 s. A round of 63 shots × 3 seeds: ~1.5-2 h. Group them: all the images, and then all the
videos (switching model costs ~35 s each time).
