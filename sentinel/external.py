"""Optional external detector: Sightengine's AI-generated-video and deepfake models (opt-in, paid/free-tier API).

Enabled only when ``SIGHTENGINE_API_USER`` and ``SIGHTENGINE_API_SECRET`` are set (environment or a ``.env``
file in the project root - see ``.env.example``).  When enabled, **every analysed video is uploaded to
sightengine.com**; the report says so.

Models (``SIGHTENGINE_MODELS``, default ``genai,deepfake``):

* ``genai``    - is the video AI-generated (Sora/Veo/Runway-style)?  Works on any scene, faces not needed.
* ``deepfake`` - has a face been swapped / AI-modified?  May not be included in the free plan; if the API
  refuses it the call is retried with ``genai`` alone.

API: ``POST https://api.sightengine.com/1.0/video/check-sync.json`` (synchronous, videos < 1 min), multipart field
``media``, credentials as form fields; per-frame scores in ``data.frames[].type.{ai_generated,deepfake}``.

**Free plan:** Sightengine's free plan has no video analysis (the API answers "Feature not available on the free
plan"), but its image check works.  ``SIGHTENGINE_MODE=auto`` (default) therefore falls back to sending
``SIGHTENGINE_FRAMES`` (default 3) evenly spaced frames as JPEG images to ``/1.0/check.json``.  Measured cost on
the free plan: 5 operations per frame for ``genai``, 10 with ``genai,deepfake`` - i.e. 30 operations per video
with the defaults (free plan: 2,000/month, 500/day).
"""
from __future__ import annotations

import os
from pathlib import Path

import numpy as np

SYNC_URL = "https://api.sightengine.com/1.0/video/check-sync.json"
IMAGE_URL = "https://api.sightengine.com/1.0/check.json"
_ROOT = Path(__file__).resolve().parents[1]
_VIDEO_UNAVAILABLE = {"flag": False}          # remembered per process once the plan refuses video analysis


def _dotenv() -> dict[str, str]:
    f = _ROOT / ".env"
    out: dict[str, str] = {}
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def config() -> dict | None:
    """Credentials and options, or ``None`` when the external detector is not configured."""
    env = {**_dotenv(), **{k: v for k, v in os.environ.items() if k.startswith("SIGHTENGINE_")}}
    user, secret = env.get("SIGHTENGINE_API_USER", ""), env.get("SIGHTENGINE_API_SECRET", "")
    if not user or not secret:
        return None
    models = [m.strip() for m in env.get("SIGHTENGINE_MODELS", "genai,deepfake").split(",") if m.strip()]
    return {"api_user": user, "api_secret": secret, "models": models or ["genai"],
            "interval": env.get("SIGHTENGINE_INTERVAL", "1"),
            "mode": env.get("SIGHTENGINE_MODE", "auto").lower(),
            "frames": max(1, int(env.get("SIGHTENGINE_FRAMES", "3") or 3))}


def _error_text(body: dict) -> str:
    err = body.get("error") or {}
    return (err.get("message", str(body)) if isinstance(err, dict) else str(err))[:300]


def _plan_lacks_video(msg: str) -> bool:
    m = msg.lower()
    return "video analysis" in m or "not available on the free plan" in m


def extract_frames(path: str | Path, n: int) -> list[bytes]:
    """``n`` evenly spaced frames (skipping the first/last 10 %) as JPEG q95 bytes."""
    import cv2
    cap = cv2.VideoCapture(str(path))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
    idx = np.linspace(0.1 * total, 0.9 * total, n).astype(int) if total else np.zeros(n, int)
    out = []
    for i in idx:
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(i))
        ok, frame = cap.read()
        if ok:
            out.append(cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 95])[1].tobytes())
    cap.release()
    return out


