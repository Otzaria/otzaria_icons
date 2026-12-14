# Icon design specification

## Canvas and optical bounds

- Canvas: 24×24 with `viewBox="0 0 24 24"`.
- Export final path geometry directly in 24×24 coordinates, with a centered
  20×20 optical area. Transform-based downscaling is not accepted.
- Keep geometry within the visual safe area; use optical centering.
- Geometry may exceed the nominal 2-unit margin only when required for optical
  balance and after visual review at small sizes.
- Some families are deliberately drawn to a 23-unit box centred on the canvas -
  `book_open_large`, `otzaria_icon`, `books_stacked` and `torah_scroll` - where
  the drawing is meant to *be* the icon rather than sit inside it. Half a unit
  of air is the minimum: less and a round terminal looks cropped at 16 px.
- The main-navigation pairs `search_24_*` and `otzaria_icon_2_page_24_*` use
  the standard optical area. The magnifier has an empty lens; the open book
  has two flat pages without an additional stacked-cover outline.

## Weight and shape

- Regular icons should visually match Fluent UI's regular weight, approximately
  the visual result of a 1.5-unit stroke before expansion.
- Convert strokes to closed, filled paths before committing.
- Use explicit `fill-rule` for shapes with interior holes.
- Avoid unnecessary groups, transforms, masks, clipping, and embedded styles.
- Prefer Fluent-like rounded joins/endings and consistent corner radii; compare
  related icons side by side instead of applying a radius mechanically.
- Keep meaningful gaps visible at common sizes (16, 20, 24, and 32 px).
- Keep gaps around 1.5 units or larger where possible so they survive 16 px
  rendering.
- Use whole or half-pixel coordinates intentionally; avoid accidental precision
  noise from editor exports.

## Regular and filled relationship

- A filled variant is added only when the product needs a selected/active state.
- A filled variant is an **inversion of its regular twin, not a redrawing of
  it**: every white area inside the icon except the one outside it turns black,
  every black line turns white, and a thin black line is added around the
  outermost white lines. Stated that way it needs no offset of the artwork, so
  the two cannot drift apart. `compose_sources.inverted()` is the one
  implementation; do not derive a filled icon any other way.
- The outer black line is 0.55 units, or 1.10 on the two `book_open` families
  whose covers are heavy enough that a finer line reads as a hairline. It is
  added outward only.
- Interior negative space may be simplified in filled variants, but the icon
  must remain recognizable at 16 px.
- Every icon ships both variants. Three families get there differently, and
  in each the pair is *derived*, never drawn twice:
  - **Letters** (`alef_*`, `beit*`, `tet*`). The solid drawing is the `_filled`;
    the `_regular` is the same letter outlined - its own boundary, 0.5 units
    across, kept inside the silhouette. A badge on an outlined letter is a ring
    with the mark as ink inside it; on the solid letter it is a disc with the
    mark knocked out. Never file a solid letter as `_regular`.
  - **Badged icons** (`book_add`, `clock_add`, `library_*`, `link_*`,
    `search_check`, `search_not_found`). The same rule as for the letters: the
    `_regular` carries its badge as a ring one unit thick with the mark as ink
    inside it, the icon is cut back from the ring, and the `_filled` keeps the
    solid disc with the mark knocked out. A solid disc with a cut-out mark
    reads as a black blot beside line art once the icon is shown at 48 px or
    more.
  - **Stroke icons** (links, lists, crosses, plain navigation magnifiers). The
    filled variant is the same drawing in the heavier weight: a link takes Fluent's filled chain, a list
    rule goes from 1.5 to 2.0 units tall. A regular drawn heavier than that is
    a filled icon and belongs under `_filled`.
  - **Multi-part icons** (`calendar_yahrzeit`). `inverted()` assumes one silhouette,
    so it is applied to each part, with a closed silhouette built where a part
    has none.

## Directionality

- Directional icons may have an RTL-mirrored counterpart; non-directional icons
  must not be mirrored automatically.
- Record intended mirroring in `match_text_direction`; do not infer it only from
  the current gallery language.

## Acceptance

Review at 16, 20, 24, 32, and 48 px in light/dark and LTR/RTL modes. Compare
baseline, perceived weight, spacing, corner language, and silhouette with nearby
official Fluent icons.
