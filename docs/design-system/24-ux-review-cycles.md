# 24 — UX review cycles

## Working goal

Reduce the effort and risk of reading a problem, writing a solution, submitting
once, interpreting the result and discussing it. Repeat this process for each
round, keeping the [journey, visual rules and release checks](23-practice-and-contests.md).

1. Audit the current routes and exercise the actual interactions. Record the
   point at which someone can lose work, context, time or trust.
2. Propose ten changes. Prefer recurring tasks, high costs of mistakes, broad
   reach and a small loading cost. Treat frequency as an estimate unless there
   are measurements. Keep the order and expected effect visible.
3. Implement the ten within existing permission, language and theme boundaries.
4. Verify normal use, keyboard exit, short and long content, network failure,
   recovery, mobile and desktop. Use local fixtures and intercept judge writes.
5. Audit the result again. Fix regressions in the same round. Use the remaining
   findings to select the next ten and record what still needs real users.

## Round 1 — writing and revising

The solver has to leave a draft to check examples, the fixed editor hides its
keyboard commands, imports can replace a solution without recovery, a preview
failure erases useful output and comparing attempts requires staff tooling.
These are observations from the rendered form, templates and event handlers.
The priority order is a design estimate. No usage analytics are available.

| # | Task and primary action | Success, alternate path and recovery |
| --- | --- | --- |
| 1 | Read the statement beside the solution | Open the permitted, translated statement and copy samples without navigating. Collapse it for more room. Phones start collapsed. Keep PDF access and the original problem link. |
| 2 | Adjust code display | Set type size, tab width and wrapping without changing code. Reopen with the same choices. Fall back to defaults if device storage is unavailable. |
| 3 | Locate a compiler error | Show the one-based cursor position. Jump to a line, reject out-of-range input inline and return to editing. Escape cancels without changing selection. |
| 4 | Download a draft | Use the problem code and selected extension. Keep template saving separate and explicit. No network request or automatic storage of source. |
| 5 | Import one file | Reject multiple drops, stale reads and oversized files. Restore both source and language in one action. Protect edits made since import. |
| 6 | Indent a quick submission | Indent or outdent one or several lines in the dialog and floating window. Preserve selection and let Tab and Shift+Tab leave the textarea. |
| 7 | Format a discussion | Insert a fenced code block or a collapsed hint at the cursor, or wrap selected lines. Place the caret inside an empty block. |
| 8 | Write and preview Markdown together | Offer side-by-side editing when the widget is wide enough. Keep tab navigation and a single copy of the draft at small widths. Limit requests to active previews. |
| 9 | Recover a failed preview | Keep the last render, label it as stale, retry the current draft and ignore superseded replies. Emptying the editor clears stale output. |
| 10 | Review changes since the previous attempt | Offer an earlier source from the same solver and problem only when permitted. Check both sources at read time. Explain identical files and keep direct source links. |

Use the same solution form for normal, quick and floating submission. Keep
file-only languages separate from text editing. A failed write is never
replayed automatically. Verify no extra editor dependency on the home feed.
Check 390 and 1440px in light and dark, the two seasonal palettes, blocked
storage, no scripting, offline use, fullscreen exit and keyboard focus.
Keep review evidence separate from acceptance criteria.

## Front page review during round 1

The desktop banner competes with the first article, repeated rules make it
hard to follow the reading order, totals are missing, personal tasks are
buried in the account menu and handle lookup comes after ten long posts on
a phone. Preserve the original logo and all organisation and contest overrides.

| Priority | Change | Check |
| --- | --- | --- |
| 1 | Replace the decorative banner with a compact site header | The first story is visible at 390px and 1440px. No illustration request. |
| 2 | Use a distinct site title and a readable Vietnamese face | Serve one local variable family in two WOFF2 subsets. Test accented names and numbers. |
| 3 | Show the three linked totals | Count public problems only, exclude private organisation tasks, handle zeroes and ID gaps. |
| 4 | Share one navbar and place search in the home content | Clear focus, active state and nested navigation. Check Escape and page scroll. |
| 5 | Search by problem name or code from home | Use the existing GET results route. Keep practice lists off home. |
| 6 | Give signed-in solvers a profile panel | Show actual rating and contribution, distinguish unrated from zero and handle an unavailable avatar. |
| 7 | Link personal tasks directly | Respect permissions for problem creation and suggestion, blog visibility and active contests. |
| 8 | Keep handle lookup easy to reach | Use native suggestions, preserve manual submission and support phones and keyboard. |
| 9 | Make contest dates scannable | Render a date beside each event and place calendar controls after the list. Preserve the next start. |
| 10 | Remove redundant dividers | Keep author-supplied breaks and useful table boundaries. Verify profile, news and problem reading order. |

## Follow-up audit — personal navigation

The profile repeats two account menu links. Its numbers have no destination.
An unsuccessful lookup ends on a generic error. A resized menu may hide the
focused link and a long name can compete for the width of the whole panel.
Priorities reflect task frequency and cost of recovery, pending usage data.

| # | Task | Behaviour and fallback |
| --- | --- | --- |
| 1 | Revisit solved problems | Link the solved total to a filtered list. Apply normal visibility and full-score rules. A zero count still has an exit. |
| 2 | Finish an attempt | Link to tried problems without a full solution. Exclude untouched tasks. Keep ordinary submissions one click away. |
| 3 | Refine progress | Combine a single progress choice with search, sorting, random selection and reset. Keep old hide-solved URLs and preferences. Avoid applying personal history to a running contest. |
| 4 | Locate personal ratings | Link rating and contribution to the right highlighted rows. Preserve zero. Hide public destinations for unlisted profiles. |
| 5 | Recognise the signed-in account | Group identity, rank and settings. Handle missing images and long names. Keep the account menu available on a phone above the long feed. |
| 6 | Correct a mistyped handle | Stay in the relevant ranking with an editable value and a concise field error. Treat unlisted and missing names alike. |
| 7 | Find a known handle | Use the real handle in suggestions, preserve manual GET submission during lookup failure, land on the matching row with keyboard focus. |
| 8 | Exit a menu | Escape closes the innermost menu first. Clicking elsewhere and tabbing onward close stale menus. All routes remain reachable without scripts. |
| 9 | Rotate or zoom | Preserve focus across overflow changes and keep dropdowns inside the viewport. Never clip labels or focus rings. |
| 10 | Scan long figures | Keep totals and account numbers legible at realistic site scale in both languages, including 320px, without widening the page. |

## Density review — optional compact mode

In the signed-in Vietnamese QA feed at 1440px, the lead story starts at
211px. The first two posts take 229px and 222px. The problem index uses
62px per single-title item including the code. On a 390px phone the first
story starts at 286px. Repeated padding consumes reading space on long lists.
The current spacing is useful for deliberate reading and stays the default.

1. Open the account menu and switch on Compact mode. Guests use the density
   icon in navigation, which moves into the overflow menu with a text label
   on narrow screens. Use a native button with switch semantics. Space and
   Enter toggle it. Escape returns focus to the opener when inside a menu.
2. Change the vertical rhythm in place. Use 16px before page content, 12px
   after headings, 12px around each feed article (8px on phones) and 0–8px
   above and below each data row according to its contents. Use the same
   treatment for rankings, contests, submissions, test cases and discussion.
   Preserve full summaries, author text, filters, judgement details, actions,
   44px controls, sidebar widths, account card, font sizes and editor settings.
3. Keep the choice in this browser per account, with a separate guest choice.
   Apply it before first paint, synchronise open tabs, and restore the original
   layout when switched off. No reload, write to the server or new asset.
   If storage is denied the switch still works for this page. Without
   JavaScript keep the normal layout and omit the unavailable switch.

Compare both densities at 390px and 1440px across palettes, modes and
languages. Check keyboard focus, menu overflow, saved state, browser Back,
blocked storage, no scripting and no change in content or vote targets.

## Submission history — follow-up audit and ten changes

The current staff list spends 137–147px on each typical desktop submission.
A tall panel divides the table from its filters. Numeric values are mixed
with identifiers, time is relative, and a solver cannot combine handle and
problem directly. The oj.uz reference is useful for column alignment, quick
filters and score comparison. Keep the existing header, colours and type.

| # | Frequent task | Decision and recovery |
| --- | --- | --- |
| 1 | See more attempts together | Use one full-width table. Keep scoped headings, links to All, Mine, Best and organisation navigation. |
| 2 | Find a handle | Add an exact username field where the route allows multiple users. Preserve input on empty results. |
| 3 | Find a problem | Allow an exact problem code alongside the handle. Omit the field when already scoped to one problem. |
| 4 | Refine and reset | Keep multiple verdicts/languages, language search and permitted organisations. Apply by GET. Clear within the route. Preserve pagination. |
| 5 | Compare times | Stack the date above local time. Keep the zone in its heading. Use short Time and Memory headings, right-align desktop values, and put ms and MB next to each measurement at every width. |
| 6 | Scan scores | Give each result a uniform tint, using the chosen score or verdict rule below. Show the actual verdict and numeric score together. |
| 7 | Read statistics | Provide a disclosure for totals. Distinguish site totals from a filtered set and keep live counts consistent. |
| 8 | Reach tools | Retain the permitted status and source/download links. Disclose exceptional management actions and keep rejudge confirmation. |
| 9 | Check results on a phone | Reflow the same cells into labelled groups. Preserve links, keyboard navigation, scope and 44px controls in both densities. |
| 10 | Follow judging | Reuse the same row for page and fragment updates. Match all active filters, preserve focus, and retain last good data on network failure. |

Verify in Vietnamese and English, including restricted viewers, empty pages,
long identifiers, personal/problem/contest lists and the floating contest
history. Test real read requests and mock event delivery and writes.

