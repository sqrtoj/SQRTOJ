# Review 29 — finding people and reading rankings

## Diagnosis before implementation

I checked the public leaderboard, the contributions list, the home lookup,
a team roster and the separate contest standings. I used a phone viewport
in Chromium and Firefox, repeated the journeys without scripting and
extended the local table to 100 rows for the reading test. The priorities
reflect the cost of losing a person or position. There are no usage counts.

1. **A bad name can lose the page.** A miss returns to page one. A direct
   link to a missing or unlisted profile currently sends HTTP 302. The
   incoming public lookup tests require HTTP 404. A native form needs a
   retry in place while a shared link needs a useful recovery path.
2. **An error follows the reader.** After a miss on the rating board, both
   the Points and Rating links still contain the failed name. Typing
   clears the visible error, then sorting brings the old error back.
3. **A shared result can silently disappear.** The old fragment for KHOA
   focuses the correct row but leaves a second spelling in the address.
   A fragment for someone absent from this page leaves focus on the body
   with an empty search box and no explanation. A saved search URL can
   also leave a blank field.
4. **A second comparison starts over.** Sorting by points after finding
   khoa loses the row, the name and keyboard focus. Switching from
   rating to contribution repeats the work. A display alias can also
   differ from what a solver needs to type.
5. **The columns disappear.** At row 86 on a 390px screen I could see
   three numbers with no headings. Teams and full names took a second
   line on most rows. The only search and personal shortcut were back
   at the top, and My rank showed no number even with the row present.

## Ten changes in journey order

| # | Screen and purpose | Primary action | Secondary action, edge cases and exit |
| --- | --- | --- | --- |
| 1 | Home and member lists. Find an exact handle. | Submit by keyboard or the labelled Find button. | Use native suggestions as an aid. Keep manual entry through slow, offline and failed requests, with no automatic navigation on reconnect. |
| 2 | Ordered results. Land on the right page. | Resolve the canonical username using the board's sort validation. | Honour ascending and descending ties, null ratings and Unicode. Ignore invalid order fields. Use listed members only and retain roster permissions. |
| 3 | Missing result. Correct the name. | Return native searches to the original page and order with an editable inline error. | Direct public lookups return 404 with a retry link. Unknown and unlisted names have the same outcome. Expired pages fall back to the first valid page. |
| 4 | Retry and exit. Start a clean comparison. | Clear the error on input. | Omit transient lookup terms from sorting and pagination. Keep intentional order and page navigation. |
| 5 | Shared position. Recover a moved row. | Resolve old and current fragments and focus a visible profile. | A stale link offers an explicit search on the current board. Avoid guessing membership, automatic redirect loops and rewriting contest fragments. |
| 6 | Comparison. Keep the selected person when reordering. | Use the current column headings to find the selected row under another sort. | Make the handle visible. Editing or clearing the lookup returns ordinary sort links. Preserve normal links without scripting. |
| 7 | Individual result. Check another board. | Offer the selected person's other public ranking. | Offer a direct profile path. Preserve ordinary tab destinations. Keep roster lookups local. Hide extra actions without a match. |
| 8 | Long table. Read values next to column labels. | Keep headers visible below navigation when room permits. | Use one page scroll, preserve keyboard focus and allow headings to leave on short or enlarged screens. No changes to the contest scroll area. |
| 9 | Dense results. Compare handles and numbers. | Allow readers to hide secondary names and organizations when present. | Preserve rank, handles, rating colours, team actions and sort direction. Default to readable details without scripting. |
| 10 | Return journey. Navigate a full page. | Show the actual personal rank when already on the page and provide a way back to Find after long results. | Keep the existing lookup when on another page. Respect ties and hide identity actions for guests, outsiders and unlisted accounts. |

## Visual rules and verification

Use the existing canvas, the local type family and five palette inputs.
Keep a flat table, one restrained accent for the matched position, a
separate visible focus ring and the existing rating colours. Use the
4/8/12/16/24/32/48/64px scale, 13–14px secondary labels, 16px handles
and tabular figures. Prefer native links, fields and buttons with 44px
targets. Keep the header geometry stable while suggestions load. Avoid
new assets, external requests and per-row queries.

Verify successful, stale and failed lookups, private memberships, ties
across pages, keyboard and history navigation, offline recovery and
no-script fallback. Check both themes and densities, Vietnamese and
English, 1440/390/320px, enlarged type and short screens. Exercise
contest filters and current staff actions independently.

## Follow-up audit before the staff and deployment changes

1. The public build fingerprints the configuration script. Its old URL
   calculation puts the JavaScript file name in front of every math font
   and speech worker URL. The local preview uses a plain name.
2. In a 390px problem form the language selector fills the visible row.
   Its limits are to the right, even with no values entered.
3. At 320px neither a time field nor a memory field explains the other
   value once the column heading is out of view. Mistaking seconds for
   milliseconds, or KiB for MB, changes the problem.
4. On a tag form, scrolling to choose a tag hides the person assigning
   it. Three blank rows make it easy to select the wrong pair.
5. Row controls created by the admin script are absent without JavaScript.
   The existing checkbox relies on the far end of the table for context.

| Step | Screen and intent | Primary action | Alternative and recovery |
| --- | --- | --- | --- |
| 1 | Feed or statement | Read typeset mathematics | Resolve fonts and workers beside the configuration script, including versioned URLs. |
| 2 | Live preview | Render a formula | Keep source readable while loading or offline. Preserve preview retry. |
| 3 | Staff problem | Choose a language | Retain the desktop table and use labelled groups where the table no longer fits. |
| 4 | Runtime | Enter seconds | Keep the unit visible at every width. Preserve fractional values. |
| 5 | Memory | Enter KiB | Align with runtime when possible and stack at enlarged type. |
| 6 | Tag problem | Choose the assigner and tag | Keep both selectors together with their related-object tools. |
| 7 | New row | Add another pair | Focus the first selector. Keep all pre-rendered forms available without script. |
| 8 | Correction | Review field and row errors | Leave prior values, hidden keys, permissions and required markers intact. |
| 9 | Removal | Remove an unsaved row or mark an existing one | Keep the native deletion checkbox reversible until save. |
| 10 | Exit | Save the form | Keep existing unsaved-change and offline behaviour. Do not submit on resize or navigation. |

Use the staff type and target sizes, 4px between label and field, 12px
between related fields and a single rule between rows. Keep one set of
controls shared by desktop, mobile and the no-script form.
