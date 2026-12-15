import 'package:flutter/material.dart';

import 'app_colors.dart';

/// Typography measured from the live page at a 375px mobile viewport.
abstract final class AppText {
  static const String body = 'NeueHaas';
  static const String display = 'SharpSans';

  static const TextStyle heroTitle = TextStyle(
    fontFamily: display,
    fontSize: 32,
    fontWeight: FontWeight.w700,
    height: 38 / 32,
    color: AppColors.white,
  );

  static const TextStyle h1 = TextStyle(
    fontFamily: display,
    fontSize: 32,
    fontWeight: FontWeight.w700,
    height: 40 / 32,
    color: AppColors.white,
  );

  static const TextStyle h2 = TextStyle(
    fontFamily: display,
    fontSize: 28,
    fontWeight: FontWeight.w700,
    height: 34 / 28,
    color: AppColors.black,
  );

  static const TextStyle h3 = TextStyle(
    fontFamily: display,
    fontSize: 24,
    fontWeight: FontWeight.w700,
    height: 30 / 24,
    color: AppColors.white,
  );

  static const TextStyle cardTitle = TextStyle(
    fontFamily: display,
    fontSize: 32,
    fontWeight: FontWeight.w500,
    height: 38 / 32,
    color: AppColors.black,
  );

  static const TextStyle paragraph = TextStyle(
    fontFamily: body,
    fontSize: 16,
    fontWeight: FontWeight.w400,
    height: 19 / 16,
    color: AppColors.black,
  );

  static const TextStyle eyebrow = TextStyle(
    fontFamily: body,
    fontSize: 16,
    fontWeight: FontWeight.w600,
    height: 19 / 16,
    color: AppColors.red,
  );

  static const TextStyle button = TextStyle(
    fontFamily: body,
    fontSize: 14,
    fontWeight: FontWeight.w600,
    height: 17 / 14,
    letterSpacing: 0.14,
  );

  static const TextStyle small = TextStyle(
    fontFamily: body,
    fontSize: 14,
    fontWeight: FontWeight.w400,
    height: 18 / 14,
    color: AppColors.black,
  );

  static const TextStyle navPrimary = TextStyle(
    fontFamily: display,
    fontSize: 24,
    fontWeight: FontWeight.w700,
    height: 30 / 24,
    color: AppColors.black,
  );
}
