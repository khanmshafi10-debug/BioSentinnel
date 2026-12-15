import 'package:flutter/widgets.dart';

import '../core/firebase/firebase_bootstrap.dart';
import '../data/auth/auth_repository.dart';
import '../data/auth/firebase_auth_service.dart';
import '../data/sentinel/cloud_store.dart';
import 'auth_view_model.dart';
import 'cart_view_model.dart';
import 'home_view_model.dart';
import 'sentinel_view_model.dart';

/// Owns the view models for the lifetime of the app and disposes them.
class AppScopeHost extends StatefulWidget {
  const AppScopeHost({super.key, required this.child, this.authRepository, this.sentinel});

  final Widget child;

  /// Override for tests. The app uses Firebase when it started, otherwise
  /// local accounts in encrypted device storage.
  final AuthService? authRepository;

  /// Override for tests; defaults to the HTTP client and device storage.
  final SentinelViewModel? sentinel;

  @override
  State<AppScopeHost> createState() => _AppScopeHostState();
}

class _AppScopeHostState extends State<AppScopeHost> {
  final HomeViewModel _home = HomeViewModel();
  final CartViewModel _cart = CartViewModel();
  late final AuthService _service =
      widget.authRepository ?? (FirebaseBootstrap.ready ? FirebaseAuthService() : AuthRepository());
  late final AuthViewModel _auth = AuthViewModel(_service);
  late final SentinelViewModel _sentinel = widget.sentinel ?? SentinelViewModel();
  String? _boundUid;

  @override
  void initState() {
    super.initState();
    _sentinel.tokenProvider ??= _auth.idToken;
    _auth.addListener(_syncAccount);
    _auth.restore();
  }

  /// Saved scans and the published server address belong to the signed-in
  /// account: load them on sign-in, drop them on sign-out.
  void _syncAccount() {
    final uid = _auth.status == AuthStatus.signedIn ? _auth.user?.uid : null;
    if (uid == _boundUid) return;
    _boundUid = uid;
    if (_service is! FirebaseAuthService) {
      if (uid == null) _sentinel.attachAccount(null);
      return;
    }
    _sentinel.attachAccount(uid == null ? null : FirestoreScanStore(uid));
    _sentinel.attachDirectory(uid == null ? null : FirestoreServerDirectory());
  }

  @override
  void dispose() {
    _home.dispose();
    _cart.dispose();
    _auth.removeListener(_syncAccount);
    _auth.dispose();
    _sentinel.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) =>
      AppScope(home: _home, cart: _cart, auth: _auth, sentinel: _sentinel, child: widget.child);
}

/// Exposes the view models; widgets subscribe with [ListenableBuilder].
class AppScope extends InheritedWidget {
  const AppScope({
    super.key,
    required this.home,
    required this.cart,
    required this.auth,
    required this.sentinel,
    required super.child,
  });

  final HomeViewModel home;
  final CartViewModel cart;
  final AuthViewModel auth;
  final SentinelViewModel sentinel;

  static AppScope of(BuildContext context) {
    final scope = context.getInheritedWidgetOfExactType<AppScope>();
    assert(scope != null, 'AppScope not found in widget tree');
    return scope!;
  }

  @override
  bool updateShouldNotify(AppScope oldWidget) =>
      home != oldWidget.home || cart != oldWidget.cart || auth != oldWidget.auth || sentinel != oldWidget.sentinel;
}
