#!/usr/bin/env python3
"""Build the composed icon sources from the artwork already in the set.

Each recipe below states one icon as an operation on committed sources, so the
shared parts of a family stay identical rather than merely similar, and a later
change to a shared part (the alef was redrawn twice already) propagates by
re-running this instead of by hand-patching every file that carries it.

  python3 tool/compose_sources.py                 # rebuild every composed icon
  python3 tool/compose_sources.py alef_scissors_24_filled ...
  python3 tool/compose_sources.py --list

Some recipes draw on Microsoft's Fluent artwork (see `tool/fluent_art.py`), and
that has to be recorded per icon. The full sequence is:

  python3 tool/compose_sources.py       # sources
  python3 tool/format_svg.py            # canonical written form
  dart run tool/generate.dart           # allocates records, builds everything
  python3 tool/compose_sources.py --provenance   # records what came from where
  dart run tool/generate.dart           # regenerates THIRD_PARTY_NOTICES.md

`--provenance` writes no source of its own, so it can be run after the sources
have been formatted without undoing that.

Requires: skia-pathops, fonttools.
"""
import glob
import math
import sys
import os

import pathops

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import icon_compose as ic
import fluent_art
from icon_compose import (Art, circle, glyph, part, polygon, round_rect,
                          taper, write)

# --------------------------------------------------------------------------
# The badge
# --------------------------------------------------------------------------
# The alef family already carries three badged icons. Two of them (alef_copy,
# alef_information) share one disc; alef_delete was drawn with a slightly
# different one (0.2 units right, 0.15 up, a shade larger). The shared one is
# the canonical disc, and every alef badge composed here is placed on that exact
# path, so the badges line up across the family instead of drifting further.
BADGE_SOURCE = ("alef_copy_24_filled", 1)
BADGE_CX, BADGE_CY = 16.415, 17.667

# How far a mark's ink may reach from the disc's centre, as a fraction of the
# disc's radius. A mark going into a round badge is fitted by reach, not into a
# square box: the corners a box reserves fall outside the circle anyway, so
# box-fitting leaves a wide flat mark - an eye, a pair of lips - visibly
# undersized beside a compact one. Set from what is already on these discs:
# Fluent's cross reaches 3.56 of its disc's 5.495, and this set's copy badge
# 3.2 of 4.19 - and then pushed past both, because at 16 px the badge is 5.6
# pixels across and a mark using two thirds of that is three. At 0.80 the ring
# of badge ink is still 0.85 units, which is what keeps the disc reading as a
# disc.
SYMBOL_REACH = 0.80

# What a mark's ink must not fall below once it is badge-sized. Fluent's marks
# are drawn with 1.5-unit strokes for a 24-unit canvas; scaled into a badge a
# quarter that size those strokes land near 0.43 units, which is under half a
# pixel at 24 px and simply disappears. Fluent solves this in its own badged
# icons by redrawing the mark at badge scale - `link_person`'s person is a plain
# solid head and body, not the person icon shrunk. Here the shape is kept and
# the weight is put back: the mark is offset outward until its mean stroke
# reaches this.
#
# It is deliberately modest, because restoring stroke weight is also what
# closes a mark's gaps: growing the ink thickens it on *both* sides of every
# black line inside the mark. At this size the two cannot both be had. A
# Fluent mark fitted to the disc is scaled to about 0.29, so its 1.5-unit lines
# land at 0.43; carrying a 0.9-unit stroke and a 0.8-unit gap would need a
# period of 1.7 units where Fluent uses 3.0, which is a mark reaching 5.7 units
# inside a disc whose radius is 4.19. So the gap is given priority - it is what
# disappears first at 16 px - and the stroke is only brought up to here.
BADGE_MIN_STROKE = 1.00

# An enclosed hole below this area is filled instead of kept. At badge scale the
# eyes of the scissors' handles land at about a third of a unit across, which
# prints as a smudge rather than as a hole; Fluent redraws marks at badge size
# for the same reason.
BADGE_MIN_HOLE = 0.55


# How much bigger the alef family's badge disc (+ its knockout mark) is drawn
# than the disc `alef_copy_24_filled` carries, and the link family's own disc
# taken from Fluent's template. Both are scaled as one unit - the disc and the
# mark inside it together - about the canvas corner the badge sits nearest, so
# the badge grows toward the centre of the icon instead of drifting toward, or
# past, the edge it is anchored to.
ALEF_BADGE_SCALE = 1.20
LINK_BADGE_SCALE = 1.15
# The two variants of a link badge differ in the size of their disc, so a pair
# reads as two weights and not as one drawing: the regular's disc is 5% smaller
# and the filled's 5% larger than the shared scale.
LINK_BADGE_REGULAR = 0.95
LINK_BADGE_FILLED = 1.05


def _anchor_corner(bounds):
    """The canvas corner (0 or 24 on each axis) nearest a badge's own centre."""
    x0, y0, x1, y1 = bounds
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    return (24.0 if cx > 12 else 0.0, 24.0 if cy > 12 else 0.0)


def fill_canvas_pair(solid, cuts):
    """`fill_canvas`, but for a (solid, [cut, ...]) pair built in memory rather
    than read back from a file: both are scaled and translated by the same
    transform, measured on their union, so a cut stays exactly registered on
    the solid it is knocked out of."""
    combo = solid
    for c in cuts:
        combo = combo | c
    x0, y0, x1, y1 = combo.bounds
    s = min(CANVAS_BOX / (x1 - x0), CANVAS_BOX / (y1 - y0))
    about = ((x0 + x1) / 2, (y0 + y1) / 2)
    solid2 = solid.scale(s, about=about)
    cuts2 = [c.scale(s, about=about) for c in cuts]
    combo2 = solid2
    for c in cuts2:
        combo2 = combo2 | c
    cx0, cy0, cx1, cy1 = combo2.bounds
    dx, dy = 12 - (cx0 + cx1) / 2, 12 - (cy0 + cy1) / 2
    return solid2.translate(dx, dy), [c.translate(dx, dy) for c in cuts2]


def badge():
    return part(*BADGE_SOURCE)


def alef_solid():
    """The solid alef exactly as the existing badged icons spell it.

    This is the family's thin, calligraphic letterform (traced from the reviewed
    glyph image). It lives in `alef_copy_24_filled`, the master every composed
    alef reads, and not in `alef_24_filled`: the plain alef and `alef_rashi` keep
    their own drawings."""
    return part("alef_copy_24_filled", 0)


def _over_art(name, icon=None):
    """The letter a drawing is outlined against: the family's alef, not the plain
    one, wherever the plain alef is named - except for `alef_writing`, whose own
    alef is still the old drawing (the pen is part of the same contour)."""
    if name == "alef_24_filled" and not (icon or "").startswith("alef_writing"):
        return alef_solid()
    return glyph(name)


def place(art):
    """Centre a symbol drawn about the origin on the badge."""
    return art.centred_on(BADGE_CX, BADGE_CY)


# How much of its usual weight a mark is given (and of the hole it keeps open):
# set around the build of a mark that has to be fitted into a small ring, where
# the usual weight closes its counters. See `ringed`.
_MARK_LIGHT = [1.0]


def weighted(art, reach, weight=BADGE_MIN_STROKE):
    """Fit a mark to `reach` units of ink from its centre, then put its stroke
    weight back, and centre it on the origin ready for `place`.

    Re-growing after scaling also closes the counters of an outlined mark -
    which is what makes the eraser and the copy sheets read as solid shapes
    rather than as rings too fine to survive - so the result is the Fluent
    drawing at badge scale, not a Fluent drawing with detail too small to print.
    """
    art = art.fit_radius(reach)
    have = art.mean_stroke()
    weight *= _MARK_LIGHT[0]
    if have and have < weight:
        art = art.grow((weight - have) / 2)
    return art.fill_holes(BADGE_MIN_HOLE * _MARK_LIGHT[0] ** 2).centred_on(0, 0)


# Which Fluent icons the recipe currently building has drawn on. Provenance has
# to be recorded per icon and must not drift from what was actually used, so it
# is collected as the artwork is fetched rather than kept in a second list that
# someone has to remember to update.
_USED = []


def use_fluent(name):
    if name not in _USED:
        _USED.append(name)
    return fluent_art.art(name)


def fluent(name, reach, weight=BADGE_MIN_STROKE):
    return weighted(use_fluent(name), reach, weight)


# --------------------------------------------------------------------------
# Badge symbols, drawn about the origin
# --------------------------------------------------------------------------
def sym_cross():
    """The deletion cross, recentred from its own slightly-offset disc.

    Read as "whichever solid the file marks as the knockout" rather than by a
    fixed path index: `alef_delete_24_filled` is a hand-authored source
    (letter, disc, cut), but its badge has since been enlarged in place by
    unioning the letter and the disc into one path, which shifts the cut from
    index 2 to index 1. `ic.layers` finds the same cut by its fill="white"
    marker instead, so it is not tied to how many separate solids the file
    happens to carry.
    """
    _, cuts = ic.layers("alef_delete_24_filled")
    return cuts[0]


# The one plus of the set. Every badge that adds something - alef_add,
# book_add, clock_add, library_add, link_add - carries this plus, knocked out of
# its disc in the `_filled` and drawn as ink inside its ring in the `_regular`,
# so the two variants and every family share one stroke. It used to be the
# deletion cross stood upright (2.8 units in the filled variants, with square
# ends) in some icons and a 1.1-unit bar in others, and Fluent's own badges
# (notebook_add, panel_right_add, ...) draw it at 1.0.
PLUS_STROKE = 1.5


def plus_mark(half_length, stroke=None):
    """A plus of two round-ended bars, centred on the origin, reaching
    `half_length` from the centre to the tip of an arm."""
    w = PLUS_STROKE if stroke is None else stroke
    return (round_rect(-half_length, -w / 2, half_length, w / 2, w / 2)
            | round_rect(-w / 2, -half_length, w / 2, half_length, w / 2))


def clock_hands(face_r):
    """The hands every clock in the set carries, for a face `face_r` in radius,
    centred on the origin: a long one up and a short one to the right, round
    ended, from a pivot set a little down and to the left so that the pair - which
    fills the upper right of the face - sits in the middle of it.

    One drawing at every size: the stroke is 0.2 plus 0.15 of the face, which is
    0.8 on the faces of the badges and 1.7 on the clock's own, so the small ones
    are not thinner than a line can be drawn and the big one is not as heavy as
    a face that size could carry. It used to be Fluent's cut in the filled
    variants, 0.5 thick, and a different line again in each regular.
    """
    w = 0.2 + 0.15 * face_r
    up, right, r = 0.88 * face_r, 0.62 * face_r, w / 2
    # Two round-ended bars, as the plus is: the same outline as a round-joined
    # stroke, but built from arcs and lines. The stroker's own output for this
    # shape came back from skia's `simplify` with a different number of points
    # on Linux than on Windows, which made `generate --check` fail in CI.
    return (round_rect(-r, -up - r, r, r, r)
            | round_rect(-r, -r, right + r, r, r)
            ).translate(-0.22 * face_r, 0.26 * face_r)


def clock_face(face_r):
    """A face with its hands cut out of it, centred on the origin: what a badge
    knocks out of its disc, so the hands stay as ink in a white face."""
    return circle(0, 0, face_r) - clock_hands(face_r)


# How far an arm reaches, as a fraction of the reach a mark is given on a solid
# disc (SYMBOL_REACH of the disc's radius): 0.70 of the radius, which is what
# Fluent's own plus badge has.
PLUS_REACH = 0.875


def sym_exclamation():
    """A bar over a dot, at the "i"'s weights so the pair reads as one family.

    Drawn rather than mirrored from the information badge: that "i" has a serif
    foot, and mirroring puts the serif on top of the exclamation, where it reads
    as a bracket instead of a stroke.
    """
    bar = (taper((0, -2.35), (0, 0.45), 1.40, 1.00)
           | circle(0, -2.35, 0.70)
           | circle(0, 0.45, 0.50))
    return bar | circle(0, 2.15, 0.78)


# Marks taken from Fluent rather than drawn. Fluent's own filled style is the
# right source for a knockout: the regular style is an outline, and an outline
# reduced to badge scale is a ring too fine to print.
FLUENT_SYMBOLS = {
    # Laid almost on their side. Fluent draws cut with the blades up and the
    # handles down; upright inside a badge the two rings stack under the blades
    # and the mark reads as a keyhole. Turned this far the blades lead left and
    # the handles sit behind them, which is the silhouette that says scissors.
    "scissors": ("cut_24_filled", -95),
    "eraser": ("eraser_24_filled", 0),
    # Fluent draws the highlighter head-on and upright, where it reads as a
    # bottle. Turned 45 degrees clockwise the nib goes to the lower left and the
    # barrel up to the right - the angle a pen is actually held at.
    "marker": ("highlight_24_filled", 45),
    "eye": ("eye_24_filled", 0),
    "check": ("checkmark_24_filled", 0),
    "quote": ("text_quote_24_filled", 0),
    "document": ("document_24_filled", 0),
    # Fluent's info "i" is a fine stroke inside a disc; on a badge it needs more
    # weight than the marks that are shapes rather than letters.
    "information": ("info_24_filled", 0),
}

# A diagonal arrow fills a round disc to its edge, where a box-shaped mark
# leaves its corners clear: it is fitted smaller.
SYMBOL_REACH_SCALE = {"source": 0.7}

# Per-mark stroke weights, where the default does not suit.
SYMBOL_WEIGHT = {
    # Fluent's cut is already the heaviest mark here - a 1.88 mean stroke
    # against the others' 1.0 to 1.5 - so it arrives at badge scale needing no
    # help. Bringing it up to the default anyway fattened the blades into each
    # other and cost the mark its point, which is the one thing that says
    # scissors.
    "scissors": 0.62,
    # A tick has no counter or gap to protect, so it can take the weight: the
    # default 1.0 read thin beside the cross it pairs with in the delete badges.
    "check": 1.5,
}


def sym_fluent(kind, reach):
    name, turn = FLUENT_SYMBOLS[kind]
    # Turn before fitting, so `reach` still means what it says: a mark measured
    # upright and then rotated reaches further than it was fitted to.
    art = use_fluent(name)
    if turn:
        art = art.rotate(turn, about=art.centre)
    return weighted(art, reach * SYMBOL_REACH_SCALE.get(kind, 1.0),
                    SYMBOL_WEIGHT.get(kind, BADGE_MIN_STROKE))


def sym_information(reach):
    """Fluent's "i", not Fluent's info icon.

    `info_24_filled` is a disc with the letter knocked out of it, so using it
    whole put a disc inside a disc: the badge came out as a black ring with a
    dark letter in the middle of it, and the letter ended up the smallest thing
    on the icon. The badge already *is* the disc, so what it needs is the letter
    alone - which is exactly the hole in Fluent's glyph. Taken that way it can
    be set far larger, and the whole badge reads as one mark.
    """
    letter = use_fluent("info_24_filled").holes()
    return weighted(letter, reach, weight=1.15)


def sym_eye(reach):
    """Fluent's eye, with the pupil pulled back off the lid.

    Fluent draws it as a lid arc with a solid pupil under it, and leaves about
    1.2 units between them. Restoring the arc's weight at badge scale spends
    most of that, and the two run together into a blob - the thing that stopped
    this reading as an eye. Since the pupil is a disc, its own size is a free
    parameter the arc's is not: taking a little off it opens the gap back up
    without touching the shape that carries the reading.
    """
    art = weighted(use_fluent("eye_24_filled"), reach * 0.92)
    parts = ic.contours(art)
    pupil = min(parts, key=lambda c: c.area)
    lid = Art()
    for c in parts:
        if c is not pupil:
            lid = lid | c
    return (lid | pupil.shrink(0.20)).centred_on(0, 0)


def sym_alef():
    """The alef itself, as a badge mark.

    It goes on the link's disc, which is the larger of the two, and it is a
    letter rather than an object - so like the information "i" it is set to the
    full reach and given a letter's weight rather than an object's.
    """
    return alef_solid()


def sym_copy():
    """The copy mark this set already draws, reused rather than replaced.

    Fluent's own copy is two outlined sheets; at badge scale its 1.5-unit rings
    fall to 0.4 and vanish, so `alef_copy_24_filled` cuts the sheets out solid
    with badge ink between them instead. That adaptation is already the right
    drawing for a disc this size, so the link badge takes it rather than
    reducing Fluent's again and getting a different answer.
    """
    return part("alef_copy_24_filled", 2)


def sym_cross_mark():
    """The cross Fluent knocks out of its own badged link, taken from the
    template rather than drawn, so `link_delete` is Fluent's dismiss exactly.
    """
    _, disc, inside = link_plate()
    return inside


def sym_lips(reach):
    """Lips, drawn to Fluent's rules because Fluent has no lips icon to take.

    Those rules are what the rest of the badge marks are made of: a 1.5-unit
    stroke on the 24-unit canvas, ends and joins rounded, no taper inside a
    stroke. So the mouth is one stroke of that weight, closed at the corners,
    with the cupid's bow bent into its upper edge and the fuller curve of the
    lower lip below - not two solid lenses, which is what made the first attempt
    read as a coin slot. It is scaled and re-weighted by the same path every
    Fluent mark here takes, so it carries the same ink.
    """
    outer = Art.from_d(
        "M 2.00 11.60 "
        "C 4.60 7.40 6.90 5.60 8.90 6.20 "
        "C 10.40 6.65 11.43 7.75 12.00 9.50 "
        "C 12.57 7.75 13.60 6.65 15.10 6.20 "
        "C 17.10 5.60 19.40 7.40 22.00 11.60 "
        "C 19.40 16.60 16.07 19.10 12.00 19.10 "
        "C 7.93 19.10 4.60 16.60 2.00 11.60 Z")
    # The mouth is cut wider than a Fluent stroke on purpose. It is the one
    # line that carries the whole reading - close it up and the mark is an
    # almond - and `widen_gaps` afterwards would open it anyway; cutting it here
    # instead keeps the two lips the shape they were drawn, rather than having
    # both of them pushed back from a line that started too fine.
    mouth = ic.curve([(2.00, 11.60), (7.00, 13.10), (17.00, 13.10),
                      (22.00, 11.60)], 2.60)
    return weighted(outer - mouth, reach)


def sym_lock():
    """A padlock drawn at badge scale, not Fluent's padlock reduced to it.

    Reducing `lock_closed_24_filled` is the one adaptation that cannot work
    here. Its shackle is a 1.5-unit ring around a 3-unit opening; at the 0.29
    a badge mark is scaled to, the opening falls to under a unit and closes as
    soon as the stroke is put back, and what is left is a rounded blob with a
    dot in it. The blob is the body, so the mark loses the only feature that
    says lock.

    Fluent's own answer to this is to redraw, not to reduce - `lock_shield`
    carries a lock two units tall that shares no outline with the full-size
    one - and that is what this is: a body as wide as the disc will take, and
    above it a shackle whose opening is deliberately the largest thing in the
    mark rather than the smallest. There is no keyhole. At 16 px the badge is
    5.6 px across, so a keyhole would be a fifth of a pixel of black inside a
    three-pixel white mark, and all it would do is grey the mark down.
    """
    body = round_rect(-2.05, -0.30, 2.05, 2.85, 0.75)
    # The shackle: a thick arch, clipped to its upper half, with straight legs
    # carried down far enough to clear the body's own rounded top corners. The
    # body is kept narrow on purpose - its bottom corners are the farthest ink
    # from the mark's centre, so they are what `fit_radius` scales against, and
    # every tenth taken off them is a tenth the opening above can have.
    arch = (circle(0, -0.30, 1.75) - circle(0, -0.30, 0.95)) & ic.rect(
        -1.75, -2.25, 1.75, -0.30)
    legs = (ic.rect(-1.75, -0.30, -0.95, 0.50)
            | ic.rect(0.95, -0.30, 1.75, 0.50))
    return body | arch | legs


def sym_crown():
    """A plain three-point crown, drawn at badge scale.

    Built the way `sym_plus` and `sym_exclamation` are: a base band and three
    points solved as simple shapes rather than borrowed from Fluent, since
    Fluent has no crown small enough to read at badge size without redrawing.
    Kept to three points and no jewels - a badge this small can carry a
    silhouette, not ornament, and a crown with detail cut into it just goes
    grey at 16 px.
    """
    band = round_rect(-2.30, 0.95, 2.30, 1.95, 0.45)
    body = polygon([(-2.30, 0.95), (-2.30, -0.75), (-1.15, 0.55),
                    (0, -1.65), (1.15, 0.55), (2.30, -0.75), (2.30, 0.95)])
    balls = (circle(-2.30, -0.75, 0.42) | circle(0, -1.65, 0.48)
             | circle(2.30, -0.75, 0.42))
    return (band | body | balls).centred_on(0, 0)


def sym_book_empty():
    """The literal book `search_in_book_24_regular` already draws inside
    its own lens - not a redrawn approximation of it - read straight from
    that icon's own source the same way `sym_copy` reuses `alef_copy`'s
    sheets: `_search_split` returns exactly the region the font fills for
    that icon's content (its cover, its title bar cut as a hole, its base
    seam cut as a hole), and reusing that Art object directly means a later
    redraw of that book updates this badge too, instead of the two silently
    drifting apart the way a hand-copied approximation would.

    Two earlier versions redrew this by hand: one reused
    `book_empty_24_regular`'s own outline, which collapsed into a cusp once
    `weighted`'s regrowth pass tried to put stroke weight back onto its thin
    ribbon-tab detail; the other approximated the same "solid white cover,
    black seam line" construction with two round rects, which read fine but
    was still a second drawing of a book this set already has one of.
    """
    _, _, content = _search_split("search_in_book_24_regular")
    return content


# Marks already drawn at badge scale for the alef's disc, which is the only disc
# they go on: they take neither scaling nor re-weighting.
def sym_hash():
    """The number sign: two upright bars crossed by two flat ones."""
    out = Art()
    for v in (-1.25, 1.25):
        out = (out | round_rect(v - 0.55, -3.1, v + 0.55, 3.1, 0.55)
               | round_rect(-3.1, v - 0.55, 3.1, v + 0.55, 0.55))
    return out


def sym_parallel():
    """Two slanted bars, "//": the sign for parallel. Upright they read as a
    pause button, and Fluent's two-column text icon as a table."""
    return (round_rect(-2.3, -3.2, -0.8, 3.2, 0.75)
            | round_rect(0.8, -3.2, 2.3, 3.2, 0.75)).rotate(28, about=(0, 0))


DRAWN_SYMBOLS = {
    "gematria": sym_hash,
    "parallel": sym_parallel,
    "exclamation": sym_exclamation,
    "lock": sym_lock,
    "crown": sym_crown,
}


def sym_question(reach):
    """Fluent's "?", not Fluent's question icon: the hole of its disc, like the
    "i" of `sym_information`, so a disc badge does not get a disc inside it."""
    mark = use_fluent("question_circle_24_filled").holes()
    return weighted(mark, reach, weight=1.3)


def symbol(kind, reach):
    """The mark for `kind`, centred on the origin, reaching `reach` units."""
    if kind == "plus":
        return plus_mark(reach * PLUS_REACH)
    if kind == "clock":
        # What a filled badge knocks out of its solid disc: the hands alone, white
        # on black like every other mark. (It was a face with the hands cut out of
        # it - a white face with black hands, which left only a rim of the disc.)
        return clock_hands(reach)
    if kind in DRAWN_SYMBOLS:
        # Drawn at badge scale, so they need no re-weighting - but they are
        # still fitted, or they would stay at whatever size the disc used to be.
        return DRAWN_SYMBOLS[kind]().fit_radius(reach).centred_on(0, 0)
    if kind == "copy":
        # Already at badge weight; it only needs the disc it is going on.
        return sym_copy().fit_radius(reach).centred_on(0, 0)
    if kind == "lips":
        return sym_lips(reach)
    if kind == "cross":
        return weighted(sym_cross_mark(), reach)
    if kind == "eye":
        return sym_eye(reach)
    if kind == "information":
        return sym_information(reach)
    if kind == "question":
        return sym_question(reach)
    if kind == "alef":
        return weighted(sym_alef(), reach, weight=1.15)
    if kind == "book_empty":
        return weighted(sym_book_empty(), reach)
    return sym_fluent(kind, reach)


# A letter has fine feet and a thin diagonal, which the weight it is given then
# swells: it is fitted smaller than an object, or it ends at the disc's edge.
MARK_REACH_FACTOR = {"alef": 0.84}


def badged(base, kind, badge_scale=1.0):
    """base + the alef family's disc, with `kind` knocked out of the disc.

    `badge_scale` enlarges the disc and its mark together, as one unit, about
    the canvas corner the disc sits nearest - so the badge reads better at
    small sizes without drifting off its corner or being stretched out of
    round.
    """
    disc = badge()
    # Centred on the disc's own actual centre, not the fixed BADGE_CX/BADGE_CY
    # `place` used: those constants recorded where the disc used to sit before
    # its own source (alef_copy_24_filled) was enlarged 20% in place, and the
    # corner-anchored scale that enlarged it also moved its centre - reading
    # the disc's current centre keeps the mark and the disc registered on each
    # other however the disc is drawn.
    mark = symbol(kind, disc.radius() * SYMBOL_REACH * MARK_REACH_FACTOR.get(kind, 1.0)
                  ).centred_on(*disc.centre)
    if badge_scale != 1.0:
        corner = _anchor_corner(disc.bounds)
        disc = disc.scale(badge_scale, about=corner)
        mark = mark.scale(badge_scale, about=corner)
    return base | disc, [mark]


def _ring_plus(reach, face=None):
    """The standard plus, shorter than on a solid disc: the arms of a plus that
    reaches as far as it does there would be half a unit from the ring."""
    return plus_mark(reach * 0.88)


def _ring_clock(reach, face):
    """The hands alone. Fluent's clock is a face with the hands cut out of it,
    and a face inside a ring is a second disc; a ring with hands is the clock."""
    return clock_hands(face)


# Marks that are drawn differently when they stand in a ring than when they are
# knocked out of a disc.
RING_LINE_MARKS = {"plus": _ring_plus, "clock": _ring_clock}


