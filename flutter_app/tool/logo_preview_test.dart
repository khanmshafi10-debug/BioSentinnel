// Renders the logo on light and dark backgrounds: --dart-define=SHOTS=<dir>
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_3_project/core/constants/app_assets.dart';
import 'package:flutter_3_project/views/common/brand_wordmark.dart';
import 'package:flutter_3_project/views/common/svg_icon.dart';
import 'package:flutter_test/flutter_test.dart';

const outDir = String.fromEnvironment('SHOTS');

void main() {
  testWidgets('logo preview', (t) async {
    final loader = FontLoader('SharpSans')
      ..addFont(Future.value(ByteData.sublistView(File('assets/fonts/SharpSans-Bold.ttf').readAsBytesSync())));
    await t.runAsync(loader.load);
    t.view.physicalSize = const Size(900, 520);
    t.view.devicePixelRatio = 1;
    addTearDown(t.view.reset);
    await t.pumpWidget(MaterialApp(
      debugShowCheckedModeBanner: false,
      home: Row(
        children: [
          Expanded(
            child: ColoredBox(
              color: Colors.white,
              child: Column(
                mainAxisAlignment: MainAxisAlignment.spaceEvenly,
                children: [
                  SvgIcon(AppIcons.logoEagle, width: 300, height: 240),
                  const BrandWordmark(height: 40),
                  SvgIcon(AppIcons.logoEagle, width: 38, height: 30),
                ],
              ),
            ),
          ),
          Expanded(
            child: ColoredBox(
              color: Colors.black,
              child: Column(
                mainAxisAlignment: MainAxisAlignment.spaceEvenly,
                children: [
                  SvgIcon(AppIcons.logoEagle, width: 300, height: 240, color: Colors.white),
                  const BrandWordmark(height: 40, color: Colors.white),
                  SvgIcon(AppIcons.logoEagle, width: 38, height: 30, color: Colors.white),
                ],
              ),
            ),
          ),
        ],
      ),
    ));
    for (var i = 0; i < 4; i++) {
      await t.pump(const Duration(milliseconds: 100));
      await t.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 150)));
    }
    await t.pump();
    await t.runAsync(() async {
      final image = await captureImage(t.binding.rootElement!);
      final bytes = await image.toByteData(format: ui.ImageByteFormat.png);
      File('$outDir/logo_preview.png').writeAsBytesSync(bytes!.buffer.asUint8List());
    });
  });
}
