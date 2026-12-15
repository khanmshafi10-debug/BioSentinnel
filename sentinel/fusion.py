"""Late fusion of the three branch logits.

A logistic regression over ``[visual, pulse, audio]`` logits plus three
"branch present" indicators.  Missing branches (for example a silent clip, or
FaceForensics++ which has no audio) are encoded as logit 0 with the indicator
off, and the model is trained with random modality dropout so it learns to
cope.  Inference needs only NumPy, so the portal can load it from JSON.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

BRANCHES = ("visual", "pulse", "audio")


def _design(logits: np.ndarray) -> np.ndarray:
    logits = np.asarray(logits, dtype=np.float64)
    present = np.isfinite(logits)
    return np.concatenate([np.where(present, logits, 0.0), present.astype(np.float64)], axis=1)


def _sigmoid(z):
    return 1.0 / (1.0 + np.exp(-np.clip(z, -50, 50)))


@dataclass
class LateFusion:
    weights: np.ndarray = field(default_factory=lambda: np.array([1.0, 1.0, 1.0, 0, 0, 0]))
    bias: float = 0.0
    fitted: bool = False
    threshold: float = 0.5        # default fake-probability cut-off
    # cut-offs calibrated for FPR <= 3 % on held-out data, keyed by which branches were present
    # ("111" = visual+pulse+audio, "110" = no audio, ...)
    thresholds: dict = field(default_factory=dict)
    # how each threshold was obtained: {"110": {"n_real": 412, "n_fake": 380, "holdout": True}, ...}
    calibration: dict = field(default_factory=dict)

    # -- training ---------------------------------------------------------
    def fit(self, logits: np.ndarray, y: np.ndarray, *, l2: float = 1e-2, epochs: int = 800,
            lr: float = 0.1, dropout_copies: int = 3, seed: int = 0) -> "LateFusion":
        """Fit on ``(N, 3)`` logits (NaN = branch missing) and 0/1 labels (1 = fake)."""
        logits = np.asarray(logits, dtype=np.float64)
        y = np.asarray(y, dtype=np.float64)
        if logits.ndim != 2 or logits.shape[1] != 3:
            raise ValueError("logits must have shape (N, 3)")
        rng = np.random.default_rng(seed)
        xs, ys = [logits], [y]
        for _ in range(dropout_copies):                      # modality dropout
            aug = logits.copy()
            drop = rng.random(aug.shape) < 0.3
            drop[np.all(drop | ~np.isfinite(aug), axis=1)] = False   # keep >= 1 branch
            aug[drop] = np.nan
            xs.append(aug)
            ys.append(y)
        x = _design(np.concatenate(xs))
        t = np.concatenate(ys)
        w = np.zeros(x.shape[1])
        w[:3] = 1.0
        b = 0.0
        for _ in range(epochs):                              # plain full-batch gradient descent
            p = _sigmoid(x @ w + b)
            g = p - t
            w -= lr * (x.T @ g / len(t) + l2 * w)
            b -= lr * g.mean()
        self.weights, self.bias, self.fitted = w, float(b), True
        return self

    # -- inference --------------------------------------------------------
    def predict_logit(self, logits: np.ndarray) -> np.ndarray:
        logits = np.atleast_2d(np.asarray(logits, dtype=np.float64))
        return _design(logits) @ self.weights + self.bias

    def predict_proba(self, logits: np.ndarray) -> np.ndarray:
        return _sigmoid(self.predict_logit(logits))

    # -- persistence ------------------------------------------------------
    def save(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps({
            "branches": BRANCHES, "weights": self.weights.tolist(), "bias": self.bias,
            "fitted": self.fitted, "threshold": self.threshold, "thresholds": self.thresholds,
            "calibration": self.calibration}, indent=2))

    @classmethod
    def load(cls, path: str | Path) -> "LateFusion":
        d = json.loads(Path(path).read_text())
        return cls(np.asarray(d["weights"], dtype=np.float64), float(d["bias"]), bool(d["fitted"]),
                   float(d.get("threshold", 0.5)), dict(d.get("thresholds", {})),
                   dict(d.get("calibration", {})))

    @staticmethod
    def branch_key(logits_row) -> str:
        """``"101"``-style key of the branches that produced a score (visual, pulse, audio)."""
        return "".join("1" if np.isfinite(v) else "0" for v in np.ravel(logits_row))

    def decision_threshold(self, logits_row) -> float:
        """Calibrated probability cut-off for the set of branches present in ``logits_row``."""
        key = "".join("1" if np.isfinite(v) else "0" for v in np.ravel(logits_row))
        return float(self.thresholds.get(key, self.threshold))
