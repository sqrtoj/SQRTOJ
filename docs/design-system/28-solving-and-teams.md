# Review 25 — solving, reading and finding a team

## Diagnosis before editing

Reviewed the signed-in practice route, editorial, contest and both types
of leaderboard, then the organization directory as a visitor, member and
manager. Repeated at 1440 × 900 and 390 × 844 with light and dark themes.
Priority follows the tasks on these routes. No production telemetry was used.

1. The same problem says `1.0s` and `64M` on its page and `1 s` and
   `64 MB` in the contest. The print view adds a third combination.
   The source editor names the compiler but omits the limits that apply
   to the selected language. Guessing which override applies is risky.
2. The editorial links to the statement twice before showing the author.
   It has no direct path to the editor or the reader's attempts. After
   reading a long solution the next action is to write a comment.
3. On the phone, round information, five tabs, a separate join line,
   the past-tense status and a long date sentence precede the tasks.
   The time a contest ended is harder to derive than the time it began.
4. The mobile leaderboard wraps real names inside a narrow column. A
   handle, two-line name, solved count and school can take four separate
   lines plus padding. An organization has neither the site's handle
   lookup nor the shortcut back to one's own rank. Ties across its pages
   are renumbered.
5. A directory of very similar school names offers only sorting. A member
   sees their school twice. There is no visible distinction between direct
   entry and applying until after navigation. A school with no bio or
   visible posts leaves the visitor with two numbers and a large blank area.

## Ten changes in journey order

| # | Screen and purpose | Primary action | Other actions, branches and exits |
| --- | --- | --- | --- |
| 1 | Statement, print and booklet. Check the constraints. | Read seconds and MB in the same format. | Keep per-language exceptions, exact KiB on hover, partial points, file names and print readability. |
| 2 | Editor and quick submission. Check the selected runtime. | Change language and read its actual time and memory next to the compiler. | Reuse the judge's problem and language pair. Use problem defaults when there is no exception. Keep the server choice on retry, restore, resubmit and file-only mode. No additional network round trip for a change. |
| 3 | Editorial. Return to a solution after reading. | Go to the editor at the end of the explanation. | One link back to the problem, a history link for prior attempts, a sign-in return path and a status link when judging is unavailable. Preserve the unsolved warning, authors, moderation links and contest restrictions. |
| 4 | Contest navigation. Reach tasks, standings and submissions. | Keep the primary destinations visible on a phone. | Keep the current destination and the other permitted reports reachable with the keyboard and without script. Leave and join remain distinct forms. Preserve codes, hidden standings, management and Back. |
| 5 | Contest overview. Decide whether to enter. | Read the local start and end and the current state together. | Keep the timezone, virtual participation, elapsed/remaining time, per-entry allowance, live clock, rules and calendar. Keep the first task higher than in the phone baseline. |
| 6 | Members and contributors. Compare adjacent rows. | Read handle and scores on the first line at 390px. | Align secondary data without clipping long names or affiliations. Preserve rating colours, sort controls, ties, compact spacing and large targets. Keep contest tables independent. |
| 7 | Organization list. Locate a school. | Look up a name, short name or slug with a native GET form. | Keep the query through sort, clear a miss and return to the list. Unlisted results can only appear among the viewer's own memberships. |
| 8 | Directory results. Choose where to join. | Scan direct entry, request, pending and member states before opening. | Preserve links to one's own schools and to each roster. Show only the viewer's pending state. Never include codes, reasons or other applicants. |
| 9 | Organization home. Understand the group. | Open a listed member or the roster where a description and news would otherwise be empty. | Use a small sample from the same visible roster. Keep the owner tools, existing body, news, request and join controls. Offer a usable way out with zero listed members. |
| 10 | Organization ranking. Find a teammate or oneself. | Find an exact handle across pages with the selected sort. | Use scoped suggestions and rank only listed members of this organization. Check member-search permission on the server. Respect the subdomain, null scores, ties, admin removal, keyboard focus on return, missing handles and disabled script. |

## Layout, states and acceptance

