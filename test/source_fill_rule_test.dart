import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

/// The icon font is filled with the nonzero rule and ignores `fill-rule`, so a
/// source that relies on `evenodd` for its holes (the lines of the tablets, the
/// dots on book spines) loses them in the glyph while still looking right in a
/// browser. Holes must be separate contours wound the other way instead.
void main() {
  test('no source SVG relies on fill-rule="evenodd"', () {
    final dir = Directory(
      Platform.environment['OTZARIA_SVG_DIR'] ?? 'assets_src/svg',
    );
    final offenders = [
      for (final file in dir.listSync().whereType<File>())
        if (file.path.endsWith('.svg') &&
            file.readAsStringSync().contains('fill-rule="evenodd"'))
          file.uri.pathSegments.last,
    ]..sort();
    expect(offenders, isEmpty, reason: 'rewrite with opposite-wound holes');
  });
}
