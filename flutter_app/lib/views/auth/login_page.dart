import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../core/constants/app_assets.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_text_styles.dart';
import '../../data/auth/password_policy.dart';
import '../../viewmodels/app_scope.dart';
import '../common/brand_wordmark.dart';
import '../common/cs_button.dart';
import 'password_widgets.dart';

/// Sign in / create account screen. Accounts live in Firebase Authentication.
class LoginPage extends StatefulWidget {
  const LoginPage({super.key});

  @override
  State<LoginPage> createState() => _LoginPageState();
}

class _LoginPageState extends State<LoginPage> {
  // Replaced (not reset) when the mode changes: a new key clears the error
  // messages but keeps what the user typed. FormState.reset() would also
  // wipe the email and name fields.
  GlobalKey<FormState> _formKey = GlobalKey<FormState>();
  final _name = TextEditingController();
  final _email = TextEditingController();
  final _password = TextEditingController();
  final _confirm = TextEditingController();
  final _passwordFocus = FocusNode();
  final _passwordField = GlobalKey<FormFieldState<String>>();
  final _confirmField = GlobalKey<FormFieldState<String>>();
  bool _signUp = false;
  bool _mismatch = false;
  bool _clearing = false;
  AutovalidateMode _validate = AutovalidateMode.disabled;

  @override
  void dispose() {
    _name.dispose();
    _email.dispose();
    _password.dispose();
    _confirm.dispose();
    _passwordFocus.dispose();
    super.dispose();
  }

  /// Empties both password boxes and their error messages.
  void _clearPasswords() {
    // reset() also fires onChanged; that is not the user editing, so it must
    // not hide the message that explains why the boxes were emptied.
    _clearing = true;
    _password.clear();
    _confirm.clear();
    _passwordField.currentState?.reset();
    _confirmField.currentState?.reset();
    _clearing = false;
  }

  void _switchMode(bool signUp) {
    if (signUp == _signUp || AppScope.of(context).auth.busy) return;
    AppScope.of(context).auth.clearError();
    _clearPasswords();
    setState(() {
      _signUp = signUp;
      _mismatch = false;
      _formKey = GlobalKey<FormState>();
      _validate = AutovalidateMode.disabled;
    });
  }

  /// Any edit hides the last server error, so it never describes old input.
  void _onEdited([String? _]) {
    if (_clearing) return;
    final auth = AppScope.of(context).auth;
    if (auth.error != null || auth.notice != null) auth.clearError();
    if (_mismatch) setState(() => _mismatch = false);
  }

  Future<void> _submit() async {
    final auth = AppScope.of(context).auth;
    if (auth.busy) return;
    final mismatch = _signUp && _password.text.isNotEmpty && _confirm.text != _password.text;
    if (!(_formKey.currentState?.validate() ?? false)) {
      // From now on errors update as the user types.
      setState(() {
        _validate = AutovalidateMode.onUserInteraction;
        _mismatch = mismatch;
      });
      if (mismatch) {
        // Never keep two different passwords around: clear both boxes and
        // start again in the first one. The notice stays until the user types.
        _clearPasswords();
        _passwordFocus.requestFocus();
      }
      return;
    }
    FocusScope.of(context).unfocus();
    final ok = _signUp
        ? await auth.signUp(_name.text, _email.text.trim(), _password.text)
        : await auth.signIn(_email.text.trim(), _password.text);
    if (ok) {
      TextInput.finishAutofillContext();
    } else if (mounted) {
      _clearPasswords();
    }
  }

  Future<void> _forgotPassword() async {
    final auth = AppScope.of(context).auth;
    final email = _email.text.trim();
    if (!PasswordPolicy.isValidEmail(email)) {
      auth.clearError();
      ScaffoldMessenger.of(context)
        ..hideCurrentSnackBar()
        ..showSnackBar(const SnackBar(content: Text('Enter your email address above, then tap “Forgot password?” again.')));
      return;
    }
    FocusScope.of(context).unfocus();
    await auth.sendPasswordReset(email);
  }

