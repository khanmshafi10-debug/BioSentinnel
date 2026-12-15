"""Is this video too degraded for pixel forensics to vouch that it is real?

Heavy compression and downscaling erase the traces that AI generators leave in the pixels.  Measured on a
DigiFakeAV fake (512x512, 25 fps) sent to Sightengine's AI detector:

    labels/metadata stripped, pixels untouched     -> 0.99 (detected)
    480p, normal compression (crf 23)              -> 0.83 (detected)
    512p, strong compression (crf 28, 0.05 bpp)    -> 0.17 (missed)
    360p, normal compression                       -> 0.02 (missed)

So a "real" verdict is not trustworthy for such inputs.  This check flags them (a heuristic: short side below
480 px, or fewer than 0.06 H.264-equivalent bits per pixel per frame); the pipeline then turns "real" into
"uncertain".  It never turns anything into "fake".
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

MIN_SHORT_SIDE = 480
MIN_BPP = 0.06
# newer codecs need fewer bits for the same quality; scale their bits-per-pixel to H.264-equivalent
_CODEC_EFFICIENCY = {"h264": 1.0, "mpeg4": 0.7, "hevc": 1.6, "h265": 1.6, "vp9": 1.6, "av1": 2.0, "vp8": 1.0}


def media_quality(path: str | Path) -> dict:
    """Resolution, bitrate and a ``low_quality`` flag for the main video stream (ffprobe)."""
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                              "stream=codec_name,width,height,avg_frame_rate,bit_rate:format=bit_rate,duration,size",
                              "-of", "json", str(path)], capture_output=True, text=True, timeout=30)
        info = json.loads(out.stdout or "{}")
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return {"checked": False}
    s = (info.get("streams") or [{}])[0]
    fmt = info.get("format") or {}
    w, h = int(s.get("width") or 0), int(s.get("height") or 0)
    if not w or not h:
        return {"checked": False}
    num, _, den = str(s.get("avg_frame_rate", "0/1")).partition("/")
    fps = float(num) / float(den or 1) if float(den or 1) else 0.0
    br = float(s.get("bit_rate") or 0)
    if not br and fmt.get("duration") and fmt.get("size"):          # stream bitrate missing (e.g. WebM)
        br = 8.0 * float(fmt["size"]) / max(float(fmt["duration"]), 1e-3)
    codec = str(s.get("codec_name", "")).lower()
    bpp = br / (w * h * fps) if br and fps else None
    bpp_eq = bpp * _CODEC_EFFICIENCY.get(codec, 1.0) if bpp is not None else None
    reasons = []
    if min(w, h) < MIN_SHORT_SIDE:
        reasons.append(f"resolution {w}x{h} (short side < {MIN_SHORT_SIDE} px)")
    if bpp_eq is not None and bpp_eq < MIN_BPP:
        reasons.append(f"heavy compression ({bpp_eq:.3f} bits per pixel, < {MIN_BPP})")
    return {"checked": True, "width": w, "height": h, "fps": round(fps, 2), "codec": codec,
            "bitrate_kbps": round(br / 1000) if br else None,
            "bits_per_pixel": round(bpp_eq, 4) if bpp_eq is not None else None,
            "low_quality": bool(reasons), "reasons": reasons}


def image_quality(path: str | Path) -> dict:
    """Resolution check for still images (short side < 480 px).  No compression limit is applied to images:
    none was measured for them in this project."""
    import cv2
    img = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if img is None:
        return {"checked": False}
    h, w = img.shape[:2]
    reasons = [f"resolution {w}x{h} (short side < {MIN_SHORT_SIDE} px)"] if min(w, h) < MIN_SHORT_SIDE else []
    return {"checked": True, "width": w, "height": h, "low_quality": bool(reasons), "reasons": reasons}


LOSSLESS_AUDIO = {"flac", "alac", "wavpack"}


def audio_quality(path: str | Path) -> dict:
    """Sample rate / bitrate of the main audio stream.  The codec-trained voice model was measured on MP3 32-192
    kbps, AAC 48-160 kbps, Opus 16-64 kbps, Vorbis and 8 kHz telephone audio (AUC >= 0.988 for each).  Files
    below what was measured (sample rate < 8 kHz, lossy bitrate < 16 kbps) are not vouched for as real."""
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
                              "stream=codec_name,sample_rate,channels,bit_rate:format=bit_rate,duration",
                              "-of", "json", str(path)], capture_output=True, text=True, timeout=30)
        info = json.loads(out.stdout or "{}")
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return {"checked": False}
    s = (info.get("streams") or [None])[0]
    if not s:
        return {"checked": False}
    fmt = info.get("format") or {}
    sr = int(s.get("sample_rate") or 0)
    br = float(s.get("bit_rate") or fmt.get("bit_rate") or 0)
    codec = str(s.get("codec_name", "")).lower()
    lossless = codec in LOSSLESS_AUDIO or codec.startswith("pcm_")
    reasons = []
    if sr and sr < 8000:
        reasons.append(f"sample rate {sr} Hz (< 8000, below anything the voice model was measured on)")
    if not lossless and br and br < 16000:
        reasons.append(f"very low bitrate {br / 1000:.0f} kbps {codec} (< 16 kbps)")
    return {"checked": True, "codec": codec, "sample_rate": sr, "channels": int(s.get("channels") or 0),
            "bitrate_kbps": round(br / 1000) if br else None, "lossless": lossless,
            "duration": float(fmt.get("duration") or 0), "low_quality": bool(reasons), "reasons": reasons}
