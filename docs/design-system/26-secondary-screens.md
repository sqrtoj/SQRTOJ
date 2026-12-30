# Review 23 — secondary screens and daily editing

The reference is the approved feed, problem statement and two-colour-mode
submission history in 9ea4c67. Retain the multicolour logo, one site
navigation bar, account panel, compact setting, local typeface, voting,
time and memory units, rating colours and the independent verdict and score.
A secondary page should make its subject, current section and next action
just as easy to find.

## Diagnosis before changes

The local fixture exercised 220 public, account, author and auxiliary
cases and 132 staff routes in Chromium at 1440×900 and 390×844. The
704 first viewports had no document overflow. Inspecting the contents
revealed issues that a page-width or automated contrast check missed.

1. **Reading columns.** On Languages the ID column was 34px including
   padding at desktop. C++17 took five lines. At 390px the three-column
   table needed 378px inside 358px, and the Upload row was 143px tall.
   The versions matrix used a solid inverted corner unlike the other tables.
   The staff ticket title had 88px, a blog title 117px. Scrolling through
   1072px of profile fields on a phone made it easy to lose one's row.
2. **Context and hierarchy.** A member's empty blog showed only “Page 1”.
   The comment history made deleting every comment the first strong action.
   Staff links to impersonate, ban and edit looked like ordinary tabs. An
   editor's contest header took 230px at 390px, including three rows of
   tabs and a fourth for participation. The active section and the next
   safe action should be distinct.
3. **Broken paths.** Empty organization and suggested problem lists sent
   readers to all contests. An empty contest list displayed two messages.
   A private contest, access-code prompt and ban form lacked a local exit.
   Registration for a protected contest showed a Join button. An invalid
   code had no programmatic connection to the unlabelled input.
4. **Writing space.** The post, ticket, organization, comment and join
   request pages started the title at x=89 and the form at x=272 on
   desktop. A second surface around a bordered editor consumed another
   34px on a phone. Editing a problem took 3793px and a four-problem
   contest 5030px. The statement began 1797px down on mobile, with no
   way to jump from the title to it or the editorial.
5. **Confidence in changes.** Profile preferences, account security,
   contest settings, bulk moderation and staff confirmations mix languages,
   generic headings and ungrouped controls. Mobile staff forms use two
   fixed rows of save options even over an editor. Supporting pages need
   the same precision as the tables they link to, especially where
   cancellations, permission checks and destructive actions are involved.

## Ten improvements in journey order

| # | Screen and purpose | Primary action | Other action, decision and recovery |
| --- | --- | --- | --- |
| 1 | Status → Languages → Versions. Choose a compiler. | Read the complete ID, name and available versions on one line where possible. | Keep descriptions readable. Retain text for missing and older runtimes, and local keyboard scroll for many judges. |
| 2 | Problem, tag, organization and contest discovery. Find a relevant entry. | Submit a search or open a result. | Reset an active filter in the current scope. Offer one useful route out of each truly empty list. Avoid repeating a future and a past empty message. |
| 3 | Contest and organization sections. Move between information, problems, standings and submissions. | See the current tab and participation action immediately. | Keep privileged commands in an explicit disclosure. Escape, Tab, a pointer outside and navigation must all work. Respect hidden, frozen and read-only standings. |
| 4 | Member → blog or comments. Identify the author before acting. | Read the named member's posts and replies, or return to their profile. | Keep permissions and pagination. Group staff controls. Separate bulk moderation from reading and make the affected account clear. |
| 5 | Contest access and account moderation. Confirm the exact operation. | Register or join with a labelled code, or review the named member and reason. | Show an inline error on invalid input. Provide explicit cancel paths and a route back from private contests. No permission, participation or ban policy changes. |
| 6 | Post, organization, comment, ticket and membership editors. Write in a single column. | Align title, fields, editor and primary action. | Preserve contextual guidance, cancellation, draft guard, editor preview and the inline reply variant. Use a narrower measure for short requests. |
| 7 | Problem, suggestion and contest authoring. Reach a field in a long form. | Jump to a labelled group, statement, problem set or editorial. | Keep field order, hidden inputs, formset management, Select2, uploads, draft guard and validation. Avoid a sticky toolbar over the text. Preserve an ordinary document flow without scripts. |
| 8 | Profile, account setup and background tasks. Locate settings and understand their state. | Reach preferences, profile, security and save directly. | Preserve recovery, progress, reconnect, keyboard and no-script paths. Translate missing action, help and failure text in Vietnamese. Never submit credentials during visual QA. |
| 9 | Staff lists. Scan titles and select the intended object. | Read a usable title width and follow the correct row. | Retain native tables, sort, selection, filters, local horizontal scroll and submission colours. Make overflow discoverable without additional cards. |
| 10 | Staff forms, history, recovery and deletion. Check consequences before committing. | See the object, field groups and primary action. | Distinguish destructive actions and a safe exit. Keep all Django submit values, popup flow, inline records and preserved filters. Keep secondary saves reachable on phones and focused fields unobscured. |

### Follow-up inspection before release

The first complete pass exposed three interaction failures at 390px.

- The spoken names of member counts and security-key actions differed from
  their visible text. Use the text itself, with the organization or key
  as additional context. Check both languages, including zero members.
- A 550px organization list sat inside 358px on a staff phone. Its labels
  were 19px high, the search box was clipped and ordering required dragging.
  Use one lightweight, ordered picker for both profile forms. Allow keyboard
  and pointer ordering, accent-insensitive search and an empty result. Keep
  the native selection in submission order, including on error and without
  scripts. Leave membership rules, staff permissions and popup adds intact.
