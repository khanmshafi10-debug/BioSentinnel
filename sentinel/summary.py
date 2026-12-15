"""Plain-language result for people, built from a full analysis report.

The app shows ``report["result"]``; the technical report stays available for logs and debugging. Nothing here
changes a verdict: it only explains it (sentinel/resolve.py settles close calls before this runs).

    {"label": "ai" | "real" | "none",      # "none" only when there was nothing to check (no or too little text)
     "headline": "Likely AI-generated",
     "ai_score": 0.87,          # 0..1 on one scale for every media type: 0.5 is the decision line
     "confidence": "high" | "medium" | "low" | None,
     "reason": "one sentence",
     "checks": [{"name": "...", "status": "ai" | "real" | "clean" | "note" | "skipped", "detail": "..."}],
     "tips": ["..."]}

Older reports may still carry ``label: "uncertain"`` / ``status: "unsure"``; the app keeps rendering those.
"""
from __future__ import annotations

import math

from . import config as C
from .resolve import image_line

_STEP = {"high": "medium", "medium": "low", "low": "low"}


def _logit(p: float) -> float:
    p = min(max(float(p), 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


def _sig(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


def _mid(fake_at: float, real_at: float) -> float:
    return _sig((_logit(fake_at) + _logit(real_at)) / 2)


def _centred(p: float | None, line: float | None) -> float | None:
    """Re-express ``p`` so that its decision line sits at 0.5 (a 0.9 voice score under a 0.998 line is "real")."""
    if p is None:
        return None
    if line is None or not 0 < line < 1:
        return round(float(p), 4)
    return round(_sig(_logit(p) - _logit(line)), 4)


def _confidence(score: float | None) -> str | None:
    """From the centred score: far from the line is high confidence, close to it is low."""
    if score is None:
        return None
    d = abs(_logit(score))
    return "high" if d >= 2.2 else "medium" if d >= 0.85 else "low"


def _pct(p: float | None) -> str:
    return "n/a" if p is None else f"{round(100 * p)}%"


def _lean(p: float | None, fake_at: float = 0.5, real_at: float = 0.5,
          line: float | None = None) -> tuple[str, bool]:
    """("ai" | "real" | "skipped", strong): which side of the line a check falls on, and whether it is clear."""
    if p is None:
        return "skipped", False
    line = _mid(fake_at, real_at) if line is None else line
    if p >= line:
        return "ai", p >= fake_at
    return "real", p <= real_at


def _say(status: str, strong: bool, words: tuple[str, str, str, str]) -> str:
    """words = (clear AI, slight AI, clear real, mostly real)."""
    if status == "ai":
        return words[0] if strong else words[1]
    return words[2] if strong else words[3]


def _label_check(r: dict) -> dict:
    prov = r.get("provenance") or {}
    st = prov.get("status")
    if st == "ai":
        c2 = prov.get("c2pa") or {}
        tools = ", ".join(c2.get("generators") or []) or c2.get("signed_by")
        return {"name": "Built-in AI label", "status": "ai",
                "detail": f"Found{f' (made with {tools})' if tools else ''}: the file says it was made with AI."}
    if st == "camera":
        return {"name": "Built-in AI label", "status": "clean",
                "detail": "None. The file says it came from a camera (a hint, not proof)."}
    if st == "synthetic":
        return {"name": "Built-in AI label", "status": "ai", "detail": "The file says it is computer-generated."}
    return {"name": "Built-in AI label", "status": "clean",
            "detail": "None found. Most apps remove these labels, so the other checks decide."}


def _quality_check(r: dict) -> dict | None:
    q = r.get("quality") or {}
    if not q.get("checked"):
        return None
    if q.get("low_quality") or (r.get("verdict_source") in ("quality", "codec")):
        return {"name": "File quality", "status": "note",
                "detail": "Low quality or heavily compressed, which can hide some signs."}
    return {"name": "File quality", "status": "real", "detail": "Good enough to analyse."}


def _ext_check(ext: dict) -> dict | None:
    if not ext.get("enabled") or not ext.get("ok") or ext.get("p_fake") is None:
        return None
    p = float(ext["p_fake"])
    st, strong = _lean(p, C.EXT_FAKE, C.EXT_REAL, line=0.5)
    words = _say(st, strong, ("Looks AI-made", "Slight signs of AI", "Looks authentic", "Mostly authentic"))
    return {"name": "Second AI check", "status": st, "detail": f"{words} ({_pct(p)} AI)."}


def _score(r: dict) -> float | None:
    """The evidence behind the verdict, on one 0..1 scale with 0.5 = decision line."""
    media, source = r.get("media", "video"), r.get("verdict_source")
    ext, img = r.get("external") or {}, r.get("image_model") or {}
    if r.get("tie_break") and r.get("tie_break_score") is not None:
        return float(r["tie_break_score"])
    if source == "provenance":
        return 0.99
    if source == "external" and ext.get("p_fake") is not None:
        return _centred(float(ext["p_fake"]), 0.5)
    if img.get("available") and media in ("image", "video") and source in ("image_model", "disagree", "external"):
        return _centred(img["p_fake"], image_line(img))
    if media == "audio":
        return _centred(r.get("p_fake"), r.get("threshold"))
    if media == "document":
        return _centred(r.get("p_fake"), 0.5)
    if r.get("p_fake") is not None and r.get("threshold") is not None:
        return _centred(r["p_fake"], r["threshold"])
    return None


def _checks(r: dict, tips: list[str]) -> list[dict]:
    media, verdict = r.get("media", "video"), r.get("verdict")
    img = r.get("image_model") or {}
    checks: list[dict] = [_label_check(r)]
    if media == "image" or (media == "video" and img.get("available")):
        if img.get("available"):
            p = img["p_fake"]
            st, strong = _lean(p, img.get("fake_at", 0.8), img.get("real_at", 0.2), line=image_line(img))
            words = _say(st, strong, ("Looks AI-generated", "Slight signs of AI generation",
                                      "Looks like a real photo", "Mostly looks like a real photo"))
            if media == "video":
                words += f" across {img.get('frames', 0)} frames"
            checks.append({"name": "AI-image scan", "status": st, "detail": f"{words} ({_pct(p)} AI)."})
        elif media == "image":
            checks.append({"name": "AI-image scan", "status": "skipped", "detail": "Not available right now."})
    if media == "video":
        b = r.get("branches") or {}
        if (b.get("visual") or {}).get("available"):
            names = (("visual", "Face & movement"), ("pulse", "Heartbeat in the skin"), ("audio", "Voice"))
            for key, name in names:
                br = b.get(key) or {}
                if not br.get("available"):
                    checks.append({"name": name, "status": "skipped", "detail": "Not available for this clip."})
                    continue
                st, strong = _lean(br.get("p_fake"), 0.6, 0.4)
                if st == "skipped":
                    checks.append({"name": name, "status": "skipped", "detail": "Not available for this clip."})
                    continue
                detail = _say(st, strong, ("Shows signs of manipulation", "Slight signs of manipulation",
                                           "Looks natural", "Mostly natural"))
                if key == "pulse" and (br.get("bpm") or (r.get("pulse") or {}).get("bpm")):
                    detail += f" (pulse about {round(br.get('bpm') or r['pulse']['bpm'])} bpm)"
                checks.append({"name": name, "status": st, "detail": detail + "."})
            d = b.get("dfdc") or {}
            if d.get("available") and d.get("p_fake") is not None:
                st, strong = _lean(d["p_fake"], C.DFDC_VETO, 0.3, line=0.5)
                checks.append({"name": "Face-swap check", "status": st,
                               "detail": _say(st, strong, ("Signs of a swapped face", "Slight signs of a swapped face",
                                                           "No face swap found", "No clear face swap")) + "."})
        else:
            checks.append({"name": "Face analysis", "status": "skipped",
                           "detail": "No clear face, so the face, heartbeat and voice checks did not run."})
            tips.append("For the strongest deepfake check, use a 5–30 s clip where one face is clearly visible.")
    if media == "audio":
        st = {"fake": "ai", "real": "real"}.get(verdict, "skipped")
        checks.append({"name": "Voice analysis", "status": st,
                       "detail": {"ai": "Sounds synthetic.", "real": "Sounds like a real voice.",
                                  "skipped": "Could not be checked."}[st]})
        if r.get("segments"):
            checks.append({"name": "Suspicious moments", "status": "ai",
                           "detail": f"{len(r['segments'])} part(s) of the recording sound synthetic."})
    if media == "document":
        d = r.get("document") or {}
        p = r.get("p_fake")
        if p is not None:
            st, strong = _lean(p, 0.8, 0.2)
            share = (f" ({round(100 * d['ai_share'])}% of passages look AI-written)."
                     if d.get("ai_share") is not None else ".")
            checks.append({"name": "Writing style", "status": st,
                           "detail": _say(st, strong, ("Reads like AI-written text", "Leans towards AI writing",
                                                       "Reads like human writing", "Leans towards human writing"))
                           + share})
        strong_signals = [s for s in d.get("signals") or [] if s.get("strength") == "strong"]
        checks.append({"name": "AI leftovers", "status": "ai" if strong_signals else "clean",
                       "detail": strong_signals[0]["detail"] if strong_signals
                       else "No chatbot phrases or hidden markers found."})
    ec = _ext_check(r.get("external") or {})
    if ec:
        checks.append(ec)
    qc = _quality_check(r)
    if qc and media != "document":
        checks.append(qc)
    return checks


def build_result(r: dict) -> dict:
    media = r.get("media", "video")
    verdict, source = r.get("verdict"), r.get("verdict_source")
    qual = r.get("quality") or {}
    tie = bool(r.get("tie_break"))
    tips: list[str] = []
    checks = _checks(r, tips)
    score = _score(r)

    # ---- confidence ----
    conf = "high" if source == "provenance" else _confidence(score)
    if conf and (qual.get("low_quality") and source != "provenance"):
        conf = _STEP[conf]
    if conf == "high" and media == "video" and source in ("image_model", "models"):
        # image model: calibrated on photos, video compression hides traces; face models: calibrated on only
        # 30 real clips and known to miss some generators (README). Neither earns "high" on its own.
        conf = "medium"
    if tie:
        conf = "low"

    # ---- headline and reason ----
    kind = {"image": "image", "audio": "recording", "document": "text"}.get(media, "video")
    words = (r.get("document") or {}).get("words") if media == "document" else None
    if verdict == "fake":
        label = "ai"
        if source == "provenance":
            headline, reason = "AI-generated", "The file carries a built-in label saying it was made with AI."
        else:
            headline = {"document": "Likely AI-written", "audio": "Likely AI voice",
                        "image": "Likely AI-generated"}.get(
                media, "Likely deepfake" if source in ("models", "dfdc_veto") else "Likely AI-generated")
            if tie:
                reason = {"dfdc_veto": "Our face-swap check found signs of a swapped face, even though the other "
                                       "checks looked natural.",
                          "disagree": f"Our checks did not fully agree, but together they point to AI in this {kind}.",
                          "quality": f"This {kind} is heavily compressed, which hides detail, but the signs we "
                                     "could see point to AI.",
                          "codec": "This audio format hides some detail, but what we could check sounds synthetic.",
                          "length": "The text is short, but its writing style points to AI.",
                          }.get(source, f"The signs in this {kind} are faint, but they point to AI.")
            else:
                reason = {"models": {"document": "The writing shows clear signs of being produced by an AI tool.",
                                     "audio": "Our voice check found clear signs that this voice is synthetic.",
                                     }.get(media, f"Our models found clear signs of manipulation in this {kind}."),
                          "image_model": f"Our AI-image scan found clear signs that this {kind} was generated.",
                          "external": f"Our AI checks found clear signs that this {kind} was generated.",
                          "text_artifacts": "The text contains leftovers that only AI chat tools produce."}.get(
                    source, f"Our checks found clear signs of AI in this {kind}.")
    elif verdict == "real":
        label = "real"
        headline = {"document": "Likely human-written", "audio": "Likely a real voice"}.get(
            media, "Looks real" if conf == "high" else "Likely real")
        if tie:
            reason = {"disagree": f"Our checks did not fully agree, but together they point to a real {kind}.",
                      "quality": f"We found no clear signs of AI, but this {kind} is heavily compressed, which "
                                 "can hide them.",
                      "codec": "This audio format hides some detail; what we could check sounds like a real voice.",
                      "length": "The text is short, but its writing style points to a person.",
                      }.get(source, f"We found only faint signs of AI, and on balance this {kind} looks real.")
        else:
            reason = f"No signs of AI or manipulation were found in this {kind}."
    elif verdict == "no_text":
        label, headline, reason, conf = "none", "No text found", "We could not read any text in this file.", None
        tips.append("Scanned pages are pictures of text: upload them as images to check them for AI generation.")
    elif verdict == "no_verdict" and source == "length":
        label, headline, conf = "none", "Text too short", None
        reason = f"We need at least 20 words to judge writing{f'; this file has {words}' if words else ''}."
        tips.append("Paste or upload a longer piece of the text.")
    elif verdict == "uncertain":                                # older reports only
        label, headline, conf = "uncertain", "Can't tell for sure", "low"
        reason = f"The signs in this {kind} point both ways."
    else:
        label, headline, conf = "none", "Could not check this file", None
        reason = f"None of our checks could run on this {kind}. Try another copy of the file."

    if tie and verdict in ("fake", "real"):
        tips.append("This was a close call. The original, uncompressed file gives a clearer answer.")
    if (source in ("quality",) or qual.get("low_quality")) and verdict in ("fake", "real"):
        tips.append("Try the original file: messaging apps compress media and remove the traces we look for.")
    if source == "codec":
        tips.append("Upload a WAV or M4A version of the recording if you have one.")
    if media == "document" and source == "length" and verdict in ("fake", "real"):
        tips.append("Longer texts (80 words or more) give a more reliable answer.")
    return {"label": label, "headline": headline, "ai_score": score, "confidence": conf, "reason": reason,
            "checks": checks, "tips": list(dict.fromkeys(tips))}
