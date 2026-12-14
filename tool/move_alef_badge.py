#!/usr/bin/env python3
"""Move the alef family's badge onto the set's one badge disc.

Decided in the uniformity review (decision 1B): every badge disc is 12.4 across
and centred on (16.9, 16.9), the `library_*` disc. The alef badges sat 1.2 higher
and 0.34 to the left.

Why this is a splice and not a rebuild: re-running the recipes does not
reproduce the committed `_regular` files (the outline differs by a third of the
letter's area on this toolchain), so a rebuild would silently restyle every
letter. Instead the committed icon is kept, the old badge is lifted out of it,
the letter it had cut away is restored from the solid letter's own outline band
(0.56 wide, which matches the committed outline to 0.02), and the badge is put
back on the standard disc.

  filled   (solid letter + disc) - mark   ->   same, disc and mark moved
  regular  letter outline, notched for a ring + mark  ->  notch and ring moved

  python3 tool/move_alef_badge.py [--dry-run] [stem ...]
Run tool/format_svg.py on the changed files afterwards.
"""
import glob
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import icon_compose as ic
from icon_compose import circle, glyph, part, layers, write

TARGET = (16.9, 16.9)
TARGET_R = 6.2
OLD_FILLED = (16.565, 15.715, 6.135)   # the disc inside alef_copy_24_filled
OLD_RING = (16.56, 15.71, 6.125)       # the regular ring's outer circle
GAP = 0.55                             # the letter is cut back this far
LINE = 0.56                            # the outlined letter's width
SKIP = {"alef_delete"}                 # hand-drawn disc, not the canonical one
TOLERANCE = 0.08                       # how far a rebuilt file may stray

# Read once, before anything is written: alef_copy_24_filled is itself one of the
# icons that moves, and every other alef reads its letter and disc from it.
LETTER = part("alef_copy_24_filled", 0)
DISC = part("alef_copy_24_filled", 1)


def mover(old, new_r):
    cx, cy, r = old
    s = new_r / r

    def move(art):
        return art.scale(s, about=(cx, cy)).translate(TARGET[0] - cx, TARGET[1] - cy)
    return move


def xor_area(a, b):
    return ((a - b) | (b - a)).area


def do_filled(stem, dry):
    name = stem + "_24_filled"
    f = glyph(name)
    letter, disc_old = LETTER, DISC             # the canonical disc, as drawn
    marks = (disc_old - f).despeckle(0.05)
    rebuilt = (letter | disc_old) - marks
    err = xor_area(rebuilt, f)
    if err > TOLERANCE:
        return "skipped (does not rebuild: %.3f)" % err
    move = mover(OLD_FILLED, TARGET_R)
    solid = letter | circle(*TARGET, TARGET_R)
    if not dry:
        write(name, solid, [move(marks)], preserve_overlap=True)
    return "ok (%.3f)" % err


def do_regular(stem, dry):
    name = stem + "_24_regular"
    reg = glyph(name)
    letter = LETTER
    cx, cy, r = OLD_RING
    inner = circle(cx, cy, r + GAP / 2)
    badge = reg & inner
    notched = reg - inner
    band = letter - letter.shrink(LINE)
    restored = notched | (band & circle(cx, cy, r + GAP + 0.15))
    check = (restored - circle(cx, cy, r + GAP + 0.02))
    err = xor_area(check, notched - circle(cx, cy, r + GAP + 0.02))
    if err > TOLERANCE:
        return "skipped (letter does not match: %.3f)" % err
    move = mover(OLD_RING, 12.4 / 2)
    new = ((restored - circle(*TARGET, TARGET_R + GAP + 0.2)) | move(badge)).despeckle(0.02)
    if not dry:
        write(name, new)
    return "ok (%.3f)" % err


def main(argv):
    dry = "--dry-run" in argv
    stems = [a for a in argv if not a.startswith("--")]
    if not stems:
        stems = sorted(
            os.path.basename(p)[:-len("_24_regular.svg")]
            for p in glob.glob(os.path.join(ic.SVG_DIR, "alef_*_24_regular.svg"))
            if not os.path.basename(p).startswith(
                ("alef_1", "alef_2", "alef_3", "alef_4", "alef_5", "alef_alef_24",
                 "alef_behind", "alef_latin", "alef_near", "alef_niqqud",
                 "alef_punct", "alef_rashi", "alef_stam", "alef_writing",
                 "alef_mix", "alef_24")))
    for stem in stems:
        if stem in SKIP:
            print("%-28s skipped (hand-drawn disc)" % stem)
            continue
        if not os.path.exists(os.path.join(ic.SVG_DIR, stem + "_24_filled.svg")):
            continue
        # Both variants or neither: a pair with the badge in two places is worse
        # than a pair that has not been moved yet.
        f, r = do_filled(stem, True), do_regular(stem, True)
        if f.startswith("ok") and r.startswith("ok") and not dry:
            do_filled(stem, False)
            do_regular(stem, False)
            note = "moved"
        else:
            note = "moved (dry run)" if f.startswith("ok") and r.startswith("ok") else "LEFT"
        print("%-28s filled: %-26s regular: %-34s %s" % (stem, f, r, note))


if __name__ == "__main__":
    main(sys.argv[1:])