Use the same measurement units in history, live updates, case details and the
admin list. Match the site's memory limit convention of 1024 KiB per MB and
keep the original KiB available on hover. Localise decimals, use at most two
places and show positive values below 0.01 as less than 0.01. Keep measured
zero distinct from missing or hidden data. Do not expose hidden measurements
in titles or alter stored values, API responses or judge limits.

### Result colour preference

The selector beside statistics controls only the history table. Preserve the
choice per account or guest on this browser. Changes apply in place to current
and incoming rows and leave filters and compact mode alone.

* By score is the default. Interpolate red at 0%, yellow at 50% and green at
  100% of the available test points. Clamp only the colour. Keep the exact
  values and the judged status independent of the colour.
* By verdict emphasises the code on a contrasting tint of the same hue. Keep the
  points in the normal text colour. A WA worth 50/100 reads WA 50/100 in
  either mode. The background changes from yellow to red. A TLE with partial
  credit remains TLE.
* Missing totals, compile errors, aborted and pending submissions have no
  score ratio. Show their status without implying zero points. Keep pretest
  labels, readable text and the existing visibility of time and memory.

### Verdict and administration review

The judge has eleven possible results. The bridge can return SC for a
submission if all its tests were skipped. With no tests it returns IE. The
API exposes the stored result, and the detail endpoint also exposes status.
ERR in statistics is a group. The external contest resolver uses its own
vocabulary. Neither adds judge results.

| # | Review finding | Decision and verification |
| --- | --- | --- |
| 1 | AC and a partial AC have different meanings | Use green for AC and lemon yellow for PA. PA is the display form of _AC, stored as AC. Preserve the original data sent to filters and the API. |
| 2 | Wrong answers can earn points | Keep WA red in verdict mode even with partial credit. Verify WA 0, 50 and 100 out of 100. |
| 3 | Resource limits blend together | Separate TLE (blue), MLE (violet) and OLE (cyan). Keep the literal code and a translated description. |
| 4 | The Vietnamese runtime labels overlap | Distinguish RTE (red-orange, runtime failure) and IR (plum, invalid exit code). Compare PA and RTE at equal scores side by side. |
| 5 | A judge error looks like a compiler error | CE (slate) and IE (berry) must identify the cause, with no invented zero. |
| 6 | Skipped and stopped work looks like a wrong answer | Use subdued labels for SC and AB. Show QU, P and G as progress. D is the completed state, normally superseded by the result. |
| 7 | Detail and history colours disagree | Share the same verdict ink across history, summary and test cases. Use text and accessible names in both colour modes. |
| 8 | An ID can wrap or push the time and handle aside | Reserve six digits and the hash on desktop, keep seven digits together on a phone. Test guest and administrator views at 320–1440px. |
| 9 | Repeating a single rejudge is slow and risky | Offer Rejudge all to authorised staff. Preview the applied filters across pages, eligible and excluded counts, and an explicit exit. Limit the batch to the confirmed IDs. |
| 10 | New attempts, locks or access changes can invalidate a preview | Recheck the selection on POST and eligibility in the worker. Cancel, stale selection, empty set, offline and broker failure must not silently submit another batch. |

Use existing theme inputs and no external assets. Measure contrast against
the actual surfaces in both modes. Exercise the queue with mocks only.

### Recognising a solver and a successful attempt

Keep the rank hues consistent across palettes. Use neutral for unrated and
Newbie, green for Pupil, teal for Specialist, blue for Expert, purple for
Candidate Master, orange for both Master tiers and red for Grandmasters.
Retain the Legendary first letter, account status overrides and the site
setting for username colours. Check names on normal, highlighted and
hovered rows as well as the matching rating number and progress icon.

Tint every row using the selected mode, with a stronger fill for the result
and a visible verdict and score. At equal points WA, PA and RTE share the
same score tint. Their verdict tints are crimson, lemon and red-orange.
Without a score use the actual status in either mode, including a neutral
tone for skipped and stopped work. Keep the same hue on hover and keyboard
focus. Reuse this rule for live rows and phones.

## Review — keeping context while revising a solution

The QA comparison lost focus and fell from 480 rendered rows to 240 after
rotating to a phone layout. A 320px search clipped the username hint and
offered the same reset twice. The admin sort controls measured 14×14px.
The floating history omitted partial scores. Priorities below are estimates
from these observations and a review of the current event handlers.

| # | Task | Expected result and recovery |
| --- | --- | --- |
| 1 | Search on a phone | Keep the full handle and code hints legible. Keep a single reset reachable in empty and populated lists, including after live updates. |
| 2 | Keep editing a filter while resizing | Move focus from a disappearing filter toggle or action menu to its visible equivalent. Escape returns to a visible control. |
| 3 | Follow a live attempt | Keep focused rows stable, enforce the page limit after focus moves and resume pending reads when visible and online. Preserve the last good data on failure. |
| 4 | Rotate a long comparison | Preserve the open portion, the focused line and the reading position across split and unified views. Keep initial rendering bounded. |
| 5 | Open a large or unavailable comparison | Keep source links usable while calculating. Avoid costly work on the main thread and provide an exit on blocked scripts or a failed worker. |
| 6 | Match test results to attempts | Align cases by their original number and keep the attempt ID in view when scrolling across tests. Provide a readable output disclosure. |
| 7 | Correct an invalid pair | Explain duplicate selections next to the radios. Associate the error with the failing field and clear it on correction. Offer a route back for missing or invalid selections. |
| 8 | Sort the staff list by keyboard or touch | Give sorting links full targets, visible direction and field-specific names. Preserve secondary sorts and filters. |
| 9 | Avoid an accidental rejudge | Keep confirmation available with scripts disabled. Give each eligible row a distinct accessible name. Keep ordinary editing independent from rejudging. |
| 10 | Check a partial verdict without leaving the editor | Show the score and verdict together in the floating history. Retain the current solution through a failed refresh and return focus on close. |

Exercise each case on the isolated Django site. Block judge writes in the
browser and mock task dispatch in server tests. Check the light and dark
variants of both palettes and keep public submission colours unchanged.

## Public review — reading, entering and following a contest

The first pass covered 131 route and viewer combinations at 1440px and
390px in an isolated site. The smaller layout followed a wide render, so
the review also exercises rotation. The five most disruptive findings were
an editor pushed below the statement, an activity calendar showing an empty
part of the year, missing partial credit in two views, navigation that lost
focus after reflow, and a rejudge prompt that still offered to proceed when
it could not tell the setter how many submissions would be affected.

Use the [screen inventory and recovery paths](23-practice-and-contests.md)
for every route, including scoped organisation and account variants. This
round prioritises the ten journeys below by expected frequency and impact.
The order is a design judgement. The fixture has no usage analytics.

| # | Screen and intent | Primary action | Secondary action, edge case and acceptance |
| --- | --- | --- | --- |
| 1 | Home, feed and community | Read the selected feed or jump to a handle or contest | Provide a short return to the feed on phones. Keep the full articles, votes, account block and current tab. The route must work without scripts. |
| 2 | Member activity | Locate the latest active week | Inspect a day by touch or keyboard. Keep the focused day or the reader’s position on resize. Keep the latest week visible when previously following it. |
| 3 | Account forms | Enter and check a password | Reveal only the chosen field on request. Hide again on navigation or submit. Preserve autocomplete, form errors, login destination and password field behaviour without scripts. |
| 4 | Problem statement | Read the task and open Submit | Fit print beside the heading and keep status next to the code. Group optional links compactly on phones. Keep limits visible and provide a short route from the end of a long statement back to the action. |
| 5 | Editor and samples | Write while consulting the statement | Start with a split view on a wide display and collapse the statement on phones. Respect explicit toggles and focus inside the statement. Keep source, language, import undo and cursor across resizes. |
| 6 | Contest and quick submission | Open the chosen problem, submit once or check progress | One main heading. On close return to the actual opener. Show the attempt, result and partial credit in the floating history. Retain the draft and the most recent successful read after a failed refresh. |
| 7 | Submission list and detail | Follow an attempt with the current filters | Keep the verdict and permitted score together. For result-only problems keep raw test totals out of detail, label awarded practice points separately and explain missing tests. Respect contest, pretest, feedback, memory and timing restrictions. Keep focus, bounded rows and a recovery path after disconnect. |
| 8 | Comparison | Select two different attempts and inspect changed lines | Announce invalid pairs at the radios. Keep IDs visible across cases. Retain the loaded range, focus and location on layout change. Keep the source links if the worker fails. |
| 9 | Problem submission tools | Compare by handle or preview the chosen range | Label every search field, validate the inclusive range inline and keep the filters editable. Never confirm an unknown, outdated or empty count. Separate rescoring from rejudging. |
| 10 | Test data and authoring | Edit inputs and cases | Keep field labels readable in one column at phone widths. Scroll the matrix locally, expose real buttons and preserve validation and the existing formset contract. |

Keep the existing five palette inputs, type and spacing scales, visible
focus and 44px action targets. Use a single reading surface and local
separators. No new font, illustration, library or persistent draft. Check
both languages, themes, densities, tablet breakpoints and 320px stress cases.
Test writes with intercepts and isolated mocks. A read failure must leave a
safe exit and must never queue a write.

## Review — secondary journeys across the public site and staff tools

The first Chromium pass sampled 160 route and viewer pairs at 1440, 390
and 320px. Five problems stood out. At 390px the tag filters squeezed two
columns inside two nested surfaces. The contest booklet had unnamed links
and no way to jump between long statements. The magazine broke when a remote
script was blocked. Clone and publish forms omitted the destination or source.
Account and import errors relied on modal alerts or a page change that lost
the form. Priorities reflect likely impact and frequency, without analytics.