def ringed(disc, kind, air=None, light=1.0):
    """What a regular icon carries in place of a badge's solid disc: the disc as
    a ring BADGE_RING thick, and `kind` drawn as ink inside it.

    The filled variants keep the solid disc with the mark knocked out of it. A
    disc that big is a black blot beside the line drawing around it once the
    icon is shown at 48 px and up, and a regular icon is meant to be line art.
    The mark is built for the room inside the ring, not shrunk into it, so
    `weighted` still brings its stroke up to BADGE_MIN_STROKE; the caller cuts
    the icon back from the disc, as it always had to.
    """
    reach = disc.radius() - BADGE_RING - (BADGE_RING_AIR if air is None
                                          else air)
    # Two circles, not an offset of the disc: skia's inward offset of a circle is
    # a hair squarer than the circle, so the ring came out thin on the diagonals.
    cx, cy = disc.centre
    ring = disc - circle(cx, cy, disc.radius() - BADGE_RING)
    if kind in RING_LINE_MARKS:
        mark = RING_LINE_MARKS[kind](reach, disc.radius() - BADGE_RING)
        return ring | (mark.translate(*disc.centre) if kind == "clock"
                       else mark.centred_on(*disc.centre))
    # Skia's offset fails outright at the odd reach (the alef at 5.1144 does),
    # and succeeds a hair either side; a thousandth of a unit is not visible.
    _MARK_LIGHT[0] = light
    try:
        for nudge in range(5):
            try:
                mark = symbol(kind, reach - 0.002 * nudge)
                break
            except pathops.PathOpsError:
                pass
        else:
            raise ValueError("no mark for %s at reach %.3f" % (kind, reach))
    finally:
        _MARK_LIGHT[0] = 1.0
    return ring | mark.centred_on(*disc.centre)


# --------------------------------------------------------------------------
# Recipes
# --------------------------------------------------------------------------
def alef_badge(kind):
    """The alef, badged.

    No `badge_scale` here: `alef_copy_24_filled` - the file `badge()` reads
    the canonical disc from - already carries it enlarged 20% in its own
    source (it is one of the icons the owner asked to have a bigger badge,
    same as every other alef badge). Applying `ALEF_BADGE_SCALE` again here
    on top of that would compound to 44%.
    """
    def build():
        solid, cuts = badged(alef_solid(), kind,
                             UNIFORM_DISC_R / badge().radius())
        return solid, cuts, True
    return build


# --------------------------------------------------------------------------
# The link plate: Fluent's own badged-link layout
# --------------------------------------------------------------------------
# Fluent already badges its link, and does it with exactly this concept - a
# solid disc at the bottom right with the mark knocked out of it, and the link
# itself cut back to clear the disc. `link_dismiss_24_regular` is that layout
# with a cross in the disc, so it is taken apart and reassembled rather than
# imitated: the link comes back with Fluent's own cut-back, and the disc is
# Fluent's own circle in Fluent's own place.
LINK_TEMPLATE = "link_dismiss_24_regular"
# The filled twin of the same template: Fluent's own heavier chain, with the
# same disc in the same place. A link is a stroke icon, so its filled variant is
# the same drawing thickened - which is exactly what Fluent ships.
LINK_TEMPLATE_FILLED = "link_dismiss_24_filled"

def link_plate(template=LINK_TEMPLATE):
    """(cut-back link, disc, the mark in the disc) from Fluent's badged-link
    template.

    The template's contours are the disc, the link's three pieces, and the
    cross knocked out of the disc. They are told apart by containment rather
    than by index: the disc is the contour that holds another, the mark is what
    it holds, and the link is everything else - which stays true if Fluent
    renumbers its outline.
    """
    art = use_fluent(template)
    cs = ic.contours(art)
    disc = max(cs, key=lambda c: c.area)
    held = [c for c in cs if c is not disc and (c & disc).area > 0.9 * c.area]
    rest = [c for c in cs if c is not disc and c not in held]
    link, mark = Art(), Art()
    for c in rest:
        link = link | c
    for c in held:
        mark = mark | c
    return link, disc, mark


def link_badge(kind, filled=False):
    """Fluent's link, cut back, with `kind` knocked out of Fluent's disc.

    The disc and its mark are enlarged 15% as one unit, anchored to the corner
    the disc already sits in, and the whole assembly - link and enlarged badge
    together - is then scaled to fill the canvas the way every other icon in
    the set that is drawn as large as it will go is: see `fill_canvas`.
    """
    def build():
        link, disc, _ = link_plate(LINK_TEMPLATE_FILLED if filled
                                   else LINK_TEMPLATE)
        corner = _anchor_corner(disc.bounds)
        scale = LINK_BADGE_SCALE * (LINK_BADGE_FILLED if filled
                                    else LINK_BADGE_REGULAR)
        if not filled:
            # A ring does not hide what is under it, and the enlarged disc
            # reaches over Fluent's own cut-back, so the link is cut back again.
            disc = disc.scale(scale, about=corner)
            # Scaled by the whole drawing - the link before it is cut back - so
            # the icon is the same size as the filled one and as it was.
            link2, (_, disc2) = fill_canvas_pair(
                link - disc.grow(BADGE_RING_GAP), [link, disc])
            return link2 | ringed(disc2, kind), [], False
        x0, y0, x1, y1 = disc.bounds
        mark = symbol(kind, disc.radius() * SYMBOL_REACH).centred_on(
            (x0 + x1) / 2, (y0 + y1) / 2)
        disc = disc.scale(scale, about=corner)
        mark = mark.scale(scale, about=corner)
        solid, cuts = fill_canvas_pair(link | disc, [mark])
        return solid, cuts, True
    return build


# --------------------------------------------------------------------------
# The alef in two weights at once
# --------------------------------------------------------------------------
def alef_half(swap=False):
    """alef_24_filled on one side of a falling diagonal, alef_24_regular on the
    other.

    The cut is the line x + y = k through the letter's own centre: the diagonal
    from the canvas's top-right corner to its bottom-left, with the solid half
    below and to the right of it. That is the diagonal *across* the alef's
    dominant stroke rather than along it, which is what makes the two weights
    read as two halves of one letter instead of as one stroke inked and another
    not.

    The two halves are butted, not gapped. A seam wide enough to see at 300 px
    is a fifth of a pixel at 24 px - invisible where the icon is actually used,
    while still producing slivers in the outline half where the cut grazes a
    stroke.
    """
    filled = alef_solid()
    outline = letter_outline(filled)
    cx, cy = filled.centre
    k = cx + cy

    def half(sign):
        # A polygon covering the canvas on one side of the line: along it runs
        # from (k+50, -50) to (k-60, 60), and `sign` picks which side to sweep.
        edge = 200 * sign
        return polygon([(k + 50, -50), (k - 60, 60), (edge, 60), (edge, -50)])

    sign = -1 if swap else 1
    return (filled & half(sign)) | (outline & half(-sign))


# --------------------------------------------------------------------------
# The document page, and what sits on it
# --------------------------------------------------------------------------
# Every document_* icon is the same page carrying a different mark, so the page
# is taken from one of them rather than respelled: the tet page with the tet
# lifted back out of it.
def page_regular():
    return glyph("document_tet_24_regular") - part("document_tet_24_filled", 1)


def page_filled():
    return part("document_tet_24_filled", 0)


# The block a document_* mark occupies: the tet's own box, which the changelog
# records as the 9.00-unit letter placed as in book_tet_24_regular.
MARK_BOX = (8.428, 10.100, 15.571, 19.100)


def document(mark, filled):
    """The page with `mark` on it - knocked out of a solid page for the filled
    variant, drawn on an open one for the regular."""
    if filled:
        return page_filled(), [mark]
    return page_regular() | mark, []


def mark_alef():
    """The alef at the tet's height and centre, so the two documents pair."""
    x0, y0, x1, y1 = MARK_BOX
    return alef_solid().fit((x0, y0, x1, y1))


def mark_download():
    """book_download's arrow, at the mark block's height and centred on it."""
    arrow = Art.from_d("M10.5 6 V12 H7.5 L12 16.5 L16.5 12 H13.5 V6 Z")
    x0, y0, x1, y1 = MARK_BOX
    return arrow.fit((x0, y0, x1, y1))


# --------------------------------------------------------------------------
# A filled icon from an outline one
# --------------------------------------------------------------------------
# Stated as a rule rather than derived by offsetting, which is what the earlier
# attempts got wrong:
#
#   every white area inside the icon, except the big one outside it, turns
#   black; every black line turns white; and a thin black line is added
#   around the outermost white lines.
#
# Read literally, that needs *no offset of the artwork at all*. The white lines
# of the filled icon are the black lines of the regular one, exactly where the
# designer drew them - same widths, same curves, same corners - so the pair
# cannot differ in the ways the offset versions did, least of all at the top of
# a cover where the outline turns most sharply. The only constructed part is the
# thin black line, and that is a *grow* of the silhouette, which unlike a shrink
# cannot collapse or fold.
FILLED_EDGE = 0.55

# Two families carry it at twice that, on the owner's ear: their covers are the
# heaviest drawings in the set, and against them a line this fine read as a
# hairline rather than as an edge. The extra goes outward only - the artwork
# inside is untouched, which is the whole point of the rule.
FILLED_EDGE_BY = {
    "book_open_medium": 1.10,
    "book_open_large": 1.10,
}


def filled_edge(base):
    for prefix, edge in FILLED_EDGE_BY.items():
        if base.startswith(prefix):
            return edge
    return FILLED_EDGE


def inverted(base, edge=None, art=None):
    """The regular icon turned inside out, by the rule above.

    `art` is the regular's region when it is not what `base`'s file holds - a
    regular whose badge is a ring has a different drawing from the knocked-out
    disc its filled twin is made from, so the twin is built from that drawing
    directly instead of from the file."""
    edge = filled_edge(base) if edge is None else edge
    if art is None:
        art = glyph(base)
    body = ic.contours(art)[0]              # the silhouette, holes filled
    # The interior is cut with the exact silhouette, so the white lines land
    # exactly where the black ones were. Only the outer line is grown, and only
    # from a deburred copy: these covers are hand-drawn, and growing one raw
    # sheds slivers that end up welded to the artwork.
    ring = body.deburr().grow(edge) - body
    out = (body - art) | ring
    return out.despeckle(SPECK).fill_holes(SPECK).prune(0.002), []


# Anything below this is debris, not artwork: three orders of magnitude under
# the smallest real feature in these icons, which is one text rule at 5.5.
SPECK = 0.5


# --------------------------------------------------------------------------
# Text rules on an open book
# --------------------------------------------------------------------------
# Five of these icons showed their text as six or seven rules half a unit thick,
# 1.5 apart - bands of ink and paper almost equal in width. Below 24 px that
# closes into a grey slab, and it is worse in the filled variants, where the
# rules are white on black and go first. `book_open_medium_lines` had it right
# already: three rules at 1.25 with 1.75 of paper between them, a gap 1.4 times
# the ink. Every family below is brought to four rules at that ratio.
#
# (rows, height, pitch, rule width - None keeps the width the rules already
# have). The width is absolute rather than an amount to trim, so that a second
# run draws the same rules instead of trimming them again.
RESTRIPE = {
    "book_open_large_lines_24_regular":   (4, 1.00, 2.30, None),
    "book_open_large_search_24_regular":  (4, 1.00, 2.30, None),
    # Already at the right weight; only shortened - from 5.75, and then again to
    # here. A rule this short is 3.5 times its own height, so the round ends are
    # a third of it and they read as ends; at 5.15 they were a quarter and the
    # bar read as a cut rectangle, which is what the owner saw in the filled
    # variant, where the rule is white on black and its ends go first.
    "book_open_medium_lines_24_regular":   (3, 1.25, 3.00, 4.40),
    "book_open_medium_search_24_regular": (3, 1.25, 3.00, 4.40),
}


def find_rules(art):
    """The text rules in an icon, told apart from its structure by shape: wide,
    short, and much wider than they are tall."""
    out = []
    for c in ic.contours(art):
        x0, y0, x1, y1 = c.bounds
        w, h = x1 - x0, y1 - y0
        if w > 2.5 and 0.3 < h < 1.8 and w / h > 2.2:
            out.append(c)
    return out


def restripe(name, art):
    """Replace an icon's text rules with fewer, heavier, evenly spaced ones.

    The replacements are centred on the block the originals occupied, not on the
    page, so they stay where the designer put the text however the book around
    them is drawn. Columns are recovered from the originals' own left edges, and
    every rule is a stadium - round ends, radius exactly half the height.
    """
    rules = find_rules(art)
    rows, height, pitch, width = RESTRIPE[name]

    # Group the rules into columns by their left edge, rounded only for the
    # grouping - the extents kept are the real ones, because rounding is a
    # tenth of a unit and re-running on a rounded extent would walk the rules
    # sideways a little every time.
    columns = {}
    for c in rules:
        x0, _, x1, _ = c.bounds
        key = round(x0, 1)
        lo, hi = columns.get(key, (x0, x1))
        columns[key] = (min(lo, x0), max(hi, x1))
    tops = [c.bounds[1] for c in rules]
    bottoms = [c.bounds[3] for c in rules]
    middle = (min(tops) + max(bottoms)) / 2

    block = (rows - 1) * pitch + height
    top = middle - block / 2
    text = Art()
    for r in range(rows):
        y = top + r * pitch
        for x0, x1 in columns.values():
            mid = (x0 + x1) / 2
            half = (x1 - x0 if width is None else width) / 2
            text = text | round_rect(mid - half, y, mid + half, y + height,
                                     height / 2)

    old = Art()
    for c in rules:
        old = old | c
    # This rewrites its own source, so it stops when the rules it would draw are
    # the rules already there. Comparing the regions rather than counting them
    # is what makes that reliable: two of these icons already had the right
    # number of rules and still needed their ends pulling in.
    if (old - text).area + (text - old).area < 0.05:
        raise Restated("%s already carries these rules" % name)
    return (art - old) | text, []


# --------------------------------------------------------------------------
# Text spread over the page instead of set as a block
# --------------------------------------------------------------------------
# The two `otzaria_icon` line variants set their text in the top two thirds of
# the page and left the bottom third empty, which reads as a page that was cut
# short rather than as a page of text. Here the page itself is the block: five
# rules, with the same gap above the first, between each pair and below the
# last, measured from the frame lines the page is drawn between.
#
# (rows, gap as a multiple of the rule's own height). Stating the gap as a
# ratio rather than a pitch is what makes this survive the icon being scaled:
# the rule height is solved from the opening, so enlarging the drawing enlarges
# the text with it and a second run finds the layout it would have drawn.
# (rows, gap as a multiple of the rule's own height, rule width - None keeps
# the width the rules already have).
RESPREAD = {
    "otzaria_icon_lines_24_regular":        (5, 1.55, None),
    "otzaria_icon_2_page_lines_24_regular": (5, 1.55, None),
    # Its rules were 4.80 wide in a page 5.52 across, which left a quarter of a
    # unit of paper beside them - they read as running into the book's own
    # uprights - and four rows at a 2.25 pitch sat in the top half of a page
    # 13 units deep. Spread over the page and set to 4.00 they clear the
    # uprights by three quarters of a unit on each side.
    "book_open_small_lines_24_regular":     (4, 1.75, 4.00),
}


def column_opening(art, mid, probe=0.3):
    """(top, bottom) of the white band a column of text sits in.

    Measured on the column's own centre line, through artwork the rules have
    already been taken out of, so what is found is the gap between the frame
    line above the text and the one below it - whatever shape the page is.
    """
    runs = sorted((c.bounds[1], c.bounds[3]) for c in
                  ic.contours(art & ic.rect(mid - probe, 0, mid + probe, 24)))
    gaps = [(runs[i][1], runs[i + 1][0]) for i in range(len(runs) - 1)]
    if not gaps:
        raise Restated("no opening found on the column at x=%.2f" % mid)
    return max(gaps, key=lambda g: g[1] - g[0])


def round_rule_ends(name, art):
    """Give an icon's text rules the round ends the rest of the set has.

    `otzaria_icon` is the one place that drew them as plain rectangles - two of
    its three, with the third eased and the other two not - which is what the
    owner saw as ends that are not round. Every other rule in the set is a
    stadium, and the design spec asks for Fluent's rounded terminals, so this
    replaces each square-ended rule with a stadium on its own bounding box:
    same length, same weight, same place.
    """
    out, done = art, 0
    for c in find_rules(art):
        x0, y0, x1, y1 = c.bounds
        if c.area < (x1 - x0) * (y1 - y0) - 0.05:
            continue                     # already eased
        out = (out - c) | round_rect(x0, y0, x1, y1, (y1 - y0) / 2)
        done += 1
    if not done:
        raise Restated("%s's rules already have round ends" % name)
    return out, []


def row_opening(art, y, x, probe=0.15):
    """(left, right) of the white band at height `y` that contains `x`.

    The horizontal counterpart of `column_opening`, and used for the same
    reason: a rule that is given a width has to be centred on the paper it sits
    on rather than on wherever the rules it replaces happened to start, or it
    keeps whatever lean the old ones had.
    """
    runs = sorted((c.bounds[0], c.bounds[2]) for c in
                  ic.contours(art & ic.rect(0, y - probe, 24, y + probe)))
    for i in range(len(runs) - 1):
        if runs[i][1] <= x <= runs[i + 1][0]:
            return runs[i][1], runs[i + 1][0]
    raise Restated("no paper found around x=%.2f at y=%.2f" % (x, y))


def respread(name, art):
    """Spread an icon's text rules evenly over the page they sit on."""
    rules = find_rules(art)
    rows, ratio, width = RESPREAD[name]

    columns = {}
    for c in rules:
        x0, _, x1, _ = c.bounds
        key = round(x0, 1)
        lo, hi = columns.get(key, (x0, x1))
        columns[key] = (min(lo, x0), max(hi, x1))

    old = Art()
    for c in rules:
        old = old | c
    bare = art - old

    text, drawn = Art(), []
    for x0, x1 in columns.values():
        mid = (x0 + x1) / 2
        top, bottom = column_opening(bare, mid)
        # rows*h + (rows+1)*ratio*h fills the opening exactly.
        height = (bottom - top) / (rows + (rows + 1) * ratio)
        gap = height * ratio
        if width is not None:
            lo, hi = row_opening(bare, (top + bottom) / 2, mid)
            x0 = (lo + hi) / 2 - width / 2
            x1 = x0 + width
        for r in range(rows):
            y = top + gap + r * (height + gap)
            text = text | round_rect(x0, y, x1, y + height, height / 2)
            drawn.append((x0, y, x1, y + height))

    # The guard compares the rules themselves rather than the two regions, as
    # `restripe` does. Region arithmetic is the more thorough test but it is not
    # a reliable one here: on `otzaria_icon_2_page_lines` the difference of two
    # regions that draw the same ten rules comes back as eleven square units of
    # contour that encloses nothing, and a guard that cannot recognise its own
    # output is a guard that rewrites the file on every run. Ten boxes to a
    # fiftieth of a unit says the same thing and says it exactly.
    def boxes(bs):
        return sorted(tuple(round(v, 2) for v in b) for b in bs)

    if boxes(drawn) == boxes(c.bounds for c in rules):
        raise Restated("%s already carries these rules" % name)
    return (art - old) | text, []


# --------------------------------------------------------------------------
# Filling the canvas
# --------------------------------------------------------------------------
# What "as large as the icon will take" means here. Half a unit of air on each
# side: enough that a round terminal does not look cropped at 16 px, and close
# enough to the box that the drawing is the icon rather than a drawing inside
# it. The Torah scroll was already brought up to this, so the number is shared
# rather than restated.
CANVAS_BOX = 23.0


def fill_canvas(name, art):
    """Scale an icon about its own centre until it fills the canvas box, then
    centre it there."""
    x0, y0, x1, y1 = art.bounds
    if max(x1 - x0, y1 - y0) >= CANVAS_BOX - 0.05:
        raise Restated("%s already measures %.2f x %.2f"
                       % (name, x1 - x0, y1 - y0))
    s = min(CANVAS_BOX / (x1 - x0), CANVAS_BOX / (y1 - y0))
    return (art.scale(s, about=((x0 + x1) / 2, (y0 + y1) / 2))
               .centred_on(12, 12)), []


def sized(art):
    """`fill_canvas` for artwork that is derived rather than edited in place -
    no guard, because nothing here is read back from a file it just wrote."""
    x0, y0, x1, y1 = art.bounds
    s = min(CANVAS_BOX / (x1 - x0), CANVAS_BOX / (y1 - y0))
    return (art.scale(s, about=((x0 + x1) / 2, (y0 + y1) / 2))
               .centred_on(12, 12))


# How much is cut off each side of a sharp corner. `book_open_large` is drawn
# with a stepped frame whose corners are square, which beside the rest of the
# set - and beside Fluent, where nothing is square - reads as a spike. Cutting
# 0.85 gives a corner about two thirds of a unit across: visible at 24 px,
# and still well short of the 0.4 of an edge the fillet will ever take.
BOOK_CORNER = 0.85


def ease_corners(name, art):
    """Round off an icon's square corners, on the path rather than by erosion.

    The guard is the operation's own idempotence: filleting a corner leaves a
    curve, and a curve is not a corner, so a second run finds nothing to cut
    and returns the artwork unchanged to the last decimal.
    """
    out = art.fillet(BOOK_CORNER)
    if (art - out).area + (out - art).area < 0.02:
        raise Restated("%s has no square corners left" % name)
    return out, []


def in_place(name, *steps):
    """A recipe that applies a chain of edits to an icon's own source.

    Every step here rewrites the file it read, so every one of them has to be
    able to recognise its own output and refuse; this runs the ones that still
    have work to do and reports the icon unchanged only when none of them has.
    """
    def build():
        art, cuts, done, last = glyph(name), [], 0, None
        for step in steps:
            try:
                art, cuts = step(name, art)
                done += 1
            except Restated as e:
                last = e
        if not done:
            raise last
        return art, cuts, False
    return build


# --------------------------------------------------------------------------
# The Torah scroll
# --------------------------------------------------------------------------
# The parchment's opening, taken from the source rather than restated: the text
# block is centred in it, so if the scroll is ever redrawn the lines follow.
SCROLL_ROWS = 4
SCROLL_PITCH = 2.10          # against 1.6445 for the five rows it replaces
SCROLL_GROW = 0.04           # ~10% on every line, on top of the enlargement


def scroll_bars(art):
    """The ten text rules, found by their measurements."""
    out = Art()
    for c in ic.contours(art):
        x0, y0, x1, y1 = c.bounds
        if 3.0 < x1 - x0 < 4.5 and 0.5 < y1 - y0 < 1.2:
            out = out | c
    return out


# --------------------------------------------------------------------------
# Two letters side by side
# --------------------------------------------------------------------------
# `alef_alef_24_filled`'s layout exactly - two letters 10.80 units wide at
# x 0.95 and x 12.25 - so every pair in the set sits at the same size and
# rhythm. The Hebrew letter goes on the right, where a Hebrew reader starts.
PAIR_LEFT, PAIR_RIGHT, PAIR_WIDTH = 0.95, 12.25, 10.80


def pair(right, left):
    """Two letters laid out on that grid, each fitted to the same band so they
    share a baseline and a cap line rather than merely sitting side by side."""
    x0, y0, x1, y1 = right.bounds
    band = (0, y0, PAIR_WIDTH, y1)
    r = right.fit(band)
    l = left.fit(band)
    return (l.translate(PAIR_LEFT - l.bounds[0], 0)
            | r.translate(PAIR_RIGHT - r.bounds[0], 0))


def latin_a():
    """Fluent's capital A, lifted out of `local_language_24_filled`.

    That icon is an A beside a Korean syllable; the A is its largest contour
    with its counter inside, and the two are told apart by containment rather
    than by index.
    """
    art = use_fluent("local_language_24_filled")
    cs = ic.contours(art)
    body = max(cs, key=lambda c: c.area)
    out = body
    for c in cs:
        if c is not body and (c & body).area > 0.95 * c.area:
            out = out - c
    return out


class Restated(Exception):
    """A recipe that edits its own source refusing to run a second time."""


RECIPES = {}

# Which composed source a recipe reads, for the ones that read another icon's
# file rather than their own. A recipe that rewrites its own source has to have
# run before anything derived from it is built, or the derivation is one run
# behind - and that is not a theoretical worry: every icon that fills the canvas
# is resized in place, and its filled twin is built from the resized file.
DEPENDS = {}


def recipe(name):
    def deco(fn):
        RECIPES[name] = fn
        return fn
    return deco


# --------------------------------------------------------------------------
# book_fanned: traced from the reviewer's own reference vector art
# --------------------------------------------------------------------------
# Two earlier attempts built this from hand-picked or pixel-percentage
# parameters and both missed the reference. The reviewer then supplied the
# actual reference SVGs (dense M/L/Z polyline exports, fill-rule evenodd),
# which are transcribed directly rather than re-derived a third time: each
# subpath's point list is simplified (Ramer-Douglas-Peucker, since the
# exports are far denser than this canvas needs), rebuilt honouring evenodd,
# and scaled/centred into the 24-unit canvas - see the session's transcription
# script. book_fanned_24_filled and book_fanned_24_regular are therefore
# static sources, like most hand-drawn icons in this set, not recipes: the
# reference files live outside this repo, so nothing here could rebuild them
# from scratch, and a stale recipe left in place under these names would
# silently overwrite the traced result if compose_sources.py were ever run
# for them again.

@recipe("alef_rashi_24_filled")
def _alef_rashi():
    """Widened and given a little more weight.

    The Rashi alef was the narrowest letter in the set (10.32 units against the
    square alef's 14.89) and the lightest (mean stroke 1.64 against 2.08), so
    beside its siblings it read as a different, finer hand rather than as the
    same letter in another script. It is widened 22% - horizontally only, which
    is what a Rashi alef's proportions will take - and then offset outward
    0.13 units everywhere, which adds 0.26 to every stroke including the
    horizontal ones the widening left alone.

    This is the one recipe whose input is its own output, so running it twice
    would widen the letter twice. It refuses to run on a letter that is already
    wide, which is the state its own output leaves behind.
    """
    a = glyph("alef_rashi_24_filled")
    if a.size[0] > 11.5:
        raise Restated("alef_rashi_24_filled is already widened (%.2f units "
                       "across); rebuilding it would widen it again"
                       % a.size[0])
    return a.scale(1.22, 1.0, about=a.centre).grow(0.13), [], False


@recipe("alef_mix_24_regular")
def _alef_half():
    return alef_half(), [], False


@recipe("alef_mix_24_filled")
def _alef_mix_filled():
    """The same letter cut along the same diagonal with the weights swapped:
    solid above, outlined below."""
    return alef_half(swap=True), [], False


# How much of the erosion is given back to the beit's back, over what span, and
# how far the giving-back is eased in at each end.
#
# `beit_24_filled` was made by scaling the small beit inside
# `beit_near_alef_24_filled` up to letter size and eroding it 0.45 units on
# every flank - 0.90 off every stroke. The back could not afford it: it measured
# 2.95 at the shoulder but 0.22 at y=16, a fifth of a pixel at 24 px. Restoring
# exactly the 0.90 the erosion took puts the back back on the letterform's own
# proportions - 1.40 at mid-height, 1.12 at its narrowest - rather than on a
# width picked by eye.
#
# The padding runs from the corner under the bar all the way into the base,
# with no easing at the foot: the foot is a junction, not a free end, and
# easing the padding off inside it turned the new edge back outward just as
# the letter's own flare turned inward - the hook that showed at the bottom of
# the back.
BEIT_RESTORE, BEIT_TOP, BEIT_FOOT, BEIT_EASE = 0.90, 8.0, 17.35, 1.6


