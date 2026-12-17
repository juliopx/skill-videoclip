#!/usr/bin/env python3
"""Classic signal analysis of the song (no ML models): tempo, meter, sections, accents, silences, views.

usage: analyze.py [audio]   (default: "listen" in plan/project.json, e.g. audio/song.mp3)
Writes analysis/analysis.json, analysis/REPORT.md and analysis/view-*.png. Needs numpy, librosa, scipy, matplotlib.
Section labels are automatic: check them by listening and write the right ones in plan/structure.md.
"""
import json, time, warnings
from pathlib import Path
import numpy as np, librosa, scipy.signal as sps
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

warnings.filterwarnings("ignore")
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

ROOT = common.root()
AUDIO = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else common.audio_path("listen", ROOT)
OUT = ROOT / "analysis"
NAME = AUDIO.stem
SR = 22050
HOP = 512
SILENCE_DB = -50.0
N_ACCENTS = 25
VOCAL_WIN = 2.0
VIEW_SPAN = 35.0


def db(x):
    return 20 * np.log10(np.maximum(x, 1e-10))


def tempo_by_segments(beats, dur, win=30.0):
    """Local tempo (median of beat intervals) per window."""
    out = []
    for a in np.arange(0, dur, win):
        b = min(a + win, dur)
        bt = beats[(beats >= a) & (beats < b)]
        if len(bt) >= 4:
            out.append({"start": round(float(a), 2), "end": round(float(b), 2),
                        "bpm": round(float(60 * (len(bt) - 1) / (bt[-1] - bt[0])), 1)})
    return out


def pick_downbeats(beats, onset_env, times):
    """Tries 3, 4 and 6 beats per bar; returns meter, phase and scores."""
    strength = np.interp(beats, times, onset_env)
    res = {}
    for m in (3, 4, 6):
        means = np.array([strength[p::m].mean() for p in range(m)])
        best = int(means.argmax())
        others = np.delete(means, best).mean()
        res[m] = {"phase": best, "contrast": float(means[best] / max(others, 1e-9)),
                  "means": [round(float(v), 3) for v in means]}
    # 6 beats is 2x3 or 3x2: penalised so it only wins when clear.
    # To compare bars of different sizes: the contrast expected by chance
    # is ~1 for all, so they are compared directly (6 must win by a margin).
    score = {m: res[m]["contrast"] for m in res}
    score[6] *= 0.9
    meter = max(score, key=score.get)
    return meter, res, score


def label_section(rms_db, slope_db_per_s, cent, g):
    hi, lo = g["p75"], g["p25"]
    if rms_db < g["quiet"]:
        return "silence / very soft intro"
    if slope_db_per_s > 0.12:
        return "crescendo (rising toward a strong point)"
    if slope_db_per_s < -0.12:
        return "decrescendo / energy drop"
    if rms_db >= hi:
        return "full climax" if cent >= g["cent_med"] else "low climax / full and dark"
    if rms_db <= lo:
        return "soft / intimate passage"
    return "middle development, steady energy"


# Hand-reviewed labels: {n: "text"}; only applied if the number of sections matches (otherwise the automatic one).
# In the example project they were written after listening and looking at RMS, spectrogram and views; in a new one,
# leave it empty the first time and fill it in if you want REPORT.md to carry them.
REVIEWED_LABELS = {}


