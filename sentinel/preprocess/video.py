"""Video pre-processing: frame reading, face tracking, face crops, skin-colour traces.

One streaming pass over the clip produces everything the three branches need:

* a per-frame mean skin RGB trace (rPPG branch),
* ``N_SAMPLES`` evenly spaced 224x224 face crops with landmarks (visual branch).

Face detection runs on sampled frames and every ``DETECT_EVERY``-th frame; in
between, the last detection is held.  This keeps a 10 s clip well inside the
3 s budget on a GPU while still following a talking head.
"""
from __future__ import annotations

import warnings
from dataclasses import dataclass
from pathlib import Path

try:
    import cv2
except ImportError:
    cv2 = None
import numpy as np

from .. import config as C


class NoFaceError(RuntimeError):
    """Raised when too few frames contain a usable face."""


class VideoError(RuntimeError):
    """Raised when a file cannot be decoded."""


# --------------------------------------------------------------------------
# Face detection
# --------------------------------------------------------------------------
def landmarks_from_box(box: np.ndarray) -> np.ndarray:
    """Approximate 5-point landmarks (eyes, nose, mouth corners) from a face box."""
    x1, y1, x2, y2 = box
    w, h = x2 - x1, y2 - y1
    frac = np.array([[0.30, 0.38], [0.70, 0.38], [0.50, 0.58], [0.35, 0.78], [0.65, 0.78]])
    return np.stack([x1 + frac[:, 0] * w, y1 + frac[:, 1] * h], axis=1)


class FaceDetector:
    """Largest-face detector with interchangeable back-ends.

    ``mtcnn``  facenet-pytorch MTCNN (boxes + 5 landmarks) - recommended.
    ``haar``   OpenCV Haar cascade, if the cascade file ships with your OpenCV.
    ``fixed``  always returns ``box`` (used by tests and synthetic data).
    ``auto``   mtcnn -> haar, else raises (never silently guesses a face).
    """

    def __init__(self, backend: str = "auto", device: str | None = None,
                 box: tuple[float, float, float, float] | None = None, max_side: int = 640):
        self.max_side = max_side
        self._box = None if box is None else np.asarray(box, dtype=np.float64)
        self._mtcnn = None
        self._haar = None
        if backend == "auto":
            backend = self._pick_auto()
        self.backend = backend
        if backend == "mtcnn":
            from facenet_pytorch import MTCNN
            self._mtcnn = MTCNN(keep_all=True, device=device or "cpu", post_process=False)
        elif backend == "haar":
            path = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
            self._haar = cv2.CascadeClassifier(str(path))
        elif backend == "fixed":
            if self._box is None:
                raise ValueError("backend='fixed' requires box=(x1, y1, x2, y2)")
        else:
            raise ValueError(f"unknown face-detector backend {backend!r}")

    @staticmethod
    def _pick_auto() -> str:
        try:
            import facenet_pytorch  # noqa: F401
            return "mtcnn"
        except ImportError:
            pass
        cascade = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
        if cascade.exists():
            warnings.warn("facenet-pytorch not installed; falling back to the Haar cascade "
                          "(less accurate, no real landmarks).")
            return "haar"
        raise RuntimeError("No face detector available. Install facenet-pytorch "
                           "(pip install facenet-pytorch).")

    def detect(self, frame_bgr: np.ndarray):
        """Return ``(box (4,), landmarks (5, 2))`` in pixel coordinates, or ``None``."""
        if self.backend == "fixed":
            return self._box.copy(), landmarks_from_box(self._box)
        h, w = frame_bgr.shape[:2]
        scale = min(1.0, self.max_side / max(h, w))
        small = cv2.resize(frame_bgr, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) \
            if scale < 1.0 else frame_bgr
        if self.backend == "mtcnn":
            rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
            boxes, _, points = self._mtcnn.detect(rgb, landmarks=True)
            if boxes is None or len(boxes) == 0:
                return None
            areas = (boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1])
            k = int(np.argmax(areas))
            return boxes[k].astype(np.float64) / scale, points[k].astype(np.float64) / scale
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        found = self._haar.detectMultiScale(gray, 1.1, 5, minSize=(48, 48))
        if len(found) == 0:
            return None
        x, y, bw, bh = max(found, key=lambda r: r[2] * r[3])
        box = np.array([x, y, x + bw, y + bh], dtype=np.float64) / scale
        return box, landmarks_from_box(box)


