import 'package:flutter/material.dart';

import 'core/theme/app_theme.dart';
import 'data/auth/auth_service.dart';
import 'viewmodels/app_scope.dart';
import 'viewmodels/sentinel_view_model.dart';
import 'views/auth/auth_gate.dart';

class BioSentinelApp extends StatelessWidget {
  const BioSentinelApp({super.key, this.authRepository, this.sentinel});

  /// Override for tests; defaults to Firebase accounts.
  final AuthService? authRepository;

  /// Override for tests; defaults to the live DeepFake-Sentinel API client.
  final SentinelViewModel? sentinel;

  @override
  Widget build(BuildContext context) {
    return AppScopeHost(
      authRepository: authRepository,
      sentinel: sentinel,
      child: MaterialApp(
        title: 'BioSentinel: We Stop Deepfakes with Multimodal AI Forensics',
        debugShowCheckedModeBanner: false,
        theme: AppTheme.light(),
        builder: (context, child) {
          // Keep the web layout proportions: clamp extreme accessibility
          // text scaling so headings never overflow narrow phones.
          final mq = MediaQuery.of(context);
          return MediaQuery(
            data: mq.copyWith(textScaler: mq.textScaler.clamp(minScaleFactor: 0.9, maxScaleFactor: 1.3)),
            child: child ?? const SizedBox.shrink(),
          );
        },
        home: const AuthGate(),
      ),
    );
  }
}
