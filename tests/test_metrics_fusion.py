import numpy as np
import pytest
from sklearn.metrics import roc_auc_score

from sentinel import metrics as M
from sentinel.fusion import LateFusion


def test_auc_matches_sklearn_including_ties():
    rng = np.random.default_rng(0)
    y = rng.integers(0, 2, 500)
    s = np.round(rng.normal(size=500) + y, 1)           # rounding creates many ties
    assert M.roc_auc(y, s) == pytest.approx(roc_auc_score(y, s), abs=1e-12)


def test_auc_edge_cases():
    assert M.roc_auc([0, 1], [0.1, 0.9]) == 1.0
    assert M.roc_auc([0, 1], [0.9, 0.1]) == 0.0
    assert np.isnan(M.roc_auc([1, 1], [0.1, 0.2]))
    with pytest.raises(ValueError):
        M.roc_auc([0, 1], [0.1])


def test_threshold_respects_fpr_budget():
    rng = np.random.default_rng(1)
    y = np.r_[np.zeros(1000), np.ones(1000)].astype(int)
    s = np.r_[rng.normal(0, 1, 1000), rng.normal(3, 1, 1000)]
    thr = M.threshold_for_fpr(y, s, 0.03)
    assert M.classification_report(y, s, thr)["fpr"] <= 0.03
    # and it is not needlessly conservative
    assert M.classification_report(y, s, thr)["fpr"] >= 0.025


def test_threshold_on_ties_never_exceeds_budget():
    y = np.r_[np.zeros(100), np.ones(100)].astype(int)
    s = np.r_[np.full(100, 0.5), np.full(100, 0.5)]
    thr = M.threshold_for_fpr(y, s, 0.03)
    assert M.classification_report(y, s, thr)["fpr"] <= 0.03


def test_report_fields():
    r = M.classification_report([0, 0, 1, 1], [0.1, 0.6, 0.4, 0.9], 0.5)
    assert (r["tp"], r["fp"], r["tn"], r["fn"]) == (1, 1, 1, 1)
    assert r["accuracy"] == 0.5 and r["fpr"] == 0.5 and r["f1"] == pytest.approx(0.5)


def _synthetic_logits(n=3000, seed=0):
    rng = np.random.default_rng(seed)
    y = rng.integers(0, 2, n)
    sep = np.array([1.2, 0.8, 1.0])                      # weak, independent branches
    lg = rng.normal(size=(n, 3)) + (2 * y[:, None] - 1) * sep
    return lg, y


def test_fusion_beats_every_single_branch():
    lg, y = _synthetic_logits()
    tr, te = slice(0, 2000), slice(2000, None)
    f = LateFusion().fit(lg[tr], y[tr])
    fused = M.roc_auc(y[te], f.predict_logit(lg[te]))
    best_single = max(M.roc_auc(y[te], lg[te, i]) for i in range(3))
    assert fused > best_single + 0.01


def test_fusion_handles_missing_branch():
    lg, y = _synthetic_logits()
    f = LateFusion().fit(lg, y)
    miss = lg.copy()
    miss[:, 2] = np.nan
    p = f.predict_proba(miss)
    assert np.isfinite(p).all() and ((p > 0) & (p < 1)).all()
    assert M.roc_auc(y, p) > 0.75                        # still informative on 2 branches
    only_one = np.full_like(lg, np.nan)
    only_one[:, 0] = lg[:, 0]
    assert M.roc_auc(y, f.predict_proba(only_one)) > 0.65


def test_fusion_roundtrip(tmp_path):
    lg, y = _synthetic_logits(500)
    f = LateFusion().fit(lg, y)
    f.save(tmp_path / "f.json")
    g = LateFusion.load(tmp_path / "f.json")
    assert np.allclose(f.predict_proba(lg), g.predict_proba(lg))
    assert g.fitted


def test_fusion_validates_shape():
    with pytest.raises(ValueError):
        LateFusion().fit(np.zeros((10, 2)), np.zeros(10))
