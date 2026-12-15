#!/usr/bin/env python
"""Fit the late-fusion layer and calibrate FPR <= 3 % decision thresholds.

Run it on a split that NO branch was trained on (e.g. the DFDC ``val`` split,
which has video *and* audio), never on the branches' training data - their
logits there are over-confident and the fusion would learn the wrong weights.

    python scripts/fit_fusion.py --cache cache --datasets dfdc --weights weights
"""
from __future__ import annotations

import argparse
import itertools
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sentinel import config as C                                  # noqa: E402
from sentinel import metrics                                      # noqa: E402
from sentinel.data.cache import read_index                        # noqa: E402
from sentinel.evaluation import BRANCHES, score_rows, stack_logits  # noqa: E402
from sentinel.fusion import LateFusion                            # noqa: E402
from sentinel.inference import Scorer                             # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cache", default="cache")
    ap.add_argument("--datasets", nargs="+", default=["dfdc"])
    ap.add_argument("--split", nargs="+", default=["val"],
                    help="one or more splits to pool (e.g. val seen_test when real clips are scarce)")
    ap.add_argument("--weights", default="weights")
    ap.add_argument("--out", default=None, help="default: <weights>/fusion.json")
    ap.add_argument("--calib-frac", type=float, default=0.3)
    ap.add_argument("--no-holdout", action="store_true",
                    help="small-data mode: fit the weights AND the thresholds on all clips. Thresholds are then "
                         "optimistic and are flagged as such in fusion.json and in every portal report.")
    ap.add_argument("--min-real", type=int, default=30,
                    help="fewest real clips a branch combination needs before a threshold is calibrated for it")
    ap.add_argument("--target-fpr", type=float, default=C.TARGET_FPR)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--device", default=None)
    args = ap.parse_args()

    rows = [r for d in args.datasets for s in args.split
            for r in read_index(Path(args.cache) / d / "index.csv", s)]
    scorer = Scorer(args.weights, args.device)
    scores, y = score_rows(scorer, rows)
    logits = stack_logits(scores)
    keep = np.isfinite(logits).any(axis=1)
    logits, y = logits[keep], y[keep]
    print(f"{len(y)} clips with at least one branch score  (fake {int(y.sum())}, real {int((1 - y).sum())})")

    rng = np.random.default_rng(args.seed)
    calib = np.zeros(len(y), bool)
    for cls in (0, 1):                                         # stratified split
        idx = rng.permutation(np.flatnonzero(y == cls))
        calib[idx[:int(round(args.calib_frac * len(idx)))]] = True
    if args.no_holdout:
        calib[:] = True
        fusion = LateFusion().fit(logits, y)
        print("WARNING --no-holdout: weights and thresholds come from the same clips (optimistic).")
    else:
        fusion = LateFusion().fit(logits[~calib], y[~calib])
    print("fusion weights", dict(zip([*BRANCHES, *(f"has_{b}" for b in BRANCHES)], fusion.weights.round(3))),
          "bias", round(fusion.bias, 3))

    lc, yc = logits[calib], y[calib]
    for i, b in enumerate(BRANCHES):
        ok = np.isfinite(lc[:, i])
        if ok.sum() and len(np.unique(yc[ok])) == 2:
            print(f"  calib AUC {b:6s} {metrics.roc_auc(yc[ok], lc[ok, i]):.4f}  (n={int(ok.sum())})")
    print(f"  calib AUC fused  {metrics.roc_auc(yc, fusion.predict_proba(lc)):.4f}")

    present = [i for i in range(3) if np.isfinite(lc[:, i]).any()]
    for r in range(1, len(present) + 1):
        for combo in itertools.combinations(present, r):
            masked = np.full_like(lc, np.nan)
            masked[:, combo] = lc[:, combo]
            ok = np.isfinite(masked).any(axis=1)
            neg = int((yc[ok] == 0).sum())
            key = "".join("1" if i in combo else "0" for i in range(3))
            if neg < args.min_real or (yc[ok] == 1).sum() < args.min_real:
                print(f"  skip threshold {key}: too few calibration clips (real={neg})")
                continue
            if neg < 100:
                print(f"  WARNING {key}: only {neg} real clips - the {args.target_fpr:.0%} FPR "
                      f"threshold is statistically noisy")
            fusion.thresholds[key] = metrics.threshold_for_fpr(yc[ok], fusion.predict_proba(masked[ok]),
                                                               args.target_fpr)
            fusion.calibration[key] = {"n_real": neg, "n_fake": int((yc[ok] == 1).sum()),
                                       "holdout": not args.no_holdout}
    if "111" in fusion.thresholds:
        fusion.threshold = fusion.thresholds["111"]
    elif fusion.thresholds:
        fusion.threshold = next(iter(fusion.thresholds.values()))
    out = Path(args.out or Path(args.weights) / "fusion.json")
    fusion.save(out)
    print("thresholds", {k: round(v, 4) for k, v in fusion.thresholds.items()}, "->", out)


if __name__ == "__main__":
    main()
