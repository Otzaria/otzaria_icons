import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:otzaria_icons/otzaria_icons.dart';

// These checks inspect the real font's painted topology. They intentionally do
// not compare IconData constants or duplicate the composition recipe. A plain
// magnifier has one connected ring/handle and one clear lens; a flat open book
// has two page interiors, without a third gap for a stacked cover.
const _captureKey = ValueKey('navigation-glyph-pixels');
const _surfaceSize = 128.0;
const _glyphSize = 96.0;

class _Region {
  _Region(this.area, this.left, this.top, this.right, this.bottom, this.atEdge);

  final int area;
  final int left;
  final int top;
  final int right;
  final int bottom;
  final bool atEdge;

  double get centerX => (left + right) / 2;
}

class _GlyphPixels {
  _GlyphPixels(this.bytes, this.width, this.height);

  final Uint8List bytes;
  final int width;
  final int height;

  bool _ink(int index) {
    final offset = index * 4;
    return bytes[offset] < 128 &&
        bytes[offset + 1] < 128 &&
        bytes[offset + 2] < 128;
  }

  List<_Region> regions({required bool ink}) {
    final visited = Uint8List(width * height);
    final result = <_Region>[];
    for (var start = 0; start < visited.length; start++) {
      if (visited[start] != 0 || _ink(start) != ink) {
        continue;
      }
      final pending = <int>[start];
      visited[start] = 1;
      var left = start % width;
      var right = left;
      var top = start ~/ width;
      var bottom = top;
      var area = 0;
      var atEdge = false;
      for (var cursor = 0; cursor < pending.length; cursor++) {
        final index = pending[cursor];
        final x = index % width;
        final y = index ~/ width;
        area++;
        if (x < left) {
          left = x;
        }
        if (x > right) {
          right = x;
        }
        if (y < top) {
          top = y;
        }
        if (y > bottom) {
          bottom = y;
        }
        atEdge |= x == 0 || y == 0 || x == width - 1 || y == height - 1;
        for (var dy = -1; dy <= 1; dy++) {
          for (var dx = -1; dx <= 1; dx++) {
            // Dual connectivity: diagonal ink stays connected, while a
            // diagonal touch does not close a white opening artificially.
            if (dx == 0 && dy == 0) {
              continue;
            }
            if (!ink && dx != 0 && dy != 0) {
              continue;
            }
            final nx = x + dx;
            final ny = y + dy;
            if (nx < 0 || ny < 0 || nx >= width || ny >= height) {
              continue;
            }
            final next = ny * width + nx;
            if (visited[next] == 0 && _ink(next) == ink) {
              visited[next] = 1;
              pending.add(next);
            }
          }
        }
      }
      // At 4x production size, a meaningful stroke or hole is much larger
      // than eight pixels. Exclude isolated antialiasing specks only.
      if (area >= 8) {
        result.add(_Region(area, left, top, right, bottom, atEdge));
      }
    }
    return result;
  }

  List<_Region> get inkRegions => regions(ink: true);
  List<_Region> get holes =>
      regions(ink: false).where((region) => !region.atEdge).toList();

  void expectVisibleAndContained() {
    expect(bytes.length, width * height * 4);
    for (var offset = 3; offset < bytes.length; offset += 4) {
      expect(bytes[offset], 255,
          reason: 'The measured surface must be opaque.');
    }
    final ink = inkRegions;
    expect(ink, isNotEmpty,
        reason: 'The real icon font must paint visible ink.');
    for (final region in ink) {
      expect(region.atEdge, isFalse, reason: 'The icon must not be clipped.');
    }
    expect(
        ink.fold<int>(0, (sum, region) => sum + region.area), greaterThan(200));
  }
}

