"""Audio loading: from a video's audio track (via ffmpeg) or from a speech file."""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np
try:
    from scipy.io import wavfile
except ImportError:
    wavfile = None

from .. import config as C
from ..signals.audio_features import resample_audio


def _to_float_mono(data: np.ndarray) -> np.ndarray:
    if data.dtype == np.int16:
        data = data.astype(np.float32) / 32768.0
    elif data.dtype == np.int32:
        data = data.astype(np.float32) / 2147483648.0
    elif data.dtype == np.uint8:
        data = (data.astype(np.float32) - 128.0) / 128.0
    else:
        data = data.astype(np.float32)
    return data.mean(axis=1) if data.ndim == 2 else data


def audio_from_video(path: str | Path, sr: int = C.AUDIO_SR, timeout: float = 60.0) -> np.ndarray | None:
    """Decode the audio track to mono float32 at ``sr`` Hz.

    Returns ``None`` when the file has no audio stream, ffmpeg is missing, or
    the track is effectively silent.  The portal then simply skips the voice branch.
    """
    if shutil.which("ffmpeg") is None:
        return None
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "a.wav"
        cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(path), "-vn", "-ac", "1",
               "-ar", str(sr), "-f", "wav", str(out)]
        try:
            res = subprocess.run(cmd, capture_output=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return None
        if res.returncode != 0 or not out.exists():
            return None
        rate, data = wavfile.read(out)
    x = _to_float_mono(data)
    if len(x) < C.N_FFT or float(np.abs(x).max()) < 1e-4:
        return None
    return resample_audio(x, rate, sr)


def read_speech_file(path: str | Path, sr: int = C.AUDIO_SR) -> np.ndarray:
    """Read a .wav or .flac (ASVspoof) file as mono float32 at ``sr`` Hz."""
    path = Path(path)
    if path.suffix.lower() == ".flac":
        try:
            import soundfile as sf
        except ImportError as e:                       # pragma: no cover
            raise ImportError("reading .flac needs `pip install soundfile`") from e
        data, rate = sf.read(str(path), dtype="float32", always_2d=False)
        x = _to_float_mono(np.asarray(data))
    else:
        rate, data = wavfile.read(path)
        x = _to_float_mono(data)
    return resample_audio(x, rate, sr)
