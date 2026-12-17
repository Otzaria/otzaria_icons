import 'dart:io';

import 'package:icon_font_generator/icon_font_generator.dart';
// ignore: implementation_imports
import 'package:icon_font_generator/src/svg/outline_converter.dart';
// ignore: implementation_imports
import 'package:icon_font_generator/src/svg/path.dart';
// Version 4.1.0 otherwise embeds the current timestamp in the OTF head table.
// This exact version is pinned, and the deterministic timestamp is covered by
// the generation-drift check.
// ignore: implementation_imports
import 'package:icon_font_generator/src/utils/misc.dart';
import 'package:path/path.dart' as p;
import 'package:yaml/yaml.dart';

const _defaultLicense = 'GPL-3.0-only';
const _supportedSchemaVersion = 1;

Future<void> main(List<String> arguments) async {
  final checkOnly = arguments.contains('--check');
  if (arguments.any((argument) => argument != '--check')) {
    _fail('Usage: dart run tool/generate.dart [--check]');
  }
  final logoFile = File(p.join(Directory.current.path, 'logo.webp'));
  if (!logoFile.existsSync()) {
    _fail(
      'Missing logo.webp. The generated GitHub Pages catalog references this '
      'local deployment asset. Expected: ${logoFile.path}',
    );
  }
  final config = _readConfig(File('tool/config.yaml'));

  if (checkOnly) {
    await _checkGeneratedFiles(config);
    return;
  }

  await _runCanvasNormalization();
  await _runSanitization();
  await _runValidation();
  await _runOverlapCheck();

  final manifestFile = File(config.manifestFile);
  final manifest = _readManifest(manifestFile);
  final svgFiles = Directory(config.sourceDirectory)
      .listSync()
      .whereType<File>()
      .where((file) => p.extension(file.path).toLowerCase() == '.svg')
      .toList()
    ..sort((a, b) => a.path.compareTo(b.path));
  final filesByName = {
    for (final file in svgFiles) p.basenameWithoutExtension(file.path): file,
  };

  var changed = false;
  var nextCodepoint = manifest.icons.isEmpty
      ? config.codepointStart
      : manifest.icons
              .map((icon) => icon.codepoint)
              .reduce((a, b) => a > b ? a : b) +
          1;
  for (final name in filesByName.keys) {
    if (manifest.icons.any((icon) => icon.name == name)) continue;
    final variant = name.endsWith('_filled') ? 'filled' : 'regular';
    manifest.icons.add(
      ManifestIcon(
        id: _nextId(manifest.icons),
        name: name,
        source: p.posix.join(config.sourceDirectory, '$name.svg'),
        codepoint: nextCodepoint++,
        variant: variant,
        size: config.canvasWidth,
        matchTextDirection: false,
        deprecated: false,
        upstreamStatus: 'missing',
        upstreamEquivalent: null,
        origin: 'custom',
        basedOn: null,
        author: 'Otzaria contributors',
        license: _defaultLicense,
        upstreamCommit: null,
      ),
    );
    changed = true;
  }

  final missingFiles = manifest.icons
      .where((icon) => !filesByName.containsKey(icon.name))
      .map((icon) => icon.name)
      .toList();
  if (missingFiles.isNotEmpty) {
    _fail(
      'Manifest icons have no SVG file: ${missingFiles.join(', ')}. '
      'Existing codepoints cannot be silently removed.',
    );
  }

  manifest.icons.sort((a, b) => a.codepoint.compareTo(b.codepoint));
  _requireContiguousCodepoints(manifest, config.codepointStart);
  if (changed) {
    manifestFile.writeAsStringSync(_serializeManifest(manifest));
    stdout.writeln('Updated ${config.manifestFile} with new icon allocations.');
  }

  final svgMap = <String, String>{
    for (final icon in manifest.icons)
      icon.name: filesByName[icon.name]!.readAsStringSync(),
  };
  if (svgMap.isEmpty) {
    _fail('No SVG files found in ${config.sourceDirectory}.');
  }

  MockableDateTime.mockedDate = DateTime.utc(2026);
  final glyphs = <GenericGlyph>[
    for (final icon in manifest.icons)
      _glyphFromSvg(
        icon.name,
        icon.codepoint,
        svgMap[icon.name]!,
        ignoreShapes: config.ignoreShapes,
      ),
  ];
  for (var index = 0; index < manifest.icons.length; index++) {
    final expected = manifest.icons[index];
    final actual = glyphs[index].metadata;
    if (actual.name != expected.name || actual.charCode != expected.codepoint) {
      _fail(
        'Glyph mismatch at index $index: expected ${expected.name} at '
        '0x${expected.codepoint.toRadixString(16)}, got ${actual.name} at '
        '0x${actual.charCode?.toRadixString(16)}.',
      );
    }
  }

  File(config.fontFile).parent.createSync(recursive: true);
  final font = OpenTypeFont.createFromGlyphs(
    glyphList: glyphs,
    fontName: config.fontFamily,
    normalize: config.normalize,
    useOpenType: true,
    usePostV2: true,
  );
  writeToFile(config.fontFile, font);
  File(config.dartOutput)
    ..parent.createSync(recursive: true)
    ..writeAsStringSync(_generateDart(config, manifest.icons));
  File(config.galleryOutput)
    ..parent.createSync(recursive: true)
    ..writeAsStringSync(_generateGalleryCatalog(manifest.icons));
  File(config.testExpectationsOutput)
    ..parent.createSync(recursive: true)
    ..writeAsStringSync(_generateTestExpectations(manifest.icons));
  File(config.noticesOutput)
      .writeAsStringSync(_generateNotices(manifest.icons));
  File(config.catalogOutput)
    ..parent.createSync(recursive: true)
    ..writeAsStringSync(_generateSvgCatalog(manifest.icons));
  File(config.webCatalogOutput)
    ..parent.createSync(recursive: true)
    ..writeAsStringSync(_generateWebCatalog(manifest.icons));

  final formatResult = await Process.run(
    Platform.resolvedExecutable,
    [
      'format',
      config.dartOutput,
      config.galleryOutput,
      config.testExpectationsOutput,
    ],
  );
  if (formatResult.exitCode != 0) {
    stderr.write(formatResult.stderr);
    exit(formatResult.exitCode);
  }
  final analyzeResult = await Process.run(
    Platform.resolvedExecutable,
    ['analyze', config.dartOutput],
  );
  stdout.write(analyzeResult.stdout);
  stderr.write(analyzeResult.stderr);
  if (analyzeResult.exitCode != 0) {
    exit(analyzeResult.exitCode);
  }

  await _runGlyphRepair();

  stdout.writeln(
    'Generated ${manifest.icons.length} icons and all derived artifacts.',
  );
}

GenericGlyph _glyphFromSvg(
  String name,
  int codepoint,
  String source, {
  required bool ignoreShapes,
}) {
  final svg = Svg.parse(name, source, ignoreShapes: ignoreShapes);
  // Collect every outline from every <path> element in the SVG *before*
  // normalizing winding direction. A glyph is one nonzero-fill shape at the
  // font level: the rasterizer sums winding contributions across ALL
  // contours together, regardless of which source <path> they came from.
  // Normalizing per-path (the previous behavior) left sibling <path>
  // elements free to wind in opposite directions; where two independently
  // authored, solidly-filled layers overlapped, their contributions could
  // cancel to a winding number of zero and render as an unintended
  // transparent hole instead of the solid fill both layers intended. See
  // docs/svg_requirements.md's "Multiple <path> elements are allowed" note:
  // that guarantee only holds if winding is reconciled across all of them.
  final rawOutlines = <Outline>[];
  for (final path in svg.elementList.whereType<PathElement>()) {
    rawOutlines.addAll(PathToOutlineConverter(svg, path).convert());
  }
  final outlines = _normalizeGlyphWinding(rawOutlines);
  return GenericGlyph(
    outlines,
    svg.viewBox,
    GenericGlyphMetadata(
      charCode: codepoint,
      name: name,
      ratioX: svg.ratioX,
      ratioY: svg.ratioY,
      offset: svg.offset,
      preview: svg.toBase64(),
    ),
  );
}

