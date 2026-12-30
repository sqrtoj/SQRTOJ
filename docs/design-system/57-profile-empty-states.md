# Review 54 — Profile empty states

## Audit finding

An unrated profile with no visible submissions rendered only a subdued `0 submissions`
label. The activity script then hid its whole section, leaving a large blank region
with no next step. A new visitor could not tell whether the profile was empty, still
loading, or restricted by permissions.

## Decision

Use a single low-emphasis empty state in the existing profile flow. It explains the
state in one sentence and provides one primary path to the problem catalogue. The
state is server-rendered, so it remains useful with JavaScript disabled and does not
add a loading dependency or a decorative card grid.

## Acceptance criteria

- Profiles with no visible submissions show `No submissions yet` and one `Browse problems` link.
- Profiles with activity keep the existing list/calendar controls unchanged.
- The empty state uses existing surface, border, spacing, type, and focus tokens.
- At 390px the copy and CTA stack without horizontal overflow.
- The Django profile activity test covers the empty state and the problem-list destination.