def write_report(r, path):
    t, c, so = r["tempo"], r["meter"], r["sound"]
    L = [f"# Analysis report: {AUDIO.name}", "",
         f"Duration {r['duration_s']} s. Sound from {so['start_s']} s to {so['end_s']} s (threshold {so['threshold_db']} dB).", "",
         "## Tempo", "",
         f"- **~{t['global_bpm']} BPM** (mean between first and last beat; librosa.beat_track says {t['librosa_beat_track_bpm']}, "
         f"the median of intervals {t['median_interval_bpm']}). Round to the integer if the difference is small (nominal tempo with slight irregularity).",
         f"- Tempo per 30 s stretch: " + ", ".join(f"{x['start']:.0f}-{x['end']:.0f} s: {x['bpm']}" for x in t["per_30s_stretch"]) + ".",
         f"- {t['n_beats']} beats between {t['first_beat_s']} s and {t['last_beat_s']} s ({t['expected_beats_first_to_last']} expected in that range). "
         f"Check: {t['n_beats']} x 60/{t['global_bpm']} = {t['n_beats'] * 60 / t['global_bpm']:.1f} s of beats; the song lasts {r['duration_s']} s. "
         f"The {r['duration_s'] - t['n_beats'] * 60 / t['global_bpm']:.1f} s missing are the beatless intro (0-{t['first_beat_s']} s) and the tail after the last beat ({t['last_beat_s']}-{r['duration_s']} s).", "",
         "## Meter", "",
         f"- **{c['estimated']}** (contrast scores: " + ", ".join(f"{m}: {v}" for m, v in c["candidate_scores"].items()) + "). 3/4 stays at ~1.0 (no phase accent), 4/4 at ~1.9.",
         f"- Bar of {c['bar_duration_s']} s; first bar start at {r['bar_starts_s'][0]} s; {len(r['bar_starts_s'])} bars (full list in the JSON).", "",
         "## Sections", "",
         "Agglomerative boundaries (chroma+MFCC synced to beats), snapped to the nearest bar start "
         f"(shifts from {min(x['shift_s'] for x in r['boundary_snap_to_bars'])} to {max(x['shift_s'] for x in r['boundary_snap_to_bars'])} s).", "",
         "| n | start-end (s) | dur (s) | bars | RMS dB | centroid Hz | description |", "|---|---|---|---|---|---|---|"]
    for x in r["sections"]:
        L.append(f"| {x['n']} | {x['start']}-{x['end']} | {x['duration']} | {x['bars']} | {x['mean_rms_db']} | {x['mean_centroid_hz']} | {x['label']} |")
    L += ["", "## Strongest accents (25)", "", "| time (s) | onset | sigmas | RMS dB | dist. to bar (s) |", "|---|---|---|---|---|"]
    for a in r["strong_accents"]:
        L.append(f"| {a['time']} | {a['onset']} | {a['sigmas_above_local_mean']} | {a['rms_db']} | {a['dist_to_bar_start_s']} |")
    L += ["", "## Oddities", ""]
    for h in so["internal_gaps_below_-45dB"]:
        L.append(f"- Internal gap/silence {h['start']}-{h['end']} s (minimum {h['min_db']} dB).")
    f = so["final_fade"]
    L.append(f"- Ending: RMS (dB) before the end: "+", ".join(f"{k} {v}" for k, v in f['rms_db_levels_before_end'].items())+f"; drop of {f['drop_db_last_8s']} dB in 8 s; fade detected: {f['has_final_fade']}. {f['note']}.")
    L += ["", "## Rough vocals", "",
          "Indicative: full mix. The 200-3500 Hz band and pyin on the full mix also pick up strings, brass and choirs. "
          f"pyin in 2 s windows took {r['rough_vocals']['pyin_time_s']} s. `f0_reliable` marks windows with >=30 % voiced frames and f0 far from the 80/900 Hz limits. Per-window detail in the JSON and in view-global.png."]
    path.write_text("\n".join(L) + "\n")