  @override
  Widget build(BuildContext context) {
    final auth = AppScope.of(context).auth;
    return Scaffold(
      backgroundColor: AppColors.white,
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.fromLTRB(20, 20, 20, 32),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 460),
              child: ListenableBuilder(
                listenable: auth,
                builder: (context, _) {
                  final locked = auth.lockedUntil != null && DateTime.now().isBefore(auth.lockedUntil!);
                  return AutofillGroup(
                    child: Form(
                      key: _formKey,
                      autovalidateMode: _validate,
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          const BrandWordmark(height: 32),
                          const SizedBox(height: 24),
                          const _HeroBanner(),
                          const SizedBox(height: 28),
                          Text('SECURE ACCESS', style: AppText.eyebrow.copyWith(color: AppColors.red, letterSpacing: 1.4)),
                          const SizedBox(height: 8),
                          Text(_signUp ? 'Create your account' : 'Sign in to BioSentinel', style: AppText.h1.copyWith(color: AppColors.black)),
                          const SizedBox(height: 8),
                          Text(
                            _signUp
                                ? 'Set up an account to explore BioSentinel’s multimodal deepfake forensics.'
                                : 'Welcome back. Sign in to continue to your forensic dashboard.',
                            style: AppText.paragraph.copyWith(color: AppColors.grey),
                          ),
                          const SizedBox(height: 24),
                          _ModeTabs(signUp: _signUp, onChanged: _switchMode),
                          const SizedBox(height: 24),
                          if (_signUp) ...[
                            TextFormField(
                              controller: _name,
                              textCapitalization: TextCapitalization.words,
                              autofillHints: const [AutofillHints.name],
                              textInputAction: TextInputAction.next,
                              decoration: authInputDecoration('Full name', Icons.person_outline_rounded),
                              onChanged: _onEdited,
                              validator: (v) => (v ?? '').trim().length < 2 ? 'Enter your full name' : null,
                            ),
                            const SizedBox(height: 16),
                          ],
                          TextFormField(
                            controller: _email,
                            keyboardType: TextInputType.emailAddress,
                            autocorrect: false,
                            autofillHints: const [AutofillHints.email],
                            textInputAction: TextInputAction.next,
                            decoration: authInputDecoration('Email address', Icons.mail_outline_rounded),
                            onChanged: _onEdited,
                            validator: (v) =>
                                PasswordPolicy.isValidEmail((v ?? '').trim()) ? null : 'Enter a valid email address',
                          ),
                          const SizedBox(height: 16),
                          PasswordField(
                            controller: _password,
                            fieldKey: _passwordField,
                            focusNode: _passwordFocus,
                            label: 'Password',
                            newPassword: _signUp,
                            textInputAction: _signUp ? TextInputAction.next : TextInputAction.done,
                            onChanged: (v) {
                              _onEdited();
                              if (_signUp) setState(() {});
                            },
                            onSubmitted: _signUp ? null : (_) => _submit(),
                            validator: (v) {
                              if ((v ?? '').isEmpty) return 'Enter your password';
                              if (_signUp &&
                                  !PasswordPolicy.evaluate(v!, email: _email.text, name: _name.text).isValid) {
                                return 'Meet every password rule below';
                              }
                              return null;
                            },
                          ),
                          if (_signUp) ...[
                            const SizedBox(height: 12),
                            PasswordStrength(
                              check: PasswordPolicy.evaluate(_password.text, email: _email.text, name: _name.text),
                            ),
                            const SizedBox(height: 16),
                            PasswordField(
                              controller: _confirm,
                              fieldKey: _confirmField,
                              label: 'Confirm password',
                              newPassword: true,
                              onChanged: _onEdited,
                              onSubmitted: (_) => _submit(),
                              validator: (v) => v != _password.text ? 'Passwords do not match' : null,
                            ),
                          ],
                          const SizedBox(height: 20),
                          if (!_signUp)
                            Align(
                              alignment: Alignment.centerRight,
                              child: TextButton(
                                key: const ValueKey('forgot-password'),
                                onPressed: auth.busy ? null : _forgotPassword,
                                style: TextButton.styleFrom(foregroundColor: AppColors.black),
                                child: Text(
                                  'Forgot password?',
                                  style: AppText.small.copyWith(fontSize: 14, decoration: TextDecoration.underline),
                                ),
                              ),
                            ),
                          if (_mismatch) ...[
                            const AuthErrorBanner(
                              key: ValueKey('password-mismatch'),
                              message: 'Passwords do not match. Type your new password again in both boxes.',
                            ),
                            const SizedBox(height: 12),
                          ],
                          if (auth.error != null) ...[
                            AuthErrorBanner(message: auth.error!),
                            const SizedBox(height: 12),
                          ],
                          if (auth.notice != null) ...[
                            AuthNoticeBanner(message: auth.notice!),
                            const SizedBox(height: 12),
                          ],
                          if (locked) ...[
                            LockoutCountdown(until: auth.lockedUntil!, onDone: auth.clearError),
                            const SizedBox(height: 12),
                          ],
                          CsButton(
                            label: auth.busy
                                ? (_signUp ? 'Creating account…' : 'Signing in…')
                                : (_signUp ? 'Create account' : 'Sign in'),
                            expand: true,
                            padding: const EdgeInsets.symmetric(vertical: 13),
                            fontSize: 16,
                            trailing: auth.busy ? CsButtonTrailing.none : CsButtonTrailing.arrow,
                            onPressed: auth.busy || locked ? null : _submit,
                          ),
                          const SizedBox(height: 16),
                          Center(
                            child: TextButton(
                              onPressed: () => _switchMode(!_signUp),
                              style: TextButton.styleFrom(foregroundColor: AppColors.black),
                              child: Text(
                                _signUp ? 'Already have an account? Sign in' : 'New to BioSentinel? Create an account',
                                style: AppText.small.copyWith(
                                  fontSize: 14,
                                  color: AppColors.black,
                                  decoration: TextDecoration.underline,
                                ),
                              ),
                            ),
                          ),
                          const SizedBox(height: 24),
                          const _SecurityPanel(),
                        ],
                      ),
                    ),
                  );
                },
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _HeroBanner extends StatelessWidget {
  const _HeroBanner();

  @override
  Widget build(BuildContext context) {
    return ClipRRect(
      borderRadius: BorderRadius.circular(22),
      child: ConstrainedBox(
        constraints: const BoxConstraints(minHeight: 170, minWidth: double.infinity),
        child: Stack(
          alignment: Alignment.bottomLeft,
          children: [
            Positioned.fill(
              child: Image.asset(AppImages.testimonialFace, fit: BoxFit.cover, alignment: const Alignment(0, -0.3)),
            ),
            const Positioned.fill(
              child: DecoratedBox(
                decoration: BoxDecoration(
                  gradient: LinearGradient(
                    begin: Alignment.centerLeft,
                    end: Alignment.centerRight,
                    colors: [Color(0xE6000000), Color(0x33000000)],
                  ),
                ),
              ),
            ),
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 48, 20, 20),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    'Expose deepfakes by the\nheartbeat they can’t fake.',
                    style: AppText.h3.copyWith(color: AppColors.white, fontSize: 20, height: 1.2),
                  ),
                  const SizedBox(height: 6),
                  Text('Video · rPPG pulse · Voice',
                      style: AppText.small.copyWith(color: AppColors.white.withValues(alpha: 0.8))),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _ModeTabs extends StatelessWidget {
  const _ModeTabs({required this.signUp, required this.onChanged});

  final bool signUp;
  final ValueChanged<bool> onChanged;

  @override
  Widget build(BuildContext context) {
    Widget tab(String label, bool value) {
      final active = value == signUp;
      return Expanded(
        child: Semantics(
          selected: active,
          button: true,
          child: InkWell(
            onTap: () => onChanged(value),
            child: AnimatedContainer(
              duration: const Duration(milliseconds: 200),
              padding: const EdgeInsets.symmetric(vertical: 12),
              decoration: BoxDecoration(
                border: Border(
                  bottom: BorderSide(color: active ? AppColors.red : AppColors.divider, width: active ? 3 : 1),
                ),
              ),
              child: Text(
                label,
                textAlign: TextAlign.center,
                style: AppText.button.copyWith(
                  fontSize: 15,
                  color: active ? AppColors.black : AppColors.grey,
                ),
              ),
            ),
          ),
        ),
      );
    }

    return Row(children: [tab('Sign in', false), tab('Create account', true)]);
  }
}

class _SecurityPanel extends StatelessWidget {
  const _SecurityPanel();

  static const _points = [
    (Icons.no_encryption_gmailerrorred_outlined, 'BioSentinel does not store your password. Google Firebase Authentication checks it.'),
    (Icons.enhanced_encryption_outlined, 'Passwords are stored as salted one-way hashes by Firebase and sent only over HTTPS.'),
    (Icons.cloud_done_outlined, 'Your scan history is saved to your account. Only you can read it.'),
    (Icons.lock_clock_outlined, 'Repeated wrong passwords temporarily block sign-in to stop guessing.'),
  ];

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(18),
      decoration: BoxDecoration(
        color: AppColors.surface,
        borderRadius: BorderRadius.circular(16),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const Icon(Icons.shield_outlined, color: AppColors.red),
              const SizedBox(width: 8),
              Expanded(child: Text('How we protect your password', style: AppText.h3.copyWith(fontSize: 17, color: AppColors.black))),
            ],
          ),
          const SizedBox(height: 12),
          for (final (icon, text) in _points)
            Padding(
              padding: const EdgeInsets.only(bottom: 10),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Icon(icon, size: 18, color: AppColors.grey),
                  const SizedBox(width: 10),
                  Expanded(child: Text(text, style: AppText.small.copyWith(fontSize: 13.5, color: AppColors.black))),
                ],
              ),
            ),
          Text(
            'Use the same account on any phone or browser.',
            style: AppText.small.copyWith(fontSize: 12.5, color: AppColors.grey),
          ),
        ],
      ),
    );
  }
}
