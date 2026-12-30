# Review 50

## Problem editor and submission flow

### Audit scope

The reviewed flow starts at a signed-in problem statement and ends at a
validated submission attempt.

1. Open a problem statement
2. Choose `Submit solution`
3. Read the statement beside the editor on wide screens
4. Choose a language and confirm the runtime limits
5. Write or import source code
6. Use source navigation when needed
7. Submit and recover from validation or network failure

The live audit used the `prefixsum` fixture at 1440 × 900 and 390 × 844 in
Chromium and Firefox. The no-JavaScript fallback was checked at 390 × 844 in
both engines. The Browser plugin is unavailable, so regular Playwright was
used as the permitted fallback.

### Findings before implementation

1. The wide layout gives the statement and editor a clear split, while the
   narrow layout folds the statement before the editor. The transition is
   reliable, but the mobile editor loses its visible `Source code` label after
   the toolbar compacts. The line indicator becomes the only orientation cue.
2. Language, runtime version, time limit, memory limit, and file loading share
   one row on wide screens. They become readable on narrow screens, but the
   relationship between a selected language and its limits is easy to miss
   because the limits are styled as muted metadata.
3. The editor has several tools with accessible names, yet the toolbar has no
   persistent status for the current draft. A failed default-template request
   is recoverable, but the message does not explain that typing is safe while
   the retry is pending.
4. Empty-source and offline validation focus the feedback correctly. The flow
   keeps the source in memory, but a user who leaves mid-edit receives only a
   browser-level unsaved warning and has no explicit recovery affordance.
5. The submit action is visually strong and works in no-JavaScript mode. The
   keyboard-help line is useful on desktop and hidden for coarse pointers on
   mobile, but the mobile action area should keep a compact status line so the
   user can tell when a submission is being sent.

### Orientation and hierarchy decisions

- Keep the statement and editor as the two primary regions on wide screens.
- Keep the statement collapsed by default below 64rem so the source area is
  immediately usable.
- Add a compact visible source heading on narrow screens. It must not duplicate
  the full toolbar label on wide screens.
- Keep runtime metadata adjacent to the language control and expose the same
  values through an atomic status region.
- Treat source loading, validation, submission, and recovery as explicit states
  with one status region and one primary next action.
- Keep the existing Ace and textarea paths, form action, CSRF token, language
  values, file input, and judge controls unchanged.

### State specification

| State | User sees | Focus behavior | Recovery |
| --- | --- | --- | --- |
| Loading template | Editor skeleton or existing draft remains usable | Keep focus in the editor | Retry template load without replacing source |
| Template unavailable | Short warning that typing remains safe | Move focus to retry only when the user requested retry | Retry or continue with the current source |
| Empty source | Inline error below the editor | Focus editor input | Enter source, then submit again |
| Invalid file | Inline error beside the file control | Focus file control | Choose one allowed file within the limit |
| Offline | Inline warning with no navigation | Focus feedback and preserve source | Reconnect, then submit again |
| Sending | Submit button shows progress and is disabled | Keep focus on the submit action | Restore the button after BFCache recovery |
| Mid-flow exit | Browser unsaved-changes warning | Leave browser ownership of the dialog | Return to the page and keep the in-memory draft |
| No JavaScript | Native textarea, language select, file input, and submit button | Native document order | Submit through the existing server path |

### Interaction requirements

- The source heading, runtime status, editor input, file input, source tools,
  and submit action must have stable accessible names.
- Every source-tool button must remain keyboard reachable with a visible focus
  ring. A tool panel must return focus to its trigger when it closes.
- The editor must never trap focus. Escape moves from the editor to the submit
  controls, and Shift+Escape returns to the previous toolbar control.
- The source split handle remains a keyboard separator at wide widths. Arrow
  keys resize in five-point steps, Shift plus an arrow resizes in one-point
  steps, Home and End set the bounds, and Enter restores the default.
- Runtime limits must update when the language changes without changing source
  content.
- File-only languages must hide source editing and expose only the file path
  with an allowed extension and size.
- Offline validation must prevent the request before submission and keep the
  draft intact.

### Responsive acceptance criteria

- At 1440px, the statement, splitter, language row, editor, and submit action
  fit without horizontal scrolling.
- At 390px, the source heading, language control, runtime status, editor,
  submit action, and recovery status fit within the viewport.
- The editor remains at least 16rem tall on mobile and uses the existing clamp
  on larger screens.
- No control relies on hover to reveal its accessible purpose.
- Light and dark themes use existing design tokens and preserve the original
  SQRTOJ logo.
- Default, compact, and super-compact density modes keep 44px-equivalent
  targets for interactive controls.

### Verification plan

1. Add a focused browser harness for language changes, file-only mode, source
   tools, empty-source validation, offline validation, fullscreen recovery, and
   no-JavaScript fallback.
2. Add a small template regression test for the source heading and guarded
   submission state without changing the submit contract.
3. Run the targeted solution and practice suites in Chromium and Firefox.
4. Run the full Django suite, container flake8, all four style bundles, and
   `git diff --check`.
5. Re-audit 1440px and 390px in both themes and at all density modes.

### Trade-offs

The editor remains server-rendered with Ace enhancement because replacing it
would risk source submission, contest widgets, and no-JavaScript behavior. The
new orientation and recovery cues therefore stay in the existing template and
token system rather than introducing a new client framework.
