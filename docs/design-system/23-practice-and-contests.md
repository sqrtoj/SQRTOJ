# 23 — Practice and contest experience

This specification takes precedence over the visual treatments in 19 and 22.
Keep the Django routes, permissions, contest clock, scoring rules, translations
and the Warm Harvest and Summer preferences. The unit of success is a solver
who finds a suitable problem, submits once and knows what happened.

## 1. Diagnosis before implementation [0.7.3]

These are findings from the templates, routes and event handlers. They are
heuristic observations, not user study results.

| Priority | Evidence | Cost to the solver | Test for improvement |
| --- | --- | --- | --- |
| 1. Hierarchy | The home hero animates three totals from zero, stacks a second set of personal chips, then a carousel before the feed. | Announcements compete with changing numbers. | Open news or a contest directly. Keep Problems one navigation step away. |
| 2. Orientation | The shared header nests a clickable span inside a link. The mobile blog/events switch hides one column with inline styles. Pagination uses only chevrons. | Keyboard users can miss descendants. Resizing can leave a section hidden. | Skip to content, open children independently, return with Escape and identify the current page. Keep a single DOM reading order. |
| 3. Filtering and density | The problem list simulates Enter, posts on checkbox clicks and silently drops the point range on search. Separate cells repeat the same destination. | Draft filters disappear, focus resets and empty lists have no escape. | Apply the whole query once. Use native point bounds, keep existing sort and search branches, provide a real reset and keep the title readable at 390px. |
| 4. Commitment | Guest submit looks identical to signed-in submit. Some disabled actions are anchors. Quick submit opens a custom overlay. The upload input is hidden. | Sign-in, unavailable judges, quota and lost work become surprises. | Name the next step, associate errors with fields, preserve drafts during transient failures and require intent before leaving edited work or aborting. |
| 5. Trust | Status refreshes silently replace content, rows use tiny icons, and the error page simulates a segmentation fault with a history-only exit. | Stale data can look final. A deep link may leave the user stranded. | Distinguish waiting, disconnected and final states, expose recovery links and never replay a write automatically. |

### Screen inventory and hesitation points

The inventory groups URL variants with identical templates. The first seven
steps below cover the principal route. These additional paths share the same
navigation, typography, forms, feedback and table conventions.

| Surface | Decision or likely dead end | Route back or recovery |
| --- | --- | --- |
| Home, site navigation, language, account and organisation switch | Wrong scope, nested links, mobile menu over content | Preserve organisation URLs and language return path. Brand goes to the relevant home. Close on Escape, focus departure or outside click. |
| News, all posts, detail, user blogs, comments and revisions | Feed choice, long articles, sign-in to vote, no replies | Keep the selected feed and paging visible, allow opening the permalink. Keep moderation and pending tickets available. |
| Login, registration, activation, password reset/change, OAuth, 2FA, WebAuthn and scratch codes | Expired link, invalid field, second device, lost destination | Preserve the safe login return target and recovery forms. Explain the field error inline. Never expose private tokens in feedback. |
| Browse, suggest, tags, random, category, hot problems and organisation lists | No results, filters saved in session, private problem, unfamiliar abbreviations | Clear query in the current scope. Retain problem identifiers, points and editorial availability. Offer the index if a random choice is unavailable. |
| Statement, sample, PDF, editorial and clarifications | Spoiler, failed download, long maths/code, unavailable editorial | Keep statement and submit distinct. Scroll wide samples locally. Preserve permission gates and ticket links. |
| Editor, file-only language, resubmit, quick submit and floating window | Template overwrite, wrong extension, lost draft, zero attempts, closed contest | Keep the server’s selected language and limits. Give a full-page path, cancellation and visible feedback. |
| Live/personal/ranked submissions, verdict, source, diff, abort and rejudge | Frozen rankings, partial score, stale tests or destructive shortcut | Show status in words. Keep source and retry permission checks. Confirm destructive actions. Refresh the read view only. |
| Contest list, tags, calendar, detail, registration, code gate, join, spectate, virtual and leave | Opening a contest could appear to start the timer | Preserve server confirmation and distinguish register, start, spectate and continue. Retain exact dates and duration. |
| Contest tasks, announcements, clarifications, scoreboard variants, resolver and statistics | Missed update, hidden score, wide matrix | Keep the clock, contest return link and ranking permissions. Provide local keyboard scrolling for wide data. |
| Users, rankings, contributors, profile, activity, settings, exports | No matching handle, pending export, destructive account action | Preserve search, profile links, validation, confirmations and task progress. |
| Organisations, member lists, join/leave, applications, requests, moderation and usage | Wrong scope or pending request | Retain scoped navigation, decision labels and permission checks. |
| Authoring, import, clone, data, previews, tags, translations, contest management, similarity and bulk grading | Lost changes, unfinished job or irreversible batch action | Keep existing validation, unsaved-change guards, previews and server gates. Do not reissue a POST on reconnect. |
| Tickets, support, judge status, runtimes, statistics, flat pages, licences and magazine | No judges, no tickets, unreadable narrow table | Link back to the task or the relevant index. Expose states in text and keep dense technical data readable. |
| Missing, forbidden, server failure, background tasks and offline states | New tab with no history, uncertain write, retry loop | Provide stable links and diagnostic ID where available. Keep staff diagnostics restricted. Check submission history before retrying. |

