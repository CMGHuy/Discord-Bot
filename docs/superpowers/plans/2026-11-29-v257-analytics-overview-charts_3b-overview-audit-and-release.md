# v257 — Analytics overview charts, part 3b: overview layout audit and release

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-26-v255-chart-visualizations-design.md](../specs/2026-11-26-v255-chart-visualizations-design.md) (§2, §4, Tests: Layout audit)
**Index:** [2026-11-29-v257-analytics-overview-charts_0-index.md](2026-11-29-v257-analytics-overview-charts_0-index.md) — Global Constraints, Parallelisation, the task ledger and the Handoff (11–13) apply to every task here.

Tasks, in file order: V257-5 (audit rules), V257-5b (audit fixtures), V257-5c (audit browser half), V257-5d (runs, release), after V257-4c. They extend the audit files as V255-15 and V255-15b left them (plan v255 part 5); nothing of theirs is copied.

# Phase 4 — Audit and release

### Task V257-5: Overview audit rules: equity fullscreen, heatmap, day panel

**Model:** sonnet — pure verdict functions and fixtures with node tests; every reason, fact and threshold is decided below.

Split at 20 KB, as V255-15 was: this task holds the verdicts, V257-5b the fixtures, V257-5c drives the browser, V257-5d runs it and releases.

**Files:**
- Modify: `frontend/scripts/layout-audit-lib.mjs`
- Modify: `frontend/scripts/layout-audit-lib.test.mjs`

**Interfaces:**
- Consumes: V254-18 `OPEN_PROBES`, `TARGET_SELECTORS`, `openVerdict`, `MIN_TAP_PX`, `TOUCH_MAX_WIDTH`, `RAIL_MIN_WIDTH`; V255-15 `OPEN_PROBES.fullscreen` `{route, required, pill, open}`, `FULLSCREEN_RULES`, `brokenRules`, `within`, `EDGE`, `isPhoneWidth`, `outsideViewport`, `fullscreenVerdict`; V257-4 DOM and `dayTradesQuery`'s window.
- Produces (V257-5c consumes): a fullscreen probe may carry `chart` (selector, default `sb-trade-chart`), `charts` (how many, default 1), `layers: false` (no Layers menu), `analytics: true` (routed analytics fixtures); a detail probe may carry `analytics` and `day: true`; `heatVerdict(facts)`, `dayVerdict(facts)`, each `{reason, selector}[]`.

Decisions: V255-15's probes are extended, not copied, and its three entries keep their shape. With two charts only their sides are judged against the dialog: a short sheet scrolls them by design (V257-1d).

- [ ] **Step 1: Write the failing lib tests**

In `frontend/scripts/layout-audit-lib.test.mjs` add `dayVerdict, heatVerdict` to the lib import. In V254-18's `TARGET_SELECTORS` case (as V255-15 left it) the expected names gain `'day', 'show-trades'` at the end and the expected `always` names stay. V255-15's case `OPEN_PROBES.fullscreen covers the closed trade, the open plan and the ticker; only the plan carries the pill` becomes:

```js
test('OPEN_PROBES.fullscreen covers the closed trade, the open plan, the ticker and the overview pair; only the plan carries the pill', () => {
  assert.deepEqual(OPEN_PROBES.fullscreen.map((p) => [p.route, p.required, p.pill]), [
    ['/trades/:id?tab=chart', true, false], ['/plans/:plan', true, true], ['/watchlist/:symbol', true, false],
    ['/insights/analytics', true, false],
  ]);
  assert.equal(OPEN_SELECTORS.fullscreen, 'sb-chart-fullscreen dialog[open]');
  const [trade, , , overview] = OPEN_PROBES.fullscreen;
  assert.deepEqual([trade.chart, trade.charts, trade.layers, trade.analytics], [undefined, undefined, undefined, undefined]);
  assert.deepEqual([overview.chart, overview.charts, overview.layers, overview.analytics],
    ['.equity-panel sb-time-series', 2, false, true]);
});
```

Append:

