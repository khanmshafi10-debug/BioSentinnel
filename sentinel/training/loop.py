"""A small, dependable training loop shared by all trainable branches."""
from __future__ import annotations

import time
from pathlib import Path
from typing import Callable

import numpy as np
import torch

from .. import metrics


def seed_everything(seed: int) -> None:
    import random
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)


def balanced_sampler(labels: np.ndarray, seed: int = 0):
    """Sample both classes equally often (FaceForensics++ is 1 real : 4 fake)."""
    labels = np.asarray(labels).astype(int)
    counts = np.bincount(labels, minlength=2).astype(float)
    weights = (1.0 / np.maximum(counts, 1))[labels]
    gen = torch.Generator().manual_seed(seed)
    return torch.utils.data.WeightedRandomSampler(torch.as_tensor(weights, dtype=torch.double),
                                                  num_samples=len(labels), replacement=True, generator=gen)


def fit(model: torch.nn.Module, train_loader, val_loader, step_fn: Callable, *, device: str,
        ckpt_path: str | Path, config: dict, epochs: int = 10, lr: float = 1e-4,
        weight_decay: float = 1e-2, accum: int = 1, patience: int = 4, amp: bool = True,
        eval_fn: Callable | None = None, log: Callable = print,
        metric_fn: Callable | None = None) -> float:
    """Train ``model`` and keep the checkpoint with the best validation ROC-AUC.

    ``step_fn(model, batch, device) -> (loss, scores, labels)`` computes the loss
    for a batch and returns detached ``scores``/``labels`` for AUC.  ``eval_fn``
    (optional) replaces the default validation pass and must return ``(scores, labels)``.  ``metric_fn(labels,
    scores)`` (optional) replaces ROC-AUC as the model-selection score (e.g. mean AUC over several domains).
    """
    model.to(device)
    opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=lr,
                            weight_decay=weight_decay)
    total_steps = max(1, epochs * len(train_loader) // accum)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=lr, total_steps=total_steps + 1,
                                                pct_start=0.1, anneal_strategy="cos")
    use_amp = amp and device.startswith("cuda")
    scaler = torch.amp.GradScaler("cuda", enabled=use_amp)
    best, bad = -1.0, 0
    for epoch in range(1, epochs + 1):
        model.train()
        t0, run, n, skipped, consecutive = time.time(), 0.0, 0, 0, 0
        max_bad = min(10, len(train_loader))
        opt.zero_grad(set_to_none=True)
        for it, batch in enumerate(train_loader, 1):
            with torch.autocast(device_type="cuda" if device.startswith("cuda") else "cpu",
                                dtype=torch.float16 if use_amp else torch.bfloat16, enabled=use_amp):
                loss, _, _ = step_fn(model, batch, device)
            if not torch.isfinite(loss):
                # One bad batch (fp16 overflow, a glitchy kernel) should not discard a long run, but a
                # persistent failure must still stop it: skip the step, count it, abort after `max_bad` in a row.
                skipped, consecutive = skipped + 1, consecutive + 1
                log(f"  warning: non-finite loss ({float(loss.detach())}) at epoch {epoch}, step {it} - step skipped")
                if consecutive >= max_bad:
                    raise FloatingPointError(f"non-finite loss for {consecutive} consecutive steps "
                                             f"(epoch {epoch}, step {it})")
                opt.zero_grad(set_to_none=True)
                continue
            consecutive = 0
            scaler.scale(loss / accum).backward()
            if it % accum == 0 or it == len(train_loader):
                scaler.unscale_(opt)
                torch.nn.utils.clip_grad_norm_(model.parameters(), 5.0)
                scaler.step(opt)
                scaler.update()
                opt.zero_grad(set_to_none=True)
                if sched.last_epoch < total_steps:
                    sched.step()
            run, n = run + float(loss.detach()), n + 1
        scores, labels = (eval_fn(model) if eval_fn else evaluate(model, val_loader, step_fn, device, use_amp))
        auc = metric_fn(labels, scores) if metric_fn else metrics.roc_auc(labels, scores)
        log(f"epoch {epoch:02d}/{epochs}  train_loss {run / max(n, 1):.4f}  val_auc {auc:.4f}  "
            f"({time.time() - t0:.0f}s)" + (f"  [{skipped} non-finite steps skipped]" if skipped else ""))
        if auc > best:
            best, bad = auc, 0
            Path(ckpt_path).parent.mkdir(parents=True, exist_ok=True)
            torch.save({"state_dict": model.state_dict(), "config": config, "val_auc": float(auc),
                        "epoch": epoch}, ckpt_path)
        else:
            bad += 1
            if bad >= patience:
                log(f"early stop (no val-AUC gain for {patience} epochs)")
                break
    log(f"best val AUC {best:.4f} -> {ckpt_path}")
    return best


@torch.no_grad()
def evaluate(model, loader, step_fn, device: str, amp: bool = False):
    model.eval()
    scores, labels = [], []
    for batch in loader:
        with torch.autocast(device_type="cuda" if device.startswith("cuda") else "cpu",
                            dtype=torch.float16, enabled=amp):
            _, s, y = step_fn(model, batch, device)
        scores.append(s.float().cpu().numpy())
        labels.append(y.float().cpu().numpy())
    return np.concatenate(scores), np.concatenate(labels)


def load_checkpoint(path: str | Path, model: torch.nn.Module, device: str = "cpu") -> dict:
    ck = torch.load(path, map_location=device, weights_only=False)
    model.load_state_dict(ck["state_dict"])
    return ck
