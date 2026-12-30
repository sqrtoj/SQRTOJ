# Review 55 — Organization directory density

## Finding

The organization directory used a horizontal flex layout inside the first table
cell. On wide screens, the enrollment status was pushed to the far edge of that
cell and visually read as an unlabeled table column. The row then had three
visible concepts while the header exposed only Name, Points, and Members.

## Decision

Keep the status in the organization-name cell and render it as a secondary line
under the name at every breakpoint. The primary name remains the only strong
link treatment. The status keeps the existing translated labels and does not
change filtering, sorting, or access behavior.

## Acceptance criteria

- Organization names and enrollment status form one readable two-line unit on
  desktop and mobile.
- The status never appears as an unlabeled visual column.
- The name remains the primary link and keeps a visible focus ring.
- Points and Members columns retain their existing sort and navigation links.
- Organization directory remains free of horizontal page overflow at 1440px and
  390px in light and dark themes.
