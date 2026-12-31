# v277 — Trading desk: the admin UI's design system

**Version:** ui 1.62.0 · bot 2.24.3
**Bump:** ui minor · bot patch — ui: every page gets a new default look, new controls and a new top bar. bot: the Discord chart PNGs are recoloured (`chart_style.THEME`, `STYLE_VERSION`); no alert, plan or trade changes.
**Edge:** none (integrity) — nothing scanned, alerted, sized or traded changes
**Screen:** exempt (integrity)
**Panel:** ux-designer, senior-engineer, veteran-trader
**Status:** design approved by the partner 2026-12-16 from mockups; spec written the same day on Opus; panel findings applied the same day.

## Why

The partner shows bomeo-capital.com to tech recruiters, who open it alone from a link and are later
walked through it live. A review of the live site on 2026-12-16 (desktop views plus key pages at 390
and 820) found a well-built interface that does not read as a trading product:

- The look is a dark translation of doctena.de, a medical booking site (spec v240): Jost, uppercase
  buttons, pills, 14px corners.
- About 220px of bars and headings (top bar, tape, trend strip, page header) precede the content at
  1440. "STATE NORMAL" sits directly above "Trend: Correction".
- Table text is 13px, 11.7px at the partner's saved 90% text size. The portfolio value is smaller
  than the key figures under it.
- Selects and date inputs are the browser's. Trades shows three rows of filters above its table.
- Amber marks stale data, warnings, "all-time" and thin samples alike, so it signals nothing.
- Outlined red "Clear" and "Close all" buttons are the loudest elements on Trades and Dashboard.
- Watchlist prices wrap to three lines, and Trades clips its right-hand columns at 1440.
- 1H equity candles are drawn as very wide blocks, and the Analytics Edge lines have no axes.
- About 30 keyframes compete with the one motion that carries information: a price changing.

## Program

This is spec 1 of 4. Each of the others gets its own brainstorm, spec and plan:

1. **Design system** (this spec): tokens, type, controls, tables, motion, top bar, charts.
2. **Page layouts**: composition of each view (Dashboard, Trades, trade and plan detail, Analytics,
   Watchlist, Calendar, Risk, Guide, System).
3. **Public entry and read-only demo**: after v272 and v275, which own sign-in and the public page.
4. **Demo blockers**: slow page switches, the SNDK daily chart stepping from about 1,000 to 91,
   Analytics "Outcome" showing N=214 beside 1,115 wins and 970 losses, and internal text shown to
   readers. These are untraced observations, not diagnoses.

## Decisions (partner, 2026-12-16)

| Question | Decision |
|---|---|
| How recruiters see it | Both: a link opened alone, then a live walkthrough |
| Direction | A, Trading desk: neutral black, amber, monospaced figures, tight corners, dense rows |
| Amber | Amber is the interactive and brand colour; warnings are orange and always carry an icon |
| Motion | Strict set, plus a steady row cue for fills, targets, stops and gaps |
| Themes | Trading desk replaces Black and becomes the default; Dark blue stays as an option |
| Top bar | One bar everywhere; the ticker tape on the Dashboard only |
| Build | In place, in three releases |

Mockups: `docs/superpowers/specs/v277-mockups/` (`1-visual-direction.html`, direction A;
`2-component-sheet.html`, rule 1; `3-app-frame.html`, option 1 plus the Dashboard tape). Their
figures are invented. **This spec wins where they differ**; the known differences are the accent and
warning hexes (§1.2) and the selected-row style (§2.4).

## Start gate

v275 (Credit page) changes 52 files under `frontend/src` and is unmerged. Implementation starts after
it merges, from a fresh `main`. The v272 and v267 frontend tasks, if they land between releases,
use whatever tokens and components are then on `main`.

## 1. Release 1: tokens, type and shape

### 1.1 Themes

- The bare `:root` becomes **Trading desk**. `Theme` becomes `'desk' | 'navy'`.
- `readTheme`: exactly `navy` is Dark blue; everything else, including a stored `graphite`, a missing
  or junk value and blocked storage, is Trading desk. A stored value is not rewritten until the user
  chooses. `index.html`'s pre-paint script applies the same rule with a `DESK_BG` constant, and the
  default `theme-color` meta and both manifest colours become `#0b0c0e`. So a browser that explicitly stored Dark blue keeps it, and every other one changes.
- The switch, palette item and profile-menu row read "Trading desk / Dark blue". The bar's toggle keeps its
  name "Dark blue theme" and its pressed state. `index.html`'s inline cold-load ground and the
  `chart-theme.ts` fallback values become Trading desk's.
- Fonts, radii, spacing, weights and motion are shared. Dark blue overrides colours only, and its
  token list gains `--warn` and `--warn-soft`.

### 1.2 Colour

Tier 1 keeps every hue in `_palette.scss`; tier 2 names meanings. Trading desk values:

