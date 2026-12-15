#!/usr/bin/env python
"""Run the training-free pulse (rPPG) analysis on a video and plot the result.

Needs no model weights.  With ``--synthetic`` it builds a real-style (planted
72 bpm pulse) and a fake-style (no pulse) clip so you can see what the pulse
branch looks for.  On a real video, face detection uses MTCNN (facenet-pytorch).

    python scripts/demo_rppg.py --synthetic --out docs/rppg_demo.png
    python scripts/demo_rppg.py --video clip.mp4 --out pulse.png
"""
from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sentinel.preprocess import video as pv       # noqa: E402
from sentinel.signals import rppg                 # noqa: E402
from sentinel.synthetic import face_box, write_clip  # noqa: E402


def analyse(path, detector):
    vd = pv.process_video(path, detector)
    p = rppg.pulse_inputs(vd.rgb, vd.fps)
    f, power = rppg.spectrum(p["pos"], p["fs"])
    return p, f, power


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--video")
    ap.add_argument("--synthetic", action="store_true")
    ap.add_argument("--out", default="pulse.png")
    args = ap.parse_args()
    if not args.video and not args.synthetic:
        ap.error("give --video PATH or --synthetic")

    runs = []
    if args.synthetic:
        tmp = Path(tempfile.mkdtemp())
        det = pv.FaceDetector("fixed", box=face_box(320, 240))
        for name, bpm in (("synthetic 'real' (72 bpm planted)", 72), ("synthetic 'fake' (no pulse)", None)):
            runs.append((name, *analyse(write_clip(tmp / f"{bpm}.mp4", 10, 30, (320, 240), bpm=bpm), det)))
    else:
        runs.append((Path(args.video).name, *analyse(args.video, pv.FaceDetector("auto"))))

    fig, axes = plt.subplots(len(runs), 2, figsize=(11, 3.2 * len(runs)), squeeze=False)
    for row, (name, p, f, power) in zip(axes, runs):
        st = p["clip_stats"]["pos"]
        t = [i / p["fs"] for i in range(len(p["pos"]))]
        row[0].plot(t, p["pos"], lw=1.2, label="POS")
        row[0].plot(t, p["chrom"], lw=1.0, alpha=0.7, label="CHROM")
        row[0].set(title=name, xlabel="time (s)", ylabel="pulse (z-score)")
        row[0].legend(loc="upper right")
        band = (f >= 0.5) & (f <= 4.0)
        row[1].plot(f[band], power[band] / power[band].max(), color="tab:red")
        row[1].axvspan(0.7, 3.0, alpha=0.08)
        row[1].set(title=f"spectrum  |  peak {st['bpm']:.0f} bpm, SNR {st['snr_db']:.1f} dB, "
                         f"peak ratio {st['peak_ratio']:.2f}", xlabel="frequency (Hz)")
        print(f"{name}: {st['bpm']:.1f} bpm  SNR {st['snr_db']:.1f} dB  peak-ratio {st['peak_ratio']:.2f}")
    fig.tight_layout()
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(args.out, dpi=130)
    print("saved", args.out)


if __name__ == "__main__":
    main()