- A persistent save row covered part of the editor toolbar and a participation
  checkbox. Keep saves at the end while reading on small screens. After editing,
  keep actions close without covering the active control. Test focus in both
  directions and with the soft keyboard reducing the available height.

A second inspection at desktop width found the same overlap on the judge,
organization and problem editors. Apply the draft rule at all widths and
release the bar while using a toolbar, code editor or picker. The redirect
form's first site had both the question and the choice as labels. Use one
labelled native select, retaining related-object controls. Let staff find a
problem group or type by ID or name and distinguish identical display names.
For a profile without security keys, replace the header-only table with an
explicit empty state. Keep formset management fields and existing key controls.

The large-list probe (2,013 organizations) created 14,098 elements and
took 174ms to clear a search in the local phone viewport. Keep all native
options for submission. Render the enhanced choices in batches of 40,
search the full list, bring selected memberships together and support
Escape from both the search and a result. Announce reordering, retain
focus on the moved row and expose an explicit way to load more results.

Opening the publishing calendar on a 390px phone added 163px of document
overflow in Chromium and 159px in Firefox. Tab skipped the entire picker.
Month controls were 15px square and time choices only 25px tall. Keep the
picker inside the visible viewport while it is open, including on resize.
Use 44px controls with a seven-column grid that can shrink horizontally on
the smallest phones. Focus the selected date or today. Support arrows,
month navigation, Tab to leave, Escape to return and an outside click to
dismiss. Keep Django's field format, server time, shortcuts and manual
entry. Choosing a different value must reveal the draft actions. Returning
to the original value must clear them when no other field has changed.

The account pass exposed a first-visit problem that the width checks
missed. At 390px Firefox opened the authenticator setup with the title
543px above the viewport. The QR image and manual key had already scrolled
away. Start setup at the instructions. Reserve a square for the QR image,
keep the manual key selectable, and offer a numeric keyboard for the
six-digit setup code. On validation failure focus the code and connect it
to the error. Leave the login keyboard able to enter letters for a scratch
code. Offer that option only while codes remain. A failed security key
attempt should identify the key action and leave the code field usable.
Protect the sign-in, password and two-factor forms against duplicate and
offline submissions. Never persist the input or submit it on reconnect.

Two further cases affect recovery and confidence in edits.

- At the organization limit, both the ordinary and zero-limit responses
  lost their page heading. The text reported that the user had exceeded
  the limit even at equality. The empty case had no local exit. Keep the
  403 status, name the limit accurately, link to each managed organization
  when present and always offer the organization directory. Do not direct
  someone with a zero limit to an empty list of their own organizations.
- In the staff problem editor, the 59-language fixture opened with three
  choices selected. Selecting all then clearing one still reported all
  selected. Every checkbox was marked required. The toggle submitted an
  unrelated value and was inert without scripts. Put a group-local native
  checkbox and selected count before the choices. Show none, mixed and all,
  exclude disabled choices and preserve the server's group validation.
  Keep 44px labels and use the available width to shorten the list. With
  scripts off, show only working native controls. Check keyboard selection,
  undo, returning to the page and Django's add-related popup without
  writing to the judge. A new choice must preserve the rest of the draft.
  A first 320px rendering still took 2,640px because the related-object
  link occupied a column beside all 59 options. Put Add on the selection
  line so it comes before the options in keyboard order. Use both columns
  on a narrow phone. Load the enhancement only with this widget.

A reset after reordering a profile's organizations cleared the visible
checkboxes in both browsers while the native form still contained the
original membership. Keep the visible list and submitted order identical
after reset or history restoration. Preserve a cancelled reset. A new
organization added through a popup should remain available, with its
membership cleared on reset. Verify that adding the first language to an
empty checklist also reveals the group controls and moves focus to it.

### Discovery at narrow widths

Five gaps remained after the first full width check. At 390px the contest
search left only 118px for a 142px Vietnamese hint. At 320px the English
problem and tag hints lost the word “code”. An organization's tag menu
included contests outside that organization. The calendar's “Prev | Export”
offered little context. The optional edit reason needed 374px for its hint
in a 332px field.

1. Keep the full contest query above the privacy checkbox on phones.
2. Keep Search and Reset together, with the same visual and keyboard order.
3. Fit a tag selector without compressing the input or widening the page.
4. Offer tags from contests in the current scope, before search and tag filters.
5. Show a stale filter and allow recovery even when it has no matches.
6. Use “Name or code” where a page heading already identifies the subject.
   Keep the specific accessible name and the full homepage hint.
7. Navigate to the previous or next month by named links. Keep Today for
   other months, and omit links outside the available date range.
8. Label the calendar download consistently with the homepage. Keep the
   calendar tabs and links usable in a month without events.
9. Keep the edit reason label and a short optional hint.
10. Recheck the staff submission list when resizing as well as on initial
    load. Investigate any horizontal overflow before changing the layout.

Verify guest, signed-in and staff paths, in both languages at 320, 390
and 1440px and at the layout transitions. Check reset with privacy,
organization scope, tag and sort settings, and native form submission.

On both browsers a 1440 → 320px resize with reduced motion produced a
352px document in the first frame. The rule setting a tiny nonzero
transition duration on every element made the 320px desktop search
minimum and 32px gutters persist after the breakpoint. Disable transitions
with reduced motion and verify the first frame, including with a focused
staff action. Keep tab placement stable between contests and calendar.
Use the available space for named month links and a single row of sort
options. Express durations in local units, omitting zero hours or minutes
and distinguishing a personal window from the event's duration.

### Following a contest across views

The privacy checkbox excluded organization events but left invitation-only
events in the results. The calendar inherited the preference silently.
The arrow beside a sorted field had no spoken direction. Returning to the
first results page lost the past-contests anchor. A bookmarked numbered
path could override every page link on it.

