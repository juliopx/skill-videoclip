# Complex shots: multi-step gags and "impossible" effects

For any shot the model does not solve in one go: an object crossing two spaces (portals, mirrors, screens), a
multi-step action in a few seconds of music, hand gestures, a magic effect, object continuity across several shots.
The method is general; the worked example is **the wizard with two portals** from the reference project (a comic
Nordic-fantasy song).

## The example case

**The gag.** An old wizard, in his tower, cannot stand an itch. He draws an orange portal in the air in front of him
and, with a stroke of his staff, lights a blue one behind his back. He glances back, smiles, puts his arm into the
orange one and his own hand comes out of the blue one, right at his backside, and scratches with relief (the user's
idea: "like in the video game Portal"). It sits on the chorus, with a strong rhythm.

**How it ended up** (5.17 s clips trimmed to the gap the music gives):

| Shot | What it shows | Gap | Duration | Edit |
|---|---|---|---|---|
| p47 | Creates the two portals, looks back and smiles | 94.44-96.90 s | 2.46 s | `in` 0.5, `speed` 1.7 |
| p47b | Detail: the hand sinks into the orange portal | 96.90-97.63 s | 0.73 s | `in` 1.2, `speed` 2 |
| p48 | Wide: arm in the orange, hand coming out of the blue and scratching | 97.63-98.85 s | 1.22 s | `in` 2.5, `speed` 1 |

Also generated: a detail of the hand coming out of the blue portal (discarded) and a plan B (the staff levitates and
scratches him by itself while he reads).

**Why it was hard** (and why any similar shot will be):
1. **A continuous object crosses two spaces.** The arm that goes into one portal is the same one that comes out of the
   other: same skin, same sleeve, and **the length that disappears in front is the length that appears behind**. The
   model has no notion of conserving lengths.
2. **Hands doing something specific** (scratching): in a still image they come out backwards or deformed.
3. **Left and right**: the model confuses which hand holds the staff; in profile, the staff "changes hands".
4. **Several steps in under 4 s**: create, put in, come out, scratch and react, in a gap that at first was 1.9 s.
5. **Framing**: clip in 16:9, edit in 2.39:1 and then 9:16; hat, two portals and hand do not fit at once.
6. **Music**: the shot ends on a sung word that links to the next cut.

## How it got there (summary of the rounds)

1. The agent's first idea: the staff levitates and scratches while the wizard reads. It worked in video → it stayed as
   **plan B**.
2. The user proposes the portals and asks **not to delete** the earlier idea in case the portals do not work.
3. Golden portal (the same portal in front and behind): stable, but the hand scratched too high (the lower back).
4. Orange portal in front / blue behind, oval, hand lower: chosen.
5. **Rejection: the sleeve.** A bare forearm went into the orange one and came out with a sleeve from the blue one. It
   was redone with the sleeve pushed up to the elbow and "no fabric" in the blue one.
6. **Rejection: the length.** Only the hand went into the orange one and up to the elbow came out of the blue one. The
   user sets the rule ("what does not go in is what has to come out") and the **ladder**: (1) improve the single
   shot; (2) if not, split it into details; (3) if nothing turns out well, keep the current one, which "is
   acceptable". It was redone with the blue portal a hand's breadth from his backside and the figure "about twenty
   centimetres of arm".
7. **The set-up is missing.** The user asks for the scene where he creates the portal and four shots (creates / puts
   the hand in / comes out the other side / wide). A filler shot (a repeated orchestra) was replaced and half a second
   was taken from the previous shot.
8. **Continuity**: the staff changed hands between the creation and the wide. The creation was redone in strict
   profile with "arm nearest to the camera / far hand".
9. Edit with music: four shots in ~4.5 s, three sped up almost ×2. The user removes the detail of the hand coming out
   of the blue portal (it was redundant: the wide already tells it) and asks to **keep the wizard's smile** as he
   realises what he is about to do; the edit cut it right before. The creation shot was lengthened to end on the
   smile.
10. Afterwards: 2K (07), widescreen framing with pan and smooth zoom (08), vertical with keys (09) and a social clip
    (10).

## Principles (valid for any complex shot)

1. **Do not ask the model to demonstrate a physical relation it does not understand.** Conserved length, an object
   crossing, left or right hand: reduce it to **one concrete, measurable sentence, repeated in positive and
   negative**, and check it in the image before spending a clip.
