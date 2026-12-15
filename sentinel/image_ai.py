"""Local AI-generated-image detector (pixel analysis, no upload).

Gives images, and videos without a usable face, a real/AI decision even when the file carries no AI label and
the optional external detector (Sightengine) is not configured or out of quota.

The model is a public Hugging Face image classifier stored in ``weights_image/`` (see tools/fetch_image_models.sh
and tools/eval_image_models.py for how it was chosen and calibrated). Its decision thresholds live in
``weights_image/calibration.json``:

    {"model": ["commfor_frontier", "commfor_lowq"], "fake_at": 0.80, "real_at": 0.20, ...measured accuracy...}

Scores between ``real_at`` and ``fake_at`` are reported as "uncertain".
"""
from __future__ import annotations

import json
import threading
from pathlib import Path

import numpy as np

_AI_WORDS = ("ai", "fake", "artificial", "generated", "synthetic", "machine")


class SingleImageModel:
    """One lazy-loaded image classifier. ``score`` returns P(AI-generated) for each image."""

    def __init__(self, model_dir: str | Path, device: str | None = None):
        self.model_dir = Path(model_dir)
        self.device_pref = device
        self._model = None
        self._proc = None
        self._ai_index = 1
        self._lock = threading.Lock()

    @property
    def available(self) -> bool:
        if self._model is not None:
            return True
        if not (self.model_dir / "config.json").exists() or not (self.model_dir / "model.safetensors").exists():
            return False
        try:
            if self._timm_config() is not None:
                import timm  # noqa: F401
            else:
                import transformers  # noqa: F401
        except ImportError:
            return False
        return True

    def _timm_config(self) -> dict | None:
        """Community Forensics style checkpoints: a timm ViT with one raw logit (config.json says so)."""
        try:
            cfg = json.loads((self.model_dir / "config.json").read_text())
        except (OSError, ValueError):
            return None
        archs = cfg.get("architectures") or []
        if cfg.get("output") == "single_raw_logit" or "model_size" in cfg or any(str(a).startswith("vit_") for a in archs):
            return cfg
        return None

    def _load_timm(self, cfg: dict, device: str) -> None:
        import timm
        import torch
        from safetensors.torch import load_file
        arch = next((a for a in cfg.get("architectures") or [] if str(a).startswith("vit_")), None)
        size = int(cfg.get("input_size", 384))
        arch = arch or f"vit_{cfg.get('model_size', 'small')}_patch{cfg.get('patch_size', 16)}_{size}"
        model = timm.create_model(arch, pretrained=False, num_classes=1)
        state = load_file(str(self.model_dir / "model.safetensors"))
        want = model.state_dict()
        for prefix in ("", "model.", "module.", "backbone.", "vit.", "net."):
            cand = {k[len(prefix):]: v for k, v in state.items() if k.startswith(prefix)}
            if cand and set(cand) >= {"cls_token", "pos_embed"} and len(set(cand) & set(want)) >= len(want) - 2:
                state = cand
                break
        # Some exports name the 1-logit classifier differently; map it onto timm's "head".
        for k in list(state):
            if k.endswith(("fc.weight", "classifier.weight", "head.fc.weight")) and "head.weight" not in state:
                state["head.weight"] = state.pop(k)
            if k.endswith(("fc.bias", "classifier.bias", "head.fc.bias")) and "head.bias" not in state:
                state["head.bias"] = state.pop(k)
        missing, unexpected = model.load_state_dict(state, strict=False)
        if missing:
            raise RuntimeError(f"image model weights do not fit {arch}: missing {missing[:5]}")
        cal = cfg.get("calibration") or {}
        self._platt = (float(cal.get("slope", 1.0)), float(cal.get("intercept", 0.0)))
        self._prep = {"short": int(cfg.get("resize_short_edge", round(size * 440 / 384))), "crop": size,
                      "mean": torch.tensor(cfg.get("image_mean", [0.485, 0.456, 0.406])).view(3, 1, 1),
                      "std": torch.tensor(cfg.get("image_std", [0.229, 0.224, 0.225])).view(3, 1, 1)}
        self._kind = "timm"
        self._model = model.to(device).eval()

    def _timm_tensor(self, im):
        import torch
        from PIL import Image
        p = self._prep
        w, h = im.size
        s = p["short"] / min(w, h)
        im = im.resize((max(p["crop"], round(w * s)), max(p["crop"], round(h * s))), Image.BICUBIC)
        w, h = im.size
        left, top = (w - p["crop"]) // 2, (h - p["crop"]) // 2
        im = im.crop((left, top, left + p["crop"], top + p["crop"]))
        x = torch.from_numpy(np.asarray(im, dtype=np.float32) / 255.0).permute(2, 0, 1)
        return (x - p["mean"]) / p["std"]

    def _load(self) -> None:
        with self._lock:
            if self._model is not None:
                return
            import torch
            device = self.device_pref or ("cuda" if torch.cuda.is_available() else "cpu")
            cfg = self._timm_config()
            if cfg is not None:
                self._load_timm(cfg, device)
                return
            from transformers import AutoImageProcessor, AutoModelForImageClassification
            self._proc = AutoImageProcessor.from_pretrained(self.model_dir)
            model = AutoModelForImageClassification.from_pretrained(self.model_dir)
            labels = {int(k): str(v).lower() for k, v in (model.config.id2label or {}).items()}
            ai = [i for i, name in labels.items() if any(w in name.split() or w in name for w in _AI_WORDS)
                  and not any(h in name for h in ("human", "real"))]
            self._ai_index = ai[0] if ai else 1
            self._model = model.to(device).eval()

    def score(self, images) -> list[float]:
        """``images``: PIL images or HxWx3 uint8 RGB arrays."""
        if not images:
            return []
        self._load()
        import torch
        from PIL import Image
        pil = [im if isinstance(im, Image.Image) else Image.fromarray(np.asarray(im)) for im in images]
        pil = [im.convert("RGB") for im in pil]
        out: list[float] = []
        if getattr(self, "_kind", "hf") == "timm":
            slope, intercept = self._platt
            with torch.inference_mode():
                for i in range(0, len(pil), 8):
                    x = torch.stack([self._timm_tensor(im) for im in pil[i:i + 8]]).to(next(self._model.parameters()).device)
                    logit = self._model(x).float().view(-1)
                    out.extend(float(v) for v in torch.sigmoid(slope * logit + intercept).cpu())
            return out
        with torch.inference_mode():
            for i in range(0, len(pil), 8):
                batch = self._proc(images=pil[i:i + 8], return_tensors="pt").to(self._model.device)
                probs = torch.softmax(self._model(**batch).logits.float(), dim=-1)[:, self._ai_index]
                out.extend(float(p) for p in probs.cpu())
        return out



