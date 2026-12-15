#!/usr/bin/env python
"""Turn the Hugging Face parquet mirror of ASVspoof 2019 LA into the audio feature cache.

Mirror: ``Bisher/ASVspoof_2019_LA`` - columns ``audio_file_name, audio{bytes}, system_id, key``.
Its splits map to the official ones: train -> train, validation (= dev) -> val, test (= eval) -> test.

    python scripts/ingest_asvspoof_parquet.py --train data/asvspoof_hf/train.parquet \
        --val data/asvspoof_hf/validation.parquet --test data/asvspoof_hf/test.parquet --out cache

Label convention: 1 = spoof (fake), 0 = bonafide.  ``--max-*`` subsample a split (stratified, seeded) to
keep training and per-epoch validation fast.  Resumable: utterances already cached are skipped.
"""
from __future__ import annotations

import os

# One BLAS/OpenMP thread per worker process: with N workers each spinning N threads the machine
# thrashes (measured ~250x slowdown on a 6-core laptop).  Must be set before numpy is imported.
for _v in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_v, "1")

import argparse
import io
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sentinel import config as C                                   # noqa: E402
from sentinel.data import cache                                    # noqa: E402
from sentinel.signals import audio_features as af                  # noqa: E402


def _work(job):
    """Decode one utterance and write its feature file. Returns (id, error-or-None)."""
    cid, raw, meta, out_dir = job
    d = Path(out_dir) / cid
    if (d / "meta.json").exists():
        return cid, None
    try:
        import soundfile as sf
        from sentinel.preprocess.audio import _to_float_mono
        from sentinel.signals.audio_features import resample_audio
        data, rate = sf.read(io.BytesIO(raw), dtype="float32", always_2d=False)
        x = resample_audio(_to_float_mono(np.asarray(data)), rate, C.AUDIO_SR)
        cache.save_audio_sample(d, af.extract_features(x), meta)
        return cid, None
    except Exception as e:                                          # noqa: BLE001
        return cid, f"{type(e).__name__}: {e}"


def _select(path: str, limit: int, seed: int):
    """Row indices to keep, stratified by label, without loading the audio column."""
    import pyarrow.parquet as pq
    keys = pq.read_table(path, columns=["key"]).column("key").to_numpy()
    idx = np.arange(len(keys))
    if not limit or limit >= len(keys):
        return idx, keys
    rng = np.random.default_rng(seed)
    keep = []
    for k in np.unique(keys):
        cls = idx[keys == k]
        keep.append(rng.choice(cls, size=max(1, round(limit * len(cls) / len(keys))), replace=False))
    return np.sort(np.concatenate(keep)), keys


def ingest(path: str, split: str, limit: int, out: Path, workers: int, seed: int) -> list[dict]:
    import pyarrow.parquet as pq
    keep, keys = _select(path, limit, seed)
    keep_set = set(keep.tolist())
    pf = pq.ParquetFile(path)
    print(f"[{split}] {len(keep)} of {pf.metadata.num_rows} utterances from {path}", flush=True)
    rows, jobs, row_no, done, t0 = [], [], 0, 0, time.time()
    pool = ProcessPoolExecutor(workers)

    def flush():
        nonlocal done
        for cid, err in pool.map(_work, jobs, chunksize=16):
            done += 1
            if err:
                print(f"  failed {cid}: {err}", flush=True)
        jobs.clear()
        print(f"  [{split}] {done}/{len(keep)}  ({time.time() - t0:.0f}s)", flush=True)

    for batch in pf.iter_batches(batch_size=256, columns=["audio_file_name", "audio", "system_id", "key"]):
        cols = batch.to_pydict()
        for i in range(batch.num_rows):
            if row_no in keep_set:
                cid = f"asv_{cols['audio_file_name'][i]}"
                label = int(cols["key"][i])                          # 0 bonafide, 1 spoof
                meta = {"id": cid, "dataset": "asvspoof", "split": split, "label": label,
                        "method": "bonafide" if label == 0 else str(cols["system_id"][i])}
                jobs.append((cid, cols["audio"][i]["bytes"], meta, str(out)))
                rows.append({**{k: meta[k] for k in ("id", "dataset", "split", "label", "method")}, "dir": cid})
            row_no += 1
        if len(jobs) >= 2048:
            flush()
    if jobs:
        flush()
    pool.shutdown()
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--train")
    ap.add_argument("--val")
    ap.add_argument("--test")
    ap.add_argument("--out", default="cache")
    ap.add_argument("--max-train", type=int, default=0)
    ap.add_argument("--max-val", type=int, default=6000)
    ap.add_argument("--max-test", type=int, default=12000)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()

    out = Path(args.out) / "asvspoof"
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for split, path, limit in (("train", args.train, args.max_train), ("val", args.val, args.max_val),
                               ("test", args.test, args.max_test)):
        if path:
            rows += ingest(path, split, limit, out, args.workers, args.seed)
    # rebuild the index from disk so repeated / partial runs stay consistent
    existing = {}
    for mj in out.glob("*/meta.json"):
        m = cache.load_meta(mj.parent)
        existing[m["id"]] = {"id": m["id"], "dataset": "asvspoof", "split": m["split"], "label": m["label"],
                             "method": m["method"], "dir": mj.parent.name}
    cache.write_index(out / "index.csv", list(existing.values()))
    from collections import Counter
    print("index:", out / "index.csv", dict(Counter((r["split"], r["label"]) for r in existing.values())))


if __name__ == "__main__":
    main()
