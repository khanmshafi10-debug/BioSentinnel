"""AI-written document detection: extraction, labels, chatbot phrases, decision policy, API route."""
import io
import zipfile

import pytest

from sentinel import document as D

HUMAN = ("ok so i finally got round to fixing the bike last weekend. the chain kept slipping on the big cog and "
         "i thought it was the derailleur but nope, the cable had stretched a bit. took me about forty minutes with "
         "a video playing on my phone propped against the wall. my neighbour came over halfway through and we ended "
         "up chatting about his allotment for ages so the whole thing took most of saturday morning. ") * 2


class FakeScorer:
    available = True

    def __init__(self, value=0.9):
        self.value = value
        self.calls = 0

    def score(self, passages):
        self.calls += 1
        return [self.value] * len(passages)


def make_pdf(path, text, producer=None):
    """Minimal valid one-page PDF with real text (Helvetica) and optional /Producer."""
    lines = [text[i:i + 90] for i in range(0, len(text), 90)]
    ops = "BT /F1 9 Tf 40 800 Td 11 TL " + " ".join(
        "(" + ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ") '" for ln in lines) + " ET"
    stream = ops.encode("latin-1")
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 842] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    info = b"<< /Producer (%s) >>" % producer.encode() if producer else None
    if info:
        objs.append(info)
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for i, o in enumerate(objs, 1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % i + o + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1))
    for off in offsets:
        out.write(b"%010d 00000 n \n" % off)
    trailer = b"<< /Size %d /Root 1 0 R" % (len(objs) + 1) + (b" /Info %d 0 R" % len(objs) if info else b"") + b" >>"
    out.write(b"trailer\n" + trailer + b"\nstartxref\n%d\n%%%%EOF\n" % xref)
    path.write_bytes(out.getvalue())
    return path


def make_docx(path, text, application="Microsoft Office Word", creator="Sam Lee"):
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    paras = "".join(f'<w:p><w:r><w:t xml:space="preserve">{p}</w:t></w:r></w:p>' for p in text.split(". "))
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", f'<w:document xmlns:w="{w}"><w:body>{paras}</w:body></w:document>')
        z.writestr("docProps/app.xml", '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/'
                                       f'extended-properties"><Application>{application}</Application></Properties>')
        z.writestr("docProps/core.xml", '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/'
                                        '2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/">'
                                        f'<dc:creator>{creator}</dc:creator></cp:coreProperties>')
    return path


def test_extracts_pdf_text_and_metadata(tmp_path):
    pdf = make_pdf(tmp_path / "a.pdf", HUMAN, producer="ChatGPT export")
    doc = D.extract(pdf)
    assert doc["format"] == "pdf" and doc["pages"] == 1
    assert "derailleur" in doc["page_texts"][0]
    assert doc["metadata"]["producer"] == "ChatGPT export"


def test_extracts_docx_text_and_properties(tmp_path):
    docx = make_docx(tmp_path / "a.docx", HUMAN)
    doc = D.extract(docx)
    assert "allotment" in doc["page_texts"][0]
    assert doc["metadata"]["application"] == "Microsoft Office Word"
    assert doc["metadata"]["creator"] == "Sam Lee"


def test_rejects_broken_and_unknown_files(tmp_path):
    bad = tmp_path / "bad.docx"
    bad.write_bytes(b"not a zip")
    with pytest.raises(D.DocumentError):
        D.extract(bad)
    with pytest.raises(D.DocumentError):
        D.extract(tmp_path / "x.rtf")


def test_metadata_label_decides_ai(tmp_path):
    pdf = make_pdf(tmp_path / "label.pdf", HUMAN, producer="Gamma.app AI presentation")
    r = D.analyze_document(pdf, FakeScorer(0.05))
    assert r["media"] == "document"
    assert (r["verdict"], r["verdict_source"]) == ("fake", "provenance")
    assert r["provenance"]["status"] == "ai"


def test_chatbot_phrases_are_strong_evidence(tmp_path):
    txt = tmp_path / "essay.txt"
    txt.write_text("Certainly! Here is a revised version of your essay. " + HUMAN, encoding="utf-8")
    r = D.analyze_document(txt, FakeScorer(0.1))
    assert (r["verdict"], r["verdict_source"]) == ("fake", "text_artifacts")
    assert r["document"]["signals"][0]["name"] == "Chatbot phrases"


def test_classifier_policy_and_passages(tmp_path):
    txt = tmp_path / "note.txt"
    txt.write_text(HUMAN * 6, encoding="utf-8")
    real = D.analyze_document(txt, FakeScorer(0.05))
    assert (real["verdict"], real["verdict_source"]) == ("real", "models")
    assert real["document"]["passages"] and real["document"]["ai_share"] == 0
    fake = D.analyze_document(txt, FakeScorer(0.95))
    assert fake["verdict"] == "fake" and fake["document"]["ai_share"] == 1
    unsure = D.analyze_document(txt, FakeScorer(0.5))
    assert unsure["verdict"] == "uncertain"
    assert any("provisional" in w for w in unsure["warnings"])


def test_short_and_empty_text_get_no_verdict(tmp_path):
    short = tmp_path / "s.txt"
    short.write_text("Just a few words here.", encoding="utf-8")
    scorer = FakeScorer(0.99)
    r = D.analyze_document(short, scorer)
    assert r["verdict"] == "no_verdict" and r["verdict_source"] == "length"
    assert scorer.calls == 0
    empty = tmp_path / "e.txt"
    empty.write_text("   ", encoding="utf-8")
    assert D.analyze_document(empty, scorer)["verdict"] == "no_text"


def test_missing_model_is_reported_not_faked(tmp_path):
    txt = tmp_path / "n.txt"
    txt.write_text(HUMAN * 3, encoding="utf-8")
    r = D.analyze_document(txt, None)
    assert r["verdict"] == "no_verdict" and r["p_fake"] is None
    assert any("not installed" in w for w in r["warnings"])


def test_api_routes_documents(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    import api.main as main

    class Pipe:
        class scorer:
            device, has_visual, has_pulse, has_audio, has_dfdc, meta = "cpu", True, True, True, True, {}
        fusion = None

    monkeypatch.setitem(main._state, "pipeline", Pipe())
    monkeypatch.setitem(main._text, "scorer", FakeScorer(0.92))
    client = TestClient(main.app)
    assert client.get("/health").json()["branches"]["document"] is True
    res = client.post("/analyze", files={"file": ("report.txt", (HUMAN * 3).encode(), "text/plain")})
    assert res.status_code == 200
    assert res.json()["media"] == "document" and res.json()["verdict"] == "fake"
    bad = client.post("/analyze", files={"file": ("x.docx", b"nope", "application/octet-stream")})
    assert bad.status_code == 400
