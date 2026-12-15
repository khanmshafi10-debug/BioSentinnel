"""End-to-end analysis of one uploaded video -> JSON-serialisable forensic report."""
from __future__ import annotations

import math
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from . import config as C
from . import external, provenance, quality
from .fusion import LateFusion
from .metrics import sigmoid
from .preprocess import audio as paudio
from .preprocess import video as pv
from .report import flagged_segments, overlay_heatmap, png_b64, sample_intervals
from .signals import audio_features as af
from .signals import rppg


class InputError(ValueError):
    """The upload violates the supported input format (HTTP 400)."""


def validate_input(path: str | Path) -> tuple[float, float]:
    """Check extension, size and duration; return ``(fps, duration_sec)``."""
    p = Path(path)
    if p.suffix.lower() not in C.ALLOWED_EXTENSIONS:
        raise InputError(f"unsupported format {p.suffix!r}; use {' or '.join(C.ALLOWED_EXTENSIONS)}")
    if p.stat().st_size > C.MAX_UPLOAD_MB * 1024 * 1024:
        raise InputError(f"file larger than {C.MAX_UPLOAD_MB} MB")
    try:
        fps, n, _, _ = pv.probe(p)
    except pv.VideoError as e:
        raise InputError(str(e)) from e
    dur = n / fps
    if dur < C.MIN_SECONDS - 0.25:
        raise InputError(f"clip is {dur:.1f} s; at least {C.MIN_SECONDS:.0f} s is needed")
    if dur > C.MAX_SECONDS + 0.5:
        raise InputError(f"clip is {dur:.1f} s; the maximum is {C.MAX_SECONDS:.0f} s")
    return fps, dur


_EXT_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="external")


def _timed_external(path) -> tuple[dict, float]:
    t = time.perf_counter()
    return external.analyze(path), time.perf_counter() - t


def decide(provenance_status: str, p_fake: float, threshold: float, calibrated: bool,
           margin: float = C.UNCERTAIN_MARGIN, dfdc_p: float | None = None,
           veto: float = C.DFDC_VETO, ext_p: float | None = None,
           ext_checks_faces: bool = False, low_quality: bool = False) -> tuple[str, str]:
    v, src = _decide_core(provenance_status, p_fake, threshold, calibrated, margin, dfdc_p, veto, ext_p,
                          ext_checks_faces)
    if v == "real" and low_quality:          # too degraded for pixel forensics to vouch it is real
        return "uncertain", "quality"
    return v, src


def _decide_core(provenance_status: str, p_fake: float, threshold: float, calibrated: bool,
                 margin: float = C.UNCERTAIN_MARGIN, dfdc_p: float | None = None,
                 veto: float = C.DFDC_VETO, ext_p: float | None = None,
                 ext_checks_faces: bool = False) -> tuple[str, str]:
    """Verdict = local decision (``_decide_local``) adjusted by the optional external detector.

    External rules: ``ext_p >= EXT_FAKE`` -> ``fake``; a local ``real`` with ``ext_p >= 0.5`` -> ``uncertain``.
    A low external score (``<= EXT_REAL``) only counts when the external call also checked face swaps
    (``ext_checks_faces``): then it turns a local ``fake`` into ``uncertain`` (disagreement) and a local
    ``uncertain``/``uncalibrated`` into ``real``.
    """
    if provenance_status == "ai":
        return "fake", "provenance"
    if ext_p is not None and ext_p >= C.EXT_FAKE:
        return "fake", "external"
    v, src = _decide_local(provenance_status, p_fake, threshold, calibrated, margin, dfdc_p, veto)
    if ext_p is None:
        return v, src
    if v == "real" and ext_p >= 0.5:
        return "uncertain", "external"
    if ext_checks_faces and ext_p <= C.EXT_REAL:
        if v == "fake":
            return "uncertain", "external"
        if v in ("uncertain", "uncalibrated"):
            return "real", "external"
    return v, src


