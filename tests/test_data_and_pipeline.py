"""Dataset adapters, cache round-trip, report helpers and pipeline orchestration.

The pipeline test injects a fake scorer so it runs without PyTorch; it verifies
validation, tracking, pulse extraction, fusion, segment merging and JSON output,
not model quality.
"""
import json
import shutil

import numpy as np
import pytest

from sentinel import config as C
from sentinel.data import cache
from sentinel.data import datasets as ds
from sentinel.fusion import LateFusion
from sentinel.pipeline import InputError, SentinelPipeline, validate_input
from sentinel.preprocess import video as pv
from sentinel.report import flagged_segments, overlay_heatmap, png_b64, sample_intervals
from sentinel.synthetic import face_box, write_clip

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


# ----------------------------------------------------------------------- adapters
def _touch(p):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"x")


def test_ffpp_identity_disjoint_splits(tmp_path):
    root, sp = tmp_path / "ff", tmp_path / "splits"
    sp.mkdir()
    pairs = {"train": [["000", "001"]], "val": [["002", "003"]], "test": [["004", "005"]]}
    for k, v in pairs.items():
        (sp / f"{k}.json").write_text(json.dumps(v))
    for i in range(6):
        _touch(root / "original_sequences/youtube/c23/videos" / f"00{i}.mp4")
    for m in ds.FFPP_METHODS:
        for a, b in [("000", "001"), ("002", "003"), ("004", "005")]:
            for n in (f"{a}_{b}", f"{b}_{a}"):
                _touch(root / f"manipulated_sequences/{m}/c23/videos/{n}.mp4")
    items = ds.ffpp_items(root, sp)
    assert len(items) == 6 + 3 * 2 * 4
    for split, ids in {"train": {"000", "001"}, "val": {"002", "003"}, "test": {"004", "005"}}.items():
        for it in (i for i in items if i.split == split):
            stem = it.path.stem
            assert set(stem.split("_")) <= ids                    # no identity leaks across splits
    assert sum(i.label for i in items) == 24 and sum(1 - i.label for i in items) == 6


def test_ffpp_missing_root(tmp_path):
    sp = tmp_path / "s"
    sp.mkdir()
    for k in ("train", "val", "test"):
        (sp / f"{k}.json").write_text("[]")
    with pytest.raises(FileNotFoundError):
        ds.ffpp_items(tmp_path, sp)


def test_celebdf_labels_come_from_folders(tmp_path):
    _touch(tmp_path / "Celeb-real/id0_0000.mp4")
    _touch(tmp_path / "YouTube-real/00001.mp4")
    _touch(tmp_path / "Celeb-synthesis/id0_id1_0000.mp4")
    (tmp_path / "List_of_testing_videos.txt").write_text(
        "label path\n1 Celeb-real/id0_0000.mp4\n1 YouTube-real/00001.mp4\n"
        "0 Celeb-synthesis/id0_id1_0000.mp4\n1 Celeb-real/missing.mp4\n\n")
    items = ds.celebdf_items(tmp_path)
    assert {i.path.parent.name: i.label for i in items} == {
        "Celeb-real": 0, "YouTube-real": 0, "Celeb-synthesis": 1}
    assert len({i.id for i in items}) == 3


def test_dfdc_groups_stay_together(tmp_path):
    meta = {}
    for g in range(60):
        meta[f"real{g}.mp4"] = {"label": "REAL", "split": "train"}
        _touch(tmp_path / "part0" / f"real{g}.mp4")
        for k in range(3):
            meta[f"fake{g}_{k}.mp4"] = {"label": "FAKE", "split": "train", "original": f"real{g}.mp4"}
            _touch(tmp_path / "part0" / f"fake{g}_{k}.mp4")
    (tmp_path / "part0/metadata.json").write_text(json.dumps(meta))
    items = ds.dfdc_items(tmp_path, max_videos=10_000)
    split_of = {i.path.name: i.split for i in items}
    for g in range(60):
        assert len({split_of[f"real{g}.mp4"], *(split_of[f"fake{g}_{k}.mp4"] for k in range(3))}) == 1
    assert {"train", "val", "test"} <= set(split_of.values())


