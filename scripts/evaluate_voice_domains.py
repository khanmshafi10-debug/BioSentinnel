#!/usr/bin/env python
"""Compare voice models on every domain's held-out TEST split and calibrate one threshold.

Threshold: for each domain the dev-split threshold giving <= ``--target-fpr`` false alarms is computed and the
strictest (largest) is used, so no domain exceeds the target on its dev data.  Test splits: ASVspoof eval (unseen
attacks, clean + codecs), In-the-Wild (unseen speakers), MLAAD (unseen TTS systems), DigiFakeAV (unseen echomimic).

    python scripts/evaluate_voice_domains.py --models weights/audio_codec.pt weights/audio_multi.pt \
        --write-calibration weights/audio_multi_calibration.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from sentinel import config as C                                    # noqa: E402
from sentinel import metrics                                        # noqa: E402
from sentinel.models.audio import AudioNet                          # noqa: E402
from sentinel.signals.audio_features import audio_windows           # noqa: E402
from sentinel.training.loop import load_checkpoint                  # noqa: E402
from train_audio_multi import domain_rows                           # noqa: E402

DEV = {"asvspoof": ("val",), "itw": ("val",), "mlaad": ("val",), "digifakeav": ("val", "seen_test")}
TEST = {"asvspoof": ("test",), "itw": ("test",), "mlaad": ("test",), "digifakeav": ("test",)}
LABEL = {"asvspoof": "ASVspoof eval (unseen attacks)", "itw": "In-the-Wild (unseen speakers)",
         "mlaad": "MLAAD (unseen TTS systems)", "digifakeav": "DigiFakeAV (unseen generator)"}


@torch.no_grad()
def scores(net, rows, device):
    return np.array([float(torch.sigmoid(net(torch.from_numpy(audio_windows(
        np.load(Path(r["dir"]) / "audio.npy").astype(np.float32))).to(device)).mean())) for r in rows])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cache", default="cache")
    ap.add_argument("--models", nargs="+", required=True)
    ap.add_argument("--target-fpr", type=float, default=C.TARGET_FPR)
    ap.add_argument("--write-calibration", default=None, help="write calibration JSON for the LAST model")
    ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    args = ap.parse_args()
    dev_rows = {d: domain_rows(args.cache, d, s) for d, s in DEV.items()}
    test_rows = {d: domain_rows(args.cache, d, s) for d, s in TEST.items()}
    out = {}
    for path in args.models:
        net = AudioNet()
        load_checkpoint(path, net, args.device)
        net.to(args.device).eval()
        thr_by_domain = {}
        for d, rows in dev_rows.items():
            if rows:
                y = np.array([r["label"] for r in rows])
                thr_by_domain[d] = float(metrics.threshold_for_fpr(y, scores(net, rows, args.device), args.target_fpr))
        thr = max(thr_by_domain.values())
        res = {"threshold": thr, "dev_thresholds": thr_by_domain, "test": {}}
        print(f"\n== {path}   threshold {thr:.4f} (strictest of dev: "
              + ", ".join(f"{d} {t:.3f}" for d, t in thr_by_domain.items()) + ")")
        for d, rows in test_rows.items():
            if not rows:
                continue
            y = np.array([r["label"] for r in rows])
            p = scores(net, rows, args.device)
            pred = p >= thr
            r = {"n": int(len(y)), "auc": metrics.roc_auc(y, p), "false_alarms": float(pred[y == 0].mean()),
                 "fakes_caught": float(pred[y == 1].mean()), "n_real": int((y == 0).sum()), "n_fake": int(y.sum())}
            res["test"][d] = r
            print(f"  {LABEL[d]:34s} n={r['n']:5d}  AUC {r['auc']:.3f} | real flagged {r['false_alarms']:6.1%} "
                  f"| fakes caught {r['fakes_caught']:6.1%}")
        out[path] = res
    if args.write_calibration:
        last = out[args.models[-1]]
        cal = {"threshold": last["threshold"], "uncertain_margin": C.UNCERTAIN_MARGIN, "target_fpr": args.target_fpr,
               "chosen_on": "strictest per-domain dev threshold (ASVspoof, In-the-Wild, MLAAD, DigiFakeAV)",
               "dev_thresholds": last["dev_thresholds"], "test_by_domain": last["test"], "unreliable_codecs": [],
               "model": Path(args.models[-1]).name}
        Path(args.write_calibration).write_text(json.dumps(cal, indent=1))
        print("calibration written:", args.write_calibration)


if __name__ == "__main__":
    main()
