#!/usr/bin/env python3
"""Review fixes to the marks inside the alef badges, and the unified lock.

Done from a design review of the badged icons (filled = the mark is knocked out
of the disc, regular = the mark is ink inside the ring):

  alef_information   the library's own "i" (the alef one had a slab foot)
  alef_gematria      the hash a touch smaller
  alef_clock         the hands meet in the middle of the disc, not by their box
  alef_delete        a thinner cross with slightly rounded ends
  *_unlock           the lock of the same family with its shackle opened
                     (alef, library, book, note, document; filled and regular)

Every step sets an absolute result (a size, a position, a copy), so running the
tool twice changes nothing.

  python3 tool/rework_marks.py [--dry-run]
Run tool/format_svg.py on the changed files afterwards.
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import icon_compose as ic
from icon_compose import Art, circle, glyph, layers, rect, write

C = (16.9, 16.9)                 # the standard badge disc's centre
MARK_R = 4.93                    # inside the regular ring (inner edge 5.2, wobbling to ~4.98)
GEMATRIA_WIDTH = 8.45            # was 9.17
LOCK_FAMILIES = ("alef", "library", "book", "note", "document")
RING_FAMILIES = ("alef", "library", "note")   # the mark sits in a ring; the others on a cover


def union(arts):
    out = Art.empty()
    for a in arts:
        out = out | a
    return out


def body_of(name):
    """Everything of a filled icon that is solid (the cuts are separate)."""
    solids, cuts = layers(name)
    return union(solids), union(cuts)


def regular_mark(name, centre=C, box=None):
    """The ink of a regular icon's mark: inside `box` (a mark on a cover), or
    inside the ring around `centre`. The ring's inner edge wobbles inwards at the
    sides, so the slivers it leaves inside the clip are dropped."""
    g = glyph(name)
    if box is not None:
        return g & rect(*box)
    return (g & circle(*centre, MARK_R)).despeckle(0.8)


def put_filled(name, body, cut, dry):
    if not dry:
        write(name, body, [cut], preserve_overlap=True)


def put_regular(name, new, dry):
    if not dry:
        write(name, new)


def swap_regular(name, mark_old, mark_new, dry):
    put_regular(name, (glyph(name) - mark_old) | mark_new, dry)


# --- information: the library's "i" -----------------------------------------

def information(dry):
    body, _ = body_of("alef_information_24_filled")
    lib_cut = body_of("library_info_24_filled")[1]
    put_filled("alef_information_24_filled", body, lib_cut, dry)
    mark_old = regular_mark("alef_information_24_regular")
    mark_new = regular_mark("library_info_24_regular")
    swap_regular("alef_information_24_regular", mark_old, mark_new, dry)
    return "library's i"


# --- gematria: the hash a little smaller ------------------------------------

def scaled_to_width(art, width):
    x0, _, x1, _ = art.bounds
    return art.scale(width / (x1 - x0), about=C)


def gematria(dry):
    body, cut = body_of("alef_gematria_24_filled")
    put_filled("alef_gematria_24_filled", body, scaled_to_width(cut, GEMATRIA_WIDTH), dry)
    old = regular_mark("alef_gematria_24_regular")
    swap_regular("alef_gematria_24_regular", old, scaled_to_width(old, GEMATRIA_WIDTH), dry)
    return "hash %.2f wide" % GEMATRIA_WIDTH


# --- clock: the hands meet in the middle ------------------------------------

def hands_pivot(art):
    """The L-shaped hands' corner (the middle of the two strokes), and the stroke."""
    x0, y0, x1, y1 = art.bounds
    w, h = x1 - x0, y1 - y0
    # area = t * (w + h - t) for an L of stroke t
    t = ((w + h) - math.sqrt((w + h) ** 2 - 4 * art.area)) / 2
    return (x0 + t / 2, y1 - t / 2), t


def centred_hands(art):
    (px, py), _ = hands_pivot(art)
    return art.translate(C[0] - px, C[1] - py)


def clock(dry):
    body, cut = body_of("alef_clock_24_filled")
    put_filled("alef_clock_24_filled", body, centred_hands(cut), dry)
    old = regular_mark("alef_clock_24_regular")
    swap_regular("alef_clock_24_regular", old, centred_hands(old), dry)
    return "pivot at the disc's centre"


# --- delete: a thinner cross with slightly rounded ends ---------------------

CROSS_EXTENT = 6.6      # the cross is this wide and tall (was 7.4)
CROSS_STROKE = 1.55     # (was about 2.1)
CROSS_ROUND = 0.35


def cross():
    h = CROSS_EXTENT / 2 - CROSS_STROKE / 2 * math.sqrt(0.5)
    arms = []
    for a, b in (((C[0] - h, C[1] - h), (C[0] + h, C[1] + h)),
                 ((C[0] - h, C[1] + h), (C[0] + h, C[1] - h))):
        arms.append(ic.stroke_line([a, b], CROSS_STROKE, cap="butt"))
    x = union(arms)
    return x.shrink(CROSS_ROUND).grow(CROSS_ROUND)


def delete(dry):
    body, _ = body_of("alef_delete_24_filled")
    put_filled("alef_delete_24_filled", body, cross(), dry)
    old = regular_mark("alef_delete_24_regular")
    swap_regular("alef_delete_24_regular", old, cross(), dry)
    return "cross %.1f, stroke %.2f" % (CROSS_EXTENT, CROSS_STROKE)


