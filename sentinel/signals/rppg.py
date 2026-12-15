"""Remote photoplethysmography (rPPG): recover a pulse signal from skin colour.

Two classical, training-free algorithms are implemented from their papers:

* CHROM - de Haan & Jeanne, "Robust pulse rate from chrominance-based rPPG",
  IEEE TBME 2013.
* POS   - Wang et al., "Algorithmic principles of remote PPG", IEEE TBME 2017.

Both take the per-frame mean RGB of skin pixels, shape ``(T, 3)`` in R, G, B
order, and return a band-passed, z-scored 1-D pulse signal of length ``T``.
"""
from __future__ import annotations

import numpy as np
from scipy import signal

from .. import config as C

_EPS = 1e-8


def _sos(fs: float, band: tuple[float, float] = C.PULSE_BAND, order: int = 3):
    nyq = fs / 2.0
    hi = min(band[1], 0.95 * nyq)
    if band[0] >= hi:
        raise ValueError(f"sampling rate {fs} Hz is too low for band {band}")
    return signal.butter(order, [band[0] / nyq, hi / nyq], btype="band", output="sos")


def bandpass(x: np.ndarray, fs: float, band: tuple[float, float] = C.PULSE_BAND) -> np.ndarray:
    """Zero-phase Butterworth band-pass along axis 0. Works for short windows."""
    x = np.asarray(x, dtype=np.float64)
    if x.shape[0] < 8:
        raise ValueError("signal too short to filter")
    sos = _sos(fs, band)
    padlen = min(3 * (2 * len(sos) + 1), x.shape[0] - 1)
    return signal.sosfiltfilt(sos, x, axis=0, padlen=padlen)


def _zscore(x: np.ndarray) -> np.ndarray:
    x = np.asarray(x, dtype=np.float64)
    return (x - x.mean()) / (x.std() + _EPS)


