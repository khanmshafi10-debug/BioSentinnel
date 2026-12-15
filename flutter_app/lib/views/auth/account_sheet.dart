import 'package:flutter/material.dart';

import '../../core/navigation/in_app_links.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_text_styles.dart';
import '../../data/auth/password_policy.dart';
import '../../viewmodels/app_scope.dart';
import '../common/cs_button.dart';
import 'password_widgets.dart';

/// Account details with change password and sign out.
Future<void> showAccountSheet(BuildContext context) {
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    backgroundColor: AppColors.white,
    shape: const RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(22))),
    builder: (_) => const _AccountSheet(),
  );
}

class _AccountSheet extends StatelessWidget {
  const _AccountSheet();

  static const _months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

  @override
  Widget build(BuildContext context) {
    final scope = AppScope.of(context);
    final user = scope.auth.user;
    if (user == null) return const SizedBox.shrink();
    final since = '${_months[user.createdAt.month - 1]} ${user.createdAt.day}, ${user.createdAt.year}';
    return SafeArea(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(24, 12, 24, 24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Center(
              child: Container(
                width: 40,
                height: 4,
                decoration: BoxDecoration(color: AppColors.divider, borderRadius: BorderRadius.circular(2)),
              ),
            ),
            const SizedBox(height: 20),
            Row(
              children: [
                CircleAvatar(
                  radius: 28,
                  backgroundColor: AppColors.red,
                  child: Text(
                    user.name.characters.first.toUpperCase(),
                    style: AppText.h2.copyWith(color: AppColors.white, fontSize: 24),
                  ),
                ),
                const SizedBox(width: 16),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(user.name, style: AppText.h3.copyWith(color: AppColors.black), maxLines: 1, overflow: TextOverflow.ellipsis),
                      const SizedBox(height: 2),
                      Text(user.email,
                          style: AppText.small.copyWith(color: AppColors.grey, fontSize: 14),
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis),
                      const SizedBox(height: 2),
                      Text('Member since $since', style: AppText.small.copyWith(color: AppColors.grey, fontSize: 12.5)),
                    ],
                  ),
                ),
              ],
            ),
            const SizedBox(height: 20),
            const Divider(),
            _Row(
              icon: Icons.password_rounded,
              label: 'Change password',
              onTap: () {
                Navigator.of(context).pop();
                showDialog<void>(context: context, builder: (_) => const _ChangePasswordDialog());
              },
            ),
            _Row(
              icon: Icons.privacy_tip_outlined,
              label: 'Security & privacy',
              onTap: () {
                Navigator.of(context).pop();
                InAppLinks.openTopic(context, 'support');
              },
            ),
            const Divider(),
            const SizedBox(height: 16),
            CsButton(
              label: 'Sign out',
              expand: true,
              trailing: CsButtonTrailing.none,
              padding: const EdgeInsets.symmetric(vertical: 12),
              onPressed: () {
                Navigator.of(context).pop();
                scope.home.closeOverlay();
                if (!scope.cart.isEmpty) scope.cart.remove();
                scope.auth.signOut();
              },
            ),
          ],
        ),
      ),
    );
  }
}

class _Row extends StatelessWidget {
  const _Row({required this.icon, required this.label, required this.onTap});

  final IconData icon;
  final String label;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return InkWell(
      onTap: onTap,
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 14),
        child: Row(
          children: [
            Icon(icon, size: 22),
            const SizedBox(width: 14),
            Expanded(child: Text(label, style: AppText.paragraph.copyWith(fontWeight: FontWeight.w500))),
            const Icon(Icons.chevron_right_rounded, color: AppColors.red),
          ],
        ),
      ),
    );
  }
}

class _ChangePasswordDialog extends StatefulWidget {
  const _ChangePasswordDialog();

  @override
  State<_ChangePasswordDialog> createState() => _ChangePasswordDialogState();
}

class _ChangePasswordDialogState extends State<_ChangePasswordDialog> {
  final _formKey = GlobalKey<FormState>();
  final _current = TextEditingController();
  final _next = TextEditingController();
  final _confirm = TextEditingController();

  @override
  void dispose() {
    _current.dispose();
    _next.dispose();
    _confirm.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    final scope = AppScope.of(context);
    if (!(_formKey.currentState?.validate() ?? false)) return;
    final messenger = ScaffoldMessenger.of(context);
    final ok = await scope.auth.changePassword(_current.text, _next.text);
    if (!mounted) return;
    if (ok) {
      Navigator.of(context).pop();
      messenger.showSnackBar(const SnackBar(content: Text('Password changed')));
    } else {
      _current.clear();
    }
  }

  @override
  Widget build(BuildContext context) {
    final auth = AppScope.of(context).auth;
    final user = auth.user;
    return AlertDialog(
      backgroundColor: AppColors.white,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
      title: Text('Change password', style: AppText.h3.copyWith(color: AppColors.black)),
      content: SizedBox(
        width: 400,
        child: SingleChildScrollView(
          child: ListenableBuilder(
            listenable: auth,
            builder: (context, _) => Form(
              key: _formKey,
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  PasswordField(
                    controller: _current,
                    label: 'Current password',
                    textInputAction: TextInputAction.next,
                    validator: (v) => (v ?? '').isEmpty ? 'Enter your current password' : null,
                  ),
                  const SizedBox(height: 14),
                  PasswordField(
                    controller: _next,
                    label: 'New password',
                    newPassword: true,
                    textInputAction: TextInputAction.next,
                    onChanged: (_) => setState(() {}),
                    validator: (v) => PasswordPolicy.evaluate(v ?? '', email: user?.email ?? '', name: user?.name ?? '')
                            .isValid
                        ? null
                        : 'Meet every password rule below',
                  ),
                  const SizedBox(height: 10),
                  PasswordStrength(
                    check: PasswordPolicy.evaluate(_next.text, email: user?.email ?? '', name: user?.name ?? ''),
                  ),
                  const SizedBox(height: 14),
                  PasswordField(
                    controller: _confirm,
                    label: 'Confirm new password',
                    newPassword: true,
                    onSubmitted: (_) => _save(),
                    validator: (v) => v != _next.text ? 'Passwords do not match' : null,
                  ),
                  if (auth.error != null) ...[
                    const SizedBox(height: 14),
                    AuthErrorBanner(message: auth.error!),
                  ],
                ],
              ),
            ),
          ),
        ),
      ),
      actions: [
        TextButton(
          onPressed: () {
            auth.clearError();
            Navigator.of(context).pop();
          },
          style: TextButton.styleFrom(foregroundColor: AppColors.black),
          child: const Text('Cancel'),
        ),
        ListenableBuilder(
          listenable: auth,
          builder: (context, _) => CsButton(
            label: auth.busy ? 'Saving…' : 'Save',
            trailing: CsButtonTrailing.none,
            padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 10),
            onPressed: auth.busy ? null : _save,
          ),
        ),
      ],
    );
  }
}