```js
// v257: the overview's fullscreen pair, the daily-R heatmap and its day panel.
test('the day panel is a detail probe on the overview, on fixtures', () => {
  assert.deepEqual(OPEN_PROBES.detail.filter((p) => p.day).map((p) => [p.route, p.required, p.analytics, p.open]),
    [['/insights/analytics', true, true, ['.daily-panel button.day[tabindex="0"]']]]);
});

const pair = (over = {}) => full({ menus: [], layers: false, charts: 2, chartCount: 2, chartSelector: '.equity-panel sb-time-series', ...over });

test('fullscreenVerdict: a probe without layers needs no menu on a phone; every other still does', () => {
  assert.deepEqual(fullscreenVerdict(pair()), []);
  assert.deepEqual(reasons(fullscreenVerdict(full({ menus: [] }))), ['layers-not-opened']);
});

test('fullscreenVerdict: a pair is complete, inside the sides, and may scroll down', () => {
  assert.deepEqual(reasons(fullscreenVerdict(pair({ chartCount: 1 }))), ['chart-missing']);
  assert.deepEqual(fullscreenVerdict(pair({ chart: box(4, 120, 386, 1010) })), []);
  assert.deepEqual(reasons(fullscreenVerdict(pair({ chart: box(4, 120, 402, 890) }))), ['chart-past-edge']);
  assert.deepEqual(reasons(fullscreenVerdict(full({ chart: box(4, 120, 386, 1010) }))), ['chart-past-edge']);
});

test('fullscreenVerdict names the chart the probe looked for', () => {
  assert.deepEqual(fullscreenVerdict(pair({ chart: null, chartCount: 0 })),
    [{ reason: 'no-chart', selector: 'sb-chart-fullscreen dialog[open] .equity-panel sb-time-series' }]);
  assert.equal(fullscreenVerdict(full({ chart: null }))[0].selector, 'sb-chart-fullscreen dialog[open] sb-trade-chart');
  assert.equal(fullscreenVerdict(pair({ back: { closed: true, sameUrl: true, kept: false, scrolled: 0 } }))[0].selector,
    '.equity-panel sb-time-series');
});

const heat = (over = {}) => ({
  width: 390, days: 180, phone: true, cells: [{ width: 56, height: 44 }], stops: 1, newestFirst: true,
  grid: box(20, 0, 370, 2400), panel: box(10, 0, 380, 2500), scroll: null, overflowPx: 0, perRow: 5, ...over,
});
const wide = (over = {}) => heat({
  width: 1440, phone: false, cells: [{ width: 34, height: 28 }], newestFirst: false, perRow: null,
  grid: box(60, 0, 2200, 200), panel: box(50, 0, 1000, 300), scroll: { left: 1200, width: 2140, client: 940, right: 1000, overflowX: 'auto' }, ...over,
});

test('heatVerdict passes a phone, a tablet and a desktop grid', () => {
  assert.deepEqual(heatVerdict(heat()), []);
  assert.deepEqual(heatVerdict(wide({ width: 768, cells: [{ width: 44, height: 43.6 }] })), []);
  assert.deepEqual(heatVerdict(wide()), []);
  assert.deepEqual(heatVerdict(wide({ scroll: { left: 0, width: 900, client: 940, right: 1000, overflowX: 'auto' } })), []);
});

test('heatVerdict: no days is one finding, not six', () => {
  assert.deepEqual(reasons(heatVerdict(heat({ days: 0, cells: [], stops: 0, grid: null }))), ['heat-missing']);
});

test('heatVerdict: cell sizes by device', () => {
  assert.deepEqual(reasons(heatVerdict(heat({ cells: [{ width: 56, height: 44 }, { width: 43, height: 44 }] }))), ['day-cell-small']);
  assert.deepEqual(reasons(heatVerdict(wide({ width: 1023, cells: [{ width: 44, height: 40 }] }))), ['day-cell-small']);
  assert.deepEqual(reasons(heatVerdict(wide({ cells: [{ width: 34, height: 27 }] }))), ['day-cell-small']);
});

test('heatVerdict: orientation, order, five across, one tab stop', () => {
  assert.deepEqual(reasons(heatVerdict(heat({ phone: false }))), ['wrong-orientation']);
  assert.deepEqual(reasons(heatVerdict(wide({ phone: true }))), ['wrong-orientation']);
  assert.deepEqual(reasons(heatVerdict(heat({ newestFirst: false }))), ['wrong-week-order']);
  assert.deepEqual(reasons(heatVerdict(wide({ newestFirst: true }))), ['wrong-week-order']);
  assert.deepEqual(reasons(heatVerdict(heat({ perRow: 4 }))), ['not-five-across']);
  assert.deepEqual(reasons(heatVerdict(wide({ stops: 2 }))), ['not-one-tab-stop']);
});

test('heatVerdict: the page never scrolls sideways and the grid scrolls only in its own box, from the latest week', () => {
  assert.deepEqual(reasons(heatVerdict(heat({ overflowPx: 4 }))), ['sideways-scroll']);
  assert.deepEqual(reasons(heatVerdict(heat({ grid: box(20, 0, 384, 2400) }))), ['grid-past-panel']);
  assert.deepEqual(reasons(heatVerdict(heat({ scroll: { left: 0, width: 400, client: 350, right: 370, overflowX: 'auto' } }))), ['phone-scrolls-sideways']);
  const scroll = { left: 1200, width: 2140, client: 940, right: 1000, overflowX: 'auto' };
  assert.deepEqual(reasons(heatVerdict(wide({ scroll: { ...scroll, left: 0 } }))), ['not-at-latest-week']);
  assert.deepEqual(reasons(heatVerdict(wide({ scroll: { ...scroll, right: 1012 } }))), ['grid-past-panel']);
  assert.deepEqual(reasons(heatVerdict(wide({ scroll: { ...scroll, overflowX: 'visible' } }))), ['no-own-scroller']);
  assert.deepEqual(reasons(heatVerdict(wide({ scroll: null }))), ['no-own-scroller']);
});

const window_ = { status: 'closed', closed_from: '2026-11-20T00:00:00+00:00', closed_to: '2026-11-21T00:00:00+00:00' };
const dayFacts = (over = {}) => ({
  date: '2026-11-20', expected: 3, rows: 3, sentence: true, innerOverflowPx: 0, past: 0, dialog: box(0, 300, 390, 900),
  viewport: { width: 390, height: 900 }, link: window_, linkInView: true,
  closes: { Escape: { closed: true, focused: '2026-11-20' }, 'its button': { closed: true, focused: '2026-11-20' } },
  landed: { path: '/trades', requested: window_, note: 'Closed on 20 Nov 2026 (UTC)' },
  back: { sameUrl: true, days: 180, open: false }, ...over,
});

test('dayVerdict passes a day opened, closed twice, followed and left with Back', () => {
  assert.deepEqual(dayVerdict(dayFacts()), []);
});

test('dayVerdict stops at a panel that never opened', () => {
  assert.deepEqual(reasons(dayVerdict(dayFacts({ dialog: null }))), ['day-not-opened']);
});

test('dayVerdict: the content matches the day and fits', () => {
  assert.deepEqual(reasons(dayVerdict(dayFacts({ rows: 2 }))), ['wrong-trades']);
  assert.deepEqual(reasons(dayVerdict(dayFacts({ sentence: false }))), ['no-scope-sentence']);
  assert.deepEqual(reasons(dayVerdict(dayFacts({ innerOverflowPx: 3 }))), ['day-sideways-scroll']);
  assert.deepEqual(reasons(dayVerdict(dayFacts({ past: 1 }))), ['day-text-past-edge']);
  assert.deepEqual(reasons(dayVerdict(dayFacts({ linkInView: false }))), ['link-out-of-view']);
  assert.deepEqual(reasons(dayVerdict(dayFacts({ dialog: box(0, 300, 402, 900) }))), ['day-off-screen']);
});

test('dayVerdict: both ways out close it and return the focus', () => {
  const closes = (over) => reasons(dayVerdict(dayFacts({ closes: { ...dayFacts().closes, ...over } })));
  assert.deepEqual(closes({ Escape: { closed: false, focused: null } }), ['Escape-left-it-open']);
  assert.deepEqual(closes({ 'its button': { closed: true, focused: null } }), ['its-button-lost-the-focus']);
  assert.deepEqual(closes({ Escape: { closed: true, focused: '2026-11-18' } }), ['Escape-lost-the-focus']);
});

test('dayVerdict: the link carries the UTC day, the list asks for it and says so, Back returns', () => {
  assert.deepEqual(reasons(dayVerdict(dayFacts({ link: { ...window_, closed_to: '2026-11-22T00:00:00+00:00' } }))), ['wrong-window']);
  assert.deepEqual(reasons(dayVerdict(dayFacts({ link: null }))), ['wrong-window']);
  const landed = (over) => reasons(dayVerdict(dayFacts({ landed: { ...dayFacts().landed, ...over } })));
  assert.deepEqual(landed({ path: '/trades/x' }), ['wrong-landing']);
  assert.deepEqual(landed({ requested: null }), ['list-not-narrowed']);
  assert.deepEqual(landed({ requested: { ...window_, closed_from: null } }), ['list-not-narrowed']);
  assert.deepEqual(landed({ note: null }), ['window-not-named']);
  assert.deepEqual(reasons(dayVerdict(dayFacts({ back: { sameUrl: false, days: 0, open: false } }))), ['back-not-to-overview']);
  assert.deepEqual(reasons(dayVerdict(dayFacts({ back: { sameUrl: true, days: 180, open: true } }))), ['back-reopened-the-day']);
});
```

Run: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: FAIL — `heatVerdict` and `dayVerdict` are not exported.

- [ ] **Step 2: Extend the probes and the fullscreen rules**

In `frontend/scripts/layout-audit-lib.mjs`:

1. `OPEN_PROBES.detail` gains, as its last entry:

```js
    // v257: the heatmap's latest day, on fixtures; judged by heatVerdict and dayVerdict as well.
    Object.freeze({ route: '/insights/analytics', required: true, analytics: true, day: true, open: ['.daily-panel button.day[tabindex="0"]'] }),
```

2. `OPEN_PROBES.fullscreen` keeps its three entries and becomes `Object.freeze([...<its three, unchanged>, <this>])`:

```js
  fullscreen: Object.freeze([
    ...[['/trades/:id?tab=chart', false], ['/plans/:plan', true], ['/watchlist/:symbol', false]]
      .map(([route, pill]) => Object.freeze({ route, required: true, pill, open: ['sb-chart-toolbar button.fullscreen'] })),
    // v257: two sb-time-series, no Layers menu; the selector matches on the page and inside the dialog.
    Object.freeze({
      route: '/insights/analytics', required: true, pill: false, open: ['.equity-bar sb-chart-toolbar button.fullscreen'],
      chart: '.equity-panel sb-time-series', charts: 2, layers: false, analytics: true,
    }),
  ]),
```

3. `TARGET_SELECTORS` gains at its end:

