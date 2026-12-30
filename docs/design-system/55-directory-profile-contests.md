# Review 52 — Directory, profile, and contest discovery

## Scope

This review covers the public member leaderboard, a member profile, profile
settings, contest list and calendar discovery at 1440px and 390px in light and
dark themes. It focuses on orientation, repeated actions, keyboard reachability,
empty and filtered states, and recovery back to the parent list.

## Audit findings

1. `/rankings/` is not a valid standalone route in SQRTOJ. The public member
   leaderboard is `/users/`, while `/rankings/<ranking>/` is reserved for a
   combined contest ranking. Navigation and QA must use the route that matches
   the screen name so a dead 404 page is not mistaken for a ranking-layout bug.
2. Valid directory, profile, settings, submission-history, and contest routes
   returned 200 in Chromium and Firefox at both target widths, with no page
   overflow or application console errors. A previous audit's 404 console
   messages were not reproducible when response URLs and resource types were
   captured. The app's favicon redirect is expected and resolves to the static
   icon.
3. Contest list rows repeat actions such as `Virtual join`, `Join`, and `Log in
   to participate`. The visible contest title sits in the same row, but the
   controls have identical accessible names. A keyboard or screen-reader user
   navigating the action controls cannot identify which contest will be joined.
4. Profile activity offers a useful list/calendar choice, date range, date
   lookup, and keyboard-friendly calendar cells. The list-to-submissions date
   link and the calendar selection both preserve the selected date. Empty
   activity hides the activity controls and retains the profile shell, which is
   an appropriate no-data state.
5. Filtered contest results keep the search field and provide a `Reset` link.
   The calendar view keeps a month agenda and a return path to the contest list.
   These recovery actions should remain available when no matches or no events
   are present.

## Primary journeys

1. **Find a member** — open `/users/`, search a handle, inspect the highlighted
   row, and open the profile. The primary CTA is `Find`. Secondary actions are
   `My rank`, sorting, and the contributor or organization tabs.
2. **Understand a profile** — scan rating, solved count, points, contribution,
   and activity. The primary CTA is `View submissions`. Secondary actions are
   `Active days`, `Calendar`, `Choose date`, and profile tabs.
3. **Edit profile safely** — enter profile settings, jump to a section, change
   preferences or public information, and save. The primary CTA is `Update
   profile`. Secondary actions are account security links. Unsaved changes keep
   the existing draft guard.
4. **Choose a contest** — search or sort the contest list, open a contest, or
   join virtually. The primary CTA is the contest title or the row's labelled
   participation action. Secondary actions are `Add to calendar`, rankings,
   and the list/calendar switch.

## Decision branches and edge cases

- A missing member shows search feedback and keeps the input focused for a
  corrected handle. An offline search exposes the existing reconnect message.
- A profile with no activity hides the activity controls and leaves the profile
  navigation usable. A date lookup routes to that user's filtered submissions.
- A contest search with no matches keeps the query and exposes `Reset`. A month
  with no events shows an empty message and a link back to all contests.
- Private, registration-closed, virtual, and active contests retain their
  existing permission and participation branches. Only the accessible name of
  repeated action controls changes.
- Mid-flow exit from a filter, calendar agenda, or profile activity view returns
  to the relevant parent route without changing contest or profile permissions.

## Implementation contract

- Add the contest name to the accessible name of participation controls while
  preserving their visible labels, POST actions, CSRF tokens, and warning hooks.
- Keep the existing calendar-link accessible names, search feedback, profile
  activity history state, and density/theme persistence unchanged.
- Use the existing tokenized styles and semantic links, forms, buttons, lists,
  tables, and landmarks. No new color, layout framework, or client-side state
  store is needed.

## Responsive and accessibility acceptance

- Chromium and Firefox pass at 1440×900 and 390×844 in light and dark themes.
- Each repeated participation control has a unique accessible name containing
  its contest name.
- Search, tabs, sort links, activity controls, calendar links, and reset actions
  remain keyboard reachable with visible focus.
- No horizontal overflow occurs on the directory, profile, settings, contest
  list, or calendar routes.
- Empty, loading, offline, permission, and no-match states preserve a clear
  recovery action where the underlying route supports one.