/// Normalizes winding direction across *all* outlines belonging to one
/// glyph, regardless of which original `<path>` element produced them and
/// regardless of each outline's own declared `fill-rule`.
///
/// Every outline is assigned a nesting depth: the number of larger-area
/// outlines (from anywhere in the glyph) whose interior contains one of its
/// points. Even-depth outlines (top-level shapes, or shapes nested inside an
/// even number of ancestors) are forced to a consistent "positive" winding;
/// odd-depth outlines (genuine interior holes) are forced to the opposite
/// winding. This is the same nonzero-from-evenodd trick the generator
/// already used for a single self-intersecting path, now applied glyph-wide
/// so that independently drawn, overlapping solid layers reinforce each
/// other instead of cancelling out.
List<Outline> _normalizeGlyphWinding(List<Outline> outlines) {
  return outlines.map((outline) {
    final point = outline.pointList.first;
    var depth = 0;
    final outlineArea = _signedArea(outline).abs();
    for (final container in outlines) {
      if (identical(container, outline)) continue;
      if (_signedArea(container).abs() <= outlineArea) continue;
      if (_containsPoint(container, point.x.toDouble(), point.y.toDouble())) {
        depth++;
      }
    }
    final shouldBePositive = depth.isEven;
    final isPositive = _signedArea(outline) > 0;
    final points = outline.pointList.toList();
    final curves = outline.isOnCurveList.toList();
    if (isPositive != shouldBePositive) {
      points.setAll(0, points.reversed.toList());
      curves.setAll(0, curves.reversed.toList());
    }
    return Outline(
        points, curves, false, outline.hasQuadCurves, FillRule.nonzero);
  }).toList();
}

double _signedArea(Outline outline) {
  var area = 0.0;
  final points = outline.pointList;
  for (var i = 0; i < points.length; i++) {
    final a = points[i];
    final b = points[(i + 1) % points.length];
    area += a.x * b.y - b.x * a.y;
  }
  return area / 2;
}

bool _containsPoint(Outline outline, double x, double y) {
  final points = <({double x, double y})>[
    for (var i = 0; i < outline.pointList.length; i++)
      if (outline.isOnCurveList[i])
        (
          x: outline.pointList[i].x.toDouble(),
          y: outline.pointList[i].y.toDouble()
        ),
  ];
  var inside = false;
  for (var i = 0, j = points.length - 1; i < points.length; j = i++) {
    final a = points[i];
    final b = points[j];
    if ((a.y > y) != (b.y > y) &&
        x < (b.x - a.x) * (y - a.y) / (b.y - a.y) + a.x) {
      inside = !inside;
    }
  }
  return inside;
}

Future<void> _runCanvasNormalization() async {
  final result = await Process.run(
    Platform.resolvedExecutable,
    ['run', 'tool/normalize_canvas.dart'],
  );
  stdout.write(result.stdout);
  stderr.write(result.stderr);
  if (result.exitCode != 0) exit(result.exitCode);
}

Future<void> _runSanitization() async {
  final result = await Process.run(
    Platform.resolvedExecutable,
    ['run', 'tool/sanitize.dart'],
  );
  stdout.write(result.stdout);
  stderr.write(result.stderr);
  if (result.exitCode != 0) exit(result.exitCode);
}

Future<void> _runValidation() async {
  final result = await Process.run(
    Platform.resolvedExecutable,
    ['run', 'tool/validate.dart'],
  );
  stdout.write(result.stdout);
  stderr.write(result.stderr);
  if (result.exitCode != 0) exit(result.exitCode);
}

/// Gate that fails generation if any source SVG still contains overlapping or
/// seaming `<path>` layers that would corrupt once merged into a single glyph.
///
/// This closes a real hole in the pipeline: `repair_glyphs.py` rebuilds each
/// non-knockout glyph by concatenating the raw source paths with nonzero fill,
/// so it assumes the sources are already union-clean. A newly added source with
/// two overlapping, opposite-wound solid layers would ship a corrupt glyph, and
/// the `--check` reproducibility gate would NOT catch it (it only verifies that
/// regeneration is byte-stable, not that the geometry is visually correct).
/// Running `normalize_svg_overlaps.py --check` here — the same geometric,
/// idempotent check used in CI — makes that failure impossible to generate.
/// Intended interior knockouts are detected and skipped by the script.
/// Requires Python 3 with skia-pathops and fonttools.
Future<void> _runOverlapCheck() async {
  ProcessResult? result;
  for (final python in ['python3', 'python']) {
    try {
      result = await Process.run(
        python,
        ['tool/normalize_svg_overlaps.py', '--check'],
      );
      break;
    } on ProcessException {
      continue; // try the next interpreter name
    }
  }
  if (result == null) {
    _fail(
      'Could not run tool/normalize_svg_overlaps.py: no "python3"/"python" on '
      'PATH. Install Python 3 with: pip install skia-pathops fonttools',
    );
  }
  stdout.write(result.stdout);
  stderr.write(result.stderr);
  if (result.exitCode != 0) {
    _fail(
      'One or more source SVGs contain overlapping/seaming paths that would '
      'corrupt when merged into a single glyph. Run '
      'python3 tool/normalize_svg_overlaps.py to normalize them, then '
      'regenerate.',
    );
  }
}

/// Rewrites each non-knockout glyph outline in the freshly generated OTF
/// directly from its source SVG. icon_font_generator's outline converter
/// distorts a few complex glyphs (a horizontal shift on
/// book_open_large_search_24_filled, contour damage on lectern /
/// search_in_text) even from clean, correctly-wound sources; this makes the
/// font geometry match the source (and docs/icon_catalog.svg) exactly. It is
/// deterministic and preserves all generator metadata, so `--check` stays
/// reproducible. Requires Python 3 with skia-pathops and fonttools.
Future<void> _runGlyphRepair() async {
  ProcessResult? result;
  for (final python in ['python3', 'python']) {
    try {
      result = await Process.run(python, ['tool/repair_glyphs.py']);
      break;
    } on ProcessException {
      continue; // try the next interpreter name
    }
  }
  if (result == null) {
    _fail(
      'Could not run tool/repair_glyphs.py: no "python3"/"python" on PATH. '
      'Install Python 3 with: pip install skia-pathops fonttools',
    );
  }
  stdout.write(result.stdout);
  stderr.write(result.stderr);
  if (result.exitCode != 0) exit(result.exitCode);
}