```js
  Object.freeze({ name: 'day', selector: '.daily-panel button.day', always: false }),
  Object.freeze({ name: 'show-trades', selector: 'sb-daily-r-day-panel a.show', always: false }),
```

4. `brokenRules` takes a selector or a function of the facts:

```js
const brokenRules = (rules, facts) => rules.filter(([, , fails]) => fails(facts))
  .map(([reason, selector]) => ({ reason, selector: typeof selector === 'function' ? selector(facts) : selector }));
```

5. Above `FULLSCREEN_RULES`:

```js
const chartOf = (f) => f.chartSelector ?? 'sb-trade-chart';
const chartInDialog = (f) => `${FULLSCREEN} ${chartOf(f)}`;
const insideSides = (a, b) => a.left >= b.left - EDGE && a.right <= b.right + EDGE;
/** A pair scrolls in a short sheet by design: only its sides are judged. */
const chartFits = (f) => (f.charts > 1 ? insideSides : within)(f.chart, f.dialog);
const needsLayers = (f) => isPhoneWidth(f) && f.layers !== false;
```

   and the changed rows of `FULLSCREEN_RULES` (the others stay; `chart-missing` is new and follows `no-chart`):

```js
  ['no-chart', chartInDialog, (f) => !f.chart],
  ['chart-missing', chartInDialog, (f) => Boolean(f.chart) && f.charts > 1 && f.chartCount < f.charts],
  ['chart-past-edge', chartInDialog, (f) => Boolean(f.chart) && !chartFits(f)],
  ['layers-not-opened', LAYERS, (f) => needsLayers(f) && (f.menus.length === 0 || f.menus.includes(null))],
  ['back-rebuilt-the-page-chart', chartOf, (f) => !f.back.kept],
```

   `fullscreenVerdict`'s comment gains: "`chartSelector`, `charts` and `layers` are the probe's (v257); `chartCount` is how many charts the dialog shows."

- [ ] **Step 3: Add the heatmap and day rules**

Below `pillVerdict`:

```js
const DAY_BUTTON = '.daily-panel button.day';
const HEAT_SCROLL = '.daily-panel .scroll';
/** 44px on every touch or narrow screen, 28px with a mouse (spec v255 §2.3). */
const minCell = (f) => (f.width <= TOUCH_MAX_WIDTH ? MIN_TAP_PX : 28) - TARGET_SLACK_PX;
const gridPast = (f) => (isPhoneWidth(f) ? f.grid.right : f.scroll?.right ?? 0) > f.panel.right + EDGE;
const scrollsOwn = (f) => Boolean(f.scroll) && /^(auto|scroll)$/.test(f.scroll.overflowX);
const atLatest = (f) => f.scroll.left + f.scroll.client >= f.scroll.width - 1;
const HEAT_RULES = Object.freeze([
  ['day-cell-small', DAY_BUTTON, (f) => f.cells.some((c) => Math.min(c.width, c.height) < minCell(f))],
  ['wrong-orientation', '.daily-panel .weeks', (f) => f.phone !== isPhoneWidth(f)],
  ['wrong-week-order', '.daily-panel .weeks', (f) => f.newestFirst !== isPhoneWidth(f)],
  ['not-five-across', '.daily-panel .weeks', (f) => isPhoneWidth(f) && f.perRow !== 5],
  ['not-one-tab-stop', DAY_BUTTON, (f) => f.stops !== 1],
  ['sideways-scroll', 'document', (f) => f.overflowPx > 0],
  ['grid-past-panel', '.daily-panel', gridPast],
  ['phone-scrolls-sideways', HEAT_SCROLL, (f) => isPhoneWidth(f) && Boolean(f.scroll) && f.scroll.width > f.scroll.client + 1],
  ['no-own-scroller', HEAT_SCROLL, (f) => !isPhoneWidth(f) && !scrollsOwn(f)],
  ['not-at-latest-week', HEAT_SCROLL, (f) => !isPhoneWidth(f) && scrollsOwn(f) && !atLatest(f)],
]);

/** Verdict on the closed heatmap (spec v255 §2.3): `{ width, days, phone, cells, stops, newestFirst,
 *  perRow, grid, panel, scroll, overflowPx }`. `scroll` is null when the grid has no scroller. */
export const heatVerdict = (facts) =>
  (facts.days > 0 ? brokenRules(HEAT_RULES, facts) : [{ reason: 'heat-missing', selector: DAY_BUTTON }]);

const DAY_PANEL = 'sb-daily-r-day-panel';
const nextDate = (date) => new Date(Date.parse(`${date}T00:00:00Z`) + 86_400_000).toISOString().slice(0, 10);
const isDayWindow = (w, date) => w?.status === 'closed' && w.closed_from === `${date}T00:00:00+00:00`
  && w.closed_to === `${nextDate(date)}T00:00:00+00:00`;
const DAY_RULES = Object.freeze([
  ['wrong-trades', `${DAY_PANEL} ul.trades`, (f) => f.rows !== f.expected],
  ['no-scope-sentence', `${DAY_PANEL} .note`, (f) => !f.sentence],
  ['day-sideways-scroll', DAY_PANEL, (f) => f.innerOverflowPx > 0],
  ['day-text-past-edge', DAY_PANEL, (f) => f.past > 0],
  ['day-off-screen', DAY_PANEL, (f) => outsideViewport(f.dialog, f.viewport)],
  ['link-out-of-view', `${DAY_PANEL} a.show`, (f) => !f.linkInView],
  ['wrong-window', `${DAY_PANEL} a.show`, (f) => !isDayWindow(f.link, f.date)],
  ['wrong-landing', 'document', (f) => f.landed.path !== '/trades'],
  ['list-not-narrowed', 'document', (f) => !isDayWindow(f.landed.requested, f.date)],
  ['window-not-named', '.close-window', (f) => !f.landed.note],
  ['back-not-to-overview', 'document', (f) => !f.back.sameUrl || f.back.days === 0],
  ['back-reopened-the-day', DAY_PANEL, (f) => f.back.open],
]);

function closeFindings(facts) {
  return Object.entries(facts.closes).flatMap(([by, after]) => {
    const name = by.replace(/ /g, '-');
    if (!after.closed) return [{ reason: `${name}-left-it-open`, selector: DAY_PANEL }];
    return after.focused === facts.date ? [] : [{ reason: `${name}-lost-the-focus`, selector: DAY_BUTTON }];
  });
}

/** Verdict on the day panel (spec v255 §2.3): its content and geometry while open, both ways out
 *  (`closes`, by name), where its link lands (`landed`) and what Back returns to (`back`). */
export function dayVerdict(facts) {
  if (!facts.dialog) return [{ reason: 'day-not-opened', selector: DAY_PANEL }];
  return [...brokenRules(DAY_RULES, facts), ...closeFindings(facts)];
}
```

`TARGET_SLACK_PX` is a module constant already; if it stands below its first use at load time, move it up and nothing else.

Run: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: PASS, `fail 0`.

- [ ] **Step 4: Commit**

```bash
git add frontend/scripts/layout-audit-lib.mjs frontend/scripts/layout-audit-lib.test.mjs
git commit -m "feat(audit): rules for the equity fullscreen, the daily-R heatmap and its day panel (V257-5)"
```

### Task V257-5b: Overview audit fixtures

**Model:** sonnet — three pure payload builders with node tests.

Split from V257-5 at 20 KB.

**Files:**
- Modify: `frontend/scripts/layout-audit-lib.mjs`
- Modify: `frontend/scripts/layout-audit-lib.test.mjs`

