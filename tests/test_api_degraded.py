"""When the trained models fail to load, the API must say so - never return made-up verdicts."""
from fastapi.testclient import TestClient

import api.main as main


class FakeTextScorer:
    available = True

    def score(self, passages):
        return [0.9] * len(passages)


TEXT = ("In today's rapidly evolving digital landscape, organizations must leverage innovative strategies to "
        "foster collaboration and drive sustainable growth across every stakeholder group. ") * 6


def test_failed_model_load_leaves_no_fake_pipeline(monkeypatch):
    import sentinel.pipeline as pipeline

    def broken(*args, **kwargs):
        raise FileNotFoundError("weights/visual.pt missing")

    monkeypatch.setattr(pipeline, "SentinelPipeline", broken)
    monkeypatch.setitem(main._text, "scorer", FakeTextScorer())
    with TestClient(main.app) as client:              # runs the real start-up (lifespan)
        assert main._state["pipeline"] is None
        h = client.get("/health").json()
        assert h["status"] == "degraded"
        assert "weights/visual.pt missing" in h["detail"]
        assert h["branches"] == {"visual": False, "pulse": False, "audio": False, "dfdc": False, "document": True}


def test_media_uploads_get_503_but_documents_still_work(monkeypatch):
    monkeypatch.setitem(main._state, "pipeline", None)
    monkeypatch.setitem(main._state, "error", "FileNotFoundError: weights missing")
    monkeypatch.setitem(main._text, "scorer", FakeTextScorer())
    client = TestClient(main.app)
    for name in ("clip.mp4", "photo.jpg", "call.wav"):
        res = client.post("/analyze", files={"file": (name, b"\x00" * 64)})
        assert res.status_code == 503, name
        assert "not available" in res.json()["detail"]
    doc = client.post("/analyze", files={"file": ("memo.txt", TEXT.encode())})
    assert doc.status_code == 200
    assert doc.json()["media"] == "document"
    assert client.post("/analyze", files={"file": ("x.exe", b"MZ")}).status_code == 400


def test_api_source_has_no_hard_coded_results():
    src = open(main.__file__, encoding="utf-8").read()
    assert "Fallback" not in src
    assert '"p_fake": 0.' not in src