Future<void> _checkGeneratedFiles(IconConfig config) async {
  final temp = Directory.systemTemp.createTempSync('otzaria_icons_check_');
  try {
    for (final path in [
      'tool',
      'assets_src',
      '.dart_tool',
      'lib',
      'example/lib/generated',
      'test/generated',
      'analysis_options.yaml',
      'pubspec.yaml',
      'logo.webp',
      config.manifestFile,
      config.noticesOutput,
      config.catalogOutput,
      config.webCatalogOutput,
    ]) {
      final source = FileSystemEntity.typeSync(path);
      final destination = p.join(temp.path, path);
      if (source == FileSystemEntityType.directory) {
        _copyDirectory(Directory(path), Directory(destination));
      } else if (source == FileSystemEntityType.file) {
        File(destination).parent.createSync(recursive: true);
        File(path).copySync(destination);
      }
    }

    final result = await Process.run(
      Platform.resolvedExecutable,
      ['run', 'tool/generate.dart'],
      workingDirectory: temp.path,
    );
    stdout.write(result.stdout);
    stderr.write(result.stderr);
    if (result.exitCode != 0) exit(result.exitCode);

    final checkedPaths = <String>[
      config.manifestFile,
      config.fontFile,
      config.dartOutput,
      config.galleryOutput,
      config.testExpectationsOutput,
      config.noticesOutput,
      config.catalogOutput,
      config.webCatalogOutput,
      ...Directory(config.sourceDirectory)
          .listSync()
          .whereType<File>()
          .map((file) => p.relative(file.path)),
    ];
    final drift = <String>[];
    for (final path in checkedPaths) {
      final current = File(path);
      final generated = File(p.join(temp.path, path));
      if (!current.existsSync() ||
          !generated.existsSync() ||
          !_bytesEqual(
              current.readAsBytesSync(), generated.readAsBytesSync())) {
        drift.add(path);
      }
    }
    if (drift.isNotEmpty) {
      _fail(
        'Generated files are stale: ${drift.join(', ')}. '
        'Run dart run tool/generate.dart.',
      );
    }
    stdout
        .writeln('Generation check passed; repository files were not changed.');
  } finally {
    temp.deleteSync(recursive: true);
  }
}

void _copyDirectory(Directory source, Directory destination) {
  destination.createSync(recursive: true);
  for (final entity in source.listSync()) {
    final target = p.join(destination.path, p.basename(entity.path));
    if (entity is Directory) {
      _copyDirectory(entity, Directory(target));
    } else if (entity is File) {
      entity.copySync(target);
    }
  }
}

bool _bytesEqual(List<int> a, List<int> b) {
  if (a.length != b.length) return false;
  for (var index = 0; index < a.length; index++) {
    if (a[index] != b[index]) return false;
  }
  return true;
}

IconManifest _readManifest(File file) {
  final yaml = loadYaml(file.readAsStringSync()) as YamlMap;
  if (yaml['schema_version'] != _supportedSchemaVersion) {
    _fail(
      '${file.path}: unsupported schema_version '
      '${yaml['schema_version']}; expected $_supportedSchemaVersion.',
    );
  }
  final icons = <ManifestIcon>[];
  for (final value in yaml['icons'] as YamlList) {
    final item = value as YamlMap;
    icons.add(
      ManifestIcon(
        id: item['id'] as String,
        name: item['name'] as String,
        source: item['source'] as String,
        codepoint: _parseCodepoint(item['codepoint'])!,
        variant: item['variant'] as String,
        size: item['size'] as int,
        matchTextDirection: item['match_text_direction'] as bool,
        deprecated: item['deprecated'] as bool,
        upstreamStatus: item['upstream_status'] as String,
        upstreamEquivalent: item['upstream_equivalent'] as String?,
        origin: item['origin'] as String,
        basedOn: item['based_on'] as String?,
        author: item['author'] as String,
        license: item['license'] as String? ?? _defaultLicense,
        upstreamCommit: item['upstream_commit'] as String?,
      ),
    );
  }
  return IconManifest(
    schemaVersion: yaml['schema_version'] as int,
    icons: icons,
  );
}

/// Enforces the append-only codepoint contract.
///
/// icon_font_generator 4.1.0 requires codepoints to be a dense run from
/// [codepointStart]. Combined with the "missing SVG" guard above (an existing
/// icon's source cannot silently disappear), this makes codepoints stable:
/// new icons are only ever appended after the current maximum, and no shipped
/// codepoint is reassigned. To retire an icon, mark it `deprecated: true` in
/// the manifest and keep its entry (and SVG) so its slot stays reserved —
/// deleting the entry would renumber every later icon and break consumers.
void _requireContiguousCodepoints(IconManifest manifest, int codepointStart) {
  for (var index = 0; index < manifest.icons.length; index++) {
    final expected = codepointStart + index;
    if (manifest.icons[index].codepoint != expected) {
      _fail(
        'icon_font_generator 4.1.0 requires contiguous codepoints. '
        '${manifest.icons[index].name} must be 0x${expected.toRadixString(16)} '
        'but is 0x${manifest.icons[index].codepoint.toRadixString(16)}.',
      );
    }
  }
}

IconConfig _readConfig(File file) {
  if (!file.existsSync()) _fail('Missing ${file.path}.');
  final yaml = loadYaml(file.readAsStringSync());
  if (yaml is! YamlMap) _fail('${file.path}: root must be a map.');

  T requiredValue<T>(String key) {
    final value = yaml[key];
    if (value is! T) _fail('${file.path}: "$key" must be a $T.');
    return value;
  }

  final width = requiredValue<int>('canvas_width');
  final height = requiredValue<int>('canvas_height');
  if (width != height) _fail('Only square icon canvases are supported.');
  final start = _parseCodepoint(yaml['codepoint_start']);
  if (start == null) _fail('${file.path}: invalid codepoint_start.');
  return IconConfig(
    packageName: requiredValue<String>('package_name'),
    className: requiredValue<String>('class_name'),
    fontFamily: requiredValue<String>('font_family'),
    fontFile: requiredValue<String>('font_file'),
    sourceDirectory: requiredValue<String>('source_directory'),
    manifestFile: requiredValue<String>('manifest_file'),
    dartOutput: requiredValue<String>('dart_output'),
    galleryOutput: requiredValue<String>('gallery_output'),
    testExpectationsOutput: requiredValue<String>('test_expectations_output'),
    noticesOutput: requiredValue<String>('notices_output'),
    catalogOutput: requiredValue<String>('catalog_output'),
    webCatalogOutput: requiredValue<String>('web_catalog_output'),
    canvasWidth: width,
    canvasHeight: height,
    codepointStart: start,
    normalize: requiredValue<bool>('normalize'),
    ignoreShapes: requiredValue<bool>('ignore_shapes'),
  );
}

