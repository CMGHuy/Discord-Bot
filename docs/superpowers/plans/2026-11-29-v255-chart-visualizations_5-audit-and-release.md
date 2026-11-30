# v255 — Chart visualizations, plan A, part 5: trade-chart layout audit and release

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-26-v255-chart-visualizations-design.md](../specs/2026-11-26-v255-chart-visualizations-design.md) (§1.6, §1.7, §4, Tests: Layout audit)
**Index:** [2026-11-29-v255-chart-visualizations_0-index.md](2026-11-29-v255-chart-visualizations_0-index.md) — Global Constraints, Parallelisation, the task ledger and the Handoff (12 fullscreen and Back, 14 compact chart, 20–22 interfaces and the pill check) apply to every task here.

Tasks: V255-15 (the audit's rules), V255-15b (its browser half), V255-15c (the runs and the release), in that order. They start from the finished tree of parts 1–4, with v252, v253 and v254 merged: the audit files already carry V253-19's `auditFrozen`/`auditMid` split and V254-18's `--open detail,dialog`, `OPEN_PROBES`, `TARGET_SELECTORS`, `measureOpen`, `probeOpen`, `auditOpen`.

Part-5 decisions (inside the ledger, filled from the code):

- **Fixtures, not live data.** The fullscreen and pill probes answer `/api/v1/market/chart/*` and `/api/v1/market/updates` from `page.route`, so no probe waits for a tick, a refresher or local bars. The service worker is already blocked by `withContext`, so a route is never bypassed.
- **The stale quote is 210 s old.** `CLOCK` advances every 30 s, so its reading lags by up to 30 s; 210 s reads `STALE 3m` from 180 to 239 s on either side.
- **What "plan tags readable" means at 390 px (D5, Handoff 22).** lightweight-charts paints a price line's number on the axis and its title inside the pane, beside the axis. The phone pill sits left of the axis, so it can cover a title at the same price but never a number; the name, price and R of every plan level stay in the info strip. The probe puts the quote exactly on the entry (the worst case) and requires: the pill clear of the axis column, the chip whole, and the plan in the strip.
- **Nothing here audits the canvas draw-in:** it is plan v257's (V257-0).

# Phase 5 — Audit and release

### Task V255-15: Layout audit rules: compact chart, Layers menu, fullscreen, live pill

**Model:** sonnet — pure verdict functions and fixtures with node tests; every reason, fact and threshold is decided below.

Split at 20 KB: this task is the audit's pure half; V255-15b drives the browser; V255-15c runs it and releases.

**Files:**
- Modify: `frontend/scripts/layout-audit-lib.mjs`
- Modify: `frontend/scripts/layout-audit-lib.test.mjs`

**Interfaces:**
- Consumes: V254-18 `OPEN_KINDS`, `OPEN_PROBES`, `OPEN_SELECTORS`, `TARGET_SELECTORS`, `openVerdict(facts)`; V255-11 `LAYER_LABELS` order (a chart with bars and RSI always has a layer); V255-13 chip wording; V255-5 strip wording `E … · SL …`.
- Produces (V255-15b consumes; V257-5 extends `OPEN_PROBES.fullscreen`): open kind `'fullscreen'`; `OPEN_PROBES.fullscreen: {route, required, pill, open}[]`; `fullscreenVerdict(facts)`, `compactVerdict(facts)`, `pillVerdict(facts)`, each returning `{reason, selector}[]`; `chartFixture(ticker, row, nowMs)`, `quoteFixture(ticker, price, state, nowMs)`, `PILL_CHIPS`.

- [ ] **Step 1: Write the failing lib tests**

In `frontend/scripts/layout-audit-lib.test.mjs` add `PILL_CHIPS, chartFixture, compactVerdict, fullscreenVerdict, pillVerdict, quoteFixture` to the import from `./layout-audit-lib.mjs`. In V254-18's `TARGET_SELECTORS` case the expected names become `['hold', 'cancel', 'step', 'close', 'grab', 'divider', 'chart-button', 'fullscreen-close']`, the expected `always` names become `['divider', 'fullscreen-close']`, and the title gains `, chart buttons and fullscreen close`. Append:

```js
// v255: fullscreen, the Layers menu, the compact chart and the live pill.
const box = (left, top, right, bottom) => ({ left, top, right, bottom });
const reasons = (found) => found.map((f) => f.reason);

test('--open takes fullscreen beside detail and dialog', () => {
  assert.deepEqual(parseArgs(['--open', 'detail,dialog,fullscreen']).open, ['detail', 'dialog', 'fullscreen']);
});

test('OPEN_PROBES.fullscreen covers the closed trade, the open plan and the ticker; only the plan carries the pill', () => {
  assert.deepEqual(OPEN_PROBES.fullscreen.map((p) => [p.route, p.required, p.pill]), [
    ['/trades/:id?tab=chart', true, false], ['/plans/:plan', true, true], ['/watchlist/:symbol', true, false],
  ]);
  assert.equal(OPEN_SELECTORS.fullscreen, 'sb-chart-fullscreen dialog[open]');
});

test('the detail probes of Trades and Dashboard judge the compact chart', () => {
  assert.deepEqual(OPEN_PROBES.detail.filter((p) => p.compact).map((p) => p.route), ['/trades', '/dashboard']);
});

const full = (over = {}) => ({
  kind: 'fullscreen', width: 390, opened: true, overflowPx: 0, sizes: [],
  viewport: { width: 390, height: 900 }, dialog: box(0, 0, 390, 900), chart: box(4, 120, 386, 890), innerOverflowPx: 0,
  menus: [box(100, 200, 260, 480), box(4, 110, 164, 300)],
  back: { closed: true, sameUrl: true, kept: true, scrolled: 0 }, ...over,
});

test('fullscreenVerdict passes a covering dialog with both menus inside and a clean Back', () => {
  assert.deepEqual(fullscreenVerdict(full()), []);
  assert.deepEqual(fullscreenVerdict(full({
    width: 1440, viewport: { width: 1440, height: 900 }, dialog: box(0, 0, 1440, 900), chart: box(14, 60, 1426, 880), menus: [],
  })), []);
});

test('fullscreenVerdict names every break, and stops at a dialog that never opened', () => {
  assert.deepEqual(reasons(fullscreenVerdict(full({ opened: false, dialog: null, chart: null, menus: [], back: null }))), ['not-opened']);
  assert.deepEqual(reasons(fullscreenVerdict(full({ dialog: box(0, 0, 390, 700) }))), ['not-full-screen', 'chart-past-edge']);
  assert.deepEqual(reasons(fullscreenVerdict(full({ chart: null }))), ['no-chart']);
  assert.deepEqual(reasons(fullscreenVerdict(full({ innerOverflowPx: 8 }))), ['dialog-sideways-scroll']);
  assert.deepEqual(reasons(fullscreenVerdict(full({ overflowPx: 8 }))), ['sideways-scroll']);
  assert.deepEqual(reasons(fullscreenVerdict(full({ menus: [null, box(4, 110, 164, 300)] }))), ['layers-not-opened']);
  assert.deepEqual(reasons(fullscreenVerdict(full({ menus: [box(4, 110, 164, 300), box(-96, 110, 64, 300)] }))), ['layers-off-screen']);
  assert.deepEqual(reasons(fullscreenVerdict(full({ menus: [] }))), ['layers-not-opened']);
});

test('fullscreenVerdict: Back closes only the fullscreen', () => {
  const back = (over) => reasons(fullscreenVerdict(full({ back: { closed: true, sameUrl: true, kept: true, scrolled: 0, ...over } })));
  assert.deepEqual(back({ closed: false }), ['back-left-it-open']);
  assert.deepEqual(back({ sameUrl: false }), ['back-left-the-page']);
  assert.deepEqual(back({ kept: false }), ['back-rebuilt-the-page-chart']);
  assert.deepEqual(back({ scrolled: 40 }), ['back-moved-the-page']);
});

test('chart buttons are 44px up to 1023, the fullscreen close at every width', () => {
  const small = (width, name) => openVerdict(openFacts({ kind: 'fullscreen', width, sizes: [tgt(name, 32, 32)] }));
  assert.deepEqual(reasons(small(390, 'chart-button')), ['chart-button-under-44']);
  assert.deepEqual(reasons(small(1023, 'chart-button')), ['chart-button-under-44']);
  assert.deepEqual(small(1024, 'chart-button'), []);
  assert.deepEqual(reasons(small(1920, 'fullscreen-close')), ['fullscreen-close-under-44']);
});

test('compactVerdict: the chart is there, inside its pane, and has no toolbar', () => {
  const facts = (over = {}) => ({ host: box(20, 100, 370, 500), pane: box(0, 0, 390, 900), toolbars: 0, ...over });
  assert.deepEqual(compactVerdict(facts()), []);
  assert.deepEqual(reasons(compactVerdict(facts({ host: null }))), ['compact-missing']);
  assert.deepEqual(reasons(compactVerdict(facts({ host: box(20, 100, 402, 500) }))), ['compact-past-edge']);
  assert.deepEqual(reasons(compactVerdict(facts({ toolbars: 1 }))), ['compact-toolbar']);
});

const pill = (over = {}) => ({
  width: 390, state: 'stale', chip: 'STALE 3m', pill: box(220, 290, 330, 310), chipBox: box(285, 292, 324, 308),
  plot: box(4, 200, 386, 700), axis: box(332, 200, 386, 600), strip: 'E 100.00 0R · SL 95.00 −1R', pointerEvents: 'none', ...over,
});

test('pillVerdict on a phone: left of the axis numbers, chip whole, plan in the strip', () => {
  assert.deepEqual(pillVerdict(pill()), []);
  assert.deepEqual(pillVerdict(pill({ state: 'closed', chip: 'CLOSED' })), []);
  assert.deepEqual(reasons(pillVerdict(pill({ pill: null }))), ['pill-missing']);
  assert.deepEqual(reasons(pillVerdict(pill({ chip: 'STALE 2m' }))), ['wrong-chip']);
  assert.deepEqual(reasons(pillVerdict(pill({ chip: null, chipBox: null }))), ['wrong-chip']);
  assert.deepEqual(reasons(pillVerdict(pill({ pill: box(270, 290, 386, 310), chipBox: box(330, 292, 380, 308) }))), ['covers-price-tags']);
  assert.deepEqual(reasons(pillVerdict(pill({ axis: null }))), ['no-axis']);
  assert.deepEqual(reasons(pillVerdict(pill({ pill: box(-2, 290, 330, 310) }))), ['pill-outside-plot']);
  assert.deepEqual(reasons(pillVerdict(pill({ chipBox: box(285, 292, 344, 308) }))), ['chip-cut']);
  assert.deepEqual(reasons(pillVerdict(pill({ strip: null }))), ['no-plan-strip']);
  assert.deepEqual(reasons(pillVerdict(pill({ strip: 'O 1 H 2 L 1 C 2' }))), ['no-plan-strip']);
  assert.deepEqual(reasons(pillVerdict(pill({ pointerEvents: 'auto' }))), ['takes-taps']);
});

test('pillVerdict from 640px: on the axis, no strip needed', () => {
  const wide = (over = {}) => pill({ width: 768, pill: box(276, 290, 386, 310), chipBox: box(340, 292, 380, 308), strip: null, ...over });
  assert.deepEqual(pillVerdict(wide()), []);
  assert.deepEqual(reasons(pillVerdict(wide({ pill: box(220, 290, 330, 310), chipBox: box(285, 292, 324, 308) }))), ['off-axis']);
});

test('chartFixture: 120 bars ending today around the entry, both levels, a layer to toggle', () => {
  const now = Date.UTC(2026, 10, 30, 15);
  const data = chartFixture('AAPL', { entry: 100, stop_loss: 95 }, now);
  assert.deepEqual([data.ticker, data.ohlcv.length, data.ohlcv.at(-1).t], ['AAPL', 120, Date.UTC(2026, 10, 30) / 1000]);
  assert.ok(data.ohlcv.every((b, i) => b.l <= Math.min(b.o, b.c) && b.h >= Math.max(b.o, b.c) && (i === 0 || b.t > data.ohlcv[i - 1].t)));
  assert.deepEqual(data.levels, { entry: 100, stop: 95, target1: 110, target2: 115, working_stop: null });
  assert.equal(data.indicators.rsi.length, 120);
  assert.equal(chartFixture('SPY', null, now).levels, null);
  assert.equal(chartFixture('X', { entry: null, stop_loss: 4 }, now).levels, null);
  assert.equal(chartFixture('X', { entry: 50, stop_loss: null }, now).levels.stop, 47.5);
  assert.equal(chartFixture('BE', { entry: 50, stop_loss: 50 }, now).levels.stop, 47.5);
});

test('quoteFixture: a 210s-old quote in session reads STALE 3m, the closed one is out of session', () => {
  const now = Date.UTC(2026, 10, 30, 15);
  const stale = quoteFixture('AAPL', 100, 'stale', now);
  assert.equal(now - Date.parse(stale.quotes[0].as_of), 210_000);
  assert.deepEqual([stale.quotes[0].symbol, stale.quotes[0].price, stale.status.session], ['AAPL', 100, 'regular']);
  assert.equal(quoteFixture('AAPL', 100, 'closed', now).status.session, 'closed');
  assert.deepEqual(PILL_CHIPS, { stale: 'STALE 3m', closed: 'CLOSED' });
});
```

Run: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: FAIL — `PILL_CHIPS` and friends are not exported.

- [ ] **Step 2: Implement the rules**

In `frontend/scripts/layout-audit-lib.mjs`:

1. `OPEN_KINDS` becomes `Object.freeze(['detail', 'dialog', 'fullscreen'])`; its comment names the chart fullscreen.
2. In `OPEN_PROBES.detail` add `compact: true` to the `/trades` and `/dashboard` entries, and after `dialog` add:

```js
  // `pill`: an open plan's chart is the one with the live pill (V255-13b).
  fullscreen: Object.freeze([['/trades/:id?tab=chart', false], ['/plans/:plan', true], ['/watchlist/:symbol', false]]
    .map(([route, pill]) => Object.freeze({ route, required: true, pill, open: ['sb-chart-toolbar button.fullscreen'] }))),
```

3. `OPEN_SELECTORS` gains `fullscreen: 'sb-chart-fullscreen dialog[open]',`.
4. `TARGET_SELECTORS` gains, after `divider`:

```js
  Object.freeze({ name: 'chart-button', selector: 'sb-chart-toolbar button', always: false }),
  Object.freeze({ name: 'fullscreen-close', selector: 'sb-chart-fullscreen .close', always: true }),
```

5. At module level, below `OPEN_SELECTORS`, `openVerdict`, `RAIL_MIN_WIDTH`, `DOCK_EDGE_SLACK_PX` and `outsideViewport` (directly above `const findingKey` is below all of them), add:

```js
const EDGE = DOCK_EDGE_SLACK_PX;
const isPhoneWidth = (f) => f.width < RAIL_MIN_WIDTH;
const within = (a, b) => a.left >= b.left - EDGE && a.right <= b.right + EDGE && a.top >= b.top - EDGE && a.bottom <= b.bottom + EDGE;
/** Every broken rule of a `[reason, selector, fails]` table. */
const brokenRules = (rules, facts) => rules.filter(([, , fails]) => fails(facts)).map(([reason, selector]) => ({ reason, selector }));

const FULLSCREEN = OPEN_SELECTORS.fullscreen;
const LAYERS = 'sb-chart-toolbar [role=menu]';
const covers = (r, v) => r.left <= EDGE && r.top <= EDGE && r.right >= v.width - EDGE && r.bottom >= v.height - EDGE;
const FULLSCREEN_RULES = Object.freeze([
  ['not-full-screen', FULLSCREEN, (f) => !covers(f.dialog, f.viewport)],
  ['dialog-sideways-scroll', FULLSCREEN, (f) => f.innerOverflowPx > 0],
  ['no-chart', `${FULLSCREEN} sb-trade-chart`, (f) => !f.chart],
  ['chart-past-edge', `${FULLSCREEN} sb-trade-chart`, (f) => Boolean(f.chart) && !within(f.chart, f.dialog)],
  ['layers-not-opened', LAYERS, (f) => isPhoneWidth(f) && (f.menus.length === 0 || f.menus.includes(null))],
  ['layers-off-screen', LAYERS, (f) => f.menus.some((m) => m && outsideViewport(m, f.viewport))],
  ['back-left-it-open', FULLSCREEN, (f) => !f.back.closed],
  ['back-left-the-page', 'document', (f) => !f.back.sameUrl],
  ['back-rebuilt-the-page-chart', 'sb-trade-chart', (f) => !f.back.kept],
  ['back-moved-the-page', 'document', (f) => Math.abs(f.back.scrolled) > 1],
]);

/** Verdict on the opened chart fullscreen (spec v255 §4, Handoff 12): openVerdict's facts plus
 *  `{ viewport, dialog, chart, innerOverflowPx, menus, back }`. `menus` are the Layers menus opened
 *  on a phone (page, then fullscreen; null = it did not open); `back` is the page after browser Back. */
export function fullscreenVerdict(facts) {
  const common = openVerdict(facts);
  return facts.opened ? [...common, ...brokenRules(FULLSCREEN_RULES, facts)] : common;
}

const COMPACT = 'sb-plan-chart.detail-chart';
const COMPACT_RULES = Object.freeze([
  ['compact-missing', COMPACT, (f) => !f.host],
  ['compact-past-edge', COMPACT, (f) => Boolean(f.host) && (f.host.left < f.pane.left - EDGE || f.host.right > f.pane.right + EDGE)],
  ['compact-toolbar', `${COMPACT} sb-chart-toolbar`, (f) => f.toolbars > 0],
]);

/** Verdict on the compact chart in an open detail (§1.6): `{ host, pane, toolbars }`. */
export const compactVerdict = (facts) => brokenRules(COMPACT_RULES, facts);

/** The chip each probed pill state must read. */
export const PILL_CHIPS = Object.freeze({ stale: 'STALE 3m', closed: 'CLOSED' });
const PILL = '.plot > sb-live-pill';
const PILL_RULES = Object.freeze([
  ['wrong-chip', `${PILL} .chip`, (f) => f.chip !== PILL_CHIPS[f.state]],
  ['pill-outside-plot', PILL, (f) => !within(f.pill, f.plot)],
  ['chip-cut', `${PILL} .chip`, (f) => Boolean(f.chipBox) && !within(f.chipBox, f.pill)],
  ['no-axis', '.plot table td', (f) => !f.axis],
  ['covers-price-tags', PILL, (f) => isPhoneWidth(f) && Boolean(f.axis) && f.pill.right > f.axis.left + 1],
  ['off-axis', PILL, (f) => !isPhoneWidth(f) && Math.abs(f.pill.right - f.plot.right) > 1],
  ['no-plan-strip', 'sb-chart-info-strip .plan', (f) => isPhoneWidth(f) && !/\bE \S.*\bSL \S/.test(f.strip ?? '')],
  ['takes-taps', PILL, (f) => f.pointerEvents !== 'none'],
]);

/** Verdict on the live pill with the quote exactly on the entry (D5, Handoff 22): on a phone it
 *  stays left of the axis numbers and the plan reads in the strip; from 640px it sits on the axis. */
export function pillVerdict(facts) {
  return facts.pill ? brokenRules(PILL_RULES, facts) : [{ reason: 'pill-missing', selector: PILL }];
}

const DAY_S = 86_400;
const FIXTURE_BARS = 120;

/** A break-even stop equals the entry: the fixture keeps the levels apart. */
function fixtureLevels(row) {
  const entry = row?.entry ?? null;
  if (entry === null) return null;
  const stop = row.stop_loss === null || row.stop_loss === entry ? entry * 0.95 : row.stop_loss;
  return { entry, stop, target1: entry + 2 * (entry - stop), target2: entry + 3 * (entry - stop), working_stop: null };
}

/** A `GET /market/chart/:ticker` body: 120 daily bars within 3% of the entry, RSI so a layer exists. */
export function chartFixture(ticker, row, nowMs) {
  const base = row?.entry ?? 100;
  const last = Math.floor(nowMs / 1000 / DAY_S) * DAY_S;
  const ohlcv = Array.from({ length: FIXTURE_BARS }, (_, i) => {
    const o = base * (1 + 0.02 * Math.sin(i / 6));
    const c = base * (1 + 0.02 * Math.sin((i + 1) / 6));
    return { t: last - (FIXTURE_BARS - 1 - i) * DAY_S, o, h: Math.max(o, c) * 1.01, l: Math.min(o, c) * 0.99, c, v: 1_000_000 };
  });
  return {
    ticker, ohlcv, indicators: { rsi: ohlcv.map((_, i) => 50 + 20 * Math.sin(i / 6)) }, volume_profile: [],
    levels: fixtureLevels(row), overlays: [], notes: [], currency: '$',
  };
}

/** The age the stale quote carries: CLOCK lags by up to 30 s, so 180..239 s still reads 3m. */
const STALE_QUOTE_MS = 210_000;

/** A `GET /market/updates` body with one quote, stale in session or after the close. */
export function quoteFixture(ticker, price, state, nowMs) {
  return {
    cursor: new Date(nowMs).toISOString(),
    quotes: [{ symbol: ticker, price, as_of: new Date(nowMs - STALE_QUOTE_MS).toISOString(), refreshing: false, error: null, error_at: null }],
    snapshots: [],
    status: {
      session: state === 'closed' ? 'closed' : 'regular', last_close_at: null, stale_price_s: 120,
      heartbeat: { beat_at: new Date(nowMs).toISOString(), cadence_s: 15, stalled: false },
    },
  };
}
```

Run: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: PASS, `fail 0`.

- [ ] **Step 3: Commit**

```bash
git add frontend/scripts/layout-audit-lib.mjs frontend/scripts/layout-audit-lib.test.mjs
git commit -m "feat(audit): rules and fixtures for the chart fullscreen, Layers menu, compact chart and live pill (V255-15)"
```

### Task V255-15b: Layout audit probes in the browser; the Layers menu stays on screen in fullscreen

**Model:** sonnet — browser probes over V255-15's finished rules, every selector given; one stylesheet rule with its test.

Split from V255-15 at 20 KB.

**Files:**
- Modify: `frontend/scripts/layout-audit.mjs`
- Modify: `frontend/scripts/layout-audit-lib.test.mjs` (one wiring case)
- Modify (created by V255-11): `frontend/src/app/ui/chart/chart-toolbar.component.scss`
- Modify (created by V255-11): `frontend/src/app/ui/chart/chart-toolbar.spec.ts`
- Modify: `docs/claude/ui-design.md` (the layout-audit bullet)

**Interfaces:**
- Consumes: V255-15 everything it produces; V254-18 `measureOpen({ shown, targets })`, `openFinding(kind, width)`, `clickFirst`, `probeOpen(page, kind, probe, width, opts)`, `auditOpen`, `OPEN_SETTLE_MS`, `OPEN_PROBES` and `TARGET_SELECTORS`; `getJson`, `ready`, `slug`, `resolveRoute`, `themeSuffix` (exist); V255-9b `.plot`, `sb-chart-info-strip .plan`; V255-10 `sb-plan-chart.detail-chart`; V255-11 `sb-chart-toolbar` (`button.fullscreen`, `button[aria-haspopup=menu]`, `[role=menu]`, `.layers-menu`, `.menu`); V255-12/12b `sb-chart-fullscreen dialog` with its own toolbar; V255-13b `.plot > sb-live-pill`.
- Produces (V255-15c runs it, V257-5 extends it): CLI `--open detail,dialog,fullscreen`; shots `<slug>@<width>-open-fullscreen.png`, `…-layers-page.png`, `…-layers-fullscreen.png`, `…-pill-stale.png`, `…-pill-closed.png`.

- [ ] **Step 1: Write the failing cases**

Append to `frontend/scripts/layout-audit-lib.test.mjs`:

```js
test('the audit page code probes fullscreen, the compact chart and the pill', () => {
  const src = readFileSync(join(HERE, 'layout-audit.mjs'), 'utf8');
  for (const name of ['fullscreenVerdict', 'compactVerdict', 'pillVerdict', 'chartFixture', 'quoteFixture', 'goBack']) assert.match(src, new RegExp(name));
});
```

Append inside the toolbar's `describe` in `frontend/src/app/ui/chart/chart-toolbar.spec.ts` (V255-11 already imports `componentCss`):

```ts
  it('opens Layers rightwards when the button is the first control (fullscreen has no pills)', () => {
    const css = componentCss('app/ui/chart/chart-toolbar.ts');
    expect(css).toMatch(/\.layers-menu[^{]*:first-child[^{]*\.menu[^{]*\{[^}]*right:\s*auto;[^}]*left:\s*0;/);
  });
```

Run: `node --test frontend/scripts/layout-audit-lib.test.mjs` and `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/chart-toolbar.spec.ts`
Expected: one FAIL in each (the new case).

- [ ] **Step 2: The menu rule**

The menu is at least 160px wide and right-aligned to its button. On the page the four range pills stand before the button; in fullscreen there are none, so the button is the first control and the menu would start about 90px past the left edge. In `frontend/src/app/ui/chart/chart-toolbar.component.scss`, below `.menu { … }`, add:

```scss
/* Fullscreen has no range pills: the button is at the left edge. */
.layers-menu:first-child .menu { right: auto; left: 0; }
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/chart-toolbar.spec.ts`
Expected: PASS, 0 failed.

- [ ] **Step 3: Wire the browser half**

In `frontend/scripts/layout-audit.mjs` add `PILL_CHIPS`, `RAIL_MIN_WIDTH`, `chartFixture`, `compactVerdict`, `fullscreenVerdict`, `pillVerdict`, `quoteFixture` to the lib import (skip a name already there). In the header comment the `open` line adds `fullscreen: each OPEN_PROBES.fullscreen chart opens fullscreen on a fixture payload; its size, the Layers menu below 640 and browser Back are judged, and on the open plan the live pill's STALE and CLOSED states`; the usage line reads `[--open detail,dialog,fullscreen]`. Above `auditOpen` add:

```js
const CHART_WAIT_MS = 10_000;
const CHART_API = /\/api\/v1\/market\/chart\//;
const UPDATES_API = /\/api\/v1\/market\/updates/;

/** Runs inside the page: the compact chart in the open detail. Self-contained. */
function measureCompact(paneSelector) {
  const rect = (el) => {
    const r = el?.getBoundingClientRect();
    return r && r.width > 0 && r.height > 0 ? { left: r.left, right: r.right, top: r.top, bottom: r.bottom } : null;
  };
  const host = [...document.querySelectorAll('sb-plan-chart.detail-chart')].find((el) => rect(el)) ?? null;
  const pane = host?.closest(paneSelector) ?? document.querySelector(paneSelector) ?? document.documentElement;
  return { host: rect(host), pane: rect(pane), toolbars: host?.querySelectorAll('sb-chart-toolbar').length ?? 0 };
}

async function compactFindings(page, kind, width) {
  await page.locator('sb-plan-chart.detail-chart').first().waitFor({ state: 'visible', timeout: 5000 }).catch(() => null);
  const facts = await page.evaluate(measureCompact, OPEN_SELECTORS[kind]);
  return compactVerdict(facts).map(openFinding(kind, width));
}

/** Runs inside the page: the open fullscreen's geometry. Self-contained. */
function measureFullscreen(shown) {
  const rect = (el) => {
    const r = el?.getBoundingClientRect();
    return r && r.width > 0 && r.height > 0 ? { left: r.left, right: r.right, top: r.top, bottom: r.bottom } : null;
  };
  const dialog = document.querySelector(shown);
  const boxes = dialog ? [dialog, ...dialog.querySelectorAll('.body, sb-chart-toolbar')] : [];
  return {
    dialog: rect(dialog),
    chart: rect(dialog?.querySelector('sb-trade-chart')),
    innerOverflowPx: Math.max(0, ...boxes.map((el) => el.scrollWidth - el.clientWidth)),
    viewport: { width: document.documentElement.clientWidth, height: document.documentElement.clientHeight },
  };
}

/** Runs inside the page: marks the page chart and its canvas so a rebuild shows, and reads the scroll. */
function markPage() {
  const chart = document.querySelector('sb-trade-chart');
  chart?.setAttribute('data-audit', 'page');
  chart?.querySelector('canvas')?.setAttribute('data-audit', 'page');
  const scroll = [...document.querySelectorAll('*')].reduce((sum, el) => sum + (el.closest('dialog') ? 0 : el.scrollTop), 0);
  return { url: location.href, scroll };
}

/** Runs inside the page after Back. Self-contained. */
function measureBack({ before, shown }) {
  const scroll = [...document.querySelectorAll('*')].reduce((sum, el) => sum + (el.closest('dialog') ? 0 : el.scrollTop), 0);
  return {
    closed: document.querySelector(shown) === null,
    sameUrl: location.href === before.url,
    kept: document.querySelector('sb-trade-chart[data-audit] canvas[data-audit]') !== null,
    scrolled: scroll - before.scroll,
  };
}

const openFactsOf = (page, kind) => page.evaluate(measureOpen, { shown: OPEN_SELECTORS[kind], targets: TARGET_SELECTORS });

const shot = (page, probe, width, name, opts) =>
  page.screenshot({ path: join(opts.out, `${slug(probe.route)}@${width}-${name}${themeSuffix(opts.theme)}.png`), animations: 'disabled' });

/** Phone only: open one toolbar's Layers menu, measure it and the targets it shows, close it by its button. */
async function probeLayers(page, toolbar, keep) {
  const button = toolbar.locator('button[aria-haspopup=menu]');
  await button.tap({ timeout: 2000 }).catch(() => null);
  const menu = toolbar.locator('[role=menu]');
  await menu.waitFor({ state: 'visible', timeout: 2000 }).catch(() => null);
  const b = await menu.boundingBox({ timeout: 500 }).catch(() => null);
  const facts = await openFactsOf(page, 'fullscreen');
  await keep();
  if (b) await button.tap({ timeout: 2000 }).catch(() => null);
  return { rect: b && { left: b.x, top: b.y, right: b.x + b.width, bottom: b.y + b.height }, facts };
}

/** The trade or plan a probe's route shows; null for a ticker. */
async function rowFor(page, probe, opts) {
  const key = /:(id|plan)\b/.exec(probe.route)?.[1];
  return key ? getJson(page, `${opts.base}/api/v1/trades/${encodeURIComponent(opts.ids[key])}`) : null;
}

async function gotoWithChart(page, probe, row, opts) {
  await page.route(CHART_API, (route) => {
    const ticker = decodeURIComponent(new URL(route.request().url()).pathname.split('/').pop());
    return route.fulfill({ json: chartFixture(ticker, row, Date.now()) });
  });
  await page.goto(`${opts.base}${resolveRoute(probe.route, opts.ids)}`, { waitUntil: 'load' });
  await page.waitForFunction(ready, null, { timeout: 30_000 }).catch(() => console.error(`  still loading: ${probe.route}`));
  await page.locator('sb-trade-chart .plot canvas').first().waitFor({ timeout: CHART_WAIT_MS }).catch(() => null);
}

/** Fullscreen on a page already at its chart: Layers, open, measure, Layers again, browser Back. */
async function fullscreenFindings(page, probe, width, opts) {
  const finding = openFinding('fullscreen', width);
  const phone = width < RAIL_MIN_WIDTH;
  const pageBar = page.locator('sb-chart-toolbar').first();
  const keep = (name) => () => shot(page, probe, width, name, opts);
  await pageBar.scrollIntoViewIfNeeded({ timeout: 2000 }).catch(() => null);
  const layers = phone ? [await probeLayers(page, pageBar, keep('layers-page'))] : [];
  const before = await page.evaluate(markPage);
  await clickFirst(page, probe.open, width <= TOUCH_MAX_WIDTH);
  await page.waitForTimeout(OPEN_SETTLE_MS);
  const facts = await openFactsOf(page, 'fullscreen');
  const geometry = await page.evaluate(measureFullscreen, OPEN_SELECTORS.fullscreen);
  await keep('open-fullscreen')();
  if (!facts.opened) return fullscreenVerdict({ ...facts, kind: 'fullscreen', width }).map(finding);
  if (phone) layers.push(await probeLayers(page, page.locator(`${OPEN_SELECTORS.fullscreen} sb-chart-toolbar`), keep('layers-fullscreen')));
  await page.goBack({ waitUntil: 'commit', timeout: 5000 }).catch(() => null);
  await page.waitForTimeout(OPEN_SETTLE_MS);
  const back = await page.evaluate(measureBack, { before, shown: OPEN_SELECTORS.fullscreen });
  return fullscreenVerdict({
    ...facts, ...geometry, back, kind: 'fullscreen', width, menus: layers.map((l) => l.rect),
    sizes: [...facts.sizes, ...layers.flatMap((l) => l.facts.sizes)],
    overflowPx: Math.max(facts.overflowPx, ...layers.map((l) => l.facts.overflowPx)),
  }).map(finding);
}

/** Runs inside the page: the pill, the axis column (last cell of the chart's first row), the strip. */
function measurePill() {
  const rect = (el) => {
    const r = el?.getBoundingClientRect();
    return r && r.width > 0 && r.height > 0 ? { left: r.left, right: r.right, top: r.top, bottom: r.bottom } : null;
  };
  const plot = document.querySelector('sb-trade-chart .plot');
  const pill = plot?.querySelector(':scope > sb-live-pill') ?? null;
  return {
    pill: rect(pill), chip: pill?.querySelector('.chip')?.textContent.trim() ?? null, chipBox: rect(pill?.querySelector('.chip')),
    plot: rect(plot), axis: rect(plot?.querySelector('table tr:first-child > td:last-child')),
    strip: document.querySelector('sb-trade-chart sb-chart-info-strip .plan')?.textContent ?? null,
    pointerEvents: pill ? getComputedStyle(pill).pointerEvents : null,
  };
}

/** One pill state: a quote on the entry answered by the route, never a live tick. */
async function pillFindings(page, probe, row, state, width, opts) {
  await page.route(UPDATES_API, (route) => route.fulfill({ json: quoteFixture(row.ticker, row.entry, state, Date.now()) }));
  try {
    await gotoWithChart(page, probe, row, opts);
    await page.locator('.plot > sb-live-pill').first().waitFor({ timeout: CHART_WAIT_MS }).catch(() => null);
    await page.locator('sb-trade-chart .plot').first().scrollIntoViewIfNeeded({ timeout: 2000 }).catch(() => null);
    await page.waitForTimeout(OPEN_SETTLE_MS);
    const facts = await page.evaluate(measurePill);
    await shot(page, probe, width, `pill-${state}`, opts);
    return pillVerdict({ ...facts, state, width }).map(openFinding(`pill ${state}`, width));
  } finally {
    await page.unroute(UPDATES_API);
    await page.unroute(CHART_API);
  }
}

async function probeFullscreen(page, probe, width, opts) {
  const row = await rowFor(page, probe, opts);
  const findings = [];
  try {
    await gotoWithChart(page, probe, row, opts);
    findings.push(...(await fullscreenFindings(page, probe, width, opts)));
  } finally {
    await page.unroute(CHART_API);
  }
  for (const state of probe.pill ? Object.keys(PILL_CHIPS) : []) {
    findings.push(...(await pillFindings(page, probe, row, state, width, opts)));
  }
  return findings;
}
```

In `probeOpen`, directly after the `const dock = …` line, add `const compact = probe.compact ? await compactFindings(page, kind, width) : [];` and return `[...openVerdict({ ...facts, kind, width }).map(finding), ...compact, ...docks]`. In `auditOpen`'s inner loop the push becomes:

```js
      findings.push(...(kind === 'fullscreen' ? await probeFullscreen(page, probe, width, opts) : await probeOpen(page, kind, probe, width, opts)));
```

(The probes run last on a route and the next route is a fresh `goto`, so a routed fixture never reaches another check.)

Run: `node --check frontend/scripts/layout-audit.mjs && node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: no syntax error; `fail 0`.

- [ ] **Step 4: Document the option**

In `docs/claude/ui-design.md`, in the layout-audit bullet, directly after `The checks run on every route and tab.`, insert:

```markdown
(`open`, v254/v255) `--open detail,dialog,fullscreen` also opens a row
detail (with its compact chart), the gallery confirm, and the chart
fullscreen on the trade, plan and ticker pages (Layers menu below 640,
browser Back, and the live pill's STALE and CLOSED states at the entry
price, all on routed fixtures); run it at 390, 768, 1023, 1024, 1440 and
1920 for a change to any of these.
```

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/ui/chart/chart-toolbar.component.scss frontend/src/app/ui/chart/chart-toolbar.spec.ts
git commit -m "fix(ui): the Layers menu opens rightwards when the toolbar has no range pills (V255-15b)"
git add frontend/scripts/layout-audit.mjs frontend/scripts/layout-audit-lib.test.mjs docs/claude/ui-design.md
git commit -m "feat(audit): browser probes for the chart fullscreen, Layers menu, compact chart and live pill (V255-15b)"
```

### Task V255-15c: Trade-chart audit runs, screenshots, rollback note, release

**Model:** sonnet — scripted runs with stated pass criteria, one rollback paragraph, and the documented release ritual.

Split from V255-15 at 20 KB.

**Files:**
- Modify only if justified (Step 2): `frontend/scripts/layout-audit.allow.json`
- Modify: `docs/superpowers/specs/2026-11-26-v255-chart-visualizations-design.md` (`### V255-15` under the `## Results` V255-1 created)
- Modify: `docs/deploy/DEPLOY_HETZNER.md` (§ Rolling back)
- Modify: `VERSION.json` (ui minor, bot patch), `swingbot/admin/version_history.json` (regenerated)
- Modify only if Step 5 names one: a guide chapter under `docs/guide/`, a skill under `.claude/skills/` with its Codex mirror

**Interfaces:**
- Consumes: V255-15b's CLI `--open detail,dialog,fullscreen` and its shots; V254-18 `ui_screenshot_diff.py capture --widths`; V252-2 `capture --label L (--record-har | --replay-har)`, shots in `logs/v252-shots/<label>/`; V255-2 revision `v255_001` (its `down_revision`, its no-op downgrade, its `ROLLBACK_SAFE`); `scripts/dev/build_version_matrix.py`; `scripts/dev/guide_sources.py <base>..<head>`; `scripts/dev/skill_citations.py`; `scripts/dev/sync_codex.py`.
- Produces: the spec's `### V255-15` results and the ui minor + bot patch release. Plan v257 starts after this merges and bumps again itself.

- [ ] **Step 1: Build and serve the final tree**

Run `/replicate-prod-db` first unless a sibling task of this session already synced (it names the replica's `alembic` revision; if that trails `python -m alembic heads`, migrate the replica only, so closed trades carry `mfe_price`/`mae_price`). `.env`'s `DATABASE_URL` wins over one exported in the shell: check that `.env` points at the shared `swing-db` (port 56789) and never print the value:

```bash
python - <<'EOF'
from urllib.parse import urlsplit
from dotenv import dotenv_values
print("replica port ok:", urlsplit(dotenv_values(".env").get("DATABASE_URL") or "").port == 56789)
EOF
mkdir -p logs/v255
npm --prefix frontend run build > logs/v255/build.txt 2>&1; echo "build exit $?"
grep -n -i "budget\|exceeded" logs/v255/build.txt
rm -rf swingbot/admin/static/app && mkdir -p swingbot/admin/static/app
cp -r frontend/dist/frontend/browser/. swingbot/admin/static/app/
```

Expected: `replica port ok: True` (otherwise stop: `BLOCKED: .env does not point at the replica`), `build exit 0`, no budget line. A stale `static/app` is the trap here: an audit of yesterday's bundle passes or fails for nothing. Start `python admin_ui.py` in the background (Bash `run_in_background`) and wait until `python -c "import urllib.request; print(urllib.request.urlopen('http://localhost:1234/app/', timeout=10).status)"` prints `200`. The audit signs in from `.env` inside its own process when the profile has no session.

- [ ] **Step 2: Run the audit at the six widths, one width per run**

One run per width and theme, so a cut-off run resumes at the first one without a `.ok` marker (long-run checkpointing). It is long: run it with Bash `run_in_background`.

```bash
for theme in graphite navy; do
  for w in 390 768 1023 1024 1440 1920; do
    tag="$theme-$w"
    [ -f "logs/v255/audit-$tag.ok" ] && continue
    node frontend/scripts/layout-audit.mjs --base http://localhost:1234 --widths "$w" --theme "$theme" \
      --open detail,dialog,fullscreen --out "logs/v255/audit-$tag" > "logs/v255/audit-$tag.log" 2>&1 \
      && touch "logs/v255/audit-$tag.ok"
    echo "$tag: $(grep -m1 '^layout audit' "logs/v255/audit-$tag.log")"
  done
done
```

Expected: twelve lines, each `0 unallowed`. Reading a red one:

- Exit 2 is a setup fault (session, server, no open plan for `:plan`): fix it and re-run, never skip a width.
- `open` with a fullscreen, compact, pill or `chart-button`/`fullscreen-close` reason, or any `overflow`, `offscreen`, `clipped`, `tap` finding on an element under `sb-trade-chart`, `sb-chart-toolbar`, `sb-chart-info-strip`, `sb-r-ruler`, `sb-chart-fullscreen` or `sb-live-pill`, is a v255 defect: fix it in its component with a spec case (`node frontend/scripts/ng-test.mjs frontend --include <spec>`), commit `fix(ui): <what> (V255-15c)`, rebuild and copy (Step 1), delete that run's `.ok` and re-run. Findings on more than one page: stop with `BLOCKED: layout audit findings on <n> pages: <route @width reason …>` so the controller adds one task per page (`ui-design.md` § UI tasks).
- A finding inside the chart canvas or the library's own DOM (`.plot table …`) gets a row in `layout-audit.allow.json` (`route`, `width`, `check`, `selector` exactly as printed, `reason`, today's date) and a line in the Results. `open` findings are never allowed.
- A finding at 1023, 1024 or 1920 in code v255 did not touch may go to the allow-list the same way (V254-18's rule).

Then look at four shots, no more (`ui-design.md`: at most four image reads): in `logs/v255/audit-graphite-390/` the plan's `*-pill-stale.png` and `*-pill-closed.png` (the number tags on the axis and the strip readable; note in the Results whether the pill covers the entry line's title, which the part header accepts because the strip repeats it) and `*-layers-fullscreen.png`; in `logs/v255/audit-graphite-1440/` the plan's `*-pill-stale.png` (pill on the axis).

- [ ] **Step 3: The v252 screenshot script at the same widths**

The existing HAR set has no `mfe_price`, so this records its own. The two commands resume by themselves (`done.json` per shot):

```bash
python scripts/dev/ui_screenshot_diff.py capture --label v255-rec --record-har --widths 390,768,1023,1024,1440,1920 > logs/v255/shots-rec.txt 2>&1; echo "rec exit $?"
python scripts/dev/ui_screenshot_diff.py capture --label v255 --replay-har --widths 390,768,1023,1024,1440,1920 > logs/v255/shots.txt 2>&1; echo "replay exit $?"
```

Expected: both exit 0; shots in `logs/v252-shots/v255/`. Stop the background `admin_ui.py` afterwards.

- [ ] **Step 4: The rollback note**

Read the real parent: `git grep -n "^down_revision" -- swingbot/core/db/migrations/versions/v255_001_excursion_prices.py`. In `docs/deploy/DEPLOY_HETZNER.md` § Rolling back, insert directly above `**Rolling back past v209: downgrade first, from the new image.**` (replace `v239_001` below if the file names another parent):

```markdown
**Rolling back past v255: downgrade first, from the new image.** The newest
revision is `v255_001` (it was `v239_001`). An image older than v255 does not
know it, so the image-only path above aborts before `up`. Before switching, run
from the image that is still running:

    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot alembic downgrade v239_001"

The downgrade moves the revision only: `journal_entries.doc` keeps `mfe_price`
and `mae_price`, which older code ignores and preserves. An entry an older
image re-journals keeps its old prices beside the new R values until v255 code
rewrites it. Check `alembic history` first: a revision stacked on `v255_001`
later is rolled back too. Rolling forward re-runs the backfill, which only fills
missing keys.
```

```bash
git add docs/deploy/DEPLOY_HETZNER.md
git commit -m "docs(deploy): rolling back past v255_001 (V255-15c)"
```

- [ ] **Step 5: Guide sources and skills**

```bash
python scripts/dev/guide_sources.py main..HEAD
python scripts/dev/skill_citations.py; echo "citations exit $?"
git grep -n -E "layout-audit|mfe_price|mae_price|v239_001|chart-prefs|plan-chart|trade-chart" -- .claude/skills .claude/agents AGENTS.md
```

- A chapter it names: update the text where v255 changed what a reader sees, set `reviewed_for` to the bot version Step 6 releases, run `python scripts/dev/testrun.py file tests/admin/test_guide_chapters.py` and `... file tests/admin/test_guide_chapter_text.py` (`0 failed`), commit `docs(guide): <chapter> for v255 (V255-15c)`. `guide: no chapter sources touched`: write that line into the Results and, for `/close-out`, `guide: no reader-visible change`.
- `citations exit 0` is required. A skill or agent line the diff made wrong is fixed, then `python scripts/dev/sync_codex.py` and `python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py` (`0 failed`), one commit `docs(skills): align <skill> with v255 (V255-15c)`. Nothing wrong: `skills: none affected` in the Results. (`ux-designer` and `task-implementer` name the audit without its flags, so V255-15b's new kind does not change them.)

- [ ] **Step 6: Bump, results, regenerate**

The spec's `**Version:**` is a forecast; v252, v253 and v254 bump before this. Read `VERSION.json` now:

```bash
python - <<'EOF'
import datetime, json, pathlib
p = pathlib.Path("VERSION.json")
v = json.loads(p.read_text(encoding="utf-8"))
before = f"ui {v['ui']} bot {v['bot']}"
major, minor, _ = (int(x) for x in v["ui"].split("."))
v["ui"] = f"{major}.{minor + 1}.0"
major, minor, patch = (int(x) for x in v["bot"].split("."))
v["bot"] = f"{major}.{minor}.{patch + 1}"
v["ui_updated"] = v["bot_updated"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H-%M-%S")
p.write_text(json.dumps(v, indent=2) + "\n", encoding="utf-8")
print(before, "->", "ui", v["ui"], "bot", v["bot"])
EOF
```

Append under the spec's `## Results`, every bracket filled:

```markdown
### V255-15 — trade-chart layout audit and release (<YYYY-MM-DD>)

- Audit with `--open detail,dialog,fullscreen` at 390/768/1023/1024/1440/1920: graphite [n] unallowed, navy [n] unallowed; allow-list entries added: [list or "none"].
- Fullscreen (trade, plan, ticker): covers the viewport, Layers menu inside it at 390, Back closes only the fullscreen. Defects fixed: [commits or "none"].
- Live pill at the entry price, `STALE 3m` and `CLOSED`: number tags clear at 390; on the axis from 640. Entry title covered at 390: [yes/no] (the strip repeats it).
- Screenshots: label `v255`, [n] shots. Canvas draw-in: not audited here (plan v257, V257-0).
- Guide: [output of guide_sources.py]. Skills: [none affected / list].
- Release: [printed line]. Rollback: `v255_001` → `[down_revision]`.
```

Commit the results, then the bump (the generator reads `git log` for `VERSION.json`; an uncommitted bump is recorded as `working tree`), then the regenerated history with the same summary:

```bash
git add docs/superpowers/specs/2026-11-26-v255-chart-visualizations-design.md frontend/scripts/layout-audit.allow.json
git commit -m "docs(v255): results -- trade-chart layout audit, pill check, screenshots (V255-15c)"
git add VERSION.json
git commit -m "release(ui): <ui> -- trade chart in R, chart toolbar, fullscreen, live price pill; bot <bot> journal excursion prices and R analytics endpoints"
python scripts/dev/build_version_matrix.py
python scripts/dev/testrun.py file tests/scripts/test_build_version_matrix.py
git add swingbot/admin/version_history.json
git commit -m "chore(ui): <ui> -- trade chart in R, chart toolbar, fullscreen, live price pill; bot <bot> journal excursion prices and R analytics endpoints"
git status --short
```

Replace `<ui>` and `<bot>` with the printed versions. Expected: the matrix test passes (`0 failed`); `git status --short` prints nothing (`logs/` and `swingbot/admin/static/app/` are git-ignored; an unchanged allow-list adds nothing). No full suite and no whole frontend run: CI runs them after the push.
