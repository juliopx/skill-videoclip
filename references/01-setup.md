# 01 · Setup on a clean PC

Goal: get, on a PC with a good NVIDIA GPU and nothing else installed, **ComfyUI with MiniMax H3** (image and video),
**ACE Music** (music), **ffmpeg** and a **Python** with the analysis libraries. All local: no cloud and no paid
account needed.

Go step by step and check each one before continuing. Ask the user for what only they can do (install the driver,
accept licences, reboot). Write down the paths and the URL in the skill's `user.md` and `config.json`.

Before installing anything, read [Licences and EU-usable alternatives](#licences-and-eu-usable-alternatives): ask
where the user lives and whether the use is commercial.

## What machine is needed

| Part | Reasonable minimum | Tested | Notes |
|---|---|---|---|
| GPU | NVIDIA 16 GB (with the smaller models) | RTX 3090 24 GB | H3 is huge; with 24 GB it just fits with int8 and `--reserve-vram`. AMD/Intel: untested. |
| RAM | 64 GB | 64 GB | Models are offloaded to RAM when switching from image to video; with 32 GB it swaps a lot. |
| Disk | 150 GB free on an SSD | - | H3 models ≈ 100 GB, ACE Music ≈ 13 GB, each project 20-60 GB. |
| System | Windows 10/11 or Linux | Windows 11 | **macOS does not work** for the video models (no CUDA). It can do the edit, the analysis and the viewer. |

It can be split: the GPU in one PC (Windows or Linux) and the edit, the viewer and the scripts in another (even a Mac),
talking to ComfyUI over the home network (`http://192.168.1.x:8188`). Then start ComfyUI with `--listen 0.0.0.0`
and **do not expose it to the internet**: it has no authentication.

## Licences and EU-usable alternatives

Do this before downloading anything. Ask the user (one question at a time): **where do you live, and is the use
commercial (monetised channel, client work, sale)?** Then check each model's licence on its model card, not only
here. Everything below comes from secondary sources (web research, 2026-12-17): **verify the licence text on the
model card before use.** This is not legal advice.

**MiniMax H3 is not usable in the EU.** The *MiniMax H3 Community License* (dated 2026-08-02) and the one of
H3-Image (Nov 2026) define an "Applicable Territory" that excludes the European Union, the United Kingdom, South
Korea and the United States; using the weights locally there needs separate authorisation from MiniMax. The weights
download without a gate, so nothing technical stops you: the licence does. MiniMax's hosted API is reported to stay
available globally.

**None of the alternatives below is wired into the scripts.** `h3.py` builds MiniMax H3 graphs only (and
`storyboard_jobs.py`, `clips_jobs.py` and `final_jobs.py` write jobs in its schema). Switching to another model means
writing new ComfyUI workflows (and a client or job format for them); the rest of the skill (interview, analysis,
storyboard planning, edit, vertical, release) does not depend on the model.

| Need | Candidate | Licence (as reported) | Notes |
|---|---|---|---|
| Video | Wan 2.2 (A14B text/image-to-video; TI2V-5B) | Apache-2.0 | TI2V-5B fits ~8 GB with offloading; native in ComfyUI |
| Video + lipsync | Wan2.2-S2V-14B (speech-to-video), Wan2.2-Animate-14B | Apache-2.0 | S2V: audio-driven lip sync, 480p/720p |
| Video + audio | Kandinsky 6.0 Video (3B Lite, 29B Pro; Oct 2026) | MIT (reported) | video with synced audio and lip sync; companion Kandinsky S2V 1.0: licence unconfirmed |
| Video + audio | LTX-2.5 (Lightricks) | LTX-2.x Community License, amended 2026-11-11 | free, commercial included, for organisations under USD 10 M annual revenue (counted group-wide), paid above; no territorial exclusion reported; joint audio+video, ComfyUI nodes |
| Lip sync | InfiniteTalk | Apache-2.0 | built on Wan 2.1 14B; long audio-driven clips with body motion |
| Lip sync | LatentSync 1.6 | Apache-2.0 code, OpenRAIL++ weights (commercial use allowed) | ~18 GB VRAM; replaces the mouth on an existing clip |
| Lip sync | MuseTalk | MIT code | check the bundled third-party weights |
| Images (concepts, sheets, first frames) | Qwen-Image-2512 | Apache-2.0 | |
| Images | Z-Image Turbo | Apache-2.0 | 6B, 8 steps, fits 16 GB |
| Images | FLUX.2 [klein] 4B | Apache-2.0 | FLUX.2 [dev] is non-commercial |
| Images | MOSS-Image (Oct 2026) | Apache-2.0 (reported) | verify |
| Music | ACE-Step 1.5 | MIT (code and weights) | the model card says the training data is licensed / royalty-free / synthetic and the output is usable commercially |
| Music | ACE-Step v1 3.5B | Apache-2.0 | |

No territorial limits are reported for the music models above, so they are fine in the EU. Other open music models to
check: YuE, DiffRhythm 2, SongBloom (licences unconfirmed).

Avoid:
- **HunyuanVideo 1.5** in the EU: its licence excludes the EU, UK and South Korea.
- **Wav2Lip** for commercial work: non-commercial licence.

**Suggested EU stack** (once each licence is verified): images with Qwen-Image or Z-Image Turbo; video with Wan 2.2
(or LTX-2.5 under the revenue threshold, or Kandinsky 6.0 once verified); singing and lip sync with Wan2.2-S2V or
InfiniteTalk, or LatentSync over a generated clip; music with ACE-Step 1.5 (ACE-Step is the licence-checked music
option here; the ACE Music program described in section 6 has its own licence, so check that one too).

Also, the EU AI Act asks that synthetic content be labelled as such (a transparency duty); plan the AI disclosure in
the release phase (see 10) accordingly. Check the current text for your case.

## 1. NVIDIA driver and CUDA

- Windows: a recent "Game Ready" or "Studio" driver from nvidia.com (or the NVIDIA app). Check with `nvidia-smi`.
- Linux: your distribution's proprietary driver (for example `ubuntu-drivers install`). `nvidia-smi` must list the GPU.
- The CUDA Toolkit does not need to be installed separately: PyTorch ships its libraries. The driver does have to be
  recent enough for CUDA 13 (cu130), which is what was tested; if the driver is old, `torch.cuda.is_available()`
  returns `False`.

## 2. ffmpeg

- Windows: `winget install Gyan.FFmpeg` (or the gyan.dev zip with `bin\` on the PATH).
- Linux: `sudo apt install ffmpeg` (or the equivalent).
- macOS (edit only): `brew install ffmpeg`.

Check `ffmpeg -version` and `ffprobe -version`. If they are not on the PATH, put the path in `config.json`
(`"ffmpeg"`, `"ffprobe"`).

## 3. Python for the scripts and the analysis

Python 3.11-3.13. The skill's scripts use only the standard library, except:

| For | Packages |
|---|---|
| Cards, covers, contact sheets, boards | `pillow` |
| Song analysis (`analyze.py`) | `numpy librosa scipy matplotlib soundfile` |
| Isolated vocals and aligned lyrics (`vocals.py`) | `demucs stable-ts faster-whisper` (+ the above) |
| Mouth sync measure (`sync_check.py`) | `numpy pillow matplotlib` |

Use an environment of its own, not ComfyUI's:

```
python -m venv .venv
.venv/bin/pip install pillow numpy librosa scipy matplotlib soundfile      (Windows: .venv\Scripts\pip)
.venv/bin/pip install demucs stable-ts faster-whisper                      (only where the vocals are separated)
```

demucs and faster-whisper are much faster on a GPU, but also work on CPU (a few minutes per song). If you put them on
the GPU PC, do not launch them while ComfyUI is generating.

## 4. ComfyUI

Tested version: **v0.46.1** (with the MiniMax H3 nodes already in the core, `comfy_extras/nodes_minimax_h3.py`),
Python 3.13, PyTorch 2.14 + cu130. Any later version that lists the `MiniMaxH3*` nodes should work.

**Windows, portable version (easiest):** download `ComfyUI_windows_portable_nvidia.7z` from the *releases* page of
`github.com/Comfy-Org/ComfyUI`, unpack it (7-Zip) and start it with `run_nvidia_gpu.bat`. To add arguments, edit that
`.bat`.

**Linux (or manual Windows):**

```
git clone https://github.com/Comfy-Org/ComfyUI.git
cd ComfyUI
python -m venv venv && source venv/bin/activate
pip install torch torchvision torchaudio --extra-index-url https://download.pytorch.org/whl/cu130
pip install -r requirements.txt
python main.py --listen 127.0.0.1 --port 8188 --reserve-vram 3
```

Arguments that matter:
- `--reserve-vram 3`: leaves 3 GB free for the system. Without it, with 24 GB, video can run out of memory.
- `--listen 0.0.0.0` only if the scripts run on another PC of your network.
- `--port 8188` (the usual one). The URL goes in `config.json` → `"comfy_url"`.

Check: open `http://localhost:8188` and, from another terminal, `curl http://localhost:8188/system_stats`
(it must show the GPU and its VRAM). `python3 scripts/gpu.py status` says whether ComfyUI answers.

### Required custom node: ComfyUI-KJNodes (only one)

H3 is in the ComfyUI core. The only third-party node the skill uses is **`MiniMaxChunkFeedForward`**, from
**ComfyUI-KJNodes** (kijai): it chunks the video model's feed-forward layer and lowers the VRAM peak. With 24 GB it
is what made video fit with room to spare. Install it with the ComfyUI Manager (search "KJNodes") or:

```
cd ComfyUI/custom_nodes
git clone https://github.com/kijai/ComfyUI-KJNodes.git
pip install -r ComfyUI-KJNodes/requirements.txt     (with ComfyUI's Python)
```

Restart ComfyUI and check that `curl http://localhost:8188/object_info/MiniMaxChunkFeedForward` does not error.
If you do not want to install it (or with a 32 GB GPU or more), set `"chunk_ff": false` in `config.json`: `h3.py`
builds the graph without that node. **No other custom node is needed**: the latent upscaler loads with core nodes
(`LatentUpscaleModelLoader` + `MiniMaxH3LatentUpscaleWithModel`).

## 5. MiniMax H3 models

Licence: *MiniMax H3 Community License* (read it with the user: use, attribution, commercial limits, and the
territory exclusion described in [Licences and EU-usable alternatives](#licences-and-eu-usable-alternatives)). They
are downloaded from Hugging Face (`huggingface.co/Comfy-Org/MiniMax-H3` and `.../MiniMax-H3-Image`) into the
`ComfyUI/models/` folders:

| Folder | File | From | Size |
|---|---|---|---|
| `diffusion_models` | `minimax_h3_ref2va_pruned_int8_convrot.safetensors` | MiniMax-H3 | 21 GB |
| `diffusion_models` | `minimax_h3_image_pruned_int8_convrot.safetensors` | MiniMax-H3-Image | 21 GB |
| `text_encoders` | `qwen3vl_32b_minimax_h3_int8_convrot.safetensors` | both (it is the same one) | 27 GB |
| `vae` | `minimax_h3_video_vae_fp16.safetensors` | MiniMax-H3 | 5.2 GB |
| `vae` | `minimax_h3_audio_vae_fp32.safetensors` | MiniMax-H3 | 0.6 GB |
| `vae` | `minimax_h3_image_vae_fp16.safetensors` | MiniMax-H3-Image | 1.2 GB |
| `loras` | `minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors` | MiniMax-H3 | 2 GB |
| `latent_upscale_models` | `minimax_h3_latent_upscaler_3d_conv_v1_fp16.safetensors` | `LBH-123-AI/Minimax_h3_latent_Upscaler` (Apache-2.0) | 0.7 GB |

Each URL follows the pattern `https://huggingface.co/<repo>/resolve/main/<folder>/<file>` (the upscaler is in the
`minimax_h3_latent_upscaler_3d_conv_v1/` subfolder). Use `huggingface-cli download` or the browser; it is about 80 GB:
ask the user to leave it downloading and carry on with something else.

**Choose a variant by VRAM** (the model card explains it; what was tested is the first row):

| VRAM | Diffusion models | Text encoder | Notes |
|---|---|---|---|
| 24 GB | `*_pruned_int8_convrot` | `*_int8_convrot` | Tested. With KJNodes and `--reserve-vram 3`. |
| 16-20 GB | `w6a8` variants (~16 GB) | `nvfp4_awq` (~16 GB) | Untested here. Lower the final size to 2K (see 07). |
| 32 GB or more | `int8_convrot` or `bf16` (40 GB) | `int8` | More margin; `chunk_ff` can go to false. |

int8_convrot is the recommended one with PyTorch cu130. `fp8_scaled` only if int8 does not work; RTX 30 cards do not
accelerate FP8. If you change a file, put its name in `config.json` → `"models"`.

The official example *workflows* (`video_minimax_h3_r2v`, `image_minimax_h3_t2i`, `video_minimax_h3_i2v`) are in
`github.com/Comfy-Org/workflow_templates` and in ComfyUI's template menu: open them once in the interface to confirm
that everything loads before using the scripts.

## 6. ACE Music (music)

ACE-Music-V1-Flash (`github.com/ACE-Music/ACE-Music-V1-Flash`; code Apache-2.0, weights under their own community
licence). About 13 GB of disk and 8 GB of VRAM or more. It is installed as a program with a local service:

- Windows (PowerShell): `irm https://github.com/ACE-Music/ACE-Music-V1-Flash/releases/latest/download/install.ps1 | iex`
- Linux: `curl -fsSL https://github.com/ACE-Music/ACE-Music-V1-Flash/releases/latest/download/install.sh | sh`
  (or the .deb/.rpm/.AppImage packages on the same page).

Read the install script with the user before running it (it is downloaded and executed from the internet). Then:

```
acemusic service start            # service on 127.0.0.1:23765; the first time it downloads the weights
acemusic run "Orchestral epic chorus" --lyrics-file lyrics.txt --seed 7 -o test.wav -q
acemusic service stop             # frees the VRAM before going back to ComfyUI
```

`curl http://127.0.0.1:23765/api/info` says `"readiness": "ready"` when it is ready. Output: 48 kHz stereo WAV, up to
600 s. There is a ComfyUI version (`ace_music_v1_flash_int8_convrot.safetensors`, 6.9 GB, in `models/checkpoints`),
but it has no *retake* or *cover*: use the program.

**ComfyUI and ACE Music do not fit together in 24 GB.** Before ACE, free ComfyUI
(`curl -X POST http://localhost:8188/free -d '{"unload_models":true,"free_memory":true}'`, or `gpu.py run --free`);
afterwards, `acemusic service stop`.

## 7. The skill and its settings

```
cp config.example.json config.json     # ComfyUI and ACE Music URL, ffmpeg, model names
cp user.example.md user.md             # paths, GPU, language, the user's tastes
```

Environment variables that win over `config.json`: `VIDEOCLIP_COMFY_URL`, `VIDEOCLIP_ACEMUSIC_URL`,
`VIDEOCLIP_FFMPEG`, `VIDEOCLIP_FFPROBE`, `VIDEOCLIP_ACEMUSIC`, `VIDEOCLIP_GPU_LOCK`, `VIDEOCLIP_CHUNK_FF`,
`VIDEOCLIP_ROOT` (project folder), `VIEWER_PORT`, `VIEWER_HOST`.

## 8. One GPU job at a time

With a single GPU, two heavy jobs at once get in each other's way (or blow the VRAM). Rule: **always launch GPU jobs
with `gpu.py run`**:

```
python3 scripts/gpu.py run --for "concepts round 1" -- python3 scripts/h3.py images plan/concepts.json shots/concepts
python3 scripts/gpu.py run --service acemusic --for "trailer music" -- python3 scripts/music.py plan/trailer-music.json audio/trailer
python3 scripts/gpu.py status
```

It is a local file lock (`~/.videoclip/gpu.lock`): if another job holds it, it waits its turn; before running, it
waits for the service to answer. It does not start or stop services: the user decides that. ComfyUI's own queue is
also FIFO, but it knows nothing about ACE Music or demucs; the lock does.

## 9. ComfyUI HTTP API (what `h3.py` uses)

| Request | For |
|---|---|
| `POST /upload/image` (multipart, `overwrite=true`) | Upload references, frames and the guide audio (it also goes through here). |
| `POST /prompt` with `{"prompt": graph, "client_id": id}` | Queue a graph (API format). Returns `prompt_id`. |
| `GET /history/<prompt_id>` | Find out whether it finished and which files came out. |
| `GET /view?filename=..&subfolder=..&type=output` | Download the result. |
| `GET /ws?clientId=<id>` | Live progress (websocket). |
| `GET /system_stats`, `GET /object_info[/<Node>]` | Health, VRAM and installed nodes. |
| `GET /queue`, `POST /queue {"delete": [ids]}` | See the queue and remove a pending job. |
| `POST /free` | Unload models and free VRAM. |

ComfyUI stores the graph inside the mp4 (`prompt` tag); `final_jobs.py` reads it with
`ffprobe -show_entries format_tags=prompt` to repeat the same clip at 2K.

## Typical problems

- **"CUDA out of memory" on video**: `--reserve-vram 3` is missing, KJNodes is missing (`chunk_ff`), another program
  uses the GPU (browser with acceleration, ACE Music running), or the model is too big for the card.
- **Unknown `MiniMaxH3*` node**: ComfyUI too old. Update (`git pull` or the new portable).
- **The first image takes ~40 s and the next ones ~10 s**: it is the model load. Group images and then videos: every
  model switch costs ~35 s.
- **Windows and paths**: the scripts use `pathlib` and forward slashes; avoid spaces and accents in ComfyUI's folder.
