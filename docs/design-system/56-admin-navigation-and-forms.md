# Review 53 — Administration navigation, lists, and forms

## Scope

This review covers the staff dashboard, model directories, change lists, and a
long problem change form at 1440×900 and 390×844. It focuses on orientation,
content density, table recovery, form section navigation, keyboard reachability,
and safe save controls. The audit uses the QA fixture at `/admin/` and preserves
Django admin permissions, CSRF, actions, redirects, and form semantics.

## Audit findings

1. The staff header exposes `All sections` as a search icon on narrow screens.
   The control has an accessible name, but the visible affordance does not tell a
   staff user that it opens the full model directory. This makes the primary
   recovery path harder to discover on a phone.
2. Change-list tables correctly keep their key column visible and provide
   previous/next column controls, while the rest of the table scrolls in its own
   region. The arrows have accessible names, but the visual bar has no short
   label explaining that more columns are available. A first-time mobile user
   can mistake the clipped table for missing data.
3. Long forms have a useful section picker and a bottom save row. On mobile the
   save row is reachable and the save-options menu remains usable, but the
   user must traverse a very long form before finding it. The section picker
   should remain the main jump mechanism rather than adding a second persistent
   action bar that could obscure fields.
4. The dashboard and change lists already use grouped navigation, result counts,
   sticky record keys, and responsive submission rows. Those patterns should be
   retained. No confirmed page-level overflow, console error, response error, or
   permission regression was found in the audited routes.
5. Admin list and form labels, focused controls, and result colors are already
   tokenized. The remaining changes should be small discovery improvements and
   must not introduce decorative cards, extra badges, or new color tokens.

## Primary staff journeys

1. **Open an admin area** — enter the dashboard, use the visible sidebar on wide
   screens or the labeled `All sections` control on narrow screens, then choose a
   model. The primary CTA is the section or model link. Secondary actions are
   `View site`, theme, density, language, and account controls.
2. **Find and review records** — open a change list, search or filter, inspect
   the result count, use the record key, and move through additional columns if
   needed. The primary CTA is the record link. Secondary actions are search,
   filters, sort, bulk actions, pagination, and `View on site`.
3. **Edit a record safely** — open a record or add form, use the section picker
   to jump to a field group, correct inline validation, and save. The primary
   CTA is `Save`. Secondary actions are `Save and continue editing`, `Save and
   add another`, add/remove inline rows, and the parent-list link.
4. **Recover from an edge state** — preserve the query after a search, show a
   no-match message with clear search, expose offline messaging without losing
   the draft, and keep permission or validation errors attached to their field
   and section.

## Decision branches and edge cases

- A staff user with limited permissions sees only authorized sections and model
  links. The directory remains searchable and an empty directory explains the
  missing permission.
- A narrow change list keeps the record key in view, exposes a local horizontal
  scroll region, and uses previous/next column controls. The page itself must
  not widen.
- A search with no results retains the query and exposes `Clear search`. Active
  filters retain their values and expose `Clear filters`.
- A long form with validation errors marks the affected section in the picker,
  focuses the first invalid field, and keeps all entered values. A form with no
  JavaScript retains all sections and native controls.
- A failed or offline save leaves the draft in place, shows a clear status, and
  avoids claiming that the record was saved. A successful save preserves the
  existing Django redirect contract.
- Escape closes open header, filter, section, and save-option menus and returns
  focus to the menu trigger. A mid-flow exit uses the existing parent link or
  browser history without dropping permissions or query parameters.

## Implementation contract

- Keep the existing Font Awesome icon, SQRTOJ logo, Bricolage Grotesque font,
  tokenized palette, light/dark themes, density modes, semantic links, native
  details menus, and Django-generated forms.
- Make the narrow header's section control visibly discoverable while retaining
  the full accessible label and keyboard shortcut.
- Add a concise translated `More columns` label to the existing local table
  navigation bar. Keep the arrows, `aria-controls`, scroll behavior, and sticky
  key column unchanged.
- Do not change model permissions, action names, POST targets, CSRF tokens,
  query parameters, save redirects, or table data.

## Responsive and accessibility acceptance

- Chromium and Firefox pass at 1440×900 and 390×844 in light and dark themes.
- The narrow header visibly identifies the section directory and its trigger
  has a unique accessible name.
- A horizontally scrollable result table exposes the `More columns` label and
  keeps its previous/next controls keyboard reachable with visible focus.
- Search, filters, result links, bulk controls, section links, and all save
  controls remain keyboard reachable with no focus trap.
- No page-level horizontal overflow occurs. A table may scroll only inside its
  own labeled region.
- No JavaScript preserves navigation, form fields, native validation, and save
  controls. Offline and validation messages remain visible and specific.
