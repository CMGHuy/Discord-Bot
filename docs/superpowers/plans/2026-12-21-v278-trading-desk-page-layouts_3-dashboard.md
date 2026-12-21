# v278 — Trading desk, page layouts: part 3, the Dashboard (V278-8..V278-11)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-21-v278-trading-desk-page-layouts-design.md](../specs/2026-12-21-v278-trading-desk-page-layouts-design.md) (§2.1 Dashboard, §1.2 The figure row, §1.1 Anatomy, §1.5 Phones, §1.6 Viewers, §4 Testing)
**Index:** [2026-12-21-v278-trading-desk-page-layouts_0-index.md](2026-12-21-v278-trading-desk-page-layouts_0-index.md) — Global Constraints, Review Focus, Parallelisation, the v277 assumptions table and the task ledger live there; every task here inherits them.

Scope: the Dashboard's date-scope presets shrink to Today · Week · Month · All plus the Range chip and become a toolbar control (V278-8); its six-figure row with the Portfolio hero (V278-8b); a "Today" panel switching Activity / Flips / Held back (V278-9); the Open positions head with "N open · M resting", Avg confidence and the close-all `⋯` (V278-10); and the page composed on the V278-4 frame, Trading performance and the phone summary deleted (V278-11).

**Split:** V278-8 passed 20 KB as one task, so it is two: V278-8 (presets model and `sb-scope-presets`) and V278-8b (`sb-dashboard-figures`, compact Portfolio and candles). The controller adds the V278-8b ledger row directly below V278-8 (files: C `WS/dashboard/panels/dashboard-figures.ts` + `.component.scss` + `.spec.ts`, M `portfolio-value.ts`, `equity-candles.ts` and their SCSS and specs, M `trading-performance.ts` re-export only).

**Partner decision (index Handoff 1, 2026-12-21):** the presets are the spec's four plus Range. Codes stay `'1D' | '5D' | '1M' | 'All'` (labels Today, Week, Month, All) so `presetBounds` and every store path keep their meaning; 3M, 6M, YTD and 1Y go, reachable through Range. A retired code read from a preference maps to the nearest kept one: `3M` → `1M` (Month), `6M`, `YTD`, `1Y` → `All`; any other unknown value falls back to the default `1D`, as today.

Narrow run, used by every task below (never `cd frontend`):

```bash
node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include <spec path relative to frontend/>
```

# Phase 3 — Dashboard

### Task V278-8: Four scope presets and the `sb-scope-presets` control

**Model:** sonnet — a type shrink with a read-time mapping across one model, one store spec and four specs, plus a small control over `sb-segmented` and `sb-select`; no new algorithm.

**Files:**
- Modify: `frontend/src/app/ui/equity-chart-prefs.ts` (`ScopePreset`, `SCOPE_PRESETS`, `readScopePreset`, new `RETIRED_SCOPE_PRESETS`), `frontend/src/app/ui/equity-chart-prefs.spec.ts`
- Modify: `frontend/src/app/workspaces/dashboard/panels/equity-range.model.ts` (`PRESET_START`, doc comments), `equity-range.model.spec.ts`
- Modify: `frontend/src/app/stores/dashboard.store.spec.ts` (two `setPreset('3M')` calls)
- Modify: `frontend/src/app/workspaces/dashboard/dashboard.spec.ts` (two `setPreset('3M')` calls only)
- Modify: `frontend/src/app/workspaces/dashboard/panels/trading-performance.ts` (`presetLabel` becomes a re-export), `trading-performance.spec.ts` (`'3M'`/`'YTD'` cases)
- Create: `frontend/src/app/workspaces/dashboard/panels/scope-presets.ts`, `scope-presets.spec.ts`

The ledger names only `scope-presets.ts` for this task; the partner's preset decision (index Handoff 1) also needs the prefs module, the model and the specs that name a retired code. They are listed here; no other part reads them.

**Interfaces:**
- Consumes: `Segmented` (`sb-segmented`: `options: SegmentOption[]`, `label`, `value` model, `semantics: 'group' | 'radiogroup'`; `ui/segmented.ts`); `Select` / `SelectOption` (`sb-select`: `ariaLabel`, `options`, `value`, `(valueChange)`; `ui/form-controls`); `ViewportService.isPhone`; `rangeChipLabel(window)` (`equity-range.model.ts`).
- Produces:
  - `export type ScopePreset = '1D' | '5D' | '1M' | 'All'`; `export const SCOPE_PRESETS: readonly ScopePreset[] = ['1D', '5D', '1M', 'All']` (`ui/equity-chart-prefs.ts`, re-exported by `equity-range.model.ts` as today). `RollingPreset` becomes `'5D' | '1M'` by its existing `Exclude`.
  - `export type RetiredScopePreset = '3M' | '6M' | 'YTD' | '1Y'`; `export const RETIRED_SCOPE_PRESETS: Readonly<Record<RetiredScopePreset, ScopePreset>> = { '3M': '1M', '6M': 'All', 'YTD': 'All', '1Y': 'All' }`.
  - In `panels/scope-presets.ts`: `export const PRESET_LABELS: Readonly<Record<ScopePreset, string>> = { '1D': 'Today', '5D': 'Week', '1M': 'Month', All: 'All' }`; `export function presetLabel(preset: ScopePreset): string`; `export const RANGE_OPTION = 'Range'`; component `ScopePresets`, selector `sb-scope-presets`: `selection = input.required<ScopeSelection>()`, `presetChange = output<ScopePreset>()`. Consumed by V278-8b (`presetLabel`) and V278-11 (the toolbar).

DOM contract V278-11's spec reads: from 640 an `sb-segmented.presets` (group label "Date scope", `semantics="radiogroup"`), then `span.range-chip` (`<span class="range-word">Range</span> <dates>`) only under a Range; below 640 one `sb-select.preset-select` (aria label "Date scope") whose last option is `Range · <dates>` only under a Range.

- [ ] **Step 1: Write the failing prefs and model tests**

`frontend/src/app/ui/equity-chart-prefs.spec.ts`, replacing the assertions at :47 and :52-64:

```ts
it('offers the four presets in control order (v278 §2.1)', () => {
  expect(SCOPE_PRESETS).toEqual(['1D', '5D', '1M', 'All']);
});

it('reads a retired preset as the nearest kept one, never an error (v278 Handoff 1)', () => {
  const read = (value: unknown) => readScopePreset({ 'dashboard.scope.preset': value });
  expect(read('3M')).toBe('1M');
  expect(['6M', 'YTD', '1Y'].map(read)).toEqual(['All', 'All', 'All']);
  expect(RETIRED_SCOPE_PRESETS).toEqual({ '3M': '1M', '6M': 'All', 'YTD': 'All', '1Y': 'All' });
});

it('keeps every kept preset and falls back to Today for anything unknown', () => {
  expect(['1D', '5D', '1M', 'All'].map((p) => readScopePreset({ 'dashboard.scope.preset': p })))
    .toEqual(['1D', '5D', '1M', 'All']);
  expect(readScopePreset({})).toBe('1D');
  expect(readScopePreset(undefined as never)).toBe('1D');
  expect(readScopePreset({ 'dashboard.scope.preset': '2W' })).toBe('1D');
  expect(readScopePreset({ 'dashboard.scope.preset': 7 })).toBe('1D');
  expect(readScopePreset({ 'dashboard.scope.preset': 'Range' })).toBe('1D');
  expect(readScopePreset({ 'dashboard.scope.preset': 'toString' })).toBe('1D');
});

it('writes a retired preset as its kept one', () => {
  const next = writeScopePreset({ 'dashboard.equity.tf': '4H' }, 'YTD' as never);
  expect(next).toEqual({ 'dashboard.equity.tf': '4H', 'dashboard.scope.preset': 'All' });
  expect(writeScopePreset({}, 'bogus' as never)[SCOPE_PRESET_KEY]).toBe('1D');
});
```

`equity-range.model.spec.ts`: `:317` becomes `expect(SCOPE_PRESETS).toHaveLength(4)`; delete the `presetBounds` expectations for `'3M'`, `'6M'`, `'YTD'`, `'1Y'` (:324-327) and the two YTD cases (:360-363); the loop at :333 runs over `['5D', '1M'] as const`; :368 uses `'1M'` instead of `'3M'`; :378 becomes `expect(chartWindowFor('1M', NOW)).toEqual(presetBounds('1M', NOW))`; :382-386 use `'1M'` where they name `'3M'`. The 5D and 1M bounds, the weekend and short-month cases stay as they are.

- [ ] **Step 2: Write the failing control spec** (`frontend/src/app/workspaces/dashboard/panels/scope-presets.spec.ts`)

Host-less: `TestBed.createComponent(ScopePresets)`, `fixture.componentRef.setInput('selection', …)`, providers `provideZonelessChangeDetection()` and, per test, `{ provide: ViewportService, useValue: { isPhone: signal(phone) } }`. Collect emissions with `fixture.componentInstance.presetChange.subscribe((p) => picked.push(p))`.