1. **Filter.** Apply the explicit privacy preference to both kinds of
   private event, including their tags, calendar entries and download.
   Preserve the underlying visibility rules and organization scope.
2. **Recover.** Indicate an active privacy filter on the calendar with a
   link to include private events in the same month. Clearing the filter
   should restore only events the viewer could already see.
3. **Sort.** Keep Date, Contest and Users in one row at 320px. Name the
   current field and direction for assistive technology. Keep search,
   tags, privacy and the anchor when changing order.
4. **Page.** Use one page number in generated links, including visits
   from an old numbered path. Return to the past-contests heading from
   both the first-page and previous-page links.
5. **Navigate.** Exercise the month boundary, Today, an empty result,
   scoped reset and all organization tabs with Tab and Shift+Tab. The
   focused item must be entirely visible even when the strip scrolls.
   Verify both native and enhanced forms in both languages.

At 320px the English calendar put the month, reset and download on
three separate lines. Keep reset and download together. Drop only the
redundant icon where necessary. At 390px avoid leaving the year on a
line by itself. Keep the Vietnamese month and year together.

### Keyboard and draft audit before the next edit

Five observations came from the rendered forms on both engines.

1. In the staff script and submission editors, Escape focused the
   fullscreen button. Tab immediately entered the same editor again.
2. On submit and resubmit, both Escape and Shift+Escape went to the
   submit bar. Shift+Tab from there returned to the code. A solver had
   no obvious keyboard route back to language or file selection.
3. In four staff editors the label still targeted a hidden textarea.
   The active input had a name but no instructions or field help. Its
   container had neither a focus outline nor a shadow.
4. The staff submission form repeated “Source code” in the section,
   inline title, object description and field label above one editor.
5. With the logo request held open, changing the title of a staff post
   before the load event left it unguarded. After load, the changed
   title became the baseline. Undoing the change then looked like a draft.

| # | Screen and purpose | Primary action | Other action or recovery |
| --- | --- | --- | --- |
| 1 | Edit a staff script or source | Escape, then Tab to the next field | Shift+Tab returns to the editor. Preserve indentation and the caret. |
| 2 | Return to a previous field | Escape, then Shift+Tab | Keep the toolbar in the ordinary tab order on re-entry. |
| 3 | Submit or revise code | Escape to the submit bar | Shift+Escape returns to the toolbar. Never submit on Escape. |
| 4 | Work in fullscreen | Restore the editor with Escape | Return focus to the fullscreen control. Leave composition and popups alone. |
| 5 | Identify the editor | Focus it from the visible label | Keep the labelled native textarea usable without Ace. |
| 6 | Understand field constraints | Read the exit instruction and field help from the input | Carry validation and error references across enhancement. |
| 7 | Follow keyboard focus | Show a visible three-pixel focus ring on staff editors | Keep the toolbar focus visible inside the clipped edge. |
| 8 | Review a submission | Show the source once under the correct submission | Preserve the field name, error messages, formset fields and permissions. |
| 9 | Edit before all assets load | Track changes from the first edit | Leaving with unsaved changes must warn even if an image is slow. |
| 10 | Revert a draft | Undo back to the original value | Clear the warning and pinned actions. Recheck untouched forms after widget setup. |

Check the ordinary and fullscreen keyboard paths, translated hints,
delayed load and undo with real controls. Keep all edits local to the
browser. Assert that the original field and form data agree.

### Inline tables on staff forms

The 390px keyboard pass found five issues even though the document fit.
An empty submission showed a four-line column heading and no results.
On a new contest the Add link came after an empty scrolling table. Blank
language and tag rows lost the first part of the line to an empty object
column. Moving right took the section title off screen. Every section
added a keyboard stop even if all columns fit. The inset focus outline
also ran through the first letter of the heading.

| # | Step and purpose | Primary action | Alternative or recovery |
| --- | --- | --- | --- |
| 1 | Submission without test results | Read an explicit empty state | Keep the next section and native management inputs. |
| 2 | Submission with results | Inspect and edit existing rows | Keep status, points, fields, order and permissions. |
| 3 | New contest | Add the first problem under the heading | Keep column labels for the first real row. |
| 4 | Reconsider adding a problem | Remove the draft row | Restore the Add focus, compact layout and original draft state. |
| 5 | Language limits and tags | Reach the first input at the start of the row | Keep real object labels and hidden identifiers. |
| 6 | Inspect a wide table | Use named column controls beside its title | Retain touch scrolling and keyboard arrows. |
| 7 | Move through the row | Tab in either direction | Keep focused controls and their outlines in view. |
| 8 | Switch width | Drop unneeded scroll buttons and keyboard stops | Preserve focus if the active button disappears. |
| 9 | Follow a section link | Keep its title visible at either scroll limit | Avoid including button names in the navigation label. |
| 10 | Use the form without scripts | Read existing records and edit native fields | Keep formset names, totals and validation. Never offer inert controls. |

Exercise both directions with a filled contest and an empty one, a submission
with and without cases, language limits and tags. Test adding and removing
a draft before leaving the form. Check the original list controls as well.

At the right edge of a populated table, four pairs of Rejudge and Rescore
buttons appeared without a visible problem identifier. Keep the saved
problem code with those actions, including in a draft where the selection
has changed. Keep the original permissions and confirmation. A test result
used 150px on Django's object description before repeating its case ID.
Use the case number as the row identifier, keep it visible when moving
through the scores, and name the native seconds and KiB units on edits.
Use a visible Remove label for an unsaved row. Verify the focused control
after moving a row, removing the last one and resizing with a column
button focused.

The second phone pass found five remaining problems in the test results.
The first row's Result control lost 33px behind the case number at 320px.
At the other end, a cut-off memory value could read as 4.0 instead of
1024.0. The column buttons could stop between two fields, an unbatched
submission repeated a dash in every row and a field's accessible name
used its position even when the test ID differed.

