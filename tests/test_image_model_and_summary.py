"""Decision rules with the local AI-image model, and the plain-language result shown in the app."""
from sentinel.pipeline import decide_image, decide_pixels, decide_without_face
from sentinel.summary import build_result


def test_label_always_wins():
    assert decide_pixels("ai", (0.01, "real"), None, False) == ("fake", "provenance")


def test_local_model_decides_without_external():
    assert decide_image("none", None, False, False, local=(0.95, "fake")) == ("fake", "image_model")
    assert decide_image("none", None, False, False, local=(0.03, "real")) == ("real", "image_model")
    assert decide_image("none", None, False, False, local=(0.5, "uncertain")) == ("uncertain", "image_model")
    # small images still get a decision (confidence is lowered in the summary instead)
    assert decide_image("none", None, False, True, local=(0.03, "real")) == ("real", "image_model")


def test_external_confirms_or_flags_disagreement():
    assert decide_image("none", 0.95, True, False, local=(0.03, "real")) == ("fake", "external")
    assert decide_image("none", 0.6, True, False, local=(0.03, "real")) == ("uncertain", "disagree")
    assert decide_image("none", 0.05, True, False, local=(0.95, "fake")) == ("uncertain", "disagree")
    assert decide_image("none", 0.05, False, False, local=(0.95, "fake")) == ("fake", "image_model")
    assert decide_image("none", 0.05, True, False, local=(0.5, "uncertain")) == ("real", "external")


def test_faceless_video_uses_frames_model():
    assert decide_without_face("none", None, local=(0.9, "fake")) == ("fake", "image_model")
    assert decide_without_face("none", None, local=(0.05, "real")) == ("real", "image_model")
    assert decide_without_face("none", None) == ("no_face", "none")          # legacy: model not installed


def _img_report(verdict, source, p, prov="none", low=False, ext=None):
    return {"media": "image", "verdict": verdict, "verdict_source": source,
            "provenance": {"status": prov, "c2pa": {"generators": ["Google Gemini"]} if prov == "ai" else None},
            "external": ext or {"enabled": False},
            "quality": {"checked": True, "low_quality": low, "reasons": []},
            "image_model": {"available": True, "p_fake": p, "decision": verdict, "fake_at": 0.8, "real_at": 0.2,
                            "frames": 1}}


def test_summary_is_plain_and_decisive():
    r = build_result(_img_report("fake", "image_model", 0.97))
    assert r["label"] == "ai" and r["headline"] == "Likely AI-generated" and r["confidence"] == "high"
    assert r["ai_score"] > 0.9
    r = build_result(_img_report("real", "image_model", 0.02))
    assert r["label"] == "real" and r["headline"] == "Looks real" and r["ai_score"] < 0.1
    r = build_result(_img_report("real", "image_model", 0.02, low=True))
    assert r["confidence"] == "medium" and any("original file" in t for t in r["tips"])
    r = build_result(_img_report("fake", "provenance", 0.4, prov="ai"))
    assert r["headline"] == "AI-generated" and "Google Gemini" in r["checks"][0]["detail"]
    r = build_result(_img_report("uncertain", "disagree", 0.9, ext={"enabled": True, "ok": True, "p_fake": 0.05}))
    assert r["label"] == "uncertain" and r["confidence"] == "low"
    assert any(c["name"] == "Second AI check" for c in r["checks"])
    text = repr(r)
    for jargon in ("Sightengine", "threshold", "EfficientNet", "C2PA", "logit"):
        assert jargon not in text


def test_voice_score_is_centred_on_its_threshold():
    r = build_result({"media": "audio", "verdict": "real", "verdict_source": "models", "p_fake": 0.9,
                      "threshold": 0.998, "provenance": {"status": "none"}, "quality": {"checked": True},
                      "segments": []})
    assert r["label"] == "real" and r["ai_score"] < 0.5        # 0.9 under a 0.998 line is not "90 % AI"
