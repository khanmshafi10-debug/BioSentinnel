"""Physiological branch: 1-D CNN over rPPG pulse windows."""
from __future__ import annotations

import torch
import torch.nn as nn

from .. import config as C


class PulseNet(nn.Module):
    """Classifies a 5 s window as real (a heartbeat rhythm is present) or fake.

    Inputs
    ------
    wave  ``(B, 2, PULSE_WIN)``    CHROM and POS signals
    psd   ``(B, PSD_BINS)``        normalised power spectrum
    stats ``(B, N_PULSE_STATS)``   SNR / peak-ratio descriptors
    """

    def __init__(self, hidden: int = 64, dropout: float = 0.3):
        super().__init__()

        def block(cin, cout, k):
            return nn.Sequential(nn.Conv1d(cin, cout, k, padding=k // 2), nn.BatchNorm1d(cout),
                                 nn.ReLU(inplace=True), nn.MaxPool1d(2))

        self.wave = nn.Sequential(block(2, 32, 7), block(32, hidden, 5), block(hidden, hidden, 3),
                                  nn.AdaptiveAvgPool1d(1), nn.Flatten())
        self.spec = nn.Sequential(nn.Linear(C.PSD_BINS, 64), nn.ReLU(inplace=True))
        self.head = nn.Sequential(nn.Dropout(dropout),
                                  nn.Linear(hidden + 64 + C.N_PULSE_STATS, 64),
                                  nn.ReLU(inplace=True), nn.Linear(64, 1))

    def forward(self, wave: torch.Tensor, psd: torch.Tensor, stats: torch.Tensor) -> torch.Tensor:
        z = torch.cat([self.wave(wave), self.spec(psd * C.PSD_BINS), stats], dim=1)
        return self.head(z).squeeze(1)