def _ink_across(art, y, x0, x1):
    """How much ink a horizontal slice at `y` crosses between x0 and x1."""
    strip = art & ic.rect(x0, y, x1, y + 0.2)
    return sum(c.bounds[2] - c.bounds[0] for c in ic.contours(strip))


def place_by_height(art, like):
    """`art` scaled to the height of `like` and centred on it."""
    x0, y0, x1, y1 = like.bounds
    h = y1 - y0
    s = h / (art.bounds[3] - art.bounds[1])
    out = art.scale(s, about=art.centre)
    return out.translate((x0 + x1) / 2 - out.centre[0], (y0 + y1) / 2 - out.centre[1])


@recipe("alef_near_alef_24_filled")
def _alef_near_alef():
    """The small alef beside the big one, brought back inside the canvas.

    The drawing was placed 0.86 units past the left edge, so the small letter's
    tail was cut off by the glyph's own box - the one icon in the set whose
    artwork left the canvas. It is scaled (by half a percent) and moved into the
    same 0.95-unit margin every other two-letter icon here keeps. This edits its
    own source, so it stands down once the drawing is inside.
    """
    # Both letters are drawn with the family's alef, each at the height and
    # centre of the letter it replaces (read from the source, so a second run
    # gives the same drawing).
    big, small = sorted(ic.contours(glyph("alef_near_alef_24_filled")),
                        key=lambda c: -c.area)[:2]
    return place_by_height(alef_solid(), big) | place_by_height(alef_solid(), small), [], False


@recipe("alef_near_alef_stam_24_filled")
def _alef_near_stam():
    """The square alef facing the STA"M one."""
    return pair(alef_solid(), glyph("alef_stam_24_filled")), [], False


@recipe("alef_near_alef_rashi_24_filled")
def _alef_near_rashi():
    """The square alef facing the Rashi one."""
    return pair(alef_solid(), glyph("alef_rashi_24_filled")), [], False


@recipe("alef_latin_a_24_filled")
def _alef_latin_a():
    """The alef facing a Latin A."""
    return pair(alef_solid(), latin_a()), [], False


@recipe("beit_24_filled")
def _beit():
    """Give the beit's back its weight back, and nothing else.

    The letter was made by eroding `beit_near_alef`'s letterform 0.45 units on
    every flank, which took 0.90 off every stroke. The back could not afford it:
    it measured 1.53 units at the shoulder but tapered to **0.397** at
    mid-height - under half a pixel at 24 px - so the letter read as a top and a
    base joined by a hair, which is nothing like the alef or the tet, neither of
    which has ink under 0.9 anywhere.

    Only the back's own left edge moves, and it moves to a *fitted* curve
    rather than to a smoothed copy of itself. The letterform is hand-drawn and
    carries small nicks along that edge; a traced or averaged edge carries them
    straight into the repair, which is what the owner saw as tremors in the
    lower back. A polynomial cannot carry them: it is smooth by construction,
    so what lands on the letter is one clean stroke edge from the corner under
    the bar down into the base.
    """
    art = glyph("beit_24_filled")
    # Guard on the defect itself - the ink across the back at mid-height -
    # rather than on "is there any thin ink left". There always is: the base's
    # terminals are cut on a slant, so they taper to a point and answer that
    # question yes however often this is run.
    waist = _ink_across(art, 15.0, 14.0, 20.0)
    if waist > 1.00:
        raise Restated("beit_24_filled's back already measures %.2f units at "
                       "mid-height" % waist)
    return art.pad_left_edge(BEIT_TOP, BEIT_FOOT, 14.0, 20.0,
                             BEIT_RESTORE, BEIT_EASE), [], False


# The line weight the outlined book stack is drawn at, and it is drawn *inside*
# the solid. The books are only 0.70 apart, so a line straddling their outlines
# spends half its width on each side of that gap and closes it: at 1.00 the
# stack came out as one black block, and at 0.75 the paper between two covers
# was still a hairline. Kept inside, the gaps survive whole and the weight is
# free to be what the drawing wants - half a unit, which also leaves the 1.20
# arms of the middle books a visible core.
BOOKS_LOW_LINE = 0.50

DEPENDS["books_stacked_medium_24_regular"] = "books_stacked_medium_24_filled"


@recipe("books_stacked_medium_24_regular")
def _books_low():
    """The low stack as an outline drawing, from the solid one.

    The solid is three closed contours, one per book, each already cut where
    the book above it covers it - so outlining them one at a time draws exactly
    the lines a reader would see and none of the hidden ones. The line is kept
    inside each book, which is what leaves the paper between them; see
    `Art.outlined`. That also means the outline and the solid share a
    silhouette, so this needs no resizing of its own.
    """
    return glyph("books_stacked_medium_24_filled").outlined(
        BOOKS_LOW_LINE, inside=True), [], False


@recipe("bookshelf_24_regular")
def _bookshelf():
    """Thinned 15%, and nothing else.

    A uniform inward offset is exactly that: every point of the outline travels
    along its own normal, so the drawing - the books' widths, their lean, the
    shelf - is untouched and only the weight changes. Half of 15% of the mean
    stroke is what takes 15% off the stroke, since an offset takes it off both
    sides.
    """
    art = glyph("bookshelf_24_regular")
    before = art.mean_stroke()
    if before < 0.95:
        raise Restated("bookshelf_24_regular is already at a %.3f mean stroke; "
                       "thinning again would take it under three quarters of a "
                       "pixel at 24 px" % before)
    return art.shrink(before * 0.15 / 2), [], False


@recipe("torah_scroll_24_regular")
def _torah_scroll():
    """Four lines of text instead of five, and the whole scroll opened up.

    At five rows the 1.64-unit pitch left 0.84 units of parchment between rules
    0.80 thick - almost equal bands - so below 24 px the text block closed into
    a grey slab. Four rows at 2.10 leave 1.30 between them, which is the ratio
    that still reads as separate lines when each one is under a pixel.

    The block is centred in the parchment's own opening rather than on the
    canvas, so it stays centred if the scroll is redrawn. The scroll is then
    scaled up about the canvas centre until it fills it, and offset outward
    afterwards: the enlargement thickens every line by the same factor it grows
    the drawing, and the offset is what adds weight on top of that.

    This recipe rewrites its own source, so it refuses a second run - the test
    is the row count it has already produced.
    """
    art = glyph("torah_scroll_24_regular")
    bars = scroll_bars(art)
    rows = ic.contours(bars)
    if len(rows) != 10:
        raise Restated("torah_scroll_24_regular has %d text rules, not the 10 "
                       "this rebuilds from" % len(rows))

    # One row's geometry, and the parchment opening the block sits in.
    x0, y0, x1, y1 = rows[0].bounds
    height = y1 - y0
    columns = sorted({round(c.bounds[0], 3) for c in rows})
    width = max(c.bounds[2] for c in rows) - max(columns)
    hole = max((h for h in ic.contours((art | bars).holes())),
               key=lambda h: h.area)
    _, hy0, _, hy1 = hole.bounds

    block = (SCROLL_ROWS - 1) * SCROLL_PITCH + height
    top = (hy0 + hy1) / 2 - block / 2
    text = Art()
    for r in range(SCROLL_ROWS):
        y = top + r * SCROLL_PITCH
        for x in columns:
            text = text | round_rect(x, y, x + width, y + height, height / 2)

    return sized((art - bars) | text).grow(SCROLL_GROW), [], False


@recipe("links_24_filled")
def _links_filled():
    """links_24_regular, every stroke 1.5x thicker.

    `inverted()` - the "invert every white area, add a thin outer line" rule
    the rest of the set's filled variants take - is built for a single closed
    silhouette (a book cover, a letter): it works from `contours(art)[0]`, the
    *largest* contour, on the assumption that it is the one silhouette the
    whole icon is drawn on. `links_24_regular` is two nearly-equal chain rings
    side by side (64.84 and 64.83 square units - neither "the" largest), so
    that rule keeps one ring and drops the other. A stroke icon like this one
    does not need inverting at all: its regular *is* the drawing, and Fluent's
    own filled/regular pairs for stroke icons are literally the same stroke
    thickened, which is exactly what the owner asked for here. `grow` offsets
    every edge outward by the same amount on both sides of each stroke, so it
    thickens without altering the drawing - not a re-render, the same path,
    heavier.
    """
    art = glyph("links_24_regular")
    before = art.mean_stroke()
    target = before * 1.5
    return art.grow((target - before) / 2), [], False


@recipe("link_24_regular")
def _link_plain():
    """Fluent's own plain link, sized to fill the canvas like every other icon
    in the set that is drawn as large as it will go.

    Taken from Fluent rather than drawn free-hand, for the same reason every
    badged link in this set is: it is the same chain the badge icons already
    carry (`link_dismiss_24_regular`'s own link is Fluent's chain with a
    corner cut for a disc), so the plain link and the badged ones read as the
    same drawing rather than as two different chains.
    """
    return sized(use_fluent("link_24_regular")), [], False


# --------------------------------------------------------------------------
# clock_add: canvas fill, a larger badge, and the set's plus
# --------------------------------------------------------------------------
# The disc the clock carries, measured from the source this recipe was written
# against: centred where the old plus was, and reaching the canvas box on the
# right and at the bottom, which is how the icon was sized.
# The set's one badge disc (UNIFORM_DISC_R / LIBRARY_DISC, defined further down):
# 12.4 across, centred on (16.9, 16.9).
CLOCK_ADD_DISC = (16.9, 16.9, 6.2)


# The clock's own face: its centre, and where the hands the source was drawn
# with stand (to be replaced).
CLOCK_CENTRE = (11.845, 11.845)
# The hands are drawn for a face a little smaller than the clock's, so that the
# short one stops short of the badge's ring instead of running into it. 6.6 is
# what clears the standard disc (12.4 across); 7.0 still touched the filled one.
CLOCK_HANDS_R = 6.6
# Wide enough for hands the clearing loop below has moved, and clipped to the
# face so it never reaches the ring.
CLOCK_OLD_HANDS = (4.5, 1.5, 15.5, 14.2)
CLOCK_HANDS_CLIP_R = 8.7


def _old_hands_region():
    return ic.rect(*CLOCK_OLD_HANDS) & circle(*CLOCK_CENTRE, CLOCK_HANDS_CLIP_R)


def _clock_hands_clear(keep_out):
    """The clock's hands, moved up and to the left a tenth of a unit at a time
    until they stand 0.6 clear of `keep_out` (the badge and its margin)."""
    hands = clock_hands(CLOCK_HANDS_R).translate(*CLOCK_CENTRE)
    for step in range(30):
        moved = hands.translate(-0.1 * step, -0.1 * step)
        if (moved & keep_out.grow(0.6)).is_empty:
            return moved
    raise ValueError("the clock's hands do not clear the badge")


@recipe("clock_add_24_regular")
def _clock_add():
    """The clock with its badge as a ring and a plus, instead of a solid disc
    with the plus knocked out of it.

    Rebuilt from its own source, which is drawn by hand: whatever the file holds
    inside the disc - the plus knocked out of a solid disc, or the ring and plus
    this recipe wrote - is thrown away, and what is outside the disc and its
    margin is the clock. So it gives the same result however often it runs.
    """
    disc = circle(*CLOCK_ADD_DISC)
    clock = glyph("clock_add_24_regular") - disc.grow(BADGE_RING_GAP)
    # The hands are the set's: what the file holds of them is cut away (they
    # stand inside this box, clear of the ring and the badge) and redrawn.
    clock = clock - _old_hands_region()
    hands = _clock_hands_clear(disc.grow(BADGE_RING_GAP))
    return clock | hands | ringed(disc, "plus"), [], False


# The plus knocked out of the filled clock's disc: where it is, and how far its
# arms reach (0.70 of the standard disc's radius, 6.2).
CLOCK_ADD_FILLED_PLUS = (16.9, 16.9, 4.34)
# The badge disc of the filled icon: the set's standard one, which ends 0.9 from
# the right and bottom edge (16.9 + 6.2 = 23.1).
CLOCK_ADD_FILLED_RADIUS = 6.2
CLOCK_ADD_FILLED_GAP = 0.7
# The filled clock's black face reaches 9.2 from its centre.
CLOCK_FILLED_FACE_R = 9.2


@recipe("clock_add_24_filled")
def _clock_add_filled():
    """`clock_add_24_filled` is its own source: it was inverted from the old
    regular once, and the regular has since changed shape. Only its plus is
    redrawn - the hole at the badge's centre is filled and the standard plus is
    cut in its place."""
    cx, cy, half = CLOCK_ADD_FILLED_PLUS
    # Whatever the file holds inside the badge and its margin - the old plus, or
    # the plus this recipe cut on an earlier run - is thrown away: the clock is
    # cut back from the badge, which is a solid disc with the plus cut out of it,
    # as in every other filled icon that carries one.
    disc = circle(cx, cy, CLOCK_ADD_FILLED_RADIUS)
    plus = plus_mark(half).centred_on(cx, cy)
    # The face is solid with the hands cut out of it: the old hands' cut is
    # filled and the set's are cut in its place, and then the clock is cut back
    # from the badge.
    clock = glyph("clock_add_24_filled") | _old_hands_region()
    clock = clock - _clock_hands_clear(disc.grow(CLOCK_ADD_FILLED_GAP))
    clock = clock - disc.grow(CLOCK_ADD_FILLED_GAP)
    return (clock | disc) - plus, [], False


# --------------------------------------------------------------------------
# book_add / book_exclamation: the same closed-book cover the other book_*
# icons carry a centred mark on (book_download, book_star, book_search, ...),
# with a new mark centred the way `book_download`'s own arrow is.
#
# The reviewer asked for these brought in from Fluent's own `book_add`,
# `book_star` and `book_exclamation_mark`, mirrored to match this set's own
# orientation. Two things changed that plan on inspection rather than by
# guess, and both are worth recording for whoever reads this next:
#
#   - `book_star_24_regular/_filled` already exist in this set, and already
#     carry a star centred on the cover - not a Fluent corner badge, but
#     Fluent's own `book_star_24_regular` isn't a corner badge either: only
#     `book_add` puts its mark in a disc, and Fluent's own `book_star` and
#     `book_exclamation_mark` centre theirs on the cover exactly the way this
#     set's `book_download`/`book_search`/etc. already do. So the existing
#     `book_star` is left untouched rather than replaced or duplicated under
#     another name, and `book_add`/`book_exclamation` are drawn to match it
#     and the rest of the centred-mark family, not to match `book_add`'s own
#     one Fluent badge.
#   - The mirror itself did not hold up against the file it was to be
#     checked against: `books_stacked_medium_24_regular` - rendered and read
#     directly rather than assumed - draws each book's spine on the *left*,
#     the same side Fluent draws it, not the right. `book_download`'s own
#     cover, the shape these two are built from, is left-right symmetric (no
#     spine drawn at all), so there is nothing in it to mirror one way or the
#     other. Between a symmetric shared cover and a spine side the one
#     asymmetric file in the set draws the same way Fluent does, no mirror is
#     applied here; this is flagged in the session report for the reviewer to
#     re-check against whatever reference image prompted the request.
def _book_cover():
    """(outer cover silhouette, its own interior cut) from
    `book_download_24_regular`'s single merged path: contour 0 is the cover's
    own outer ribbon shape, contour 1 the cut that hollows it to a stroke
    width, and contour 2 its own arrow mark, which is not wanted here."""
    full = part("book_download_24_regular", 0)
    cs = ic.contours(full)
    return cs[0], cs[1]


def _book_marked(mark, filled):
    """A closed-book cover with `mark` on it, matching how
    book_download/book_star/etc. already pair a cover with a mark.

    The two variants place the mark oppositely, not just the cover
    differently. A *regular* cover is hollowed to its own stroke width first
    (`outer - inner`), leaving a white interior, and the mark is drawn on top
    of that as solid ink - `book_download_24_regular`'s own arrow is a third
    solid contour, unioned in. A *filled* cover is solid all the way through,
    so adding the same mark as more solid ink would vanish into it - and
    `book_download_24_filled` does not do that: its arrow is *knocked out* of
    the solid cover instead, white on black. `write` always marks a cut with
    `fill="white"`, so a filled icon here needs the mark passed back as a
    `cuts` list, not unioned into the solid.
    """
    outer, inner = _book_cover()
    if filled:
        return outer, [mark]
    return (outer - inner) | mark, []


# The block book_download's own arrow occupies - x 7.5 to 16.5, y 6 to 16.5 -
# reused as the block a new centred mark sits in, so every centred-mark book
# in the set shares one placement rather than each guessing its own. Only
# `book_exclamation` uses this now - see the note above `_book_cover` for why
# `book_add` does not.
BOOK_MARK_BLOCK = (7.5, 6.0, 16.5, 16.5)


def _book_exclamation_mark():
    x0, y0, x1, y1 = BOOK_MARK_BLOCK
    cx, _, _, y1 = (x0 + x1) / 2, y0, x1, y1
    bar = round_rect(cx - 1.1, y0 + 0.5, cx + 1.1, y1 - 3.5, 1.1)
    dot = circle(cx, y1 - 1.5, 1.6)
    return bar | dot


# book_add: a corner badge, not a centred mark - checked against Fluent's own
# book_add_24_regular (its badge sits at roughly x 12-23, y 12-23 on a 24-unit
# canvas: bottom right, overlapping the cover's own corner) and against this
# set's own alef/link badges (a solid disc, a knocked-out mark, radius 4.5-5.5
# in the same corner), which the two turn out to agree on. Centre kept where
# it was against book_download's cover; radius was 4.6, then 5.06, and is now
# the standard disc's 6.2 (centre moved to 16.9, 16.9 with it).
BOOK_ADD_BADGE = (16.9, 16.9, 6.2)  # the set's one badge disc (UNIFORM_DISC_R)


def _book_add_badge():
    cx, cy, r = BOOK_ADD_BADGE
    disc = circle(cx, cy, r)
    mark = symbol("plus", r * SYMBOL_REACH).centred_on(cx, cy)
    return disc, mark


def _book_title_bar():
    """The title-bar rectangle `book_24_regular`/`_filled` carry on their
    cover, which `book_download`'s own cover (what `_book_cover` reads) does
    not have: its own mark sits where the title bar would, and book_add's
    badge sits at the corner instead, leaving that spot bare. Read the same
    way `_book_cover` reads book_download's: by contour, from book_24's own
    single merged path.

    The two are not the same kind of shape. `book_24_regular`'s bar is a
    hollow-bordered *solid* - `reg_cs[2] - reg_cs[3]`, ink drawn on the
    interior's own white - because the interior is already white there. But
    `book_24_filled`'s cover is solid black straight through, so its bar
    (`fil_cs[1]`) is a *hole* cut into it - `fil_cs[0].area - fil_cs[1].area`
    equals `full.area` exactly, confirming it - the same way `book_download`
    and `book_add`'s own marks are knocked out of a filled cover rather than
    drawn on top of one. A first version of this unioned the filled bar in as
    more solid ink instead, which put it on top of an already-solid cover and
    made it invisible - the same bug the very first version of book_add's own
    plus mark had, and the same fix: return it for the caller to knock out,
    not union in.
    """
    reg_cs = ic.contours(part("book_24_regular", 0))
    fil_cs = ic.contours(part("book_24_filled", 0))
    bar_regular = reg_cs[2] - reg_cs[3]
    bar_filled_cut = fil_cs[1]
    return bar_regular, bar_filled_cut


@recipe("book_add_24_regular")
def _book_add_r():
    outer, inner = _book_cover()
    disc, _ = _book_add_badge()
    bar_regular, _ = _book_title_bar()
    cover = (outer - inner) | bar_regular
    return ((cover - disc.grow(BADGE_RING_GAP)) | ringed(disc, "plus"),
            [], False)


@recipe("book_add_24_filled")
def _book_add_f():
    outer, inner = _book_cover()
    disc, mark = _book_add_badge()
    _, bar_filled_cut = _book_title_bar()
    return outer | disc, [mark, bar_filled_cut], True


@recipe("book_exclamation_24_regular")
def _book_exclamation_r():
    solid, cuts = _book_marked(_book_exclamation_mark(), filled=False)
    return solid, cuts, False


@recipe("book_exclamation_24_filled")
def _book_exclamation_f():
    solid, cuts = _book_marked(_book_exclamation_mark(), filled=True)
    return solid, cuts, True


@recipe("document_alef_24_regular")
def _doc_alef_r():
    solid, cuts = document(mark_alef(), filled=False)
    return solid, cuts, False


@recipe("document_alef_24_filled")
def _doc_alef_f():
    solid, cuts = document(mark_alef(), filled=True)
    return solid, cuts, False


@recipe("document_download_24_regular")
def _doc_dl_r():
    solid, cuts = document(mark_download(), filled=False)
    return solid, cuts, False


@recipe("document_download_24_filled")
def _doc_dl_f():
    solid, cuts = document(mark_download(), filled=True)
    return solid, cuts, False


# Every filled variant in the set, by the one rule in `inverted`. They all get
# the same treatment because the rule is the same for all of them - which is
# what makes a filled icon look like its regular twin, and what the earlier
# per-family derivations, each offsetting its own cover, could not do.
#
# `otzaria_icon_24_filled` is back on this list. It was briefly a drawing of its
# own again, to get the wider paper gap the original had, and the cost of that
# was the thing the owner weighed it against: a drawing does not follow its
# regular. Every other icon in the set is redrawn by re-running this; that one
# would have had to be redrawn by hand every time.
for _name in ["book_open_medium_24_filled",
              "book_open_medium_lines_24_filled",
              "book_open_medium_search_24_filled",
              # These three were drawn, not derived, and the drawing never
              # picked up the text change its regular twin had: six rules
              # against four. Deriving them keeps the two in step from here on.
              "book_open_large_24_filled",
              "book_open_large_lines_24_filled",
              "book_open_large_search_24_filled",
              "book_open_small_24_filled",
              "book_open_small_lines_24_filled",
              "otzaria_icon_24_filled",
              "otzaria_icon_lines_24_filled",
              "otzaria_icon_2_page_24_filled",
              "otzaria_icon_2_page_lines_24_filled",
              "otzaria_icon_empty_24_filled",
              "books_stacked_high_24_filled"]:
    DEPENDS[_name] = _name.replace("_filled", "_regular")

    def _inv(base=_name.replace("_filled", "_regular"), name=_name):
        solid, cuts = inverted(base)
        # A derived filled icon inherits its regular's size, and then the rule
        # adds its outer line outside that - so in the two families that fill
        # the canvas the derivation would push the drawing off it. Bringing the
        # result back to the box is a uniform scale of the whole icon: the pair
        # still shares every line, and both of them fill the canvas.
        return (sized(solid) if fills_canvas(name) else solid), cuts, False
    RECIPES[_name] = _inv


# The families the owner asked to have as large as the canvas will take,
# regular and filled alike.
CANVAS_FAMILIES = ("book_open_large", "otzaria_icon", "books_stacked",
                   # The magnifiers. The two plain ones very nearly filled the
                   # box already, but every `search_in_*` was drawn inside a
                   # 19-unit square - a fifth smaller than the icons it sits
                   # beside in a toolbar, which is exactly what it looked like.
                   "search")

# The icons whose corners are cut square rather than eased. Only this family
# draws them that way; everything else in the set already turns its corners.
SQUARE_CORNERS = ("book_open_large",)


def fills_canvas(name):
    return name.startswith(CANVAS_FAMILIES)


def steps_for(name, *first):
    """The in-place chain for one icon: whatever redraws it, then the two
    treatments a whole family can carry."""
    steps = list(first)
    if name.startswith(SQUARE_CORNERS):
        steps.append(ease_corners)
    if fills_canvas(name):
        steps.append(fill_canvas)
    return in_place(name, *steps)


for _name in RESTRIPE:
    RECIPES[_name] = steps_for(_name, restripe)


for _name in RESPREAD:
    RECIPES[_name] = steps_for(_name, respread)


# The rest of those families: nothing to redraw, only the treatments. The
# filled ones that are derived are already covered above; `books_stacked_medium`'s
# filled is here because it is the drawing its own regular is outlined from.
for _name in ["book_open_large_24_regular",
              "otzaria_icon_2_page_24_regular",
              "otzaria_icon_empty_24_regular",
              "books_stacked_high_24_regular",
              "books_stacked_medium_24_filled"]:
    RECIPES[_name] = steps_for(_name)


# The search family, all of it. Nothing here is derived or redrawn - each one
# is its own drawing and the only treatment it takes is the canvas fill, so the
# list is just the names on disk.
for _name in sorted(os.path.basename(p)[:-4]
                    for p in glob.glob(os.path.join(ic.SVG_DIR, "search*.svg"))):
    RECIPES[_name] = steps_for(_name)


# --------------------------------------------------------------------------
# search_in_*: the magnifier redrawn from search_24_regular's own, thickened
# --------------------------------------------------------------------------
# Every `search_in_*_24_regular` source is one merged path - ring, handle and
# inner content already resolved into a single nonzero-wound outline, the
# same shape `search_24_regular` itself is stored as (see `write`, which
# marks a *knockout* icon with `data-preserve-overlap`; a plain union like
# these needs no such marker). Split by contour containment rather than by
# raw path index, so it does not matter how many sub-paths a given icon's own
# content happens to carry:
#   contours(icon)[0]  - the largest contour - is the ring+handle's own outer
#                        silhouette, since the ring necessarily encloses
#                        everything else the icon draws;
#   contours(icon)[1]  - the second largest - is the lens opening, since the
#                        content sits inside it and so can never be larger;
#   icon & lens         - the content itself, whatever shape it takes, found
#                        by intersecting the icon with its own lens opening
#                        rather than enumerated, so no per-icon content list
#                        has to be kept in step with what each one draws.
# The magnifier's handle, as drawn for `search_24`: a thin neck that leaves the
# ring, eases out over 1.5 units, and runs on as a round-ended bar. Every number
# is in the handle's own frame - origin at the lens centre, the handle along +x -
# and the whole is turned 45 degrees about that centre. `regular` is the solid
# bar; `filled` is the wider bar the filled variant carries, with the slit that
# reads as its white inside.
_KAPPA = 0.5522847498307936
SEARCH_HANDLE_ANGLE = 45
SEARCH_HANDLE_REGULAR = dict(neck=0.82, wide=1.35, flare=(10.04, 11.54), end=17.9)
SEARCH_HANDLE_FILLED = dict(neck=0.94, wide=1.46, flare=(10.289, 11.789),
                            end=17.55, slit=0.58)
