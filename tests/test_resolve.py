"""The final answer is always AI-made or real when anything was scored (sentinel/resolve.py + summary.py)."""
from sentinel.resolve import resolve
from sentinel.summary import build_result


def _video(verdict, source, p, threshold=0.4, img=None, ext=None, dfdc=None):
    return {"media": "video", "verdict": verdict, "verdict_source": source, "p_fake": p, "threshold": threshold,
            "provenance": {"status": "none"}, "quality": {"checked": True},
            "image_model": img or {"available": False, "p_fake": None},
            "external": ext or {"enabled": False},
            "branches": {"visual": {"available": True, "p_fake": p}, "pulse": {"available": True, "p_fake": 0.5},
                         "audio": {"available": False},
                         "dfdc": {"available": dfdc is not None, "p_fake": dfdc}}}


def test_close_calls_follow_the_calibrated_line():
    above = resolve(_video("uncertain", "models", 0.45))
    below = resolve(_video("uncertain", "models", 0.35))
    assert above["verdict"] == "fake" and above["tie_break"] and above["verdict_internal"] == "uncertain"
    assert below["verdict"] == "real" and below["tie_break"]


def test_clear_verdicts_are_untouched():
    r = resolve(_video("fake", "models", 0.9))
    assert r["verdict"] == "fake" and r["tie_break"] is False and "verdict_internal" not in r


def test_face_swap_veto_settles_as_ai():
    r = resolve(_video("uncertain", "dfdc_veto", 0.2, dfdc=0.9))
    assert r["verdict"] == "fake"


def test_disagreement_is_weighed_not_skipped():
    img = {"available": True, "p_fake": 0.9, "fake_at": 0.5, "real_at": 0.047, "decide_at": 0.15}
    r = resolve({"media": "image", "verdict": "uncertain", "verdict_source": "disagree", "image_model": img,
                 "external": {"enabled": True, "ok": True, "p_fake": 0.05}, "provenance": {"status": "none"}})
    assert r["verdict"] == "fake"                 # a clear image score outweighs a mild external "real"
    img["p_fake"] = 0.2
    r = resolve({"media": "image", "verdict": "uncertain", "verdict_source": "disagree", "image_model": img,
                 "external": {"enabled": True, "ok": True, "p_fake": 0.02}, "provenance": {"status": "none"}})
    assert r["verdict"] == "real"


def test_faceless_video_and_uncalibrated_voice_get_an_answer():
    img = {"available": True, "p_fake": 0.3, "decide_at": 0.15}
    assert resolve({"media": "video", "verdict": "no_face", "verdict_source": "none", "image_model": img,
                    "provenance": {"status": "none"}})["verdict"] == "fake"
    assert resolve({"media": "audio", "verdict": "uncalibrated", "verdict_source": "models", "p_fake": 0.2,
                    "threshold": None, "provenance": {"status": "none"}})["verdict"] == "real"


def test_short_text_is_scored_but_empty_text_is_not():
    short = resolve({"media": "document", "verdict": "no_verdict", "verdict_source": "length", "p_fake": 0.7,
                     "document": {"words": 40}, "provenance": {"status": "none"}})
    assert short["verdict"] == "fake"
    res = build_result(short)
    assert res["label"] == "ai" and res["confidence"] == "low"
    tiny = resolve({"media": "document", "verdict": "no_verdict", "verdict_source": "length", "p_fake": None,
                    "document": {"words": 9}, "provenance": {"status": "none"}})
    assert tiny["verdict"] == "no_verdict"
    res = build_result(tiny)
    assert res["label"] == "none" and res["headline"] == "Text too short" and "9" in res["reason"]
    empty = resolve({"media": "document", "verdict": "no_text", "verdict_source": "none", "p_fake": None,
                     "document": {"words": 0}, "provenance": {"status": "none"}})
    assert build_result(empty)["headline"] == "No text found"


def test_people_never_see_uncertain():
    img = {"available": True, "p_fake": 0.12, "fake_at": 0.5, "real_at": 0.047, "decide_at": 0.15, "frames": 6}
    r = resolve(_video("uncertain", "models", 0.41, img=img, dfdc=0.55,
                       ext={"enabled": True, "ok": True, "p_fake": 0.5}))
    res = build_result(r)
    assert res["label"] in ("ai", "real") and res["confidence"] == "low"
    assert "Can't tell" not in res["headline"]
    assert all(c["status"] in ("ai", "real", "clean", "note", "skipped") for c in res["checks"]), res["checks"]
    assert any("close call" in t for t in res["tips"])
    assert 0 < res["ai_score"] < 1 and (res["ai_score"] >= 0.5) == (res["label"] == "ai")


def test_voice_close_call_with_a_synthetic_part_is_ai():
    base = {"media": "audio", "verdict": "uncertain", "verdict_source": "models", "p_fake": 0.997,
            "threshold": 0.998, "provenance": {"status": "none"}}
    assert resolve({**base, "segments": []})["verdict"] == "real"
    r = resolve({**base, "segments": [{"start": 1.0, "end": 3.0, "source": "voice", "score": 0.999}]})
    assert r["verdict"] == "fake" and build_result(r)["label"] == "ai"