# --------------------------------------------------------------------------
# Geometry helpers
# --------------------------------------------------------------------------
def skin_rois(landmarks: np.ndarray, frame_shape: tuple[int, int]) -> list[tuple[int, int, int, int]]:
    """Forehead and both cheeks as pixel rectangles ``(x1, y1, x2, y2)``."""
    h, w = frame_shape[:2]
    le, re = landmarks[0], landmarks[1]
    d = float(np.hypot(*(re - le)))
    ec = (le + re) / 2.0
    rects = [
        (ec[0] - 0.45 * d, ec[1] - 1.00 * d, ec[0] + 0.45 * d, ec[1] - 0.55 * d),      # forehead
        (le[0] - 0.15 * d, ec[1] + 0.50 * d, le[0] + 0.30 * d, ec[1] + 1.00 * d),      # cheek A
        (re[0] - 0.30 * d, ec[1] + 0.50 * d, re[0] + 0.15 * d, ec[1] + 1.00 * d),      # cheek B
    ]
    out = []
    for x1, y1, x2, y2 in rects:
        x1, x2 = int(max(0, round(x1))), int(min(w, round(x2)))
        y1, y2 = int(max(0, round(y1))), int(min(h, round(y2)))
        if x2 - x1 >= 2 and y2 - y1 >= 2:
            out.append((x1, y1, x2, y2))
    return out


def mean_skin_rgb(frame_bgr: np.ndarray, rois: list[tuple[int, int, int, int]]) -> np.ndarray | None:
    """Mean R, G, B over skin-coloured pixels of the ROIs (YCrCb skin gate).

    If almost no pixel passes the gate (unusual lighting, heavy make-up) all ROI
    pixels are used instead so the trace never silently disappears.
    """
    total = np.zeros(3)
    count = 0
    fallback = np.zeros(3)
    fallback_n = 0
    for x1, y1, x2, y2 in rois:
        patch = frame_bgr[y1:y2, x1:x2]
        ycc = cv2.cvtColor(patch, cv2.COLOR_BGR2YCrCb)
        cr, cb = ycc[..., 1], ycc[..., 2]
        mask = (cr >= 133) & (cr <= 173) & (cb >= 77) & (cb <= 127)
        flat = patch.reshape(-1, 3).astype(np.float64)
        fallback += flat.sum(axis=0)
        fallback_n += len(flat)
        if mask.any():
            total += flat[mask.ravel()].sum(axis=0)
            count += int(mask.sum())
    if fallback_n == 0:
        return None
    use, n = (total, count) if count >= 0.2 * fallback_n else (fallback, fallback_n)
    bgr = use / n
    return bgr[::-1].copy()                                  # -> R, G, B


