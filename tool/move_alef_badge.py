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
  python3 tool/move_alef_badge.py --regap [--dry-run]   # repair the notch width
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
TOLERANCE = 0.08                       # how far a rebuilt file may stray
# The regular of these four lacks a sliver of letter at the top of its old notch
# (0.446 square units); every other icon matches the outline band to 0.003.
LETTER_TOLERANCE_OF = {"alef_clock": 0.5, "alef_location": 0.5,
                       "alef_sort": 0.5, "alef_unlock": 0.5}
# Icons that did not take part in the first pass (36 icons, run before the
# canonical alef_copy source was itself moved).
PENDING = ("alef_clock", "alef_delete", "alef_location", "alef_sort",
           "alef_unlock")
# alef_delete draws its own disc: already 12.4 across, but centred on
# (17.144, 15.848) and with a regular ring 12.01 across.
OVERRIDES = {"alef_delete": dict(filled=(17.144, 15.848, 6.2),
                                 ring=(17.14, 15.85, 6.005))}

# The letter and the disc as alef_copy_24_filled drew them before it was moved
# (it is itself one of the icons that moved, and now holds them as one path).
_REF = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "assets_src", "reference", "alef_copy_24_filled_original.svg")


def _reference_layers():
    import xml.etree.ElementTree as ET
    root = ET.parse(_REF).getroot()
    return [ic.Art(ic.simplified(el.get("d"), None))
            for el in root.iter("{http://www.w3.org/2000/svg}path")]


LETTER, DISC = _reference_layers()[:2]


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
    old = OLD_FILLED
    if stem in OVERRIDES:                        # this icon's own disc
        old = OVERRIDES[stem]["filled"]
        disc_old = layers(name)[0][1]
    marks = (disc_old - f).despeckle(0.05)
    rebuilt = (letter | disc_old) - marks
    err = xor_area(rebuilt, f)
    if err > TOLERANCE:
        return "skipped (does not rebuild: %.3f)" % err
    move = mover(old, TARGET_R)
    solid = letter | circle(*TARGET, TARGET_R)
    if not dry:
        write(name, solid, [move(marks)], preserve_overlap=True)
    return "ok (%.3f)" % err


def do_regular(stem, dry):
    name = stem + "_24_regular"
    reg = glyph(name)
    letter = LETTER
    cx, cy, r = OVERRIDES.get(stem, {}).get("ring", OLD_RING)
    inner = circle(cx, cy, r + GAP / 2)
    badge = reg & inner
    notched = reg - inner
    band = letter - letter.shrink(LINE)
    restored = notched | (band & circle(cx, cy, r + GAP + 0.15))
    check = (restored - circle(cx, cy, r + GAP + 0.02))
    err = xor_area(check, notched - circle(cx, cy, r + GAP + 0.02))
    if err > LETTER_TOLERANCE_OF.get(stem, TOLERANCE):
        return "skipped (letter does not match: %.3f)" % err
    move = mover((cx, cy, r), 12.4 / 2)
    new = ((restored - circle(*TARGET, TARGET_R + GAP)) | move(badge)).despeckle(0.02)
    if not dry:
        write(name, new)
    return "ok (%.3f)" % err


def regap(stem, dry):
    """Bring an already moved regular's gap back to GAP.

    The first version of this tool cut the letter 0.2 further from the ring
    than the rest of the family (radius 6.95 instead of 6.75). The letter that
    cut removed is restored from the outline band; running it again changes
    nothing."""
    name = stem + "_24_regular"
    reg = glyph(name)
    band = LETTER - LETTER.shrink(LINE)
    near = circle(*TARGET, TARGET_R + GAP + 0.3)
    restore = (band & near) - circle(*TARGET, TARGET_R + GAP)
    new = (reg | restore).despeckle(0.02)
    gained = new.area - reg.area
    if not dry and gained > 0.001:
        write(name, new)
    return "regap +%.3f" % gained


def moved_stems():
    """alef icons whose regular ring already sits on the standard disc."""
    import check_uniformity as cu
    out = []
    for path in sorted(glob.glob(os.path.join(ic.SVG_DIR, "alef_*_24_regular.svg"))):
        for c in cu.measure_file(path)["round"]:
            if (abs(c["d"] - 12.4) < 0.1 and abs(c["cx"] - TARGET[0]) < 0.1
                    and abs(c["cy"] - TARGET[1]) < 0.1):
                out.append(os.path.basename(path)[:-len("_24_regular.svg")])
                break
    return out


def main(argv):
    dry = "--dry-run" in argv
    stems = [a for a in argv if not a.startswith("--")]
    if "--regap" in argv:
        for stem in stems or moved_stems():
            print("%-28s %s" % (stem, regap(stem, dry)))
        return
    if not stems:
        stems = list(PENDING)
    for stem in stems:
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
