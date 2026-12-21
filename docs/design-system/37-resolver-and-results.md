# Review 34 — frozen standings and results

## Diagnosis

1. The freeze for contest 046 changed from zero to 60 minutes with 11 cells
   across 8 participants, then to 75 minutes with 14 cells across 9 of 18.
   The operator saw question marks and a participant count without a
   duration. An open page gave no way to identify the configuration change.
2. Opening a whole row at once skips the moment when a solve moves a team
   past another contender. It also makes the operator's next cue ambiguous.
3. Twelve six-rem columns plus repeated attempt labels and a wide identity
   column cannot fit on a typical laptop. The next task can be off screen.
4. Hundredths in both resource columns make verdicts harder to scan. One
   formatter also handles timeouts and configured limits. Rounding those
   the same way can misstate a rule.
5. The feed reused the previous release's compressed script URL. That file
   was absent after a clean deployment. Votes and collapsed previews depend
   on it. A successful HTML response alone misses this failure.

## Journey and ten priorities

| # | Screen and purpose | Primary action | Other action and recovery |
| --- | --- | --- | --- |
| 1 | Contest reports | Open the resolver with current permissions | Return to rankings or contest. Keep access checks, private responses and CSV exclusions. |
| 2 | Start of replay | Confirm Frozen, duration and how many cells remain | Distinguish an unfrozen board, a configured freeze with no pending attempts and an empty field. Refresh after an organizer changes the contest. |
| 3 | Projector | Spot the exact team and task | Mark frozen cells with a contrasting question mark and distinct surface. Fit A–L at 1440px. Preserve names, partial scores and visible attempt counts. |
| 4 | ICPC reveal | Open one frozen problem for the lowest unresolved team | Keep the last result and rank movement in view if a team jumps off screen. Retain official endpoint totals and tie order. Keep VNOJ's row reveal for its scoring rules. |
| 5 | Playback | Step back a problem or restart from the freeze | Resume locally. Pause on Escape, page exit or visibility loss. Never send a write. |
| 6 | Stage controls | Choose a playback speed or use the keyboard | Keep native buttons, visible focus, touch access and scroll keys. Stop on failure and offer retry. Never fetch finals on initial load. |
| 7 | Submission list and live rows | Compare integer milliseconds and MB to one decimal | Round halves up. Positive amounts below one display unit read < 1 ms and < 0.1 MB. Localize the separator, preserve zero, absent and private data. |
| 8 | Test report and source comparison | Locate a failed case and read its time | Keep exact timeout thresholds, skip markers, verdicts and fractional points. Retain raw KiB on hover. |
| 9 | Editor, statement and staff | Check a constraint before choosing a language | Keep limit precision across editor, print and contest. Format staff list measurements like public rows. Leave stored and editable units intact. |
| 10 | Feed, post, organization and profile | Expand a preview or vote once | Isolate compressed asset references by deployment. Keep guest login, unavailable vote reasons, failure messages and normal links when scripting fails. |

## Presentation and checks

Use the existing five palette inputs, local Bricolage Grotesque and tabular
numbers. Use 4/8/12/16/24/32/48/64px spacing, 13/14px supporting text, 16px
body, 18/22px emphasis and 28/36px titles. Keep a flat reading surface and
use tint and a label for state. Use 44px controls with focus rings, hover,
pressed and disabled feedback. Keep the skeleton in the table footprint.
Keep the last good snapshot on a failed reveal. A changed snapshot requires
a reload. Never expose pending times or verdicts before an explicit reveal.

Check English and Vietnamese in light and dark mode at 1440 and 390px,
with a 320px fallback. Exercise keyboard, offline retry, ties, multiple
frozen cells, restart, changed data, partial points and missing results.
Use an isolated contest for all replay actions and a read-only smoke check
for the test release. Compare final ranks against the stored standings.

## Operator behavior and limits

- Show the next team and problem beside the opened count. Keep the last
  result and rank change on screen while bringing the next cell into view.
  Undo restores both the previous announcement and the previous order.
- With a playback button focused, use Right or N to reveal, Left to undo,
  A to play or pause, and R to restart. Escape also cancels a pending reveal.
  The speed select retains its native arrow keys.
- A team with several tasks already carrying partial credit opens those
  together at the end of its ICPC replay. Its saved frozen attempts include
  later submissions, so attributing an individual penalty to each of those
  tasks would be speculative. Preserve the official totals. VNOJ opens one
  participant at a time, including contests using last submission only.
- Changing the start, end, time limit, freeze, format or score precision
  schedules the existing standings refresh after a successful edit. Viewing
  the resolver never recalculates or writes contest results.
- The 18-participant, 12-problem QA round fits without either scrollbar
  in Super Compact at 1440 × 900. A 390px phone groups problems under each
  participant. In landscape at 844 × 390, A–L fit on one line under the
  team name. A long name can shorten in the cue. The full name stays in
  the table markup. For a row taller than the visible board, center the
  pending cell so a late problem remains visible after rotation.
