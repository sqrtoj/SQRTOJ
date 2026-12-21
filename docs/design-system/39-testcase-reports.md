# Review 36 — investigating a submission

## Five findings before editing the UI

1. **A broken link at the end of a run.** Both browsers returned HTTP 500
   for a compilation error with no compiler output. The ANSI converter
   expects text, but the stored error is nullable.
2. **An ambiguous count.** Filtering four cases down to two in the second
   batch still reported four cases. A reader has to count rows and match
   the first failure link to an opaque database ID.
3. **A long way back to the next failure.** The first failure link works
   with a keyboard. There is no way to move to the next error or to find
   a specific case by its printed number. On a phone the first case starts
   567px down the page and a row can occupy 61px.
4. **Missing feedback.** With scripts disabled, all three disclosures on
   the mixed report were inert and all three feedback rows were hidden.
   With scripts enabled, selecting 22 characters of feedback and receiving
   a judge event reduced the selection to zero in both browsers.
5. **Uncertain state after interruption.** The global offline warning
   appeared while the report still announced that it was waiting for the
   judge. The pending run had no manual refresh. The fragment lacked a
   cache directive and the client treated loss of access as a retryable
   network error.

The release check also isolated a separate issue on the home page and
member list. The stored miniature for SQRTOJ Admins points at the main
site, which denied the request from the test origin. Use the current
release's original logo for this exact asset in handles and profile awards.
Leave unrelated URLs alone. No database update is needed.

## Journey and ten priorities

| # | Screen and purpose | Primary action | Secondary path and edge cases |
| --- | --- | --- | --- |
| 1 | Submission history → verdict | Read the verdict and score immediately | Keep problem, source, comparison, retry and history links in order. For a CE without diagnostics, explain the missing output and keep recovery actions available. |
| 2 | Pending attempt | Follow grading or refresh in place | Keep the verdict-sized skeleton while waiting. Use one read at a time, coalesce events, protect abort and stop background work on exit. With scripts off, offer a reload link. |
| 3 | First failure | Go to the printed case number from the verdict | Keep existing fragment URLs and focus the corresponding row. Preserve the tab stop for opening its feedback. A skipped or aborted case cannot become a failure. |
| 4 | Report overview | Toggle failed cases and read the number shown out of the total | Restore all batches and open details on reset. Omit redundant filters when all cases pass or all fail. Keep empty, batch-only and private results distinct. |
| 5 | Multiple failures | Move to the previous or next error across batches | Indicate position, retain the filter and reveal the target clear of the site navigation. Give the keyboard a quick path back to the tools. |
| 6 | Known test number | Enter a number and jump to the matching row | Use the number printed by the judge, including sparse numbers. Show an inline error for absent or invalid numbers. A successful jump to a hidden row clears the filter. Escape clears the field. |
| 7 | Case feedback | Open or close the permitted details | Present readable feedback when scripts are unavailable. Keep tables associated with their batches. Wrap long diagnostics on narrow screens. |
| 8 | Diagnose in an editor | Copy a specific visible input, answer, clipped output, diagnostic or feedback | Preserve line breaks and give local success or failure feedback. Use the existing clipboard fallback after an update. Never fetch extra data to copy. |
| 9 | Live replacement | Continue reading the same case | Protect selection, focus, entered numbers, horizontal position, expanded feedback and filter state. If the target disappears, return to a valid control. Do not replace the action forms. |
| 10 | Offline, retry or lost access | Reconcile once online and provide a way back | Preserve results on transient errors and bound retries. On confirmed loss of access clear protected details and actions, then offer a normal page load. Keep private responses out of shared caches. |

## Implementation constraints and checks

Use the existing five palette inputs, 4/8/12/16/24/32/48/64px spacing,
13/14px supporting text, 16px inputs, 18/22px section labels and 28/36px
titles. Keep the verdict as the primary surface, the table on the canvas
and feedback on the secondary surface. Use local Font Awesome, native
controls, visible focus, hover, pressed and disabled states, and 44px touch
targets. No second scroll area along the page axis. Avoid a fixed toolbar
when it would obscure rows on short screens or at large text sizes.

Verify the full page and the live fragment with the same permissions.
Batch-only readers must not receive case identifiers, metrics or feedback.
Submission-only readers must not receive batch data, test scores or metrics.
Respect contest feedback limits and clipped output. Exercise missing logs,
malformed fragments, retries, access changes, sparse cases, skipped cases,
long lists, keyboard navigation, clipboard failure and no script. Inspect
Chromium and Firefox at 1440px and 390px in both palettes and colour modes,
then check 320px, enlarged text, touch and all density settings. Use only
read-only verification against the shared test deployment.

### Rejudge follow-up

The judge deletes the old rows before writing the new run. A case's database
ID can therefore change while its printed number stays the same. Keep the
reader's place by that number within the current submission. Carry a filter,
jump field and expanded cases through the empty queue and intermediate batches.
Update an existing fragment in place when the new row arrives. If a control
disappears, move focus to a visible fallback and respect later user navigation.
Retain only presentation state in memory. Never restore old diagnostics or
carry state across viewers or a switch to a restricted summary.

## Re-audit

The same four-case report now shows two of four after filtering. Keyboard
navigation reaches the failed row, its disclosure and its copy action.
Escape returns to the control that initiated the jump. A selected diagnostic
survives an update unless the viewer or the permitted detail changes.
A compilation error without a log returns a readable page and the normal
source actions. With scripts disabled the feedback is expanded and Refresh
uses a normal GET. The trade-off is a longer page in that fallback.

On local fixtures, Chromium and Firefox each exercised 84 report states
across the two palettes, both colour modes, all three densities and enlarged
text. Each run included 12 axe checks. Chromium recorded no layout shift
on the pending sample or on the mixed report at 1440px and 390px, including
a 900ms delay to the report script. The broader Chromium sweep covered
371 route and viewer combinations at both widths per palette. Follow-up
checks identified the overflow warnings as visually hidden table headings
and closed contest menus. The opened links fit and support Tab and Escape.
The read-only sweep blocked the staff statistics form's automatic POST.
Rejudge and permission changes were simulated locally.