| Token | Value | Lowest contrast on the four grounds |
|---|---|---|
| `--bg`, `--surface`, `--surface-raised`, `--surface-overlay` | `#0b0c0e`, `#121417`, `#1a1d21`, `#1f2328` | |
| `--border`, `--border-strong` | `#1f2328`, `#31363e` | decorative |
| `--control-border` | `#656d7a` | 3.03 |
| `--text`, `--text-secondary`, `--text-muted` | `#e7e9ec`, `#b4bac3`, `#8b939e` | 12.99, 8.09, 5.09 |
| `--accent` | `#eabf3a` | 9.04 |
| `--warn` | `#fd8706` | 6.50 |
| `--pos`, `--neg` | `#37b982`, `#ee5d5d` | 6.34, 4.78 |
| `--info` | `#c193ed` (unchanged) | 6.52 |
| `--accent-fill`, `--on-accent` | `#e7e9ec`, `#0b0c0e` | 16.09 |
| `--accent-fill-hi` (hover) | `#ffffff` | |
| `--text-faint` | `#666e79` | 3.06, decorative and disabled only |
| `--accent-soft`, `--warn-soft`, `--pos-soft`, `--info-soft` | the hue at 14% | 5.0 for its own text |
| `--neg-soft` | `--neg` at 10% | see the rule below |
| `--overlay-dim`, `--scrim-blur` | `--bg` at 72% and 45% | |

`--quality-*` and `--chart-*` keep their current definitions. Red text on `--neg-soft` is for `--surface`
and `--surface-raised`; on `--surface-overlay` red text is drawn without the tint.

- **Why not the mockup's amber and orange.** `#e0a63a` and `#f28b4b` are OKLab dE 7.6 apart. The
  charts draw the entry line in `--accent` and the working stop in `--warn`, and the repo requires
  roles drawn together to be at least 10 apart. The pair above is 12.8 apart. Amber is at least 11.5 and orange
  at least 12.6 from `--pos`, `--neg`, `--info`, `--quality-4` and every `--chart-*` series.
- Dark blue keeps its v240 colours, with `--warn` at `#fe9d4a` (11.5 from its nearest neighbour, 6.11:1
  on its overlay). Its accent stays sky blue.
- The valence rule stands: `--pos` good, `--neg` bad, `--warn` caution, `--accent` interactive,
  `--info` neutral. Brand and interactive are one colour by decision.
- **`--warn` is for a state that changes what the reader should do**, always with an icon and words.
  "All-time", "thin sample" and an ordinary age move to `--text-muted`. Every current `--warn` reader
  (64 files) is classified keep or mute in the plan, not swept blindly.
- **The Discord PNG's current-price line moves from `warn` to `text`**, and its disclaimer to
  `text-muted`, so an orange line never means "price" on one surface and "stop" on another. Its other readers follow what they
  mean: the "Last" label and last-price pill take `text` too, the R:R chip takes `text`, and the trail line,
  which is a stop, keeps `warn` through a constant of its own. Each level line in
  the PNG keeps its text label, and the dash pattern differs between entry, stop and price, chosen in a
  small helper so `generate_trade_chart`, already far over the complexity limit, does not grow.
- `THEME` in `chart_style.py` follows the Trading desk tokens byte for byte, with a new
  `STYLE_VERSION` and `STYLE_PINS` entry and a regenerated `resolved_tokens.json`.

### 1.3 Type

- **IBM Plex Sans** (400, 500, 600) for words and **IBM Plex Mono** (400, 500, 600) for figures,
  self-hosted WOFF2 under `swingbot/admin/static/vendor/`, with the OFL licence text and
  metric-matched fallbacks, as Jost is today. Latin and latin-ext. The Jost files go when nothing
  reads them. No font is loaded from a third party.
- **Renamed (partner, 2026-12-22):** the OFL reserves the name "Plex" and our files are subsets, so they
  ship as **SB Desk Sans** and **SB Desk Mono** (SB Desk, a subset of IBM Plex): name tables, file names and
  CSS families. Copyright, licence text and the `plex-sans/`, `plex-mono/` directories stay as attribution.
  Where this spec says IBM Plex Sans or Mono, read SB Desk.
- `--font-num`, `--font-figure` and `--font-mono` are Plex Mono; every reader keeps `tabular-nums`.
- Sizes at 100%: micro 12.5, chip 12.5, table 13.5, body 14, control 14 (16 on touch), subhead 15,
  title 20, metric 22, hero 38. The floor inside micro, chip and table is 12.5px, so 90% never goes
  below it. Comfortable density keeps its 14px table text.
- Normal case everywhere: `text-transform: uppercase` leaves all 37 files, and positive
  letter-spacing with it. Acronyms are typed in capitals.
- Weights are 400, 500 and 600 only.

### 1.4 Shape and spacing

- `--panel-radius`, `--panel-inner-radius` and `--chip-radius` are 3px, `--radius-sm` 2px.
  `--pill-radius` stays for switches, bars and status dots.
