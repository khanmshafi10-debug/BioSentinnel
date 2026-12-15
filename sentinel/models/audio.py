"""Audio branch: 2-D CNN over [log-Mel, time-phase, frequency-phase] features."""
from __future__ import annotations

import torch
import torch.nn as nn

from .. import config as C


class AudioNet(nn.Module):
    def __init__(self, width: int = 24, dropout: float = 0.3):
        super().__init__()

        def block(cin, cout):
            return nn.Sequential(nn.Conv2d(cin, cout, 3, padding=1), nn.BatchNorm2d(cout),
                                 nn.ReLU(inplace=True), nn.Conv2d(cout, cout, 3, padding=1),
                                 nn.BatchNorm2d(cout), nn.ReLU(inplace=True), nn.MaxPool2d(2))

        self.body = nn.Sequential(block(C.AUDIO_CHANNELS, width), block(width, width * 2),
                                  block(width * 2, width * 4), block(width * 4, width * 4))
        self.pool = nn.AdaptiveAvgPool2d(1)
        self.head = nn.Sequential(nn.Flatten(), nn.Dropout(dropout), nn.Linear(width * 4, 1))

    def forward(self, x: torch.Tensor) -> torch.Tensor:           # (B, 3, N_MELS, T)
        return self.head(self.pool(self.body(x))).squeeze(1)
