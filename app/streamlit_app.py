"""Streamlit portal.  Start the API first, then:

    SENTINEL_API_URL=http://localhost:8000 streamlit run app/streamlit_app.py
"""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path

import pandas as pd
import requests
import streamlit as st

API = os.environ.get("SENTINEL_API_URL", "http://localhost:8000")
HTTP = requests.Session()
if any(h in API for h in ("://localhost", "://127.0.0.1", "://[::1]")):
    HTTP.trust_env = False                    # never send local API calls through a system/corporate proxy
RESULTS_LOG = Path(__file__).resolve().parents[1] / "logs" / "analyses.jsonl"
IMAGE_TYPES = ["jpg", "jpeg", "png", "webp"]
AUDIO_TYPES = ["wav", "mp3", "m4a", "flac", "ogg", "aac", "opus"]
VERDICT_TEXT = {"fake": "FAKE / AI-GENERATED", "real": "REAL (no manipulation detected)", "uncertain": "UNCERTAIN",
                "uncalibrated": "NO VERDICT (uncalibrated)", "no_face": "NO VERDICT (no face, no label)",
                "no_verdict": "NO VERDICT (label check only)"}

st.set_page_config(page_title="DeepFake-Sentinel", layout="wide")
st.title("DeepFake-Sentinel")
st.caption("Upload a 5–30 s MP4/WebM video, a JPG/PNG/WEBP image or a voice recording (WAV/MP3/M4A/FLAC/OGG). "
           "Embedded AI labels, an external AI detector (videos, images) and local face, pulse and voice models "
           "are combined. A score is a probability, not proof.")

try:
    health = HTTP.get(f"{API}/health", timeout=5).json()
except requests.RequestException as e:
    st.error(f"Cannot reach the analysis server at {API}: {e}")
    st.stop()
if health.get("status") != "ok":
    st.error(f"Analysis server is up but the models are not loaded: {health.get('detail')}")
    st.stop()

# ------------------------------------------------------------------------------------------------ sidebar
with st.sidebar:
    st.subheader("System")
    u = health.get("external_usage")
    if health.get("external_detector") and u:
        st.write(f"External detector: **Sightengine** (uploads files)")
        st.progress(min(u["day_ops"] / max(u["day_limit"], 1), 1.0),
                    text=f"Today: {u['day_ops']} / {u['day_limit']} operations")
        st.progress(min(u["month_ops"] / max(u["month_limit"], 1), 1.0),
                    text=f"This month: {u['month_ops']} / {u['month_limit']}")
        st.caption("≈30 operations per video, 10 per image. Counts only this app's calls.")
    else:
        st.write("External detector: **not configured** (see `.env.example`)")
    st.subheader("Recent analyses")
    if RESULTS_LOG.exists():
        rows = [json.loads(line) for line in RESULTS_LOG.read_text(encoding="utf-8").splitlines()[-15:] if line.strip()]
        if rows:
            st.dataframe(pd.DataFrame([{"time": r["time"][5:16], "file": r["file"], "verdict": r["verdict"],
                                        "by": r["source"]} for r in reversed(rows)]), hide_index=True)
    else:
        st.caption("No analyses yet.")

# ------------------------------------------------------------------------------------------------- upload
upload = st.file_uploader("Video, image or voice recording", type=["mp4", "webm", *IMAGE_TYPES, *AUDIO_TYPES])
if upload is None:
    st.stop()
suffix = upload.name.lower().rsplit(".", 1)[-1]
(st.image if suffix in IMAGE_TYPES else st.audio if suffix in AUDIO_TYPES else st.video)(upload)
key = f"{upload.name}:{upload.size}"
if st.button("Analyze", type="primary"):
    with st.spinner("Analyzing…"):
        try:
            resp = HTTP.post(f"{API}/analyze", files={"file": (upload.name, upload.getvalue())}, timeout=300)
        except requests.RequestException as e:
            st.error(f"Request failed: {e}")
            st.stop()
    if resp.status_code != 200:
        st.error(resp.json().get("detail", resp.text))
        st.stop()
    st.session_state["result"] = (key, resp.json())