def main():
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    y_st, sr0 = librosa.load(AUDIO, sr=None, mono=False)
    if y_st.ndim == 1:
        y_st = np.stack([y_st, y_st])
    dur = y_st.shape[1] / sr0
    mid0 = y_st.mean(axis=0)
    print(f"sr={sr0} dur={dur:.2f}s channels={y_st.shape[0]}")

    # ---------- sound start/end (RMS at native resolution)
    hop0 = 480  # 10 ms at 48 kHz
    rms0 = librosa.feature.rms(y=mid0, frame_length=2048, hop_length=hop0)[0]
    rms0_db = db(rms0)
    t0s = librosa.frames_to_time(np.arange(len(rms0)), sr=sr0, hop_length=hop0)
    above = np.where(rms0_db > SILENCE_DB)[0]
    start_s, end_s = float(t0s[above[0]]), float(t0s[above[-1]])
    # final fade: RMS level (0.5 s mean) just before the end
    def level_at(t):
        m = (t0s >= t - 0.5) & (t0s < t)
        return round(float(db(np.sqrt(np.mean(rms0[m] ** 2)))), 1)
    levels = {f"end-{k}s": level_at(end_s - k + 0.5) for k in (8, 6, 4, 3, 2, 1)}
    drop = levels["end-8s"] - levels["end-1s"]
    fade = {"has_final_fade": bool(drop > 15), "rms_db_levels_before_end": levels,
            "drop_db_last_8s": round(drop, 1),
            "note": "smooth drop over several seconds: may be a fade-out or reverb tail/last chord"}
    # gaps: internal stretches below -45 dB (silences/abrupt cuts)
    quiet = (rms0_db < -45) & (t0s > start_s + 1) & (t0s < end_s - 1)
    gaps, i0 = [], None
    for i, q in enumerate(quiet):
        if q and i0 is None:
            i0 = i
        if (not q or i == len(quiet) - 1) and i0 is not None:
            gaps.append({"start": round(float(t0s[i0]), 2), "end": round(float(t0s[i]), 2),
                         "min_db": round(float(rms0_db[i0:i + 1].min()), 1)})
            i0 = None
    gaps = [c for c in gaps if c["end"] - c["start"] >= 0.05]

    y = librosa.resample(mid0, orig_sr=sr0, target_sr=SR)
    y_l = librosa.resample(y_st[0], orig_sr=sr0, target_sr=SR)
    y_r = librosa.resample(y_st[1], orig_sr=sr0, target_sr=SR)
    mid = (y_l + y_r) / 2

    # ---------- onset, tempo, beats
    onset = librosa.onset.onset_strength(y=y, sr=SR, hop_length=HOP, aggregate=np.median)
    otimes = librosa.times_like(onset, sr=SR, hop_length=HOP)
    tempo, beat_frames = librosa.beat.beat_track(onset_envelope=onset, sr=SR, hop_length=HOP,
                                                 start_bpm=100, tightness=100)
    tempo = float(np.atleast_1d(tempo)[0])
    beats = librosa.frames_to_time(beat_frames, sr=SR, hop_length=HOP)
    ibi_bpm = float(60 * (len(beats) - 1) / (beats[-1] - beats[0]))  # true mean between first and last beat
    ibi_median_bpm = float(60 / np.median(np.diff(beats)))
    tseg = tempo_by_segments(beats, dur)
    half = (beats[:-1] + beats[1:]) / 2
    for seg in tseg:
        on = (beats >= seg["start"]) & (beats < seg["end"])
        oh = (half >= seg["start"]) & (half < seg["end"])
        seg["onset_alignment_beat_vs_offbeat"] = round(float(
            np.interp(beats[on], otimes, onset).mean() / (np.interp(half[oh], otimes, onset).mean() + 1e-9)), 2)
    # global tempogram as a second opinion
    tg = librosa.feature.tempogram(onset_envelope=onset, sr=SR, hop_length=HOP)
    bpms = librosa.tempo_frequencies(tg.shape[0], sr=SR, hop_length=HOP)
    ac = tg.mean(axis=1)
    ok = (bpms > 40) & (bpms < 220)
    top_bpms = [round(float(bpms[ok][i]), 1) for i in np.argsort(ac[ok])[-3:][::-1]]
    print("tempo", tempo, "ibi", ibi_bpm, "top tempogram", top_bpms, "beats", len(beats))

    # ---------- meter and downbeats
    meter, meter_res, meter_score = pick_downbeats(beats, onset, otimes)
    phase = meter_res[meter]["phase"]
    downbeats = beats[phase::meter]
    bar_len = meter * 60 / ibi_bpm

    # ---------- sections
    chroma = librosa.feature.chroma_cqt(y=y, sr=SR, hop_length=HOP)
    mfcc = librosa.feature.mfcc(y=y, sr=SR, hop_length=HOP, n_mfcc=13)
    bf = np.unique(np.clip(beat_frames, 0, chroma.shape[1] - 1))
    cs = librosa.util.sync(chroma, bf, aggregate=np.median)
    ms = librosa.util.sync(mfcc[1:], bf, aggregate=np.mean)
    z = lambda a: (a - a.mean(1, keepdims=True)) / (a.std(1, keepdims=True) + 1e-9)
    feats = np.vstack([z(cs), z(ms)])
    nb = feats.shape[1]
    beat_t = librosa.frames_to_time(bf, sr=SR, hop_length=HOP)  # start of each synced cell
    cell_t = np.concatenate([[0.0], beat_t])[:nb + 1]

    def seg_bounds(k):
        # agglomerative with temporal constraint; returns cell indices
        idx = librosa.segment.agglomerative(feats, k)
        return np.asarray(idx)

    MIN_SEC = 6.0
    best = None
    for k in (14, 13, 12, 11, 10, 9, 8):
        idx = seg_bounds(k)
        times = np.sort(np.unique(np.concatenate([[0.0], cell_t[np.clip(idx, 0, nb)], [dur]])))
        # merge boundaries that leave sections < MIN_SEC (drops the one separating the least novelty)
        times = list(times)
        changed = True
        while changed and len(times) > 3:
            changed = False
            d = np.diff(times)
            j = int(d.argmin())
            if d[j] < MIN_SEC:
                drop = j + 1 if j + 1 < len(times) - 1 else j
                if drop == 0:
                    drop = 1
                times.pop(drop)
                changed = True
        if 8 <= len(times) - 1 <= 14:
            best = (k, times)
            break
    if best is None:
        best = (k, times)
    k_used, raw_times = best

    # snap to the nearest bar start
    snapped = [0.0]
    snap_log = []
    for t in raw_times[1:-1]:
        j = int(np.abs(downbeats - t).argmin())
        s = float(downbeats[j])
        snap_log.append({"original": round(float(t), 2), "snapped": round(s, 2),
                         "shift_s": round(s - float(t), 2)})
        if s - snapped[-1] > 2.0:
            snapped.append(s)
    snapped.append(dur)
    bounds = np.array(snapped)

    # ---------- RMS (hop 512 @22050) and centroid
    rms = librosa.feature.rms(y=y, frame_length=2048, hop_length=HOP)[0]
    rms_db = db(rms)
    rt = librosa.times_like(rms, sr=SR, hop_length=HOP)
    cent = librosa.feature.spectral_centroid(y=y, sr=SR, hop_length=HOP)[0]
    ct = librosa.times_like(cent, sr=SR, hop_length=HOP)
    valid = rms_db > SILENCE_DB
    g = {"p75": float(np.percentile(rms_db[valid], 70)), "p25": float(np.percentile(rms_db[valid], 30)),
         "quiet": float(np.percentile(rms_db[valid], 10)), "cent_med": float(np.median(cent[valid]))}
    sections = []
    for i in range(len(bounds) - 1):
        a, b = float(bounds[i]), float(bounds[i + 1])
        m = (rt >= a) & (rt < b)
        mm = m & valid
        seg_rms = float(np.sqrt(np.mean(rms[m] ** 2)))
        seg_db = float(db(seg_rms))
        slope = float(np.polyfit(rt[m], rms_db[m], 1)[0]) if m.sum() > 10 else 0.0
        c = float(cent[(ct >= a) & (ct < b)].mean())
        nbars = int(((downbeats >= a - 1e-6) & (downbeats < b - 1e-6)).sum())
        sections.append({"n": i + 1, "start": round(a, 2), "end": round(b, 2),
                         "duration": round(b - a, 2), "bars": nbars,
                         "mean_rms_db": round(seg_db, 1), "slope_db_per_s": round(slope, 3),
                         "mean_centroid_hz": round(c), "label": label_section(seg_db, slope, c, g)})

    if REVIEWED_LABELS and len(sections) == len(REVIEWED_LABELS):
        for x in sections:
            x["auto_label"] = x["label"]
            x["label"] = REVIEWED_LABELS[x["n"]]

    # ---------- accents
    # contrast: onset / local median (4 s window), peak with minimum separation 0.4 s
    win = int(4 * SR / HOP)
    k = np.ones(win) / win
    local_mean = np.convolve(onset, k, mode="same")
    local_std = np.sqrt(np.maximum(np.convolve(onset ** 2, k, mode="same") - local_mean ** 2, 1e-6))
    zscore = (onset - local_mean) / local_std
    peaks, _ = sps.find_peaks(onset, distance=int(0.4 * SR / HOP))
    cand = peaks[onset[peaks] > onset.mean() + 2 * onset.std()]
    order = np.sort(cand[np.argsort(-(zscore[cand] + onset[cand] / onset.max()))][:N_ACCENTS])
    accents = []
    for p in order:
        t = float(otimes[p])
        j = int(np.abs(downbeats - t).argmin())
        accents.append({"time": round(t, 2), "onset": round(float(onset[p]), 2),
                        "sigmas_above_local_mean": round(float(zscore[p]), 1),
                        "rms_db": round(float(rms_db[min(p, len(rms_db) - 1)]), 1),
                        "dist_to_bar_start_s": round(float(downbeats[j] - t), 2)})

    # ---------- RMS curve every 0.5 s
    grid = np.arange(0, dur, 0.5)
    curve = []
    for t in grid:
        m = (rt >= t) & (rt < t + 0.5)
        curve.append(round(float(db(np.sqrt(np.mean(rms[m] ** 2)))), 1) if m.any() else None)

    # ---------- rough vocals
    S = np.abs(librosa.stft(mid, n_fft=2048, hop_length=HOP)) ** 2
    fr = librosa.fft_frequencies(sr=SR, n_fft=2048)
    band = (fr >= 200) & (fr <= 3500)
    st = librosa.times_like(S[0], sr=SR, hop_length=HOP)
    y16 = librosa.resample(mid, orig_sr=SR, target_sr=16000)
    tp = time.time()
    voice = []
    for a in np.arange(0, dur - 0.5, VOCAL_WIN):
        b = min(a + VOCAL_WIN, dur)
        m = (st >= a) & (st < b)
        ratio_band = float(S[band][:, m].sum() / (S[:, m].sum() + 1e-12))
        seg = y16[int(a * 16000):int(b * 16000)]
        f0, vf, vp = librosa.pyin(seg, fmin=80, fmax=900, sr=16000, frame_length=1024, hop_length=320)
        frac = float(np.mean(vf))
        med = float(np.nanmedian(f0[vf])) if vf.sum() >= 3 else None
        reliable = bool(med and 85 < med < 880 and frac >= 0.3)
        voice.append({"time": round(float(a), 2), "vocal_band": round(ratio_band, 3),
                      "median_f0_hz": round(med, 1) if med else None,
                      "voiced_frames": round(frac, 3), "f0_reliable": reliable})
    pyin_s = time.time() - tp
    print(f"pyin {pyin_s:.1f}s")

    result = {
        "file": str(AUDIO.name), "duration_s": round(dur, 2), "original_sr": int(sr0),
        "tempo": {"global_bpm": round(ibi_bpm, 1), "librosa_beat_track_bpm": round(tempo, 1), "median_interval_bpm": round(ibi_median_bpm, 1),
                  "first_beat_s": round(float(beats[0]), 2), "last_beat_s": round(float(beats[-1]), 2),
                  "tempogram_top": top_bpms, "per_30s_stretch": tseg,
                  "n_beats": int(len(beats)), "expected_beats_for_total_duration": round(dur * ibi_bpm / 60, 1), "expected_beats_first_to_last": round((beats[-1] - beats[0]) * ibi_bpm / 60 + 1, 1)},
        "beats_s": [round(float(b), 3) for b in beats],
        "meter": {"estimated": f"{meter}/4" if meter != 6 else "6/8", "beats_per_bar": meter,
                  "first_downbeat_phase": phase, "candidate_scores": {str(m): round(v, 3) for m, v in meter_score.items()},
                  "detail": {str(m): v for m, v in meter_res.items()},
                  "bar_duration_s": round(bar_len, 3)},
        "bar_starts_s": [round(float(d), 3) for d in downbeats],
        "sections": sections, "boundary_snap_to_bars": snap_log, "k_agglomerative": k_used,
        "strong_accents": accents,
        "rms_db_every_0p5s": {"step_s": 0.5, "values": curve},
        "sound": {"start_s": round(start_s, 2), "end_s": round(end_s, 2), "threshold_db": SILENCE_DB, "final_fade": fade,
                  "internal_gaps_below_-45dB": gaps},
        "rough_vocals": {"note": "Full mix: the 200-3500 Hz band and pyin on the full mix are only indicative.",
                         "window_s": VOCAL_WIN, "pyin_time_s": round(pyin_s, 1), "windows": voice},
    }
    (OUT / "analysis.json").write_text(json.dumps(result, ensure_ascii=False, indent=1))

    write_report(result, OUT / "REPORT.md")

    # ---------- plots
    rms_lin = rms
    mel = librosa.power_to_db(librosa.feature.melspectrogram(y=y, sr=SR, hop_length=HOP, n_mels=128, fmax=8000), ref=np.max)
    wt = np.arange(len(y)) / SR
    sec_b = bounds[1:-1]

    def decorate(ax, t0, t1, show_x=False):
        ax.set_xlim(t0, t1)
        ax.set_xticks(np.arange(np.ceil(t0 / 5) * 5, t1 + 0.01, 5))
        ax.set_xticks(np.arange(np.ceil(t0), t1 + 0.01, 1), minor=True)
        ax.grid(which="minor", axis="x", color="gray", alpha=0.25, lw=0.5)
        ax.grid(which="major", axis="x", color="gray", alpha=0.5, lw=0.8)
        ax.tick_params(labelbottom=True)

    for i, t0v in enumerate(np.arange(0, dur, VIEW_SPAN)):
        t1v = min(t0v + VIEW_SPAN, dur)
        fig, axs = plt.subplots(3, 1, figsize=(20, 11), dpi=100, sharex=True, constrained_layout=True)
        m = (wt >= t0v) & (wt <= t1v)
        # envelope subsampling for the waveform
        yy, tt = y[m], wt[m]
        step = max(1, len(yy) // 8000)
        n = len(yy) // step
        ymax = yy[:n * step].reshape(n, step).max(1); ymin = yy[:n * step].reshape(n, step).min(1)
        tw = tt[:n * step:step]
        axs[0].fill_between(tw, ymin, ymax, color="#4a7bd0", lw=0)
        ax2 = axs[0].twinx()
        mr = (rt >= t0v) & (rt <= t1v)
        ax2.plot(rt[mr], rms_db[mr], color="#d03030", lw=1.4)
        ax2.set_ylim(-60, 0); ax2.set_ylabel("RMS dB", color="#d03030")
        axs[0].set_ylabel("amplitude"); axs[0].set_title(f"{NAME} {t0v:.0f}-{t1v:.0f} s   (a) waveform + RMS", loc="left")
        mm = (rt >= t0v) & (rt <= t1v)
        axs[1].imshow(mel[:, (rt >= t0v) & (rt <= t1v)], origin="lower", aspect="auto", cmap="magma",
                      extent=[rt[mm][0], rt[mm][-1], 0, 8000], vmin=-80, vmax=0)
        axs[1].set_ylabel("Hz (mel)"); axs[1].set_title("(b) mel spectrogram", loc="left")
        mo = (otimes >= t0v) & (otimes <= t1v)
        axs[2].plot(otimes[mo], onset[mo], color="#222", lw=1)
        axs[2].set_ylabel("onset strength"); axs[2].set_title("(c) onset strength | thin: bar start | thick: section", loc="left")
        for d in downbeats[(downbeats >= t0v) & (downbeats <= t1v)]:
            axs[2].axvline(d, color="#2a9d5c", lw=0.9, alpha=0.8)
        for s in sec_b[(sec_b >= t0v) & (sec_b <= t1v)]:
            for ax in axs:
                ax.axvline(s, color="#ff8800", lw=3, alpha=0.9)
        for ax in axs:
            decorate(ax, t0v, t1v)
        axs[2].set_xlabel("seconds")
        fig.savefig(OUT / f"view-{i}.png"); plt.close(fig)

    # global view
    fig, axs = plt.subplots(2, 1, figsize=(20, 9), dpi=100, sharex=True, constrained_layout=True, height_ratios=[3, 2])
    axs[0].plot(rt, rms_db, color="#d03030", lw=1)
    axs[0].set_ylim(-60, 0); axs[0].set_ylabel("RMS dB")
    for s in sections:
        axs[0].axvline(s["start"], color="#ff8800", lw=2.5)
        axs[0].text(s["start"] + 0.5, -3, str(s["n"]), color="#ff8800", fontsize=16, weight="bold", va="top")
    axs[0].set_title(f"{NAME}: RMS and numbered sections", loc="left")
    vt = np.array([v["time"] + VOCAL_WIN / 2 for v in voice])
    f0v = np.array([v["median_f0_hz"] if v["f0_reliable"] else np.nan for v in voice])
    axs[1].plot(vt, f0v, "o-", color="#7a3fb0", ms=4, lw=0.8, label="median f0 (Hz)")
    axs[1].set_yscale("log"); axs[1].set_ylim(70, 1000); axs[1].set_ylabel("f0 Hz (indicative)")
    ax3 = axs[1].twinx()
    ax3.plot(vt, [v["vocal_band"] for v in voice], color="#2a9d5c", lw=1, label="vocal band")
    ax3.set_ylim(0, 1); ax3.set_ylabel("200-3500 Hz band ratio", color="#2a9d5c")
    for s in sections:
        axs[1].axvline(s["start"], color="#ff8800", lw=2.5)
    for ax in axs:
        ax.set_xlim(0, dur); ax.set_xticks(np.arange(0, dur, 10)); ax.set_xticks(np.arange(0, dur, 1), minor=True)
        ax.grid(which="major", axis="x", alpha=0.5); ax.grid(which="minor", axis="x", alpha=0.15)
    axs[1].set_xlabel("seconds")
    axs[1].set_title("rough vocals (full mix)", loc="left")
    fig.savefig(OUT / "view-global.png"); plt.close(fig)
    print(f"done in {time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
