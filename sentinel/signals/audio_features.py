"""Audio features for the voice branch, implemented with NumPy/SciPy only.

Each utterance becomes a ``(3, N_MELS, T)`` tensor:

0. log-Mel spectrogram (per-utterance mean/variance normalised)
1. *time phase coherence*  - cos of the wrapped 2nd difference of STFT phase
   along time.  A stationary partial gives ~1; a phase break, a vocoder
   artefact or noise gives lower values.
2. *frequency phase coherence* - the same along frequency (smoothness of the
   group delay), which neural vocoders often disturb.

Channels 1-2 are magnitude-weighted and pooled with the Mel filterbank so that
silence / noise floor does not dominate.
"""
from __future__ import annotations

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from scipy import signal

from .. import config as C

_EPS = 1e-10


def hz_to_mel(f):
    return 2595.0 * np.log10(1.0 + np.asarray(f, dtype=np.float64) / 700.0)


def mel_to_hz(m):
    return 700.0 * (10.0 ** (np.asarray(m, dtype=np.float64) / 2595.0) - 1.0)


def mel_filterbank(sr: int = C.AUDIO_SR, n_fft: int = C.N_FFT, n_mels: int = C.N_MELS,
                   fmin: float = 0.0, fmax: float | None = None) -> np.ndarray:
    """Triangular, area-normalised HTK Mel filterbank, shape ``(n_mels, n_fft//2+1)``."""
    fmax = fmax or sr / 2.0
    hz = mel_to_hz(np.linspace(hz_to_mel(fmin), hz_to_mel(fmax), n_mels + 2))
    freqs = np.linspace(0.0, sr / 2.0, n_fft // 2 + 1)
    fb = np.zeros((n_mels, len(freqs)))
    for i in range(n_mels):
        lo, ce, hi = hz[i], hz[i + 1], hz[i + 2]
        up = (freqs - lo) / (ce - lo)
        down = (hi - freqs) / (hi - ce)
        fb[i] = np.maximum(0.0, np.minimum(up, down))
    fb *= (2.0 / (hz[2:] - hz[:-2]))[:, None]
    return fb


def stft(x: np.ndarray, n_fft: int = C.N_FFT, win_length: int = C.WIN_LENGTH,
         hop: int = C.HOP_LENGTH) -> np.ndarray:
    """Centre-padded STFT, complex array ``(n_fft//2+1, T)``."""
    x = np.asarray(x, dtype=np.float64)
    x = np.pad(x, (n_fft // 2, n_fft // 2), mode="reflect" if len(x) > n_fft // 2 else "constant")
    window = np.zeros(n_fft)
    off = (n_fft - win_length) // 2
    window[off:off + win_length] = np.hanning(win_length + 1)[:-1]   # periodic Hann
    frames = sliding_window_view(x, n_fft)[::hop]
    return np.fft.rfft(frames * window, axis=1).T


def _wrap(a: np.ndarray) -> np.ndarray:
    return (a + np.pi) % (2.0 * np.pi) - np.pi


def phase_coherence(spec: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Per-bin phase coherence along time and along frequency, both in [-1, 1].

    Time:  the instantaneous-frequency deviation of a stationary partial is
    constant, so the wrapped *second* difference of phase is ~0 -> cos ~ 1.
    Both outputs have the same shape as ``spec``; undefined edge bins are 0.
    """
    phase = np.angle(spec)
    n_bins, n_frames = phase.shape
    k = np.arange(n_bins)[:, None]
    expected = 2.0 * np.pi * k * C.HOP_LENGTH / C.N_FFT
    inst = _wrap(np.diff(phase, axis=1) - expected)                 # (F, T-1)
    d2t = _wrap(np.diff(inst, axis=1))                              # (F, T-2)
    coh_t = np.zeros_like(phase)
    coh_t[:, 2:] = np.cos(d2t)
    d2f = _wrap(np.diff(_wrap(np.diff(phase, axis=0)), axis=0))     # (F-2, T)
    coh_f = np.zeros_like(phase)
    coh_f[1:-1] = np.cos(d2f)
    return coh_t, coh_f


def resample_audio(x: np.ndarray, sr_in: int, sr_out: int = C.AUDIO_SR) -> np.ndarray:
    if sr_in == sr_out:
        return np.asarray(x, dtype=np.float32)
    g = np.gcd(sr_in, sr_out)
    return signal.resample_poly(x, sr_out // g, sr_in // g).astype(np.float32)


def extract_features(x: np.ndarray, sr: int = C.AUDIO_SR) -> np.ndarray:
    """``(3, N_MELS, T)`` float32 feature tensor for a mono waveform."""
    x = np.asarray(x, dtype=np.float64)
    if x.ndim == 2:                                  # stereo -> mono
        x = x.mean(axis=1)
    if sr != C.AUDIO_SR:
        x = resample_audio(x, sr, C.AUDIO_SR).astype(np.float64)
    if len(x) < C.N_FFT:
        raise ValueError("audio shorter than one analysis frame")
    peak = np.abs(x).max()
    if peak < 1e-6:
        raise ValueError("audio is silent")
    x = x / peak
    spec = stft(x)
    mag = np.abs(spec)
    fb = mel_filterbank()
    logmel = np.log(fb @ (mag ** 2) + _EPS)
    logmel = (logmel - logmel.mean()) / (logmel.std() + 1e-6)
    coh_t, coh_f = phase_coherence(spec)
    denom = fb @ mag + _EPS
    pooled_t = (fb @ (mag * coh_t)) / denom
    pooled_f = (fb @ (mag * coh_f)) / denom
    return np.stack([logmel, pooled_t, pooled_f]).astype(np.float32)


def audio_windows(feat: np.ndarray, n_frames: int = C.AUDIO_FRAMES,
                  hop: int = C.AUDIO_HOP_FRAMES) -> np.ndarray:
    """Slice ``(3, M, T)`` features into ``(N, 3, M, n_frames)`` windows (pad short clips)."""
    t = feat.shape[-1]
    if t < n_frames:
        pad = n_frames - t
        feat = np.pad(feat, ((0, 0), (0, 0), (0, pad)), mode="wrap")
        t = n_frames
    starts = list(range(0, t - n_frames + 1, hop))
    if starts[-1] != t - n_frames:
        starts.append(t - n_frames)
    return np.stack([feat[..., s:s + n_frames] for s in starts])


def random_crop(feat: np.ndarray, n_frames: int = C.AUDIO_FRAMES, rng=None) -> np.ndarray:
    """Training-time crop of a ``(3, M, T)`` tensor to a fixed number of frames."""
    rng = rng or np.random.default_rng()
    t = feat.shape[-1]
    if t <= n_frames:
        return audio_windows(feat, n_frames, n_frames)[0]
    s = int(rng.integers(0, t - n_frames + 1))
    return feat[..., s:s + n_frames]