2. **Image first, video after.** Solve the composition in the frame (20-35 s per image, several seeds) and only
   generate the clip (4-5 min) from the image that already complies.
3. **The frame is the instant before the gesture** (or the key instant). The video performs the movement. Hands
   mid-action come out wrong in a still image: relaxed arm in the image, gesture in the video text.
4. **Split the action into detail shots** when one shot cannot show at once two extremes that must match. The single
   shot stays in reserve.
5. **The edit is a generation tool**: in-point, speed, crop, pan, zoom and order fix what the model does not do,
   without regenerating.
6. **Always a plan B** (nothing is deleted; discards stay marked).
7. **One correction per round, shown in context** (with music and neighbouring shots), not the loose clip.

## Methods

### 1. Multi-beat gag

**When**: the punchline needs set-up (creating the portals before using them).
**How**: set-up → action → punchline (here: creates → puts the hand in → wide). Take the gap from a filler shot and by
trimming the neighbour; align the cuts with the beats (`analysis.json`).
**Example**: 3.8 s → first four shots (1.5/0.7/0.7/1.5 s) → finally three (2.46/0.73/1.22 s).
**Pitfall**: with four shots in 4.5 s, three at ×2, it sounded rushed. Removing the surplus shot and spreading its
time worked better than squeezing everything. Interleaved ids (`p47b`) work in all the tools; if you remove a shot,
remove it from `shots.json` too.

### 2. Preset frame + six-section video text

**When**: whenever the movement starts from an exact composition.
**How**: H3-Image image at 2688×1536 with the common style and **the character's sheet as the only reference** (place
references get copied instead of used). Ref2VA turbo video, 1344×768, 124 frames, the sheet as `<Picture 1>`/`<Subject
1>` and the frame as `<Picture 2>` (06). Details that mattered:
- "From the very first instant …" in the action (otherwise half a second of stillness and the action falls outside the
  gap).
- Camera **completely fixed** ("locked off on a tripod, with no zoom, no push-in and no cut"): in delicate gestures the
  model makes abrupt pushes; movement is added in the edit.
- "Every hand always has five normal fingers", "only one hand scratches" (with a pose photo as the video's reference,
  both hands scratched).
- No forbidden words, no sweat, "No one speaks" (the wizard does not sing: no voice guide).

### 3. Describe each end of the continuous object and fix the quantity that crosses

**When**: an arm, rope, cable or tail that goes in one place and comes out another.
**How**: the same five ideas in the image and in the video:
1. *What goes in*: "bare forearm plunged into the orange portal up to the middle of the forearm, so his wrist and hand
   have vanished inside it".
2. *What comes out = exactly what is missing*: "out of it comes exactly the part of that same arm that vanished into
   the orange portal and nothing more: only his bare hand and his bare wrist, about twenty centimetres of arm in
   total; no elbow, no long forearm, no sleeve and no fabric come out of the blue portal".
3. *The equality as a sentence*: "The length of arm that sticks out of the blue portal is exactly the same as the
   length that is missing in front".
4. *Geometry that makes it easy*: the exit portal "very close behind him, at hip height, only a hand's breadth away
   from the seat of his robe" (so a long arm is not needed).
5. *Continuity prohibitions* (video): "the hand never comes back out of the orange portal", "never an elbow", "the arm
   is one single arm passing through the portals", and tie the two ends together in time: "pumps back and forth at the
   elbow in exactly the same rhythm as the scratching hand behind him".
**Pitfall**: even so, the clip showed the fist for an instant where it should not. It was solved by **choosing the
clean window** (`in` 2.5 s). Do not demand perfection: save what is "acceptable" before improving.

### 4. Clothing and skin continuity at both ends

**How**: remove the ambiguity at each end: "the wide sleeve of his robe has slid back to the elbow leaving the forearm
bare" (entry) and "bare skin only, no sleeve ever comes out of the blue portal" (exit), the same in image and video.
**Pitfall**: in one detail, the sleeve peeked out in the last frames: cut **before the defect appears** (speed and a
short window). A general trick.

### 5. Left and right: relative to the camera

**When**: a character in profile who uses each hand for something different, spread over several shots.
**How**: "strict side view in profile, facing the right of the frame, so the camera sees the right side of his body";
"the arm nearest to the camera … is raised, pointing"; "his staff is held by his far hand … on the far side of his
body"; "he holds nothing in the hand nearest to the camera, and there is no staff behind his back". In the video: "the
staff never changes hands and stays on the far side of his body".
**Pitfall**: if a clip is already in the queue with the old image, **remove it from the queue** before it is generated
(`POST /queue {"delete": [id]}`) and relaunch it with the good one.