## 2. Screen contract [0.7.7]

| Screen and purpose | Primary action | Secondary action | Decision and handoff |
| --- | --- | --- | --- |
| 1. Home — read announcements | Read news or switch to blogs | Open the contest schedule, find a member or use Problems in the header | Preserve the selected feed on page changes. During a contest prioritise returning to it. |
| 2. Problems — narrow the list | Apply search and filters | Clear, sort, paginate or choose random | Combine text, category, types, points and preferences. Result title opens 3. A reset must also defeat remembered filters. |
| 3. Problem — read constraints and samples | Submit solution | View submissions, PDF, editorial or clarification when allowed | Guest goes to 4 with a return path. Signed-in solver goes to 5. At the limit explain why submission is unavailable. |
| 4. Account — establish identity | Log in | Recover password or register | Preserve next and 2FA. Invalid credentials stay in the form. Do not retain a password locally. |
| 5. Submit — choose language and supply one solution | Submit solution | Load a file or return to statement | Switch between source and file according to the language. Prevent empty or double sends. No judge links to status. Respect the server quota. |
| 6. Submission — observe judging | Read verdict and first failed case | View source, return to problem, abort with confirmation if allowed | Queued and processing are provisional. Distinguish compilation errors, wrong answers, partial scores and accepted results. Retain pretest and privacy rules. |
| 7. Review — decide what to do next | Resubmit when allowed or choose another problem | Filter submission history | Keep problem, language and attempt identity clear. A lost connection is never a verdict. |
| 8. Contests — compare opportunities | Open contest details | Calendar, tags, search or rankings | Upcoming leads to registration when applicable. Current leads to join, continue or spectate. Past leads to results or virtual participation. |
| 9. Participation — enter deliberately | Confirm eligible action | Cancel or return to list | Preserve access code, restrictions and start-time notices. Active clock stays available through 3–7. |
| 10. Contest workspace — act under time pressure | Open problem or quick submit | Announcements, standings, full submit or leave | Dialog opens on a control, Escape closes, focus returns to opener. Do not discard a draft on a failed load. |

| Condition | Discovery and reading | Identity and submission | Live data and overlays |
| --- | --- | --- | --- |
| Empty | Differentiate no matches from no published items. Offer reset or a useful destination. | Name the missing input or the unavailable judge. | Avoid an empty carousel, fake ranking or invented score. |
| Loading | Render server data directly. Never animate totals or delay navigation. | Keep labels stable, guard repeated sends. | Use static, hidden-from-AT placeholders sized to the pending verdict or editor, with a separate status message. |
| Error | Keep the query and a reset path. Explain a missing page without crash theatre. | Place the message next to the invalid control and retain safe values. | Retain last confirmed data and provide a reload or full-page alternative. |
| Offline | Indicate connectivity without covering content. | Keep typed text in the live document. Never queue or replay a submission. | Distinguish loss of updates from failure of a solution. Resume reads or allow refresh. |
| Mid-flow exit | Browser Back restores navigable URLs. | Warn on unsent changes, allow intentional submit. No persistent source storage on shared machines. | Dismiss transient UI with Escape and return focus. Do not equate closing a panel with leaving a contest. |

## 3. Visual and interaction contract [0.7.3, 0.7.6, 0.7.9]

- Use five independent colours per theme. Canvas, surface, ink, action and
  error. Derive secondary text, separators, hover and selected backgrounds
  by mixing these colours. Existing component variable names are aliases.
  Preserve literal data in problem statements, syntax highlighting and
  user-provided images. Use text and symbols in addition to colour.
- Space in 4, 8, 12, 16, 24, 32, 48 and 64px steps. Use a centred reading
  frame, a wider data region than supporting rail and a single column on
  narrow screens. Use 16px phone gutters. Only genuinely wide data, code
  and maths scroll locally. No horizontal document scroll or clipped focus.
- Use locally served variable Bricolage Grotesque for reading, navigation and
  forms. Use 420 for body copy, 540 for navigation, 600 for links and 680 for titles.
  Preload Latin and add Vietnamese when the interface is in Vietnamese. Keep
  tabular figures for scores and monospace for source and identifiers. The
  reading scale is 13, 14, 16, 18, 22, 28 and 36px in rem. Use the same face
  at 36px for the site name on wide screens and 28px on phones. Body line height
  is 1.5, headings 1.2. Use 28px for the lead story and 22px for other titles.
- The original multicolour mark is the only logo. Keep its artwork intact in
  both modes. Use an ivory canvas and graphite ink with a vermilion action
  colour for Warm Harvest, reverse the luminance at night, and retain Summer's
  teal palette.
- Use space and type for sections. Keep a faint 1px gap marker between
  adjacent articles, aligned to the 72ch reading measure. Separate form surfaces
  and menus with borders. Reserve the only home card for the signed-in
  account. Group the feed, schedule and community on the canvas using
  headings and whitespace. Use 4px for controls, 8px for grouped surfaces
  and a restrained shadow only for open menus and dialogs. No gradients,
  glass, floating decoration or entrance motion.