- `--section-gap` is 12 on desktop and 12 on phone and tablet; `--panel-pad` 14, 14, 12.
- `--row-h` is 34 dense and 44 comfortable or touch; `--control-h` is 32 and 44. Cell padding does not change.
- Depth stays surface steps and 1px borders. The one shadow stays for overlays.

## 2. Release 2: controls, tables and motion

### 2.1 Buttons

- `primary` is the neutral light fill in Trading desk and the blue fill in Dark blue, at most one per
  page. `secondary` is outlined; `ghost` has no outline.
- `danger-quiet` loses its resting outline: red text, outline and tint on hover and focus.
  `danger` (solid) stays the killswitch's alone.
- Every bulk close or clear keeps its confirm dialog and the v254 hold-to-confirm.
- The deprecated `chip` and `segment` variants (12 uses) move to `sb-segmented`, and are deleted.

### 2.2 Selects and dates

- `sb-select` keeps its inputs and outputs, so the templates of its callers do not change. On a fine
  pointer at 1024px and wider it renders a button and listbox following the WAI-ARIA select-only combobox pattern: arrows, Home, End,
  type-ahead, Enter, Escape, Tab, `aria-activedescendant`, and focus returned on close.
- **On a coarse pointer, or below 1024px, it keeps the native `<select>`**, which is better there. This
  is the same condition that gives 44px controls. One injectable decides it, and tests set it, so the specs
  that drive a native `select` today choose their mode explicitly and both modes are covered.
- `sb-date-range` becomes one control that opens a two-field panel. Its preset list (Today, This week,
  This month, All) is an input, off by default: the Analytics scope bar already has its own preset
  select and keeps it, and Trades turns the list on. Below 1024px the two native date inputs render inline in the
  filter sheet, never as a second sheet. Emitted values and URL parameters do not change.
- Popovers stay inside the viewport and above drawers and split views, and close on route change.

### 2.3 Filters

`sb-filter-bar` is one row: the caller's primary filters, then **More filters (n)**, where n counts the
active hidden ones. It opens a popover from 1024px and the existing sheet below. Primary filters that do
not fit move behind the button, last first. An active hidden filter is always visible as a removable
chip on a second line, which exists only while there is one and wraps.

### 2.4 Tables

- One line per row from 640px. Below that a table keeps its current phone form, with 44px rows or cards.
- **Price age.** One exported function decides "old price": `stalePrice` in `ui/attention/attention.ts`,
  which already reads the server's session-aware `stale_price_s`. The cell icon and the row cue both call it.

| Market | The price cell shows |
|---|---|
| Regular session, fresh | The figure alone |
| Pre-market, after hours, overnight | The figure and a muted age, always |
| Any trading session, old | The figure, a warning icon and the age in words |
| Closed, pause, or a `prev_close` price | The figure and the visible words "prev close" |

- Figures are right-aligned and text left-aligned, headers included. Symbol is the first column; the
  short id moves to the detail and the optional columns.
- **Stop-to-target bar** (`sb-price-ladder`), drawn from `position-progress.ts`:
  - The stop is always on the left and the target on the right, for longs and shorts alike.
  - After TP1 it uses the working stop (`stop_loss`) and says "Stop moved"; the original is `risk_stop`.
  - The percentages are clamped, so a price past either end also draws an end cap and the words "Past stop"
    or "Past target", decided by comparing the raw price with the level.
  - A trailing runner draws trailing stop, price and best price, labelled "Trailing, no target". It
    never shows the missing-data state.
  - A `prev_close` price draws a hollow, neutral marker. With no price there is no marker.
- **Stop and target are printed figures, not only a bar or a hint**, in the row at 1024px and wider and in
  the phone card, so they can be compared with an order at the broker. Live R stays beside the bar.
- At 1440 no default column is clipped. A wider choice scrolls inside the table with the symbol pinned.
- **Selected row:** accent tint only. **Cue row (§2.6):** a 3px edge plus a label. The two can
  coexist on one row and stay distinguishable.

### 2.5 Other primitives

Tabs are underlined, segmented controls outlined, status tags neutral with 2px corners, and toasts
keep their v254 colour coding. Empty states say what is missing and when it will appear. `sb-hint` icons
align with the text they explain. The loading skeleton keeps its shape and loses its shimmer. The route
heading keeps programmatic focus for screen readers but draws no focus ring, because it is not a control.

### 2.6 Motion

| Kept | Timing |
|---|---|
| Price changed: cell tint, up or down | 900ms fade |
| Something the user opened: drawer, sheet, popover, dialog, toast | 120 to 200ms |
| Chart draws once, on its first load | 700ms |
| Hover and press colour | 120ms |
| Work in progress: spinner, route load bar, scan bar | While it runs |
| The Dashboard tape's scroll, with its existing speed setting | Continuous |

Removed, with their directives, tokens, keyframes and tests: count-up, page and tab slides, staggered
entrances, row insert and leave motion, shimmer, halo, pulse and blink. The route cross-fade goes too
(`withViewTransitions` and what only it uses).