String _generateDart(IconConfig config, List<ManifestIcon> icons) {
  final buffer = StringBuffer()
    ..writeln('// GENERATED CODE - DO NOT MODIFY BY HAND.')
    ..writeln('// Generated by tool/generate.dart from icon_manifest.yaml.')
    ..writeln(
      '// ignore_for_file: constant_identifier_names, deprecated_member_use',
    )
    ..writeln()
    ..writeln("import 'package:flutter/widgets.dart';")
    ..writeln()
    ..writeln('/// Custom icons used by Otzaria.')
    ..writeln('abstract final class ${config.className} {')
    ..writeln("  static const String fontFamily = '${config.fontFamily}';")
    ..writeln("  static const String fontPackage = '${config.packageName}';")
    ..writeln();
  for (final icon in icons) {
    buffer.writeln('  /// `${icon.name}.svg`');
    // A retired icon keeps its codepoint reserved (codepoints are append-only)
    // but warns consumers at the call site. No-op while every manifest entry
    // has `deprecated: false`.
    if (icon.deprecated) {
      buffer.writeln(
        "  @Deprecated('${icon.name} is deprecated and may be removed in a "
        "future major release; its codepoint stays reserved.')",
      );
    }
    buffer
      ..writeln('  static const IconData ${icon.name} = IconData(')
      ..writeln('    0x${icon.codepoint.toRadixString(16)},')
      ..writeln('    fontFamily: fontFamily,')
      ..writeln('    fontPackage: fontPackage,');
    // Directional glyphs mirror in RTL layouts. No-op while every manifest
    // entry has `match_text_direction: false`.
    if (icon.matchTextDirection) {
      buffer.writeln('    matchTextDirection: true,');
    }
    buffer
      ..writeln('  );')
      ..writeln();
  }
  // A name-keyed map of every icon, so consumers can build pickers, iterate,
  // or look an icon up by name at runtime. Insertion order is codepoint order.
  buffer
    ..writeln('  /// Every icon in this library, keyed by its name.')
    ..writeln(
      '  static const Map<String, IconData> allIcons = <String, IconData>{',
    );
  for (final icon in icons) {
    buffer.writeln("    '${icon.name}': ${icon.name},");
  }
  buffer
    ..writeln('  };')
    ..writeln('}');
  return buffer.toString();
}

String _generateGalleryCatalog(List<ManifestIcon> icons) {
  final buffer = StringBuffer()
    ..writeln('// GENERATED CODE - DO NOT MODIFY BY HAND.')
    ..writeln('// Generated by tool/generate.dart from icon_manifest.yaml.')
    ..writeln('// ignore_for_file: deprecated_member_use')
    ..writeln()
    ..writeln("import 'package:flutter/widgets.dart';")
    ..writeln("import 'package:otzaria_icons/otzaria_icons.dart';")
    ..writeln()
    ..writeln('final class GalleryIcon {')
    ..writeln('  const GalleryIcon(this.name, this.data);')
    ..writeln()
    ..writeln('  final String name;')
    ..writeln('  final IconData data;')
    ..writeln('}')
    ..writeln()
    ..writeln('const iconCatalog = <GalleryIcon>[');
  for (final icon in icons) {
    buffer.writeln(
      "  GalleryIcon('${icon.name}', OtzariaIcons.${icon.name}),",
    );
  }
  buffer.writeln('];');
  return buffer.toString();
}

String _generateTestExpectations(List<ManifestIcon> icons) {
  final buffer = StringBuffer()
    ..writeln('// GENERATED CODE - DO NOT MODIFY BY HAND.')
    ..writeln('// Generated by tool/generate.dart from icon_manifest.yaml.')
    ..writeln()
    ..writeln("import 'package:flutter/widgets.dart';")
    ..writeln("import 'package:otzaria_icons/otzaria_icons.dart';")
    ..writeln()
    ..writeln('const generatedIconExpectations = <String, IconData>{');
  for (final icon in icons) {
    buffer.writeln(
      "  '${icon.name}': OtzariaIcons.${icon.name},",
    );
  }
  buffer.writeln('};');
  return buffer.toString();
}

String _generateNotices(List<ManifestIcon> icons) {
  final modified = icons.where((icon) => icon.origin == 'modified_fluent');
  final buffer = StringBuffer()
    ..writeln('# Third-party notices')
    ..writeln()
    ..writeln(
      'This file is generated from `icon_manifest.yaml` by '
      '`tool/generate.dart`.',
    )
    ..writeln();
  if (modified.isEmpty) {
    buffer
      ..writeln(
        'No third-party icon artwork is included in the current release.',
      )
      ..writeln()
      ..writeln(
        'Every current icon is recorded as original artwork (`origin: custom`) '
        'and is released under GPL-3.0-only. See `LICENSE`.',
      );
  } else {
    buffer
      ..writeln('## Modified Fluent UI System Icons')
      ..writeln()
      ..writeln(
        'The following entries are derivative works and retain the provenance '
        'recorded in the manifest:',
      )
      ..writeln();
    for (final icon in modified) {
      buffer.writeln(
        '- `${icon.name}` — based on `${icon.basedOn}` at '
        '`${icon.upstreamCommit}`; license: ${icon.license}.',
      );
    }
  }
  buffer
    ..writeln()
    ..writeln('## Fonts')
    ..writeln()
    ..writeln(
      'The numerals in `alef_1` to `alef_5` are outlines of the digits 1-5 of '
      'Tinos Regular, thickened and set beside the alef (see '
      '`tool/numerals_from_tinos.py`). Tinos is copyright (c) 2010-2012 '
      'Google Corporation and is licensed under the Apache License, '
      'Version 2.0 (https://www.apache.org/licenses/LICENSE-2.0).',
    );
  return buffer.toString();
}

/// Groups the icons into `regular` / `filled` pairs, in the order each base
/// name first appears. An icon with only one variant is a group of its own.
Map<String, Map<String, ManifestIcon>> _iconPairs(List<ManifestIcon> icons) {
  final pattern = RegExp(r'^(.*)_24_(regular|filled)$');
  final groups = <String, Map<String, ManifestIcon>>{};
  for (final icon in icons) {
    final match = pattern.firstMatch(icon.name);
    final base = match?.group(1) ?? icon.name;
    final variant = match?.group(2) ?? 'single';
    groups.putIfAbsent(base, () => {})[variant] = icon;
  }
  return groups;
}

/// The family of an icon: its name up to the first underscore (`search` for
/// `search_in_book`). Both catalogs list icons by family, in alphabetical order.
/// The name of an icon without its `_24_regular` / `_24_filled` suffix.
String _iconBase(String name) =>
    name.replaceFirst(RegExp(r'_24_(regular|filled)$'), '');

String _iconFamily(String base) => base.split('_').first;

