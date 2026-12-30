# Review 46 — submission list hierarchy and result reading

## Diagnosis before editing

The submissions route was checked at 1440px and 390px in Firefox with the
existing local fixtures, in both light and dark modes. The table already keeps
the full row tint, stacked timestamp, compact density rules and live update
recovery. Three presentation problems remain.

1. The statistics disclosure uses a color dot and a number. A reader can see
   categories, but cannot compare their proportions without doing the math.
2. Rows in progress expose implementation states such as `Queued` and
   `Grading`. They are the same user-facing state and should share one label,
   one color and one filter vocabulary.
3. The table has an accessible label but no caption that explains the current
   result set. A short count gives the user an immediate orientation after a
   filter, empty result or live refresh.
4. Problem codes can wrap independently from the title on narrow layouts,
   making the code harder to scan as a stable identifier.
5. The statistics chart is redundant with the category list and competes with
   the exact counts in a small popover.

## Journey and ten decisions

| # | Screen or step | Decision and recovery |
| --- | --- | --- |
| 1 | Open submissions | Keep the title, search fields and current GET route unchanged. |
| 2 | Refine by status | Use one `Pending` label for queued, processing and grading rows. |
| 3 | Refine by language | Preserve multi-select, native disclosure and the existing Apply action. |
| 4 | Inspect statistics | Show exact counts with proportional, color-coded bars and text labels. |
| 5 | Refresh statistics | Update counts and bar widths from the same validated snapshot. Keep the last good view on error. |
| 6 | Read a result row | Keep the verdict and score together. The row tint remains a secondary cue. |
| 7 | Scan a long problem | Keep the identifier intact and allow only the title to wrap naturally. |
| 8 | Read an empty view | Keep the existing empty action and expose the count as zero. |
| 9 | Use live updates | Preserve focus, filters, row actions and the current snapshot contract. |
| 10 | Leave or return | Keep all existing links, pagination and contextual query parameters. |

## Visual and interaction contract

Use the existing token system, local Bricolage Grotesque, Font Awesome and the
current Warm Harvest and Summer palettes. The statistics bars use each verdict
token for the fill and keep the category text and exact count readable in both
themes. The bars are decorative only and have `aria-hidden`, while the labels
and counts remain the accessible source of truth. The `Pending` label is
translated and uses the existing progress color. No new request, storage,
dependency, database field or polling behavior is introduced.

The chart is removed. Proportional bars provide the comparison cue beside each
exact count without adding a second visualization that needs separate sizing,
color interpretation or live-update logic. The count sits in a visually hidden table caption so screen readers receive a
useful orientation without adding another competing heading on screen. The
table remains a semantic table on wide screens and keeps the existing grid
reflow on narrow containers. Focus, hover, disabled, offline and live-update
states retain their current behavior.

## Verification

Check the list in Firefox at 1440px and 390px in light and dark modes. Verify
that statistics bars render from the initial snapshot and update after a live
snapshot, malformed statistics keep the last valid values, `Pending` appears
for QU, P and G rows, long codes stay intact, and the table caption does not
change layout. Run the submission Django tests, browser interaction tests,
style builds, translation validation and `git diff --check`.
