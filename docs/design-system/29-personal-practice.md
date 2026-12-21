# Review 26 — a personal practice list

## Five findings before editing

Reviewed the signed-in and visitor home, problem index, problem statement,
submission detail, resubmission and account menu in both palettes. Checked
the corresponding query, permission and pagination paths. These priorities
come from the number of steps and the cost of losing context. There is no
production analytics sample.

1. **Planning.** The list has four progress choices. A solver can only
   get a task into In progress by sending a submission. There is no way
   to mark a problem to revisit from the index or a statement.
2. **Picking up work.** In progress orders by publication, so a problem
   tried five minutes ago can be on page eight. The same orange symbol
   represents a pending judgement, an old compile error and half credit.
3. **Finding a route back.** A problem links to a person's entire
   submission history twice. Continuing from a known attempt requires
   finding a row, opening the report and locating Resubmit. Starting a
   fresh solution is much easier than reopening one's work.
4. **Comparing.** Status, points and solved-by are far apart on a wide
   screen. At 390px, the title gets squeezed between the progress column,
   statistics and a column of dashes for solutions that do not exist.
   Adding another column of icons would make this worse.
5. **Recovering.** Changing a filter can leave an empty table with only
   a full reset. A mistyped search, an empty personal list and a private
   problem that ceased to be visible need different recovery paths.
   The navbar has no permanent route to a saved list.

## Journey and ten changes

| # | Screen and purpose | Primary action | Secondary action, branch or recovery |
| --- | --- | --- | --- |
| 1 | Practice index. Set a problem aside. | Toggle one bookmark beside its name. | Keep the row and focus stable. Distinguish saved state by shape and an accessible name. Keep status, statistics and editorial. |
| 2 | Statement. Save after reading. | Use the same control beside Print. | Keep the original submit action and sample jump. Do not show personal practice controls during a contest. |
| 3 | Saved problems. Review a shortlist. | Open it from the index or the personal menu. | Keep the list private to the account. Respect current visibility on every visit. No profile changes or public sharing. |
| 4 | Practice filters. Refine a shortlist. | Combine saved with progress, category, types, points and order. | Preserve choices through sort, paging and random selection. A filtered URL always uses the current viewer. |
| 5 | Search results. Recover one step at a time. | Clear a search alone or remove one filter. | Distinguish an empty saved list from zero matches. Keep a path to all problems and a full reset. |
| 6 | Active work. Resume in a useful order. | Show most recently attempted first in In progress. | Expose an explicit sort and keep other choices available. Use a stable tie break. Keep the general list in publication order. |
| 7 | Active work. Identify the last outcome. | Open the latest report from the row. | Keep a way to view all attempts. Use verdict plus points where available. Pending and compile failures must not look like a zero. |
| 8 | Statement. Review progress without leaving. | Read the latest outcome, best score and number of attempts. | Use only the signed-in solver's permitted work. Link exact attempts. No invented score, no hidden contest result. |
| 9 | Statement. Continue editing. | Reopen the most recent eligible source directly in the existing editor. | Keep an explicit fresh start. Never send code on a click. Do not offer a dead link for unavailable source, uploads or offline judges. |
| 10 | Mobile results. Compare more titles. | Read the name, code, points and status with a wide title column. | Move secondary metadata to a second line and retain accessible links for editorials. Preserve desktop columns and compact density. |

## Layout and state contract

Retain the existing five colour inputs, Bricolage Grotesque and local
monospace face. Use 4/8/12/16/24/32/48/64px spacing, 13/14px metadata,
16px controls and body, 18/22px section labels and 28/36px titles. Keep
one flat page and a ruled table. The statement uses its existing narrow
rail. No practice widget above the news feed, extra nav bar, new font or
decorative panel. Use tabular numerals and let long names wrap.

- Use native links and POST forms with CSRF. Saving and removing are
  explicit idempotent actions. Without script, return to the same
  statement or list and keep a usable anchor. With script, show local
  progress, disable duplicate writes, announce the confirmed state and
  offer undo on removal. Fail visibly on offline, permissions, expiry
  and a lost response. No background replay. Leave an existing row
  readable until a fresh query if removing from the saved filter.
- Keep every control reachable with Tab and a visible focus ring. Show
  hover and pressed feedback. Preserve a 44px target even in Compact.
  No skeleton over existing rows. While saving, keep the icon's footprint
  fixed. Load only the code required by these screens.
- Store membership once per account/problem in one additive table.
  Query only visible problems. Restrict the global practice feature to
  public problems outside contests. No bookmark data on public user
  pages, in cached summaries or in staff exports. Do not fetch source
  as part of the index, the history summary or a save. Reuse the existing
  source/ownership checks on opening a submission.
