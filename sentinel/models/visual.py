"""Visual branch: EfficientNet-B4 spatial features + Temporal Convolutional Network.

``VisualNet`` is trained end to end on clips of ``T`` face crops:

    crops (B, T, 3, H, W) --EfficientNet-B4--> embeddings (B, T, 1792)
    [embeddings || landmark motion (B, T, 10)] --TCN--> clip logit + per-step logits

An auxiliary linear head on each frame embedding gives a single-frame score.
Trained alone (``--mode baseline``) it is the single-frame EfficientNet-B4
baseline the project compares against.
"""
from __future__ import annotations

import torch
import torch.nn as nn
import torch.nn.functional as F

from .. import config as C

IMAGENET_MEAN = (0.485, 0.456, 0.406)
IMAGENET_STD = (0.229, 0.224, 0.225)


class TemporalBlock(nn.Module):
    """Two dilated 1-D convolutions with GroupNorm and a residual connection."""

    def __init__(self, channels: int, dilation: int, dropout: float):
        super().__init__()
        self.conv1 = nn.Conv1d(channels, channels, 3, padding=dilation, dilation=dilation)
        self.conv2 = nn.Conv1d(channels, channels, 3, padding=dilation, dilation=dilation)
        self.norm1 = nn.GroupNorm(8, channels)
        self.norm2 = nn.GroupNorm(8, channels)
        self.drop = nn.Dropout(dropout)

    def forward(self, x: torch.Tensor) -> torch.Tensor:          # (B, C, T)
        h = self.drop(F.gelu(self.norm1(self.conv1(x))))
        h = self.norm2(self.conv2(h))
        return F.gelu(x + h)


class TemporalNet(nn.Module):
    """TCN over per-frame features -> (clip logit, per-step logits).

    The per-step logits localise *when* a clip looks manipulated; the clip logit
    uses learned attention pooling over time.
    """

    def __init__(self, in_dim: int = C.FEAT_DIM + C.LM_DIM, hidden: int = 128,
                 dilations: tuple[int, ...] = (1, 2, 4, 8), dropout: float = 0.3):
        super().__init__()
        self.norm_in = nn.LayerNorm(in_dim)
        self.proj = nn.Linear(in_dim, hidden)
        self.blocks = nn.ModuleList(TemporalBlock(hidden, d, dropout) for d in dilations)
        self.step_head = nn.Conv1d(hidden, 1, 1)
        self.attn = nn.Conv1d(hidden, 1, 1)
        self.clip_head = nn.Sequential(nn.Dropout(dropout), nn.Linear(hidden, 1))

    def forward(self, seq: torch.Tensor):                         # seq: (B, T, D)
        h = self.proj(self.norm_in(seq)).transpose(1, 2)          # (B, H, T)
        for block in self.blocks:
            h = block(h)
        step_logits = self.step_head(h).squeeze(1)                # (B, T)
        weights = torch.softmax(self.attn(h).squeeze(1), dim=1)   # (B, T)
        pooled = (h * weights.unsqueeze(1)).sum(dim=2)            # (B, H)
        return self.clip_head(pooled).squeeze(1), step_logits


class VisualNet(nn.Module):
    """``grad_ckpt`` trades ~30 % more compute for a large cut in activation memory (needed for 4 GB GPUs).

    ``freeze_bn`` keeps the backbone's BatchNorm layers in inference mode while training: a batch is a few
    clips of 16 frames of the *same* video, so its batch statistics are not representative and would
    differ from the running statistics used at test time.
    """

    def __init__(self, pretrained: bool = True, hidden: int = 128, embed_dropout: float = 0.4,
                 grad_ckpt: bool = False, freeze_bn: bool = True):
        super().__init__()
        self.grad_ckpt, self.freeze_bn = grad_ckpt, freeze_bn
        from torchvision.models import EfficientNet_B4_Weights, efficientnet_b4
        net = efficientnet_b4(weights=EfficientNet_B4_Weights.IMAGENET1K_V1 if pretrained else None)
        self.features = net.features                              # -> (N, 1792, H/32, W/32)
        self.pool = nn.AdaptiveAvgPool2d(1)
        self.embed_drop = nn.Dropout(embed_dropout)
        self.frame_head = nn.Linear(C.FEAT_DIM, 1)
        self.temporal = TemporalNet(hidden=hidden)
        self.register_buffer("mean", torch.tensor(IMAGENET_MEAN).view(1, 3, 1, 1))
        self.register_buffer("std", torch.tensor(IMAGENET_STD).view(1, 3, 1, 1))

    def train(self, mode: bool = True):
        super().train(mode)
        if mode and self.freeze_bn:
            for m in self.features.modules():
                if isinstance(m, nn.modules.batchnorm._BatchNorm):
                    m.eval()
        return self

    def normalise(self, x: torch.Tensor) -> torch.Tensor:
        """uint8-range or [0, 1] float images -> ImageNet-normalised."""
        return (x - self.mean) / self.std

    def embed(self, x: torch.Tensor):
        """``x`` is a normalised ``(N, 3, H, W)`` batch -> (embeddings (N, 1792), feature map)."""
        if self.grad_ckpt and self.training and torch.is_grad_enabled():
            from torch.utils.checkpoint import checkpoint
            fmap = x
            for stage in self.features:
                fmap = checkpoint(stage, fmap, use_reentrant=False)
        else:
            fmap = self.features(x)
        return self.pool(fmap).flatten(1), fmap

    def forward(self, frames: torch.Tensor, motion: torch.Tensor):
        """frames ``(B, T, 3, H, W)`` normalised, motion ``(B, T, LM_DIM)``.

        Returns ``(clip_logit (B,), step_logits (B, T), frame_logits (B, T))``.
        """
        b, t = frames.shape[:2]
        emb, _ = self.embed(frames.flatten(0, 1))
        emb = self.embed_drop(emb)
        frame_logits = self.frame_head(emb).view(b, t)
        clip_logit, step_logits = self.temporal(torch.cat([emb.view(b, t, -1), motion], dim=-1))
        return clip_logit, step_logits, frame_logits


def grad_cam(net: VisualNet, x: torch.Tensor, out_size: int = C.IMG_SIZE) -> torch.Tensor:
    """Grad-CAM of the frame head's fake logit on the last EfficientNet stage.

    ``x`` is a normalised ``(N, 3, H, W)`` batch.  Returns ``(N, out_size, out_size)``
    in [0, 1]; high values mark regions that pushed the frame towards "fake".
    """
    was_training = net.training
    net.eval()
    with torch.enable_grad():
        emb, fmap = net.embed(x)
        logit = net.frame_head(emb).sum()
        grads = torch.autograd.grad(logit, fmap)[0]
    weights = grads.mean(dim=(2, 3), keepdim=True)
    cam = F.relu((weights * fmap).sum(dim=1, keepdim=True)).detach()
    cam = F.interpolate(cam, size=(out_size, out_size), mode="bilinear", align_corners=False)
    flat = cam.flatten(1)
    lo, hi = flat.min(dim=1)[0].view(-1, 1, 1, 1), flat.max(dim=1)[0].view(-1, 1, 1, 1)
    cam = (cam - lo) / (hi - lo).clamp_min(1e-8)
    net.train(was_training)
    return cam.squeeze(1)