SEARCH24_CENTRE = (9.08, 8.96)
SEARCH24_LENS_R = 6.73
SEARCH24_OUTER_R = 8.43
SEARCH24_FILLED_CENTRE = (9.33, 9.22)
SEARCH24_FILLED_OUTER_R = 8.69
SEARCH24_FILLED_LENS_R = 7.72


def search_handle(neck, wide, flare, end, slit=None, start=6.0):
    """The handle in its own frame, `start` units out from the lens centre (inside
    the ring, so the union with the ring leaves no seam)."""
    f0, f1 = flare
    k = _KAPPA * wide
    d = ("M %g %g L %g %g C %g %g %g %g %g %g L %g %g "
         "C %g %g %g %g %g %g C %g %g %g %g %g %g L %g %g "
         "C %g %g %g %g %g %g L %g %g Z") % (
        start, -neck, f0, -neck, f0 + 0.7, -neck, f1 - 0.7, -wide, f1, -wide,
        end, -wide,
        end + k, -wide, end + wide, -k, end + wide, 0,
        end + wide, k, end + k, wide, end, wide, f1, wide,
        f1 - 0.7, wide, f0 + 0.7, neck, f0, neck, start, neck)
    return Art.from_d(d)


def search_slit(slit, flare, end):
    """The white inside of the filled handle: a capsule from the end of the flare
    to the end of the bar."""
    x0, x1, h = flare[1], end, slit
    k = _KAPPA * h
    d = ("M %g %g L %g %g C %g %g %g %g %g %g C %g %g %g %g %g %g L %g %g "
         "C %g %g %g %g %g %g C %g %g %g %g %g %g Z") % (
        x0, -h, x1, -h, x1 + k, -h, x1 + h, -k, x1 + h, 0,
        x1 + h, k, x1 + k, h, x1, h, x0, h,
        x0 - k, h, x0 - h, k, x0 - h, 0, x0 - h, -k, x0 - k, -h, x0, -h)
    return Art.from_d(d)


def _turned(art, centre):
    return art.rotate(SEARCH_HANDLE_ANGLE, about=(0, 0)).translate(*centre)


def search_magnifier(centre=SEARCH24_CENTRE, lens_r=SEARCH24_LENS_R,
                     outer_r=SEARCH24_OUTER_R):
    """(outer silhouette, lens opening): the ring and `search_24`'s own handle."""
    handle = _turned(search_handle(**{k: v for k, v in
                                      SEARCH_HANDLE_REGULAR.items()}), centre)
    outer = circle(*centre, outer_r) | handle
    return outer, circle(*centre, lens_r)


# `search_24`: the lens's glare is the one thing drawn by hand.
SEARCH24_GLARE = ("M9.004 3.397 C9.087 3.312 9.172 3.307 9.599 3.34 C10.91 3.445 "
                  "12.127 4.035 13.096 5.019 C13.892 5.84 14.376 6.774 14.603 7.948 "
                  "C14.76 8.791 14.702 9.149 14.412 9.092 C14.329 9.081 14.296 8.991 "
                  "14.265 8.717 C14.171 7.932 14.091 7.511 13.981 7.242 C13.843 6.895 "
                  "13.427 6.094 13.312 5.957 C13.243 5.873 13.107 5.705 13.017 5.589 "
                  "C12.727 5.22 12.011 4.655 11.463 4.367 C10.805 4.024 10.193 3.84 "
                  "9.562 3.798 C8.951 3.76 8.771 3.635 9.004 3.397 Z")


def _search_ring_template():
    """(outer silhouette, lens opening) of search_24_regular's own ring, the
    two contours every search_in_* icon's ring is replaced with."""
    return search_magnifier()


# The radius, from the lens's own centre, that separates the ring band from
# the handle in search_24_regular's outer contour. Sampled: the ring band's
# own points cluster tightly between 8.34 and 8.50 units from that centre,
# while the handle reaches out to 19.58 - so a circle at 9.0 keeps the whole
# ring band and excludes the whole handle. Needed because thickening only the
# ring (see `_search_redraw_split`) means growing the ring band and the
# handle separately: growing the two as one fused contour, which is what the
# first version of this recipe did, thickens the handle right along with the
# ring, and the reviewer's own measurement is that the handle should come out
# identical to search_24's - same angle, length and weight, only uniformly
# scaled - not thickened.
SEARCH_RING_BAND_RADIUS = 9.0


def _search_ring_and_handle(outer, lens, scale):
    """Split a placed (outer, lens) pair into (ring band alone, handle
    alone), by distance from the lens's own centre rather than by any
    property of the contour itself, since the two are one fused shape.
    `scale` is the same factor `place()` scaled the template by, so the
    band/handle boundary radius - measured on the unscaled template - grows
    or shrinks along with everything else instead of cutting the ring band
    off short (or eating into the handle) on an icon fitted to a larger or
    smaller lens.
    """
    disc = circle(*lens.centre, SEARCH_RING_BAND_RADIUS * scale)
    return outer & disc, outer - disc


def _search_split(name):
    """(outer silhouette, lens opening, content) of one search_in_* icon."""
    full = part(name, 0)
    cs = ic.contours(full)
    outer, lens = cs[0], cs[1]
    return outer, lens, full & lens


def _search_not_found_badge(kind="cross", ring=False, parts=False):
    """search_24_regular's own ring+handle, empty lens, with a small corner
    badge - a disc with the alef family's own X knocked out of it - added
    opposite the handle.

    Replaces the earlier design, which confined an X to the lens opening by
    dividing it into four petal-shaped gaps: it read as a target reticle
    more than a "not found" mark, and the petal-splitting it needed was
    fragile geometry unique to this one icon. A corner badge is what this
    set already uses for exactly this reading - `alef_delete`,
    `link_delete` - proven to read clearly at small sizes, and reusing
    `sym_cross` (the same X, not a redrawn one) keeps that reading
    consistent rather than adding a second "not found" mark to the set.
    """
    t_outer, t_lens = _search_ring_template()
    lcx, lcy = t_lens.centre
    lr = t_lens.radius()
    bx, by = lcx - lr * 0.72, lcy + lr * 0.72
    badge_r = lr * 0.44

    # The reviewer's actual ask was the badge *unit* - disc and X together -
    # scaled up as one group, anchored at a corner, the same operation the
    # alef/link badge families already take (there at 15-20%; here asked for
    # 3x). `_anchor_corner` - anchor at whichever canvas corner (0 or 24 on
    # each axis) the shape's own centre is nearest - is the wrong anchor for
    # this particular badge: it sits at roughly the ring's own 8-o'clock edge,
    # not near any actual canvas corner, so scaling about a canvas corner from
    # there swings the badge wildly off-canvas well before 3x (checked: past
    # y=0 by 2x). Anchored instead at the disc's own outer tangent point - on
    # the line from the lens centre through the badge centre, at the disc's
    # far edge, the point already sitting against the ring - growing the
    # badge stays docked there and grows inward, the way the alef/link badges
    # stay docked on their own canvas corner while growing inward. At the
    # full 3x this reviewer asked for, the badge (diameter ~18) swallows most
    # of the lens (diameter ~13.6) and clips half a unit past the canvas edge;
    # 2.2x is the largest factor that keeps the whole badge on-canvas and
    # leaves the ring/handle still legible as a ring - confirmed on review.
    dx, dy = bx - lcx, by - lcy
    dist = math.hypot(dx, dy)
    anchor = (bx + badge_r * dx / dist, by + badge_r * dy / dist)
    group_scale = 2.2
    # Nudged down a little on review, after the size itself was confirmed -
    # a plain translate of the already-scaled, already-docked group, so the
    # docking and the scale factor above are both untouched.
    shift_down = 0.6

    badge = (circle(bx, by, badge_r).scale(group_scale, about=anchor)
            .translate(0, shift_down))
    if kind == "cross":
        mark = (sym_cross().fit_radius(badge_r * 0.88).deburr(0.05)
                .centred_on(bx, by))
    else:
        mark = symbol(kind, badge_r * 0.78).centred_on(bx, by)
    mark = mark.scale(group_scale, about=anchor).translate(0, shift_down)
    if ring:
        # The regular's badge: a ring, with the lens ring and handle cut back
        # from it. Sized by the same rule as the solid one - on the drawing
        # with its disc - and the badge is taken from the sized result, so the
        # mark is built for the room that is really there.
        body, (disc,) = fill_canvas_pair(t_outer - t_lens, [badge])
        return (body - disc.grow(BADGE_RING_GAP)) | ringed(disc, kind), []
    if parts:
        return t_outer - t_lens, badge, mark
    return sized((t_outer - t_lens) | badge), [mark]


# How much the ring's own band is thickened, outward only - the lens opening
# that is matched to the icon's own (see `_search_redraw`) is left exactly as
# it was, so the content inside it keeps the room it was drawn for.
SEARCH_RING_GROW_FRACTION = 0.20


def _search_redraw_split(name, split):
    """Replace the ring+handle `split` finds in `name`'s own source with
    search_24_regular's, fitted to the same icon's own lens opening so its
    content keeps its size and place, thickened 20% outward, then the whole
    icon scaled to fill the canvas.
    """
    t_outer, t_lens = _search_ring_template()
    i_outer, i_lens, content = split()

    tcx, tcy = t_lens.centre
    icx, icy = i_lens.centre
    scale = i_lens.radius() / t_lens.radius()

    def place(art):
        return art.scale(scale, about=(tcx, tcy)).translate(icx - tcx, icy - tcy)

    new_outer = place(t_outer)
    new_lens = place(t_lens)                 # coincides with i_lens
    ring_band, handle = _search_ring_and_handle(new_outer, new_lens, scale)
    band_width = (ring_band - new_lens).mean_stroke()
    grown_band = ring_band.grow(band_width * SEARCH_RING_GROW_FRACTION)

    # Idempotency guard: once this has run, the icon's own outer silhouette
    # already *is* the grown, placed template (ring band thickened, handle
    # not), so a second run would grow the ring band again on top of that.
    grown_outer = grown_band | handle
    diff = (grown_outer - i_outer).area + (i_outer - grown_outer).area
    if diff < max(1.0, i_outer.area * 0.03):
        raise Restated("%s's ring already looks redrawn from the template "
                       "and thickened" % name)

    ring = (grown_band - new_lens) | handle
    return sized(ring | content), [], False


def _search_redraw(name):
    return _search_redraw_split(name, lambda: _search_split(name))


SEARCH_IN_NAMES = [os.path.basename(p)[:-4] for p in
                  sorted(glob.glob(os.path.join(ic.SVG_DIR, "search_in_*.svg")))]

# The ring and handle every `search_in_*` icon shares, drawn once. They were cut
# from `search_24_regular`'s traced ring, and the tracing came along: a ragged
# notch where the neck meets the ring, a ripple in the ring's edge, and a
# junction that differed from icon to icon. The geometry here is the same
# numbers the old ring measured - lens, ring width, handle width and length -
# so nothing moves; what changes is that it is now one clean construction: a
# circle, a neck that eases out to the handle's width, a capsule handle, and a
# fillet where the neck leaves the ring.
SEARCH_CENTRE = (9.32, 9.18)
SEARCH_LENS_R = 6.71
SEARCH_OUTER_R = 8.65
SEARCH_NECK = 2.20
SEARCH_HANDLE = 3.46
SEARCH_FLARE = (9.6, 13.8)        # distances from the lens centre
SEARCH_HANDLE_END = 17.4           # centre of the handle's round end
SEARCH_JOIN = 0.3                  # fillet where the neck meets the ring


def search_ring():
    """(outer silhouette, lens opening) of the shared ring and handle.

    This is `search_24_regular`'s own ring and handle - the same drawing
    `search_check` and `search_not_found` are built on - placed so its lens is
    the one every `search_in_*` icon carries its content in. The handle is
    therefore identical to theirs, from the join with the ring to the tip,
    rather than a second construction that only resembles it.
    """
    t_outer, t_lens = _search_ring_template()
    k = SEARCH_LENS_R / t_lens.radius()
    about = t_lens.centre
    outer = t_outer.scale(k, about=about)
    lens = t_lens.scale(k, about=about)
    dx = SEARCH_CENTRE[0] - about[0]
    dy = SEARCH_CENTRE[1] - about[1]
    return outer.translate(dx, dy), lens.translate(dx, dy)


# `search_24_filled`'s lens: the black disc with its glare knocked out, as drawn.
SEARCH24_FILLED_LENS = (
    "M8.677 3.213 C9.407 3.145 9.416 3.145 9.979 3.208 C10.995 3.328 11.781 "
    "3.604 12.609 4.151 C13.937 5.011 14.833 6.317 15.219 7.932 C15.344 "
    "8.459 15.355 9.891 15.245 10.391 C14.693 12.803 13.036 14.527 10.677 "
    "15.14 C10.292 15.245 10.057 15.265 9.303 15.26 C8.521 15.26 8.323 "
    "15.24 7.855 15.12 C6.755 14.823 5.735 14.208 4.948 13.38 C4.557 12.964 "
    "4.183 12.448 4.047 12.131 C4 12.036 3.948 11.953 3.927 11.953 C3.896 "
    "11.953 3.88 11.901 3.88 11.839 C3.88 11.776 3.86 11.724 3.823 11.724 "
    "C3.797 11.724 3.765 11.672 3.765 11.609 C3.765 11.547 3.745 11.396 "
    "3.719 11.396 C3.62 11.208 3.547 11.016 3.511 10.844 C3.495 10.745 "
    "3.448 10.541 3.416 10.391 C3.328 9.995 3.297 8.495 3.364 8.344 C3.391 "
    "8.281 3.432 8.136 3.448 8.016 C3.527 7.547 3.557 7.407 3.604 7.375 "
    "C3.631 7.36 3.656 7.297 3.656 7.235 C3.656 7.177 3.677 7.079 3.703 "
    "7.021 C3.735 6.969 3.823 6.781 3.912 6.615 C4.167 6.079 4.38 5.729 "
    "4.609 5.5 C4.64 5.459 4.677 5.412 4.677 5.385 C4.677 5.364 4.869 5.161 "
    "5.109 4.932 C6.151 3.932 7.391 3.339 8.677 3.213 Z M10.667 3.943 "
    "C10.416 3.88 9.979 3.812 9.697 3.792 C9.219 3.76 9.167 3.771 9.052 "
    "3.88 C8.901 4.036 8.907 4.088 9.068 4.251 C9.172 4.36 9.281 4.385 "
    "9.672 4.416 C10.219 4.453 10.839 4.62 11.364 4.86 C12.817 5.511 13.937 "
    "7.115 14.073 8.729 C14.12 9.276 14.14 9.375 14.251 9.473 C14.364 9.588 "
    "14.636 9.593 14.724 9.479 C14.823 9.36 14.724 8.416 14.557 7.833 "
    "C14.521 7.708 14.479 7.536 14.459 7.448 C14.443 7.364 14.407 7.297 "
    "14.38 7.297 C14.355 7.297 14.328 7.26 14.328 7.213 C14.328 7.131 "
    "14.125 6.729 13.803 6.188 C13.584 5.817 12.953 5.167 12.459 4.797 "
    "C12.036 4.479 11.208 4.083 10.667 3.943 Z")


def _search_24_regular_recipe():
    outer, lens = search_magnifier()
    return (outer - lens) | Art.from_d(SEARCH24_GLARE), [], False


def _search_24_filled_recipe():
    c = SEARCH24_FILLED_CENTRE
    h = SEARCH_HANDLE_FILLED
    handle = _turned(search_handle(h["neck"], h["wide"], h["flare"], h["end"]), c)
    slit = _turned(search_slit(h["slit"], h["flare"], h["end"]), c)
    body = ((circle(*c, SEARCH24_FILLED_OUTER_R) | handle)
            - circle(*c, SEARCH24_FILLED_LENS_R) - slit)
    return body | Art.from_d(SEARCH24_FILLED_LENS, "evenodd"), [], False


RECIPES["search_24_regular"] = _search_24_regular_recipe


def _search_empty_regular_recipe():
    """`search_24` without the glare: the bare ring and handle."""
    outer, lens = search_magnifier()
    return outer - lens, [], False


def _search_empty_filled_recipe():
    """`search_24_filled` with its lens disc left solid, no glare knocked out."""
    c = SEARCH24_FILLED_CENTRE
    h = SEARCH_HANDLE_FILLED
    handle = _turned(search_handle(h["neck"], h["wide"], h["flare"], h["end"]), c)
    slit = _turned(search_slit(h["slit"], h["flare"], h["end"]), c)
    body = ((circle(*c, SEARCH24_FILLED_OUTER_R) | handle)
            - circle(*c, SEARCH24_FILLED_LENS_R) - slit)
    disc = ic.contours(Art.from_d(SEARCH24_FILLED_LENS, "evenodd"))[0]
    return body | disc, [], False


RECIPES["search_empty_24_regular"] = _search_empty_regular_recipe
RECIPES["search_empty_24_filled"] = _search_empty_filled_recipe
RECIPES["search_24_filled"] = _search_24_filled_recipe


def _search_in_ring(name):
    """`name`'s content inside the shared ring. The content is whatever the
    icon already draws inside its own lens opening, so redrawing is idempotent:
    a second run finds the shared lens and the same content."""
    def build():
        _, lens, content = _search_split(name)
        outer, new_lens = search_ring()
        return (outer - new_lens) | content, [], False
    return build


for _name in SEARCH_IN_NAMES:
    RECIPES[_name] = _search_in_ring(_name)


# `inverted`'s default FILLED_EDGE (0.55) is tuned for a cover silhouette, and
# on these rings it comes out at a 0.52 mean stroke - about half of
# `search_24_filled`'s own outer ring, measured at 0.91 (`outer - second`,
# the same two contours `inverted` itself builds from). 1.00 lands the
# derived ring at 0.91, matching it.
SEARCH_FILLED_EDGE = 1.00


def _search_scale():
    """How much the shared ring is scaled from `search_24`'s own drawing."""
    return SEARCH_LENS_R / SEARCH24_LENS_R


def _handle_art(params, centre, k):
    art = search_handle(params["neck"], params["wide"], params["flare"],
                        params["end"]).scale(k, about=(0, 0))
    return _turned(art, centre)


def regular_handle_beyond(centre=SEARCH_CENTRE, k=None):
    """The regular handle from the ring's outer edge outwards - the part of a
    search icon that is not the ring, to be taken off before inverting it."""
    k = _search_scale() if k is None else k
    return (_handle_art(SEARCH_HANDLE_REGULAR, centre, k)
            - circle(*centre, SEARCH24_OUTER_R * k))


def filled_handle_beyond(centre=SEARCH_CENTRE, k=None, edge=None):
    """The filled variant's handle: the bar `search_24_filled` draws, with its
    white slit, sized to the outline it joins. Its neck starts at the ring's
    outer edge, so the white band between lens and outline stays unbroken."""
    k = _search_scale() if k is None else k
    edge = SEARCH_FILLED_EDGE if edge is None else edge
    r_ring = SEARCH24_OUTER_R * k
    f = (r_ring + edge) / SEARCH24_FILLED_OUTER_R
    h = SEARCH_HANDLE_FILLED
    handle = _handle_art(h, centre, f)
    slit = _turned(search_slit(h["slit"], h["flare"], h["end"])
                   .scale(f, about=(0, 0)), centre)
    return (handle - circle(*centre, r_ring)) - slit


def inverted_search(base, edge=None):
    """`inverted` for a `search_in_*`/mode icon: the ring and what is in the lens
    are turned inside out as before, and the handle is the filled one."""
    edge = SEARCH_FILLED_EDGE if edge is None else edge
    art = glyph(base) - regular_handle_beyond()
    solid, cuts = inverted(base, edge=edge, art=art)
    return solid | filled_handle_beyond(edge=edge), cuts

for _name in SEARCH_IN_NAMES:
    _filled_name = _name.replace("_24_regular", "_24_filled")
    DEPENDS[_filled_name] = _name

    def _search_filled_recipe(base=_name, name=_filled_name):
        solid, cuts = inverted_search(base)
        return sized(solid), cuts, False
    RECIPES[_filled_name] = _search_filled_recipe

# `search_not_found_24_regular/_filled` don't match the `search_in_*` glob
# the family loop above targets, so they were missed the first time.
def _search_not_found_r():
    solid, cuts = _search_not_found_badge(ring=True)
    return solid, cuts, False


RECIPES["search_not_found_24_regular"] = _search_not_found_r


# The black circle round the badge in the filled variants: the weight of the
# outline it joins (`SEARCH_FILLED_EDGE` grown outward lands at 0.91).
SEARCH_BADGE_EDGE = 0.91


def _search_badge_filled(kind):
    """The filled twin of a search badge: inverted from the drawing with the
    solid disc, which is not what the regular's file holds any more.

    Inverted, the disc is white and the lens ring it overlaps is white too, so
    where the two meet the disc has no edge: its black circle is open from the
    crescent's tip round to the outline. The circle is drawn there, outside the
    disc and inside the outline's own reach.
    """
    ring, disc, mark = _search_not_found_badge(kind, parts=True)
    ring = ring - regular_handle_beyond(SEARCH24_CENTRE, 1.0)
    drawn = ring | disc
    solid, _ = inverted("", edge=SEARCH_FILLED_EDGE, art=drawn - mark)
    reach = ic.contours(drawn)[0].deburr().grow(SEARCH_FILLED_EDGE)
    halo = (disc.grow(SEARCH_BADGE_EDGE) - disc) & reach
    handle = filled_handle_beyond(SEARCH24_CENTRE, 1.0)
    return sized(solid | halo | handle), [], False


def _search_not_found_filled_recipe():
    return _search_badge_filled("cross")


RECIPES["search_not_found_24_filled"] = _search_not_found_filled_recipe


# The same magnifier with a tick in the badge where `search_not_found` has a
# cross: the query was found. Built by the same function, so the badge is the
# same disc in the same place and only the mark differs.
def _search_check_regular_recipe():
    solid, cuts = _search_not_found_badge("check", ring=True)
    return solid, cuts, False


RECIPES["search_check_24_regular"] = _search_check_regular_recipe


def _search_check_filled_recipe():
    return _search_badge_filled("check")


RECIPES["search_check_24_filled"] = _search_check_filled_recipe

RECIPES["otzaria_icon_24_regular"] = steps_for("otzaria_icon_24_regular",
                                               round_rule_ends)



for _kind, _name in [("scissors", "alef_scissors_24_filled"),
                     ("lips", "alef_lips_24_filled"),
                     ("marker", "alef_marker_24_filled"),
                     ("eye", "alef_eye_24_filled"),
                     ("eraser", "alef_eraser_24_filled"),
                     ("exclamation", "alef_exclamation_24_filled"),
                     ("plus", "alef_add_24_filled"),
                     ("alef", "alef_alef_badge_24_filled"),
                     ("lock", "alef_lock_24_filled"),
                     ("crown", "alef_crown_24_filled"),
                     ("check", "alef_check_24_filled"),
                     ("gematria", "alef_gematria_24_filled")]:
    RECIPES[_name] = alef_badge(_kind)

for _kind, _name in [("copy", "link_copy_24_regular"),
                     ("eraser", "link_eraser_24_regular"),
                     ("marker", "link_marker_24_regular"),
                     ("information", "link_information_24_regular"),
                     ("quote", "link_quote_24_regular"),
                     ("document", "link_document_24_regular"),
                     ("scissors", "link_scissors_24_regular"),
                     ("cross", "link_delete_24_regular"),
                     ("eye", "link_eye_24_regular"),
                     ("alef", "link_alef_24_regular"),
                     ("plus", "link_add_24_regular"),
                     ("book_empty", "link_book_24_regular"),
                     ("exclamation", "link_exclamation_24_regular"),
                     ("check", "link_check_24_regular")]:
    RECIPES[_name] = link_badge(_kind)
    RECIPES[_name.replace("_regular", "_filled")] = link_badge(_kind, True)


@recipe("link_24_filled")
def _link_plain_filled():
    """`link_24_regular`'s drawing in Fluent's heavier weight, sized the same."""
    return sized(use_fluent("link_24_filled")), [], False


# --------------------------------------------------------------------------
# book_fanned: squarer, with heavier lines
# --------------------------------------------------------------------------
# The fanned book was traced 23 units wide and 8 tall - a strip, beside a set of
# books that fill their square - and its page lines were 0.3 units across in the
# regular. Stretching it vertically does both at once: it makes the icon
# squarer, and it thickens every line that runs across the page by the same
# factor, while the lines running up it are not touched much. A fine outward
# offset then brings the near-vertical strokes up with them. This edits its own
# source, so it stands down once the drawing is taller than the strip it was.
FANNED_STRETCH = 1.9
FANNED_GROW = 0.08

# Then lowered again: stretched that far the fan stood 15.5 units tall in the
# regular and the gaps between its page lines were wider than the lines were
# thick. The drawing is squeezed vertically about its centre, which closes
# those gaps and lowers the icon together, and the stroke the squeeze took off
# is given straight back by an outward offset - so the lines keep the weight
# they had and only the air between them goes. Anything taller than the
# threshold has not been lowered yet, which is how a second run stands down.
FANNED_LOWER = 0.84
FANNED_LOWER_FROM = 14.0


def _fanned(name):
    def build():
        art = glyph(name)
        x0, y0, x1, y1 = art.bounds
        if y1 - y0 <= 12:
            return (art.scale(1, FANNED_STRETCH, about=(12, 12))
                       .grow(FANNED_GROW)), [], False
        if y1 - y0 > FANNED_LOWER_FROM:
            low = art.scale(1, FANNED_LOWER, about=(12, 12))
            return low.grow((art.mean_stroke() - low.mean_stroke()) / 2), [], False
        raise Restated("%s is already %.1f tall" % (name, y1 - y0))
    return build


for _name in ("book_fanned_24_regular", "book_fanned_24_filled"):
    RECIPES[_name] = _fanned(_name)


# --------------------------------------------------------------------------
# document_column: even air above, between and below the rows
# --------------------------------------------------------------------------
# The six rules were drawn 1.0 below the fold, 2.0 apart and 1.0 above the
# bottom edge: the first and last rows crowded the ink that bounds them while
# the middle ones floated. The air between the fold's lower arm and the page's
# lower edge is 10.5 units, and three 1.5-unit rules leave 6.0 of it, so every
# one of the four gaps is 1.5. The rules themselves are untouched stadiums; only
# their height moves, in the regular and in the filled alike.
COLUMN_ROWS_FROM = (11.0, 14.5, 18.0)
COLUMN_ROWS_TO = (11.5, 14.5, 17.5)


