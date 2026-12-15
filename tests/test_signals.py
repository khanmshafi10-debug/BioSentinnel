"""Unit tests for the signal-processing core (no deep-learning dependencies)."""
import numpy as np
import pytest

from sentinel import config as C
from sentinel.signals import audio_features as af
from sentinel.signals import rppg
from sentinel.synthetic import rgb_trace


# --------------------------------------------------------------------------- rPPG
@pytest.fixture(scope="module")
def real_trace():
    return rgb_trace(seconds=12, bpm=72, seed=1)


@pytest.fixture(scope="module")
def fake_trace():
    return rgb_trace(seconds=12, bpm=None, seed=2)


@pytest.mark.parametrize("fn", [rppg.chrom, rppg.pos])
def test_pulse_rate_recovered(fn, real_trace):
    sig = fn(real_trace, 30.0)
    stats = rppg.pulse_stats(sig, 30.0)
    assert abs(stats["bpm"] - 72) < 3.0
    assert stats["snr_db"] > 3.0


@pytest.mark.parametrize("fn", [rppg.chrom, rppg.pos])
def test_no_pulse_has_much_lower_snr(fn, real_trace, fake_trace):
    real = rppg.pulse_stats(fn(real_trace, 30.0), 30.0)
    fake = rppg.pulse_stats(fn(fake_trace, 30.0), 30.0)
    assert real["snr_db"] > fake["snr_db"] + 6.0
    assert real["peak_ratio"] > fake["peak_ratio"]


@pytest.mark.parametrize("bpm", [55, 90, 120])
def test_other_heart_rates(bpm):
    tr = rgb_trace(seconds=12, bpm=bpm, seed=3)
    st = rppg.pulse_stats(rppg.pos(tr, 30.0), 30.0)
    assert abs(st["bpm"] - bpm) < 4.0


def test_output_is_zscored_and_same_length(real_trace):
    for fn in (rppg.chrom, rppg.pos):
        s = fn(real_trace, 30.0)
        assert s.shape == (len(real_trace),)
        assert abs(s.mean()) < 1e-6 and abs(s.std() - 1) < 1e-4


def test_rejects_bad_input():
    with pytest.raises(ValueError):
        rppg.chrom(np.ones((100, 2)), 30.0)
    with pytest.raises(ValueError):
        rppg.pos(np.full((100, 3), np.nan), 30.0)


def test_fill_gaps_and_coverage():
    t = np.tile(np.arange(10.0)[:, None], (1, 3))
    t[3:5] = np.nan
    filled, cov = rppg.fill_gaps(t)
    assert cov == pytest.approx(0.8)
    assert np.allclose(filled[:, 0], np.arange(10.0))
    with pytest.raises(ValueError):
        rppg.fill_gaps(np.full((5, 3), np.nan))


def test_resample_preserves_frequency():
    fs_in = 25.0
    t = np.arange(0, 12, 1 / fs_in)
    x = np.stack([np.sin(2 * np.pi * 1.2 * t)] * 3, axis=1)
    y = rppg.resample_trace(x, fs_in, 30.0)
    assert abs(len(y) / 30.0 - len(x) / fs_in) < 0.1
    assert abs(rppg.pulse_stats(y[:, 0], 30.0)["peak_hz"] - 1.2) < 0.05


def test_pulse_inputs_shapes(real_trace):
    d = rppg.pulse_inputs(real_trace, 30.0)
    n = len(d["wave"])
    assert d["wave"].shape == (n, 2, C.PULSE_WIN) and n >= 2
    assert d["psd"].shape == (n, C.PSD_BINS)
    assert d["stats"].shape == (n, C.N_PULSE_STATS)
    assert np.allclose(d["psd"].sum(axis=1), 1.0, atol=1e-4)
    assert abs(d["clip_stats"]["chrom"]["bpm"] - 72) < 3


def test_pulse_inputs_non_30fps_and_gaps():
    tr = rgb_trace(seconds=10, fps=24.0, bpm=66, seed=4)
    tr[40:60] = np.nan
    d = rppg.pulse_inputs(tr, 24.0)
    assert d["coverage"] < 1.0
    assert abs(d["clip_stats"]["pos"]["bpm"] - 66) < 4


