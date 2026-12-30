# Review 57 — Task progress and recovery

## Finding

Background exports, rejudges and contest preparation shared the generic task form
surface. The current stage was technically announced, but running, completed and
failed states looked almost identical. A user could miss that a failed task had
finished and that the refresh action was only useful while work was active.

## Decision

The task page now exposes a small semantic state contract through
`data-task-state="active|success|failure"` and `aria-busy`. The shared surface uses
the existing verdict and danger tokens to make the state legible in both palettes.
The state remains text-first, so colour is supplementary and the page keeps its
safe Back/Home recovery action.

Active tasks retain the progress bar and refresh action. Completed and failed
tasks keep the stable result message and remove the active-only refresh control.
Connection loss continues to be announced by the existing retry status.

## Acceptance checks

- Active, success and failure states expose their state in the DOM.
- `aria-busy` is true only while the task is active.
- Progress, retry and error text retain their existing live-region semantics.
- The surface uses tokenized colours, a visible status border and no new asset.
- Task status regression tests cover progress, failure and success states.
