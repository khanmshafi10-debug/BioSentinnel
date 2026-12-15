"""Score cached clips with every available branch (used by fit_fusion and evaluate)."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from .data.cache import load_crops
from .inference import Scorer

BRANCHES = ("visual", "pulse", "audio")


def score_rows(scorer: Scorer, rows: list[dict], log_every: int = 100) -> tuple[dict, np.ndarray]:
    """Return ``({'visual','baseline','pulse','audio': (N,) logits, NaN = unavailable}, labels)``."""
    n = len(rows)
    out = {k: np.full(n, np.nan) for k in (*BRANCHES, "baseline")}
    for i, r in enumerate(rows):
        d = Path(r["dir"])
        if scorer.has_visual and (d / "crops").exists():
            s = scorer.visual_scores(load_crops(d), np.load(d / "landmarks.npy"),
                                     np.load(d / "boxes.npy"), from_cache=True)
            out["visual"][i], out["baseline"][i] = s["logit"], s["baseline_logit"]
        if scorer.has_pulse and (d / "pulse.npz").exists():
            z = np.load(d / "pulse.npz")
            out["pulse"][i] = scorer.pulse_scores({k: z[k] for k in ("wave", "psd", "stats")})["logit"]
        if scorer.has_audio and (d / "audio.npy").exists():
            out["audio"][i] = scorer.audio_scores(np.load(d / "audio.npy"))["logit"]
        if log_every and (i + 1) % log_every == 0:
            print(f"  scored {i + 1}/{n}", flush=True)
    return out, np.array([r["label"] for r in rows])


def stack_logits(scores: dict) -> np.ndarray:
    return np.stack([scores[b] for b in BRANCHES], axis=1)
