# Review 33 — reading a contest under time pressure

## What went wrong

I compared the test site with the supplied SQRT Cup screenshots. The
measurements below are from the Vietnamese public page at 1440 × 900.

1. Contest 046 uses 85–93px per task. Repeating the unit after every
   attempt count pushes L and Rating out of sight. Giving a staff member
   two actions under each handle adds a second row.
2. The 55vh scrolling area leaves just eight complete public rows. Scrolling
   past the eighth row can move the footer instead of the table. Two rows
   of tools take space away from the numbers.
3. The accepted tint looks like a failed attempt. Black first solves draw
   more attention than the winner. A count loses its meaning when colours
   are unavailable. Every submission repeats an equally prominent date.
4. English navigation exposes old database spellings. A bold linked title
   gets an additional underline. Broken font and worker URLs on fingerprinted
   pages make real numbers in formulas unreliable.
5. Staff sign-in has a separate layout and fewer password controls. Hand
   drawn icons, changed admin class names and scattered browser fixtures
   also make fixes harder to check and maintain.

## Journey and acceptance checks

| # | Screen and purpose | Main action | Alternative and recovery |
| --- | --- | --- | --- |
| 1 | Mobile navigation | Open Problems | Preserve custom names, spelling of acronyms and logged-out links. Recheck overflow in English and Vietnamese. |
| 2 | Feed and statement | Read text and formulae | Keep link affordances on keyboard and hover. Load fonts, extensions and workers from the static directory. Keep printing and original PDF statements available. |
| 3 | Contest | Find a handle | Place search and options in one row when there is room. Recover a filtered or missing participant without changing the board. |
| 4 | Standings | Compare A–L, score, penalty and rating | Fit 12 short task labels at 1280 and 1440px in default and denser modes. Allow extra width for unusual totals and long labels. Keep room for staff actions. |
| 5 | A result | Open submissions | Use green for solved, darker green with a star for first solve, red for unsuccessful and a separate pending marker. Provide full translated attempt counts. Never reveal a hidden attempt. |
| 6 | Long standings | Scroll the document | Keep headings in view where space permits. Keep horizontal movement local on phones and wide contests. Preserve native scrolling without JS, profile focus and keyboard access. |
| 7 | Options and live updates | Filter or refresh | Keep explicit retry, hidden and frozen states, CSV, column position and a safe exit. A failed refresh keeps the last table. |
| 8 | Submissions | Compare time and result | Prioritise the clock and use a quieter date. Retain six-digit IDs, seconds, timezone, rating, partial results and units. |
| 9 | Staff and public account | Sign in or recover access | Keep the original logo, native validation, return URL, password masking on exit, offline handling and script-free forms. Preserve staff permissions. |
| 10 | Return visit | Restore the chosen density | Keep storage local to this browser and account. Changing a tab must not reset a form or submit a request. |

### Pending and freeze

A live clock and count mean submissions still queued, processing or grading.
Show them even before the first completed try. Keep previous points visible
and keep a full solve and its time intact. A question mark on a frozen board
uses only the public snapshot and its attempt count. Do not consult new
submissions to reveal a hidden score, time or verdict. Keep the key close to
search and display options. Use text equivalents for every icon. Validate
the first pending attempt, rejudging, completion, a restricted view, and
the transition from a live to a frozen table without changing the score.

Use the [existing scale](33-staff-workspace.md) and verdict colours. Compare
rows at 1440 and 390px, check the 320px fallback, enlarged text, both colour
schemes, sorting, display names, virtual participation and disqualification.
Run browser checks against the server markup as well as isolated fixtures.
Keep the production database read-only during release checks.
