"""End-to-end check of the running API, sending files exactly as the BioSentinel app does (multipart ``file``).

    .venv\\Scripts\\python tools\\check_api.py                 # small default set (2 videos, 1 image, 5 voices)
    .venv\\Scripts\\python tools\\check_api.py path\\to\\file.mp4  # your own files

Prints one line per file: expected label (from the file name), verdict, score, time.  Exit code 1 when a
request fails or a report is missing fields the app needs.  A wrong verdict is reported, not an error:
the models are not perfect (see README).  Videos and images use Sightengine operations when it is enabled.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
API = "http://127.0.0.1:8000"
DEFAULT = ["data/samples/FVFA_20805.mp4", "data/samples/real_videos_13.mp4",
           "data/voice_samples/fake_A13_LA_E_5932896.flac", "data/voice_samples/real_LA_E_1395552.flac",
           "data/codec_test/fake_A14_LA_E_8877452__mp3_64k.mp3", "data/codec_test/real_LA_E_5323454__opus_32k.ogg",
           "data/voice_samples/real_voicenote_32k.mp3"]
REQUIRED = ("result", "media", "verdict", "verdict_source", "branches", "segments", "heatmaps", "provenance", "external",
            "quality", "timing_sec", "warnings")


def expected(name: str) -> str:
    n = name.lower()
    if n.startswith(("fake", "fvfa", "fvra", "rvfa")) or "_fake_" in n:
        return "fake"
    return "real" if "real" in n else "?"


def main() -> int:
    http = requests.Session()
    http.trust_env = False                                   # local call: never through a proxy
    sys.path.insert(0, str(ROOT))
    from sentinel import cloud
    if cloud.auth_required():                                # sign in like the app (server account in .env)
        token, _ = cloud.server_sign_in(cloud.settings())
        http.headers["Authorization"] = f"Bearer {token}"
    h = http.get(f"{API}/health", timeout=10).json()
    print("health:", {k: h.get(k) for k in ("status", "device", "branches", "fusion_calibrated", "external_detector")})
    if h.get("status") != "ok":
        print("API is not ready:", h.get("detail"))
        return 1
    files = [Path(a) for a in sys.argv[1:]] or [ROOT / f for f in DEFAULT]
    bad = 0
    for f in files:
        if not f.exists():
            print(f"{f.name:48s} MISSING FILE")
            bad += 1
            continue
        t = time.perf_counter()
        with f.open("rb") as fh:
            r = http.post(f"{API}/analyze", files={"file": (f.name, fh)}, timeout=600)
        dt = time.perf_counter() - t
        if r.status_code != 200:
            print(f"{f.name:48s} HTTP {r.status_code}: {r.text[:200]}")
            bad += 1
            continue
        rep = r.json()
        missing = [k for k in REQUIRED if k not in rep]
        ext = rep.get("external") or {}
        p = rep.get("p_fake")
        exp, got = expected(f.name), rep["verdict"]
        mark = "ok" if exp == got else ("--" if got not in ("fake", "real") or exp == "?" else "WRONG")
        res = rep.get("result") or {}
        print(f"{f.name:48s} expect {exp:4s} -> {got:10s} by {str(rep.get('verdict_source')):12s} "
              f"\"{res.get('headline')}\" ({res.get('confidence')}) "
              f"p={'n/a' if p is None else format(p, '.2f')} ext={ext.get('p_fake') if ext.get('ok') else ext.get('error') or '-'} "
              f"{dt:5.1f}s [{mark}]" + (f"  MISSING FIELDS {missing}" if missing else ""))
        bad += bool(missing)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
