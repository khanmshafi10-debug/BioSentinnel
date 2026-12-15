"""Pretrained DFDC detector: the 1st-place model of Meta's Deepfake Detection Challenge (2020).

Source: github.com/selimsef/dfdc_deepfake_challenge (MIT licence), checkpoint
``final_111_DeepFakeClassifier_tf_efficientnet_b7_ns_0_36`` - an EfficientNet-B7 (noisy student) trained on the
DFDC training set (~100k face-swap / GAN clips of 3,426 actors).  It is used frozen, as an extra branch.

Preprocessing follows the authors' ``kernel_utils.py``: their face crop is the detector box padded by one third
of its size on every side, isotropically resized so the longer side is 380 px, zero-padded to 380 x 380 and
ImageNet-normalised; per-frame fake probabilities are combined with their ``confident_strategy``.

This project only caches 224 px crops padded by ``CROP_MARGIN`` (1.3x the box), so the authors' framing is
approximated from those crops (black border to the same relative margin, then resize to 380).  The live pipeline
uses exactly the same approximation, so the measured scores and the calibrated threshold stay consistent.
"""
from __future__ import annotations

import re
from pathlib import Path

import cv2
import numpy as np
import torch
import torch.nn as nn

from .. import config as C

INPUT_SIZE = 380
WEIGHTS_GLOB = "final_*DeepFakeClassifier_tf_efficientnet_b7_ns*"
_MEAN = np.array([0.485, 0.456, 0.406], np.float32)
_STD = np.array([0.229, 0.224, 0.225], np.float32)
_THEIR_MARGIN = 1.0 + 2.0 / 3.0                       # box padded by w/3 on each side


class DFDCDetector(nn.Module):
    def __init__(self):
        super().__init__()
        import timm
        self.encoder = timm.create_model("tf_efficientnet_b7.ns_jft_in1k", pretrained=False)
        self.pool = nn.AdaptiveAvgPool2d((1, 1))
        self.fc = nn.Linear(2560, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:          # (N, 3, 380, 380) normalised -> (N,) logits
        return self.fc(self.pool(self.encoder.forward_features(x)).flatten(1)).squeeze(1)


def find_weights(weights_dir: str | Path) -> Path | None:
    hits = sorted((Path(weights_dir) / "dfdc").glob(WEIGHTS_GLOB))
    return hits[0] if hits else None


def load_detector(path: str | Path, device: str) -> DFDCDetector:
    ck = torch.load(path, map_location="cpu", weights_only=False)
    sd = {re.sub(r"^module\.", "", k): v for k, v in ck.get("state_dict", ck).items()}
    net = DFDCDetector()
    net.load_state_dict(sd, strict=True)
    net.eval().to(device)
    return net.half() if device.startswith("cuda") else net


def prepare(crops_rgb: np.ndarray) -> np.ndarray:
    """Project crops (S, H, W, 3 RGB uint8, framed at ``CROP_MARGIN``) -> (S, 3, 380, 380) float32 normalised."""
    s, h = len(crops_rgb), crops_rgb.shape[1]
    canvas_side = int(round(h * _THEIR_MARGIN / C.CROP_MARGIN))
    off = (canvas_side - h) // 2
    out = np.empty((s, 3, INPUT_SIZE, INPUT_SIZE), np.float32)
    for i, crop in enumerate(crops_rgb):
        canvas = np.zeros((canvas_side, canvas_side, 3), np.uint8)
        canvas[off:off + h, off:off + h] = crop
        img = cv2.resize(canvas, (INPUT_SIZE, INPUT_SIZE), interpolation=cv2.INTER_CUBIC)
        out[i] = ((img.astype(np.float32) / 255.0 - _MEAN) / _STD).transpose(2, 0, 1)
    return out


def confident_strategy(pred: np.ndarray, t: float = 0.8) -> float:
    """The authors' video-level aggregation of per-frame fake probabilities."""
    pred = np.asarray(pred, dtype=np.float64)
    sz = len(pred)
    fakes = int(np.count_nonzero(pred > t))
    if fakes > sz // 2.5 and fakes > 11:
        return float(np.mean(pred[pred > t]))
    if np.count_nonzero(pred < 0.2) > 0.9 * sz:
        return float(np.mean(pred[pred < 0.2]))
    return float(np.mean(pred))


@torch.no_grad()
def score_crops(net: DFDCDetector, crops_rgb: np.ndarray, device: str, batch: int = 8) -> dict:
    """Per-frame and video-level fake probability for one clip's crops."""
    x = prepare(crops_rgb)
    dtype = torch.float16 if device.startswith("cuda") else torch.float32
    probs = []
    for i in range(0, len(x), batch):
        logits = net(torch.from_numpy(x[i:i + batch]).to(device, dtype=dtype))
        probs.append(torch.sigmoid(logits.float()).cpu().numpy())
    frame_p = np.concatenate(probs)
    p = float(np.clip(confident_strategy(frame_p), 1e-4, 1 - 1e-4))
    return {"p_fake": p, "logit": float(np.log(p / (1 - p))), "frame_p": frame_p}
