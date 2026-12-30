# Review 47 — Contest standings, freeze states and resolver

## Diagnosis

The contest surfaces have strong information coverage, but the state model is
harder to read than it needs to be when a user moves between rankings,
submissions, statistics and the resolver.

### Five biggest hierarchy, density, friction and trust problems

1. **Frozen is visually secondary.** The frozen warning is a paragraph beside
   other notices. It does not establish that the table is a published snapshot
   or explain which results are withheld.
2. **Pending and Frozen share visual language.** Pending belongs to a
   submission verdict. Frozen belongs to scoreboard publication. Similar icons
   and progress colours make the two states easy to confuse.
3. **The standings toolbar has too many equal-weight controls.** Participant
   search, display options, CSV, refresh, organization filters and horizontal
   navigation compete for the same row and wrap unpredictably on small screens.
4. **Wide-board navigation lacks orientation.** The pinned identity columns
   work, but the slider has no useful range label. A user cannot tell which
   problem columns are currently visible without inspecting the board.
5. **State vocabulary drifts across contest screens.** Rankings use `Pending`,
   the statistics key says `Awaiting verdict`, and the resolver presents
   `Frozen`. The same outcome should have one plain-language vocabulary with a
   separate explanation for the freeze.

### Screens and steps where users can get lost or hesitate

- **Contest tabs.** A user can move from Info to Rankings, Submissions,
  Official Rankings or Statistics without knowing which view is live, official,
  virtual, frozen or restricted.
- **Rankings search.** A participant can be hidden by an organization filter,
  but the recovery action is visually separated from the search field.
- **Rankings display options.** The details control combines personal data,
  virtual participation, notifications and organization filtering. Users may
  hesitate before changing a preference that affects the table globally.
- **Frozen rankings.** A user sees a valid-looking table and may assume it is
  current. Refresh and update controls do not make the snapshot boundary clear.
- **Wide standings.** On mobile, the user can scroll to a later problem column
  and lose the relationship between the pinned user and the visible problems.
- **Statistics.** A user must open the verdict key to understand Pending,
  Other and error groups. Count links do not make it obvious that they open a
  filtered submission list.
- **Resolver loading and recovery.** Offline, denied, changed and incomplete
  payloads have recovery controls, but their meaning is easy to miss while the
  board is loading.
- **Resolver completion.** The final state removes the freeze cue and leaves
  the user to infer that the replay is complete. There is no clear return path
  to the final rankings.
- **Mid-flow exit.** Leaving a resolver replay or switching contest tabs loses
  the operator's place without an explicit, lightweight return affordance.

## Primary journey and decisions

1. **Contest overview**. Establish contest timing, format and available views.
   The primary CTA is `Rankings`. Secondary CTAs are `Problems` and
   `Submissions`. If the contest is private, ended, virtual or results-hidden,
   show that state beside the relevant CTA.
2. **Rankings**. Compare participants and problem outcomes. The primary CTA is
   participant search. Secondary actions are display options, CSV export and
   refresh when live. A frozen board keeps search and export available while
   explaining that the data is a snapshot.
3. **Participant focus**. Keep the selected row in view and expose the
   participant's current rank. If an organization filter hides it, offer
   `Clear filter and find`. If the participant is absent, keep the search value
   and provide a retry path.
4. **Submission list**. Inspect the submissions behind a row or statistic.
   The primary CTA is opening a submission or filtered list. Secondary actions
   are changing filters and returning to the originating contest view. Pending
   is the only user-facing label for queued, processing and grading states.
5. **Statistics**. Compare problems and languages. The primary CTA is a count
   link that opens the corresponding filtered submissions. Secondary actions
   are switching problem/language sections and opening the verdict key. The
   key explains Pending as “not judged yet” and Frozen as a scoreboard
   publication state, when relevant.
