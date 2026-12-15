#!/usr/bin/env python
"""Stream a subset of DigiFakeAV (Hugging Face, MIT licence) straight into the pre-processed cache.

DigiFakeAV ships ~43 GB tar files of *raw* frames (``<id>.frames.npy`` is a headerless uint8 array,
plus ``.height/.width/.num_frames`` text files and an ``.audio.wav``).  Downloading whole tars is
impractical, so this script reads each tar as a stream, stops after the requested number of clips,
and for every clip

  1. re-encodes it to H.264 (identical settings for real and fake, so codec statistics cannot leak
     the label), muxed with its audio,
  2. runs the normal project pre-processing (face tracking, crops, rPPG trace, audio features),
  3. writes the cache entry and deletes the temporary mp4 / raw frames.

Label convention: 1 = FAKE, 0 = REAL.  Splits (see ``assign_split``):

  * ``test``       fakes of one *held-out generator* (default echomimic) + a share of real clips
                   -> measures generalisation to a generator the model never saw
  * ``seen_test``  fakes of the training generators + real clips (in-distribution)
  * ``train`` / ``val``  everything else

    python scripts/ingest_digifakeav.py --out cache --per-source real=150 sonic=40 hallo=40 FVRA=40 echomimic=30
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import io
import json
import queue
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import traceback
from pathlib import Path

import numpy as np
import requests
import urllib3

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sentinel.data import cache                                         # noqa: E402
from sentinel.preprocess import audio as paudio                         # noqa: E402
from sentinel.preprocess import video as pv                             # noqa: E402
from sentinel.signals import audio_features as af                       # noqa: E402
from sentinel.signals import rppg                                       # noqa: E402

REPO = "cambrain/DigiFakeAV"
API = f"https://huggingface.co/api/datasets/{REPO}/tree/main"
RESOLVE = f"https://huggingface.co/datasets/{REPO}/resolve/main"
# source name -> (folder in the repo, label)
SOURCES = {"real": ("Real_with_audio", 0), "sonic": ("FVFA_with_audio", 1), "hallo": ("FVFA_with_audio", 1),
           "echomimic": ("FVFA_with_audio", 1), "FVRA": ("FVRA_with_audio", 1)}
NEEDED = ("frames.npy", "height.txt", "width.txt", "num_frames.txt", "audio.wav")
FPS = 25
MAX_SECONDS = 12


def _h(key: str) -> float:
    return int(hashlib.md5(key.encode()).hexdigest(), 16) % 10_000 / 10_000


def assign_split(source: str, key: str, held_out: str) -> str:
    u = _h(key)
    if source == held_out:
        return "test"
    if source == "real":
        return "train" if u < 0.60 else "val" if u < 0.72 else "seen_test" if u < 0.80 else "test"
    return "train" if u < 0.70 else "val" if u < 0.85 else "seen_test"


def first_tar(source: str) -> str:
    folder, _ = SOURCES[source]
    r = requests.get(f"{API}/{folder}", timeout=60)
    r.raise_for_status()
    key = "real" if source == "real" else source if source != "FVRA" else "FVRA"
    tars = sorted(e["path"] for e in r.json()
                  if e["path"].endswith(".tar") and f"DigiFakeAV_{key}_" in e["path"])
    if not tars:
        raise SystemExit(f"no tar for source {source!r} in {folder}")
    return tars[0]


def find_resume_offset(tar_path: str, done, patience: int = 20) -> int:
    """Byte offset just after the last already-ingested clip, found by hopping over tar headers.

    A tar is a chain of ``512-byte header + data padded to 512``.  Reading only the headers (one tiny HTTP Range
    request each) locates the resume point without downloading ~86 MB of frames per clip.  Stops after
    ``patience`` consecutive members that are not cached (clips that failed pre-processing are tolerated).
    """
    first = requests.get(f"{RESOLVE}/{tar_path}", headers={"Range": "bytes=0-511"}, timeout=60, stream=True)
    url = first.url                                   # final CDN URL after the redirect
    first.close()
    sess = requests.Session()
    off = boundary = misses = 0
    while misses < patience:
        for attempt in range(5):
            try:
                r = sess.get(url, headers={"Range": f"bytes={off}-{off + 511}"}, timeout=60)
                break
            except requests.RequestException:
                time.sleep(2 * (attempt + 1))
        else:
            raise RuntimeError("could not read a tar header after 5 attempts")
        block = r.content
        if r.status_code not in (200, 206) or len(block) < 512 or not any(block):
            break
        info = tarfile.TarInfo.frombuf(block, tarfile.ENCODING, "surrogateescape")
        nxt = off + 512 + (info.size + 511) // 512 * 512
        if done(Path(info.name).name.partition(".")[0]):
            boundary, misses = nxt, 0
        else:
            misses += 1
        off = nxt
    return boundary


def stream_bundles(tar_path: str, want: int, skip, out: "queue.Queue", stop: threading.Event,
                   state: dict | None = None):
    """Producer: read the tar as a stream and put complete clips (all five files) on ``out``.

    ``state["offset"]`` is the byte offset in the tar of the first member not yet consumed (a clean clip
    boundary).  Starting the next run there, via an HTTP Range request, avoids re-downloading the clips that
    were already ingested (~86 MB each).
    """
    try:
        _stream_bundles(tar_path, want, skip, out, stop, state if state is not None else {})
    except Exception as e:                                       # noqa: BLE001 - never leave the consumer waiting
        print(f"  downloader gave up: {type(e).__name__}: {e}", flush=True)
    finally:
        out.put(None)


# Everything a flaky connection can raise while a tar is being read through ``resp.raw`` (urllib3 and
# http.client errors are NOT wrapped into requests exceptions on that path).
_NET_ERRORS = (requests.RequestException, tarfile.TarError, OSError, urllib3.exceptions.HTTPError,
               http.client.HTTPException)


def _stream_bundles(tar_path: str, want: int, skip, out: "queue.Queue", stop: threading.Event, state: dict):
    pending: dict[str, dict[str, bytes]] = {}
    sent = 0
    for attempt in range(8):
        pending.clear()                       # a clip cut off by a dropped connection is re-read from its start
        try:
            start = int(state.get("offset", 0))
            headers = {"Range": f"bytes={start}-"} if start > 0 else {}
            with requests.get(f"{RESOLVE}/{tar_path}", headers=headers, stream=True, timeout=120) as resp:
                resp.raise_for_status()
                resp.raw.decode_content = True
                base = start if (start > 0 and resp.status_code == 206) else 0   # server ignored Range -> from 0
                with tarfile.open(fileobj=resp.raw, mode="r|") as tf:
                    for m in tf:
                        if not pending:                       # between clips: remember where to resume
                            state["offset"] = base + m.offset
                        if stop.is_set() or sent >= want:
                            break
                        if not m.isfile():
                            continue
                        name = Path(m.name).name
                        prefix, _, suffix = name.partition(".")
                        if suffix not in NEEDED or skip(prefix):
                            continue
                        pending.setdefault(prefix, {})[suffix] = tf.extractfile(m).read()
                        if all(k in pending[prefix] for k in NEEDED):
                            out.put((prefix, pending.pop(prefix)))
                            sent += 1
            return
        except _NET_ERRORS as e:
            print(f"  stream error ({type(e).__name__}: {str(e)[:120]}); retry {attempt + 1}/8 from byte "
                  f"{state.get('offset', 0):,}", flush=True)
            time.sleep(5 * (attempt + 1))
    raise RuntimeError("too many network errors")


def to_mp4(bundle: dict[str, bytes], dst: Path) -> dict:
    h, w = int(bundle["height.txt"]), int(bundle["width.txt"])
    n = int(bundle["num_frames.txt"])
    frames = np.frombuffer(bundle["frames.npy"], dtype=np.uint8)
    if frames.size != n * h * w * 3:
        raise ValueError(f"frame buffer {frames.size} != {n}x{h}x{w}x3")
    n_use = min(n, FPS * MAX_SECONDS)
    wav = dst.with_suffix(".wav")
    wav.write_bytes(bundle["audio.wav"])
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}",
           "-framerate", str(FPS), "-i", "pipe:0", "-i", str(wav), "-t", str(n_use / FPS),
           "-c:v", "libx264", "-crf", "23", "-preset", "veryfast", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "128k", "-shortest", str(dst)]
    proc = subprocess.run(cmd, input=frames[: n_use * h * w * 3].tobytes(), capture_output=True)
    wav.unlink(missing_ok=True)
    if proc.returncode != 0 or not dst.exists():
        raise RuntimeError(f"ffmpeg failed: {proc.stderr.decode(errors='replace')[:300]}")
    return {"src_height": h, "src_width": w, "src_frames": n}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default="cache")
    ap.add_argument("--per-source", nargs="+", default=["real=150", "sonic=40", "hallo=40", "FVRA=40",
                                                         "echomimic=30"], help="name=count ...")
    ap.add_argument("--held-out", default="echomimic", help="generator reserved for the 'test' split")
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--detector", default="auto")
    args = ap.parse_args()

    plan = {k: int(v) for k, v in (s.split("=") for s in args.per_source)}
    unknown = set(plan) - set(SOURCES)
    if unknown:
        sys.exit(f"unknown source(s) {sorted(unknown)}; choose from {sorted(SOURCES)}")
    out = Path(args.out) / "digifakeav"
    out.mkdir(parents=True, exist_ok=True)
    detector = pv.FaceDetector(args.detector, device=args.device)
    failures, t0 = [], time.time()
    resume_file = out / "resume.json"
    resume = json.loads(resume_file.read_text()) if resume_file.exists() else {}

    for source, want in plan.items():
        label = SOURCES[source][1]
        done = lambda prefix: (out / f"digi_{source}_{prefix}" / "meta.json").exists()   # noqa: E731
        have = sum(1 for p in out.glob(f"digi_{source}_*/meta.json"))
        need = max(0, want - have)
        print(f"\n[{source}] have {have}, need {need} more", flush=True)
        if need == 0:
            continue
        tar_path = first_tar(source)
        saved = resume.get(source, {})
        if saved.get("tar") == tar_path:
            offset = int(saved["offset"])
        elif have:
            print(f"  locating the end of the {have} cached clips in the tar (header hops) ...", flush=True)
            offset = find_resume_offset(tar_path, done)
        else:
            offset = 0
        print(f"  streaming {tar_path} from byte {offset:,}", flush=True)
        state = {"offset": offset}
        q: queue.Queue = queue.Queue(maxsize=2)
        stop = threading.Event()
        th = threading.Thread(target=stream_bundles, args=(tar_path, need, done, q, stop, state), daemon=True)
        th.start()
        n_ok = 0
        while (item := q.get()) is not None:
            prefix, bundle = item
            cid = f"digi_{source}_{prefix}"
            d = out / cid
            try:
                with tempfile.TemporaryDirectory() as tmp:
                    mp4 = Path(tmp) / "clip.mp4"
                    info = to_mp4(bundle, mp4)
                    del bundle
                    vd = pv.process_video(mp4, detector)
                    x = paudio.audio_from_video(mp4)
                    feat = af.extract_features(x) if x is not None else None
                    meta = {"id": cid, "dataset": "digifakeav", "label": label, "method": source,
                            "split": assign_split(source, prefix, args.held_out), **info}
                    cache.save_sample(d, vd, feat, meta)
                    try:
                        p = rppg.pulse_inputs(vd.rgb, vd.fps)
                        np.savez_compressed(d / "pulse.npz", wave=p["wave"], psd=p["psd"], stats=p["stats"])
                    except ValueError:
                        pass                                   # clip shorter than one 5 s pulse window
                n_ok += 1
                if n_ok % 5 == 0 or n_ok == need:
                    print(f"  [{source}] {n_ok}/{need}  ({time.time() - t0:.0f}s elapsed)", flush=True)
            except (pv.NoFaceError, pv.VideoError, ValueError, RuntimeError) as e:
                failures.append(f"{cid}\t{type(e).__name__}: {e}")
                print(f"  skip {cid}: {e}", flush=True)
            except Exception:                                  # noqa: BLE001
                failures.append(f"{cid}\t{traceback.format_exc(limit=3)}")
                print(f"  FAILED {cid}", flush=True)
        stop.set()
        th.join(timeout=30)
        resume[source] = {"tar": tar_path, "offset": int(state["offset"])}
        resume_file.write_text(json.dumps(resume, indent=1))

    rows = []
    for mj in sorted(out.glob("*/meta.json")):
        m = cache.load_meta(mj.parent)
        rows.append({"id": m["id"], "dataset": "digifakeav", "split": m["split"], "label": m["label"],
                     "method": m["method"], "dir": mj.parent.name})
    cache.write_index(out / "index.csv", rows)
    if failures:
        (out / "failures.log").write_text("\n".join(failures))
    from collections import Counter
    print("\nindex written:", out / "index.csv")
    print("clips per (split, label):", dict(Counter((r["split"], r["label"]) for r in rows)))
    print("clips per method:", dict(Counter(r["method"] for r in rows)), f"| failures: {len(failures)}")


if __name__ == "__main__":
    main()
