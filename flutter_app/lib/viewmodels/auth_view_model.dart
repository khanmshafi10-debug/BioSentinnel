import 'package:flutter/foundation.dart';

import '../data/auth/auth_service.dart';

enum AuthStatus { loading, signedOut, signedIn }

/// Sign-in state for the whole app.
class AuthViewModel extends ChangeNotifier {
  AuthViewModel(this._repo);

  final AuthService _repo;
  String? _notice;

  AuthStatus _status = AuthStatus.loading;
  AppUser? _user;
  bool _busy = false;
  String? _error;
  DateTime? _lockedUntil;
  bool _disposed = false;

  AuthStatus get status => _status;
  AppUser? get user => _user;
  bool get busy => _busy;
  String? get error => _error;
  DateTime? get lockedUntil => _lockedUntil;

  /// A success message to show once, e.g. "Reset link sent".
  String? get notice => _notice;

  /// Proof of sign-in for the AI server (null for local accounts).
  Future<String?> idToken() => _repo.idToken();

  Future<void> restore() async {
    AppUser? user;
    try {
      user = await _repo.currentUser();
    } on Exception {
      user = null; // unreadable session: ask the user to sign in again
    }
    _user = user;
    _status = user == null ? AuthStatus.signedOut : AuthStatus.signedIn;
    _notify();
  }

  Future<bool> signIn(String email, String password) =>
      _run(() => _repo.signIn(email: email, password: password));

  Future<bool> signUp(String name, String email, String password) =>
      _run(() => _repo.signUp(name: name, email: email, password: password));

  /// Sends a password-reset email. Returns true when it was sent.
  Future<bool> sendPasswordReset(String email) async {
    final ok = await _run(() => _repo.sendPasswordReset(email));
    if (ok) {
      _notice = 'If an account exists for ${email.trim()}, a reset link is on its way. Check your inbox.';
      _notify();
    }
    return ok;
  }

  Future<bool> changePassword(String current, String next) {
    final u = _user;
    if (u == null) return Future.value(false);
    return _run(
      () => _repo.changePassword(email: u.email, currentPassword: current, newPassword: next),
      keepSession: true,
    );
  }

  Future<void> signOut() async {
    await _repo.signOut();
    _user = null;
    _error = null;
    _notice = null;
    _lockedUntil = null;
    _status = AuthStatus.signedOut;
    _notify();
  }

  void clearError() {
    if (_error == null && _lockedUntil == null && _notice == null) return;
    _error = null;
    _lockedUntil = null;
    _notice = null;
    _notify();
  }

  Future<bool> _run(Future<AuthResult> Function() action, {bool keepSession = false}) async {
    if (_busy) return false;
    _busy = true;
    _error = null;
    _notice = null;
    _notify();
    try {
      final result = await action();
      switch (result) {
        case AuthSuccess(:final user):
          _user = user;
          _lockedUntil = null;
          if (!keepSession) _status = AuthStatus.signedIn;
          return true;
        case AuthDone():
          return true;
        case AuthFailure(:final message, :final lockedUntil):
          _error = message;
          _lockedUntil = lockedUntil;
          return false;
      }
    } on Exception {
      _error = 'Something went wrong. Please try again.';
      return false;
    } finally {
      _busy = false;
      _notify();
    }
  }

  void _notify() {
    if (!_disposed) notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }
}
