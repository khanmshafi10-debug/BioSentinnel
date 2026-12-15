#!/usr/bin/env python
"""Train the physiological branch (1-D CNN on rPPG windows).

    python scripts/train_pulse.py --cache cache --datasets ffpp --out weights/pulse.pt

Validation AUC is computed per *clip* (mean of its window logits).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from torch.utils.data import DataLoader

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sentinel.data.cache import read_index                                 # noqa: E402
from sentinel.data.torch_datasets import PulseDataset                      # noqa: E402
from sentinel.models.pulse import PulseNet                                 # noqa: E402
from sentinel.training.loop import balanced_sampler, fit, seed_everything  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cache", default="cache")
    ap.add_argument("--datasets", nargs="+", default=["ffpp"])
    ap.add_argument("--out", default="weights/pulse.pt")
    ap.add_argument("--epochs", type=int, default=40)
    ap.add_argument("--batch", type=int, default=256)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--patience", type=int, default=8)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    args = ap.parse_args()

    seed_everything(args.seed)
    rows = {s: [r for d in args.datasets for r in read_index(Path(args.cache) / d / "index.csv", s)]
            for s in ("train", "val")}
    ds_tr, ds_va = PulseDataset(rows["train"]), PulseDataset(rows["val"])
    print(f"train windows {len(ds_tr)}  val windows {len(ds_va)}")
    loader_tr = DataLoader(ds_tr, batch_size=args.batch, sampler=balanced_sampler(ds_tr.labels(), args.seed),
                           drop_last=True)
    loader_va = DataLoader(ds_va, batch_size=1024)

    def step(model, batch, device):
        wave, psd, stats, y = (t.to(device) for t in batch)
        logit = model(wave, psd, stats)
        return F.binary_cross_entropy_with_logits(logit, y), logit.detach(), y

    def eval_clips(model):
        model.eval()
        outs = []
        with torch.no_grad():
            for wave, psd, stats, _ in loader_va:
                outs.append(model(wave.to(args.device), psd.to(args.device),
                                  stats.to(args.device)).cpu().numpy())
        logits = np.concatenate(outs)
        vids = np.unique(ds_va.video)
        scores = np.array([logits[ds_va.video == v].mean() for v in vids])
        labels = np.array([ds_va.y[ds_va.video == v][0] for v in vids])
        return scores, labels

    fit(PulseNet(), loader_tr, loader_va, step, device=args.device, ckpt_path=args.out,
        config={"datasets": args.datasets, "seed": args.seed}, epochs=args.epochs, lr=args.lr,
        patience=args.patience, amp=False, eval_fn=eval_clips)


if __name__ == "__main__":
    main()
