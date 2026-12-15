"""AI-written document detection (PDF, Word .docx, plain text, Markdown).

Evidence, strongest first:

1. **Embedded labels** - C2PA Content Credentials (some PDF tools sign them) and document metadata that names an
   AI tool (PDF Producer/Creator/XMP, Word ``docProps``: "ChatGPT", "Gamma", "Copilot", "AI generated", ...).
2. **Chatbot leftovers** - phrases pasted straight out of a chat window ("As an AI language model", "Certainly!
   Here is", "Regenerate response", ...).  When present they are near-certain evidence.
3. **AI-text classifier** - ``fakespot-ai/roberta-base-ai-text-detection-v1`` (RoBERTa-base, Apache-2.0) scores
   passages of about 380 words; the document score is the word-weighted mean, and the share of words in passages
   scored >= 0.80 shows mixed documents (part human, part AI).
4. **Weak signals** shown for context only, never decisive: hidden zero-width characters, Markdown left in a PDF or
   Word file, very uniform sentence length.

Limits: classifier scores are probabilities, not proof.  They are unreliable for short texts (< 80 words), for
heavily edited or paraphrased AI text, for non-English text and for very formulaic human writing (legal, forms).
Thresholds are provisional - not calibrated on this project's data - so every report says so.
"""
from __future__ import annotations

import re
import statistics
import threading
import time
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from . import config as C
from .provenance import read_c2pa

MODEL_ID = "fakespot-ai/roberta-base-ai-text-detection-v1"

AI_TOOL_RE = re.compile(
    r"\b(chat ?gpt|openai|gpt-?[345o]\w*|claude|anthropic|gemini|google bard|bard ai|copilot|jasper(?: ai)?|"
    r"writesonic|copy\.ai|rytr|gamma(?:\.app)?|tome\.app|beautiful\.ai|notion ai|quillbot|deepseek|perplexity|"
    r"grok|mistral ai|llama|ai[- ]generated|generated (?:by|with) (?:an? )?ai|written (?:by|with) (?:an? )?ai|"
    r"made with ai|aigc|trainedalgorithmicmedia)\b", re.IGNORECASE)

CHATBOT_PHRASES = [
    r"as an ai(?: language)? model", r"as a large language model", r"i(?:'| a)m an ai(?: assistant)?\b",
    r"i (?:don'?t|do not) have (?:personal )?(?:opinions|feelings|access to real-time)",
    r"as of my (?:last )?(?:knowledge )?(?:update|cutoff|training)", r"my knowledge cutoff",
    r"regenerate response", r"certainly! here(?:'s| is)", r"sure! here(?:'s| is)", r"i hope this helps",
    r"feel free to (?:ask|let me know) if you (?:have|need)", r"here(?:'s| is) a (?:revised|rewritten|polished) version",
    r"\[insert [^\]]{2,40}\]", r"\[your name\]", r"chatgpt said:",
]
_PHRASE_RE = re.compile("|".join(f"(?:{p})" for p in CHATBOT_PHRASES), re.IGNORECASE)
_ZERO_WIDTH_RE = re.compile("[​‌‍⁠⁢⁣]|(?<!^)﻿")
_MARKDOWN_RE = re.compile(r"(?m)(^#{1,4} \S|\*\*[^*\n]{2,60}\*\*|^\s*[-*] \*\*)")
_SENT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])")

CHUNK_WORDS = 380          # ~ 500 RoBERTa tokens for English prose
MAX_CHUNKS = 24            # ~ 9,000 words analysed (the first part of long documents)
MIN_WORDS = 80             # below this the classifier is less reliable: the answer is a low-confidence tie-break
MIN_SCORED_WORDS = 20      # below this nothing is scored ("too short to check")
MAX_PAGES = 200
DOC_FAKE = 0.80            # provisional: document score >= this -> likely AI-written
DOC_REAL = 0.20            # provisional: <= this -> likely human-written
PASSAGE_AI = 0.80          # a passage counts as AI-written for the "AI share"


class DocumentError(ValueError):
    """The file cannot be read as a document (shown to the user as is)."""


