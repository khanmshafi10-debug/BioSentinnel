"""Turn model outputs into the things the portal shows: heatmaps and time segments."""
from __future__ import annotations

import base64

import cv2
import numpy as np


def overlay_heatmap(crop_rgb: np.ndarray, cam: np.ndarray, alpha: float = 0.45) -> np.ndarray:
    """Blend a [0, 1] Grad-CAM map (JET colours) over an RGB uint8 face crop."""
    cam8 = np.clip(cam * 255.0, 0, 255).astype(np.uint8)
    if cam8.shape != crop_rgb.shape[:2]:
        cam8 = cv2.resize(cam8, (crop_rgb.shape[1], crop_rgb.shape[0]))
    heat = cv2.applyColorMap(cam8, cv2.COLORMAP_JET)[..., ::-1]
    weight = (alpha * (cam8.astype(np.float32) / 255.0))[..., None]      # transparent where cold
    return np.clip(crop_rgb * (1 - weight) + heat * weight, 0, 255).astype(np.uint8)


def png_b64(rgb: np.ndarray) -> str:
    ok, buf = cv2.imencode(".png", rgb[..., ::-1])
    if not ok:                                                            # pragma: no cover
        raise RuntimeError("PNG encoding failed")
    return base64.b64encode(buf.tobytes()).decode("ascii")


def flagged_segments(starts: np.ndarray, ends: np.ndarray, scores: np.ndarray,
                     threshold: float = 0.0, merge_gap: float = 0.0) -> list[tuple[float, float, float]]:
    """Merge consecutive intervals whose score exceeds ``threshold``.

    Returns ``(start_sec, end_sec, peak_score)`` tuples.  Intervals closer than
    ``merge_gap`` seconds are merged into one segment.
    """
    segs: list[list[float]] = []
    for s, e, v in sorted(zip(starts, ends, scores)):
        if v <= threshold:
            continue
        if segs and s - segs[-1][1] <= merge_gap + 1e-9:
            segs[-1][1] = max(segs[-1][1], float(e))
            segs[-1][2] = max(segs[-1][2], float(v))
        else:
            segs.append([float(s), float(e), float(v)])
    return [tuple(s) for s in segs]


def sample_intervals(sample_idx: np.ndarray, fps: float, duration: float):
    """Time interval each sampled frame 'speaks for' (half way to its neighbours)."""
    t = np.asarray(sample_idx, dtype=np.float64) / fps
    mid = (t[1:] + t[:-1]) / 2.0
    starts = np.concatenate([[0.0], mid])
    ends = np.concatenate([mid, [duration]])
    return starts, ends
