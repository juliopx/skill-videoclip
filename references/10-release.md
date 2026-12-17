# 10 · Release: title, logo, trailer, clips, covers, deliveries and publishing

With the edit approved, what remains is everything needed to **publish**: the title, the studio logo in front, the
trailer, the social clips, the covers for each format, the encoded copies for each site, the subtitles, the
publication texts and the synthetic-content declaration. Use the checklist at the end.

Platform figures (durations, safe zones, bitrates) **change**: they are given here as guidance; before publishing,
check them in each platform's official help (the public pages can be read) and tell the user.

## 1. The 3D title

What worked: the title **inside a shot**, as a real object of the world, at the end of the video. Flat overlaid titles
were dropped as tacky.

- Frame with H3-Image: the title written in the landscape ("eight colossal ancient monuments … spell the single word
  "TITLE" in massive classical Roman capitals of weathered grey rock…"). H3 writes short words in capitals well if you
  ask for **"the single word "…""** and say how many letters or pieces there are. Several seeds: check letter by
  letter.
- Video: a drone aerial pulling away slowly; in the shot's `card` field, instead of "No text…", "The only text is the
  title "…" carved in the stone; no other text" (otherwise the model invents letters elsewhere).
- Covers and social logos need the title **on black**: generate the same idea on a pure black background
  (`cover_logo.py` cuts it out by brightness) or use the flat golden lettering of `title.py` (covers and cards, not
  the video).
- Vertical version of the title: a shot of its own filmed vertically (`own` in `vertical.json`, see 09). It is also the
  outro of the short clips.

## 2. Studio logo (*ident*)

If the user has a logo or a channel, a 3-5 s *ident* in front of the music video (and the trailer) gives it a premiere
look.

1. Final logo image with H3-Image on **pure black**, with their logo or mascot as reference (`refs`): "Cinematic film
   studio production logo, photorealistic 3D render with real materials… on a pure black background…, the studio name
   in brushed silver letters". Several seeds; the name has to come out perfect.
2. Video **that ends** on that image: `"last_frame"` in the shot (`[keyframe completion]` mode with no first frame):
   "out of the darkness, glowing motes of light gather into … and the name appears under it with a sweep of light,
   while the camera pushes in slowly". Here the camera push does work well.
3. `studio_logo_fit.py logo.mp4` fits it without cropping the name into the widescreen frame (2560×1072) and the
   vertical one (1080×1920), with faded edges.
4. `final_with_logo.py final.mp4 logo-wide.mp4 music-video-with-logo.mp4` pastes it in front without re-encoding the
   music video (the logo's sound lowered 8 dB, or `--no-sound`). **Watch the subtitles**: everything moves 4-5 s later;
   export them with `vocals.py subtitles --offset <seconds of the logo>`.

## 3. Trailer (about 20 s, horizontal and vertical)

`plan/trailer.json` (template in `templates/trailer.example.json`): free cuts in the order you say, with other music
(03: a short ACE Music piece in the song's style, trimmed with `music_trim.py`).

```
python3 scripts/trailer.py edit/trailer/trailer.mp4 [--preview]
python3 scripts/trailer.py edit/trailer/trailer-vertical.mp4 --vertical [--preview]
```

- Cuts: `{"shot", "in", "duration"}` (reuses the framing of `edit.json`; in vertical, that of `vertical.json`),
  `{"black"}`, `{"card": "LINE|LINE"}` (gold on black), `{"image"/"image_v"}` (the 3D title),
  `{"video"/"video_v"}` (the animated logo). `"fade_in"`/`"fade_out"`: fades.
- Structure that worked: the logo → 3-5 of the best shots (aerials, the gag without spoiling the ending) cut to the
  music's hits → the 3D title → **the premiere date**. Without the singers singing (their voice is not heard).
- `"call": 2.5` adds "FULL MUSIC VIDEO ON YOUTUBE" at the end (for the social trailer, **after** the premiere). The
  text comes from `text.call` in `plan/project.json`.

## 4. Short clips for Shorts, Reels and TikTok

15-40 s stretches of the best moments (a chorus, the gag), vertical at 1080×1920, with:
- **logo at the top** (the title's golden lettering) throughout the clip, until the closing title comes in;
- **lyrics** verse by verse in the bottom third (centre at 77.5% of the height);
- at the end, the **vertical title** with the music fading out;
- in the "social" version, the line **"FULL MUSIC VIDEO ON YOUTUBE"** under the logo; in the **Shorts** one, **without
  it** (the Short is already on YouTube and links to the video with the "related video" button).

```
python3 scripts/short_clip.py chorus-1 --preview     # recipe in plan/short-clips.json
python3 scripts/short_clip.py chorus-1               # final: clip-chorus-1-shorts.mp4 and -social.mp4
```

Internally: `vertical_edit.py --only a,b --tail N --outro <vertical title>` and then `social_clip.py` with `--lyrics`,
`--logo-until` and `--call` (or `--no-call`). You can call them by hand for odd cases (`--call-text` changes the
phrase).

**Choosing the stretch**: it should start on a whole phrase (or a hit) and end when **the last syllable finishes**:
the final syllable often falls in the next shot, which is why `tail` exists. If it ends without a title, it ends on a
pause in the song with a very short fade (0.05-0.15 s): a long one eats the syllable.

### Safe zones (1080×1920, indicative)

The apps cover the top with the bar (account, "Following/For you", search), the bottom with the post text, the music
and the name (≈ the lower 20-25%), and the right with the buttons (≈ 120-150 px). Therefore:
- logo and call **at the top but below the bar** (centres at 10.5% and 16% of the height);
- lyrics in the **bottom third but above** the app's texts (77.5%);
- nothing important against the right edge; the shot's action in the centre.

Check with a screenshot of the real app (or its safe-zone template) before publishing the first one.

### Durations (indicative; check them)

| Site | Format | Duration |
|---|---|---|
| YouTube Shorts | vertical or square | up to 3 min |
| Instagram Reels | 9:16 | up to 3 min inside the app |
| TikTok | 9:16 | up to 10 min when uploading a video |
| Instagram/Facebook feed | 4:5 (1080×1350) or 1:1 | — |

`deliveries.py review clip.mp4` warns if a copy goes over (`LIMITS` table in the script; update it if they change).

## 5. Full vertical with lyrics

```
python3 scripts/vertical_edit.py edit/vertical/vertical.mp4
python3 scripts/social_clip.py edit/vertical/vertical.mp4 deliveries/vertical-lyrics.mp4 --full --lyrics 0 --final-youtube 4
```

`--full`: no logo at the top, each verse removed at most 1 s after it is sung. `--final-youtube 4`: 4 s end card on
black (golden title, "WATCH IT ON YOUTUBE" with the red button, `Search "<title>"`), to upload it to networks that
do not allow links.

## 6. Covers and thumbnails

| For | Size | How |
|---|---|---|
| YouTube thumbnail | 1280×720 (or 1920×1080), JPG < 2 MB | `cover.py` (golden title over a 2K frame) or `cover_logo.py` (scene + cut-out 3D logo) |
| Vertical cover (Reels/TikTok/stories) | 1080×1920 | `cover.py … --size 1080x1920` or `cover_trailer.py --size 1080x1920` |
| Square / 4:5 | 1080×1080 / 1080×1350 | `cover.py --size 1080x1080` |
| Trailer thumbnail | 1920×1080 | `cover_trailer.py frame.png out.jpg --lines "TRAILER:0.13\|PREMIERES JANUARY 1:0.05"` |
| Premiere card (date) | 1920×1080 and 1080×1920 | `cover_trailer.py` with `--lines "PREMIERE:0.12\|JANUARY 1 · 8 PM:0.05"` |
| Single cover (audio platforms) | 3000×3000 | `cover.py --size 3000x3000` over an upscaled frame or a square H3 image |

- Frame: take one from the 2K clip (`ffmpeg -ss <s> -i shots/final/p07.mp4 -frames:v 1 f.png`) or generate a new H3
  image, designed as a cover (the character looking at the camera, room for the title).
- Look at it **small** (as people will see it in the list): `--crop cx,cy,zoom` to bring the face closer; the title big
  and with the background darkened underneath.
- Make 2-3 options and let the user choose.

## 7. Delivery copies — `deliveries.py`

```
python3 scripts/deliveries.py youtube edit/final-with-logo.mp4 deliveries/youtube-2k.mp4
python3 scripts/deliveries.py 4k      edit/final-with-logo.mp4 deliveries/youtube-4k.mp4
python3 scripts/deliveries.py social  edit/vertical/clip-x-social.mp4 deliveries/clip-x-social.mp4
python3 scripts/deliveries.py light   edit/final-with-logo.mp4 deliveries/music-video-light.mp4 --mb 25
python3 scripts/deliveries.py review  deliveries/youtube-4k.mp4
```

| Copy | Settings |
|---|---|
| `youtube` | H.264 high, CRF 16, preset slow, half-second GOP, 2 B-frames, BT.709, AAC 384 kb/s 48 kHz, `faststart`. This is what YouTube recommends for uploads. |
| `4k` | The 2K master upscaled to 3840 wide. YouTube gives more bitrate (and a better codec) to what is uploaded in 4K: it looks better than 2K as is. For YouTube only. |
| `social` | 1080 wide, CRF 18 capped at 12 Mb/s, AAC 256 kb/s. The apps recompress: give them quality to spare. |
| `light` | Two passes at the rate that fits in `--mb` (25 MB by default), 1280 wide, AAC 128 kb/s. For sending by messaging (many apps recompress or reject anything over ~30 MB). |

All: yuv420p, BT.709, `faststart`, stereo AAC audio at 48 kHz. **They never overwrite an output that exists.**
Also keep the **uncompressed master** (the `final.mp4` from `final_edit.py`, CRF 15) in `deliveries/`: it is the
source for any future copy.

## 8. Subtitles

`vocals.py subtitles --format srt` (or `vtt`), with `--offset` if the logo goes in front. Upload them to YouTube as a
subtitle track in the song's language (people turn them on if they want; the master stays clean). Check the file in
the player first: a misaligned verse is very noticeable. Translations: the same .srt with the translated text.

## 9. Publication texts (YouTube)

Template (fill it in with the user; nothing invented):

```
Title:        <Artist> - <Song> (Official Music Video)
Description:
  <One or two sentences that tell the video without spoiling the ending.>

  Music: <author(s)>. <"Music created with ACE Music" if it was generated that way.>
  Video: <who>. Images and animation generated with MiniMax H3 in ComfyUI <and whatever was done by hand>.

  Lyrics:
  <only if the user wants and they are theirs>

  <Links: audio platforms, socials, website.>
  #<genre> #musicvideo #<artist>
Tags:         artist, song, genre, language…
Thumbnail:    cover 1280×720
Subtitles:    lyrics.srt (song language)
End screen and cards: the trailer or the next video; subscribe.
```

- **Licences**: check with the user what the licences of the models used require (attribution, commercial use) and put
  it in the description if needed.
- **Scheduled premiere** (YouTube "Premiere"): upload in advance, schedule date and time, share the premiere link with
  the trailer and the date card; on premiere day, the short clips with the call.

## 10. Declaring AI-generated content

Platforms ask you to mark **realistic** content created or altered with AI (people, places or events that look real).
A photorealistic music video generated with H3 qualifies:
- **YouTube**: when uploading, in "Details", the question about **altered or synthetic content**: tick "Yes".
- **TikTok**: in the post options, the **AI-generated content** switch.
- **Instagram/Facebook**: the **"AI info"** label when publishing.
Also say it in the description. Not marking it can lead the platform to add the label itself or limit the video.
The exact option names change: check them when uploading.

## Release checklist

- [ ] Horizontal master (2.39:1 or 16:9) at 2K, with logo in front, uncompressed, in `deliveries/`.
- [ ] YouTube 4K (or 2K) copy with `deliveries.py`; `review` with no warnings.
- [ ] .srt/.vtt subtitles with the logo offset, checked.
- [ ] 1280×720 thumbnail (2-3 options, chosen by the user) and vertical cover.
- [ ] Horizontal and vertical trailer, with the date; its thumbnail.
- [ ] Premiere cards (horizontal and vertical).
- [ ] Full vertical (with lyrics and end card if it goes to networks without links).
- [ ] Short clips: Shorts version (no call) and social version (with call), checked in the app (safe zones).
- [ ] Square or 4:5 if it goes to the feed.
- [ ] Light copy (~25 MB) to send to friends or press.
- [ ] Title, description, tags, credits and licences.
- [ ] Synthetic content declared on each platform.
- [ ] Scheduled premiere (if wanted) and a calendar for publishing the clips.
- [ ] Everything in `deliveries/` with clear names; the user knows where each thing is.