def _column_rows(name):
    def build():
        art = glyph(name)
        rows = [c for c in ic.contours(art) if 6.0 < c.area < 6.6]
        if len(rows) != 6:
            raise Restated("%s has %d rules, not the 6 this moves"
                           % (name, len(rows)))
        if min(r.bounds[1] for r in rows) > COLUMN_ROWS_TO[0] - 0.01:
            raise Restated("%s's rules are already evenly spaced" % name)
        ink = name.endswith("_regular")      # a rule is ink in one, a cut in the other
        old, new = Art(), Art()
        for r in rows:
            i = COLUMN_ROWS_FROM.index(round(r.bounds[1], 2))
            old = old | r
            new = new | r.translate(0, COLUMN_ROWS_TO[i] - COLUMN_ROWS_FROM[i])
        if ink:
            return (art - old) | new, [], False
        return (art | old) - new, [], False
    return build


for _name in ("document_column_24_regular", "document_column_24_filled"):
    RECIPES[_name] = _column_rows(_name)


# --------------------------------------------------------------------------
# booklet: a steadier line, 5% heavier
# --------------------------------------------------------------------------
# Both covers were traced by hand: the corners are chamfers of slightly
# different sizes and the edges carry kinks a few hundredths of a unit across,
# which at a 1.5-unit line read as a trembling outline. Smoothing irons them
# out, and the line is thickened 5%, as asked, by growing it half of that on
# each side. This edits its own source, so it stands down once the stroke has
# been raised.
BOOKLET_TOP = {"booklet_24_regular": 1.38, "booklet_empty_24_regular": 1.36}
BOOKLET_SMOOTH = 0.35
BOOKLET_GROW = 0.04


def _booklet_tidy(name):
    def build():
        art = glyph(name)
        # The test is where the top edge is: growing moves it up by the grow
        # distance, which a stroke measurement of a stroked outline cannot show.
        if art.bounds[1] < BOOKLET_TOP[name] - BOOKLET_GROW / 2:
            raise Restated("%s is already smoothed and thickened" % name)
        return art.smoothed(BOOKLET_SMOOTH).grow(BOOKLET_GROW), [], False
    return build


for _name in BOOKLET_TOP:
    RECIPES[_name] = _booklet_tidy(_name)


# --------------------------------------------------------------------------
# Filled twins that were simply missing
# --------------------------------------------------------------------------
# Icons that shipped with a regular and nothing to select with. Each filled one
# is the one rule in `inverted` applied to its regular, so it follows the
# regular from here on - the same as every other derived filled icon above.
# The rule adds a line outside the silhouette, and these drawings already reach
# the edge of the canvas box, so the result is brought back to the box as one
# uniform scale (as for the families that fill the canvas).
def _inverted_recipe(regular, fit=False):
    def build():
        solid, cuts = inverted(regular)
        x0, y0, x1, y1 = solid.bounds
        if fit and (min(x0, y0) < 0.5 or max(x1, y1) > 23.5):
            solid = sized(solid)
        return solid, cuts, False
    return build


# (`clock_add_24_filled` is not here any more: its regular now carries a ring
# badge, which is not the drawing the filled twin was inverted from, and the
# filled keeps its solid disc; its own recipe below redraws only the plus.)
for _base, _fit in [("booklet", False), ("booklet_empty", False),
                    ("dependent_library", True),
                    ("torah_scroll", True), ("megillah", True)]:
    RECIPES[_base + "_24_filled"] = _inverted_recipe(_base + "_24_regular", _fit)
    DEPENDS[_base + "_24_filled"] = _base + "_24_regular"


@recipe("megillah_24_regular")
def _megillah():
    """`torah_scroll` with its left roller taken away: the Scroll of Esther is
    rolled on one wooden roller (the etz chaim), at the right, and the parchment
    runs out to the left of it.

    The sheet keeps the Torah scroll's own drawing - its frame, its two columns
    of text - and gets the left edge the roller used to give it; the whole is
    then centred on the canvas."""
    art = glyph("torah_scroll_24_regular")
    # The sheet's left wall is the right wall of the left roller: it stands
    # between x 5.62 and 6.06, and the roller, with its rims, is everything to
    # the left of it.
    # (The rims of that roller reach a little past it, above and below the sheet.)
    sheet = (art - ic.rect(0, 0, 6.07, 24) - ic.rect(0, 0, 7.5, 5.9)
             - ic.rect(0, 18.6, 7.5, 24))
    top, bottom = 6.17, 18.30
    wall = ic.rect(5.62, top, 6.08, bottom)
    out = (sheet | wall).despeckle(0.5)
    # The two corners on the left are rounded: the corner is cut off and the
    # line goes round it as a quarter ring a little thicker than the wall.
    r, t, x = 1.7, 0.7, 5.62
    for y, up in ((top, True), (bottom, False)):
        cy = y + r if up else y - r
        disc = circle(x + r, cy, r)
        quad = (ic.rect(x - 0.01, y - 0.01, x + r, cy) if up
                else ic.rect(x - 0.01, cy, x + r, y + 0.01))
        out = (out - (quad - disc)) | ((disc - circle(x + r, cy, r - t)) & quad)
    out = out.despeckle(0.02)
    x0, _, x1, _ = out.bounds
    return out.translate(12 - (x0 + x1) / 2, 0), [], False


# --------------------------------------------------------------------------
# calendar_yahrzeit: a candle in front of a calendar
# --------------------------------------------------------------------------
# `inverted` takes the icon's largest contour as *the* silhouette, and this
# icon is two separate drawings - so it is applied to each of them in turn. The
# candle's own outline is closed and inverts as it is. The calendar's is not:
# the frame stops short where the candle stands in front of it, so there is no
# closed silhouette to invert, and one is built - the page's rectangle, with the
# candle's footprint cut out of it. The cut is deeper than the gap the regular
# draws, because the filled icon puts a line of its own outside each shape and
# the two lines have to leave the same air between them that the regular does.
#
# Two things are kept as the regular draws them rather than inverted: the
# binder rings (an inverted ring is a 0.6-unit sliver inside a 0.8-unit band,
# which is nothing at 24 px) and the slits through them. The nine date cells
# come out as plain white squares.
YOMA_PAGE = (7.6, 3.2, 23.8, 20.9)
YOMA_PAGE_CORNER = 1.6
YOMA_CUT = 1.9


@recipe("calendar_yahrzeit_24_filled")
def _yoma_filled():
    art = glyph("calendar_yahrzeit_24_regular")
    cl = ic.contours(art)
    frame, candle = cl[0], cl[1]
    slits = [c for c in cl if 1.3 < c.area < 1.5]
    cells = [c for c in cl if 6.0 < c.area < 8.0 and c.bounds[0] > 9]
    if len(slits) != 3 or len(cells) != 9:
        raise Restated("calendar_yahrzeit_24_regular no longer has the three "
                       "binder slits and nine date cells this reads (%d, %d)"
                       % (len(slits), len(cells)))
    page = round_rect(*YOMA_PAGE, YOMA_PAGE_CORNER) - candle.grow(YOMA_CUT)
    out = Art()
    for body in (page, candle):
        out = out | (body - art) | (body.deburr().grow(FILLED_EDGE) - body)
    for cell in cells:
        out = out - cell
    out = out | (frame & ic.rect(0, 0, 24, 4.0))
    for slit in slits:
        out = out - slit
    out = out.despeckle(SPECK).fill_holes(SPECK).prune(0.002)
    return sized(out), [], False


DEPENDS["calendar_yahrzeit_24_filled"] = "calendar_yahrzeit_24_regular"


# `text_continuous` is Fluent's, taken as Fluent draws it, and it is the
# left-to-right one: the indent chevron at the left, the rules flush right.
# The set's own drawing is its mirror image and is kept as `_rtl`.
for _v in ("regular", "filled"):
    def _text_continuous_ltr(v=_v):
        return use_fluent("text_continuous_24_" + v), [], False
    RECIPES["text_continuous_ltr_24_" + _v] = _text_continuous_ltr


# A list whose rows are text rules and letters. The filled variants of the other
# lists (`text_bullet_list`, `text_number_list`) keep every rule's length and
# take it from 1.5 to 2.0 units tall, and the marks beside them get a little
# heavier; that is all the weight a list gains, and it is what this does.
LIST_RULE_HEIGHT = 2.0
LIST_MARK_GROW = 0.25


@recipe("text_alef_bet_list_24_filled")
def _alef_bet_list_filled():
    art = glyph("text_alef_bet_list_24_regular")
    out = Art()
    for c in ic.contours(art):
        x0, y0, x1, y1 = c.bounds
        if x1 - x0 > 8:                       # a text rule
            cy = (y0 + y1) / 2
            out = out | round_rect(x0, cy - LIST_RULE_HEIGHT / 2, x1,
                                   cy + LIST_RULE_HEIGHT / 2,
                                   LIST_RULE_HEIGHT / 2)
        else:                                 # a letter
            out = out | c.grow(LIST_MARK_GROW)
    return out, [], False


DEPENDS["text_alef_bet_list_24_filled"] = "text_alef_bet_list_24_regular"


# `cross` was drawn with a 3.3-unit stroke - twice Fluent's 1.5 and heavier
# than any other regular in the set - and filed as `_regular`. That is a filled
# weight, so it moves to `_filled` untouched, and the regular is Fluent's own
# `dismiss` at the same extent (it is the same mark), which is what a regular
# cross is everywhere else.
ICON_X_BOX = (2.0, 2.0, 22.0, 22.0)


@recipe("cross_24_regular")
def _icon_x_regular():
    return use_fluent("dismiss_24_regular").fit(ICON_X_BOX), [], False


# --------------------------------------------------------------------------
# The letters: a solid `_filled` and an outlined `_regular`
# --------------------------------------------------------------------------
# Every letter icon was drawn as a solid body and filed as `_regular`, so the
# whole alef/beit/tet family had a "regular" that was a filled icon - and no
# filled twin to select. The solid drawings now live under `_filled`, exactly as
# they were, and the `_regular` is derived from them here.
#
# A solid letter turns into an outline one the way `alef_24_regular` is already
# drawn: the letter's own boundary, kept inside the shape so the silhouette (and
# with it the icon's size) does not move. Strokes thinner than two lines come
# through solid, which is right - the hairlines of a letter, a dot, a numeral
# stay readable instead of dissolving into a pair of parallel threads.
LETTER_LINE = 0.56

# The small things - the second letter of a pair, a numeral, a dot - carry a
# finer line than the letter they sit beside, or they read as heavy as it is
# while being a third of the size. Anything under SMALL_FRACTION of the icon's
# tallest shape is small, and anything small whose own strokes are thinner than
# SOLID_BELOW - or under SOLID_HEIGHT tall, a dot or a vowel mark - is simply
# left solid: outlining a 1.4-unit pen leaves a 0.4-unit slit, which is noise at
# every size this set is used at. What is outlined still has the slits too
# narrow to print filled in (SMALL_HOLE).
LETTER_LINE_SMALL = 0.46
SMALL_FRACTION = 0.75
SOLID_BELOW = 0.8
SOLID_HEIGHT = 4.0
SMALL_HOLE = 0.6

# How hard the ripples of a traced outline are ironed out before it is offset;
# see `Art.smoothed`.
LETTER_SMOOTH = 0.30

# A badge on an outlined letter is a ring with its mark drawn as ink inside it -
# the same pairing the book family uses (`book_add_24_regular`'s plus sits in an
# outlined circle, `book_add_24_filled`'s is knocked out of a solid one). The
# ring is a little heavier than the letter's own line because it carries the
# badge, the gap is what keeps the letter's foot from running into it, and the
# air is what keeps the mark off the ring.
BADGE_RING = 1.00
BADGE_RING_GAP = 0.55
BADGE_RING_AIR = 0.50

# Which recipe supplied the Fluent artwork a derived icon inherits, so that its
# provenance follows the icon it was derived from rather than resetting to
# "custom".
PROVENANCE_OF = {}


def _outline_shapes(art, tallest, solid=False):
    """Outline each separate shape of `art`, the line chosen by its size."""
    out = Art()
    for c in ic.contours(art.filled()):
        raw = art & c
        x0, y0, x1, y1 = raw.bounds
        shape = raw if (solid or y1 - y0 < SOLID_HEIGHT)             else raw.smoothed(LETTER_SMOOTH)
        small = (y1 - y0) < SMALL_FRACTION * tallest
        if solid or (small and (y1 - y0 < SOLID_HEIGHT
                                or shape.mean_stroke() < SOLID_BELOW)):
            out = out | shape
        elif small:
            out = out | shape.outlined(LETTER_LINE_SMALL, inside=True)                 .fill_holes(SMALL_HOLE)
        else:
            out = out | shape.outlined(LETTER_LINE, inside=True)
    return out


def letter_outline(art, over=None, solid_rest=False):
    """The outlined letter.

    `over` is a letter the rest of the drawing sits against - the big alef a
    small letter hides behind, the stem a numeral touches. It is outlined whole
    and everything else is outlined on its own and then cut by it, so the big
    letter keeps its complete boundary where the others meet it. Outlining the
    union instead is what used to cut the big alef's foot short.
    """
    x0, y0, x1, y1 = art.bounds
    tallest = max(c.bounds[3] - c.bounds[1] for c in ic.contours(art.filled()))
    if over is None:
        return _outline_shapes(art, tallest)
    over = over & art          # what of it the drawing actually keeps
    rest = art - over
    out = (_outline_shapes(over, tallest)
           | (_outline_shapes(rest.despeckle(0.3), tallest, solid_rest) - over))
    # Cutting one outline by another leaves zero-area slivers where they meet.
    return out.despeckle(0.05).prune(0.002)


def ring_badge(letter, disc, mark, air=None, clock=False):
    """An outlined `letter` carrying a ring badge: the letter is cut back from
    the disc by BADGE_RING_GAP, the disc becomes a ring, and `mark` - which the
    solid icon knocks out of its disc - is drawn as ink inside it, brought down
    to fit within the ring."""
    inner = disc.radius() - BADGE_RING
    ring = disc.outlined(BADGE_RING, inside=True)
    if clock:
        ink = clock_hands(inner).translate(*disc.centre)
    else:
        ink = mark.fit_radius(inner - (BADGE_RING_AIR if air is None else air),
                              about=disc.centre)
    return (letter_outline(letter) - disc.grow(BADGE_RING_GAP)) | ring | ink


def _split_badge(filled):
    """(letter, disc, mark) of a badged letter icon, from its solid source.

    The mark is whatever the source cuts out. The disc is the second solid when
    the source keeps it as its own path, and otherwise the canonical badge disc,
    which is what every composed alef badge is built on.
    """
    solids, cuts = ic.layers(filled)
    mark = Art()
    for c in cuts:
        mark = mark | c
    # The disc is the round one of the two. (It used to be the smaller, until the
    # disc grew past the letter's area.)
    disc = (min(solids, key=lambda s: abs(s.area - math.pi * s.radius() ** 2))
            if len(solids) == 2 else badge())
    return alef_solid(), disc, mark


# The letters that carry something drawn against them, and the letter it is
# drawn against.
LETTER_OVER = {
    "alef_1": "alef_24_filled", "alef_2": "alef_24_filled",
    "alef_3": "alef_24_filled", "alef_4": "alef_24_filled",
    "alef_5": "alef_24_filled", "alef_behind_alef": "alef_24_filled",
    "beit_behind_alef": "alef_24_filled", "tet_behind_tet": "tet_24_filled",
    "alef_niqqud_taamim": "alef_24_filled",
    "alef_punctuation": "alef_24_filled",
    "alef_niqqud": "alef_24_filled", "alef_writing": "alef_24_filled",
}


# A numeral is a mark on the letter, not a second letter: it stays solid at
# every size, so the three of them read as one set.
LETTER_SOLID_REST = ("alef_1", "alef_2", "alef_3", "alef_4", "alef_5")


def outline_recipe(filled, badged_letter=False, over=None, solid_rest=False,
                   air=None, art=None, clock=False):
    """`art`, when given, is the solid drawing to outline, taken in memory rather
    than read back from `filled`'s file: a numeral sits against the alef it is
    cut by, and a file that was just written carries the alef at a slightly
    different precision from the alef it is cut by, so the two edges almost
    coincide and the cut comes out in slivers."""
    def build():
        if badged_letter:
            letter, disc, mark = _split_badge(filled)
            return ring_badge(letter, disc, mark, air, clock), [], False
        solid = art() if art else glyph(filled)
        return (letter_outline(solid, _over_art(over, filled) if over else None,
                                solid_rest),
                [], False)
    return build


# The letter icons whose badge is a disc with a mark in it, and the ones that
# are only letters (a numeral, a second letter, a pen, a dot count as part of
# the letter and take the same outline).
LETTER_BADGED = (
    "alef_add", "alef_copy", "alef_crown", "alef_delete", "alef_eye",
    "alef_lips", "alef_lock", "alef_marker", "alef_scissors",
    "alef_eraser", "alef_exclamation", "alef_information", "alef_check",
    "alef_alef_badge", "alef_gematria",
)
LETTER_PLAIN = (
    "alef_1", "alef_2", "alef_3", "alef_4", "alef_5", "alef_alef",
    "alef_behind_alef",
    "alef_latin_a", "alef_near_alef", "alef_near_alef_rashi",
    "alef_near_alef_stam", "alef_rashi", "alef_stam", "alef_niqqud_taamim",
    "alef_punctuation", "alef_niqqud", "alef_writing", "beit",
    "beit_behind_alef", "beit_near_alef", "tet", "tet_behind_tet",
    "tet_near_tet", "tet_tet", "tet_latin_t", "vav_stam",
)

for _letter in LETTER_PLAIN + LETTER_BADGED:
    _filled, _regular = _letter + "_24_filled", _letter + "_24_regular"
    RECIPES[_regular] = outline_recipe(
        _filled, _letter in LETTER_BADGED, LETTER_OVER.get(_letter),
        _letter in LETTER_SOLID_REST,
        art=(lambda n=int(_letter[5]): alef_numeral(n))
        if _letter in LETTER_SOLID_REST else None)
    DEPENDS[_regular] = _filled
    PROVENANCE_OF[_regular] = _filled


# --------------------------------------------------------------------------
# New pairs: book_lines, document_text/_pdf/_upload, alef_4/_5, tet_latin_t,
# check
# --------------------------------------------------------------------------
def stripes(cx, cy, width, rows, height, pitch):
    """`rows` text rules, each a stadium `width` wide and `height` tall, `pitch`
    apart, the block centred on (cx, cy)."""
    top = cy - ((rows - 1) * pitch + height) / 2
    out = Art()
    for r in range(rows):
        y = top + r * pitch
        out = out | round_rect(cx - width / 2, y, cx + width / 2, y + height,
                               height / 2)
    return out


# `document_bullet_list`'s rules - 1.5 tall, 3.0 apart - without the dots, on the
# empty cover `book_empty` draws. Four of them, centred on the cover's own
# opening, so the text sits where the title does on the other book_* icons.
BOOK_LINES = dict(width=9.5, rows=4, height=1.5, pitch=3.0)


def _book_lines_rules():
    inner = ic.contours(glyph("book_empty_24_regular"))[1]
    cx, cy = inner.centre
    return stripes(cx, cy, **BOOK_LINES)


@recipe("book_lines_24_regular")
def _book_lines_r():
    return glyph("book_empty_24_regular") | _book_lines_rules(), [], False


@recipe("book_lines_24_filled")
def _book_lines_f():
    return glyph("book_empty_24_filled"), [_book_lines_rules()], True


# The letter band the H and the W of `document_html` / `document_word` stand in.
DOC_TEXT_Y = (11.06, 17.5)


def mark_t():
    """A T with the H's 1.33-unit stem and the same height, and round ends: the
    bar and the stem are stadiums, like every text rule in the set, so all
    three ends of the T are half circles."""
    y0, y1 = DOC_TEXT_Y
    w, t = 6.0, 1.33
    bar = round_rect(12 - w / 2, y0, 12 + w / 2, y0 + t, t / 2)
    stem = round_rect(12 - t / 2, y0, 12 + t / 2, y1, t / 2)
    return bar | stem


def mark_pdf():
    """book_pdf's three letters, centred on the band the W stands in. They are
    the white of its solid cover, so they are read as the cover minus its glyph
    - which also keeps the P's and the D's counters as ink islands.

    Set tall rather than wide: at 16 px the letters are what has to be told
    apart, and a word 10 units wide but 4 tall turns to a grey bar, while the
    same width stretched to the band's own 6.8 keeps three separate letters.
    The width stays inside the page's margin, and a little weight (0.1 a side)
    keeps the P's and D's counters from closing."""
    full = glyph("book_pdf_24_filled")
    letters = ic.contours(full)[0] - full
    w, h = 10.4, 6.8
    cy = sum(DOC_TEXT_Y) / 2
    box = (12 - w / 2, cy - h / 2, 12 + w / 2, cy + h / 2)
    return letters.fit(box, keep_aspect=False).grow(0.1)


def mark_upload():
    """`mark_download`'s arrow turned over: the shaft below, the head above."""
    arrow = Art.from_d("M10.5 16.5 V10.5 H7.5 L12 6 L16.5 10.5 H13.5 V16.5 Z")
    return arrow.fit(MARK_BOX)


def _document_pair(stem, mark):
    for filled in (False, True):
        def build(filled=filled):
            solid, cuts = document(mark(), filled=filled)
            return solid, cuts, False
        RECIPES["%s_24_%s" % (stem, "filled" if filled else "regular")] = build


_document_pair("document_text", mark_t)
_document_pair("document_pdf", mark_pdf)
_document_pair("document_upload", mark_upload)


# The numerals beside the alef in alef_1 ... alef_5, drawn here as paths: they
# are not recoverable from the icon files, where the numeral is merged into the
# letter. All five are cut from one font - Tinos, Google's Apache-2.0 twin of
# Times New Roman, regular weight, thickened to the letter's weight - by
# `tool/numerals_from_tinos.py`, which prints this table. They share a baseline
# and a column, so no two differ in design, size or weight; the table is
# regenerated by that script, not edited by hand.
NUMERALS = {
    # 1: x 19.75-22.85  y 11.95-19.25  mean stroke 0.74
    1: "M 21.786 18.554 L 22.719 18.677 Q 22.775 18.684 22.813 18.727 Q 22.85 18.769 22.85 18.826 L 22.85 19.1 Q 22.85 19.13 22.838 19.157 Q 22.827 19.185 22.806 19.206 Q 22.785 19.227 22.757 19.239 Q 22.73 19.25 22.7 19.25 L 19.9 19.25 Q 19.87 19.25 19.843 19.239 Q 19.815 19.227 19.794 19.206 Q 19.773 19.185 19.762 19.157 Q 19.75 19.13 19.75 19.1 L 19.75 18.826 Q 19.75 18.769 19.787 18.727 Q 19.825 18.684 19.881 18.677 L 20.818 18.554 L 20.818 13.259 L 19.98 13.659 Q 19.953 13.672 19.924 13.674 Q 19.894 13.675 19.866 13.665 Q 19.837 13.655 19.815 13.635 Q 19.793 13.615 19.78 13.588 Q 19.766 13.558 19.766 13.524 L 19.766 13.249 Q 19.766 13.175 19.825 13.13 L 21.343 11.98 Q 21.384 11.95 21.434 11.95 L 21.636 11.95 Q 21.666 11.95 21.693 11.961 Q 21.721 11.973 21.742 11.994 Q 21.763 12.015 21.774 12.043 Q 21.786 12.07 21.786 12.1 Z",
    # 2: x 19.56-23.04  y 11.93-19.25  mean stroke 0.76
    2: "M 22.894 19.25 L 19.706 19.25 Q 19.676 19.25 19.649 19.239 Q 19.621 19.227 19.6 19.206 Q 19.579 19.185 19.567 19.157 Q 19.556 19.13 19.556 19.1 L 19.556 18.339 Q 19.556 18.285 19.59 18.243 L 20.313 17.368 Q 21.003 16.561 21.324 16.067 Q 21.637 15.585 21.772 15.075 Q 21.909 14.56 21.909 13.891 Q 21.909 13.263 21.704 12.948 Q 21.52 12.664 21.081 12.664 Q 20.9 12.664 20.706 12.731 Q 20.542 12.788 20.411 12.875 L 20.285 13.661 Q 20.276 13.716 20.234 13.752 Q 20.192 13.788 20.137 13.788 L 19.881 13.788 Q 19.851 13.788 19.823 13.776 Q 19.796 13.765 19.775 13.744 Q 19.754 13.723 19.742 13.695 Q 19.731 13.668 19.731 13.638 L 19.731 12.302 Q 19.731 12.253 19.76 12.213 Q 19.789 12.174 19.836 12.159 Q 20.564 11.929 21.081 11.929 Q 22.001 11.929 22.475 12.452 Q 22.943 12.969 22.943 13.891 Q 22.943 14.495 22.767 15.033 Q 22.591 15.569 22.229 16.096 Q 21.875 16.614 21.061 17.537 Q 20.809 17.824 20.534 18.153 L 22.894 18.153 Q 22.924 18.153 22.951 18.164 Q 22.979 18.175 23 18.197 Q 23.021 18.218 23.033 18.245 Q 23.044 18.273 23.044 18.303 L 23.044 19.1 Q 23.044 19.13 23.033 19.157 Q 23.021 19.185 23 19.206 Q 22.979 19.227 22.951 19.239 Q 22.924 19.25 22.894 19.25 Z",
    # 3: x 19.51-23.09  y 11.93-19.35  mean stroke 0.75
    3: "M 23.093 17.21 Q 23.093 18.205 22.572 18.777 Q 22.046 19.354 21.098 19.354 Q 20.336 19.354 19.652 19.123 Q 19.608 19.108 19.58 19.07 Q 19.552 19.032 19.55 18.985 L 19.507 17.525 Q 19.507 17.495 19.517 17.468 Q 19.528 17.44 19.548 17.418 Q 19.569 17.396 19.596 17.384 Q 19.623 17.372 19.653 17.371 L 19.657 17.371 L 19.914 17.371 Q 19.968 17.371 20.01 17.406 Q 20.052 17.441 20.061 17.494 L 20.225 18.406 Q 20.35 18.485 20.56 18.547 Q 20.817 18.624 21.036 18.624 Q 21.572 18.624 21.819 18.309 Q 22.078 17.977 22.078 17.158 Q 22.078 16.525 21.84 16.211 Q 21.614 15.911 21.12 15.879 L 20.563 15.838 Q 20.504 15.833 20.464 15.79 Q 20.424 15.747 20.424 15.688 L 20.424 15.263 Q 20.424 15.205 20.463 15.162 Q 20.503 15.119 20.561 15.114 L 21.117 15.067 Q 21.482 15.042 21.651 14.774 Q 21.837 14.48 21.837 13.85 Q 21.837 13.199 21.638 12.92 Q 21.456 12.664 21.036 12.664 Q 20.854 12.664 20.652 12.732 Q 20.482 12.789 20.347 12.876 L 20.221 13.661 Q 20.212 13.716 20.17 13.752 Q 20.128 13.788 20.073 13.788 L 19.817 13.788 Q 19.787 13.788 19.759 13.776 Q 19.732 13.765 19.711 13.744 Q 19.689 13.723 19.678 13.695 Q 19.667 13.668 19.667 13.638 L 19.667 12.302 Q 19.667 12.254 19.694 12.215 Q 19.722 12.176 19.767 12.16 Q 20.164 12.021 20.457 11.975 Q 20.749 11.929 21.036 11.929 Q 22.856 11.929 22.856 13.788 Q 22.856 14.555 22.532 15.02 Q 22.345 15.288 22.074 15.442 Q 22.485 15.601 22.727 15.915 Q 23.093 16.388 23.093 17.21 Z",
    # 4: x 19.30-23.30  y 11.97-19.25  mean stroke 0.82
    4: "M 22.592 17.723 L 22.592 19.1 Q 22.592 19.13 22.58 19.157 Q 22.569 19.185 22.548 19.206 Q 22.527 19.227 22.499 19.239 Q 22.471 19.25 22.442 19.25 L 21.774 19.25 Q 21.744 19.25 21.716 19.239 Q 21.689 19.227 21.668 19.206 Q 21.647 19.185 21.635 19.157 Q 21.624 19.13 21.624 19.1 L 21.624 17.723 L 19.452 17.723 Q 19.422 17.723 19.394 17.711 Q 19.367 17.7 19.346 17.679 Q 19.324 17.658 19.313 17.63 Q 19.302 17.602 19.302 17.573 L 19.302 16.884 Q 19.302 16.846 19.319 16.813 L 21.863 12.05 Q 21.905 11.971 21.995 11.971 L 22.442 11.971 Q 22.471 11.971 22.499 11.982 Q 22.527 11.994 22.548 12.015 Q 22.569 12.036 22.58 12.063 Q 22.592 12.091 22.592 12.121 L 22.592 16.682 L 23.148 16.682 Q 23.178 16.682 23.206 16.694 Q 23.233 16.705 23.254 16.726 Q 23.276 16.747 23.287 16.775 Q 23.298 16.802 23.298 16.832 L 23.298 17.573 Q 23.298 17.602 23.287 17.63 Q 23.276 17.658 23.254 17.679 Q 23.233 17.7 23.206 17.711 Q 23.178 17.723 23.148 17.723 Z M 21.624 13.901 L 20.14 16.682 L 21.624 16.682 Z",
    # 5: x 19.55-23.05  y 12.01-19.35  mean stroke 0.73
    5: "M 21.119 14.891 Q 22.087 14.891 22.573 15.433 Q 23.052 15.967 23.052 17.034 Q 23.052 18.135 22.538 18.739 Q 22.016 19.354 21.057 19.354 Q 20.292 19.354 19.687 19.121 Q 19.645 19.105 19.619 19.068 Q 19.592 19.031 19.591 18.985 L 19.548 17.525 Q 19.547 17.495 19.558 17.468 Q 19.569 17.44 19.589 17.418 Q 19.61 17.396 19.637 17.384 Q 19.664 17.372 19.694 17.371 L 19.698 17.371 L 19.954 17.371 Q 20.009 17.371 20.051 17.406 Q 20.093 17.441 20.102 17.494 L 20.266 18.406 Q 20.402 18.494 20.585 18.554 Q 20.801 18.624 20.995 18.624 Q 21.534 18.624 21.778 18.298 Q 22.037 17.952 22.037 17.086 Q 22.037 16.471 21.923 16.168 Q 21.818 15.89 21.593 15.761 Q 21.355 15.626 20.937 15.626 Q 20.61 15.626 20.298 15.741 Q 20.272 15.75 20.246 15.75 L 19.873 15.75 Q 19.843 15.75 19.816 15.739 Q 19.788 15.727 19.767 15.706 Q 19.746 15.685 19.734 15.657 Q 19.723 15.63 19.723 15.6 L 19.723 12.157 Q 19.723 12.127 19.734 12.1 Q 19.746 12.072 19.767 12.051 Q 19.788 12.03 19.816 12.018 Q 19.843 12.007 19.873 12.007 L 22.513 12.007 Q 22.543 12.007 22.571 12.018 Q 22.598 12.03 22.62 12.051 Q 22.641 12.072 22.652 12.1 Q 22.663 12.127 22.663 12.157 L 22.663 12.949 Q 22.663 12.979 22.652 13.007 Q 22.641 13.034 22.62 13.055 Q 22.598 13.076 22.571 13.088 Q 22.543 13.099 22.513 13.099 L 20.372 13.099 L 20.372 14.971 Q 20.728 14.891 21.119 14.891 Z",
}


