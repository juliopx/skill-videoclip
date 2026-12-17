#!/usr/bin/env python3
"""Images and video clips with MiniMax H3 in ComfyUI, through its HTTP API (standard library only).

  h3.py images <jobs.json> <out_dir> [--url URL] [--only name ...]
  h3.py videos <jobs.json> <out_dir> [--url URL] [--only name ...]

Image job: {"name", "prompt" ({0},{1}.. = <Picture 1>..), "refs": [local paths], "size": [width, height], "seeds": [11, 42]}
Video job: {"name", "prompt" (six sections, <Picture N> = refs in order, then first and last frame),
            "refs": [up to 9 images], "first_frame", "last_frame", "guide_audio" (wav),
            "width", "height", "frames" (17k+5), "seed", "steps" (4), optional: "turbo" (true),
            "sampler", "upscale" [width, height] (second pass on the upscaled latent), "sigmas2", "upscaler"
            (upscaler model file for this job), "seed2" (seed of the second pass only; default seed+1)}
Output: <dir>/<name>__<seed>.png|mp4. Whatever already exists is skipped (a new seed for every new take!).
Exit code 1 if any job fails.
ComfyUI URL: --url, or VIDEOCLIP_COMFY_URL, or "comfy_url" in config.json, or http://127.0.0.1:8188.
Model names: the ones below, or "models" in config.json (same keys: unet_image, unet_video, lora_turbo, upscaler,
text_encoder, vae_image, vae_video, vae_audio).
"""
import base64, json, os, socket, subprocess, sys, tempfile, time, urllib.parse, urllib.request, uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

DEFAULT_URL = common.COMFY_URL
PREFIX = os.environ.get("VIDEOCLIP_COMFY_PREFIX") or common.project()["comfy"]["prefix"]
_MODELS = {
    "unet_image": "minimax_h3_image_pruned_int8_convrot.safetensors",      # Comfy-Org/MiniMax-H3-Image
    "unet_video": "minimax_h3_ref2va_pruned_int8_convrot.safetensors",      # Comfy-Org/MiniMax-H3
    "lora_turbo": "minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors",
    "upscaler": "minimax_h3_latent_upscaler_3d_conv_v1_fp16.safetensors",   # LBH-123-AI/Minimax_h3_latent_Upscaler
    "text_encoder": "qwen3vl_32b_minimax_h3_int8_convrot.safetensors",
    "vae_image": "minimax_h3_image_vae_fp16.safetensors",
    "vae_video": "minimax_h3_video_vae_fp16.safetensors",
    "vae_audio": "minimax_h3_audio_vae_fp32.safetensors",
}
_MODELS.update({k: v for k, v in (common.machine_config().get("models") or {}).items() if v})
UNET_IMAGE = _MODELS["unet_image"]
UNET_VIDEO = _MODELS["unet_video"]
LORA_TURBO = _MODELS["lora_turbo"]
UPSCALER = _MODELS["upscaler"]
TEXT_ENCODER = _MODELS["text_encoder"]
VAE_IMAGE = _MODELS["vae_image"]
VAE_VIDEO = _MODELS["vae_video"]
VAE_AUDIO = _MODELS["vae_audio"]
# MiniMaxChunkFeedForward comes from the ComfyUI-KJNodes custom node and lowers the video VRAM peak (tested on 24 GB).
# Without KJNodes, set "chunk_ff": false in config.json (or VIDEOCLIP_CHUNK_FF=0) and the graph does not use it.
CHUNK_FF = str(common.setting("VIDEOCLIP_CHUNK_FF", "chunk_ff", True)).lower() not in ("0", "false", "no")
MAX_REFS = 9
SAMPLE_RATE_AUDIO = 32000
MAX_WAIT = 3 * 3600  # a job should not take more than 3 h


# ---------------------------------------------------------------- HTTP

