// Packs screenshots into contact sheets: --dart-define=SHOTS=<dir> --dart-define=PREFIX=home_360
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

const dir = String.fromEnvironment('SHOTS');
const prefix = String.fromEnvironment('PREFIX');
const perSheet = int.fromEnvironment('PER', defaultValue: 4);

void main() {
  testWidgets('montage', (t) async {
    await t.runAsync(() async {
      final files = Directory(dir)
          .listSync()
          .whereType<File>()
          .where((f) => f.uri.pathSegments.last.startsWith(prefix) && !f.path.contains('sheet'))
          .toList()
        ..sort((a, b) => a.path.compareTo(b.path));
      for (var s = 0; s * perSheet < files.length; s++) {
        final batch = files.skip(s * perSheet).take(perSheet).toList();
        final images = <ui.Image>[];
        for (final f in batch) {
          final codec = await ui.instantiateImageCodec(f.readAsBytesSync());
          images.add((await codec.getNextFrame()).image);
        }
        const scale = 0.5;
        final w = images.first.width * scale, h = images.first.height * scale;
        const gap = 12.0;
        final rec = ui.PictureRecorder();
        final c = Canvas(rec);
        c.drawRect(Rect.fromLTWH(0, 0, (w + gap) * perSheet, h), Paint()..color = const Color(0xFF808080));
        for (var i = 0; i < images.length; i++) {
          c.drawImageRect(
            images[i],
            Rect.fromLTWH(0, 0, images[i].width.toDouble(), images[i].height.toDouble()),
            Rect.fromLTWH(i * (w + gap), 0, w, h),
            Paint()..filterQuality = FilterQuality.medium,
          );
        }
        final img = await rec.endRecording().toImage(((w + gap) * perSheet).round(), h.round());
        final bytes = await img.toByteData(format: ui.ImageByteFormat.png);
        File('$dir/sheet_${prefix}_$s.png').writeAsBytesSync(bytes!.buffer.asUint8List());
      }
    });
  });
}
