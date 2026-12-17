# 07 · Fast first, then 2K

Everything is decided with the fast clips (1344×768, 4-step turbo, ~4-5 min). Once the edit is approved, each shot is
**repeated exactly** (same graph, same seed, same images and guide) and a second pass is added on the latent upscaled
to 2560×1440. The 2K is therefore the same clip the user approved, with more detail.

## Why this way

- Generating directly at 2K costs ~30 min per shot: impossible to iterate.
- A "high quality" pass (20 steps, `res_multistep`, no turbo) at 2K took 44 min per shot and **did not look better**
  than fast + 2K. It is not worth it.
- At 2K, movement appears that was almost static in the fast version (fire, background people): usually an
  improvement.

## How

```
python3 scripts/final_jobs.py                    # plan/final-jobs.json, one recipe per shot
python3 scripts/final_run.py                     # shot by shot, each in its own GPU turn (gpu.py)
python3 scripts/final_preview.py                 # edits the new 2K shots with music to show them
```

**`final_jobs.py`** does not rebuild the prompt: it reads the recipe ComfyUI recorded **inside the chosen mp4**
(`ffprobe … format_tags=prompt`), locates each image by its SHA-256 hash in `shots/concepts` and `shots/storyboard`,
checks that the audio guide did not change, rebuilds the graph with `h3.py` and verifies it is identical to the
recorded one. Then it adds `"upscale": [2560, 1440]` (the `"final"` of `project.json`). If anything does not match, it
says so and writes nothing. The name carries a hash of the recipe: `shots/final/<id>-<hash>__<seed>.mp4`; if the shot
changes clip, a different file comes out and the previous one is kept.

**Second pass** (in `h3.py`, nodes 30-35): `LatentUpscaleModelLoader` + `MiniMaxH3LatentUpscaleWithModel` upscale the
latent, and a short second sampling with `ManualSigmas "0.8, 0.6316, 0.3158, 0.0"` (three steps from 0.8, same model
with the turbo LoRA, same sampler and the same guides) refines it. Optional: `"sigmas2"`, `"seed2"` (default seed + 1).

**`final_run.py`** recomputes `final-jobs.json` before each shot (if the user changes a chosen clip in the meantime,
only that one is redone), launches them one by one with `gpu.py run`, links `shots/final/<id>.mp4` to the current one,
logs to `shots/final/run.log` and updates the "final" phase of `viewer/status.json`. You can interrupt and relaunch
it (it skips what is done). Controls:
- `shots/final/PAUSE` (empty file): stops before the next shot.
- `shots/final/DEFERRED.txt`: ids left for the end (shots that may be redone).
- Two failures in a row on a shot: it skips it and says so at the end.

## Timings and VRAM

| | RTX 3090 24 GB |
|---|---|
| Fast, 124 frames | 238-273 s |
| Fast + 2K, 124 frames | ~30-31 min (25-45 depending on the queue) |
| 66 shots at 2K | ~33 h (spread over nights; tell the user the GPU will be busy) |

With less VRAM (untested): lower `"final"` in `project.json` (for example `[1920, 1080]`) or use the smaller models
(01). Try one shot before launching them all.

## Known 2K defects and their fixes

- **The first frames come out deformed**: frame 0 is the guide with its own aspect (7:4) and the rest is the latent
  stretched to 16:9; frames 0-1 look up to 2% taller and the image "shrinks" at the start. The edits skip the first 3
  frames (2 on sung shots, so the mouth does not drift): `skip_start` and `skip_start_sung` in `project.json`. A
  root-cause fix is **untested**: upscale to a 7:4 size (2688×1536 or 2464×1408) instead of 2560×1440.
- **Red grid or a bright pattern** in some area at 2K (rare): covered with the upscaled fast take, only in that area,
  with a blurred mask. With ffmpeg: scale the fast clip to 2560×1440 and `overlay` it using `alphamerge` of a PNG mask
  that is white where the defect is (Gaussian-blurred edges). Save the result under another name and link it as
  `shots/final/<id>.mp4`; note the patch in the log.
- A 2K shot that does not convince: redo the fast clip (new seed), choose it and relaunch: only that one is
  regenerated.

## Showing the 2K

`final_preview.py` edits the stretches of new 2K shots with music (`shots/final/previews/final-p07-p12.mp4`, CRF 18 so
they stay small) and records what has been shown. `--wait` waits until there is something new. The full 2K edit:
`final_edit.py edit/final.mp4` (08), which refuses if any shot is missing or is not the chosen clip's.

## Pitfalls

- Do not change the prompt "while you are at it" before the 2K: it breaks equality with the approved clip (and
  `final_jobs.py` detects it as a different recipe).
- The ComfyUI queue is FIFO and switching between image and video costs time: look at the queue before promising a
  time.
- A batch that is already loaded does not see your later changes to the JSON. `final_run.py` avoids this by launching
  one at a time.
