#!/usr/bin/env python
"""Pre-process a dataset into the on-disk cache (resumable).

Example (FaceForensics++, c23)::

    python scripts/preprocess.py --dataset ffpp --root /data/FaceForensics \\
        --splits /data/FaceForensics/splits --out cache --device cuda

Per clip it stores face crops, landmarks, the skin-colour trace, rPPG windows
and (if the clip has audio) the audio features.  Clips that cannot be decoded or
have no usable face are logged to ``<out>/<dataset>/failures.log`` and skipped.
"""
from __future__ import annotations

import argparse
import sys
import traceback
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sentinel import config as C                                    # noqa: E402
from sentinel.data import cache                                     # noqa: E402
from sentinel.data.datasets import ADAPTERS, Item                   # noqa: E402
from sentinel.preprocess import audio as paudio                     # noqa: E402
from sentinel.preprocess import video as pv                         # noqa: E402
from sentinel.signals import audio_features as af                   # noqa: E402
from sentinel.signals import rppg                                   # noqa: E402

_DET = None


def _init(detector: str, device: str):
    global _DET
    _DET = None if detector == "none" else pv.FaceDetector(detector, device=device)


def _process(job):
    item, out_dir = job
    d = Path(out_dir) / item.id
    if (d / "meta.json").exists():
        return item.id, "cached", None
    meta = {"id": item.id, "dataset": item.dataset, "split": item.split, "label": item.label,
            "method": item.method}
    try:
        if item.dataset == "asvspoof":
            x = paudio.read_speech_file(item.path)
            cache.save_audio_sample(d, af.extract_features(x), meta)
            return item.id, "ok", None
        vd = pv.process_video(item.path, _DET)
        x = paudio.audio_from_video(item.path)
        feat = af.extract_features(x) if x is not None else None
        cache.save_sample(d, vd, feat, meta)
        try:
            p = rppg.pulse_inputs(vd.rgb, vd.fps)
            np.savez_compressed(d / "pulse.npz", wave=p["wave"], psd=p["psd"], stats=p["stats"])
        except ValueError:
            pass                      # clip shorter than one 5 s window: no pulse samples
        return item.id, "ok", None
    except (pv.NoFaceError, pv.VideoError, ValueError, RuntimeError) as e:
        return item.id, "failed", f"{type(e).__name__}: {e}"
    except Exception:                                                # noqa: BLE001
        return item.id, "failed", traceback.format_exc(limit=3)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dataset", required=True, choices=sorted(ADAPTERS))
    ap.add_argument("--root", required=True, help="dataset root folder")
    ap.add_argument("--out", default="cache")
    ap.add_argument("--splits", help="FaceForensics++: folder with train/val/test.json")
    ap.add_argument("--compression", default="c23")
    ap.add_argument("--max-videos", type=int, default=10_000, help="DFDC subset size")
    ap.add_argument("--limit", type=int, default=0, help="debug: only the first N items")
    ap.add_argument("--detector", default="auto", choices=["auto", "mtcnn", "haar"])
    ap.add_argument("--device", default="cpu", help="device for MTCNN: cpu or cuda")
    ap.add_argument("--workers", type=int, default=1, help=">1 forces CPU detection")
    args = ap.parse_args()

    if args.dataset == "ffpp":
        if not args.splits:
            ap.error("--splits is required for ffpp")
        items = ADAPTERS["ffpp"](args.root, args.splits, args.compression)
    elif args.dataset == "dfdc":
        items = ADAPTERS["dfdc"](args.root, max_videos=args.max_videos)
    else:
        items = ADAPTERS[args.dataset](args.root)
    if args.limit:
        items = items[:args.limit]
    out = Path(args.out) / args.dataset
    out.mkdir(parents=True, exist_ok=True)
    detector = "none" if args.dataset == "asvspoof" else args.detector
    device = "cpu" if args.workers > 1 else args.device
    jobs = [(it, str(out)) for it in items]
    print(f"{len(jobs)} items -> {out}")

    failures = []
    if args.workers > 1:
        pool = ProcessPoolExecutor(args.workers, initializer=_init, initargs=(detector, device))
        results = pool.map(_process, jobs, chunksize=4)
    else:
        _init(detector, device)
        results = map(_process, jobs)
    for n, (iid, status, err) in enumerate(results, 1):
        if status == "failed":
            failures.append(f"{iid}\t{err}")
        if n % 50 == 0 or n == len(jobs):
            print(f"  {n}/{len(jobs)}  failed so far: {len(failures)}", flush=True)
    if failures:
        (out / "failures.log").write_text("\n".join(failures))

    rows = [{"id": it.id, "dataset": it.dataset, "split": it.split, "label": it.label,
             "method": it.method, "dir": it.id} for it in items if (out / it.id / "meta.json").exists()]
    cache.write_index(out / "index.csv", rows)
    print(f"index: {len(rows)} usable clips ({len(failures)} failed) -> {out / 'index.csv'}")


if __name__ == "__main__":
    main()
