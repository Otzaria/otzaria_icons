#!/usr/bin/env python3
"""Snap every standalone round dot in the sources to the set's dot sizes.

Decided in the uniformity review (option B): a dot is 1.5, 2.0 or 3.0 across.
  up to 1.75 -> 1.5,  up to 2.5 -> 2.0,  anything bigger (below 4) -> 3.0
The dot keeps its centre; only its diameter changes. Only a dot that is its own
closed subpath and is ink in the resolved icon is touched (that includes an
inked dot inside a white knockout, such as a tag's eyelet or a calendar's days):
knocked-out holes and dots merged into a larger outline are left alone.

  python3 tool/snap_dots.py            # rewrite sources
  python3 tool/snap_dots.py --dry-run  # only list what would change
Run tool/format_svg.py on the changed files afterwards.
"""
import glob
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_uniformity as cu

K = 0.5522847498
TRUE_CIRCLE = 0.95   # circularity (4 pi A / P^2) of a dot that may be snapped
# Icons whose dot would touch the neighbouring ring once it is the standard size;
# they need a redraw of the badge, not a snap.
SKIP = {"alef_information_24_regular", "matza_24_regular", "matza_24_filled"}
PATH_RE = re.compile(r'(<path\b[^>]*?\sd=")([^"]*)(")')


def target(d):
    return 1.5 if d <= 1.75 else 2.0 if d <= 2.5 else 3.0


def winding_is_ccw(sub):
    """True when the subpath runs counter-clockwise on screen (y grows down).

    A dot inside a white knockout is a hole in the knockout's path, so it must
    keep the winding it had: the other way round it is merged into the
    knockout and the dot disappears."""
    from fontTools.pens.areaPen import AreaPen
    from fontTools.svgLib.path import parse_path
    pen = AreaPen()
    parse_path(sub, pen)
    return pen.value < 0


def circle_d(cx, cy, d, ccw):
    r = d / 2
    k = K * r
    pts = [(cx + r, cy), (cx, cy + r), (cx - r, cy), (cx, cy - r)]
    segs = []
    # y grows downward: this order is clockwise on screen
    cw = [((cx + r, cy + k), (cx + k, cy + r), (cx, cy + r)),
          ((cx - k, cy + r), (cx - r, cy + k), (cx - r, cy)),
          ((cx - r, cy - k), (cx - k, cy - r), (cx, cy - r)),
          ((cx + k, cy - r), (cx + r, cy - k), (cx + r, cy))]
    if not ccw:
        return "M%.4f %.4f " % pts[0] + " ".join(
            "C%.4f %.4f %.4f %.4f %.4f %.4f" % (a + b + c) for a, b, c in cw) + " Z"
    ccw_segs = [((cx + r, cy - k), (cx + k, cy - r), (cx, cy - r)),
                ((cx - k, cy - r), (cx - r, cy - k), (cx - r, cy)),
                ((cx - r, cy + k), (cx - k, cy + r), (cx, cy + r)),
                ((cx + k, cy + r), (cx + r, cy + k), (cx + r, cy))]
    return "M%.4f %.4f " % pts[0] + " ".join(
        "C%.4f %.4f %.4f %.4f %.4f %.4f" % (a + b + c) for a, b, c in ccw_segs) + " Z"


def one(sub):
    """(cx, cy, d, area) when `sub` alone is a single round contour, else None."""
    text = ('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" '
            'viewBox="0 0 24 24"><path d="%s"/></svg>' % sub)
    try:
        cs = cu._contours(cu.resolve_region(text, "x"))
    except Exception:
        return None
    if len(cs) != 1:
        return None
    c = cs[0]
    w, h = c["x1"] - c["x0"], c["y1"] - c["y0"]
    circ = 4 * math.pi * abs(c["area"]) / (c["per"] ** 2) if c["per"] else 0
    # A real circle only: the counter of a D, a flame or an oval is round-ish
    # (0.88-0.94) but must keep its own shape.
    if (circ < TRUE_CIRCLE or abs(w - h) > 0.1 * max(w, h)
            or (w + h) / 2 >= cu.DOT_MAX):
        return None
    return (c["x0"] + c["x1"]) / 2, (c["y0"] + c["y1"]) / 2, (w + h) / 2, c["area"]


def snap_text(text, name):
    """(new text, number of dots snapped, number of dots found)."""
    if name in SKIP:
        return text, 0
    m = cu.measure_text(text, name)
    ink = [c for c in m["round"] if c["d"] < cu.DOT_MAX]
    if not ink:
        return text, 0
    changed = [0]

    def fix_path(mo):
        head, d, tail = mo.groups()
        subs = re.split(r"(?=M)", d)
        out = []
        for s in subs:
            if not s.strip():
                out.append(s)
                continue
            r = one(s)
            if r:
                cx, cy, dd, area = r
                if any(abs(c["cx"] - cx) < 0.05 and abs(c["cy"] - cy) < 0.05
                       and abs(c["d"] - dd) < 0.1 for c in ink):
                    nd = target(dd)
                    if abs(nd - dd) > 0.02:
                        indent = re.match(r"\s*", s).group(0)
                        out.append(indent + circle_d(
                            cx, cy, nd, ccw=winding_is_ccw(s)) + " ")
                        changed[0] += 1
                        continue
            out.append(s)
        return head + "".join(out) + tail

    return PATH_RE.sub(fix_path, text), changed[0]


def process(path, dry):
    name = os.path.splitext(os.path.basename(path))[0]
    text = open(path, encoding="utf-8").read()
    new, n = snap_text(text, name)
    if n and not dry:
        open(path, "w", encoding="utf-8", newline="").write(new)
    return n, len(cu.measure_text(text, name)["round"]) if n else 0


def main(argv):
    dry = "--dry-run" in argv
    files = [a for a in argv if not a.startswith("--")] or sorted(
        glob.glob(os.path.join(cu.SVG_DIR, "*.svg")))
    total = icons = skipped = 0
    for f in files:
        n, dots = process(f, dry)
        if n:
            icons += 1
            total += n
        skipped += max(0, dots - n) if dots else 0
        if n:
            print("%-40s snapped %d" % (os.path.basename(f), n))
    print("snapped %d dots in %d icons (%d dots left untouched)" % (total, icons, skipped))


if __name__ == "__main__":
    main(sys.argv[1:])