/// How the catalogs arrange the icons: sections by theme, each holding visual
/// groups in display order. A group has a heading and a pattern for the icon
/// names (without `_24_regular`) in it; the first group, over all sections,
/// that matches an icon takes it, so a pattern may be a catch-all that comes
/// after the narrower ones. A family can be split (an open book is not mixed
/// with a closed one) and unrelated one-off icons are gathered by theme. Inside
/// a group the icons are alphabetical. An icon no group matches goes to a final
/// section, grouped by family, so a new icon always shows up.
const _catalogSections = <(String, List<(String, String)>)>[
  (
    'אותיות עבריות',
    [
      (
        'אלף – צורות אות',
        r'^alef(_[1-5]|_alef|_behind_alef|_latin_a|_mix|_near_alef.*|_niqqud.*|_punctuation|_rashi|_stam|_writing)?$',
      ),
      ('אלף – עם תג', r'^alef_'),
      ('בית', r'^beit(_behind_alef|_near_alef)?$'),
      ('טית', r'^tet(_|$)'),
      ('וו', r'^vav_'),
    ],
  ),
  (
    'יודאיקה',
    [
      (
        'תורה וחפצי קודש',
        r'^(torah_scroll|luchot_habrit|mount_sinai|mezuzah|tefillin|beit_hamikdash|lectern|quill_inkwell|megillah)$',
      ),
      (
        'שבת וחגים',
        r'^(chanukiah|dreidel|havdalah|kiddush_cup|matza|menorah|shabbat_candles|shamor_vezachor|shofar)$',
      ),
      (
        'לוח שנה וזמני היום',
        r'^(calendar(_.*)?|sunrise|sunset|stars_tzeis)$',
      ),
    ],
  ),
  (
    'ספרים וספריות',
    [
      ('ספר סגור', r'^book(_(?!open_|fanned$).*)?$'),
      ('ספר פתוח', r'^book_(open_|fanned$)'),
      ('חוברת', r'^booklet'),
      ('ערימות ספרים', r'^books_'),
      ('מדף וארון ספרים', r'^(book(shelf|case)|dependent_library)'),
      ('ספרייה', r'^library'),
    ],
  ),
  (
    'מסמכים והערות',
    [
      (
        'מסמך – סוגי קבצים',
        r'^document_(alef|tet|html|md|pdf|word|text|tzurat_hadaf|bullet_list|column)$',
      ),
      ('מסמך – עם תג', r'^document_'),
      ('הערה', r'^note_'),
      ('מחברת', r'^notebook'),
    ],
  ),
  (
    'חיפוש וקישורים',
    [
      ('חיפוש – בסיסי', r'^search(_auto|_check|_empty|_not_found)?$'),
      ('חיפוש – במקום מסוים', r'^search_in_'),
      ('חיפוש – מצבים', r'^search_'),
      ('קישור', r'^links?(_|$)'),
    ],
  ),
  (
    'טקסט ופריסה',
    [
      ('טקסט – רשימות', r'^text_(alef_bet_list|bullet_list.*|number_list)$'),
      (
        'טקסט – עברית',
        r'^text_(font_.*hebrew|sort_.*hebrew|underline_hebrew)$',
      ),
      ('טקסט – פריסה', r'^text_'),
      ('רשימות ומשימות', r'^(list|group_list|apps_.*|task_.*|clipboard_.*)$'),
      ('חלוניות וחלונות', r'^(panel_|window_)'),
    ],
  ),
  (
    'כללי',
    [
      ('אוצריא', r'^otzaria_'),
      (
        'סטטוס, אנשים ומקומות',
        r'^(check|cross|clock_.*|plugin_.*|person(_.*)?|location_.*)$',
      ),
    ],
  ),
];

/// Where an icon sits in the catalogs: [key] sorts by section, then group; the
/// section and group titles are the headings. [explicit] is false for an icon
/// that no group matches.
({String key, String section, String title, bool explicit}) _catalogGroup(
  String base,
) {
  for (var s = 0; s < _catalogSections.length; s++) {
    final groups = _catalogSections[s].$2;
    for (var g = 0; g < groups.length; g++) {
      if (RegExp(groups[g].$2).hasMatch(base)) {
        return (
          key:
              '${s.toString().padLeft(2, '0')}.${g.toString().padLeft(2, '0')}',
          section: _catalogSections[s].$1,
          title: groups[g].$1,
          explicit: true,
        );
      }
    }
  }
  final family = _iconFamily(base);
  return (key: '99.$family', section: 'אחר', title: family, explicit: false);
}

/// One run of icons in the catalogs. A group of several icons is a block of its
/// own, with a heading; consecutive one-icon groups share a block with no
/// heading, so a lone icon does not take a whole row.
class _CatalogBlock {
  _CatalogBlock(this.section, this.title);

  final String section;
  final String? title;
  final pairs = <MapEntry<String, Map<String, ManifestIcon>>>[];
}

/// Orders the pairs by section, visual group and name, and splits them into
/// blocks. The first block of each section starts the section.
List<_CatalogBlock> _catalogBlocks(List<ManifestIcon> icons) {
  final pairs = _iconPairs(icons).entries.toList()
    ..sort((a, b) {
      final byGroup = _catalogGroup(
        a.key,
      ).key.compareTo(_catalogGroup(b.key).key);
      return byGroup != 0 ? byGroup : a.key.compareTo(b.key);
    });
  final sizes = <String, int>{};
  for (final pair in pairs) {
    sizes.update(
      _catalogGroup(pair.key).key,
      (n) => n + 1,
      ifAbsent: () => 1,
    );
  }
  final blocks = <_CatalogBlock>[];
  for (final pair in pairs) {
    final group = _catalogGroup(pair.key);
    final headed = group.explicit || sizes[group.key]! > 1;
    final last = blocks.isEmpty ? null : blocks.last;
    final joins = last != null &&
        last.section == group.section &&
        (headed ? last.title == group.title : last.title == null);
    final block = joins
        ? last
        : _CatalogBlock(group.section, headed ? group.title : null);
    if (!joins) blocks.add(block);
    block.pairs.add(pair);
  }
  return blocks;
}

String _generateSvgCatalog(List<ManifestIcon> icons) {
  // Contact sheet of regular/filled pairs, alphabetical: a section per first
  // letter, and inside it the groups one after the other (a heading for each
  // group of several icons, one-icon groups together without a heading).
  // Four pairs (eight icons) per row, the two variants of an icon always side
  // by side and the base name centred under them. Names are centered and, only
  // when too long to fit, squeezed to the tile width; every glyph also carries
  // a <title> so the full name shows on hover.
  const columns = 4;
  const tileW = 150;
  const tileH = 84;
  const margin = 20;
  const headerH = 56;
  const letterH = 40;
  const familyH = 24;
  const glyph = 46;
  const gap = 6;
  const fontSize = 9;
  const usable = tileW - 10;
  const width = columns * tileW + margin * 2;
  final body = StringBuffer();
  var y = headerH;
  String? section;
  for (final block in _catalogBlocks(icons)) {
    if (block.section != section) {
      section = block.section;
      y += 8;
      body
        ..writeln(
          '<text x="${width - margin}" y="${y + 24}" direction="rtl" '
          'text-anchor="start" font-family="Arial, sans-serif" '
          'font-size="20" font-weight="700" fill="#202020">$section</text>',
        )
        ..writeln(
          '<line x1="$margin" y1="${y + 18}" '
          'x2="${width - margin - 11 * section.length - 16}" y2="${y + 18}" '
          'stroke="#d8d8d8"/>',
        );
      y += letterH;
    }
    if (block.title != null) {
      body.writeln(
        '<text x="${width - margin}" y="${y + 14}" direction="rtl" '
        'text-anchor="start" font-family="Arial, sans-serif" '
        'font-size="13" font-weight="600" fill="#886a3a">${block.title}</text>',
      );
      y += familyH;
    }
    for (var index = 0; index < block.pairs.length; index++) {
      final base = block.pairs[index].key;
      final variants = block.pairs[index].value;
      final tileX = margin + (index % columns) * tileW;
      final tileY = y + (index ~/ columns) * tileH;
      final centerX = tileX + tileW ~/ 2;
      final shown = [
        for (final v in const ['regular', 'filled', 'single'])
          if (variants.containsKey(v)) variants[v]!,
      ];
      final span = shown.length * glyph + (shown.length - 1) * gap;
      for (var k = 0; k < shown.length; k++) {
        final icon = shown[k];
        final document = File(icon.source).readAsStringSync();
        // Extract the inner markup of the <svg> root. Anchor on the <svg tag
        // and take the first '>' at or after it, so an XML prolog or leading
        // comment (both pass validate.dart, which only restricts elements)
        // can't be mistaken for the end of the opening tag. Sources are
        // canonical single <svg>...</svg> documents, so this is identical
        // output for them.
        final svgStart = document.indexOf('<svg');
        final inner = document.substring(
          document.indexOf('>', svgStart) + 1,
          document.lastIndexOf('</svg>'),
        );
        final x = centerX - span ~/ 2 + k * (glyph + gap);
        body.writeln(
          '<svg x="$x" y="${tileY + 6}" '
          'width="$glyph" height="$glyph" viewBox="0 0 24 24" '
          'color="#202020"><title>${icon.name}</title>$inner</svg>',
        );
      }
      final fit = base.length * 0.6 * fontSize > usable
          ? ' textLength="$usable" lengthAdjust="spacingAndGlyphs"'
          : '';
      body.writeln(
        '<text x="$centerX" y="${tileY + glyph + 22}" text-anchor="middle" '
        'font-family="Consolas, monospace" font-size="$fontSize" '
        'fill="#444444"$fit>$base</text>',
      );
    }
    y += (block.pairs.length / columns).ceil() * tileH;
  }
  final height = y + margin;
  return '<svg xmlns="http://www.w3.org/2000/svg" '
      'width="$width" height="$height" viewBox="0 0 $width $height">\n'
      '<rect width="100%" height="100%" fill="#ffffff"/>\n'
      '<text x="$margin" y="36" font-family="Arial, sans-serif" '
      'font-size="22" font-weight="600" fill="#202020">'
      'Otzaria Icons (${icons.length})</text>\n'
      '$body</svg>\n';
}