| # | Screen and purpose | Primary action | Alternative, decision and recovery |
| --- | --- | --- | --- |
| 1 | Find a tagged problem | Search by name, judge and topic | Preserve the other filters when changing a topic. Allow an explicit reset, random choice and a return from tagging. With no matches show a route out. |
| 2 | Read a contest in one page | Jump to a statement and submit | Link solved and attempted states to personal history by name. Keep the index, contest clock, code samples and a way back. Empty sets lead back to the contest. |
| 3 | Consult an editorial | Read the explanation | Keep the original warning, authors and comments. Offer paths back to the problem and gated editing. Never expose an unavailable solution. |
| 4 | Open the magazine | Read in place | Verify the hosted issue and keep an external reader link when embedding or scripts fail. Preserve the index of an unavailable issue. Defer third-party work until requested. |
| 5 | Copy a task or contest | Enter the new identifier and clone | Name the source, explain initial visibility, keep invalid input and allow cancellation. |
| 6 | Publish a contest announcement | Review the target and announce | Preview Markdown or cancel. Keep unsent text on a failed connection. Distinguish this from similarity checks and deletion. |
| 7 | Import or update Polygon data | Choose a ZIP and map its languages | Show parsing, invalid and changed files inline. Preserve valid settings on error. Keep the native post path and make replacement explicit. |
| 8 | Complete social registration | Choose credentials then profile preferences | Support password requirements, labelled fields and time zone selection. Detect a default once. Never persist a password in the browser. |
| 9 | Manage a profile | Save preferences or change a security key | Report cancellation, offline state and failed requests inline. Keep the existing verification and recovery paths. Do not log secrets. |
| 10 | Export personal or contest data | Choose contents and prepare once | Separate existing downloads, progress, cooldown and retry. Keep filters usable without scripts and return to settings or the contest. |

Use the shared five palette inputs and the scales in 23. Keep a 44px
minimum for primary controls, a visible focus ring, inline validation and
one heading per screen. Follow the existing reading measure for text and
the form column for single decisions. Keep wide comparisons and data tables
independently scrollable. Use native links, buttons, fieldsets and disclosures.
Do not load a client library for plain filters. Real writes stay blocked in
the browser checks. Verify permission branches with isolated fixtures.

## Review — recovering from errors and returning to a task

Account and export QA used 63 Chromium renders at 1440, 390 and 320px.
The next inspection found five additional obstacles. A deleted test still
counted against the form transport budget. Empty batches and missing files
could be discovered after saving. An unavailable package preview could
discard hand-entered languages. Some information and subscription pages
used unrelated templates, unlabelled checkboxes and empty lists. The static
502 page promised recovery with no safe action. Rank these improvements by
likely impact on solvers and authors, pending usage data.

| # | Destination | Main action | Secondary action, edge cases and exit |
| --- | --- | --- | --- |
| 1 | Test archive | Choose the ZIP or use the configured generator | Identify missing or replaced files before saving. Preserve order, points and the original archive after an invalid selection. |
| 2 | Test matrix | Add, move and mark cases for removal | Keep an undo path for removals. Distinguish the active limit from the form field budget. Permit deletion and resubmission at the limit, including keyboard use. |
| 3 | Batches and scoring | Set a batch value and its cases | Point to empty groups, orphaned ends and missing points before writing. Preserve generator metadata and the compiler’s implicit batch end. |
| 4 | Polygon mapping | Review names, languages and tutorial | Skip expensive previews when necessary. Ignore late reads, preserve the original code and allow manual entry. Show invalid metadata next to the archive. |
| 5 | Reading long help pages | Find a heading or copy a command | Keep the heading, source and staff edit link aligned. Scroll wide code and tables within the article. Support the math and plain variants. |
| 6 | Licence and problem handout | Read the attribution or print the task | Offer the original source when present. Keep task name and limits together. Keep document structure readable with scripts off. |
| 7 | Newsletter directory and archive | Select an issue or update subscriptions | Show the empty state and a route back. Preserve the optional integration, user-specific checkboxes and management fields. |
| 8 | Newsletter confirmation | Verify the action and submit once | Distinguish pending email from confirmed changes. Label errors, provide cancellation and retain native forms. Do not send test email. |
| 9 | Denied, missing or interrupted request | Return to a useful page or sign in | Match the current site appearance. Never echo a private URL or retry a write. Staff diagnostics stay restricted. |
| 10 | Gateway unavailable | Check submissions before trying again | Remain readable without the application, external assets or scripts. Provide working links and avoid automatic reloads. |

Use the five existing colour inputs and shared scales from 23. Keep one
heading, landmarks, visible focus, a readable measure and touch controls.
Measure with narrow, long and empty fixtures. Review the whole route
inventory again after this pass.

## Review — dense screens and changes in progress

The read-only Chromium inventory covered 160 public route and viewer pairs at
three widths and 132 staff destinations. Five problems remain visible outside
page-load checks. The mobile history puts text against the row edges and wraps
a full score at 320px. Three controls fall below our 44px target. Without
scripts the open navigation pushes the first story down most of a phone screen.
The statement toolbar can save and reload while another field is unsaved.
Finally, late responses and a hidden points field can leave authors uncertain
which data will be submitted. This prioritisation uses the cost of a mistake
and likely frequency on a judge, pending usage data.

| # | Screen and purpose | Primary action | Alternative, decision and recovery |
| --- | --- | --- | --- |
| 1 | Mobile history, identify an attempt | Open a result by verdict and score | Keep six-digit IDs, partial credit, dates, resources, rated handles and staff tools readable. Use an inset inside tinted rows. Wrap exceptional values locally. |
| 2 | Filter and compare history | Search, narrow, then apply | Keep colour choice and statistics reachable on one line with default filters at 320px. Preserve native selects, counts, reset and Escape. |
| 3 | Refresh and recover | Refresh judges or change the theme | Use the same 44px target and focus ring as other primary controls. Retain the last working read on failure. |
| 4 | Navigate with keyboard, resize or disable scripts | Open the site directory or account | Preserve server links and the original logo. Use a single collapsible directory until enhancement. Return focus to the nearest visible opener. |
| 5 | Follow a live contest | Read an incoming announcement | Give it priority without interrupting typing. Keep an accessible way to dismiss, follow earlier messages or reach the contest. Leave the existing eligibility checks intact. |
| 6 | Format a statement | Format the current draft | Keep saving deliberate. Preserve unrelated edits, undo, selection, fallback and provider consent. Explain empty, offline, changed draft and failed response states inline. |
| 7 | Edit a generated batch | Add a case and continue editing | Focus a visible cell. Preserve the inherited score. Leave ordering, deletion and correction keyboard accessible. |
| 8 | Replace a large test archive | Review the current file and cases before saving | Ignore stale previews, permit manual mapping, recover from oversized forms and allow reversal of deletions. Never resubmit automatically. |
| 9 | Review judge activity | Load an interval and compare daily data | Distinguish no activity from missing or invalid results. Keep the previous read, expose feedback and let the user retry explicitly. |
| 10 | Print a problem | Open a readable handout or the original PDF | Keep links usable without scripts. Account for slow or unavailable assets and avoid printing an empty substitute for PDF-only content. |

Apply the scales and five inputs in 23. Use compact spacing only where it
does not change legibility or hit areas. Exercise the main journeys in both
languages, densities, palettes and themes. Include keyboard, narrow widths,
lost connectivity and blocked writes. Treat visual checks, permission branches
and interactions as distinct evidence.

## Review 12 — finding people, reading results and revealing standings

The read-only QA site exposes two eligible ICPC contests. Their saved
standings show points, yet the old replay displays five tied zeroes because
it rebuilds results from an empty submission history. Pressing A twice
before the next tick blocks N. The 390px page has no actionable controls.
Axe also flags the missing landmarks and avatar names. Other observations
come from keyboard navigation, a printed A4 handout and 144 responsive
history checks in Chromium and Firefox. Five issues drive this iteration.

1. Identity gets lost. A long handle occupies five lines at 320px and staff
   lose the problem or contest key when scrolling a list to its last column.
2. Finding a person can lead away from the contest without scripting. An
   organisation filter can silently hide a matching handle. A blank list of
   options gives no indication that an accent or a filter caused the miss.
3. On the staff site a 60-item language filter requires reading every entry.
   On the public site an organisation link is just 16px tall.
4. A print task can wait indefinitely in a direct tab. A Vietnamese heading
   splits at a page boundary. A cached generated handout can predate a switch
   to a PDF-only statement.
5. A replay can contradict the scoreboard, hide the controls or leave the
   operator stranded. The previous animation also repaints at idle.

Priorities use the frequency of ordinary judge tasks and the cost of an
incorrect result. No usage telemetry is assumed.

| # | Screen and purpose | Main action | Alternative, branch, failure and exit |
| --- | --- | --- | --- |
| 1 | Submission history at phone widths | Identify the author and open the verdict | Preserve the full handle, ID, timestamp, score, units and 44px actions. Let a long name share a wider line. Check staff, problem-only and Compact variants. |
| 2 | Open or print a statement | Read the handout or open the original PDF | Bound direct and embedded loading, offer a retry on missing resources, keep short samples together and avoid stale generated files. Keep the problem link on failure. |
| 3 | Member list and scoreboard | Find a handle and follow it | Give profile and organisation links distinct touch targets. Keep in-contest lookup local. Without scripting use the browser search on the rendered table. |
| 4 | Organisation filter on a scoreboard | Narrow results and apply | Match Vietnamese without requiring tone marks. Explain no matches and offer a way to reveal a filtered participant without losing the query. Keep scoped ranks stable and support Escape. |
| 5 | Review results and export | Inspect score, pending attempts and penalties | Keep text readable in both themes. Preserve official values, respect hidden/frozen cells and omit unfiltered totals from scoped CSV. Disable empty exports. |
| 6 | Edit problem, contest or member in staff lists | Scroll across to verify fields for one record | Keep the relevant key visible while scrolling. Ensure Tab can reach every field without hiding focus behind a pinned column. Allow for long identifiers. |
| 7 | Refine a staff list | Find and choose an option in a long filter | Preserve short menus, server URLs and query strings. Show an empty state, clear the query, then Escape to the opener. Provide the original link list without scripts. |
| 8 | Enter the staff resolver | Load the frozen standings | Offer a localised title, real loading rows, retry and links to accessible destinations. Keep ICPC/VNOJ, contest access, staff and editor rules. Distinguish no contestants, no pending results, invalid data, expired access and offline. |
| 9 | Project a scoreboard | Reveal the next result from the lowest unresolved rank | Read the same frozen and final records as the ranking. Respect ties, partial points, penalties, disqualification and virtual exclusion. Keep the legacy JSON available. Never recalculate or persist contest results. |
| 10 | Control and leave the replay | Step, play or pause | Make the next team and problem explicit. Keep controls in reach, restart locally, stop when hidden or finished, honour reduced motion and avoid idle frame loops. Support a keyboard without global printable shortcuts. |

