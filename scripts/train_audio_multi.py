#!/usr/bin/env python
"""Train the voice model on several fake-speech domains at once (2019 lab attacks + modern TTS + in-the-wild).

Each epoch draws ``--epoch-size`` utterances: every domain gets a fixed share, and real/fake are balanced inside
each domain, so the small modern sets are not drowned by ASVspoof.  Model selection uses the **mean of the
per-domain dev AUCs**.  Test splits (unseen speakers / unseen TTS systems / unseen attacks) are never touched.

Domains (voice label: 1 = synthetic speech):
    asvspoof   ASVspoof 2019 LA train, clean + codec copies
    itw        In-the-Wild, speaker-disjoint split
    mlaad      MLAAD-tiny, TTS-system-disjoint split (64 TTS systems)
    digifakeav DigiFakeAV voices (sonic/hallo/echomimic = fake, real/FVRA = real)

    python scripts/train_audio_multi.py --init weights/audio_codec.pt --out weights/audio_multi.pt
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

from sentinel import metrics                                                # noqa: E402
from sentinel.data.cache import read_index                                  # noqa: E402
from sentinel.data.torch_datasets import AudioDataset, worker_init          # noqa: E402
from sentinel.models.audio import AudioNet                                  # noqa: E402
from sentinel.training.loop import fit, load_checkpoint, seed_everything    # noqa: E402

FAKE_VOICE = {"sonic", "hallo", "echomimic"}
SHARES = {"asvspoof": 0.35, "itw": 0.30, "mlaad": 0.30, "digifakeav": 0.05}


def domain_rows(cache: str, domain: str, splits: tuple[str, ...]) -> list[dict]:
    idx = Path(cache) / domain / "index.csv"
    if not idx.exists():
        return []
    rows = [r for s in splits for r in read_index(idx, s)]
    if domain == "digifakeav":                                  # voice label follows the audio, not the video
        rows = [{**r, "label": int(r["method"] in FAKE_VOICE)} for r in rows]
    return [{**r, "domain": domain} for r in rows]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cache", default="cache")
    ap.add_argument("--init", default="weights/audio_codec.pt")
    ap.add_argument("--out", default="weights/audio_multi.pt")
    ap.add_argument("--epochs", type=int, default=10)
    ap.add_argument("--epoch-size", type=int, default=32000)
    ap.add_argument("--lr", type=float, default=5e-4)
    ap.add_argument("--batch", type=int, default=64)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--patience", type=int, default=3)
    ap.add_argument("--asv-val", type=int, default=1500, help="ASVspoof dev utterances used for model selection")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    args = ap.parse_args()
    seed_everything(args.seed)
    rng = np.random.default_rng(args.seed)

    train = [r for d in SHARES for r in domain_rows(args.cache, d, ("train",))]
    val = []
    for d in SHARES:
        rows = domain_rows(args.cache, d, ("val", "seen_test") if d == "digifakeav" else ("val",))
        if d == "asvspoof" and len(rows) > args.asv_val:
            rows = [rows[i] for i in rng.choice(len(rows), args.asv_val, replace=False)]
        val += rows
    ds_tr = AudioDataset(train, train=True, seed=args.seed)
    ds_va = AudioDataset(val, train=False)
    dom_tr = np.array([r["domain"] for r in ds_tr.rows])
    dom_va = np.array([r["domain"] for r in ds_va.rows])
    y = ds_tr.labels()
    present = {d: SHARES[d] for d in SHARES if (dom_tr == d).any()}
    total = sum(present.values())
    w = np.zeros(len(y))
    for d, share in present.items():
        for cls in (0, 1):
            m = (dom_tr == d) & (y == cls)
            if m.any():
                w[m] = share / total * 0.5 / m.sum()
    for d in present:
        m = dom_tr == d
        print(f"train {d:10s} {int(m.sum()):6d} (fake {int(y[m].sum())}, real {int((1 - y[m]).sum())}) "
              f"share {present[d] / total:.0%} | dev {int((dom_va == d).sum())}", flush=True)
    sampler = WeightedRandomSampler(torch.as_tensor(w, dtype=torch.double), num_samples=args.epoch_size,
                                    replacement=True, generator=torch.Generator().manual_seed(args.seed))
    loader = DataLoader(ds_tr, batch_size=args.batch, sampler=sampler, num_workers=args.workers, drop_last=True,
                        worker_init_fn=worker_init)

    net = AudioNet()
    if args.init and Path(args.init).exists():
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

    def mean_domain_auc(labels, scores):
        aucs = {d: metrics.roc_auc(labels[dom_va == d], scores[dom_va == d]) for d in present
                if len(np.unique(labels[dom_va == d])) == 2}
        print("   dev AUC per domain: " + ", ".join(f"{d} {a:.4f}" for d, a in aucs.items()), flush=True)
        return float(np.mean(list(aucs.values())))

    fit(net, loader, None, step, device=args.device, ckpt_path=args.out,
        config={"init": args.init, "shares": present, "seed": args.seed,
                "data": "ASVspoof19 LA (+codecs), In-the-Wild, MLAAD-tiny, DigiFakeAV voices"},
        epochs=args.epochs, lr=args.lr, patience=args.patience, amp=False, eval_fn=eval_utterances,
        metric_fn=mean_domain_auc)


if __name__ == "__main__":
    main()
