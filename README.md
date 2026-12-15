# DeepFake-Sentinel

Multimodal deepfake detector for face-centred videos (one main speaker, 5–30 s, MP4/WebM).
Three independent signals are scored and fused into one fake probability that the portal explains.

| Branch | Evidence | Model |
|---|---|---|
| Visual | face texture, blending edges, landmark motion over time | EfficientNet-B4 → Temporal Convolutional Network, Grad-CAM heatmap |
| Physiological | heartbeat rhythm in skin colour (rPPG, CHROM + POS) | 1-D CNN on pulse windows + spectrum |
| Audio | synthetic-voice artefacts, phase breaks | 2-D CNN on log-Mel + phase-coherence maps |
| Fusion | combine branches, cope with a missing one | logistic regression on branch logits, threshold calibrated for FPR ≤ 3 % |

## Project status (read this first)

The system runs end to end on a laptop GPU (Quadro T2000, 4 GB): all three branches are trained, fusion is
fitted with a held-out calibration half, and the API + portal work on localhost. **Accuracy is good on the
material it was trained on and unproven elsewhere** - read the caveats before trusting any number.

FaceForensics++, Celeb-DF and DFDC need access forms and could not be fetched automatically, so the models were
trained on openly downloadable data: **ASVspoof 2019 LA** (audio, via the Hugging Face mirror
`Bisher/ASVspoof_2019_LA`) and **DigiFakeAV** (video + audio, MIT licence, streamed with
`scripts/ingest_digifakeav.py`): 599 clips - 300 real, 299 fake from four generators (sonic 80, hallo 80,
FVRA 80, echomimic 59). Splits: train 186 real / 172 fake, val 34 / 33, `seen_test` 26 / 35, and `test` = the
**echomimic generator, never seen in training**, plus a share of real clips (54 real / 59 fake).

| Branch | Trained on | Test | ROC-AUC (95 % CI) |
|---|---|---|---|
| Voice (Mel + phase CNN) | ASVspoof train (25k utt.) | ASVspoof **eval**, 12k utt., attacks A07-A19 never seen | **0.991** (0.990-0.993) |
| Voice, other domain | same | DigiFakeAV unseen generator, 58 clips | 0.67 (0.52-0.81) - weak transfer |
| "Pulse" (rPPG CNN) | DigiFakeAV, 240 clips with a 5 s window | unseen generator, 58 clips | **0.97** (0.91-1.00) - see caveat |
| Face motion (B4 + TCN) | DigiFakeAV, 358 clips | generators seen in training (val) | 0.89 |
| Face motion (B4 + TCN) | same | **unseen generator**, 58 clips | **0.44** (0.29-0.60) - does not generalise |
| **Fusion** | half of val + seen_test (holdout) | unseen generator, 58 clips the portal accepts | **0.966** (0.91-1.00), FPR 3.4 % (1/29), recall 48 %, precision 93 % |
| Fusion | same | unseen generator, all 113 clips incl. too short for a pulse window | 0.859 (0.79-0.93), FPR 1.9 %, recall 24 % |

Against the brief's targets: ROC-AUC >= 96 % is reached on the portal-valid clips (point estimate; the confidence
interval reaches down to 0.91); **FPR < 3 % is not demonstrated** (1 false positive in 29 real test clips is 3.4 %,
and the threshold was calibrated on only 30 real clips); **latency is not met** (about 5.5-7.4 s for a 5 s clip on
this GPU; face tracking is ~4.6 s of that).

Honest reading of these numbers:

- **The "pulse" branch does not measure a heartbeat.** The classic rPPG statistics (spectral SNR, peak ratio) separate
  real from fake no better than chance (AUC 0.38-0.55 on train and test). Raw skin-colour variability does separate
  them (fake faces flicker much more: green-channel std 4.7 vs 1.6 on the test set, same pattern in training), so
  the CNN is almost certainly detecting temporal skin-colour flicker of these generators. That is a real signal for
  this material, and it carries most of the fused verdict, but it may be absent in other deepfakes and a real
  video with changing light can trigger it (one real sample clip is flagged fake by the portal).