# --- unlock: the family's lock with its shackle opened ----------------------

def profile_top(mark):
    """y where the body of a lock starts (the first row as wide as the mark)."""
    x0, y0, x1, y1 = mark.bounds
    low = mark & rect(x0 - 1, y1 - 1.2, x1 + 1, y1 - 1.15)
    width = low.bounds[2] - low.bounds[0]          # the body's own width
    y = y0
    while y < y1:
        strip = mark & rect(x0 - 1, y, x1 + 1, y + 0.05)
        if not strip.is_empty:
            sx0, _, sx1, _ = strip.bounds
            if sx1 - sx0 >= 0.95 * width:
                return y
        y += 0.05
    raise ValueError("no body found in a lock mark")


def shackle_stroke(mark, y_body):
    x0, y0, x1, y1 = mark.bounds
    y = y_body - 0.8
    row = mark & rect(x0 - 1, y, x1 + 1, y + 0.05)
    return row.area / 0.05 / 2          # two legs


OPEN_LIFT = 0.7         # how far the shackle rises off the body
OPEN_SQUASH = 0.9       # and how much lower it is drawn, to stay inside the badge
OPEN_SHIFT = 1.2        # how far it slides to the right
OPEN_HOOK = 0.8         # how much of its right leg is cut off, leaving a hook
KEYHOLE = 1.5           # the dot in the body, closed and open alike


def body_top(mark):
    """y where the body of a lock really starts, rounded top corners included.

    profile_top is where the top corners have finished rounding (the row is as
    wide as the body); the bottom corners round the same way, so the corner is as
    tall as the bottom's, and the body starts that much higher."""
    x0, y0, x1, y1 = mark.bounds
    top = profile_top(mark)
    low = mark & rect(x0 - 1, y1 - 1.2, x1 + 1, y1 - 1.15)
    width = low.bounds[2] - low.bounds[0]
    y = y1 - 0.05
    while y > top:
        strip = mark & rect(x0 - 1, y, x1 + 1, y + 0.05)
        if strip.is_empty or strip.bounds[2] - strip.bounds[0] >= 0.95 * width:
            break
        y -= 0.05
    return top - (y1 - y)


def keyhole(mark):
    """The dot in the middle of a lock's body (it is a hole in the mark)."""
    x0, y0, x1, y1 = mark.bounds
    return circle((x0 + x1) / 2, (body_top(mark) + y1) / 2, KEYHOLE / 2)


def closed(mark):
    return mark - keyhole(mark)


def opened(mark):
    """`mark` (a closed lock) as an open one, drawn the way Fluent draws it: the
    same body and the same dot, the shackle lifted and slid to the right with only
    its left leg in the body and a short hook for the right one."""
    x0, y0, x1, y1 = mark.bounds
    yt = body_top(mark)
    t = shackle_stroke(mark, profile_top(mark))
    xm = (x0 + x1) / 2
    row = mark & rect(x0 - 1, yt - 0.4, xm, yt - 0.35)
    xl = (row.bounds[0] + row.bounds[2]) / 2           # the left leg's middle
    body = mark & rect(x0 - 1, yt, x1 + 1, y1 + 1)
    shackle = (mark & rect(x0 - 1, y0 - 1, x1 + 1, yt)).scale(1, OPEN_SQUASH, about=(xm, yt))
    shackle = shackle.translate(OPEN_SHIFT, -OPEN_LIFT)
    top = yt - OPEN_LIFT
    shackle = shackle - rect(xm + OPEN_SHIFT, top - OPEN_HOOK, x1 + 3, yt + 1)
    # the hook ends in a round cap: open the shape by nearly half its stroke
    shackle = shackle.shrink(t / 2 - 0.08).grow(t / 2 - 0.08)
    foot = rect(xl + OPEN_SHIFT - t / 2, top - 0.3, xl + OPEN_SHIFT + t / 2, yt + 0.3)
    return (body | shackle | foot) - keyhole(mark)


def unlock_family(fam, dry):
    lock, unl = "%s_lock" % fam, "%s_unlock" % fam
    body, cut = body_of(lock + "_24_filled")
    put_filled(unl + "_24_filled", body, opened(cut), dry)
    put_filled(lock + "_24_filled", body, closed(cut), dry)
    x0, y0, x1, y1 = cut.bounds
    if fam in RING_FAMILIES:
        mark = regular_mark(lock + "_24_regular", ((x0 + x1) / 2, (y0 + y1) / 2))
    else:
        mark = regular_mark(lock + "_24_regular",
                            box=(x0 - 0.35, y0 - 0.35, x1 + 0.35, y1 + 0.35))
    rest = glyph(lock + "_24_regular") - mark
    put_regular(unl + "_24_regular", rest | opened(mark), dry)
    put_regular(lock + "_24_regular", rest | closed(mark), dry)


def unlock(dry):
    for fam in LOCK_FAMILIES:
        unlock_family(fam, dry)
    return "5 families: lock with a keyhole, unlock open"


STEPS = (("information", information), ("gematria", gematria), ("clock", clock),
         ("delete", delete), ("unlock", unlock))


def main(argv):
    dry = "--dry-run" in argv
    for name, fn in STEPS:
        print("%-12s %s%s" % (name, fn(dry), " (dry run)" if dry else ""))


if __name__ == "__main__":
    main(sys.argv[1:])
