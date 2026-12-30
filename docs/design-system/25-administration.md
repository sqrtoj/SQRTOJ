# 25 — Administration

This review covers the full staff area. It supersedes the earlier restriction
to theming WPAdmin. Keep SQRTOJ's original mark, language, theme, device
preferences and five colour inputs from [the shared system](23-practice-and-contests.md).
Keep Django as the source of permissions, links, forms, action selections and
revision history. The most frequent tasks are estimates, pending user data.

## Diagnosis before implementation

1. The first entries on the index are Flat pages and Impersonation logs. A
   problem setter has to scan framework names, repeated Change links and
   empty history panels to reach a problem or contest.
2. The 390px sidebar removes space from data and hides its own link names.
   On a phone an icon is the only way to distinguish save from save-and-edit.
3. The dashboard references an absent Django script. Eleven of fourteen
   surveyed routes show two selection boxes with the same ID and invoke a
   removed actions plugin. A bulk change can display inconsistent selection.
4. A long contest or problem form has 12 or 15 fieldsets in the QA sample.
   Descriptions, inline tables, optional sections and errors are hard to
   locate after a scroll or a validation failure.
5. The legacy action handler submits through JavaScript before the more
   specific confirmation handler has necessarily run. An editor can lose
   changes or accidentally repeat an action with an effect on standings.

## Journey and ten priorities

| # | Screen and purpose | Primary action | Alternate path, decision and recovery |
| --- | --- | --- | --- |
| 1 | Staff sign-in | Authenticate and return to the requested page | Preserve the server return field, credential errors, and a public way out. Omit the staff directory and tools before authentication. |
| 2 | Shared header | Open a frequent list or the directory | Show only available URLs. Keep the full menu reachable by keyboard, close on Escape, and leave popups free of site navigation. |
| 3 | Dashboard and app index | Find a permitted section by name, including Vietnamese without tone marks | Group by task. Link the name directly to its list, offer Add separately. Keep the full list without scripting, a reset for no matches and a useful message if no sections are available. |
| 4 | Activity | Reopen a recent edit | Preserve personal history and the all-staff log for superusers. Never link a deletion as an editable record. |
| 5 | Lists, filters and pagination | Search or refine within a model | Show active filters, scoped reset and count. Keep the current query on sort and page changes, native popups and admin formsets. Scroll wide data locally. |
| 6 | Selection and actions | Select a page or individual records and explicitly apply | One check-all and counter. Distinguish a page from all matches. Confirm sensitive operations before any POST. Preserve permissions and server validation. |
| 7 | Add, edit and read-only forms | Find a section, change a field and save | Keep Save, Save and continue, other allowed options and Delete separate. Keep inline errors, keyboard access and a path back to the filtered list. |
| 8 | Special tools | Use the editor, related object selector, inline row, dates and times | Retain Martor, Ace, Select2, Django widgets, MPTT and contest ordering. Provide local keyboard scrolling and names. Preserve server validation with scripting off. |
| 9 | Judging, scoring and announcements | Review the target and confirm the specific action | Use an independent CSRF-protected POST. Do not submit the edited form or trigger a write on page load. Leave locked, pending and unavailable sources ineligible. |
| 10 | History, restore, deletion and exit | Inspect impact before committing | Keep revision and recovery links. Show protected related objects, preserve cancellation, keep drafts after offline failure and never replay writes automatically. |

## Acceptance

Use a single horizontal header, an uninterrupted work surface and 44px
controls. Keep the system type and spacing scale. Separate rows with light
rules, mark current links visibly and expose focus by a 3px ring. Avoid
decorative statistics and extra libraries. Ship staff-only styles separately.
Check all registered list routes in the isolated QA site and exercise add,
change, popup, login, history, recovery and deletion paths. Include 320, 390
and 1440px, both languages, both palettes, keyboard, no script and failed
requests. Intercept browser writes. Use test database fixtures and mocks for
server actions. Record outcomes separately from this plan.
