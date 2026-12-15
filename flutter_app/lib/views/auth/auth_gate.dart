import 'package:flutter/material.dart';

import '../../core/theme/app_colors.dart';
import '../../viewmodels/app_scope.dart';
import '../../viewmodels/auth_view_model.dart';
import '../common/brand_wordmark.dart';
import '../home_page.dart';
import 'login_page.dart';

/// Shows the login screen until the user is signed in, then the home page.
class AuthGate extends StatelessWidget {
  const AuthGate({super.key});

  @override
  Widget build(BuildContext context) {
    final auth = AppScope.of(context).auth;
    return ListenableBuilder(
      listenable: auth,
      builder: (context, _) {
        final Widget page = switch (auth.status) {
          AuthStatus.loading => const _Splash(key: ValueKey('splash')),
          AuthStatus.signedOut => const LoginPage(key: ValueKey('login')),
          AuthStatus.signedIn => const HomePage(key: ValueKey('home')),
        };
        return AnimatedSwitcher(duration: const Duration(milliseconds: 300), child: page);
      },
    );
  }
}

class _Splash extends StatelessWidget {
  const _Splash({super.key});

  @override
  Widget build(BuildContext context) {
    return const Scaffold(
      backgroundColor: AppColors.white,
      body: Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            BrandWordmark(height: 38),
            SizedBox(height: 24),
            SizedBox(width: 24, height: 24, child: CircularProgressIndicator(strokeWidth: 2.5, color: AppColors.red)),
          ],
        ),
      ),
    );
  }
}
