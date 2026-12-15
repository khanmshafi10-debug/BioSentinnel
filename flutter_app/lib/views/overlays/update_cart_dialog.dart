import 'package:flutter/material.dart';

import '../../core/constants/app_assets.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_text_styles.dart';
import '../common/cs_button.dart';
import '../common/svg_icon.dart';

/// The site's "Update Cart?" modal shown when a second bundle is added.
/// Resolves to `true` when the user chooses to swap bundles.
Future<bool> showUpdateCartDialog(
  BuildContext context, {
  required String currentName,
  required String newName,
}) async {
  final result = await showDialog<bool>(
    context: context,
    barrierColor: const Color(0x99000000),
    builder: (context) => Dialog(
      backgroundColor: AppColors.white,
      insetPadding: const EdgeInsets.symmetric(horizontal: 20),
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(24, 12, 12, 28),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Align(
              alignment: Alignment.centerRight,
              child: IconButton(
                tooltip: 'Close',
                onPressed: () => Navigator.of(context).pop(false),
                icon: const SvgIcon(AppIcons.close, size: 16),
              ),
            ),
            Padding(
              padding: const EdgeInsets.only(right: 12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text(
                    'Update Cart?',
                    style: TextStyle(fontFamily: AppText.display, fontSize: 24, fontWeight: FontWeight.w700),
                  ),
                  const SizedBox(height: 12),
                  Text.rich(
                    TextSpan(children: [
                      const TextSpan(text: 'Only one bundle can be added to your cart. To add '),
                      TextSpan(text: newName, style: const TextStyle(fontWeight: FontWeight.w700)),
                      const TextSpan(text: ', '),
                      TextSpan(text: currentName, style: const TextStyle(fontWeight: FontWeight.w700)),
                      const TextSpan(text: ' will be removed.'),
                    ]),
                    style: AppText.paragraph.copyWith(height: 1.35),
                  ),
                  const SizedBox(height: 24),
                  CsButton(
                    label: 'Continue with $newName',
                    expand: true,
                    padding: const EdgeInsets.symmetric(vertical: 11, horizontal: 12),
                    onPressed: () => Navigator.of(context).pop(true),
                  ),
                  const SizedBox(height: 12),
                  CsButton(
                    label: 'Cancel and keep $currentName',
                    variant: CsButtonVariant.outlineDark,
                    trailing: CsButtonTrailing.none,
                    expand: true,
                    padding: const EdgeInsets.symmetric(vertical: 11, horizontal: 12),
                    onPressed: () => Navigator.of(context).pop(false),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    ),
  );
  return result ?? false;
}
