# Review 45 — authenticated security surfaces

## Five findings before changes

1. Two-factor sign-in, authenticator setup, authenticator removal and password
   change still rendered outside the branded account-entry shell. The visual
   context changed at the most sensitive point in the account journey.
2. The security settings column presented account links, authenticator controls,
   scratch codes and security keys as one continuous list. Users had to infer
   which controls changed sign-in protection and which only changed profile data.
3. The recovery path after a failed security-key attempt was technically
   available, but the reload and fallback controls had no shared visual order.
4. The password-change completion screen returned to a single generic link and
   did not make the profile security area the obvious next step.
5. Mobile settings kept the same long vertical sequence without a clear section
   boundary, making it easy to miss the save action or mistake a destructive
   security action for a profile action.

## Journey and decisions

1. Open profile settings. The purpose is to review preferences and account
   protection in one place. The primary action is `Update profile`, and the
   secondary actions are password, authenticator and security-key links.
2. Change the password. The primary action is `Change Password`. The secondary
   action returns to profile settings. A compromised-password warning keeps the
   logout action visible.
3. Complete the password change. The primary action returns to profile settings
   so the user can verify protection. The page still keeps the normal account
   navigation available.
4. Enable or refresh an authenticator. The QR code and manual key are the setup
   step. The primary action confirms the six-digit code. Cancel returns to the
   account panel without changing the profile.
5. Disable an authenticator. The primary action is the destructive confirmation.
   Cancel returns to the account panel. Invalid or expired codes remain inline.
6. Complete two-factor sign-in. The primary action is the available credential
   method. A security key can be retried, cancelled, or replaced by a TOTP or
   scratch code when one is available.

Empty, loading, offline and error states keep the same shell. A missing key list
  shows the add-key action. WebAuthn loading and offline feedback stay in the
  existing live status region. A failed verification keeps the fallback visible.
Leaving a setup page uses the existing draft guard and never changes the
authentication state until the form succeeds.

## Scope and acceptance criteria

- Use the original SQRTOJ logo and the existing account-entry tokens.
- Apply the shell to all authenticated account-security entry screens.
- Give the profile security column one semantic `Account security` region with
  visible subsection boundaries.
- Keep all endpoint names, CSRF handling, WebAuthn behavior, and authentication
  policy unchanged.
- Preserve default, compact and super-compact density modes, light/dark themes,
  Warm Harvest and Summer palettes, keyboard focus, and 44px-equivalent targets.
- Verify server-rendered account tests, style builds, and the authenticated
  security routes at desktop and mobile widths.
