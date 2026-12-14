#!/usr/bin/env python3
"""Check that icons agree on the sizes they share.

WHY THIS EXISTS
---------------
Badge discs, round dots and the air around an icon were each drawn by hand, so
they drifted: the same disc exists at six sizes and four positions, dots come
in seven diameters, and a third of the icons sit within a unit of the edge.
This measures those things on the real (resolved) geometry and reports them.

RULES (decided in the uniformity review)
  badge-disc  The solid/ringed disc in the bottom-right corner is 12.4 across,
              centred on (16.9, 16.9) - the `library_*` disc. 0.1-0.3 off is a
              warning, more is a failure.
  dot-size    A round dot is 1.5, 2.0 or 3.0 across. Another size warns, below
              1.2 fails (one unit is two thirds of a pixel at 16 px).
  margin      Air between the ink and the canvas edge, counted over the four
              sides: three or more sides under 0.75 warns, three or more under
              0.5 fails (close to the edge on only one or two sides is fine). `search_in_*` (a deliberately large lens) only fails
              under 0.5, which is also the floor for every other family.

Failures are compared with tool/uniformity_baseline.json, which lists what was
already failing when the rules were adopted. Only a failure that is NOT in the
baseline makes the check exit 1, so existing icons are fixed gradually while
new or changed icons must comply. Warnings never fail.

USAGE
  python3 tool/check_uniformity.py                  # check every source
  python3 tool/check_uniformity.py a.svg b.svg
  python3 tool/check_uniformity.py --report         # print every finding
  python3 tool/check_uniformity.py --update-baseline

Requires: skia-pathops, fonttools.
"""
import collections
import glob
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pathops  # noqa: F401  (imported so a missing dependency fails clearly)
from region_diff import resolve_region, _flatten

HERE = os.path.dirname(os.path.abspath(__file__))
SVG_DIR = os.path.join(HERE, "..", "assets_src", "svg")
BASELINE = os.path.join(HERE, "uniformity_baseline.json")

DISC_D = 12.4
DISC_C = (16.9, 16.9)
DISC_WARN, DISC_FAIL = 0.1, 0.3
DOT_CLASSES = (1.5, 2.0, 3.0)
DOT_WARN_TOL = 0.1
DOT_FAIL_BELOW = 1.2
DOT_MAX = 4.0
MARGIN_WARN, MARGIN_FAIL = 0.75, 0.5
MARGIN_EPS = 0.05  # the 23-unit families (0.5 of air) measure 0.45-0.5 once flattened
MARGIN_SIDES = 3   # an icon is only tight when this many of its 4 sides are
HALF_UNIT_FAMILIES = ("search_in_",)
# The matza's pits are a texture of different sizes, not dots of the set.
TEXTURE_FAMILIES = ("matza",)

# `score` says how bad a finding is (higher is worse), so the baseline can tell
# an icon that stays as it was from one that has got worse.
Finding = collections.namedtuple("Finding", "rule level detail score",
                                 defaults=(0.0,))
BASELINE_SLACK = 0.05  # how much worse than its baseline an icon may measure
CLIP_BELOW = -0.05     # ink this far outside the canvas is cut off on any side
FILLED_EXTENT = 24 - (DISC_C[0] + DISC_D / 2)  # air right/below a standard disc


def _contours(region):
    out = []
    for c in region.contours:
        _, pts = _flatten(c, 0.05)
        if len(pts) < 3:
            continue
        area = per = 0.0
        for i, (x0, y0) in enumerate(pts):
            x1, y1 = pts[(i + 1) % len(pts)]
            area += x0 * y1 - x1 * y0
            per += math.hypot(x1 - x0, y1 - y0)
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        out.append(dict(area=area / 2, per=per, x0=min(xs), y0=min(ys),
                        x1=max(xs), y1=max(ys)))
    for c in out:  # how many other contours sit inside this one's box
        c["inner"] = sum(
            1 for o in out
            if o is not c and o["x0"] >= c["x0"] - 0.01 and o["x1"] <= c["x1"] + 0.01
            and o["y0"] >= c["y0"] - 0.01 and o["y1"] <= c["y1"] + 0.01)
    return out


def measure_text(text, name=""):
    """Margins, round ink pieces (dots and discs) of one icon's resolved region."""
    cs = _contours(resolve_region(text, name))
    if not cs:
        return dict(margin=[24.0] * 4, round=[])
    big = max(cs, key=lambda c: abs(c["area"]))
    sign = 1 if big["area"] > 0 else -1
    x0 = min(c["x0"] for c in cs)
    y0 = min(c["y0"] for c in cs)
    x1 = max(c["x1"] for c in cs)
    y1 = max(c["y1"] for c in cs)
    rnd = []
    for c in cs:
        if c["area"] * sign <= 0:
            continue  # a hole, not ink
        w, h = c["x1"] - c["x0"], c["y1"] - c["y0"]
        circ = 4 * math.pi * abs(c["area"]) / (c["per"] ** 2) if c["per"] else 0
        if (w + h) / 2 < DOT_MAX and c["inner"]:
            continue  # a ring (the bowl of a letter), not a dot
        if circ > 0.88 and abs(w - h) < 0.35 * max(w, h):
            rnd.append(dict(d=(w + h) / 2, cx=(c["x0"] + c["x1"]) / 2,
                            cy=(c["y0"] + c["y1"]) / 2))
    return dict(margin=[x0, y0, 24 - x1, 24 - y1], round=rnd)


def measure_file(path):
    name = os.path.splitext(os.path.basename(path))[0]
    with open(path, encoding="utf-8") as fh:
        return measure_text(fh.read(), name)


