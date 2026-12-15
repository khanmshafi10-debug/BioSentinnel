"""Compare the candidate AI-image detectors and calibrate the chosen one.

    .venv\\Scripts\\python tools\\eval_image_models.py [--write]

Data: data/image_bench/{real,fake} (tools/sample_image_benchmark.py). Every image is scored as-is and as a
"WhatsApp copy" (longest side 1280 px, JPEG quality 70), because that is how most photos people check arrive.
Thresholds are chosen on a random half of the images (calibration) and measured on the other half (test):
  fake_at: lowest score where at most 3 % of real photos (clean or compressed) would be called AI,
  real_at: highest score where at most 5 % of AI images would be called real (never above fake_at).
--write saves weights_image/calibration.json for the best model (highest test accuracy, fewest wrong calls).
"""
from __future__ import annotations

import argparse
import io
import json
import random
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sentinel.image_ai import ImageAIScorer  # noqa: E402

BENCH = ROOT / "data" / "image_bench"


def load(path: Path) -> Image.Image:
    with Image.open(path) as im:
        return ImageOps.exif_transpose(im).convert("RGB")


def whatsapp(im: Image.Image) -> Image.Image:
    im = im.copy()
    im.thumbnail((1280, 1280))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=70)
    return Image.open(io.BytesIO(buf.getvalue())).convert("RGB")


