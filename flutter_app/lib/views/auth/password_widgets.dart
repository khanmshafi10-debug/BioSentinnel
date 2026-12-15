import 'dart:async';

import 'package:flutter/material.dart';

import '../../core/theme/app_colors.dart';
import '../../core/theme/app_text_styles.dart';
import '../../data/auth/password_policy.dart';

InputDecoration authInputDecoration(String label, IconData icon, {Widget? suffix, String? helper}) {
  OutlineInputBorder border(Color c, [double w = 1]) => OutlineInputBorder(
        borderRadius: BorderRadius.circular(6),
        borderSide: BorderSide(color: c, width: w),
      );
  return InputDecoration(
    labelText: label,
    helperText: helper,
    helperMaxLines: 2,
    prefixIcon: Icon(icon, size: 20),
    suffixIcon: suffix,
    filled: true,
    fillColor: AppColors.white,
    border: border(AppColors.divider),
    enabledBorder: border(AppColors.divider),
    focusedBorder: border(AppColors.black, 1.6),
    errorBorder: border(AppColors.red),
    focusedErrorBorder: border(AppColors.red, 1.6),
    labelStyle: AppText.paragraph.copyWith(color: AppColors.grey, fontSize: 15),
  );
}

/// Password input with a show/hide toggle.
class PasswordField extends StatefulWidget {
  const PasswordField({
    super.key,
    required this.controller,
    required this.label,
    this.validator,
    this.onChanged,
    this.newPassword = false,
    this.textInputAction = TextInputAction.done,
    this.onSubmitted,
    this.focusNode,
    this.fieldKey,
  });

  final TextEditingController controller;
  final FocusNode? focusNode;

  /// Lets the form clear just this field (value and error) with reset().
  final GlobalKey<FormFieldState<String>>? fieldKey;
  final String label;
  final FormFieldValidator<String>? validator;
  final ValueChanged<String>? onChanged;
  final bool newPassword;
  final TextInputAction textInputAction;
  final ValueChanged<String>? onSubmitted;

  @override
  State<PasswordField> createState() => _PasswordFieldState();
}

class _PasswordFieldState extends State<PasswordField> {
  bool _hidden = true;

  @override
  Widget build(BuildContext context) {
    return TextFormField(
      key: widget.fieldKey,
      controller: widget.controller,
      focusNode: widget.focusNode,
      obscureText: _hidden,
      enableSuggestions: false,
      autocorrect: false,
      maxLength: PasswordPolicy.maxLength,
      buildCounter: (_, {required currentLength, required isFocused, maxLength}) => null,
      autofillHints: [widget.newPassword ? AutofillHints.newPassword : AutofillHints.password],
      keyboardType: TextInputType.visiblePassword,
      textInputAction: widget.textInputAction,
      onChanged: widget.onChanged,
      onFieldSubmitted: widget.onSubmitted,
      validator: widget.validator,
      decoration: authInputDecoration(
        widget.label,
        Icons.lock_outline_rounded,
        suffix: IconButton(
          tooltip: _hidden ? 'Show password' : 'Hide password',
          icon: Icon(_hidden ? Icons.visibility_outlined : Icons.visibility_off_outlined, size: 20),
          onPressed: () => setState(() => _hidden = !_hidden),
        ),
      ),
    );
  }
}

/// Four-segment strength bar plus the live rule checklist.
class PasswordStrength extends StatelessWidget {
  const PasswordStrength({super.key, required this.check});

  final PasswordCheck check;

  static const _colors = [AppColors.red, Color(0xFFF97316), Color(0xFFEAB308), Color(0xFF16A34A), Color(0xFF15803D)];

  @override
  Widget build(BuildContext context) {
    final color = _colors[check.score];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            for (var i = 0; i < 4; i++) ...[
              if (i > 0) const SizedBox(width: 6),
              Expanded(
                child: AnimatedContainer(
                  duration: const Duration(milliseconds: 200),
                  height: 6,
                  decoration: BoxDecoration(
                    color: check.length > 0 && i < (check.score == 0 ? 1 : check.score) ? color : AppColors.divider,
                    borderRadius: BorderRadius.circular(3),
                  ),
                ),
              ),
            ],
            const SizedBox(width: 12),
            SizedBox(
              width: 86,
              child: Text(
                check.length == 0 ? '' : check.label,
                textAlign: TextAlign.right,
                style: AppText.small.copyWith(color: color, fontWeight: FontWeight.w600, fontSize: 13),
              ),
            ),
          ],
        ),
        const SizedBox(height: 10),
        for (final (rule, ok) in check.rules)
          Padding(
            padding: const EdgeInsets.only(bottom: 4),
            child: Row(
              children: [
                Icon(
                  ok ? Icons.check_circle_rounded : Icons.radio_button_unchecked_rounded,
                  size: 16,
                  color: ok ? const Color(0xFF16A34A) : AppColors.greyLight,
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(rule,
                      style: AppText.small.copyWith(fontSize: 13, color: ok ? AppColors.black : AppColors.grey)),
                ),
              ],
            ),
          ),
      ],
    );
  }
}

/// Counts down a sign-in lockout and calls [onDone] when it ends.
class LockoutCountdown extends StatefulWidget {
  const LockoutCountdown({super.key, required this.until, required this.onDone});

  final DateTime until;
  final VoidCallback onDone;

  @override
  State<LockoutCountdown> createState() => _LockoutCountdownState();
}

class _LockoutCountdownState extends State<LockoutCountdown> {
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    _timer = Timer.periodic(const Duration(seconds: 1), (_) {
      if (!mounted) return;
      if (DateTime.now().isAfter(widget.until)) {
        _timer?.cancel();
        widget.onDone();
      } else {
        setState(() {});
      }
    });
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final left = widget.until.difference(DateTime.now());
    final s = left.isNegative ? 0 : left.inSeconds + 1;
    final text = '${s ~/ 60}:${(s % 60).toString().padLeft(2, '0')}';
    return Row(
      children: [
        const Icon(Icons.timer_outlined, size: 18, color: AppColors.red),
        const SizedBox(width: 8),
        Text('Try again in $text', style: AppText.small.copyWith(color: AppColors.red, fontWeight: FontWeight.w600)),
      ],
    );
  }
}

/// Green confirmation, e.g. after a password-reset email was sent.
class AuthNoticeBanner extends StatelessWidget {
  const AuthNoticeBanner({super.key, required this.message});

  final String message;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      liveRegion: true,
      child: Container(
        width: double.infinity,
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(
          color: const Color(0xFFEFFAF3),
          borderRadius: BorderRadius.circular(6),
          border: Border.all(color: const Color(0xFF16A34A).withValues(alpha: 0.5)),
        ),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Icon(Icons.mark_email_read_outlined, color: Color(0xFF15803D), size: 20),
            const SizedBox(width: 10),
            Expanded(child: Text(message, style: AppText.small.copyWith(color: AppColors.black, fontSize: 14))),
          ],
        ),
      ),
    );
  }
}

class AuthErrorBanner extends StatelessWidget {
  const AuthErrorBanner({super.key, required this.message});

  final String message;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      liveRegion: true,
      child: Container(
        width: double.infinity,
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(
          color: const Color(0xFFFFF1F1),
          borderRadius: BorderRadius.circular(6),
          border: Border.all(color: AppColors.red.withValues(alpha: 0.4)),
        ),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Icon(Icons.error_outline_rounded, color: AppColors.red, size: 20),
            const SizedBox(width: 10),
            Expanded(child: Text(message, style: AppText.small.copyWith(color: AppColors.black, fontSize: 14))),
          ],
        ),
      ),
    );
  }
}