### 6. Detail shots with a three-rung ladder

**When**: the wide shot cannot achieve two conditions at once (seeing both ends of the arm with the right length).
**How**: ladder agreed with the user: (1) improve the wide; (2) if not, details — the hand going in / the hand coming
out / the face of relief — so that **no shot shows both ends at once** and there is no length to compare; (3) if not
that either, the earlier wide.
**Example**: detail of the hand going in (forearm and hand a hand's breadth from the orange portal, in profile, no
face) and detail of the one coming out ("only the fingers are out so far, no wrist, no arm and no sleeve"). In the end
the wide worked, the entry detail stayed and the exit one was surplus.

### 7. The reaction that makes the joke

**When**: the fun is that the character *knows* what will happen.
**How**: "He glances back over his shoulder at the blue portal, then looks at the orange one with a small, sly,
satisfied smile and begins to stretch his hand toward it" + an ambient detail ("Candle flames flutter in the gust from
the portals").
**Values**: the smile fell on frames ~90-110 of the clip. With `in` 0.5 and `speed` 1.7 (2.46 s gap = 4.18 s of clip)
the shot ends on it; at ×2 it was lost.
**Rule**: before saying "done", **check which frames fall inside the window** (in + gap × speed).

### 8. The action within the shot: in-point, speed and hits

See 08. What was applied here:
- A hit right on the cut does not read: cut a third of a second earlier and have the impact coincide with the sound.
- If the action arrives late, raise `in`; do not move the cuts.
- ×2 only if the action allows it (it shows in sparks, flames, steam).
- `reverse` serves for gestures the model does better backwards (it was used to make a logo "form" from one that falls
  apart), not for this gag.

### 9. Final quality with the recorded recipe

See 07. The 2K version repeats the approved clip exactly; it took 25-45 min per shot depending on the queue. At 2K,
background movement (fire, figures) appeared that was almost static in the fast version. Do not change the text "while
you are at it". To make background figures move that the model leaves still because of the image, rewriting is not
enough: touch the frame (so it does not fix them in a pose) or declare them subjects.

### 10. Widescreen framing: the punchline rules

All shots are generated at full height and cropped in the edit (08):
- First `lift 80` to fit the hat: **it cut the blue portal and left the hand at the edge**. −30, −45 and −60 were
  tried (−60 cut the eyes); −30 was chosen, and later a **pan `[60, -32]`**: it starts on the face and hat and goes
  down to the hand and the portal. On a 1.2 s shot the pan is fast: offer to leave it fixed.
- Portal creation: `zoom {"from": [0.5, 0.396, 1.0], "to": [0.3, 0.32, 1.2]}`: from the wide to 20% closer, towards
  the left, with both portals inside.
- A push with a shake on the staff's hit was tried, **added on the agent's initiative: rejected**. Back to the
  continuous push-in. A new device is proposed, not put on top of what was liked.

### 11. Vertical and social clip

See 09 and 10. Example values: portal creation with keys `[[0, 0.5], [0.35, 0.5], [0.75, 0.27], [1, 0.27]]` (starts
on the wizard and the orange portal and travels to the blue one); detail fixed at 0.68 (hand and orange portal); wide
fixed at 0.36 (blue portal, hand and wizard). An earlier version with a pan 0.47→0.26 cut the orange portal in the
first frame: it was seen on the **contact sheet** (`crop_review.py`), not in the video.