Keep the case number and, when present, the batch together in a pinned
column. Let staff read the result first, then compare seconds and KiB,
then compare points with the maximum. Each press of a column button
should show a complete group. Use one native table and the original
editable values. Preserve free touch scrolling, keyboard focus in both
directions, and a single view at desktop width. Check the longest
translated results, nonconsecutive case IDs, batch zero and empty forms.
For new inline records, cover the complete Add → edit → resize → Remove
cycle using Django's real formset script. Check the management fields,
focus, draft state and column controls at each transition.

The numeric fields also need a content check. At 544px Chromium showed
only part of 1048576.0 KiB and cut 0.000001 seconds down to 0.00000.
At 1440px the same controls stayed 96px wide despite unused space beside
them. At 320px Firefox reserved space for the number stepper and obscured
the last digit. Preserve the native inputs, exact submitted values and
units. Fit nine-character measurements at the narrowest widths. On a
tablet, show time and memory alongside the result and keep them visible
when revealing the points. Test the values inside each input, the fields
at each column stop, both arrow keys and resizing with a focused field.

During a second pass Firefox kept the correct column but lost the active
row when the sections above it grew. A 1000 → 360px change left the
focused Result 1098px down in an 844px viewport. Keep a previously
visible field in view across the change, including with reduced height.
Leave a deliberate scroll to another section alone. Do not move focus,
select text, change values or mark the form as edited.
After a partial swipe in either direction, the column buttons must reach
the next complete group without skipping time and memory. When the
section index opens at 1000px the table narrows. Bring the focused group
back into view even if the browser has snapped to an earlier column.

Six of the 31 local case times use 19 characters. When a number exceeds
its field, show the exact value on focus and keep it in sync during
editing. Do not round it or include a second value in the form. In the
contest section a long problem title can hide which contest is selected.
Use the problem code and contest key. Show the attempt type next to the
key before the contest title. Preserve the eligible choices, including
virtual and spectator entries, without fetching related rows per option.

The first precision preview shifted the next test by 43px on a phone.
Pressing a field and releasing the pointer could hit different rows.
Keep row positions fixed and use a single line below the active input
for the full value. Moving focus or changing the measured value must
not move another target. Restoring a field to its original value must
release the pinned save controls immediately if the whole form is clean.
Verify this before blur and again with a second, unsaved field.

### Reading code and moving between contest sections

The next phone check used the first Python example on Custom checkers
and the visitor, participant and editor views of a contest.

1. At 390px the example had 264px of the 356px available inside its border.
2. Successful copying reduced this to 240px, hiding the end of a line
   even after the reader had scrolled all the way to the right.
3. A refused copy left 186px at 390px and only 116px at 320px. Retrying
   and restoring the original label moved the target again.
4. Arrow keys could reveal the remaining text, but comparing the start
   and end of a long signature required repeated scrolling.
5. The contest links needed 499px in a 358px strip. Keyboard focus
   worked. A first visit showed part of the official standings label
   and no indication of the statistics link beyond it.

| # | Screen and purpose | Primary action | Alternative or recovery |
| --- | --- | --- | --- |
| 1 | Read a short sample | Copy beside the sample | Keep one compact row when there is room. |
| 2 | Read a long sample | Use the full line width | Place the actions above the example when they cannot fit beside it. |
| 3 | Inspect exact whitespace | Scroll locally with touch or arrows | Use a keyboard stop only for real overflow. |
| 4 | Compare both ends of a line | Toggle wrapping for that example | Preserve whitespace, original newlines and the other examples. |
| 5 | Copy formatted code | Copy plain source and announce success | Preserve focus and the visible part of the line. |
| 6 | Clipboard unavailable | Announce the failure and allow retry | Keep manual selection, text width and following content stable. |
| 7 | Open another section, resize or load a comment | Show controls for its actual width | Avoid duplicate controls and keep the plain code readable without scripts. |
| 8 | Find contest statistics | Read complete local links, including the current view | Use another line only where required. Preserve visibility and permission checks. |
| 9 | Change organization or member section | Navigate in reading order in both directions | Keep Manage reachable and keyboard focus fully visible. |
| 10 | Return to a contest | Keep participation distinct from the links | Check the signed-out action, staff menu and native navigation at phone and desktop widths. |

The first wrapping pass left Statistics alone on a third line at 320px.
At 390px one English row held four links and the next held one. Keep the
original order, balance whole links and use “Xếp hạng” and “Xếp hạng chính
thức” in Vietnamese. On the narrowest profile, leave room for Manage beside
the three public links. Allow additional lines when text is enlarged. Keep
the existing two-link news feed and the 44px minimum height.

In Vietnamese the Copy error is wider than the ordinary label. With both
actions visible, put the wrapping toggle at the start and Copy at the end
of the row. A temporary fallback textarea increased page height by 43px.
Keep it out of the scrollable content. Check permission denial, fallback,
retry, a delayed copy and a newly loaded revision independently. Measure
the viewport and document position after any nearby maths has typeset.

### Setting up a contest in the staff editor

The next audit followed a keyboard user from creating a contest through
adding, scoring and reordering its problems. Five issues survived the
static screenshots and the previous formset tests.

1. The first problem on a new or empty contest put Points under Problem.
   Later cells were 72–96px left of their headings. The first heading
   spans two cells even when there is no object description.
2. The existing drag texture showed through both move buttons on a phone.
3. Without scripts the empty Sort column used 72–74px of the 358px table.
4. Moving a problem down and back converted 0, 10, 20, 30 to 1, 2, 3, 4.
   The unsaved warning stayed on and a save could trigger rescoring.
