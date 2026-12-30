# Review 58 — Content and long-table polish

This pass closes the remaining visible part of Phase 6e without changing
content models or table behavior.

## Decisions

- Empty flat pages use the shared `empty-state` treatment and a real secondary
  action. The state remains useful with styles disabled and keeps the return
  path obvious.
- The `/shop/` flat page gets a CSS-only section rhythm. Heading-led sections
  receive a surface, a border and a consistent interior inset. Existing
  Markdown remains the source of truth, so administrators do not need to
  rewrite content or learn a new authoring format.
- Authoring and data tables marked `data-scrollable` keep their header visible
  while the user scans rows. The submission list gets the same behavior on
  desktop. Standings retain their dedicated sticky-header implementation.
- Long handles stay on one line where the row has limited width and use an
  ellipsis. The full value remains available through the link text and browser
  selection, and the row keeps its existing keyboard target.

## Verification

- The flat-page test asserts the shared empty state and secondary return action.
- Style builds must pass for Warm Harvest and Summer in both light and dark
  modes.
- Responsive checks cover the shop shell, submission list and a long-handle
  ranking at 1440px and 390px.
