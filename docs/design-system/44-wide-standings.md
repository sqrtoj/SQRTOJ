# Review 41 — one pending state and wide standings

## Diagnosis

The report shows an ICPC scoreboard with 19 tasks. I measured a local
45-person round with 12 and 22 tasks, a Rating column and a mix of
in-progress, attempted and solved cells. These are fixture measurements,
not site analytics.

1. A frozen board has two legend entries for a result the reader cannot
   see yet. The yellow clock survives even when live queue data is
   unavailable. The blue question mark is then the only matching symbol.
2. The yellow key makes a submission waiting for judging look like a
   partial score. The two values mean different things.
3. At 390px the sixth key pushes the legend onto two lines. The first
   header starts 414px down the page, leaving less space for comparisons.
4. At 1440px, 21 of 22 task headers fit completely and 93px remain off
   screen. At 390px there are 933px to traverse. The only draggable
   horizontal scrollbar sits below 45 rows, over 2,300px down the page.
5. The two paging buttons at the top give no indication of position
   between the first and last pages. Live refresh, participant search
   and changing density can also move the reader to different columns.

## Journey and acceptance

| # | Screen and intent | Primary action | Alternative or recovery |
| --- | --- | --- | --- |
| 1 | Open an ICPC board | Scan a single five-item key, including a blue question mark for Pending. | Keep the round-level freeze notice with the number of hidden minutes. |
| 2 | Read a live cell | See the same mark and the number of submissions being judged. | Keep earned points, completed solves, attempt links and accessible count text. |
| 3 | Reach freeze | Keep the key stable when the snapshot replaces the live table. | Explain the freeze in text. Only use published tries. Never show the final result, hidden count, timing or a live announcement. |
| 4 | Read the outcome | Recognize the new score or verdict after refresh. | Reserve yellow for partial credit. Keep first solve, solved and wrong distinguishable without colour. |
| 5 | Compare a short round | Read A–L and Rating at 1280 and 1440px. | Hide horizontal controls whenever the table fits, including after a resize. |
| 6 | Compare a long round | Drag between the paging arrows to move directly across the board. | Keep native horizontal scrolling, trackpad and touch. Use the full document for vertical scrolling. |
| 7 | Navigate by keyboard | Tab to the position control, move with arrow keys and jump to either end with Home or End. | Preserve visible focus, the pinned handle and header, and the existing previous and next buttons. |
| 8 | Find someone | Search for a handle or focus a task link. | Reflect the resulting position in the control, including a reset to the left and focus behind the pinned column. |
| 9 | Refresh, filter or change density | Update position when the available width or table changes. | Keep the last usable board on error or offline. Restore focus to the board if a focused control disappears. Hide redundant controls for empty tables. |
| 10 | Leave and return | Retain existing URLs, filter handling and native links. | Without JavaScript keep the server-rendered cells, key, freeze notice and native horizontal scrolling. No saved scroll preference or extra requests. |

## Presentation and verification

Use the existing five palette inputs, progress foreground and background,
Font Awesome and the current 13px/14px/16px type scale. Keep 4/8/16px
spacing, the flat table, 44px touch controls and the existing denser
pointer modes. Keep the position control in the toolbar. Make its focus,
hover, pressed and unavailable states visible without new decoration.
Do not introduce a loading screen for a local scroll. Preserve the
separate resolver reveal, export, official and combined standings.

Exercise both languages, both palettes and modes, 320/390px phones,
desktop, all densities, keyboard, offline refresh, a live-to-frozen
transition, no scripts, very wide tables and an empty response. Check
that neither horizontal movement nor refresh exposes a hidden result.

## Re-audit

- On Chromium and Firefox, the Vietnamese five-item key fits one 28px
  line at 390px. The frozen table starts at 382px, 32px earlier. The
  site still explains the freeze interval above the search field. The
  frozen cells retain their accessible description and only disclose
  attempts from the published snapshot.
- At 1280px all 12 problems and Rating fit. At 1440px the 19-problem
  example fits in the default density. The 22-problem table offers a
  44px high range input above the rows. End reaches Rating, Home
  returns to the first column, and the arrow keys move by a task even
  when the last column is only a few pixels outside the viewport.
- The 12- and 22-problem fixtures use the server renderer with 45
  participants. The 19- and 42-column variants resize those fixtures
  in the browser. Each engine covered 344 layouts, 184 pointer drags
  and 376 key presses, including both languages, palettes and modes,
  no-script views, staff actions, search and changes of density.
- Another 48 checks per engine covered aggregate, official, regular and
  simulated live standings at 320, 390, 768 and 1440px with text scaled
  up to 200%. CSV download, offline recovery and manual refresh retained
  their behaviour. A short delay after resizing can precede the control
  appearing. The check waits for layout and the resize observer.
- Firefox flags scroll-linked positioning on wide tables, including
  the earlier implementation. Across 37 sampled positions per browser
  the heading stayed within 1px of the navigation bar and the task and
  name columns aligned. Fast asynchronous scrolling may still show a
  transient lag. Without scripts, use the native horizontal scrollbar.
