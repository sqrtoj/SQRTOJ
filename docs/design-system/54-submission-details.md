# Review 51 — Submission list and detail

## Scope

The submission journey is the path from a filtered history to a result report,
source, compiler diagnostics, testcase feedback, and a safe resubmission. This
review covers the list, status report, source reader, pending updates, and
permission-denied states at 1440px and 390px.

## Audit findings

1. The list already gives an owner or authorized reviewer a direct submission
   link, while protected rows remain plain text. This is the correct permission
   boundary, but the visible result must use the same vocabulary after opening
   the link.
2. In-progress submissions are grouped as `Pending` in the list and filter
   controls, but the detail heading uses the technical labels `Queued`,
   `Processing`, or `Grading`. The mismatch creates uncertainty about whether
   the result changed while the report loaded.
3. A pending report has a clear refresh fallback and live-update region, but its
   primary state should be readable before scripts load. The report must retain
   the pending label, refresh action, and skeleton without depending on polling.
4. The source reader and report share navigation, copy, line anchors, and
   responsive overflow handling. Long problem names and long source lines must
   wrap or scroll within their own surface without widening the page.
5. Permission-denied details intentionally return a 403 message. The message
   needs to preserve a useful route back to the problem or submission history,
   so the user is never left at a dead end.

## Primary journey

1. **Submission history** — find a result using username, problem, verdict,
   language, date, or organization filters. The primary action is opening the
   submission ID or verdict. Secondary actions are source, diff, contest, and
   management tools. Empty results keep the filters and offer problem browsing.
2. **Status report** — understand the verdict, score, language, runtime, memory,
   and available actions. The primary action is inspecting failed cases or
   source. Secondary actions are resubmit, compare, rejudge, or return to the
   filtered history.
3. **Pending report** — show one user-facing `Pending` state for every in-progress
   technical status. Keep refresh and live updates available. If polling fails,
   preserve the last report and expose an explicit reload or retry.
4. **Testcase report** — scan the result summary, jump to a case, filter failed
   cases, and expand feedback. Long input and output stay inside scrollable
   regions. Hidden testcase permissions explain that details are unavailable.
5. **Source reader** — inspect, copy, wrap, jump to a line, and return to status.
   File-only submissions offer download. If the source is unavailable, explain
   why and retain the back link.

## Decision branches and edge cases

- `QU`, `P`, and `G` share the visible `Pending` label while their technical
  status remains available to filters, polling, and staff tools.
- A graded partial result displays both verdict and score. A zero score retains
  the verdict color and does not imply that the submission is pending.
- Compiler errors show mapped source locations when possible and keep the full
  compiler log when a location cannot be mapped.
- Empty, loading, offline, changed, and unauthorized states retain a recovery
  action or a route back to a meaningful parent.
- Mid-flow exit from source, testcase expansion, or a resubmission prompt keeps
  the submission history query in the back link where one exists.

## Implementation contract

- Keep `Submission.IN_PROGRESS_GRADING_STATUS` as the source of truth for
  technical states.
- Localize the shared visible label through the existing verdict macro.
- Preserve result codes, `data-status`, polling URLs, permissions, CSRF, and
  no-JavaScript fallbacks.
- Regression coverage must assert the detail page and live fragment use
  `Pending` for all three in-progress statuses and retain the technical status
  attribute.

## Responsive and accessibility acceptance

- Chromium and Firefox pass at 1440×900 and 390×844.
- The verdict heading, refresh action, back link, source link, and testcase
  controls are keyboard reachable with visible focus.
- No horizontal overflow occurs on list, report, or source routes.
- `Pending` is exposed as text and status updates do not rely on color alone.
- Permission-denied pages expose a useful link and a clear heading.
