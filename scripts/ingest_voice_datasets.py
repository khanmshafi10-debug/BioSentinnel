#!/usr/bin/env python
"""Turn In-the-Wild and MLAAD-tiny into the audio feature cache with honest, group-disjoint splits.

* **In-the-Wild** (mueller91/In-the-Wild, CC-BY-SA-4.0): real and deepfake speech of 58 public figures.
  ``meta.csv`` = file, speaker, label (``spoof`` / ``bona-fide``).  Split **by speaker** (70/10/20), so test
  speakers are never heard in training - otherwise a model can learn voices instead of fakery.
* **MLAAD-tiny** (mueller91/MLAAD-tiny, spoofs CC-BY-NC-4.0, bona fide from M-AILABS): ``fake/<lang>/<tts>/*.wav``
  from 64 TTS systems and ``original/<lang>/...`` genuine audiobook speech.  Fakes are split **by TTS system**
  (test systems never seen in training); genuine speech by speaker/book folder.

Cache: ``cache/itw`` and ``cache/mlaad`` (label 1 = fake), audio clipped to the first ``--max-seconds``.

    python scripts/ingest_voice_datasets.py --itw data/itw/release_in_the_wild --mlaad data/mlaad_tiny --out cache
"""
from __future__ import annotations

import os

for _v in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
    os.environ.setdefault(_v, "1")

import argparse
import csv
import hashlib
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sentinel import config as C                                   # noqa: E402
from sentinel.data import cache                                    # noqa: E402
from sentinel.signals import audio_features as af                  # noqa: E402

MAX_SECONDS = 12.0


def group_split(key: str, salt: str) -> str:
    u = int(hashlib.md5(f"{salt}:{key}".encode()).hexdigest(), 16) % 10_000 / 10_000
    return "train" if u < 0.70 else "val" if u < 0.80 else "test"


def _read(path: str) -> np.ndarray:
    import soundfile as sf
    from sentinel.preprocess.audio import _to_float_mono
    from sentinel.signals.audio_features import resample_audio
    data, rate = sf.read(path, dtype="float32", always_2d=False, frames=int(MAX_SECONDS * 48000))
    x = resample_audio(_to_float_mono(np.asarray(data)), rate, C.AUDIO_SR)
    return x[: int(MAX_SECONDS * C.AUDIO_SR)]


def _work(job):
    src, cid, meta, out = job
    d = Path(out) / cid
    if (d / "meta.json").exists():
        return None
    try:
        x = _read(src)
        if len(x) < C.AUDIO_SR:                                    # < 1 s of audio: skip
            return f"{cid}: too short"
        cache.save_audio_sample(d, af.extract_features(x), meta)
        return None
    except Exception as e:                                         # noqa: BLE001
        return f"{cid}: {type(e).__name__}: {e}"


def itw_jobs(root: Path, out: Path) -> list:
    meta_csv = next(root.rglob("meta.csv"))
    base = meta_csv.parent
    jobs = []
    with meta_csv.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            label = 0 if row["label"].strip().lower().startswith("bona") else 1
            stem = Path(row["file"]).stem
            meta = {"id": f"itw_{stem}", "dataset": "itw", "split": group_split(row["speaker"], "itw"),
                    "label": label, "method": f"{'fake' if label else 'real'}|{row['speaker']}"}
            jobs.append((str(base / row["file"]), meta["id"], meta, str(out)))
    return jobs


def mlaad_jobs(root: Path, out: Path) -> list:
    jobs = []
    for wav in sorted(root.rglob("*.wav")):
        rel = wav.relative_to(root).parts
        if rel[0] == "fake" and len(rel) >= 4:                     # fake/<lang>/<system>/<file>
            label, group, method = 1, rel[2], f"{rel[1]}|{rel[2]}"
        elif rel[0] == "original" and len(rel) >= 3:               # original/<lang>/<speaker or book>/...
            label, group, method = 0, "/".join(rel[1:3]), f"{rel[1]}|bonafide"
        else:
            continue
        cid = "mlaad_" + hashlib.md5("/".join(rel).encode()).hexdigest()[:16]
        meta = {"id": cid, "dataset": "mlaad", "split": group_split(group, "mlaad" if label else "mlaad-real"),
                "label": label, "method": method, "group": group}
        jobs.append((str(wav), cid, meta, str(out)))
    return jobs


def run(name: str, jobs: list, out: Path, workers: int):
    out.mkdir(parents=True, exist_ok=True)
    t0, errors = time.time(), []
    print(f"[{name}] {len(jobs)} files", flush=True)
    with ProcessPoolExecutor(workers) as pool:
        for k, err in enumerate(pool.map(_work, jobs, chunksize=16), 1):
            if err:
                errors.append(err)
            if k % 2000 == 0 or k == len(jobs):
                print(f"  [{name}] {k}/{len(jobs)}  errors {len(errors)}  ({time.time() - t0:.0f}s)", flush=True)
    rows = []
    for mj in out.glob("*/meta.json"):
        m = cache.load_meta(mj.parent)
        rows.append({"id": m["id"], "dataset": m["dataset"], "split": m["split"], "label": m["label"],
                     "method": m["method"], "dir": mj.parent.name})
    cache.write_index(out / "index.csv", rows)
    from collections import Counter
    print(f"[{name}] index: {dict(Counter((r['split'], r['label']) for r in rows))}", flush=True)
    for e in errors[:5]:
        print("  error:", e)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--itw")
    ap.add_argument("--mlaad")
    ap.add_argument("--out", default="cache")
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()
    if args.mlaad:
        run("mlaad", mlaad_jobs(Path(args.mlaad), Path(args.out) / "mlaad"), Path(args.out) / "mlaad", args.workers)
    if args.itw:
        run("itw", itw_jobs(Path(args.itw), Path(args.out) / "itw"), Path(args.out) / "itw", args.workers)


if __name__ == "__main__":
    main()