Future<_GlyphPixels> _renderGlyph(
  WidgetTester tester,
  IconData icon,
  TextDirection direction,
) async {
  tester.view.physicalSize = const Size(_surfaceSize, _surfaceSize);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
  await tester.pumpWidget(
    Directionality(
      textDirection: direction,
      child: RepaintBoundary(
        key: _captureKey,
        child: ColoredBox(
          color: Colors.white,
          child:
              Center(child: Icon(icon, size: _glyphSize, color: Colors.black)),
        ),
      ),
    ),
  );
  await tester.pumpAndSettle();
  expect(tester.takeException(), isNull);
  final boundary =
      tester.renderObject<RenderRepaintBoundary>(find.byKey(_captureKey));
  final result = await tester.runAsync(() async {
    final image = await boundary.toImage(pixelRatio: 1);
    try {
      final data = await image.toByteData(format: ui.ImageByteFormat.rawRgba);
      if (data == null) {
        throw StateError('No glyph pixel data returned.');
      }
      return _GlyphPixels(
        Uint8List.fromList(
            data.buffer.asUint8List(data.offsetInBytes, data.lengthInBytes)),
        image.width,
        image.height,
      );
    } finally {
      image.dispose();
    }
  });
  expect(result, isNotNull);
  result!.expectVisibleAndContained();
  return result;
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUpAll(() async {
    final data =
        rootBundle.load('packages/otzaria_icons/lib/fonts/otzaria_icons.otf');
    await (FontLoader('packages/otzaria_icons/OtzariaIcons')..addFont(data))
        .load();
  });

  testWidgets('unchanged flat book proves the real icon font is loaded',
      (tester) async {
    final pixels = await _renderGlyph(
      tester,
      OtzariaIcons.book_open_medium_24_regular,
      TextDirection.ltr,
    );
    expect(pixels.inkRegions, hasLength(1));
    expect(pixels.holes, hasLength(2));
    final centers = pixels.holes.map((hole) => hole.centerX).toList()..sort();
    expect(centers.first, lessThan(_surfaceSize / 2));
    expect(centers.last, greaterThan(_surfaceSize / 2));
  });

  for (final direction in TextDirection.values) {
    for (final filled in [false, true]) {
      final weight = filled ? 'filled' : 'regular';
      testWidgets(
          'navigation search $weight has one clear lens ${direction.name}',
          (tester) async {
        final pixels = await _renderGlyph(
          tester,
          filled
              ? OtzariaIcons.search_24_filled
              : OtzariaIcons.search_24_regular,
          direction,
        );
        expect(
          pixels.inkRegions,
          hasLength(1),
          reason:
              'A plain magnifier has no isolated gloss mark or filled lens.',
        );
        expect(pixels.holes, hasLength(1),
            reason: 'A plain magnifier keeps one clear lens.');
        expect(pixels.holes.single.area, greaterThan(900),
            reason: 'A plain magnifier keeps a large unobstructed lens.');
      });

      testWidgets(
          'navigation reading $weight has only two flat pages ${direction.name}',
          (tester) async {
        final pixels = await _renderGlyph(
          tester,
          filled
              ? OtzariaIcons.otzaria_icon_2_page_24_filled
              : OtzariaIcons.otzaria_icon_2_page_24_regular,
          direction,
        );
        if (filled) {
          expect(
            pixels.inkRegions,
            hasLength(3),
            reason:
                'The filled book has two page faces and one enclosing edge, without a stacked cover.',
          );
          expect(pixels.holes, hasLength(1),
              reason:
                  'The filled book has one continuous gap around the page faces.');
        } else {
          expect(pixels.inkRegions, hasLength(1),
              reason: 'The regular book has a single connected outline.');
          expect(
            pixels.holes,
            hasLength(2),
            reason:
                'The regular book has two page interiors, without a third stacked-cover gap.',
          );
          final centers = pixels.holes.map((hole) => hole.centerX).toList()
            ..sort();
          expect(centers.first, lessThan(_surfaceSize / 2));
          expect(centers.last, greaterThan(_surfaceSize / 2));
        }
      });
    }
  }
}