def crop_face(frame_bgr: np.ndarray, box: np.ndarray, size: int = C.IMG_SIZE,
              margin: float = C.CROP_MARGIN) -> np.ndarray:
    """Square crop around ``box`` enlarged by ``margin``; returns RGB uint8 ``(size, size, 3)``."""
    cx, cy = (box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0
    side = max(box[2] - box[0], box[3] - box[1]) * margin
    s = size / side
    m = np.array([[s, 0, -(cx - side / 2) * s], [0, s, -(cy - side / 2) * s]], dtype=np.float64)
    out = cv2.warpAffine(frame_bgr, m, (size, size), flags=cv2.INTER_LINEAR,
                         borderMode=cv2.BORDER_REPLICATE)
    return cv2.cvtColor(out, cv2.COLOR_BGR2RGB)


def landmark_motion(landmarks: np.ndarray, boxes: np.ndarray) -> np.ndarray:
    """Frame-to-frame landmark displacement, scale-normalised, shape ``(S, LM_DIM)``.

    Real faces move smoothly; some face-swap pipelines jitter or drift the
    landmarks relative to the head.  The first row is zero.
    """
    scale = np.maximum(boxes[:, 2] - boxes[:, 0], 1.0)[:, None, None]
    lm = landmarks / scale
    motion = np.zeros((len(lm), C.LM_DIM), dtype=np.float32)
    motion[1:] = (lm[1:] - lm[:-1]).reshape(len(lm) - 1, -1)
    return motion


# --------------------------------------------------------------------------
# Main entry point
# --------------------------------------------------------------------------
@dataclass
class VideoData:
    fps: float
    n_frames: int
    duration: float
    rgb: np.ndarray            # (T, 3) mean skin RGB, NaN where no face was available
    coverage: float            # fraction of frames with a usable face
    sample_idx: np.ndarray     # (S,) frame indices of the crops
    crops: np.ndarray          # (S, IMG_SIZE, IMG_SIZE, 3) uint8 RGB
    boxes: np.ndarray          # (S, 4)
    landmarks: np.ndarray      # (S, 5, 2)
    detected: np.ndarray       # (S,) True if the detector fired on exactly that frame


def probe(path: str | Path) -> tuple[float, int, int, int]:
    """Return ``(fps, n_frames, width, height)``; counts frames if metadata is missing (WebM)."""
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise VideoError(f"cannot open video: {path}")
    fps = cap.get(cv2.CAP_PROP_FPS)
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    if n <= 0 or n > 10_000_000:
        n = 0
        while cap.grab():
            n += 1
    cap.release()
    if not fps or not np.isfinite(fps) or fps < 1 or fps > 240:
        fps = 30.0
    if n < 2:
        raise VideoError("video has fewer than 2 frames")
    return float(fps), n, w, h


def process_video(path: str | Path, detector: FaceDetector, n_samples: int = C.N_SAMPLES,
                  detect_every: int = C.DETECT_EVERY, min_coverage: float = 0.5) -> VideoData:
    fps, n_frames, _, _ = probe(path)
    sample_idx = np.linspace(0, n_frames - 1, n_samples).round().astype(int)
    slot: dict[int, list[int]] = {}
    for k, i in enumerate(sample_idx):
        slot.setdefault(int(i), []).append(k)

    cap = cv2.VideoCapture(str(path))
    rgb = np.full((n_frames, 3), np.nan)
    crops = np.zeros((n_samples, C.IMG_SIZE, C.IMG_SIZE, 3), np.uint8)
    boxes = np.zeros((n_samples, 4))
    lms = np.zeros((n_samples, 5, 2))
    detected = np.zeros(n_samples, bool)
    got = np.zeros(n_samples, bool)
    last = None
    n_read = 0
    for i in range(n_frames):
        ok, frame = cap.read()
        if not ok:
            break
        n_read = i + 1
        is_sample = i in slot
        if is_sample or i % detect_every == 0 or last is None:
            det = detector.detect(frame)
            if det is not None:
                last = det
        else:
            det = None
        if last is not None:
            rois = skin_rois(last[1], frame.shape)
            if rois:
                v = mean_skin_rgb(frame, rois)
                if v is not None:
                    rgb[i] = v
        if is_sample and last is not None:
            for k in slot[i]:
                boxes[k], lms[k] = last
                crops[k] = crop_face(frame, last[0])
                detected[k] = det is not None
                got[k] = True
    cap.release()

    rgb = rgb[:n_read]
    coverage = float(np.isfinite(rgb).all(axis=1).mean()) if n_read else 0.0
    if coverage < min_coverage or not got.any():
        raise NoFaceError(f"a face was found in only {coverage:.0%} of frames "
                          f"(need >= {min_coverage:.0%})")
    # sampled frames decoded before the first detection reuse the nearest valid crop
    if not got.all():
        valid = np.flatnonzero(got)
        for k in np.flatnonzero(~got):
            j = valid[np.argmin(np.abs(valid - k))]
            crops[k], boxes[k], lms[k] = crops[j], boxes[j], lms[j]
    return VideoData(fps=fps, n_frames=n_read, duration=n_read / fps, rgb=rgb, coverage=coverage,
                     sample_idx=sample_idx, crops=crops, boxes=boxes, landmarks=lms,
                     detected=detected)
