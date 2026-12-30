# Review 30 — fewer competing controls in administration

This pass replaces the horizontal workspace in [the first staff review](25-administration.md).
The scope is every staff route, including third-party model screens, not just
the index. The audit uses the populated staff fixture and guest pages at
1440 and 390px. Priorities reflect task cost and frequency estimates.

## Five findings before changes

1. The index shows 35 model names and almost as many plus signs at once.
   A staff member with no recent actions sees a directory rather than a
   place to resume work. The mobile index buries contests below community
   and content management.
2. List headings, search, filters and bulk actions all demand attention.
   The first mobile record starts below 400px. Apply is present for zero
   records. The selection count and horizontal arrows compete for space.
3. A contest row turns dates into paragraphs. A problem setter can scroll
   to memory and lose the language. A tag editor can lose the assigner.
   The cost of a mistaken unit or mistaken record is high.
4. A problem edit shows 15 links, a second set of global shortcuts and
   multiple tools. Some labels sit over 200px from their values. The
   first group has no heading. Errors and secondary save actions can
   disappear as the viewport changes.
5. Editing, publishing and operations on saved data have similar visual
   weight. Review, recovery, deletion and authentication need a distinct
   action, a clear target and a way back. A new staff member needs to
   distinguish staff credentials from the public login.

## Ten changes in journey order

| # | Screen and purpose | Primary action | Secondary path, decision and recovery |
| --- | --- | --- | --- |
| 1 | Staff login | Sign in and return to the requested record | Offer password recovery and a public exit. Keep staff destinations hidden until authorised. Preserve CSRF, errors and return path. |
| 2 | Global navigation | Go directly to a frequent list | Use one desktop rail and a single compact masthead on phones. Keep site, appearance and account tools in the same place. Keep popups independent. |
| 3 | Dashboard and app index | Open a category and choose a permitted model | Use native disclosures. Offer named creation links, recent edits and a clear empty state. Only superusers see other staff activity. A deleted object has no edit link. |
| 4 | Find a destination | Search all permitted sections with or without accents | Reveal matching groups only. Enter follows the first result, Down focuses it, Escape clears the query then closes a menu. Restore previously open categories when clearing. Keep links usable before scripts start. |
| 5 | All lists, including search popups | Search and refine the current records | Give Add the primary position and give filters a separate, quiet treatment. Keep clear, pagination, sort priority, recovery, dates and the current query. Show an empty result and a retry. |
| 6 | Selection, judging, moderation and scoring | Select a row to reveal bulk actions | Distinguish this page from all matches, undo selection, review the target and confirm. Keep native actions without JS. Preserve separate forms, locks, permissions, eligibility and draft warnings for operations on saved records. |
| 7 | Add, edit and view | Locate the field and enter a value | Use the rail for section navigation in long forms, local jump menu on narrow screens. Keep each label beside its value, pair related inputs and keep long editors wide. Link back to the filtered list. |
| 8 | Inline tables, editors, related objects | Edit one group at a time | Keep language, seconds and KiB together, likewise assigner and tag, including without script. Preserve initial keys, row errors, related tools, reorder and template forms. Recheck keyboard focus on insert, delete and resize. |
| 9 | History, restore, deletion and protected items | Review impact and submit deliberately | Make record, revision, timestamp and consequence identifiable. Show protected objects without a destructive action. Preserve popup cancellation and original filters. No mutation on opening or cancelling. |
| 10 | Save, exit or recover | Save once with the correct intent | Preserve secondary saves, inline errors, section highlights and a visible return path. Offline, keep edits and announce failure. Never replay writes. Keep password, logout, interrupted request and CSRF recovery pages within the same system. |

## Rules for the shared interface

Use five palette inputs (canvas, surface, ink, action, danger). Derive
dividers, muted labels, focus and active tints from them. Keep the original
multicolour mark. Use the local Font Awesome webfont for controls in both
template engines and the resolver. Keep the accessible name on the control,
reserve icon dimensions and preserve numeric rating progress. Data plots
are independent of the icon font.

Use the local Bricolage Grotesque face at 13/14px for metadata, 16px for
inputs and destinations, 18/22px for sections, 28/36px for page titles.
Use 4/8/12/16/24/32/48/64px spacing. One canvas and one navigation
surface, with a temporary menu above them. Avoid panels within panels.
Keep 44px targets, a 3px visible focus ring, pressed state, muted disabled
state, a text alternative to colour, and a readable hover state. Compact
reduces gaps without shrinking controls. Server-render useful content
immediately. Reserve real geometry for late controls and preserve native
fields while widget scripts load.

## Checks

Exercise all registered lists, add, edit, review, recovery, staff account
and special tools. Include denied and read-only states, script disabled,
late widgets, empty results, failed validation, offline and a mid-edit exit.
Use Chromium and Firefox, VI and EN, both palettes and modes, 1440, 390
and 320px, enlarged text and keyboard. Check Font Awesome is local and
loaded once. Extract all languages with `python manage.py makemessages -a`,
review fuzzy translations and validate compiled catalogs in isolated QA.