def test_asvspoof_protocol(tmp_path):
    pdir = tmp_path / "ASVspoof2019_LA_cm_protocols"
    pdir.mkdir()
    (pdir / "ASVspoof2019.LA.cm.train.trn.txt").write_text(
        "LA_0079 LA_T_1 - - bonafide\nLA_0080 LA_T_2 - A01 spoof\nLA_0081 LA_T_3 - A01 spoof\n")
    for n in ("LA_T_1", "LA_T_2"):
        _touch(tmp_path / "ASVspoof2019_LA_train/flac" / f"{n}.flac")
    items = ds.asvspoof_items(tmp_path)
    assert sorted((i.id, i.label) for i in items) == [("asv_LA_T_1", 0), ("asv_LA_T_2", 1)]


# ----------------------------------------------------------------------- cache
@needs_ffmpeg
def test_cache_roundtrip(tmp_path):
    clip = write_clip(tmp_path / "c.mp4", 6, 30, (320, 240), bpm=70)
    vd = pv.process_video(clip, pv.FaceDetector("fixed", box=face_box(320, 240)))
    d = tmp_path / "cache" / "x"
    cache.save_sample(d, vd, None, {"id": "x", "label": 1})
    crops = cache.load_crops(d)
    assert crops.shape == vd.crops.shape
    assert np.abs(crops.astype(int) - cache.jpeg_roundtrip(vd.crops).astype(int)).max() <= 2
    assert np.allclose(np.load(d / "rgb.npy"), vd.rgb, equal_nan=True, atol=1e-3)
    meta = cache.load_meta(d)
    assert meta["has_audio"] is False and meta["label"] == 1
    cache.write_index(tmp_path / "cache" / "index.csv",
                      [{"id": "x", "dataset": "t", "split": "train", "label": 1, "method": "m", "dir": "x"}])
    rows = cache.read_index(tmp_path / "cache" / "index.csv", "train")
    assert rows[0]["label"] == 1 and rows[0]["dir"] == str(tmp_path / "cache" / "x")
    assert cache.read_index(tmp_path / "cache" / "index.csv", "test") == []


# ----------------------------------------------------------------------- report
def test_flagged_segments_merge():
    a = np.array([0, 1, 2, 3, 4.0])
    segs = flagged_segments(a, a + 1, np.array([1, 1, -1, 1, 1.0]), 0.0)
    assert [(s, e) for s, e, _ in segs] == [(0.0, 2.0), (3.0, 5.0)]
    assert flagged_segments(a, a + 1, -np.ones(5)) == []
    s, e = sample_intervals(np.array([0, 100, 200]), 30.0, 10.0)
    assert s[0] == 0 and e[-1] == 10.0 and np.allclose(s[1:], e[:-1])


def test_overlay_and_png():
    img = np.full((224, 224, 3), 128, np.uint8)
    cam = np.zeros((7, 7))
    cam[3, 3] = 1.0
    out = overlay_heatmap(img, cam)
    assert out.shape == img.shape and out.dtype == np.uint8
    assert np.array_equal(out[0, 0], img[0, 0])                    # cold area untouched
    assert not np.array_equal(out[112, 112], img[112, 112])        # hot area tinted
    assert len(png_b64(out)) > 100


# ----------------------------------------------------------------------- pipeline
class FakeScorer:
    """Deterministic stand-in for sentinel.inference.Scorer."""
    device, has_visual, has_pulse, has_audio = "cpu", True, True, True
    meta = {"visual": {"val_auc": 0.9}}

    def visual_scores(self, crops, landmarks, boxes, from_cache=False):
        step = np.where(np.arange(len(crops)) % 8 < 3, 2.0, -2.0)
        return {"logit": 1.5, "step_logits": step, "frame_logits": step, "baseline_logit": 0.5}

    def heatmaps(self, crops, frame_logits, k=3):
        return [{"index": int(i), "cam": np.random.default_rng(0).random((7, 7)),
                 "frame_logit": float(frame_logits[i])} for i in np.argsort(-frame_logits)[:k]]

    def pulse_scores(self, pulse):
        return {"logit": -0.5, "window_logits": np.full(len(pulse["wave"]), -0.5)}

    def audio_scores(self, feat):
        return {"logit": 0.7, "window_logits": np.array([1.0, -1.0])}