def http(base, path, body=None, raw=False, timeout=120):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(base + path, data=data, headers={"Content-Type": "application/json"} if data else {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        out = r.read()
    return out if raw else json.loads(out or b"{}")


def upload(base, path, name=None):
    """POST /upload/image (overwrites). Returns the name ComfyUI sees: <prefix><name>."""
    path = Path(path).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f"reference does not exist: {path}")
    name = name or PREFIX + path.name
    boundary = uuid.uuid4().hex
    parts = []
    for k, v in (("type", "input"), ("overwrite", "true")):
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.append((f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="{name}"\r\n'
                  "Content-Type: application/octet-stream\r\n\r\n").encode() + path.read_bytes() + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    req = urllib.request.Request(base + "/upload/image", data=b"".join(parts),
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read())["name"]


# ---------------------------------------------------------------- minimal WebSocket (read only)

class Ws:
    def __init__(self, base, client_id):
        u = urllib.parse.urlparse(base)
        self.s = socket.create_connection((u.hostname, u.port or 80), timeout=10)
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall((f"GET /ws?clientId={client_id} HTTP/1.1\r\nHost: {u.netloc}\r\nUpgrade: websocket\r\n"
                        f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        header = b""
        while b"\r\n\r\n" not in header:
            chunk = self.s.recv(1)
            if not chunk:
                raise ConnectionError("websocket closed during the handshake")
            header += chunk
        if b" 101 " not in header.split(b"\r\n")[0]:
            raise ConnectionError("websocket rejected: " + header.split(b"\r\n")[0].decode(errors="replace"))

    def _read(self, n):
        buf = b""
        while len(buf) < n:
            chunk = self.s.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("websocket closed")
            buf += chunk
        return buf

    def message(self, timeout):
        """Next text message as a dict; None on timeout; ignores binary ones."""
        self.s.settimeout(timeout)
        while True:
            try:
                b0, b1 = self._read(2)
            except socket.timeout:
                return None
            self.s.settimeout(30)
            n = b1 & 0x7F
            if n == 126:
                n = int.from_bytes(self._read(2), "big")
            elif n == 127:
                n = int.from_bytes(self._read(8), "big")
            payload = self._read(n)
            op = b0 & 0x0F
            if op == 8:
                raise ConnectionError("websocket closed by the server")
            if op == 1:
                try:
                    return json.loads(payload)
                except ValueError:
                    continue
            self.s.settimeout(timeout)

    def close(self):
        try:
            self.s.close()
        except OSError:
            pass


# ---------------------------------------------------------------- run a graph and download

def execute(base, graph, classes):
    """Send the graph, wait, return (history, time_per_node_class)."""
    client = uuid.uuid4().hex
    try:
        ws = Ws(base, client)
    except (OSError, ConnectionError):
        ws = None
    resp = http(base, "/prompt", {"prompt": graph, "client_id": client})
    if resp.get("node_errors"):
        raise RuntimeError("nodes with errors: " + json.dumps(resp["node_errors"])[:1500])
    pid = resp["prompt_id"]
    times, node, t_node, t0 = {}, None, time.time(), time.time()

    def close_node(now):
        if node is not None:
            c = classes.get(node, node)
            times[c] = times.get(c, 0.0) + now - t_node

    try:
        while time.time() - t0 < MAX_WAIT:
            m = ws.message(5) if ws else (time.sleep(5) or None)
            now = time.time()
            if m and m.get("data", {}).get("prompt_id") in (None, pid):
                kind, d = m.get("type"), m.get("data", {})
                if kind == "executing":
                    close_node(now)
                    node, t_node = d.get("node"), now
                elif kind == "execution_error":
                    raise RuntimeError("execution_error: " + json.dumps(d)[:2500])
            h = http(base, f"/history/{pid}").get(pid)
            if h and (h["status"].get("completed") or h["status"].get("status_str") == "error"):
                close_node(now)
                if h["status"].get("status_str") != "success":
                    raise RuntimeError("failed: " + json.dumps(h["status"].get("messages"))[:2500])
                return h, times
        raise TimeoutError("no answer from ComfyUI after %d s" % MAX_WAIT)
    finally:
        if ws:
            ws.close()


def download(base, history, target):
    for output in history["outputs"].values():
        for key in ("images", "videos", "gifs"):
            for f in output.get(key, []):
                if f.get("type") == "output" or f.get("type") is None:
                    q = urllib.parse.urlencode({"filename": f["filename"], "subfolder": f.get("subfolder", ""), "type": f.get("type", "output")})
                    Path(target).write_bytes(http(base, f"/view?{q}", raw=True, timeout=600))
                    return
    raise RuntimeError("the history has no output: " + json.dumps(history["outputs"])[:500])


# ---------------------------------------------------------------- graphs

def image_graph(job, seed, uploaded_refs):
    w, h = job["size"]
    prompt = job["prompt"].format(*[f"<Picture {i + 1}>" for i in range(len(uploaded_refs))])
    g = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": UNET_IMAGE, "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": TEXT_ENCODER, "type": "minimax", "device": "default"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": VAE_IMAGE}},
        "4": {"class_type": "MiniMaxH3ImageConditioning", "inputs": {"clip": ["2", 0], "vae": ["3", 0], "width": w, "height": h, "prompt": prompt}},
        "5": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["4", 0]}},
        "8": {"class_type": "KSampler", "inputs": {"model": ["1", 0], "positive": ["4", 0], "negative": ["5", 0], "latent_image": ["4", 1],
                                                    "seed": seed, "steps": 6, "cfg": 1.0, "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}},
        "9": {"class_type": "VAEDecode", "inputs": {"samples": ["8", 0], "vae": ["3", 0]}},
        "10": {"class_type": "SaveImage", "inputs": {"images": ["9", 0], "filename_prefix": PREFIX + job["name"]}},
    }
    for i, ref in enumerate(uploaded_refs):
        g[str(20 + i)] = {"class_type": "LoadImage", "inputs": {"image": ref}}
        g["4"]["inputs"][f"images.image_{i + 1}"] = [str(20 + i), 0]
    return g


def video_graph(job, uploaded_refs, first, last, audio):
    """uploaded_refs: all the reference images (refs + first + last) already uploaded, in that order."""
    turbo = job.get("turbo", True)  # False = high quality: no turbo LoRA (official template: 20 steps, res_multistep)
    steps = job.get("steps", 4 if turbo else 20)
    g = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": UNET_VIDEO, "weight_dtype": "default"}},
        "2": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["1", 0], "lora_name": LORA_TURBO, "strength_model": 1.0}},
        "3": {"class_type": "MiniMaxChunkFeedForward", "inputs": {"model": ["2" if turbo else "1", 0], "chunks": 4, "seq_threshold": 4096}},
        "4": {"class_type": "MiniMaxH3SigmaShift", "inputs": {"model": ["3", 0], "shift_video": 12.0, "shift_audio": 3.0}},
        "5": {"class_type": "CLIPLoader", "inputs": {"clip_name": TEXT_ENCODER, "type": "minimax", "device": "default"}},
        "6": {"class_type": "VAELoader", "inputs": {"vae_name": VAE_VIDEO}},
        "7": {"class_type": "VAELoader", "inputs": {"vae_name": VAE_AUDIO}},
        "8": {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": {
            "clip": ["5", 0], "vae": ["6", 0], "audio_vae": ["7", 0], "prompt": job["prompt"],
            "width": job["width"], "height": job["height"], "length": job["frames"], "ref_image_size": "match"}},
        "9": {"class_type": "RandomNoise", "inputs": {"noise_seed": job["seed"]}},
        "11": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": job.get("sampler", "euler" if turbo else "res_multistep")}},
        "12": {"class_type": "BasicScheduler", "inputs": {"model": ["4", 0], "scheduler": "simple", "steps": steps, "denoise": 1.0}},
        "14": {"class_type": "VAEDecode", "inputs": {"samples": ["13", 0], "vae": ["6", 0]}},
        "15": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["13", 0], "vae": ["7", 0]}},
        "16": {"class_type": "CreateVideo", "inputs": {"images": ["14", 0], "audio": ["15", 0], "fps": 24.0, "bit_depth": "auto", "color_space": "sRGB"}},
        "17": {"class_type": "SaveVideo", "inputs": {"video": ["16", 0], "filename_prefix": "video/" + PREFIX + job["name"],
                                                      "format": "auto", "format.codec": "h264", "format.codec.encoding": "re-encode",
                                                      "format.codec.encoding.crf": 20.0}},
    }
    if not turbo:
        del g["2"]
    if not CHUNK_FF:
        g["4"]["inputs"]["model"] = g["3"]["inputs"]["model"]
        del g["3"]
    for i, ref in enumerate(uploaded_refs):
        g[str(100 + i)] = {"class_type": "LoadImage", "inputs": {"image": ref}}
        g["8"]["inputs"][f"ref_images.ref_image_{i}"] = [str(100 + i), 0]
    def guide_chain(latent, base):
        """Chain the guides (first/last frame, audio) onto the base conditioning for that latent."""
        cond = ["8", 0]
        n = base

        def guide(**extra):
            nonlocal cond, n
            g[str(n)] = {"class_type": "MiniMaxH3AddGuide", "inputs": {"positive": cond, "latent": latent, "vae": ["6", 0], **extra}}
            cond = [str(n), 0]
            n += 1

        if first:
            guide(image=["59", 0], frame_idx=0)
        if last:
            guide(image=["61", 0], frame_idx=-1)
        if audio:
            guide(audio=["63", 0], audio_vae=["7", 0], frame_idx=0)
        return cond

    if first:
        g["59"] = {"class_type": "LoadImage", "inputs": {"image": first}}
    if last:
        g["61"] = {"class_type": "LoadImage", "inputs": {"image": last}}
    if audio:
        g["63"] = {"class_type": "LoadAudio", "inputs": {"audio": audio}}
    g["10"] = {"class_type": "BasicGuider", "inputs": {"model": ["4", 0], "conditioning": guide_chain(["8", 1], 70)}}
    g["13"] = {"class_type": "SamplerCustomAdvanced", "inputs": {"noise": ["9", 0], "guider": ["10", 0], "sampler": ["11", 0],
                                                                  "sigmas": ["12", 0], "latent_image": ["8", 1]}}
    up = job.get("upscale")  # [width, height]: second pass at higher resolution on the upscaled latent
    if up:
        g["30"] = {"class_type": "LatentUpscaleModelLoader", "inputs": {"model_name": job.get("upscaler", UPSCALER)}}
        g["31"] = {"class_type": "MiniMaxH3LatentUpscaleWithModel", "inputs": {"model": ["30", 0], "samples": ["13", 0],
                                                                                "width": up[0], "height": up[1]}}
        g["32"] = {"class_type": "ManualSigmas", "inputs": {"sigmas": job.get("sigmas2", "0.8, 0.6316, 0.3158, 0.0")}}
        g["33"] = {"class_type": "RandomNoise", "inputs": {"noise_seed": job.get("seed2", job["seed"] + 1)}}  # seed2: redo only the 2K pass
        g["34"] = {"class_type": "BasicGuider", "inputs": {"model": ["4", 0], "conditioning": guide_chain(["31", 0], 80)}}
        g["35"] = {"class_type": "SamplerCustomAdvanced", "inputs": {"noise": ["33", 0], "guider": ["34", 0], "sampler": ["11", 0],
                                                                      "sigmas": ["32", 0], "latent_image": ["31", 0]}}
        g["14"]["inputs"]["samples"] = ["35", 0]
        g["15"]["inputs"]["samples"] = ["35", 0]
    return g


