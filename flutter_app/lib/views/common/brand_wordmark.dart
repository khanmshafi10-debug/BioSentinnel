import 'package:flutter/material.dart';

import '../../core/constants/app_assets.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_text_styles.dart';
import 'svg_icon.dart';

/// The app's mark from the header followed by "BioSentinel", used wherever
/// the full logo is shown (sign-in, splash, footer).
class BrandWordmark extends StatelessWidget {
  const BrandWordmark({super.key, this.height = 34, this.color = AppColors.black});

  final double height;
  final Color color;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      label: 'BioSentinel',
      image: true,
      excludeSemantics: true,
      // Scales down instead of overflowing on very narrow screens.
      child: FittedBox(
        fit: BoxFit.scaleDown,
        alignment: AlignmentDirectional.centerStart,
        child: Row(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.center,
          children: [
            SvgIcon(AppIcons.logoEagle, width: height * 1.27, height: height, color: color),
            SizedBox(width: height * 0.22),
            Text(
              'BioSentinel',
              maxLines: 1,
              softWrap: false,
              style: TextStyle(
                fontFamily: AppText.display,
                fontSize: height * 0.72,
                fontWeight: FontWeight.w700,
                height: 1,
                letterSpacing: -0.2,
                color: color,
              ),
            ),
          ],
        ),
      ),
    );
  }
}
