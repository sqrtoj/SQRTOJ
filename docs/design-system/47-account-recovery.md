# Review 44 — account recovery and return paths

## Diagnosis before changes

The current sign-in and registration screens already share a clear two-column
entry surface. The recovery and account-result screens still use a different
shell. A fresh browser audit on the QA site at 1440px and 390px found five
problems.

1. Password reset opens as a centred card without the SQRTOJ mark. A user who
   arrived from an email has to trust the URL and page title to know where they
   are.
2. Reset sent, activation, registration and logout results have no shared
   visual state. The next action moves between the card body and the footer,
   which makes the safe exit hard to scan.
3. Invalid activation and expired reset links have a single action but no
   account identity or recovery context near it. The page can feel like a dead
   end even though a valid path exists.
4. The account entry surface and the recovery card use different widths and
   vertical rhythm. Switching between them causes a visible layout jump.
5. The mobile layout is technically within the viewport, but status pages use
   the same generic page spacing as forms. The logo and next action should be
   first-class content when a visitor has no authenticated navigation.

## Journey and fixes

| # | Screen and purpose | Primary action | Secondary action and recovery |
| --- | --- | --- | --- |
| 1 | Request a reset link | Submit the email form | Return to sign in. Keep the response generic and preserve native validation. |
| 2 | Reset email sent | Check the inbox and spam folder | Return to sign in. Never expose whether an address exists. |
| 3 | Choose a new password | Submit two distinct new-password fields | Request a fresh link when expired. Keep errors attached to the affected field. |
| 4 | Activation result | Create an account or sign in | Keep invalid and expired links local to the account flow. |
| 5 | Account completion | Continue to sign in | Keep support reachable without adding a decorative panel. |

Every unauthenticated recovery and registration result now uses the same
bounded entry surface as sign-in. The original logo remains unchanged. The
surface keeps the existing 4/8/12/16/24/32/48/64 spacing scale, Bricolage
Grotesque, token colours and 44px targets. No authentication policy, redirect,
CSRF behavior or email content changes.

## Acceptance and verification

- 1440px and 390px render without horizontal overflow in Chromium and Firefox.
- The logo, heading, message and next action remain in a predictable reading
  order with keyboard-only navigation.
- Existing form errors, password visibility and guarded submits remain intact.
- Light and dark themes keep the same structure and use only existing tokens.
- No account write is performed in browser QA. Django tests use the isolated
  test database.
