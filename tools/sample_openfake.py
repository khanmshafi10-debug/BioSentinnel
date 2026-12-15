"""Sample a modern real-vs-AI image test set from OpenFake (ComplexDataLab, test split, CC BY-NC 4.0).

Uses the Hugging Face dataset-viewer API, so only the chosen images are downloaded (the parquet shards are 5 GB).

    .venv\\Scripts\\python tools\\sample_openfake.py

Output: data/image_bench_modern/{real,fake}/<source>__<row_id>.<ext>
Real: DOCCI (high-resolution camera photos) and some ImageNet. Fake: 2025-2026 generators, stratified.
"""
from __future__ import annotations

import json
import random
import time
import urllib.parse
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "image_bench_modern"
API = "https://datasets-server.huggingface.co/filter"
DATASET = "ComplexDataLab/OpenFake"
PLAN = {   # source -> images
    "docci": 140, "imagenet": 40,
    "gpt-image-1.5": 22, "gpt-image-2": 18, "nano-banana-pro": 15, "midjourney-7": 22, "flux.2-klein-9b": 20,
    "z-image-turbo": 18, "seedream-v5.0": 15, "sora-2": 12, "veo-3": 12, "recraft-v3": 10, "ideogram-2.0": 10,
    "ernie-image": 8, "illustrious": 8,
}


def get(url: str, **kw) -> requests.Response:
    for attempt in range(12):
        try:
            r = requests.get(url, timeout=120, **kw)
            if r.status_code == 200:
                return r
            if r.status_code in (429, 500, 502, 503, 504):
                time.sleep(5 * (attempt + 1))
                continue
            r.raise_for_status()
        except requests.RequestException:
            time.sleep(5 * (attempt + 1))
    raise IOError(f"failed: {url[:120]}")


def rows_for(model: str, n: int, rng: random.Random) -> list[dict]:
    where = urllib.parse.quote(f"\"model\"='{model}'")
    first = get(f"{API}?dataset={DATASET}&config=core&split=test&where={where}&offset=0&length=1").json()
    total = first.get("num_rows_total", 0)
    # a few random windows of up to 25 rows (one request each), then a random pick inside them
    out: list[dict] = []
    windows = max(1, -(-n // 12))
    starts = sorted(rng.sample(range(max(total - 25, 1)), min(windows, max(total - 25, 1))))
    for off in starts:
        d = get(f"{API}?dataset={DATASET}&config=core&split=test&where={where}&offset={off}&length=25").json()
        out += [r["row"] for r in d.get("rows", [])]
    seen = {}
    for row in out:
        seen.setdefault(row["row_id"], row)
    rows = list(seen.values())
    return rng.sample(rows, min(n, len(rows)))


def main() -> None:
    rng = random.Random(11)
    manifest = []
    for model, n in PLAN.items():
        rows = rows_for(model, n, rng)
        print(f"{model}: {len(rows)} rows", flush=True)
        for row in rows:
            label = "real" if row["label"] == "real" else "fake"
            src = row["image"]["src"]
            ext = Path(urllib.parse.urlparse(src).path).suffix or ".jpg"
            dest = OUT / label / f"{model}__{row['row_id'][-12:]}{ext}"
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not dest.exists():
                dest.write_bytes(get(src).content)
            manifest.append({"file": dest.relative_to(OUT).as_posix(), "label": label, "model": model,
                             "release_date": row.get("release_date"), "width": row["image"].get("width"),
                             "height": row["image"].get("height")})
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=1))
    print("SAMPLE_DONE", len(manifest), flush=True)


if __name__ == "__main__":
    main()
