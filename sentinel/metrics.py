"""Evaluation metrics (NumPy only). Convention: label 1 = FAKE = positive class."""
from __future__ import annotations

import numpy as np


def _prep(y, s):
    y = np.asarray(y).astype(int).ravel()
    s = np.asarray(s, dtype=np.float64).ravel()
    if y.shape != s.shape:
        raise ValueError("labels and scores differ in length")
    return y, s


def roc_auc(y, s) -> float:
    """ROC-AUC via the Mann-Whitney U statistic with average ranks for ties."""
    y, s = _prep(y, s)
    n_pos, n_neg = int((y == 1).sum()), int((y == 0).sum())
    if n_pos == 0 or n_neg == 0:
        return float("nan")
    order = np.argsort(s, kind="mergesort")
    sorted_s = s[order]
    ranks = np.empty(len(s))
    i = 0
    while i < len(s):
        j = i
        while j + 1 < len(s) and sorted_s[j + 1] == sorted_s[i]:
            j += 1
        ranks[order[i:j + 1]] = 0.5 * (i + j) + 1.0
        i = j + 1
    u = ranks[y == 1].sum() - n_pos * (n_pos + 1) / 2.0
    return float(u / (n_pos * n_neg))


def confusion(y, s, threshold: float) -> dict:
    y, s = _prep(y, s)
    pred = (s >= threshold).astype(int)
    return {
        "tp": int(((pred == 1) & (y == 1)).sum()), "fp": int(((pred == 1) & (y == 0)).sum()),
        "tn": int(((pred == 0) & (y == 0)).sum()), "fn": int(((pred == 0) & (y == 1)).sum()),
    }


def classification_report(y, s, threshold: float) -> dict:
    c = confusion(y, s, threshold)
    tp, fp, tn, fn = c["tp"], c["fp"], c["tn"], c["fn"]
    div = lambda a, b: float(a / b) if b else float("nan")   # noqa: E731
    precision, recall = div(tp, tp + fp), div(tp, tp + fn)
    f1 = div(2 * precision * recall, precision + recall) if tp else 0.0
    return {
        "threshold": float(threshold), **c,
        "accuracy": div(tp + tn, tp + tn + fp + fn),
        "precision": precision, "recall": recall, "f1": f1,
        "fpr": div(fp, fp + tn), "roc_auc": roc_auc(y, s),
    }


def threshold_for_fpr(y_val, s_val, target_fpr: float = 0.03) -> float:
    """Smallest threshold whose false-positive rate on ``y_val`` is <= ``target_fpr``.

    Choose it on validation data, then freeze it for the test set.
    """
    y, s = _prep(y_val, s_val)
    neg = np.sort(s[y == 0])
    if len(neg) == 0:
        raise ValueError("need real (label 0) samples to calibrate the threshold")
    allowed = int(np.floor(target_fpr * len(neg)))        # negatives allowed above threshold
    if allowed >= len(neg):
        return float(neg[0])
    # threshold sits just above the (allowed+1)-th largest negative score
    cut = neg[len(neg) - 1 - allowed]
    return float(np.nextafter(cut, np.inf))


def sigmoid(x):
    x = np.asarray(x, dtype=np.float64)
    return 1.0 / (1.0 + np.exp(-np.clip(x, -50, 50)))
