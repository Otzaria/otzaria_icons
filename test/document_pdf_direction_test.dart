import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:otzaria_icons/otzaria_icons.dart';

class _Pixels {
  const _Pixels(this.bytes, this.width, this.height);

  final Uint8List bytes;
  final int width;
  final int height;

  double inkIn(Rect region) {
    final scale = width / 24;
    var ink = 0.0;
    var samples = 0;
    for (var y = (region.top * scale).ceil();
        y < (region.bottom * scale).floor();
        y++) {
      for (var x = (region.left * scale).ceil();
          x < (region.right * scale).floor();
          x++) {
        final offset = (y * width + x) * 4;
        expect(bytes[offset + 3], 255, reason: 'opaque rendered icon');
        ink += (255 - bytes[offset]) / 255;
        samples++;
      }
    }
    expect(samples, greaterThan(0));
    return ink / samples;
  }
}

Future<_Pixels> _render(
  WidgetTester tester,
  IconData icon,
  double size,
  TextDirection direction,
) async {
  const boundaryKey = ValueKey('pdf-glyph');
  await tester.pumpWidget(
    Directionality(
      textDirection: direction,
      child: Center(
        child: RepaintBoundary(
          key: boundaryKey,
          child: ColoredBox(
            color: Colors.white,
            child: SizedBox.square(
              dimension: size,
              child: Icon(icon, size: size, color: Colors.black),
            ),
          ),
        ),
      ),
    ),
  );
  await tester.pump();
  final boundary = tester.renderObject<RenderRepaintBoundary>(
    find.byKey(boundaryKey),
  );
  final pixels = await tester.runAsync(() async {
    final image = await boundary.toImage(pixelRatio: 4);
    try {
      final data = await image.toByteData(format: ui.ImageByteFormat.rawRgba);
      if (data == null) {
        throw StateError('The rendered glyph has no pixels.');
      }
      return _Pixels(data.buffer.asUint8List(), image.width, image.height);
    } finally {
      image.dispose();
    }
  });
  if (pixels == null) {
    throw StateError('Glyph capture did not finish.');
  }
  expect(pixels.width, (size * 4).round());
  expect(pixels.height, pixels.width);
  expect(tester.takeException(), isNull);
  return pixels;
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUpAll(() async {
    final data = rootBundle.load(
      'packages/otzaria_icons/lib/fonts/otzaria_icons.otf',
    );
    await (FontLoader('packages/otzaria_icons/OtzariaIcons')..addFont(data))
        .load();
  });

  const glyphs = {
    'regular': OtzariaIcons.document_pdf_24_regular,
    'filled': OtzariaIcons.document_pdf_24_filled,
  };

  testWidgets('PDF glyphs retain their readable letter strokes',
      (tester) async {
    for (final entry in glyphs.entries) {
      final pixels = await _render(tester, entry.value, 48, TextDirection.rtl);
      final stem = pixels.inkIn(const Rect.fromLTRB(14.5, 15.6, 15.3, 16.6));
      final foot = pixels.inkIn(const Rect.fromLTRB(16.1, 15.6, 17.0, 16.6));
      expect(
        entry.key == 'filled' ? foot - stem : stem - foot,
        greaterThan(0.6),
        reason:
            'Both PDF weights must contain upright, readable letter strokes.',
      );
    }
  });

  for (final entry in glyphs.entries) {
    for (final size in [24.0, 48.0]) {
      for (final direction in [TextDirection.rtl, TextDirection.ltr]) {
        testWidgets(
          'PDF ${entry.key} fold is left and lettering stays upright '
          'at ${size.toInt()} in ${direction.name}',
          (tester) async {
            final pixels = await _render(tester, entry.value, size, direction);
            final leftCorner = pixels.inkIn(
              const Rect.fromLTRB(4.1, 2.8, 7.0, 5.2),
            );
            final rightCorner = pixels.inkIn(
              const Rect.fromLTRB(17.0, 2.8, 19.9, 5.2),
            );
            expect(
              rightCorner,
              greaterThan(leftCorner + 0.2),
              reason: 'The folded corner must be on the left of the PDF page.',
            );
            final fStem = pixels.inkIn(
              const Rect.fromLTRB(14.5, 15.6, 15.3, 16.6),
            );
            final fFoot = pixels.inkIn(
              const Rect.fromLTRB(16.1, 15.6, 17.0, 16.6),
            );
            expect(
              entry.key == 'filled' ? fFoot - fStem : fStem - fFoot,
              greaterThan(0.6),
              reason: 'PDF lettering must remain upright, including the F.',
            );
          },
        );
      }
    }
  }
}
