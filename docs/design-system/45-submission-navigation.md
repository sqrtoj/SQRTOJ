# Review 42 — return to a submission in context

## Diagnosis

I followed an authorized reader from a six-result AC/WA search to a
report, source and comparison in the local judge. I also followed the
same links as a staff member. With three rows per page the first page held
#14, #12 and #11. Page two held #10, #9 and #8. Before the change the
report for #12 led to the statement, even after visiting the comparison
with #11. These are local observations.

1. An ID and a verdict open the same report, but both lose the list.
   The existing back link leads to the problem.
2. The Submissions action goes to one user's attempts on that problem.
   A contest, organization, best-solutions view, date or language filter
   can silently disappear here.
3. A compiler line, a new report fragment or a comparison adds another
   step. After opening the earlier file, browser history may require
   several steps and is unavailable in a new tab.
4. New submissions move a row down the page. An old page number alone
   cannot recover it, and a pending result can leave the search entirely.
5. List requests can include staff actions and live-update parameters. A
   return link that copies a raw request may replay those actions. A
   clipboard action should share only the chosen submission.

## Journey and acceptance

| # | Screen and intent | Primary action | Alternative or recovery |
| --- | --- | --- | --- |
| 1 | Search a list | Open a visible ID or verdict with its applied filters and page. | Keep the same search when opening source directly, including in another tab. Unsaved edits remain in the original form. |
| 2 | Review a result | Return to the originating list in one step. | Keep the problem title linked and the per-problem history available. Direct links keep their usual destination. |
| 3 | Check a source file | Move between report and source without losing the list. | File downloads, raw source, staff actions and resubmission keep their own URLs and permissions. |
| 4 | Investigate a compiler error | Open the exact line in the reader. | Preserve the return path after refresh, retry or a delayed verdict. Keep the report available offline. |
| 5 | Compare two versions | Return to the original list or report. | Opening either file or a changed line retains the original row, including from an older version. |
| 6 | Share a result | Copy a direct link without the search parameters. | Show inline copy feedback. Keep ordinary links usable when scripting or clipboard access is unavailable. |
| 7 | Return by keyboard | Land on the row with visible focus clear of sticky headers. | Keep normal Tab order and a visible row target without scripts. |
| 8 | Recover a moving result | If newer entries displace a matching chronological result, locate its new page. | Respect the original order of ranked results. Explain a missing row without confirming hidden data or clearing filters. |
| 9 | Resume a live list | Keep links in new rows consistent with those initially rendered. | Avoid updating a row under keyboard focus. Do not restart paused updates or remove the offline recovery controls. |
| 10 | Change scope or leave | Keep the applied filters on paging and strip one-time focus metadata. | Validate internal list routes and filter keys. Ignore malformed context, external URLs and action parameters. Recheck visibility at every destination. |

## Presentation and verification

Use the existing back link, small text, tabular IDs, inline feedback,
Font Awesome and focus styles. Keep the action near the page title,
without adding a panel, fixed footer or loading step. Use existing
4/8/16px spacing and 44px touch targets. Check both palettes, modes,
languages, keyboard traversal, no scripts, a denied clipboard, live
replacement and a result leaving the filter. Include 390 and 1440px and
fixtures spanning more than one page. Check direct URLs and actions in
addition to the contextual path. No new storage, migrations or polling.

## Design details

- Use a short return link on the same line as the problem or report link.
  The original ID distinguishes the starting point from an older file in
  a comparison. Keep direct entries unchanged. A link icon shares the
  current resource and announces success or failure without a popup.
- Generate links from the applied search. A list is one of the known
  submission routes. Build the destination again with Django routing.
  The live and first render should agree. Preserve repeated language and
  result choices, dates, organization, contest start and statistics order.
  Exclude reload, export, review and rejudge parameters.
- Restore a row with a native fragment and visible focus. Keep the
  user's existing tab order. An unavailable attempt leaves the filters
  intact and the reader near the results, with no claim that the ID exists.
  A list ordered by score and time keeps its page and ranking.
- Load no new library. Use the shared heading, local icon font, copy
  feedback and live-update controls. Reading a report should not add a
  database lookup for the originating list. Resolve moved rows only on
  the return trip with the reader's current permissions.

## Re-audit

- The filtered search, second page, report, compiler lines, source and
  both sides of the comparison kept the original row. The browser tests
  also covered moving and missing rows, denied clipboard access, native
  navigation without scripts and recovery after a connection loss.
- Chromium and Firefox each covered 272 local page loads, 152 focus
  checks, 312 keyboard actions and 28 axe scans at 390 and 1440px. The
  compiler check covered 16 flows across both languages and engines.
  The event dispatcher used test events. These checks made no live writes.
- A repeat run with the same 925 browser inputs passed all 162 tests.
  Django ran 657 tests with three skips. The system check and flake8
  passed. A subsequent return can still miss a busy row that moves twice.
  The message preserves the search and leaves the user in control.
- The next review addresses how verdict colors can contradict the score,
  how a long handle can wrap by one character, and how to scan results
  without losing the surrounding question or contest.
