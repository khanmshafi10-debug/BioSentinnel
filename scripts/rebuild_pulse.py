#!/usr/bin/env python
"""(Re)build ``pulse.npz`` for cached clips from their stored skin-colour trace (``rgb.npy``).

Needed when pre-processing ran before a change to the rPPG window rules, or when the trace is
cached but the window file is missing.  No video decoding or face detection - takes seconds.

    python scripts/rebuild_pulse.py --cache cache --dataset digifakeav
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sentinel.signals import rppg                                   # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cache", default="cache")
    ap.add_argument("--dataset", required=True)
    args = ap.parse_args()
    root = Path(args.cache) / args.dataset
    made = short = 0
    for meta_file in sorted(root.glob("*/meta.json")):
        d = meta_file.parent
        rgb_file = d / "rgb.npy"
        if not rgb_file.exists():
            continue
        fps = float(json.loads(meta_file.read_text())["fps"])
        try:
            p = rppg.pulse_inputs(np.load(rgb_file).astype(np.float64), fps)
        except ValueError:
            short += 1
            (d / "pulse.npz").unlink(missing_ok=True)
            continue
        np.savez_compressed(d / "pulse.npz", wave=p["wave"], psd=p["psd"], stats=p["stats"])
        made += 1
    print(f"{args.dataset}: pulse windows written for {made} clips, {short} clips too short for a 5 s window")


if __name__ == "__main__":
    main()