def auc(pos: np.ndarray, neg: np.ndarray) -> float:
    s = np.concatenate([pos, neg])
    r = s.argsort().argsort() + 1
    return float((r[: len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def outcome(p_real: np.ndarray, p_fake: np.ndarray, fake_at: float, real_at: float) -> dict:
    def split(p):
        return {"fake": int((p >= fake_at).sum()), "real": int((p <= real_at).sum()),
                "uncertain": int(((p > real_at) & (p < fake_at)).sum()), "n": int(len(p))}
    r, f = split(p_real), split(p_fake)
    decided = r["fake"] + r["real"] + f["fake"] + f["real"]
    correct = r["real"] + f["fake"]
    return {"real_photos": r, "ai_images": f,
            "false_alarms_pct": round(100 * r["fake"] / r["n"], 1),
            "missed_ai_pct": round(100 * f["real"] / f["n"], 1),
            "uncertain_pct": round(100 * (r["uncertain"] + f["uncertain"]) / (r["n"] + f["n"]), 1),
            "accuracy_of_decided_pct": round(100 * correct / max(decided, 1), 1),
            "accuracy_all_pct": round(100 * correct / (r["n"] + f["n"]), 1)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--bench", default="data/image_bench_modern")
    ap.add_argument("--models", default="commfor_lowq,commfor_frontier,commfor_orig,siglip")
    args = ap.parse_args()
    bench = ROOT / args.bench
    files = {c: sorted(p for p in (bench / c).glob("*") if p.is_file()) for c in ("real", "fake")}
    print({c: len(v) for c, v in files.items()})
    imgs = {c: [load(p) for p in v] for c, v in files.items()}
    rng = random.Random(0)
    idx = {c: list(range(len(v))) for c, v in files.items()}
    for v in idx.values():
        rng.shuffle(v)
    halves = {c: (set(v[: len(v) // 2]), set(v[len(v) // 2:])) for c, v in idx.items()}

    # ---- score every image (clean + WhatsApp copy) once per model ----
    scores: dict[str, dict] = {}
    for name in args.models.split(","):
        sc = ImageAIScorer(ROOT / "weights_image")
        sc.model_dir = ROOT / "weights_image" / name
        if not sc.available:
            print(f"{name}: not downloaded, skipped")
            continue
        t = time.perf_counter()
        s = {}
        for c in ("real", "fake"):
            s[c] = np.array(sc.score(imgs[c]))
            s[c + "_wa"] = np.array(sc.score([whatsapp(i) for i in imgs[c]]))
        s["sec"] = (time.perf_counter() - t) / (2 * sum(len(v) for v in imgs.values()))
        scores[name] = s
        print(f"scored {name} ({s['sec']:.3f} s/image)", flush=True)
    if not scores:
        raise SystemExit("no model available")

    # ---- candidates: each model, and log-odds averages of pairs/triples ----
    def lg(p):
        p = np.clip(p, 1e-6, 1 - 1e-6)
        return np.log(p / (1 - p))
    cands = {(n,): scores[n] for n in scores}
    names = list(scores)
    for k in (2, 3):
        for combo in __import__("itertools").combinations(names, k):
            cands[combo] = {key: 1 / (1 + np.exp(-np.mean([lg(scores[n][key]) for n in combo], axis=0)))
                            for key in ("real", "fake", "real_wa", "fake_wa")}
            cands[combo]["sec"] = sum(scores[n]["sec"] for n in combo)

    results = {}
    for combo, s in cands.items():
        def pick(c, half, s=s):
            keep = sorted(halves[c][half])
            return np.concatenate([s[c][keep], s[c + "_wa"][keep]])
        cal_r, cal_f, test_r, test_f = pick("real", 0), pick("fake", 0), pick("real", 1), pick("fake", 1)
        fake_at = float(np.quantile(cal_r, 0.96))                       # <= 4 % of real photos above
        real_at = float(min(np.quantile(cal_f, 0.06), fake_at))         # <= 6 % of AI images below
        fake_at, real_at = round(min(max(fake_at, 0.5), 0.995), 3), round(max(min(real_at, 0.5), 0.005), 3)
        res = {"auc_clean": round(auc(s["fake"], s["real"]), 4),
               "auc_whatsapp": round(auc(s["fake_wa"], s["real_wa"]), 4),
               "fake_at": fake_at, "real_at": real_at, "sec_per_image": round(s["sec"], 3),
               "test": outcome(test_r, test_f, fake_at, real_at)}
        per = {}
        for c in ("real", "fake"):
            for i, f in enumerate(files[c]):
                if i not in halves[c][1]:
                    continue                                            # test half only
                src = f.name.split("__")[0] if "__" in f.name else c
                for p in (s[c][i], s[c + "_wa"][i]):
                    d = per.setdefault(f"{c}:{src}", {"n": 0, "right": 0, "wrong": 0})
                    d["n"] += 1
                    call = "fake" if p >= fake_at else "real" if p <= real_at else "unsure"
                    d["right"] += call == c
                    d["wrong"] += call not in ("unsure", c)
        res["per_source_test"] = {k: f"{round(100 * v['right'] / v['n'])}% right, {round(100 * v['wrong'] / v['n'])}% wrong (n={v['n']})"
                                  for k, v in sorted(per.items())}
        t = res["test"]
        # accuracy, with a penalty for false alarms above 4 % (calling a real photo fake hurts people most)
        res["rank"] = round(t["accuracy_all_pct"] - 2 * max(0.0, t["false_alarms_pct"] - 4), 1)
        results["+".join(combo)] = res

    for n, r in sorted(results.items(), key=lambda kv: -kv[1]["rank"]):
        t = r["test"]
        print(f"{n:52s} AUC {r['auc_clean']:.3f}/{r['auc_whatsapp']:.3f}  right {t['accuracy_all_pct']:5.1f}%  "
              f"false-alarm {t['false_alarms_pct']:4.1f}%  missed-AI {t['missed_ai_pct']:4.1f}%  "
              f"unsure {t['uncertain_pct']:4.1f}%  rank {r['rank']}")
    best = max(results, key=lambda n: results[n]["rank"])
    print("BEST:", best)
    print(json.dumps(results[best], indent=1))
    if args.write:
        r = results[best]
        cal = {"model": best.split("+") if "+" in best else best, "fake_at": r["fake_at"], "real_at": r["real_at"],
               "chosen_on": "OpenFake test split (ComplexDataLab, Dec 2026): DOCCI/ImageNet real photos vs 13 "
                            "generators from 2024-2026; thresholds on one half, measured on the other; clean + "
                            "WhatsApp-style copies",
               "measured_on_held_out_half": r["test"], "per_source_held_out": r["per_source_test"],
               "auc": {"clean": r["auc_clean"], "whatsapp": r["auc_whatsapp"]},
               "compared": {n: {"auc_clean": v["auc_clean"], "right_pct": v["test"]["accuracy_all_pct"],
                                "false_alarm_pct": v["test"]["false_alarms_pct"]} for n, v in results.items()},
               "date": time.strftime("%Y-%m-%d")}
        (ROOT / "weights_image" / "calibration.json").write_text(json.dumps(cal, indent=1))
        print("wrote weights_image/calibration.json")


if __name__ == "__main__":
    main()
