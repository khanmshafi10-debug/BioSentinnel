"""PyTorch model, training-loop and Scorer tests.

These need ``torch`` + ``torchvision`` and are skipped otherwise.  They use
randomly initialised weights (``pretrained=False``) so they run offline and
check shapes, wiring, gradients and that the training loop can actually learn.
"""
import shutil

import numpy as np
import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("torchvision")

from torch.utils.data import DataLoader, TensorDataset  # noqa: E402

from sentinel import config as C  # noqa: E402
from sentinel.models.audio import AudioNet  # noqa: E402
from sentinel.models.pulse import PulseNet  # noqa: E402
from sentinel.models.visual import TemporalNet, VisualNet, grad_cam  # noqa: E402
from sentinel.training.loop import balanced_sampler, fit, load_checkpoint  # noqa: E402

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


@pytest.fixture(scope="module")
def visual():
    torch.manual_seed(0)
    return VisualNet(pretrained=False).eval()


def test_temporal_net_shapes_and_gradients():
    net = TemporalNet()
    x = torch.randn(3, 16, C.FEAT_DIM + C.LM_DIM, requires_grad=True)
    clip, steps = net(x)
    assert clip.shape == (3,) and steps.shape == (3, 16)
    (clip.sum() + steps.sum()).backward()
    assert x.grad is not None and torch.isfinite(x.grad).all()


def test_temporal_net_accepts_any_length():
    net = TemporalNet().eval()
    for t in (8, 16, 32):
        clip, steps = net(torch.randn(2, t, C.FEAT_DIM + C.LM_DIM))
        assert steps.shape == (2, t)


def test_visual_net_forward(visual):
    x = torch.rand(2, 4, 3, 64, 64)
    clip, steps, frames = visual(visual.normalise(x.flatten(0, 1)).view_as(x), torch.zeros(2, 4, C.LM_DIM))
    assert clip.shape == (2,) and steps.shape == (2, 4) and frames.shape == (2, 4)
    assert torch.isfinite(clip).all()


def test_grad_cam(visual):
    x = visual.normalise(torch.rand(3, 3, 96, 96))
    cam = grad_cam(visual, x, out_size=96)
    assert cam.shape == (3, 96, 96)
    assert float(cam.min()) >= 0.0 and float(cam.max()) <= 1.0 + 1e-6
    assert visual.training is False                           # mode restored


def test_pulse_and_audio_nets():
    p = PulseNet()
    out = p(torch.randn(5, 2, C.PULSE_WIN), torch.rand(5, C.PSD_BINS), torch.rand(5, C.N_PULSE_STATS))
    assert out.shape == (5,)
    a = AudioNet()
    assert a(torch.randn(4, C.AUDIO_CHANNELS, C.N_MELS, C.AUDIO_FRAMES)).shape == (4,)


def test_balanced_sampler_balances():
    y = np.r_[np.zeros(100), np.ones(900)]
    idx = list(balanced_sampler(y, seed=0))
    assert abs(np.mean(y[idx]) - 0.5) < 0.06


