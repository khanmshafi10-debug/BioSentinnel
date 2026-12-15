"""Download a random, balanced sample of a remote image benchmark zip without fetching the whole archive.

Reads the zip's central directory and the chosen members with HTTP range requests.

    .venv\\Scripts\\python tools\\sample_image_benchmark.py --n 200

Source: emiliiia/ai-generated-image-detection-benchmark (Hugging Face, November 2026): 4,000 real and 4,000
AI-generated images in train/0_real and train/1_fake. Output: data/image_bench/{real,fake}/.
"""
from __future__ import annotations

import argparse
import io
import random
import time
import zipfile
from pathlib import Path

import requests

URL = ("https://huggingface.co/datasets/emiliiia/ai-generated-image-detection-benchmark/resolve/main/"
       "dataset.zip?download=true")
ROOT = Path(__file__).resolve().parents[1]


class HttpFile(io.RawIOBase):
    """Seekable read-only file over HTTP range requests (enough for zipfile)."""

    def __init__(self, url: str):
        self.s = requests.Session()
        r = self.s.head(url, allow_redirects=True, timeout=60)
        r.raise_for_status()
        self.url = r.url                                  # follow the CDN redirect once
        self.size = int(r.headers["Content-Length"])
        self.pos = 0

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, off, whence=0):
        self.pos = {0: off, 1: self.pos + off, 2: self.size + off}[whence]
        return self.pos

    def read(self, n=-1):
        if n is None or n < 0:
            n = self.size - self.pos
        if n == 0 or self.pos >= self.size:
            return b""
        end = min(self.pos + n, self.size) - 1
        for attempt in range(20):
            try:
                r = self.s.get(self.url, headers={"Range": f"bytes={self.pos}-{end}"}, timeout=120)
                r.raise_for_status()
                data = r.content
                break
            except requests.RequestException:
                time.sleep(min(60, 3 * (attempt + 1)))
        else:
            raise IOError("range request failed repeatedly")
        self.pos += len(data)
        return data


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=200, help="images per class")
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    out = ROOT / "data" / "image_bench"
    zf = zipfile.ZipFile(HttpFile(URL))                  # zipfile only needs read/seek/tell
    names = [i for i in zf.infolist() if not i.is_dir()]
    rng = random.Random(args.seed)
    for cls, folder in (("real", "/0_real/"), ("fake", "/1_fake/")):
        pool = [i for i in names if folder in i.filename and "/train/" in i.filename]
        pick = rng.sample(pool, min(args.n, len(pool)))
        (out / cls).mkdir(parents=True, exist_ok=True)
        print(f"{cls}: {len(pool)} in archive, taking {len(pick)}", flush=True)
        for k, info in enumerate(pick, 1):
            dest = out / cls / Path(info.filename).name
            if dest.exists() and dest.stat().st_size == info.file_size:
                continue
            dest.write_bytes(zf.read(info))
            if k % 25 == 0:
                print(f"  {cls} {k}/{len(pick)}", flush=True)
    print("SAMPLE_DONE", flush=True)


if __name__ == "__main__":
    main()
