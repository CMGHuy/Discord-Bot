# v277 — Trading desk: the admin UI's design system

**Version:** ui 1.62.0 · bot 2.24.3
**Bump:** ui minor · bot patch — ui: every page gets a new default look, new controls and a new top bar. bot: the Discord chart PNGs are recoloured (`chart_style.THEME`, `STYLE_VERSION`); no alert, plan or trade changes.
**Edge:** none (integrity) — nothing scanned, alerted, sized or traded changes
**Screen:** exempt (integrity)
**Panel:** ux-designer, senior-engineer, veteran-trader
**Status:** design approved by the partner 2026-12-16 from mockups; spec written the same day on Opus.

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
  chooses. `index.html`'s pre-paint script applies the same rule, its ground and `theme-color`
  included. So a browser that explicitly stored Dark blue keeps it, and every other one changes.
- The switch, palette item and profile-menu row read "Trading desk / Dark blue".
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

- **Why not the mockup's amber and orange.** `#e0a63a` and `#f28b4b` are OKLab dE 7.6 apart. The
  charts draw the entry line in `--accent` and the working stop in `--warn`, and the repo requires
  roles drawn together to be at least 10 apart. The pair above is 12.8 apart and at least 12.6 from
  `--pos`, `--neg`, `--info`, `--quality-4` and every `--chart-*` series.
- Dark blue keeps its v240 colours, with `--warn` at `#fe9d4a` (11.5 from its nearest neighbour, 6.11:1
  on its overlay). Its accent stays sky blue.
- The valence rule stands: `--pos` good, `--neg` bad, `--warn` caution, `--accent` interactive,
  `--info` neutral. Brand and interactive are one colour by decision.
- **`--warn` is for a state that changes what the reader should do**, always with an icon and words.
  "All-time", "thin sample" and an ordinary age move to `--text-muted`. Every current `--warn` reader
  (64 files) is classified keep or mute in the plan, not swept blindly.
- `THEME` in `chart_style.py` follows the Trading desk tokens byte for byte, with a new
  `STYLE_VERSION` and `STYLE_PINS` entry and a regenerated `resolved_tokens.json`.

### 1.3 Type

- **IBM Plex Sans** (400, 500, 600) for words and **IBM Plex Mono** (400, 500, 600) for figures,
  self-hosted WOFF2 under `swingbot/admin/static/vendor/`, with the OFL licence text and
  metric-matched fallbacks, as Jost is today. Latin and latin-ext. The Jost files go when nothing
  reads them. No font is loaded from a third party.
- `--font-num`, `--font-figure` and `--font-mono` are Plex Mono; every reader keeps `tabular-nums`.
- Sizes at 100%: micro 12.5, chip 12.5, table 13.5, body 14, control 14 (16 on touch), subhead 15,
  title 20, metric 22, hero 38. The floor inside micro, chip and table is 12.5px, so 90% never goes
  below it.
- Normal case everywhere: `text-transform: uppercase` leaves all 37 files, and positive
  letter-spacing with it. Acronyms are typed in capitals.
- Weights are 400, 500 and 600 only.

### 1.4 Shape and spacing

- `--panel-radius`, `--panel-inner-radius` and `--chip-radius` are 3px, `--radius-sm` 2px.
  `--pill-radius` stays for switches, bars and status dots.
- `--section-gap` is 12 on desktop and 12 on phone and tablet; `--panel-pad` 14, 14, 12.
- `--row-h` is 34 dense and 44 comfortable or touch; `--control-h` is 32 and 44.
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

- `sb-select` keeps its inputs and outputs, so its 12 callers do not change. On a fine pointer it
  renders a button and listbox following the WAI-ARIA select-only combobox pattern: arrows, Home, End,
  type-ahead, Enter, Escape, Tab, `aria-activedescendant`, and focus returned on close.
- **On a coarse pointer, or below 640px, it keeps the native `<select>`**, which is better there.
- `sb-date-range` becomes one control: presets (Today, This week, This month, All) and "Choose dates",
  which opens a two-field panel. Coarse pointers keep native date inputs inside that panel. Emitted
  values and URL parameters do not change.
- Popovers stay inside the viewport and above drawers and split views, and close on route change.

### 2.3 Filters

`sb-filter-bar` is one row: the caller's primary filters, then **More filters (n)**, where n counts the
active hidden ones. It opens a popover from 1024px and the existing sheet below. An active hidden
filter is always visible as a removable chip.

### 2.4 Tables

- One line per row. A price cell shows the figure; its age appears only when it is stale by the rules
  in `ui/freshness.ts`, as a warning icon whose hint gives the age. The exact age stays in the detail.