**Count-up is also the only writer of the figures** in `sb-figure`, `sb-metric-card`, `sb-metric-chip` and
`sb-stat-tile`. The task that removes it first renders those figures by ordinary interpolation and moves
their tint to `sbFlash`, with a test that each shows its value on first render and after a change.
`RouteEntryService` stays while `sbDrawIn` needs it.

**Row cues stay, without movement.** The kinds, priority, seen-store and announcements in
`ui/attention/attention.ts` do not change. The halo becomes a steady 3px edge plus a worded label:
`NEW` New, `FILLED` Filled, `TP1` Target 1 hit, `TP2` Target 2 hit, `STOP` Stop hit, `GAP` Gapped past
stop, `EXPIRED` Expired, `NEAR` Near stop, `STALE` Old price. Labels that carry a figure keep it
("Gapped past stop, -1.2R", "Old price, 5m"). The label sits in the status cell, so it costs no column, and
is never hidden at any width. The edge is `--neg` for stop and gap,
`--warn` for near and stale, and `--accent` for the rest. Event cues last until the trade is opened,
as today; near and stale last while true. `prefers-reduced-motion` still removes all movement.

## 3. Release 3: top bar and charts

### 3.1 One bar

| Width | Height | Contents, left to right |
|---|---|---|
| 1024 and wider | 48 | Parent link on detail pages, title, S&P 500, Nasdaq 100, VIX, status, search field, profile |
| 640 to 1023 | 56 | Parent link, title, S&P 500, status, search icon, profile |
| Below 640 | 56 | Title, status, search icon, profile |

- **Only the title shrinks.** It ellipsises, with its full text in the hint and `document.title`. When it
  would fall under 96px, items leave in this order: VIX, Nasdaq 100, S&P 500, parent link. Status, search,
  profile and a needed voice button never leave. At 390 that is 44 + 44 + 44 for the icons, at most 96
  for status, and the rest for the title.
- Every control has a 44px target on touch. The viewer's read-only badge is shown in words from 1024px; below
  that it is a lock on the profile button, named "Read-only", and the first line of its menu.
- **Compact below 1024px** (partner decision, 2026-12-31; it replaces the badge in words from 640px): the voice
  button is icon only and the status button reads its short words, both keeping their full accessible names.
  A viewer's voice button stays icon only up to 1919px, with words from 1920 (partner decision, 2026-12-31), so
  the title keeps its 96px; admins see words from 1024.
- **The one `<h1>` is the bar's.** `sb-page` and `sb-section-head` (level 1) stop drawing theirs and hand their
  text to `RouteTitleService`, which already carries title and detail, and which clears on navigation.
  `focusWorkspaceHeading` and `as-of-mark` focus the bar's heading. Page specs assert the title passed to
  the service; one shell test asserts exactly one `<h1>` per route.
- Static page subtitles go. A caption that carries data (Calendar day) stays at the top of its content.
- Section tabs and page actions stay in the page, directly under the bar.
- The phone reaches the Dashboard from the Home tab (first by default) or the More sheet. The wordmark shows on the sign-in page, in the rail's
  logo hint and at the head of the phone's More sheet.
- `sb-tape` renders on the Dashboard only, under the bar, from 640px.

### 3.2 Status button

Its label is the **most serious** current state, and **"+n"** counts the other states that need attention, so
one never hides another. The phone uses the short form; the accessible name always has the full one.

| Rank | State | Label | Phone | Also a banner |
|---|---|---|---|---|
| 1 | Killswitch engaged or unknown | Killswitch engaged / unknown | Killswitch | Yes |
| 2 | Bot down | Bot down | Bot down | **Yes, new** |
| 3 | Event stream dead | Disconnected | Offline | **Yes, new** |
| 4 | Market shock | Market shock | Shock | Yes |
| 5 | Prices paused by the refresher | Prices paused | Paused | Yes |
| 6 | Scans stale, or stream degraded | Data stale | Stale | No |
| 7 | Risk in use over or near the cap | Over cap / Near cap | Over cap / Near cap | No |
| 8 | Daily or intraday trend not normal | e.g. Correction | Correction | No |
| 9 | None of these | The market phase, e.g. Market open | Open | No |

The rules stay those of `live-state.ts`, which stays the one place that words a state. Ranks 2 and 3 gain a
banner because a trader holding orders at a broker must know that fills and stops are no longer tracked.

Opening the button shows trend and its figures, S&P 500, Nasdaq 100 and VIX with the session each belongs
to, last scan, risk in use against the cap, orders waiting, killswitch and voice, then "Open activity",
which opens the Live panel as a drawer (a sheet below 1024px). Each row links to the page that owns
it. A label change is announced politely, the killswitch assertively.

**Voice:** browsers need a tap on each page load before they speak (v227). When voice is on and that tap is
still needed, an "Enable voice" button stays in the bar, icon only below 1024px (§3.1). Otherwise voice lives in the menu.

**Where each current element goes:**

