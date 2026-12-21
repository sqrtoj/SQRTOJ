# Review 24 — daily practice, competition and activity

## Five findings before implementation

Looked at the same signed-in and guest views in the 38-route capture at
1440 × 900 and 390 × 844, including a partially successful wrong answer,
an empty queue, a locked test report and a sparse profile. Priority is an
estimate based on the path through a task. No production tracking was used.

1. **Choosing the next problem.** A wide name search dominates the page.
   The four progress choices live in a closed group with type, points
   and sorting. An accepted problem and an unfinished one use the same
   small accent. The phone hides the category even when it would fit.
2. **Working with examples.** A four-line input and a two-line output
   take about 310px of vertical space across a 960px column. After opening
   the editor the same examples sit below the whole text. At desktop a
   fixed 40% split treats a wide table like a short statement. A solver
   must collapse the entire statement to make room for a long line.
3. **Trusting a result.** The phone offers source, resubmit, standings
   and history before showing a verdict 300px from the top. A raw 0/100 and an
   awarded 0/150 look like conflicting scores. Looking for multiple
   failures takes a manual scan. A batch can start with a skipped case.
   Score, verdict, visibility and remaining tests are different facts.
4. **Planning a contest.** Several events share a date. The date is printed
   twice per row while the clock and duration shift with the title. A busy
   Sunday pushes the rest of the month below the fold. A small screen
   drops the calendar completely. On the round page the key limits appear
   as TL and ML and the owner has to count their progress by hand.
5. **Finding people and past work.** A school at x=865 appears closer
   to the rating than to its member at x=189, under an unlabelled gap.
   Finding oneself takes a search. A member with one active day gets a
   year of grey squares, tiny day links and two buttons that step through
   hundreds of empty dates.

## Ten changes in journey order

| # | Screen and purpose | Primary action | Other action, branch and exit |
| --- | --- | --- | --- |
| 1 | Practice index. Resume work or pick something new. | Use a visible row of progress choices immediately below search. Keep search text, sort and type filters. | Keep the independent random action and advanced filters. Distinguish solved and in progress by shape and tone. Keep the existing guest and contest scopes. On zero matches, clear the selection. |
| 2 | Problem. Understand a sample. | Jump to the example and read input and output side by side where both fit. | Keep exact whitespace, wrap, copy feedback, printing, single samples, PDF and Markdown in source order. Offer a shortcut from the editor too. Pair explicit fields and adjacent, matching Sample input and Sample output headings with one code block each. Leave explanations, unrelated code, unmatched numbering and comments alone. |
| 3 | Submit. Give more room to code or text. | Adjust the desktop reading pane with a pointer or the keyboard, with an immediate editor resize. | Reset to the original split. Keep the ordinary disclosure on phones, across breakpoints and without scripts. Do not modify source, caret, draft guards, validation or submit semantics. |
| 4 | Submission. Understand what happened first. | Put verdict and score before revision actions. Label test scores and any separate award. | Keep view source, resubmit, compare, rankings, moderation and history permission gated. Preserve live announcements, abort, retry, pretests, compilation errors and hidden reports. |
| 5 | Test report. Locate a failure. | Count actual visible cases and jump to the first failure. Let the reader narrow a mixed report to failed cases. | Show all again without losing expanded feedback. Exclude skipped cases from failures. Preserve original numbers, batch headings, deep links, focus and server-side visibility. No false progress for a pending verdict. |
| 6 | Contest list. Decide when to join. | Scan an aligned date, start time, duration and title. Read the exact window for a rolling entry. | Add a single permitted event to a calendar. Keep registration, spectating, virtual entry, countdowns, private filters, organization and sorting links intact. |
| 7 | Calendar. See a whole month and its busy days. | Pair a compact month index with a readable chronological agenda. Select a date to reach that day's events. | Keep local dates, midnight ends, multi-month events, previous and next links, current day, privacy settings and calendar export. Empty months still have a way out. |
| 8 | Round. Choose a problem with context. | Show personal solved progress for available problems and the exact limits beside each title. | Keep problem letters, access, practice vs. contest history, quick submission and editorial visibility. Never infer a rank or publish a score from check marks. |
| 9 | Members and contributors. Find oneself and identify a teammate. | Go to my rank directly. Keep handle, real name and organization together, with a clear reading order. | Reuse the server's listed-user search, anchor and tie order. Retain ratings, unavailable values and the participant search in contest standings. |
| 10 | Profile. Return to a day of submissions. | Offer a chronological list of active dates with counts and direct history links. Begin there for sparse histories. | Retain the annual grid, keyboard inspection, period selection and remembered day. Preserve the viewer's timezone and access, no-activity state and native date form. |

