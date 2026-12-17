# 03 · The song: analysis, vocals, aligned lyrics and music with ACE Music

The song is the timeline of everything: each shot starts and ends at seconds of the song, actions fall on its
accents and sung shots carry the voice as a guide. This phase leaves in `analysis/` what the storyboard, the clips,
the edit and the subtitles need.

## Preparing the audio

`new_project.py <folder> --audio song.wav` copies the original (`audio/song-original.*`) and produces:
- `audio/song.wav`: 48 kHz, for editing (every edit takes the song from here);
- `audio/song.mp3`: light, for the viewer.

The paths are in `plan/project.json` → `audio`. If the user changes the mix, rename the previous one; do not overwrite it.

## 1. Signal analysis - `analyze.py`

```
python3 scripts/analyze.py            # uses "listen" from project.json
```

Writes `analysis/analysis.json`, `analysis/REPORT.md` and `analysis/view-*.png` (waveform + RMS + spectrogram in
30 s stretches and a global view with the sections numbered). Librosa only (no ML models):

- **Tempo and beats** (`tempo.global_bpm`, `beats_s`): mean between the first and the last beat; if it comes out at
  120.9 BPM, it is a nominal tempo of 121 or 120 with slight irregularity.
- **Meter** (`meter.estimated`, `bar_starts_s`, `bar_duration_s`).
- **Sections**: agglomerative clustering of features, with boundaries snapped to the bar. The labels are automatic
  ("full climax", "soft / intimate passage"): **check them by listening** and write the right ones (intro, verse,
  chorus...) in `plan/project.json` → `song.sections`, with `who` sings if you know it.
- **Strong accents** (`strong_accents`): orchestra hits, entrances. They are the places to cut or to put an action
  ("a drum hit" = one gesture, not a continuous pulse). The important ones go to `song.markers` (they show in the
  viewer as diamonds).
- **Silences and ending**: where the sound starts and ends, gaps below -45 dB, whether it ends on a fade.

Copy into `project.json` → `song`: `duration` (`duration_s`), `bar` (`{"start": first downbeat, "duration":
bar_duration_s, "bpm": global_bpm}`), `sections` and `markers`. The viewer and the edit read it from there.

## 2. Isolated vocals - `vocals.py separate`

```
python3 scripts/vocals.py separate [--cpu]
```

Demucs `htdemucs_ft --two-stems vocals` → `audio/vocals.wav` (voice only) and `audio/instrumental.wav`. With `--cpu`
it takes a few minutes and does not compete with ComfyUI. The isolated vocals are used for:
- aligning the lyrics (below);
- the **audio guide** of each sung shot (see 06): the piece of vocals of the shot is passed to H3 so the mouth follows
  the song;
- knowing who sings (pitch).

## 3. Aligned lyrics and who sings - `vocals.py align`

```
python3 scripts/vocals.py align --lyrics plan/lyrics.txt --language en --names man,woman [--windows plan/vocal-windows.json]
```

