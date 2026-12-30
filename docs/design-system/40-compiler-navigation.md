# Review 37 — from a compiler error to a correction

## Diagnosis before editing

I tried a C++17 submission containing two misspelled identifiers using GCC
12.2, with and without terminal colours. The judge pages were rendered
against a separate Django test database. These priorities are based on
repeated actions and the risk of editing the wrong line. No production
usage counts are assumed.

1. **Hierarchy.** The first useful action on a 390 × 844 phone starts at
   y=841. Two diagnostics consume 452px. Neither location is a link.
2. **Legibility.** In the dark theme GCC's red on the log background
   measured 1.88 to 1 on both browsers. A wrapped caret appears under a
   different word. The error message itself is harder to see than the filename.
3. **Handoff.** The reader rejects #line-13:37 even though the editor's
   manual jump understands it. The numeric reader input turned 13:37 into
   1337 on Chromium and an empty value on Firefox.
4. **Lost precision.** The reader can share and pass a line to Resubmit,
   but has no column marker. Wrapped lines, long unwrapped lines and the
   plain reader for files above the highlighting limit all need a visible target.
5. **Silent failure.** A fresh resubmission with #line-13:37 starts at
   offset zero in both Ace and the native textarea. The line-only control
   reaches line 13 correctly. An invalid position, a draft edited during
   loading or a template change must never cause an unexpected edit.

## Journey and ten priorities

| # | Step and purpose | Primary action | Alternatives and edge cases |
| --- | --- | --- | --- |
| 1 | Result. Identify the cause. | Read a short list in compiler order, with severity in words. | Bound parsing and the number of links. Keep the full log reachable when output is unusual, incomplete or long. |
| 2 | Result. Inspect a particular diagnostic. | Follow its line or line and column to the submitted source. | Only link a recognised source filename and a real line. Avoid library headers, foreign paths and generated messages. Keep existing missing-log and unavailable-source states. |
| 3 | Result. Correct the code directly. | Open the eligible resubmission form at that position. | Use the existing permission check. No edit link for read-only viewers, file submissions or missing source. Never send the form on navigation. |
| 4 | Full log. Read original context. | Expand the compiler output with a native disclosure. | Leave unfamiliar output visible. Keep text, spacing and line breaks, use theme colours and support scrolling aligned excerpts with a keyboard. Copy the original visible text without added labels. |
| 5 | Live result. Inspect a new verdict. | Receive the same diagnostics on the fragment and full page. | Keep focus and open log state for the same result. Keep offline, retry, selection and revoked-access behaviour from Review 36. |
| 6 | Reader. Navigate to a location. | Type or paste a one-based line or line:column. | Accept old line URLs. Explain invalid lines and columns inline. Escape cancels. An unavailable script leaves the original content readable. |
| 7 | Reader. Find the exact character. | Reveal the marker under the sticky tools and beyond the gutter. | Cover empty lines, end of line, tabs, Unicode, wrapping, large plain files, resizing and 200% text. Skip an ambiguous compiler column instead of guessing. |
| 8 | Reader. Continue the investigation. | Copy a URL with the position or open the editor at it. | Keep full source copy exact. Arrow keys and gutter actions move to a clean line selection. No source text in links or new persistent storage. |
| 9 | Editor. Repair in place. | Focus the requested caret on a pristine resubmission in Ace or textarea. | Respect early typing, restored pages, focus elsewhere, file-only and disabled states. Invalid input opens the existing position panel. Keep the normal submit guard. |
| 10 | Return or exit. Preserve user work. | Use Back, the original result or a copied link to continue. | Never restore a position from another submission automatically. Keep the no-script, offline and no-clipboard paths useful. Retest the shared YAML reader and regular submit form. |

## Visual and verification contract

Use the existing five palette inputs and local typefaces. Keep the verdict
above a single list on the canvas. Use tabular monospace positions, 14px
messages, 16px fields, 18px headings and the existing 28/36px title ramp.
Use 4/8/12/16/24/32/48/64px spacing, 44px touch controls, visible focus,
hover, active and disabled styles. Raw text belongs on the secondary surface.
Avoid a second vertical scroll area. Reuse the waiting verdict placeholder
and the editor's reserved area. Add no network round trip for diagnosis.

Verify server permissions, fragment parity and log escaping. Exercise
keyboard navigation, selection, clipboard contents, long lines, untouched
and edited drafts, unavailable scripts, colour contrast and page geometry
at 1440px and 390px, then 320px and enlarged text. Test both themes and
palettes, all three densities, both UI languages and Chromium and Firefox.
Use a local database for simulations. On the shared test deployment only
check public reads and the published assets.

## Re-audit

The two GCC errors now open at 13:37 and 19:40. The first edit link
is visible about 400px from the top of the 390px layout. Both links
and the normal resubmission action fit in the first screen. The raw log
stays available, including when an unfamiliar filename prevents navigation.
A tab or a non-ASCII prefix can make column numbering ambiguous. In that
case the link deliberately selects the line only.

On the local judge, Chromium and Firefox each exercised 108 states,
24 axe checks and 12 correction flows across the two palettes, light and
dark modes, three densities and enlarged text. A further 45 states per
browser covered long files, missing scripts, the native editor and
resizing. The YAML reader retained its original text and copy behaviour.
The report navigation check also caught a delayed fragment focus that
could take focus back from the next control. After the fix, 40 rapid
sequences and six immediate focus changes per engine kept their targets.

The browser suite passed all 148 cases. The wider Chromium audit covered
371 route and viewer combinations at 1440px and 390px for each palette.
Apparent clipping was confined to visually hidden table headers and closed
contest menus. The expanded menus fit in both languages. This read-only
audit intercepted the staff statistics form's automatic POST. Editor and
permission tests used local fixtures, with no submissions to a shared judge.