| Today | After release 3 |
|---|---|
| Trend strip, shock and intraday pills, tape state | Status label and menu |
| Alarm chip, killswitch chip | Status label; ranks 1 to 5 also banners |
| Voice chip | Status menu, or the bar while a tap is needed |
| Live strip below 1024px, docked Live column, its edge tab and v254 fold strip | Deleted; "Open activity" opens the drawer or sheet. The column's width goes to the page |
| Killswitch strip, refresher banner | Kept |
| Scan progress, route load bar | Kept. The route load bar sits on the bar's bottom edge; the scan strip sits below the status banners and reaches that edge only once they scroll away |
| Theme button | Profile menu, at every width |
| Wordmark, breadcrumb | §3.1 |
| Section tabs, phone tab bar, rail | Kept |

### 3.3 Charts

- Every chart with an x or y quantity draws its axes and names its unit. Sparklines stay bare.
- Candle bodies are at most 12px wide. An equity range with fewer than 12 candles draws as a line.
- Entry is `--accent`, the working stop `--warn`, the original stop `--neg` and targets `--pos`, as today.
  Each line has a worded label with its price, and the working and original stops have different dash
  patterns, so colour is never the only difference. MACD's pair becomes `--chart-1` and `--chart-2`, so an amber line on a
  price chart is always an entry.
- Range, interval, indicators and fullscreen use one toolbar component at every call site. Its buttons
  stop being a second button style.

## Testing and acceptance

Each release merges on its own, and only when:

- Unit tests for what changed are green. **Every spec that names an old value, element or attribute** is
  rewritten to the new rule or deleted with its feature, never skipped. The plan finds them by search; this
  list is the known start, not the limit: the style gates (`tokens`, `contrast`,
  `primitives`, `fonts`, `motion-css`, `motion-home`, `motion-starts`, `scss-foundation`,
  `chart-palette`, `hit-area` and `row-motion` specs; `test_chart_theme.py`, `test_dump_tokens.py`,
  `test_vendored_fonts.py`); the theme users (`shell`, `profile-menu`, `command-palette`, `chart-theme`,
  `time-series`, `trade-chart`); the native-select drivers (12 specs); the heading readers (`page`,
  `section-head`, `headings`, `route-focus` and about 20 workspace specs); and the cue, table and live-state specs.
- `contrast.spec.ts` covers both themes: 4.5:1 for text, 3:1 for control borders. A distance gate holds
  accent, warn, pos, neg and info at dE 10 or more in **both** themes, not only for chart series.
- New gates: no `text-transform: uppercase`; no weight outside 400, 500 and 600; no text token below
  12.5px at any zoom step; no keyframe outside the §2.6 list.
- The layout audit exits 0 at 390, 768, 1023, 1024 and 1440 in both themes, with `--open detail,dialog,fullscreen`
  for releases 2 and 3 and `--mid-transition` for release 2.
- `ui_screenshot_diff.py` captures before and after for every route, and the partner sees the
  Dashboard, Trades and trade detail of each release before it deploys.
- The bar is tested at those widths with the longest real title, a viewer, voice waiting for its tap and a
  two-state status label, with nothing clipped but the title.
- The ladder is tested for a long and a short: between levels, past the stop, past the target, stop moved,
  trailing runner, previous close and no price.
- A cue test proves that stop, gap, target and fill reach the row, the announcer and the status
  button's priority with motion removed.

`docs/claude/ui-design.md` gets the new text floor and the cue, warning and motion rules in the
release that changes them. Guide chapters that describe the bar or colours are updated with it.

**Rollback:** each release is frontend code, plus the PNG palette in release 1, so reverting its merge
restores the previous look. There is no schema, preference migration or API change.

## Out of scope

Page composition, the public entry page, the demo and the blockers (specs 2 to 4); a light theme; any
change to scan, plan, risk, alert or price logic; new API fields.

## Risks

| Risk | Answer |
|---|---|
| A serious state is missed once the chips are gone | Worst-first label, banners kept, and a test per state (§3.2) |
| Quieter delete buttons are pressed by mistake | Confirm and hold-to-confirm stay (§2.1) |
| A custom listbox is less accessible than the native one | Native on touch; the full keyboard pattern is tested (§2.2) |
| Plex Mono is wide and clips tables | Measured at 390, 768 and 1440 in release 1, before tables change |
| Old controls look odd in release 1 | Accepted for the gap between releases; the layout audit must still pass |

## Panel review (2026-12-16)

Blocking:

- ux-designer: the bar has no width budget or drop order -- applied (§3.1).
- ux-designer: a phone loses its brand and Dashboard link -- applied (§3.1: Home tab, More sheet).
- ux-designer: several shell elements have no stated home -- applied (§3.2 mapping table).
- ux-designer: no phone form for the status label and voice button -- applied (§3.2).
- senior-engineer: count-up is the only writer of four components' figures -- applied (§2.6).
- senior-engineer, veteran-trader: the old-price rule is in `attention.ts`, and hiding the age outside regular hours makes a frozen price look live -- applied (§2.4).
- senior-engineer: moving the `<h1>` breaks focus, `sb-section-head` and about 20 specs -- applied (§3.1, Testing).
- senior-engineer: the list of affected tests is incomplete -- applied (Testing).
- senior-engineer: the select caller claim ignores specs that drive the native element, and date presets duplicate the scope bar's -- applied (§2.2).
- veteran-trader: one label can mask another state, and a dead bot or stream needs a banner -- applied (§3.2).
- veteran-trader, senior-engineer: the bar clamps past the stop, and a trailing runner is undefined -- applied (§2.4).
- veteran-trader: stop and target only in a hint are unreachable on touch -- applied (§2.4).

Advisory:

- ux-designer: pointer and width rules disagree for tablets -- applied (§2.2).
- ux-designer: nested sheets and chip overflow in filters -- applied (§2.2, §2.3).
- ux-designer: tables at 390 are not addressed -- applied (§2.4).
- ux-designer: cue label position and width -- applied (§2.6).
- ux-designer: audit widths miss 390 in release 1 and the 1023/1024 edge -- applied (Testing, Risks).
- ux-designer, veteran-trader: no index figures on a phone, and no session on them -- applied (§3.2 menu).
- senior-engineer: the manifest colours -- applied (§1.1).
- senior-engineer: the keyframe gate contradicts the tape, spinner and draw-in -- applied (§2.6).
- senior-engineer: `warn` doubles as the PNG current-price line -- applied (§1.2).
- senior-engineer: MACD comments and specs change with its colours -- applied (Testing's search rule).
- veteran-trader: near-stop loses to NEW and EXPIRED -- rejected: `rowCue` returns the near cue before any event cue, so it already wins; the label already becomes "Near stop".
- veteran-trader: a count when several events pile up on a row -- rejected: a row has one status, so its latest event replaces the earlier one, and the detail lists the history.
- veteran-trader: amber against orange needs a second cue -- applied (§1.2, §3.3).
- veteran-trader: the previous-close label must be visible -- applied (§2.4).

## Brief-time corrections, release 2 (2026-12-21)

The release-2 code brief (`.superpowers/briefs/2026-12-16-v277-trading-desk-2-controls.md` §8) found places where
§2 rests on a wrong premise or leaves a rule open. These corrections are decided here so the plan does not
guess; where one changes §2, **this section wins**.

1. **"More filters (n)" lives on `sb-toolbar`**, the component that already collapses controls (Trades, Watchlist,
   Research, Logs, Scan, gallery). Its "Filters" button becomes **More filters (n)**, where n counts *active*
   hidden filters, not hidden controls. Fit stays on each control's declared `inlineFrom` floor, demoted in
   reverse declaration order: no runtime measurement. From 1024 the button opens a popover, below it the
   existing sheet. The removable chip line sits under the toolbar and only exists while a hidden filter is
   active. `FilterBar`'s "N active / Clear all" summary moves to the end of the toolbar row and shows
   **whenever any filter is active, inline or hidden**, so Clear all never disappears on a wide screen where
   every filter fits inline.
   The Analytics scope bar (`sb-control-bar`) is unchanged in release 2; v278 composes it.
2. **Only the 7 single-choice gallery toggles move to `sb-segmented`.** The independent toggles (Research
   verdict chips, Versions "Running now" and release chips) use `sb-button` with a new `pressed` input
   (`aria-pressed`, secondary style, accent text and border while pressed). The Versions timeline
   `segment` is a positioned block, not a button: it becomes a class owned by `versions.component.scss`.
   `attention-count` becomes a `ghost` button. Then the `chip` and `segment` variants are deleted.
3. **Select mode.** One injectable decides it: custom listbox when `(pointer: fine) and (min-width: 1024px)`,
   native otherwise. It is a new `ViewportService` signal; `finePointer` keeps its meaning. **Date presets**
   use the browser's local date: Today; This week from Monday; This month from the 1st; All with no
   bounds. In the panel, Tab moves presets → from → to, Escape closes, and focus returns to the control.
4. **Price age.** One exported function `isOldPrice(ageS, staleS)` in `ui/attention/attention.ts` with `>=`;
   `stalePrice(row)` and `marketAgeLabel` both call it, so the two rules agree. An old price in any session,
   pre-market included, shows the warning icon and the age in words: old wins over the muted age. In a closed
   market or pause, a live row keeps today's "last trade" wording with its age; only a `prev_close` price
   reads "prev close". §2.4's table row "Closed, pause, or a `prev_close` price" is corrected accordingly.
5. **Stop-to-target bar.** Its geometry is a new function in its own file; `positionProgress`, its Python twin
   and their shared fixture are unchanged. "Stop moved" means `stop_loss` and `risk_stop` are both present
   and differ. The trailing case draws trailing stop and price, plus best price when it exists, labelled
   "Trailing, no target", and never the missing-data state. The new function clamps. `StatusCellRow` gains
   the row fields it needs from `TradeRow`, no new API field. The printed stop and target are the Plan column's
   existing `sb-plan-cell` text, kept visible from 1024 and in the phone card, not a second copy.
6. **`--mid-transition`** is re-pointed at the motions that survive (drawer, sheet, popover, dialog, toast);
   its case list, `ui-design.md` and `layout-audit-lib.test.mjs` follow.
7. **Motions §2.6 did not list:** the tab indicator slide and the button press scale are removed (colour only);
   the toast countdown is kept, since it shows time left; `sb-ping` (no reader) is deleted; live dots become
   static, their colour and label carrying the state; the earnings-week `.blink` becomes a static "Earnings
   this week" label. §2.6's timings win: flash 900ms, overlays 120–200ms, chart draw 700ms. Hold-to-confirm
   keeps 1200ms on its own new `--dur-hold`, no longer `--dur-draw`. Tokens left unused (`--ease-spring`,
   `--dur-enter`, `--dur-glow`, `--stagger`, `--dur-count`) are deleted with their pins.
8. **Row cues.** The worded label stays in the **ticker cell**, where the code has it (the first column, never
   hidden, its own line on a phone card); "status cell" in §2.6 was wrong. Edge colours follow §2.6 (near and
   stale `--warn`, stop and gap `--neg`, the rest `--accent`). `STALE` no longer dims the row. A row can be
   selected (tint fill) and cued (edge plus label) at once; the test tells them apart by element, not colour.
9. **§2.5 anchors.** A `sb-chip` with no tone is the neutral status tag; toned chips keep their tone as text
   and a 1px border and lose the background tint. `EmptyStateComponent` gains a required `reason` naming when
   data will appear, and the plan lists every call site. `sb-hint` icons align on the text baseline. The route
   heading, focused programmatically, draws no outline.
10. **Count-up removal.** `sb-stat-tile` holds a formatted string, so its tint on change is neutral (no up or
    down); `figure-text.ts` is deleted only if nothing else reads it. `MotionStartKind` loses `entrance` and the
    count kinds.
11. **Testing list.** The heading readers (`page`, `section-head`, `headings`, `route-focus`) belong to
    release 3. Release 2's cue test covers the row and the announcer; the status button's priority is release 3.
    The plan searches `.claude/` and `AGENTS.md` for `sbCountUp`, `att-halo` and `MID_MOTION_CASES`, and
    `docs/guide/07-trade-plan.md:181` is updated in release 2.

**Implementation-time corrections (partner, 2026-12-30).** At 1440 the default columns were clipped, which §2.4
forbids. Two decisions fix it; both are implemented, and they win over §1.4, §2.4 and the items above.

12. **Shorten cells, drop Held** (V277-35b, `920f7c68c`). On Trades and the Dashboard the Plan cell prints prices
    only, without its two percentages, and the Status cell no longer prints the ladder words ("Past stop", "Past
    target", "Stop moved", "Trailing, no target"). The words stay in the bar's screen-reader text; words and
    percentages both stay in Trades' row expansion and the Dashboard's trade drawer. Held leaves Trades' default
    columns in the compact view, but stays in the picker, in saved arrangements that have it, in Full, and in the
    Dashboard's defaults.
13. **Tighten cell padding** (V277-37, `41502bf79`). Dense `--cell-pad-x` goes from `--space-10` to `--space-8`,
    so cells are 6/8, not 6/10, and §1.4's "Cell padding does not change" no longer holds for dense. The pager and
    Guide tables read the same token and tighten too. Touch (10/10) and comfortable (12/16) are unchanged.

## Brief-time corrections, release 3 (2026-12-21)

The release-3 code brief (`.superpowers/briefs/2026-12-16-v277-trading-desk-3-bar-charts.md` §6) found 20 places
where §3 and the code disagree or §3 is silent. Each is settled here; this section wins over §3.

1. **The bar's heading.** `RouteTitleService` gains `heading: Signal<string>`, the detail when one is set and
   the route title otherwise. The bar's `<h1>` and `document.title` both read it (`SubtitleTitleStrategy`
   writes the route title, then follows `heading`). Pages that override the title today call `setDetail`:
   ticker detail (the symbol), calendar day (the long date), guide (the chapter title), trade detail
   ("NVDA #812"). The parent link is named by the route's parent title ("‹ Trades").
2. **Pages without the shell keep their own `<h1>`.** The anonymous Credit page draws its `<h1>` in its own
   template, outside `sb-page`, so `public-credit.spec.ts` still finds exactly one. The sign-in page's
   `h1.mark` shows the wordmark (accessible name "swingbot"). The shell test's "one `<h1>` per route" covers
   shell routes only; each public page's spec asserts its own.
3. **`sb-chart-toolbar` keeps its name** (v278 gate A12). Its `.pill/.btn/.item` styles go; it composes
   `sb-button` and `sb-segmented`. The Dashboard's `sb-equity-candles` moves its Interval control and its
   "Trades counted" basis control onto it, both as `sb-segmented`.
4. **`live-state.ts` words every rank.** It gains pure helpers for ranks 4, 5, 8 and 9 that take the store
   values as input (it reads no store). The stream splits: `dead` is rank 3 "Disconnected"; `degraded` joins
   rank 6 "Data stale". `LiveWarning`, `liveWarnings`, `alarmFor` and their specs change with it.
5. **Market shock gets a banner, new**, like ranks 2 and 3: "ranks 1 to 5 also banners" (§3.2's table of
   current elements) is the intent; the rank table's plain "Yes" was wrong, since no shock banner exists today.
6. **Ranks 8 and 9.** Rank 8 is shown when the daily regime banner is not null (any regime but NORMAL; label
   = the regime's own word, e.g. "Correction") or the intraday segment reads Down during a session (label
   "Intraday down", phone "Down"). Up, Neutral, Off hours and No data are normal. Rank 9 uses a new
   sentence-case phase table in `live-state.ts`: regular "Market open" / "Open"; pre "Pre-market" / "Pre";
   after "After hours" / "After"; overnight "Overnight" / "Overnight"; pause "Market pause" / "Pause";
   closed "Market closed" / "Closed". `MARKET_CHIP_TEXT` is deleted with the chips.
7. **Killswitch labels are two:** "Killswitch engaged" and "Killswitch unknown" (phone "Killswitch"; v278 gate
   A4 greps the second). The killswitch strip stays below the bar, unchanged.
8. **Index sessions.** `TapeRow` has no session field and new API fields are out of scope, so the menu shows
   one market-wide phase line at the head of the index group, and each index's price age (`age_s`) beside
   its figure.
9. **"Open activity" uses `sb-drawer` as it is**: a right drawer from 640, a bottom sheet below 640 (§3.2's
   "below 1024" was wrong). The `shell.dock` preference's readers (`DOCK_PREF_KEY`, `readDockOpen`,
   `dockDefaultOpen`, `DockState`) are deleted; the stored value is left in place and ignored (no migration).