- Figures are right-aligned and text left-aligned, headers included. Symbol is the first column; the
  short id moves to the detail and the optional columns.
- **Stop-to-target bar** (`sb-price-ladder`): stop, entry, target and the last price on one line. It
  reads `position-progress.ts` and adds no new arithmetic. After TP1 it uses the working stop; with
  no live price it draws no marker. It has a text alternative, and the stop and target prices stay
  readable in the row or its hint.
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

Removed, with their directives, tokens, keyframes and tests: count-up, page and tab slides, staggered
entrances, row insert and leave motion, shimmer, halo, pulse and blink. The route cross-fade goes too.

**Row cues stay, without movement.** The kinds, priority, seen-store and announcements in
`ui/attention/attention.ts` do not change. The halo becomes a steady 3px edge plus a worded label:
`NEW` New, `FILLED` Filled, `TP1` Target 1 hit, `TP2` Target 2 hit, `STOP` Stop hit, `GAP` Gapped past
stop, `EXPIRED` Expired, `NEAR` Near stop, `STALE` Old price. The edge is `--neg` for stop and gap,
`--warn` for near and stale, and `--accent` for the rest. Event cues last until the trade is opened,
as today; near and stale last while true. `prefers-reduced-motion` still removes all movement.

## 3. Release 3: top bar and charts

### 3.1 One bar

- 48px, 56 on touch: page title or breadcrumb, S&P 500, Nasdaq 100 and VIX (S&P 500 only on tablet,
  none on phone), the status button, search, and the profile menu. `sb-page` stops drawing the title
  and description; the one `<h1>` moves to the bar. Page actions and section tabs stay in the page.
- The wordmark shows on the sign-in page and in the rail's logo hint. The theme button moves to the
  profile menu at every width. The viewer's read-only badge stays in the bar.
- `sb-tape` renders on the Dashboard only, under the bar, from 640px.

### 3.2 Status button

It replaces the trend strip, tape state, shock and intraday pills, alarm and killswitch chips, live
strip and docked Live column. Its label is the **most serious** current state, in this order:
killswitch engaged or unknown; bot or stream down; market shock; prices stopped; trend other than
normal; market phase. A dot carries the tone and the words carry the meaning.

Opening it shows trend and its figures, VIX, last scan, risk in use against the cap, orders waiting,
killswitch and voice, then "Open activity", which opens the existing Live panel as a drawer (a sheet
below 1024px). Each row links to the page that owns it. The label is announced politely when it
changes, assertively for the killswitch.

**Full-width banners remain** for the killswitch engaged or unavailable, a market shock, and prices
paused by the refresher. They are never only inside the menu.

**Voice:** browsers need a tap on each page load before they speak (v227). When voice is on and that
tap is still needed, a visible "Enable voice" button stays in the bar. Otherwise voice lives in the menu.

### 3.3 Charts

- Every chart with an x or y quantity draws its axes and names its unit. Sparklines stay bare.
- Candle bodies are at most 12px wide. An equity range with fewer than 12 candles draws as a line.
- Entry is `--accent`, the working stop `--warn`, the original stop `--neg` and targets `--pos`, as today,
  each with its labelled price. MACD's pair becomes `--chart-1` and `--chart-2`, so an amber line on a
  price chart is always an entry.
- Range, interval, indicators and fullscreen use one toolbar component at every call site. Its buttons
  stop being a second button style.

## Testing and acceptance

Each release merges on its own, and only when:

- Unit tests for what changed are green. Tests that pin the old look (`tokens`, `contrast`,
  `primitives`, `fonts`, `motion-css`, `motion-home`, `motion-starts`, `scss-foundation`,
  `chart-palette`, `hit-area` and `row-motion` specs; `test_chart_theme.py`, `test_dump_tokens.py`,
  `test_vendored_fonts.py`) are rewritten to the new rule or deleted with their feature, never skipped.
- `contrast.spec.ts` covers both themes: 4.5:1 for text, 3:1 for control borders. A distance gate holds
  accent, warn, pos, neg and info at dE 10 or more in **both** themes, not only for chart series.
- New gates: no `text-transform: uppercase`; no weight outside 400, 500 and 600; no text token below
  12.5px at any zoom step; no keyframe outside the §2.6 list.
- The layout audit exits 0 at 390, 768 and 1440 in both themes, with `--open detail,dialog,fullscreen`
  for releases 2 and 3 and `--mid-transition` for release 2.
- `ui_screenshot_diff.py` captures before and after for every route, and the partner sees the
  Dashboard, Trades and trade detail of each release before it deploys.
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
| Plex Mono is wide and clips tables | Measured at 1440 and 768 in release 1, before tables change |
| Old controls look odd in release 1 | Accepted for the gap between releases; the layout audit must still pass |