Use the existing five palette inputs, local Bricolage Grotesque, tabular
numbers, 4/8/12/16/24/32/48/64px spaces, 13/14px metadata, 16px body,
18/22px groups and 28/36px titles. Keep the page flat with one reading
surface. Use the raised surface for controls and existing menus, the accent
for a current route and the established rating colours for handles. Keep
focus outlines, hover and pressed feedback, 44px controls, disabled states
and inline recovery. Compact mode reduces gaps while preserving targets.

Keep the editor and draft in place through a resize or failed fetch.
Use server-rendered content for a first visit. While looking up a handle,
keep the existing rows, cancel stale suggestions and announce unavailable
or offline results. No automatic resubmission. A failed search must preserve
scope and the typed value. Verify 320/390/1440px, increased text, both
browsers, both densities, English and Vietnamese, disabled JS, keyboard
navigation and account boundaries. Recheck page length and script cost.

## Baseline and screen-specific checks

At 390px the regular contest header occupies 186px and its first table
starts at y=483. The leaderboard takes 944px for eight people. The editor
starts at y=342 after a desktop-to-phone resize. Compare the same fixtures
after implementation. The reading surface must keep its width in print.

- Give the primary round tabs one row where possible. Put secondary reports
  in one disclosure when they would wrap. A second row is acceptable at
  enlarged type. Avoid horizontal scrolling for navigation. The menu must
  preserve the current destination and close on Escape with focus returned.
- Show both local dates if the round crosses midnight. Keep precise times
  in machine-readable markup and preserve the active participation timer.
- Use space beside the compiler for limits, with explicit accessible names.
  Put metadata on its own line on narrow screens. A keyboard change must
  announce the new values without moving the editor or replacing drafts.
- Keep secondary identity information in a readable row under the handle.
  Ensure removing a member remains a separate confirmed POST. Use a
  dedicated scoped handle lookup with no cross-site suggestions.
- A directory query must work with only HTML. Do not display a nonmember's
  unlisted organization, pending reason, access code or private post. Only
  show names, handles and public scores already visible in the roster.

## Follow-up audit

Measured the same fixtures before and after. At 390px the eight-member
table went from 944 to 670px, the contributor table from 788 to 670px
and the round navigation from 186 to 115px. The first task moves up
102px, the editorial text 40px. At 1440px the member table went from
555 to 471px. The searchable directory adds 22px. The editor starts
2px lower after a resize. These are layout comparisons on local data.

- Both engines exercised the report menu with Tab, Shift+Tab, Escape,
  Back, viewport changes and scripting disabled. A closed menu initially
  looked like clipped text to the geometry probe. When opened at 390px,
  its links measured 246 × 44px. The narrow table headings are deliberately
  visually hidden. The wide staff tag editor still scrolls inside a
  labelled, keyboard-reachable region.
- Verified runtime changes in the editor and in the real quick-submit
  form mounted in a test dialog. Switching the dialog to Python leaves
  the parent C++ selection alone. Also checked the booklet and print
  styles. No request went to a live judge.
- Tested organization search, a missing handle, request failures and
  offline suggestions. Rechecked permission boundaries, canonical handles,
  account changes, equal scores spanning pages, long names and 200% text.
  The public roster stays readable to visitors. Search suggestions and
  lookup are restricted to members and managers.
- The Django run covered 502 tests with three skips. The optional
  newsletter suite passed separately (three tests). The Node browser
  suite passed all 72 tests. Built all four stylesheets and checked
  translations, JS syntax, Python lint and the original logo files.
- Repeated 371 cases in Warm / regular / VI and Summer / compact / EN
  at 1440, 390 and 320px. Automated accessibility scans ran at the
  first two widths. Retested seven error pages with the server palette
  set explicitly and 43 supplementary cases per palette. No outstanding
  automated failures. This does not cover all screen reader behaviour.
- In Chromium with cache disabled, three runs per viewport across 15
  local routes yielded 90 navigations, zero horizontal overflow and a
  maximum layout shift score of 0.0282 (rounded up). Median LCP over
  the original ten routes was 184ms, previously 196ms. The five added
  routes had median LCP of 128–160ms by viewport. All 17 long tasks
  were on the staff ticket edit page. Treat timings as a local baseline.
  The ranking page added 5,948 decoded CSS bytes and the editor added
  735 JS bytes. The mobile problem statement kept a zero shift score.
