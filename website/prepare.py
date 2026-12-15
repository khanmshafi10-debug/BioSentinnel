"""Copies the release APK into website/public and fills in version, size and SHA-256.

Download links to earlier versions keep working: vercel.json redirects them to the newest APK.

    .venv\\Scripts\\python.exe website\\prepare.py     (after `flutter build apk --release`)
    cd website && vercel deploy --prod
"""
import hashlib
import json
import re
import shutil
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = HERE.parent / "flutter_app"
APK = APP / "build" / "app" / "outputs" / "flutter-apk" / "app-release.apk"
PUBLIC = HERE / "public"


def main() -> None:
    if not APK.exists():
        raise SystemExit(f"Build the APK first: {APK} is missing")
    version = re.search(r"^version:\s*([\w.+-]+)", (APP / "pubspec.yaml").read_text(encoding="utf-8"), re.M).group(1)
    name = f"BioSentinel-{version.split('+')[0]}.apk"
    downloads = PUBLIC / "downloads"
    downloads.mkdir(parents=True, exist_ok=True)
    previous = {old.name for old in downloads.glob("*.apk")}
    for old in downloads.glob("*.apk"):
        old.unlink()
    shutil.copy2(APK, downloads / name)
    redirect_old_links(previous, name)
    data = (downloads / name).read_bytes()
    values = {
        "APK_FILE": name,
        "VERSION": version.split("+")[0],
        "SIZE": f"{len(data) / 1_000_000:.0f}",
        "SHA256": hashlib.sha256(data).hexdigest(),
        "DATE": date.today().strftime("%d %B %Y").lstrip("0"),
    }
    html = (HERE / "template.html").read_text(encoding="utf-8")
    for k, v in values.items():
        html = html.replace("{{" + k + "}}", v)
    (PUBLIC / "index.html").write_text(html, encoding="utf-8")
    print(f"{name}: {values['SIZE']} MB, sha256 {values['SHA256']}")


def redirect_old_links(previous: set[str], name: str) -> None:
    """Point every earlier /downloads/BioSentinel-x.y.z.apk at the newest APK."""
    path = PUBLIC / "vercel.json"
    config = json.loads(path.read_text(encoding="utf-8"))
    old = previous | {r["source"].rsplit("/", 1)[-1] for r in config.get("redirects", [])}
    old.discard(name)
    config["redirects"] = [{"source": f"/downloads/{o}", "destination": f"/downloads/{name}", "permanent": False}
                           for o in sorted(old)]
    path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
