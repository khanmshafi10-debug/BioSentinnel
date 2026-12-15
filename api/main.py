"""FastAPI back end.

    SENTINEL_WEIGHTS=weights uvicorn api.main:app --host 0.0.0.0 --port 8000

Endpoints
---------
GET  /health    model status (never fabricates a result when weights are missing)
POST /analyze   multipart upload ``file`` (video, image, voice or document) -> forensic report JSON
                Documents (PDF, DOCX, TXT, MD) get the AI-written text check in ``sentinel/document.py``.
"""
from __future__ import annotations

import logging
import os
import tempfile
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from starlette.concurrency import run_in_threadpool

from sentinel import config as C
from sentinel.preprocess.video import NoFaceError

log = logging.getLogger("sentinel.api")
_state: dict = {"pipeline": None, "error": None}
_gpu_lock = threading.Lock()                       # one analysis at a time on the GPU
_CHUNK = 1024 * 1024
_text: dict = {"scorer": None}


def _text_scorer():
    """AI-text classifier, loaded on the first document (keeps start-up fast)."""
    if _text["scorer"] is None:
        from sentinel.document import TextScorer
        _text["scorer"] = TextScorer(os.environ.get("SENTINEL_TEXT_WEIGHTS", "weights_text"),
                                     device=os.environ.get("SENTINEL_DEVICE") or None)
    return _text["scorer"]


_RESULTS_LOG = Path(os.environ.get("SENTINEL_RESULTS_LOG", Path(__file__).resolve().parents[1] / "logs" / "analyses.jsonl"))


def _log_result(filename: str | None, r: dict) -> None:
    """Append a one-line summary of every analysis (no video data) so failures are visible afterwards."""
    import json
    import time
    ext = r.get("external") or {}
    line = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "file": filename, "verdict": r.get("verdict"),
            "source": r.get("verdict_source"), "internal": r.get("verdict_internal"), "local_p_fake": r.get("p_fake"),
            "provenance": (r.get("provenance") or {}).get("status"),
            "external": {"enabled": ext.get("enabled"), "ok": ext.get("ok"), "p_fake": ext.get("p_fake"),
                         "error": ext.get("error"), "operations": ext.get("operations")},
            "warnings": r.get("warnings")}
    try:
        _RESULTS_LOG.parent.mkdir(parents=True, exist_ok=True)
        with _RESULTS_LOG.open("a", encoding="utf-8") as f:
            print(json.dumps(line), file=f)
    except OSError:
        log.exception("could not write results log")


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        from sentinel.pipeline import SentinelPipeline
        _state["pipeline"] = SentinelPipeline(os.environ.get("SENTINEL_WEIGHTS", "weights"),
                                              device=os.environ.get("SENTINEL_DEVICE") or None,
                                              detector=os.environ.get("SENTINEL_DETECTOR", "auto"))
    except Exception as e:                                       # noqa: BLE001 - report, never fake a result
        # Without the trained models there is no honest video/image/voice verdict to give, so the API stays up
        # in a degraded state: /health says why and /analyze answers 503 for media. Documents use their own
        # model (sentinel/document.py) and keep working.
        _state["pipeline"] = None
        _state["error"] = f"{type(e).__name__}: {e}"
        log.error("Model loading failed (%s). Media analysis is disabled until this is fixed.", _state["error"])
    yield


app = FastAPI(title="DeepFake-Sentinel", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=os.environ.get("SENTINEL_CORS", "*").split(","),
                   allow_methods=["GET", "POST"], allow_headers=["*"])


@app.get("/health")
def health():
    pipe = _state["pipeline"]
    if pipe is None:
        # Say exactly what still works: documents have their own model.
        return {"status": "degraded", "detail": _state["error"] or "model not loaded",
                "branches": {"visual": False, "pulse": False, "audio": False, "dfdc": False,
                             "document": _text_scorer().available}}
    s = pipe.scorer
    from sentinel import external
    return {"status": "ok", "device": s.device,
            "branches": {"visual": s.has_visual, "pulse": s.has_pulse, "audio": s.has_audio,
                         "dfdc": getattr(s, "has_dfdc", False), "document": _text_scorer().available,
                         "image": bool(getattr(pipe, "image_ai", None) and pipe.image_ai.available)},
            "fusion_calibrated": bool(pipe.fusion and pipe.fusion.fitted),
            "external_detector": "Sightengine (uploads videos)" if external.config() else None,
            "external_usage": external.usage() if external.config() else None}


@app.post("/analyze")
async def analyze(file: UploadFile = File(...), authorization: str | None = Header(default=None)):
    # Only signed-in BioSentinel users may use this server once FIREBASE_PROJECT_ID is set (sentinel/cloud.py).
    from sentinel import cloud
    try:
        await run_in_threadpool(cloud.check_request, authorization)
    except cloud.AuthError as e:
        raise HTTPException(401, str(e)) from e
    except Exception as e:                                       # noqa: BLE001 - cannot reach Google's keys
        log.warning("sign-in check unavailable: %s", e)
        raise HTTPException(503, "The sign-in check is unavailable right now. Try again in a minute.") from e
    pipe = _state["pipeline"]
    ext = Path(file.filename or "").suffix.lower()
    allowed = C.ALLOWED_EXTENSIONS + C.IMAGE_EXTENSIONS + C.AUDIO_EXTENSIONS + C.DOCUMENT_EXTENSIONS
    if ext not in allowed:
        raise HTTPException(400, f"Unsupported file type {ext!r}. Upload {', '.join(allowed)}.")
    if pipe is None and ext not in C.DOCUMENT_EXTENSIONS:
        raise HTTPException(503, f"Model weights are not available: {_state['error']}")
    limit = C.MAX_UPLOAD_MB * 1024 * 1024
    tmp = tempfile.NamedTemporaryFile(suffix=ext, delete=False)      # server-chosen name only
    try:
        size = 0
        with tmp:
            while chunk := await file.read(_CHUNK):
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, f"File larger than {C.MAX_UPLOAD_MB} MB.")
                tmp.write(chunk)

        def run():
            with _gpu_lock:
                if ext in C.DOCUMENT_EXTENSIONS:
                    from sentinel.document import analyze_document
                    return analyze_document(tmp.name, _text_scorer())
                if ext in C.IMAGE_EXTENSIONS:
                    return pipe.analyze_image(tmp.name)
                if ext in C.AUDIO_EXTENSIONS:
                    return pipe.analyze_audio(tmp.name)
                return pipe.analyze(tmp.name)

        from sentinel.document import DocumentError
        from sentinel.pipeline import InputError
        try:
            report = await run_in_threadpool(run)
            from sentinel.resolve import resolve
            from sentinel.summary import build_result
            resolve(report)                                      # always "fake" or "real" when anything was scored
            try:
                report["result"] = build_result(report)          # what the app shows people
            except Exception:                                    # noqa: BLE001 - the app falls back to verdict
                log.exception("could not build the plain-language result")
            _log_result(file.filename, report)
            return report
        except (InputError, DocumentError) as e:
            raise HTTPException(400, str(e)) from e
        except NoFaceError as e:
            raise HTTPException(422, f"No usable face found: {e}") from e
        except HTTPException:
            raise
        except Exception:                                            # noqa: BLE001
            log.exception("analysis failed")
            raise HTTPException(500, "Analysis failed. See server logs.")
    finally:
        Path(tmp.name).unlink(missing_ok=True)
