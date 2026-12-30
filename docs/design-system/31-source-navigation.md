# Review 28 — finding and correcting code

## Diagnosis before editing

I followed the practice and contest journeys from the catalogue, through
the statement and both submit forms, to the result, source and resubmission.
I also checked the staff queue, public reply and Markdown editor after
[Review 27](30-support-workspace.md). The ticket changes removed the long
tasks in that sample. The largest remaining daily editing problems I could
reproduce were in the source editor. These priorities are based on repeated
tasks and the cost of editing the wrong code. There are no production usage
counts in this comparison.

1. **Wrong viewport.** From the end of a 110-line file, Go to line 4
   updated the position to line 4 in quick submit on both engines. On
   Chromium the field stayed at scrollTop 2,312px, showing the last 14 lines.
   Typing would change a different part of the program from the one visible.
2. **Hard to discover.** Neither editor has a Find button. Ctrl+F in
   the full editor loads Ace's search extension. It fails to open on the
   first attempt offline. The plain editor in the dialog and floating
   window lacks any search within the draft.
3. **Obstructed reading.** At 390px the light Ace search overlay on a
   dark page covers five lines, including the selected text. Its close
   control measures 14×14px. Next and previous are 33×32px spans.
   Tab stays on a search field. Essential controls have no accessible name
   and the instructions do not follow the site language.
4. **Correcting a diagnostic.** The position already displays two numbers,
   but entering a compiler location such as `72:9` gives a line-range
   error on a 120-line file. The dialog has no keyboard equivalent for
   opening the line input. A solver must count characters after a jump.
5. **Editing safely.** Finding other uses of an identifier, changing
   one occurrence and renaming a group all require different steps across
   the three submit surfaces. Enter in a new toolbar field can send the
   outer form, Escape can dismiss a contest draft, and replacing many
   matches can make a valid file too large. A late result can belong to
   an earlier query, template, language, file or even a different problem.

## Ten improvements in journey order

| # | Screen and purpose | Primary action | Other actions, branches and recovery |
| --- | --- | --- | --- |
| 1 | Full submit, quick submit and floating form. Locate editor tools. | Open Find from one labelled toolbar beside the position. | Retain download, indentation, settings and fullscreen. Keep the original statement, split width, limits and single submit action. No tools on file-only or unavailable forms. |
| 2 | Editor. Start at the text under review. | Use Ctrl or Command + F inside code or the Find button. | Seed a single-line selection, preserve a previous term in this form, leave browser Find elsewhere. Keep working offline after the form loads. |
| 3 | Find. Locate repeated uses. | Type literal text and see the selected occurrence and position out of the total. | Enter goes forward, Shift + Enter goes back and the ends wrap. Provide named arrow buttons. Empty and unmatched terms leave the draft unchanged. |
| 4 | Find. Distinguish identifiers. | Toggle case and whole-word matching. | Respect underscores, digits and non-ASCII identifiers. Literal programming punctuation must stay literal. Reflect options through pressed state and a visual marker. |
| 5 | Selected code. Limit a change to a block. | Search only the original selection when requested. | Keep boundaries fixed while moving through results. Leave the scope when the underlying draft changes. Keep select-all-matches available in Ace. |
| 6 | Advanced search. Retain pattern matching. | Request a regular expression explicitly. | Keep expensive patterns off the UI thread. Bound work, report invalid syntax, ignore stale replies and offer literal search when unavailable. No search terms in URLs, storage or form data. |
| 7 | Correction. Fix one occurrence. | Expand Replace or use the editor shortcut. Replace the selected match, then advance. | Preserve literal dollar signs and allow deliberate deletion. Disable replacements with no current result. Never submit from these text inputs. |
| 8 | Rename. Apply and check a batch. | Replace all matches in the chosen scope as one edit. | Show the affected count and offer undo. Reject over-limit output before modifying the source. Further typing or an import invalidates the shortcut to undo the batch. |
| 9 | Compiler feedback. Reach an exact location. | Open the position control or Ctrl or Command + G. Enter a one-based line or line and column. | Accept a pasted line:column pair. Validate both bounds with the actual file, including empty lines. Keep line-only source links working. Cancel returns to the selection. |
| 10 | Review and submit. Keep the change in view. | Reveal the actual caret in Ace and native fields, including wrapped text and horizontal scrolling. | Escape closes one tool at a time. Tab leaves the inputs. Retain the existing draft, template and submission guards, retry states and independent field names across windows. |