def decide_pixels(provenance_status: str, local: tuple[float, str], ext_p: float | None,
                  ext_checks_faces: bool) -> tuple[str, str]:
    """Images and face-less videos when the local AI-image model ran (``local`` = (P(AI), its decision)).

    1. An embedded AI label decides (``provenance``).
    2. A confident external score (>= EXT_FAKE) decides ``fake``.
    3. Otherwise the local model decides; the external detector can only turn a clear disagreement into
       ``uncertain`` (local fake vs. external <= EXT_REAL with faces checked, or local real vs. external >= 0.5),
       or settle a local ``uncertain`` when it is itself clear.
    """
    if provenance_status == "ai":
        return "fake", "provenance"
    if ext_p is not None and ext_p >= C.EXT_FAKE:
        return "fake", "external"
    _, v = local
    if v == "fake":
        if ext_p is not None and ext_checks_faces and ext_p <= C.EXT_REAL:
            return "uncertain", "disagree"
        return "fake", "image_model"
    if v == "real":
        if ext_p is not None and ext_p >= 0.5:
            return "uncertain", "disagree"
        return "real", "image_model"
    if ext_p is not None and ext_p <= C.EXT_REAL:
        return "real", "external"
    return "uncertain", "image_model"


def decide_without_face(provenance_status: str, ext_p: float | None, low_quality: bool = False,
                        local: tuple[float, str] | None = None) -> tuple[str, str]:
    """No usable face: the file labels, the local AI-image model on sampled frames and the external detector."""
    if local is not None:
        return decide_pixels(provenance_status, local, ext_p, ext_checks_faces=True)
    if ext_p is not None and ext_p <= C.EXT_REAL and low_quality and provenance_status != "ai":
        return "uncertain", "quality"
    if provenance_status == "ai":
        return "fake", "provenance"
    if ext_p is None:
        return "no_face", "none"
    if ext_p >= C.EXT_FAKE:
        return "fake", "external"
    if ext_p <= C.EXT_REAL:
        return "real", "external"
    return "uncertain", "external"


def decide_image(provenance_status: str, ext_p: float | None, ext_checks_faces: bool,
                 low_quality: bool, local: tuple[float, str] | None = None) -> tuple[str, str]:
    """Still images: file labels, the local AI-image model (when installed) and the external detector.

    Without the local model only the label check and the external detector apply (legacy rules below). Low
    resolution no longer blocks a verdict when the local model ran: it was calibrated on compressed copies too,
    and the report marks such results as low confidence instead."""
    if local is not None:
        return decide_pixels(provenance_status, local, ext_p, ext_checks_faces)
    if provenance_status == "ai":
        return "fake", "provenance"
    if ext_p is None:
        return "no_verdict", "none"
    if ext_p >= C.EXT_FAKE:
        return "fake", "external"
    if ext_p <= C.EXT_REAL:
        if low_quality:
            return "uncertain", "quality"
        return ("real", "external") if ext_checks_faces else ("uncertain", "external")
    return "uncertain", "external"


