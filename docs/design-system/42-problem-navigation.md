# Review 39 — returning to a problem list

## Diagnosis before editing

The baseline uses an isolated 55-problem catalogue and a separate preview
with eight problems. The priority is to resume a real search in one action.
No usage analytics were available.

1. **Orientation.** Opening the first result on page two and opening a saved
   problem both produce a plain statement URL. Neither statement identifies
   its source. A fresh tab has no Back history.
2. **Finding the row.** The list itself has no problem anchors. Even a solver
   who reconstructs the search has to scan up to 50 rows again. The next
   problem after row 50 requires going through pagination.
3. **Random selection.** Random respects the filters when drawing a problem
   but loses the search, page and order on arrival. There is no way to tell
   which other problems qualified.
4. **Trust.** Clear inside Saved exits to the full catalogue and erases
   remembered choices there, including Hide solved and Show types. An empty
   collection and a search with no matches require different exits.
5. **Changing data.** Removing a bookmark, completing an unsolved problem or
   losing access can invalidate a row or an entire page. An out-of-range
   catalogue page currently returns 404. Bookmark changes without scripts
   and leaving the editor both lead to a statement without the list.

The two reset controls in the empty-state HTML are mutually exclusive on
screen. Preserve a reachable reset whether the filters are open or closed.

## Journey and ten priorities

| # | Screen and purpose | Primary action | Secondary action, branches and recovery |
| --- | --- | --- | --- |
| 1 | Problem list · choose a set | Search or change progress. | Combine repeated types, exact point bounds, categories, editorials and sorting. Preserve effective settings from the session, including an explicit choice to show all. |
| 2 | Saved · revise the set | Clear only the filters within Saved. | Give an empty collection a link to all problems. When saved problems exist but none match, offer a single visible reset to show them again. Keep catalogue preferences separate. |
| 3 | Results · open a task | Follow a title in this tab or another. | Carry the position and active filters. Keep plain URLs from outside the list, including contest, suggestion and organization entry points. |
| 4 | Statement · orient the reader | Return to the source list. | Identify Saved, filtered results or the catalogue. Show the current position and total without displacing the title, statement or submit action. |
| 5 | Adjacent statements · compare tasks | Follow the previous or next problem in the same order. | Cross page boundaries. Omit unavailable actions at the ends. Preserve deterministic ties, translations and recent-attempt order. |
| 6 | Sharing · send only the task | Copy a clean statement link. | Exclude search and progress from the copied link. Reuse existing success, failure and keyboard feedback. Keep the canonical link and direct statement independent of scripts. |
| 7 | Random · explore the current set | Open a uniformly drawn result in its actual position. | Handle empty and invalid searches in the original list. Leave the contest draw independent. |
| 8 | Save or remove · stay oriented | Update a bookmark or undo removal. | Keep a usable path back with or without scripts. Never claim a removed item still has a position. Preserve focus, busy, offline, error and session-expiry feedback. |
| 9 | Editor · leave before submitting | Open a solution or resume an attempt, then return to the same statement. | Keep draft protection, login, judge availability and validation. Do not carry the search into a published submission or change judging. |
| 10 | Return · resume reading | Land at the original, highlighted, focusable title. | Recheck the current user's results. Recover a moved item or the nearest valid page with an explanation when it is gone. Keep unrelated invalid URLs and existing access checks intact. |

## Interaction and implementation constraints

Use one flat navigation line above the statement. Keep the five existing
palette inputs, local Bricolage Grotesque, local Font Awesome and the shared
4/8/12/16/24/32/48/64px spacing scale. Use the 13/14px utility scale, tabular
positions, the 16px reading size and existing 28/36px heading scale. Let
labels wrap at high zoom. Use the canvas for the line, muted text for totals
and the accent for interactive feedback. A visible marker and focus ring
identify the returned row. Keep 44px touch targets and the existing desktop
density settings. Print only the statement content.

Use native GET links that work without JavaScript. The browser keeps the
current document during loading. No polling, speculative reads or new loader
are needed. The existing network message, Back and retry remain available.
Only carry supported list filters and a numeric position. A contextual URL
can include the search text, so provide a direct share action. Never carry
account identifiers, result snapshots or an arbitrary return URL. Rebuild
membership with the existing catalogue permissions and order. A position is
a hint, never authority. Restrict extra reads to contextual requests and
avoid fetching statements or submissions for neighboring problems.

## Acceptance

Exercise a guest, two separate accounts, staff, a private task, a contest,
organization and official modes. Cover changed filter results and permissions,
first, middle and last rows, page boundaries, malformed data, empty sets,
invalid search syntax, repeated parameters and session changes in a second
tab. Compare query counts for small and large lists. Test Vietnamese and
English, Chromium and Firefox, both palettes and light/dark modes at 1440px
and 390px. Check both compact modes, narrow layouts, enlarged text, keyboard
return, denied clipboard, network failure and disabled scripting. Use only
isolated fixtures for writes.

## Re-audit

In a 55-task catalogue the keyboard path from result 51 to 50 and back
restored the correct page, row and visible focus. Removing a saved task
keeps the row in place for Undo. Its metadata slot still occupies space
to avoid moving the target at 200% text size. A malformed code originally
led to a second 404. Its recovery link now opens the first filtered page.

For 500 and 5,000 local tasks, code and date ordering used two additional
queries for a current position and five for a moved row. Recovery may scan
matching IDs. Opening a direct problem link adds no catalogue query.
Recent-attempt ordering still sorts IDs in memory.

Chromium and Firefox each exercised 64 combinations of palette, language,
viewport, appearance, density and script availability across 464 page visits.
The broader review covered 371 route and viewer combinations per palette
at 1440px and 390px. Follow-up checks on 25 Warm and 14 Summer pages found
the clipping warnings came from hidden table labels and collapsed menus.
Opening the menus exposed their full links with visible keyboard focus.
The 156 browser tests passed. Django ran 622 tests with three skips.

The next break in the solving journey is finding examples. Five public
statements with sample data had no shortcut to it, including a phone
layout where the first input started 2,421px below the top.
