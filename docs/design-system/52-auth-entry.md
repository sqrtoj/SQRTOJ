# Review 49 — Account entry orientation

## Diagnosis

The account shell is visually consistent and already preserves the original
SQRTOJ logo. The remaining risk is orientation across the complete account
journey rather than the basic sign-in form itself.

1. The desktop sign-in split is clear, but the brand panel does not explain
   what the user can do next when the form fails or when a wide account form is
   shown.
2. Registration, recovery, activation, password change, and two-factor screens
   share the shell while their actions and return links vary. A user can lose
   the expected route back to sign-in.
3. Validation messages must remain adjacent to their field and preserve focus
   after a rejected submit. The form must never rely on colour alone to explain
   the problem.
4. The compact mobile shell hides the brand copy and the wide shell changes
   structure at different breakpoints. Long translated labels and error text
   need a predictable single-column fallback.
5. The footer and navigation are useful escape routes, but they compete with a
   short account task on small or short viewports. The form should remain the
   first reading and focus region.

## Journey and state contract

1. **Sign in** — identify the account and submit credentials. The primary CTA
   is `Log in`. Secondary actions are password recovery, account creation, and
   the language/theme controls.
2. **Rejected credentials** — explain the failure in a visible alert, keep the
   entered username and return path, focus the first actionable invalid field,
   and retain the recovery route.
3. **Create account** — collect required identity and password fields first.
   Optional profile and organization choices stay discoverable without taking
   over the first screen. The primary CTA creates the account and the secondary
   CTA returns to sign-in.
4. **Recovery and activation** — show one clear next action after submission,
   with a stable return-to-sign-in link and no dead-end success screen.
5. **Security check** — two-factor and password screens keep the same shell,
   expose field errors inline, and provide an explicit cancel or profile route.

The shell must support these states.

- Empty forms show labels, required fields, and a usable submit target.
- Loading keeps the submit target in place and prevents duplicate submission
  without hiding the form context.
- Error states use text, `role="alert"`, `aria-invalid`, and
  `aria-describedby`. Focus stays visible and is restored to the invalid field.
- Offline or unavailable support links remain ordinary links and do not block
  the account form.
- A mid-flow exit retains the browser return path and gives the user a clear
  sign-in or cancel route.

## Copy and visual decisions

- Keep the original logo and the short `Modern Online Judge` brand line on the
  desktop entry panel.
- Remove decorative claims, badges, and duplicate instructions from account
  forms. Labels, errors, recovery, and the next action earn their space.
- Keep the existing token-driven dot texture. It is a restrained brand cue and
  avoids artwork or a gratuitous gradient.
- The desktop shell remains a two-column surface. At narrow or short widths it
  becomes one column with the logo above the form and no nested card border.
- The footer may remain available, but must not displace the form or create a
  focus order surprise on short screens.

## Acceptance criteria

- Login, registration, recovery, activation, password change, and two-factor
  pages use the same semantic account landmark and visible heading.
- Keyboard order is logo/skip navigation, form fields, recovery or secondary
  links, submit, then global escape routes. No focus trap is introduced.
- All actionable controls meet the 44px target and retain a visible focus ring
  in light, dark, Warm Harvest, Summer, compact, and super-compact modes.
- At 1440px and 390px there is no horizontal overflow. At short mobile heights
  the form remains visible without overlapping the footer.
- Regression tests cover shell markup, return links, invalid-field semantics,
  responsive dimensions, and the absence of console errors.
