"""Publish the always-on cloud copy of the AI server to a free Hugging Face Space (public, Gradio SDK).

    .venv\\Scripts\\python.exe tools\\publish_cloud.py --bundle         build cloud/upload/ (the Space's files)
    .venv\\Scripts\\python.exe tools\\publish_cloud.py                  build and upload with the hf CLI login
    .venv\\Scripts\\python.exe tools\\publish_cloud.py --address URL    store the Space address in Firebase

cloud/upload/ holds exactly what the Space contains (it can also be uploaded in the browser, files < 10 MB):
* app.py, README.md, requirements.txt, packages.txt from cloud/space/ (app.py runs api/main.py on port 7860)
* server_files.zip: api/ and sentinel/ code, the small BioSentinel models (weights/*.pt, *.json except
  visual.pt), and the MIT libraries facenet_pytorch and imwatermark with their licenses (their pip metadata
  would downgrade PyTorch).  Nothing else: no .env, logs, data, app or keys.
* visual.pt.part00..: the face model split into 9 MB parts; app.py joins them and checks the SHA-256.
The two public models (DFDC EfficientNet-B7, RoBERTa AI-text) are downloaded in the cloud and checked too.
(Free accounts cannot use Docker Spaces; free Gradio Spaces run on ZeroGPU hardware, used here as CPU.)

Firebase ``config/server.fallback_url`` holds the Space address; apps use it while the PC is offline.
"""
from __future__ import annotations

import hashlib
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sentinel import cloud  # noqa: E402

SPACE_DIR = ROOT / "cloud" / "space"
OUT = ROOT / "cloud" / "upload"
PART = 9 * 1024 * 1024
SPACE_NAME = "biosentinel-ai"
SITE = ROOT / ".venv" / "Lib" / "site-packages"
VENDORED = {"facenet_pytorch": "facenet_pytorch-2.6.0.dist-info", "imwatermark": "invisible_watermark-0.2.0.dist-info"}


def server_files() -> list[Path]:
    files = [p for d in ("api", "sentinel") for p in (ROOT / d).rglob("*.py") if "__pycache__" not in p.parts]
    files += [p for p in sorted((ROOT / "weights").glob("*.pt")) if p.name != "visual.pt"]
    files += sorted((ROOT / "weights").glob("*.json"))
    files += [p for p in [ROOT / "weights_image" / "calibration.json"] if p.exists()]   # model: preloaded on HF
    return sorted(files)


def bundle() -> Path:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    with zipfile.ZipFile(OUT / "server_files.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for p in server_files():
            z.write(p, p.relative_to(ROOT).as_posix())
        for pkg, info in VENDORED.items():
            for p in sorted((SITE / pkg).rglob("*")):
                if p.is_file() and "__pycache__" not in p.parts:
                    z.write(p, p.relative_to(SITE).as_posix())
            for lic in (SITE / info).rglob("LICENSE*"):
                z.write(lic, f"{pkg}/LICENSE")
    data = (ROOT / "weights" / "visual.pt").read_bytes()
    for i in range(0, len(data), PART):
        (OUT / f"visual.pt.part{i // PART:02d}").write_bytes(data[i:i + PART])
    app = (SPACE_DIR / "app.py").read_text(encoding="utf-8")
    app = app.replace("__VISUAL_SHA__", hashlib.sha256(data).hexdigest())
    readme = (SPACE_DIR / "README.md").read_text(encoding="utf-8")
    models = image_models()
    app = app.replace("__IMAGE_MODELS__", repr(models))
    for repo, rev, files, _ in models:
        line = f"  - {repo} {','.join(files)} {rev}\n"
        readme = readme.replace("preload_from_hub:\n", "preload_from_hub:\n" + line, 1)
    (OUT / "app.py").write_text(app, encoding="utf-8", newline="\n")
    (OUT / "README.md").write_text(readme, encoding="utf-8", newline="\n")
    for name in ("requirements.txt", "packages.txt"):
        shutil.copy(SPACE_DIR / name, OUT / name)
    return OUT


# Local folder under weights_image/ -> public Hugging Face repo and pinned revision.
IMAGE_REPOS = {
    "commfor_lowq": ("Thermostatic/community-forensics-low-quality-detector-2026-08",
                     "6fca3e7f4365363ee5c0fdb1a17d73917d54413d"),
    "commfor_frontier": ("Thermostatic/community-forensics-frontier-detector-2026-08",
                         "16db135220b318d811b207db576d90368980b595"),
    "commfor_orig": ("OwensLab/commfor-model-384", "6076002bf0d9dd37537f965ee2f06f826c333b61"),
    "siglip": ("Ateeqq/ai-vs-human-image-detector", "60e82406916921b823616bee33397baab38af3f0"),
}


def image_models() -> list[tuple[str, str, list[str], str]]:
    """(repo, revision, files, sha256 of model.safetensors) for each installed AI-image model, in order."""
    import json
    cal = ROOT / "weights_image" / "calibration.json"
    if not cal.exists():
        return []
    names = json.loads(cal.read_text())["model"]
    out = []
    for name in [names] if isinstance(names, str) else names:
        repo, rev = IMAGE_REPOS[name]
        folder = ROOT / "weights_image" / name
        files = sorted(p.name for p in folder.iterdir() if p.suffix in (".json", ".safetensors"))
        out.append((repo, rev, files, hashlib.sha256((folder / "model.safetensors").read_bytes()).hexdigest()))
    return out


def space_url(space: str) -> str:
    return f"https://{space.replace('/', '-').replace('_', '-').replace('.', '-').lower()}.hf.space"


def main() -> None:
    if "--address" in sys.argv:
        url = sys.argv[sys.argv.index("--address") + 1]
        cloud.publish_fallback_url(url)
        print(f"{url} stored in Firebase (config/server.fallback_url)")
        return
    out = bundle()
    for p in sorted(out.iterdir()):
        print(f"{p.name:28} {p.stat().st_size / 1e6:7.2f} MB")
    if "--bundle" in sys.argv:
        return
    from huggingface_hub import HfApi
    api = HfApi()
    space = f"{api.whoami()['name']}/{SPACE_NAME}"
    api.create_repo(space, repo_type="space", space_sdk="docker", private=False, exist_ok=True)
    api.upload_folder(repo_id=space, repo_type="space", folder_path=out, commit_message="BioSentinel cloud server")
    cloud.publish_fallback_url(space_url(space))
    print(f"Space: https://huggingface.co/spaces/{space}  address {space_url(space)} stored in Firebase")


if __name__ == "__main__":
    main()