# The white left between a numeral and the alef's foot, which it stands beside.
NUMERAL_GAP = 0.3


def alef_numeral(n):
    numeral = Art.from_d(NUMERALS[n])
    return (alef_solid() - numeral.grow(NUMERAL_GAP)) | numeral


def _alef_numeral_recipe(n):
    return lambda: (alef_numeral(n), [], False)


for _n in NUMERALS:
    RECIPES["alef_%d_24_filled" % _n] = _alef_numeral_recipe(_n)


def latin_t():
    """A sans capital T at the A's proportions and weight (2.06 mean stroke)."""
    w, h, t, st = 13.0, 15.0, 2.1, 2.3
    return (round_rect(0, 0, w, t, t / 2)
            | round_rect((w - st) / 2, 0, (w + st) / 2, h, st / 2))


@recipe("tet_latin_t_24_filled")
def _tet_latin_t():
    """The tet facing a Latin T - `alef_latin_a` for the other letter."""
    return pair(glyph("tet_24_filled"), latin_t()), [], False


# The filled magnifier is derived from the regular one, so it inherits the
# Fluent tick the regular one drew on.
PROVENANCE_OF["search_check_24_filled"] = "search_check_24_regular"


# A tick at the stroke weights `cross` already carries: its regular and filled
# mean strokes are read from the two icons rather than restated, so the pair
# follows them. The tick is Fluent's, fitted so that once the weight is put back
# it still fills the same box the cross does.
def _check(target):
    base = use_fluent("checkmark_24_regular")
    g = 0.0
    for _ in range(3):
        x0, y0, x1, y1 = ICON_X_BOX
        art = base.fit((x0 + g, y0 + g, x1 - g, y1 - g))
        g = max(0.0, (target - art.mean_stroke()) / 2)
    return art.grow(g)


@recipe("check_24_regular")
def _check_regular():
    return _check(glyph("cross_24_regular").mean_stroke()), [], False


@recipe("check_24_filled")
def _check_filled():
    return _check(glyph("cross_24_filled").mean_stroke()), [], False


# --------------------------------------------------------------------------
# Round 1: a Fluent mark on the book cover / the document page
# --------------------------------------------------------------------------
# The same two templates the set already uses for a centred mark -
# `_book_marked` (book_download, book_exclamation) and `document` (document_alef,
# document_upload) - carrying a Fluent mark instead of a drawn one. Fluent's own
# filled style is the source, as it is for the badges: the regular style is a
# 1.5-unit outline and an outline reduced to this size is a ring too fine to
# print. The mark is fitted into the block the existing marks occupy, and its
# stroke is put back to the cover's weight after scaling.
MARK_WEIGHT = 1.45

# short name -> Fluent base name (always read from the `_24_filled` font)
ROUND1_MARKS = {
    "checkmark": "checkmark",
    "bookmark": "bookmark",
    "edit": "edit",
    "delete": "delete",
    "dismiss": "dismiss",
    "copy": "copy",
    "settings": "settings",
    "lock": "lock_closed",
    "pin": "pin",
    "history": "history",
    "save": "save",
    "link": "link",
    "clock": "clock",
    "eye": "eye",
    "note": "note",
    "progress": "data_pie",
    "cloud": "cloud",
}

# Per-mark fitting boxes where the default block does not suit a mark's shape.
# The chain sits in a wider, shorter band than the square-ish marks, so it can be
# larger without touching the page's margin (interior x 5.5 to 18.5).
ROUND1_BOX = {"link": (6.6, 9.5, 17.4, 18.5),
              # Tall and narrow like the "!": the whole height of the block.
              "question": (8.2, 5.6, 15.8, 17.2),
              "tzurat_hadaf": (6.3, 10.1, 17.7, 19.1),
              # An eye is wider than it is tall, like the chain.
              "eye": (6.6, 7.3, 17.4, 15.5)}
# A thin chain closes its own gaps when it is thickened at this size, so it
# keeps closer to Fluent's own weight.
ROUND1_WEIGHT = {"link": 0.95}
# How far the eye on a book reaches: as wide as the chain, which has the same box.
EYE_BOOK_REACH = 5.9
ROUND1_TURN = {}


def _page_layout_mark(box):
    """The set's own page of the Talmud - the drawing of
    `book_open_tzurat_hadaf_24_filled`: a square of text with the commentaries
    wrapped round it on both sides - fitted to `box`."""
    return glyph("book_open_tzurat_hadaf_24_filled").fit(box)


ROUND_ARROW_LINE = 1.25


def _round_arrow_mark(short, box):
    """The circling arrow of `refresh` and `history`, drawn rather than fitted:
    thickening Fluent's own at this size runs the head into the ring and blurs
    both. A ring with a gap and a barbed head at the end of the arc, in plain
    circle and polygon booleans; `history` turns the other way and has clock
    hands inside."""
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    big, t = 4.3, ROUND_ARROW_LINE
    mid = big - t / 2
    start, sweep = -25.0, 285.0
    end = start + sweep

    def pt(angle, radius):
        a = math.radians(angle)
        return (cx + radius * math.cos(a), cy + radius * math.sin(a))

    ring = circle(cx, cy, big) - circle(cx, cy, big - t)
    far = big * 3
    gap = polygon([(cx, cy), pt(end, far), pt((end + start + 360) / 2, far),
                   pt(start + 360, far)])
    a = math.radians(end)
    tx, ty = -math.sin(a), math.cos(a)          # clockwise, along the arc
    nx, ny = math.cos(a), math.sin(a)           # outwards
    px, py = pt(end, mid)
    half, length = t / 2 + 0.95, 2.2
    head = polygon([(px - tx * 0.4 + nx * half, py - ty * 0.4 + ny * half),
                    (px - tx * 0.4 - nx * half, py - ty * 0.4 - ny * half),
                    (px + tx * length, py + ty * length)])
    art = (ring - gap) | head
    if short == "refresh":
        return art
    art = art.scale(-1, 1, about=(cx, cy))
    hands = (round_rect(cx - 0.6, cy - 1.6, cx + 0.6, cy + 0.6, 0.6)
             | round_rect(cx - 0.6, cy - 0.6, cx + 1.7, cy + 0.6, 0.6))
    return art | hands


# The clock on the page, 15% larger than the block the other marks fit.
DOCUMENT_CLOCK_SCALE = 1.15


def fluent_mark(short, box):
    """Fluent's `short` mark, fitted to `box`, with the cover's stroke weight."""
    box = ROUND1_BOX.get(short, box)
    if short == "lock":
        # The padlock the alef badges carry, not Fluent's, so every lock in the
        # set is one drawing.
        return sym_lock().fit(box).scale(0.8, about=((box[0] + box[2]) / 2,
                                                     (box[1] + box[3]) / 2))
    if short == "info":
        # The set's own "i" (as on the badges), not Fluent's disc with an "i" cut
        # in it, which at this size is a blob with a hairline.
        return sym_information(4.4).centred_on((box[0] + box[2]) / 2,
                                               (box[1] + box[3]) / 2)
    if short == "clock":
        # The set's own clock face, hands cut out of it, as in every badge.
        r = min(box[2] - box[0], box[3] - box[1]) / 2 * DOCUMENT_CLOCK_SCALE
        return clock_face(r).translate((box[0] + box[2]) / 2,
                                       (box[1] + box[3]) / 2)
    if short == "tzurat_hadaf":
        return _page_layout_mark(box)
    if short == "eye":
        # The eye `alef_eye` carries - lid and pupil drawn apart, which a plain
        # fit and thickening of Fluent's closes into one blob.
        return sym_eye(EYE_BOOK_REACH).centred_on((box[0] + box[2]) / 2,
                                                  (box[1] + box[3]) / 2)
    if short in ("refresh", "history"):
        return _round_arrow_mark(short, box)
    if short == "question":
        # The "?" alone - the hole of Fluent's disc - as tall as the block
        # `book_exclamation`'s mark stands in, not a small "?" inside a disc.
        art = use_fluent("question_circle_24_filled").holes().fit(box)
        have = art.mean_stroke()
        if have and have < MARK_WEIGHT:
            art = art.grow((MARK_WEIGHT - have) / 2)
        return art.fill_holes(BADGE_MIN_HOLE)
    weight = ROUND1_WEIGHT.get(short, MARK_WEIGHT)
    art = use_fluent("%s_24_filled" % ROUND1_MARKS[short])
    if short in ROUND1_TURN:
        art = art.rotate(ROUND1_TURN[short])
    art = art.fit(box)
    have = art.mean_stroke()
    if have and have < weight:
        art = art.grow((weight - have) / 2)
    return art.fill_holes(BADGE_MIN_HOLE)


def _round1_book(short, filled):
    def build():
        solid, cuts = _book_marked(fluent_mark(short, BOOK_MARK_BLOCK), filled)
        return solid, cuts, filled
    return build


def otzaria_links_mark(box):
    """The set's own two-link chain (`links`), on the page like any other mark.
    It is drawn at 24 px with a 2-unit line, so at mark size the line is put
    back to the weight Fluent's chain carries here."""
    art = glyph("links_24_regular").fit(box)
    have = art.mean_stroke()
    if have and have < ROUND1_WEIGHT["link"]:
        art = art.grow((ROUND1_WEIGHT["link"] - have) / 2)
    return art


def _round1_document(short, filled):
    def build():
        mark = (otzaria_links_mark(ROUND1_BOX["link"]) if short == "links"
                else fluent_mark(short, MARK_BOX))
        if short == "clock" and filled:
            # Knocked out of the solid page: the hands alone, white on black.
            x0, y0, x1, y1 = MARK_BOX
            r = min(x1 - x0, y1 - y0) / 2 * DOCUMENT_CLOCK_SCALE
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            # As in the regular: a black disc with white hands on the page. The
            # page is solid, so the disc is parted from it by a white ring.
            solid = ((page_filled() - circle(cx, cy, r + 0.8))
                     | (circle(cx, cy, r) - clock_hands(r).translate(cx, cy)))
            return solid, [], False
        solid, cuts = document(mark, filled)
        return solid, cuts, False
    return build


ROUND1_BOOKS = {"book_checkmark": "checkmark", "book_bookmark": "bookmark",
                "book_edit": "edit", "book_delete": "delete",
                "book_dismiss": "dismiss", "book_copy": "copy",
                "book_settings": "settings", "book_lock": "lock",
                "book_pin": "pin", "book_history": "history",
                "book_eye": "eye", "book_note": "note",
                "book_progress": "progress", "book_cloud": "cloud"}
ROUND1_DOCUMENTS = {"document_checkmark": "checkmark", "document_edit": "edit",
                    "document_save": "save", "document_copy": "copy",
                    "document_lock": "lock", "document_link": "link",
                    "document_links": "links",
                    "document_clock": "clock",
                    "document_tzurat_hadaf": "tzurat_hadaf"}

for _stem, _short in ROUND1_BOOKS.items():
    for _filled in (False, True):
        RECIPES["%s_24_%s" % (_stem, "filled" if _filled else "regular")] = \
            _round1_book(_short, _filled)
for _stem, _short in ROUND1_DOCUMENTS.items():
    for _filled in (False, True):
        RECIPES["%s_24_%s" % (_stem, "filled" if _filled else "regular")] = \
            _round1_document(_short, _filled)


# Fluent draws these with the panel / the binding on the left. In a right-to-left
# layout the panel is on the right, and Fluent has no right-hand twin of
# `panel_left_expand` / `panel_left_text`, so they are Fluent's own drawing turned
# over about the canvas centre. Nothing in them is text or a numeral, so the
# mirror does not reverse anything that must not be reversed.
def restyled_plus(art):
    """`art` with Fluent's plus - the small cross-shaped hole in its badge disc,
    1.0 thick with square ends - replaced by the set's own, in the same place
    and at the same reach."""
    out = art
    for h in ic.contours(art.holes()):
        x0, y0, x1, y1 = h.bounds
        w = x1 - x0
        if 6.5 < w < 7.5 and abs(w - (y1 - y0)) < 0.2 and h.area < 14:
            out = (out | h) - plus_mark(w / 2).centred_on((x0 + x1) / 2,
                                                          (y0 + y1) / 2)
    return out


def _mirrored(source, filled, plus=False):
    def build():
        art = use_fluent("%s_24_%s" % (source, "filled" if filled else "regular"))
        if plus:
            art = restyled_plus(art)
        return art.scale(-1, 1, about=(12, 0)), [], False
    return build


for _stem, _source in (("panel_right_expand", "panel_left_expand"),
                       ("panel_right_contract", "panel_left_contract"),
                       ("panel_right_text", "panel_left_text"),
                       ("notebook", "notebook")):
    for _filled in (False, True):
        RECIPES["%s_24_%s" % (_stem, "filled" if _filled else "regular")] = \
            _mirrored(_source, _filled)


# --------------------------------------------------------------------------
# Round 2
# --------------------------------------------------------------------------
# More Fluent marks for the badge machinery above (`symbol` reads FLUENT_SYMBOLS).
FLUENT_SYMBOLS.update({
    "edit": ("edit_24_filled", 0),
    "search": ("search_24_filled", 0),
    "star": ("star_24_filled", 0),
    "settings": ("settings_24_filled", 0),
    "refresh": ("arrow_clockwise_24_filled", 0),
})

# Fluent text icons drawn for a left-to-right page: the paragraph, the bullets
# or the tree start on the left. Fluent has no right-to-left twin of these four,
# so each is Fluent's own drawing turned over about the canvas centre.
for _stem in ("text_first_line", "text_hanging", "text_bullet_list_tree",
              "text_bullet_list_square"):
    for _filled in (False, True):
        RECIPES["%s_24_%s" % (_stem, "filled" if _filled else "regular")] =             _mirrored(_stem, _filled)


# alef_* and link_* with a new badge: the same disc and placement as the rest of
# each family, only the mark differs.
for _kind, _stem in (("edit", "alef_edit"), ("search", "alef_search"),
                     ("settings", "alef_settings")):
    _f, _r = _stem + "_24_filled", _stem + "_24_regular"
    RECIPES[_f] = alef_badge(_kind)
    RECIPES[_r] = outline_recipe(_f, True)
    DEPENDS[_r] = _f
    PROVENANCE_OF[_r] = _f

for _kind, _stem in (("lock", "link_lock"), ("edit", "link_edit"),
                     ("search", "link_search"), ("star", "link_star")):
    RECIPES[_stem + "_24_regular"] = link_badge(_kind)
    RECIPES[_stem + "_24_filled"] = link_badge(_kind, True)


# search_in_*: the shared ring with a new content mark in the lens. The ring and
# the filled derivation are the family's own; only the content is new.
SEARCH_IN_REACH = 4.9
SEARCH_IN_WEIGHT = 1.35


def _fitted(art, reach, weight):
    art = art.fit_radius(reach)
    have = art.mean_stroke()
    if have and have < weight:
        art = art.grow((weight - have) / 2)
    return art.fill_holes(BADGE_MIN_HOLE)


# Marks made of fine lines close up when thickened to the default weight.
SEARCH_IN_WEIGHT_OF = {"search_in_history": 0.9, "search_in_commentary": 0.85}
SEARCH_IN_REACH_OF = {"search_in_history": 5.4, "search_in_commentary": 5.4}

SEARCH_IN_CONTENT = {
    "search_in_bookmarks": lambda: use_fluent("bookmark_24_filled"),
    "search_in_notes": lambda: use_fluent("note_24_filled"),
    "search_in_links": lambda: glyph("links_24_regular"),
    "search_in_history": lambda: use_fluent("history_24_filled"),
    "search_in_commentary": lambda: glyph("book_open_medium_24_regular"),
}


def _search_in_new(stem):
    def build():
        outer, lens = search_ring()
        content = _fitted(SEARCH_IN_CONTENT[stem](),
                          SEARCH_IN_REACH_OF.get(stem, SEARCH_IN_REACH),
                          SEARCH_IN_WEIGHT_OF.get(stem, SEARCH_IN_WEIGHT)
                          ).centred_on(*SEARCH_CENTRE)
        return (outer - lens) | content, [], False
    return build


for _stem in SEARCH_IN_CONTENT:
    _r, _f = _stem + "_24_regular", _stem + "_24_filled"
    RECIPES[_r] = _search_in_new(_stem)
    DEPENDS[_f] = _r

    def _search_in_filled(base=_r):
        solid, cuts = inverted_search(base)
        return sized(solid), cuts, False
    RECIPES[_f] = _search_in_filled


# --------------------------------------------------------------------------
# search_*: the ways of searching - a small drawing in the lens
# --------------------------------------------------------------------------
# `search_in_X` is "search inside X", and the drawing in the lens is X. These are
# the modes of a search (a pattern, an approximate match, near words, whole words,
# word forms, vowels, accents, gematria, alternatives, a reference), and the
# drawing is the symbol that says it. They are drawn at the size they are used,
# in a lens whose room is about 5 units out from its centre, with a line 1.3
# thick - what `search_in_*` content is brought to - so none is rescaled.
MODE_W = 1.3


def _bar(x0, x1, y, h=MODE_W):
    return round_rect(x0, y - h / 2, x1, y + h / 2, h / 2)


def _arrow_head(tip, direction, size=1.5):
    """Two strokes meeting at `tip`, opening backwards along `direction`."""
    tx, ty = tip
    dx, dy = direction
    px, py = -dy, dx
    return ic.stroke_line([(tx - dx * size + px * size, ty - dy * size + py * size),
                           (tx, ty),
                           (tx - dx * size - px * size, ty - dy * size - py * size)],
                          MODE_W)


def _mode_regex():
    star = Art()
    for deg in (90, 30, 150):
        a = math.radians(deg)
        dx, dy = math.cos(a) * 2.6, math.sin(a) * 2.6
        star = star | ic.stroke_line([(1.7 - dx, -0.9 - dy), (1.7 + dx, -0.9 + dy)],
                                     MODE_W)
    return star | circle(-3.3, 2.0, 1.0)


def _mode_fuzzy():
    return ic.curve([(-4.2, 0.7), (-3.5, -2.0), (-1.3, -2.0), (0, 0),
                     (1.3, 2.0), (3.5, 2.0), (4.2, -0.7)], MODE_W * 1.1)


def _mode_proximity():
    words = _bar(-4.8, -1.2, -2.6, 1.5) | _bar(1.2, 4.8, -2.6, 1.5)
    arrow = (ic.stroke_line([(-3.8, 2.0), (3.8, 2.0)], MODE_W)
             | _arrow_head((-3.8, 2.0), (-1, 0), 1.7)
             | _arrow_head((3.8, 2.0), (1, 0), 1.7))
    return words | arrow


def _mode_whole_word():
    left = ic.stroke_line([(-2.7, -3.3), (-4.2, -3.3), (-4.2, 3.3), (-2.7, 3.3)],
                          MODE_W)
    right = ic.stroke_line([(2.7, -3.3), (4.2, -3.3), (4.2, 3.3), (2.7, 3.3)],
                           MODE_W)
    return left | right | _bar(-2.0, 2.0, 0, 1.5)


def _mode_word_forms():
    letter = alef_solid().fit((-2.8, -3.9, 2.8, 3.9))
    return (letter | ic.stroke_line([(-5.2, 0), (-3.9, 0)], MODE_W)
            | ic.stroke_line([(3.9, 0), (5.2, 0)], MODE_W))


def _mode_niqqud():
    # The qamats is a small T under the letter, clear of the alef's foot.
    letter = alef_solid().fit((-2.5, -5.0, 2.5, 0.7))
    qamats = (_bar(-1.2, 1.2, 1.9, 0.95)
              | round_rect(-0.475, 2.0, 0.475, 3.9, 0.475))
    return letter | qamats


def _mode_taamim():
    letter = alef_solid().fit((-2.9, -4.9, 2.9, 1.9))
    etnachta = ic.stroke_line([(-1.6, 5.0), (0, 3.0), (1.6, 5.0)], MODE_W)
    return letter | etnachta


def _mode_gematria():
    lines = Art()
    for v in (-1.35, 1.35):
        lines = (lines | ic.stroke_line([(v, -3.5), (v, 3.5)], MODE_W)
                 | ic.stroke_line([(-3.5, v), (3.5, v)], MODE_W))
    return lines


def _mode_synonyms():
    top = (ic.stroke_line([(-3.9, -1.6), (3.9, -1.6)], MODE_W)
           | _arrow_head((3.9, -1.6), (1, 0)))
    bottom = (ic.stroke_line([(3.9, 1.6), (-3.9, 1.6)], MODE_W)
              | _arrow_head((-3.9, 1.6), (-1, 0)))
    return top | bottom


def _mode_reference():
    return (_bar(-4.7, -1.8, 0) | _bar(1.8, 4.7, 0)
            | circle(0, -1.3, 0.85) | circle(0, 1.3, 0.85))


SEARCH_MODES = {
    "search_regex": _mode_regex, "search_fuzzy": _mode_fuzzy,
    "search_proximity": _mode_proximity, "search_whole_word": _mode_whole_word,
    "search_word_forms": _mode_word_forms, "search_niqqud": _mode_niqqud,
    "search_taamim": _mode_taamim, "search_gematria": _mode_gematria,
    "search_synonyms": _mode_synonyms, "search_reference": _mode_reference,
}


def _search_mode_new(stem):
    def build():
        outer, lens = search_ring()
        content = SEARCH_MODES[stem]().centred_on(*SEARCH_CENTRE)
        return (outer - lens) | content, [], False
    return build


for _stem in SEARCH_MODES:
    _r, _f = _stem + "_24_regular", _stem + "_24_filled"
    RECIPES[_r] = _search_mode_new(_stem)
    DEPENDS[_f] = _r

    def _search_mode_filled(base=_r):
        solid, cuts = inverted_search(base)
        return sized(solid), cuts, False
    RECIPES[_f] = _search_mode_filled


# calendar_alef: the set's calendar with the five dots of its grid replaced by
# an alef, placed the way `document_alef` places it on its page.
CALENDAR_MARK_BOX = (8.0, 9.7, 16.0, 18.5)