res = st.session_state.get("result")
if not res or res[0] != key:                 # keep the last report across reruns (e.g. download clicks)
    st.stop()
r = res[1]
prov = r.get("provenance") or {}
ext = r.get("external") or {}
media = r.get("media", "video")

# ------------------------------------------------------------------------------------------------ verdict
if r.get("verdict_source") == "provenance":
    st.error("⚠ AI-GENERATED — the file carries an AI label: "
             + " · ".join(f"{e['source']}: {e['detail']}" for e in prov.get("evidence", [])))
elif r.get("verdict_source") == "external" and r["verdict"] in ("fake", "real"):
    (st.error if r["verdict"] == "fake" else st.success)(
        f"{'⚠ LIKELY AI-GENERATED / FAKE' if r['verdict'] == 'fake' else 'No AI generation detected'} — "
        f"external detector (Sightengine) score {ext.get('p_fake', 0):.2f}")
elif r.get("verdict_source") == "quality":
    q = r.get("quality") or {}
    st.warning(f"UNCERTAIN — this {media} is too degraded to verify (" + "; ".join(q.get("reasons", [])) + "). "
               "Heavy compression or downscaling erases the traces AI generators leave, so it cannot be "
               "confirmed as real. Try the original, higher-quality file.")
elif r.get("verdict_source") == "codec":
    st.warning("UNCERTAIN — the voice model is not reliable for this file format (see the warning below).")
elif r["verdict"] == "uncertain" and not r.get("uncertain_band"):
    st.warning(f"UNCERTAIN — external detector score {ext.get('p_fake', 0):.2f} is between the fake and real "
               "limits. Do not draw a conclusion from this file.")
elif r["verdict"] == "no_face":
    st.info("No verdict: this video has no clearly visible face, so the deepfake models could not run, the file "
            "carries no AI label and no external detector result is available.")
elif r["verdict"] == "no_verdict":
    st.info("No verdict: only the file-label check could run on this image and it found no AI label.")
elif r["verdict"] == "uncalibrated":
    st.info(f"No verdict: the models are not calibrated on this kind of data. Raw fake score "
            f"{r['p_fake']:.2f} (not a probability, not proof).")
elif r["verdict"] == "uncertain":
    lo, hi = r["uncertain_band"]
    st.warning(f"UNCERTAIN — fake score {r['p_fake']:.2f} is too close to the decision threshold "
               f"{r['threshold']:.2f} (uncertain band {lo:.2f}–{hi:.2f}). The models cannot tell; do not draw a "
               "conclusion from this clip.")
else:
    fake = r["verdict"] == "fake"
    (st.error if fake else st.success)(
        f"{'⚠ LIKELY FAKE' if fake else 'No manipulation detected'} — fake probability {r['p_fake']:.2f} "
        f"(decision threshold {r['threshold']:.2f})")
if ext.get("enabled") and not ext.get("ok"):
    err = str(ext.get("error", ""))
    quota = any(s in err.lower() for s in ("limit", "quota", "usage", "exceeded", "operations"))
    st.error(f"⚠ The external AI detector (Sightengine) did NOT run for this {media}"
             + (" — the operation limit is (nearly) used up (free plan: 500/day, 2,000/month)" if quota else "")
             + f". Error: {err}. This result uses only the weaker local checks, which miss many AI files that "
               "carry no label. Do not trust a 'real' result here.")
for w in r["warnings"]:
    st.warning(w)

# ------------------------------------------------------------------------------------------------ reports
summary = [f"DeepFake-Sentinel report — {upload.name}",
           f"Verdict: {VERDICT_TEXT.get(r['verdict'], r['verdict'])} (decided by: {r.get('verdict_source')})",
           f"Embedded AI labels: {prov.get('status')} — {prov.get('summary', '')}"]
if ext.get("enabled"):
    summary.append(f"External detector (Sightengine): " + (f"score {ext.get('p_fake')}" if ext.get("ok")
                                                          else f"did not run ({ext.get('error')})"))
