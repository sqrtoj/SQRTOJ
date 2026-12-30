# Review 56 — Newsfeed anchor focus

## Finding

The Newsfeed/Blogs feed uses `#blog-container` as a programmatic target when a
tab or a mobile feed jump changes the visible section. The container has
`tabindex="-1"`, so browsers may treat the resulting focus as keyboard-visible
focus. The global focus rule then outlined the entire feed, which looked like
an error boundary around otherwise healthy content.

## Decision

Suppress the focus ring only on the non-interactive feed container. Keep the
global focus treatment on every link, button, input, and other interactive
descendant so keyboard users retain a clear position indicator.

## Acceptance criteria

- Activating the Newsfeed/Blogs jump focuses the feed without outlining the
  entire container.
- Links and controls inside the feed retain a visible focus ring.
- The behavior is consistent in Chromium and Firefox, in light and dark themes,
  at 1440px and 390px.
- The feed remains free of console errors and horizontal overflow.