Social clip for that chorus (≈ 16 s + 2.25 s of title): logo at the top until the title; the YouTube call **below the
logo** (at the bottom it covered the hand, which is the punchline, and it is the apps' interface zone); lyrics in the
bottom third; vertical title with the music fading out.
**Sound pitfall**: the fade ate the last syllable (the voice links to the next chorus with no pause and the agent took
a consonant for the end of the word). Two attempts failed; the third lengthened the last shot by half a second
(`tail`) so the verse ended inside and faded afterwards. **Say that you cannot hear**: you go by the voice track and
the analysis; ask the user for the exact syllable if it fails again.

### 12. Cheap review in context

- **Frame strip** of a clip to judge sleeve, portals, hand and smile without watching the video:
  `ffmpeg -i clip.mp4 -vf "select='not(mod(n\,15))',scale=640:-2,tile=4x2" -frames:v 1 -update 1 -q:v 3 strip.jpg`.
- **Contact sheet with the seed on each candidate** (`contact_sheet.py`) to choose between seeds.
- **Edit with the block's music** and the neighbouring shots (`final_edit.py --preview --only p46,p49`) before showing
  it.
- **Measure the action in frames** (the hit frame, the smile frame), not by eye.
- The viewer with each shot's candidates and the chosen one as a hard link (11).

## What failed and the lesson

| What failed | Cause | Lesson |
|---|---|---|
| The frame with the staff throwing sparks did not "scratch" | A still image does not convey "scratching" | A body gag is checked in motion; if the hand fails, try an object that makes the gesture |
| Sleeve at one end and skin at the other | Ambiguous text | Describe each end; the same rule in image and video |
| More arm came out than went in | No quantity | A figure ("about 20 cm"), exit portal close, the equality as a sentence |
| The staff changes hands between shots | "Left/right" | "Nearest to the camera / far" and strict profile |
| Hand too high | Exit portal at waist height | Portal at hip height, hand "well below the waist" |
| Hat cut off; portal and hand at the edge in 2.39:1 | Framing designed around the head | The gag's punchline rules; pan or smooth zoom |
| Push with a shake | Initiative nobody asked for | Propose; do not add |
| Final syllable cut in the clip | Fade over a consonant | Let the word finish; say that you cannot hear |
| Redundant detail | The wide already told it | Remove it and spread its time |
| Hours promised that were not kept | FIFO queue with model switches | Look at the queue before promising |
| A clip launched with the uncorrected image | Race between image and clip | Remove the job from the queue before it reads the old image |

## Rules the user left (valid for other projects)

1. Show the block with music and the neighbouring shots before calling a shot good.
2. The gag's punchline outranks everything else in the framing.
3. Camera movements smooth and in a single direction; pushes and shakes only if asked for.
4. Every correction is applied and shown; what was not asked for is not changed.
5. What is liked is protected (the smile); what is discarded is kept but not edited in.
6. The technical side is decided by the agent; the product side (whether there is a portal, whether a shot is redone),
   by the user.

## Step-by-step recipe

1. **Idea → minimal check**: one image with the essentials (the two portals and the arm), 3 seeds.
2. **Concrete rejections → concrete text** (sleeve, length, hand).
3. **From the single shot to 3-4 shots** when it has to narrate; replace a filler and trim the neighbour.
4. **Each shot with its frame** (the instant before), its six-section text, fixed camera and its own seed.
5. **Continuity** between shots: strict profile, near/far hand, the object in the same hand.
6. **Edit window** measured in frames (the action, the reaction).
7. **Edit with music** and show; correct; keep the plan B.
8. **2K** with the recorded recipe.
9. **Frame** the widescreen and the vertical (vertical pan, smooth zoom, horizontal keys).
10. **Close the social clip**: whole word, fade after, title, logo and call.

## Checklist for planning a complex shot

**Design**
- [ ] Does it fit in 2-4 shots? What is the set-up and what is the punchline? Is there room in the music for both?
- [ ] Which two ends must not be seen at once? Detail plan and plan B noted from the start.
- [ ] What is conserved between shots (hand, object, clothing, camera side)? Rule in positive and negative.
- [ ] Can the frame avoid the hand in action (the instant before)? Can an object make the gesture?

**Generation**
- [ ] One frame per shot, 3 seeds, compared on a contact sheet.
- [ ] Six sections, "from the very first instant", fixed camera, "no one speaks", five fingers, no forbidden words.
- [ ] Concrete quantities and distances; "nothing more", "never".
- [ ] New seed per version; look at the queue before promising a time.
- [ ] Do not launch a clip until its frame is chosen.

**Edit**
- [ ] `in`/`speed` measured in frames; the key gesture inside.
- [ ] Hits: the action a third of a second before the cut.
- [ ] Widescreen: the punchline inside in every frame; fixed or smooth pan.
- [ ] Vertical: keys per shot; check the first and last frame of each pan.
- [ ] Short clips: the whole word, fade after, texts outside the action and the interface.

**Quality and habits**
- [ ] Decide in fast; repeat in 2K with the recipe; reserve 30-45 min per shot.
- [ ] Nothing is deleted; one correction per round, in context; new effects are proposed.
