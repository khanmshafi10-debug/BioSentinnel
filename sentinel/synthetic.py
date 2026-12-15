"""Synthetic talking-head clips with (or without) a planted pulse.

Used by the unit tests and by ``scripts/make_demo_clip.py`` to exercise the full
pre-processing + rPPG path without any dataset.  A "real" clip modulates the
skin colour at a heart rate along a physiologically plausible RGB direction; a
"fake" clip has the same appearance but no pulse.  This is a *plumbing and
algorithm* check - it says nothing about accuracy on real deepfakes.
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np

SKIN_RGB = np.array([205.0, 150.0, 125.0])
# fractional pulse modulation per channel (R, G, B); green carries most of the PPG signal
PULSE_DIR = np.array([0.35, 1.0, 0.6])


def face_box(width: int, height: int) -> tuple[float, float, float, float]:
    bh = 0.7 * height
    bw = 0.75 * bh
    cx, cy = width / 2.0, height / 2.0
    return (cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2)


def render_frames(seconds: float = 10.0, fps: float = 30.0, size: tuple[int, int] = (320, 240),
                  bpm: float | None = 72.0, amplitude: float = 0.006, noise: float = 3.0,
                  sway_px: float = 2.0, seed: int = 0):
    """Yield BGR uint8 frames of a swaying skin-coloured head."""
    rng = np.random.default_rng(seed)
    w, h = size
    n = int(round(seconds * fps))
    box = face_box(w, h)
    bw, bh = box[2] - box[0], box[3] - box[1]
    yy, xx = np.mgrid[0:h, 0:w]
    for i in range(n):
        t = i / fps
        sway = sway_px * np.sin(2 * np.pi * 0.25 * t)
        cx, cy = w / 2.0 + sway, h / 2.0
        inside = ((xx - cx) / (bw / 2)) ** 2 + ((yy - cy) / (bh / 2)) ** 2 <= 1.0
        light = 1.0 + 0.01 * np.sin(2 * np.pi * 0.1 * t)           # slow illumination drift
        mod = amplitude * np.sin(2 * np.pi * (bpm / 60.0) * t) if bpm else 0.0
        skin = SKIN_RGB * light * (1.0 + PULSE_DIR * mod)
        img = np.empty((h, w, 3), np.float64)
        img[:] = (70.0, 80.0, 90.0)
        img[inside] = skin
        for ex in (0.30, 0.70):                                     # dark eyes
            ex_px = box[0] + ex * bw + sway
            ey_px = box[1] + 0.38 * bh
            m = ((xx - ex_px) / (0.06 * bw)) ** 2 + ((yy - ey_px) / (0.03 * bh)) ** 2 <= 1.0
            img[m] = (40.0, 30.0, 30.0)
        img += rng.normal(0.0, noise, img.shape)
        yield np.clip(np.round(img[..., ::-1]), 0, 255).astype(np.uint8)   # RGB -> BGR


def write_clip(path: str | Path, seconds: float = 10.0, fps: float = 30.0, size=(320, 240),
               bpm: float | None = 72.0, with_audio: bool = False, seed: int = 0, **kw) -> Path:
    """Write an H.264 MP4 (near-lossless, so the planted pulse survives encoding)."""
    path = Path(path)
    if shutil.which("ffmpeg") is None:
        raise RuntimeError("ffmpeg is required to write synthetic clips")
    w, h = size
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}",
           "-r", str(fps), "-i", "-"]
    tmp_audio = None
    if with_audio:
        tmp_audio = Path(tempfile.mkdtemp()) / "a.wav"
        _write_tone(tmp_audio, seconds)
        cmd += ["-i", str(tmp_audio), "-c:a", "aac", "-shortest"]
    cmd += ["-c:v", "libx264", "-crf", "8", "-pix_fmt", "yuv444p", str(path)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for frame in render_frames(seconds, fps, size, bpm, seed=seed, **kw):
            proc.stdin.write(frame.tobytes())
    finally:
        proc.stdin.close()
        proc.wait()
    if proc.returncode != 0:
        raise RuntimeError("ffmpeg failed to encode the synthetic clip")
    return path


def _write_tone(path: Path, seconds: float, sr: int = 16000) -> None:
    from scipy.io import wavfile
    t = np.arange(int(seconds * sr)) / sr
    x = 0.4 * np.sin(2 * np.pi * 220 * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 3 * t))
    wavfile.write(path, sr, (x * 32767).astype(np.int16))


def rgb_trace(seconds=10.0, fps=30.0, size=(320, 240), bpm=72.0, **kw) -> np.ndarray:
    """Mean skin RGB per frame computed with the real ROI code (no video encoding)."""
    from .preprocess.video import landmarks_from_box, mean_skin_rgb, skin_rois
    box = np.asarray(face_box(*size))
    rois = skin_rois(landmarks_from_box(box), (size[1], size[0]))
    return np.stack([mean_skin_rgb(f, rois) for f in render_frames(seconds, fps, size, bpm, **kw)])