# ---------------------------------------------------------------- jobs

def audio_to_32k(path):
    """Temporary copy of the wav at 32 kHz stereo 16 bit (what the audio VAE uses). Returns the temporary path."""
    tmp = Path(tempfile.mkdtemp(prefix="h3audio_")) / (Path(path).stem + "_32k.wav")
    subprocess.run([common.FFMPEG, "-v", "error", "-y", "-i", str(path), "-ar", str(SAMPLE_RATE_AUDIO), "-ac", "2", "-c:a", "pcm_s16le", str(tmp)], check=True)
    return tmp


def timing_summary(times):
    return ", ".join(f"{c} {t:.0f}s" for c, t in sorted(times.items(), key=lambda kv: -kv[1]) if t >= 1)


def image_job(base, t, out):
    refs = [upload(base, r) for r in t.get("refs", [])]
    for seed in t.get("seeds", [11]):
        target = out / f"{t['name']}__{seed}.png"
        if target.exists():
            print(f"{target.name}: already exists, skipped", flush=True)
            continue
        g = image_graph(t, seed, refs)
        start = time.time()
        try:
            h, times = execute(base, g, {k: v["class_type"] for k, v in g.items()})
            download(base, h, target)
        except Exception as e:  # carry on with the others
            print(f"{target.name}: FAILED after {time.time() - start:.0f}s: {e}", flush=True)
            yield False
            continue
        print(f"{target.name}: ok in {time.time() - start:.0f}s ({timing_summary(times)})", flush=True)
        yield True