5. At the bottom of the editor, choosing Problems or Announcements kept
   Standings or Blocked users highlighted. Back restored the URL but
   Firefox left focus outside the requested section.

| # | Step and purpose | Primary action | Other action or recovery |
| --- | --- | --- | --- |
| 1 | Start with an empty problem set | Add the first problem | Align every field with its header, including grouped headers. |
| 2 | Set points and flags | Tab along the row | Keep the problem, field name and row identity available. |
| 3 | Remove the only draft | Return to Add | Restore the empty state and totals. |
| 4 | Inspect saved problems | Use one drag handle and two named buttons | Keep 44px controls, disabled boundaries and the position announcement. |
| 5 | Rearrange with keyboard or pointer | Submit the new order | Leave unsaved additions for the server to append. |
| 6 | Undo a move | Restore the original order values exactly | Keep any unrelated edit and its warning. |
| 7 | Read with scripts off | Use the available width for native fields | Omit the inactive sort column and retain the hidden form fields. |
| 8 | Jump to a section near the end | Mark the chosen destination | Follow focus while adding, removing or editing rows. |
| 9 | Revisit via Back and Forward | Restore the matching section and focus | Avoid new history entries or extra scrolling on ordinary focus changes. |
| 10 | Scroll away | Follow the visible section | Preserve the current section through viewport changes and compact navigation. |

Compare a new, empty and populated contest with tag, language and test
inlines on both engines. Check each cell edge at 320, 390 and 1440px,
and navigation with a 550px-high viewport. Test real drag as well as the
buttons, including nonconsecutive orders and an unrelated draft. Do not
submit the edit or trigger a grading action.

### Recovering from an edit or a slow clipboard

The source reader has two actions sharing one status. With clipboard
responses delivered out of order, a late fallback for a line link
overwrote a newer copy of the code. Changing lines while waiting also
copied the old link. A previous success timer erased a new failure
message in under two seconds. In the public editors, adding a language
limit or contest problem and ticking Delete left a full row in place,
increased the submitted row count and still warned on exit. At 390px
the blank problem and its Delete control occupied over half a screen.

| # | Step and purpose | Primary action | Other action or recovery |
| --- | --- | --- | --- |
| 1 | Read a file | Copy the exact source | Keep indentation, line endings and the current line. |
| 2 | Share a line | Copy its URL | Ignore a late rejection after changing lines. |
| 3 | Change the intended copy | Prefer the latest request | Never start a stale fallback, even across buttons or a replaced revision. |
| 4 | Retry or switch buttons | Report the new outcome for the full interval | Cancel the previous timer and clear the old error state. |
| 5 | Work without clipboard permission | Try the selection fallback for the current request | Report a denial, keep keyboard focus and reading position. |
| 6 | Edit a contest or language limit | Keep native fields and saved-row deletion | An existing record remains reversible before Save. |
| 7 | Add a draft row | Focus its language or problem choice | Keep the initial blank row and the no-script form. |
| 8 | Cancel an addition | Remove the draft row immediately | Restore the original row count and leave warning when other edits remain. |
| 9 | Remove a middle row | Preserve later entries | Keep submitted indices continuous, labels unique and Select2 usable. |
| 10 | Recover a removed row | Undo the last removal in that group | Keep the original position and input, respect the row limit and return focus. |

Test the two editors with both select types, new and existing records,
validation, keyboard, tablet and phone layouts. Use simulated clipboard
permissions and local fixtures. Do not write actual code to the clipboard.

### Density and location in a public editor

Adding and cancelling a row exposed five problems outside the static view.
The language section still highlighted Access, a draft shifted the columns
of all its fields, Remove sat 29px above the inputs, the new action was
only 38px high and the repeated hint left each contest problem 461px tall
at 390px. The same limit description appeared six times in a small contest.

1. Keep a stable width for the last action in both kinds of row.
2. Align the inputs along one line, including when a label wraps.
3. Name each group by its current position. Keep the labels and hints
   attached through insert, remove and undo.
4. Explain an empty submission limit once and reference it in every row.
5. On a phone, keep the problem or language picker on a full line.
6. Group short numeric fields under it. Allow more lines at enlarged text
   sizes. Retain the native input types, units and browser validation.
7. Keep Remove, Undo and Add at least 44px high. Keep Undo in the removed
   position and leave the next record in the natural tab order.
8. Follow the selected field in the index, including when the heading is
   below the top edge and the document cannot scroll any farther.
9. After scrolling the focused field away, follow the reading position.
   Preserve deep links and Back without adding new history entries.
10. Verify long lists, the initial server row, errors and the native
    version at 320, 390, 820, 1000 and 1440px on both browser engines.

### Returning from a rejected edit

The local authoring probe changed a saved code and a title, then
rendered invalid dates, duplicate positions, language limits and unknown
users. Five problems affect the next action.

1. Both the heading and Cancel linked to the draft code. The statement
   and contest still lived at their saved addresses.
2. A Vietnamese contest with equal start and end times showed an English
   rhetorical question above the form. Neither field indicated an error.
3. Duplicate positions produced one message above the problem set. It
   named neither of the conflicting rows.
4. Focusing the message after the input makes Tab skip the invalid field.
   A rejected draft is also indistinguishable from an untouched form
   when the browser takes its initial snapshot.
5. Seven contest settings repeated their labels or implementation details.
   The visible setting sounded as if it opened a restricted contest to
   everyone. The real access rules still apply.