```ts
const WINDOW: TimeWindow = { from: '2026-09-02T22:00:00.000Z', to: '2026-10-18T22:00:00.000Z' };
const preset = (p: ScopePreset): ScopeSelection => ({ kind: 'preset', preset: p });

it('labels the four presets Today, Week, Month and All', () => {
  expect(SCOPE_PRESETS.map(presetLabel)).toEqual(['Today', 'Week', 'Month', 'All']);
});

it('draws a radio group of the four, the selected one current, from 640', () => {
  const el = mount(preset('1D'), false);
  const group = el.querySelector('sb-segmented.presets [role="radiogroup"]')!;
  expect(group.getAttribute('aria-label')).toBe('Date scope');
  expect([...el.querySelectorAll('.segment')].map((b) => b.textContent!.trim())).toEqual(['Today', 'Week', 'Month', 'All']);
  expect(el.querySelector('.segment.current')!.textContent!.trim()).toBe('Today');
  expect(el.querySelector('.range-chip')).toBeNull();
});

it('emits the picked preset', () => {
  const { el, picked } = mountWithOutput(preset('1D'), false);
  segment(el, 'Month').click();
  expect(picked).toEqual(['1M']);
});

it('shows the Range chip with its dates and no current segment under a hand-picked range', () => {
  const el = mount({ kind: 'range', window: WINDOW }, false);
  expect(el.querySelector('.range-chip')!.textContent!.replace(/\s+/g, ' ').trim()).toBe(`Range ${rangeChipLabel(WINDOW)}`);
  expect(el.querySelector('.segment.current')).toBeNull();
});

it('is one native select below 640, with a Range entry only under a range', () => {
  const plain = mount(preset('5D'), true);
  expect(plain.querySelector('sb-segmented')).toBeNull();
  expect(options(plain)).toEqual(['Today', 'Week', 'Month', 'All']);
  const ranged = mount({ kind: 'range', window: WINDOW }, true);
  expect(options(ranged)).toEqual(['Today', 'Week', 'Month', 'All', `Range · ${rangeChipLabel(WINDOW)}`]);
});

it('emits a preset from the select and nothing for the Range entry', () => {
  const { el, picked } = mountWithOutput({ kind: 'range', window: WINDOW }, true);
  choose(el, '5D');
  choose(el, RANGE_OPTION);
  expect(picked).toEqual(['5D']);
});
```