Use the scale in 23 and the five palette inputs. Keep the original logo,
one flat table, tabular numbers, rating colours and short text plus symbols
for status. Retain both palettes, both colour schemes and Compact. A
presentation may isolate itself from navigation and third-party scripts
while keeping the original theme control and an exit. Check 1440px and
390px, stress at 320px, test both languages, blocked writes, long data and
unavailable reads, then re-run the route audit.

## Review 13 — keeping a draft and knowing what arrived

The flow under test is opening a problem, editing, sending once, checking the
verdict and reporting a possible mistake. A responder should be able to
read and answer the same thread without losing their place. The Browser
plugin was unavailable. Local Chromium and Firefox used the Django preview
and an isolated copy of the WebSocket daemon. No real solution was sent.
The following five observations inform the order of work.

1. Both editors loaded a simulated sign-in document as code when a template
   read returned HTML. An old device template also appeared with no account
   association, visible source indicator or way to remove it.
2. A failed quick submission retained the code. A stalled request has no time
   limit and can lock the form and its close action indefinitely.
3. With storage reads allowed but writes rejected, tracking attempt 14
   produced zero requests. In normal operation a second verdict may replace
   the first unread one or disappear while the first has keyboard focus.
4. With device storage disabled, both the ticket list and detail page raised
   an exception before subscribing. Denying desktop alerts silently reset the
   checkbox. Four copies of an already displayed message caused four reads.
5. At 390px a staff link takes a separate line in every message even though
   each goes to the same destination. Large borders and repeated metadata
   push the reply editor down. A failed read offers a whole-page refresh
   during composition. The filter alone occupies 94px when closed.

| # | Screen and purpose | Primary action | Alternative, branch, failure and exit |
| --- | --- | --- | --- |
| 1 | Start a solution | Load the chosen language template | Accept plain text only. Ignore late reads after typing, changing language or importing. Explain a failed read next to the editor, offer retry and allow writing from scratch. |
| 2 | Reuse a personal template | Save explicitly for this account, device and language | Offer save and remove in editor settings. Confirm both actions. Keep the draft and the ability to download. Do not apply an unowned legacy template automatically. Explain storage failure. |
| 3 | Open quick or floating submit | Load one form for the chosen problem | Bound slow reads, keep the full-page link, offer retry and ignore detached responses. Keep the loading area the size of the form. |
| 4 | Send once | Read the receipt | Unlock an uncertain send after a timeout. Keep code, language and file intact. Link to the solver’s history and avoid any automatic repeat. Confirm departure from a dirty form. |
| 5 | Follow a pending attempt | Resume a visible, online read | Retain recent IDs in this tab when storage fails. Expire entries, cap work, honour visibility and access, and stop on a final verdict. Do not store code. |
| 6 | Read consecutive verdicts | Open the exact submission or dismiss it | Preserve the current link, focus and verdict while later results wait. Include scores when available. Offer a clear remaining count, Escape and a return to the previous field. |
| 7 | Monitor support | Read live changes with or without permission for desktop alerts | Keep optional notification code off unrelated pages. Ask only from a deliberate interaction. Show denied or unavailable state and preserve live updates when storage or browser APIs fail. |
| 8 | Find a ticket | Narrow the list and open the thread | Put creation before optional alerts, reduce closed filter space, retain the problem and filters on updates. Keep empty results and removed-row focus recoverable. |
| 9 | Review a discussion | Read the messages and jump to reply | Group author and time, use light separators, move the repeated staff destination to one permitted action. Preserve no-script navigation, message links, phone targets and the notes dialog. |
| 10 | Respond to a live ticket | Retry a missing message in place | Coalesce duplicates, preserve message order, focus and any reply. Bound status changes and message reads. Keep failures distinguishable and never replay a write. |

Use the scales in 23. Keep the same original logo and local fonts. Apply the
same focus, contrast and target checks to both languages and schemes at
1440px and 390px with a 320px stress check. Include denied permissions,
blocked storage, quota failure, late arrivals, offline recovery and native
keyboard navigation. Scope visual changes to the task that needs them.

Verification from review 13 included 30 targeted Django tests, Chromium and
Firefox form and notification checks, plus 72 ticket cases across six widths
and two languages. Both browsers handled denied storage, an uncertain send,
consecutive verdicts, duplicated and out-of-order message events, a failed
read followed by a retry, and keyboard return from notes. Writes and service
failures were intercepted in the isolated preview. A local event daemon
delivered test status broadcasts. No judging or production events were used.

## Review 14 — keep the page still and make writing optional

The flow under test goes from reading a post or problem to writing a
solution, checking its result and asking for help. A moderator can follow
the ticket into the staff editor. Browser plugin not available. The baseline
used Playwright and Chromium in a local read-only preview. The broad audit
covered 168 public route and viewer pairs at 1440, 390 and 320px plus 132
staff destinations. The public set includes ten permission denials, two
missing pages and an ineligible resolver. The staff sweep wrote all 132
records before its process exited with signal 15. Verify the sweep again.

### Five findings before changes

Three cold loads per size and route with a signed-in staff fixture, Warm
Harvest and Vietnamese produced the following measurements. Shift is the
median sum of layout-shift entries excluding recent input during initial
load. Resource sizes are decoded local bytes excluding the HTML response.
These figures describe this fixture. They cannot predict field latency.

1. The 390px problem page closes its links after paint, moving the first
   paragraph and examples (0.1229). A ticket closes its details the same
   way, moving the conversation and reply field (0.2119).
2. On submit, the statement opens late at 1440px, the file panel disappears
   and the editor changes size. The measured sums were 0.2778 and 0.1460
   at desktop and phone sizes. A slow editor can also take over a field
   that already has a selection.
3. The desk and phone submission lists move by 0.0656 and 0.0791 as actions
   and filters change. Ranking controls move the phone table by 0.0629.
   A user following a row can lose the handle or activate a different link.
4. A solver reading a statement receives 1,217,409 bytes including a full
   Markdown editor. Reading one post, contest or ticket also costs over
   1.2 MB. The home page loads 28,645 bytes of icon CSS with no matching
   icons in this fixture. A missing editor script must leave a usable field.
5. The staff ticket change form shifts by 0.1246 on desktop when the section
   index and fields appear. Its inline removal target measures 16px wide.
   Short labels in the public footer and tab rows also miss the 44px goal.

### Ten changes in journey order

| # | Screen and purpose | Primary action | Alternative, decision, failure and exit |
| --- | --- | --- | --- |
| 1 | Home, lists and content pages | Follow a story or a task | Use local outline icons for built-in actions. Keep support for older content icons, the unchanged logo, theme, language and density controls. Avoid unused icon downloads. |
| 2 | Statement and support details | Read the first example or message | Set the initial disclosure before the following content paints. Keep the native summary available without scripts. Respect a deliberate toggle and avoid closing over focus on resize. |
| 3 | Solution workspace | Read the statement beside code on a wide screen | Start collapsed on a phone. Permit a manual change, keyboard scrolling, copying and maths. On failure keep the ordinary link back to the problem. |
| 4 | Language and source form | Write or import one solution | Start with the selected language's fields. Match the initial source and final editor heights. Retain typing, selection, validation and a plain field when enhancement fails. Keep file-only, resubmit, quick and no-script routes. |
| 5 | Submission history | Find a run by ID, handle or problem | Set initial filters and staff action geometry before the table moves. Preserve both colour modes, scores and all permitted actions. Keep a native route to filters and management without scripts. |
| 6 | Contest standings | Follow a participant | Reserve the enabled toolbar on narrow screens. Keep filtered or empty states, permissions and refresh feedback. The table stays readable if scripts fail. |
| 7 | Discussion, new comment or reply | Type immediately in a normal field | Keep posting available without downloading Ace. Reuse the same field for formatting. Keep the parent, independent drafts, validation, reply cancellation and leave protection. |
| 8 | Comment and ticket Markdown | Open formatting or preview on demand | Share successful asset loads. Bound delays, offer retry after errors and offline use, keep typing possible and never send a comment automatically. Preserve selection, focus and input method composition. Keep authoring editors eager. |
| 9 | Staff editing | Jump to a section and edit it | Reserve the index only for multi-section forms. Keep mobile access, error links and a linear no-script form. Preserve Django permissions, data and save semantics. |
| 10 | Staff inlines and shared navigation | Select the intended small action | Give short navigation labels and inline removal links a 44px target. Keep visible focus and avoid overlapping adjacent actions or obscuring content in Compact. Check cancellation and safe return. |

Follow the five inputs, surface order and spacing and type scales in 23.
Use native fields and real content during loading. Use an unobtrusive text
status for an optional editor and reserve space matching the final controls.
Keep one account panel and the full feed. Avoid new cards, artwork, animated
placeholders and dependencies. Compare three cold loads with the same
fixture and sizes. Aim for under 0.05 initial shift on these routes and a
40% reduction in reading bytes on the four editor-heavy pages. Check
keyboard exits, denied or delayed assets, no scripting, contrast, mobile
targets, both palettes and both colour schemes in the browser. Re-run the
broader audit and record exceptions before making a completion claim.