| # | Screen and purpose | Primary action | Alternative or recovery |
| --- | --- | --- | --- |
| 1 | Rename a problem | Correct and resubmit the draft | Keep statement, translation, import and Cancel linked to the saved problem. |
| 2 | Rename a contest | Continue with the typed key and name | Return to the saved contest from the heading or Cancel. |
| 3 | Set the schedule | Correct the end time at the field | Keep the timezone, the duration policy and both typed values. |
| 4 | Set registration dates in the staff form | Read a localized explanation | Avoid referencing a registration field missing from a public form. |
| 5 | Reorder contest tasks | Find the repeated position and the first row using it | Ignore blank or deleted rows. A zero position counts. |
| 6 | Recover from validation | Start on the invalid control with the error as its description | Keep a focusable message for an error affecting the entire form. |
| 7 | Repair an enhanced choice | Focus the visible search or selected value | Keep the original select usable without scripts. |
| 8 | Leave after an unsuccessful save | Warn while the draft is unsaved | Permit deliberate resubmission. Never store or replay the form. |
| 9 | Publish a restricted contest | Explain who can see it | Preserve private and organization rules and the permission to change visibility. |
| 10 | Configure the contest | Scan one clear label per option | Keep the effects of clarification, standings and problem visibility explicit. |

Compare the saved and typed values, link destinations, accessible names,
focus, leave warning and next keyboard step with both languages. Use
bound fixtures in the browser and the isolated Django test database for
the invalid and successful request paths.

### Retrying across editors

Five issues surfaced during the next pass. A two-digit conflicting row
number can wrap onto a third line in the 390px layout. The Vietnamese
integer error asks for a “số tổng thể”. The organization form also derives
Cancel from a mutable slug. A rejected short form becomes the new baseline
for the leave warning. Finally the page and the long editor each decide
when to focus a validation message, leaving a gap when a widget fails to
start. Check the same failure in staff forms and the Markdown editor.

| # | Screen and purpose | Primary action | Other action or recovery |
| --- | --- | --- | --- |
| 1 | Change an organization address | Correct the draft slug and name | Return to the saved organization without following a broken URL. |
| 2 | Change a problem code | Save with its categories, testers and limits | Redirect to the new statement only on success. Retry any rejected file selection explicitly. |
| 3 | Change a contest key | Save the intended problem set and members | Confirm the rescore callback uses the saved key. A failed row must leave the contest untouched. |
| 4 | Diagnose a conflicting order | Read the first conflicting row in the field error | Keep the number with its label on phones and ignore deleted rows. |
| 5 | Correct a resource limit | Use a short, accurate number prompt | Keep the constraint, field name and units. |
| 6 | Correct an ordinary field | Place focus on the field associated with the first visible error | Keep a form-wide error reachable when there is no corresponding field. |
| 7 | Correct an enhanced field | Use the active editor or picker | Fall back to the native control if enhancement is missing. Do not take focus from a user already typing. |
| 8 | Retry a rejected post, comment, membership request or profile | Keep the entered values and warn on exit | Do not flag untouched forms, new replies or an access-code prompt as drafts. |
| 9 | Retry a staff edit | Protect the rejected values and keep the correction reachable | Retain ordinary save options, confirmation and popup behavior. |
| 10 | Leave, go offline or retry | Preserve the warning on a cancelled or offline submit | Allow one intentional submission. Never persist or replay the contents. |

Use GET-only browser fixtures and local database tests with mocked file
renames and queues. Verify the corrected document and the submitted
values separately, in both languages and with and without enhancement.

### Correcting a long staff form

At 390px, eleven rejected contest forms failed to reach the correction.
On Add, Django's asynchronous initial focus returned to the contest key.
On Change, the generic notice took focus even for a date error 2,939px
below the top. An inline points error was 8,806px down and outside the
first table columns. The enhanced editor and the original input can
share one description, yet only one is usable. A late cancellation can
also suppress the leave warning while a save appears to be in progress.

| # | Where | Action and observable result | Recovery |
| --- | --- | --- | --- |
| 1 | Add | Correct the first reported field | Retain ordinary initial focus on a fresh add. |
| 2 | Change | Read the field error beside the control | Skip empty messages, hidden templates and the generic notice. |
| 3 | Whole form | Read a specific non-field error | Fall back to the notice if no detail is available. |
| 4 | Scheduling | Focus the first part of a split date | Keep both the date and time connected to the message. |
| 5 | Pickers | Reach the active selection or search | Keep the native select when enhancement is unavailable. |
| 6 | Description and script | Reach the editor with the error in view | Preserve text and Escape navigation. |
| 7 | Inline problems | Reveal the affected cell horizontally and vertically | Keep its heading and the correct row number. |
| 8 | Section links | Prefer the error to a stale section fragment | Keep an intentional link or a field already being edited. |
| 9 | Save | Show save actions for rejected values and guard leaving | Keep the guard after offline or cancelled attempts. |
| 10 | Retry | Allow an intentional save once | Keep original submitter names, popup handling and the no-script form. |

### Scheduling with a different server clock

The split date widget looked correct with short English text. In Vietnamese
at 390px a timezone warning widened the page to 512px. The value had 26px
left, the Today shortcut covered it and the clock and calendar did not
align. Enlarging the text also squeezed the date when a desktop form shared
space with the section index. A keyboard user could land behind a shortcut
even after the correct field had received focus.

1. Keep the saved date and time readable while correcting a rejected form.
2. Preserve the field name and distinguish its date and time parts.
3. Align both values and the two picker triggers.
4. Wrap the timezone explanation across the available field width.
5. Stack the main label when the field shares a narrow column with the index.
6. Move the part labels above each value before squeezing it.
7. Let shortcuts move to their own line when text is enlarged.
8. Keep the warning and correction readable together in the natural flow.
9. Follow focus through manual entry, shortcuts, selection, Escape and Tab.
10. Check with and without a timezone warning, with scripts off and with
    text up to 200% at phone, tablet and desktop widths. Verify the popup
    independently from the form, including the longest translated labels.

