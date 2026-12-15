// Regenerates every launcher, web and iOS icon from assets/icons/logo_eagle.svg.
// Run: flutter test tool/generate_icons_test.dart
import 'dart:io';
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_svg/flutter_svg.dart';
import 'package:flutter_test/flutter_test.dart';

int pngWidth(File f) => ByteData.sublistView(f.readAsBytesSync(), 16, 20).getUint32(0);

void main() {
  testWidgets('generate icons', (t) async {
    final files = [
      ...Directory('web').listSync(recursive: true),
      ...Directory('android/app/src/main/res').listSync(recursive: true),
      ...Directory('ios/Runner/Assets.xcassets/AppIcon.appiconset').listSync(),
    ].whereType<File>().where((f) => f.path.endsWith('.png'));
    t.view.devicePixelRatio = 1;
    addTearDown(t.view.reset);
    for (final f in files) {
      final size = pngWidth(f).toDouble();
      final name = f.uri.pathSegments.last;
      final maskable = name.contains('maskable');
      // The OS masks iOS and maskable icons, so those stay square.
      final rounded = !maskable && !f.path.contains('ios');
      t.view.physicalSize = Size(size, size);
      await t.pumpWidget(
        Directionality(
          textDirection: TextDirection.ltr,
          child: RepaintBoundary(
            child: Container(
              width: size,
              height: size,
              decoration: BoxDecoration(
                color: Colors.white,
                borderRadius: rounded ? BorderRadius.circular(size * 0.22) : null,
              ),
              alignment: const Alignment(0.02, 0.04),
              child: SvgPicture.asset(
                'assets/icons/logo_eagle.svg',
                width: size * (maskable ? 0.58 : 0.74),
              ),
            ),
          ),
        ),
      );
      for (var i = 0; i < 3; i++) {
        await t.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 60)));
        await t.pump();
      }
      await t.runAsync(() async {
        final boundary = t.renderObject<RenderRepaintBoundary>(find.byType(RepaintBoundary).first);
        final image = await boundary.toImage();
        final bytes = await image.toByteData(format: ui.ImageByteFormat.png);
        f.writeAsBytesSync(bytes!.buffer.asUint8List());
      });
      // ignore: avoid_print
      print('wrote ${f.path} (${size.toInt()}px)');
    }
  });
}