String _generateWebCatalog(List<ManifestIcon> icons) {
  final iconData = icons
      .map(
        (icon) =>
            "    { name: '${icon.name}', codepoint: 0x${icon.codepoint.toRadixString(16)}, section: '${_catalogGroup(_iconBase(icon.name)).section}', group: '${_catalogGroup(_iconBase(icon.name)).title}', order: '${_catalogGroup(_iconBase(icon.name)).key}' },",
      )
      .join('\n');
  return r'''<!doctype html>
<html lang="he" dir="rtl">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="description" content="קטלוג האייקונים של אוצריא">
  <title>גלריית האייקונים</title>
  <link rel="icon" type="image/svg+xml" href="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><rect x='5' y='5' width='90' height='90' rx='12' fill='%234A90D9'/><circle cx='35' cy='35' r='15' fill='white'/><circle cx='50' cy='50' r='8' fill='%23FFD700'/><path d='M15 80l25-30 20 20 15-10 20 25' stroke='white' stroke-width='4' fill='none' stroke-linecap='round' stroke-linejoin='round'/></svg>">
  <style>
    @font-face {
      font-family: "OtzariaIcons";
      src: url("./lib/fonts/otzaria_icons.otf") format("opentype");
      font-display: block;
    }
    :root { color-scheme: light; --bg: #f7f4ed; --surface: #fffdf8; --card: #ffffff; --text: #25231f; --muted: #716b60; --border: #e7dfd2; --accent: #9b6c2f; --accent-soft: #f1e4ce; --shadow: 0 14px 40px rgba(67, 49, 25, .08); }
    * { box-sizing: border-box; }
    body { margin: 0; background: var(--bg); color: var(--text); font-family: Arial, "Noto Sans Hebrew", sans-serif; text-align: center; }
    .hero { padding: 64px 20px 92px; background: radial-gradient(circle at 50% -30%, #fff 0, transparent 58%), linear-gradient(145deg, #f7f0e4, #efe4d1); border-bottom: 1px solid var(--border); }
    .brand { display: inline-flex; align-items: center; gap: 10px; margin-bottom: 20px; color: var(--accent); font-size: 15px; font-weight: 700; }
    .brand-mark { display: grid; width: 38px; height: 38px; place-items: center; border: 1px solid #d8c29f; border-radius: 50%; background: rgba(255,255,255,.65); font-size: 21px; }
    .hero-logo { display: inline-block; width: min(180px, 42vw); height: auto; }
    h1 { margin: 0 0 12px; font-size: clamp(2.35rem, 7vw, 4.6rem); letter-spacing: -.035em; }
    .subtitle { max-width: 620px; margin: 0 auto; color: var(--muted); font-size: clamp(1rem, 2.5vw, 1.2rem); line-height: 1.7; }
    main { width: min(900px, calc(100% - 32px)); margin: -48px auto 0; padding-bottom: 64px; position: relative; }
    .toolbar { margin-bottom: 28px; padding: 18px; border: 1px solid var(--border); border-radius: 18px; background: rgba(255,253,248,.94); box-shadow: var(--shadow); backdrop-filter: blur(12px); }
    .controls { display: flex; flex-wrap: wrap; justify-content: center; align-items: center; gap: 12px; }
    input[type="search"] { width: min(520px, 100%); min-height: 50px; padding: 0 18px; border: 1px solid var(--border); border-radius: 12px; outline: none; background: var(--card); color: var(--text); font: inherit; transition: border-color .2s, box-shadow .2s; }
    input[type="search"]:focus { border-color: var(--accent); box-shadow: 0 0 0 3px rgba(155,108,47,.13); }
    .size-control { display: flex; align-items: center; gap: 8px; min-height: 50px; padding: 0 10px; border: 1px solid var(--border); border-radius: 12px; background: var(--card); }
    button { width: 36px; height: 36px; border: 0; border-radius: 9px; background: transparent; color: var(--accent); font-size: 23px; cursor: pointer; }
    button:hover, button:focus-visible { background: var(--accent-soft); outline: none; }
    input[type="range"] { width: 120px; accent-color: var(--accent); }
    .results { margin: 0 4px 16px; color: var(--muted); font-size: 14px; text-align: right; }
    /* The icons are arranged by theme: a section per theme and, inside it, one
       block per visual group. One card per icon holds its regular and filled variants side by side, so
       a pair can never be split across two rows. */
    #grid { text-align: right; }
    .tiles { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; margin-bottom: 18px; }
    .section { margin: 26px 4px 10px; padding-bottom: 6px; border-bottom: 1px solid var(--border); color: var(--text); font: 700 24px Arial, sans-serif; direction: rtl; text-align: right; }
    .family { margin: 14px 4px 8px; color: var(--accent); font: 700 15px Arial, "Noto Sans Hebrew", sans-serif; direction: rtl; text-align: right; }
    .family small { margin-inline-start: 8px; color: var(--muted); font-weight: 400; }
    .card { container-type: inline-size; min-width: 0; padding: 10px 6px 8px; border: 1px solid var(--border); border-radius: 16px; background: var(--card); box-shadow: 0 3px 14px rgba(67,49,25,.035); transition: border-color .18s, box-shadow .18s; }
    .card:hover { border-color: #d5c2a3; box-shadow: 0 12px 30px rgba(67,49,25,.09); }
    .pair { display: flex; justify-content: center; gap: 2px; }
    .half { flex: 0 1 auto; width: auto; height: auto; min-width: 0; padding: 4px; border: 1px solid transparent; border-radius: 12px; background: transparent; cursor: pointer; transition: background .15s, border-color .15s; }
    .half:hover { background: var(--accent-soft); }
    .half:focus-visible { outline: none; border-color: var(--accent); box-shadow: 0 0 0 3px rgba(155,108,47,.18); }
    .half.selected { border-color: var(--accent); box-shadow: 0 0 0 2px rgba(155,108,47,.28); }
    .icon { display: grid; width: 1em; height: 1em; place-items: center; font-family: "OtzariaIcons"; font-size: min(var(--icon-size, 72px), 40cqw); line-height: 1; color: #28241e; }
    .variant { display: block; margin-top: 2px; font: 10px/1.3 Consolas, monospace; color: var(--muted); }
    .name { direction: ltr; min-height: 22px; display: grid; place-items: center; margin-top: 4px; overflow-wrap: anywhere; font: 13px/1.4 Consolas, monospace; color: var(--muted); }
    #empty { display: none; padding: 60px 0; color: var(--muted); }
    footer { padding: 8px 20px 42px; color: var(--muted); font-size: 14px; }
    footer a { color: var(--accent); text-decoration: none; }
    footer a:hover { text-decoration: underline; }
    .usage { width: min(760px, calc(100% - 32px)); margin: 8px auto 0; display: grid; gap: 14px; }
    .usage-block { border: 1px solid var(--border); border-radius: 14px; background: var(--surface); overflow: hidden; box-shadow: 0 3px 14px rgba(67,49,25,.04); }
    .usage-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 10px 14px; border-bottom: 1px solid var(--border); }
    .usage-title { color: var(--muted); font-size: 14px; font-weight: 700; }
    .copy-btn { width: auto; height: auto; padding: 6px 14px; border-radius: 9px; background: var(--accent-soft); color: var(--accent); font: 700 13px Arial, "Noto Sans Hebrew", sans-serif; }
    .copy-btn:hover, .copy-btn:focus-visible { background: var(--accent); color: #fff; }
    .code { direction: ltr; text-align: left; margin: 0; padding: 14px; background: #141414; color: #e8e4da; font: 14px/1.6 Consolas, monospace; overflow-x: auto; white-space: pre; }
    /* The grid follows the width: four pairs (eight icons) per row on a wide
       screen, three (six) below 1100px, two (four) below 700px and one (two)
       below 331px - always a whole number of pairs. */
    @media (min-width: 1100px) { main { width: min(1180px, calc(100% - 32px)); } #grid .tiles { grid-template-columns: repeat(4, minmax(0, 1fr)); } }
    @media (max-width: 1099px) { #grid .tiles { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
    @media (max-width: 699px) { #grid .tiles { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
    @media (max-width: 560px) { .hero { padding-top: 46px; } main { width: min(100% - 20px, 900px); } .toolbar { padding: 12px; } .size-control { width: 100%; justify-content: center; } #grid .tiles { gap: 8px; } .card { padding-inline: 2px; } }
    @media (max-width: 330px) { #grid .tiles { grid-template-columns: minmax(0, 1fr); } }
  </style>
</head>
<body>
  <header class="hero">
    <div style="text-align: center; padding: 0.5rem 0;">
      <img class="hero-logo" src="./logo.webp" alt="אוצריא">
    </div>
    <h1>ספריית האייקונים</h1>
    <p class="subtitle">אייקונים נוספים עבור אוצריא, זמינים לתצוגה בכל גודל ומוכנים לשימוש בפרויקט.</p>
  </header>
  <main>
    <div class="toolbar">
      <div class="controls">
        <input id="search" type="search" placeholder="חיפוש לפי שם האייקון…" aria-label="חיפוש אייקונים" autocomplete="off">
        <div class="size-control" aria-label="שינוי גודל התצוגה">
          <button id="smaller" type="button" title="הקטנה" aria-label="הקטנת האייקונים">−</button>
          <input id="size" type="range" min="40" max="128" step="4" value="72" aria-label="גודל האייקונים">
          <button id="larger" type="button" title="הגדלה" aria-label="הגדלת האייקונים">+</button>
        </div>
      </div>
    </div>
    <p class="results"><span id="count"></span> אייקונים מוצגים</p>
    <section id="grid" aria-live="polite"></section>
    <p id="empty">לא נמצאו אייקונים מתאימים.</p>
    <section class="usage" aria-label="שימוש באייקון">
      <div class="usage-block">
        <div class="usage-head">
          <span class="usage-title">ייבוא לקובץ</span>
          <button class="copy-btn" type="button" data-target="import-code">העתקה</button>
        </div>
        <pre class="code" id="import-code">import 'package:otzaria_icons/otzaria_icons.dart';</pre>
      </div>
      <div class="usage-block">
        <div class="usage-head">
          <span class="usage-title">שימוש באייקון (לחץ על אייקון)</span>
          <button class="copy-btn" type="button" data-target="use-code">העתקה</button>
        </div>
        <pre class="code" id="use-code">const Icon(OtzariaIcons.XXX);</pre>
      </div>
    </section>
  </main>
  <footer style="text-align: center; padding: 1.5rem; font-size: 0.9rem; line-height: 1.6; color: #555;">
    <p style="margin: 0 0 0.5rem 0;">
      פרויקט ספריית האייקונים הינו קוד פתוח ברישיון GPL-3.0
      <br>
      כהשלמה לספריית
      <a href="https://github.com/microsoft/fluentui-system-icons" target="_blank" rel="noopener">Fluent UI System Icons</a>
    </p>
    <p style="margin: 0;">
      <a href="https://www.otzaria.org/">אתר אוצריא</a>
      ·
      <a href="https://github.com/Otzaria/otzaria_icons">פרויקט האייקונים ב-GitHub</a>
    </p>
  </footer>
  <script>
  const icons = [
{{ICON_DATA}}
  ];
  const grid = document.querySelector('#grid');
  const search = document.querySelector('#search');
  const size = document.querySelector('#size');
  const empty = document.querySelector('#empty');
  const count = document.querySelector('#count');

  // The two variants of an icon are shown together on one card.
  const pairs = new Map();
  for (const icon of icons) {
    const match = icon.name.match(/^(.*)_24_(regular|filled)$/);
    const base = match ? match[1] : icon.name;
    const variant = match ? match[2] : '';
    if (!pairs.has(base)) pairs.set(base, { base, section: icon.section, group: icon.group, order: icon.order, variants: [] });
    pairs.get(base).variants.push({ icon, variant });
  }
  const order = { regular: 0, filled: 1, '': 2 };
  for (const pair of pairs.values()) {
    pair.variants.sort((a, b) => order[a.variant] - order[b.variant]);
  }

  const sizes = new Map();
  for (const pair of pairs.values()) sizes.set(pair.order, (sizes.get(pair.order) || 0) + 1);
  const before = (a, b) => (a < b ? -1 : a > b ? 1 : 0);

  function card(pair) {
    const card = document.createElement('article');
    card.className = 'card';
    const row = document.createElement('div');
    row.className = 'pair';
    for (const { icon, variant } of pair.variants) {
      const half = document.createElement('button');
      half.type = 'button';
      half.className = 'half';
      half.title = icon.name;
      half.addEventListener('click', () => selectIcon(half, icon.name));
      const glyph = document.createElement('span');
      glyph.className = 'icon';
      glyph.setAttribute('aria-hidden', 'true');
      glyph.textContent = String.fromCodePoint(icon.codepoint);
      const label = document.createElement('span');
      label.className = 'variant';
      label.textContent = variant;
      half.append(glyph, label);
      row.append(half);
    }
    const name = document.createElement('div');
    name.className = 'name';
    name.textContent = pair.base;
    card.append(row, name);
    return card;
  }

  // By theme: a section per theme and, inside it, a block per visual group (an
  // open book apart from a closed one). Icons that fit no group and are alone
  // in their family share a block with no heading.
  function render() {
    const query = search.value.trim().toLowerCase();
    const visible = [...pairs.values()]
      .filter(pair => pair.base.toLowerCase().includes(query))
      .sort((a, b) => before(a.order, b.order) || before(a.base, b.base));
    const nodes = [];
    let section = null;
    let tiles = null;
    let block = null;
    for (const pair of visible) {
      const shared = !pair.order.startsWith('99.') || sizes.get(pair.order) > 1;
      if (pair.section !== section) {
        section = pair.section;
        block = null;
        const heading = document.createElement('h2');
        heading.className = 'section';
        heading.textContent = section;
        nodes.push(heading);
      }
      const key = shared ? pair.order : '';
      if (block !== key || !tiles) {
        block = key;
        if (shared) {
          const heading = document.createElement('h3');
          heading.className = 'family';
          heading.textContent = pair.group;
          const total = document.createElement('small');
          total.textContent = sizes.get(pair.order);
          heading.append(total);
          nodes.push(heading);
        }
        tiles = document.createElement('div');
        tiles.className = 'tiles';
        nodes.push(tiles);
      }
      tiles.append(card(pair));
    }
    grid.replaceChildren(...nodes);
    count.textContent = visible.reduce((n, pair) => n + pair.variants.length, 0);
    empty.style.display = visible.length ? 'none' : 'block';
  }

  function changeSize(delta) {
    size.value = Math.min(Number(size.max), Math.max(Number(size.min), Number(size.value) + delta));
    size.dispatchEvent(new Event('input'));
  }
  search.addEventListener('input', render);
  size.addEventListener('input', () => document.documentElement.style.setProperty('--icon-size', `${size.value}px`));
  document.querySelector('#smaller').addEventListener('click', () => changeSize(-4));
  document.querySelector('#larger').addEventListener('click', () => changeSize(4));

  const useCode = document.querySelector('#use-code');
  function setUsage(name) {
    useCode.textContent = `const Icon(OtzariaIcons.${name});`;
  }
  function selectIcon(card, name) {
    grid.querySelectorAll('.half.selected').forEach(c => c.classList.remove('selected'));
    card.classList.add('selected');
    setUsage(name);
  }
  document.querySelectorAll('.copy-btn').forEach(btn => {
    btn.addEventListener('click', async () => {
      const target = document.getElementById(btn.dataset.target);
      try {
        await navigator.clipboard.writeText(target.textContent);
      } catch (err) {
        const range = document.createRange();
        range.selectNodeContents(target);
        const sel = getSelection();
        sel.removeAllRanges();
        sel.addRange(range);
      }
      const label = btn.textContent;
      btn.textContent = 'הועתק ✓';
      setTimeout(() => { btn.textContent = label; }, 1200);
    });
  });

  const firstName = icons.map(i => i.name).sort(before)[0];
  if (firstName) setUsage(firstName);
  render();
  </script>
</body>
</html>
'''
      .replaceFirst('{{ICON_DATA}}', iconData);
}

