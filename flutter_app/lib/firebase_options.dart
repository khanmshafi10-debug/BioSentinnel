// Firebase project biosentinel-app-0740 (apps registered with `firebase apps:create`).
// These keys identify the app to Firebase; they are not secrets. Access to data
// is controlled by Firebase Authentication and the rules in firestore.rules.
import 'package:firebase_core/firebase_core.dart' show FirebaseOptions;
import 'package:flutter/foundation.dart' show defaultTargetPlatform, kIsWeb, TargetPlatform;

class DefaultFirebaseOptions {
  static FirebaseOptions get currentPlatform {
    if (kIsWeb) return web;
    return switch (defaultTargetPlatform) {
      TargetPlatform.android => android,
      _ => throw UnsupportedError('BioSentinel uses Firebase on Android and the web only.'),
    };
  }

  static const FirebaseOptions web = FirebaseOptions(
    apiKey: 'AIzaSyBnWTErAe0BYWt-G9mS28NUlpcTkc6OEds',
    appId: '1:221178583798:web:1aa83dd9f455010eb26ad7',
    messagingSenderId: '221178583798',
    projectId: 'biosentinel-app-0740',
    authDomain: 'biosentinel-app-0740.firebaseapp.com',
    storageBucket: 'biosentinel-app-0740.firebasestorage.app',
    measurementId: 'G-D21JK3WVZH',
  );

  static const FirebaseOptions android = FirebaseOptions(
    apiKey: 'AIzaSyB6y7hyit4IIP1OiTVbsJy5uq3s_KaRENQ',
    appId: '1:221178583798:android:1bb1106de5da726eb26ad7',
    messagingSenderId: '221178583798',
    projectId: 'biosentinel-app-0740',
    storageBucket: 'biosentinel-app-0740.firebasestorage.app',
  );
}
