#!/usr/bin/env python3
"""Build otzaria_book_* and otzaria_switch_desktop_* from the supplied drawings.

The originals are kept in assets_src/reference/ (the book is a 1254-unit drawing
with 0.4-unit lines, the switch icon uses strokes and a white fill). Adapted to
the set:

  otzaria_book         scaled to the 24 grid; the regular's lines are thickened
                       by 0.3 on each side (0.4 -> 1.0, like otzaria_icon_2_page)
                       and the filled's white lines opened by 0.2 on each side, so
                       both survive at 16-24 px
  otzaria_switch_desktop
                       two overlapping windows. Strokes are 1.5 (the set's), and
                       the window in front is set off from the one behind by a
                       0.8 gap instead of touching it, as the badges are.
                       regular: the back window outlined, the front one solid;
                       filled: the back one solid, the front one outlined.

  python3 tool/add_otzaria_icons.py
Run tool/format_svg.py on the new files afterwards.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import icon_compose as ic
from icon_compose import Art, round_rect, write

REF = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "assets_src", "reference")
BOOK_SCALE = 24 / 1254
BOOK_REGULAR_GROW = 0.3
BOOK_FILLED_SHRINK = 0.2
STROKE = 1.5
GAP = 0.8
RADIUS = 2.5
BACK = (8, 3, 21, 14)
FRONT = (3, 8, 16, 21)


def book(variant):
    with open(os.path.join(REF, "otzaria_book_%s_original.svg" % variant),
              encoding="utf-8") as fh:
        d = re.search(r' d="([^"]*)"', fh.read()).group(1)
    art = Art.from_d(d, "evenodd").scale(BOOK_SCALE, about=(0, 0))
    return art.grow(BOOK_REGULAR_GROW) if variant == "regular" else art.shrink(BOOK_FILLED_SHRINK)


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
        write("otzaria_book_24_%s" % variant, book(variant))
        write("otzaria_switch_desktop_24_%s" % variant, switch(variant))
        print("otzaria_book / otzaria_switch_desktop (%s)" % variant)


if __name__ == "__main__":
    main()