6. **Resolver**. Reveal frozen results in a controlled replay. The primary CTA
   is `Reveal`, with `Play` as the continuous path. Secondary actions are
   previous, restart, speed and return to rankings. If the payload is offline,
   denied, changed or incomplete, preserve the board and expose a single clear
   recovery action.
7. **Final resolver state**. Confirm that all results are revealed and offer
   `View final rankings`. Keep the legend and last-result context available.

### Edge cases

- **Empty**. Use one concise explanation and one exit CTA. Do not render an
  empty wide table or a disabled control cluster.
- **Loading**. Preserve the real table geometry with skeleton rows. Announce
  loading through the existing status region and keep the recovery action out
  of the tab order until it is needed.
- **Error**. Keep the last valid standings or resolver board visible. Pair the
  error with `Try again`, `Reload`, or `Open contest` according to the failure.
- **Offline**. State that the last available snapshot remains visible and
  retry automatically when the connection returns.
- **Mid-flow exit**. Links to rankings and contest overview remain available.
  Resolver replay state is not persisted and the user is not blocked by a
  confirmation dialog.
- **Restricted results**. Explain whether results are hidden by contest policy,
  virtual participation or the active freeze. Never imply that a valid-looking
  score is final when it is not.

## Copy and content decisions

- Keep the contest name, active tab, primary CTA, state notice, search,
  essential controls, table, legend and recovery action.
- Remove duplicated “live” or “official” labels when the active tab already
  establishes the context.
- Replace `Awaiting verdict` with the established `Pending` label.
- Use `Frozen` for the scoreboard state and explain it once as “results from
  the last N minutes are hidden until the contest ends”.
- Keep CSV as an icon plus a short label on wide screens and `CSV` on narrow
  screens.
- Keep the legend compact and explanatory. It should describe only states that
  are present in the current table.

## Visual and interaction contract

### Hierarchy

- Group the standings toolbar into participant search, board actions and
  navigation. The search remains first. Board actions wrap as one group.
- Render the frozen notice as a semantic status region with a lock icon,
  prominent label and supporting sentence.
- Add a live range label to horizontal navigation, such as
  `Problems 1–4 of 12`, updated from the existing table measurements.
- Keep the identity columns pinned and visually separated with the existing
  token-based rule. Do not change ranking calculations or column order.
- Give statistics and resolver state messages the same surface, spacing and
  focus treatment as ranking notices.

### States

- Hover changes text or surface using existing tokens.
- Active controls use the pressed accent token.
- Disabled controls retain their layout and expose a visible disabled state.
- Focus rings remain visible on links, buttons, summary elements, range inputs,
  table links and recovery actions.
- Pending uses the existing progress tokens. Frozen uses the lock/status
  treatment and is never represented as a submission verdict.
- Skeletons match the rank, participant, score and problem-cell geometry.

### Responsive behavior

- At 1440px, search, board actions, refresh and navigation form two readable
  groups without excess whitespace.
- At 390px, search stays full-width, actions wrap beneath it, and the range
  label remains readable beside the previous/next controls.
- The standings table remains horizontally scrollable without page overflow.
- Resolver controls remain reachable at 390px and on short landscape screens.

## Verification criteria

- Ranking, statistics and resolver routes return meaningful content with no
  console or page errors.
- Frozen, Pending, restricted, empty, loading, offline and recovery states are
  understandable from visible text and semantic status attributes.
- The same Pending vocabulary appears in ranking, submission and statistics
  surfaces.
- Keyboard navigation reaches search, options, export, refresh, scroll range,
  table links and resolver controls with visible focus and no trap.
- No clickable non-semantic divs are introduced.
- WCAG 2.1 AA contrast and 44px-equivalent interactive targets remain intact.
- Responsive audits pass at 1440px and 390px in light/dark themes and default,
  compact and super-compact density modes.
- Existing contest tests, resolver browser tests, CSV behavior, polling, live
  updates, permissions, organization filters and resolver payload validation
  continue to pass unchanged.
