# 06 · Video clips and lipsync

Each shot is animated with **MiniMax H3 Ref2VA** (references + first frame + text + optional audio) in a fast pass:
1344×768, 124 frames, 4-step turbo LoRA. Everything is decided with that; the 2K version is made at the end by
repeating exactly the chosen clip (07).

## Flow

```
python3 scripts/clips_jobs.py --guides [p07 p08]                      # plan/clips-jobs.json + voice guides
python3 scripts/gpu.py run --for "clips r1" -- python3 scripts/h3.py videos plan/clips-jobs.json shots/clips
python3 scripts/pick.py clip p07 11                                   # shots/clips/p07.mp4 -> p07__11.mp4
```

Timings (RTX 3090): 238-273 s per 124-frame clip; 63 shots ≈ 4.5 h. Launch batches overnight or while the user
reviews something else, and show them the results in the viewer.

## The six-section prompt

`clips_jobs.py` builds it from `shots.json` → `"video"` and `sheets.json`. Structure (the section names, as they are):

```
subject_definitions:
<Subject 1> is the old lighthouse keeper from the character sheet <Picture 1> (same face, ...).
<Picture 2> is the first frame of [Shot 1], showing <what is seen in the frame>.

summary:
[keyframe completion + reference generation] The target video is a single continuous live-action shot that begins from <Picture 2>: <summary>.

retention_analysis:
<Subject 1> (appears in [Shot 1]): fully_preserved - face, hair, clothes, build and every object stay identical.
<Picture 2> ([Shot 1] first frame): fully_preserved - composition, place, light and background.

detailed_description:
<video_style>
[Shot 1] The shot begins from <Picture 2>. <action>. <camera>. No text... No new people... middle horizontal band.

overall_soundscape:
<ambient sound>

non_diegetic_music:
<music>
```

- **Numbering of `<Picture N>`**: first the references in order, then the first frame, then the last one (if any).
  Maximum 9 images. `<Subject N>` = reference N.
- Without references, the mode is `[keyframe completion]` (the frame only).
- `clips_jobs.py` checks before writing: 17k+5 frames covering the shot, each section once, Pictures and Subjects
  consistent, no stray `@`, forbidden words, singing only in lipsync shots.

### `"video"` fields per shot

| Field | What |
|---|---|
| `f` | What is seen in the first frame, **looked at in the chosen image** (not copied from the image prompt). |
| `s` | One-sentence summary. |
| `a` | The action, with `@KEY` (subjects), `@F` (the first frame) and `@SING` (where the singing goes). |
| `c` | `STATIC`, `slow:<movement>`, `tracking:<movement>`, `drone:<movement>` or free text. |
| `snd` | Ambient sound (H3 generates audio; it is not used in the edit, but it helps the motion). |
| `m` | Music (by default the one from `sheets.json`). |
| `hands: false` | There are no human hands (it does not add "five normal fingers"). |
| `aerial: true` | Drone shot. |
| `card` | Replaces "No text..." in the shot that must carry text (the 3D title). |
| `remove` / `extra_subjects` | Remove a reference from the video / declare as a subject something that must move (a background group). |
| `last_frame` | Arrival image (for a logo that forms, an exact ending). |

### Phrases that worked

- **"From the very first instant ..."** in the action: otherwise the model stays still for half a second and the
  action falls outside the stretch the edit uses.
- Camera: `STATIC` = "completely static, locked off on a tripod, with no zoom, no push-in and no cut". `slow` = an
  extremely slow, almost imperceptible movement (it gives life without spoiling). `tracking` = a visible, continuous
  dolly. `drone` = a slow orbit or advance.
  In shots with a delicate gesture (hands, crossing objects), **fixed camera in the clip and the movement is added
  when editing** (a smooth zoom or pan, see 08): the model makes pushes that are too abrupt.
- "Every hand always has five normal fingers." "Each person uses one hand only" when only one hand should act.
- "No one speaks; there is no dialogue." in every shot without singing (otherwise they move their mouths).
- Forbidden words (they deform): `push-in` (except "no push-in"), `at attention`, `drill`, `at ease`, `clasped`
  (groups end up with their hands behind their backs in military formation).
- Do not ask for sweat (white streaks) or "live fire" or "flames that flare up": they come out as sudden flashes.

## Lipsync (sung shots)

1. `vocals.py separate` and `vocals.py align` (03) → `audio/vocals.wav` and `analysis/lyrics-aligned.json`.
2. In `sheets.json`, each singer with `"sings"` (the `vocals.py` label: `man`/`woman` or whatever you use),
   `"register"` (low/high), `"voice"` ("a deep, resonant operatic baritone voice") and `"pronouns"`.
3. In the shot, `"lipsync": ["KEEPER"]` and `@SING` in the action.
4. `clips_jobs.py --guides` cuts the shot's piece of vocals (from its start, the clip's duration) into
   `shots/clips/guides/<id>.wav`; `h3.py` converts it to 32 kHz stereo and anchors it with `MiniMaxH3AddGuide` (audio
   at frame 0).

`@SING` is replaced by sentences saying who sings what and when, with the text inside `<d>[<language>] ...</d>`
(`"sung_language"` in `sheets.json`, default English), pauses to breathe, who listens with a closed mouth, whether a
voice sings off-screen, and whether at the end of the shot the next word begins (the mouth opens) or it falls silent.
It takes this from the aligned words that fall inside the clip.

Review: watch the clip **with sound**; `sync_check.py` gives a number to compare takes. Typical failures: the mouth is
a little late (the edit can bring the in-point forward 1-2 frames), the wrong person sings (check `who` in the aligned
lyrics), the final word cut off.

## Takes, seeds and names

- Output `shots/clips/<id>__<seed>.mp4`. **A new seed for every new take**: `h3.py` skips what already exists and does
  not warn. To repeat with another text, change the seed (`"seed"` in the shot or `--seed`).
- The chosen one is the hard link `shots/clips/<id>.mp4` (`pick.py clip`). After changing a chosen take, run
  `final_jobs.py` again (07).
- For single-shot tests, a separate file (`--out plan/clips-batch-p07.json`) and `h3.py videos ... --only p07`.
- Removing a job that has not started from the queue (for example, if its image was going to change):
  `GET /queue` to see the ids, `POST /queue {"delete": ["<prompt_id>"]}`.

## Pitfalls

- **Fixing a gesture through the text almost never works.** Change the frame (another posture, the previous instant).
- The first-frame image guide has to show the **instant before** the action; if it already shows it done, the model
  has nowhere to go.
- Nearly still background people: a model limitation. Declaring them a subject (`extra_subjects`) helps somewhat; at
  2K they move a bit more.
- A clip with a brief defect (a fist peeking in, a sleeve appearing at the end) can often be saved by **choosing the
  clean stretch** when editing (in-point and speed), without regenerating.
- Clips of sung shots at 2K: the first frames come out somewhat deformed; the edit skips 2 (singing) or 3 (the rest)
  frames at the start (`skip_start` in `project.json`; see 07).