## Acceptance details

- In the reference set all eight problem descriptions supply samples inside
  Markdown. Work on both representations. Keep each heading, its anchor and
  its content together. On a narrow phone the shortcut should still work.
- At 1440px test both ends of the editor split, arrow keys, reset and
  resizing back from 390px. Make the grip visible without adding another
  always-open toolbar. Preserve the default 40% reading pane.
- At 390px lead with the actual outcome above the source and resubmit
  actions. Keep the verdict and both point scales readable in Vietnamese.
  Exclude hidden and unjudged tests from any filter count.
- Fit the month in a 900px-tall desktop viewport for a six-week month at
  normal text size. The date index must link to the agenda using native
  anchors. Keep exact event dates in the viewer's timezone.
- Avoid loading the full set of 365 day cells before a sparse profile
  needs the grid. A dated history link must be easy to hit on a phone.

## Visual and interaction contract

- Retain the approved home feed, account panel, original logo, local
  Bricolage Grotesque, compact preference and five palette inputs. Use
  canvas for reading, surface for editable areas, a tonal step for code
  and current rows, existing semantic colours for success, focus, verdict
  and rating. Use no external artwork, extra font or new runtime library.
- Use 4/8/12/16/24/32/48/64px spacing. Use 13/14px metadata, 16px body,
  18/22px grouping, 28/36px titles. Align figures using tabular numerals.
  Controls use at least 44px where possible. Compact affects whitespace.
  Preserve contrast, underlines or shape for state, distinct hover,
  pressed and disabled styles, and the visible keyboard ring.
- Render available content immediately. During judging retain the
  existing verdict-sized skeleton and live status. On a network error
  retain the last good response. Never retry submission on reconnect.
  A bad range or empty solution keeps its field, error and focus.
  A resize, Escape, Back, no storage or a slow clipboard must not erase
  the user's work. No new background polling.
- Compare the same public and staff fixtures on both palettes at 1440,
  390 and 320px, plus intermediate and enlarged type checks. Exercise
  keyboard, pointer, scripting disabled, hidden data, empty results and
  interrupted flows. Check for changed layout cost, browser errors and
  accidental writes. Record follow-up fixes after verification.

## Re-audit

The same nine routes with deterministic local data were measured at
1440 × 900 and 390 × 844 in Chromium using the regular Vietnamese layout.
The phone outcome block moved from y=300 to y=180. Its heading moved from
y=315 to y=205. The contest index went from 1852 to 1661px on desktop and
3036 to 2683px on mobile. The profile with one active day went from 623
elements to 257 before opening the grid, and from 1059 to 886px on mobile.
The desktop statement with samples took 135px less vertical space.

The progress controls cost 52px before the first row on the phone. The
agenda alongside the restored month index added 276px there. The contest
overview grew by 83px with progress and per-problem limits. Its header and
the number of lines per member on a phone are priorities for the next pass.

Rechecking with adversarial fixtures found four data issues. Batch zero
needs an explicit null check. A skipped test can precede the first failure.
Test labels must use the judge's number even in a second batch. A ranking
page can start in the middle of a tie. The regressions cover all four.
The contest booklet, correction list, progress and linked problem names
were also checked with members, visitors, testers and virtual entrants.
An editor who can see the booklet but cannot open a standalone statement
now gets an anchor to the relevant question in the booklet.

The wide search control reflowed under 240 width, text, account and browser
combinations. Testing actual Tab stops with the samples expanded uncovered
a clipped copy button in Firefox at 200% text. Keyboard focus now reveals
the control. In the staff navigation test Firefox could complete a pending
caret scroll after an immediate simulated scroll to the top, including
with application scrolling disabled. Wait for a paint between the two
actions and check both the scroll position and focus.

## Rendering and performance

A cold visit at 390px exposed a layout shift of 0.163. Adding the sample
shortcut after first paint wrapped the problem code onto the next line.
The renderer now pairs examples and caches their first anchor alongside
the translated body. The heading and link ship together. The editor and
booklet share the markup. Native fragment links work without JavaScript,
including inside the collapsed editor statement.

Three fresh Chromium contexts per route and width on ten routes (60
navigations) measured 0 CLS on the phone statement and 0.0002 on desktop.
Maximum CLS across the set was 0.0283. Median local LCP was 196ms. These
are fixture measurements with a local server. They do not predict field
latency. The statement and editor each dropped one script and 3,257
decoded bytes of JavaScript. No horizontal page overflow, page errors
or browser writes were recorded. Automated checks do not replace a
screen-reader review or real-device field measurements.
