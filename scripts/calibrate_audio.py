#!/usr/bin/env python
"""Calibrate the voice model for stand-alone audio files and measure it on unseen attacks.

The decision threshold is chosen on the ASVspoof 2019 LA **dev** split ("val" in the cache) so that at most
``--target-fpr`` of genuine (bonafide) utterances are flagged; it is then measured on the **eval** split ("test"),
whose attacks A07-A19 never appear in training.  Writes ``<weights>/audio_calibration.json``.

    python scripts/calibrate_audio.py --cache cache --weights weights
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sentinel import config as C                                    # noqa: E402
from sentinel import metrics                                        # noqa: E402
from sentinel.data.cache import read_index                          # noqa: E402
from sentinel.models.audio import AudioNet                          # noqa: E402
from sentinel.signals.audio_features import audio_windows           # noqa: E402
from sentinel.training.loop import load_checkpoint                  # noqa: E402


@torch.no_grad()
def score(net, rows, device) -> tuple[np.ndarray, np.ndarray]:
    ps, ys = [], []
    for r in rows:
        feat = np.load(Path(r["dir"]) / "audio.npy").astype(np.float32)
        logits = net(torch.from_numpy(audio_windows(feat)).to(device)).float().cpu().numpy()
        ps.append(float(1.0 / (1.0 + np.exp(-logits.mean()))))
        ys.append(r["label"])
    return np.array(ps), np.array(ys)


def report(y, p, thr, margin) -> dict:
    pred = (p >= thr).astype(int)
    unc = np.abs(p - thr) < margin
    d = ~unc
    rep = metrics.classification_report(y, p, thr)
    rep.update({"roc_auc": metrics.roc_auc(y, p), "n": int(len(y)), "n_real": int((y == 0).sum()),
                "n_fake": int((y == 1).sum()), "uncertain_frac": float(unc.mean()),
                "decided_accuracy": float((pred[d] == y[d]).mean()) if d.any() else None,
                "decided_false_alarms": int(((pred == 1) & (y == 0) & d).sum()),
                "decided_missed_fakes": int(((pred == 0) & (y == 1) & d).sum())})
    return rep


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cache", default="cache")
    ap.add_argument("--weights", default="weights")
    ap.add_argument("--target-fpr", type=float, default=C.TARGET_FPR)
    ap.add_argument("--margin", type=float, default=C.UNCERTAIN_MARGIN)
    ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    args = ap.parse_args()

    net = AudioNet()
    load_checkpoint(Path(args.weights) / "audio.pt", net, args.device)
    net.to(args.device).eval()
    idx = Path(args.cache) / "asvspoof" / "index.csv"
    pv, yv = score(net, read_index(idx, "val"), args.device)
    thr = metrics.threshold_for_fpr(yv, pv, args.target_fpr)
    test_rows = read_index(idx, "test")
    pt, yt = score(net, test_rows, args.device)
    fam = np.array([r["method"].split("|")[1].split("_")[0] if "|" in r["method"] else "clean" for r in test_rows])
    by_codec = {}
    for f in sorted(set(fam)):
        m = fam == f
        if len(np.unique(yt[m])) == 2:
            by_codec[f] = report(yt[m], pt[m], thr, args.margin)
    out = {"threshold": float(thr), "uncertain_margin": args.margin, "target_fpr": args.target_fpr,
           "chosen_on": "ASVspoof 2019 LA dev (cache split 'val', incl. codec copies if present)",
           "val": report(yv, pv, thr, args.margin),
           "test_unseen_attacks": report(yt, pt, thr, args.margin),
           "test_by_codec": by_codec}
    (Path(args.weights) / "audio_calibration.json").write_text(json.dumps(out, indent=1))
    t = out["test_unseen_attacks"]
    print(f"threshold {thr:.4f} (val FPR {out['val']['fpr']:.3f})")
    print(f"eval (unseen attacks A07-A19): n={t['n']} AUC={t['roc_auc']:.4f} FPR={t['fpr']:.3f} "
          f"recall={t['recall']:.3f} precision={t['precision']:.3f} | uncertain {t['uncertain_frac']:.1%}, "
          f"decided accuracy {t['decided_accuracy']:.3f}, false alarms {t['decided_false_alarms']}/{t['n_real']}, "
          f"missed fakes {t['decided_missed_fakes']}/{t['n_fake']}")
    for f, r in by_codec.items():
        print(f"  {f:10s} n={r['n']:5d} AUC={r['roc_auc']:.3f} false alarms {r['fpr']:.1%} "
              f"({r['n_real']} real) | fakes caught {r['recall']:.1%} | uncertain {r['uncertain_frac']:.1%}")


if __name__ == "__main__":
    main()
