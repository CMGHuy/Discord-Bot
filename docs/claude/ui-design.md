# UI design: mobile, tablet and desktop together

Any UI you design or change is designed for **all three device classes at
once**, not desktop first with a phone patch afterwards. Done means checked at
each width (Playwright, never claude-in-chrome — `skills-tools.md`).

## Device classes

`frontend/src/app/ui/breakpoints.ts:BREAKPOINTS` is authoritative: `sm` 640,
`md` 1024, `lg` 1440, `xl` 1920 (each a min-width floor).

| Class | Width | `ViewportService` |
|---|---|---|
| Phone | < 640 | `isPhone()` |
| Tablet | 640–1023 | `isNarrow()` and not `isPhone()` |
| Desktop | ≥ 1024 | otherwise |

"Compact" (tablet and phone) is `ViewportService.isNarrow()`.

## Checklist for every screen or control

- Touch targets at least 44px (2.75rem) on phone and tablet; hover is never
  the only affordance. A control whose box may grow takes
  `min-height: var(--control-h)`; one whose look must stay small takes
  `class="sb-hit"` (a transparent hit area of `--hit-min`, 44px under
  `(pointer: coarse), (max-width: 1023px)`).
- Text is never below 12.5px: size it with the text tokens. `--text-micro`,
  `--text-chip` and `--text-table` carry `max(12.5px, …)`, so no zoom step
  (90–125%) goes under it; `type-gates.spec.ts` fails a token that would. Never a
  literal `font-size`. The layout audit's "sub-11px text" check stays at 11px,
  a floor under rounding, not the design size (v277 decision 4).
- Words are SB Desk Sans, figures SB Desk Mono (SB Desk, a subset of IBM Plex) (`--font-sans`, `--font-num`),
  both self-hosted under `swingbot/admin/static/vendor/`; no font loads from a
  third party. Normal case everywhere: no `text-transform: uppercase`, no
  positive `letter-spacing`; an acronym is typed in capitals. Weights are 400,
  500 and 600 only. `type-gates.spec.ts` holds all three rules.
- Colour has one meaning each: `--pos` good, `--neg` bad, `--accent`
  interactive (and brand), `--info` neutral, and `--warn` only for a state that
  changes what the reader should do, always with the warning glyph
  (`<sb-icon class="glyph" name="risk" title="" />`) and words. An age,
  "all-time", a thin sample, a caveat or an estimate is `--text-muted`.
  `warn-readers.spec.ts` lists every `--warn` reader: a new one joins `KEEP`
  (with its glyph) or `EXEMPT` (with a reason) in the commit that adds it.
- **One top bar, one `<h1>` (v277 §3.1).** `header.topbar` is 48px from 1024px and 56px below. It carries the parent
  link (from 640), the page's only `<h1>`, the index figures the width allows, the status button, search and the
  profile menu. The heading is `RouteTitleService.heading()`: a page that shows a record calls `setDetail`, and never
  draws an `<h1>` itself (only the public Credit page and sign-in do). Only the title may end in "…", and it keeps
  96px. Section tabs and page actions stay in the page. The tape is the Dashboard's.
- **System states are worded in one place (v277 §3.2).** `shell/live/live-state.ts` ranks and words every state; the
  status button shows the most serious one and "+n" for the rest, and ranks 1 to 5 are also banners. A new state is a
  rank there with its test, never a new chip in the bar or a page. "Open activity" in its menu opens the Live panel
  as a drawer from 640 and a bottom sheet below. The status menu and the activity drawer close on a link tap, even a
  link to the page already open. The button's two live regions (polite, assertive) clear each other, so a message
  said again later is still announced.
- **Charts draw their axes and name their unit (v277 §3.3).** A chart names what its axes measure in words
  ("ExpR (R)"): the line chart, small multiples, waterfall, strip plot and histogram take a required `unit`; the scatter
  takes required `xLabel` and `yLabel`; the dot plot has an optional `yLabel` (default "ExpR") and a fixed "Trades (log
  scale)" x label. The SVG charts among these tick round values with `lineChartTicks` (not the dot plot's log-scale
  trade axis or the line chart's x axis) and draw at their box's width (`chartWidth`), so tick text is never scaled; the
  HTML histogram marks only 0, the unit and its scale maximum. Exempt, because they label their values: sparkline, donut, gauge, bar
  list, heatmap, exposure strip. A candle body is at most 12px wide. Amber on a price chart is the entry line alone;
  indicators take `--chart-1` and `--chart-2`. Range, interval, layers and fullscreen sit on `sb-chart-toolbar`; a
  chart's own controls go in its `[chart-controls]` slot.
- Mixed text sizes on one line align on the baseline (`align-items: baseline`
  or `last baseline`), never `center`. Numbers use the numeric face (`.num`,
  `var(--font-num)`, SB Desk Mono) with `tabular-nums`; labels stay in SB Desk Sans.
