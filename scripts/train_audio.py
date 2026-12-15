#!/usr/bin/env python
"""Train the voice branch on ASVspoof 2019 LA (bonafide vs spoof).

    python scripts/preprocess.py --dataset asvspoof --root /data/LA --out cache
    python scripts/train_audio.py --cache cache --out weights/audio.pt

Validation uses the official dev set; AUC is per utterance (mean over 3 s windows).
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
from sentinel.data.torch_datasets import AudioDataset, worker_init         # noqa: E402
from sentinel.models.audio import AudioNet                                 # noqa: E402
from sentinel.training.loop import balanced_sampler, fit, seed_everything  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cache", default="cache")
    ap.add_argument("--dataset", default="asvspoof")
    ap.add_argument("--out", default="weights/audio.pt")
    ap.add_argument("--epochs", type=int, default=20)
    ap.add_argument("--batch", type=int, default=64)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--patience", type=int, default=5)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    args = ap.parse_args()

    seed_everything(args.seed)
    idx = Path(args.cache) / args.dataset / "index.csv"
    ds_tr = AudioDataset(read_index(idx, "train"), train=True, seed=args.seed)
    ds_va = AudioDataset(read_index(idx, "val"), train=False)
    print(f"train utterances {len(ds_tr)}  val utterances {len(ds_va)}")
    loader_tr = DataLoader(ds_tr, batch_size=args.batch, sampler=balanced_sampler(ds_tr.labels(), args.seed),
                           num_workers=args.workers, drop_last=True, worker_init_fn=worker_init)
    loader_va = DataLoader(ds_va, batch_size=args.batch, num_workers=args.workers)

    def step(model, batch, device):
        x, y = (t.to(device) for t in batch)
        logit = model(x)
        return F.binary_cross_entropy_with_logits(logit, y), logit.detach(), y

    def eval_utterances(model):
        model.eval()
        scores = []
        with torch.no_grad():
            for i in range(len(ds_va)):
                w = torch.from_numpy(ds_va.windows(i)).to(args.device)
                scores.append(float(model(w).mean()))
        return np.array(scores), ds_va.labels()

    fit(AudioNet(), loader_tr, loader_va, step, device=args.device, ckpt_path=args.out,
        config={"dataset": args.dataset, "seed": args.seed}, epochs=args.epochs, lr=args.lr,
        patience=args.patience, amp=False, eval_fn=eval_utterances)


if __name__ == "__main__":
    main()