### Follow-up measurements

The 132 staff destinations across 35 models returned 200. At 1440 and
390px the automated WCAG A/AA checks found no violations. At both sizes
and 320px the document fit the viewport and identifiers were unique.
The 55 focused Django tests including the upload field passed. Three
new cold loads per route and width put every median initial shift below
0.03. At 390px the statement, submissions and standings measured zero,
the solution form 0.0283, ticket 0.0157 and staff editor 0.0281. Reading
bytes fell by over 40% for the statement, contest and ticket. One post
missed the target on desktop. The next review isolates the cause.

## Review 15 — read a discussion, reply and act on current information

The flow starts at a news item or task, follows a revision and a reply,
continues through a staff decision, and returns to live results. Reproduced
in the read-only preview using Chromium with intercepted writes. These are
observations from the fixture and simulated network timing.

### Five findings before changes

1. The first formula in a comment starts 940px down a 900px window.
   An 80px prefetch margin requests MathJax on all three desktop loads,
   increasing decoded post resources from about 550 KB to 1.64 MB.
2. At 390px the moderator sees two action rows for each short message.
   A tiny revision arrow sits next to the same words as the edit action.
   All four comment requests have no timeout. A vote increments the old
   number locally even when another reader has voted in the meantime.
3. Closing one vote dialog and opening another before the queued close
   event arrives aborts the new read. The second dialog displays an error
   for a valid response. A stale response can also replace its contents.
4. Hiding a parent discards a typed reply in its subtree. The confirmation
   names only the parent. Three comments become one but the article still
   reports three. Focus jumps to the section title even after moving on.
5. Two simulated verdicts with the refresh interval shortened produced
   two simultaneous statistics reads. Returning them out of order rolled
   the total back from 99 to 42. A failed statistics fetch also reports
   a lost connection even when live rows are still arriving.

### Ten changes in journey order

| # | Screen and purpose | Primary action | Secondary action, branch and exit |
| --- | --- | --- | --- |
| 1 | Read the post | Follow a discussion link | Delay the formula engine for offscreen comments until the reader reaches them. Keep visible statements, disclosed comments, revisions and previews typeset. Retain TeX when loading fails. |
| 2 | Scan the thread | Vote or reply | Keep the 28px arrows, 16px score and 44px targets. Group editing and moderation on narrow screens. Support native navigation without scripts and Escape with keyboard return. |
| 3 | Review an edit | Navigate to the previous or next version | Label the version and keep the body during loading. Bound the read and reject unexpected documents. Show the error beside the action and allow another attempt. |
| 4 | Vote once | Verify the updated score | Use the confirmed server total. Keep focus, guard repeats and leave an uncertain write unplayed. Surface offline, permission and network errors. |
| 5 | Inspect voters | Open the list for this comment | Keep only the latest dialog request. Show an empty row or an in-place retry. Support Escape and return focus. |
| 6 | Respond to a reader | Write a reply with context | Name the parent. Keep drafts independent when collapsed and during optional Markdown enhancement. Show offline feedback at the submit button. |
| 7 | Moderate a thread | Check the affected replies before hiding | Prevent loss of unsent replies including collapsed ones. Allow cancellation. Guard the affected branch while awaiting confirmation and keep unrelated drafts editable. |
| 8 | Resume reading | Move to a nearby remaining comment | Update the article count, including the mobile and accessible names. Show the empty state at zero. Preserve focus if the reader has moved away. |
| 9 | Check live submissions | Read the current totals | Serialize and coalesce refreshes under the existing cache interval. Reject incomplete data as a unit. Keep row updates and filters independent. |
| 10 | Recover from stale statistics | Retry just the statistics | Keep last known values and distinguish a failed read from a disconnected event stream. Bound the request, pause while offline or hidden and resume reads only. |

Use the existing scales and colour inputs in 23. Keep long-form content
on the canvas with one separator per discussion entry. Reserve text and
control space while loading. Check the interactions with keyboard alone,
both colour schemes and densities, 1440, 390 and 320px layouts, and
Chromium and Firefox. Use local fixtures for writes and event delivery.

### Follow-up measurements

With an empty Chromium cache, three loads per route at each of 1440 and
390px gave these median decoded resource sizes. The figures exclude the
document. They describe the local dataset, not production transfer sizes.

| Reading route | Baseline bytes | After reviews 14–15 | Reduction |
| --- | ---: | ---: | ---: |
| Problem | 1,217,409 | 561,000 | 53.9% |
| Contest | 1,215,452 | 559,043 | 54.0% |
| Post | 1,212,586 | 556,177 | 54.1% |
| Ticket | 1,210,686 | 549,023 | 54.7% |

All 20 route/width medians stayed below 0.03 for initial layout shift.
The eager staff ticket editor gained 2,457 bytes. Its mobile shift fell
from 0.0668 to 0.0281. On 168 public route/viewer checks, each at three
widths in two configurations, the document fit, each page had one h1 and
the two larger widths passed the automated A/AA checks. Per run, 155
returned 200, ten denied access, two missing resources returned 404 and
one unavailable resolver returned 409. Standalone errors bypass preview
cookies and use the account palette. An actual Summer profile kept Summer
on 403. The external avatar and statistics POST were deliberately blocked.

Chromium and Firefox recovered from a stalled revision after 12 seconds.
Both showed WA and PA at 50/100 with identical score fills and distinct
verdict fills in a 16-row, six-digit fixture. Real QA rows were used to
cancel a single rejudge and inspect and cancel a filtered bulk review.
Authoring and admin Markdown editors retained changes across preview,
keyboard exit and resize with local preview responses.

## Review 16 — stay in control during a lookup or interruption

### Five findings before changes

1. A failed suggestion request on the home or members page looks like no
   matches. With the browser offline, Enter leaves both pages for a network
   error, losing the handle and the place in the table or feed.
2. The optional registration map tries once. In a 503 check, closing and
   reopening it made no new request. An unresponsive download has no limit.
   A map already loaded also keeps the old position after a field change.
3. During two-factor sign-in a stalled security key request still holds the
   button after 12.5 seconds. Escape and typing a code leave it pending.
   The reader has no progress text or way to abandon the pending request.
4. Pasting two known names and one unknown name into the problem editor
   selects two and erases the third. A failed lookup still suggests pressing
   Enter. A hanging one blocks the next list even after the text changes.
5. With an unsent reply on the Preview tab, attempting to hide its parent
   leaves focus on Hide. The warning is below the fold and its intended
   focus target is inside a hidden panel.

### Ten changes in journey order

| # | Screen and purpose | Primary action | Alternative, branch, failure and exit |
| --- | --- | --- | --- |
| 1 | Home and member lists | Find a handle | Cancel superseded requests, allow input method composition, validate suggestions, bound the wait and keep native manual lookup available when suggestions fail. |
| 2 | Standings and search results | Reach the matching row | Keep the query and focus when offline. Clear obsolete feedback after recovery. Keep local participant lookup working offline and keep the ordinary GET route without scripts. |
| 3 | Registration or profile setup | Choose a time zone | Prefer the existing field. Load the optional map only on demand and reserve its space. End loading after a bounded wait. Keep the typed value and allow retry without resetting the form. |
| 4 | Map selection | Confirm a location | Reopen at the current value. Escape or collapse cancels pending work. Navigation with arrows and confirmation with Enter must work without a pointer. |
| 5 | Two-factor login | Use a code or a security key | Indicate progress and offer cancellation, keyboard return and an offline message. Keep a code path when configured. Never retain a credential on return. |
| 6 | Interrupted verification | Retry the chosen method | Stop an obsolete request when changing methods or leaving. Reject late results and repeated sends. Preserve server validation, redirect and account policy. |
| 7 | Problem and contest authoring | Add a list of handles | Retain single-user search. Deduplicate names and match them in the current permission scope, independent of formatted display names. Keep existing selections. |
| 8 | Incomplete participant list | Correct unmatched names | Identify missing entries without silently dropping them. Show the resolved count and retain a path to correct or discard remaining input. |
| 9 | Pending list or failed lookup | Retry or cancel | Bound the wait and invalidate older responses. Keep editing possible. Prevent accidental save of an unresolved batch. Never save automatically on reconnect. |
| 10 | Comment moderation | Resume the protected draft | Restore a visible writing surface and focus before showing the warning. Preserve text, selection and side-by-side editing. Keep hide and submit explicit. |

Use the existing five inputs, spacing and type scales in 23, with one
inline status at the relevant field. Keep optional actions out of the
initial reading path. Check both languages, palettes, densities, keyboard
exit, offline and retries at 1440 and 390px plus 320px. Use simulated
credentials and responses only. Recheck server permission branches with
isolated fixtures and repeat the broad rendering and performance checks.

### Re-audit before closing review 16

Both browsers measured 38px on Add, Discard and the failed map retry.
Use the 44px control primitive. Holding a suggestion for eight seconds or
an image or batch for twelve recovered with the typed values intact.
Ordinary member lookup produced a pagination warning. Order by username
and use the same organisation membership checks for both ways of adding
people. An administrator is already a member in this model.

With scripts disabled the registration select and handle search worked.
The tester and participant selectors had zero options on empty forms.
Offer one native, labelled disclosure for adding usernames. On save,
resolve all additional names within the allowed list, retain existing
choices, and reject unresolved input with an editable list. When enhanced,
keep the live match count, explicit correction and discard. Escape should
collapse the list without losing work. An unfinished list must reopen on
save. Never send user lists automatically.

