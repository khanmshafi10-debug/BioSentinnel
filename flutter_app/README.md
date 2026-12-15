# BioSentinel — Flutter app

A Flutter mobile app for BioSentinel deepfake forensics, laid out like the saved homepage
(`../www.crowdstrike.com/en-us/index.html`) using the snapshot's own fonts,
images, icons and copy.

## Run

```bash
flutter pub get
flutter run            # Android emulator / device (minSdk 24, compileSdk 36)
```

In Android Studio: open this folder, pick a Pixel emulator, press Run.

Local web preview (from the parent folder): build with
`flutter build web --release --no-web-resources-cdn`, then serve
`build/web` (e.g. `python -m http.server 8085 --directory build/web`) and
open http://localhost:8085.

## Deepfake Scanner (live AI)

The app sends files to the DeepFake-Sentinel API (`Desktop\deepfake-sentinel`) and shows the full
forensic report: verdict and score gauge, face/pulse/voice branch scores, suspicious segments,
Grad-CAM heatmaps, the rPPG pulse chart, voice window scores, and the provenance, quality and
Sightengine checks. You can open it from the scanner icon in the header, the **Scan media**
button, the menu, or any "Spotted a deepfake?" link.

1. On the PC, start the API: `run_api_for_app.bat` in the deepfake-sentinel folder. It needs the
   `.venv` from `setup_windows.bat` and listens on `0.0.0.0:8000`.
2. In the app, open the scanner and tap the server icon to set the address:
   - Android emulator: `http://10.0.2.2:8000` (default on Android)
   - Flutter web / desktop on the same PC: `http://localhost:8000`
   - Real phone: `http://<PC Wi-Fi IP>:8000` (the script prints it). Same Wi-Fi network, and
     allow port 8000 in Windows Firewall.
3. You can bake in a different default address with
   `flutter run --dart-define=SENTINEL_API_URL=http://192.168.1.20:8000`.

Accepted files: MP4/WebM (5–30 s, one face), JPG/PNG/WEBP, WAV/MP3/M4A/FLAC/OGG/AAC/Opus, up to 100 MB.
The phone saves the server address and the last 20 results on the device.

Code: `lib/data/sentinel/` (API client, report model), `lib/viewmodels/sentinel_view_model.dart`,
`lib/views/sentinel/` (screen, report, charts). Tests: `test/sentinel_test.dart`.

## Structure

```
lib/
  main.dart, app.dart            entry point, MaterialApp, AppScopeHost
  core/theme/                    colors, typography, ThemeData (site tokens)
  core/constants/app_assets.dart asset paths
  core/utils/link_launcher.dart  opens site links / tel: links
  data/models/                   immutable content models
  data/content/site_content.dart all copy + URLs from the snapshot
  viewmodels/                    HomeViewModel, CartViewModel (ChangeNotifier), AppScope
  views/header/                  announcement bar, pinned header
  views/sections/                hero, platform, SI lab, analysts, pricing,
                                 testimonials, solutions, adversaries, footer
  views/overlays/                menu, search, events, cart, dialogs, sheets
  views/common/                  CsButton, SvgIcon, dividers, bar indicator
assets/
  images/  WebP versions of the snapshot's AVIF/JPG/PNG images
  icons/   SVGs from the asset server and the site's SVG sprite
  fonts/   Neue Haas Grotesk Display + Sharp Sans (TTF from WOFF2)
```

## Tests

```bash
flutter analyze
flutter test
```

Tests cover rendering every section without overflow at 360/393/412 dp
widths, menu drill-down, and the cart and billing view-model rules.

## Notes

- Fonts, logos and imagery are CrowdStrike's proprietary assets copied
  from the local snapshot; keep this build for personal or internal use.
- Two icons the snapshot did not include (shopping cart, social glyphs that
  were embedded bitmaps) were redrawn as vector SVGs in the same style.
