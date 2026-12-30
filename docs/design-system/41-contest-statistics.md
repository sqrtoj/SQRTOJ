# Review 38 — contest statistics

## Diagnosis before editing

The public test site and an isolated 12-problem round illustrate different
parts of the same journey. Priorities follow the risk of a misleading count
and the work required to verify it. They do not assume usage analytics.

1. **Verdicts.** Range sums shows 3 AC, 60% and no compile errors.
   Its five runs are a full AC, a partial AC, a 50-point WA, a CE without a
   stored result and an ongoing rejudge retaining its previous AC. The
   submission list already identifies them separately.
2. **Scope.** Statistics start at the contest opening instant. A test with
   submissions one second before, at and one second after the start returned
   two here and three in the contest feed. Historical feed links must keep
   working, including pre-contest attempts.
3. **Hierarchy.** The first heading repeats the active tab. A reader must
   add up six problem totals to find the 218 attempts in round 047. Neither
   table exposes a contest total. Problem labels and translated titles are
   missing. A long repeated prefix makes the distinguishing word hard to find.
4. **Density.** At 390px the problem table extends 148px past the available
   width on round 047 and 183px in the local round. Pending is off screen.
   The separate language breakdown starts below 1,100px on the local page.
5. **Dead ends.** Neither table has any links. A contestant must recreate
   filters manually. Looking up AC with an old shared filter also includes
   PA. A reader cannot distinguish a missing result from a queue entry or
   check which errors make up ERR.

## Journey and ten priorities

| # | Screen and purpose | Primary action | Secondary path and edge cases |
| --- | --- | --- | --- |
| 1 | Contest navigation | Open Statistics from the current contest. | Keep the contest name and current tab. Retain existing eligibility for hidden, private and frozen contests and direct requests. |
| 2 | Overview | Read all submissions since the start and the exact AC rate. | Include pending and later virtual attempts in the denominator. Include historical attempts in the total without exposing a removed problem name. Show a clear return to the contest when empty. |
| 3 | Problem table | Match a translated title and its original label to the standings. | Link only to available statements. Keep unattempted tasks, with a dash for an undefined rate and 0% for attempts without AC. |
| 4 | Comparison | Sort by problem order, total, AC rate or pending count. | Keep labels stable, leave undefined rates last in either direction and retain a URL that works with Back and without scripts. |
| 5 | Verdict breakdown | Separate AC, PA, WA, CE, TLE, errors, short circuits and pending work. | Use the same displayed outcome as the submission list. Keep a partially scored WA under WA. Count unclassified results once. Provide an explanation of grouped verdicts. |
| 6 | Narrow screen | Read names, rates, totals and pending work without panning. | Reflow counts with visible labels. Avoid repeating empty secondary outcomes. Support long names, large text and keyboard focus without nested scrolling. |
| 7 | Language comparison | Jump directly to the language table and compare the same verdicts. | Order by volume with deterministic ties. Jump back to the problem table. A round with only historical runs still has language statistics. |
| 8 | Filtered history | Follow a nonzero count to the matching contest, problem or language and verdict. | Use AC_ONLY for full credit. Link ERR to its component statuses. Keep zero values as text. Changes during navigation can leave a valid empty list. |
| 9 | Refine results | Add a handle or day, switch to Mine, follow live updates or page through results. | Show and remove the start boundary explicitly. Carry it into ranked selection and any staff review. Retain existing permissions and confirmation. Never queue work on GET. |
| 10 | Return and recovery | Return to the original comparison or clear the filter. | Keep the existing list during live refresh and offline recovery. The statistics page is server-rendered, with no polling, speculative requests or simulated loader. Native navigation and a reload recover a failed read. |

## Presentation and acceptance

Keep the two tables on the canvas with one emphasized total row. Use the
existing five palette inputs, local Bricolage Grotesque and Font Awesome.
Use tabular figures, a shared scale for rate meters, 13/14px table text,
16px body, 18/22px section emphasis and the 28/36px title scale. Use
4/8/12/16/24/32/48/64px spacing. Keep visible focus and press feedback,
44px touch targets and the existing fine-pointer density exception.
Provide names for numeric links that include the count, row and verdict.

Test boundaries and exact links on an isolated MySQL database, including
old results during rejudging, unknown states, changed access, pagination
and staff review. Check that query count does not increase per row. Verify
English and Vietnamese, both palettes and modes, all three densities, long
titles, keyboard, no scripts, 200% text, 320px, 390px and 1440px in Chromium
and Firefox. Compare the public read-only test page again after release.

## Re-audit

Range sums now shows 1 full AC out of 5, or 20%. The other four are a PA,
a WA worth 50 points, a compile error and a pending rejudge. On the local
12-problem round the summary counted 44 attempts, 14 full accepts and
4 pending. All 56 linked counts matched the filtered submissions in English
and Vietnamese. A pre-start attempt remained available in the full history.
The query count stayed constant when growing the problem table from one
to eight tasks. A total may change between navigation and a later refresh
when a verdict arrives.

At 390px the tables fit the page. Secondary zeroes stay in the accessible
table but leave room for nonzero counts on screen. At 1440px Super Compact
fits all 12 problems and both languages in the first 900px of the local
round. Sort, drill-down and return kept the original section clear of the
navigation, including when contest notices appeared. The shared sticky
offset also applies to rankings, statement tools, source and date views.

Chromium and Firefox each passed 108 layout measurements, 48 axe checks
and 1,776 Tab or Shift+Tab transitions per palette. Additional checks
covered keyboard sorting, disabling scripts, six-digit counts and enlarged
text. The browser suite passed all 152 tests. A Chromium sweep covered
371 route and viewer combinations per palette at 1440px and 390px. Follow-up
checks traced overflow flags to hidden labels and closed menus. Open menu
links fit both languages. The sweep blocked the automatic staff statistics
POST. Tests involving writes or privileged actions used isolated fixtures.
