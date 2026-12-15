"""External detector (Sightengine) client and verdict rules - all offline, with a fake HTTP layer."""
import pytest

from sentinel import external
from sentinel.pipeline import decide, decide_without_face


class _Resp:
    def __init__(self, body):
        self._body = body

    def json(self):
        return self._body


def _frames(**scores):
    return {"status": "success", "request": {"operations": 6},
            "data": {"frames": [{"info": {"position": i}, "type": dict(scores)} for i in range(3)]}}


@pytest.fixture
def configured(monkeypatch, tmp_path):
    monkeypatch.setattr(external, "_ROOT", tmp_path)                 # ignore any real .env
    monkeypatch.setitem(external._VIDEO_UNAVAILABLE, "flag", False)
    for k in ("SIGHTENGINE_MODE", "SIGHTENGINE_FRAMES", "SIGHTENGINE_MODELS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("SIGHTENGINE_API_USER", "test-user")
    monkeypatch.setenv("SIGHTENGINE_API_SECRET", "test-secret")
    clip = tmp_path / "v.mp4"
    clip.write_bytes(b"\x00" * 64)
    return clip


def test_not_configured_means_nothing_is_uploaded(monkeypatch, tmp_path):
    monkeypatch.setattr(external, "_ROOT", tmp_path)
    monkeypatch.delenv("SIGHTENGINE_API_USER", raising=False)
    monkeypatch.delenv("SIGHTENGINE_API_SECRET", raising=False)

    def boom(*a, **k):
        raise AssertionError("must not call the API")
    assert external.analyze(tmp_path / "x.mp4", _post=boom) == {"enabled": False}


def test_success_summarises_frames(configured):
    sent = {}

    def post(url, files, data, timeout):
        sent.update(url=url, data=data)
        return _Resp(_frames(ai_generated=0.9, deepfake=0.2))
    r = external.analyze(configured, _post=post)
    assert r["ok"] and r["uploaded"] and r["p_fake"] == pytest.approx(0.9)
    assert r["genai"]["n"] == 3 and r["deepfake_checked"] is True
    assert sent["url"] == external.SYNC_URL and sent["data"]["models"] == "genai,deepfake"


def test_refused_deepfake_model_retries_with_genai_only(configured):
    calls = []

    def post(url, files, data, timeout):
        calls.append(data["models"])
        if "deepfake" in data["models"]:
            return _Resp({"status": "failure", "error": {"message": "model not available on your plan"}})
        return _Resp(_frames(ai_generated=0.1))
    r = external.analyze(configured, _post=post)
    assert calls == ["genai,deepfake", "genai"]
    assert r["ok"] and r["deepfake_checked"] is False and "refused" in r["note"]


def test_network_error_is_reported_not_raised(configured):
    def post(*a, **k):
        raise ConnectionError("offline")
    r = external.analyze(configured, _post=post)
    assert r["enabled"] and r["ok"] is False and "offline" in r["error"]


def test_external_verdict_rules():
    # strong external score decides fake even when local models say real
    assert decide("none", 0.30, 0.6, True, ext_p=0.95) == ("fake", "external")
    # medium external score blocks a local "real"
    assert decide("none", 0.30, 0.6, True, ext_p=0.6) == ("uncertain", "external")
    # low external score without the face-swap model cannot confirm anything
    assert decide("none", 0.85, 0.6, True, ext_p=0.05, ext_checks_faces=False) == ("fake", "models")
    assert decide("none", 0.65, 0.6, True, ext_p=0.05, ext_checks_faces=False) == ("uncertain", "models")
    # ... with it: disagreement -> uncertain, undecided -> real
    assert decide("none", 0.85, 0.6, True, ext_p=0.05, ext_checks_faces=True) == ("uncertain", "external")
    assert decide("none", 0.65, 0.6, True, ext_p=0.05, ext_checks_faces=True) == ("real", "external")
    # an embedded AI label still wins over everything
    assert decide("ai", 0.1, 0.6, True, ext_p=0.0, ext_checks_faces=True) == ("fake", "provenance")


def test_verdict_without_face():
    assert decide_without_face("ai", None) == ("fake", "provenance")
    assert decide_without_face("none", None) == ("no_face", "none")
    assert decide_without_face("none", 0.9) == ("fake", "external")
    assert decide_without_face("none", 0.1) == ("real", "external")
    assert decide_without_face("none", 0.5) == ("uncertain", "external")


def test_free_plan_falls_back_to_frames_via_image_api(configured, tmp_path):
    import shutil
    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg not installed")
    from sentinel.synthetic import write_clip
    clip = write_clip(tmp_path / "real.mp4", 6, 25, (320, 240), bpm=70, with_audio=False)
    urls = []

    def post(url, files, data, timeout):
        urls.append(url)
        if url == external.SYNC_URL:
            return _Resp({"status": "failure", "error": {
                "message": "You do not have access to Video Analysis. Feature not available on the free plan."}})
        return _Resp({"status": "success", "request": {"operations": 10},
                      "type": {"ai_generated": 0.97, "deepfake": 0.10}})
    r = external.analyze(clip, _post=post)
    assert r["ok"] and "image API" in r["route"] and r["genai"]["n"] == 3
    assert r["p_fake"] == pytest.approx(0.97) and r["operations"] == 30
    assert urls == [external.SYNC_URL] + [external.IMAGE_URL] * 3
    urls.clear()                                                    # second video: no wasted video attempt
    external.analyze(clip, _post=post)
    assert urls == [external.IMAGE_URL] * 3


def test_quota_guard_skips_call_before_limit_and_counts_usage(configured, monkeypatch):
    monkeypatch.setenv("SIGHTENGINE_DAILY_LIMIT", "50")
    calls = []

    def post(url, files, data, timeout):
        calls.append(url)
        return _Resp(_frames(ai_generated=0.5, deepfake=0.5))
    r = external.analyze(configured, _post=post)                     # video route: 6 ops reported
    assert r["ok"] and external.usage()["day_ops"] == 6
    monkeypatch.setenv("SIGHTENGINE_DAILY_LIMIT", "20")               # next call needs 3 frames x 10 = 30 ops
    calls.clear()
    r = external.analyze(configured, _post=post)
    assert r["ok"] is False and "quota guard" in r["error"] and calls == []
    assert external.usage()["day_ops"] == 6                           # nothing spent


def test_image_route_and_decision(configured, tmp_path):
    import cv2
    import numpy as np
    from sentinel.pipeline import decide_image
    img = tmp_path / "x.jpg"
    cv2.imwrite(str(img), np.full((600, 800, 3), 128, np.uint8))

    def post(url, files, data, timeout):
        assert url == external.IMAGE_URL
        return _Resp({"status": "success", "request": {"operations": 10},
                      "type": {"ai_generated": 0.96, "deepfake": 0.02}})
    r = external.analyze_image(img, _post=post)
    assert r["ok"] and r["route"] == "image API" and r["p_fake"] == pytest.approx(0.96)
    assert external.usage()["day_ops"] == 10
    assert decide_image("none", 0.96, True, False) == ("fake", "external")
    assert decide_image("none", 0.05, True, False) == ("real", "external")
    assert decide_image("none", 0.05, False, False) == ("uncertain", "external")    # face swaps not checked
    assert decide_image("none", 0.05, True, True) == ("uncertain", "quality")       # too small to vouch
    assert decide_image("none", None, True, False) == ("no_verdict", "none")
    assert decide_image("ai", None, False, False) == ("fake", "provenance")