def _logit(p: float) -> float:
    p = min(max(float(p), 1e-6), 1 - 1e-6)
    return float(np.log(p / (1 - p)))


class ImageAIScorer:
    """The installed detector: one model, or several whose log-odds are averaged (an ensemble).

    ``calibration.json`` names them: ``{"model": "commfor_frontier"}`` or ``{"model": ["a", "b"]}``.
    ``SENTINEL_IMAGE_MODEL_DIR`` (the cloud copy) gives their folders instead, separated by ``os.pathsep``.
    """

    def __init__(self, root: str | Path = "weights_image", device: str | None = None):
        import os
        self.root = Path(root)
        cal_path = self.root / "calibration.json"
        self.cal: dict = json.loads(cal_path.read_text()) if cal_path.exists() else {}
        names = self.cal.get("model", "commfor_frontier")
        names = [names] if isinstance(names, str) else list(names)
        env = os.environ.get("SENTINEL_IMAGE_MODEL_DIR")
        dirs = [Path(d) for d in env.split(os.pathsep)] if env else [self.root / n for n in names]
        self.members = [SingleImageModel(d, device) for d in dirs]

    @property
    def model_dir(self) -> Path:
        return self.members[0].model_dir

    @model_dir.setter
    def model_dir(self, value) -> None:                  # tools: evaluate one folder
        self.members = [SingleImageModel(value, self.members[0].device_pref)]

    @property
    def available(self) -> bool:
        return bool(self.members) and all(m.available for m in self.members)

    @property
    def fake_at(self) -> float:
        return float(self.cal.get("fake_at", 0.80))

    @property
    def real_at(self) -> float:
        return float(self.cal.get("real_at", 0.20))

    @property
    def decide_at(self) -> float:
        """Single real/AI line for a forced answer (calibration "decide_at"; else the middle of the band)."""
        if self.cal.get("decide_at"):
            return float(self.cal["decide_at"])
        return float(1 / (1 + np.exp(-(_logit(self.fake_at) + _logit(self.real_at)) / 2)))

    def score(self, images) -> list[float]:
        if not images:
            return []
        per = [m.score(images) for m in self.members]
        if len(per) == 1:
            return per[0]
        return [float(1 / (1 + np.exp(-np.mean([_logit(p[i]) for p in per])))) for i in range(len(images))]

    def score_file(self, path: str | Path) -> float:
        from PIL import Image, ImageOps
        with Image.open(path) as im:
            im = ImageOps.exif_transpose(im)          # phone photos are often stored rotated
            return self.score([im])[0]

    def decide(self, p: float) -> str:
        if p >= self.fake_at:
            return "fake"
        if p <= self.real_at:
            return "real"
        return "uncertain"