- Each task group has one filled action. Links navigate, buttons act, labels
  name fields, headings name regions and tables retain header relationships.
  Hover adds an underline or tint. Pressed states deepen it. Current items
  have a marker and semantic state. Disabled actions use native disabled
  semantics and an explanation where the reason is not obvious.
- Keyboard focus uses a 3px solid ring with 2px clearance. Aim for 44px touch
  targets, including compact icon controls. Inline text links and native
  controls are exceptions. WCAG 2.1 target size 2.5.5 is AAA. Treat it as an
  additional design requirement alongside AA contrast of 4.5:1 for normal
  text, 3:1 for large text and 3:1 for meaningful control boundaries/focus.
- Associate field errors with their controls. Expose transient updates through
  a polite status region. Reserve alerts for failures. Avoid reading an entire
  changing table or countdown aloud. Honour reduced motion.

## 4. Home and community

1. Read. Give the full news or blog feed the main column. Show up to ten
   posts per page, with the complete author summary and a permalink, or
   the article itself when no summary is provided. Avoid forced expansion,
   line clamps and repeated sign-in prompts. Keep pins, dates, authors,
   comments and voting. Page links retain the selected feed. Order equal
   publication dates by id so stories do not duplicate on page changes.
2. Orient. Use one sticky navigation bar across pages. Keep the unchanged
   mark, configured links, light/dark switch, language and account controls
   in that order. Apply the switch immediately on this device, scoped to the
   signed-in account or guest. Restore the profile or system default by
   switching back. Respect explicit editor themes. Move
   trailing links into the menu only when necessary. Keep the site name,
   three linked totals and a GET problem search in the home content. Fit the
   totals in one row on phones. Drop the decorative banner. Use a
   five-minute cache for member, public problem and submission counts. Count
   submissions even when their IDs have gaps. Prioritise a configured site
   header or a running contest over the default masthead.
3. Navigate. The header links to Problems with search, filters and random
   selection. Keep practice tables and their queries off the home page.
   During participation lead with the contest name, end time, return action
   and permitted submission links. Preserve administrator-configured content.
4. Plan. Give the feed the remaining space beside an 18–19.5rem column.
   Use a 15rem column for problem actions. Signed-in visitors can reach their
   own rating and contribution rows, solved tasks, unfinished attempts and
   submissions above the schedule. Keep authoring and blog links in the account
   menu. Guests start at the schedule. Show up to four visible
   contests, keeping room for the next start. Calendar and archive links stay
   useful even on an empty schedule. Follow with handle lookup, rankings and
   permitted support requests. On phones put this column after the feed in
   DOM order. Expose schedule and handle shortcuts next to the feed switch.
   A participant already has a dedicated return path and submission links.
5. Recover. Keep the feed switch, post links and pagination server-rendered.
   With scripting, rankings have visible selection and arrow-key navigation.
   Without scripting, both lists are readable in sequence. Keep recent
   discussions in a native disclosure. Empty feeds link to the other feed.
6. Read an article. Keep its title, authors, date, body and discussion in
   one centred column. Provide a path to the originating feed or organisation
   and a link to comments when available. Put the date, author, visible
   comment count and score controls directly below each headline, including
   on collapsed profile and organisation posts. Use 28px chevrons inside
   44px targets. Guests return to the same post after signing in. Authors,
   muted accounts and new readers can see the score and the reason voting
   is disabled. Preserve the previous score if the request fails.

## Detail screens and recovery

| Screen | Critical information | Failure and exit behaviour |
| --- | --- | --- |
| Filtered problems | Show points and the same AC percentage on narrow and wide screens. Reserve 0% and 100% for exact values. | Reveal the invalid bound and preserve the query. Offer a single visible reset on an empty result. |
| Submission history | Put the verdict, score, attempt number, author and time together. Provide separate status and source links where permitted. | Keep the original row during a failed refresh. Never reveal restricted test data or an unearned full score. |
| Author comparison | Select two distinct submissions for the same problem. Label attempts, times and test results. | Make empty, single and invalid selections recoverable. Preserve the selected pair and server visibility checks. |
| Membership | Show whether a request is pending and whose decision is required. Make approval, rejection and leaving explicit. | Reopening a pending application returns to that application. Preserve the requested organisation scope and protect administrative decisions. |
| Site activity | Label the last successfully loaded range and timezone. Keep daily series in dated, paged tables. | Reject invalid dates inline. A failed response leaves the previous data visible and the form usable. |

## 5. Release checks

Build all four palettes. Check guest and authenticated sessions at 1440×900
and 390×844, including long Vietnamese names, empty searches and error states.
Tab forward and backward, activate with Enter and Space, dismiss with Escape,
leave the code editor by keyboard, and check the return target. Measure rendered
text, controls and focus contrast, document overflow, and target sizes. Test
filter reset, form validation, loading, failed reads and reconnection without a
production judge. Record any unverified surfaces separately from passing tests.