# --------------------------------------------------------------------------------------------- extraction
def _clean(s: str | None) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def extract_pdf(path: Path) -> dict:
    try:
        from pypdf import PdfReader
    except ImportError as e:                       # pragma: no cover - dependency documented in requirements
        raise DocumentError("PDF support is not installed on the server (pip install pypdf).") from e
    try:
        reader = PdfReader(str(path))
    except Exception as e:                         # noqa: BLE001 - any parser failure
        raise DocumentError("This PDF could not be read. It may be damaged.") from e
    encrypted = bool(reader.is_encrypted)
    if encrypted:
        try:
            if not reader.decrypt(""):
                raise DocumentError("This PDF is password-protected. Remove the password and try again.")
        except DocumentError:
            raise
        except Exception as e:                     # noqa: BLE001
            raise DocumentError("This PDF is password-protected. Remove the password and try again.") from e
    pages, empty = [], 0
    for i, page in enumerate(reader.pages):
        if i >= MAX_PAGES:
            break
        try:
            t = page.extract_text() or ""
        except Exception:                          # noqa: BLE001 - one bad page should not fail the file
            t = ""
        if len(t.strip()) < 20:
            empty += 1
        pages.append(t)
    meta = {}
    try:
        info = reader.metadata or {}
        for key in ("/Producer", "/Creator", "/Author", "/Title", "/Subject", "/Keywords"):
            if info.get(key):
                meta[key.strip("/").lower()] = _clean(info.get(key))[:200]
    except Exception:                              # noqa: BLE001
        pass
    xmp = ""
    try:
        if reader.xmp_metadata is not None:
            xmp = reader.xmp_metadata.stream.get_data().decode("utf-8", "replace")
    except Exception:                              # noqa: BLE001
        pass
    return {"format": "pdf", "pages": len(reader.pages), "page_texts": pages, "metadata": meta, "xmp": xmp,
            "encrypted": encrypted, "pages_without_text": empty}


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def extract_docx(path: Path) -> dict:
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile as e:
        raise DocumentError("This Word file could not be opened. Save it as .docx and try again.") from e
    with z:
        names = set(z.namelist())
        if "word/document.xml" not in names:
            raise DocumentError("This is not a Word .docx document.")
        try:
            root = ET.fromstring(z.read("word/document.xml"))
        except ET.ParseError as e:
            raise DocumentError("This Word file is damaged.") from e
        paras = []
        for p in root.iter(f"{_W}p"):
            parts = []
            for node in p.iter():
                if node.tag == f"{_W}t" and node.text:
                    parts.append(node.text)
                elif node.tag in (f"{_W}tab",):
                    parts.append("\t")
                elif node.tag in (f"{_W}br", f"{_W}cr"):
                    parts.append("\n")
            paras.append("".join(parts))
        meta: dict[str, str] = {}
        for part in ("docProps/core.xml", "docProps/app.xml", "docProps/custom.xml"):
            if part not in names:
                continue
            try:
                for node in ET.fromstring(z.read(part)).iter():
                    tag = node.tag.rsplit("}", 1)[-1]
                    if part.endswith("custom.xml") and tag == "property":
                        val = "".join(node.itertext())
                        meta[f"custom:{node.get('name', '')}"[:60]] = _clean(val)[:200]
                    elif node.text and node.text.strip() and tag in (
                            "creator", "lastModifiedBy", "title", "subject", "keywords", "description",
                            "Application", "Company", "AppVersion", "category"):
                        meta[tag.lower()] = _clean(node.text)[:200]
            except ET.ParseError:
                continue
    text = "\n".join(paras)
    return {"format": "docx", "pages": None, "page_texts": [text], "metadata": meta, "xmp": "",
            "encrypted": False, "pages_without_text": 0}


def extract_text_file(path: Path) -> dict:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp1252"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("utf-8", "replace")
    if "\x00" in text[:2000]:
        raise DocumentError("This file is not plain text.")
    return {"format": path.suffix.lower().lstrip("."), "pages": None, "page_texts": [text], "metadata": {},
            "xmp": "", "encrypted": False, "pages_without_text": 0}


def extract(path: str | Path) -> dict:
    p = Path(path)
    ext = p.suffix.lower()
    if ext == ".pdf":
        return extract_pdf(p)
    if ext == ".docx":
        return extract_docx(p)
    if ext in (".txt", ".md"):
        return extract_text_file(p)
    raise DocumentError(f"Unsupported document type {ext!r}. Use {', '.join(C.DOCUMENT_EXTENSIONS)}.")


# --------------------------------------------------------------------------------------------- evidence
def document_provenance(path: Path, doc: dict) -> dict:
    """Labels the document carries about its own origin."""
    evidence, hits = [], []
    c2 = read_c2pa(path) if doc["format"] == "pdf" else None
    if c2 and c2.get("ai_generated"):
        evidence.append({"source": "C2PA Content Credentials", "strength": "strong",
                         "detail": f"generated with AI; signed by {c2.get('signed_by') or 'unknown'}; "
                                   f"signature {c2.get('validation_state') or 'unknown'}"})
    for key, value in doc["metadata"].items():
        m = AI_TOOL_RE.search(value) or (AI_TOOL_RE.search(key) if key.startswith("custom:") else None)
        if m:
            hits.append(f"{key} = {value[:80]}")
    for m in AI_TOOL_RE.finditer(doc.get("xmp") or ""):
        hits.append(f"XMP mentions '{m.group(0)}'")
        break
    if hits:
        evidence.append({"source": "document metadata", "strength": "medium (unsigned)", "detail": "; ".join(hits[:5])})
    status = "ai" if evidence else "none"
    summary = ("The document itself names an AI tool or carries an AI-generation label." if evidence else
               "No AI label in the document metadata. This does NOT mean a person wrote it: most AI text is "
               "copied into a normal editor, which adds no label.")
    return {"status": status, "summary": summary, "evidence": evidence, "c2pa": c2, "metadata_hits": hits,
            "watermark": {}}


