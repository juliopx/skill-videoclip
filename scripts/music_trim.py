#!/usr/bin/env python3
"""Shortens a piece of music keeping its real beginning and its real ending: music_trim.py <in.wav> <out.wav>
   [--duration 22] [--cut-between 9,13] [--fade 0.03]

ACE Music closes pieces well when it chooses the duration itself, but they come out at 30 to 150 s and the trailer
lasts about 20. Here the beginning (up to a hit between the seconds of --cut-between) and the ending (from another
hit) are kept, so the second hit replaces the first: the splice falls right on a hit and the jump is not noticed.
Hits are searched in the attack envelope (spectral flux); the one at the end is chosen near the point that gives the
requested duration. It reports where it cut.
"""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

import numpy as np

SR = 44100


def read(path):
    raw = subprocess.run([common.FFMPEG, "-v", "error", "-i", str(path), "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2).copy()


def attacks(x, hop=512, n=2048):
    """Attack strength per block (positive spectral flux, in log) and the time of each block."""
    m = x.mean(axis=1)
    window = np.hanning(n)
    blocks = np.lib.stride_tricks.sliding_window_view(m, n)[::hop] * window
    spec = np.log1p(np.abs(np.fft.rfft(blocks, axis=1)) * 10)
    flux = np.maximum(np.diff(spec, axis=0), 0).sum(axis=1)
    flux = np.concatenate([[0], flux])
    flux = flux - np.convolve(flux, np.ones(16) / 16, mode="same")   # highlights what stands out from its surroundings
    return np.maximum(flux, 0), (np.arange(len(flux)) * hop + n // 2) / SR


def hit(strength, times, a, b):
    i = np.where((times >= a) & (times <= b))[0]
    return float(times[i[np.argmax(strength[i])]]) if len(i) else None


def main(args):
    source, output = Path(args[0]), Path(args[1])
    opts = dict(zip(args[2::2], args[3::2]))
    duration = float(opts.get("--duration", 22))
    c0, c1 = (float(v) for v in opts.get("--cut-between", "9,13").split(","))
    fade = float(opts.get("--fade", 0.03))
    x = read(source)
    total = len(x) / SR
    if total <= duration + 1:
        sys.exit(f"{source.name}: lasts {total:.1f} s, no need to shorten it")
    f, t = attacks(x)
    a = hit(f, t, c0, c1)
    b = hit(f, t, total - (duration - a) - 1.5, total - (duration - a) + 1.5)
    if a is None or b is None or b <= a:
        sys.exit(f"{source.name}: cannot find hits to cut at")
    pre = int(0.012 * SR)                       # cut a little before the attack, so its onset is not eaten
    ia, ib = int(a * SR) - pre, int(b * SR) - pre
    nf = int(fade * SR)
    head, tail = x[:ia].copy(), x[ib:].copy()
    head[-nf:] *= np.linspace(1, 0, nf)[:, None]
    tail[:nf] *= np.linspace(0, 1, nf)[:, None]
    y = np.concatenate([head[:-nf], head[-nf:] + tail[:nf], tail[nf:]])
    output.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([common.FFMPEG, "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-", "-c:a", "pcm_s16le", str(output)],
                   input=y.astype(np.float32).tobytes(), check=True)
    print(f"{source.name}: {total:.1f} s -> {len(y) / SR:.1f} s (beginning up to {a:.2f} s, ending from {b:.2f} s)")


if __name__ == "__main__":
    main(sys.argv[1:])
