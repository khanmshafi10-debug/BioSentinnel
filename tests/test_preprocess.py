"""Video / audio pre-processing on real encoded files (needs ffmpeg)."""
import shutil

import numpy as np
import pytest

from sentinel import config as C
from sentinel.preprocess import audio as paudio
from sentinel.preprocess import video as pv
from sentinel.signals import rppg
from sentinel.synthetic import face_box, write_clip

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
SIZE = (320, 240)


@pytest.fixture(scope="module")
def clips(tmp_path_factory):
    d = tmp_path_factory.mktemp("clips")
    return {
        "real": write_clip(d / "real.mp4", 10, 30, SIZE, bpm=72, with_audio=True, seed=1),
        "fake": write_clip(d / "fake.mp4", 10, 30, SIZE, bpm=None, seed=2),
        "webm": None,
    }


def _detector():
    return pv.FaceDetector("fixed", box=face_box(*SIZE))


def test_probe(clips):
    fps, n, w, h = pv.probe(clips["real"])
    assert (fps, n, w, h) == (30.0, 300, 320, 240)


def test_process_video_outputs(clips):
    vd = pv.process_video(clips["real"], _detector())
    assert vd.crops.shape == (C.N_SAMPLES, C.IMG_SIZE, C.IMG_SIZE, 3) and vd.crops.dtype == np.uint8
    assert vd.rgb.shape == (300, 3) and vd.coverage == 1.0
    assert vd.sample_idx[0] == 0 and vd.sample_idx[-1] == 299
    assert vd.landmarks.shape == (C.N_SAMPLES, 5, 2) and vd.boxes.shape == (C.N_SAMPLES, 4)
    assert abs(vd.duration - 10.0) < 0.1
    mid = vd.crops[len(vd.crops) // 2]
    assert mid.mean() > 60                                  # crop contains the skin-coloured face


def test_pulse_survives_h264_and_separates_real_from_fake(clips):
    real = pv.process_video(clips["real"], _detector())
    fake = pv.process_video(clips["fake"], _detector())
    sr = rppg.pulse_stats(rppg.pos(real.rgb, real.fps), real.fps)
    sf = rppg.pulse_stats(rppg.pos(fake.rgb, fake.fps), fake.fps)
    assert abs(sr["bpm"] - 72) < 3.5
    assert sr["snr_db"] > sf["snr_db"] + 6


def test_landmark_motion_shape(clips):
    vd = pv.process_video(clips["real"], _detector())
    m = pv.landmark_motion(vd.landmarks, vd.boxes)
    assert m.shape == (C.N_SAMPLES, C.LM_DIM) and np.all(m[0] == 0)


def test_audio_track_extraction(clips):
    x = paudio.audio_from_video(clips["real"])
    assert x is not None and abs(len(x) / C.AUDIO_SR - 10.0) < 0.2
    assert paudio.audio_from_video(clips["fake"]) is None      # no audio stream


def test_missing_and_corrupt_files(tmp_path):
    with pytest.raises(pv.VideoError):
        pv.probe(tmp_path / "nope.mp4")
    bad = tmp_path / "bad.mp4"
    bad.write_bytes(b"not a video")
    with pytest.raises(pv.VideoError):
        pv.probe(bad)


def test_no_face_raises(tmp_path):
    # a flat grey clip: a detector that never fires must raise NoFaceError, not return garbage
    class Never(pv.FaceDetector):
        def __init__(self):
            self.backend = "never"

        def detect(self, frame_bgr):
            return None

    p = write_clip(tmp_path / "x.mp4", 6, 30, SIZE, bpm=None)
    with pytest.raises(pv.NoFaceError):
        pv.process_video(p, Never())


def test_skin_rois_inside_frame():
    lm = pv.landmarks_from_box(np.array([-20.0, -20.0, 60.0, 80.0]))   # partly off-screen
    for x1, y1, x2, y2 in pv.skin_rois(lm, (100, 100)):
        assert 0 <= x1 < x2 <= 100 and 0 <= y1 < y2 <= 100


def test_auto_detector_never_guesses():
    try:
        import facenet_pytorch  # noqa: F401
        pytest.skip("facenet-pytorch installed")
    except ImportError:
        pass
    import cv2
    from pathlib import Path
    if (Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml").exists():
        pytest.skip("Haar cascade available")
    with pytest.raises(RuntimeError, match="No face detector"):
        pv.FaceDetector("auto")