- **The face-motion branch learned generator-specific cues**: 0.89 on generators it saw, below chance on echomimic.
- **Voice**: strong on ASVspoof, only weak on talking-head voices, so fusion gives it almost no weight.
- Only 5 s+ clips are accepted by the portal; about a third of DigiFakeAV clips are shorter and have no pulse window.
- Real and fake identities are not matched across splits, so identity leakage cannot be ruled out.
- An earlier model set trained on 297 clips (kept in `weights_v1_297clips/`) reached fused AUC 0.81 on the same
  test generator; doubling the data helped mainly the face branch on seen generators.

### Provenance check and the "uncertain" verdict (how a verdict is decided)

Like the "AI info" labels on social platforms, every upload is first checked for labels the generator embedded
(`sentinel/provenance.py`), then scored by the forensic models:

1. **C2PA Content Credentials** (signed manifests used by OpenAI, Adobe, Microsoft, Google and others): a
   `trainedAlgorithmicMedia` source type means AI-made -> verdict **fake**, with the signer and signature state
   shown. A broken signature (file edited after signing) is reported but the AI claim still counts.
2. **Metadata labels**: XMP/IPTC source type, `AIGC` labels, container tags naming a generator (unsigned, weaker).
3. **Stable Diffusion / Stable Video Diffusion invisible watermark**: measured here to be destroyed by normal
   H.264 compression (crf 23), so it only fires above a strict threshold (bit accuracy >= 0.90; clean clips 0.47-0.71).
4. No label -> the forensic models decide. Fused scores within +-0.10 of the threshold are reported as
   **uncertain** instead of a coin-flip verdict. On the unseen-generator test clips this moved 4 of 58 clips to
   "uncertain" and removed the only false alarm (0 of 28 decided real clips), but 14 of 26 decided fakes are still
   missed: the strict 3 % false-alarm threshold lets many fakes through.

Cannot be checked: **Google SynthID** and other proprietary watermarks (their detectors are not public). Most
re-uploads (WhatsApp, Instagram, YouTube, screen recording) strip labels and most deepfake tools add none, so
**"no label found" never means the video is real**. A C2PA "camera capture" claim is shown but not trusted,
because anyone can sign one with a self-made certificate (the tests do exactly that).

### Pretrained DFDC face-swap detector (extra, frozen)

The 1st-place model of Meta's Deepfake Detection Challenge (EfficientNet-B7, `selimsef/dfdc_deepfake_challenge`,
MIT licence, 255 MB) runs as a frozen extra branch (`sentinel/models/dfdc.py`). Download it once:

```bash
mkdir -p weights/dfdc
curl -L -o weights/dfdc/final_111_DeepFakeClassifier_tf_efficientnet_b7_ns_0_36 https://github.com/selimsef/dfdc_deepfake_challenge/releases/download/0.0.1/final_111_DeepFakeClassifier_tf_efficientnet_b7_ns_0_36
```

Measured on DigiFakeAV (scores in `results/dfdc_branch_scores.json`): AUC 0.71 on the unseen echomimic generator
(0.75 on portal-valid clips) - better than this project's face branch there - but 0.37-0.55 on the other three
generators, i.e. it does not recognise most diffusion talking-head fakes. Because the fusion calibration data
contains no face swaps it would get ~zero weight there, so it is **not fused**. Instead it is a one-way veto:
at p >= 0.70 (no real calibration clip reached 0.69) a "real" verdict becomes "uncertain"; it never declares a
clip fake on its own, so it cannot add false alarms. On the unseen-generator test clips this cut fakes wrongly
called real from 14 to 10 of 29 (4 moved to "uncertain") with real clips unchanged (0 false alarms, 28 of 29
called real). Its value on real face-swap deepfakes (its training domain) could not be measured here. Cost:
~2.8 s per clip on a Quadro T2000 (total ~9-10 s for a 5 s clip); set `SENTINEL_DFDC=0` to disable it.
Crops are approximated from this project's cached 224 px crops (the same approximation is used live).

### Videos without a face, and the optional external detector (Sightengine)

The local models need one clearly visible face. Videos without one (landscapes, objects, AI scenes) are no longer
rejected: they get the file-label check, and - if configured - the external detector, which looks at whole frames.

