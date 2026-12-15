#!/usr/bin/env python
"""End-to-end smoke test on SYNTHETIC data (no datasets, no downloads).

Runs the real code path - cache -> train pulse/audio/visual -> fit fusion ->
evaluate -> full pipeline - on tiny generated clips, so you can confirm the
whole stack works on your GPU before spending hours on FaceForensics++.

    python scripts/smoke_test.py                 # full run (needs torch)
    python scripts/smoke_test.py --build-only    # just build the synthetic caches (no torch)

What it proves: the code runs end to end on your hardware, and the pulse branch
learns a planted heartbeat.  What it does NOT prove: anything about real deepfakes.
The visual branch sees no real signal here (synthetic faces carry no manipulation),
so only "it trains without error" is checked for it.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from scipy.io import wavfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sentinel import config as C                              # noqa: E402
from sentinel.data import cache                               # noqa: E402
from sentinel.preprocess import audio as paudio               # noqa: E402
from sentinel.preprocess import video as pv                   # noqa: E402
from sentinel.signals import audio_features as af             # noqa: E402
from sentinel.signals import rppg                             # noqa: E402
from sentinel.synthetic import face_box, write_clip           # noqa: E402

SIZE = (320, 240)


def _split(k: int) -> str:
    return "train" if k % 10 < 6 else "val" if k % 10 < 8 else "test"


def build_video_cache(out: Path, work: Path, n: int) -> None:
    """``n`` clips with audio; label 1 (fake) = no pulse, label 0 (real) = planted pulse."""
    rng = np.random.default_rng(0)
    det = pv.FaceDetector("fixed", box=face_box(*SIZE))
    rows = []
    for i in range(n):
        label, k = i % 2, i // 2
        cid = f"synth_{i:03d}"
        bpm = None if label else float(rng.uniform(60, 110))
        clip = write_clip(work / f"{cid}.mp4", 8, 30, SIZE, bpm=bpm, with_audio=True, seed=i)
        vd = pv.process_video(clip, det)
        x = paudio.audio_from_video(clip)
        meta = {"id": cid, "dataset": "synth", "split": _split(k), "label": label, "method": "synthetic"}
        d = out / "synth" / cid
        cache.save_sample(d, vd, af.extract_features(x) if x is not None else None, meta)
        p = rppg.pulse_inputs(vd.rgb, vd.fps)
        np.savez_compressed(d / "pulse.npz", wave=p["wave"], psd=p["psd"], stats=p["stats"])
        rows.append({**meta, "dir": cid})
        clip.unlink()
        if (i + 1) % 10 == 0:
            print(f"  video clips {i + 1}/{n}", flush=True)
    cache.write_index(out / "synth" / "index.csv", rows)


def _voice(rng, seconds: float, spoof: bool, sr: int = C.AUDIO_SR) -> np.ndarray:
    t = np.arange(int(seconds * sr)) / sr
    f0 = rng.uniform(100, 200)
    phase = np.zeros_like(t)
    if spoof:                                   # random phase breaks, ~5 per second
        for tj in np.sort(rng.uniform(0, seconds, int(5 * seconds))):
            phase[t >= tj] += rng.uniform(1.5, 3.0)
    env = 0.6 + 0.4 * np.sin(2 * np.pi * rng.uniform(2, 4) * t)
    x = sum(np.sin(2 * np.pi * f0 * h * t + phase) / h for h in range(1, 7)) * env
    return (x / np.abs(x).max() + 0.01 * rng.normal(size=len(t))).astype(np.float32)


def build_audio_cache(out: Path, n: int) -> None:
    rng = np.random.default_rng(1)
    rows = []
    for i in range(n):
        label, k = i % 2, i // 2
        cid = f"synthaudio_{i:03d}"
        meta = {"id": cid, "dataset": "synth_audio", "split": _split(k), "label": label,
                "method": "spoof" if label else "bonafide"}
        cache.save_audio_sample(out / "synth_audio" / cid, af.extract_features(_voice(rng, 3.5, bool(label))), meta)
        rows.append({**meta, "dir": cid})
    cache.write_index(out / "synth_audio" / "index.csv", rows)


def run(step: str, args: list[str]) -> float:
    print(f"\n=== {step}\n$ python {' '.join(args)}", flush=True)
    t = time.time()
    res = subprocess.run([sys.executable, *args], cwd=ROOT)
    if res.returncode != 0:
        sys.exit(f"\nSMOKE TEST FAILED at step: {step}")
    return time.time() - t


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--clips", type=int, default=80)
    ap.add_argument("--utterances", type=int, default=200)
    ap.add_argument("--workdir", default="smoke_work")
    ap.add_argument("--build-only", action="store_true")
    ap.add_argument("--device", default=None)
    args = ap.parse_args()
    work = ROOT / args.workdir
    cache_dir, weights, results = work / "cache", work / "weights", work / "results"
    (work / "clips").mkdir(parents=True, exist_ok=True)
    results.mkdir(parents=True, exist_ok=True)

    t0 = time.time()
    print(f"building {args.clips} synthetic clips ...")
    build_video_cache(cache_dir, work / "clips", args.clips)
    print(f"building {args.utterances} synthetic utterances ...")
    build_audio_cache(cache_dir, args.utterances)
    print(f"caches built in {time.time() - t0:.0f}s -> {cache_dir}")
    if args.build_only:
        return

    try:
        import torch
    except ImportError:
        sys.exit("PyTorch is not installed. Run setup_windows.bat (or pip install torch torchvision).")
    device = args.device or ("cuda" if torch.cuda.is_available() else "cpu")
    print(f"\ntorch {torch.__version__}  device={device}"
          + (f"  gpu={torch.cuda.get_device_name(0)}" if device == "cuda" else
             "  (CPU only: EfficientNet-B4 training will be slow; install the CUDA build of torch)"))

    cs, w = str(cache_dir), str(weights)
    run("train pulse", ["scripts/train_pulse.py", "--cache", cs, "--datasets", "synth", "--out", f"{w}/pulse.pt",
                        "--epochs", "20", "--batch", "32", "--patience", "20", "--device", device])
    run("train audio", ["scripts/train_audio.py", "--cache", cs, "--dataset", "synth_audio", "--out", f"{w}/audio.pt",
                        "--epochs", "10", "--batch", "16", "--workers", "0", "--patience", "10", "--device", device])
    run("train visual (random init, 1 epoch)",
        ["scripts/train_visual.py", "--cache", cs, "--datasets", "synth", "--out", f"{w}/visual.pt", "--no-pretrained",
         "--epochs", "1", "--batch", "2", "--accum", "1", "--workers", "0", "--device", device])
    run("fit fusion", ["scripts/fit_fusion.py", "--cache", cs, "--datasets", "synth", "--weights", w,
                       "--device", device])
    run("evaluate", ["scripts/evaluate.py", "--cache", cs, "--dataset", "synth", "--split", "test", "--weights", w,
                     "--out", str(results / "synth.json"), "--device", device])

    res = json.loads((results / "synth.json").read_text())
    pulse_auc = res["branches"].get("pulse", {}).get("roc_auc", float("nan"))
    audio_auc = res["branches"].get("audio", {}).get("roc_auc", float("nan"))
    print(f"\n=== full pipeline (upload -> report) with the trained weights")
    from sentinel.fusion import LateFusion
    from sentinel.inference import Scorer
    from sentinel.pipeline import SentinelPipeline
    pipe = SentinelPipeline.__new__(SentinelPipeline)
    pipe.scorer = Scorer(weights, device)
    pipe.fusion = LateFusion.load(weights / "fusion.json")
    pipe.detector = pv.FaceDetector("fixed", box=face_box(*SIZE))
    clip = write_clip(work / "clips" / "demo.mp4", 10, 30, SIZE, bpm=72, with_audio=True)
    pipe.analyze(clip)                                              # warm-up
    r = pipe.analyze(clip)
    json.dumps(r)
    print(f"verdict={r['verdict']} p_fake={r['p_fake']:.2f} timing={r['timing_sec']}")

    ok_pulse = pulse_auc >= 0.9
    print("\n================ SMOKE TEST SUMMARY ================")
    print(f"pipeline ran end to end on {device}: YES")
    print(f"pulse branch learned the planted heartbeat (test AUC {pulse_auc:.3f} >= 0.90): "
          f"{'YES' if ok_pulse else 'NO - investigate'}")
    print(f"audio branch test AUC on synthetic phase breaks: {audio_auc:.3f} "
          f"({'learned' if audio_auc >= 0.8 else 'weak - small synthetic set, not conclusive'})")
    print("visual branch: trained 1 epoch without error (synthetic faces carry no manipulation signal)")
    print("These numbers say nothing about real deepfakes. Next: preprocess + train on real datasets.")
    if not ok_pulse:
        sys.exit(1)


if __name__ == "__main__":
    main()