q = r.get("quality") or {}
summary.append("Quality: " + ("; ".join(q.get("reasons", [])) or "ok") if q.get("checked") else "Quality: not checked")
if media == "video" and r.get("p_fake") is not None:
    summary.append(f"Local fused score: {r['p_fake']:.2f} (threshold {r['threshold']:.2f})")
if media == "audio":
    summary.append(f"Synthetic-voice score: {r['p_fake']:.2f} (threshold {r['threshold']:.2f})")
    summary += [f"Suspicious segment: {s['start']:.1f}-{s['end']:.1f} s (score {s['score']:.2f})" for s in r["segments"]]
summary += ["", "Warnings:", *[f"- {w}" for w in r["warnings"]], "",
            "A score is a probability, not proof. Do not use this report as the sole basis for a decision."]
c1, c2, _ = st.columns([1, 1, 3])
c1.download_button("Download summary (.txt)", "\n".join(summary), file_name=f"{upload.name}.sentinel.txt")
c2.download_button("Download full report (.json)", json.dumps(r, indent=1), file_name=f"{upload.name}.sentinel.json")

# ------------------------------------------------------------------------------------------------ details
with st.expander("External detector (Sightengine)", expanded=bool(ext.get("enabled"))):
    if media == "audio":
        st.write("Not used for voice recordings: Sightengine checks images and video frames only.")
    elif not ext.get("enabled"):
        st.write("Not configured. Add your own Sightengine keys to `.env` (see `.env.example`) to enable it. "
                 "When enabled, each file is uploaded to sightengine.com.")
    elif not ext.get("ok"):
        st.write(f"Enabled but the call did not run: {ext.get('error')}")
    else:
        st.write(f"**This {media} was uploaded to Sightengine for analysis** ({ext.get('route', '')}).")
        for name, label in (("genai", "AI-generated (any scene)"), ("deepfake", "Face swap / deepfake")):
            if name in ext:
                st.write(f"**{label}:** mean {ext[name]['mean']:.2f}, max {ext[name]['max']:.2f} "
                         f"over {ext[name]['n']} frame(s)")
        if not ext.get("deepfake_checked"):
            st.caption("Face-swap model not included in this call, so a low score cannot confirm a face is real.")
        if ext.get("note"):
            st.caption(ext["note"])

with st.expander("Provenance check (embedded AI labels)", expanded=prov.get("status") not in (None, "none")):
    st.write(prov.get("summary", "Not checked."))
    c2pa_info = prov.get("c2pa")
    if c2pa_info:
        st.write(f"**C2PA Content Credentials:** signature {c2pa_info.get('validation_state')}, signed by "
                 f"{c2pa_info.get('signed_by') or 'unknown'}; source types "
                 f"{', '.join(c2pa_info.get('digital_source_types') or []) or 'none'}; "
                 f"tools {', '.join(c2pa_info.get('generators') or []) or 'unknown'}")
    else:
        st.write("**C2PA Content Credentials:** none in this file")
    st.write("**Metadata labels:** " + ("; ".join(prov.get("metadata_hits") or []) or "none"))
    wm = (prov.get("watermark") or {}).get("stable_diffusion") or {}
    if wm.get("checked"):
        st.write(f"**Stable Diffusion watermark:** {'DETECTED' if wm['detected'] else 'not detected'} "
                 f"(bit accuracy {wm['bit_accuracy']:.2f}; detection needs ≥ 0.90 and rarely survives compression)")
    st.caption("Google SynthID and other proprietary watermarks cannot be checked here: their detectors are not "
               "public. Labels are removed by most re-uploads, so 'none found' never means the file is real.")

with st.expander("Quality check"):
    if q.get("checked"):
        if media == "audio":
            st.write(f"{q.get('codec')}, {q.get('sample_rate')} Hz, {q.get('bitrate_kbps')} kbps"
                     + (" (lossless)" if q.get("lossless") else ""))
        else:
            st.write(f"{q.get('width')}x{q.get('height')}"
                     + (f", {q.get('codec')}, {q.get('bitrate_kbps')} kbps, {q.get('bits_per_pixel')} bits/pixel"
                        if media == "video" else ""))
        st.write("Too degraded to vouch it is real: " + ("; ".join(q.get("reasons", [])) or "no"))
    else:
        st.write("Not checked.")

