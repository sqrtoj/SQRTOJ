# Review 31 — sign-in, registration and recovery

## Five findings before changes

1. The public header, sign-up button and form compete with a second set of
   account links. A bare column floats in a large desktop canvas.
2. The login fields repeat their labels in placeholder text. Password
   recovery is below the submit button and separated from the password.
3. On a 900px desktop screen, registration reaches language selection
   before the primary action is visible. Optional identity and team choices
   interrupt the path between email and password.
4. The provider row still identifies Google as Google+. An OAuth-only
   setup needs a complete path without showing an empty password form.
5. A visitor arriving from a reset link, a second factor prompt or an
   activation email needs a single next step. The recovery email uses
   another site's logo. A failed key request must leave code sign-in intact.

## Ten steps and recovery paths

| # | Screen and purpose | Primary action | Other path and failure behaviour |
| --- | --- | --- | --- |
| 1 | Login | Submit credentials | Keep the return destination, autofill, show password and password recovery. Preserve errors and support. |
| 2 | Social login | Choose an enabled provider | Use the same destinations and encoded return path. Hide the divider when there is no other method. Offer recovery if none is available. |
| 3 | Registration | Enter username, email and passwords | Put requirements at the first password. Preserve validation, terms and CAPTCHA. Keep credentials out of storage and clear rejected passwords. |
| 4 | Preferences | Check defaults or edit them | Keep required timezone and language accessible. Group optional name and organization fields. Expand on invalid or previously supplied values. Preserve newsletter choice, timezone lookup, offline fallback and map retry. |
| 5 | Registration result and activation | Follow activation or sign in | Offer support for invalid, expired or closed registration. Never echo the private token. |
| 6 | Social completion | Choose a username and create a profile | Reuse field order and local validation. Keep an incomplete profile editable on failure. |
| 7 | Reset request and delivery | Send the reset link | Return to login, keep success generic and avoid third-party email artwork. |
| 8 | Reset, change and completion | Set a password | Keep current and new autofill distinct. Provide a fresh request for expired links and a clear destination after success. |
| 9 | Two-factor login | Enter a valid app or scratch code or use the registered key | Preserve key-only mode, loading, cancellation, retry and code fallback. Keep the restricted navigation while verification is pending. |
| 10 | Enrol, update, remove or exit | Verify the new factor | Keep QR and manual code legible, one-time warnings and recovery codes intact. Cancel safely. Preserve unsaved profile warnings and block offline reposts. |

Reuse the [staff review's type, colour, spacing and state rules](33-staff-workspace.md).
Use one bounded form surface with consistent heading, field, action and
exit positions. Mobile uses the available width. Keep passwords and codes
in a single field each. Verify real and invalid forms, both themes, no
script, keyboard, autofill attributes and the locally compiled languages.
Use local fixtures for all writes. Do not exercise account changes on
the shared database.

## Second visual review

The running test site enables Google. A local form with no providers missed
the most common alternative path. I compared three desktop layouts at
1440px and the single column at 390px. A floating form left too much
empty canvas, the name repeated the heading, the password focus ring
looked like an error, the Google button had no verb and the sign-up link
competed with the header. The sign-in and sign-up forms now share one
surface. The original mark sits on a flat dot grid alongside the form at
desktop widths. Narrow screens and enlarged text move to a single column.
Keep the mark above sign-in, remove the extra mark on longer registration
forms and prioritise form fields on short screens.

Use a 36px heading, 48px controls and a single high-contrast outline on
field focus. Keep the recovery link by the password, a distinct primary
submit and a named action for each enabled provider. Retain the existing
navigation, redirects, autofill and enter key. Keep password errors and
rate limits inside the form. Check the single provider, multiple providers,
a disabled password form and no providers. Recheck password masking when
leaving the page and the staff login with the same keyboard and touch rules.