def test_fit_learns_and_checkpoints(tmp_path):
    """Pulse CNN must separate a planted rhythm from noise, and the best checkpoint must reload."""
    rng = np.random.default_rng(0)
    n = 400
    y = np.r_[np.zeros(n // 2), np.ones(n // 2)].astype(np.float32)
    t = np.arange(C.PULSE_WIN) / C.PULSE_FS
    wave = rng.normal(size=(n, 2, C.PULSE_WIN)).astype(np.float32)
    wave[: n // 2] += 3 * np.sin(2 * np.pi * rng.uniform(1.0, 1.8, (n // 2, 1, 1)) * t)   # real = rhythm
    psd = np.full((n, C.PSD_BINS), 1.0 / C.PSD_BINS, np.float32)
    stats = rng.random((n, C.N_PULSE_STATS)).astype(np.float32)
    idx = rng.permutation(n)
    tr, va = idx[:300], idx[300:]
    mk = lambda ix: DataLoader(TensorDataset(*(torch.from_numpy(a[ix]) for a in (wave, psd, stats, y))),  # noqa: E731
                               batch_size=50, shuffle=True)
    import torch.nn.functional as F

    def step(model, batch, device):
        w, p, s, yy = (b.to(device) for b in batch)
        logit = model(w, p, s)
        return F.binary_cross_entropy_with_logits(logit, yy), logit.detach(), yy

    ck = tmp_path / "pulse.pt"
    best = fit(PulseNet(), mk(tr), mk(va), step, device="cpu", ckpt_path=ck, config={"t": 1},
               epochs=12, lr=3e-3, amp=False, log=lambda *_: None)
    assert best > 0.9
    net = PulseNet()
    meta = load_checkpoint(ck, net)
    assert meta["config"] == {"t": 1} and meta["val_auc"] == pytest.approx(best)


def test_fit_rejects_non_finite_loss(tmp_path):
    ds = TensorDataset(torch.randn(8, 2, C.PULSE_WIN), torch.rand(8, C.PSD_BINS),
                       torch.rand(8, C.N_PULSE_STATS), torch.tensor([0.0, 1.0] * 4))

    def step(model, batch, device):
        return torch.tensor(float("nan"), requires_grad=True), batch[3], batch[3]

    with pytest.raises(FloatingPointError):
        fit(PulseNet(), DataLoader(ds, batch_size=4), DataLoader(ds, batch_size=4), step, device="cpu",
            ckpt_path=tmp_path / "x.pt", config={}, epochs=1, amp=False, log=lambda *_: None)


# ------------------------------------------------------------------ Scorer + pipeline wiring
@pytest.fixture(scope="module")
def weights(tmp_path_factory):
    d = tmp_path_factory.mktemp("w")
    torch.manual_seed(0)
    for name, net in (("visual", VisualNet(pretrained=False)), ("pulse", PulseNet()), ("audio", AudioNet())):
        torch.save({"state_dict": net.state_dict(), "config": {}, "val_auc": 0.5, "epoch": 1}, d / f"{name}.pt")
    return d


def test_scorer_all_branches(weights):
    from sentinel.inference import Scorer
    from sentinel.signals.audio_features import extract_features
    from sentinel.signals.rppg import pulse_inputs
    from sentinel.synthetic import rgb_trace

    sc = Scorer(weights, "cpu")
    assert sc.has_visual and sc.has_pulse and sc.has_audio
    rng = np.random.default_rng(0)
    crops = rng.integers(0, 255, (C.N_SAMPLES, C.IMG_SIZE, C.IMG_SIZE, 3), dtype=np.uint8)
    lm = rng.random((C.N_SAMPLES, 5, 2)).astype(np.float32) * 100
    boxes = np.tile(np.array([0, 0, 100, 120], np.float32), (C.N_SAMPLES, 1))
    v = sc.visual_scores(crops, lm, boxes)
    assert v["step_logits"].shape == (C.N_SAMPLES,) and np.isfinite(v["logit"])
    hm = sc.heatmaps(crops, v["frame_logits"], k=2)
    assert len(hm) == 2 and hm[0]["cam"].shape == (C.IMG_SIZE, C.IMG_SIZE)
    p = sc.pulse_scores(pulse_inputs(rgb_trace(seconds=10, bpm=70), 30.0))
    assert np.isfinite(p["logit"]) and len(p["window_logits"]) >= 2
    wav = 0.3 * np.sin(2 * np.pi * 300 * np.arange(3 * C.AUDIO_SR) / C.AUDIO_SR)
    a = sc.audio_scores(extract_features(wav))
    assert np.isfinite(a["logit"])


def test_scorer_requires_weights(tmp_path):
    from sentinel.inference import Scorer, WeightsNotFound
    with pytest.raises(WeightsNotFound):
        Scorer(tmp_path, "cpu")


def test_visual_scores_need_even_frames(weights):
    from sentinel.inference import Scorer
    sc = Scorer(weights, "cpu")
    with pytest.raises(ValueError, match="even"):
        sc.visual_scores(np.zeros((3, C.IMG_SIZE, C.IMG_SIZE, 3), np.uint8), np.zeros((3, 5, 2)), np.ones((3, 4)))


@needs_ffmpeg
def test_full_pipeline_with_random_weights(weights, tmp_path):
    import json

    from sentinel.inference import Scorer
    from sentinel.pipeline import SentinelPipeline
    from sentinel.preprocess.video import FaceDetector
    from sentinel.synthetic import face_box, write_clip

    p = SentinelPipeline.__new__(SentinelPipeline)
    p.scorer, p.fusion = Scorer(weights, "cpu"), None
    p.detector = FaceDetector("fixed", box=face_box(320, 240))
    r = p.analyze(write_clip(tmp_path / "c.mp4", 8, 30, (320, 240), bpm=72, with_audio=True))
    json.dumps(r)
    assert all(r["branches"][b]["available"] for b in ("visual", "pulse", "audio"))
    assert len(r["heatmaps"]) == 3 and r["calibrated"] is False
