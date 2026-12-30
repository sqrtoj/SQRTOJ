# Review 59 — Pending and Frozen standings states

## Finding

The standings used the same `pending` class and blue treatment for two different
conditions. A submission still in the judge queue and a result hidden by an
ICPC-style freeze therefore looked identical. The ranking notice explained the
freeze at page level, but a reader could not identify the state of an individual
cell from the board or its accessible name.

## Decision

- `Pending` means that judging is still in progress. It uses the blue progress
  token and remains the live-update state exposed through
  `data-submission-result`.
- `Frozen` means that a contest result is intentionally withheld. It uses a
  neutral lock treatment, receives a `frozen` class, and exposes `Frozen` in
  the link title and accessible text. This keeps it separate from verdict
  colours and from the live Pending state.
- A frozen board shows both keys in its legend. A live board shows the Pending
  key and adds Frozen only while the freeze is active.
- The resolver keeps Frozen as its existing public label and uses the same blue
  state token, so the board and reveal screen agree.

## Acceptance checks

- ICPC, VNOJ, and IOI cells keep their existing links, live refresh attributes,
  score calculations, and responsive table behavior.
- A queued submission continues to use `pending` and remains discoverable by
  the live ranking script.
- A hidden frozen result uses `frozen`, does not expose the post-freeze time or
  attempts, and is announced as Frozen to assistive technology.
- The legend is present for public non-official rankings and remains compact at
  390px.
- Light and dark palettes use tokenized contrast-safe colors.
