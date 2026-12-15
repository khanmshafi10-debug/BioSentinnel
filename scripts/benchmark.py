#!/usr/bin/env python
"""Measure end-to-end latency against the "< 3 s per 10 s clip on a GPU" target.

    python scripts/benchmark.py --video clip10s.mp4 --weights weights --runs 10

The first run (CUDA warm-up, cuDNN autotune) is reported separately and excluded
from the mean.  Per-stage timings come from the pipeline itself.
"""
from __future__ import annotations

import argparse
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sentinel.pipeline import SentinelPipeline  # noqa: E402

TARGET_SECONDS = 3.0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--video", required=True)
    ap.add_argument("--weights", default="weights")
    ap.add_argument("--runs", type=int, default=10)
    ap.add_argument("--device", default=None)
    args = ap.parse_args()
    pipe = SentinelPipeline(args.weights, args.device)
    first = pipe.analyze(args.video)
    print(f"device={pipe.scorer.device}  clip={first['video']['duration']:.1f}s  "
          f"warm-up run {first['timing_sec']['total']:.2f}s")
    runs = [pipe.analyze(args.video) for _ in range(args.runs)]
    totals = [r["timing_sec"]["total"] for r in runs]
    mean, worst = statistics.mean(totals), max(totals)
    for stage in runs[0]["timing_sec"]:
        if stage != "total":
            print(f"  {stage:14s} {statistics.mean(r['timing_sec'][stage] for r in runs):.3f}s")
    print(f"mean {mean:.2f}s   worst {worst:.2f}s   target < {TARGET_SECONDS}s for a 10 s clip: "
          f"{'PASS' if mean < TARGET_SECONDS and pipe.scorer.device.startswith('cuda') else 'NOT MET / not on GPU'}")


if __name__ == "__main__":
    main()
