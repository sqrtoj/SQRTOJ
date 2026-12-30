# Review 43 — Read results, contest terms and problem actions

## Diagnosis before editing

The reports come from the submitted examples and a check of the current
rendered search, templates and styles. They are usability observations,
not frequency estimates.

1. A failed answer worth half credit can look like a partial accept.
   The public and staff lists default to a score scale. The two outcomes
   require different next steps even when their points match.
2. The results panel gives every category the same thin bar. Small
   categories are hard to locate. It also asks readers to switch between
   two different meanings of color on the same screen.
3. A fixed 11% handle column can move one character to a new line, even
   with spare space in the title column. An unlimited minimum width
   would make exceptional names crowd out the problem and actions.
4. Visibility and rating terms sit beneath tags and countdowns in muted
   text. A 26,668-day window hides the useful information, its end date.
   A personal attempt can also end before the contest closes.
5. The problem rail reserves a touch row for each staff action on desktop.
   In Super Compact the space between these links exceeds the gap between
   limits, and the limits themselves can touch the submit button. In the
   index a long title can strand its final words and code on two more lines.

## Journey and ten decisions

| # | Screen and purpose | Primary action | Secondary action, branch or recovery |
| --- | --- | --- | --- |
| 1 | Submissions, identify the outcome | Open a verdict with its own row tint | Read the earned score independently. Remove the score preference, including on live replacement and reload. |
| 2 | Staff results, review a batch | Select a row | Keep the result label legible when selected. Keep change, sort and confirmation permissions. |
| 3 | Standings, resolver and results, identify pending work | Read the blue pending cue | Preserve the freeze warning and hidden results. Keep yellow for PA, use a neutral lock treatment for Frozen, and keep text or a symbol with each color. |
| 4 | Statistics, compare the current counts | Open the pie chart | Keep exact counts and labels beside it and collapse zero categories. Use the same authorized snapshot for both views. |
| 5 | Refresh statistics, keep a trustworthy total | Retry when stale | Keep the last valid snapshot during loading, malformed data or offline use. Clear it on access loss. Support zero, single-category and no-script views. Escape returns focus. |
| 6 | Attempts, identify the author | Follow a full handle | Leave room for the flower and badge. Give ordinary names one line. Wrap exceptional names within their column without ellipses or a page scrollbar. |
| 7 | Contest list, assess access and rating | Open an eligible contest | Put labeled hidden and rated indicators next to the title, including on the detail page. Keep private and organization constraints distinct. |
| 8 | Contest information, plan participation | Check start and end in local time | Use dates for distant deadlines and concise clocks for nearer ones. Retain exact times, personal windows, registration, virtual participation and calendar export. |
| 9 | Problem index, scan a dense list | Open the title | Allow the short code and lock to share the last title line in Super Compact. Preserve saved-list undo, solved status and mobile group labels. |
| 10 | Statement, find resources or staff tools | Submit or resume | Tighten secondary desktop links. Keep keyboard order, native disclosures, resource limits and ticket counts. Leave or return via the existing filtered list. |

The home reference groups schedules with progress. Keep the existing
blog-first layout and account summary, using the same date policy on the
home schedule. Do not imply an invented goal, streak or personal deadline.

## Visual and interaction contract

Use the existing five theme inputs, local Bricolage Grotesque and Font
Awesome. Derived verdict hues mean the same thing across four builds.
The pie uses hard stops proportional to counts, with no decorative shading.
Keep 4, 8, 12, 16, 24 and 32px spacing, 13px secondary measurements,
14px controls, 16px body and 18–20px titles. Use the canvas for rows,
a raised surface only for the open panel and a stronger tint on the result.
Use at least 32px for secondary mouse links and 44px for coarse pointers.
Keep visible focus, hover, active, disabled and inline error behavior.
No new loader for server-rendered controls. The existing snapshot holds
its size during loading. No new request, dependency, query or migration.

Check Chromium and Firefox, 1440px and 390px including large text, both
languages and palettes, light and dark, all densities, with and without
scripts. Include keyboard opening and dismissal, an offline retry, partial
WA, pending rejudge, long names and a long contest. Verify the release
against the same paths without submitting a form on the live database.