String _serializeManifest(IconManifest manifest) {
  final buffer = StringBuffer()
    ..writeln('schema_version: ${manifest.schemaVersion}')
    ..writeln('icons:');
  for (final icon in manifest.icons) {
    buffer
      ..writeln('  - id: ${icon.id}')
      ..writeln('    name: ${icon.name}')
      ..writeln('    source: ${icon.source}')
      ..writeln('    codepoint: 0x${icon.codepoint.toRadixString(16)}')
      ..writeln('    variant: ${icon.variant}')
      ..writeln('    size: ${icon.size}')
      ..writeln('    match_text_direction: ${icon.matchTextDirection}')
      ..writeln('    deprecated: ${icon.deprecated}')
      ..writeln('    upstream_status: ${icon.upstreamStatus}')
      ..writeln(
        '    upstream_equivalent: ${_yamlNullable(icon.upstreamEquivalent)}',
      )
      ..writeln('    origin: ${icon.origin}')
      ..writeln('    based_on: ${_yamlNullable(icon.basedOn)}')
      ..writeln('    author: ${_yamlScalar(icon.author)}')
      ..writeln('    license: ${_yamlScalar(icon.license)}')
      ..writeln('    upstream_commit: ${_yamlNullable(icon.upstreamCommit)}');
  }
  return buffer.toString();
}