def _calendar_alef(filled, make_mark=None):
    def build():
        mark = (make_mark() if make_mark
                else alef_solid().fit(CALENDAR_MARK_BOX))
        if filled:
            cs = ic.contours(part("calendar_24_filled", 0))
            return cs[0] | cs[1], [mark], True
        cs = ic.contours(part("calendar_24_regular", 0))
        dots = Art()
        for c in cs[3:]:
            dots = dots | c
        return (glyph("calendar_24_regular") - dots) | mark, [], False
    return build


RECIPES["calendar_alef_24_regular"] = _calendar_alef(False)
RECIPES["calendar_alef_24_filled"] = _calendar_alef(True)


# --------------------------------------------------------------------------
# Judaica: drawn from simple shapes, the `_regular` a line and the `_filled`
# solid. Every outline is a difference of two shapes (the drawing and a smaller
# copy of it), never a stroker's offset, so it is the same on every platform.
# --------------------------------------------------------------------------
JUDAICA_LINE = 1.5


def _star_points(cx, cy, outer, inner, n, turn=-90.0):
    pts = []
    for i in range(2 * n):
        r = outer if i % 2 == 0 else inner
        a = math.radians(turn + i * 180.0 / n)
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def _chanukiah(filled):
    """Nine candles on a bowl: the shamash, a little taller, in the middle.

    The bowl is the lower half of an ellipse, its two ends joined across by the
    candle rail, so the candles stand on one line; the stem and the foot are the
    same strokes the bowl is. Every round end is a round_rect, which makes the
    drawing the same on every platform."""
    def build():
        w = 1.4 + (0.3 if filled else 0.0)
        rail = 10.0
        cw = 1.25 + (0.15 if filled else 0.0)
        left, right = 2.4, 21.6
        bowl = (ic.ellipse(12, rail, 9.6, 8.2)
                - ic.ellipse(12, rail, 9.6 - w, 8.2 - w)) & ic.rect(0, rail, 24, 24)
        art = (bowl
               | round_rect(left, rail - w / 2, right, rail + w / 2, w / 2)
               | round_rect(12 - w / 2, rail + 6.5, 12 + w / 2, 20.6, w / 2)
               | round_rect(6.6, 20.6 - w / 2, 17.4, 20.6 + w / 2, w / 2))
        for i in range(9):
            x = left + cw / 2 + i * (right - left - cw) / 8
            top = 2.4 if i == 4 else 4.6
            art = art | round_rect(x - cw / 2, top, x + cw / 2, rail, cw / 2)
        return sized(art), [], False
    return build


RECIPES["chanukiah_24_regular"] = _chanukiah(False)
RECIPES["chanukiah_24_filled"] = _chanukiah(True)


def _shofar_chain(shrink):
    """A horn: a chain of circles that swell from a narrow mouthpiece to the
    bell along a curve. With `shrink` each circle gives up that much radius, so
    the union is exactly the horn's inner edge. Returns the chain and `band`,
    which makes a strip across the horn `a` to `b` along its end (0 at the
    bell's rim, negative inside it)."""
    p0, p1, p2, p3 = (3.6, 14.6), (6.5, 22.5), (16.5, 19.5), (19.2, 8.6)
    art = Art()
    n = 90
    for i in range(n + 1):
        t = 1.12 * i / n
        a, b, c, d = (1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3
        x = a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0]
        y = a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1]
        r = 1.1 + 3.1 * min(t, 1.0) - shrink
        if r > 0.2:
            art = art | circle(x, y, r)
    tx, ty = p3[0] - p2[0], p3[1] - p2[1]
    m = math.hypot(tx, ty)
    tx, ty = tx / m, ty / m
    nx, ny = -ty, tx
    cx, cy = p3[0], p3[1]

    def band(a, b):
        return polygon([(cx + nx * 12 + tx * a, cy + ny * 12 + ty * a),
                        (cx - nx * 12 + tx * a, cy - ny * 12 + ty * a),
                        (cx - nx * 12 + tx * b, cy - ny * 12 + ty * b),
                        (cx + nx * 12 + tx * b, cy + ny * 12 + ty * b)])
    return art, band


RIM = (-3.1, -2.2)


def _shofar(filled):
    """The bell is cut square across its end, so it is an opening and not a
    ball, and banded a little inside it. The `_regular` is closed all round: its
    inside stops a line's width short of the rim, and the band is ink across it."""
    def build():
        horn, band = _shofar_chain(0)
        if filled:
            return sized(horn - band(0, 12) - band(*RIM)), [], False
        inner, _ = _shofar_chain(JUDAICA_LINE)
        hole = inner - band(-JUDAICA_LINE, 12) - band(*RIM)
        return sized((horn - band(0, 12)) - hole), [], False
    return build


RECIPES["shofar_24_regular"] = _shofar(False)
RECIPES["shofar_24_filled"] = _shofar(True)


def _stars_tzeis(filled):
    def build():
        art = Art()
        for cx, cy, r in ((8.2, 15.4, 6.6), (17.2, 7.6, 4.6),
                          (17.6, 17.8, 3.4)):
            star = polygon(_star_points(cx, cy, r, r * 0.42, 5))
            if filled:
                art = art | star
            else:
                # The five-point star's inner vertices sit 0.42 out, and its
                # edges 0.31 - shrunk about the centre to leave a line.
                k = max(0.0, 1 - JUDAICA_LINE * (0.75 if r < 4 else 1.0)
                        / (r * 0.31 * 2.2))
                art = art | (star - star.scale(k, about=(cx, cy)))
        return art, [], False
    return build


RECIPES["stars_tzeis_24_regular"] = _stars_tzeis(False)
RECIPES["stars_tzeis_24_filled"] = _stars_tzeis(True)


def _shabbat_candles():
    """Two candles with a flame each, in the calendar's mark box."""
    x0, y0, x1, y1 = CALENDAR_MARK_BOX
    out = Art()
    for cx in (x0 + 2.2, x1 - 2.2):
        flame = circle(cx, y0 + 2.4, 0.85) | polygon(
            [(cx - 0.8, y0 + 2.2), (cx, y0 - 0.3), (cx + 0.8, y0 + 2.2)])
        out = (out | round_rect(cx - 1.0, y0 + 4.2, cx + 1.0, y1, 0.4)
               | flame)
    return out


RECIPES["calendar_shabbat_24_regular"] = _calendar_alef(False, _shabbat_candles)
RECIPES["calendar_shabbat_24_filled"] = _calendar_alef(True, _shabbat_candles)


def _inset_convex(points, d):
    """The convex polygon `points` with every edge moved `d` inwards."""
    n = len(points)
    area = sum(points[i][0] * points[(i + 1) % n][1]
               - points[(i + 1) % n][0] * points[i][1] for i in range(n))
    sign = 1 if area > 0 else -1
    lines = []
    for i in range(n):
        (x0, y0), (x1, y1) = points[i], points[(i + 1) % n]
        m = math.hypot(x1 - x0, y1 - y0)
        nx, ny = -(y1 - y0) / m * sign, (x1 - x0) / m * sign
        lines.append(((x0 + nx * d, y0 + ny * d), (x1 - x0, y1 - y0)))
    out = []
    for i in range(n):
        (px, py), (dx, dy) = lines[i - 1]
        (qx, qy), (ex, ey) = lines[i]
        det = dx * ey - dy * ex
        t = ((qx - px) * ey - (qy - py) * ex) / det
        out.append((px + t * dx, py + t * dy))
    return out


def _dreidel(filled):
    """A spinning top: a handle, a square block and a cone below it, the block
    and the cone drawn apart so it is not read as a pin."""
    def build():
        handle = round_rect(10.9, 1.8, 13.1, 6.4, 1.0)
        block = (6.0, 6.8, 18.0, 14.2)
        cone = [(6.6, 15.4), (17.4, 15.4), (12.0, 22.4)]
        b = round_rect(*block, 1.6)
        if filled:
            return handle | b | polygon(cone), [], False
        bi = round_rect(block[0] + JUDAICA_LINE, block[1] + JUDAICA_LINE,
                        block[2] - JUDAICA_LINE, block[3] - JUDAICA_LINE, 0.5)
        return ((b - bi) | handle
                | (polygon(cone) - polygon(_inset_convex(cone, JUDAICA_LINE)))), [], False
    return build


for _name, _fn in (("dreidel", _dreidel),):
    RECIPES[_name + "_24_regular"] = _fn(False)
    RECIPES[_name + "_24_filled"] = _fn(True)

# library_*: Fluent's three standing books with a corner disc and a mark knocked
# out of it - the disc `book_add` carries, with the books cut back to clear it.
# One radius for the corner disc of every note_*, library_* and alef_* badge, so
# the marks are the same size across the three families. Each disc stays anchored
# to its canvas corner (the note's at 1.4, the library's at 23.1) and grows
# inward. It is a target, not a factor: rebuilding an alef badge from its own,
# already enlarged source gives the same result.
UNIFORM_DISC_R = 6.2
LIBRARY_DISC = (23.1 - UNIFORM_DISC_R, 23.1 - UNIFORM_DISC_R, UNIFORM_DISC_R)
LIBRARY_CLEAR = 0.9
# The library's disc is the smallest in the set (5.2); a mark that fills it the way
# it fills a larger disc ends at the ring.
LIBRARY_RING_AIR = 0.95
# ... and its marks are given less weight, or their counters (the tag's hole, the
# gap in the share box) close.
LIBRARY_MARK_LIGHT = 0.7
# Marks whose strokes are already the fine ones: the eye's lid, at 0.7 of the
# weight, is a hairline.
LIBRARY_LIGHT_OF = {"eye": 1.0}


def _library_badged(kind, filled, base="library", where=None, mirror=False):
    def build():
        art = use_fluent("%s_24_%s" % (base, "filled" if filled else "regular"))
        if mirror:
            art = art.scale(-1, 1, about=(12, 0))
        cx, cy, r = where or LIBRARY_DISC
        disc = circle(cx, cy, r)
        if not filled:
            return ((art - disc.grow(LIBRARY_CLEAR))
                    | ringed(disc, kind, air=LIBRARY_RING_AIR,
                           light=LIBRARY_LIGHT_OF.get(kind, LIBRARY_MARK_LIGHT)),
                    [], False)
        mark = symbol(kind, r * SYMBOL_REACH).centred_on(cx, cy)
        return (art - disc.grow(LIBRARY_CLEAR)) | disc, [mark], True
    return build


for _kind, _stem in (("plus", "library_add"), ("settings", "library_settings"),
                     ("refresh", "library_refresh")):
    RECIPES[_stem + "_24_regular"] = _library_badged(_kind, False)
    RECIPES[_stem + "_24_filled"] = _library_badged(_kind, True)

# The puzzle piece carries the set's one badge disc, like every other badged icon.
PLUGIN_ERROR_DISC = LIBRARY_DISC
RECIPES["plugin_error_24_regular"] = _library_badged(
    "exclamation", False, "puzzle_piece", PLUGIN_ERROR_DISC)
RECIPES["plugin_error_24_filled"] = _library_badged(
    "exclamation", True, "puzzle_piece", PLUGIN_ERROR_DISC)


# note_*: Fluent's sticky note - its folded corner at the bottom right - with a
# disc at the top left, where Fluent puts the plus of its own `note_add`.
NOTE_DISC = (1.4 + UNIFORM_DISC_R, 1.4 + UNIFORM_DISC_R, UNIFORM_DISC_R)


def _note_badged(kind, filled):
    return _library_badged(kind, filled, "note", NOTE_DISC)


NOTE_BADGES = (("delete", "note_delete"), ("search", "note_search"),
               ("lock", "note_lock"), ("star", "note_star"),
               ("tag", "note_tag"), ("marker", "note_marker"),
               ("eraser", "note_eraser"), ("copy", "note_copy"),
               ("download", "note_export"), ("exclamation", "note_exclamation"))
for _kind, _stem in NOTE_BADGES:
    RECIPES[_stem + "_24_regular"] = _note_badged(_kind, False)
    RECIPES[_stem + "_24_filled"] = _note_badged(_kind, True)


# --------------------------------------------------------------------------
# Round 3
# --------------------------------------------------------------------------
FLUENT_SYMBOLS.update({
    "download": ("arrow_download_24_filled", 0),
    "upload": ("arrow_upload_24_filled", 0),
    "link": ("link_24_filled", 0),
    "delete": ("delete_24_filled", 0),
    "clock": ("clock_24_filled", 0),
    "person": ("person_24_filled", 0),
    "tag": ("tag_24_filled", 0),
    "share": ("share_24_filled", 0),
    "print": ("print_24_filled", 0),
    "folder": ("folder_24_filled", 0),
    "calendar": ("calendar_rtl_24_filled", 0),
})

# Book and document marks (the Round 1 templates).
ROUND1_MARKS.update({
    "refresh": "arrow_clockwise", "share": "share", "print": "print",
    "tag": "tag", "person": "person", "calendar": "calendar_rtl",
    "star": "star", "info": "info",
    "exclamation": "important",
})
for _stem, _short in (("book_refresh", "refresh"), ("book_share", "share"),
                      ("book_print", "print"), ("book_tag", "tag"),
                      ("book_person", "person"), ("book_calendar", "calendar")):
    for _filled in (False, True):
        RECIPES["%s_24_%s" % (_stem, "filled" if _filled else "regular")] = \
            _round1_book(_short, _filled)
for _stem, _short in (("document_dismiss", "dismiss"), ("document_star", "star"), ("document_info", "info"),
                      ("document_exclamation", "exclamation"),
                      ("document_delete", "delete"), ("document_tag", "tag"),
                      ("document_print", "print"), ("document_share", "share")):
    for _filled in (False, True):
        RECIPES["%s_24_%s" % (_stem, "filled" if _filled else "regular")] = \
            _round1_document(_short, _filled)


# library_*: more marks on the corner disc.
for _kind, _stem in (("cross", "library_dismiss"), ("share", "library_share"),
                     ("tag", "library_tag"), ("search", "library_search"), ("download", "library_download"),
                     ("upload", "library_upload"), ("link", "library_link"),
                     ("lock", "library_lock"), ("star", "library_star"),
                     ("check", "library_checkmark"), ("delete", "library_delete"),
                     ("information", "library_info"),
                     ("exclamation", "library_exclamation"),
                     ("edit", "library_edit"), ("clock", "library_clock"),
                     ("person", "library_person")):
    RECIPES[_stem + "_24_regular"] = _library_badged(_kind, False)
    RECIPES[_stem + "_24_filled"] = _library_badged(_kind, True)


# alef_* / link_* with more marks.
# The clock's face is a full disc, so the default gap to the ring reads as a hair
# line; a wider one makes the ring and the face two separate things.
CLOCK_RING_AIR = 1.0
for _kind, _stem in (("clock", "alef_clock"), ("star", "alef_star"),
                     ("download", "alef_download"), ("upload", "alef_upload"),
                     ("tag", "alef_tag")):
    _f, _r = _stem + "_24_filled", _stem + "_24_regular"
    RECIPES[_f] = alef_badge(_kind)
    RECIPES[_r] = outline_recipe(_f, True,
                                 air=CLOCK_RING_AIR if _kind == "clock" else None,
                                 clock=_kind == "clock")
    DEPENDS[_r] = _f
    PROVENANCE_OF[_r] = _f

for _kind, _stem in (("clock", "link_clock"), ("settings", "link_settings"),
                     ("download", "link_download"), ("upload", "link_upload"),
                     ("tag", "link_tag")):
    RECIPES[_stem + "_24_regular"] = link_badge(_kind)
    RECIPES[_stem + "_24_filled"] = link_badge(_kind, True)


# library_* and link_*: the places and kinds of a link.
FLUENT_SYMBOLS.update({
    "cloud": ("cloud_24_filled", 0),
    "index": ("text_bullet_list_rtl_24_filled", 0),
    "import": ("arrow_import_24_filled", 0),
    "database": ("database_24_filled", 0),
    "auto": ("sparkle_24_filled", 0),
    "source": ("arrow_up_left_24_filled", 0),
})
for _kind, _stem in (("index", "library_index"), ("cloud", "library_cloud"),
                     ("folder", "library_folder"), ("import", "library_import"),
                     ("database", "library_database")):
    RECIPES[_stem + "_24_regular"] = _library_badged(_kind, False)
    RECIPES[_stem + "_24_filled"] = _library_badged(_kind, True)
for _kind, _stem in (("source", "link_source"), ("database", "link_database"),
                     ("parallel", "link_parallel"), ("auto", "link_auto")):
    RECIPES[_stem + "_24_regular"] = link_badge(_kind)
    RECIPES[_stem + "_24_filled"] = link_badge(_kind, True)


# search_in_*: more content.
SEARCH_IN_CONTENT.update({
    "search_in_star": lambda: use_fluent("star_24_filled"),
    "search_in_folder": lambda: use_fluent("folder_24_filled"),
    "search_in_calendar": lambda: use_fluent("calendar_rtl_24_filled"),
    "search_in_tag": lambda: use_fluent("tag_24_filled"),
    "search_in_pdf": lambda: mark_pdf(),
})
SEARCH_IN_WEIGHT_OF["search_in_pdf"] = 0.8
for _stem in ("search_in_star", "search_in_folder", "search_in_calendar",
              "search_in_tag", "search_in_pdf"):
    _r, _f = _stem + "_24_regular", _stem + "_24_filled"
    RECIPES[_r] = _search_in_new(_stem)
    DEPENDS[_f] = _r

    def _search_in_filled2(base=_r):
        solid, cuts = inverted_search(base)
        return sized(solid), cuts, False
    RECIPES[_f] = _search_in_filled2


# More Fluent drawings for a left-to-right layout, turned over.
for _stem, _source in (
        ("panel_right_add", "panel_left_add"),
        ("panel_right_text_add", "panel_left_text_add"),
        ("panel_right_text_dismiss", "panel_left_text_dismiss"),
        ("panel_right_header", "panel_left_header"),
        ("panel_right_header_add", "panel_left_header_add"),
        ("panel_right_key", "panel_left_key"),
        ("notebook_add", "notebook_add"),
        ("notebook_sync", "notebook_sync"),
        ("text_bullet_list_add", "text_bullet_list_add"),
        ("text_bullet_list_square_edit", "text_bullet_list_square_edit"),
        ("text_bullet_list_square_warning", "text_bullet_list_square_warning")):
    for _filled in (False, True):
        RECIPES["%s_24_%s" % (_stem, "filled" if _filled else "regular")] = \
            _mirrored(_source, _filled, _stem.endswith("_add"))

# The notebook's badge is the set's one corner disc, not Fluent's own (11.0 across
# at 17.5): the plain notebook, turned over for a right-to-left reader, cut back
# from the disc with the mark in it.
for _stem, _kind in (("notebook_add", "plus"), ("notebook_sync", "refresh")):
    RECIPES[_stem + "_24_regular"] = _library_badged(
        _kind, False, "notebook", LIBRARY_DISC, mirror=True)
    RECIPES[_stem + "_24_filled"] = _library_badged(
        _kind, True, "notebook", LIBRARY_DISC, mirror=True)


# Fluent's Latin-letter text icons with the letters replaced by Hebrew ones. The
# arrow and the rule - anything that is not a letter - are Fluent's own, and the
# drawing is turned so the letters sit on the right, where a Hebrew reader
# starts. The letters are the set's own alef and beit. The font and underline
# icons follow the letter family (regular = outline, filled = solid, and the
# underline's rule is hollow too); the sort icons follow Fluent's own sort
# (regular = the plain weight, filled = the same drawing heavier).
def _hebrew_text(layout, filled):
    def build():
        alef, beit = alef_solid(), glyph("beit_24_filled")
        letters, rest, hollow_rest = layout(alef, beit)
        if not filled:
            letters = letter_outline(letters)
            if hollow_rest:
                rest = rest.outlined(LETTER_LINE, inside=True)
        return (letters | rest), [], False
    return build


def _sort_build(top, bottom_letter, filled):
    def build():
        alef, beit = alef_solid(), glyph("beit_24_filled")
        art = use_fluent("text_sort_ascending_24_%s"
                         % ("filled" if filled else "regular"))
        arrow = (art & ic.rect(12.5, 0, 24, 24)).scale(-1, 1, about=(12, 0))
        a = {"alef": alef, "beit": beit}
        first = a[top].fit((13.0, 2.8, 21.0, 10.8))
        second = a[bottom_letter].fit((13.0, 13.2, 21.0, 21.2))
        letters = first | second
        if filled:
            # The same drawing, heavier: Fluent's filled sort is the plain one
            # with a thicker line, so the letters and the arrow both gain weight.
            letters = letters.grow(0.25)
            arrow = arrow.grow(0.15)
        return letters | arrow, [], False
    return build


def _font_layout(alef, beit):
    big = alef.fit((10.5, 6.0, 22.5, 22.0))
    small = alef.fit((1.5, 1.5, 9.5, 10.5))
    return big | small, Art(), False


def _font_number_layout(alef, beit):
    big = alef.fit((10.5, 6.0, 22.5, 22.0))
    # The numeral is the one `alef_1` carries, taken from the table rather than
    # looked for in that icon: a numeral that touches the alef is one contour
    # with it. It stays solid in both variants, like the numerals that icon
    # already carries.
    one = Art.from_d(NUMERALS[1])
    return big, one.fit((2.5, 1.5, 8.5, 10.5)), False


def _font_size_layout(alef, beit):
    small = alef.fit((2.0, 11.0, 10.5, 21.0))
    big = alef.fit((11.5, 3.0, 22.5, 21.0))
    return small | big, Art(), False


def _underline_layout(alef, beit):
    return (alef.fit((6.5, 2.5, 17.5, 16.0)),
            round_rect(4.0, 18.6, 20.0, 20.6, 1.0), True)


for _stem, _top, _bottom in (("text_sort_ascending_hebrew", "alef", "beit"),
                             ("text_sort_descending_hebrew", "beit", "alef")):
    for _filled in (False, True):
        RECIPES["%s_24_%s" % (_stem, "filled" if _filled else "regular")] =             _sort_build(_top, _bottom, _filled)

for _stem, _layout in (
        ("text_font_hebrew", _font_layout),
        ("text_font_number_hebrew", _font_number_layout),
        ("text_font_size_hebrew", _font_size_layout),
        ("text_underline_hebrew", _underline_layout)):
    for _filled in (False, True):
        RECIPES["%s_24_%s" % (_stem, "filled" if _filled else "regular")] =             _hebrew_text(_layout, _filled)


# --------------------------------------------------------------------------
# Round 4: icons drawn here, from the set's own parts
# --------------------------------------------------------------------------
# A page, or a pane, is an outline in the regular variant and a solid with its
# text knocked out in the filled one - the same pairing as every document icon.
# Text is a stack of round-ended rules, like every other text rule in the set.
FRAME_LINE = 1.5
RULE_H = 1.2


def _frame(x0, y0, x1, y1, r, line=FRAME_LINE):
    outer = round_rect(x0, y0, x1, y1, r)
    inner = round_rect(x0 + line, y0 + line, x1 - line, y1 - line,
                       max(r - line, 0.5))
    return outer, outer - inner


def _rules(spans, h=RULE_H):
    """Round-ended rules: `spans` is a list of (x0, x1, y_centre)."""
    out = Art()
    for x0, x1, y in spans:
        out = out | round_rect(x0, y - h / 2, x1, y + h / 2, h / 2)
    return out


# book_dictionary: the book cover with an alef and a beit on it.
def _dictionary_mark():
    alef = alef_solid().fit((11.7, 7.4, 16.7, 15.6))
    beit = glyph("beit_24_filled").fit((7.3, 7.4, 12.1, 15.6))
    return alef | beit


for _filled in (False, True):
    def _dict_build(filled=_filled):
        solid, cuts = _book_marked(_dictionary_mark(), filled)
        return solid, cuts, filled
    RECIPES["book_dictionary_24_%s" % ("filled" if _filled else "regular")] = \
        _dict_build


# text_citation: a quotation mark over the line that names its source.
def _citation(filled):
    def build():
        h = LIST_RULE_HEIGHT if filled else 1.5
        quote = use_fluent("text_quote_24_filled").fit((3.0, 2.5, 21.0, 12.0))
        out = quote
        for (x0, y) in ((9.0, 15.5), (13.0, 19.5)):
            out = out | round_rect(x0, y - h / 2, 21.0, y + h / 2, h / 2)
        return out, [], False
    return build


RECIPES["text_citation_24_regular"] = _citation(False)
RECIPES["text_citation_24_filled"] = _citation(True)


# text_compare: two pages, the same text on both except for the middle line.
def _compare(filled):
    def build():
        left_o, left_r = _frame(2.5, 3.0, 11.0, 21.0, 2.0)
        right_o, right_r = _frame(13.0, 3.0, 21.5, 21.0, 2.0)
        text = _rules([(4.8, 8.7, 8.0), (4.8, 8.7, 12.0), (4.8, 8.7, 16.0),
                       (15.3, 19.2, 8.0), (15.3, 17.2, 12.0), (15.3, 19.2, 16.0)])
        if filled:
            return left_o | right_o, [text], True
        return left_r | right_r | text, [], False
    return build


RECIPES["text_compare_24_regular"] = _compare(False)
RECIPES["text_compare_24_filled"] = _compare(True)


# --------------------------------------------------------------------------
# Round 5: objects drawn here
# --------------------------------------------------------------------------
# An object is a solid silhouette with details. The regular variant draws the
# silhouette as a 1.5-unit outline with the details as ink; the filled one keeps
# the silhouette solid and cuts the details out of it - the pairing of every
# cover and page in the set. Objects that are a drawing in lines (a menorah, a
# sun) are strokes instead, and their filled variant is the same lines at the
# 2.0 weight the other line icons use.
OBJECT_LINE = 1.5
OBJECT_LINE_FILLED = 2.0
CAP_ROUND = pathops.LineCap.ROUND_CAP


def _path(ops):
    p = pathops.Path()
    for op in ops:
        c, a = op[0], op[1:]
        if c == "M":
            p.moveTo(*a)
        elif c == "L":
            p.lineTo(*a)
        elif c == "Q":
            p.quadTo(*a)
        elif c == "C":
            p.cubicTo(*a)
        elif c == "Z":
            p.close()
    return p


def _stroke(ops, width):
    """An open or closed path stroked to a region, round ends and joins."""
    return ic._stroked(_path(ops), width, CAP_ROUND)


def _solid(ops):
    """A closed path as a region."""
    return Art(pathops.simplify(_path(ops)))