- Test as visitor, two solvers, a staff user and a contest participant.
  Exercise round trips with scripts disabled, failure and retries,
  sorting, large type, keyboard, 320/390/1440px, both languages, both
  palettes and densities. Compare rendered row height, available title
  width, page weight and query growth against the pre-change fixtures.

## Decisions and baseline

At 390px the existing table of eight public problems is 637px tall,
the first title link is 175px wide and the statement starts at y=351.
At 1440px these figures are 566px, 475px and y=182 respectively. The
current active tab takes 454px on mobile for five rows. Increase the
space for titles before adding controls. Keep common metadata on one
line when it fits and move rare actions out of empty columns.

Use a saved filter independent of progress. The four progress buttons
remain mutually exclusive. Do not remember a filter in the session that
would silently hide the catalogue. An explicit order beats the automatic
order, including when following a link or changing progress. Newest
attempt means submission date and then ID. Older scores from a rejudge
must not appear as final results. Use the same earned and available
case points as the reports. Compare fractions when totals differ.

Only summarize the current solver's attempts on globally public tasks.
Omit unreleased contest results and pretests, keep the full history link
and never treat a missing outcome as a zero. Recheck problem scope and
account on each save. Keep the bookmark write independent of filters.
Generate return links only to known site views. Make a removal on the
last page recoverable even when the last record disappears. Check the
migration on a disposable MySQL database and document the rollout step.

## Follow-up audit

- On the same eight problems at 390px, the table height fell from 637
  to 597px. The first title grew from 175 to 202px wide, with 246px
  available on a row without an editorial. In progress fell from 454
  to 414px. The first statement paragraph moved down 11px to make
  room for resuming a solution. At 1440px the paragraph still starts at
  y=182. The table grew 6px and the title gained 8px.
- Visual review found long decimal scores splitting mid-number even
  though the page fit. A wide fraction now uses the space under the
  title on phones and breaks at the slash on desktop. The two engines
  checked every numeric part, link geometry, contrast and keyboard order
  on saved, active and long-value fixtures, including 200% type. The
  active staff tab retains the current query. List returns to the same
  filtered catalogue.
- Verified owner and visibility checks, two accounts, invalid actions,
  CSRF, pending rejudgements, no-script removal on a shrinking last
  page, and submissions with no eligible source in the test database.
  The browser exercised four intercepted changes per engine, no-script
  navigation to native forms and a return to the editor. The dedicated
  browser tests cover duplicate clicks, offline use, expiry and retry.
- The initial implementation sorted a correlated subquery once per
  problem. A MySQL 8 plan showed repeated scans of the submission date
  index on a sparse history. A single partitioned query now yields the
  last report ID and solved state per problem. Only fetch report fields
  for the page, and use the same history for filtering and ordering.
  Sorting by attempt keeps the matching problem IDs in server memory.
  The usual date order only loads history for the displayed page.

| Local request | Initial median | Revised median |
| --- | ---: | ---: |
| Last attempt, 50 of 420 problems tried | 1,706ms | 73ms |
| Last attempt, all 420 tried | 410ms | 141ms |
| In progress, all 420 tried | 423.5ms | 147ms |

Each comparison uses four requests with test data. With 40,320 extra
submissions from other accounts the first two medians were 76 and
159.5ms. At 4,200 problems, the last-attempt sort took 177 and 171ms
across two runs. The catalogue used 12 queries and Saved used 11.
These timings describe a local Django test client. They do not predict
production latency.

- Django ran 525 tests with three skips. The three optional newsletter
  tests passed separately. The Node browser suite passed all 76 tests.
  The four theme builds, catalogs, Python lint, script syntax and three
  original logo comparisons passed.
- Before the final query and layout refinements, the broad sweep
  covered 371 cases and 43 supplemental cases per palette. After those
  changes, reran nine affected routes per palette at 1440, 390 and 320px.
  The 1440 and 390px accessibility scans on those routes had no flagged
  violations. Keyboard checks on the refreshed preview passed in both
  engines. Automated scans do not establish full screen reader support.
- In 90 cache-disabled Chromium navigations on 15 local routes, the
  median LCP was 158ms, compared with 162ms previously. Maximum CLS was
  below 0.029 and no page scrolled horizontally. The problem index and
  statement each added 6,921 decoded CSS bytes and 3,688 JS bytes.
  Other public routes added 200 CSS bytes and no script. All 15 tasks
  longer than 50ms were on the staff ticket change screen.

**Rollout.** Apply judge migration `0219_problem_bookmark` before
serving the new problem pages. It adds one table with a unique
profile/problem pair and cascading foreign keys. No score or submission
data is backfilled. The history query requires window functions, tested
with MySQL 8.0.46. Retain the table if reverting the application and
preserving bookmarks.
