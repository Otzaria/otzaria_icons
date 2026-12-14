#!/usr/bin/env python3
"""Shrink an icon pair just enough that it keeps half a unit of air.

Decided in the uniformity review (margin rule: under 0.5 fails). The icon is
scaled about the canvas centre by the smallest factor that clears every edge;
a regular/filled pair share one factor so the two stay the same size.

  python3 tool/fit_margin.py book_fanned person ...    # stems, no _24_ suffix
Run tool/format_svg.py on the changed files afterwards.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_uniformity as cu
import icon_compose as ic

FLOOR = 0.5
PATH_RE = re.compile(r'(<path\b[^>]*?\sd=")([^"]*)(")')


def factor(stem):
    s = 1.0
    for v in ("regular", "filled"):
        f = os.path.join(cu.SVG_DIR, "%s_24_%s.svg" % (stem, v))
        if os.path.exists(f):
            for m in cu.measure_file(f)["margin"]:
                s = min(s, (12 - FLOOR) / (12 - m))
    return s


def fit(stem):
    s = factor(stem)
    if s >= 0.9995:
        return 1.0
    for v in ("regular", "filled"):
        f = os.path.join(cu.SVG_DIR, "%s_24_%s.svg" % (stem, v))
        if not os.path.exists(f):
            continue
        text = open(f, encoding="utf-8").read()

        def move(mo):
            art = ic.Art.from_d(mo.group(2)).scale(s, about=(12, 12))
            return mo.group(1) + art.d(4) + mo.group(3)
        open(f, "w", encoding="utf-8", newline="").write(PATH_RE.sub(move, text))
    return s


if __name__ == "__main__":
    for stem in sys.argv[1:]:
        print("%-28s scale %.4f" % (stem, fit(stem)))
