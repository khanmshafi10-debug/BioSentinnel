import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';

import '../../core/constants/app_assets.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_text_styles.dart';
import '../../core/navigation/in_app_links.dart';
import '../../data/content/site_content.dart';
import '../../viewmodels/app_scope.dart';
import '../common/svg_icon.dart';

/// Red Fal.Con banner above the header, dismissible.
class AnnouncementBar extends StatefulWidget {
  const AnnouncementBar({super.key});

  @override
  State<AnnouncementBar> createState() => _AnnouncementBarState();
}

class _AnnouncementBarState extends State<AnnouncementBar> {
  late final TapGestureRecognizer _learnMore = TapGestureRecognizer()
    ..onTap = () => InAppLinks.open(context, SiteContent.announcementUrl);

  @override
  void dispose() {
    _learnMore.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final home = AppScope.of(context).home;
    return ListenableBuilder(
      listenable: home,
      builder: (context, _) {
        return AnimatedSize(
          duration: const Duration(milliseconds: 250),
          curve: Curves.easeOut,
          alignment: Alignment.topCenter,
          child: !home.announcementVisible
              ? const SizedBox(width: double.infinity)
              : ColoredBox(
                  color: AppColors.red,
                  child: Padding(
                    padding: const EdgeInsets.fromLTRB(28, 14, 8, 14),
                    child: Row(
                      children: [
                        Expanded(
                          child: Text.rich(
                            TextSpan(
                              children: [
                                const TextSpan(text: '${SiteContent.announcement}      '),
                                TextSpan(
                                  text: 'Learn more',
                                  recognizer: _learnMore,
                                  style: const TextStyle(
                                    decoration: TextDecoration.underline,
                                    decorationColor: AppColors.white,
                                    decorationThickness: 1.5,
                                  ),
                                ),
                              ],
                            ),
                            textAlign: TextAlign.center,
                            style: const TextStyle(
                              fontFamily: AppText.body,
                              fontSize: 15,
                              fontWeight: FontWeight.w700,
                              height: 1.2,
                              color: AppColors.white,
                            ),
                          ),
                        ),
                        IconButton(
                          tooltip: 'Close announcement',
                          onPressed: home.dismissAnnouncement,
                          icon: const SvgIcon(AppIcons.closeWhite, size: 16),
                        ),
                      ],
                    ),
                  ),
                ),
        );
      },
    );
  }
}
