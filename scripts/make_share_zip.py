#!/usr/bin/env python
"""Build a clean zip of the project to share with team mates.

Included: source code, tests, scripts, docs, results, the trained weights needed to run the portal, setup files.
Excluded: ``.env`` (your API keys!), ``.venv``, datasets (``data/``, ``cache/``), logs and analysis history,
weight backups/experiments and the 255 MB DFDC model (download command in SHARE_README.txt).

    python scripts/make_share_zip.py            # -> share/deepfake-sentinel.zip
"""
from __future__ import annotations

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INCLUDE_DIRS = ["api", "app", "sentinel", "scripts", "tests", "docs", "notebooks", "results"]
INCLUDE_FILES = ["README.md", "requirements.txt", "setup_windows.bat", "run_portal.bat", ".env.example", ".gitignore"]
WEIGHTS = ["visual.pt", "pulse.pt", "audio.pt", "fusion.json", "audio_calibration.json"]
SKIP_PARTS = {"__pycache__", ".pytest_cache"}

GUIDE = """DeepFake-Sentinel - setup for team mates (Windows, NVIDIA GPU recommended)
=========================================================================

1. Install Python 3.12 from python.org (tick "Add python.exe to PATH") and ffmpeg
   (setup_windows.bat installs ffmpeg with winget if it is missing).
2. Unzip this folder, open Command Prompt inside it and run:
       setup_windows.bat
3. Optional - the DFDC face-swap model (255 MB, MIT licence):
       mkdir weights\\dfdc
       curl -L -o weights\\dfdc\\final_111_DeepFakeClassifier_tf_efficientnet_b7_ns_0_36 https://github.com/selimsef/dfdc_deepfake_challenge/releases/download/0.0.1/final_111_DeepFakeClassifier_tf_efficientnet_b7_ns_0_36
4. Optional - the external AI detector: create your OWN free account at sightengine.com, copy
   .env.example to .env and put YOUR keys in it. Never share .env files.
5. Start the system:
       run_portal.bat
   then open http://localhost:8501 in a browser.

Run the tests with:   .venv\\Scripts\\python -m pytest -q
Read README.md for how everything works, the measured accuracy and the known limits.
Datasets are NOT included (licences and size); README.md lists where to get them and the scripts that
rebuild the training data.
"""


def main():
    out = ROOT / "share" / "deepfake-sentinel.zip"
    out.parent.mkdir(exist_ok=True)
    n = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for d in INCLUDE_DIRS:
            for f in (ROOT / d).rglob("*"):
                if f.is_file() and not SKIP_PARTS & set(f.parts) and f.suffix != ".pyc":
                    z.write(f, Path("deepfake-sentinel") / f.relative_to(ROOT)); n += 1
        for name in INCLUDE_FILES:
            if (ROOT / name).exists():
                z.write(ROOT / name, Path("deepfake-sentinel") / name); n += 1
        for name in WEIGHTS:
            if (ROOT / "weights" / name).exists():
                z.write(ROOT / "weights" / name, Path("deepfake-sentinel") / "weights" / name); n += 1
        z.writestr("deepfake-sentinel/SHARE_README.txt", GUIDE); n += 1
        names = z.namelist()
    assert not any(p.endswith("/.env") or p.endswith(".env") and not p.endswith(".env.example") for p in names), \
        "refusing to ship a .env file"
    print(f"{out}  ({out.stat().st_size / 1e6:.1f} MB, {n} files)")


if __name__ == "__main__":
    main()