Helpers in the spec: `mount(selection, phone)`, `mountWithOutput`, `segment(el, label)` (the `.segment` button by trimmed text), `options(el)` (trimmed texts of `sb-select option`), `choose(el, value)` (set the native `select`'s value and dispatch `change`, then `detectChanges`).

- [ ] **Step 3: Run both to verify they fail**

Run: the narrow run with `--include src/app/ui/equity-chart-prefs.spec.ts`, then `--include src/app/workspaces/dashboard/panels/scope-presets.spec.ts`
Expected: FAIL — `RETIRED_SCOPE_PRESETS` and `./scope-presets` do not exist; `SCOPE_PRESETS` still has eight entries.

- [ ] **Step 4: Shrink the presets**

`ui/equity-chart-prefs.ts`: the type and list above; the doc comment says v278 §2.1 keeps Today, Week, Month and All (codes `1D`, `5D`, `1M`, `All`, kept so the store and `presetBounds` keep their meaning) and that 3M, 6M, YTD and 1Y are reachable through Range. Add `RetiredScopePreset` and `RETIRED_SCOPE_PRESETS`. `readScopePreset` checks the raw value first: a string that is an own key of `RETIRED_SCOPE_PRESETS` (`Object.hasOwn`, so `'toString'` is not one) returns the mapped kept preset; everything else goes through `pick(...)` as today. `writeScopePreset` is unchanged (it already normalises through the reader).

`panels/equity-range.model.ts`: `PRESET_START` keeps only `'5D'` and `'1M'` (the `Record<RollingPreset, …>` type now requires exactly those); the comments that list the eight presets name the four.

`stores/dashboard.store.spec.ts`: `:687` and `:691` use `'5D'` instead of `'3M'`; `:906` uses `'1M'`. `workspaces/dashboard/dashboard.spec.ts`: `:372` and `:384` use `'5D'` instead of `'3M'` (the rest of that spec is V278-10's and V278-11's).

`panels/trading-performance.spec.ts`: `:229` renders `preset('1M')` and `:234` expects `['1M']`; `:244-245` click `[data-preset="5D"]` and expect `'5D'`. Its `:231` (`SCOPE_PRESETS.map(presetLabel)`) passes unchanged once the labels move.

- [ ] **Step 5: Write `sb-scope-presets`** (`panels/scope-presets.ts`)

`PRESET_LABELS`, `presetLabel` and `RANGE_OPTION` as in Interfaces; doc comment: the Dashboard's date scope (v181 §1, v278 §2.1), moved out of the performance panel into the page toolbar; a hand pan or zoom of the chart turns on the Range chip; below 640 the same entries are one native select. Template: `@if (phone())` an `sb-select class="preset-select" ariaLabel="Date scope"` with `options()` and `value` = the active preset or `RANGE_OPTION`, `(valueChange)="onSelect($event)"`; `@else` an `sb-segmented class="presets" label="Date scope" semantics="radiogroup"` over the four (`{ value, label: presetLabel(value) }`), value = the active preset or `''`, `(valueChange)="onSelect($event)"`, then `@if (rangeLabel(); as label)` the `span.range-chip` with `aria-current="true"`. `onSelect(value)` emits only when `value` is one of `SCOPE_PRESETS`. Styles: the `.range-chip` rule moves from `trading-performance.component.scss` into a `styles` block here (copy, do not delete: the old panel still uses it until V278-11). No literal colours.

`panels/trading-performance.ts`: delete its own `presetLabel` and replace it with `export { presetLabel } from './scope-presets';` plus the import it needs; nothing else changes in that file.

- [ ] **Step 6: Run the five specs to verify they pass**

Run the narrow run with each `--include`: `src/app/ui/equity-chart-prefs.spec.ts`, `src/app/workspaces/dashboard/panels/equity-range.model.spec.ts`, `src/app/workspaces/dashboard/panels/scope-presets.spec.ts`, `src/app/workspaces/dashboard/panels/trading-performance.spec.ts`, `src/app/stores/dashboard.store.spec.ts`, then `src/app/workspaces/dashboard/dashboard.spec.ts`.
Expected: PASS, 0 failed. Then `git grep -n "'3M'\|'6M'\|'YTD'\|'1Y'" -- frontend/src/app/workspaces/dashboard frontend/src/app/stores/dashboard.store*.ts frontend/src/app/ui/equity-chart-prefs*.ts` lists only `RETIRED_SCOPE_PRESETS`, `RetiredScopePreset` and the retired-mapping test.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/ui/equity-chart-prefs.ts frontend/src/app/ui/equity-chart-prefs.spec.ts frontend/src/app/workspaces/dashboard/panels/equity-range.model.ts frontend/src/app/workspaces/dashboard/panels/equity-range.model.spec.ts frontend/src/app/stores/dashboard.store.spec.ts frontend/src/app/workspaces/dashboard/dashboard.spec.ts frontend/src/app/workspaces/dashboard/panels/trading-performance.ts frontend/src/app/workspaces/dashboard/panels/trading-performance.spec.ts frontend/src/app/workspaces/dashboard/panels/scope-presets.ts frontend/src/app/workspaces/dashboard/panels/scope-presets.spec.ts
git commit -m "feat(dashboard): four scope presets and the sb-scope-presets control (V278-8)"
```

### Task V278-8b: Dashboard figure row: Portfolio hero, book heat, Realised

**Model:** sonnet — one new presentational component over existing cards, two `compact` inputs, helpers moved between files; the rules are fixed by the spec and the tests.

**Files:**
- Create: `frontend/src/app/workspaces/dashboard/panels/dashboard-figures.ts`, `dashboard-figures.component.scss`, `dashboard-figures.spec.ts`
- Modify: `frontend/src/app/workspaces/dashboard/panels/portfolio-value.ts`, `portfolio-value.component.scss`, `portfolio-value.spec.ts`
- Modify: `frontend/src/app/workspaces/dashboard/panels/equity-candles.ts`, `equity-candles.component.scss`, `equity-candles.spec.ts`
- Modify: `frontend/src/app/workspaces/dashboard/panels/trading-performance.ts` (four helpers become re-exports), `trading-performance.spec.ts` (their unit tests move out)

**Interfaces:**
- Consumes: V278-6 — `StatStrip.figures`, `StatTile.phone`/`MetricCard.phone` (class `no-phone`), `figureCounts(root)` from `ui/testing/figure-row.ts`, `FIGURE_ROW_MAX`, `FIGURE_ROW_PHONE_MAX`; V278-8 — `presetLabel`, `ScopeSelection` with the four presets; existing `MetricCard`, `StatTile`, `MarketValue`, `IncompleteNote`, `Realized` (`stores/dashboard.store.ts`), `signTone`, `breakevenPairTone`, `rangeChipLabel`, `showsNowLabel` (`equity-range.model.ts`), `KPI_HELP`, `PANEL_HELP`, `PERFORMANCE_CAVEAT`, `MIN_SAMPLE_N`.
- Produces (consumed by V278-11):
  - `export const BOOK_HEAT_LABEL = 'Book heat'`; `export function bookHeatLine(cap: string | null): string | null` → `` `of ${cap} heat cap` ``, null for null.
  - `export const TODAY_UNAVAILABLE = "couldn't load today's figures"`; `export function todayLine(today: Realized | null, error: string | null, currency: string): string | null` → `today <fixed(amount, 2)> <currency>` when an amount landed, `today: couldn't load today's figures` when it failed, otherwise null.
  - `withBasis`, `performanceSample`, `joinSub`, `PERF_BASIS` move here unchanged (`trading-performance.ts` re-exports them until V278-11 deletes it, so `dashboard.spec.ts` imports keep compiling).
  - `DashboardFigures`, selector `sb-dashboard-figures`. Inputs: `balance`, `changePct`, `openPnlPct`, `openPnlAmount`, `realizedAmount`, `expectancyR`, `expectancyN`, `winRate`, `winRateN`, `payoffRatio` (all `input<number | null>(null)`; payoff only tones win rate, it is not shown), `equityMeta`, `openMeta` (`input<MarketMeta | null>(null)`), `chartTarget = input<ChartTarget | null>(null)`, `bookHeat = input('—')`, `bookHeatCap = input<string | null>(null)`, `todayRealized = input<Realized | null>(null)`, `todayLoading = input(false)`, `todayError = input<string | null>(null)`, `currency = input('€')`, `selection = input<ScopeSelection>({ kind: 'preset', preset: '1D' })`, `loading = input(false)`, `stale = input(false)`. Outputs: `chartRangeChange = output<TimeWindow>()`, `viewReset = output<void>()`.
  - `PortfolioValue.compact = input(false)`, `EquityCandles.compact = input(false)` (host class `compact` on each).

The six figures, in order (spec §2.1): **Portfolio** (`sb-portfolio-value`, compact: figure at `--text-hero`, day change beside it, the candles to its right; phone: shown), **Open P&L** (phone), **Book heat** (link to `/risk`, phone), **Realised** (phone), **Expectancy** (`[phone]="false"`), **Win rate** (`[phone]="false"`). Book heat is `store.heatEnforcedPct()` against `risk_cap_pct`, which `swingbot/admin/api_v1/dashboard.py::_risk_figures` sets from `PORTFOLIO_HEAT_CAP_PCT` (index Handoff 9 checked: it is the heat cap, not the 2% per-trade cap). **Realised** under Today is today's figure ("Realised today", today's counts beneath, as now); in every other scope it is "Realised" for the scope, with the window and `todayLine(...)` beneath, so Realised today is always on screen. Payoff ratio, Avg confidence and Open trades are not figures any more (Analytics Overview shows Payoff; V278-10 moves the other two into the positions head).

- [ ] **Step 1: Gate**

Run: `git grep -n "12" frontend/src/app/workspaces/dashboard/panels/equity-candles.model.ts` (v277 A13) and read the hit that names the fewer-than-12-candles line rule.
Expected: the line rule exists. If it does not, stop `BLOCKED:` with the output. Compact mode must not touch the candle-or-line drawing path.

- [ ] **Step 2: Write the failing compact tests**

`portfolio-value.spec.ts`, in a new `describe('compact, the figure row hero (v278 §2.1)')`:

```ts
it('puts the figure at hero size with the change beside it and the candles compact', () => {
  const fixture = render({ balance: 104382.15, changePct: 0.59, compact: true });
  const el = fixture.nativeElement as HTMLElement;
  expect(el.classList).toContain('compact');
  expect(el.querySelector('.lead .figure')).not.toBeNull();
  expect(el.querySelector('.lead .change')).not.toBeNull();
  const candles = fixture.debugElement.query(By.directive(EquityCandles)).componentInstance as EquityCandles;
  expect(candles.compact()).toBe(true);
  expect(ruleBody(componentCss('app/workspaces/dashboard/panels/portfolio-value.ts'), ':host(.compact) .figure'))
    .toBe('font-size: var(--text-hero);');
});

it('keeps the full panel look by default', () => {
  const fixture = render({ balance: 1 });
  expect((fixture.nativeElement as HTMLElement).classList).not.toContain('compact');
  expect((fixture.debugElement.query(By.directive(EquityCandles)).componentInstance as EquityCandles).compact()).toBe(false);
});
```

(`render` is the file's existing mount helper; if it takes no input map, set the inputs through `fixture.componentRef.setInput`.)

`equity-candles.spec.ts`, after the existing render tests, with the file's `mount` helper:

```ts
it('compact: keeps the interval switch, drops the basis switch, readout and caption (v278 §2.1)', () => {
  const fixture = mount();
  fixture.componentRef.setInput('compact', true);
  fixture.detectChanges();
  const el = fixture.nativeElement as HTMLElement;
  expect(el.classList).toContain('compact');
  expect(el.querySelector('sb-segmented.timeframe')).not.toBeNull();
  expect(el.querySelector('sb-segmented.basis')).toBeNull();
  expect(el.querySelector('.readout')).toBeNull();
  expect(el.querySelector('.caption')).toBeNull();
});

it('compact: a 72px chart, not drawn below 640', () => {
  const css = componentCss('app/workspaces/dashboard/panels/equity-candles.ts');
  expect(ruleBody(css, ':host(.compact) .chart')).toBe('height: 72px;');
  expect(css).toMatch(/@media \(max-width: 639px\) \{[^}]*:host\(\.compact\) \{\s*display: none;/);
});
```

- [ ] **Step 3: Write the failing figures spec** (`panels/dashboard-figures.spec.ts`)

Providers: `provideZonelessChangeDetection()`, `provideRouter([])`, `{ provide: EquityCandlesStore, useValue: equityCandlesStoreStub([]) }`, `{ provide: PreferencesStore, useValue: { values: () => ({}) } }`; `installMatchMediaPolyfill()`. Helper `renderWithFixture(inputs: Record<string, unknown>)` creates `DashboardFigures`, sets each input, runs `detectChanges` and returns `{ el, fixture }`; `render(inputs)` returns its `el`; `card(el, label)` finds the `sb-metric-card` whose `.label` text is `label`.

```ts
const TODAY: Realized = { amount: 42.5, pct: 0.6, n: 3, wins: 2, losses: 1 };
const month: ScopeSelection = { kind: 'preset', preset: '1M' };

it('lists six figures, four on a phone, the Portfolio hero first', () => {
  const el = render({ balance: 104382.15 });
  expect(figureCounts(el)).toEqual({ desktop: FIGURE_ROW_MAX, phone: FIGURE_ROW_PHONE_MAX });
  const row = el.querySelector('sb-stat-strip.figure-row .sb-figure-row')!;
  expect(row.firstElementChild!.tagName.toLowerCase()).toBe('sb-portfolio-value');
  expect(row.firstElementChild!.classList).toContain('compact');
});

it('labels open risk as book heat against the heat cap, linking to Risk', () => {
  const el = render({ bookHeat: '1,400 € · 1.40%', bookHeatCap: '6,000 € · 6.00%' });
  const tile = el.querySelector('a.risk-link[href="/risk"] sb-stat-tile')!;
  expect(tile.querySelector('.label')!.textContent!.trim()).toBe(BOOK_HEAT_LABEL);
  expect(tile.textContent).toContain('of 6,000 € · 6.00% heat cap');
  expect(el.textContent).not.toContain('Open risk');
  expect(bookHeatLine(null)).toBeNull();
});

it("shows Realised today under Today, with today's counts", () => {
  const el = render({ todayRealized: TODAY });
  expect(card(el, 'Realised today').textContent).toContain('+0.60% · 3 closed · 2W 1L');
  expect(card(el, 'Realised')).toBeUndefined();
});

it('shows Realised for the scope in every other one, with a today line beneath', () => {
  const el = render({ selection: month, realizedAmount: 900, todayRealized: TODAY });
  const sub = card(el, 'Realised').textContent!;
  expect(sub).toContain('Month');
  expect(sub).toContain('today 42.50 €');
  expect(card(el, 'Realised today')).toBeUndefined();
});

it("says today's figures could not load in that line, never a bare dash", () => {
  expect(todayLine(null, 'boom', '€')).toBe(`today: ${TODAY_UNAVAILABLE}`);
  expect(todayLine(null, null, '€')).toBeNull();
  const el = render({ selection: month, realizedAmount: 900, todayError: 'boom' });
  expect(card(el, 'Realised').textContent).toContain(TODAY_UNAVAILABLE);
});

it('hides Expectancy and Win rate on a phone and keeps their N and basis', () => {
  const { el, fixture } = renderWithFixture({ expectancyR: 0.21, expectancyN: 42, winRate: 54, winRateN: 42 });
  for (const label of ['Expectancy', 'Win rate']) expect(card(el, label).classList).toContain('no-phone');
  expect(card(el, 'Expectancy').textContent).toContain('N=42');
  const expectancy = fixture.debugElement.queryAll(By.directive(MetricCard))
    .map((d) => d.componentInstance as MetricCard).find((c) => c.label() === 'Expectancy')!;
  expect(expectancy.description()).toBe(PERF_BASIS.expectancy);
});

it('shows no Payoff ratio, Avg confidence or Open trades figure', () => {
  const labels = [...render({}).querySelectorAll('sb-metric-card .label')].map((l) => l.textContent!.trim());
  for (const gone of ['Payoff ratio', 'Avg confidence', 'Open trades']) expect(labels).not.toContain(gone);
});

it('rings the scope figures while a period loads, never the point-in-time ones', () => {
  const el = render({ selection: month, loading: true });
  const busy = [...el.querySelectorAll('sb-metric-card.loading .label')].map((l) => l.textContent!.trim());
  expect(busy).toEqual(expect.arrayContaining(['Expectancy', 'Win rate', 'Realised']));
  expect(busy).not.toContain('Open P&L');
});

it('says when the figures are the last ones, and passes the chart reset up', () => {
  const { el, fixture } = renderWithFixture({ stale: true });
  expect(el.querySelector('.stale-hint')!.textContent).toContain("Couldn't refresh for this range");
  let resets = 0;
  fixture.componentInstance.viewReset.subscribe(() => resets++);
  (fixture.debugElement.query(By.directive(PortfolioValue)).componentInstance as PortfolioValue).viewReset.emit();
  expect(resets).toBe(1);
});

it('gives the hero two columns of the row from 1024', () => {
  expect(componentCss('app/workspaces/dashboard/panels/dashboard-figures.ts'))
    .toMatch(/@media \(min-width: 1024px\) \{\s*:host ::ng-deep \.sb-figure-row > sb-portfolio-value \{\s*grid-column: span 2;/);
});
```

Also move the `describe` blocks of `trading-performance.spec.ts` that test only `withBasis`, `performanceSample` or `joinSub` into this file, importing them from `./dashboard-figures`.

- [ ] **Step 4: Run them to verify they fail**

Run: the narrow run with `--include src/app/workspaces/dashboard/panels/dashboard-figures.spec.ts`, then `portfolio-value.spec.ts`, then `equity-candles.spec.ts` (each under `src/app/workspaces/dashboard/panels/`).
Expected: FAIL — `./dashboard-figures` does not exist; `compact` is not an input.

- [ ] **Step 5: Add the compact modes**

`equity-candles.ts`: `readonly compact = input(false);` (doc: the figure-row hero's chart, v278 §2.1: the interval switch and the chart only) and a `host: { '[class.compact]': 'compact()' }` block. Wrap the `basis` `sb-field`, the `.readout` paragraph and the `.caption` paragraph in `@if (!compact())`. `equity-candles.component.scss`: `:host(.compact) .chart { height: 72px; }` after the `.chart` rule, and inside the existing `@include phone` block `:host(.compact) { display: none; }`.

`portfolio-value.ts`: `readonly compact = input(false);` with a host class binding; wrap the figure, change and as-of paragraphs in `<div class="lead">`; pass `[compact]="compact()"` to `sb-equity-candles`. Rewrite the "No panel of its own" doc paragraph: it renders as the Dashboard figure row's hero (`compact`), not inside a performance panel. `portfolio-value.component.scss`: `:host(.compact)` is a grid (`grid-template-columns: auto minmax(0, 1fr)`, `column-gap: var(--space-12)`, `align-items: center`), the chart in the second column from 1024 and under the lead below 1024 (`@include desktop-up`); `:host(.compact) .figure { font-size: var(--text-hero); }`; `:host(.compact) .lead` puts `.figure` and `.change` on one baseline row (`display: flex; flex-wrap: wrap; align-items: baseline; gap: var(--space-8)`), `.change` and `.as-of` lose their bottom margin there.

- [ ] **Step 6: Write `sb-dashboard-figures`**

Move `withBasis`, `performanceSample`, `joinSub` and `PERF_BASIS` (with their doc comments) from `trading-performance.ts` into `dashboard-figures.ts`; `trading-performance.ts` gets `export { PERF_BASIS, joinSub, performanceSample, withBasis } from './dashboard-figures';` and imports what it still uses. Add `BOOK_HEAT_LABEL`, `bookHeatLine`, `TODAY_UNAVAILABLE` and `todayLine` as in Interfaces (`fixed` from `ui/format` formats the amount).

Template: `@if (stale())` the `p.stale-hint[role=status]` with the existing wording; then `<sb-stat-strip [figures]="true" [class.stale]="stale()">` holding, in order: `sb-portfolio-value [compact]="true"` (balance, changePct, `[meta]="equityMeta()"`, points not bound, currency, chartTarget, both outputs passed up); `div.open-pnl` with the Open P&L `sb-metric-card` (sub as `openPnlSub` today: amount, "now · " outside Today) and the `openMeta` block (`sb-market-value`, `sb-incomplete-note`) copied from `trading-performance.ts`; `a.risk-link[routerLink=/risk]` wrapping `sb-stat-tile [label]="heatLabel" [value]="bookHeat()" [secondary]="heatLine()" hint="Breakdown on Risk →"`; the Realised `sb-metric-card` (`[label]`, `[description]` = `PERF_BASIS.realizedToday` or `PERF_BASIS.realized`, value, tint by `signTone`, unit ` <currency>`, `[sub]`, `[loading]` = `todayBusy` logic from `trading-performance.ts` under Today, `loading()` otherwise); Expectancy and Win rate `sb-metric-card`s exactly as in `trading-performance.ts` (same `basis`, `sample`, tones from `signTone` and `breakevenPairTone(winRate, payoffRatio, winRateN)`) plus `[phone]="false"`.

Realised sub-line: under Today the `todaySub` rule from `trading-performance.ts`; otherwise `joinSub(window, noCloseHint(realizedAmount), todayLine(...))` where `window` is `rangeChipLabel` under a Range, `'All days'` under All, else `presetLabel(preset)`, and `noCloseHint` keeps its wording ("none closed in range"; nothing under All). Doc comment: v278 §2.1's six figures, the phone four, book heat worded against the heat cap, and where Payoff, Avg confidence and Open trades went.

`dashboard-figures.component.scss`: `@use 'sb' as *;` then `:host { display: block; }`, the `.stale-hint` and `sb-stat-strip.stale` rules moved from `trading-performance.component.scss` (copy; that file goes in V278-11), and `@include desktop-up { :host ::ng-deep .sb-figure-row > sb-portfolio-value { grid-column: span 2; } }`. Tokens only, no literal colours.

- [ ] **Step 7: Run the specs to verify they pass**

Run the narrow run with each `--include` under `src/app/workspaces/dashboard/panels/`: `dashboard-figures.spec.ts`, `portfolio-value.spec.ts`, `equity-candles.spec.ts`, `trading-performance.spec.ts`; then `src/app/workspaces/dashboard/dashboard.spec.ts`.
Expected: PASS, 0 failed (the Dashboard still renders `sb-trading-performance`; V278-11 swaps it).

- [ ] **Step 8: Commit**

```bash
git add frontend/src/app/workspaces/dashboard/panels/dashboard-figures.ts frontend/src/app/workspaces/dashboard/panels/dashboard-figures.component.scss frontend/src/app/workspaces/dashboard/panels/dashboard-figures.spec.ts frontend/src/app/workspaces/dashboard/panels/portfolio-value.ts frontend/src/app/workspaces/dashboard/panels/portfolio-value.component.scss frontend/src/app/workspaces/dashboard/panels/portfolio-value.spec.ts frontend/src/app/workspaces/dashboard/panels/equity-candles.ts frontend/src/app/workspaces/dashboard/panels/equity-candles.component.scss frontend/src/app/workspaces/dashboard/panels/equity-candles.spec.ts frontend/src/app/workspaces/dashboard/panels/trading-performance.ts frontend/src/app/workspaces/dashboard/panels/trading-performance.spec.ts
git commit -m "feat(dashboard): six-figure row with the Portfolio hero and book heat (V278-8b)"
```

### Task V278-9: Dashboard "Today" panel with its view switch

**Model:** sonnet — one small new component (a view switch over three content slots) and its spec; the reset rule is one `linkedSignal`.

**Files:**
- Create: `frontend/src/app/workspaces/dashboard/panels/today-panel.ts`, `today-panel.component.scss`, `today-panel.spec.ts`

**Interfaces:**
- Consumes: `Segmented` / `SegmentOption` (`ui/segmented.ts`).
- Produces (consumed by V278-11):
  - `export type TodayView = 'activity' | 'flips' | 'held'`
  - `export const TODAY_VIEWS: readonly SegmentOption[] = [{ value: 'activity', label: 'Activity' }, { value: 'flips', label: 'Flips' }, { value: 'held', label: 'Held back' }]`
  - `TodayPanel`, selector `sb-today-panel`: `intraday = input(false)`; content slots `[today-activity]`, `[today-flips]`, `[today-held]`; DOM: `sb-segmented.today-views` (group label "Today") only while `intraday()` is true, then three `div.view` wrappers (`data-view="activity|flips|held"`), each `[hidden]` unless it is the current view.

Spec §2.1: the secondary column's first block is "a Today panel whose view switch is Activity / Flips / Held back (the latter two only while intraday is shown, as today)". The three views stay the existing components (`sb-recent-activity`, `sb-intraday-flips`, `sb-held-back`), each inside its own `sb-async` in the Dashboard template (V278-11), so each keeps its panel heading, About hint, loading, empty (`measured-zero`) and error states, and `sb-held-back` keeps its shadow heading ("Would have held back today"). The Today panel therefore draws no `sb-panel` of its own (a panel inside a panel would double the frame); the switch, named "Today", sits directly above the current view. With intraday off there is one view and no switch, exactly as the page reads today.

- [ ] **Step 1: Write the failing spec** (`panels/today-panel.spec.ts`)

```ts
@Component({
  imports: [TodayPanel],
  template: `
    <sb-today-panel [intraday]="intraday()">
      <p today-activity class="probe-activity">A</p>
      <p today-flips class="probe-flips">F</p>
      <p today-held class="probe-held">H</p>
    </sb-today-panel>`,
})
class Host { readonly intraday = signal(false); }

function mount(intraday: boolean) {
  TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  const fixture = TestBed.createComponent(Host);
  fixture.componentInstance.intraday.set(intraday);
  fixture.detectChanges();
  return fixture;
}
const shown = (el: HTMLElement) =>
  [...el.querySelectorAll<HTMLElement>('sb-today-panel .view')].filter((v) => !v.hidden).map((v) => v.dataset['view']);
const segment = (el: HTMLElement, label: string) =>
  [...el.querySelectorAll<HTMLButtonElement>('.today-views .segment')].find((b) => b.textContent!.trim() === label)!;

it('shows Activity alone, with no switch, while intraday is off', () => {
  const el = mount(false).nativeElement as HTMLElement;
  expect(el.querySelector('sb-segmented')).toBeNull();
  expect(shown(el)).toEqual(['activity']);
  expect(el.querySelector('.view[data-view="activity"] .probe-activity')).not.toBeNull();
});

it('offers Activity, Flips and Held back as one group named Today while intraday is on', () => {
  const el = mount(true).nativeElement as HTMLElement;
  expect(el.querySelector('.today-views [role="group"]')!.getAttribute('aria-label')).toBe('Today');
  expect([...el.querySelectorAll('.today-views .segment')].map((b) => b.textContent!.trim()))
    .toEqual(TODAY_VIEWS.map((v) => v.label));
  expect(TODAY_VIEWS.map((v) => v.label)).toEqual(['Activity', 'Flips', 'Held back']);
});

it('shows only the picked view', () => {
  const fixture = mount(true);
  const el = fixture.nativeElement as HTMLElement;
  segment(el, 'Held back').click();
  fixture.detectChanges();
  expect(shown(el)).toEqual(['held']);
  segment(el, 'Flips').click();
  fixture.detectChanges();
  expect(shown(el)).toEqual(['flips']);
});

it('goes back to Activity when intraday turns off, and stays there when it returns', () => {
  const fixture = mount(true);
  const el = fixture.nativeElement as HTMLElement;
  segment(el, 'Flips').click();
  fixture.detectChanges();
  fixture.componentInstance.intraday.set(false);
  fixture.detectChanges();
  expect(shown(el)).toEqual(['activity']);
  fixture.componentInstance.intraday.set(true);
  fixture.detectChanges();
  expect(shown(el)).toEqual(['activity']);
  expect(el.querySelector('.today-views .segment.current')!.textContent!.trim()).toBe('Activity');
});

it('draws no panel of its own around the views', () => {
  const el = mount(true).nativeElement as HTMLElement;
  expect(el.querySelector('sb-today-panel > sb-panel, sb-today-panel > section')).toBeNull();
});

it('hides a hidden view even where a view sets its own display', () => {
  expect(ruleBody(componentCss('app/workspaces/dashboard/panels/today-panel.ts'), '.view[hidden]')).toBe('display: none;');
});
```

- [ ] **Step 2: Run it to verify it fails**

Run: the narrow run with `--include src/app/workspaces/dashboard/panels/today-panel.spec.ts`
Expected: FAIL — `./today-panel` does not exist.

- [ ] **Step 3: Write `sb-today-panel`** (`panels/today-panel.ts`)

`TodayView`, `TODAY_VIEWS` as in Interfaces. `readonly intraday = input(false);` and `protected readonly view = linkedSignal<boolean, TodayView>({ source: this.intraday, computation: (on, previous) => (on && previous ? previous.value : 'activity') })` — the reset rule: off always means Activity, and turning on again starts on Activity. `protected pick(value: string): void` sets `view` only when `value` is one of `TODAY_VIEWS`' values. Template:

```html
@if (intraday()) {
  <sb-segmented class="today-views" label="Today" [options]="views" [value]="view()" (valueChange)="pick($event)" />
}
<div class="view" data-view="activity" [hidden]="view() !== 'activity'"><ng-content select="[today-activity]" /></div>
<div class="view" data-view="flips" [hidden]="view() !== 'flips'"><ng-content select="[today-flips]" /></div>
<div class="view" data-view="held" [hidden]="view() !== 'held'"><ng-content select="[today-held]" /></div>
```

(`views` is `TODAY_VIEWS` spread into a mutable array for `sb-segmented`'s `SegmentOption[]` input.) Doc comment: spec v278 §2.1, why there is no own panel (the paragraph above, short), and that the three slots are always projected (the Dashboard wraps flips and held back in `@if (intradayShown())`, so off means their slots are simply empty).

`today-panel.component.scss`: `@use 'sb' as *;` `:host { display: block; min-width: 0; }`, `.today-views { margin-bottom: var(--space-8); }`, `.view[hidden] { display: none; }`. Tokens only.

- [ ] **Step 4: Run it to verify it passes**

Run: the narrow run with `--include src/app/workspaces/dashboard/panels/today-panel.spec.ts`
Expected: PASS, 0 failed.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/workspaces/dashboard/panels/today-panel.ts frontend/src/app/workspaces/dashboard/panels/today-panel.component.scss frontend/src/app/workspaces/dashboard/panels/today-panel.spec.ts
git commit -m "feat(dashboard): Today panel switching activity, flips and held back (V278-9)"
```

### Task V278-10: Open positions head: counts, Avg confidence, close-all in its `⋯`

**Model:** sonnet — replaces a hand-rolled menu with `sb-overflow-menu` and rewrites the spec blocks that pin it; the confirm and its wording do not change.

**Files:**
- Create: `frontend/src/app/workspaces/dashboard/positions-head.ts`, `positions-head.spec.ts`
- Modify: `frontend/src/app/workspaces/dashboard/dashboard.ts` (template `page-actions` block and the positions panel's `panel-actions`; members around :799-830; host listeners :212-216; imports)
- Modify: `frontend/src/app/workspaces/dashboard/dashboard.component.scss` (`.close-all-menu` rules deleted; head rules added)
- Modify: `frontend/src/app/workspaces/dashboard/dashboard.spec.ts` (`Dashboard v85 close-all` :548-663, two tests in `Dashboard on sb-page` :1303-1324, `Dashboard for a viewer` :1395-1443)

**Interfaces:**
- Consumes: V278-3 — `OverflowItem`, `visibleItems`, `OverflowMenu` (`sb-overflow-menu`: `owner`, `items`, `picked`; DOM `button.trigger`, `button.item[data-id]`, `aria-disabled="true"` on a disabled row, trigger not drawn when no row is left for the session); V278-4 — the toolbar selectors V278-4 left in `dashboard.spec.ts` (`sb-page .toolbar .actions` in place of `header.bar .actions`); `CloseScope` (`api/models.ts`: `'open' | 'partial' | 'open_partial'`); `DashboardStore.avgConfidence()`; `KPI_HELP.avgConfidence`; `fixed` (`ui/format`).
- Produces, from `positions-head.ts`:
  - `export function positionsCountText(open: number, resting: number): string` → `` `${open} open · ${resting} resting` ``
  - `export const CLOSE_ALL_ITEMS: readonly OverflowItem[]` = `close-open` "Close all open", `close-partial` "Close all partial", `close-open-partial` "Close all open/partial", each `adminOnly: true, destructive: true`, in that order
  - `export function closeAllItems(active: number, partial: number): OverflowItem[]` — `CLOSE_ALL_ITEMS` with `disabled` set when the row's scope has nothing to close (open: `active === 0`; partial: `partial === 0`; both: `active + partial === 0`)
  - `export function closeScopeFor(id: string): CloseScope | null` (`close-open` → `'open'`, `close-partial` → `'partial'`, `close-open-partial` → `'open_partial'`, anything else null)
  - `export const RESTING_LINK = { path: '/trades', queryParams: { status: 'PENDING' } } as const` (Trades › Pending; V278-12 keeps `status=PENDING` meaning Pending)
  - In `dashboard.ts`: `Dashboard.restingCount` (`lifecycleCounts()['PENDING'] ?? 0`); the hand-rolled close-all menu, `closeAllMenuOpen`, `closeAllMenuRef`, `toggleCloseAllMenu`, `onDocumentClickForCloseAllMenu` and both document host listeners are deleted.

Spec §2.1: the head shows "N open · M resting" (resting = PENDING plans awaiting a fill, linking to Trades › Pending), Avg confidence (an open-positions measure, moved from the figure cards), the attention count and `⋯`; the market chip goes (the bar's status carries the market phase). §1.1/§1.6: bulk close is a menu row only, admin only, destructive, behind the unchanged hold-to-confirm. The counts read `lifecycleCounts()` — today's response, falling back to the all-time open counts — the same source the tabs and the close-all count already use.

- [ ] **Step 1: Gate**

Run: `git grep -n "sb-price-ladder" frontend/src/app/workspaces/dashboard` (v277 A11).
Expected: non-empty (v277 R2/R3's rows are in place, so this task edits the positions panel as v277 left it). Empty: stop `BLOCKED:` with the output.

- [ ] **Step 2: Write the failing unit spec** (`positions-head.spec.ts`)

```ts
it('words the head count as open and resting', () => {
  expect(positionsCountText(3, 2)).toBe('3 open · 2 resting');
  expect(positionsCountText(0, 0)).toBe('0 open · 0 resting');
});

it('lists the three close-all scopes as admin-only destructive rows', () => {
  expect(CLOSE_ALL_ITEMS.map((i) => [i.id, i.label])).toEqual([
    ['close-open', 'Close all open'], ['close-partial', 'Close all partial'], ['close-open-partial', 'Close all open/partial'],
  ]);
  expect(CLOSE_ALL_ITEMS.every((i) => i.adminOnly && i.destructive)).toBe(true);
  expect(visibleItems(CLOSE_ALL_ITEMS, false)).toEqual([]);
});

it('disables a scope with nothing to close', () => {
  expect(closeAllItems(0, 1).map((i) => !!i.disabled)).toEqual([true, false, false]);
  expect(closeAllItems(2, 0).map((i) => !!i.disabled)).toEqual([false, true, false]);
  expect(closeAllItems(0, 0).every((i) => i.disabled)).toBe(true);
});

it('maps each row to its close scope and nothing else', () => {
  expect(['close-open', 'close-partial', 'close-open-partial', 'refresh'].map(closeScopeFor))
    .toEqual(['open', 'partial', 'open_partial', null]);
});
```

- [ ] **Step 3: Rewrite the Dashboard spec blocks**

In `Dashboard v85 close-all`: `pickCloseAllScope(fixture, label)` clicks `.positions-panel sb-overflow-menu button.trigger`, then the `button.item` whose trimmed text is `label`. The menu test becomes:

```ts
it('opens a menu of three scopes on the Open positions panel rather than closing on one click', async () => {
  const fixture = await loaded({ lifecycle: { ACTIVE: 2, PARTIAL: 1 } as never });
  const el = fixture.nativeElement as HTMLElement;
  const trigger = el.querySelector<HTMLButtonElement>('.positions-panel sb-overflow-menu button.trigger')!;
  expect(trigger.getAttribute('aria-label')).toBe('More actions for Open positions');
  trigger.click();
  fixture.detectChanges();
  expect([...el.querySelectorAll('.positions-panel button.item')].map((b) => b.textContent!.trim()))
    .toEqual(['Close all open', 'Close all partial', 'Close all open/partial']);
  expect(isDialogOpen(el)).toBe(false);
});
```

`asks before closing…`, `posts once confirmed…`, `closes only the picked scope`, `reports a partial failure…`, `holds the close-all confirm` and `puts no destructive bulk operations… D14` keep their assertions. `offers nothing to close when the book is empty` opens the menu and asserts every `.positions-panel button.item` has `aria-disabled="true"`, and that clicking one opens no dialog.

In `Dashboard on sb-page`: replace `puts Close all in the header actions as danger-quiet…` with

```ts
it('puts Close all in the Open positions menu only: not in the page toolbar, not in the table', async () => {
  const el = (await loaded({ lifecycle: { ACTIVE: 2, PARTIAL: 1 } as never })).nativeElement as HTMLElement;
  expect(el.querySelector('.positions-panel sb-overflow-menu')).not.toBeNull();
  expect(el.querySelector('sb-page .toolbar [data-action="close-all"], sb-page .toolbar .close-all-menu')).toBeNull();
  expect(el.querySelector('sb-positions-table sb-overflow-menu')).toBeNull();
});
```

and delete `opens the close-all menu from the header and closes it on an outside click` (outside click and Escape are `sb-overflow-menu`'s own tests, V278-3). Keep `projects the close-all dialog and nothing destructive into a scope bar`.

Add, in a new `describe('Dashboard Open positions head (v278 §2.1)')`:

```ts
it('counts open and resting plans, resting linking to Trades › Pending', async () => {
  const el = (await loaded({ lifecycle: { PENDING: 2, ACTIVE: 2, PARTIAL: 1 } as never })).nativeElement as HTMLElement;
  const count = el.querySelector('.positions-panel .positions-count')!;
  expect(count.textContent!.replace(/\s+/g, ' ').trim()).toBe(positionsCountText(3, 2));
  expect(count.querySelector('a.resting-link')!.getAttribute('href')).toBe('/trades?status=PENDING');
});

it('shows Avg confidence in the head, with its about hint', async () => {
  const el = (await loaded({ avg_confidence: 72.46 })).nativeElement as HTMLElement;
  const avg = el.querySelector('.positions-panel .avg-confidence')!;
  expect(avg.textContent).toContain('Avg confidence');
  expect(avg.textContent).toContain('72.5');
  expect(avg.querySelector('sb-hint')).not.toBeNull();
});

it('shows a dash, never a zero, when there is no confidence figure', async () => {
  const el = (await loaded({ avg_confidence: null })).nativeElement as HTMLElement;
  expect(el.querySelector('.positions-panel .avg-confidence strong')!.textContent!.trim()).toBe('—');
});

it('drops the market chip: the bar carries the market phase', async () => {
  const el = (await loaded()).nativeElement as HTMLElement;
  expect(el.querySelector('sb-market-chip')).toBeNull();
});
```

In `Dashboard for a viewer`: the admin test asserts `.positions-panel sb-overflow-menu button.trigger` is present (instead of the header button); `leaves a viewer an empty header slot…` becomes `leaves a viewer no close-all menu: no trigger, no rows`, asserting `.positions-panel sb-overflow-menu button.trigger` and `[data-id^="close-"]` are null and the head count and Avg confidence still render. The `header(el)` helper goes if nothing uses it any more.

- [ ] **Step 4: Run both to verify they fail**

Run: the narrow run with `--include src/app/workspaces/dashboard/positions-head.spec.ts`, then `--include src/app/workspaces/dashboard/dashboard.spec.ts`
Expected: FAIL — `./positions-head` does not exist; no `.positions-count`, no `sb-overflow-menu` in the panel.

- [ ] **Step 5: Write `positions-head.ts`**

The exports in Interfaces, with a doc comment: the Open positions panel head (v278 §2.1), why close-all lives in the panel's `⋯` (bulk close is a menu row only, admin only, destructive last, §1.1/§1.6) and that `RESTING_LINK`'s `status=PENDING` is the Trades Pending filter.

- [ ] **Step 6: Rewire the Dashboard**

`dashboard.ts`:
- Template: delete the whole `<div *sbIfAdmin page-actions class="close-all-menu" …>` block and the comment above it. In the positions `sb-panel`, replace `<sb-market-chip panel-actions />` with, in this order: `<p panel-actions class="positions-count"><span class="open-count">{{ openCount() }} open</span> · <a class="resting-link sb-hit" [routerLink]="resting.path" [queryParams]="resting.queryParams">{{ restingCount() }} resting</a></p>`; `<span panel-actions class="avg-confidence">Avg confidence <strong class="num">{{ avgConfidenceText() }}</strong><sb-hint [text]="help.avgConfidence" label="About Avg confidence" align="left" /></span>`; then the existing attention count, Refresh and lifecycle hint unchanged; last `<sb-overflow-menu panel-actions owner="Open positions" [items]="closeAllMenu()" (picked)="onCloseAllPicked($event)" />`.
- Members: `protected readonly resting = RESTING_LINK;`, `protected readonly help = KPI_HELP;`, `protected readonly restingCount = computed(() => this.lifecycleCounts()['PENDING'] ?? 0);`, `protected readonly avgConfidenceText = computed(() => { const v = this.store.avgConfidence(); return v === null ? '—' : fixed(v, 1); });`, `protected readonly closeAllMenu = computed(() => closeAllItems(this.activeCount(), this.partialCount()));`, `protected onCloseAllPicked(id: string): void` (sets `confirmCloseAll` to `closeScopeFor(id)` when not null). `requestCloseAll` folds into it. Delete `closeAllMenuOpen`, `closeAllMenuRef`, `toggleCloseAllMenu`, `onDocumentClickForCloseAllMenu` and the two `(document:…)` host entries with their comment (keep `class: 'register-presentation'`).
- Imports: add `OverflowMenu`, `RouterLink`; drop `MarketChip`; drop `ElementRef`/`viewChild` from the Angular import only if nothing else uses them (`positionsPanel` still does). Rewrite the `/* -- v85 D13/D14 */` comment block to say the scope is picked from the panel's `⋯`.

`dashboard.component.scss`: delete the `.close-all-menu` comment and its three rules. Add `.positions-count, .avg-confidence { margin: 0; font-size: var(--text-chip); color: var(--text-secondary); white-space: nowrap; }`, `.avg-confidence strong { color: var(--text); font-variant-numeric: tabular-nums; }`. Tokens only.

- [ ] **Step 7: Run both to verify they pass**

Run: the narrow run with `--include src/app/workspaces/dashboard/positions-head.spec.ts`, then `--include src/app/workspaces/dashboard/dashboard.spec.ts`, then `--include src/app/workspaces/dashboard/dashboard.swap.spec.ts` and `--include src/app/workspaces/dashboard/dashboard.memory.spec.ts`.
Expected: PASS, 0 failed. `git grep -n "closeAllMenuOpen\|toggleCloseAllMenu\|onDocumentClickForCloseAllMenu\|close-all-menu" -- frontend/src` prints nothing.

- [ ] **Step 8: Check the three widths**

Run: `node frontend/scripts/layout-audit.mjs --only /dashboard --widths 390,768,1440`
Expected: exit 0; the head wraps inside the panel at 390 with no sideways scroll, and the `⋯` trigger is a 44px target there. A failure is fixed in `dashboard.component.scss`, never allow-listed.

- [ ] **Step 9: Commit**

```bash
git add frontend/src/app/workspaces/dashboard/positions-head.ts frontend/src/app/workspaces/dashboard/positions-head.spec.ts frontend/src/app/workspaces/dashboard/dashboard.ts frontend/src/app/workspaces/dashboard/dashboard.component.scss frontend/src/app/workspaces/dashboard/dashboard.spec.ts
git commit -m "feat(dashboard): Open positions head with counts, Avg confidence and the close-all menu (V278-10)"
```

### Task V278-11: Dashboard composition: toolbar, figures, 8 + 4, Today, phone

**Model:** sonnet — recomposes one page template from pieces earlier tasks built and rewrites the spec blocks that pin the old layout; deletes one panel with its spec.

**Files:**
- Modify: `frontend/src/app/workspaces/dashboard/dashboard.ts` (template, `PAGE_ORDER`, doc comment, `riskCapText`, imports)
- Modify: `frontend/src/app/workspaces/dashboard/dashboard.component.scss` (`.performance-stack` → `.figures-stack`)
- Modify: `frontend/src/app/workspaces/dashboard/dashboard.spec.ts`
- Delete: `frontend/src/app/workspaces/dashboard/panels/trading-performance.ts`, `trading-performance.component.scss`, `trading-performance.spec.ts`
- Modify: `frontend/src/app/workspaces/dashboard/panels/panel-help.ts`, `panel-help.spec.ts`
- Modify: `frontend/src/app/workspaces/dashboard/panels/dashboard-figures.ts` (drop `PERF_BASIS.payoffRatio` with its help text; V278-8b's own file)

**Interfaces:**
- Consumes: V278-4 — `Page.layout` (`'aside'`, host class `layout-aside`), `[page-toolbar]` in `div.toolbar-left`, `[page-actions]` in `div.toolbar-right .actions`, the page `⋯` shape `<sb-overflow-menu page-actions [asOf]="true" …/>`; V278-3 — `OverflowMenu`, `OverflowItem`; V278-6 — `figureCounts`, `FIGURE_ROW_MAX`, `FIGURE_ROW_PHONE_MAX`; V278-8 — `ScopePresets` (`sb-scope-presets`: `selection`, `presetChange`); V278-8b — `DashboardFigures` (inputs and outputs listed there), `BOOK_HEAT_LABEL`, `TODAY_UNAVAILABLE`, `PERF_BASIS`, `withBasis`; V278-9 — `TodayPanel` (`intraday`, slots `[today-activity]`, `[today-flips]`, `[today-held]`); V278-10 — the positions head as left there.
- Produces: nothing later tasks consume. `DASHBOARD_PANEL_ORDER` keeps its shape, with `PAGE_ORDER = ['figures', 'positions', 'today', 'movers']`.

The page, spec §2.1: toolbar (left: the date scope; right: as-of mark and the page `⋯`, which carries the as-of line on a phone and has no other row), figures (six; four on a phone), primary Open positions (8 of 12 from 1440, 12 below, through `layout="aside"`), secondary Today then Market movers (one 4-column stack from 1440; a 6 + 6 pair from 1024 to 1439; stacked below 1024). The Trading performance panel and its v240 phone summary are deleted: the figure row does their job. Every moved panel keeps its `sb-async` loading, empty (`measured-zero`) and error states and its retry.

- [ ] **Step 1: Gate**

Run: `git grep -n "sb-price-ladder" frontend/src/app/workspaces/dashboard` (v277 A11) and `git grep -n "<h1" frontend/src/app/ui/page.ts` (A1).
Expected: the first non-empty, the second empty. Otherwise stop `BLOCKED:` with the output.

- [ ] **Step 2: Rewrite the Dashboard spec**

Imports: `PERF_BASIS`, `withBasis`, `DashboardFigures`, `BOOK_HEAT_LABEL`, `TODAY_UNAVAILABLE` from `./panels/dashboard-figures`; `figureCounts` from `../../ui/testing/figure-row`; `FIGURE_ROW_MAX`, `FIGURE_ROW_PHONE_MAX` from `../../ui/stat-strip`; drop `TradingPerformance`. `openRiskTile` reads `sb-dashboard-figures a.risk-link sb-stat-tile`. Every `sb-trading-performance` selector becomes `sb-dashboard-figures`; `.performance-stack` becomes `.figures-stack`; `.performance-async` becomes `.figures-async`.

Replace `puts Trading performance above open positions, then activity and movers` with:

```ts
it('lays out toolbar, figures, positions, then Today and movers (v278 §2.1)', async () => {
  const el = (await loaded()).nativeElement as HTMLElement;
  const page = el.querySelector('sb-page')!;
  expect(page.classList).toContain('layout-aside');
  expect(page.querySelector('div.toolbar-left > sb-scope-presets')).not.toBeNull();
  expect(page.querySelector('div.toolbar-right .actions > sb-overflow-menu')).not.toBeNull();
  const lead = page.querySelector('div.kpis.slot > [page-kpis]')!;
  expect(lead.classList).toContain('figures-async');
  expect(lead.querySelector('.figures-stack > sb-dashboard-figures')).not.toBeNull();
  expect(page.querySelector('div.primary.slot > sb-split-host.positions-split sb-panel.positions-panel')).not.toBeNull();
  const secondary = [...page.querySelectorAll('div.secondary.slot > [page-secondary]')];
  expect(secondary.map((s) => s.tagName.toLowerCase() === 'sb-today-panel' ? 'today' : s.classList.contains('movers-async') ? 'movers' : '?'))
    .toEqual(['today', 'movers']);
  const today = secondary[0];
  expect(['activity-async', 'flips-async', 'held-async'].map((c) => today.querySelector(`sb-async.${c}`) !== null))
    .toEqual([true, true, true]);
});

it('keeps only Activity in Today while the intraday gate is off', async () => {
  const fixture = await loaded();
  intradayStub.response.set(null);   // seed() replaces the stub, so switch it off after loading
  fixture.detectChanges();
  const el = fixture.nativeElement as HTMLElement;
  expect(el.querySelector('sb-today-panel sb-async.activity-async')).not.toBeNull();
  expect(el.querySelector('sb-today-panel sb-async.flips-async, sb-today-panel sb-async.held-async')).toBeNull();
  expect(el.querySelector('sb-today-panel sb-segmented')).toBeNull();
});

it('draws no Trading performance panel and no phone summary', async () => {
  const el = (await loaded()).nativeElement as HTMLElement;
  expect(el.querySelector('sb-trading-performance, .mobile-summary')).toBeNull();
});
```

`Dashboard headline figures`: `has no stat strip of its own…` becomes `has one figure row: six figures, four on a phone` (`figureCounts(el)` equals `{ desktop: FIGURE_ROW_MAX, phone: FIGURE_ROW_PHONE_MAX }` and every `sb-stat-strip` on the page outside `sb-positions-table` is inside `sb-dashboard-figures`); `shows open risk as money and % of account, the cap beneath, linking to Risk` asserts the tile label is `BOOK_HEAT_LABEL` and its text holds `of ` + the cap money and % + ` heat cap`; `shows realised money signed, with the closes behind it, and the open count` drops the open-count assertion (V278-10's head test owns it).

`Today and Period modes`: `has no separate Realised P&L panel` expects `.figures-stack` children `['sb-dashboard-figures']`; `opens in Today` reads `sb-page .toolbar sb-scope-presets .segment.current` as `Today`; `switches to Period on a wider preset` expects busy `['Win rate', 'Expectancy', 'Realised']`, the metric-card labels to have length 4 (Open P&L, Realised, Expectancy, Win rate), and `card(el, 'Realised')` to contain `Month` and `today 42.50 €`. `sends the chart Latest button back to Today` emits `viewReset` on the `DashboardFigures` instance. `routes the panel presets back into the store` becomes `routes the toolbar presets back into the store`: click the `sb-scope-presets .segment` labelled `All` (scope `all`), then `Month` (preset `1M`, scope `range`). `gives every panel on the page a tooltip…` drops `withBasis(PANEL_HELP.tradingPerformance)`; `explains each KPI card through a hint…, payoff ratio included` becomes `explains each figure card through a hint beside its label` over Open P&L, Expectancy, Win rate and Realised today.

`Dashboard lifecycle tab counts`: `says today's figures could not load instead of ringing forever` reads `card 'Realised'` (not loading, text contains `TODAY_UNAVAILABLE`); replace `says today's figures could not load in the 390px phone summary too` with:

```ts
it('keeps Realised, with the failed today line, among the four phone figures', async () => {
  vi.spyOn(window, 'innerWidth', 'get').mockReturnValue(390);
  const fixture = await todayFailedInPeriod();
  const el = fixture.nativeElement as HTMLElement;
  expect(figureCounts(el).phone).toBe(FIGURE_ROW_PHONE_MAX);
  const realised = [...el.querySelectorAll<HTMLElement>('sb-metric-card')]
    .find((c) => c.querySelector('.label')!.textContent!.trim() === 'Realised')!;
  expect(realised.classList).not.toContain('no-phone');
  expect(realised.textContent).toContain(TODAY_UNAVAILABLE);
  expect(el.querySelector('.mobile-summary')).toBeNull();
});
```

`Dashboard panel order`: the band test expects `['figures', 'positions', 'today', 'movers']` at every band, its comment saying the figure row leads (v278 §2.1). `Dashboard for a viewer`: add `it('gives a viewer the same figures, Today and movers, and no menu rows', …)` — `figureCounts(el)` unchanged from the admin's, `sb-today-panel` present, no `button.item` anywhere after clicking every drawn `button.trigger`. `keeps the header and the dialogs out of the scope bar` keeps its assertion (the toolbar is not the scope slot).

- [ ] **Step 3: Rewrite the help copy and its spec**

`panel-help.spec.ts`: `PANEL_HELP` keys lose `tradingPerformance`; `KPI_HELP` keys lose `openTrades` and `payoffRatio` (Payoff leaves the Dashboard; open trades is the head count). Delete `defines the payoff ratio in plain words, with an example` and drop `payoffRatio` from the basis loop. `keeps the two realised figures pointing at each other` stays and gains `expect(KPI_HELP.realized).toContain('line beneath it')`.

`panel-help.ts`: delete `tradingPerformance`, `openTrades`, `payoffRatio`. `realized` becomes `'Profit or loss from trades closed in the selected period, in the account currency. Under Today the figure is Realised today; in any wider period it is this one, with Realised today on the line beneath it. ' + PERFORMANCE_CAVEAT`. `realizedToday` becomes `'Profit or loss locked in by trades that closed today (Berlin day), with how many closed and how many won or lost. Always today: the figure under Today, and the line beneath Realised in any wider period. ' + PERFORMANCE_CAVEAT`. `dashboard-figures.ts`: `PERF_BASIS` loses `payoffRatio`.

- [ ] **Step 4: Run them to verify they fail**

Run: the narrow run with `--include src/app/workspaces/dashboard/dashboard.spec.ts`, then `--include src/app/workspaces/dashboard/panels/panel-help.spec.ts`
Expected: FAIL — no `sb-scope-presets`, `sb-dashboard-figures` or `sb-today-panel` on the page; `trading-performance` still imported by the page.

- [ ] **Step 5: Recompose the template**

`dashboard.ts`, inside `<sb-page layout="aside">` (V278-4 already dropped `[secondaryFromTablet]`), in this order:

```html
<sb-scope-presets page-toolbar [selection]="store.selection()" (presetChange)="store.setPreset($event)" />
<sb-overflow-menu page-actions [asOf]="true" [items]="pageMenu" />

<sb-async page-kpis class="figures-async" …the inputs, emptyReason, emptyTitle, shape="tiles", [size]="{ n: 6 }" and (retry) of today's performance-async…>
  <div class="figures-stack">
    <sb-dashboard-figures
      [balance]="store.balance()" [changePct]="store.equityChangePct()" [equityMeta]="store.equityMeta()"
      [openPnlPct]="store.openPnlPct()" [openPnlAmount]="store.openPnlAmount()" [openMeta]="store.openMeta()"
      [bookHeat]="openRiskText()" [bookHeatCap]="heatCapText()"
      [realizedAmount]="store.realizedAmount()" [todayRealized]="store.todayRealized()"
      [todayLoading]="store.todayLoading()" [todayError]="store.todayError()"
      [expectancyR]="store.expectancyR()" [expectancyN]="store.expectancyN()"
      [winRate]="store.winRate()" [winRateN]="store.winRateN()" [payoffRatio]="store.payoffRatio()"
      [currency]="connection.currency()" [selection]="store.selection()"
      [stale]="store.stale()" [loading]="store.loading()" [chartTarget]="store.chartTarget()"
      (chartRangeChange)="store.setRange($event)" (viewReset)="store.resetView()" />
    @if (fxMissing() > 0) { <p class="fx-caveat" role="note">{{ fxText(fxMissing()) }}</p> }
  </div>
</sb-async>
```

then the `sb-split-host page-primary` block unchanged; then `<sb-today-panel page-secondary [intraday]="intradayShown()">` holding the existing activity `sb-async` with `today-activity` in place of `page-secondary`, and inside `@if (intradayShown())` the flips and held `sb-async`s with `today-flips` / `today-held` (one `@if`, both blocks, attributes and children otherwise unchanged); then the movers `sb-async page-secondary` unchanged; then the confirm dialog. Members: `protected readonly pageMenu: readonly OverflowItem[] = [];` (doc: the Dashboard has no page action; the `⋯` exists for the phone as-of line, §1.5); `riskCapText` becomes `heatCapText` returning `riskUnits(cap, balance, currency)` or null (the "of … heat cap" wording is `bookHeatLine`'s); `openRiskText`'s comment says book heat against the heat cap (`PORTFOLIO_HEAT_CAP_PCT`), not the 2% per-trade cap. `PAGE_ORDER = ['figures', 'positions', 'today', 'movers']`; rewrite the `DASHBOARD_PANEL_ORDER` and "On `sb-page`" doc paragraphs to §2.1's layout (no `h1` claim, no header Close all). Imports: add `ScopePresets`, `DashboardFigures`, `TodayPanel`; drop `TradingPerformance` and anything only it used.

`dashboard.component.scss`: rename `.performance-stack` to `.figures-stack` (same rule).

Delete `panels/trading-performance.ts`, `trading-performance.component.scss` and `trading-performance.spec.ts`.

- [ ] **Step 6: Run the specs to verify they pass**

Run the narrow run with each `--include` under `src/app/workspaces/dashboard/`: `dashboard.spec.ts`, `dashboard.swap.spec.ts`, `dashboard.memory.spec.ts`, `dashboard-revisit.spec.ts`, `panels/panel-help.spec.ts`, `panels/dashboard-figures.spec.ts`; then `--include src/app/workspaces/workspace-consistency.spec.ts` and `--include src/app/ui/async-coverage.spec.ts`.
Expected: PASS, 0 failed. `git grep -n "trading-performance\|TradingPerformance\|mobile-summary\|tradingPerformance\|KPI_HELP.payoffRatio\|KPI_HELP.openTrades" -- frontend/src` prints nothing.

- [ ] **Step 7: Check the page at every width and the budget**

Run: `node frontend/scripts/layout-audit.mjs --only /dashboard --widths 390,768,1023,1024,1280,1440,1920 --measure primary-top`
Expected: exit 0. At 1440×900 the positions panel's top is within `PRIMARY_TOP_BUDGET.dashboard`; at 390×844 within 60% of the height; Today and movers sit beside the positions from 1440, as a 6 + 6 pair at 1024 and 1280, stacked at 768 and 390; the phone shows four figures and the toolbar has no sideways page scroll. Over budget or a layout problem is fixed in the page, never allow-listed; if the budget cannot be met, stop and report the measured top.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/app/workspaces/dashboard/dashboard.ts frontend/src/app/workspaces/dashboard/dashboard.component.scss frontend/src/app/workspaces/dashboard/dashboard.spec.ts frontend/src/app/workspaces/dashboard/panels/panel-help.ts frontend/src/app/workspaces/dashboard/panels/panel-help.spec.ts frontend/src/app/workspaces/dashboard/panels/dashboard-figures.ts
git rm frontend/src/app/workspaces/dashboard/panels/trading-performance.ts frontend/src/app/workspaces/dashboard/panels/trading-performance.component.scss frontend/src/app/workspaces/dashboard/panels/trading-performance.spec.ts
git commit -m "feat(dashboard): compose the page on the v278 frame; drop Trading performance and the phone summary (V278-11)"
```
