#!/usr/bin/env python
"""Fine-tune the codec-trained voice model on modern synthetic speech (DigiFakeAV) without forgetting ASVspoof.

ASVspoof 2019 only contains 2019-era TTS / voice conversion; a modern talking-head voice from DigiFakeAV was
called real.  DigiFakeAV's "fake video + fake audio" generators (sonic, hallo, echomimic) carry synthetic speech,
while real clips and FVRA ("fake video, REAL audio") carry genuine speech - so the voice label follows the audio:

    voice fake = sonic, hallo, echomimic        voice real = real, FVRA

Training mixes ASVspoof (train, clean + codec copies) with DigiFakeAV train, oversampled to ``--modern-share`` of
each epoch.  Early stopping uses DigiFakeAV val + seen_test (generators seen in training); echomimic (split
"test") is never used until the final measurement.

    python scripts/finetune_audio_modern.py --init weights/audio_codec.pt --out weights/audio_modern.pt
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from torch.utils.data import DataLoader, WeightedRandomSampler

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sentinel.data.cache import read_index                                  # noqa: E402
from sentinel.data.torch_datasets import AudioDataset, worker_init          # noqa: E402
from sentinel.models.audio import AudioNet                                  # noqa: E402
from sentinel.training.loop import fit, load_checkpoint, seed_everything    # noqa: E402

FAKE_VOICE = {"sonic", "hallo", "echomimic"}


def digi_voice_rows(cache: str, splits: tuple[str, ...]) -> list[dict]:
    rows = [r for s in splits for r in read_index(Path(cache) / "digifakeav" / "index.csv", s)]
    return [{**r, "label": int(r["method"] in FAKE_VOICE)} for r in rows]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cache", default="cache")
    ap.add_argument("--init", default="weights/audio_codec.pt")
    ap.add_argument("--out", default="weights/audio_modern.pt")
    ap.add_argument("--epochs", type=int, default=8)
    ap.add_argument("--epoch-size", type=int, default=16000, help="samples drawn per epoch")
    ap.add_argument("--modern-share", type=float, default=0.3, help="fraction of each epoch from DigiFakeAV")
    ap.add_argument("--lr", type=float, default=3e-4)
    ap.add_argument("--batch", type=int, default=64)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--patience", type=int, default=3)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    args = ap.parse_args()

    seed_everything(args.seed)
    asv = read_index(Path(args.cache) / "asvspoof" / "index.csv", "train")
    modern = digi_voice_rows(args.cache, ("train",))
    ds_tr = AudioDataset(asv + modern, train=True, seed=args.seed)
    ds_va = AudioDataset(digi_voice_rows(args.cache, ("val", "seen_test")), train=False)
    y = ds_tr.labels()
    is_modern = np.array([r["dataset"] == "digifakeav" for r in ds_tr.rows])
    w = np.zeros(len(y))
    for dom, share in ((False, 1 - args.modern_share), (True, args.modern_share)):
        for cls in (0, 1):                                 # balance classes within each domain
            m = (is_modern == dom) & (y == cls)
            if m.any():
                w[m] = share * 0.5 / m.sum()
    sampler = WeightedRandomSampler(torch.as_tensor(w, dtype=torch.double), num_samples=args.epoch_size,
                                    replacement=True, generator=torch.Generator().manual_seed(args.seed))
    print(f"train: ASVspoof {int((~is_modern).sum())} + DigiFakeAV {int(is_modern.sum())} "
          f"(fake voice {int(y[is_modern].sum())}, real voice {int((1 - y[is_modern]).sum())}); "
          f"early-stopping set {len(ds_va)} DigiFakeAV clips (val + seen_test)")
    loader_tr = DataLoader(ds_tr, batch_size=args.batch, sampler=sampler, num_workers=args.workers,
                           drop_last=True, worker_init_fn=worker_init)

    net = AudioNet()
    load_checkpoint(args.init, net, "cpu")

    def step(model, batch, device):
        x, yy = (t.to(device) for t in batch)
        logit = model(x)
        return F.binary_cross_entropy_with_logits(logit, yy), logit.detach(), yy

    def eval_utterances(model):
        model.eval()
        with torch.no_grad():
            s = [float(model(torch.from_numpy(ds_va.windows(i)).to(args.device)).mean()) for i in range(len(ds_va))]
        return np.array(s), ds_va.labels()

    fit(net, loader_tr, None, step, device=args.device, ckpt_path=args.out,
        config={"init": args.init, "modern_share": args.modern_share, "seed": args.seed,
                "data": "ASVspoof 2019 LA train (+codec copies) + DigiFakeAV train voices"},
        epochs=args.epochs, lr=args.lr, patience=args.patience, amp=False, eval_fn=eval_utterances)


if __name__ == "__main__":
    main()