Blocking just the sign-in script left the security-key-only form empty.
Reserve a native reload link at that position until the script is ready,
retain the optional one-time code and carry the return destination through
a GET. Keep the no-script explanation and the separate sign-out action.

The picker and the final save must agree about which people can be added.
Keep an existing participant even if they have since left the organisation,
but restrict new choices to the same membership scope for both IDs and
typed names. Verify a real save and a failed edit of both relationships
in an isolated database. The native empty picker should be absent from
keyboard navigation and the disclosure should lead to one named text box.

A paste of 287 names created a 9,746-character query in both browsers.
With a simulated 4 KiB request limit, every retry got a 414. Send small
sequential lookups only after explicit confirmation. Apply matches together
when every response succeeds. On failure, edit, Escape or discard, cancel
the outstanding request and preserve the previous selection.

### Verification

The expanded group finished with 72 passing Django tests. A second pass
found that posting an out-of-group ID directly succeeded in both editors.
The field now checks membership as well as the lookup. All 51 tests in
the subsequent authoring, account, organisation and contest run passed.
That run includes editing both relationships via the rendered form,
rejecting a later invalid edit without altering saved selections, retaining
a former member and rejecting new IDs from outside the group.

In Chromium and Firefox, Tab from the expanded native control landed on
the labelled textarea. The empty selector took no space. Key-only login
kept a reload action with scripts disabled or the enhancement blocked.
The large paste now used three requests of at most 3,494 query characters.
A simulated failure on the second left both input and selection intact.
Retry matched the two known people and kept all 285 unmatched names.
The 320px editor and its partial-match state passed the automated A/AA
checks. No real credentials, judging, mail or external services were used.

## Review 17 — find a result without losing the search

### Five findings before changes

1. At 390px an active submission search showed a count of three. The
   student could not tell whether a language or a verdict hid a result.
   On the problem list a zero lower bound and a progress constraint were
   equally hard to discover. Reset was the only fast way back.
2. All, Mine and Best linked to bare routes. A change of view lost the
   problem code, language and statuses. Mine also needs to override an
   explicit username while the organisation or contest stays in scope.
3. Enter in the language picker submitted the whole history search.
   In registration the organisation search sent focus to Username and
   flagged four unrelated fields. Both browsers reproduced both failures.
4. Offline, Enter went through on home, problems, tags, contests and
   submissions. A network notice above the fold could not prevent losing
   the query. The problem list also posts remembered preferences.
5. At 1440px in English, Statistics sat alone on the next line of a
   filtered history. At 390px in Vietnamese, both Statistics and Random
   could occupy a line of their own. On a short screen the first usable
   result moved below controls whose labels explained little.

### Ten changes in journey order

| # | Screen and purpose | Primary action | Secondary action, branch and recovery |
| --- | --- | --- | --- |
| 1 | Home, problems, tags, contests, history | Search on purpose | Keep input, focus and selection offline. Give a local retry message. On reconnect clear the warning and wait for a new request. Preserve native forms without scripts. |
| 2 | Registration and profile setup | Find an organisation | Match Vietnamese with or without accents. Enter focuses the first matching choice. Space selects it. Zero matches leave focus on search. Never validate or submit the account as a side effect. |
| 3 | Language, problem type and ranking options | Narrow visible choices | Reuse the same keyboard contract. Support composition, Escape to clear, then Escape to close and return focus where applicable. Keep hidden choices selected. |
| 4 | Problems | Read applied conditions | Show category, range including zero, progress, options and types outside the collapsed panel. Keep search text in its field. Pair the result count with filters, keep Random reachable. |
| 5 | Problems with few or no results | Remove one condition | Retain unrelated selections, text and ordering. Handle remembered preferences through the normal scoped POST. Reset clears preferences. Preserve an exit from invalid ranges and full text errors. |
| 6 | All submissions | Switch to Mine and back | Carry repeated statuses and languages, problem and visible organisation. A route-bound user wins over a typed username. Drop page numbers, review flags and unrelated parameters. |
| 7 | Problem and contest history | Compare Best and chronological attempts | Keep task, contest and eligible filters. Preserve ranking SQL, visibility checks and rejudge scope. Changing tabs never starts a review or a write. |
| 8 | Filtered history | Remove one active choice | Show status codes, language names and organisation in a compact list. Allow native GET removal or a full reset on page one. Keep score colour and account preferences separate. |
| 9 | History on a narrow screen | Apply the edited filters | Group display options and statistics. Keep an explicit submit next to expanded choices. Reserve working space for the fields and keyboard focus. Keep filters usable without scripts. |
| 10 | Empty lists, Back and interrupted requests | Recover the previous context | Offer a scoped reset or a route to browse. Keep the current results visible until navigation succeeds. Back restores controls. On error allow correction. Never retry a search or a write automatically. |

Use the scale in 23. Give removal controls a text label and close icon
with a 44px target, a keyboard ring and a restrained hover tint. Keep
the row on the page canvas. Do not add decorative panels or a loading
animation for local filtering. Check 1440, 390, the breakpoints between
them and 320px, both palettes and languages, normal and compact density.
Verify native requests in isolated Django tests and intercept browser
writes. Compare the cold reading and editing paths with review 16.

### Verification

The 69 focused tests and Flake8 passed. The full isolated suite discovered
369 tests, with 366 passing and three skipped. In Chromium and Firefox the
ten discovery routes passed automated A/AA and viewport checks. Offline
Enter was cancelled on all five search forms. Enter in registration moved
to the first matching organisation without triggering validation. The
authoring test includes the organisation administrator because the
membership signal adds that person to the organisation.

## Review 18 — keep the visible results and controls in agreement

### Five findings before changes

1. At 961px the two history inputs shrank to 50px each in Vietnamese and
   74px in English. Only the first letter of the problem code was visible.
2. With WA applied, typing a handle or selecting Java and removing WA
   lost the new input in both engines. Native links used the last response.
3. A history URL with five selected values displayed just two removable
   choices. A saved problem search with category zero said there were no
   problems on the site. Deleted types were counted but had no name.
4. Two accepted solutions appeared in Best for the sample problem. The
   statistics panel reported three because it included a second attempt
   by one solver. It could also count a previous verdict during regrading.
5. A history with seven rows and a pending submission reported six.
   Partial accepts looked like full solves in the breakdown, although
   the rows identified them as PA.

### Ten improvements in journey order

| # | Screen and purpose | Primary action | Secondary action, branch and recovery |
| --- | --- | --- | --- |
| 1 | History at intermediate widths | Read both search terms | Let display options share space with filters where possible. Reserve at least 8rem per field and reflow before clipping. |
| 2 | History with filters applied | Remove a single choice | Keep the current text, checked languages, statuses and organisation. Clear resets everything in the same scope. |
| 3 | History with edits pending | Change tabs | Keep edits, honour the target user or task, drop review flags and paging. Preserve native links to the last applied search without scripts. |
| 4 | Shared history link | Identify a missing option | Expose an active status even if normally hidden. Keep unrecognised conditions removable without silently broadening a search or bulk action. |
| 5 | Saved problem search | Repair an obsolete category or type | Identify unavailable values, retain valid types and show a scoped reset. Count only effective filters, including zero bounds. |
| 6 | Empty or invalid search | Correct one field | Keep one visible reset, associate the range error and distinguish full text from ordinary title search. |
| 7 | Best and contest Best | Compare the actual ranked attempts | Use the same selection for the table, pagination total and the statistics response. Reuse that count within a request and preserve the ranking rule. |
| 8 | Results during grading | Identify pending work | Count each attempt once. A stale verdict is ineligible. Keep terminal errors and results with no code accounted for. |
| 9 | Score and verdict displays | Distinguish full and partial acceptance | Show separate AC and PA counts. Keep WA at half points in WA. Preserve the combined AC filter and both colour modes. |
| 10 | Live results and return navigation | Refresh or resume | Keep the last complete distribution if refresh fails. Restore selection counts on Back, keep offline input and never retry writes. |

Use the type, colour, focus and 44px target rules in 23. Test 320, 390,
960, 961, 1024, 1152, 1153 and 1440px, both languages, both palettes,
keyboard navigation, no scripts, malformed links and an interrupted
statistics refresh. Keep ranking, contest access, judging and rejudge
confirmation unchanged.

### Verification and follow-up

Chromium in Vietnamese and Firefox in English each covered three history
layouts at 23 widths from 320 to 1440px. At 961px the two search fields
now measured 235px each in Vietnamese and 246px in English. The narrowest
two-field layout left 130px per field. Open controls kept their 44px
targets, including at 1120 and 1121px. The checks included long organisation
names, an invalid range, restored choices, tab changes, hidden options,
composition and offline recovery. With scripting disabled both browsers
submitted the native history form and exposed one reset on each of four
problem searches at six widths.

Eight intercepted reads per engine included missing categories, a negative
total, an inconsistent sum, HTTP 503, a manual retry and a reconnect.
Only complete responses replaced the counts. A zero response hid the
breakdown. No browser write was required.

The full suite initially passed 371 tests with three optional skips. Two
new regressions then reproduced a stale count for an empty filter and an
invalid organisation expanding to the full selection. Keep explicit empty
choices distinct from missing fields, including in cached statistics.
Reject nonpositive organisation IDs before any review. A browser with
single-argument URLSearchParams.delete now keeps sibling languages.
The 76 focused tests passed after these changes, including the batch
review tests with a mocked queue.

## Review 19 — keep your place in the standings

### Five findings before changes

1. Both engines put the keyboard target behind the sticky username twice
   when stepping back across the combined board at 390px. At 1024px the
   name scrolled away. Search moved focus to an invisible link and left
   the rank at least 232px to the left of the screen.
2. The combined board repeated the same five task codes across different
   contests. Touch users had no equivalent of the hover title. A 358px
   viewport into the table exposed just one complete problem column.