Forced alignment with stable-ts + faster-whisper (`large-v3`) of the known lyrics over the isolated vocals; it
refines the start and end of each verse with the vocal energy (every 50 ms) and decides who sings by pitch (pyin):
below 265 Hz the first voice (`man`), between 295 and 560 Hz the second (`woman`), a mix of both = `both`, and what is
not known = `unsure`. A stable pitch above 560 Hz is usually a synthesizer in the vocal track, not a person. Adjust
with `--low` and `--high` if the voices are different (two men, a child's voice...).

**Windows per section** (`--windows`): in songs with choirs, echoes or long intros, aligning the whole song fails.
Write `[{"name": "verse1", "window": [20.0, 34.5], "lines": ["...", "..."]}, ...]` with the part of the lyrics of
each section and its approximate window (from the analysis): much more reliable.

Output `analysis/lyrics-aligned.json`:

```json
{"verses": [{"section": "verse1", "n": 1, "lyric_text": "...", "start": 20.31, "end": 22.9,
             "who": "man", "confidence": 0.9, "median_f0": 140.2,
             "words": [{"word": "...", "start": 20.31, "end": 20.6}, ...]}, ...],
 "vocals_without_lyrics": [{"start": ..., "end": ..., "median_f0": ..., "description": "..."}],
 "stretches_without_vocals": [{"start": ..., "end": ...}]}
```

and `analysis/LYRICS.md` (a table to review). **Review it**: the alignment fails on held syllables, shouts, choirs and
when the written lyrics do not match what is sung. Fix by hand the times that are wrong (the viewer shows the lyrics
over the waveform: it is the quick way to see it). The `who` names must match the `"sings"` of the sheets (see 04) so
the singing is split correctly between characters.

## 4. Subtitles - `vocals.py subtitles`

```
python3 scripts/vocals.py subtitles --format srt                # analysis/lyrics.srt
python3 scripts/vocals.py subtitles --format vtt --offset 4.0   # if a 4 s logo goes in front
```

One verse per block, held for 0.6 s after it is sung without overlapping the next. To upload as a subtitle track to
YouTube (better than burning them into the master) or for the social clips (there they are burned in with
`social_clip.py --lyrics`). `--offset` adds seconds if the published video has something in front of the song (the
studio logo).

## 5. Creating or redoing music with ACE Music

For: the whole song if the user only has lyrics; a short version for the trailer; an intro or tail; variations.
`music.py` launches variants with the `acemusic` command line (see 01 to install it):

```
python3 scripts/gpu.py run --service acemusic --for "trailer music" -- \
    python3 scripts/music.py plan/trailer-music.json audio/trailer
```

Variants file (`templates/music.example.json`): `style` (in English: genre, instruments, mood, "final hit"),
`lyrics` with section tags (`[Verse]`, `[Chorus]`, `[Instrumental]`), `seed`, and optionally `duration`, `cover`,
`retake`/`at`.

What was learned (and holds by default):
- **Do not fix the duration** unless essential. With `--duration` the piece is cut mid-phrase; without it, ACE Music
  really closes the piece (it lasts 30-150 s). Then it is shortened with `music_trim.py`, which keeps the real
  beginning and ending and splices on a hit:
  `python3 scripts/music_trim.py in.wav out.wav --duration 22 --cut-between 9,13`.
- **Hand-pasted mixes show.** If pieces must be joined, make the demo and pass it through `cover`: ACE Music
  reinterprets it in a single take and it sounds like one piece.
- **Batches of about 10 variants**, not 40: listening is the slow part. Send the user only the ones that **end well**
  (in silence or on a final hit), each with one sentence on what distinguishes it.
- `retake` redoes from a second on, keeping what came before (fix an ending without losing a good beginning).
- For the trailer, the original song's style works well as a starting point (the example used "Orchestral epic nordic
  chorus").
- Other useful commands: `acemusic list --json` (library), `acemusic show <id>`, `acemusic export <id> -o x
  --score-format abc|midi|musicxml` (a score of what was generated, for a musician).

**Before ACE, free ComfyUI's VRAM**; afterwards, `acemusic service stop` (they do not fit together in 24 GB).

## 6. Checking tools

- `sync_check.py <clip.mp4> <guide.wav> <prefix> [boxes.json]`: correlation between the mouth opening (dark pixels in
  a box) and the vocal envelope, with offsets of ±6 frames. It helps compare takes of a sung shot; the eye (and the
  user's ear) has the last word.
- `frames.py <clip.mp4> <folder> [--mouth montage.jpg boxes.json]`: 8 frames spread over the clip and, optionally,
  a strip with the mouth enlarged.

## Reference timings

Analysis: ~1 min. Demucs on CPU: 3-6 min. Alignment with large-v3: 2-10 min (CPU) depending on windows. ACE Music:
tens of seconds per piece with the GPU free.