def _analyze_frames(path, cfg: dict, post, timeout: float, result: dict) -> dict:
    """Free-plan route: score individual frames with the image endpoint and combine them like video frames."""
    jpgs = extract_frames(path, cfg["frames"])
    if not jpgs:
        return {**result, "ok": False, "error": "could not read frames from the video"}
    models, frames, ops = list(cfg["models"]), [], 0
    for k, jpg in enumerate(jpgs):
        for attempt in range(2):
            try:
                body = post(IMAGE_URL, files={"media": (f"frame{k}.jpg", jpg, "image/jpeg")}, timeout=timeout,
                            data={"models": ",".join(models), "api_user": cfg["api_user"],
                                  "api_secret": cfg["api_secret"]}).json()
            except Exception as e:                                   # noqa: BLE001
                return {**result, "ok": False, "error": f"{type(e).__name__}: {e}"[:300]}
            if body.get("status") == "success":
                frames.append({"info": {"position": k}, "type": body.get("type", {})})
                ops += int((body.get("request") or {}).get("operations") or 0)
                break
            msg = _error_text(body)
            if attempt == 0 and "deepfake" in models and "genai" in models:
                models = ["genai"]
                result["note"] = f"deepfake model refused ({msg}); used genai only"
                continue
            return {**result, "ok": False, "error": msg}
    return {**result, "ok": True, "route": f"{len(frames)} frames via image API (plan has no video analysis)",
            "models": models, **summarise({"data": {"frames": frames}}), "operations": ops}


# ------------------------------------------------------------------------------------------- quota guard
# Free plan: 500 operations/day, 2,000/month.  Measured cost per frame on the image API: 5 per model.
OPS_PER_FRAME = {"genai": 5, "deepfake": 5}
_USAGE_LOCK = __import__("threading").Lock()


def _usage_file() -> Path:
    return _ROOT / "logs" / "sightengine_usage.json"


def usage() -> dict:
    """Operations spent by THIS app today and this month (calls made elsewhere are not counted)."""
    import json
    import time
    today, month = time.strftime("%Y-%m-%d"), time.strftime("%Y-%m")
    try:
        u = json.loads(_usage_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        u = {}
    day_ops = int(u.get("day_ops", 0)) if u.get("date") == today else 0
    month_ops = int(u.get("month_ops", 0)) if u.get("month") == month else 0
    env = {**_dotenv(), **os.environ}
    return {"date": today, "day_ops": day_ops, "month": month, "month_ops": month_ops,
            "day_limit": int(env.get("SIGHTENGINE_DAILY_LIMIT", 500)),
            "month_limit": int(env.get("SIGHTENGINE_MONTHLY_LIMIT", 2000))}


def _usage_add(ops: int) -> None:
    import json
    with _USAGE_LOCK:
        u = usage()
        u["day_ops"] += int(ops)
        u["month_ops"] += int(ops)
        f = _usage_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({k: u[k] for k in ("date", "day_ops", "month", "month_ops")}), encoding="utf-8")


def estimate_ops(cfg: dict) -> int:
    return cfg["frames"] * sum(OPS_PER_FRAME.get(m, 5) for m in cfg["models"])


def _quota_block(cfg: dict) -> str | None:
    u, need = usage(), estimate_ops(cfg)
    if u["day_ops"] + need > u["day_limit"]:
        return (f"quota guard: daily operation limit would be exceeded ({u['day_ops']} used + {need} needed > "
                f"{u['day_limit']}); skipped to avoid a failed call. Resets tomorrow.")
    if u["month_ops"] + need > u["month_limit"]:
        return (f"quota guard: monthly operation limit would be exceeded ({u['month_ops']} used + {need} needed > "
                f"{u['month_limit']}); skipped.")
    return None


def summarise(resp: dict) -> dict:
    """Per-frame scores -> video-level scores.  Video score = mean of the frames (also report the max)."""
    frames = (resp.get("data") or {}).get("frames") or []
    out: dict = {"frames": len(frames)}
    for key, name in (("ai_generated", "genai"), ("deepfake", "deepfake")):
        vals = [float(f["type"][key]) for f in frames if isinstance(f.get("type"), dict) and key in f["type"]]
        if vals:
            out[name] = {"mean": round(float(np.mean(vals)), 4), "max": round(float(np.max(vals)), 4),
                         "n": len(vals)}
    scores = [out[m]["mean"] for m in ("genai", "deepfake") if m in out]
    out["p_fake"] = max(scores) if scores else None
    out["deepfake_checked"] = "deepfake" in out
    return out


