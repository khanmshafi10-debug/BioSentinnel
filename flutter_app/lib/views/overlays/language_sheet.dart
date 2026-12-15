import 'package:flutter/material.dart';

import '../../core/constants/app_assets.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_text_styles.dart';
import '../../data/content/site_content.dart';
import '../../data/models/site_models.dart';
import '../common/svg_icon.dart';

/// `.cmp-languagenavigation` dropdown as a bottom sheet.
Future<Language?> showLanguageSheet(BuildContext context, {required Language current}) {
  return showModalBottomSheet<Language>(
    context: context,
    isScrollControlled: true,
    showDragHandle: true,
    backgroundColor: AppColors.white,
    builder: (context) => DraggableScrollableSheet(
      expand: false,
      initialChildSize: 0.6,
      maxChildSize: 0.9,
      minChildSize: 0.3,
      builder: (context, controller) => ListView(
        controller: controller,
        padding: const EdgeInsets.only(bottom: 24),
        children: [
          const Padding(
            padding: EdgeInsets.fromLTRB(20, 0, 20, 12),
            child: Row(
              children: [
                SvgIcon(AppIcons.globe, size: 20),
                SizedBox(width: 10),
                Text(
                  'Select language',
                  style: TextStyle(fontFamily: AppText.display, fontSize: 20, fontWeight: FontWeight.w700),
                ),
              ],
            ),
          ),
          for (final l in SiteContent.languages)
            ListTile(
              title: Text(
                l.label,
                style: TextStyle(
                  fontFamily: AppText.body,
                  fontSize: 16,
                  fontWeight: l.label == current.label ? FontWeight.w700 : FontWeight.w500,
                  color: l.label == current.label ? AppColors.red : AppColors.black,
                ),
              ),
              trailing: l.label == current.label
                  ? const SvgIcon(AppIcons.checkCircleRed, size: 18)
                  : null,
              onTap: () => Navigator.of(context).pop(l),
            ),
        ],
      ),
    ),
  );
}