@pytest.fixture
def pipeline():
    p = SentinelPipeline.__new__(SentinelPipeline)
    p.scorer = FakeScorer()
    p.detector = pv.FaceDetector("fixed", box=face_box(320, 240))
    f = LateFusion().fit(np.random.default_rng(0).normal(size=(200, 3)), np.arange(200) % 2)
    f.thresholds = {"111": 0.6}
    p.fusion = f
    return p


@needs_ffmpeg
def test_pipeline_report(pipeline, tmp_path):
    clip = write_clip(tmp_path / "a.mp4", 10, 30, (320, 240), bpm=72, with_audio=True)
    r = pipeline.analyze(clip)
    json.dumps(r)                                                  # fully serialisable
    assert r["verdict"] in ("real", "fake", "uncertain", "uncalibrated") and 0 <= r["p_fake"] <= 1
    assert r["threshold"] == 0.6 and r["calibrated"] is True and r["verdict"] != "uncalibrated"
    assert r["provenance"]["status"] == "none" and r["verdict_source"] in ("models", "quality")   # no AI label
    lo, hi = r["uncertain_band"]
    assert r["quality"]["checked"] and r["quality"]["low_quality"]          # 320x240 test clip
    if r["verdict_source"] != "quality":
        assert (r["verdict"] == "uncertain") == (lo < r["p_fake"] < hi)
    assert all(r["branches"][b]["available"] for b in ("visual", "pulse", "audio"))
    assert abs(r["pulse"]["bpm"] - 72) < 4
    assert len(r["heatmaps"]) == 3 and r["video"]["face_coverage"] == 1.0
    srcs = {s["source"] for s in r["segments"]}
    assert "visual" in srcs and "audio" in srcs and "pulse" not in srcs
    assert all(0 <= s["start"] < s["end"] <= 10.5 for s in r["segments"])
    assert [s["start"] for s in r["segments"]] == sorted(s["start"] for s in r["segments"])
    assert r["timing_sec"]["total"] > 0


@needs_ffmpeg
def test_pipeline_without_audio_uses_matching_threshold(pipeline, tmp_path):
    pipeline.fusion.thresholds = {"110": 0.42, "111": 0.6}
    clip = write_clip(tmp_path / "n.mp4", 6, 30, (320, 240), bpm=72)
    r = pipeline.analyze(clip)
    assert not r["branches"]["audio"]["available"] and r["threshold"] == 0.42
    assert any("audio" in w.lower() for w in r["warnings"])


@needs_ffmpeg
def test_pipeline_without_fusion_flags_uncalibrated(pipeline, tmp_path):
    pipeline.fusion = None
    r = pipeline.analyze(write_clip(tmp_path / "u.mp4", 6, 30, (320, 240)))
    assert r["calibrated"] is False and any("calibration" in w for w in r["warnings"])


@needs_ffmpeg
def test_input_validation(tmp_path):
    with pytest.raises(InputError, match="unsupported"):
        validate_input(_make(tmp_path / "a.avi"))
    short = write_clip(tmp_path / "short.mp4", 2, 30, (320, 240))
    with pytest.raises(InputError, match="at least"):
        validate_input(short)
    with pytest.raises(InputError):
        validate_input(_make(tmp_path / "bad.mp4"))                # not a real video
    ok = write_clip(tmp_path / "ok.mp4", 6, 30, (320, 240))
    fps, dur = validate_input(ok)
    assert fps == 30 and abs(dur - 6) < 0.1


def _make(p):
    p.write_bytes(b"garbage")
    return p


def test_config_consistency():
    # Clips from 3 s are accepted: the voice window (3 s) always fits; the 5 s heartbeat window sits out on
    # shorter clips and fusion uses its calibrated face+voice threshold instead.
    assert C.AUDIO_FRAMES * C.HOP_LENGTH / C.AUDIO_SR <= C.MIN_SECONDS + 1e-6
    assert C.MIN_SECONDS <= C.PULSE_WIN / C.PULSE_FS
    assert C.N_SAMPLES % 2 == 0
    assert C.LM_DIM == 10 and C.FEAT_DIM == 1792