String _yamlNullable(String? value) =>
    value == null ? 'null' : _yamlScalar(value);

/// Writes a provenance string as YAML, quoting it when writing it bare would
/// not read back as the same string.
///
/// Provenance is free text, and one field already contains `": "` — the
/// `based_on` of `search_in_quote_24_regular` names a path inside the
/// Fluent repository. Emitted bare, that turns the value into a nested mapping
/// key and the manifest stops parsing, which only shows up the next time an
/// icon is appended after it.
String _yamlScalar(String value) {
  final plain = value.isNotEmpty &&
      !value.contains(': ') &&
      !value.contains(' #') &&
      !value.contains('\n') &&
      value.trim() == value &&
      !value.endsWith(':') &&
      !RegExp(r'''^[-?:,\[\]{}#&*!|>'"%@`]''').hasMatch(value) &&
      !const {'null', 'true', 'false', '~', 'yes', 'no', 'on', 'off'}
          .contains(value.toLowerCase()) &&
      double.tryParse(value) == null;
  return plain ? value : "'${value.replaceAll("'", "''")}'";
}

String _nextId(List<ManifestIcon> icons) {
  final numbers = icons
      .map((icon) => RegExp(r'^icon-(\d+)$').firstMatch(icon.id))
      .whereType<RegExpMatch>()
      .map((match) => int.parse(match.group(1)!));
  final next =
      numbers.isEmpty ? 1 : numbers.reduce((a, b) => a > b ? a : b) + 1;
  return 'icon-${next.toString().padLeft(4, '0')}';
}

int? _parseCodepoint(Object? value) {
  if (value is int) return value;
  if (value is String) {
    return int.tryParse(value.replaceFirst(RegExp(r'^0x'), ''), radix: 16);
  }
  return null;
}

Never _fail(String message) {
  stderr.writeln('ERROR: $message');
  exit(1);
}

final class IconManifest {
  IconManifest({
    required this.schemaVersion,
    required this.icons,
  });

  final int schemaVersion;
  final List<ManifestIcon> icons;
}

final class ManifestIcon {
  ManifestIcon({
    required this.id,
    required this.name,
    required this.source,
    required this.codepoint,
    required this.variant,
    required this.size,
    required this.matchTextDirection,
    required this.deprecated,
    required this.upstreamStatus,
    required this.upstreamEquivalent,
    required this.origin,
    required this.basedOn,
    required this.author,
    required this.license,
    required this.upstreamCommit,
  });

  final String id;
  final String name;
  final String source;
  final int codepoint;
  final String variant;
  final int size;
  final bool matchTextDirection;
  final bool deprecated;
  final String upstreamStatus;
  final String? upstreamEquivalent;
  final String origin;
  final String? basedOn;
  final String author;
  final String license;
  final String? upstreamCommit;
}

final class IconConfig {
  const IconConfig({
    required this.packageName,
    required this.className,
    required this.fontFamily,
    required this.fontFile,
    required this.sourceDirectory,
    required this.manifestFile,
    required this.dartOutput,
    required this.galleryOutput,
    required this.testExpectationsOutput,
    required this.noticesOutput,
    required this.catalogOutput,
    required this.webCatalogOutput,
    required this.canvasWidth,
    required this.canvasHeight,
    required this.codepointStart,
    required this.normalize,
    required this.ignoreShapes,
  });

  final String packageName;
  final String className;
  final String fontFamily;
  final String fontFile;
  final String sourceDirectory;
  final String manifestFile;
  final String dartOutput;
  final String galleryOutput;
  final String testExpectationsOutput;
  final String noticesOutput;
  final String catalogOutput;
  final String webCatalogOutput;
  final int canvasWidth;
  final int canvasHeight;
  final int codepointStart;
  final bool normalize;
  final bool ignoreShapes;
}
