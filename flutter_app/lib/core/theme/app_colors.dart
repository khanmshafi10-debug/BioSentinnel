import 'package:flutter/material.dart';

/// BioSentinel colour tokens.
abstract final class AppColors {
  static const Color red = Color(0xFFEC0000);
  static const Color redHover = Color(0xFFD30000);
  static const Color blue = Color(0xFF0024FF);
  static const Color black = Color(0xFF000000);
  static const Color white = Color(0xFFFFFFFF);
  static const Color surface = Color(0xFFF8F8F8);
  static const Color grey = Color(0xFF707070);
  static const Color greyLight = Color(0xFF949494);
  static const Color greyMid = Color(0xFF8D8D8D);
  static const Color divider = Color(0xFFCCCCCC);
  static const Color darkPanel = Color(0xFF111111);
  static const Color panelBorder = Color(0xFF3D474F);
  static const Color badgeYellow = Color(0xFFFFD400);
  static const Color footerText = Color(0xFF8D8D8D);

  /// Product-card separator and featured card border: red -> blue.
  static const LinearGradient brandGradient = LinearGradient(
    colors: [red, blue],
  );
}