- Table cells centre vertically: every cell's content sits on the middle of
  its row, so a row's figures share one line. A decoration under a figure (a
  magnitude bar) hangs in the cell's padding, never adds to its content. An
  icon, checkbox or radio mark is centred on the text beside it (`sb-icon`
  carries `vertical-align: middle` for inline use).
- Layout responds to its **container** where it can sit in a narrow panel
  (`container-type: inline-size` + `@container`), not only the viewport.
- No horizontal page scroll. A wide chart or grid scrolls inside its own box
  with an edge fade; a moving marquee (the shell tape) fades both edges and
  carries `data-marquee`, which the audit's clipped check skips inside; a data table on a phone is **declared, not hand-built**:
  its columns carry a `compact` slot (line 1 or 2, plus an order) and
  `sb-data-table` renders compact rows and the row drawer (v179). Open-position
  tables keep the P&L amount and the stop or risk on the compact row; strategy
  rows keep the badge tier and evidence freshness.
- Controls that have a desktop row layout say how they wrap on narrow widths.
- State what each class defaults to (page size, density, columns) and whether a
  saved choice is per device class.
- **Before merging any UI change, run the layout audit** against a local
  replica (`/replicate-prod-db`, `cd frontend && npm run build`,
  `python admin_ui.py`, then sign in once with
  `node frontend/scripts/browse.mjs login --base http://localhost:1234`):
  `node frontend/scripts/layout-audit.mjs --base http://localhost:1234 --widths 390,640,768,1023,1024,1440`
  must exit 0 (the `title` check is judged at 390, 640 and 1024, so the default widths miss two of them).
  It audits one theme per run: `--theme desk` (Trading desk, the default) and,
  for a change to colours, tokens or theme code, `--theme navy` (Dark blue) too.
  A public page (no sign-in) is also audited
  with `--session anonymous`, and `--session viewer` when the viewer sees it
  differently (viewer credentials in `AUDIT_VIEWER_USERNAME` /
  `AUDIT_VIEWER_PASSWORD`; the anonymous run uses a fresh profile and exits 2
  if it finds a session). It checks page overflow, off-screen and
  clipped text, sub-44px targets (phone/tablet), sub-11px text, baseline
  offsets over 2px, (`vcenter`) table-cell content or an icon more than
  2px off centre, and (`hint`) every visible `sb-hint`: it opens each one
  (hover at 1440, tap at 390 and 768) and fails a popover that is
  zero-size, outside the viewport, or not the topmost element at its centre
  and at its top-left + 8px; the finding names the trigger's `aria-label`.
  The `hint` check is the only tooltip probe: never an ad-hoc script.
  (`rail-label`, v203) every rail entry (`nav.rail a.rail-link`, at 768 and
  1440; the phone navigates by its tab bar) has an accessible name and an
  anchored hint (`aria-describedby`) whose text is that name (v247: the rail is
  icon-only, so the hint replaced the visible `.rail-label`), and
  (`status`, v277) once per width the status menu and then "Open activity" open
  inside the viewport, unclipped, with 44px targets on touch, and (`title`,
  v277) the bar's `<h1>` is at least 96px wide. The checks run
  on every route and tab.
  (`open`, v254/v255) `--open detail,dialog,fullscreen` also opens a row
  detail (with its compact chart), the gallery confirm, and the chart
  fullscreen on the trade, plan and ticker pages (Layers menu below 640,
  browser Back, and the live pill's old-price and "Market closed" states at the entry
  price) and, on the Analytics overview, the equity fullscreen, the daily-R
  heatmap and its day panel, all on routed fixtures; run it at 390, 768, 1023, 1024, 1440 and
  1920 for a change to any of these. A finding is fixed, not allowed;
  only canvas/third-party chart internals and browser-native parts go in
  `frontend/scripts/layout-audit.allow.json`, each entry with a reason and the
  date it was added. Entries nothing matches any more print as `STALE`; a run
  with `--prune` removes them. A route or tab added to the app is added to
  `ROUTES` in `frontend/scripts/layout-audit-lib.mjs` in the same commit. It
  is not in CI (spec v179 §6a.6).
- **A change to the top bar also runs the stressed bar (v277):**
  `node frontend/scripts/v277-bar-check.mjs --base http://localhost:1234` fills the bar with the longest title, a
  viewer, voice waiting for its tap and two raised states at six widths, and fails on anything clipped but the
  title, or a title under 96px. It signs in as the viewer (`AUDIT_VIEWER_USERNAME` / `AUDIT_VIEWER_PASSWORD`); `--session admin` runs without one.
