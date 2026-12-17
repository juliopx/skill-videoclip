# 04 · Concepts and character sheets

Before the storyboard, **what each character, place and object looks like** is fixed. These images are the
**references** later passed to H3 in every frame and every clip so that the face, the costume and the objects do not
change from shot to shot. It is the cheapest phase and the one that gives the most consistency: do not skip it.

## What to do

1. List the **characters** (with a sheet: those who appear in more than one shot or up close), **groups** (choir,
   soldiers: one costume sheet), **creatures**, **places** and key **objects** (the one that tells the story).
2. One prompt for each in `plan/concepts.json` (and `concepts-r2.json`, `-r3`... for later rounds).
3. Generate with H3-Image, 1-3 seeds, review in the viewer with the user, repeat what does not convince.
4. Make boards to show them (optional), and move the chosen ones to `plan/sheets.json` with their fixed description.

## Names

`shots/concepts/<code>-<name>__<seed>.png`:
- `p01-hero`, `p02-witch`... characters (p = people); `e01-lighthouse`... environments (e); `o01-lantern`...
  objects. The viewer's categories come from these prefixes (`project.json` → `concepts.categories`; with
  `"up_to": 6` they are split, for example leads p01-p06 from supporting p07+).
- A revision is `p03-witch-r2` (the viewer groups it with the original, newest first).
- `__<seed>`: each seed is a different file; **nothing is ever overwritten**.
- Nice titles for the viewer (proper names capitalised): `plan/titles.json`, `{"p03-witch": "The Lighthouse Witch"}`.

## Image jobs (`h3.py images`)

```json
[{"name": "p01-hero", "size": [2528, 1696], "seeds": [11, 42],
  "refs": [], "prompt": "Character reference sheet for a live-action film, ..."}]
```

```
python3 scripts/gpu.py run --for "concepts r1" -- python3 scripts/h3.py images plan/concepts.json shots/concepts
```

- **Sizes**: about 4 MP, multiples of 32. Character sheet 2528×1696; setting 2688×1536 (≈16:9, the video's);
  vertical 1696×2528.
- **refs** (optional): images H3-Image has in front of it; in the prompt they are cited as `{0}`, `{1}`... and
  `h3.py` replaces them with `<Picture 1>`... Useful for a revision ("the same woman as {0} but with her hair up") or
  to take an object out of a place already made. Up to 9.
- Timings (RTX 3090): the first image ~40 s (model load), the next ones 9-15 s; with a reference ~45 s. 26 concepts
  with one seed: ~7.5 min.

### How to write a character's sheet

What worked (in English, which is how the model understands best):

- Opening: "Character reference sheet for a live-action film, photorealistic, shot on a neutral dark grey studio backdrop
  with soft even light. The same man shown four times in a row: full body front view, full body three-quarter view,
  full body back view, and a large close-up portrait of his face."
- Then **everything fixed**: age, height, build, face (eyes, nose, scars), hair (length, colour, braids and on which
  side), beard, each garment with its material and colour, accessories and **in which hand or side** they go. What is
  not written changes between shots.
- Closing: "Real human skin texture, real fabric, cinematic costume photography, 85mm lens. No text, letters, labels
  or signs."
- Settings: "Live-action film still, photorealistic, environment only, anamorphic lens..." + place, light and
  materials. No people (otherwise they creep into every shot of that place).

### Reviewing

- In the viewer (Concepts section) or with `contact_sheet.py`/boards. Compare seeds side by side.
- Look at: hands (five fingers), odd symmetries, invented text, that the close-up face matches the full-body ones,
  that the costume is the same in all four views.
- Fix with a new round (`-r2`) changing only what fails. Do not delete the previous one.

## Boards to show (`boards.py`)

`plan/boards.json` → `concepts/<name>.jpg`: several images in two columns with a caption ("The keeper", "The siren").
Useful for the user to approve the cast in one go and for the press kit. The viewer shows them as "Boards".

## Moving to `plan/sheets.json`

For each chosen reference, one entry (template in `templates/sheets.example.json`):

```json
"KEEPER": {"file": "shots/concepts/p01-keeper__11.png", "type": "person",
           "description": "the old lighthouse keeper from the character sheet {n} (same face, white beard, navy wool jumper, yellow oilskin coat)",
           "short": "the keeper", "sings": "man", "register": "low",
           "voice": "a deep, warm baritone voice", "pronouns": ["he", "his"]}
```

- `description`: one short sentence with **the traits the model tends to lose** (hair, main garment, the object they
  carry). `{n}` is where the image goes.
- `type`: `person`, `group` (conjugated in the plural), `creature`, `object`, `place`, `pose`. **Places and poses
  only work for the frame**: in the video the model copies them instead of using them, so `clips_jobs.py` does not
  pass them.
- `sings`/`register`/`voice`/`pronouns`: singers only (see 06).
- Without `file` (`null`): a reusable description with no image, for example the light of a stretch ("Blue hour just
  before sunrise..."), to keep light continuity between consecutive shots.
- `image_style` and `image_suffix`: prefix and suffix of all the frames (the interview's style "bible").

## Pitfalls

- **A sheet with a pose photo** (a real person in a posture) as a reference makes **everyone** copy the pose in the
  video (for example, both hands scratch). Use it only for the frame.
- **Place references in the video** are copied as they are (the shot becomes the photo of the place). Image only.
- A shiny golden reference (a gold object) is contagious: a stone statue carrying it carved came out in gold. Remove
  that reference from the shot (`"remove": ["OBJECT"]` in that shot's video).
- Sweat comes out as white streaks: do not ask for it.
