import 'package:firebase_core/firebase_core.dart';
import 'package:flutter/foundation.dart';

import '../../firebase_options.dart';

/// Starts Firebase once at launch. When it cannot start (no network on first
/// run is fine; a broken configuration is not), the app falls back to local
/// accounts so it still opens.
abstract final class FirebaseBootstrap {
  static bool _ready = false;

  /// True when Firebase Auth and Firestore can be used.
  static bool get ready => _ready;

  static Future<void> init() async {
    if (_ready) return;
    try {
      await Firebase.initializeApp(options: DefaultFirebaseOptions.currentPlatform);
      _ready = true;
    } catch (e) {
      debugPrint('BioSentinel: Firebase is not available ($e). Using local accounts.');
      _ready = false;
    }
  }
}
