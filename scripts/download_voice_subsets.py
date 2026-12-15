#!/usr/bin/env python
"""Download balanced subsets of MLAAD-tiny and In-the-Wild when bandwidth is limited.

* MLAAD-tiny: ``--mlaad-per-system`` fake files from EVERY TTS system (all 64 kept) and ``--mlaad-real`` genuine
  files spread over all speaker/book folders, fetched in parallel (already present files are skipped).
* In-the-Wild: the dataset is one 7.8 GB zip.  Instead of downloading it, the zip's central directory is read via
  HTTP Range requests and only the chosen clips are fetched: up to ``--itw-per-speaker`` real and the same number of
  fake clips for each of the 58 speakers.  A matching ``meta.csv`` is written next to the clips.

    python scripts/download_voice_subsets.py --mlaad-dir data/mlaad_tiny --itw-dir data/itw
"""
from __future__ import annotations

import argparse
import csv
import io
import random
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests

ITW_URL = "https://huggingface.co/datasets/mueller91/In-the-Wild/resolve/main/release_in_the_wild.zip"


# ------------------------------------------------------------------------------------------------- MLAAD
def mlaad_subset(out: Path, per_system: int, n_real: int, workers: int, seed: int) -> None:
    from huggingface_hub import HfApi, hf_hub_download
    files = [f for f in HfApi().list_repo_files("mueller91/MLAAD-tiny", repo_type="dataset") if f.endswith(".wav")]
    rng = random.Random(seed)
    fake, real = defaultdict(list), defaultdict(list)
    for f in files:
        parts = f.split("/")
        if parts[0] == "fake" and len(parts) >= 4:
            fake["/".join(parts[1:3])].append(f)
        elif parts[0] == "original" and len(parts) >= 3:
            real["/".join(parts[1:3])].append(f)
    chosen = [g for v in fake.values() for g in rng.sample(v, min(per_system, len(v)))]
    per_folder = max(1, n_real // max(len(real), 1))
    reals = [g for v in real.values() for g in rng.sample(v, min(per_folder, len(v)))]
    chosen += reals[:n_real]
    todo = [f for f in chosen if not (out / f).exists()]
    print(f"[mlaad] {len(fake)} TTS systems, {len(real)} genuine folders -> {len(chosen)} files "
          f"({len(chosen) - len(reals[:n_real])} fake, {len(reals[:n_real])} real); {len(todo)} to download", flush=True)
    t0, done = time.time(), 0
    with ThreadPoolExecutor(workers) as pool:
        futs = [pool.submit(hf_hub_download, "mueller91/MLAAD-tiny", f, repo_type="dataset", local_dir=str(out))
                for f in todo]
        for fut in as_completed(futs):
            try:
                fut.result()
            except Exception as e:                                   # noqa: BLE001
                print("  [mlaad] failed:", str(e)[:120], flush=True)
            done += 1
            if done % 500 == 0 or done == len(todo):
                print(f"  [mlaad] {done}/{len(todo)} ({time.time() - t0:.0f}s)", flush=True)


# ------------------------------------------------------------------------------------------- remote zip
class HttpRangeFile(io.RawIOBase):
    """Seekable read-only file over HTTP Range requests (enough for ``zipfile``)."""

    def __init__(self, url: str, session: requests.Session):
        self.base, self.s, self.pos = url, session, 0
        self._resolve()

    def _resolve(self):
        """(Re-)resolve the signed CDN URL - it expires, after which range requests return an error page."""
        r = self.s.get(self.base, headers={"Range": "bytes=0-0"}, stream=True, timeout=60)
        r.close()
        self.url = r.url
        self.size = int(r.headers["Content-Range"].split("/")[-1])

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, off, whence=0):
        self.pos = off if whence == 0 else self.pos + off if whence == 1 else self.size + off
        return self.pos

    def readinto(self, b):
        if self.pos >= self.size:
            return 0
        end = min(self.pos + len(b), self.size) - 1
        for attempt in range(6):
            try:
                r = self.s.get(self.url, headers={"Range": f"bytes={self.pos}-{end}"}, timeout=120)
                if r.status_code == 206 and len(r.content) == end - self.pos + 1:
                    data = r.content
                    break
                self._resolve()                                      # expired link / throttled: refresh, retry
            except requests.RequestException:
                pass
            time.sleep(2 * (attempt + 1))
        else:
            raise OSError("range request failed")
        n = len(data)
        b[:n] = data
        self.pos += n
        return n


def _open_zip():
    import zipfile
    s = requests.Session()
    return zipfile.ZipFile(io.BufferedReader(HttpRangeFile(ITW_URL, s), buffer_size=1 << 18))


def itw_subset(out: Path, per_speaker: int, workers: int, seed: int) -> None:
    zf = _open_zip()
    meta_name = next(n for n in zf.namelist() if n.endswith("meta.csv"))
    prefix = meta_name[: -len("meta.csv")]
    rows = list(csv.DictReader(io.TextIOWrapper(io.BytesIO(zf.read(meta_name)), encoding="utf-8")))
    rng = random.Random(seed)
    groups = defaultdict(list)
    for r in rows:
        groups[(r["speaker"], r["label"])].append(r)
    chosen = [r for g in groups.values() for r in rng.sample(g, min(per_speaker, len(g)))]
    base = out / "release_in_the_wild"
    base.mkdir(parents=True, exist_ok=True)
    todo = [r for r in chosen if not (base / r["file"]).exists()]
    print(f"[itw] {len(rows)} clips, {len({r['speaker'] for r in rows})} speakers -> {len(chosen)} chosen "
          f"({sum(r['label'] != 'bona-fide' for r in chosen)} fake); {len(todo)} to fetch", flush=True)
    local = threading.local()

    def fetch(r):
        if not hasattr(local, "zf"):
            local.zf = _open_zip()
        (base / r["file"]).write_bytes(local.zf.read(prefix + r["file"]))

    t0, done = time.time(), 0
    with ThreadPoolExecutor(workers) as pool:
        for fut in as_completed([pool.submit(fetch, r) for r in todo]):
            try:
                fut.result()
            except Exception as e:                                   # noqa: BLE001
                print("  [itw] failed:", str(e)[:120], flush=True)
            done += 1
            if done % 500 == 0 or done == len(todo):
                print(f"  [itw] {done}/{len(todo)} ({time.time() - t0:.0f}s)", flush=True)
    have = [r for r in chosen if (base / r["file"]).exists()]
    with (base / "meta.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(have)
    print(f"[itw] meta.csv written with {len(have)} clips", flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mlaad-dir")
    ap.add_argument("--itw-dir")
    ap.add_argument("--mlaad-per-system", type=int, default=50)
    ap.add_argument("--mlaad-real", type=int, default=3000)
    ap.add_argument("--itw-per-speaker", type=int, default=45)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()
    if args.itw_dir:
        itw_subset(Path(args.itw_dir), args.itw_per_speaker, args.workers, args.seed)
    if args.mlaad_dir:
        mlaad_subset(Path(args.mlaad_dir), args.mlaad_per_system, args.mlaad_real, args.workers, args.seed)


if __name__ == "__main__":
    main()