The external detector is **opt-in** and uses your own Sightengine account (free plan: 2,000 operations/month,
500/day). Copy `.env.example` to `.env` and fill in `SIGHTENGINE_API_USER` / `SIGHTENGINE_API_SECRET` from
dashboard.sightengine.com, then restart the API (`/health` shows `external_detector`). **When enabled, every
analysed video is uploaded to sightengine.com**, and each report says so. It calls the synchronous video endpoint
with `genai` (AI-generated video, any scene) and `deepfake` (face swaps; if your plan refuses it, the call is
retried with `genai` only). Rules (`sentinel/pipeline.py::decide`): video score >= 0.80 -> fake; a local "real"
with score >= 0.5 -> uncertain; a score <= 0.20 can confirm "real" only when face swaps were checked too, or the
video has no face. **Free plan:** Sightengine's free plan has no video analysis, so `SIGHTENGINE_MODE=auto` falls back to sending
3 evenly spaced frames to its image API (measured cost: 30 operations per video with `genai,deepfake`, i.e. about
66 videos/month or 16/day on the free plan; `SIGHTENGINE_MODELS=genai` halves it). Live test on the 5 DigiFakeAV
sample clips: all 5 correct with wide margins - fakes scored 0.91, 0.99, 0.99 and reals 0.10, 0.05 (including
`real_videos_29`, which the local models could not decide). **These thresholds are still provisional**: 5 clips
are not a calibration; a proper one needs ~100+ clips (~3,000 operations, more than a free month).

### Removing labels vs. degrading the video (what can and cannot bypass detection)

Measured with a DigiFakeAV fake sent through Sightengine's pixel-based AI detector:

| What was done to the AI video | Sightengine score | Verdict now |
|---|---|---|
| C2PA/metadata stripped, pixels untouched | 0.99 | **fake** - removing labels does not bypass pixel analysis |
| downscaled to 480p, normal compression | 0.83 | fake |
| same size, strong compression (crf 28) | 0.17 | missed by the detector |
| downscaled to 360p (+ strong compression) | 0.02-0.04 | missed by the detector |

Heavy compression and downscaling erase the traces generators leave, and no detector can recover evidence that
is gone. So `sentinel/quality.py` flags such inputs (short side < 480 px, or < 0.06 H.264-equivalent bits per
pixel) and the pipeline then **refuses to say "real"** ("uncertain - too degraded to verify"); it never creates a
"fake" verdict. Trade-off: one real DigiFakeAV sample (0.053 bpp) is now "uncertain" instead of "real", and many
heavily compressed social-media videos will be too. These limits come from a single measured clip and are a
heuristic. Every analysis is summarised (no video data) in `logs/analyses.jsonl`, including Sightengine errors
such as an exhausted daily quota - in that case the portal shows a red warning that only local checks ran.

### Images, speed, quota guard and reports

- **Images** (JPG/PNG/WEBP) are accepted too: embedded-label check, a resolution check and Sightengine's image models
  (`genai` + `deepfake`, 10 operations per image). The local face/pulse/voice models are video models and do not run
  on images. Live test: an AI frame scored 0.99 -> fake, a real frame 0.10 -> real, ~1-2 s each.
- **Speed**: the Sightengine call runs in a background thread while the GPU works, so its ~5 s is hidden; a warm
  5 s video now takes ~10.7 s (was ~17 s).
- **Quota guard** (`sentinel/external.py`): the app counts its own Sightengine operations in
  `logs/sightengine_usage.json` and skips the call with a clear message before it would exceed
  `SIGHTENGINE_DAILY_LIMIT` (default 500) or `SIGHTENGINE_MONTHLY_LIMIT` (default 2000). Calls made outside this app
  are not counted. `/health` and the portal sidebar show today's and this month's usage.
- **Reports**: the portal offers a plain-text summary and the full JSON report for download, and a sidebar list of
  recent analyses (from `logs/analyses.jsonl`).

### Voice files (WAV / MP3 / M4A / FLAC / OGG / Opus)

Voice recordings are analysed on their own: embedded-label check, audio quality check and the voice model, with a
per-3 s-window score and flagged segments. The threshold (`weights/audio_calibration.json`,
`scripts/calibrate_audio.py`) is chosen on the ASVspoof dev split for <= 3 % false alarms and measured on the eval
split, whose attacks A07-A19 never appear in training.

**Codec problem found and fixed.** The first voice model (trained on lossless studio audio only) called genuine
recordings fake purely because of the file format: the same real voice scored 0.00 as FLAC but 1.00 as MP3 192k and
0.99 as Opus 32k (MP3 AUC 0.531 = guessing). `scripts/augment_asvspoof_codecs.py` added 12,000 training copies
(plus dev/test copies) passed through MP3, AAC, Opus, Vorbis and 8 kHz telephone codecs - genuine and fake alike -
and the model was retrained (`weights/audio.pt`, the old one kept as `audio_clean_only.pt`). Unseen-attack test:

