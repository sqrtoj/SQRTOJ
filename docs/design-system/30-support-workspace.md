# Review 27 — finding and answering a support ticket

## Five findings before editing

1. **Finding a request.** The staff queue gives the title, author, date
   and linked record the same weight. It omits both the ticket number
   used on the site and the open state. Neither search nor filters are
   available. On a 390px screen, only the title and creator fit.
2. **Reading before editing.** The first message is below the title,
   creation time, author, assignees, content type, object ID and a large
   notes box. The first editor starts at y=1,201 on desktop and y=1,419
   on mobile. The message heading only identifies a database row.
3. **Distinguishing actions.** The inline looks like the public reply
   form. Saving it edits records directly. The public conversation posts
   a live event and queues a notification. The change screen gives no
   route back to this conversation. Deletion competes with reading.
4. **Weight.** The two-message fixture renders three blank reply forms,
   a hidden template and five running Ace instances. Across six local
   cold loads at 1440 and 390px the page decoded 1,015,478 bytes of JS,
   120,892 bytes of HTML and produced 18 main-thread tasks over 50ms.
   With only automatic initialization suppressed there were zero long
   tasks. The profile points to editor sizing and forced layout during
   jQuery ready. Paint times varied in both directions.
5. **Recovery.** Duplicate editors stretch a two-message conversation
   to 4,282/4,667px. Adding or removing a Django inline changes the
   remaining field names. A deferred editor must work before and after
   renumbering, on an invalid form and when a dependency fails. A hidden
   field error or a late editor taking focus can strand the author.

The baseline is a read-only local replica with fixture data. The priorities
reflect task frequency in a support workflow and observed friction. No
production usage counts were available.

## Ten changes in journey order

| # | Screen and purpose | Primary action | Secondary action, branch and recovery |
| --- | --- | --- | --- |
| 1 | Staff queue. Identify the next unresolved request. | Open a subject and see its number and written status together. | Prioritize open tickets, then newest, with a stable tie break. Keep explicit sort, selection, linked record and history. |
| 2 | Search. Locate a specific conversation. | Search by number, title or handle. | Distinguish an exact #number from ordinary text. Bound invalid IDs safely. Clear the search without losing the queue filter. |
| 3 | Triage. Narrow the queue. | Filter open or closed work and find assigned work. | Recover from zero results. Preserve query, filter, sort and return path across the edit. Respect the existing staff permissions. |
| 4 | Existing ticket. Read first. | Start at the conversation, in chronological order. | Keep a direct route to ticket details and notes. New tickets start with their required fields. Empty and read-only states remain intelligible. |
| 5 | Message. Identify author, time and content. | Read escaped source in a line-wrapped transcript. | Preserve paragraphs, non-Latin text and literal HTML. Avoid extra per-message queries for read metadata. No rendering of untrusted HTML. |
| 6 | Normal reply. Use the site's delivery path. | Go to the existing ticket reply form with the right account and permissions. | Retain the existing notification behaviour. Distinguish record maintenance from sending a normal reply. Never send just by opening a screen. |
| 7 | Correction. Change a particular record. | Open an individual edit disclosure. | Keep author selection, validation and deletion controls local to that reply. Show changed or invalid records on return. Protect unsaved edits on exit. |
| 8 | Inline addition. Enter a record without starting three editors. | Start with a single blank form for users with add permission. | Prefill the staff identity where possible. Allow deliberate reassignment and additional rows. Saving another field must never create an empty reply. |
| 9 | Markdown. Choose richer tools on demand. | Use Formatting or Preview on one message. | Share assets and tool markup. Keep typing, selection, focus and a retry on load failure, offline, delayed loads and composition. Never replace another draft. |
| 10 | Save and recover. Keep every draft attached to its message. | Submit the normal Django formset. | Retain management fields, names, tab references and current values after insertions and removals. Surface validation errors and pending deletion. Keep native reading, editing and saving without JS. |

## Layout and acceptance

Use the staff shell, local typefaces, original mark and five palette inputs.
Keep one flat transcript, a narrow section index and the existing save bar.
Use the 4/8/12/16/24/32/48/64px scale with 13/14px metadata, 16px text
and controls, 18/22px labels and 28/36px titles. Align author and time
on wide screens and wrap on phones. Use a 44px target and visible focus.
Preserve source contrast, including selection and placeholder states.
Reserve a stable textarea while tools load. Avoid a loading overlay over
text that can already be edited.

- Verify queue search, filters, ordering, permissions, permission combinations,
  escaping, no-JS saves, invalid replies, deletion and empty records on a
  disposable Django test database. Keep real notification queues disconnected.
- Recheck 1440, 390 and 320px, large type, both languages and densities,
  light and dark in Warm Harvest and Summer. Exercise keyboard-only tabbing,
  native disclosures, selection, retry, preview, disabled scripting and
  formset renumbering. Recheck public comments and ticket replies.
- Repeat the same six cold loads with normal script execution. Count
  requested scripts, long tasks, rendered editors, message position and
  document height. Check other staff forms and report remaining costs.
  Treat measurements as local comparisons, not a production performance promise.

## Verification and trade-offs

With two fixture messages, three cold Chromium navigations per width gave
the following results. Byte counts are decoded resource sizes. The first
content measurement compares the old editor with the new readable text.

| Reading the same ticket | Before | After |
| --- | ---: | ---: |
| JavaScript per page | 1,015,478 bytes | 450,972 bytes |
| HTML per page | 120,892 bytes | 57,421 bytes |
| Scripts / running Ace instances | 22 / 5 | 14 / 0 |
| DOM elements | 2,366–2,368 | 482 |
| Long tasks across six loads | 18 | 0 |
| First message at 1440 / 390px | 1,201 / 1,419px | 355 / 381px |
| Page height at 1440 / 390px | 4,282 / 4,667px | 1,500 / 1,703px |

The six new loads had zero measured layout shift and 288–440ms largest
contentful paint locally. The first Formatting or Preview action now pays
the editor loading cost. The native field stays usable throughout. Raw
Markdown keeps the original record visible and safe to read. The public
thread or Preview shows the formatted version. Every message still has a
form for permitted corrections, so HTML grows with thread length.

- Django ran 540 tests with three skips. The three optional newsletter
  tests passed separately. The browser suite passed 78 tests. Coverage
  includes independent permissions, non-scripted POSTs, validation,
  deleted related items, and insertion or removal during a rejected save.
  Two simultaneous edits to the same record still use Django's normal
  save behaviour. This work adds no version locking.
- Chromium and Firefox each passed 13 support scenarios and 16 additional
  checks including composition, delayed or failed loads, renumbering,
  deletion, offline recovery, public editors and 125–200% text at 320px.
  The browser harness blocked writes and mocked preview responses.
- Reviewed 17 staff and public routes at 1440, 390 and 320px in Vietnamese
  Warm Harvest and English compact Summer, alternating light and dark.
  The 102 cases had no detected contrast or target failures in the sampled
  controls. Hidden public table headings triggered geometry warnings.
  Automated checks left some icon names and overlapping text for manual
  review. This is partial accessibility evidence. Screen reader testing
  and real notification delivery remain unverified.
- All four styles built. Catalog compilation, Python lint, JS syntax,
  formatting, source comparison tests and original logo comparisons passed.