def text_signals(text: str, fmt: str) -> list[dict]:
    """Leftover chatbot phrases (strong) and context-only stylistic signals (weak)."""
    signals = []
    phrases = sorted({m.group(0).strip() for m in _PHRASE_RE.finditer(text)}, key=str.lower)
    if phrases:
        signals.append({"name": "Chatbot phrases", "strength": "strong",
                        "detail": "Text copied from a chat assistant: " + "; ".join(f"“{p}”" for p in phrases[:4])})
    zw = len(_ZERO_WIDTH_RE.findall(text))
    if zw >= 3:
        signals.append({"name": "Hidden characters", "strength": "weak",
                        "detail": f"{zw} invisible zero-width characters. Some AI tools and copy-paste paths leave them."})
    if fmt in ("pdf", "docx") and len(_MARKDOWN_RE.findall(text)) >= 3:
        signals.append({"name": "Markdown leftovers", "strength": "weak",
                        "detail": "**bold** or ### heading marks in a formatted document, typical of pasted chatbot output."})
    sents = [s for s in _SENT_RE.split(text) if len(s.split()) >= 3]
    if len(sents) >= 12:
        lens = [len(s.split()) for s in sents]
        cv = statistics.pstdev(lens) / max(1e-9, statistics.mean(lens))
        if cv < 0.35:
            signals.append({"name": "Uniform sentences", "strength": "weak",
                            "detail": f"Sentence length varies little (variation {cv:.2f}). Human writing usually varies more."})
    return signals


def chunk_words(text: str, size: int = CHUNK_WORDS, limit: int = MAX_CHUNKS) -> list[list[str]]:
    words = text.split()
    return [words[i:i + size] for i in range(0, len(words), size)][:limit]


# --------------------------------------------------------------------------------------------- classifier
class TextScorer:
    """Lazy-loaded RoBERTa AI-text classifier.  ``score`` returns P(AI-written) per passage."""

    def __init__(self, weights_dir: str | Path = "weights_text", device: str | None = None):
        self.weights_dir = Path(weights_dir)
        self.device_pref = device
        self._model = None
        self._tok = None
        self._ai_index = 1
        self._lock = threading.Lock()
        self.error: str | None = None

    @property
    def available(self) -> bool:
        if self._model is not None:
            return True
        if not (self.weights_dir / "config.json").exists():
            return False
        try:
            import transformers  # noqa: F401
        except ImportError:
            return False
        return True

    def _load(self):
        with self._lock:
            if self._model is not None:
                return
            import torch
            from transformers import AutoModelForSequenceClassification, AutoTokenizer
            device = self.device_pref or ("cuda" if torch.cuda.is_available() else "cpu")
            self._tok = AutoTokenizer.from_pretrained(self.weights_dir)
            model = AutoModelForSequenceClassification.from_pretrained(self.weights_dir)
            labels = {int(k): str(v).lower() for k, v in (model.config.id2label or {}).items()}
            ai = [i for i, name in labels.items() if any(w in name for w in ("ai", "fake", "machine", "generated"))]
            self._ai_index = ai[0] if ai else 1
            self._model = model.to(device).eval()
            self.device = device

    def score(self, passages: list[str]) -> list[float]:
        if not passages:
            return []
        self._load()
        import torch
        out: list[float] = []
        with torch.inference_mode():
            for i in range(0, len(passages), 8):
                batch = self._tok(passages[i:i + 8], truncation=True, max_length=512, padding=True,
                                  return_tensors="pt").to(self._model.device)
                probs = torch.softmax(self._model(**batch).logits.float(), dim=-1)[:, self._ai_index]
                out.extend(float(p) for p in probs.cpu())
        return out


# --------------------------------------------------------------------------------------------- decision
def decide_document(prov_status: str, strong_signal: bool, p_fake: float | None, words: int) -> tuple[str, str]:
    if prov_status == "ai":
        return "fake", "provenance"
    if strong_signal:
        return "fake", "text_artifacts"
    if words == 0:
        return "no_text", "none"
    if words < MIN_WORDS:
        return "no_verdict", "length"
    if p_fake is None:
        return "no_verdict", "none"
    if p_fake >= DOC_FAKE:
        return "fake", "models"
    if p_fake <= DOC_REAL:
        return "real", "models"
    return "uncertain", "models"


