# Review 48 — Problem discovery and submission triage

## Diagnosis

The problem, submission and user lists are already responsive and visually
consistent. The remaining friction is concentrated in small recovery and
orientation details that matter during repeated practice sessions.

### Five biggest hierarchy, density, friction and trust problems

1. **A plain search has no immediate clear action.** The user must submit the
   form and find the applied-filter chip before they can remove a query.
2. **The problem result count is visually present but not announced.** A
   keyboard or screen-reader user can change filters without receiving a clear
   result summary.
3. **The problem table has no caption.** Its column headers are understandable
   visually, but the table purpose and current result count are not exposed as
   one accessible label.
4. **The filter state is split across controls and chips.** Progress, advanced
   filters and search are all useful, but the user has to scan several rows to
   understand what is active.
5. **Submission triage depends heavily on colour.** Row tint and verdict bars
   are efficient for scanning, while the text label and score need to remain
   the primary meaning for colour-blind and low-contrast contexts.

## Lost, dead-end and hesitation points

- A user searching for one problem has no clear affordance until the search is
  submitted.
- A user with zero results may wonder whether the query or an older filter is
  responsible.
- A user navigating the problem table with a screen reader receives no concise
  table caption that includes the result count.
- A user scanning submissions can mistake a tinted row for a verdict without
  reading the result label, especially when a partial score is present.
- On mobile, compact rows place several metrics on one line, so labels must
  remain explicit when a value is absent or pending.

## Primary journey

1. **Problem list**. Find a candidate by name or ID. The primary CTA is Search.
   Secondary actions are Random and Filters and sorting.
2. **Refine**. Apply progress, category, point, type or editorial filters. The
   active state is summarized by removable chips and a live result count.
3. **Recover**. Clear the search directly from the query row or clear all
   filters from the summary and empty state.
4. **Open a problem**. The row link remains the primary action. Editorial,
   solved state and bookmark actions stay secondary.
5. **Inspect submissions**. Use the result label and score first, with row tint
   as a supporting scan cue. Filters and statistics remain available without
   hiding the current table context.

### Edge cases

- **Empty**. Keep the submitted query visible, announce that no problems match,
  and provide Clear filters.
- **Loading**. Preserve the form and focus. The result count should not claim a
  new value until the server response replaces the page.
- **Error**. Keep the query and open filter panel visible, mark the invalid
  field, and provide the existing recovery path.
- **Offline**. Do not add client-side filtering that could imply a result is
  authoritative. The existing server-rendered page remains unchanged.
- **Mid-flow exit**. Opening a problem preserves the existing return link and
  query parameters.

## Copy and content decisions

- Reuse the existing translated `Clear search` string.
- Keep `Problems (N)` as the visible count and expose the same text through a
  polite status region and table caption.
- Keep verdict labels and scores in submission rows. Row colour remains a
  supporting cue and is never the only state indicator.

## Visual and interaction contract

- The clear-search control is a 44px-equivalent ghost button in the query row.
- The result count uses `role="status"` and `aria-live="polite"` without
  changing the visual hierarchy.
- The problem table caption is visually hidden but contains the current count.
- No new colour tokens, gradients, icons or decorative cards are introduced.
- Existing focus rings, keyboard form submission, responsive wrapping and
  compact/super-compact density behavior remain unchanged.

## Verification criteria

- A plain problem search exposes a direct Clear search action and removes only
  the search parameter.
- Problem list result count and table caption remain synchronized in the
  server-rendered response.
- Empty, invalid-range and filtered problem states keep their current recovery
  behavior.
- Problem and submission browser suites pass in Chromium and Firefox.
- Django problem-list and practice tests pass, with no schema or judge logic
  changes.
- Desktop and mobile screenshots show no overflow or clipped controls.
