# Review 35 — following submissions

## Five findings before changes

1. The public standings at 390px used 138px to repeat the freeze duration.
   The clock and question mark shared a yellow background. A queued run
   and a hidden result require different decisions.
2. The statistics split full credit, PA and Pending. The public status
   selector bundled AC with PA and omitted the queue. A rejudge can
   temporarily carry a previous verdict.
3. Updating a selected timestamp cleared a 19-character selection in
   Chromium and a 21-character selection in Firefox. Three inserts above
   the viewport kept the test row in place in both browsers. Keep native
   scroll anchoring. Protect the selection and offer a pause for comparisons.
4. In a simulated disconnection, both browsers cleared the warning on
   reconnect with zero reads. The server retains a bounded event history.
   Going offline before socket close left the reader without a warning.
5. A failed row, 55 distinct events in a burst and a lost connection all
   led to the same reload link. Reloading loses edits in the search fields.
   Timed statistics also ran with the panel closed.

## Journey and ten priorities

| # | Screen and purpose | Primary action | Secondary path and recovery |
| --- | --- | --- | --- |
| 1 | Contest standings | Distinguish hidden results from pending judging | Keep the duration once, retain the accessible legend and hide the notice on unfreeze. Never infer a hidden result. |
| 2 | Submission status filter | Select all pending runs together | Include queued, processing and grading. Drop a row when it finishes. Keep staff status choices. |
| 3 | Score review | Separate full AC from partial AC | Retain existing AC + PA links. Keep a partially scored WA or RTE under its actual verdict. Preserve repeated filters and the scope of batch actions. |
| 4 | Filter menus | Apply choices from the open menu | Keep a native GET form, tab links, removable filters and the current day. Support Escape, keyboard and no script. |
| 5 | Live first page | Pause for comparison and resume on demand | Keep the current rows and filters. Discard late replies. Resume from a fresh authorized page. No persistent preference or background polling while paused. |
| 6 | Reading a row | Select text, open actions or follow a link | Defer replacement while a selection or keyboard target depends on a row. Preserve scrolling. Coalesce repeated events. |
| 7 | Network loss | Read the last visible page offline | Distinguish offline, disconnected and failed refresh. On return, reconcile with the server even if the event buffer missed a run. |
| 8 | Manual refresh | Retry in place without retyping a search | Keep unsubmitted edits outside the refreshed results. Reuse the applied URL, permissions and paging. Validate the reply before replacing rows. Offer a normal reload on failure. |
| 9 | Bursts and page return | Catch up in one read | Bound queued IDs. Handle a hidden tab, page cache restoration, empty results, lost access and events arriving during a read. No work after page exit. |
| 10 | Result breakdown | Open statistics while following a run | Defer background reads while closed. Keep retry independent of row errors. Use the existing visibility rules and avoid reporting stale counts for a pending-only filter. |

## Presentation and acceptance

Use the existing five palette inputs, 4/8/12/16/24/32/48/64px spacing,
13/14px support text, 16px body, 18/22px emphasis and 28/36px titles.
Keep the actions beside pagination, with local Font Awesome icons and
44px targets. Use labels, visible focus, hover, pressed and busy states.
Keep readable rows in place during refresh and announce changes politely.
The static list, historical pages and best solutions must remain usable
without a live channel. Keep the account, score colours and density intact.

Exercise both palettes and both modes at 1440 and 390px with keyboard
and pointer, then check 320px, enlarged text and touch. Test the server
filter against marked-up rows, statistics and active contest scope. Use
isolated fixtures for event injection, disconnection, private attempts,
rejudging and expired sessions. Verify the release with read-only requests.

## Follow-up findings

- Refresh during a pause used to lose the request if the reader selected text
  before the response arrived. Keep a single refresh pending, explain the
  wait and reconcile when the reader leaves the row or clears the selection.
  The feed stays paused. Opening statistics can read the updated breakdown.
- The filtered list hid a run at freeze while its breakdown continued to
  count it. Reuse the list query and include the currently visible contest
  and problem IDs in the aggregate cache key. Personal results, the pending
  queue and a single day's history use fresh counts. Keep the existing
  site-wide aggregate separate and explicitly labelled.
- At narrow widths keep tab order aligned with the submission ID, author,
  task, result and actions. Use a separate action column on tablets, allow
  the tools to wrap at high zoom and test six-digit IDs with long handles.
- Skip the filter's scroll containers in the tab order. On Firefox, Tab
  from Status now lands on AC. Shift+Tab follows the same choices in reverse.
- A disconnected event stream used to cancel a manual HTTP refresh even
  while the page was online. Finish that read and keep a paused list still.
  When following live events, reconcile once the stream reconnects.