def test_decide_precedence():
    from sentinel.pipeline import decide
    assert decide("ai", 0.05, 0.6, True) == ("fake", "provenance")          # embedded AI label wins
    assert decide("ai", 0.05, 0.6, False) == ("fake", "provenance")
    assert decide("none", 0.9, 0.6, False) == ("uncalibrated", "models")
    assert decide("none", 0.65, 0.6, True) == ("uncertain", "models")      # within the margin
    assert decide("none", 0.55, 0.6, True) == ("uncertain", "models")
    assert decide("none", 0.85, 0.6, True) == ("fake", "models")
    assert decide("none", 0.30, 0.6, True) == ("real", "models")
    assert decide("camera", 0.85, 0.6, True) == ("fake", "models")         # an unverified camera claim proves nothing


def test_dfdc_veto_only_blocks_real_verdicts():
    from sentinel.pipeline import decide
    assert decide("none", 0.30, 0.6, True, dfdc_p=0.95) == ("uncertain", "dfdc_veto")   # confident face-swap signal
    assert decide("none", 0.30, 0.6, True, dfdc_p=0.50) == ("real", "models")           # below the veto level
    assert decide("none", 0.30, 0.6, True, dfdc_p=None) == ("real", "models")           # branch not installed
    assert decide("none", 0.95, 0.6, True, dfdc_p=0.0) == ("fake", "models")            # can never clear a fake
    assert decide("ai", 0.10, 0.6, True, dfdc_p=0.0) == ("fake", "provenance")


def test_dfdc_preprocessing_and_strategy():
    from sentinel.models import dfdc
    crops = np.random.default_rng(0).integers(0, 255, (4, 224, 224, 3), dtype=np.uint8)
    x = dfdc.prepare(crops)
    assert x.shape == (4, 3, dfdc.INPUT_SIZE, dfdc.INPUT_SIZE) and np.isfinite(x).all()
    corner = x[0, :, 0, 0] * dfdc._STD + dfdc._MEAN               # black border like the authors' put_to_center
    assert np.allclose(corner, 0.0, atol=1e-6)
    assert dfdc.confident_strategy(np.r_[np.full(20, 0.95), np.full(12, 0.1)]) == pytest.approx(0.95)
    assert dfdc.confident_strategy(np.full(32, 0.05)) == pytest.approx(0.05)
    assert dfdc.confident_strategy(np.full(32, 0.5)) == pytest.approx(0.5)


@needs_ffmpeg
def test_video_without_face_still_gets_a_provenance_report(pipeline, tmp_path):
    class NoFace:
        backend = "stub"

        def detect(self, frame):
            return None
    pipeline.detector = NoFace()
    r = pipeline.analyze(write_clip(tmp_path / "noface.mp4", 6, 25, (320, 240), bpm=None, with_audio=False))
    json.dumps(r)
    assert r["verdict"] == "no_face" and r["provenance"]["status"] == "none"
    assert not any(b["available"] for b in r["branches"].values())
    assert "does not mean the video is real" in " ".join(r["warnings"])



def test_low_quality_never_certifies_real():
    from sentinel.pipeline import decide, decide_without_face
    assert decide("none", 0.30, 0.6, True, low_quality=True) == ("uncertain", "quality")
    assert decide("none", 0.30, 0.6, True, low_quality=False) == ("real", "models")
    assert decide("none", 0.95, 0.6, True, low_quality=True) == ("fake", "models")          # never creates "real"
    assert decide("ai", 0.10, 0.6, True, low_quality=True) == ("fake", "provenance")
    assert decide_without_face("none", 0.05, low_quality=True) == ("uncertain", "quality")
    assert decide_without_face("none", 0.05, low_quality=False) == ("real", "external")
    assert decide_without_face("none", 0.95, low_quality=True) == ("fake", "external")


@needs_ffmpeg
def test_media_quality_flags_small_and_compressed_video(tmp_path):
    import subprocess
    from sentinel.quality import media_quality
    small = write_clip(tmp_path / "small.mp4", 6, 25, (320, 240), bpm=None, with_audio=False)
    q = media_quality(small)
    assert q["checked"] and q["low_quality"] and any("resolution" in s for s in q["reasons"])
    big = tmp_path / "big.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=duration=4:size=1280x720:rate=25",
                    "-c:v", "libx264", "-b:v", "6M", "-pix_fmt", "yuv420p", str(big)], check=True)
    q = media_quality(big)
    assert q["checked"] and not q["low_quality"], q