### Membership and file corrections

At 390×530 the first choice or search received focus while four of eight
organization errors were outside the viewport. A removed option surfaced
a numeric ID, a membership limit was reported above the entire form and
a rejected file lost its size and retry guidance in its accessible
description. The last case matters even if another field caused the
failure, since a browser cannot restore a file selection.

1. Show unavailable organization errors in plain language.
2. Attach the public membership limit to the choice group.
3. Keep the rule for organizations the member manages and name each one.
4. Put group errors directly under the legend, ahead of long lists.
5. Focus the first usable choice or search, with its group still visible.
6. If the list is empty, focus the explanation and keep saving reachable.
7. Retain the order of valid selections after an error.
8. Keep validation separate from help while associating both with the field.
9. Show the file limit and the need to select a file again on a retry.
10. Check creation and editing with short, long and empty lists, and
    confirm that invalid submissions leave saved data unchanged.

### Correcting long groups on short screens

On a 390×530 contest edit the available users occupied y=161–305 but
the validation message started at y=728, below both lists. The search
and selected lists had no link to the message after Django replaced
the widget. The same placement risks burying a correction under a long
checklist or code editor. At 200% text size the date error was also
covered by the second row of save actions. Keep the date and time
correction with their common label. Return the actions to normal flow
if wrapping would cover focused fields.

1. Keep the field name above grouped choices on phones.
2. Place the message between the name and the first control for tall groups.
3. Keep single-input errors under the input and before its help.
4. Associate the filter and both lists with the same explanation.
5. Link the label to a live control after the native select changes ID.
6. Keep the correction in view when focus enters the group.
7. Skip hidden or disabled choices and preserve a user's existing focus.
8. Give each new inline its own help reference, including after removal.
9. Leave a visible gap between a multi-line error and the focus outline.
10. Check Tab in both directions, short and enlarged screens, native
    fallback, both languages and the leave warning without writing data.

### Tags, guidelines and staff destinations

The extra fixtures covered pages absent from the first inventory. Five
decisions were misleading even with no document overflow or axe violation.

1. A bookmark for a removed tag said “All tags” and showed no results.
   On phones the external judge name could leave an arrow on its own line.
2. An assignment page with every choice disabled was 1,554px tall at 390px.
   The first explanation and the way out followed all 19 choices.
3. An invalid assignment exposed a deleted tag ID. Adding a problem suggested
   an unsupported URL in Vietnamese and pointed at a missing warning icon.
4. A contest tag without a description led only to the entire contest list.
   Three links to writing guidelines returned 404 on a site without those
   optional pages.
5. A user with a content permission could see staff links without access
   to the staff site. A staff member could see a link for a club outside
   their editable set. The comment visibility actions also tried to update
   the author of a queryset after changing the selected comments.

| # | Screen and purpose | Primary action | Alternative or recovery |
| --- | --- | --- | --- |
| 1 | Search tagged problems | Keep the actual filters visible, including a stale tag | Change one criterion or clear the search. Keep other filters on tag links. |
| 2 | Read a result | Open the problem or its original judge | Keep long codes, links and the external indicator readable at 320px. |
| 3 | Review assigned tags | Read the problem title, tags and assigners | Return to the list, reach discussion or open the original. Separate staff tools. |
| 4 | Assign tags | Choose new entries from labelled groups | Keep existing assignments disabled. Show an immediate way back if none remain. |
| 5 | Correct a rejected selection | Focus an available choice and explain the error | Keep valid choices. Avoid raw IDs and avoid a leave warning when no selection can be made. |
| 6 | Add an external problem | Paste a supported link or open an existing problem | Keep the typed URL and explain unsupported links, missing problems and connection errors inline. |
| 7 | Follow a contest tag | Open the filtered contests for that tag | Preserve organization scope and offer a reset, including with no description. |
| 8 | Write a post, comment or suggestion | Open published guidance for this site | Keep the editor usable without configured guidelines. Avoid sending readers to a missing page. |
| 9 | Switch to staff tools | Offer only accessible staff destinations | Keep public moderation and editing available independently. Respect object restrictions. |
| 10 | Moderate selected comments | Confirm hide or restore and read the actual count | Preserve other authors and selections. Check both directions and a failed update in the test database. |

Check each state in both languages with short and long examples. Exercise
keyboard navigation and native controls with and without scripting. Use the
isolated test database and mocked remote lookups. Browser probes must leave
the selected records untouched.

#### Second pass on tag results

At 1440px a long tag squeezed the source into “Codeforce” and “s”.
At 390px Firefox split a nine-letter handle and the column label. On
the same screen a 32-character code wrapped after the first 28 characters.
The judge used an internal identifier that differed from its search label.
In English the list and creation titles described the underlying model.

1. Give the problem name first use of the whole row on phones.
2. Keep a full-length code together where the available width permits.
3. Reserve space for the source at desktop widths.
4. Use the configured judge name consistently, including the Gym variant.
5. Keep an unknown judge searchable and readable under its original name.
6. Keep the external link marker with the name.
7. Give short handles and their heading enough width on a phone.
8. Wrap unusually long tags and handles within their column.
9. Name English destinations after finding a problem or adding a link.
10. Compare the actual line breaks, link hit areas and focus order across
    both browsers, including a native form with scripting off.

#### Correcting a link and comparing its tags

The second Firefox pass gave a 133px source link 350px at desktop width.
The short empty label on a phone sat 12px above its source. Random occupied
a line of its own. Opening an unsupported link through the lookup URL silently
returned to the list. An incomplete upstream response could interrupt the edit.