def analyze(path: str | Path, timeout: float = 120.0, _post=None) -> dict:
    """Send the video to Sightengine.  Never raises: problems come back as ``{"ok": False, "error": ...}``."""
    cfg = config()
    if cfg is None:
        return {"enabled": False}
    import requests
    post = _post or requests.post
    blocked = _quota_block(cfg)
    if blocked:
        return {"enabled": True, "provider": "Sightengine", "uploaded": False, "ok": False, "error": blocked,
                "usage": usage()}
    res = _analyze_uncounted(path, cfg, post, timeout)
    if res.get("ok"):
        _usage_add(int(res.get("operations") or estimate_ops(cfg)))
    res["usage"] = usage()
    return res


def analyze_image(path: str | Path, timeout: float = 60.0, _post=None) -> dict:
    """Send one still image to the image API (``genai`` + ``deepfake``); same quota guard as videos."""
    cfg = config()
    if cfg is None:
        return {"enabled": False}
    import requests
    post = _post or requests.post
    cfg = {**cfg, "frames": 1}
    blocked = _quota_block(cfg)
    if blocked:
        return {"enabled": True, "provider": "Sightengine", "uploaded": False, "ok": False, "error": blocked,
                "usage": usage()}
    data = Path(path).read_bytes()
    res = {"enabled": True, "provider": "Sightengine", "uploaded": True}
    models = list(cfg["models"])
    for attempt in range(2):
        try:
            body = post(IMAGE_URL, files={"media": (Path(path).name, data)}, timeout=timeout,
                        data={"models": ",".join(models), "api_user": cfg["api_user"],
                              "api_secret": cfg["api_secret"]}).json()
        except Exception as e:                                       # noqa: BLE001
            return {**res, "ok": False, "error": f"{type(e).__name__}: {e}"[:300], "usage": usage()}
        if body.get("status") == "success":
            out = {**res, "ok": True, "route": "image API", "models": models,
                   **summarise({"data": {"frames": [{"type": body.get("type", {})}]}}),
                   "operations": (body.get("request") or {}).get("operations")}
            _usage_add(int(out["operations"] or estimate_ops(cfg)))
            out["usage"] = usage()
            return out
        msg = _error_text(body)
        if attempt == 0 and "deepfake" in models and "genai" in models:
            models = ["genai"]
            res["note"] = f"deepfake model refused ({msg}); used genai only"
            continue
        return {**res, "ok": False, "error": msg, "usage": usage()}
    return {**res, "ok": False, "error": "unknown"}


def _analyze_uncounted(path, cfg: dict, post, timeout: float) -> dict:
    models = list(cfg["models"])
    result = {"enabled": True, "provider": "Sightengine", "uploaded": True}
    if cfg["mode"] == "frames" or (cfg["mode"] == "auto" and _VIDEO_UNAVAILABLE["flag"]):
        return _analyze_frames(path, cfg, post, timeout, result)
    for attempt in range(2):
        try:
            with open(path, "rb") as fh:
                r = post(SYNC_URL, files={"media": fh}, timeout=timeout,
                         data={"models": ",".join(models), "interval": cfg["interval"],
                               "api_user": cfg["api_user"], "api_secret": cfg["api_secret"]})
            body = r.json()
        except Exception as e:                                       # noqa: BLE001 - network / JSON problems
            return {**result, "ok": False, "error": f"{type(e).__name__}: {e}"[:300]}
        if body.get("status") == "success":
            return {**result, "ok": True, "route": "video API", "models": models, **summarise(body),
                    "operations": (body.get("request") or {}).get("operations")}
        msg = _error_text(body)
        if cfg["mode"] == "auto" and _plan_lacks_video(msg):
            _VIDEO_UNAVAILABLE["flag"] = True                        # don't retry video on every upload
            return _analyze_frames(path, cfg, post, timeout, result)
        if attempt == 0 and "deepfake" in models and "genai" in models:
            models = ["genai"]                                       # plan may not include deepfake: retry
            result["note"] = f"deepfake model refused ({msg}); used genai only"
            continue
        return {**result, "ok": False, "error": msg}
    return {**result, "ok": False, "error": "unknown"}