**Interfaces:**
- Consumes: V255-3 payload shapes (`daily_r_body`, `r_histogram_body`) and the existing `AnalyticsEquityCurve`; V255-15 `DAY_S`.
- Produces (V257-5c and V257-5d consume): `analyticsFixture(name: 'equity-curve' | 'r-histogram' | 'daily-r')`; `ANALYTICS_API` (RegExp, group 1 is that name).

The fixtures use fixed dates (60 weeks ending Fri 20 Nov 2026), so a shot does not change with the day it is taken: 180 close days, so the P95 cap is on and the grid overflows at every width from 640; mean and median fall in one half-R bin (Handoff 13's by-eye check). The other overview payloads (`/analytics/performance`, the variance band) stay the replica's own: no probe judges them.

- [ ] **Step 1: Write the failing lib tests**

In `frontend/scripts/layout-audit-lib.test.mjs` add `ANALYTICS_API, analyticsFixture` to the lib import and append:

```js
test('ANALYTICS_API matches the three routed endpoints and nothing else', () => {
  const name = (path) => ANALYTICS_API.exec(path)?.[1] ?? null;
  assert.deepEqual(['equity-curve', 'r-histogram', 'daily-r'].map((n) => name(`/api/v1/analytics/${n}`)), ['equity-curve', 'r-histogram', 'daily-r']);
  assert.deepEqual(['performance', 'daily-r/x', 'heat-grid'].map((n) => name(`/api/v1/analytics/${n}`)), [null, null, null]);
});

test('the daily-R fixture: 60 weeks, 180 weekday closes, the last one busy; the same on every call', () => {
  const daily = analyticsFixture('daily-r');
  assert.deepEqual([daily.days.length, daily.closing_days, daily.as_of], [180, 180, '2026-11-20']);
  assert.ok(daily.days.every((d, i) => [1, 3, 5].includes(new Date(`${d.date}T00:00:00Z`).getUTCDay())
    && (i === 0 || d.date > daily.days[i - 1].date) && d.trades.length === d.n));
  const last = daily.days.at(-1);
  assert.deepEqual([last.date, last.n], ['2026-11-20', 3]);
  assert.ok(last.trades.some((t) => t.strategy.length > 30));
  assert.equal(daily.n, daily.days.reduce((sum, d) => sum + d.n, 0));
  for (const d of daily.days) assert.ok(Math.abs(d.r - d.trades.reduce((sum, t) => sum + t.r, 0)) < 1e-6);
  assert.deepEqual(analyticsFixture('daily-r'), daily);
});

test('the equity and histogram fixtures agree with the days', () => {
  const daily = analyticsFixture('daily-r');
  const equity = analyticsFixture('equity-curve');
  assert.equal(equity.points.length, daily.days.length);
  assert.ok(equity.points.every((p) => p.drawdown_r >= 0) && Math.max(...equity.points.map((p) => p.drawdown_r)) > 0);
  const hist = analyticsFixture('r-histogram');
  assert.deepEqual([hist.bins.length, hist.bins[0].lo, hist.bins[13].hi], [14, null, null]);
  assert.equal(hist.bins.reduce((sum, b) => sum + b.n, 0), hist.n);
  assert.equal(hist.n, daily.n);
  assert.deepEqual([hist.mean_r, hist.median_r].map((r) => Math.floor(r / 0.5)), [0, 0]);
  assert.ok([daily, equity, hist].every((b) => b.scope.ledger === 'main' && b.n >= 30));
});
```

Run: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: FAIL — `ANALYTICS_API` and `analyticsFixture` are not exported.

- [ ] **Step 2: Add the fixtures**

In `frontend/scripts/layout-audit-lib.mjs`, below `quoteFixture` (`DAY_S` is V255-15's module constant, above it):

```js
/** The overview's three routed endpoints; group 1 names the fixture. */
export const ANALYTICS_API = /\/api\/v1\/analytics\/(equity-curve|r-histogram|daily-r)(?:\?|$)/;

const FIXTURE_WEEKS = 60;
const FIXTURE_LAST_MONDAY = Date.UTC(2026, 10, 16);
const FIXTURE_TICKERS = ['AAPL', 'MSFT', 'SPY'];
const FIXTURE_STRATEGIES = ['RSI', 'Support/Resistance with volume profile confirmation', 'Fibonacci'];
/** Repeats every eleven trades: mean 0.255R, median 0.2R, both in [0, 0.5). */
const FIXTURE_R = [-1, 0.2, 1.6, -0.4, 0.1, -1, 2.2, 0.4, -1, 0.3, 1.4];
const round4 = (x) => Math.round(x * 10_000) / 10_000;
const sumR = (trades) => round4(trades.reduce((sum, t) => sum + t.r, 0));

/** Mon, Wed and Fri of sixty weeks; the last Friday has three closes, every other day one. */
function fixtureDays() {
  let k = 0;
  const count = (week, dow) => (week === FIXTURE_WEEKS - 1 && dow === 4 ? 3 : 1);
  const makeTrade = (_, i) => {
    const r = FIXTURE_R[k % FIXTURE_R.length];
    k += 1;
    return { trade_id: `fixture-${k}`, ticker: FIXTURE_TICKERS[i], strategy: FIXTURE_STRATEGIES[i], r };
  };
  return Array.from({ length: FIXTURE_WEEKS }, (_, week) => [0, 2, 4].map((dow) => {
    const at = FIXTURE_LAST_MONDAY - ((FIXTURE_WEEKS - 1 - week) * 7 - dow) * DAY_S * 1000;
    const trades = Array.from({ length: count(week, dow) }, makeTrade);
    return { date: new Date(at).toISOString().slice(0, 10), r: sumR(trades), n: trades.length, trades };
  })).flat();
}

function equityPoints(days) {
  let cum = 0;
  let peak = 0;
  return days.map((d) => {
    cum = round4(cum + d.r);
    peak = Math.max(peak, cum);
    return { date: d.date, cum_r: cum, drawdown_r: round4(peak - cum), cum_pnl: round4(cum * 100), cum_pct: cum };
  });
}

function fixtureBins(rs) {
  const edges = Array.from({ length: 13 }, (_, i) => -2 + i * 0.5);
  const bounds = [[null, -2], ...edges.slice(0, -1).map((lo, i) => [lo, edges[i + 1]]), [4, null]];
  return bounds.map(([lo, hi]) => ({ lo, hi, n: rs.filter((r) => (lo === null || r >= lo) && (hi === null || r < hi)).length }));
}

const FIXTURE_BODIES = {
  'daily-r': (days) => ({ days, closing_days: days.length, skipped_n: 0 }),
  'equity-curve': (days) => ({ points: equityPoints(days), points_n: days.length, fx_missing_count: 0 }),
  'r-histogram': (days) => {
    const rs = days.flatMap((d) => d.trades.map((t) => t.r)).sort((a, b) => a - b);
    const mean = (xs) => round4(xs.reduce((a, b) => a + b, 0) / xs.length);
    const mid = rs.length / 2;
    const median = rs.length % 2 ? rs[Math.floor(mid)] : round4((rs[mid - 1] + rs[mid]) / 2);
    return { bins: fixtureBins(rs), mean_r: mean(rs), median_r: median, mean_r_ex_top: mean(rs.slice(0, -1)), skipped_n: 0 };
  },
};

/** One overview payload; fixed dates, so a shot is the same whichever day it is taken. */
export function analyticsFixture(name) {
  const days = fixtureDays();
  return {
    ...FIXTURE_BODIES[name](days), as_of: days.at(-1).date, n: days.reduce((sum, d) => sum + d.n, 0),
    scope: { from: null, to: null, ledger: 'main', strategy: null, horizon: null, direction: null },
  };
}
```

Run: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: PASS, `fail 0`.

- [ ] **Step 3: Commit**

```bash
git add frontend/scripts/layout-audit-lib.mjs frontend/scripts/layout-audit-lib.test.mjs
git commit -m "feat(audit): fixed-date analytics fixtures for the overview probes (V257-5b)"
```

### Task V257-5c: Overview audit probes in the browser

**Model:** sonnet — browser probes over finished rules, every selector given; V255-15b's functions are widened, not copied.

Split from V257-5 at 20 KB.

**Files:**
- Modify: `frontend/scripts/layout-audit.mjs`
- Modify: `frontend/scripts/layout-audit-lib.test.mjs` (two wiring cases)
- Modify: `docs/claude/ui-design.md` (the layout-audit bullet)

**Interfaces:**
- Consumes: V257-5 and V257-5b everything they produce; V254-18 `measureOpen`, `openFinding`, `clickFirst`, `probeOpen` (clicks, judges, shoots, Escape), `auditOpen`, `OPEN_SETTLE_MS`; V255-15b `measureFullscreen`, `markPage`, `measureBack`, `openFactsOf`, `shot`, `rowFor`, `gotoWithChart`, `fullscreenFindings`, `pillFindings`, `probeFullscreen`, `CHART_API`, `CHART_WAIT_MS`; `ready`, `resolveRoute`; V257-4/4b DOM; V257-0 `DRAW_IN_CANVAS_MS`.
- Produces (V257-5d runs it): `--open detail,fullscreen` covers `/insights/analytics`; shots `<slug>@<width>-heatmap.png`, `…-open-detail.png` (the day panel), `…-day-list.png`, `…-open-fullscreen.png`.

Why the settle grows: V257-0's reveal runs 600 ms and the fullscreen `TradeChart` reveals when it opens, so a wait of exactly 600 ms measures its last frame. 800 ms outlasts it; the first wiring case ties the two numbers.

- [ ] **Step 1: Write the failing wiring cases**

Append to `frontend/scripts/layout-audit-lib.test.mjs`:

```js
test('every open-state wait outlasts the canvas reveal (V257-0)', () => {
  const settle = Number(/const OPEN_SETTLE_MS = (\d+);/.exec(readFileSync(join(HERE, 'layout-audit.mjs'), 'utf8'))[1]);
  const drawIn = readFileSync(join(HERE, '..', 'src', 'app', 'ui', 'motion', 'draw-in.ts'), 'utf8');
  const reveal = Number(/DRAW_IN_CANVAS_MS = (\d+)/.exec(drawIn)[1]);
  assert.ok(settle >= reveal + 100, `${settle} against a ${reveal} ms reveal`);
});

test('the audit page code reads the chart, the fixtures and the day from the probe', () => {
  const src = readFileSync(join(HERE, 'layout-audit.mjs'), 'utf8');
  for (const name of ['heatVerdict', 'dayVerdict', 'analyticsFixture', 'ANALYTICS_API', 'probe.layers', 'probe.charts', 'probe.day']) {
    assert.ok(src.includes(name), name);
  }
  assert.doesNotMatch(src, /querySelector\('sb-trade-chart'\)/);
});
```

Run: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: two FAILs (the new cases).

- [ ] **Step 2: Widen V255-15b's functions**

In `frontend/scripts/layout-audit.mjs` add `ANALYTICS_API`, `analyticsFixture`, `dayVerdict`, `heatVerdict` to the lib import, set `const OPEN_SETTLE_MS = 800;`, and replace `measureFullscreen`, `markPage`, `measureBack` and `gotoWithChart` by:

```js
/** The chart a fullscreen probe looks for, on the page and inside the dialog. */
const chartSelector = (probe) => probe.chart ?? 'sb-trade-chart';

/** Runs inside the page: the open fullscreen's geometry; `chart` is the box around every chart in it. Self-contained. */
function measureFullscreen({ shown, chart }) {
  const rect = (el) => {
    const r = el?.getBoundingClientRect();
    return r && r.width > 0 && r.height > 0 ? { left: r.left, right: r.right, top: r.top, bottom: r.bottom } : null;
  };
  const around = (a, b) => ({
    left: Math.min(a.left, b.left), right: Math.max(a.right, b.right), top: Math.min(a.top, b.top), bottom: Math.max(a.bottom, b.bottom),
  });
  const dialog = document.querySelector(shown);
  const boxes = dialog ? [dialog, ...dialog.querySelectorAll('.body, sb-chart-toolbar, .fs-pair')] : [];
  const charts = dialog ? [...dialog.querySelectorAll(chart)].map(rect).filter(Boolean) : [];
  return {
    dialog: rect(dialog),
    chart: charts.length ? charts.reduce(around) : null,
    chartCount: charts.length,
    innerOverflowPx: Math.max(0, ...boxes.map((el) => el.scrollWidth - el.clientWidth)),
    viewport: { width: document.documentElement.clientWidth, height: document.documentElement.clientHeight },
  };
}

/** Runs inside the page: marks the page's first chart and its canvas so a rebuild shows, and reads the scroll. */
function markPage(chartSel) {
  const chart = document.querySelector(chartSel);
  chart?.setAttribute('data-audit', 'page');
  chart?.querySelector('canvas')?.setAttribute('data-audit', 'page');
  const scroll = [...document.querySelectorAll('*')].reduce((sum, el) => sum + (el.closest('dialog') ? 0 : el.scrollTop), 0);
  return { url: location.href, scroll };
}

/** Runs inside the page after Back. Self-contained. */
function measureBack({ before, shown, chart }) {
  const scroll = [...document.querySelectorAll('*')].reduce((sum, el) => sum + (el.closest('dialog') ? 0 : el.scrollTop), 0);
  return {
    closed: document.querySelector(shown) === null,
    sameUrl: location.href === before.url,
    kept: [...document.querySelectorAll(chart)].some((el) => el.matches('[data-audit]') && el.querySelector('canvas[data-audit]')),
    scrolled: scroll - before.scroll,
  };
}

/** A probe's answers, so nothing it measures waits for a tick, local bars or the replica's book. */
async function routeFixtures(page, probe, row) {
  if (probe.analytics) {
    await page.route(ANALYTICS_API, (route) =>
      route.fulfill({ json: analyticsFixture(ANALYTICS_API.exec(route.request().url())[1]) }));
    return;
  }
  await page.route(CHART_API, (route) => {
    const ticker = decodeURIComponent(new URL(route.request().url()).pathname.split('/').pop());
    return route.fulfill({ json: chartFixture(ticker, row, Date.now()) });
  });
}

async function unrouteFixtures(page) {
  await page.unroute(CHART_API);
  await page.unroute(ANALYTICS_API);
}

async function gotoWithChart(page, probe, row, opts) {
  await routeFixtures(page, probe, row);
  await page.goto(`${opts.base}${resolveRoute(probe.route, opts.ids)}`, { waitUntil: 'load' });
  await page.waitForFunction(ready, null, { timeout: 30_000 }).catch(() => console.error(`  still loading: ${probe.route}`));
  const canvas = probe.chart || probe.day ? 'sb-time-series canvas' : 'sb-trade-chart .plot canvas';
  await page.locator(canvas).first().waitFor({ timeout: CHART_WAIT_MS }).catch(() => null);
  await page.waitForTimeout(OPEN_SETTLE_MS);
}
```

In `fullscreenFindings`:

- below `const phone = …` add `const chart = chartSelector(probe);` and `const layered = phone && probe.layers !== false;`;
- both `phone` conditions on `probeLayers` become `layered`;
- `page.evaluate(markPage)` becomes `page.evaluate(markPage, chart)`; `page.evaluate(measureFullscreen, OPEN_SELECTORS.fullscreen)` becomes `page.evaluate(measureFullscreen, { shown: OPEN_SELECTORS.fullscreen, chart })`; `measureBack`'s argument becomes `{ before, shown: OPEN_SELECTORS.fullscreen, chart }`;
- the final `fullscreenVerdict({ … })` gains `chartSelector: chart, charts: probe.charts ?? 1, layers: probe.layers,` after `...geometry, back,`.

In `probeFullscreen` the `finally` becomes `await unrouteFixtures(page);`. `pillFindings` is unchanged.

- [ ] **Step 3: Add the heatmap and day probe**

Above `auditOpen`:

```js
const DAY_STOP = '.daily-panel button.day[tabindex="0"]';

/** Runs inside the page: the closed heatmap, for heatVerdict. Self-contained. */
function measureHeat() {
  const rect = (el) => {
    const r = el?.getBoundingClientRect();
    return r && r.width > 0 && r.height > 0 ? { left: r.left, right: r.right, top: r.top, bottom: r.bottom } : null;
  };
  const days = [...document.querySelectorAll('.daily-panel button.day')];
  const weeks = document.querySelector('.daily-panel .weeks');
  const scroll = document.querySelector('.daily-panel .scroll');
  const cells = [...document.querySelectorAll('.daily-panel .weeks :is(.day, .empty-day)')];
  const top = cells[0]?.getBoundingClientRect().top;
  const root = document.documentElement;
  const main = document.querySelector('main');
  return {
    days: days.length,
    phone: Boolean(weeks?.classList.contains('phone')),
    cells: days.map((d) => ({ width: d.getBoundingClientRect().width, height: d.getBoundingClientRect().height })),
    stops: days.filter((d) => d.tabIndex === 0).length,
    newestFirst: days.length > 0 && days[0].dataset.date > days[days.length - 1].dataset.date,
    perRow: cells.filter((c) => Math.abs(c.getBoundingClientRect().top - top) < 1).length,
    grid: rect(weeks),
    panel: rect(document.querySelector('.daily-panel')),
    scroll: scroll && {
      left: scroll.scrollLeft, width: scroll.scrollWidth, client: scroll.clientWidth,
      right: scroll.getBoundingClientRect().right, overflowX: getComputedStyle(scroll).overflowX,
    },
    overflowPx: Math.max(0, root.scrollWidth - root.clientWidth, document.body.scrollWidth - document.body.clientWidth,
      main ? main.scrollWidth - main.clientWidth : 0),
  };
}

/** Runs inside the page: the open day panel, for dayVerdict. Self-contained. */
function measureDay() {
  const dialog = document.querySelector('sb-daily-r-day-panel dialog[open]');
  const r = dialog?.getBoundingClientRect();
  const link = dialog?.querySelector('a.show');
  const l = link?.getBoundingClientRect();
  const query = link ? Object.fromEntries(new URL(link.href).searchParams) : null;
  const viewport = { width: document.documentElement.clientWidth, height: document.documentElement.clientHeight };
  const boxes = dialog ? [dialog, ...dialog.querySelectorAll('.body, ul.trades, li')] : [];
  return {
    dialog: r ? { left: r.left, right: r.right, top: r.top, bottom: r.bottom } : null,
    rows: dialog?.querySelectorAll('ul.trades > li').length ?? 0,
    sentence: Boolean(dialog?.querySelector('.note')?.textContent.includes('Trades list shows every close that day')),
    innerOverflowPx: Math.max(0, ...boxes.map((el) => el.scrollWidth - el.clientWidth)),
    past: dialog ? [...dialog.querySelectorAll('span, p, a, h2')].filter((el) => el.getBoundingClientRect().right > r.right + 1).length : 0,
    link: query,
    linkInView: Boolean(l && l.height > 0 && l.top >= r.top - 1 && l.bottom <= viewport.height + 1),
    viewport,
  };
}

/** Runs inside the page after a close: whether it closed and which day has the focus. */
function measureDayClosed() {
  return {
    closed: document.querySelector('sb-daily-r-day-panel dialog[open]') === null,
    focused: document.activeElement?.closest('button.day')?.dataset.date ?? null,
  };
}

/** Press `selector` the way the device does, then let the drawer settle. */
async function press(page, selector, touch) {
  await clickFirst(page, [selector], touch).catch((error) =>
    console.error(`  day panel: cannot press ${selector} (${String(error).split('\n')[0]})`));
  await page.waitForTimeout(OPEN_SETTLE_MS);
}

/** Follow "Show these trades": the list's own request, the page it lands on, the way back. */
async function followDayLink(page, probe, width, opts) {
  const before = page.url();
  const isList = (request) => {
    const url = new URL(request.url());
    return url.pathname === '/api/v1/trades' && url.searchParams.has('closed_from');
  };
  const asked = page.waitForRequest(isList, { timeout: CHART_WAIT_MS }).catch(() => null);
  await press(page, 'sb-daily-r-day-panel a.show', width <= TOUCH_MAX_WIDTH);
  const request = await asked;
  await page.locator('.close-window').first().waitFor({ timeout: 5000 }).catch(() => null);
  const landed = {
    path: new URL(page.url()).pathname,
    requested: request && Object.fromEntries(new URL(request.url()).searchParams),
    note: await page.locator('.close-window span').first().textContent({ timeout: 500 }).catch(() => null),
  };
  await shot(page, probe, width, 'day-list', opts);
  await page.goBack({ waitUntil: 'commit', timeout: 5000 }).catch(() => null);
  await page.locator(DAY_STOP).first().waitFor({ timeout: CHART_WAIT_MS }).catch(() => null);
  const back = await page.evaluate(() => ({
    days: document.querySelectorAll('.daily-panel button.day').length,
    open: document.querySelector('sb-daily-r-day-panel dialog[open]') !== null,
  }));
  return { landed, back: { ...back, sameUrl: page.url() === before } };
}

/** The heatmap at rest, then probeOpen on its latest day (it ends with Escape), then the day's own checks. */
async function dayFindings(page, kind, probe, width, opts) {
  const finding = openFinding('day', width);
  const touch = width <= TOUCH_MAX_WIDTH;
  await page.locator('.daily-panel').first().scrollIntoViewIfNeeded({ timeout: 2000 }).catch(() => null);
  const heat = heatVerdict({ ...(await page.evaluate(measureHeat)), width }).map(openFinding('heatmap', width));
  await shot(page, probe, width, 'heatmap', opts);
  const open = await probeOpen(page, kind, probe, width, opts);
  const escape = await page.evaluate(measureDayClosed);
  await press(page, DAY_STOP, touch);
  const facts = await page.evaluate(measureDay);
  if (!facts.dialog) return [...heat, ...open, ...dayVerdict(facts).map(finding)];
  await press(page, 'sb-daily-r-day-panel button.close', touch);
  const button = await page.evaluate(measureDayClosed);
  const last = analyticsFixture('daily-r').days.at(-1);
  await press(page, DAY_STOP, touch);
  const followed = await followDayLink(page, probe, width, opts);
  const verdict = dayVerdict({
    ...facts, ...followed, date: last.date, expected: last.n, closes: { Escape: escape, 'its button': button },
  });
  return [...heat, ...open, ...verdict.map(finding)];
}

async function probeDay(page, kind, probe, width, opts) {
  try {
    await gotoWithChart(page, probe, null, opts);
    return await dayFindings(page, kind, probe, width, opts);
  } finally {
    await unrouteFixtures(page);
  }
}

/** Which probe function a probe takes: the day panel, a fullscreen, or V254-18's plain open state. */
function runProbe(page, kind, probe, width, opts) {
  if (probe.day) return probeDay(page, kind, probe, width, opts);
  if (kind === 'fullscreen') return probeFullscreen(page, probe, width, opts);
  return probeOpen(page, kind, probe, width, opts);
}
```

In `auditOpen`'s inner loop the push becomes `findings.push(...(await runProbe(page, kind, probe, width, opts)));`. In the header comment the `open` line gains `on the overview the daily-R heatmap, its day panel (both ways out, its link and Back) and the equity fullscreen, on fixed analytics fixtures`.

Run: `node --check frontend/scripts/layout-audit.mjs && node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: no syntax error; `fail 0`.

- [ ] **Step 4: Document the option**

In `docs/claude/ui-design.md`, in the sentence V255-15b inserted, `chart fullscreen on the trade, plan and ticker pages (Layers menu below 640, browser Back, and the live pill's STALE and CLOSED states at the entry price, all on routed fixtures)` becomes `chart fullscreen on the trade, plan and ticker pages (Layers menu below 640, browser Back, and the live pill's STALE and CLOSED states at the entry price) and, on the Analytics overview, the equity fullscreen, the daily-R heatmap and its day panel, all on routed fixtures`.

- [ ] **Step 5: Commit**

```bash
git add frontend/scripts/layout-audit.mjs frontend/scripts/layout-audit-lib.test.mjs docs/claude/ui-design.md
git commit -m "feat(audit): browser probes for the overview's equity fullscreen, heatmap and day panel (V257-5c)"
```

### Task V257-5d: Overview audit runs, screenshots, release

**Model:** sonnet — scripted runs with stated pass criteria and the documented release ritual.

Split from V257-5 at 20 KB.

**Files:**
- Modify only if justified (Step 2): `frontend/scripts/layout-audit.allow.json`
- Modify: `docs/superpowers/specs/2026-11-26-v255-chart-visualizations-design.md` (`### V257-5` under `## Results`)
- Modify: `VERSION.json` (ui minor only), `swingbot/admin/version_history.json` (regenerated)
- Modify only if Step 5 names one: a guide chapter under `docs/guide/`, a skill under `.claude/skills/` with its Codex mirror

**Interfaces:**
- Consumes: V257-5c's CLI and shots; V257-5b `analyticsFixture`, `ANALYTICS_API`; V254-18 `ui_screenshot_diff.py capture --widths`; V252-2 `capture --label L (--record-har | --replay-har)`; V255-15c's build traps and release shape; `scripts/dev/build_version_matrix.py`; `scripts/dev/guide_sources.py <base>..<head>`; `scripts/dev/skill_citations.py`; `scripts/dev/sync_codex.py`.
- Produces: the spec's `### V257-5` results and the ui minor release.

- [ ] **Step 1: Build and serve the final tree**

Run `/replicate-prod-db` first unless a sibling task of this session already synced. `.env`'s `DATABASE_URL` wins over one exported in the shell: check that it points at the shared `swing-db` (port 56789) and never print the value:

```bash
python - <<'EOF'
from urllib.parse import urlsplit
from dotenv import dotenv_values
print("replica port ok:", urlsplit(dotenv_values(".env").get("DATABASE_URL") or "").port == 56789)
EOF
mkdir -p logs/v257
npm --prefix frontend run build > logs/v257/build.txt 2>&1; echo "build exit $?"
grep -n -i "budget\|exceeded" logs/v257/build.txt
rm -rf swingbot/admin/static/app && mkdir -p swingbot/admin/static/app
cp -r frontend/dist/frontend/browser/. swingbot/admin/static/app/
```

Expected: `replica port ok: True` (otherwise stop: `BLOCKED: .env does not point at the replica`), `build exit 0`, no budget line. A stale `static/app` is the trap: an audit of yesterday's bundle passes or fails for nothing. Start `python admin_ui.py` in the background (Bash `run_in_background`) and wait until `python -c "import urllib.request; print(urllib.request.urlopen('http://localhost:1234/app/', timeout=10).status)"` prints `200`. The audit signs in from `.env` inside its own process when the profile has no session; the profile allows one browser, so the runs below never overlap.

- [ ] **Step 2: Run the audit at the six widths, one width per run**

Every route and open state runs, not the overview alone: `OPEN_SETTLE_MS` and the trades page changed too. One run per width and theme, so a cut-off run resumes at the first one without a `.ok` marker. Run it with Bash `run_in_background`:

```bash
for theme in graphite navy; do
  for w in 390 768 1023 1024 1440 1920; do
    tag="$theme-$w"
    [ -f "logs/v257/audit-$tag.ok" ] && continue
    node frontend/scripts/layout-audit.mjs --base http://localhost:1234 --widths "$w" --theme "$theme" \
      --open detail,dialog,fullscreen --out "logs/v257/audit-$tag" > "logs/v257/audit-$tag.log" 2>&1 \
      && touch "logs/v257/audit-$tag.ok"
    echo "$tag: $(grep -m1 '^layout audit' "logs/v257/audit-$tag.log")"
  done
done
```

Expected: twelve lines, each `0 unallowed`. Reading a red one:

- Exit 2 is a setup fault (session, server, no data for a placeholder): fix it and re-run, never skip a width.
- An `open` finding whose text is `heatmap`, `day`, `detail` or `fullscreen` on `/insights/analytics`, or any finding on an element under `.equity-panel`, `.r-panel`, `.daily-panel`, `sb-daily-r-heatmap`, `sb-daily-r-day-panel` or `.close-window`, is a v257 defect: fix it in its component with a spec case (`node frontend/scripts/ng-test.mjs frontend --include <spec>`), commit `fix(ui): <what> (V257-5d)`, rebuild and copy (Step 1), delete that run's `.ok` and re-run. Findings on more than one page: stop with `BLOCKED: layout audit findings on <n> pages: <route @width reason …>` so the controller adds one task per page (`ui-design.md` § UI tasks).
- A finding inside a chart canvas or lightweight-charts' own DOM gets a row in `layout-audit.allow.json` (`route`, `width`, `check`, `selector` exactly as printed, `reason`, today's date) and a line in the Results. `open` findings are never allowed.
- A finding at 1023, 1024 or 1920 in code v257 did not touch may go to the allow-list the same way (V254-18's rule).

- [ ] **Step 3: The checks by eye, and the landscape phone**

A landscape phone is none of the six widths. This takes two shots there, and the R distribution at 390 (its mean and median in one bin), on the same fixtures, with the profile the audit just signed in:

```bash
cat > logs/v257/landscape.mjs <<'EOF'
import { createRequire } from 'node:module';
import { homedir } from 'node:os';
import { join } from 'node:path';
import { ANALYTICS_API, analyticsFixture } from '../../frontend/scripts/layout-audit-lib.mjs';
const { chromium } = createRequire(new URL('../../frontend/package.json', import.meta.url))('playwright');
const profile = join(process.env.LOCALAPPDATA ?? join(homedir(), '.cache'), 'swingbot-playwright', 'profile');
const context = await chromium.launchPersistentContext(profile, {
  headless: true, viewport: { width: 844, height: 390 }, hasTouch: true, serviceWorkers: 'block',
});
const sideways = () => document.documentElement.scrollWidth - document.documentElement.clientWidth;
try {
  const page = context.pages()[0] ?? await context.newPage();
  await page.route(ANALYTICS_API, (r) => r.fulfill({ json: analyticsFixture(ANALYTICS_API.exec(r.request().url())[1]) }));
  await page.goto('http://localhost:1234/insights/analytics', { waitUntil: 'load' });
  await page.locator('.equity-bar sb-chart-toolbar button.fullscreen').tap({ timeout: 30000 });
  await page.waitForTimeout(900);
  await page.screenshot({ path: 'logs/v257/landscape-fullscreen.png', animations: 'disabled' });
  console.log('fullscreen sideways px:', await page.evaluate(sideways));
  await page.goBack();
  await page.locator('.daily-panel button.day[tabindex="0"]').tap({ timeout: 10000 });
  await page.waitForTimeout(900);
  await page.screenshot({ path: 'logs/v257/landscape-day.png', animations: 'disabled' });
  console.log('day sideways px:', await page.evaluate(sideways));
  await page.keyboard.press('Escape');
  await page.setViewportSize({ width: 390, height: 900 });
  await page.waitForTimeout(900);
  await page.locator('.r-panel').screenshot({ path: 'logs/v257/r-panel-390.png', animations: 'disabled' });
} finally {
  await context.close();
}
EOF
node logs/v257/landscape.mjs
```

Expected: `0` twice. Then look at four shots, no more (`ui-design.md`: at most four image reads):

1. `logs/v257/r-panel-390.png`: the mean and the median label on one histogram bar both readable, the bin label column not squeezing the bars.
2. `logs/v257/audit-graphite-390/insights_analytics@390-open-detail.png`: the day sheet, its long strategy name wrapped, link and sentence readable.
3. `logs/v257/landscape-fullscreen.png`: the pair at its floors, scrolling inside the sheet.
4. `logs/v257/audit-graphite-1440/insights_analytics@1440-heatmap.png`: the latest week at the right edge, the legend under the grid.

The halo shows only when the latest point changes, which fixtures do not do: its position is `time-series.spec.ts`'s, and the Results say `halo: spec only`.

- [ ] **Step 4: The v252 screenshot script at the same widths**

The HAR set of v255 was recorded on the old overview, so this records its own. The two commands resume by themselves (`done.json` per shot):

```bash
python scripts/dev/ui_screenshot_diff.py capture --label v257-rec --record-har --widths 390,768,1023,1024,1440,1920 > logs/v257/shots-rec.txt 2>&1; echo "rec exit $?"
python scripts/dev/ui_screenshot_diff.py capture --label v257 --replay-har --widths 390,768,1023,1024,1440,1920 > logs/v257/shots.txt 2>&1; echo "replay exit $?"
```

Expected: both exit 0; shots in `logs/v252-shots/v257/`. Stop the background `admin_ui.py` afterwards. No rollback note: v257 ships no migration and no server change, so the image-only path of `DEPLOY_HETZNER.md` applies.

- [ ] **Step 5: Guide sources and skills**

```bash
python scripts/dev/guide_sources.py main..HEAD
python scripts/dev/skill_citations.py; echo "citations exit $?"
git grep -n -E "layout-audit|r_multiples|sb-histogram|time-scale-sync|trades\.routes|queryFor|activeFilterCount" -- .claude/skills .claude/agents AGENTS.md
```

- A chapter it names: update the text where v257 changed what a reader sees, set `reviewed_for` to the bot version in `VERSION.json`, run `python scripts/dev/testrun.py file tests/admin/test_guide_chapters.py` and `... file tests/admin/test_guide_chapter_text.py` (`0 failed`), commit `docs(guide): <chapter> for v257 (V257-5d)`. `guide: no chapter sources touched`: write that line into the Results and, for `/close-out`, `guide: no reader-visible change`.
- `citations exit 0` is required. A skill or agent line the diff made wrong is fixed, then `python scripts/dev/sync_codex.py` and `python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py` (`0 failed`), one commit `docs(skills): align <skill> with v257 (V257-5d)`. Nothing wrong: `skills: none affected` in the Results.

- [ ] **Step 6: Bump, results, regenerate**

Plan v255 bumped before this. Read `VERSION.json` now; only `ui` and `ui_updated` change:

```bash
python - <<'EOF'
import datetime, json, pathlib
p = pathlib.Path("VERSION.json")
v = json.loads(p.read_text(encoding="utf-8"))
before = v["ui"]
major, minor, _ = (int(x) for x in v["ui"].split("."))
v["ui"] = f"{major}.{minor + 1}.0"
v["ui_updated"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H-%M-%S")
p.write_text(json.dumps(v, indent=2) + "\n", encoding="utf-8")
print("ui", before, "->", v["ui"], "(bot", v["bot"], "unchanged)")
EOF
git diff --stat -- VERSION.json
```

Expected: one file, two changed lines. Append under the spec's `## Results`, every bracket filled:

```markdown
### V257-5 — Analytics overview layout audit and release (<YYYY-MM-DD>)

- Audit with `--open detail,dialog,fullscreen` at 390/768/1023/1024/1440/1920: graphite [n] unallowed, navy [n] unallowed; allow-list entries added: [list or "none"].
- Equity fullscreen: both charts, no Layers menu, Back closes only it. Landscape phone 844x390: [0] px sideways, pair scrolls in the sheet [yes/no].
- Daily-R heatmap: cells 44px up to 1023 and 28px above, weeks as rows at 390, own scroller from the latest week elsewhere. Day panel: Escape and Close return the focus; its link asks the list for one UTC day; Back returns to the overview.
- By eye: mean/median on one bar [..], bin labels at 390 [..], halo [..]. Defects fixed: [commits or "none"].
- `OPEN_SETTLE_MS` 800 against the 600 ms canvas reveal. Screenshots: label `v257`, [n] shots.
- Guide: [output of guide_sources.py]. Skills: [none affected / list].
- Release: [printed line]. No migration: an image-only rollback is enough.
```

Commit the results, then the bump (the generator reads `git log` for `VERSION.json`; an uncommitted bump is recorded as `working tree`), then the regenerated history with the same summary:

```bash
git add docs/superpowers/specs/2026-11-26-v255-chart-visualizations-design.md frontend/scripts/layout-audit.allow.json
git commit -m "docs(v257): results -- overview layout audit, heatmap and day panel, screenshots (V257-5d)"
git add VERSION.json
git commit -m "release(ui): <ui> -- Analytics overview: drawdown scale, half-R distribution, daily-R heatmap with a day panel"
python scripts/dev/build_version_matrix.py
python scripts/dev/testrun.py file tests/scripts/test_build_version_matrix.py
git add swingbot/admin/version_history.json
git commit -m "chore(ui): <ui> -- Analytics overview: drawdown scale, half-R distribution, daily-R heatmap with a day panel"
git status --short
```

Replace `<ui>` with the printed version. Expected: the matrix test passes (`0 failed`); `git status --short` prints nothing (`logs/` and `swingbot/admin/static/app/` are git-ignored; an unchanged allow-list adds nothing). No full suite and no whole frontend run: CI runs them after the push, and the controller watches it.
