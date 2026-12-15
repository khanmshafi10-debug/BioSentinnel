#!/usr/bin/env python
"""Evaluate branches, the fused model and the single-frame baseline on a cached split.

    # in-domain: FaceForensics++ test split (c23)
    python scripts/evaluate.py --dataset ffpp --split test --weights weights \\
        --baseline-dir weights_baseline --out results/ffpp_test.json
    # cross-dataset: Celeb-DF v2 with the SAME frozen model and thresholds
    python scripts/evaluate.py --dataset celebdf --split test --weights weights \\
        --out results/celebdf.json

Metrics: ROC-AUC, accuracy, precision, recall, F1 and false-positive rate at the
calibrated operating point.  Targets from the project brief are checked at the end.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sentinel import metrics                                   # noqa: E402
from sentinel.data.cache import read_index                     # noqa: E402
from sentinel.evaluation import BRANCHES, score_rows, stack_logits  # noqa: E402
from sentinel.fusion import LateFusion                         # noqa: E402
from sentinel.inference import Scorer                          # noqa: E402

TARGET_AUC, TARGET_FPR = 0.96, 0.03


def _bootstrap_auc_ci(y, s, n=1000, seed=0):
    rng = np.random.default_rng(seed)
    vals = []
    for _ in range(n):
        idx = rng.integers(0, len(y), len(y))
        if len(np.unique(y[idx])) == 2:
            vals.append(metrics.roc_auc(y[idx], s[idx]))
    return [float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cache", default="cache")
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--split", default="test")
    ap.add_argument("--weights", default="weights")
    ap.add_argument("--baseline-dir", default=None, help="folder with a visual.pt trained with --mode baseline")
    ap.add_argument("--fusion", default=None, help="default: <weights>/fusion.json")
    ap.add_argument("--out", default=None)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--require-pulse", action="store_true",
                    help="only clips long enough for a pulse window (>= ~4.75 s) - the clips the portal accepts")
    ap.add_argument("--device", default=None)
    args = ap.parse_args()

    rows = read_index(Path(args.cache) / args.dataset / "index.csv", args.split)
    if args.require_pulse:
        rows = [r for r in rows if (Path(r["dir"]) / "pulse.npz").exists()]
    if args.limit:
        rows = rows[:args.limit]
    print(f"{args.dataset}/{args.split}: {len(rows)} clips "
          f"(fake {sum(r['label'] for r in rows)}, real {sum(1 - r['label'] for r in rows)})")
    scorer = Scorer(args.weights, args.device)
    scores, y = score_rows(scorer, rows)
    result = {"dataset": args.dataset, "split": args.split, "n": len(y), "branches": {}}

    for b in BRANCHES:
        ok = np.isfinite(scores[b])
        if ok.sum() and len(np.unique(y[ok])) == 2:
            result["branches"][b] = {"n": int(ok.sum()), "roc_auc": metrics.roc_auc(y[ok], scores[b][ok]),
                                     "roc_auc_95ci": _bootstrap_auc_ci(y[ok], scores[b][ok])}
    if args.baseline_dir:
        bs = score_rows(Scorer(args.baseline_dir, args.device), rows)[0]["baseline"]
        ok = np.isfinite(bs)
        result["baseline_single_frame"] = {"n": int(ok.sum()), "roc_auc": metrics.roc_auc(y[ok], bs[ok]),
                                           "roc_auc_95ci": _bootstrap_auc_ci(y[ok], bs[ok])}

    fpath = Path(args.fusion or Path(args.weights) / "fusion.json")
    if fpath.exists():
        fusion = LateFusion.load(fpath)
        logits = stack_logits(scores)
        ok = np.isfinite(logits).any(axis=1)
        p = fusion.predict_proba(logits[ok])
        thr = np.array([fusion.decision_threshold(row) for row in logits[ok]])
        rep = metrics.classification_report(y[ok], p - thr, 0.0)     # per-clip thresholds via margin
        rep["roc_auc"] = metrics.roc_auc(y[ok], p)
        rep["roc_auc_95ci"] = _bootstrap_auc_ci(y[ok], p)
        rep["n"] = int(ok.sum())
        result["fusion"] = rep
    else:
        print(f"(no fusion file at {fpath}; skipping fused metrics)")

    print(json.dumps(result, indent=2))
    if "fusion" in result:
        f = result["fusion"]
        print(f"\nTARGET ROC-AUC >= {TARGET_AUC:.0%}: {'PASS' if f['roc_auc'] >= TARGET_AUC else 'NOT MET'} "
              f"({f['roc_auc']:.4f})")
        print(f"TARGET FPR < {TARGET_FPR:.0%}:      {'PASS' if f['fpr'] < TARGET_FPR else 'NOT MET'} "
              f"({f['fpr']:.4f})")
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