## Layout and acceptance

Use one inline strip above the editable area. It expands in normal flow
so the first matching line stays readable. At narrow widths wrap controls
into rows and shorten the position visually while retaining its name. Use
the existing five colour inputs, surface hierarchy and visible focus ring.
Buttons have 44px targets. Spacing follows 4/8/12/16/24/32/48/64px, with
14px tool labels, 16px inputs and tabular counters. Use native buttons,
labels and a status region. A busy search keeps the previous field size.
A quick form still reserves the height of the editor while loading.

Check Chromium and Firefox, English and Vietnamese, both palettes, both
themes, compact and regular density, 1440/390/320px, short viewports and
large text. Exercise keyboard-only navigation, composition, selection,
wrapped and unwrapped code, Unicode, failed or delayed loads, native
fallback, imports, undo, file-only languages, offline editing, isolated
quick forms, fullscreen and resubmission. Verify a submission would
contain only the expected fields without posting it to a judge. Compare
resource and layout costs with the baseline. Check unrelated public
and staff pages, translation catalogs, styles and the complete test suites.

## Re-audit

The editor now checks the live selection again before changing one match.
In the first implementation, selecting the second occurrence with the
mouse could still change the first. An unrelated selection now disables
that action. Opening Find again seeds the new text. The pattern worker
also treats CRLF as one logical line break, then translates both ends of
each match back to the original file. A four-line Windows file used to
produce seven matches for a line anchor. It now produces four. Replacing
line breaks, expanding captures and undoing the edit preserve the expected
source in Ace and the submitted textarea.

- Exercised the full form, quick dialog and separate contest window in
  Chromium (Vietnamese, Warm Harvest) and Firefox (English, Summer).
  At 1440, 390 and 320px, light and dark, regular and Compact, the 72
  toolbar states covered 1,224 control measurements and 1,536 distinct
  colour pairs counted per screen. No undersized toolbar controls,
  clipped tools or automated axe violations were found in this sample.
- Axe left two symbol labels and layered Ace colours for inspection.
  The names begin with the visible `Aa` and `.*`. The measured C++ sample
  had a minimum 5.33:1 text contrast across the automatic editor surface,
  active line and selection at both desktop and phone widths. A custom
  Ace theme supplies its own colours. Screen-reader testing remains open.
- Checked keyboard navigation, delayed Ace, offline literal search, IME
  composition, scoped replacement, stale pattern replies, import, file-only
  mode, fullscreen, no scripting and draft recovery. Verified a real
  picture-in-picture window in Chromium. Exercised inaccessible sheet
  fallback in a second document on both engines. The plain editor's
  wrapped-line cache matched an independent full layout in 6,768 checks.
  Browser tests blocked external requests and judge writes.

## Cost and limits

Compared three cache-disabled loads at each width on the same 15 local
routes. The maximum cumulative layout shift on the submit page dropped
from 0.01654 to 0.00096 at 1440px and from 0.02814 to 0.00246 at 390px.
One of six editor loads recorded a 51ms long task. Decoded CSS grew by
5,070 bytes and JavaScript by 29,973 bytes on the editor. The extra
scripts cost about 8 KB more with gzip and one extra initial request.
The home page and practice index did not load these scripts.

Literal search needs no request once the form loads. Regular expressions
load a separate worker on demand and time out after 1.5 seconds. Searches
accept up to 8,192 characters and 10,000 matches, with at most 500 Ace
cursors. The code limit is 1,048,576 characters. The native editor caches
up to 64 line positions while searching. In a 1,010,561-character wrapped
file, the first jump to the middle took 132ms in Chromium and 118ms in
Firefox. Returning to that line took 37ms and 7ms respectively. These
are local measurements. A first jump in a large file can still pause.