def _object(solid, details=None, ink=None):
    """(regular, filled) recipes' shared shape: `details` are cut out of the
    filled variant and drawn as ink on the regular one; `ink` is drawn solid in
    both (a flame, a knob)."""
    details = details or Art()
    ink = ink or Art()

    def regular():
        return solid.outlined(OBJECT_LINE, inside=True) | details | ink, [], False

    def filled():
        return solid | ink, [details], True
    return regular, filled


def _register_object(stem, regular, filled):
    RECIPES[stem + "_24_regular"] = regular
    RECIPES[stem + "_24_filled"] = filled


# Arms are the nested U-shapes of a common hanukkiah: each pair leaves the stem
# lower the farther out it goes, swings out in a round half-ellipse and rises
# to the same height, where a flame stands on it. K is the cubic's constant for
# a quarter ellipse.
ARM_K = 0.5523
ARM_TOP = 9.2
ARM_BOTTOM = 19.2
FLAME_GAP = 0.4


def _flame(cx, base, height=4.4, half=1.15):
    """A teardrop flame (shalevet): a point above, a round belly below."""
    return _solid([("M", cx, base - height),
                   ("C", cx + 0.2, base - height * 0.55, cx + half, base - height * 0.38,
                    cx + half, base - half),
                   ("C", cx + half, base - half * 0.35, cx + half * 0.55, base, cx, base),
                   ("C", cx - half * 0.55, base, cx - half, base - half * 0.35,
                    cx - half, base - half),
                   ("C", cx - half, base - height * 0.38, cx - 0.2, base - height * 0.55,
                    cx, base - height), ("Z",)])


def _menorah(filled):
    def build():
        w = OBJECT_LINE_FILLED if filled else OBJECT_LINE
        out = _stroke([("M", 12.0, ARM_TOP), ("L", 12.0, 21.4)], w)
        out |= _stroke([("M", 7.5, 21.4), ("L", 16.5, 21.4)], w)
        # The U-shapes' bottoms are a stroke width and a little apart, or they
        # run together into one dark lump at the stem.
        step = w + 0.5
        for k, d in enumerate((3.0, 6.0, 9.0)):
            ry = 2.4 + k * step
            rise = ARM_BOTTOM - 2.4 - 2 * step
            y = rise + ry
            for sign in (-1, 1):
                x = 12.0 + sign * d
                out |= _stroke([("M", x, ARM_TOP), ("L", x, rise),
                                ("C", x, rise + ARM_K * ry,
                                 12.0 + sign * ARM_K * d, y, 12.0, y)], w)
        for d in (0.0, 3.0, 6.0, 9.0):
            for sign in ((1,) if d == 0 else (-1, 1)):
                # The flame sits a hair above the arm's rounded end.
                out |= _flame(12.0 + sign * d, ARM_TOP - w / 2 - FLAME_GAP)
        return out, [], False
    return build


RECIPES["menorah_24_regular"] = _menorah(False)
RECIPES["menorah_24_filled"] = _menorah(True)


def _kiddush_cup():
    # A round bowl on a short stem and a wide foot. The three are joined and the
    # inside corners closed with a fillet, so the bowl runs into the stem and the
    # stem flares into the foot instead of meeting them at a seam. The foot is
    # lower than twice the outline weight, so it stays solid in the regular one.
    bowl = _solid([("M", 6.3, 3.0), ("L", 17.7, 3.0), ("L", 17.4, 8.0),
                   ("C", 17.2, 11.9, 14.9, 14.2, 12.0, 14.2),
                   ("C", 9.1, 14.2, 6.8, 11.9, 6.6, 8.0), ("Z",)])
    stem = round_rect(10.9, 13.0, 13.1, 19.6, 0.2)
    foot = round_rect(6.4, 19.0, 17.6, 21.6, 1.3)
    cup = (bowl | stem | foot)
    cup = cup.grow(1.1).shrink(1.1)
    wine = round_rect(8.4, 6.2, 15.6, 7.4, 0.6)
    _, filled = _object(cup, wine)

    def regular():
        # The cavity is the bare bowl drawn in by the outline weight, not the
        # cup's own inner edge - that comes to a point where the fillet joins
        # bowl and stem. A sliver of white the fillets leave where the foot
        # meets the stem is dropped too.
        inner = bowl.shrink(OBJECT_LINE)
        return ((cup - inner) | wine).fill_holes(1.0), [], False
    return regular, filled


_register_object("kiddush_cup", *_kiddush_cup())


def _shabbat_candles():
    def flame(cx):
        return _solid([("M", cx, 2.4), ("Q", cx + 1.9, 5.0, cx + 1.9, 6.4),
                       ("Q", cx + 1.9, 8.2, cx, 8.2), ("Q", cx - 1.9, 8.2, cx - 1.9, 6.4),
                       ("Q", cx - 1.9, 5.0, cx, 2.4), ("Z",)])

    def candle(cx):
        return round_rect(cx - 2.2, 9.6, cx + 2.2, 18.0, 0.8)

    def holder(cx):
        return round_rect(cx - 4.4, 18.0, cx + 4.4, 21.4, 1.5)
    body = candle(6.9) | candle(17.1) | holder(6.9) | holder(17.1)
    return _object(body, Art(), flame(6.9) | flame(17.1))


_register_object("shabbat_candles", *_shabbat_candles())


def _mezuzah():
    case = round_rect(9.2, 2.0, 14.8, 22.0, 1.6).rotate(12, about=(12, 12))
    slot = round_rect(11.2, 6.2, 12.8, 17.8, 0.8).rotate(12, about=(12, 12))
    cap = round_rect(9.2, 4.2, 14.8, 5.4, 0.6).rotate(12, about=(12, 12))
    return _object(case, slot | cap)


_register_object("mezuzah", *_mezuzah())


def _luchot():
    def tablet(x0, x1):
        mid = (x0 + x1) / 2
        return _solid([("M", x0, 20.5), ("L", x0, 8.5), ("Q", x0, 3.8, mid, 3.8),
                       ("Q", x1, 3.8, x1, 8.5), ("L", x1, 20.5), ("Z",)])

    def rules(x0, x1):
        return (round_rect(x0 + 2.0, 9.0, x1 - 2.0, 10.1, 0.55)
                | round_rect(x0 + 2.0, 12.4, x1 - 2.0, 13.5, 0.55)
                | round_rect(x0 + 2.0, 15.8, x1 - 2.0, 16.9, 0.55))
    return _object(tablet(3.0, 11.2) | tablet(12.8, 21.0),
                   rules(3.0, 11.2) | rules(12.8, 21.0))


_register_object("luchot_habrit", *_luchot())


def _sun_on_horizon(filled, arrow):
    def build():
        w = OBJECT_LINE_FILLED if filled else OBJECT_LINE
        out = _stroke([("M", 3.0, 16.0), ("L", 21.0, 16.0)], w)
        half = [("M", 7.2, 16.0), ("C", 7.2, 9.5, 16.8, 9.5, 16.8, 16.0)]
        out |= (_solid(half + [("Z",)]) if filled else _stroke(half, w))
        for ang in (90.0, 45.0, 135.0):
            c, sn = math.cos(math.radians(ang)), math.sin(math.radians(ang))
            out |= _stroke([("M", 12.0 + c * 7.4, 16.0 - sn * 7.4),
                            ("L", 12.0 + c * 9.6, 16.0 - sn * 9.6)], w)
        out |= _stroke([("M", 12.0, 21.8), ("L", 12.0, 18.6)], w)
        if arrow == "up":
            out |= _stroke([("M", 10.0, 20.4), ("L", 12.0, 18.4), ("L", 14.0, 20.4)], w)
        else:
            out |= _stroke([("M", 10.0, 20.0), ("L", 12.0, 22.0), ("L", 14.0, 20.0)], w)
        return out, [], False
    return build


for _stem, _arrow in (("sunrise", "up"), ("sunset", "down")):
    RECIPES[_stem + "_24_regular"] = _sun_on_horizon(False, _arrow)
    RECIPES[_stem + "_24_filled"] = _sun_on_horizon(True, _arrow)


# --------------------------------------------------------------------------
# shamor_vezachor: an open book built as a wall of bricks
# --------------------------------------------------------------------------
# The regular variant is supplied artwork (an open book whose pages are laid out
# as brick courses), brought onto the 24-unit canvas at 22 units and smoothed;
# it is a source file like any other, not a recipe. The filled variant follows
# the set's rule - every white brick turns black, the mortar turns white, a thin
# edge is added - and carries the tick the supplied filled drawing had at the top
# left, drawn as a black tick with a clear halo cut round it so it stays readable
# on the black bricks. The tick is the supplied polyline (167,265 - 238,317 -
# 421,124 on its 1024 canvas) put through the same transform as the book.
SHAMOR_CHECK = [(3.532, 5.769), (5.277, 7.047), (9.775, 2.303)]
SHAMOR_CHECK_WIDTH = 1.7
SHAMOR_CHECK_HALO = 0.6


def _shamor_vezachor_filled():
    solid, cuts = inverted("shamor_vezachor_24_regular")
    tick = ic.stroke_line(SHAMOR_CHECK, SHAMOR_CHECK_WIDTH)
    halo = ic.stroke_line(SHAMOR_CHECK, SHAMOR_CHECK_WIDTH + 2 * SHAMOR_CHECK_HALO)
    return (solid - halo) | tick, cuts, False


RECIPES["shamor_vezachor_24_filled"] = _shamor_vezachor_filled
DEPENDS["shamor_vezachor_24_filled"] = "shamor_vezachor_24_regular"


# --------------------------------------------------------------------------
# Recording where the artwork came from
# --------------------------------------------------------------------------
MANIFEST =os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "icon_manifest.yaml")


CUSTOM = {"origin": "custom", "based_on": "null",
          "license": "GPL-3.0-only", "upstream_commit": "null"}


def _records(text):
    """Split the manifest into (head, [record, ...]) on the record boundary.

    Worth doing properly: a regex that tries to reach a named record from the
    top of the file spans every record before it, and editing "that match" then
    rewrites all of them. Records are split first, then matched one at a time.
    """
    lines = text.split("\n")
    start = next(i for i, l in enumerate(lines) if l.startswith("  - id:"))
    head, blocks, cur = lines[:start], [], None
    for l in lines[start:]:
        if l.startswith("  - id:"):
            if cur is not None:
                blocks.append(cur)
            cur = [l]
        else:
            cur.append(l)
    if cur is not None:
        blocks.append(cur)
    return head, blocks


def _write_provenance(used):
    """Set origin / based_on / license / upstream_commit on each composed
    record from what its recipe actually drew on, and reset any that no longer
    draws on anything.

    Only records this tool builds are touched, and only these four fields; the
    generator owns everything else about the file's shape. It exists because
    those four are the ones the generator fills with a default it has no way of
    knowing is wrong, and THIRD_PARTY_NOTICES.md is generated from them.
    """
    head, blocks = _records(open(MANIFEST, encoding="utf-8").read())
    changed = []
    for block in blocks:
        name = next((l.split(": ", 1)[1] for l in block
                     if l.startswith("    name: ")), None)
        if name not in RECIPES:
            continue
        if used.get(name):
            fields = fluent_art.provenance(*used[name])
            fields["based_on"] = "'%s'" % fields["based_on"].replace("'", "''")
        else:
            fields = dict(CUSTOM)
        before = list(block)
        for i, l in enumerate(block):
            for key, value in fields.items():
                if l.startswith("    %s: " % key):
                    block[i] = "    %s: %s" % (key, value)
        if block != before:
            changed.append(name)
    if changed:
        out = head + [l for b in blocks for l in b]
        open(MANIFEST, "w", encoding="utf-8", newline="\n").write("\n".join(out))
    return changed


# --------------------------------------------------------------------------
# Review round 1 (approved in the HTML review): note_*, book_*, document_*,
# alef_*, library_*, search_in_*
# --------------------------------------------------------------------------
FLUENT_SYMBOLS.update({
    "pin": ("pin_24_filled", 0),
    "bookmark": ("bookmark_24_filled", 0),
    "cloud": ("cloud_24_filled", 0),
})
ROUND1_MARKS.update({
    "question": "question_circle", "audio": "headphones", "globe": "globe",
    "search": "search",
})

# note_*: a mark on the corner disc, like the family's others.
for _kind, _stem in (("plus", "note_add"), ("check", "note_checkmark"),
                     ("cross", "note_dismiss"), ("link", "note_link"),
                     ("share", "note_share"), ("information", "note_info"),
                     ("clock", "note_clock"), ("upload", "note_import"),
                     ("person", "note_person"), ("settings", "note_settings"),
                     ("eye", "note_eye"), ("bookmark", "note_bookmark"),
                     ("print", "note_print"), ("alef", "note_alef"),
                     ("book_empty", "note_book"), ("cloud", "note_cloud"),
                     ("refresh", "note_sync")):
    RECIPES[_stem + "_24_regular"] = _note_badged(_kind, False)
    RECIPES[_stem + "_24_filled"] = _note_badged(_kind, True)

# book_* / document_*: a Fluent mark on the cover / the page.
for _stem, _short in (("book_question", "question"), ("book_audio", "audio"),
                      ("book_globe", "globe")):
    for _filled in (False, True):
        RECIPES["%s_24_%s" % (_stem, "filled" if _filled else "regular")] =             _round1_book(_short, _filled)
for _stem, _short in (("document_search", "search"), ("document_cloud", "cloud"),
                      ("document_settings", "settings")):
    for _filled in (False, True):
        RECIPES["%s_24_%s" % (_stem, "filled" if _filled else "regular")] =             _round1_document(_short, _filled)

# alef_*: the solid letter is the `_filled`; the `_regular` is derived from it.
for _kind, _stem in (("link", "alef_link"), ("question", "alef_question"),
                     ("pin", "alef_pin"), ("share", "alef_share"),
                     ("print", "alef_print")):
    _f, _r = _stem + "_24_filled", _stem + "_24_regular"
    RECIPES[_f] = alef_badge(_kind)
    RECIPES[_r] = outline_recipe(_f, True)
    DEPENDS[_r] = _f
    PROVENANCE_OF[_r] = _f

# library_*
for _kind, _stem in (("print", "library_print"), ("eye", "library_eye"),
                     ("question", "library_question"), ("pin", "library_pin"),
                     ("bookmark", "library_bookmark"), ("copy", "library_copy"),
                     ("refresh", "library_sync"), ("alef", "library_alef")):
    RECIPES[_stem + "_24_regular"] = _library_badged(_kind, False)
    RECIPES[_stem + "_24_filled"] = _library_badged(_kind, True)

# search_in_*
SEARCH_IN_CONTENT.update({
    "search_in_cloud": lambda: use_fluent("cloud_24_filled"),
    "search_in_images": lambda: use_fluent("image_24_filled"),
})
for _stem in ("search_in_cloud", "search_in_images"):
    _r, _f = _stem + "_24_regular", _stem + "_24_filled"
    RECIPES[_r] = _search_in_new(_stem)
    DEPENDS[_f] = _r

    def _search_in_filled_new(base=_r):
        solid, cuts = inverted_search(base)
        return sized(solid), cuts, False
    RECIPES[_f] = _search_in_filled_new


# --------------------------------------------------------------------------
# Review round 2 (approved in the HTML review): more note_*, document_folder,
# alef_bookmark, alef_history
# --------------------------------------------------------------------------
FLUENT_SYMBOLS.update({
    "history": ("history_24_filled", 0),
    "image": ("image_24_filled", 0),
    "audio": ("headphones_24_filled", 0),
    "lightbulb": ("lightbulb_24_filled", 0),
    "comment": ("comment_24_filled", 0),
})
ROUND1_MARKS["folder"] = "folder"

for _kind, _stem in (("history", "note_history"), ("question", "note_question"),
                     ("folder", "note_folder"), ("calendar", "note_calendar"),
                     ("quote", "note_quote"), ("image", "note_image"),
                     ("audio", "note_audio"), ("lightbulb", "note_idea"),
                     ("gematria", "note_number"), ("comment", "note_comment")):
    RECIPES[_stem + "_24_regular"] = _note_badged(_kind, False)
    RECIPES[_stem + "_24_filled"] = _note_badged(_kind, True)

for _filled in (False, True):
    RECIPES["document_folder_24_%s" % ("filled" if _filled else "regular")] =         _round1_document("folder", _filled)

for _kind, _stem in (("bookmark", "alef_bookmark"), ("history", "alef_history")):
    _f, _r = _stem + "_24_filled", _stem + "_24_regular"
    RECIPES[_f] = alef_badge(_kind)
    RECIPES[_r] = outline_recipe(_f, True)
    DEPENDS[_r] = _f
    PROVENANCE_OF[_r] = _f


# --------------------------------------------------------------------------
# Review round 3: the idea (a light bulb) in the other families, and the three
# alef badges that had no recipe of their own (so their discs follow the family)
# --------------------------------------------------------------------------
ROUND1_MARKS["idea"] = "lightbulb"
for _stem in ("book_idea",):
    for _filled in (False, True):
        RECIPES["%s_24_%s" % (_stem, "filled" if _filled else "regular")] =             _round1_book("idea", _filled)
for _filled in (False, True):
    RECIPES["document_idea_24_%s" % ("filled" if _filled else "regular")] =         _round1_document("idea", _filled)
    RECIPES["library_idea_24_%s" % ("filled" if _filled else "regular")] =         _library_badged("lightbulb", _filled)

# alef_copy, alef_delete and alef_information are hand-authored sources that other
# recipes read by path index (`badge`, `sym_copy`, `sym_cross_mark`), so they are
# not rebuilt by recipe: their discs were enlarged in place, once, to
# UNIFORM_DISC_R (the disc and the mark cut from it, about the canvas corner), and
# their `_regular` twins are rebuilt from them as before.
for _kind, _stem in (("lightbulb", "alef_idea"),):
    _f, _r = _stem + "_24_filled", _stem + "_24_regular"
    RECIPES[_f] = alef_badge(_kind)
    RECIPES[_r] = outline_recipe(_f, True)
    DEPENDS[_r] = _f
    PROVENANCE_OF[_r] = _f


# --------------------------------------------------------------------------
# Review round 4 (approved in the HTML review)
# --------------------------------------------------------------------------
FLUENT_SYMBOLS.update({
    "bell": ("alert_24_filled", 0),
    "sparkle": ("sparkle_24_filled", 0),
    "database": ("database_24_filled", 0),
})
ROUND1_MARKS.update({"quote": "text_quote", "comment": "comment",
                     "image": "image", "calendar": "calendar_rtl"})

for _kind, _stem in (("bell", "note_bell"), ("sparkle", "note_auto"),
                     ("database", "note_database")):
    RECIPES[_stem + "_24_regular"] = _note_badged(_kind, False)
    RECIPES[_stem + "_24_filled"] = _note_badged(_kind, True)

for _stem, _short in (("book_quote", "quote"), ("book_comment", "comment"),
                      ("book_folder", "folder"), ("book_image", "image")):
    for _filled in (False, True):
        RECIPES["%s_24_%s" % (_stem, "filled" if _filled else "regular")] =             _round1_book(_short, _filled)
for _stem, _short in (("document_quote", "quote"), ("document_comment", "comment"),
                      ("document_bookmark", "bookmark"), ("document_history", "history"),
                      ("document_image", "image"), ("document_person", "person"),
                      ("document_calendar", "calendar")):
    for _filled in (False, True):
        RECIPES["%s_24_%s" % (_stem, "filled" if _filled else "regular")] =             _round1_document(_short, _filled)

for _kind, _stem in (("comment", "alef_comment"), ("quote", "alef_quote"),
                     ("folder", "alef_folder"), ("calendar", "alef_calendar"),
                     ("image", "alef_image"), ("audio", "alef_audio"),
                     ("person", "alef_person")):
    _f, _r = _stem + "_24_filled", _stem + "_24_regular"
    RECIPES[_f] = alef_badge(_kind)
    RECIPES[_r] = outline_recipe(_f, True)
    DEPENDS[_r] = _f
    PROVENANCE_OF[_r] = _f

for _kind, _stem in (("quote", "library_quote"), ("comment", "library_comment"),
                     ("history", "library_history"), ("calendar", "library_calendar"),
                     ("image", "library_image"), ("audio", "library_audio"),
                     ("gematria", "library_number")):
    RECIPES[_stem + "_24_regular"] = _library_badged(_kind, False)
    RECIPES[_stem + "_24_filled"] = _library_badged(_kind, True)

SEARCH_IN_CONTENT.update({
    "search_in_comments": lambda: use_fluent("comment_24_filled"),
    "search_in_audio": lambda: use_fluent("headphones_24_filled"),
})
for _stem in ("search_in_comments", "search_in_audio"):
    _r, _f = _stem + "_24_regular", _stem + "_24_filled"
    RECIPES[_r] = _search_in_new(_stem)
    DEPENDS[_f] = _r

    def _search_in_filled_r4(base=_r):
        solid, cuts = inverted_search(base)
        return sized(solid), cuts, False
    RECIPES[_f] = _search_in_filled_r4


# --------------------------------------------------------------------------
# Review round 5: a location marker (a map pin) in the common families
# --------------------------------------------------------------------------
FLUENT_SYMBOLS.update({"location": ("location_24_filled", 0)})
ROUND1_MARKS.update({"location": "location"})

for _kind, _stem in (("location", "note_location"),):
    RECIPES[_stem + "_24_regular"] = _note_badged(_kind, False)
    RECIPES[_stem + "_24_filled"] = _note_badged(_kind, True)
for _kind, _stem in (("location", "library_location"),):
    RECIPES[_stem + "_24_regular"] = _library_badged(_kind, False)
    RECIPES[_stem + "_24_filled"] = _library_badged(_kind, True)
for _kind, _stem in (("location", "alef_location"),):
    _f, _r = _stem + "_24_filled", _stem + "_24_regular"
    RECIPES[_f] = alef_badge(_kind)
    RECIPES[_r] = outline_recipe(_f, True)
    DEPENDS[_r] = _f
    PROVENANCE_OF[_r] = _f
for _filled in (False, True):
    RECIPES["book_location_24_%s" % ("filled" if _filled else "regular")] =         _round1_book("location", _filled)
    RECIPES["document_location_24_%s" % ("filled" if _filled else "regular")] =         _round1_document("location", _filled)


# --------------------------------------------------------------------------
# Review round 6: sort and unlock in the common families, a pin on the page
# --------------------------------------------------------------------------
FLUENT_SYMBOLS.update({"sort": ("arrow_sort_24_filled", 0),
                       "unlock": ("lock_open_24_filled", 0)})
ROUND1_MARKS.update({"sort": "arrow_sort", "unlock": "lock_open"})

for _k in ("sort", "unlock"):
    _stem = "note_" + _k
    RECIPES[_stem + "_24_regular"] = _note_badged(_k, False)
    RECIPES[_stem + "_24_filled"] = _note_badged(_k, True)
    _stem = "library_" + _k
    RECIPES[_stem + "_24_regular"] = _library_badged(_k, False)
    RECIPES[_stem + "_24_filled"] = _library_badged(_k, True)
    _stem = "alef_" + _k
    _f, _r = _stem + "_24_filled", _stem + "_24_regular"
    RECIPES[_f] = alef_badge(_k)
    RECIPES[_r] = outline_recipe(_f, True)
    DEPENDS[_r] = _f
    PROVENANCE_OF[_r] = _f
    for _filled in (False, True):
        _s = "filled" if _filled else "regular"
        RECIPES["book_%s_24_%s" % (_k, _s)] = _round1_book(_k, _filled)
        RECIPES["document_%s_24_%s" % (_k, _s)] = _round1_document(_k, _filled)
for _filled in (False, True):
    RECIPES["document_pin_24_%s" % ("filled" if _filled else "regular")] =         _round1_document("pin", _filled)


def _in_dependency_order(names):
    """`names`, alphabetical, except that whatever a recipe reads comes first.

    One run then builds everything from what this run produced, rather than one
    icon per run catching up with the last.
    """
    wanted, seen, out = set(names), set(), []

    def visit(n, stack=()):
        if n in seen:
            return
        if n in stack:
            raise ValueError("recipes depend on each other: %s"
                             % " -> ".join(stack + (n,)))
        dep = DEPENDS.get(n)
        if dep and dep in wanted:
            visit(dep, stack + (n,))
        seen.add(n)
        out.append(n)

    for n in sorted(names):
        visit(n)
    return out


# search_auto: the sparkles of `note_auto` and `link_auto` in the lens - a search
# that finds on its own.
SEARCH_IN_CONTENT["search_auto"] = lambda: use_fluent("sparkle_24_filled")
RECIPES["search_auto_24_regular"] = _search_in_new("search_auto")
DEPENDS["search_auto_24_filled"] = "search_auto_24_regular"


def _search_auto_filled():
    solid, cuts = inverted_search("search_auto_24_regular")
    return sized(solid), cuts, False


RECIPES["search_auto_24_filled"] = _search_auto_filled


def main(argv):
    names = [a for a in argv if not a.startswith("-")]
    if "--list" in argv:
        for n in sorted(RECIPES):
            print(n)
        return 0
    if not names:
        names = sorted(RECIPES)
    names = _in_dependency_order(names)
    unknown = [n for n in names if n not in RECIPES]
    if unknown:
        print("no recipe for: %s" % ", ".join(unknown), file=sys.stderr)
        return 2
    # --provenance only records where the artwork came from. It runs the
    # recipes to find that out but writes no source, so it can be run after
    # generation has allocated the records without putting the freshly
    # formatted sources back into their pre-format_svg spelling.
    record_only = "--provenance" in argv
    skipped, used = 0, {}
    for n in names:
        del _USED[:]
        try:
            solid, cuts, overlap = RECIPES[n]()
        except Restated as e:
            if not record_only:
                print("%-40s skipped: %s" % (n + ".svg", e))
                skipped += 1
            continue
        used[n] = list(_USED) + used.get(PROVENANCE_OF.get(n), [])
        if record_only:
            continue
        path = write(n, solid, cuts, preserve_overlap=overlap)
        x0, y0, x1, y1 = solid.bounds
        print("%-40s bbox %6.2f %6.2f %6.2f %6.2f  %d cut(s)%s"
              % (os.path.basename(path), x0, y0, x1, y1, len(cuts),
                 "  fluent: " + ", ".join(_USED) if _USED else ""))
    if skipped:
        print("%d recipe(s) skipped; they edit their own source and it has "
              "already been edited." % skipped)
    if "--provenance" in argv:
        changed = _write_provenance(used)
        print("provenance updated for %d record(s)%s"
              % (len(changed), ": " + ", ".join(changed) if changed else ""))
    elif any(used.values()):
        print("\nSome of these draw on Fluent artwork. After `dart run "
              "tool/generate.dart` has allocated their records, run\n"
              "  python3 tool/compose_sources.py --provenance\n"
              "to record it; THIRD_PARTY_NOTICES.md is generated from those "
              "fields.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