| Format | old AUC | new AUC | real voices flagged | fake voices caught |
|---|---|---|---|---|
| MP3 | 0.531 | **0.988** | 3.8 % | 91.9 % |
| Opus | 0.916 | **0.994** | 0.7 % | 91.2 % |
| Vorbis | 0.961 | **0.994** | 0.0 % | 87.9 % |
| AAC | 0.989 | **0.998** | 0.4 % | 92.8 % |
| telephone (8 kHz) | 0.980 | **0.996** | 2.3 % | 93.1 % |
| clean | 0.991 | **0.996** | 0.2 % | 88.7 % |

Overall: AUC 0.9925, 0.9 % false alarms, 99.8 % precision. Live API test: 21/21 genuine and fake ASVspoof files
correct in WAV, MP3 192k/64k, AAC and Opus.

**Modern and real-world voices (In-the-Wild + MLAAD).** The codec model was at chance on real-world deepfakes
(In-the-Wild, AUC 0.498, flagging 71 % of genuine voices) and *inverted* on modern TTS (MLAAD, AUC 0.216). Over a
slow connection, balanced subsets were fetched with `scripts/download_voice_subsets.py` (In-the-Wild clips read
straight out of the 7.8 GB zip with HTTP range requests; 4,088 clips of all 54 speakers; MLAAD-tiny: 25 files from
each of 79 TTS systems + genuine audiobook speech) and featurised with `scripts/ingest_voice_datasets.py`, split
**by speaker** (In-the-Wild) and **by TTS system** (MLAAD). `scripts/train_audio_multi.py` trained on ASVspoof
(+codecs), In-the-Wild, MLAAD and DigiFakeAV voices with fixed domain shares, selecting on the mean per-domain dev
AUC. The threshold is the strictest per-domain dev threshold for <= 3 % false alarms
(`scripts/evaluate_voice_domains.py`); the uncertain band is measured in log-odds (+-1.0). Held-out test splits:

| Test split (all unseen) | codec model AUC | **installed model AUC** | real flagged | fakes caught |
|---|---|---|---|---|
| In-the-Wild, unseen speakers (858) | 0.498 | **0.975** | 0.0 % | 84.4 % |
| MLAAD, 20 unseen TTS systems (868) | 0.216 | **0.993** | 0.0 % | 59.9 % |
| ASVspoof eval, unseen attacks + codecs (15,000) | 0.992 | 0.976 | 0.1 % | 72.3 % |
| DigiFakeAV echomimic voices (113) | 0.542 | 0.492 | 0.0 % | 8.5 % |

The strict threshold trades recall for almost no false alarms. Live API test on unseen files: 18/22 correct,
2 uncertain, 2 missed fakes (a Mandela deepfake, one Cartesia Sonic-3 clip), 0 genuine voices flagged. Still
unsolved: DigiFakeAV's talking-head voice generator. MLAAD spoofs are CC-BY-NC (non-commercial use only).
Models kept for comparison: `audio_clean_only.pt`, `audio_codec.pt`, `audio_modern.pt` (not used), `audio_multi.pt`
(= installed `audio.pt`). Voice files must be at least 1 s long.

To get a trustworthy detector: get FaceForensics++ / Celeb-DF / DFDC access (forms), preprocess them with
`scripts/preprocess.py`, retrain, and refit fusion on >= 100 real clips that no branch trained on.

What the unit tests prove: with a synthetic clip carrying a planted pulse, the pipeline recovers the heart rate to
within 3.5 bpm and separates it from a no-pulse clip by > 6 dB SNR (`docs/rppg_demo.png`); a phase break in a tone is
localised to +-0.06 s; fusion beats every single branch on simulated logits and copes with missing branches.
`pytest` passes (including the PyTorch and pipeline tests).

## Quick start

```bash
pip install -r requirements.txt        # also needs ffmpeg on PATH
pip install facenet-pytorch --no-deps pillow tqdm   # MTCNN; --no-deps because its metadata pins an old torch
pytest                                 # signal/fusion/pipeline tests; torch tests run if torch is installed
python scripts/demo_rppg.py --synthetic --out docs/rppg_demo.png
```

## Run it on your own Windows PC (NVIDIA GPU)

Open **Command Prompt** in the project folder:

```bat
setup_windows.bat                      :: venv + CUDA PyTorch + deps + ffmpeg check (needs internet, ~3 GB)
.venv\Scripts\activate
python -m pytest -q                    :: includes the PyTorch tests, which have never been run
python scripts\smoke_test.py          :: ~10 min: trains all three branches on SYNTHETIC data, runs fusion,
                                       :: evaluation and the full upload->report pipeline on your GPU
```

The smoke test tells you whether the stack works on your hardware. It cannot tell you anything about real
deepfakes: for that you need the datasets (access forms; they cannot be auto-downloaded), then the commands
in "Train and evaluate" below. After training: `run_portal.bat` opens the portal at http://localhost:8501.
Windows notes: use `--workers 0` or `2` if DataLoader workers misbehave; EfficientNet-B4 with batch 2 x 16
frames needs roughly 8-12 GB of GPU memory - lower `--batch` to 1 (and raise `--accum`) if you run out.

### Train and evaluate (GPU, e.g. Colab / Kaggle — see `notebooks/train_colab.ipynb`)

```bash
# 1. pre-process (resumable). FF++ ≈ 5,000 clips; use --device cuda for MTCNN.
python scripts/preprocess.py --dataset ffpp     --root FaceForensics --splits FaceForensics/splits --out cache --device cuda
python scripts/preprocess.py --dataset celebdf  --root Celeb-DF-v2 --out cache --device cuda
python scripts/preprocess.py --dataset dfdc     --root dfdc --max-videos 10000 --out cache --device cuda
python scripts/preprocess.py --dataset asvspoof --root LA --out cache

# 2. train each branch on its own data
python scripts/train_visual.py --mode baseline --datasets ffpp --out weights_baseline/visual.pt  # single-frame B4
python scripts/train_visual.py --mode joint    --datasets ffpp --out weights/visual.pt           # B4 + TCN
python scripts/train_pulse.py  --datasets ffpp --out weights/pulse.pt
python scripts/train_audio.py  --out weights/audio.pt                                            # ASVspoof

# 3. fit fusion + calibrate FPR ≤ 3 % thresholds on a split no branch trained on (DFDC val has audio)
python scripts/fit_fusion.py --datasets dfdc --weights weights

# 4. measure against the targets
python scripts/evaluate.py --dataset ffpp    --split test --weights weights --baseline-dir weights_baseline --out results/ffpp.json
python scripts/evaluate.py --dataset celebdf --split test --weights weights --out results/celebdf.json   # cross-dataset
python scripts/benchmark.py --video clip10s.mp4 --weights weights                                       # latency
```

### Reproduce what was trained here (open data, 4 GB GPU)

```bash
# audio: ASVspoof 2019 LA parquet mirror -> feature cache (download train/validation/test .parquet first)
python scripts/ingest_asvspoof_parquet.py --train data/asvspoof_hf/train.parquet --val data/asvspoof_hf/validation.parquet \
       --test data/asvspoof_hf/test.parquet --out cache
python scripts/train_audio.py --cache cache --out weights/audio.pt --workers 2

# video: stream a subset of DigiFakeAV (no 43 GB tar downloads), then build pulse windows
python scripts/ingest_digifakeav.py --out cache --device cuda
python scripts/rebuild_pulse.py --cache cache --dataset digifakeav
python scripts/train_visual.py --mode joint --datasets digifakeav --out weights/visual.pt --batch 3 --accum 2 --workers 0
python scripts/train_pulse.py  --datasets digifakeav --out weights/pulse.pt

# fusion on clips no branch trained on (weights on one half, thresholds on the other)
python scripts/fit_fusion.py --datasets digifakeav --split val seen_test --weights weights --calib-frac 0.5 --min-real 15
python scripts/evaluate.py   --dataset digifakeav --split test --weights weights --require-pulse --out results/v2_test_portal.json
```

4 GB GPU notes (measured on a Quadro T2000): `train_visual.py` uses activation checkpointing by default
(3 clips x 16 frames peak 2.3 GiB; ~0.65 s per clip). With `--workers 2` and `cudnn.benchmark=True` it produced
non-finite losses from step 1 on this GPU; the cause was not isolated, so the script uses `--workers 0`, benchmark off,
and the training loop now skips a non-finite step (logging it) and aborts only after 10 consecutive ones.
Set `OMP_NUM_THREADS=1` for multi-process preprocessing - without it six workers ran ~250x slower.