3. A saved organisation filter showed only (1). A shared link to a hidden
   participant gave no feedback. Finding someone and then failing a new
   search left the old row and URL selected in both engines.
4. The empty board placed its message inside a 484px table at 390px. The
   sentence was clipped. It also offered search and a row of zero totals
   for a field with no participants.
5. Toggling virtual participations offline lost the whole board. Replacing
   a live table discarded its highlighted row. The refresh used the index
   of a control even when the row's available actions changed.

### Ten changes in journey order

| # | Screen and purpose | Primary action | Alternate path, decision and recovery |
| --- | --- | --- | --- |
| 1 | Combined standings | Identify the contest behind each set of tasks | Group only visible tasks in server order, with accessible headings. Keep one CSV header and the same contest-qualified keys. |
| 2 | Wide standings | Move across problem columns | Offer previous and next controls only on overflow. Preserve touch, keyboard scrolling and the standard table without scripting. |
| 3 | Comparing results | Keep the solver in view | Pin the handle when scrolling. Keep a focused problem clear of pinned cells and the sticky header in both directions. |
| 4 | Personal result | Jump to my rank | Offer a shortcut only when the signed-in handle occurs in the displayed data. Show rank and identity together. No extra request. |
| 5 | Participant search | Find a handle or retry | Match case-insensitively. Keep a canonical link on success. Clear the previous highlight and participant fragment on a miss. |
| 6 | Shared participant link | Recover a hidden result | Explain the filter and offer a deliberate clear-and-find action. Do not clear it silently or include hidden contestants in suggestions. |
| 7 | Organisation comparison | Inspect and remove applied filters | Keep the selected names visible and removable outside the options. Preserve tied ranks, absolute positions and accurate exports. |
| 8 | No participants | Read the empty state | Keep it within the viewport. Suppress unusable lookup and totals. Keep the contest link, virtual switch and route back. |
| 9 | Virtual results | Switch participation scope | Offline, revert the checkbox and keep the current table. Clear the warning on reconnect and wait for a deliberate change. |
| 10 | Live standings | Continue from the current row | Restore the matching visible row and action, including a changed rank. Keep the previous board while loading or after failure, and keep keyboard focus reachable if the row disappears. |

Use the existing five inputs and type scale. Keep the table on the page
canvas. Give navigation and removal controls 44px targets. Check both
directions of keyboard travel and actual visibility at 320, 390, 700,
1024 and 1440px. Include empty, ICPC, official and combined results,
filtered rows, interrupted reads, no scripts and a frozen board. Do not
change score computation, contest visibility, stored solutions or judging.

### Verification and follow-up

Across combined, ICPC, standard, official, empty and completed contest
standings, Chromium and Firefox each passed 1,040 Tab and Shift+Tab steps.
Hit tests checked the focused link against sticky cells at 320, 390, 700,
1024 and 1440px. Both engines passed the checks with scripting disabled on
the six routes, including forward and backward traversal of combined tasks.
The original Chromium run hit the server restart. It passed once the local
preview responded. The tested axe rules at 390 and 1440px returned no issues.

An additional audit found two failures in both engines. A response cut after
the first rank cell replaced five complete rows. Hiding a focused search or
scroll control returned focus to the body. Require a complete fragment with
the expected cells and move focus to the standings when a control disappears.
Both engines then passed 10 simulated live reads and 17 additional reads
each, including six server fragments, malformed tables, empty transitions,
a delayed response, HTTP 503, changed row actions and reconnect. The frozen
transition used a fixture response because the local frozen contest had ended.
Long organisation names, removable filters, personal rank, grouped CSV
columns and offline virtual switching passed. All 27 ranking and authoring
tests passed. Browser checks used read-only local fixtures.

## Review 20 — from a changed line to a correction

### Five findings before changes

1. On submission 11, both browsers copied 34 characters for a 33-character
   file. The highlighter appended a newline. A local input with two leading
   blank lines lost both, shifting every subsequent line number.
2. At 320px, a 286px viewport contained 354–355px of code. The reader had
   no wrap action, the number column could scroll away, and selecting a
   line marked only its number. Each line link was 44px wide and 20px high.
3. The submission reader offered arrow keys with a single Tab stop. Generated
   init.yml repeated the older gutter with one stop per line. Neither had a
   large equivalent for jumping directly to a line.
4. Following the resubmit link dropped the selected line. A direct link to
   line 8 also placed the editor at line 1 in both engines. An invalid link
   gave no clue about the valid range.
5. The comparison identified submissions 11 and 12 and their changes.
   Opening either file started at its first line. Blocking the worker left
   no retry beside the message. Long comparisons required scanning unchanged
   context to find each separate edit.

### Ten improvements in journey order

| # | Screen and purpose | Primary action | Alternate path, decision and recovery |
| --- | --- | --- | --- |
| 1 | Read a submission or generated YAML | See the same logical lines as the stored text | Preserve leading and trailing blanks, tabs and an absent final newline. Escape unknown languages. Avoid one DOM control per line on exceptionally large files. |
| 2 | Reuse code | Copy the complete source | Keep a single copy on ordinary pages. Preserve original line endings for the clipboard call and keep native selection and the permitted raw endpoint available. |
| 3 | Read a long line | Toggle soft wrapping | Default to wrapping on narrow displays. Keep indentation, an aligned gutter and local horizontal scrolling when wrapping is off. Do not modify the text. |
| 4 | Navigate code | Jump to a line using a large labelled control | Validate the number inline. Keep the current line on error. Arrow keys, Home and End work in both readers. Escape returns to the opener. |
| 5 | Review a location | Follow or copy a line link | Keep the whole row visible below the header, mark the current position in text and preserve the query. An invalid link offers a correction. |
| 6 | Correct an attempt | Open Resubmit at the selected line | Carry only the line fragment to an existing authorised action. Honour it in Ace and the native fallback. Never overwrite an edited draft or initiate submission. |
| 7 | Inspect a comparison | Open the relevant line in either file | Keep both file links, original IDs, signs and verdicts. Use the correct old and new numbering across unified and split views. |
| 8 | Scan a longer comparison | Move to the previous or next change | Distinguish changes from context, expose position, retain bounded rendering and handle a layout switch without losing the current change. |
| 9 | Interrupted comparison | Retry locally | Keep both source links usable while busy, after a failure and without scripting. Ignore stale work and never send source to another service. |
| 10 | Finish or leave | Continue reading or return to results | Preserve native navigation and permissions. Avoid duplicate Tab stops, trapped focus, new dependencies and persistent source storage. |

Use the existing tokens and monospace face. Preserve compact code spacing,
give toolbar controls 44px targets and use a single shared reading surface.
Test actual clipboard inputs, punctuation, whitespace, malformed links,
wrapped lines, worker failure, keyboard exit, editor fallback and both widths.
Run the existing submission permission and problem-data tests.

### Verification and follow-up

Chromium and Firefox passed the reader checks with five source fixtures at
ten widths from 320 to 1440px. The clipboard received the original content
including CRLF, blank lines and a null character. Both editors reached line
8, including the native fallback when the test blocked Ace. Keyboard exit,
invalid links, denied clipboard and storage access, IME, empty files and
four no-script routes at five widths passed. The tall-file tests reached
line 120,000 of 140,000 and kept a line longer than the viewport visible
on resize. A second audit removed an extra Tab stop on unwrapped files.
Left and right still moved the source horizontally from the line itself.

The first comparison reached three of six edits and lost focus on resize.
Both engines now reach all six across pages, retain the correct side of
line 180 and pass ten comparison fixtures, including 702 source links in
one file pair. The change counter also follows manual line navigation.
The test now checks that selecting line 12 identifies edit two before
advancing to edit three. Blocking the worker, an eight-second timeout,
malformed data, a message error, a late result and repeated retries all
kept recovery available. The tested axe rules reported no violations at
390 and 1440px. Some rapid navigations cancelled a font request in Firefox.
The local server served both font files. The four worker tests and 39
focused Django tests passed in the isolated environment.

## Review 21 — from profile activity to the attempts behind it

### Five findings before changes

1. The member list showed 1832 for the sample solver. The profile used the
   most recent contest value of 1600 next to rank 3, computed from 1832.
   Two other rated members had no rank because they had no rating events.
   The chart gave no signed change or persistent link to its selected result.
2. Both browsers opened on a zero day immediately after a day with seven
   attempts. The empty squares in Summer light were almost the same colour
   as the canvas. In a February fixture, switching back from the last year
   to 2025 repeated five attempts. There was no option for 2026 alone.
3. The activity inspector had the right count after selecting 20 December
   but no route to its seven attempts. Enter did nothing. The history had
   no day filter. With scripting off, the profile left a heading without
   the activity or a nearby way to choose a day.
4. The activity query counted every attempt, while the destination restricts
   problems, contests and participation. Its cache key omitted the viewer.
   Applying today's Toronto offset to 04:30 UTC on 30 June put the attempt
   on 29 June. The historical offset put it on 30 June. The statistics
   query also applied a single offset to a whole interval.
5. Editing the statistics period from seven to thirty days left Apply locked.
   The pending seven-day response then replaced the table. A second simulated
   response with the wrong days and inconsistent totals also replaced the
   complete report. Both browsers reproduced this with local responses.

The profile editor opened at 390px and Escape returned from Ace to its
formatting toolbar. Keep that path intact. The linked results table and
large day controls already offer alternatives to small chart marks.

### Ten improvements in journey order

