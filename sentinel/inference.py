"""Branch scorers shared by the portal pipeline, ``evaluate.py`` and ``fit_fusion.py``.

All methods take plain arrays, so the very same code scores a freshly decoded
upload and a cached training-set clip.  Missing weight files simply leave that
branch unavailable (``scorer.has_visual`` etc.).
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from . import config as C
from .data.cache import jpeg_roundtrip
from .preprocess.video import landmark_motion


class WeightsNotFound(RuntimeError):
    pass


def pick_device(requested: str | None = None) -> str:
    import torch
    if requested:
        return requested
    return "cuda" if torch.cuda.is_available() else "cpu"


class Scorer:
    def __init__(self, weights_dir: str | Path, device: str | None = None):
        import torch
        from .models.audio import AudioNet
        from .models.pulse import PulseNet
        from .models.visual import VisualNet
        from .training.loop import load_checkpoint

        self.torch = torch
        self.device = pick_device(device)
        self.dir = Path(weights_dir)
        self.visual = self.pulse = self.audio = None
        self.meta: dict[str, dict] = {}
        for name, cls, kwargs in (("visual", VisualNet, {"pretrained": False}),
                                  ("pulse", PulseNet, {}), ("audio", AudioNet, {})):
            f = self.dir / f"{name}.pt"
            if f.exists():
                net = cls(**kwargs)
                ck = load_checkpoint(f, net, self.device)
                net.to(self.device).eval()
                setattr(self, name, net)
                self.meta[name] = {"val_auc": ck.get("val_auc"), "epoch": ck.get("epoch"),
                                   **ck.get("config", {})}
        if not any((self.visual, self.pulse, self.audio)):
            raise WeightsNotFound(f"no visual.pt / pulse.pt / audio.pt in {self.dir}")
        # optional frozen DFDC-winner detector (weights/dfdc/...); SENTINEL_DFDC=0 disables it (saves ~3 s/clip)
        import os
        from .models import dfdc as dfdc_mod
        self.dfdc = None
        f = dfdc_mod.find_weights(self.dir)
        if f is not None and os.environ.get("SENTINEL_DFDC", "1") != "0":
            self.dfdc = dfdc_mod.load_detector(f, self.device)
            self.meta["dfdc"] = {"weights": f.name, "source": "github.com/selimsef/dfdc_deepfake_challenge (MIT)"}

    has_dfdc = property(lambda self: self.dfdc is not None)

    def dfdc_scores(self, crops: np.ndarray, from_cache: bool = False) -> dict:
        """Video-level fake probability from the frozen DFDC-winner model (not part of the fused score)."""
        from .models import dfdc as dfdc_mod
        if not from_cache:
            crops = jpeg_roundtrip(crops)       # same input as the cached crops it was measured on
        return dfdc_mod.score_crops(self.dfdc, crops, self.device)

    has_visual = property(lambda self: self.visual is not None)
    has_pulse = property(lambda self: self.pulse is not None)
    has_audio = property(lambda self: self.audio is not None)

    def _autocast(self):
        return self.torch.autocast(device_type="cuda", dtype=self.torch.float16,
                                   enabled=self.device.startswith("cuda"))

    # ------------------------------------------------------------------ visual
    def visual_scores(self, crops: np.ndarray, landmarks: np.ndarray, boxes: np.ndarray,
                      from_cache: bool = False) -> dict:
        """Score ``(S, H, W, 3)`` uint8 RGB crops (S even).

        Two interleaved passes (even / odd frames, each T = S/2 frames) are
        averaged, matching how the network was trained.
        """
        torch = self.torch
        s = len(crops)
        if s % 2:
            raise ValueError("number of sampled frames must be even")
        if not from_cache:                      # make live crops look like the cached JPEGs
            crops = jpeg_roundtrip(crops)
        clips, motions = [], []
        for off in (0, 1):
            idx = np.arange(off, s, 2)
            clips.append(crops[idx])
            motions.append(landmark_motion(landmarks[idx], boxes[idx]))
        x = torch.from_numpy(np.stack(clips)).permute(0, 1, 4, 2, 3).float().div(255.0).to(self.device)
        m = torch.from_numpy(np.stack(motions)).to(self.device)
        b, t = x.shape[:2]
        with torch.no_grad(), self._autocast():
            xn = self.visual.normalise(x.flatten(0, 1)).view_as(x)
            clip_logit, step_logits, frame_logits = self.visual(xn, m)
        clip_logit, step, frame = (a.float().cpu().numpy() for a in (clip_logit, step_logits, frame_logits))
        full_step, full_frame = np.zeros(s), np.zeros(s)
        full_step[0::2], full_step[1::2] = step[0], step[1]
        full_frame[0::2], full_frame[1::2] = frame[0], frame[1]
        return {"logit": float(clip_logit.mean()), "step_logits": full_step,
                "frame_logits": full_frame, "baseline_logit": float(full_frame.mean())}

    def heatmaps(self, crops: np.ndarray, frame_logits: np.ndarray, k: int = 3) -> list[dict]:
        """Grad-CAM for the ``k`` frames the frame head finds most suspicious."""
        from .models.visual import grad_cam
        order = np.argsort(-frame_logits)[:k]
        x = self.torch.from_numpy(crops[order]).permute(0, 3, 1, 2).float().div(255.0).to(self.device)
        cams = grad_cam(self.visual, self.visual.normalise(x)).cpu().numpy()
        return [{"index": int(i), "cam": c, "frame_logit": float(frame_logits[i])}
                for i, c in zip(order, cams)]

    # ------------------------------------------------------------------- pulse
    def pulse_scores(self, pulse: dict) -> dict:
        """``pulse`` is the output of ``signals.rppg.pulse_inputs``."""
        torch = self.torch
        with torch.no_grad():
            logits = self.pulse(torch.from_numpy(pulse["wave"]).to(self.device),
                                torch.from_numpy(pulse["psd"]).to(self.device),
                                torch.from_numpy(pulse["stats"]).to(self.device)).float().cpu().numpy()
        return {"logit": float(logits.mean()), "window_logits": logits}

    # ------------------------------------------------------------------- audio
    def audio_scores(self, feat: np.ndarray) -> dict:
        from .signals.audio_features import audio_windows
        torch = self.torch
        w = torch.from_numpy(audio_windows(feat.astype(np.float32))).to(self.device)
        with torch.no_grad():
            logits = self.audio(w).float().cpu().numpy()
        return {"logit": float(logits.mean()), "window_logits": logits}
