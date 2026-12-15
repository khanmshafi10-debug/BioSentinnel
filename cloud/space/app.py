"""BioSentinel AI server: always-on cloud copy (Hugging Face Space, free tier).

Runs the same FastAPI server as the owner's PC (api/main.py: GET /health, POST /analyze) on port 7860, with a
small status page at /. The BioSentinel app switches here automatically while the PC server is offline.
Inference runs on CPU. Scans need a signed-in BioSentinel account (Firebase ID token), as on the PC.

Files (made by tools/publish_cloud.py --bundle on the PC):
* server_files.zip: api/ and sentinel/ code, the small BioSentinel models, and two vendored MIT libraries
  (facenet_pytorch, imwatermark) whose pip metadata would otherwise downgrade PyTorch;
* visual.pt.part*: the face model in <10 MB parts, joined here and checked against the PC's SHA-256.
Public models: the AI-text RoBERTa is pre-downloaded by the Space (README preload_from_hub); the DFDC-winner
EfficientNet-B7 is downloaded from its GitHub release on first start. Both are checked against the PC's copies.
"""
from __future__ import annotations

# Free Hugging Face Spaces run on ZeroGPU hardware, which requires the `spaces` package to be imported before torch
# and at least one @spaces.GPU function. BioSentinel runs on CPU (SENTINEL_DEVICE=cpu below); the GPU function only
# reports the GPU and is never called by the server.
try:
    import spaces
except ImportError:  # running outside Hugging Face
    spaces = None

import hashlib
import json
import os
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.chdir(HERE)

VISUAL_SHA = "__VISUAL_SHA__"
DFDC_FILE = "final_111_DeepFakeClassifier_tf_efficientnet_b7_ns_0_36"
DFDC_URL = f"https://github.com/selimsef/dfdc_deepfake_challenge/releases/download/0.0.1/{DFDC_FILE}"
DFDC_SHA = "9db77ab9318863e2f8ab287c8eb83c2232584b82dc2fb41f1d614ddd7900cccb"
TEXT_REPO = "fakespot-ai/roberta-base-ai-text-detection-v1"
TEXT_REV = "f9cdb14d1f8b105f597d80fa7b56f20c6ea0e9db"
TEXT_FILES = ["config.json", "merges.txt", "model.safetensors", "special_tokens_map.json", "tokenizer.json",
              "tokenizer_config.json", "vocab.json"]
TEXT_SHA = "adc87ded15a8fbea26dec51a747adfd59ad1e9021073287e7e5e29209564e56c"
# AI-image detectors, in the order weights_image/calibration.json lists them: (repo, revision, files, sha256 of
# model.safetensors). Filled in by tools/publish_cloud.py.
IMAGE_MODELS = __IMAGE_MODELS__


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def prepare() -> None:
    zipfile.ZipFile(HERE / "server_files.zip").extractall(HERE)   # every start: always the uploaded code
    visual = HERE / "weights" / "visual.pt"
    if not visual.exists() or sha256(visual) != VISUAL_SHA:
        with visual.open("wb") as out:
            for part in sorted(HERE.glob("visual.pt.part*")):
                out.write(part.read_bytes())
        if sha256(visual) != VISUAL_SHA:
            raise RuntimeError("weights/visual.pt does not match the PC's copy")
    dfdc = HERE / "weights" / "dfdc" / DFDC_FILE
    if not dfdc.exists():
        dfdc.parent.mkdir(parents=True, exist_ok=True)
        tmp = dfdc.with_name(DFDC_FILE + ".download")
        urllib.request.urlretrieve(DFDC_URL, tmp)
        if sha256(tmp) != DFDC_SHA:
            raise RuntimeError("downloaded DFDC model does not match the PC's copy")
        tmp.rename(dfdc)
    from huggingface_hub import snapshot_download
    text = Path(snapshot_download(TEXT_REPO, revision=TEXT_REV, allow_patterns=TEXT_FILES))
    if sha256(text / "model.safetensors") != TEXT_SHA:
        raise RuntimeError("AI-text model does not match the PC's copy")
    os.environ.setdefault("SENTINEL_TEXT_WEIGHTS", str(text))
    image_dirs = []
    for repo, rev, files, sha in IMAGE_MODELS:
        d = Path(snapshot_download(repo, revision=rev, allow_patterns=files))
        if sha256(d / "model.safetensors") != sha:
            raise RuntimeError(f"AI-image model {repo} does not match the PC's copy")
        image_dirs.append(str(d))
    if image_dirs:
        os.environ.setdefault("SENTINEL_IMAGE_MODEL_DIR", os.pathsep.join(image_dirs))
        os.environ.setdefault("SENTINEL_IMAGE_WEIGHTS", str(HERE / "weights_image"))


os.environ.setdefault("SENTINEL_WEIGHTS", "weights")
os.environ.setdefault("SENTINEL_DEVICE", "cpu")
os.environ.setdefault("FIREBASE_PROJECT_ID", "biosentinel-app-0740")
prepare()

if spaces is not None:
    @spaces.GPU(duration=15)
    def gpu_name() -> str:
        import torch
        return torch.cuda.get_device_name(0)

import gradio as gr  # noqa: E402
from api.main import app as api  # noqa: E402  - /health and /analyze, models load at start-up


def status() -> dict:
    try:
        with urllib.request.urlopen("http://127.0.0.1:7860/health", timeout=10) as r:
            return json.loads(r.read())
    except Exception as e:  # noqa: BLE001
        return {"status": "starting", "detail": str(e)}


with gr.Blocks(title="BioSentinel AI") as demo:
    gr.Markdown(
        "# BioSentinel AI cloud server\n"
        "Always-on copy of the BioSentinel AI server. The BioSentinel Android app uses it automatically while "
        "the main server is offline. Scans need a signed-in BioSentinel account.")
    out = gr.JSON(label="Server status")
    demo.load(status, outputs=out)

app = gr.mount_gradio_app(api, demo, path="/")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=7860, timeout_keep_alive=75)
