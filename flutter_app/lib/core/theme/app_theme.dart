import 'package:flutter/material.dart';

import 'app_colors.dart';
import 'app_text_styles.dart';

abstract final class AppTheme {
  static ThemeData light() {
    final base = ThemeData(
      useMaterial3: true,
      fontFamily: AppText.body,
      scaffoldBackgroundColor: AppColors.white,
      colorScheme: ColorScheme.fromSeed(
        seedColor: AppColors.red,
        primary: AppColors.red,
        secondary: AppColors.blue,
        surface: AppColors.white,
      ),
      splashFactory: InkRipple.splashFactory,
    );
    return base.copyWith(
      textSelectionTheme: const TextSelectionThemeData(
        cursorColor: AppColors.red,
        selectionHandleColor: AppColors.red,
      ),
      snackBarTheme: const SnackBarThemeData(
        backgroundColor: AppColors.black,
        behavior: SnackBarBehavior.floating,
        contentTextStyle: TextStyle(
          fontFamily: AppText.body,
          fontWeight: FontWeight.w500,
          color: AppColors.white,
          fontSize: 14,
        ),
      ),
      dividerTheme: const DividerThemeData(
        color: AppColors.divider,
        thickness: 1,
        space: 1,
      ),
    );
  }
}
