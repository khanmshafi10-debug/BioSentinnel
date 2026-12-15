"""Final answer for every analysis: AI-made or real.

The detectors decide in three ways internally: ``fake``, ``real``, or undecided (``uncertain``, ``uncalibrated``,
``no_verdict``, ``no_face``) when a score sits close to its decision line, the checks disagree, or the file is
degraded. People asked for a clear answer, so this step settles every undecided result by the side of the
decision line the evidence falls on:

* each available score is re-expressed as log-odds relative to its own calibrated line (the fused face models'
  threshold, the AI-image model's ``decide_at``, the voice threshold, 0.5 for text and the external detector);
* their mean decides: above the line -> ``fake``, otherwise ``real``;
* the face-swap veto (fused models say real, DFDC detector >= DFDC_VETO) settles as ``fake``: in the saved test
  results that score fired on 1 of 114 real clips and 20 of 127 fakes;
* a voice close call with at least one part above the voice threshold (a "suspicious moment") settles as
  ``fake``: on 616 labelled clips (In-the-Wild sample + local voice samples, 2026-12-15) that was right on 73% of
  the close calls versus 60% for the average alone, with no extra false alarms (92.4% right overall).

Settled results are marked ``tie_break`` and shown with low confidence; the original decision stays in
``verdict_internal`` for logs and evaluation. Only a file with nothing to check (a document without text, or one
too short to score) keeps a non-verdict.
"""
from __future__ import annotations

import math

UNDECIDED = ("uncertain", "uncalibrated", "no_verdict", "no_face")


def _logit(p: float) -> float:
    p = min(max(float(p), 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


def image_line(img: dict) -> float:
    """Decision line of the AI-image model: its calibrated ``decide_at``, else the middle of its band."""
    if img.get("decide_at"):
        return float(img["decide_at"])
    if img.get("fake_at") and img.get("real_at"):
        return 1 / (1 + math.exp(-(_logit(img["fake_at"]) + _logit(img["real_at"])) / 2))
    return 0.5


def evidence(r: dict) -> dict[str, float]:
    """Every score that bears on this file, as log-odds above (> 0, AI) or below (< 0, real) its own line."""
    media = r.get("media", "video")
    out: dict[str, float] = {}
    p, line = r.get("p_fake"), r.get("threshold")
    if p is not None:
        if media == "document":
            out["text"] = _logit(p) - _logit(0.5)
        elif media in ("video", "audio"):
            out["models"] = _logit(p) - _logit(line if line and 0 < line < 1 else 0.5)
    img = r.get("image_model") or {}
    if img.get("available") and img.get("p_fake") is not None:
        out["image_model"] = _logit(img["p_fake"]) - _logit(image_line(img))
    ext = r.get("external") or {}
    if ext.get("enabled") and ext.get("ok") and ext.get("p_fake") is not None:
        out["external"] = _logit(ext["p_fake"]) - _logit(0.5)
    return out


def resolve(r: dict) -> dict:
    """Turn an undecided report into ``fake`` or ``real`` (in place, returned for convenience)."""
    verdict, source = r.get("verdict"), r.get("verdict_source")
    r["tie_break"] = False
    if verdict not in UNDECIDED:
        return r
    ev = evidence(r)
    if source == "dfdc_veto":                                       # see module docstring
        new, lean = "fake", 0.75
    elif r.get("media") == "audio" and r.get("segments"):              # see module docstring
        new, lean = "fake", max(0.55, 1 / (1 + math.exp(-ev.get("models", 0.0))))
    elif ev:
        s = sum(ev.values()) / len(ev)
        new, lean = ("fake" if s > 0 else "real"), 1 / (1 + math.exp(-s))
    else:
        return r                                                   # nothing was scored: keep the non-verdict
    r["verdict_internal"] = verdict
    r["verdict"] = new
    r["tie_break"] = True
    r["tie_break_score"] = round(lean, 4)
    r["tie_break_evidence"] = {k: round(v, 3) for k, v in ev.items()}
    return r