- **Motion is the §2.6 list, audited while it moves (v253, v277).** Seventeen keyframes exist and no others
  (`motion-home.spec.ts` "no keyframe outside the §2.6 list", `KEYFRAMES` in `motion-css.spec.ts`): a changed
  price's tint (`--dur-flash`, 900ms); something the user opened, drawer, sheet, popover, dialog or toast
  (`--dur-overlay`, 200ms, `--ease-out`, no spring); a chart drawing once on its first load (`--dur-draw`, 700ms);
  hover and press colour (`--dur-ui`, 120ms); work in progress (spinner, route load bar, scan bar); the shell's
  price tape. Nothing counts up, slides, staggers, shimmers, pulses, blinks or scales on press, and a route change swaps
  the page at once. A live state is told by colour and words, never by a blink. Hold-to-confirm reads `--dur-hold`
  (1200ms). A new motion changes the spec first, then both lists. The default audit run freezes every animation at
  its end state before it measures. A change that adds or changes motion also runs
  `node frontend/scripts/layout-audit.mjs --base http://localhost:1234 --widths 390,768,1023,1024,1440 --mid-transition`
  in both themes (`--theme desk|navy`): it enters every route in-app and measures it as it lands, then holds each
  overlay half-way open (`MID_MOTION_CASES` in `layout-audit-lib.mjs`, filtered by `motionCasesAt(width)`: the `/ui`
  drawer, confirm dialog and toast, the phone More sheet below 640, the Trades listbox popover from 1024) and judges
  only `overflow`, `offscreen` and `transition` (an overlay whose opening never started, or a route that never
  replaced the page). It never runs with `--prune`. A new overlay adds its case to `MID_MOTION_CASES` in the same
  commit.
- **Row cues are a steady edge plus words (v277 §2.6, correction 8).** A cued row draws a 3px inset edge on its
  ticker cell (`data-att-chip`, pinned while the table scrolls; a row without one takes it on its first cell;
  `--neg` for stop and gap, `--warn` for near and stale, `--accent` for the rest) and a worded label in that cell: New, Filled, Target 1 hit, Target 2 hit, Stop hit, Gapped past stop (with its
  R), Expired, Near stop, Old price (with its age). The label is never hidden; on a phone card it is its own line.
  A selected row is an accent tint only, so a row can be selected and cued at once. Nothing dims, rings or haloes.
- **An old price says so in words (v277 §2.4, correction 4).** One rule, `isOldPrice(ageS, staleS)` (`>=`, in
  `ui/attention/attention.ts`), serves the price cell and the stale cue: an old price in any session shows the
  warning glyph and "Old price, <age>"; a fresh price outside the regular session shows a muted age; a closed market
  or pause keeps "… · last trade <age>", and a stalled refresher shows the plain age in the price cell (`priceLabel`
  in `ui/age-hint.ts`); only a `prev_close` price reads "prev close". The row cue (`staleCue`) fires only in the
  regular session. A new `--warn` reader joins `warn-readers.spec.ts` `KEEP` with its glyph and words in the same
  commit.

## UI tasks (v199)

- **One page per task.** A UI fix-wave plan task covers one page (its route
  and tabs) at all three widths; an audit that finds issues on several pages
  produces one task per page. Open-ended "fix all audit findings" tasks ran
  40–110 minutes each.
- **Audit first.** A `task-implementer` on a UI task runs
  `node frontend/scripts/layout-audit.mjs --base http://localhost:1234 --widths 390,640,768,1023,1024,1440`
  first, works from its findings, and finishes with it exiting 0: the audit
  covers the widths the full-page screenshots used to.
- **Clipped screenshots only.** A screenshot is read only for a named
  element: `node frontend/scripts/browse.mjs shots --path <route> --widths <w> --clip <css selector>`
  captures that element's box plus 8px (an element taller than the
  viewport whole). No match exits 1 naming the selector, never a full page.
- **At most 4 image reads per task.** Every image read stays in context for
  every later turn. Needing more is `BLOCKED:` with the reason.
  `scripts/dev/agent_cost.py` counts image reads per run; nothing enforces
  the cap mechanically.

## Tables and pagers

- Every data table has a rows-per-page dropdown beside the page controls:
  **5, 10, 20, 50, 100, All** (`PER_PAGE_OPTIONS` in `ui/table-prefs.ts`).
- Default **10 on desktop, 5 on tablet and phone** (`defaultPerPage`). A chosen
  value is saved per table **and** per device class
  (`tables.<id>.desktop|compact.per_page`), so 50 on a laptop never lands on a
  phone.
- Server-paged tables: "All" asks the API for its 200-row cap and the range
  label says `(capped)` when the total is larger. `sb-pagination` takes the
  user's choice through `perPageChoice`.
- A paged table is either server-paged (caller passes `pagination`), caller
  client-paged (`createClientPage`), or opts in with
  `<sb-data-table clientPaging="<table-id>">`. Use `tablePerPage(id)`
  (`ui/table-per-page.ts`) for the saved size; never read the prefs by hand.
- A client-paged table with 5 rows or fewer shows no pager.
- Not paged: fixed layouts (calendar grid, matrix, heat-grid) and tiny
  key/value diff tables.