if media == "image":
    st.caption(f"Analysed in {r['timing_sec']['total']:.1f} s")
    st.stop()

if media == "audio":
    a = r.get("audio") or {}
    st.subheader("Voice analysis")
    st.write(f"**Synthetic-voice score:** {r['p_fake']:.2f} (decision threshold {r['threshold']:.2f}, "
             f"chosen on {((a.get('calibration') or {}).get('chosen_on')) or 'n/a'})")
    st.progress(min(max(r["p_fake"], 0.0), 1.0))
    if a.get("windows"):
        st.line_chart(pd.DataFrame([{"time (s)": w["start"], "fake score": w["p_fake"]} for w in a["windows"]])
                      .set_index("time (s)"))
        st.caption("Score of each 3 s window. Values above the threshold mark parts that sound synthetic.")
    st.subheader("Suspicious segments")
    if r["segments"]:
        st.dataframe(pd.DataFrame(r["segments"]).assign(
            start=lambda d: d.start.round(2), end=lambda d: d.end.round(2), score=lambda d: d.score.round(2)),
            hide_index=True)
    else:
        st.write("None flagged.")
    st.caption(f"Recording length {a.get('duration')} s (analysed {a.get('analysed_seconds')} s). "
               f"Analysed in {r['timing_sec']['total']:.1f} s")
    st.stop()

st.caption("Scope of the local models: trained on ~600 clips of one open dataset (DigiFakeAV) plus ASVspoof 2019 "
           "for voice. The 'blood pulse' score mostly reflects skin-colour flicker in generated faces, not a "
           "verified heartbeat, and the face-motion score did not generalise to an unseen generator.")

left, right = st.columns(2)
with left:
    st.subheader("Probability breakdown")
    for name, label in (("visual", "Face motion (EfficientNet-B4 + TCN)"), ("pulse", "Blood pulse (rPPG)"),
                        ("audio", "Voice (Mel + phase CNN)")):
        b = r["branches"][name]
        if b["available"]:
            st.write(f"**{label}** — {b['p_fake']:.2f}")
            st.progress(min(max(b["p_fake"], 0.0), 1.0))
        else:
            st.write(f"**{label}** — not available")
    d = r["branches"].get("dfdc") or {}
    if d.get("available"):
        st.write(f"**Face-swap detector (DFDC 1st-place model, EfficientNet-B7)** — {d['p_fake']:.2f}")
        st.progress(min(max(d["p_fake"], 0.0), 1.0))
        st.caption("Pretrained on Meta's DFDC face-swap videos. Not part of the fused score: at ≥ 0.70 it only "
                   "turns a 'real' verdict into 'uncertain'. It does not recognise diffusion talking-head fakes well.")
    st.caption(f"Analysed in {r['timing_sec']['total']:.1f} s")
with right:
    st.subheader("Suspicious segments")
    if r["segments"]:
        st.dataframe(pd.DataFrame(r["segments"]).assign(
            start=lambda d: d.start.round(2), end=lambda d: d.end.round(2), score=lambda d: d.score.round(2)),
            hide_index=True)
    else:
        st.write("None flagged.")

st.subheader("Artifact heatmaps (most suspicious frames)")
if r["heatmaps"]:
    cols = st.columns(len(r["heatmaps"]))
    for col, h in zip(cols, r["heatmaps"]):
        col.image(base64.b64decode(h["png_b64"]), caption=f"t = {h['time']:.1f} s · frame score {h['score']:.2f}")
else:
    st.write("No face heatmaps for this video.")

st.subheader("Extracted rPPG pulse")
p = r["pulse"]
if p:
    st.line_chart(pd.DataFrame({"time (s)": p["t"], "POS": p["pos"], "CHROM": p["chrom"]}).set_index("time (s)"))
    bpm = f"{p['bpm']:.0f} bpm" if p["bpm"] else "n/a"
    st.caption(f"Dominant rate {bpm} · signal-to-noise {p['snr_db']:.1f} dB. A real face usually shows one clear "
               "peak between 0.7 and 3 Hz.")
else:
    st.write("Pulse could not be extracted from this clip.")
