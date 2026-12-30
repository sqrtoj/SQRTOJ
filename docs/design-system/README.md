# SQRTOJ Modern Competitive-Programming Design System

For the current user journey, component decisions and acceptance checklist, start
with [23 — Practice and contest experience](23-practice-and-contests.md).
Follow [24 — UX review cycles](24-ux-review-cycles.md) for the active work,
acceptance criteria and findings from each follow-up audit.
The staff workspace has its own [administration journey and checks](25-administration.md).
See [Review 23](26-secondary-screens.md) for the cross-page appearance audit,
journeys and acceptance criteria for secondary screens.
[Review 24](27-daily-practice.md) covers daily practice, submission results,
competition planning, standings and activity history.
[Review 25](28-solving-and-teams.md) covers runtime limits, editorial actions,
round navigation, mobile rankings and finding an organization.
[Review 26](29-personal-practice.md) covers saving a problem, returning
to an attempt and resuming an eligible solution.
[Review 27](30-support-workspace.md) covers finding a support ticket,
reading its messages and separating replies from record maintenance.
[Review 28](31-source-navigation.md) covers finding code, correcting
identifiers and navigating to a compiler location in each submit form.
[Review 29](32-ranking-navigation.md) covers finding people, moving between
rankings and reading long tables.
[Review 30](33-staff-workspace.md) covers the full administration layout,
contextual actions, staff form navigation and the shared icon set.
[Review 31](34-account-entry.md) covers sign-in, registration, recovery
and two-factor authentication.
[Review 32](35-density.md) covers density selection on public and staff screens,
including Super Compact and touch targets.
[Review 33](36-contest-readability.md) covers reading a 12-task contest,
submission times, and corrections from the test site.
[Review 34](37-resolver-and-results.md) covers operating an ICPC reveal,
reading resource measurements and keeping feed controls available after a release.
[Review 35](38-live-submissions.md) covers following a run, reading a busy
submission list and recovering a filtered view after a connection gap.
[Review 36](39-testcase-reports.md) covers investigating individual failures,
copying judge feedback and recovering an interrupted result.
[Review 37](40-compiler-navigation.md) covers opening compiler diagnostics
in the source reader and correcting code in a resubmission.
[Review 38](41-contest-statistics.md) covers comparing problems and languages
and opening the submissions behind a contest statistic.
[Review 39](42-problem-navigation.md) covers following a filtered list through
statements, saved problems and the solution editor.
[Review 40](43-statement-examples.md) covers finding and copying examples
in the statement, solution editor and contest booklet.
[Review 41](44-wide-standings.md) covers pending cells and moving across
wide contest standings.
[Review 42](45-submission-navigation.md) covers returning from a report,
source or comparison to the original submission and applied filters.
[Review 43](46-read-results.md) covers verdicts, the results pie, contest terms,
long handles and the statement rail.
[Review 44](47-account-recovery.md) covers consistent identity and return paths
for password recovery, activation and account result screens.
[Review 45](48-security-settings.md) covers the authenticated password and
two-factor security surfaces, fallback paths and mobile account settings.
[Review 46](49-submission-list.md) covers submission-list hierarchy, pending
status language, proportional result statistics and long problem identifiers.
[Review 47](50-contest-standings.md) covers contest standings, frozen and pending
state comprehension, wide-board orientation, contest statistics and resolver
recovery.
[Review 48](51-problem-discovery.md) covers direct problem-search recovery,
accessible result orientation and list triage.
[Review 49](52-auth-entry.md) covers account-entry orientation, validation,
 return paths and responsive authentication states.
[Review 50](53-problem-editor.md) covers problem statement orientation, source
 editor states, runtime limits, validation, recovery and responsive submission.
[Review 51](54-submission-details.md) covers submission history, detail reports,
 pending-state vocabulary, testcase feedback, source navigation and recovery.
[Review 52](55-directory-profile-contests.md) covers member discovery, profile
 activity, profile settings, contest list and calendar recovery, and unique
 accessible names for repeated contest actions.
[Review 53](56-admin-navigation-and-forms.md) covers administration navigation,
 change-list table recovery, form section navigation, and safe save controls.
[Review 54](57-profile-empty-states.md) covers the no-submission profile state and
its direct path back to problem discovery.
[Review 55](58-organization-directory-density.md) covers the organization directory
status hierarchy and prevents enrollment state from reading as an unlabeled column.
[Review 56](59-newsfeed-anchor-focus.md) covers the Newsfeed/Blogs programmatic
anchor and keeps its focus treatment separate from interactive descendant focus.
[Review 57](60-task-progress-recovery.md) covers task progress states, retry
feedback and safe recovery after background work completes or fails.
[Review 58](61-content-and-table-polish.md) covers shared empty states, the
shop flat-page rhythm, long-table headers and long-handle behavior.
[Review 59](62-pending-and-frozen.md) separates live judging from contest-frozen
results in standings and the resolver.
Earlier proposals document the evolution of the site.