def analyze_document(path: str | Path, scorer: TextScorer | None) -> dict:
    t_all = time.perf_counter()
    p = Path(path)
    if p.stat().st_size > C.MAX_UPLOAD_MB * 1024 * 1024:
        raise DocumentError(f"File larger than {C.MAX_UPLOAD_MB} MB.")
    timing: dict[str, float] = {}
    t = time.perf_counter()
    doc = extract(p)
    timing["extract"] = time.perf_counter() - t
    full = "\n".join(doc["page_texts"])
    words_all = full.split()
    prov = document_provenance(p, doc)
    signals = text_signals(full, doc["format"])
    strong = any(s["strength"] == "strong" for s in signals)

    # Map each passage back to its first page (PDF) so the app can say where it is.
    page_of_word: list[int] = []
    for i, txt in enumerate(doc["page_texts"]):
        page_of_word.extend([i + 1] * len(txt.split()))
    chunks = chunk_words(full)
    scores: list[float] = []
    model_note = None
    if chunks and len(words_all) >= MIN_SCORED_WORDS and scorer is not None and scorer.available:
        t = time.perf_counter()
        try:
            scores = scorer.score([" ".join(c) for c in chunks])
        except Exception as e:                      # noqa: BLE001 - report instead of failing the whole file
            model_note = f"The AI-text model failed: {type(e).__name__}"
        timing["model"] = time.perf_counter() - t
    elif scorer is None or not scorer.available:
        model_note = "The AI-text model is not installed on the server (weights_text/)."

    analysed = sum(len(c) for c in chunks[:len(scores)])
    p_fake = None
    ai_share = None
    passages = []
    if scores:
        p_fake = sum(s * len(c) for s, c in zip(scores, chunks)) / max(1, analysed)
        ai_share = sum(len(c) for s, c in zip(scores, chunks) if s >= PASSAGE_AI) / max(1, analysed)
        start = 0
        for i, (c, s) in enumerate(zip(chunks, scores)):
            page = page_of_word[start] if doc["format"] == "pdf" and start < len(page_of_word) else None
            passages.append({"index": i + 1, "page": page, "words": len(c), "p_fake": round(s, 4),
                             "preview": " ".join(c[:40])[:260]})
            start += len(c)

    verdict, source = decide_document(prov["status"], strong, p_fake, len(words_all))
    reasons = []
    if len(words_all) == 0:
        reasons.append("no selectable text (scanned pages or images only)")
    elif len(words_all) < MIN_SCORED_WORDS:
        reasons.append(f"only {len(words_all)} words; at least {MIN_SCORED_WORDS} are needed to score the writing")
    elif len(words_all) < MIN_WORDS:
        reasons.append(f"only {len(words_all)} words; the score is less reliable below {MIN_WORDS} words")
    if doc["pages_without_text"] and doc["pages"]:
        reasons.append(f"{doc['pages_without_text']} of {doc['pages']} pages have no selectable text")
    warnings = []
    if model_note:
        warnings.append(model_note)
    if len(words_all) > analysed and scores:
        warnings.append(f"Long document: the first {analysed:,} of {len(words_all):,} words were scored.")
    if source == "models":
        warnings.append("Document thresholds are provisional (AI-written >= 0.80, human-written <= 0.20) and not "
                        "yet calibrated on this project's data. Edited, paraphrased, non-English or very formulaic "
                        "text can be misjudged.")
    if ai_share is not None and 0.15 <= ai_share <= 0.85 and verdict != "fake":
        warnings.append(f"About {round(ai_share * 100)}% of the scored text looks AI-written: the document may "
                        "mix human and AI writing.")
    timing["total"] = time.perf_counter() - t_all
    return {
        "media": "document", "verdict": verdict, "verdict_source": source, "provenance": prov,
        "external": {"enabled": False, "note": "No external detector is used for documents; the text stays on this server."},
        "quality": {"checked": True, "reasons": reasons},
        "p_fake": round(p_fake, 4) if p_fake is not None else None, "threshold": 0.5 if p_fake is not None else None,
        "calibrated": False, "uncertain_band": [DOC_REAL, DOC_FAKE] if p_fake is not None else None,
        "segments": [], "heatmaps": [], "pulse": None, "video": None,
        "document": {
            "format": doc["format"], "pages": doc["pages"], "words": len(words_all), "characters": len(full),
            "analysed_words": analysed, "encrypted": doc["encrypted"], "metadata": doc["metadata"],
            "ai_share": round(ai_share, 4) if ai_share is not None else None, "passages": passages,
            "signals": signals, "model": MODEL_ID if scores else None,
        },
        "timing_sec": {k: round(v, 3) for k, v in timing.items()}, "warnings": warnings,
    }
