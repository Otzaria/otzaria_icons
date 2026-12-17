#!/usr/bin/env python3
"""Build book_classic_* and window_overlap_* from the supplied drawings.

The supplied originals were merged into assets_src/svg: the book is the current
book_classic_24_* (already on the 24 grid), the letter is alef_copy_original_24_filled.
They are used as drawn:

  book_classic     the supplied book (cover frame, spine bands, bookmark) scaled
                   from its 1254-unit canvas to the 24 grid and nothing else:
                   its lines stay as thin as the artist drew them
  window_overlap   two overlapping windows. The supplied drawing used strokes and
                   a white fill; here the strokes are the set's 1.5, and the window
                   in front is set off from the one behind by a 0.8 gap instead of
                   touching it, as the badges are.
                   regular: the back window outlined, the front one solid;
                   filled: the back one solid, the front one outlined.

  python3 tool/add_dropped_in_icons.py
Run tool/format_svg.py on the new files afterwards.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import icon_compose as ic
from icon_compose import Art, round_rect, write

REF = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "assets_src", "svg")
BOOK_SCALE = 1.0   # the book is stored on the 24 grid already
STROKE = 1.5
GAP = 0.8
RADIUS = 2.5
BACK = (8, 3, 21, 14)
FRONT = (3, 8, 16, 21)


def book(variant):
    with open(os.path.join(REF, "book_classic_24_%s.svg" % variant),
              encoding="utf-8") as fh:
        d = re.search(r' d="([^"]*)"', fh.read()).group(1)
    return Art.from_d(d, "evenodd").scale(BOOK_SCALE, about=(0, 0))


def window(box):
    return round_rect(*box, RADIUS)


def outline(shape):
    return shape.grow(STROKE / 2) - shape.shrink(STROKE / 2)


def switch(variant):
    back, front = window(BACK), window(FRONT)
    if variant == "regular":
        return (outline(back) - front.grow(GAP)) | front.grow(STROKE / 2)
    return (back.grow(STROKE / 2) - front.grow(STROKE / 2 + GAP)) | outline(front)


def main():
    for variant in ("regular", "filled"):
        write("book_classic_24_%s" % variant, book(variant))
        write("window_overlap_24_%s" % variant, switch(variant))
        print("book_classic / window_overlap (%s)" % variant)


if __name__ == "__main__":
    main()