10. **What replaces the column's checks.** Split view's fold (`foldLive`, `FOLDED_LIVE_PX`, `LIVE_COLUMN_SELECTOR`,
    `DockState.folded`) goes with the column; `split-host.ts` sizes its drawer from a token, not the column.
    The layout audit's `dock` check (`DOCK_RULES`, `dockVerdict`, `DOCK_SELECTORS`, the dock probe) becomes a
    `status` check: at each width it opens the status menu, then "Open activity", and fails on overflow,
    clipping or a target under 44px on touch. `ui-design.md`'s dock lines are rewritten.
11. **Avatar halo and lock.** The profile button's bot halo is deleted (rank 2 says it). `ui/icon.ts` gains a
    `lock` glyph for the phone viewer's badge.
12. **Release 2's deferrals.** The live pill's `CLOSED` chip reads "Market closed" (sentence case, the rank 9
    table). Fill markers read "Buy", "Sell", "Target 1", "Gap", "Stop", "Exit". shell.spec's announce-cue
    literals follow `CUE_LABEL`.
13. **Line colours.** The plan lines already match §3.3 and stay. New: `ChartPalette` gains `chart1` and
    `chart2`; MACD's pair uses them, and RSI moves from `accent` to `chart1`, so no amber line on a price
    chart is anything but an entry.