def test_image_without_external_detector_gets_label_check_only(pipeline, tmp_path):
    import cv2
    img = tmp_path / "photo.png"
    cv2.imwrite(str(img), np.random.default_rng(0).integers(0, 255, (300, 400, 3), dtype=np.uint8))
    r = pipeline.analyze_image(img)
    json.dumps(r)
    assert r["media"] == "image" and r["verdict"] == "no_verdict" and r["external"] == {"enabled": False}
    assert r["quality"]["low_quality"] is True and r["image"] == {"width": 400, "height": 300}
    with pytest.raises(Exception, match="unsupported image format"):
        pipeline.analyze_image(tmp_path / "x.gif")


def _tone_wav(path, seconds, sr=16000):
    from scipy.io import wavfile
    t = np.arange(int(seconds * sr)) / sr
    x = 0.3 * np.sin(2 * np.pi * 220 * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 3 * t))
    wavfile.write(path, sr, (x * 32767).astype(np.int16))
    return path


def test_decide_audio_rules():
    from sentinel.pipeline import decide_audio
    assert decide_audio("ai", 0.0, 0.34, True, False) == ("fake", "provenance")
    assert decide_audio("none", 0.9, 0.34, False, False) == ("uncalibrated", "models")
    assert decide_audio("none", 0.40, 0.34, True, False) == ("uncertain", "models")       # inside the margin
    assert decide_audio("none", 0.90, 0.34, True, False) == ("fake", "models")
    assert decide_audio("none", 0.05, 0.34, True, False) == ("real", "models")
    assert decide_audio("none", 0.05, 0.34, True, True) == ("uncertain", "quality")      # degraded audio
    assert decide_audio("none", 0.90, 0.34, True, True) == ("fake", "models")
    # log-odds band: with a strict threshold of 0.998 a probability band would make "fake" unreachable
    assert decide_audio("none", 0.99999, 0.998, True, False, logit_margin=1.0) == ("fake", "models")
    assert decide_audio("none", 0.997, 0.998, True, False, logit_margin=1.0) == ("uncertain", "models")
    assert decide_audio("none", 0.90, 0.998, True, False, logit_margin=1.0) == ("real", "models")


@needs_ffmpeg
def test_voice_file_report(pipeline, tmp_path):
    pipeline.audio_cal = {"threshold": 0.5, "uncertain_margin": 0.1, "chosen_on": "test"}
    r = pipeline.analyze_audio(_tone_wav(tmp_path / "voice.wav", 6))
    json.dumps(r)
    assert r["media"] == "audio" and r["calibrated"] and r["threshold"] == 0.5
    assert r["p_fake"] == pytest.approx(1 / (1 + np.exp(-0.7)))                         # FakeScorer logit 0.7
    assert r["verdict"] == "fake" and r["verdict_source"] == "models"
    assert r["audio"]["windows"] and r["quality"]["checked"] and not r["quality"]["low_quality"]
    assert any("ASVspoof 2019" in w for w in r["warnings"])
    with pytest.raises(Exception, match="at least"):
        pipeline.analyze_audio(_tone_wav(tmp_path / "short.wav", 0.5))
    with pytest.raises(Exception, match="unsupported audio format"):
        pipeline.analyze_audio(tmp_path / "x.aiff")


@needs_ffmpeg
def test_audio_quality_limits(tmp_path):
    from sentinel.quality import audio_quality
    q = audio_quality(_tone_wav(tmp_path / "too_low.wav", 3, sr=6000))
    assert q["checked"] and q["low_quality"] and "6000" in q["reasons"][0]
    q = audio_quality(_tone_wav(tmp_path / "phone.wav", 3, sr=8000))          # telephone audio was measured: ok
    assert q["checked"] and not q["low_quality"]
    q = audio_quality(_tone_wav(tmp_path / "studio.wav", 3, sr=16000))
    assert q["checked"] and not q["low_quality"] and q["lossless"]
