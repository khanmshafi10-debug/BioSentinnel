#!/usr/bin/env python
"""Train the visual branch (EfficientNet-B4 + TCN) or the single-frame baseline.

    python scripts/train_visual.py --mode joint    --cache cache --datasets ffpp --out weights/visual.pt
    python scripts/train_visual.py --mode baseline --cache cache --datasets ffpp --out weights/baseline.pt

``baseline`` trains only the per-frame head (the single-frame EfficientNet-B4
the project is compared against); ``joint`` trains the backbone, frame head and
TCN together.  Defaults suit a 16 GB GPU (batch 2 clips x 16 frames, accum 4).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import torch
import torch.nn.functional as F
from torch.utils.data import DataLoader

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sentinel import config as C                                          # noqa: E402
from sentinel.data.cache import read_index                                # noqa: E402
from sentinel.data.torch_datasets import ClipDataset, worker_init         # noqa: E402
from sentinel.models.visual import VisualNet                              # noqa: E402
from sentinel.training.loop import balanced_sampler, fit, seed_everything  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cache", default="cache")
    ap.add_argument("--datasets", nargs="+", default=["ffpp"])
    ap.add_argument("--mode", choices=["joint", "baseline"], default="joint")
    ap.add_argument("--out", default="weights/visual.pt")
    ap.add_argument("--epochs", type=int, default=8)
    ap.add_argument("--batch", type=int, default=2)
    ap.add_argument("--accum", type=int, default=4)
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--patience", type=int, default=3)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--no-grad-ckpt", action="store_true",
                    help="disable activation checkpointing (needs ~8+ GB VRAM; default on so 4 GB GPUs work)")
    ap.add_argument("--no-pretrained", action="store_true", help="random init (offline smoke tests only)")
    ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    args = ap.parse_args()

    seed_everything(args.seed)
    # cuDNN autotuning can pick an fp16 convolution kernel that returns NaN on Turing GPUs without tensor cores
    # (GTX 16xx / Quadro T-series).  Observed on a Quadro T2000: intermittent non-finite loss from step 1 with
    # benchmark=True, none with benchmark=False.  Keep it off unless you know your GPU is unaffected.
    torch.backends.cudnn.benchmark = False
    tr = [r for d in args.datasets for r in read_index(Path(args.cache) / d / "index.csv", "train")]
    va = [r for d in args.datasets for r in read_index(Path(args.cache) / d / "index.csv", "val")]
    if not tr or not va:
        sys.exit("empty train/val split - did preprocessing finish?")
    print(f"train clips {len(tr)}  val clips {len(va)}  mode={args.mode}")
    ds_tr, ds_va = ClipDataset(tr, train=True, seed=args.seed), ClipDataset(va, train=False)
    loader_tr = DataLoader(ds_tr, batch_size=args.batch, sampler=balanced_sampler(ds_tr.labels(), args.seed),
                           num_workers=args.workers, drop_last=True, worker_init_fn=worker_init,
                           pin_memory=True)
    loader_va = DataLoader(ds_va, batch_size=args.batch * 2, num_workers=args.workers, pin_memory=True)

    model = VisualNet(pretrained=not args.no_pretrained, grad_ckpt=not args.no_grad_ckpt)
    baseline = args.mode == "baseline"

    def step(model, batch, device):
        frames, motion, y = (t.to(device, non_blocking=True) for t in batch)
        b, t = frames.shape[:2]
        x = model.normalise(frames.flatten(0, 1)).view_as(frames)
        clip, steps, per_frame = model(x, motion)
        yt = y[:, None].expand_as(per_frame)
        bce = F.binary_cross_entropy_with_logits
        if baseline:
            return bce(per_frame, yt), per_frame.mean(dim=1).detach(), y
        loss = bce(clip, y) + 0.3 * bce(steps, yt) + 0.5 * bce(per_frame, yt)
        return loss, clip.detach(), y

    fit(model, loader_tr, loader_va, step, device=args.device, ckpt_path=args.out,
        config={"mode": args.mode, "img_size": C.IMG_SIZE, "datasets": args.datasets,
                "seed": args.seed},
        epochs=args.epochs, lr=args.lr, accum=args.accum, patience=args.patience)


if __name__ == "__main__":
    main()