This directory contains the specification, requirements, technical design, and
task breakdown for the **Modern Competitive-Programming (MCP)** UI overhaul of
SQRTOJ.

The goal is a clean, content-dense, token-driven flat design that keeps the
information density a judge needs (scoreboards, submission tables, verdicts,
problem lists) while modernizing the look, unifying the color system, and making
dark mode a first-class, instantly switchable feature.

## Reading order

| # | Document | What it covers |
|---|----------|----------------|
| 1 | [`01-vision-and-principles.md`](01-vision-and-principles.md) | The design philosophy, target users, and the principles every decision is measured against. |
| 2 | [`02-requirements.md`](02-requirements.md) | Functional and non-functional requirements, scope, and acceptance criteria. |
| 3 | [`03-design-tokens.md`](03-design-tokens.md) | The token layer: color scales, typography, spacing, radius, elevation, motion. The single source of visual truth. |
| 4 | [`04-technical-design.md`](04-technical-design.md) | How the system is implemented in the existing SCSS + `django_jinja` + `django_compressor` pipeline, theming architecture, and migration strategy. |
| 5 | [`05-component-specs.md`](05-component-specs.md) | Per-component visual and behavioral specs (navbar, buttons, tables, badges, forms, etc.). |
| 6 | [`06-implementation-roadmap.md`](06-implementation-roadmap.md) | Phased, checkbox task list with dependencies and estimates. |
| 7 | [`07-accessibility.md`](07-accessibility.md) | Contrast, focus, motion, and semantics requirements plus a verification checklist. |
| 8 | [`08-autumn-theme.md`](08-autumn-theme.md) | The "Warm Harvest" autumn palette (light + dark) mapped onto the token layer, plus the custom artwork asset manifest. |
| 9 | [`09-testing-and-validation.md`](09-testing-and-validation.md) | The build/lint/test gates and the per-phase manual visual QA, contrast, and cross-browser checklists that must pass before a phase ships. |
| 10 | [`10-modern-ui-overhaul.md`](10-modern-ui-overhaul.md) | Page-level modern redesign spec: home hero, auth pages, flatpage (shop/about) cards, and the judge status page as cards. |

## Current state (baseline)

Grounded in the repository as of this writing:

- **Styles** live in `resources/*.scss`, aggregated by `resources/style.scss`, and
  built into `style.css` (light) and `dark/style.css` (dark) by `make_style.sh`.
- **Theme values** are duplicated across `resources/vars-default.scss` (light) and
  `resources/vars-dark.scss` (dark), with shared tokens in
  `resources/vars-common.scss`. Both `@forward "vars-common"`.
- **Theme selection** is driven by `Profile.site_theme` (`auto` / `light` / `dark`,
  see `judge/models/choices.py`), surfaced to templates by
  `judge.template_context.site_theme`, and mapped to files via
  `DMOJ_THEME_CSS` in `dmoj/settings.py`. `templates/base.html` links the light
  and/or dark stylesheet, currently gated behind the `judge.test_site` permission.
- **Brand color** is a hardcoded green (`#045c20`) in `resources/navbar.scss`; the
  navigation bar background is set inline in `templates/base.html` (`#231F20`).
- **Link palette** is a separate blue scale, unrelated to the green brand color.
- **Typography** relies on system fonts (`Segoe UI`, `Lucida Grande`, `Arial`) with
  `Source Sans Pro` for the navbar; monospace uses a long fallback stack in
  `resources/vars-common.scss`.
- **Blog** already has a modern, well-considered token set (`$color_blog_*` in the
  `vars-*.scss` files) that is siloed to that feature. The MCP system generalizes
  that direction to the whole site.

## Non-goals

- No markup rewrite of every template in one pass. The rollout is incremental and
  ships value at each phase.
- No new frontend framework (no React/Vue/build-tool swap). We stay on
  server-rendered templates + SCSS + `django_compressor`.
- No change to the judging, contest, or submission *logic*. This is presentation
  only.
- No visual trend that harms readability (glassmorphism, neumorphism) — see
  `01-vision-and-principles.md`.

## How to contribute to this effort

Follow the conventions in the repository root `AGENTS.md`: match existing
DMOJ/VNOJ patterns, keep changes minimal and focused, run `flake8` for Python and
`npm run format:check` for websocket JS, and build styles with `./make_style.sh`
before finishing frontend work.
