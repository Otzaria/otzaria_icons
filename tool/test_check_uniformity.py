#!/usr/bin/env python3
"""Tests for tool/check_uniformity.py (run: python3 tool/test_check_uniformity.py)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_uniformity as cu

K = 0.5522847498


def circle_d(cx, cy, d):
    r = d / 2
    k = K * r
    return ("M%g %g C%g %g %g %g %g %g C%g %g %g %g %g %g "
            "C%g %g %g %g %g %g C%g %g %g %g %g %g Z" % (
                cx + r, cy,
                cx + r, cy + k, cx + k, cy + r, cx, cy + r,
                cx - k, cy + r, cx - r, cy + k, cx - r, cy,
                cx - r, cy - k, cx - k, cy - r, cx, cy - r,
                cx + k, cy - r, cx + r, cy - k, cx + r, cy))


def rect_d(x0, y0, x1, y1):
    return "M%g %g H%g V%g H%g Z" % (x0, y0, x1, y1, x0)


def svg(*ds):
    body = "".join('<path d="%s"/>' % d for d in ds)
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" '
            'viewBox="0 0 24 24">%s</svg>' % body)


def levels(text, name="x_24_regular"):
    m = cu.measure_text(text, name)
    return {(f.rule, f.level) for f in cu.evaluate(name, m)}


class DotRule(unittest.TestCase):
    def test_tiny_dot_fails(self):
        r = levels(svg(rect_d(4, 4, 20, 8), circle_d(12, 16, 1.0)))
        self.assertIn(("dot-size", "fail"), r)

    def test_standard_dot_is_clean(self):
        for d in (1.5, 2.0, 3.0):
            r = levels(svg(rect_d(4, 4, 20, 8), circle_d(12, 16, d)))
            self.assertFalse([x for x in r if x[0] == "dot-size"], d)

    def test_off_class_dot_warns(self):
        r = levels(svg(rect_d(4, 4, 20, 8), circle_d(12, 16, 2.5)))
        self.assertIn(("dot-size", "warn"), r)


class MarginRule(unittest.TestCase):
    def test_margin_levels(self):
        self.assertIn(("margin", "fail"), levels(svg(rect_d(0.3, 0.3, 23.7, 20))))
        self.assertIn(("margin", "warn"), levels(svg(rect_d(0.6, 0.6, 23.4, 20))))
        self.assertFalse([x for x in levels(svg(rect_d(2, 2, 22, 22)))
                          if x[0] == "margin"])

    def test_two_tight_sides_are_fine(self):
        self.assertFalse([x for x in levels(svg(rect_d(0.1, 4, 23.9, 20)))
                          if x[0] == "margin"])
        self.assertFalse([x for x in levels(svg(rect_d(4, 0.1, 20, 23.9)))
                          if x[0] == "margin"])

    def test_exact_half_unit_is_allowed(self):
        self.assertNotIn(("margin", "fail"),
                         levels(svg(rect_d(0.5, 0.5, 23.5, 23.5))))

    def test_search_in_floor_is_half_unit(self):
        n = "search_in_book_24_regular"
        self.assertFalse([x for x in levels(svg(rect_d(0.6, 0.6, 23.4, 20)), n)
                          if x[0] == "margin"])
        self.assertIn(("margin", "fail"),
                      levels(svg(rect_d(0.3, 0.3, 23.7, 20)), n))


class BadgeRule(unittest.TestCase):
    def disc(self, d, cx=16.9, cy=16.9):
        return svg(rect_d(2, 2, 12, 12), circle_d(cx, cy, d))

    def test_standard_disc_is_clean(self):
        self.assertFalse([x for x in levels(self.disc(12.4))
                          if x[0] == "badge-disc"])

    def test_small_disc_fails(self):
        self.assertIn(("badge-disc", "fail"), levels(self.disc(10.4)))

    def test_slightly_off_disc_warns(self):
        self.assertIn(("badge-disc", "warn"),
                      levels(self.disc(12.4, 16.9, 16.7)))


class Baseline(unittest.TestCase):
    def test_baseline_only_hides_known_failures(self):
        f = cu.Finding("margin", "fail", "m=0.3", 0.2)
        known = {"x_24_regular": {"margin": 0.2}}
        self.assertEqual(cu.new_failures({"x_24_regular": [f]}, known), [])
        self.assertEqual(len(cu.new_failures({"y_24_regular": [f]}, known)), 1)
        warn = cu.Finding("margin", "warn", "m=0.6", 0.1)
        self.assertEqual(cu.new_failures({"y_24_regular": [warn]}, known), [])

    def test_known_failure_may_not_get_worse(self):
        known = {"x_24_regular": {"badge-disc": 2.0}}
        worse = cu.Finding("badge-disc", "fail", "d=7.0", 5.4)
        same = cu.Finding("badge-disc", "fail", "d=10.4", 2.0)
        self.assertEqual(len(cu.new_failures({"x_24_regular": [worse]}, known)), 1)
        self.assertEqual(cu.new_failures({"x_24_regular": [same]}, known), [])


class ClippedInk(unittest.TestCase):
    def test_ink_outside_the_canvas_fails_on_one_side(self):
        self.assertIn(("margin", "fail"), levels(svg(rect_d(-0.5, 4, 20, 20))))
        self.assertIn(("margin", "fail"), levels(svg(rect_d(4, 4, 20, 24.6))))

    def test_touching_the_edge_on_one_side_is_allowed(self):
        self.assertFalse([x for x in levels(svg(rect_d(0, 4, 20, 20)))
                          if x[0] == "margin"])


class FilledBadge(unittest.TestCase):
    """A filled icon's disc is merged with the art, so it is judged by how far
    the ink reaches to the right and the bottom (the disc ends at 23.1)."""
    DISC = dict(round=[dict(d=12.4, cx=16.9, cy=16.9)])

    def run_filled(self, right, bottom, twin=None):
        m = dict(margin=[3, 3, right, bottom], round=[])
        twin = self.DISC if twin is None else twin
        return {(f.rule, f.level)
                for f in cu.evaluate("x_24_filled", m, twin)}

    def test_standard_extent_is_clean(self):
        self.assertFalse(self.run_filled(0.9, 0.9))

    def test_old_alef_extent_fails(self):
        self.assertIn(("badge-disc", "fail"), self.run_filled(1.3, 2.17))

    def test_no_badge_in_the_regular_means_no_check(self):
        self.assertFalse(self.run_filled(1.3, 2.17, twin=dict(round=[])))


class SnapDots(unittest.TestCase):
    def test_target_sizes(self):
        import snap_dots as sd
        self.assertEqual([sd.target(d) for d in (1.0, 1.75, 2.45, 2.5, 3.2, 3.9)],
                         [1.5, 1.5, 2.0, 2.0, 3.0, 3.0])

    def test_snapped_dot_has_exact_size_and_centre(self):
        import snap_dots as sd
        for ccw in (False, True):
            m = cu.measure_text(svg(rect_d(4, 4, 20, 8),
                                    sd.circle_d(12, 16, 2.0, ccw)))
            dot = [c for c in m["round"] if c["d"] < 4]
            self.assertEqual(len(dot), 1, ccw)
            self.assertAlmostEqual(dot[0]["d"], 2.0, delta=0.02)
            self.assertAlmostEqual(dot[0]["cx"], 12, delta=0.02)
            self.assertAlmostEqual(dot[0]["cy"], 16, delta=0.02)


class RealSources(unittest.TestCase):
    """Families that were brought to the standard disc stay there."""
    FAMILIES = tuple("%s_24_%s" % (stem, v)
                     for stem in ("clock_add", "plugin_error", "notebook_add",
                                  "notebook_sync", "book_add")
                     for v in ("regular", "filled"))

    def test_badge_disc_is_standard(self):
        for name in self.FAMILIES:
            m = cu.measure_file(os.path.join(cu.SVG_DIR, name + ".svg"))
            bad = [f for f in cu.evaluate(name, m) if f.rule == "badge-disc"]
            self.assertEqual(bad, [], name)

    def test_alef_badges_are_standard(self):
        """Every alef badge sits on the standard disc (none is exempt)."""
        import glob
        files = sorted(glob.glob(os.path.join(cu.SVG_DIR, "alef_*_24_regular.svg")))
        self.assertGreater(len(files), 40)
        for path in files:
            name = os.path.basename(path)[:-4]
            bad = [f for f in cu.evaluate(name, cu.measure_file(path))
                   if f.rule == "badge-disc"]
            self.assertEqual(bad, [], name)

    def test_no_dot_is_too_small(self):
        """No round dot anywhere in the set is below the failure size."""
        import glob
        bad = []
        for path in sorted(glob.glob(os.path.join(cu.SVG_DIR, "*.svg"))):
            name = os.path.basename(path)[:-4]
            bad += ["%s %s" % (name, f.detail)
                    for f in cu.evaluate(name, cu.measure_file(path))
                    if f.rule == "dot-size" and f.level == "fail"]
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