### Run the portal

```bash
SENTINEL_WEIGHTS=weights uvicorn api.main:app --port 8000        # GET /health, POST /analyze
SENTINEL_API_URL=http://localhost:8000 streamlit run app/streamlit_app.py
```

If weights are missing `/health` reports `degraded` and `/analyze` returns 503 — it never invents a result.
The report contains the fake probability, per-branch scores, suspicious time segments, Grad-CAM heatmaps of
the most suspicious frames and the extracted pulse signal.

## Design decisions worth knowing

- **Identity-disjoint splits.** FF++ uses the official split files; DFDC is split by `original` source video so
  a real clip and its fakes never straddle train/test. Celeb-DF is test-only (cross-dataset).
- **Branches are trained where their labels live.** FF++ has no audio, so the voice branch trains on ASVspoof
  2019 LA. The fusion layer is then fitted on DFDC (which has video *and* audio) using a split none of the
  branches trained on. Fitting fusion on a branch's own training data would learn over-confident weights.
  Note DFDC labels mark *either* video or audio manipulation, so per-branch labels there are noisy.
- **Missing modality is normal.** Fusion is trained with modality dropout and carries one calibrated threshold
  per set of available branches (`weights/fusion.json`, keys like `"110"` = no audio).
- **End-to-end visual training.** The backbone and TCN train jointly on 16-frame clips (every other cached
  frame, random offset). Training the TCN on features from a separately fine-tuned backbone would see
  over-fitted training features. A `--mode baseline` run gives the single-frame comparison model.
- **Threshold, not 0.5.** The "FPR < 3 %" objective is met by choosing the threshold on held-out real clips
  (`metrics.threshold_for_fpr`). With few real validation clips (< 100) that threshold is statistically noisy —
  `fit_fusion.py` warns when this happens.
- **Train/inference parity.** Cached crops are JPEG q95; the live pipeline applies the same round-trip.

## Known limitations

- **Compression attenuates rPPG.** H.264 at c23 and social-media re-encoding weaken the sub-1 % colour changes
  that carry the pulse, in real and fake videos alike. Expect the pulse branch to be weaker alone than in the
  brief's motivation; the fusion exists precisely so the other branches carry the decision when it is.
  Motion, lighting changes, heavy make-up and dark skin tones lower pulse SNR and can cause false positives.
- **Window length.** The 5 s window gives 0.2 Hz (12 bpm) raw spectral resolution; the shortest supported clip
  is therefore 5 s.
- **Newer generators.** Diffusion/Sora-class video and modern voice cloning may defeat models trained on
  2019–2020 datasets. Re-evaluate on current material before relying on the output.
- **Landmark-motion features** are measured between sampled frames (≈ 0.6 s apart for a 10 s clip), so they
  capture drift, not fast blinking; blink-like cues must be learned implicitly from frame embeddings.
- **Face detection** requires `facenet-pytorch` (MTCNN). Without it (and without OpenCV's Haar cascade, which
  not every OpenCV build ships) the pipeline refuses to run rather than guessing a face location.
- A score is a probability, **not proof**. Do not use it as the sole basis for an accusation, legal claim or
  financial decision.
- Datasets are used under their research licences; do not redistribute them or the cache. No personal data is
  collected by the portal and uploads are deleted after analysis.

## Layout

```
sentinel/
  config.py            shared constants (shapes, bands, limits)
  signals/rppg.py      CHROM, POS, pulse SNR/BPM, window builder          (NumPy/SciPy)
  signals/audio_features.py   log-Mel + phase-coherence maps              (NumPy/SciPy)
  preprocess/          video decoding, face tracking, skin ROI, ffmpeg audio
  data/                dataset adapters, on-disk cache, torch datasets
  models/              VisualNet (B4+TCN, Grad-CAM), PulseNet, AudioNet
  training/loop.py     AMP training loop, early stopping on val AUC
  inference.py         Scorer (branch scoring from arrays)
  fusion.py            late fusion + per-branch-set thresholds
  pipeline.py          upload -> report
  metrics.py           ROC-AUC, F1, FPR, threshold-for-FPR
  synthetic.py         planted-pulse test clips
scripts/               preprocess, train_*, fit_fusion, evaluate, benchmark, demo_rppg
api/main.py            FastAPI          app/streamlit_app.py   portal
tests/                 pytest suite
notebooks/train_colab.ipynb
```
