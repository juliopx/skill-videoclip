"""Objective mouth/audio sync measure for a clip: mouth opening per frame vs RMS envelope (24 Hz) of the audio.
usage: python scripts/sync_check.py <clip.mp4> <guide_audio.wav> <out_prefix> [boxes.json]
Needs numpy, pillow and matplotlib. The default boxes are from a close-up at 1344x768 that zooms in: measure yours
(frames.py --mouth helps to check them). Useful to compare takes; the final decision is by watching the clip with sound.
Mouth box: linearly interpolated between keypoints {"frame": [cx, cy, half_width, half_height]} (the camera zooms in).
Opening = fraction of dark pixels (< 0.5 x median luminance of the box) in the box. Pearson correlation after removing
the trend (1 s moving average), with offsets -6..+6 frames (lag>0: the mouth is late relative to the audio)."""
import json, subprocess, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
import numpy as np
from PIL import Image
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt

FPS = 24
DEF_BOXES = {"0": [683, 336, 55, 30], "35": [676, 362, 70, 38], "70": [691, 409, 100, 55], "123": [675, 485, 130, 75]}

def frames(clip):
    w, h = (int(v) for v in subprocess.run([common.FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries",
                                            "stream=width,height", "-of", "csv=p=0", clip],
                                           capture_output=True, text=True, check=True).stdout.strip().split(",")[:2])
    raw = subprocess.run([common.FFMPEG, "-v", "error", "-i", clip, "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w)

def audio24(path):
    """RMS per 1/24 s window, mono, at 32 kHz."""
    raw = subprocess.run([common.FFMPEG, "-v", "error", "-i", path, "-ac", "1", "-ar", "32000", "-f", "f32le", "-"], capture_output=True, check=True).stdout
    a = np.frombuffer(raw, np.float32); n = 32000 // FPS * 0 + 32000 / FPS
    k = int(len(a) // n)
    return np.sqrt(np.array([np.mean(a[int(i * n):int((i + 1) * n)] ** 2) for i in range(k)]))

def opening(fr, boxes):
    ks = sorted(int(k) for k in boxes)
    out = []
    for i, f in enumerate(fr):
        c = [np.interp(i, ks, [boxes[str(k)][j] for k in ks]) for j in range(4)]
        x0, x1, y0, y1 = int(c[0] - c[2]), int(c[0] + c[2]), int(c[1] - c[3]), int(c[1] + c[3])
        b = f[y0:y1, x0:x1].astype(float)
        out.append(float(np.mean(b < 0.5 * np.median(b))))
    return np.array(out)

def motion(fr, boxes):
    """Second measure: mean absolute difference between consecutive frames inside the same box (lip/jaw movement)."""
    ks = sorted(int(k) for k in boxes); out = [0.0]
    for i in range(1, len(fr)):
        c = [np.interp(i, ks, [boxes[str(k)][j] for k in ks]) for j in range(4)]
        x0, x1, y0, y1 = int(c[0] - c[2]), int(c[0] + c[2]), int(c[1] - c[3]), int(c[1] + c[3])
        out.append(float(np.mean(np.abs(fr[i, y0:y1, x0:x1].astype(float) - fr[i - 1, y0:y1, x0:x1].astype(float)))))
    out[0] = out[1]
    return np.array(out)

def detrend(x, w=24):
    k = np.ones(w) / w
    return x - np.convolve(np.pad(x, (w // 2, w - w // 2 - 1), mode="edge"), k, mode="valid")

def corr_lags(a, b, lags=range(-6, 7)):
    res = {}
    for L in lags:  # lag>0: b(t-L) compared with a(t)
        x = a[max(0, L):len(a) + min(0, L)]; y = b[max(0, -L):len(b) + min(0, -L)]
        n = min(len(x), len(y)); x, y = x[:n], y[:n]
        res[L] = float(np.corrcoef(x, y)[0, 1]) if n > 10 and x.std() > 0 and y.std() > 0 else float("nan")
    return res

def main():
    clip, guide, pref = sys.argv[1:4]
    boxes = json.loads(Path(sys.argv[4]).read_text()) if len(sys.argv) > 4 else DEF_BOXES
    fr = frames(clip); ap = opening(fr, boxes)
    tmp = Path(tempfile.mkdtemp()) / "clip.wav"
    subprocess.run([common.FFMPEG, "-v", "error", "-y", "-i", clip, "-vn", str(tmp)], check=True)
    env_g, env_c = audio24(guide)[:len(ap)], audio24(str(tmp))[:len(ap)]
    n = min(len(ap), len(env_g), len(env_c)); ap, env_g, env_c = ap[:n], env_g[:n], env_c[:n]
    res = {"frames": n, "mouth_vs_guide": corr_lags(detrend(ap), detrend(env_g)), "mouth_vs_clip": corr_lags(detrend(ap), detrend(env_c)),
           "guide_vs_clip": corr_lags(env_g, env_c, range(-6, 7))}
    mv = motion(fr, boxes)[:n]
    res["motion_vs_guide"] = corr_lags(detrend(mv), detrend(env_g)); res["motion_vs_clip"] = corr_lags(detrend(mv), detrend(env_c))
    for k in ("mouth_vs_guide", "mouth_vs_clip", "guide_vs_clip", "motion_vs_guide", "motion_vs_clip"):
        v = res[k]; best = max(v, key=lambda L: abs(v[L]) if v[L] == v[L] else -1)
        res[k + "_best"] = {"lag": best, "r": v[best], "r_lag0": v[0]}
    Path(pref + "_sync.json").write_text(json.dumps(res, indent=1))
    t = np.arange(n) / FPS
    fig, ax = plt.subplots(2, 1, figsize=(11, 6), sharex=True)
    z = lambda x: (x - x.mean()) / (x.std() or 1)
    ax[0].plot(t, z(ap), label="mouth opening (z)"); ax[0].plot(t, z(env_g), label="RMS guide audio (z)"); ax[0].legend(); ax[0].set_title(Path(clip).name + ": mouth vs guide")
    ax[1].plot(t, z(ap), label="mouth opening (z)"); ax[1].plot(t, z(env_c), label="RMS clip audio (z)"); ax[1].legend(); ax[1].set_xlabel("s")
    fig.tight_layout(); fig.savefig(pref + "_sync.png", dpi=100)
    print(json.dumps({k: v for k, v in res.items() if k.endswith("best")}))

if __name__ == "__main__":
    main()