def _windows(n: int, fs: float, win_sec: float) -> tuple[int, int]:
    length = int(round(win_sec * fs))
    length = max(min(length, n), 8)
    return length, max(length // 2, 1)


def _check_rgb(rgb: np.ndarray) -> np.ndarray:
    rgb = np.asarray(rgb, dtype=np.float64)
    if rgb.ndim != 2 or rgb.shape[1] != 3:
        raise ValueError(f"expected (T, 3) RGB trace, got {rgb.shape}")
    if not np.isfinite(rgb).all():
        raise ValueError("RGB trace contains NaN/inf; interpolate gaps first")
    return rgb


def chrom(rgb: np.ndarray, fs: float, win_sec: float = 1.6) -> np.ndarray:
    """CHROM pulse signal (overlap-add of 1.6 s windows)."""
    rgb = _check_rgb(rgb)
    n = len(rgb)
    length, step = _windows(n, fs, win_sec)
    taper = np.hanning(length + 2)[1:-1]
    out = np.zeros(n)
    norm = np.zeros(n)
    starts = list(range(0, n - length + 1, step))
    if starts[-1] != n - length:
        starts.append(n - length)
    for s in starts:
        seg = rgb[s:s + length]
        mean = seg.mean(axis=0)
        if np.any(mean < _EPS):
            continue
        c = seg / mean
        xs = 3.0 * c[:, 0] - 2.0 * c[:, 1]
        ys = 1.5 * c[:, 0] + c[:, 1] - 1.5 * c[:, 2]
        xf, yf = bandpass(xs, fs), bandpass(ys, fs)
        alpha = xf.std() / (yf.std() + _EPS)
        h = xf - alpha * yf
        out[s:s + length] += taper * h
        norm[s:s + length] += taper
    out = np.divide(out, norm, out=np.zeros_like(out), where=norm > _EPS)
    return _zscore(bandpass(out, fs))


def pos(rgb: np.ndarray, fs: float, win_sec: float = 1.6) -> np.ndarray:
    """POS (plane-orthogonal-to-skin) pulse signal."""
    rgb = _check_rgb(rgb)
    n = len(rgb)
    length, step = _windows(n, fs, win_sec)
    proj = np.array([[0.0, 1.0, -1.0], [-2.0, 1.0, 1.0]])
    taper = np.hanning(length + 2)[1:-1]
    out = np.zeros(n)
    norm = np.zeros(n)
    starts = list(range(0, n - length + 1, step))
    if starts[-1] != n - length:
        starts.append(n - length)
    for s in starts:
        seg = rgb[s:s + length]
        mean = seg.mean(axis=0)
        if np.any(mean < _EPS):
            continue
        sig = (seg / mean) @ proj.T                       # (L, 2)
        h = sig[:, 0] + (sig[:, 0].std() / (sig[:, 1].std() + _EPS)) * sig[:, 1]
        h = h - h.mean()
        out[s:s + length] += taper * h
        norm[s:s + length] += taper
    out = np.divide(out, norm, out=np.zeros_like(out), where=norm > _EPS)
    return _zscore(bandpass(out, fs))


# --------------------------------------------------------------------------
# Spectral analysis
# --------------------------------------------------------------------------
def spectrum(sig: np.ndarray, fs: float, nfft: int = 2048) -> tuple[np.ndarray, np.ndarray]:
    """Hann-windowed, zero-padded periodogram. Returns (freqs_hz, power)."""
    f, p = signal.periodogram(sig, fs=fs, window="hann", nfft=max(nfft, len(sig)),
                              detrend="constant", scaling="spectrum")
    return f, p


def pulse_stats(sig: np.ndarray, fs: float, band: tuple[float, float] = C.PULSE_BAND) -> dict:
    """Pulse-rate estimate and quality metrics for one pulse signal.

    * ``bpm``         - frequency of the strongest spectral peak in ``band``
    * ``snr_db``      - power within +-0.1 Hz of the peak and of its 2nd harmonic
                        versus the rest of the band (de Haan & Jeanne's SNR)
    * ``peak_ratio``  - peak power / total in-band power (1.0 = pure tone)
    """
    f, p = spectrum(sig, fs)
    in_band = (f >= band[0]) & (f <= band[1])
    if not in_band.any() or p[in_band].sum() <= _EPS:
        return {"bpm": float("nan"), "peak_hz": float("nan"), "snr_db": -30.0, "peak_ratio": 0.0}
    fb, pb = f[in_band], p[in_band]
    k = int(np.argmax(pb))
    peak_hz = float(fb[k])
    sig_mask = np.abs(fb - peak_hz) <= 0.1
    if 2 * peak_hz <= band[1]:
        sig_mask |= np.abs(fb - 2 * peak_hz) <= 0.1
    signal_power = pb[sig_mask].sum()
    noise_power = pb[~sig_mask].sum()
    snr_db = 10.0 * np.log10((signal_power + _EPS) / (noise_power + _EPS))
    return {
        "bpm": peak_hz * 60.0,
        "peak_hz": peak_hz,
        "snr_db": float(np.clip(snr_db, -30.0, 30.0)),
        "peak_ratio": float(pb[k] / (pb.sum() + _EPS)),
    }


def psd_features(sig: np.ndarray, fs: float, nbins: int = C.PSD_BINS,
                 frange: tuple[float, float] = C.PSD_RANGE) -> np.ndarray:
    """Normalised power spectrum on a fixed frequency grid (sums to 1)."""
    f, p = spectrum(sig, fs)
    grid = np.linspace(frange[0], frange[1], nbins)
    v = np.interp(grid, f, p)
    return (v / (v.sum() + _EPS)).astype(np.float32)


# --------------------------------------------------------------------------
# Trace helpers
# --------------------------------------------------------------------------
def fill_gaps(trace: np.ndarray) -> tuple[np.ndarray, float]:
    """Linearly interpolate NaN rows (frames without a face).

    Returns the filled trace and the fraction of frames that had real data.
    """
    trace = np.asarray(trace, dtype=np.float64).copy()
    ok = np.isfinite(trace).all(axis=1)
    coverage = float(ok.mean()) if len(ok) else 0.0
    if coverage == 0.0:
        raise ValueError("no frames with a usable face region")
    idx = np.arange(len(trace))
    for c in range(trace.shape[1]):
        trace[:, c] = np.interp(idx, idx[ok], trace[ok, c])
    return trace, coverage


def resample_trace(trace: np.ndarray, fs_in: float, fs_out: float = C.PULSE_FS) -> np.ndarray:
    """Linear resampling of a ``(T, ...)`` trace to ``fs_out`` Hz."""
    trace = np.asarray(trace, dtype=np.float64)
    if abs(fs_in - fs_out) < 1e-6:
        return trace
    t_in = np.arange(len(trace)) / fs_in
    t_out = np.arange(0.0, t_in[-1] + 1e-9, 1.0 / fs_out)
    flat = trace.reshape(len(trace), -1)
    res = np.stack([np.interp(t_out, t_in, flat[:, i]) for i in range(flat.shape[1])], axis=1)
    return res.reshape((len(t_out),) + trace.shape[1:])


def pulse_inputs(rgb: np.ndarray, fs: float, win: int = C.PULSE_WIN, hop: int = C.PULSE_HOP) -> dict:
    """Everything the pulse branch (and the portal graph) needs from an RGB trace.

    Returns a dict with the full-clip CHROM/POS signals, clip-level statistics,
    and sliding-window model inputs:

    ``wave``  (N, 2, win)  CHROM and POS windows, each z-scored
    ``psd``   (N, PSD_BINS)
    ``stats`` (N, 4)       snr_chrom/30, snr_pos/30, peak_ratio_chrom, peak_ratio_pos
    """
    rgb, coverage = fill_gaps(rgb)
    rgb = resample_trace(rgb, fs, C.PULSE_FS)
    # Frame-rate rounding can leave a nominal 5.0 s clip a few samples short of one window (e.g. 125 frames
    # at 25 fps -> 149 samples at 30 Hz).  validate_input() accepts clips down to MIN_SECONDS - 0.25 s, so
    # tolerate the same shortfall by repeating the last sample (<= 0.25 s; negligible for a 5 s window).
    shortfall = win - len(rgb)
    if 0 < shortfall <= int(0.25 * C.PULSE_FS):
        rgb = np.concatenate([rgb, np.repeat(rgb[-1:], shortfall, axis=0)])
    if len(rgb) < win:
        raise ValueError(f"clip too short: need >= {win / C.PULSE_FS:.1f} s of video, "
                         f"got {len(rgb) / C.PULSE_FS:.1f} s")
    ch, ps = chrom(rgb, C.PULSE_FS), pos(rgb, C.PULSE_FS)
    waves, psds, stats, starts = [], [], [], []
    for s in range(0, len(rgb) - win + 1, hop):
        # re-extract per window so each window is self-contained (as at train time)
        w_rgb = rgb[s:s + win]
        wc, wp = chrom(w_rgb, C.PULSE_FS), pos(w_rgb, C.PULSE_FS)
        sc, sp = pulse_stats(wc, C.PULSE_FS), pulse_stats(wp, C.PULSE_FS)
        waves.append(np.stack([wc, wp]))
        psds.append(psd_features(0.5 * (wc + wp), C.PULSE_FS))
        stats.append([sc["snr_db"] / 30.0, sp["snr_db"] / 30.0, sc["peak_ratio"], sp["peak_ratio"]])
        starts.append(s / C.PULSE_FS)
    return {
        "chrom": ch, "pos": ps, "fs": C.PULSE_FS, "coverage": coverage,
        "clip_stats": {"chrom": pulse_stats(ch, C.PULSE_FS), "pos": pulse_stats(ps, C.PULSE_FS)},
        "wave": np.asarray(waves, dtype=np.float32),
        "psd": np.asarray(psds, dtype=np.float32),
        "stats": np.asarray(stats, dtype=np.float32),
        "window_start_sec": np.asarray(starts, dtype=np.float32),
    }
