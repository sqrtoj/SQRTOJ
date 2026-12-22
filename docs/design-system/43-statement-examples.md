# Review 40 — reading and using examples

## Diagnosis before editing

On the test site, five public statements with two code blocks each
(001a, 001d3, 001f1, 004d and 004j) had no example link. These are
concrete failures observed at 1440px and 390px. They cover several formats.
The isolated six-task booklet showed 22 code blocks, three paired groups
and no example link. The repeated-example task exposed six identical
copy controls. Usage analytics are unavailable.

1. **Finding a sample.** On a 390 × 844 phone, the input for 001d3 starts
   2,421px down. The title link works for “Sample input”, yet misses
   “Ví dụ → Ví dụ 1 → Dữ liệu vào” and “Test → Input”.
2. **Comparing values.** Even on desktop, the two short blocks of 001a
   begin 154px apart vertically. Longer examples push the output below
   the viewport. The copy control also takes space from the code.
3. **Choosing the right data.** Both buttons are named “Sao chép”. A
   reader using the button list cannot tell input from output. Repeated
   examples have only one destination. Copying the wrong block can lead
   to debugging correct code.
4. **Returning to work.** The mobile editor starts with the statement
   folded. A reader who opens it and copies input deep in the statement
   has no direct route back to the draft or upload field.
5. **Reading a whole round.** A booklet computes the sample destination
   for every task but never links to it. Identical author anchors can
   send a reader to the wrong task. PDF-only tasks such as 008a and 008b
   have no HTML examples.

## Journey and ten priorities

| # | Screen and purpose | Primary action | Secondary action, branch and recovery |
| --- | --- | --- | --- |
| 1 | Statement · find an example | Jump from the title to the first complete example. | Retain the existing explicit single-sample fallback. Omit the link for an ordinary format description or a PDF with no HTML sample. |
| 2 | Sample section · recognize imported formats | Read English and Vietnamese input and output under a named example, including a numbered subheading. | Require matching heading depth, numbers, order and adjacent blocks. End scope at a peer section. Leave prose, notes, quotes, spoilers and unrelated code alone. |
| 3 | Wide statement · compare | Align input and output side by side when both fit. | Keep headings, explanations and document order. Match the field-based examples. |
| 4 | Phone or narrow editor · read | Stack input above output and use the full block width. | Allow horizontal keyboard scrolling only for long lines. Wrap on request without editing data. |
| 5 | Copy · reuse the right block | Distinguish input and output by the action name, including the example in a sequence. | Preserve indentation, spaces, symbols and trailing newlines. Keep focus and position on success or clipboard denial. Retain manual selection. |
| 6 | Several examples · compare cases | Move to the previous or next example within this task. | Keep all examples visible. Show position and only available directions. Suppress extra navigation for one example. |
| 7 | Solution editor · consult a statement | Open the example even when the statement starts folded. | Preserve language, split width, selection and unsent work. No extra page load. |
| 8 | Editor · resume | Return from an example to the code or file field. | Keep keyboard exit and draft protection. Focus the active field without submitting or opening a file picker. Leave the form usable without scripts. |
| 9 | Contest booklet · stay in the right task | Jump from each task header to its own example. | Scope anchors and controls to the statement, including when author IDs repeat. Preserve access checks and the return to the round index. |
| 10 | Return, reload and print · preserve the source | Reopen a stable fragment or read the original sample in print order. | Invalidate examples with translation and statement edits. Keep native links and all content without scripts. No new network requests, placeholder loaders or dependency on the clipboard while offline. |

## Presentation and acceptance

Keep the existing five palette inputs, local typefaces and Font Awesome.
Use the canvas for navigation, a subtle single code surface for each value
and the accent for actions and focus. Align labels and actions above the
data. Use 13/14px utility text, 16px code and body text, 18px headings
and the existing 28/36px title scale. Use 4/8/12/16/24/32/48/64px spacing,
a visible keyboard ring and 44px touch controls. Keep hover, pressed,
failure and wrap feedback legible in both modes. Keep print free of tools.

Verify scoped and explicit headings, mixed field and Markdown examples,
translated and stale fragments, missing or mismatched labels, restricted
tasks, long values, literal text and duplicate anchors. Exercise the
statement, editor and booklet at 1440px and 390px in Chromium and Firefox,
both palettes and languages, light and dark, the three densities, keyboard,
no scripts and enlarged text. Check the five public statements again after
release, alongside the two PDF controls. Use local fixtures for writes.

## Re-audit

The six-task booklet now offers five jumps and ten input/output pairs.
The ordinary statement and the print fixture have no extra controls.
The three-example task keeps both the section and example titles visible
when following a link. At 1440px its two blocks each use 472px. At 390px
the same blocks stack at 358px. Returning to a draft restores the Ace
selection. Returning to a file submission focuses the field without
opening a file picker.

Chromium and Firefox each exercised 64 configurations and 384 page visits
with 432 checks of where the links land. These included 16 configurations
without scripts, plus clipboard denial, offline use, print and enlarged
text. The copy button preserves the final newline. When manually selecting
text, Chromium can drop the last newline in its plain-text selection.
This is a reason to prefer the button for exact input. Grouping deliberately
skips quoted examples and incomplete pairs. Markdown inside a quote and
unfinished fences do not have the same whitespace guarantees.