def test_clip_too_short_raises():
    with pytest.raises(ValueError, match="too short"):
        rppg.pulse_inputs(rgb_trace(seconds=3, bpm=70), 30.0)


# --------------------------------------------------------------------------- audio
def test_mel_scale_anchor():
    assert af.hz_to_mel(1000.0) == pytest.approx(1000.0, abs=0.1)
    assert af.mel_to_hz(af.hz_to_mel(440.0)) == pytest.approx(440.0)


def test_filterbank_is_well_formed():
    fb = af.mel_filterbank()
    assert fb.shape == (C.N_MELS, C.N_FFT // 2 + 1)
    assert (fb >= 0).all() and (fb.sum(axis=1) > 0).all()


def _tone(sec=2.0, f=500.0, sr=C.AUDIO_SR, jump_at=None, noise=1e-3, seed=0):
    t = np.arange(int(sec * sr)) / sr
    ph = 2 * np.pi * f * t
    if jump_at is not None:
        ph = ph + np.where(t >= jump_at, 2.2, 0.0)
    return 0.5 * np.sin(ph) + noise * np.random.default_rng(seed).normal(size=len(t))


def test_feature_shapes_and_ranges():
    x = _tone(3.0)
    f = af.extract_features(x)
    assert f.shape[:2] == (C.AUDIO_CHANNELS, C.N_MELS)
    assert f.shape[2] == 1 + len(x) // C.HOP_LENGTH
    assert np.isfinite(f).all()
    assert f[1:].min() >= -1.0 - 1e-6 and f[1:].max() <= 1.0 + 1e-6


def test_stationary_tone_is_more_coherent_than_noise():
    tone = af.extract_features(_tone(2.0, noise=1e-4))
    noise = af.extract_features(np.random.default_rng(1).normal(size=2 * C.AUDIO_SR))
    band = slice(8, 40)
    assert tone[1, band, 5:-5].mean() > noise[1, band, 5:-5].mean() + 0.15


def test_phase_break_is_localised_in_time():
    jump = 1.0
    f = af.extract_features(_tone(2.0, jump_at=jump, noise=1e-4))
    # tone energy sits in the Mel band containing 500 Hz
    fb = af.mel_filterbank()
    band = int(np.argmax(fb[:, int(round(500 / (C.AUDIO_SR / C.N_FFT)))]))
    coh = f[1, band, 3:-3]
    t_min = (np.argmin(coh) + 3) * C.HOP_LENGTH / C.AUDIO_SR
    assert abs(t_min - jump) < 0.06
    assert coh.min() < coh.mean() - 0.5


def test_stereo_and_resampling_and_errors():
    x = _tone(1.5, sr=44100)
    stereo = np.stack([x, x], axis=1)
    f = af.extract_features(stereo, sr=44100)
    assert f.shape[:2] == (C.AUDIO_CHANNELS, C.N_MELS)
    with pytest.raises(ValueError):
        af.extract_features(np.zeros(16000))
    with pytest.raises(ValueError):
        af.extract_features(np.zeros(10))


def test_windows_cover_clip_and_pad_short():
    f = np.random.default_rng(0).normal(size=(3, C.N_MELS, 700)).astype(np.float32)
    w = af.audio_windows(f)
    assert w.shape[1:] == (3, C.N_MELS, C.AUDIO_FRAMES)
    assert np.array_equal(w[-1], f[..., -C.AUDIO_FRAMES:])
    short = af.audio_windows(f[..., :120])
    assert short.shape == (1, 3, C.N_MELS, C.AUDIO_FRAMES)
    assert af.random_crop(f, rng=np.random.default_rng(0)).shape[-1] == C.AUDIO_FRAMES


def test_pulse_inputs_tolerates_nominal_5s_clip_at_25fps():
    """A 5.0 s clip at 25 fps resamples to 149 samples (< one 150-sample window); it must still be scored."""
    rng = np.random.default_rng(0)
    p = rppg.pulse_inputs(120 + rng.normal(size=(125, 3)), 25.0)
    assert len(p["wave"]) == 1
    with pytest.raises(ValueError, match="too short"):                 # a genuinely short clip is still refused
        rppg.pulse_inputs(120 + rng.normal(size=(100, 3)), 25.0)