1. Keep a full judge name in a bounded column, leaving room for the tags.
2. Align the empty text with the source on a phone.
3. Match the problem list's labelled shuffle control at narrow widths.
4. Preserve the current filters, reset action and keyboard order.
5. Keep handles readable at 320px and the form usable at double text size.
6. Validate a link the same way on lookup and creation, without a remote read.
7. Open an existing item directly, including for a guest.
8. Offer an editable link and list exit after a failed lookup. Keep creation
   restricted to the existing permission check.
9. Treat malformed remote data as a retryable failure. Keep the link and
   distinguish an unavailable service from a valid response with no match.
10. Check that a rejected lookup, a duplicate and a failed transaction leave
    no new records or notifications. Test all remote reads with fixtures.

### Reaching navigation with enlarged text

Opening the menus revealed five problems that a closed-page width check
missed. With 200% text at 320px the Vietnamese guest's menu button had
zero width. It measured only 27px at 360px. A signed-in user's first
link grew over the button when the text changed without a window resize.
The open directory was 416px wide, extending 112px beyond a 320px phone.
The account menu began at x=−122, hiding the start of every action.

1. Keep one navigation bar, the original logo and the full sign-in text.
2. Reserve a full 44px for opening the menu before fitting more links.
3. Let sign-in wrap where necessary without covering the next control.
4. Keep the theme and language actions independently reachable.
5. Refit the visible links on text changes even at a fixed window width.
6. Bound both menus by the available viewport and keep long labels legible.
7. Keep the compact switch and its label together and expose its state.
8. Check keyboard movement into the open panel, Escape and return focus.
9. Exercise the native directory without scripting and account paths as
   both a guest and a member.
10. Repeat at 100%, 125% and 200%, including a narrow phone, tablet,
    desktop and the sign-up breakpoint. Check menu edges and hit testing
    independently of document overflow.

#### Short screens and cached pages

At 320px with double text size, the native directory label occupied 112px
in an 80px bar. Both browsers cut off its first line. With scripting and
a 526px high window, Firefox left the focused Compact switch below the
visible edge of the account list. A cached page without the new language
span could also interrupt setup before the links became usable.

Let the native bar grow to its label, keep one scrollable region per
open menu, and reveal the whole focused action within it in either Tab
direction. Check a closed directory and a long account menu independently.
Keep the resize fallback on older markup and leave document scroll alone.

#### Rapid keyboard exit

In the solution editor, pressing Escape twice from Go to line returned
focus to Ace after it had reached the submit bar in seven of nine desktop
Chromium attempts. The editor schedules a second focus operation. Restore
the caret once when dismissing a toolbar panel, navigating to a line,
reverting an import or retrying a template. The next keyboard or pointer
action must retain focus. Check the final active element after the queued
tasks have run in both browsers. Retain the plain textarea path.

On Firefox, a pending caret scroll from the contest name put the focused
Undo removal button at y=2085 in a 900px viewport when focus moved twice
in a frame. Check the row actions after layout. Keep the focused action
visible without moving focus back after a subsequent Tab.

#### Staff navigation at large type

At double text size, the 1440px profile editor broke even the word
“Admin” over two lines. “View site” occupied five lines in a 210px header.
Let the available line length determine when shortcuts give way to the
directory. Keep the original mark, site return, theme and account in view,
including at 320px. Use the dashboard directory in place of the duplicate
menu on the index. Verify both open menus and every focus target at
ordinary and enlarged sizes.

At 320px with 200% text, the open directory extended 16px past the
right edge and its search icon ran into the first character. Account
and directory panels must respect both gutters. Keep at least 8px
between the glyph and the editable text. In the profile editor, the
hidden native contest selector created 15px of horizontal scroll in
Chromium. Preserve Select2's one-pixel native field after enhancement
and the full-sized native control before enhancement or without scripts.

## Visual and interaction contract

- Reuse four existing builds, five inputs per palette (canvas, surface,
  text, action, danger), and existing derived semantic colours. Retain
  special-purpose rating and verdict mappings. Use the canvas for page
  content, surface for inputs and transient menus, a light tonal step
  for read-only context. No wallpaper, nested panels or ornamental rules.
- Use 4, 8, 12, 16, 24, 32, 48 and 64px gaps, 16px mobile gutters and
  32px desktop gutters. Set writing width to 52rem and short tasks to
  36rem. Choose 13/14px metadata, 16px body, 18/22px groups and 28/36px
  page headings. Compact reduces vertical gaps, keeping text and targets.
- Retain 44px primary controls, underlined or otherwise distinguishable
  current destinations, visible three-pixel focus, hover, pressed and
  disabled states. Inline errors point to the field. Reuse existing
  content-sized placeholders and live status for loading. Keep server
  rendered navigation available on failure, and existing drafts when
  offline or leaving mid-flow.
- Compare identical fixtures in light and dark, warm and summer, normal
  and compact, Vietnamese and English. Check desktop, phone, intermediate
  widths, long strings, no scripts and keyboard paths in both directions.
  Block writes and external requests. Check the four style builds,
  translation catalogs, Django regressions, asset cost and actual images.
  Preserve the original logo files byte for byte.

## Verification

The full intermediate sweep covered 371 route and viewer combinations
at three widths in each palette. There were no failures in 101,343
sampled foreground and background pairs. A subsequent targeted sweep
covered 28 tag and permission cases at the same three widths in both
palettes. The final navigation check covered 100 browser, width and
text-size combinations, plus 28 directory checks in each browser,
including operation with scripting disabled.

All 58 browser regressions in the repository passed on Chromium and
Firefox. The Django suite ran 473 tests with three skips. Three optional
newsletter tests passed separately. The original logo files matched
the baseline. These are local fixture results. The browser runs blocked
writes and third-party requests, so real judging, production delivery,
authenticator hardware and a full screen-reader review remain untested.
