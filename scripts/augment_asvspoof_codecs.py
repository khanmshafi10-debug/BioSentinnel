#!/usr/bin/env python
"""Add codec-augmented copies of ASVspoof 2019 LA utterances to the audio feature cache.

Why: a voice model trained only on lossless studio audio learns "lossy codec = fake" - measured in this project,
a genuine recording scored 0.00 as FLAC but 1.00 (fake) as MP3 192k or Opus 32k.  Real voice files are mostly
MP3 / AAC / Opus.  Giving genuine *and* spoofed speech the same codecs removes that shortcut (the idea behind the
ASVspoof 2021 LA codec conditions).

Each selected utterance gets one copy, passed through a randomly chosen (seeded) codec and decoded back:

    mp3 32-192 kbps | aac 48-160 kbps | opus 16-64 kbps | vorbis 48-128 kbps | telephone (8 kHz mu-law)

New cache entries: ``asv_<utt>__<codec>`` with the same split and label, ``method = "<attack>|<codec>"``.

    python scripts/augment_asvspoof_codecs.py --train data/asvspoof_hf/train.parquet \
        --val data/asvspoof_hf/validation.parquet --test data/asvspoof_hf/test.parquet --out cache
"""
from __future__ import annotations

import os

for _v in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
    os.environ.setdefault(_v, "1")

import argparse
import hashlib
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sentinel import config as C                                   # noqa: E402
from sentinel.data import cache                                    # noqa: E402
from sentinel.signals import audio_features as af                  # noqa: E402

CODECS = ("mp3", "aac", "opus", "vorbis", "telephone")


def _pick(key: str) -> tuple[str, list[str], str]:
    """Deterministic codec choice for one utterance -> (name, ffmpeg encode args, container)."""
    h = int(hashlib.md5(key.encode()).hexdigest(), 16)
    codec = CODECS[h % len(CODECS)]
    r = (h >> 8) % 1000 / 1000
    if codec == "mp3":
        br = int(32 + r * 160)
        return f"mp3_{br}k", ["-c:a", "libmp3lame", "-b:a", f"{br}k"], "mp3"
    if codec == "aac":
        br = int(48 + r * 112)
        return f"aac_{br}k", ["-c:a", "aac", "-b:a", f"{br}k"], "adts"
    if codec == "opus":
        br = int(16 + r * 48)
        return f"opus_{br}k", ["-c:a", "libopus", "-b:a", f"{br}k"], "ogg"
    if codec == "vorbis":                          # quality-based: libvorbis rejects many bitrates at 16 kHz
        q = int(1 + r * 5)
        return f"vorbis_q{q}", ["-c:a", "libvorbis", "-q:a", str(q)], "ogg"
    return "telephone", ["-ar", "8000", "-c:a", "pcm_mulaw"], "wav"


def _codec_roundtrip(raw: bytes, enc_args: list[str], fmt: str) -> np.ndarray:
    enc = subprocess.run(["ffmpeg", "-v", "error", "-i", "pipe:0", "-ac", "1", *enc_args, "-f", fmt, "pipe:1"],
                         input=raw, capture_output=True, timeout=60)
    if enc.returncode or not enc.stdout:
        raise RuntimeError(enc.stderr.decode(errors="replace")[:200])
    dec = subprocess.run(["ffmpeg", "-v", "error", "-i", "pipe:0", "-ac", "1", "-ar", str(C.AUDIO_SR),
                          "-f", "s16le", "pipe:1"], input=enc.stdout, capture_output=True, timeout=60)
    if dec.returncode or not dec.stdout:
        raise RuntimeError(dec.stderr.decode(errors="replace")[:200])
    return np.frombuffer(dec.stdout, dtype=np.int16).astype(np.float32) / 32768.0


def _work(job):
    utt, raw, label, method, split, out = job
    name, enc_args, fmt = _pick(utt)
    cid = f"asv_{utt}__{name.split('_')[0]}"
    d = Path(out) / cid
    if (d / "meta.json").exists():
        return None
    try:
        x = _codec_roundtrip(raw, enc_args, fmt)
        meta = {"id": cid, "dataset": "asvspoof", "split": split, "label": label, "method": f"{method}|{name}"}
        cache.save_audio_sample(d, af.extract_features(x), meta)
        return None
    except Exception as e:                                         # noqa: BLE001
        return f"{cid}: {type(e).__name__}: {e}"


def augment(path: str, split: str, limit: int, out: Path, workers: int, seed: int):
    import pyarrow.parquet as pq
    keys = pq.read_table(path, columns=["key"]).column("key").to_numpy()
    rng = np.random.default_rng(seed)
    keep = None
    if limit and limit < len(keys):
        # genuine speech is rare (~10 %) but is what must stop looking "fake" after a codec: keep as much as
        # possible - all of it for train, half of the budget for val/test (balanced measurement)
        bona, spoof = np.flatnonzero(keys == 0), np.flatnonzero(keys == 1)
        n_b = len(bona) if split == "train" else min(len(bona), limit // 2)
        n_b = min(n_b, limit)
        keep = set(rng.choice(bona, n_b, replace=False).tolist())
        keep |= set(rng.choice(spoof, min(len(spoof), limit - n_b), replace=False).tolist())
    pf = pq.ParquetFile(path)
    jobs, row, t0, errors, done = [], 0, time.time(), [], 0
    pool = ProcessPoolExecutor(workers)
    print(f"[{split}] {len(keep) if keep else len(keys)} utterances from {path}", flush=True)

    def flush():
        nonlocal done
        for err in pool.map(_work, jobs, chunksize=8):
            done += 1
            if err:
                errors.append(err)
        jobs.clear()
        print(f"  [{split}] {done} done, {len(errors)} errors ({time.time() - t0:.0f}s)", flush=True)

    for batch in pf.iter_batches(batch_size=256, columns=["audio_file_name", "audio", "system_id", "key"]):
        d = batch.to_pydict()
        for i in range(batch.num_rows):
            if keep is None or row in keep:
                label = int(d["key"][i])
                method = "bonafide" if label == 0 else str(d["system_id"][i])
                jobs.append((d["audio_file_name"][i], d["audio"][i]["bytes"], label, method, split, str(out)))
            row += 1
        if len(jobs) >= 1024:
            flush()
    if jobs:
        flush()
    pool.shutdown()
    for e in errors[:5]:
        print("  error:", e)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--train")
    ap.add_argument("--val")
    ap.add_argument("--test")
    ap.add_argument("--out", default="cache")
    ap.add_argument("--max-train", type=int, default=12000, help="0 = every training utterance")
    ap.add_argument("--max-val", type=int, default=3000)
    ap.add_argument("--max-test", type=int, default=3000)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args()
    out = Path(args.out) / "asvspoof"
    for split, path, limit in (("train", args.train, args.max_train), ("val", args.val, args.max_val),
                               ("test", args.test, args.max_test)):
        if path:
            augment(path, split, limit, out, args.workers, args.seed)
    rows = {}
    for mj in out.glob("*/meta.json"):
        m = cache.load_meta(mj.parent)
        rows[m["id"]] = {"id": m["id"], "dataset": "asvspoof", "split": m["split"], "label": m["label"],
                         "method": m["method"], "dir": mj.parent.name}
    cache.write_index(out / "index.csv", list(rows.values()))
    from collections import Counter
    print("index:", dict(Counter((r["split"], "codec" if "|" in r["method"] else "clean") for r in rows.values())))


if __name__ == "__main__":
    main()
