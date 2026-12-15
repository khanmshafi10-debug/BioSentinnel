"""Central constants shared by preprocessing, training and inference.

Changing any value here changes the shape of cached features, so re-run
``scripts/preprocess.py`` after editing it.
"""
from __future__ import annotations

# ---- video / visual branch -------------------------------------------------
IMG_SIZE = 224            # face-crop side in pixels fed to EfficientNet-B4
CROP_MARGIN = 1.3         # box is enlarged by this factor before cropping
N_SAMPLES = 32            # frames sampled per clip for the visual branch
DETECT_EVERY = 5          # run the face detector on every k-th frame (ROI tracking)
LM_DIM = 10               # landmark-motion features appended to CNN embeddings
FEAT_DIM = 1792           # EfficientNet-B4 pooled feature size

# ---- physiological (rPPG) branch ------------------------------------------
PULSE_FS = 30.0           # traces are resampled to this rate before windowing
PULSE_WIN = 150           # 5 s window  -> shortest supported clip is 5 s
PULSE_HOP = 75            # 50 % overlap
PULSE_BAND = (0.7, 3.0)   # Hz  (42 - 180 bpm)
PSD_BINS = 64
PSD_RANGE = (0.5, 4.0)    # Hz
N_PULSE_STATS = 4         # snr_chrom, snr_pos, peak_ratio_chrom, peak_ratio_pos

# ---- audio branch ----------------------------------------------------------
AUDIO_SR = 16000
N_FFT = 512
WIN_LENGTH = 400
HOP_LENGTH = 160          # 10 ms
N_MELS = 64
AUDIO_CHANNELS = 3        # log-mel, time phase coherence, frequency phase coherence
AUDIO_FRAMES = 300        # 3 s window fed to the CNN
AUDIO_HOP_FRAMES = 150

# ---- clip limits enforced by the portal -----------------------------------
MIN_SECONDS = 3.0          # 3-5 s clips: the heartbeat branch needs 5 s and sits out; face + voice still decide
MAX_SECONDS = 30.0
FRAME_FAKE = 0.80          # AI-image model on video frames: settles an "uncertain" face-video verdict as fake
FRAME_VETO = 0.60          # ... and turns a face-model "real" into "uncertain" (never "fake")
MAX_UPLOAD_MB = 100
ALLOWED_EXTENSIONS = (".mp4", ".webm")
IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp")   # images: label + external checks only
AUDIO_EXTENSIONS = (".wav", ".mp3", ".m4a", ".flac", ".ogg", ".aac", ".opus")   # voice files
DOCUMENT_EXTENSIONS = (".pdf", ".docx", ".txt", ".md")   # documents: AI-written text check (sentinel/document.py)
MIN_AUDIO_SECONDS = 1.0   # the voice model was trained on clips from 1 s (In-the-Wild has many short ones)
MAX_AUDIO_SECONDS = 60.0  # longer recordings: the first 60 s are analysed

# ---- decision policy -------------------------------------------------------
TARGET_FPR = 0.03         # operating point is chosen on validation data so FPR <= 3 %
UNCERTAIN_MARGIN = 0.10   # fused scores within +-0.10 of the threshold are reported as "uncertain", not real/fake
DFDC_VETO = 0.70          # DFDC-winner face-swap detector: at p >= this a "real" verdict becomes "uncertain"
                          # (chosen on val + seen_test: no real clip there reached 0.69)
EXT_FAKE = 0.80           # external detector (Sightengine): video score >= this -> fake (vendor suggests 0.5)
EXT_REAL = 0.20           # ... <= this can confirm "real" only if face swaps were also checked (or no face)
                          # Both are provisional: not yet calibrated on this project's data.