14. **Candles.** Every LightweightCharts candle chart (equity, trade, ticker) caps the body at 12px through the
    library's maximum bar spacing; the implementer checks the option exists in the installed 5.2.x and stops
    and reports if it does not. The fewer-than-12 rule applies to the equity chart only, counts the loaded
    set for the selected range (not the visible window) on every interval, and swaps the series when data
    loads, never mid-pan. The constant and the rule live in `equity-candles.model.ts` (v278 gate A13).
15. **Axes.** LightweightCharts charts set `layout.fontFamily` to the resolved `--font-mono`. `sb-line-chart`
    draws its axis labels and unit at its measured width (as `chart-width.ts` does), never as stretched SVG
    text. Exempt, because they label their values directly: sparklines, donut, gauge, bar list, heatmap,
    exposure strip. The histogram draws axes.
16. **Progress strips.** The route load bar moves from the bar's top edge to its bottom edge, where the scan
    strip already hangs.
17. **Width budget is declared, not measured,** as release 2 chose for toolbars: each band shows the items its
    row of §3.1 lists and the title ellipsises. The 96px figure becomes an audit check at 390, 640 and 1024.
    The Dashboard tape keeps its index tiles; the bar's indices repeat them by design.
18. **One back link per width.** The bar owns the parent link from 640; v278's `[page-back]` slot shows below
    640 only. (Recorded in the v278 plan's Handoff.)
19. **Static subtitles go entirely:** the 16 route `data.subtitle` strings, `RouteTitleService.subtitle`,
    `subtitleOf`, `Page.description` and the specs that pin them. Calendar day's caption stays (it carries
    data); Credit's description goes.
20. Release 1 edits `alarm-chip`, `live-strip` and `live-edge-tab` that release 3 deletes: expected churn.
