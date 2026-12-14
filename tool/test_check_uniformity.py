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

    def ink_at(self, text, x, y, r=0.25):
        import icon_compose as ic
        from region_diff import resolve_region
        reg = ic.Art(resolve_region(text, "x"))
        t = ic.circle(x, y, r)
        return (reg & t).area > 0.8 * t.area

    def white_knockout(self, dot_ccw):
        """A body with a white knockout that has an inked dot inside it."""
        import snap_dots as sd
        return ('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" '
                'viewBox="0 0 24 24" data-preserve-overlap="true">'
                '<path d="%s"/><path fill="white" d="%s %s"/></svg>' % (
                    rect_d(2, 2, 22, 22), rect_d(6, 6, 18, 18),
                    sd.circle_d(12, 12, 2.2, dot_ccw)))

    def test_dot_in_a_knockout_stays_ink(self):
        import snap_dots as sd
        text = self.white_knockout(True)      # a hole in the knockout: ink
        self.assertTrue(self.ink_at(text, 12, 12))
        new, n = sd.snap_text(text, "x_24_filled")
        self.assertEqual(n, 1)
        self.assertTrue(self.ink_at(new, 12, 12))
        self.assertFalse(self.ink_at(new, 7, 7))   # the knockout is still cut

    def test_a_dot_that_is_not_ink_is_left_alone(self):
        import snap_dots as sd
        text = self.white_knockout(False)     # same winding: merged, no dot
        self.assertFalse(self.ink_at(text, 12, 12))
        self.assertEqual(sd.snap_text(text, "x_24_filled")[1], 0)

    def test_a_counter_that_is_not_a_circle_keeps_its_shape(self):
        """The counter of a D is round-ish (not a circle): it must not be snapped."""
        import snap_dots as sd
        import math
        pts = []                          # a squircle (circularity 0.94), counter-clockwise
        for i in range(96):
            th = 2 * math.pi * i / 96
            c, sn = math.cos(th), math.sin(th)
            pts.append((12 + math.copysign(abs(c) ** 0.5, c) * 1.25,
                        12 - math.copysign(abs(sn) ** 0.5, sn) * 1.25))
        d_counter = "M" + " L".join("%.3f %.3f" % p for p in pts) + " Z"
        text = ('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" '
                'viewBox="0 0 24 24" data-preserve-overlap="true">'
                '<path d="%s"/><path fill="white" d="%s %s"/></svg>' % (
                    rect_d(2, 2, 22, 22), rect_d(6, 6, 18, 18), d_counter))
        self.assertEqual(sd.snap_text(text, "x_24_filled")[1], 0)

    def test_a_ring_that_is_part_of_a_letter_is_not_a_dot(self):
        """The bowl of a D is a small round ink piece with a hole in it."""
        import snap_dots as sd
        text = svg(circle_d(12, 12, 3.8) + " " + sd.circle_d(12, 12, 1.6, True))
        new, n = sd.snap_text(text, "x_24_regular")
        self.assertEqual(n, 0)
        self.assertEqual(new, text)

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

    def test_a_dot_inside_a_knockout_is_still_ink(self):
        """A dot is a hole in its knockout's path. Wound the wrong way it merges
        with the knockout and the dot is gone (it was, in 42 icons, for a while)."""
        import glob
        import re
        import icon_compose as ic
        import snap_dots as sd
        from region_diff import resolve_region
        lost = []
        for path in sorted(glob.glob(os.path.join(cu.SVG_DIR, "*_24_filled.svg"))):
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            if 'fill="white"' not in text:
                continue
            region = None
            for mo in re.finditer(r'<path\b[^>]*fill="white"[^>]*\sd="([^"]*)"', text):
                subs = [x for x in re.split(r"(?=M)", mo.group(1)) if x.strip()]
                for i, sub in enumerate(subs):
                    r = sd.one(sub)
                    if not r:
                        continue
                    others = " ".join(subs[:i] + subs[i + 1:])
                    if not others:
                        continue
                    cx, cy = r[0], r[1]
                    probe = ic.circle(cx, cy, 0.05)
                    if (ic.Art.from_d(others) & probe).area < 0.9 * probe.area:
                        continue                    # not nested: an ordinary cut
                    if region is None:
                        region = ic.Art(resolve_region(text, "x"))
                    if (region & probe).area < 0.9 * probe.area:
                        lost.append(os.path.basename(path))
        self.assertEqual(lost, [])

    def test_unlock_is_the_lock_with_its_shackle_lifted(self):
        """Same body (moved down by half the lift to stay centred), shackle apart."""
        import icon_compose as ic
        import rework_marks as rm
        for fam in ("alef", "library", "book", "note", "document"):
            lock = rm.body_of("%s_lock_24_filled" % fam)[1]
            unlock = rm.body_of("%s_unlock_24_filled" % fam)[1]
            yb = rm.profile_top(lock)
            shift = rm.OPEN_LIFT / 2
            below = ic.rect(-1, yb + 0.3 + shift, 25, 25)
            lower_lock = (lock & ic.rect(-1, yb + 0.3, 25, 25)).translate(0, shift) & below
            lower_unlock = unlock & below
            diff = ((lower_lock - lower_unlock) | (lower_unlock - lower_lock)).area
            self.assertLess(diff, 0.3, fam)                       # the body is the lock's
            self.assertLess(unlock.bounds[1], lock.bounds[1] + shift - 0.2, fam)  # shackle up
            # and the regular pair differs by the same kind of change
            r_lock = ic.glyph("%s_lock_24_regular" % fam)
            r_unlock = ic.glyph("%s_unlock_24_regular" % fam)
            self.assertGreater(((r_lock - r_unlock) | (r_unlock - r_lock)).area, 0.3, fam)


if __name__ == "__main__":
    unittest.main()