def _logit(p: float) -> float:
    p = min(max(p, 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


def decide_audio(provenance_status: str, p_fake: float, threshold: float, calibrated: bool,
                 low_quality: bool, margin: float = C.UNCERTAIN_MARGIN,
                 logit_margin: float | None = None) -> tuple[str, str]:
    """Voice files: embedded AI label, then the calibrated voice model; degraded audio is never vouched real.

    ``logit_margin`` measures the uncertain band in log-odds, which stays meaningful for thresholds close to
    0 or 1 (a +-0.10 probability band around a threshold of 0.998 would make "fake" unreachable)."""
    if provenance_status == "ai":
        return "fake", "provenance"
    if not calibrated:
        return "uncalibrated", "models"
    close = (abs(_logit(p_fake) - _logit(threshold)) < logit_margin if logit_margin is not None
             else abs(p_fake - threshold) < margin)
    if close:
        return "uncertain", "models"
    if p_fake >= threshold:
        return "fake", "models"
    return ("uncertain", "quality") if low_quality else ("real", "models")


VOICE_SCOPE = ("Voice model: trained on ASVspoof 2019, In-the-Wild, MLAAD (79 modern TTS systems) and DigiFakeAV, with "
               "MP3/AAC/Opus/telephone copies. On unseen test data: AUC 0.975 for real-world deepfakes of public "
               "figures (unseen speakers), 0.993 for unseen modern TTS systems, 0.976 for unseen 2019 attacks, with "
               "about 0-0.1% false alarms at the strict threshold - but it catches only 60-84% of fakes, and it "
               "did not learn one talking-head voice generator (DigiFakeAV echomimic, AUC 0.49).")


def _decide_local(provenance_status: str, p_fake: float, threshold: float, calibrated: bool,
                  margin: float = C.UNCERTAIN_MARGIN, dfdc_p: float | None = None,
                  veto: float = C.DFDC_VETO) -> tuple[str, str]:
    """Final verdict and where it came from.

    1. A file that declares AI generation (signed C2PA, metadata label, known watermark) is ``fake``
       - the evidence is in the file, not a guess.
    2. Without a calibrated fusion threshold there is no operating point: ``uncalibrated``.
    3. Scores within ``margin`` of the threshold are ``uncertain`` - the models cannot tell, and saying so is
       more useful than a coin-flip verdict.
    4. A ``real`` verdict is downgraded to ``uncertain`` when the DFDC-winner face-swap detector is confident
       the face is fake (``dfdc_p >= veto``).  It never creates a ``fake`` verdict on its own, so it cannot add
       false alarms; it only stops confident "real" answers for fakes the fused models miss.
    5. Otherwise ``fake`` / ``real`` from the forensic models.
    """
    if provenance_status == "ai":
        return "fake", "provenance"
    if not calibrated:
        return "uncalibrated", "models"
    if abs(p_fake - threshold) < margin:
        return "uncertain", "models"
    if p_fake < threshold and dfdc_p is not None and dfdc_p >= veto:
        return "uncertain", "dfdc_veto"
    return ("fake" if p_fake >= threshold else "real"), "models"


def _down(a: np.ndarray, n: int = 400) -> list[float]:
    a = np.asarray(a, dtype=np.float64)
    if len(a) > n:
        a = a[np.linspace(0, len(a) - 1, n).astype(int)]
    return [round(float(v), 4) for v in a]


class SentinelPipeline:
    def __init__(self, weights_dir: str | Path = "weights", device: str | None = None,
                 detector: str = "auto"):
        from .inference import Scorer
        self.scorer = Scorer(weights_dir, device)
        fpath = Path(weights_dir) / "fusion.json"
        self.fusion = LateFusion.load(fpath) if fpath.exists() else None
        self.detector = pv.FaceDetector(detector, device=self.scorer.device)
        cal = Path(weights_dir) / "audio_calibration.json"
        self.audio_cal = __import__("json").loads(cal.read_text()) if cal.exists() else None
        import os
        from .image_ai import ImageAIScorer
        self.image_ai = ImageAIScorer(os.environ.get("SENTINEL_IMAGE_WEIGHTS", "weights_image"),
                                      device=self.scorer.device)

    def _image_model(self, frames) -> dict:
        """Run the local AI-image model; ``frames`` are PIL images or RGB arrays. Never raises."""
        im = getattr(self, "image_ai", None)
        if im is None or not im.available or not frames:
            return {"available": False, "p_fake": None}
        try:
            scores = im.score(frames)
        except Exception as e:                                    # noqa: BLE001 - report, never fake a result
            return {"available": False, "p_fake": None, "error": f"{type(e).__name__}: {e}"[:200]}
        p = float(np.mean(scores))
        return {"available": True, "p_fake": round(p, 4), "decision": im.decide(p),
                "fake_at": im.fake_at, "real_at": im.real_at, "decide_at": round(im.decide_at, 4),
                "frames": len(scores),
                "frame_scores": [round(float(s), 4) for s in scores]}

    @staticmethod
    def _sample_frames(path: str | Path, n: int = 6) -> list[np.ndarray]:
        """``n`` evenly spaced RGB frames of a video (skipping the very first and last)."""
        import cv2
        cap = cv2.VideoCapture(str(path))
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        frames = []
        for idx in np.linspace(total * 0.05, max(total * 0.95 - 1, 0), n).astype(int) if total > 0 else []:
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(idx))
            ok, bgr = cap.read()
            if ok:
                frames.append(bgr[..., ::-1].copy())
        cap.release()
        return frames

    # ------------------------------------------------------------------
    def _report_without_face(self, prov: dict, ext: dict, reason: str, fps: float, duration: float,
                             timing: dict, qual: dict | None = None, path: str | Path | None = None) -> dict:
        """Report for clips without a usable face: file labels, the AI-image model on sampled frames and the
        external detector decide."""
        ext_p = ext.get("p_fake") if ext.get("ok") else None
        qual = qual or {}
        t = time.perf_counter()
        img = self._image_model(self._sample_frames(path) if path is not None else [])
        if img.get("available"):
            timing["image_model"] = time.perf_counter() - t
        local = (img["p_fake"], img["decision"]) if img.get("available") else None
        verdict, source = decide_without_face(prov["status"], ext_p, bool(qual.get("low_quality")), local)
        warnings = [f"No usable face ({reason}). The face, pulse and voice deepfake models only work on videos "
                    "with one clearly visible face, so they were not run."]
        if ext.get("enabled") and not ext.get("ok"):
            warnings.append(f"External detector failed ({ext.get('error')}).")
        if source == "quality":
            warnings.append("This video is too degraded to vouch that it is real (" + "; ".join(qual["reasons"]) +
                            "). Heavy compression or downscaling erases the traces AI generators leave.")
        if verdict == "no_face":
            warnings.append("Only the file-label check (C2PA, metadata, watermark) ran and found no AI label. "
                            "That does not mean the video is real.")
        if source == "external":
            warnings.append("This verdict comes from the external detector (Sightengine), whose thresholds are "
                            "provisional and not yet calibrated on this project's data.")
        off = {"available": False, "p_fake": None}
        return {
            "media": "video", "verdict": verdict, "verdict_source": source, "external": ext, "quality": qual,
            "provenance": prov, "p_fake": None, "threshold": None, "calibrated": False, "uncertain_band": None,
            "branches": {"visual": dict(off), "pulse": {**off, "bpm": None, "snr_db": None}, "audio": dict(off),
                         "dfdc": {**off, "fused": False}},
            "image_model": img,
            "segments": [], "heatmaps": [], "pulse": None,
            "video": {"duration": duration, "fps": fps, "face_coverage": None},
            "timing_sec": {k: round(v, 3) for k, v in timing.items()},
            "warnings": warnings,
            "models": {k: v.get("val_auc") for k, v in self.scorer.meta.items()},
        }

    def analyze_audio(self, path: str | Path) -> dict:
        """Voice file: embedded-label check, audio quality check and the calibrated voice model."""
        t_all = time.perf_counter()
        p = Path(path)
        if p.suffix.lower() not in C.AUDIO_EXTENSIONS:
            raise InputError(f"unsupported audio format {p.suffix!r}; use {' or '.join(C.AUDIO_EXTENSIONS)}")
        if p.stat().st_size > C.MAX_UPLOAD_MB * 1024 * 1024:
            raise InputError(f"file larger than {C.MAX_UPLOAD_MB} MB")
        if not self.scorer.has_audio:
            raise InputError("the voice model is not installed (weights/audio.pt)")
        timing: dict[str, float] = {}
        qual = quality.audio_quality(p)
        t = time.perf_counter()
        wav = paudio.audio_from_video(p)
        if wav is None:
            raise InputError("could not decode any audible speech from this file")
        dur = len(wav) / C.AUDIO_SR
        if dur < C.MIN_AUDIO_SECONDS:
            raise InputError(f"recording is {dur:.1f} s; at least {C.MIN_AUDIO_SECONDS:.0f} s is needed")
        warnings = [VOICE_SCOPE]
        if dur > C.MAX_AUDIO_SECONDS:
            wav = wav[: int(C.MAX_AUDIO_SECONDS * C.AUDIO_SR)]
            warnings.append(f"Only the first {C.MAX_AUDIO_SECONDS:.0f} s of the {dur:.0f} s recording were analysed.")
        timing["decode"] = time.perf_counter() - t
        t = time.perf_counter()
        prov = provenance.check_provenance(p)
        timing["provenance"] = time.perf_counter() - t
        t = time.perf_counter()
        feat = af.extract_features(wav)
        s = self.scorer.audio_scores(feat)
        p_fake = float(sigmoid(s["logit"]))
        timing["voice_model"] = time.perf_counter() - t
        cal = getattr(self, "audio_cal", None) or {}
        calibrated = "threshold" in cal
        threshold = float(cal.get("threshold", 0.5))
        margin = float(cal.get("uncertain_margin", C.UNCERTAIN_MARGIN))
        lmargin = cal.get("uncertain_logit_margin")
        verdict, source = decide_audio(prov["status"], p_fake, threshold, calibrated, bool(qual.get("low_quality")),
                                       margin, None if lmargin is None else float(lmargin))
        unreliable = set(cal.get("unreliable_codecs", ["mp3", "opus", "vorbis"]))
        if source == "models" and qual.get("codec") in unreliable:
            verdict, source = "uncertain", "codec"
            warnings.append(f"The voice model is not reliable for {qual['codec'].upper()} files: measured on genuine "
                            "recordings it scored them as fake purely because of the compression. No real/fake verdict "
                            "is given; upload a WAV, FLAC or AAC/M4A version if you have one.")
        if not calibrated:
            warnings.append("No voice calibration found (run scripts/calibrate_audio.py); no verdict is given.")
        if source == "quality":
            warnings.append("This recording is too degraded to vouch that it is real (" + "; ".join(qual["reasons"]) +
                            "). Compression and telephone bandwidth remove the artefacts of synthetic speech.")
        n_w = len(s["window_logits"])
        starts = np.minimum(np.arange(n_w) * C.AUDIO_HOP_FRAMES, max(feat.shape[-1] - C.AUDIO_FRAMES, 0))
        t0 = starts * C.HOP_LENGTH / C.AUDIO_SR
        win_len = C.AUDIO_FRAMES * C.HOP_LENGTH / C.AUDIO_SR
        lthr = float(np.log(threshold / (1 - threshold))) if 0 < threshold < 1 else 0.0
        segments = [{"start": x, "end": y, "source": "voice", "score": float(sigmoid(v))}
                    for x, y, v in flagged_segments(t0, t0 + win_len, s["window_logits"], lthr)]
        timing["total"] = time.perf_counter() - t_all
        off = {"available": False, "p_fake": None}
        return {
            "media": "audio", "verdict": verdict, "verdict_source": source, "provenance": prov,
            "external": {"enabled": False, "note": "no external voice detector is configured"},
            "quality": qual, "p_fake": p_fake, "threshold": threshold, "calibrated": calibrated,
            "uncertain_band": ([float(sigmoid(_logit(threshold) - float(lmargin))),
                                float(sigmoid(_logit(threshold) + float(lmargin)))] if lmargin is not None
                               else [max(0.0, threshold - margin), min(1.0, threshold + margin)]),
            "branches": {"visual": dict(off), "pulse": {**off, "bpm": None, "snr_db": None},
                         "audio": {"available": True, "p_fake": p_fake}, "dfdc": {**off, "fused": False}},
            "segments": segments, "heatmaps": [], "pulse": None, "video": None,
            "audio": {"duration": round(dur, 2), "analysed_seconds": round(min(dur, C.MAX_AUDIO_SECONDS), 2),
                      "windows": [{"start": round(float(a), 2), "end": round(float(a + win_len), 2),
                                   "p_fake": round(float(sigmoid(v)), 4)} for a, v in zip(t0, s["window_logits"])],
                      "calibration": {k: cal.get(k) for k in ("chosen_on", "target_fpr")} if calibrated else None},
            "timing_sec": {k: round(v, 3) for k, v in timing.items()}, "warnings": warnings,
            "models": {k: v.get("val_auc") for k, v in self.scorer.meta.items()},
        }

    def analyze_image(self, path: str | Path) -> dict:
        """Still image: provenance labels, resolution check and the external AI/deepfake detector."""
        t_all = time.perf_counter()
        p = Path(path)
        if p.suffix.lower() not in C.IMAGE_EXTENSIONS:
            raise InputError(f"unsupported image format {p.suffix!r}; use {' or '.join(C.IMAGE_EXTENSIONS)}")
        if p.stat().st_size > C.MAX_UPLOAD_MB * 1024 * 1024:
            raise InputError(f"file larger than {C.MAX_UPLOAD_MB} MB")
        qual = quality.image_quality(p)
        if not qual.get("checked"):
            raise InputError("could not decode the image")
        timing: dict[str, float] = {}
        t = time.perf_counter()
        prov = provenance.check_provenance(p)
        timing["provenance"] = time.perf_counter() - t
        t = time.perf_counter()
        ext = external.analyze_image(p)
        if ext.get("enabled"):
            timing["external"] = time.perf_counter() - t
        ext_p = ext.get("p_fake") if ext.get("ok") else None
        t = time.perf_counter()
        from PIL import Image, ImageOps
        try:
            with Image.open(p) as im:
                img = self._image_model([ImageOps.exif_transpose(im).convert("RGB")])
        except Exception as e:                                    # noqa: BLE001 - undecodable for PIL
            img = {"available": False, "p_fake": None, "error": f"{type(e).__name__}: {e}"[:200]}
        if img.get("available"):
            timing["image_model"] = time.perf_counter() - t
        local = (img["p_fake"], img["decision"]) if img.get("available") else None
        verdict, source = decide_image(prov["status"], ext_p, bool(ext.get("deepfake_checked")),
                                       bool(qual.get("low_quality")), local)
        warnings = []
        if local is None:
            warnings.append("The AI-image model is not installed on this server, so only the label check and the "
                            "external detector could decide.")
        if not ext.get("enabled") and local is None:
            warnings.append("No external detector is configured, so only the file-label check ran. Finding no "
                            "label does not mean the image is real.")
        elif ext.get("enabled") and not ext.get("ok"):
            warnings.append(f"External detector did not run ({ext.get('error')}).")
        if source == "quality":
            warnings.append("This image is too small to vouch that it is real (" + "; ".join(qual["reasons"]) + ").")
        elif local is not None and qual.get("low_quality"):
            warnings.append("This image is small (" + "; ".join(qual["reasons"]) + "), so the result is less certain.")
        if source == "external":
            warnings.append("This verdict comes from the external detector (Sightengine), whose thresholds are "
                            "provisional and not yet calibrated on this project's data.")
        timing["total"] = time.perf_counter() - t_all
        off = {"available": False, "p_fake": None}
        return {
            "media": "image", "verdict": verdict, "verdict_source": source, "provenance": prov, "external": ext,
            "quality": qual, "p_fake": None, "threshold": None, "calibrated": False, "uncertain_band": None,
            "branches": {"visual": dict(off), "pulse": {**off, "bpm": None, "snr_db": None}, "audio": dict(off),
                         "dfdc": {**off, "fused": False}},
            "image_model": img,
            "segments": [], "heatmaps": [], "pulse": None, "video": None,
            "image": {"width": qual["width"], "height": qual["height"]},
            "timing_sec": {k: round(v, 3) for k, v in timing.items()}, "warnings": warnings,
            "models": {k: v.get("val_auc") for k, v in self.scorer.meta.items()},
        }

    def analyze(self, path: str | Path, n_heatmaps: int = 3) -> dict:
        t_all = time.perf_counter()
        timing: dict[str, float] = {}
        warnings: list[str] = []
        fps, duration = validate_input(path)
        qual = quality.media_quality(path)
        low_q = bool(qual.get("low_quality"))

        # ---- provenance: does the file itself say it is AI-made? (C2PA, metadata, known watermark) ----
        t = time.perf_counter()
        prov = provenance.check_provenance(path)
        timing["provenance"] = time.perf_counter() - t

        # ---- optional external detector: uploads in a background thread while the GPU works locally ----
        ext_future = _EXT_POOL.submit(_timed_external, path)

        def ext_result() -> dict:
            res, dt = ext_future.result()
            if res.get("enabled"):
                timing["external"] = dt
            return res

        t = time.perf_counter()
        try:
            vd = pv.process_video(path, self.detector)
        except pv.NoFaceError as e:
            # Not a face video: the face/pulse/voice-deepfake models do not apply, but the file-label check
            # and the whole-frame external detector do.
            timing["face_tracking"] = time.perf_counter() - t
            timing["total"] = time.perf_counter() - t_all
            ext = ext_result()
            timing["total"] = time.perf_counter() - t_all
            return self._report_without_face(prov, ext, str(e), fps, duration, timing, qual, path)
        timing["face_tracking"] = time.perf_counter() - t
        if vd.coverage < 0.8:
            warnings.append(f"A face was visible in only {vd.coverage:.0%} of frames; "
                            "the pulse estimate is less reliable.")

        logits = np.full(3, np.nan)
        branches = {b: {"available": False, "p_fake": None} for b in ("visual", "pulse", "audio")}
        segments, heatmaps, pulse_out = [], [], None

        # ---- visual -------------------------------------------------------
        if self.scorer.has_visual:
            t = time.perf_counter()
            s = self.scorer.visual_scores(vd.crops, vd.landmarks, vd.boxes)
            logits[0] = s["logit"]
            branches["visual"] = {"available": True, "p_fake": float(sigmoid(s["logit"])),
                                  "single_frame_p_fake": float(sigmoid(s["baseline_logit"]))}
            a, b = sample_intervals(vd.sample_idx, vd.fps, vd.duration)
            segments += [{"start": x, "end": y, "source": "visual", "score": float(sigmoid(v))}
                         for x, y, v in flagged_segments(a, b, s["step_logits"], 0.0, merge_gap=0.05)]
            for h in self.scorer.heatmaps(vd.crops, s["frame_logits"], n_heatmaps):
                heatmaps.append({"time": float(vd.sample_idx[h["index"]] / vd.fps),
                                 "score": float(sigmoid(h["frame_logit"])),
                                 "png_b64": png_b64(overlay_heatmap(vd.crops[h["index"]], h["cam"]))})
            timing["visual"] = time.perf_counter() - t
        else:
            warnings.append("Visual branch weights not found; branch skipped.")

        # ---- DFDC-winner face-swap detector (frozen, not fused: can only block a "real" verdict) ----
        dfdc_p = None
        if getattr(self.scorer, "has_dfdc", False):
            t = time.perf_counter()
            d = self.scorer.dfdc_scores(vd.crops)
            dfdc_p = d["p_fake"]
            branches["dfdc"] = {"available": True, "p_fake": dfdc_p, "fused": False}
            timing["dfdc"] = time.perf_counter() - t
        else:
            branches["dfdc"] = {"available": False, "p_fake": None, "fused": False}

        # ---- pulse (always computed for the graph; scored only if weights exist) ----
        t = time.perf_counter()
        try:
            p = rppg.pulse_inputs(vd.rgb, vd.fps)
            freqs, power = rppg.spectrum(p["pos"], p["fs"])
            band = (freqs >= 0.5) & (freqs <= 4.0)
            st = p["clip_stats"]["pos"]
            pulse_out = {"fs": p["fs"], "t": _down(np.arange(len(p["pos"])) / p["fs"]),
                         "pos": _down(p["pos"]), "chrom": _down(p["chrom"]),
                         "bpm": None if not np.isfinite(st["bpm"]) else round(st["bpm"], 1),
                         "snr_db": round(st["snr_db"], 2), "peak_ratio": round(st["peak_ratio"], 3),
                         "spectrum": {"hz": _down(freqs[band], 200), "power": _down(power[band] / (power[band].max() + 1e-12), 200)}}
            if self.scorer.has_pulse:
                s = self.scorer.pulse_scores(p)
                logits[1] = s["logit"]
                branches["pulse"] = {"available": True, "p_fake": float(sigmoid(s["logit"]))}
                starts = p["window_start_sec"]
                segments += [{"start": x, "end": y, "source": "pulse", "score": float(sigmoid(v))}
                             for x, y, v in flagged_segments(starts, starts + C.PULSE_WIN / C.PULSE_FS,
                                                             s["window_logits"], 0.0)]
            else:
                warnings.append("Pulse branch weights not found; pulse shown but not scored.")
        except ValueError as e:
            warnings.append(f"Pulse analysis skipped: {e}")
        branches["pulse"]["bpm"] = None if pulse_out is None else pulse_out["bpm"]
        branches["pulse"]["snr_db"] = None if pulse_out is None else pulse_out["snr_db"]
        timing["pulse"] = time.perf_counter() - t

        # ---- audio --------------------------------------------------------
        t = time.perf_counter()
        wav = paudio.audio_from_video(path)
        if wav is None:
            warnings.append("No usable audio track; voice analysis skipped.")
        elif not self.scorer.has_audio:
            warnings.append("Audio branch weights not found; branch skipped.")
        else:
            feat = af.extract_features(wav)
            s = self.scorer.audio_scores(feat)
            logits[2] = s["logit"]
            branches["audio"] = {"available": True, "p_fake": float(sigmoid(s["logit"]))}
            n_w = len(s["window_logits"])
            starts = np.minimum(np.arange(n_w) * C.AUDIO_HOP_FRAMES, max(feat.shape[-1] - C.AUDIO_FRAMES, 0))
            t0 = starts * C.HOP_LENGTH / C.AUDIO_SR
            segments += [{"start": x, "end": y, "source": "audio", "score": float(sigmoid(v))}
                         for x, y, v in flagged_segments(t0, t0 + C.AUDIO_FRAMES * C.HOP_LENGTH / C.AUDIO_SR,
                                                         s["window_logits"], 0.0)]
        timing["audio"] = time.perf_counter() - t

        # ---- fusion -------------------------------------------------------
        if not np.isfinite(logits).any():
            raise RuntimeError("no branch could score this clip")
        if self.fusion is not None and self.fusion.fitted:
            p_fake = float(self.fusion.predict_proba(logits[None])[0])
            key = self.fusion.branch_key(logits)
            threshold = self.fusion.decision_threshold(logits)
            calibrated = key in self.fusion.thresholds        # a fitted model alone is not an operating point
            info = self.fusion.calibration.get(key, {})
            if not calibrated:
                warnings.append("No calibrated threshold exists for this combination of available branches "
                                f"({key}); no verdict is given.")
            elif info.get("n_real", 10 ** 9) < 100 or not info.get("holdout", True):
                warnings.append(f"The decision threshold was calibrated on only {info.get('n_real', '?')} real "
                                "clips" + ("" if info.get("holdout", True) else " that the fusion weights were "
                                           "also fitted on") + ": the 3% false-positive target is an estimate, "
                                "not a guarantee.")
        else:
            p_fake, threshold, calibrated = float(sigmoid(np.nanmean(logits))), 0.5, False
            warnings.append("No fusion calibration found: the score is an uncalibrated average and "
                            "the 3% false-positive guarantee does not apply.")
        segments.sort(key=lambda d: d["start"])
        timing["total"] = time.perf_counter() - t_all
        ext = ext_result()
        ext_p = ext.get("p_fake") if ext.get("ok") else None
        timing["total"] = time.perf_counter() - t_all
        verdict, source = decide(prov["status"], p_fake, threshold, calibrated, dfdc_p=dfdc_p, ext_p=ext_p,
                                 ext_checks_faces=bool(ext.get("deepfake_checked")), low_quality=low_q)
        # Tie-breaker: when the face models cannot tell, a strong whole-frame AI-image score settles it as fake.
        # It never overturns a "real" or "fake" verdict, so it cannot add false alarms to decided clips.
        # A "real" from the face models is double-checked the same way: clear AI signs in the frames make it
        # "uncertain" (the face model alone missed such clips in testing), never "fake".
        img = {"available": False, "p_fake": None}
        if (verdict in ("uncertain", "uncalibrated") and source in ("models", "dfdc_veto", "external")) or \
                (verdict == "real" and source == "models"):
            t = time.perf_counter()
            img = self._image_model(self._sample_frames(path))
            if img.get("available"):
                timing["image_model"] = time.perf_counter() - t
                if verdict != "real" and img["p_fake"] >= C.FRAME_FAKE:
                    verdict, source = "fake", "image_model"
                    warnings.append("The face models could not decide; the AI-image model found strong signs of "
                                    f"generation across {img['frames']} frames.")
                elif verdict == "real" and img["p_fake"] >= C.FRAME_VETO:
                    verdict, source = "uncertain", "disagree"
                    warnings.append("The face models said real, but the AI-image model sees signs of generation "
                                    "in the frames, so no verdict is forced.")
        if duration < C.PULSE_WIN / C.PULSE_FS - 0.25:
            warnings.append("Clip shorter than 5 s: the heartbeat check needs 5 s and was skipped.")
        if source == "quality":
            warnings.append("This video is too degraded to vouch that it is real (" + "; ".join(qual["reasons"]) +
                            "). Heavy compression or downscaling erases the traces AI generators leave, so a "
                            "'real' result could be a missed fake.")
        if ext.get("enabled") and not ext.get("ok"):
            warnings.append(f"External detector failed ({ext.get('error')}); verdict from local checks only.")
        if source == "external":
            warnings.append("This verdict comes from the external detector (Sightengine), whose thresholds are "
                            "provisional and not yet calibrated on this project's data.")
        if source == "dfdc_veto":
            warnings.append(f"The fused models said real, but the DFDC face-swap detector is confident this face is "
                            f"fake (p = {dfdc_p:.2f} >= {C.DFDC_VETO:.2f}), so the verdict is uncertain.")
        if source == "provenance" and calibrated and p_fake < threshold:
            warnings.append("The forensic models alone would have called this clip real; the verdict comes "
                            "from the AI label embedded in the file.")
        return {
            "media": "video", "verdict": verdict, "verdict_source": source, "provenance": prov, "external": ext,
            "quality": qual,
            "p_fake": p_fake, "threshold": threshold, "calibrated": calibrated,
            "uncertain_band": [max(0.0, threshold - C.UNCERTAIN_MARGIN), min(1.0, threshold + C.UNCERTAIN_MARGIN)],
            "branches": branches, "image_model": img, "segments": segments, "heatmaps": heatmaps, "pulse": pulse_out,
            "video": {"duration": vd.duration, "fps": vd.fps, "face_coverage": vd.coverage},
            "timing_sec": {k: round(v, 3) for k, v in timing.items()},
            "warnings": warnings,
            "models": {k: v.get("val_auc") for k, v in self.scorer.meta.items()},
        }