def video_job(base, t, out):
    target = out / f"{t['name']}__{t['seed']}.mp4"
    if target.exists():
        print(f"{target.name}: already exists, skipped", flush=True)
        return
    paths = list(t.get("refs", []))
    first, last = t.get("first_frame"), t.get("last_frame")
    every = paths + [r for r in (first, last) if r]
    if len(every) > MAX_REFS:
        raise ValueError(f"{len(every)} reference images (maximum {MAX_REFS})")
    if (t["frames"] - 5) % 17:
        raise ValueError(f"frames={t['frames']} is not 17k+5")
    start = time.time()
    uploaded = [upload(base, r) for r in every]
    audio = None
    if t.get("guide_audio"):
        wav = audio_to_32k(t["guide_audio"])
        audio = upload(base, wav, PREFIX + t["name"] + "_guide.wav")
    f, l = None, None
    if first:
        f = uploaded[len(paths)]
    if last:
        l = uploaded[len(paths) + (1 if first else 0)]
    g = video_graph(t, uploaded, f, l, audio)
    h, times = execute(base, g, {k: v["class_type"] for k, v in g.items()})
    download(base, h, target)
    print(f"{target.name}: ok in {time.time() - start:.0f}s ({timing_summary(times)})", flush=True)


def main(argv):
    if len(argv) < 3 or argv[0] not in ("images", "videos"):
        print(__doc__)
        return 2
    mode, jobs_json, out = argv[0], Path(argv[1]), Path(argv[2])
    rest = argv[3:]
    base = DEFAULT_URL
    only = []
    i = 0
    while i < len(rest):
        if rest[i] == "--url":
            base = rest[i + 1]; i += 2
        elif rest[i] == "--only":
            i += 1
            while i < len(rest) and not rest[i].startswith("--"):
                only.append(rest[i]); i += 1
        else:
            print("unknown argument:", rest[i]); return 2
    base = base.rstrip("/")
    out.mkdir(parents=True, exist_ok=True)
    failures = 0
    for t in json.loads(jobs_json.read_text()):
        if only and t["name"] not in only:
            continue
        try:
            if mode == "images":
                for ok in image_job(base, t, out):
                    failures += 0 if ok else 1
            else:
                video_job(base, t, out)
        except Exception as e:
            failures += 1
            print(f"{t.get('name', '?')}: FAILED: {e}", flush=True)
    print(f"finished: {failures} failure(s)", flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