| # | Screen and purpose | Primary action | Secondary action, decisions and recovery |
| --- | --- | --- | --- |
| 1 | Identify a member | Read the current rating and rank from the same population | Open the matching ranking. Keep zero distinct from unrated. Hide ranks on unlisted profiles. Leave historical values in results. |
| 2 | Understand a rating change | Inspect the contest, date, rank, rating and signed delta | Open the correct standing. Support touch and keyboard without hunting for a point. Keep the results table usable without scripts and handle a single result, equal dates and flat ratings. |
| 3 | Choose an activity period | Switch explicitly between the last twelve months and a calendar year | Include the current calendar year and leap days. Keep the period selector when a year is empty and expose a way back. |
| 4 | Find a specific day | Start on the last active day and inspect other dates | Provide clear empty cells and a selected outline in both themes. Preserve the weekday column and selected date on resize. Offer single-day and keyboard movement. |
| 5 | Follow activity | Open the selected day's visible submissions | Offer the same destination on a large control and the active square. Preserve the date on return. Keep a plain date form without scripting. |
| 6 | Reconcile totals | Count the same attempts the viewer can list | Apply existing contest and problem visibility and the viewer's time zone. Avoid cross-viewer counts and apply each day's real local boundaries, including 23- and 25-hour days. |
| 7 | Narrow history | Combine a local day with problem, author, organization, status and language | Preserve choices across tabs, result counts and pagination. Remove one choice or clear all. Show an inline correction for a malformed day without widening the search. |
| 8 | Follow new results or review a batch | Keep live rows, best solutions and review totals inside the selected day | Honour existing permissions and signed scope. Keep a safe way back. No automatic rejudge. No change to judging or score calculation. |
| 9 | Run a staff report | Apply a range in the browser's time zone | Cancel superseded reads on edit, keep Apply available and retain the last complete report with its interval. Show real progress, validation and offline recovery. |
| 10 | Check the report | Compare daily rows and breakdowns for the same interval | Reject a partial or inconsistent response before replacing anything. Retain the explicit retry path, empty state, date pagination and restricted access. |

Use the existing five colour inputs, 4/8/12/16/24/32/48/64px scale,
13–16px body and labels and existing heading scale. Keep the chart on
the canvas with one restrained accent, tabular numerals, 44px equivalent
controls and visible keyboard focus. No chart library, extra panel or
third-party call. Exercise 320, 390, 760, 1120 and 1440px including compact
mode. Use isolated Django tests for writes and intercept every browser
statistics POST. Recheck the editor exit, narrow histories and header links.

### Verification and remaining date cases

The first pass covered the activity inspector, history and local staff
reports in Chromium and Firefox. From a profile with seven attempts on
20 December, Enter opened exactly seven rows and Back restored the day.
Checks included 12 profile and 17 filter widths, repeated and invalid
dates, the no-script forms, offline recovery, live rows and 13 malformed
report responses. Staff report requests were intercepted. Firefox needed
one fewer Tab stop in the calendar. Both engines now reach the selected
day directly. The daily table fits 390px and scrolls locally at 320px.

The extended pass covered 189 combinations of URL and viewer at three
widths in Vietnamese and English/Compact. The 13 interrupted guest URLs
were measured separately and merged by URL and width. Each configuration
returned 176 successes, 10 permission denials, two deliberate missing
resources and one unavailable resolver. Each had one main heading, no
page overflow, duplicate IDs or script exceptions. The selected axe rules
reported no violations at 1440 and 390px. Gravatar and report POSTs were
blocked in this pass. The external magazine viewer is outside this check.

Two more cases affect step 6 and step 10. On MySQL 8.0.46, a simulated
missing zone in an otherwise populated database returned one null group
for seven attempts. Rendering the day raised an exception. Converting
01:00 UTC on 30 June 1960 to Toronto returned 30 June instead of 29 June.
Verify conversions before exposing any group. If the database cannot
reproduce the local day, regroup the same visible records with the
application's zone, preserving verdict, organization and language.
Avoid a query for every day. Cover mixed valid and invalid groups,
empty reports and both edges of the day in the isolated test database.

## Review 22 — what it costs to open the next screen

### Five findings before changes

1. A visitor reading news received a 237,206 byte stylesheet including
   the editor, staff report, standings, source comparison and activity
   calendar. Only 27,685 of 237,195 source characters matched on the
   initial guest feed across desktop and mobile. The login page matched
   16,029. These are Chromium coverage observations, not deletion lists.
2. Submissions and contests alone contributed 30,389 and 27,982 CSS
   characters. Only a small part belongs to notifications or to the
   active contest controls shared across pages. Removing either sheet
   wholesale would silently break these controls on unrelated screens.
3. A static problem list and a sign-in form both waited for jQuery and a
   cookie plug-in before rendering. Ordinary form validation and density,
   theme and navigation controls have native browser equivalents. Existing
   editors, custom scripts and live updates still depend on their load order.
4. Staff ticket editing used 1,633,540 decoded resource bytes in local
   development. The form loaded the same address-generation scripts as
   the two staff forms with automatic slugs. The local unminified regular
   expression library alone measured 232,381 bytes. Validate actual form
   media before excluding any dependency. Production bundles differ.
5. The feed's short Rating link, the clock link and several standalone
   handles had smaller hit areas than adjacent controls. Two successive
   contest links went to the same time conversion page. The calendar
   has a full-size equivalent. Keep real prose links inline and improve
   controls without bloating compact rows.

### Ten improvements and recovery paths

| # | Screen and purpose | Primary action | Secondary action, decisions and recovery |
| --- | --- | --- | --- |
| 1 | Open any public route | Read the correct themed content at first paint | Share the shell, focus rings, responsive rules and verdict notice. Use normal stylesheet links, including when scripts or storage fail. Keep raw handouts printable. |
| 2 | Read news and blogs | Open a post or vote | Preserve the account panel, handle search, date and schedules. Give short tabs and standalone handles comfortable targets. Keep login and comment destinations reachable. |
| 3 | Discover and solve a problem | Apply filters, read, then open the editor | Separate problem discovery from the solution workspace. Preserve samples, form errors, fallback editor, narrow split view and draft recovery. |
| 4 | Review an attempt | Compare verdict and score or inspect source | Load history, attempt details and comparison styles only for screens that use them. Keep live rows, filters, score colours and signed review routes. Keep the last result on a failed refresh. |
| 5 | Join a contest or follow standings | Read one clock destination and choose participation | Preserve announcements and quick submit outside the contest page. Retain keyboard scrolling, freeze handling, local search and links back from standings. |
| 6 | Find a member or organization | Open a profile or filtered history | Share search and avatar primitives with the feed. Load activity, settings and organization controls where used. Keep empty and restricted states readable. |
| 7 | Sign in, check status or request support | Recover, retry or return to the originating screen | Keep authentication, ticket, status and advanced form styles off unrelated pages. Preserve native submit, visible validation, busy states and Select2 recovery. |
| 8 | Use navigation and ordinary forms | Switch mode, reveal a password or submit once | Avoid parser-blocking legacy dependencies on verified native paths. Keep CSRF, custom scripts, translations, editor events, offline handling and Back restoration. |
| 9 | Edit staff data | Load just the required form tools | Keep automatic slug generation and inline behavior where configured. Retain native validation, unsaved changes, popup and cancel paths. No change to permissions. |
| 10 | Move between screens | Reuse feature styles across palettes | Build and test all four modes. Compare DOM geometry, network, screenshots and keyboard behavior with the same fixture and blocked writes. Recover through normal navigation without a script-managed stylesheet loader. |

Use the existing spacing, typography, five colour inputs and surface
hierarchy. Keep the original logo files byte-for-byte. Target a reduction
of at least 40% in decoded public CSS on the common routes, including
mobile, without a new dependency or hidden content awaiting JavaScript.
Measure three fresh loads per route and width with browser cache disabled.
Count resource bytes separately from the HTML and report added requests
and layout shifts. Check state changes as well as the initial paint.

### Verification and trade-offs

In the local Chromium fixture, three uncached loads at each of 1440 and
390px gave 60 measurements before and 60 after. The shared public sheet
fell from 237,206 to 92,515 decoded bytes. Each page links its own feature
styles. The table counts same-origin resources separately from HTML.

| Screen | Total CSS before | Total CSS after | Change in requests |
| --- | ---: | ---: | ---: |
| Feed and article | 237,206 | 108,476 | +1 |
| Problem list and statement | 237,206 | 101,591 | +1 |
| Solution editor | 239,475 | 104,147 | +1 |
| Submission history | 237,206 | 112,724 | +1 |
| Contest | 237,206 | 106,104 | +1 |
| Standings | 237,206 | 123,343 | +2 |
| Ticket | 237,206 | 98,798 | +1 |
| Staff ticket | 140,522 | 140,522 | −3 |

Maximum observed layout shift stayed at 0.0283. Staff ticket resources
fell from 1,633,540 to 1,391,726 decoded bytes. Creating a blog post or
organisation still populated the slug in the browser. No form was saved.
The basic problem list went from five blocking JS resources to zero.
The libraries still load in order. Contest and custom scripts keep their
synchronous dependencies. A separate pass enabled Django compression
and exercised the login, reset, list, feed and history in Chromium and
Firefox with a local WebSocket stand-in.

The final fixture pass covered 189 public URL and viewer combinations
and 132 staff URLs across 35 models, each in two configurations and
three widths. Both public passes returned 176 successes, ten expected
permission denials, two deliberately missing resources and one unavailable
resolver. Staff pages all returned 200. The checks found no page overflow,
duplicate IDs or uncaught script errors. The selected axe WCAG A and AA
rules reported no violations at 1440 or 390px. Browser writes and external
avatars were blocked. The embedded magazine service remains outside this
verification.

Keyboard checks covered compact mode, theme, password visibility, offline
filter recovery, menu dismissal, editor exit, staff selection and switching
row colours without losing the WA verdict, 50/100 score or handle colour.
Across four themes the minimum observed ratios on canvas and surface were
5.44 for secondary text, 5.89 for focus and 3.71 for strong control borders.
Inline links keep their text dimensions. Small calendar cells have equivalent
previous, next and selected-day controls. The automated checks do not cover
arbitrary user-authored markup or replace a screen reader review.