def has_disc(m):
    """True when `m` (a measurement) holds a badge-sized round piece in the
    bottom-right corner - the regular variant of a badged icon."""
    return any(9.5 <= c["d"] <= 12.6 and c["cx"] > 14 and c["cy"] > 14
               for c in m["round"])


def evaluate(name, m, twin=None):
    """Findings for one icon. `twin` is the measurement of its `_regular`
    sibling when `name` is a `_filled` icon: a filled disc is merged with the
    art and cannot be found as a round piece, so when the regular twin carries a
    badge the filled one is checked by how far its ink reaches to the right and
    to the bottom, which is where the standard disc ends."""
    found = []
    # An icon that runs close to the edge on one or two sides (a wide or a tall
    # drawing) is fine; it is only tight when three or four sides are.
    floor = min(m["margin"])
    if floor < CLIP_BELOW:
        found.append(Finding("margin", "fail", "%.2f (outside the canvas)" % floor,
                             MARGIN_FAIL - floor))
    tight_fail = sum(1 for x in m["margin"] if x < MARGIN_FAIL - MARGIN_EPS)
    tight_warn = sum(1 for x in m["margin"] if x < MARGIN_WARN)
    if floor < CLIP_BELOW:
        pass  # already reported above
    elif tight_fail >= MARGIN_SIDES:
        found.append(Finding("margin", "fail", "%.2f" % floor, MARGIN_FAIL - floor))
    elif tight_warn >= MARGIN_SIDES and not name.startswith(HALF_UNIT_FAMILIES):
        found.append(Finding("margin", "warn", "%.2f" % floor, MARGIN_FAIL - floor))
    for c in m["round"]:
        d = c["d"]
        if d < DOT_MAX and name.startswith(TEXTURE_FAMILIES):
            continue
        if d < DOT_MAX:
            if d < DOT_FAIL_BELOW:
                found.append(Finding("dot-size", "fail", "%.2f" % d,
                                     DOT_FAIL_BELOW - d))
            elif min(abs(d - k) for k in DOT_CLASSES) > DOT_WARN_TOL:
                found.append(Finding("dot-size", "warn", "%.2f" % d))
        elif 9.5 <= d <= 12.6 and c["cx"] > 14 and c["cy"] > 14:
            off = max(abs(d - DISC_D), abs(c["cx"] - DISC_C[0]),
                      abs(c["cy"] - DISC_C[1]))
            where = "d=%.2f at (%.2f, %.2f)" % (d, c["cx"], c["cy"])
            if off > DISC_FAIL:
                found.append(Finding("badge-disc", "fail", where, off))
            elif off > DISC_WARN:
                found.append(Finding("badge-disc", "warn", where, off))
    if twin is not None and has_disc(twin) and name.endswith("_24_filled"):
        off = max(abs(m["margin"][2] - FILLED_EXTENT),
                  abs(m["margin"][3] - FILLED_EXTENT))
        where = "ink ends %.2f/%.2f from the right/bottom edge (disc: %.2f)" % (
            m["margin"][2], m["margin"][3], FILLED_EXTENT)
        if off > DISC_FAIL:
            found.append(Finding("badge-disc", "fail", where, off))
        elif off > DISC_WARN:
            found.append(Finding("badge-disc", "warn", where, off))
    return found


def new_failures(findings, baseline):
    """Failures that the baseline does not already list, or that are worse than
    the baseline says (a known failure may stay as it is, not get worse)."""
    out = []
    for name, fs in findings.items():
        known = baseline.get(name, {})
        out += [(name, f) for f in fs
                if f.level == "fail"
                and (f.rule not in known
                     or f.score > known[f.rule] + BASELINE_SLACK)]
    return out


def load_baseline():
    if os.path.exists(BASELINE):
        with open(BASELINE, encoding="utf-8") as fh:
            return json.load(fh)
    return {}


def main(argv):
    args = [a for a in argv if not a.startswith("--")]
    files = args or sorted(glob.glob(os.path.join(SVG_DIR, "*.svg")))
    findings = {}
    cache = {}

    def measured(path):
        if path not in cache:
            cache[path] = measure_file(path)
        return cache[path]
    for f in files:
        name = os.path.splitext(os.path.basename(f))[0]
        twin = None
        if name.endswith("_24_filled"):
            regular = os.path.join(os.path.dirname(f),
                                   name[:-len("_24_filled")] + "_24_regular.svg")
            if os.path.exists(regular):
                twin = measured(regular)
        findings[name] = evaluate(name, measured(f), twin)
    if "--update-baseline" in argv:
        data = {}
        for n, fs in sorted(findings.items()):
            worst = {}
            for f in fs:
                if f.level == "fail":
                    worst[f.rule] = round(max(worst.get(f.rule, 0.0), f.score), 3)
            if worst:
                data[n] = worst
        with open(BASELINE, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=1, ensure_ascii=False)
            fh.write("\n")
        print("baseline: %d icons with failures" % len(data))
        return 0
    counts = collections.Counter(
        (f.rule, f.level) for fs in findings.values() for f in fs)
    if "--report" in argv:
        for n, fs in sorted(findings.items()):
            for f in fs:
                print("%-40s %-10s %-5s %s" % (n, f.rule, f.level, f.detail))
    for (rule, level), n in sorted(counts.items()):
        print("%-10s %-5s %d" % (rule, level, n))
    bad = new_failures(findings, load_baseline())
    for n, f in bad:
        print("NEW FAILURE %s: %s %s" % (n, f.rule, f.detail))
    print("uniformity: %d new failure(s) beyond the baseline" % len(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
