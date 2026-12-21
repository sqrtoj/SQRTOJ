# Review 32 — Super Compact

## Five findings

1. A switch only describes two states. Repeated clicks would hide the third
   option and make it hard to return to the original layout.
2. Compact already removes padding from submission and ranking rows. Links
   still set a 44px minimum, so removing another gap alone saves no rows.
3. A two-line timestamp, Vietnamese labels, partial verdicts and long problem
   names set real lower bounds. Fixed row heights risk clipping information.
4. Touch users and pointer users have different target needs. Reducing every
   control would make voting, code entry and account recovery harder.
5. A restored page, separate staff window or floating editor can display a
   stale choice. Guest and account settings must stay separate.

## Decisions and acceptance

| # | Screen or step | Primary action | Secondary path and edge cases |
| --- | --- | --- | --- |
| 1 | Guest navigation | Pick a density from the icon | Use the labelled selector in the overflow menu on phones. Hide the control without JS. |
| 2 | Account and staff menus | Select Default, Compact or Super Compact | Use a native select with a visible label and keyboard selection. Default clears the override. |
| 3 | First paint | Read the device preference for this account | Accept the existing compact value. Unknown values and unavailable storage use default. |
| 4 | Feed and detail pages | Read posts with tighter vertical gaps | Keep the full text, vote targets, comments and account block. Do not shrink body text. |
| 5 | Practice | Scan more problems | Keep aliases, scores, accessible save controls and all search filters. Allow names to wrap. |
| 6 | Submissions | Compare outcomes | Retain the two-line timestamp, score with verdict, units and staff tools. Let rows grow. |
| 7 | Members and standings | Scan ranks | Preserve sticky offsets, names, rating and links to details. |
| 8 | Administration | Select records or review history | Keep selection, forms and destructive confirmations independent of density. |
| 9 | Code workspace | Open the floating editor | Inherit the current density without changing code size or resetting drafts. |
| 10 | Navigate away and back | Restore the selection on return and across tabs | Remain usable offline and with blocked storage. Do not send a server request or share between accounts. |

Super Compact uses 8px section and heading gaps, 8px feed padding, 12px
panel padding and zero extra table row padding. On wide screens with a fine
pointer only, a data row can shrink to 32px. Retain 44px targets on touch
and narrow screens, in navigation, on forms and for votes. Use the existing
five palette inputs, focus ring and type scale. Test both palettes, light
and dark, 1440 and 390px, 200% text, keyboard and blocked storage. Measure
row heights and inspect real records with long labels.
