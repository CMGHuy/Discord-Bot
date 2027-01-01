# v283 — Analytics consolidation — part 9: Overview, release 3

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2027-01-01-v283-analytics-consolidation-design.md](../specs/2027-01-01-v283-analytics-consolidation-design.md) (§ 2, § 6, § 7, § 8, § 9)

Global constraints, shared contracts (S1, S8 to S10, S12, C1, C2, C7, C11, C12), the **v278 assumptions** table,
**Where each old panel goes**, parallelisation and the task ledger live in the index:
[2027-01-01-v283-analytics-consolidation_0-index.md](2027-01-01-v283-analytics-consolidation_0-index.md).
Release 3, after release 2 is on `main`. V283-39, V283-40 and V283-41 touch separate code, but V283-40 and V283-41
share `gallery.ts`: run them in id order. Then V283-42, V283-43, V283-44, V283-45, one after the other.

Mockup: `docs/superpowers/specs/v283-mockups/1-analytics-tabs.html`, `overview` at lines 167 to 173. The spec text wins
over it; its sample wording is not copied.

Commands used below, from the repository root (never `cd frontend`):

- Angular spec: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/<path>.spec.ts`
- Spec type check: `frontend/node_modules/.bin/tsc -p frontend/tsconfig.spec.json --noEmit`

`clean(element)` (text nodes joined by one space), `point(type, x, pointerType?, y?)`, `press(key)` and `focus(type)` are the
spec helpers part 7 names; copy them into each new chart spec. jsdom has no layout: a test that needs a narrow chart
replaces the component's width signal before the first `detectChanges()`, as part 7 shows. "The pointer rules of
V283-19" means its Step 3.

# Phase 9 — Overview

### Task V283-39: Prebuild the default Overview

**Model:** sonnet — the recipe of V283-24 for one key with four inputs; the pin tests name any file missed.

**Files:**
- Modify: `swingbot/core/analytics/prebuilt_views.py` (`_book_views`, module docstring), `swingbot/core/analytics/admin_snapshots.py` (`SNAPSHOT_ROUTES`), `swingbot/core/marketdata/shared/admin_refresh.py` (`_SNAPSHOT_KEY`), `swingbot/admin/api_v1/prebuilt_read.py` (`_SCOPED_ROUTES`)
- Modify: `docs/superpowers/results/2026-10-29-v204-measure-first.md` (one verdict line, parsed by a test), `scripts/ops/admin_endpoint_timing.py` (`analytics_endpoints`)
- Modify, tests: `tests/admin_perf/analytics_endpoints.py`, `tests/admin_perf/test_prebuilt_read.py`, `tests/admin_perf/test_prebuilt_etag.py`, `tests/admin_snapshots/test_build_analytics.py`, `tests/admin_snapshots/test_prebuilt_views.py`, `tests/scripts/test_admin_endpoint_timing.py`
- Create: `tests/admin_perf/golden/analytics_overview.json` (recorded, not written by hand)

**Interfaces:**
- Consumes: `overview_body.overview_body(scope, *, all_raw=None, today=None) -> dict` and its route (V283-12); the registration recipe of V283-5 Step 4, as V283-24 applied it.
- Produces (S9): snapshot key `analytics.overview`, rank 55, variant `""`, inputs `{"trades", "fx", "account", "berlin_date"}`, default scope only.

V283-12 already added the route, `_VIEWER_GET`, `ANALYTICS_GETS` and `PREBUILT_ROUTE_KEYS`; do not touch those. Unlike
Edge and the trend, this body reads money (FX, and the account balance under the monthly percent) and the calendar
("the last three closed months"), so it must be rebuilt when a rate, the balance or the Berlin day changes. These tests
reach Postgres: run `/replicate-prod-db` first unless a sibling task already did in this session.

- [ ] **Step 1: Move the pins**

| File | Change |
|---|---|
| `tests/admin_perf/analytics_endpoints.py` | `"analytics_overview": "/api/v1/analytics/overview"` in `ANALYTICS_ENDPOINTS`, after `analytics_trend` |
| `tests/scripts/test_admin_endpoint_timing.py` | the endpoint count rises by one (25 becomes 26) |
| `tests/admin_perf/test_prebuilt_read.py` | `"/api/v1/analytics/overview": "analytics.overview"` in `CASES`; the URL in the parameter list of `test_a_hit_loads_no_trade_plan_or_journal_table` |
| `tests/admin_perf/test_prebuilt_etag.py` | the URL in `URLS` |
| `tests/admin_snapshots/test_build_analytics.py` | `"analytics.overview"` in `ROUTES` |
| `tests/admin_snapshots/test_prebuilt_views.py` | in `_expected_keys`, `"analytics.overview"` directly after `"analytics.exit_quality"`; the new test below |

```python
def test_overview_is_prebuilt_for_the_default_scope_and_follows_money_and_the_day():
    """v283 S9: the lead names "the last three closed months", so the body goes stale at Berlin midnight."""
    spec = pv.view_for("analytics.overview", scope=BookScope())
    assert (spec.key, spec.variant, spec.cost_rank) == ("analytics.overview", "", 55)
    assert spec.inputs == {"trades", "fx", "account", "berlin_date"}
    for other in (BookScope(ledger="both"), BookScope(strategy="RSI"), BookScope(direction="bearish")):
        assert pv.view_for("analytics.overview", scope=other) is None
```

- [ ] **Step 2: Run two files to see them fail**

Run: `python scripts/dev/testrun.py file tests/admin_snapshots/test_prebuilt_views.py`
Expected: FAIL, `view_for` returns None and the key list differs.
Run: `python scripts/dev/testrun.py file tests/admin_snapshots/test_build_analytics.py`
Expected: FAIL, `no verdict line for analytics.overview`.

- [ ] **Step 3: Register the view**

1. `prebuilt_read._SCOPED_ROUTES`: add `"analytics.overview"`.
2. `admin_refresh._SNAPSHOT_KEY`: add `overview` to the group V283-24 extended with `edge|trend`.
3. `admin_snapshots.SNAPSHOT_ROUTES`: add `"analytics.overview"`.
4. `prebuilt_views._book_views`, directly after the `analytics.exit_quality` view (rank 50) and before the equity curves (60), importing `overview_body` from `swingbot.core.analytics`:

```python
    out.append(_spec("analytics.overview", "", {"trades", "fx", "account", "berlin_date"},
                     functools.partial(overview_body.overview_body, book), 55, book))
```

   and one line in the module docstring's list: the Overview lead, months, 100-trade line and rankings over the whole main book, reading trades, FX, the account and the Berlin day.
5. `docs/superpowers/results/2026-10-29-v204-measure-first.md`, at the end of the `## v250 prebuilt views` list:

```markdown
- `analytics.overview`: **snapshot** (v283, `2027-01-01-v283-analytics-consolidation`, V283-39)
```

6. `scripts/ops/admin_endpoint_timing.py::analytics_endpoints`: the name and URL of Step 1, after `analytics_trend`.

`overview_body` and everything it imports stay free of `swingbot.admin`: the refresher imports this module.

- [ ] **Step 4: Record the golden, once**

The golden harness freezes `swingbot.core.marketdata.fx_convert` (`golden_book.CLOCK_MODULES`), where `berlin_today` lives,
so the three months do not move with the calendar.

```bash
ADMIN_PERF_RECORD=1 python -m pytest "tests/admin_perf/test_analytics_goldens.py::test_route_matches_its_characterization_golden[analytics_overview]" -q -n 0
git status --short tests/admin_perf/golden
```

Expected: 1 passed; the status shows exactly `?? …/analytics_overview.json`. Then check that the recorded figures
reconcile with each other and with the performance golden:

```bash
python - <<'PY'
import json
from pathlib import Path
golden = Path("tests/admin_perf/golden")
body = json.loads((golden / "analytics_overview.json").read_text(encoding="utf-8"))
perf = json.loads((golden / "analytics_performance.json").read_text(encoding="utf-8"))
assert body["n"] == perf["n"] > 0
assert sum(m["n"] for m in body["months"]) == body["n"]
assert {c["month"] for c in perf["calendar"]} <= {m["month"] for m in body["months"]}
assert abs(sum(m["r"] or 0 for m in body["months"]) - body["lead"]["total_r"]) < 0.01
assert body["lead"]["below_peak_r"] >= 0
for ranking in body["rankings"].values():
    for sides in (ranking["r"], ranking["money"]):
        assert len(sides["cost"]) <= 5 and len(sides["earned"]) <= 5
        assert not {r["key"] for r in sides["cost"]} & {r["key"] for r in sides["earned"]}
assert len(json.dumps(body)) <= 40_000
print("ok", body["n"], body["lead"]["last_months"])
PY
```

Expected: `ok`, a count above 0, and the three months before the harness's frozen month. A wrong figure means the body is
fixed and the uncommitted golden deleted and recorded again (`write_golden` never overwrites). No other golden changes.

- [ ] **Step 5: Run the touched files**

Run the file loop of V283-24 Step 5, unchanged.
Expected: every file passes, none skipped. `test_fingerprint_coverage.py` proves the four declared inputs are all the
body reads, `test_analytics_loads.py` that it loads the book once, and `test_clock_modules_cover_every_clock_read` that no
clock read escapes the freeze. If the coverage test reports another input, fix the body; do not widen `inputs`.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/analytics/prebuilt_views.py swingbot/core/analytics/admin_snapshots.py swingbot/core/marketdata/shared/admin_refresh.py swingbot/admin/api_v1/prebuilt_read.py scripts/ops/admin_endpoint_timing.py docs/superpowers/results/2026-10-29-v204-measure-first.md tests/admin_perf tests/admin_snapshots tests/scripts/test_admin_endpoint_timing.py
git commit -m "feat(v283): overview prebuilt for the default scope"
```

### Task V283-40: `sb-back-to-back`

**Model:** sonnet — one new HTML chart; scale, order and the empty half are pinned by the tests.

**Files:**
- Create: `frontend/src/app/ui/back-to-back.ts`, `frontend/src/app/ui/back-to-back.component.scss`, `frontend/src/app/ui/back-to-back.spec.ts`
- Modify: `frontend/src/app/workspaces/gallery/gallery.ts` (demo)

**Interfaces:**
- Consumes: `stepMark`, `flipWidth` (V283-18); `ChartTooltip`, `HoverState` from `ui/chart-tooltip.ts`; `DrawIn`; `ViewportService.isPhone`; `fixed` from `ui/format.ts`.
- Produces (C11, used by V283-43), class `BackToBack`:

```ts
/** One ranked group. `key` is the full name (tooltip), `label` the shown one. */
export interface BackToBackRow { key: string; label: string; tag: string | null; value: number; n: number; few: boolean }
readonly left = input.required<readonly BackToBackRow[]>();
readonly right = input.required<readonly BackToBackRow[]>();
readonly leftTitle = input.required<string>();
readonly rightTitle = input.required<string>();
readonly leftEmpty = input.required<string>();    // the sentence a half without rows shows
readonly rightEmpty = input.required<string>();
readonly unit = input.required<string>();         // in words, drawn on the chart: "Total R"
readonly format = input<(v: number) => string>((v) => fixed(v, 1));
```

Look: mockup `1-analytics-tabs.html`, `tornado(rows, name)` at lines 158 and 159. Three things differ on purpose: the
trade count is visible text, a short list is never shown on both sides (the server sends each group once), and on a phone
the right half comes first, in the document as well as on the screen, so reading order, arrow keys and eyes agree.

- [ ] **Step 1: Write the failing tests (`back-to-back.spec.ts`)**

```ts
const row = (key: string, value: number, n = 30, over: Partial<BackToBackRow> = {}): BackToBackRow =>
  ({ key, label: key, tag: null, value, n, few: n < 20, ...over });
const COST = [row('AMZN', -9, 41), row('IBM', -3, 12)];
const EARNED = [row('RKLB', 18, 24), row('NVDA', 4.5)];

function render(left: BackToBackRow[], right: BackToBackRow[], viewport: Viewport = 'lg') {
  TestBed.resetTestingModule();
  TestBed.configureTestingModule({ providers: [
    provideZonelessChangeDetection(), { provide: ViewportService, useValue: viewportStub(viewport) }] });
  const fixture = TestBed.createComponent(BackToBack);
  const inputs = { left, right, leftTitle: 'Cost most', rightTitle: 'Earned most', unit: 'Total R',
    leftEmpty: 'No ticker lost money here.', rightEmpty: 'No ticker made money here.',
    format: (v: number) => `${signed(v, 1)}R` };
  for (const [name, value] of Object.entries(inputs)) fixture.componentRef.setInput(name, value);
  fixture.detectChanges();
  const el = fixture.nativeElement as HTMLElement;
  const plot = el.querySelector<HTMLElement>('.plot')!;
  const rows = () => [...el.querySelectorAll<HTMLElement>('.entry')];
  const names = () => rows().map((r) => r.querySelector('.name')!.textContent!.trim());
  const width = (r: HTMLElement) => parseFloat(r.querySelector<HTMLElement>('.bar')!.style.width);
  const tip = () => (el.querySelector('.tooltip') ? clean(el.querySelector('.tooltip')) : null);
  const send = (target: HTMLElement, event: Event) => { target.dispatchEvent(event); fixture.detectChanges(); return event.defaultPrevented; };
  const pointer = (target: HTMLElement, type: string, pointerType = 'mouse') =>
    send(target, Object.defineProperty(new MouseEvent(type, { bubbles: true }), 'pointerType', { value: pointerType }));
  const press = (key: string) => send(plot, new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }));
  const focus = (type: 'focus' | 'blur') => send(plot, new FocusEvent(type));
  return { fixture, el, plot, rows, names, width, tip, pointer, press, focus };
}

describe('BackToBack (v283 §2)', () => {
  it('draws both halves on one scale, coloured and signed by the value', () => {
    const { rows, width } = render(COST, EARNED);
    expect(rows().map(width)).toEqual([50, 3 / 18 * 100, 100, 25].map((v) => expect.closeTo(v, 3)));
    expect(rows().map((r) => r.querySelector('.bar')!.getAttribute('data-tone'))).toEqual(['neg', 'neg', 'pos', 'pos']);
    expect(rows().map((r) => r.querySelector('.value')!.textContent!.trim())).toEqual(['−9.0R', '−3.0R', '+18.0R', '+4.5R']);
  });

  it('writes the trade count on every row and the mark on a thin one', () => {
    const { rows } = render(COST, EARNED);
    expect(rows().map((r) => clean(r.querySelector('.n')))).toEqual(['41 trades', '12 trades · Few trades', '24 trades', '30 trades']);
    expect(rows().map((r) => r.classList.contains('few'))).toEqual([false, true, false, false]);
    expect(clean(render([], [row('SOLO', 1, 1)]).rows()[0].querySelector('.n'))).toBe('1 trade · Few trades');
  });

  it('names its unit and both halves', () => {
    const { el } = render(COST, EARNED);
    expect(el.querySelector('.unit')!.textContent!.trim()).toBe('Total R');
    expect([...el.querySelectorAll('.title')].map((t) => t.textContent!.trim())).toEqual(['Cost most', 'Earned most']);
  });

  it('a filter that leaves one ticker names it once and says what the other half lacks', () => {
    const { el, names } = render([], [row('RKLB', 2)]);
    expect(names()).toEqual(['RKLB']);
    expect(el.querySelector('.half.left .none')!.textContent!.trim()).toBe('No ticker lost money here.');
    expect(el.querySelector('.half.right .none')).toBeNull();
  });

  it('only losers says so in the other half; nothing at all draws nothing', () => {
    expect(render(COST, []).el.querySelector('.half.right .none')!.textContent!.trim()).toBe('No ticker made money here.');
    expect(render([], []).el.querySelector('.plot')).toBeNull();
  });

  it('carries the tier, and shows the full name of a long one in the tooltip', () => {
    const long = row('Support/Resistance with volume profile confirmation', -2, 30, { label: 'Support/Resistance with volume', tag: 'WEAK' });
    const { rows, pointer, tip } = render([long], EARNED);
    expect(clean(rows()[0].querySelector('.tag'))).toBe('WEAK');
    expect(rows()[1].querySelector('.tag')).toBeNull();
    pointer(rows()[0], 'pointermove');
    expect(tip()).toBe('Support/Resistance with volume profile confirmation −2.0R Total R 30 trades');
  });

  it('puts Earned most first on a phone, for the eye, the reader and the arrow keys', () => {
    const { names, focus, tip, press } = render(COST, EARNED, 'xs');
    expect(names()).toEqual(['RKLB', 'NVDA', 'AMZN', 'IBM']);
    focus('focus');
    expect(tip()).toContain('RKLB');
    press('ArrowDown'); press('ArrowDown');
    expect(tip()).toContain('AMZN');
  });

  it('is one tab stop; arrows cross from one half to the other; Escape and blur close', () => {
    const { el, focus, press, tip, plot } = render(COST, EARNED);
    expect(el.querySelectorAll('[tabindex="0"]')).toHaveLength(1);
    expect(plot.getAttribute('aria-label')).toBe('Cost most and Earned most, Total R. Arrow keys move between 4 rows.');
    focus('focus');
    expect(tip()).toContain('AMZN');
    expect(press('ArrowDown')).toBe(true);
    press('ArrowDown');
    expect(tip()).toContain('RKLB');
    press('End');
    expect(tip()).toContain('NVDA');
    expect(press('Tab')).toBe(false);
    press('Escape');
    expect(tip()).toBeNull();
    press('Home');
    focus('blur');
    expect(tip()).toBeNull();
  });

  it('a tap stays after the finger lifts; the mouse leaving closes; new data drops the pick', () => {
    const { fixture, rows, plot, pointer, tip } = render(COST, EARNED);
    pointer(rows()[1], 'pointerdown', 'touch');
    pointer(plot, 'pointerleave', 'touch');
    expect(tip()).toContain('Few trades');
    pointer(plot, 'pointerleave');
    expect(tip()).toBeNull();
    pointer(rows()[1], 'pointermove');
    fixture.componentRef.setInput('left', []);
    fixture.detectChanges();
    expect(tip()).toBeNull();
  });

  it('copes with a book of zeros', () =>
    expect(render([row('A', 0)], []).el.innerHTML).not.toContain('NaN'));

  it('keeps rows tall enough to tap and lets a name take two lines on a phone', () => {
    const css = componentCss('app/ui/back-to-back.ts');
    expect(ruleBody(css, '.entry')).toContain('min-height: var(--row-h)');
    expect(css).toMatch(/-webkit-line-clamp: 2/);
  });
});
```

`clean` and `signed` as in part 7; `componentCss` from `ui/testing/component-css`; `ruleBody` from where
`tabs/overview.spec.ts` imports it.

- [ ] **Step 2: Run it to see it fail**

Run the Angular spec command for `ui/back-to-back`. Expected: a build error, no `./back-to-back`.

- [ ] **Step 3: Implement**

HTML, not SVG: the text wraps by itself and is its own equivalent for screen readers, so no hidden table is needed.

- One `div.plot` (`position: relative`, `tabindex="0"`, `role="group"`, `touch-action: pan-y`, `:focus-visible` ring) with the `aria-label` of the test, `[sbDrawIn]` on the inner `div.halves`, keyed `'back-to-back:' + unit() + ':' + rows()[0].key`. No plot when both halves are empty.
- `halves` is a computed list of `{ side, title, empty, rows }`, left then right, reversed when `viewport.isPhone()`; the template is one `@for` over it, so the document order follows. `flat` is its rows in order; `picked` is a `linkedSignal` on `flat()` that falls to null.
- A half: `p.title` (rows are `.entry`, because the tooltip inside the plot already has `.row`), then `ul` of `li.entry`, or `p.none` with the half's sentence. A row: a first line with `.name`, `.tag` when there is one, `.value.num`; then `.track` (`aria-hidden`) with `.bar`; then `.n`, `24 trades` and ` · Few trades` when `few`.
- Bar width `abs(value) / scale * 100` percent, `scale` the largest absolute value over **both** halves, 1 when all are zero; `data-tone` `pos` above zero and `neg` below, neither at zero. `few` puts the bar at opacity 0.45.
- `div.unit` once above the halves. From 640: two columns with a gap of `--space-24`, bars of the left half grow from the middle outwards (`margin-inline-start: auto`). Under 640 (`@include phone`): one column, bars from the left, `.name` clamped to two lines (`display: -webkit-box; -webkit-line-clamp: 2; overflow: hidden`). Between 640 and 1439 a name wraps to two lines too; it is never cut to one.
- `.entry { min-height: var(--row-h); }`: 34px on a desktop, 44px below 1024 by the token. Text sizes from the type tokens, nothing under `--text-small`.
- Pointer: `pointermove` and `pointerdown` take `(event.target as Element).closest('.entry')` and its index in `flat()`; the gaps between rows keep the current pick. Everything else as the pointer rules of V283-19, with `stepMark(picked(), flat().length, key)`.
- Tooltip at the picked row's centre inside the plot (`getBoundingClientRect` of both), `title: key`, rows `{ value: format(value), label: unit }`, `{ value: String(n), label: n === 1 ? 'trade' : 'trades' }` and `{ value: '', label: 'Few trades' }` when `few`; `[hostWidth]="flipWidth(plot.clientWidth)"`.

Gallery: after the skyline demo, `<sb-back-to-back [left]="backLeft" [right]="backRight" leftTitle="Cost most" rightTitle="Earned most" leftEmpty="None" rightEmpty="None" unit="Total R" />`, two rows a side, one thin, one with a tag and a name of 50 characters.

- [ ] **Step 4: Run to see it pass**

Run the Angular spec command for `ui/back-to-back`, `ui/type-gates`, `ui/motion-home`, `ui/scss-rules`, `ui/spacing`
and `workspaces/gallery/gallery`, and the spec type check. Expected: PASS, no type error.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/ui/back-to-back.ts frontend/src/app/ui/back-to-back.component.scss frontend/src/app/ui/back-to-back.spec.ts frontend/src/app/workspaces/gallery/gallery.ts
git commit -m "feat(ui): back-to-back bars for what cost and what earned (v283)"
```

### Task V283-41: `sb-result-timeline`

**Model:** sonnet — the largest new chart of the release; one axis, two scales and the label rules are all pinned by numbers in the tests.

**Files:**
- Create: `frontend/src/app/ui/result-timeline.ts`, `frontend/src/app/ui/result-timeline.component.scss`, `frontend/src/app/ui/result-timeline.spec.ts`
- Modify: `frontend/src/app/ui/svg-colour.spec.ts` (`SVG_PRIMITIVES` gains `'result-timeline'`)
- Modify: `frontend/src/app/workspaces/gallery/gallery.ts` (demo, after V283-40's)

**Interfaces:**
- Consumes: `nearestMark`, `stepMark`, `fitLabels`, `flipWidth` (V283-18); `chartWidth(host, fallback)`; `lineChartTicks`, `tickLabels`, `axisGutter` from `ui/chart/svg-axis.ts`; `ChartTooltip`; `DrawIn`; `date`, `fixed` from `ui/format.ts`.
- Produces (C12, used by V283-42), class `ResultTimeline`:

```ts
/** A running total after each close, oldest first; several per day are allowed. `date` is YYYY-MM-DD. */
export interface TimelinePoint { date: string; value: number }
/** `month` is YYYY-MM. A null value is a month whose result is unknown: no column, still counted. */
export interface TimelineMonth { month: string; value: number | null; n: number }
readonly points = input.required<readonly TimelinePoint[]>();
readonly months = input.required<readonly TimelineMonth[]>();
readonly lineUnit = input.required<string>();     // in words, on the upper part: "Running total in R"
readonly barUnit = input.required<string>();      // in words, on the lower part: "Each month in R"
readonly label = input.required<string>();        // the chart's accessible name
readonly lineFormat = input<(v: number) => string>((v) => fixed(v, 1));
readonly barFormat = input<(v: number) => string>((v) => fixed(v, 1));
```

Look: mockup `1-analytics-tabs.html`, `timeline(w)` at lines 149 to 157.

- [ ] **Step 1: Write the failing tests (`result-timeline.spec.ts`)**

```ts
const POINTS: TimelinePoint[] = [
  { date: '2026-10-05', value: 4 }, { date: '2026-10-20', value: -3 }, { date: '2026-10-20', value: -2 },
  { date: '2026-11-10', value: -6 }, { date: '2026-12-15', value: 3 }];
const MONTHS: TimelineMonth[] = [
  { month: '2026-10', value: -2, n: 40 }, { month: '2026-11', value: -4, n: 30 }, { month: '2026-12', value: 9, n: 1 }];
const day = (iso: string) => date(`${iso}T12:00:00`);

function render(points = POINTS, months = MONTHS, width?: number) {
  TestBed.resetTestingModule();
  TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  const fixture = TestBed.createComponent(ResultTimeline);
  if (width) (fixture.componentInstance as unknown as { w: Signal<number> }).w = signal(width);
  const r = (v: number) => `${signed(v, 1)}R`;
  for (const [name, value] of Object.entries({ points, months, lineUnit: 'Running total in R', barUnit: 'Each month in R',
    label: 'Result over time', lineFormat: r, barFormat: r })) fixture.componentRef.setInput(name, value);
  fixture.detectChanges();
  const el = fixture.nativeElement as HTMLElement;
  const all = (selector: string) => [...el.querySelectorAll<SVGElement>(selector)];
  const num = (e: Element, name: string) => Number(e.getAttribute(name));
  const texts = (selector: string) => all(selector).map((t) => t.textContent!.trim());
  const path = (selector: string) =>
    [...el.querySelector(selector)!.getAttribute('d')!.matchAll(/[ML]([\d.]+) ([\d.]+)/g)].map((m) => [Number(m[1]), Number(m[2])]);
  /** x of a day on an axis of the 92 days October to December, read from the month bands. */
  const xOf = (days: number) => {
    const bands = all('rect.band');
    const left = num(bands[0], 'x'), right = num(bands.at(-1)!, 'x') + num(bands.at(-1)!, 'width');
    return left + (days + 0.5) / 92 * (right - left);
  };
  return { fixture, el, all, num, texts, path, xOf, ...drivers(fixture) };   // plot, tip, point, press, focus
}

describe('ResultTimeline: one time axis (v283 §2)', () => {
  it('draws one point a day, the last of it, at the day on the shared axis', () => {
    const { path, xOf, all } = render();
    expect(all('rect.band')).toHaveLength(2);                         // every second month: October, December
    const line = path('path.line');
    expect(line.map((p) => p[0])).toEqual([4, 19, 40, 75].map((d) => expect.closeTo(xOf(d), 0)));
    expect(line[1][1]).toBeLessThan(line[2][1]);                      // -2 is above -6
  });

  it('centres each month column under the days of that month, from the lower zero line', () => {
    const { all, num, xOf } = render();
    const cols = all('rect.month');
    expect(cols.map((c) => c.classList.contains('neg'))).toEqual([true, true, false]);
    const centre = (i: number) => num(cols[i], 'x') + num(cols[i], 'width') / 2;
    expect(centre(0)).toBeCloseTo(xOf(15), 0);
    expect(centre(1)).toBeCloseTo(xOf(45.5), 0);
    expect(num(cols[2], 'y') + num(cols[2], 'height')).toBeCloseTo(num(cols[0], 'y'));
    expect(num(cols[2], 'height') / num(cols[1], 'height')).toBeCloseTo(9 / 4);
    expect(cols.every((c) => num(c, 'width') <= 24)).toBe(true);
  });

  it('washes the gap to the highest point so far, and only that', () => {
    const { path } = render();
    const wash = path('path.wash'), line = path('path.line');
    expect(wash.slice(0, 4)).toEqual(line);
    expect(new Set(wash.slice(4).map((p) => p[1]))).toEqual(new Set([line[0][1]]));   // the high of 4, flat after it
    const rising = render([{ date: '2026-10-05', value: 1 }, { date: '2026-10-06', value: 2 }], MONTHS.slice(0, 1));
    const up = rising.path('path.line');
    expect(rising.path('path.wash').slice(2)).toEqual([...up].reverse());
  });

  it('measures the highest point over every close, also one the day does not end on', () => {
    const { focus, tip } = render([{ date: '2026-10-05', value: 5 }, { date: '2026-10-05', value: 1 }], MONTHS.slice(0, 1));
    focus('focus');
    expect(tip()).toContain('−4.0R from highest');
  });

  it('a book that only lost is measured from its start at zero', () => {
    const { focus, tip } = render([{ date: '2026-10-05', value: -2 }], [{ month: '2026-10', value: -2, n: 1 }]);
    focus('focus');
    expect(tip()).toContain('−2.0R from highest');
  });
});

describe('ResultTimeline: words on the chart', () => {
  it('names both units, every month, the last value and the lowest point', () => {
    const { texts, all } = render();
    expect(texts('text.unit')).toEqual(['Running total in R', 'Each month in R']);
    expect(texts('text.month-name')).toEqual(['Oct 2026', 'Nov', 'Dec']);
    expect(texts('text.month-value')).toEqual(['−2.0R', '−4.0R', '+9.0R']);
    expect(texts('text.last')).toEqual(['+3.0R']);
    expect(texts('text.lowest')).toEqual(['Lowest −6.0R']);
    expect([all('circle.last').length, all('circle.lowest').length]).toEqual([1, 1]);
  });

  it('labels once when the lowest point is the last one', () => {
    const { texts } = render(POINTS.slice(0, 4), MONTHS.slice(0, 2));
    expect([texts('text.last'), texts('text.lowest')]).toEqual([['Lowest −6.0R'], []]);
  });

  it('writes the year again in January', () =>
    expect(render([{ date: '2026-12-05', value: 1 }, { date: '2027-01-05', value: 2 }],
      [{ month: '2026-12', value: 1, n: 1 }, { month: '2027-01', value: 1, n: 1 }]).texts('text.month-name')).toEqual(['Dec 2026', 'Jan 2027']));

  it('draws no column for a month whose result is unknown, and keeps its name', () => {
    const { all, texts, el } = render(POINTS, [MONTHS[0], { ...MONTHS[1], value: null }, MONTHS[2]]);
    expect(all('rect.month')).toHaveLength(2);
    expect(texts('text.month-name')).toHaveLength(3);
    expect(clean(el.querySelectorAll('table.sr-only tbody tr')[1])).toContain('not known');
  });

  it.each([326, 640, 1100])('at %i wide over thirty months no label meets another or leaves the chart', (width) => {
    const months = Array.from({ length: 30 }, (_, i) => ({
      month: `${2024 + Math.floor(i / 12)}-${String(i % 12 + 1).padStart(2, '0')}`, value: i % 2 ? 12.3 : -12.3, n: 25 }));
    const points = months.map((m, i) => ({ date: `${m.month}-20`, value: i % 2 ? 0 : -12.3 }));
    const { all, num, texts } = render(points, months, width);
    expect(all('rect.month')).toHaveLength(30);
    for (const selector of ['text.month-name', 'text.month-value']) {
      const halves = all(selector).map((t) => [num(t, 'x'), axisGutter([t.textContent!.trim()]) / 2] as const);
      expect(halves.length).toBeGreaterThan(1);
      for (let i = 1; i < halves.length; i += 1) {
        expect(halves[i][0] - halves[i][1]).toBeGreaterThanOrEqual(halves[i - 1][0] + halves[i - 1][1]);
      }
      expect(halves.at(-1)![0] + halves.at(-1)![1]).toBeLessThanOrEqual(width);
    }
    expect(texts('text.last')).toHaveLength(1);                       // the last value outranks the lowest
  });
});

describe('ResultTimeline: readout', () => {
  it('reads the nearest day: total, distance from the highest, the month and its trades', () => {
    const { point, xOf, tip } = render();
    point('pointermove', xOf(41) + 2);
    expect(tip()).toBe(`${day('2026-11-10')} −6.0R Running total in R −10.0R from highest −4.0R Each month in R 30 trades in the month`);
    point('pointermove', xOf(4));
    expect(tip()).toContain('At its highest');
    point('pointermove', 9999);
    expect(tip()).toContain(day('2026-12-15'));
    expect(tip()).toContain('1 trade in the month');
  });

  it('over a column it reads that month, by its last closing day', () => {
    const { point, xOf, tip, all, num } = render();
    const row = num(all('rect.month')[0], 'y') + 2;
    point('pointerdown', xOf(3), 'touch', row);
    expect(tip()).toContain(day('2026-10-20'));
    point('pointerleave', 0, 'touch');
    expect(tip()).not.toBeNull();
  });

  it('is one tab stop that starts at the newest day', () => {
    const { el, focus, press, tip } = render();
    expect(el.querySelectorAll('[tabindex="0"]')).toHaveLength(1);
    expect(el.querySelector('.plot')!.getAttribute('aria-label')).toBe('Result over time. Arrow keys move between 4 days.');
    focus('focus');
    expect(tip()).toContain(day('2026-12-15'));
    expect(press('ArrowLeft')).toBe(true);
    expect(tip()).toContain(day('2026-11-10'));
    press('Home');
    expect(tip()).toContain(day('2026-10-05'));
    press('Escape');
    expect(tip()).toBeNull();
  });

  it('drops the pick when the points change, as after a unit switch', () => {
    const { fixture, focus, tip } = render();
    focus('focus');
    fixture.componentRef.setInput('points', POINTS.slice(0, 1));
    fixture.detectChanges();
    expect(tip()).toBeNull();
  });

  it('gives screen readers the months as a table', () => {
    const { el } = render();
    expect([...el.querySelectorAll('table.sr-only thead th')].map((h) => h.textContent!.trim()))
      .toEqual(['Month', 'Each month in R', 'Trades', 'Running total in R at its end']);
    expect([...el.querySelectorAll('table.sr-only tbody tr')].map((r) => clean(r)))
      .toEqual(['October 2026 −2.0R 40 −2.0R', 'November 2026 −4.0R 30 −6.0R', 'December 2026 +9.0R 1 +3.0R']);
  });
});

describe('ResultTimeline: small and broken books', () => {
  it('one point is a dot and a label, without NaN', () => {
    const { el, all } = render([{ date: '2026-10-05', value: 0 }], [{ month: '2026-10', value: 0, n: 1 }]);
    expect(all('circle.last')).toHaveLength(1);
    expect(el.innerHTML).not.toContain('NaN');
  });

  it('leaves out a point without a date; without any point it draws nothing', () => {
    expect(render([{ date: '', value: 9 }, ...POINTS]).path('path.line')).toHaveLength(4);
    expect(render([], MONTHS).el.querySelector('svg, table')).toBeNull();
  });

  it('draws the running total alone while the months are not there', () => {
    const { texts, all } = render(POINTS, []);
    expect(texts('text.unit')).toEqual(['Running total in R']);
    expect([all('path.line').length, all('rect.month').length, texts('text.month-name').length]).toEqual([1, 0, 0]);
  });
});
```

`drivers(fixture)` returns the `plot`, `tip`, `point(type, x, pointerType?, y?)`, `press` and `focus` of `ui/skyline.spec.ts`; `tip()` uses `clean`.

- [ ] **Step 2: Run it to see it fail**

Run the Angular spec command for `ui/result-timeline`. Expected: a build error, no `./result-timeline`.

- [ ] **Step 3: Implement**

Split the arithmetic into pure, module-private functions (`timelineDays`, `timeDomain`, `monthBands`, `layoutLabels`), each under complexity 15. All dates are UTC arithmetic on the strings; never `new Date('YYYY-MM-DD')` for display.

| Piece | Rule |
|---|---|
| days | points with a `YYYY-MM-DD` date, in input order; `peak` starts at 0 and runs over **every** point; the last point of a day is kept as `{ date, value, peak }` |
| time axis | from the first day of the earliest month in days or months to the end of the latest; a day sits at its noon; the same `x()` serves line, wash, bands and columns |
| width | `chartWidth` with fallback 640. Left gutter: `axisGutter` of both parts' tick labels together. Right: 64 from 640 up, 8 below |
| upper part | 24 for the unit text, then 300 high (230 under 640). Domain `min(0, values)` to `max(0, peaks)`, 0 to 1 when flat; `lineChartTicks(lo, hi, 4)`; grid in `--border`, zero in `--border-strong` |
| lower part | after a gap of 34 that holds its unit text, 110 high (90 under 640), domain `min(0, values)` to `max(0, values)` of the months; zero line and its ticks (`count` 2); 30 below for the names |
| bands | `rect.band` over the full height for every second month from the first, `fill: var(--surface)` |
| columns | width `min(24, band / 2)`, height at least 1, `--pos` up and `--neg` down; none for null |
| wash | `path.wash`: the line forwards, then the peaks backwards; `--neg` at opacity 0.13. `path.line`: `--text`, width 2, drawn with two or more days |
| dots | `circle.last` radius 4.5 in `--text`; `circle.lowest` in `--neg` at the first day with the lowest value, left out when it is the last day |

Labels, each text's width from `axisGutter([text])`:
- `text.last`: right of the dot from 640 up, above it and end-anchored below 640; `Lowest ` in front when the last day is the lowest. Priority 2. `text.lowest` beside its dot, 16 lower; priority 1. Both go through one `fitLabels` with `y` and `height`, so the lowest one drops first and stays in the tooltip.
- `text.month-value`: 6 above a gain, 15 below a loss; priority by absolute value. `text.month-name`: English short month, with the year on the first month and on every January; priority: first 2, January 1, others 0. Each group through its own `fitLabels`. Both are centred in their band (`text-anchor="middle"`).
- Without months the lower part, its unit text and the names are left out: the running total stands alone.

Pointer rules of V283-19 with one addition: a pointer below the middle of the gap between the parts picks by month, the nearest band centre that has a closing day, and takes that month's last day. Focus picks the **last** day. The picked day shows `line.cursor` through both parts and a dot on the line.

Tooltip: title `date(day + 'T12:00:00')`, rows `{ lineFormat(value), lineUnit }`; `{ lineFormat(value − peak), 'from highest' }`, or `{ 'At its highest', '' }` when equal; then, when the month is in `months`, `{ barFormat(value) or 'not known', barUnit }` and `{ n, 'trades in the month' }` (`trade` for one). `[hostWidth]="flipWidth(w())"`.

The `.sr-only` table has one row per month of `months`; its last cell is the total of that month's last day, or `–` without one. The SVG is `aria-hidden` with `[sbDrawIn]="'timeline:' + label()"`.

Gallery: `<sb-result-timeline [points]="timelinePoints" [months]="timelineMonths" lineUnit="Running total in R" barUnit="Each month in R" label="Gallery timeline" />` with six months, one of them null.

- [ ] **Step 4: Run to see it pass**

Run the Angular spec command for `ui/result-timeline`, `ui/svg-colour`, `ui/type-gates`, `ui/motion-home` and
`workspaces/gallery/gallery`, and the spec type check. Expected: PASS, no type error.
Then open `/app/gallery` of a local instance at 390 and 1440 in both themes and check: one axis, no label on another.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/ui/result-timeline.ts frontend/src/app/ui/result-timeline.component.scss frontend/src/app/ui/result-timeline.spec.ts frontend/src/app/ui/svg-colour.spec.ts frontend/src/app/workspaces/gallery/gallery.ts
git commit -m "feat(ui): result timeline, running total and months on one axis (v283)"
```

### Task V283-42: Overview lead

**Model:** sonnet — one new tab component that takes over the strip, Equity and By month; the sentence and every state are pinned, the fullscreen chart moves as it is.

**Files:**
- Create: `frontend/src/app/workspaces/analytics/tabs/overview-lead.ts`, `overview-lead.component.scss`, `overview-lead.spec.ts`
- Modify: `frontend/src/app/workspaces/analytics/tabs/overview.ts`, `overview.component.scss`, `overview.spec.ts`, `overview-label-basis.spec.ts`
- Modify: `frontend/src/app/stores/analytics.store.ts`, `analytics.store.spec.ts`; `analytics.*.spec.ts` files of `stores/` and `workspaces/analytics/` that settle Overview's requests
- Modify: `frontend/src/app/ui/hit-area.spec.ts`, `frontend/src/app/ui/async-coverage.spec.ts`
- Modify: `frontend/scripts/layout-audit-lib.mjs`, `layout-audit-lib.test.mjs`, `layout-audit.mjs` (fullscreen and day probes wait for a chart this task replaces)
- Modify: `scripts/dev/admin_data_layer_timing.py`, `tests/dev/test_admin_data_layer_timing.py` (`READY` waits for it too)

**Interfaces:**
- Consumes: `<sb-result-timeline>` (V283-41); `<sb-caveat-line>` (V283-18); `AnalyticsOverview` (V283-13); `store.overview()`, `overviewError()`, `reload('overview')` (V283-15; nothing loads it yet); `api.analyticsOverview(scope)`; `equityHeader`, `fullscreenPairHeights` from `./equity-header`; `StatTile` inputs `hero`, `phone` (v278 B11); `store.unit()` on Overview only (V283-16).
- Produces: `<sb-overview-lead [figures]>` (class `OverviewLead`), and in the same file, exported:

```ts
export type FigureKey = 'average' | 'winRate' | 'total' | 'profitFactor' | 'maxDrawdown' | 'sharpe' | 'losingStreak' | 'closedTrades';
/** One pre-formatted figure; `value` null is unknown. OverviewTab.kpiTiles() builds them, All figures lists them. */
export interface OverviewFigure {
  key: FigureKey; label: string; value: string | null; money: string | null; sample: number | null; hint?: string; about?: string;
}
/** The rule-built sentence of spec §2. Always in R, whatever the unit switch says. */
export function leadSentence(lead: AnalyticsOverview['lead']): string;
/** `<sb-as-of-line [meta]>`: the as-of template overview.ts has today, for two users. */
export class AsOfLine { readonly meta = input.required<MarketMeta | null>() }
```

Look: mockup `1-analytics-tabs.html`, `overview` at lines 167 to 173 and `timeline(w)` at 149 to 157. Its sentence is not copied.

- [ ] **Step 1: Gate (B2, B7, B11)**

```bash
git grep -n "sb-span-12\|sb-prose" frontend/src/styles.scss
git grep -n "ALL_FIGURES_TITLE\|OVERVIEW_PHONE_FIGURES\|analytics-all-figures" frontend/src/app/workspaces/analytics/tabs/overview.ts
git grep -n "hero = input\|phone = input" frontend/src/app/ui/stat-tile.ts
```

Expected: both, all three, both names. Otherwise stop `BLOCKED:` with the output.

- [ ] **Step 2: Write the failing sentence tests (`overview-lead.spec.ts`)**

```ts
const LEAD = { total_r: 50, below_peak_r: 12.5, last_months: { from: '2026-10', to: '2026-12', r: 8.1, n: 410 } };
const last = (over: object) => leadSentence({ ...LEAD, last_months: { ...LEAD.last_months, ...over } });

describe('leadSentence (v283 §2)', () => {
  it.each([
    [LEAD, 'The running total stands at +50.0R, 12.5R below its highest point. The last three closed months, October to December 2026, added 8.1R over 410 trades.'],
    [{ ...LEAD, below_peak_r: 0.04, last_months: null }, 'The running total stands at +50.0R, its highest point so far.'],
    [{ ...LEAD, total_r: -3, below_peak_r: 3, last_months: null }, 'The running total stands at −3.0R, 3.0R below its highest point.'],
    [{ total_r: null, below_peak_r: null, last_months: null }, 'No closed trade here has a known R, so there is no running total.'],
  ])('%#', (lead, text) => expect(leadSentence(lead)).toBe(text));

  it('reports the three months whatever their sign', () => {
    expect(last({ r: -52.1, n: 1 })).toMatch(/ October to December 2026, cost 52\.1R over 1 trade\.$/);
    expect(last({ r: 0.04 })).toMatch(/, came out even over 410 trades\.$/);
    expect(last({ r: null, n: 0 })).toMatch(/ No trade closed in October to December 2026\.$/);
    expect(last({ r: null, n: 2 })).toMatch(/ The last three closed months, October to December 2026, have 2 trades and no known R\.$/);
    expect(last({ from: '2026-11', to: '2027-01' })).toContain(', November 2026 to January 2027, added');
  });
});
```

- [ ] **Step 3: Write the failing component tests (same file)**

`render(over, viewport = 'lg')` mounts `OverviewTab`, so the two are tested as they work together, with `storeStub` of
`overview.spec.ts` plus `overview: signal(OVERVIEW)`, `overviewError: signal(null)`, `activeFilterCount: signal(0)`.
`OVERVIEW` has `LEAD`, one month `{ month: '2026-08', r: 0.5, n: 2, pnl: 40, return_pct: 0.4 }`, `rolling` empty, both
rankings empty. `chart()` is the `ResultTimeline` instance; `figures()` maps the lead's `sb-stat-tile .label`.

```ts
it('reads total, caveat, sentence, six figures, then the timeline, on the page ground', () => {
  const { lead } = render();
  expect(figures()).toEqual(['Total result', 'Average per trade', 'Win rate', 'Profit factor', 'Max drawdown', 'Longest losing streak', 'Closed trades']);
  const order = ['sb-stat-tile.hero', 'sb-caveat-line', 'p.sentence', '.figures sb-stat-tile', 'sb-result-timeline'].map((s) => lead.querySelector(s)!);
  for (let i = 1; i < order.length; i += 1)
    expect(order[i - 1].compareDocumentPosition(order[i]) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(order[0].nextElementSibling).toBe(order[1]);                      // the caveat is directly under the large figure
  expect(lead.closest('sb-panel') ?? lead.querySelector('sb-panel')).toBeNull();
  expect(lead.parentElement!.firstElementChild).toBe(lead);
  expect(lead.classList).toContain('sb-span-12');
});

it('leaves two figures to All figures on a phone', () =>
  expect([...render().lead.querySelectorAll('.figures sb-stat-tile.no-phone .label')].map((l) => l.textContent!.trim()))
    .toEqual(['Profit factor', 'Longest losing streak']));

it('shows money beside the drawdown in R, the label basis on the win rate, N and the caveat on every figure', () => {
  expect(tile('Max drawdown').value()).toBe('−0.50R');
  expect(tile('Max drawdown').secondary()).toBe(money(-30, '$'));
  expect(tiles().every((t) => t.sample() !== null && t.about()!.includes(PERFORMANCE_CAVEAT))).toBe(true);
});

it.each([
  ['r', '+0.50R', [1, 0.5], [0.5], 'Running total in R', 'Each month in R'],
  ['pct', '+4.20%', [0.7, 0.4], [0.4], 'Running total in % of the starting balance', 'Return of each month in %'],
  ['money', money(40, '$'), [70, 40], [40], 'Running total in $', 'Each month in $'],
])('at %s the large figure, the line and the columns follow; the sentence stays in R', (unit, total, line, bars, lineUnit, barUnit) => {
  const { lead } = render({ unit: signal(unit) });
  expect(tile('Total result').value()).toBe(total);
  expect(chart().points().map((p) => p.value)).toEqual(line);
  expect(chart().months().map((m) => m.value)).toEqual(bars);
  expect([chart().lineUnit(), chart().barUnit()]).toEqual([lineUnit, barUnit]);
  expect(lead.querySelector('p.sentence')!.textContent).toContain('+50.0R');
});

it('at % a close without a percent is left out, never drawn as zero', () => { /* second point cum_pct: null → points() has one entry */ });

it('waits once for both bodies, then shows what it has', () => {
  const overview = signal<unknown>(null), overviewError = signal<string | null>(null);
  const { fixture, lead } = render({ overview, overviewError });
  expect(lead.querySelectorAll('.skeleton')).toHaveLength(1);
  overviewError.set('down');
  fixture.detectChanges();
  expect(chart().months()).toEqual([]);                                     // the running total alone
  expect(lead.querySelector('p.sentence')).toBeNull();
  lead.querySelector<HTMLButtonElement>('button.retry')!.click();
  expect(reload.mock.calls).toEqual([['overview']]);
});

it('a failed curve retries the curve; a failed refetch keeps the old chart', () => {
  // equityCurve null + equityCurveError → one .retry, reload('equityCurve'), no timeline
  // both bodies kept + both errors set → timeline and sentence still there, no .retry
});

it('an empty result says to widen the filters and shows no figure', () => {
  const { lead } = render({ scopeN: signal(0), equityCurve: signal(EMPTY_CURVE), overview: signal(EMPTY_OVERVIEW) });
  expect(lead.textContent).toContain('Widen the filters to see more trades.');
  expect(lead.querySelector('sb-stat-tile, sb-result-timeline, p.sentence')).toBeNull();
  expect(lead.querySelector('sb-caveat-line')).not.toBeNull();
});

it('keeps the as-of line, the basis, both links and the weak-ledger note', () => {
  const { lead } = render({ equityCurveMeta: signal(SNAP_META), equityCurve: signal(WEAK_CURVE) });
  expect(lead.querySelector('sb-pnl-basis')!.textContent!.trim()).toBe('pre-tax, before modelled frictions');
  expect(lead.querySelector('.as-of sb-market-value')).not.toBeNull();
  expect([...lead.querySelectorAll('a')].map((a) => [a.textContent!.trim(), a.getAttribute('href')])).toEqual([
    ['Compare with indexes → Benchmark tab', '/insights/analytics?tab=benchmark'], ['Open the calendar', '/calendar']]);
  expect(lead.querySelector('.weak-note')).not.toBeNull();
});

it('gives no advice', () => expect(render().lead.textContent).not.toMatch(/\b(buy|sell|avoid|should|recommend|drop|favou?r|proven)\b/i));
```

Three tests above have comments for a body; write exactly the cases those comments name. The `describe` 'equity fullscreen (v255 §4)' moves here from
`overview.spec.ts`: the page has no `sb-time-series` any more, so closed means zero of them and open means two; "the page
pair is not rebuilt" becomes "the `ResultTimeline` instance is the same before, during and after". Its other cases stay.

- [ ] **Step 4: Store tests, including money after a tab change and a reload**

In `analytics.store.spec.ts`: `respondOverview` also settles `/api/v1/analytics/overview` ("exactly six payloads"); every
spec of `stores/` and `workspaces/analytics/` that settles Overview's five gains the sixth (find them by running Step 5);
`analytics.loading.spec.ts` gains `overviewError` in `ERRORS` and its overview count is two for the lead (figures,
chart) plus one for each panel that waits below it. New tests:

```ts
it('a filter change reloads overview with the scope, and its failure stays its own', () => {
  tick(); respondOverview();
  store.setScope({ strategy: 'RSI' });
  const req = backend.expectOne((r) => r.url === '/api/v1/analytics/overview');
  expect(req.request.params.get('strategy')).toBe('RSI');
  req.flush({ error: { code: 'x', message: 'down' } }, { status: 500, statusText: 'x' });
  expect(store.overviewError()).not.toBeNull();
  expect(store.overview()).not.toBeNull();                 // the old body stays until the new one arrives
});

it('money survives a change of tab and a reload (v283 Review Focus)', () => {
  store.setUnit('money');
  store.setTab('tickers', null, false);
  store.setTab('overview', null, false);
  expect(store.unit()).toBe('money');
  store.hydrate({}, 'money');                              // what the route does with the saved unit
  expect([store.tab(), store.unit()]).toEqual(['overview', 'money']);
});
```

If `hydrate` or `setUnit` has another shape after V283-16, use that task's names.

- [ ] **Step 5: Run them to see them fail**

Run the Angular spec command for `workspaces/analytics/tabs/overview-lead`, then `stores/analytics.store`.
Expected: FAIL (no `./overview-lead`; no request for `overview`).

- [ ] **Step 6: Implement**

- **Store:** `loadOverview` and the rest of `resolveOverview` gain `fetchPanel(api.analyticsOverview(s()), 'overview', 'overviewError')`.
- **`overview.ts`, out:** the figure strip with its skeleton, `figureTiles`, `OVERVIEW_PHONE_FIGURES`, the Equity panel and the By month panel with all they alone use, the sparklines (`totalRTrend`, `winRateTrend`, the last reader of `rolling_wr`). `<sb-overview-lead class="sb-span-12" [figures]="kpiTiles()" />` is the first child of `.panels`.
- **`kpiTiles()`** returns `OverviewFigure[]`: today's six with their rules, keys and abouts, `ExpR` now named `Average per trade` and `Total R` `Total result`; at % the total falls back to the last `cum_pct` when `total_return_pct` is null. Then `Longest losing streak` (`streaks.worst_loss_streak`, whole number) and `Closed trades` (`scopeN()`), both with `sample` `scopeN()` and an about: "The most losing trades in a row, in close order, in the selected range and filters. " and "Trades closed in the selected range and filters; a plan that scaled out counts once. ", each followed by `PERFORMANCE_CAVEAT`. All figures lists all eight, so nothing leaves the phone.
- **`overview-lead.ts`:** takes over from `overview.ts` the fullscreen dialog with its two `sb-time-series` and sync, `measure()`, the header line, the drawdown points, `EQUITY_DRAWDOWN_ABOUT` and `DRAWDOWN_CHART_LABEL`, unchanged. Layout: `section` with `aria-label="Result"`; `.facts` (hero total, caveat, sentence, `.weak-note`, `.figures`) and `.over-time` (`.lead-bar` with a hint "About the result over time" and the toolbar, `<sb-pnl-basis>`, as-of line, chart, `.links`). The hint is today's `equityHint` plus: "The red wash is the distance to the highest point so far; the columns are the result of each calendar month."
- A figures table `{ key, label, phone }[]` in the order of Step 3 picks from `figures()`; `maxDrawdown` is shown as `Max drawdown` here and keeps its full label in All figures. `[phone]` sets v278's `no-phone`.
- Values by unit: R `cum_r` / `r`, % `cum_pct` / `return_pct`, money `cum_pnl` / `pnl`; formats `signed(v, 1) + 'R'`, `pct`, `money(v, currency, 0)`; the chart's `label` stays `Result over time` in every unit, so the drawing plays once.
- Chart area, first match wins: no curve and an error → `sb-panel-error` (`equityCurve`); no curve, or no overview body and no error → one `sb-async` skeleton `figure`; `scopeN() === 0` → the empty state in place of facts and chart (the caveat stays); else the timeline, and under it a `sb-panel-error` (`overview`) when that body is missing. Large figure and figures wait on `performance`: null without an error → one `sb-async` skeleton `tiles` in their place; failed with no older body → its `sb-panel-error` there.
- `leadSentence`: one decimal; below 0.05 counts as zero; English month names from a module constant, never the browser's locale.
- **SCSS:** from `desktop-up` `grid-template-columns: 264px minmax(0, 1fr)`, gap `--space-24`; one column below. `.figures` two columns; on `phone` `sb-stat-tile.no-phone { display: none; }`. Nothing under 12.5px.
- **Pins:** `hit-area.spec.ts` `PADDED`: both links now from `tabs/overview-lead.ts`. `async-coverage.spec.ts`: `tabs/overview-lead.ts` joins `tabs/overview.ts`. `overview-label-basis.spec.ts`: unchanged, except that it finds its tile inside `sb-overview-lead`; 53.50%, the label basis and the scratch count must all survive. In `overview.spec.ts` delete the tests of the strip, the two-pane equity chart, the equity bar and By month, and v278's two figure-row tests; `gridSpans` loses 8 and one 6 and starts with 12.

- [ ] **Step 7: The audit and the timing script follow the chart**

- `layout-audit-lib.mjs`, fullscreen entry of Overview: `open: ['.lead-bar sb-chart-toolbar button.fullscreen']`, `chart: 'sb-overview-lead sb-time-series'` (the dialog), new `pageChart: 'sb-overview-lead sb-result-timeline svg'`; pin both strings in the tests that hold `.equity-panel sb-time-series`. `ANALYTICS_API` accepts `overview`; `FIXTURE_BODIES.overview` is built from `fixtureDays()`: lead and months summed from the same trades, `pnl` a hundred times R, `rolling` the mean of the last 100 R per day, rankings by ticker and strategy from `t.ticker` and `t.strategy` with the first strategy renamed `Support/Resistance with volume profile confirmation`. New test: months' `r` sum to `lead.total_r`, which is the last `cum_r` of `equity-curve`; two calls are equal.
- `layout-audit.mjs`: `gotoWithChart` waits for `probe.pageChart`, for a `day` probe for `.daily-panel button.day`, else as today. `fullscreenFindings` marks and re-checks `probe.pageChart ?? chart`; `measureBack.kept` asks for a marked canvas only where `markPage` found one.
- `admin_data_layer_timing.py`: `_OVERVIEW = "sb-overview-tab:has(sb-histogram li) sb-overview-lead path.line"`, with one test pinning it.

Run: `node --test frontend/scripts/layout-audit-lib.test.mjs` and `python scripts/dev/testrun.py file tests/dev/test_admin_data_layer_timing.py`. Expected: PASS.

- [ ] **Step 8: Run to see it pass, and look**

Run the Angular spec command for every changed spec and `ui/headings`, `ui/title-usage`, `ui/type-gates`; the type check; `npm --prefix frontend run lint`. Expected: PASS.
Then on a local instance, in both themes:
`node frontend/scripts/layout-audit.mjs --only /insights/analytics --widths 390,640,768,1023,1024,1440 --open fullscreen --theme <theme>`.
Expected: exit 0. Look at 390 and 1440: the caveat touches the large figure, no label meets another, switching R / % / money keeps one axis.

- [ ] **Step 9: Commit**

```bash
git add frontend/src/app/workspaces/analytics frontend/src/app/stores frontend/src/app/ui/hit-area.spec.ts frontend/src/app/ui/async-coverage.spec.ts frontend/scripts scripts/dev/admin_data_layer_timing.py tests/dev/test_admin_data_layer_timing.py
git commit -m "feat(analytics): overview leads with the result and one timeline (v283)"
```

### Task V283-43: Overview panels

**Model:** sonnet — composition of finished components; the care is in the units, the words and keeping every Outcome figure.

**Files:**
- Modify: `frontend/src/app/workspaces/analytics/tabs/overview.ts`, `overview.component.scss`, `overview.spec.ts`, `overview-label-basis.spec.ts` (only if it read the Outcome panel)
- Modify: `frontend/src/app/workspaces/analytics/analytics.loading.spec.ts`, `tabs/tab-grid.spec.ts` (from v278)
- Modify: `frontend/src/app/ui/async-coverage.spec.ts`, `frontend/src/app/ui/hit-area.spec.ts`
- Modify: `scripts/dev/admin_data_layer_timing.py`, `tests/dev/test_admin_data_layer_timing.py` (the histogram has no `li` any more)

**Interfaces:**
- Consumes: `<sb-overview-lead>`, `AsOfLine`, `OverviewFigure`, `FigureKey` (V283-42); `<sb-back-to-back>`, `BackToBackRow` (V283-40); `sb-line-chart` inputs `wash`, `focusable`, and `rollingSubline(series)`, `latestLine(series, format)` from `./rolling-text` (V283-29); `rLabel` from `./full-breakdown`; `sb-histogram orientation="columns"` (V283-30); `Ranking`, `RankingRow` (V283-13); `store.overview()`, `overviewError()`, `reload('overview')`, `activeFilterCount()`.
- Produces, exported from `overview.ts` and pure:

```ts
export interface RankingView { left: BackToBackRow[]; right: BackToBackRow[]; unit: string; format: (v: number) => string; note: string }
/** `noun` is 'ticker' or 'strategy'. At % the lists stay in R and the note says so. */
export function rankingView(ranking: Ranking, noun: 'ticker' | 'strategy', unit: AnalyticsUnit, currency: string): RankingView;
```

Look: mockup `1-analytics-tabs.html`, `overview` at lines 167 to 173: `tornado()` 158 and 159, `wash()` 160 to 164, `slim()` 165 and 166.

- [ ] **Step 1: Gate (B2, B7, B8)**

The B2 and B7 commands of V283-42 Step 1; for B7 only `ALL_FIGURES_TITLE` and `analytics-all-figures` still match,
because V283-42 removed the third name. And `git grep -ln "gridSpans\|GRID_TABS" frontend/src/app`: names both helper and spec.
Otherwise stop `BLOCKED:` with the output.

- [ ] **Step 2: Write the failing tests (`overview.spec.ts`)**

The stub's `OVERVIEW` of V283-42 gains rankings and a line:

```ts
const rank = (key: string, total_r: number, total_pnl: number, over: Partial<RankingRow> = {}): RankingRow =>
  ({ key, tier: null, n: 30, total_r, total_pnl, evidence: 'enough', ...over });
const TICKERS: Ranking = {
  groups: 89,
  r: { cost: [rank('AMZN', -9, -900)], earned: [rank('RKLB', 14.5, 80, { n: 12, evidence: 'few' })] },
  money: { cost: [rank('TSLA', 1, -950)], earned: [rank('NVDA', 3, 400, { n: 2, evidence: 'very_few' })] },
};
const STRATEGIES: Ranking = { groups: 1, r: { cost: [rank('RSI', -4, -100, { tier: 'WEAK' })], earned: [] }, money: { cost: [rank('RSI', -4, -100, { tier: 'WEAK' })], earned: [] } };
const ROLLING: RollingSeries = { window: 100, needed: 0, points: [{ date: '2026-08-01', value: 0.1 }, { date: '2026-08-02', value: -0.12 }] };

describe('rankingView (v283 §2)', () => {
  const keys = (v: RankingView) => [v.left.map((r) => r.key), v.right.map((r) => r.key)];

  it('ranks by the unit it shows, so a bar always agrees with its sign', () => {
    const r = rankingView(TICKERS, 'ticker', 'r', '$'), cash = rankingView(TICKERS, 'ticker', 'money', '$');
    expect([keys(r), r.unit, r.left[0].value, r.format(-9)]).toEqual([[['AMZN'], ['RKLB']], 'Total R', -9, '−9.0R']);
    expect([keys(cash), cash.unit, cash.left[0].value, cash.format(-950)]).toEqual([[['TSLA'], ['NVDA']], 'Total in $', -950, money(-950, '$', 0)]);
  });

  it('at % stays in R and says so', () => {
    const view = rankingView(TICKERS, 'ticker', 'pct', '$');
    expect([keys(view), view.unit]).toEqual([[['AMZN'], ['RKLB']], 'Total R']);
    expect(view.note).toBe('89 tickers; at most five on each side. A percent is not defined per ticker, so this stays in R.');
    expect(rankingView(STRATEGIES, 'strategy', 'r', '$').note).toBe('1 strategy; at most five on each side.');
    expect(rankingView({ ...STRATEGIES, groups: 4 }, 'strategy', 'r', '$').note).toContain('4 strategies;');
  });

  it('marks every row under 20 trades and carries the tier', () => {
    expect(rankingView(TICKERS, 'ticker', 'r', '$').right[0]).toEqual({ key: 'RKLB', label: 'RKLB', tag: null, value: 14.5, n: 12, few: true });
    expect(rankingView(TICKERS, 'ticker', 'money', '$').right[0].few).toBe(true);      // very_few too
    expect(rankingView(STRATEGIES, 'strategy', 'r', '$').left[0].tag).toBe('WEAK');
  });
});

describe('OverviewTab panels (v283 §2)', () => {
  const panel = (el: HTMLElement, title: string) => [...el.querySelectorAll<HTMLElement>('sb-panel')]
    .find((p) => p.querySelector('sb-panel-header h2')?.textContent?.trim() === title)!;

  it('follows the order of the spec', () => {
    const { el } = render();
    expect(gridSpans(el)).toEqual(['sb-span-12', 'sb-span-6', 'sb-span-6', 'sb-span-6', 'sb-span-6', 'sb-span-12', 'sb-span-12', 'sb-span-12']);
    expect([...el.querySelectorAll('.panels > sb-panel sb-panel-header h2')].map((h) => h.textContent!.trim()))
      .toEqual(['Tickers', 'Strategies', 'Is it getting better?', 'How trades ended', 'Daily R', ALL_FIGURES_TITLE]);
    expect(el.querySelector('sb-variance-band-panel')).not.toBeNull();
  });

  it('each ranking links to its tab and keeps the filters', () => {
    const { el } = render();
    const link = (title: string) => panel(el, title).querySelector('a')!;
    expect([link('Tickers').textContent!.trim(), link('Tickers').getAttribute('href')]).toEqual(['See all tickers', '/insights/analytics?tab=tickers']);
    expect([link('Strategies').textContent!.trim(), link('Strategies').getAttribute('href')]).toEqual(['See what pays', '/insights/analytics?tab=edge']);
  });

  it('a one-sided ranking names its empty half; one without a known result draws no bars', () => {
    expect(panel(render().el, 'Strategies').textContent).toContain('No strategy gained in this result.');
    const none = { groups: 2, r: { cost: [], earned: [] }, money: { cost: [], earned: [] } };
    const { el } = render({ overview: signal({ ...OVERVIEW, rankings: { tickers: none, strategies: none } }) });
    expect(panel(el, 'Tickers').textContent).toContain('No ticker has a result above or below zero.');
    expect(panel(el, 'Tickers').querySelector('sb-back-to-back')).toBeNull();
  });

  it('draws the 100-trade average with its wash and its warning', () => {
    const better = panel(render().el, 'Is it getting better?');
    expect(better.textContent).toContain('Average R over the last 100 closed trades.');
    expect(better.textContent).toContain('Swings of this size also happen by chance.');
    expect(better.querySelectorAll('path.wash')).toHaveLength(2);
    expect(better.querySelector('svg')!.getAttribute('tabindex')).toBe('0');
  });

  it('before trade 100 it says how many are missing and draws nothing', () => {
    const { el } = render({ overview: signal({ ...OVERVIEW, rolling: { window: 100, needed: 37, points: [] } }) });
    expect(panel(el, 'Is it getting better?').textContent).toContain('37 more trades are needed: the line starts at trade 100.');
    expect(panel(el, 'Is it getting better?').querySelector('sb-line-chart')).toBeNull();
  });

  it('the line stays in R whatever the unit', () => {
    const text = (unit: string) => { TestBed.resetTestingModule(); return panel(render({ unit: signal(unit) }).el, 'Is it getting better?').textContent; };
    expect([text('money'), text('pct')]).toEqual([text('r'), text('r')]);
  });

  it('waits and fails as three panels, and retries the one body they share', () => {
    const { el } = render({ overview: signal(null), overviewError: signal('down'), reload });
    const retries = ['Tickers', 'Strategies', 'Is it getting better?'].map((t) => panel(el, t).querySelector<HTMLButtonElement>('button.retry')!);
    retries[2].click();
    expect(reload.mock.calls).toEqual([['overview']]);
    expect(panel(el, 'How trades ended').querySelector('button.retry')).toBeNull();
  });

  it('all figures holds every figure of the lead and of the old Outcome panel', () => {
    const { fixture } = render({ performance: signal(FULL_PERFORMANCE) });
    expect(fixture.componentInstance.allFigures().map((f) => f.label)).toEqual([
      'Average per trade', 'Win rate', 'Total result', 'Profit factor', ANALYTICS_DRAWDOWN_LABEL, ANALYTICS_SHARPE_LABEL,
      'Longest losing streak', 'Closed trades', 'Average win', 'Average loss', 'Payoff', 'Longest winning streak',
      'Wins · whole main book, filters ignored', 'Losses · whole main book, filters ignored', 'Avg realised', 'Best trade', 'Worst trade',
      'Avg holding · whole main book, filters ignored']);
  });

  it('a relocated figure the API stopped sending reads missing, a null one a dash', () => {
    const rows = (relocated: object) => { TestBed.resetTestingModule(); return render({ performance: signal({ ...FULL_PERFORMANCE, relocated }) }).fixture.componentInstance.allFigures(); };
    expect(rows({}).filter((f) => f.value === 'missing')).toHaveLength(RELOCATED_METRICS.length);
    expect(rows(Object.fromEntries(RELOCATED_METRICS.map((m) => [m.key, null]))).filter((f) => f.value === 'missing')).toEqual([]);
  });

  it('puts the paper basis in the hint of every panel and gives no advice', () => {
    const { el, fixture } = render();
    const hints = fixture.debugElement.queryAll(By.directive(Hint)).map((d) => (d.componentInstance as Hint).text()).filter((t) => t !== '');
    expect(hints.filter((t) => !t.includes(PERFORMANCE_CAVEAT))).toEqual([]);
    expect(el.textContent).not.toMatch(/\b(buy|sell|avoid|should|recommend|drop|favou?r|proven)\b/i);
  });
});
```

`FULL_PERFORMANCE` is the stub's record with `derived` win, loss and payoff R, `streaks` and all six relocated keys.
The labels `Avg realised`, `Best trade`, `Worst trade`, `Avg holding`, `Wins` and `Losses` are those of `RELOCATED_METRICS`: if one reads
differently there, the constant wins. If a hint of the daily or variance panel lacks the caveat before this task, leave it
out of that one assertion and report it; both panels stay unchanged.

Rewrite the R distribution tests for the columns: the panel is found by its title `How trades ended`; fourteen bins and
their counts are read from `sb-histogram table.sr-only`; the two markers, both captions, the thin caption, the empty state,
the skeleton, the retry and the visible table keep their assertions; 'names the chart…' expects **one** hidden table, the
histogram's. Delete the tests of the Outcome share bar, its hint and its table; the relocated-metrics tests are replaced above.

- [ ] **Step 3: Run it to see it fail**

Run the Angular spec command for `workspaces/analytics/tabs/overview`. Expected: FAIL, no export `rankingView`.

- [ ] **Step 4: Implement**

- **Removed from `overview.ts`:** the Outcome panel, `outcomeHint`, `outcomeSegments`, its table and its imports; the tab's own hidden table of bins.
- **Rankings:** two `<sb-panel class="sb-span-6">` from one `@for` over `{ title, noun, ranking, tab, link }`. Under the header the note, then `<sb-back-to-back leftTitle="Cost most" rightTitle="Earned most">` with `leftEmpty` `No <noun> lost in this result.` and `rightEmpty` `No <noun> gained in this result.`, then the link (`class="sb-hit"`, `[queryParams]="{ tab, view: null }"`, `queryParamsHandling="merge"`). Rows keep the server's order. `value` is `total_r`, at money `total_pnl`; `few` is `evidence !== 'enough'`. Units: `Total R`, or `Total in ` + currency.
- **Is it getting better?** the line chart as `tabs/edge-still.ts` mounts its first one (`wash`, `focusable`, unit `Average R`), one series of `overview().rolling.points`. Sub-line: `Average R over the last 100 closed trades. ` + `rollingSubline(rolling)`; under the chart `latestLine(rolling, rLabel)` when not null. With no points only the text.
- These three read one `asyncInputs` over `overview` / `overviewError`, empty when `n` is 0, with the empty copy of `tabs/tickers.ts`; an old body stays visible while a refetch runs or fails.
- Hints, each ending in `PERFORMANCE_CAVEAT`. Rankings: `Results added up per <noun> over the selected range and filters. "Few trades" marks fewer than 20: such a total can turn on one trade. These are past results, not a forecast.` Line: `The mean R of each trade and the 99 closed before it, in close order, one point per closing day. The line moves slowly by construction, and a book without any change also swings.`
- **How trades ended:** today's R panel under the new title, `orientation="columns"` on the histogram, `sb-span-6`. Captions, markers, hint, table toggle, error and empty states unchanged.
- **Daily R**, its day panel and the variance band: unchanged, span 12.
- **All figures:** `allFigures = computed<(Omit<OverviewFigure, 'key'> & { key: string })[]>` is `kpiTiles()` followed by average win, average loss, payoff, longest winning streak and the six relocated ones. The table's rows take this type and stay keyed by label. Wins, losses and average holding come from the whole main book with legs counted singly, whatever the filters say (`relocated` in `performance_body`), so their labels say so and their `sample` is null. `<sb-as-of-line [meta]="store.performanceMeta()">` moves here. Hint: every figure of the selected range and filters except those named as whole book; win = TP1 touched; then the caveat.
- **Pins:** `tab-grid.spec.ts`: `overview` joins `GRID_TABS`, unless the helper needs a panel first: then a row of its own, because the lead is no panel. `hit-area.spec.ts` `PADDED`: the two ranking links. `async-coverage.spec.ts`: `tabs/overview.ts` stays listed. `analytics.loading.spec.ts`: three more panels wait, one fewer (Outcome).
- **Timing script:** `_OVERVIEW = "sb-overview-tab:has(sb-histogram rect) sb-overview-lead path.line"` and its pin.

- [ ] **Step 5: Run to see it pass**

Run the Angular spec command for `workspaces/analytics/tabs/overview`, `tabs/overview-lead`, `tabs/overview-label-basis`,
`tabs/tab-grid`, `workspaces/analytics/analytics`, `analytics.loading`, `analytics.memory`, `ui/async-coverage`, `ui/hit-area`,
`ui/headings`, `ui/title-usage` and `ui/type-gates`; the type check; `npm --prefix frontend run lint`; and
`python scripts/dev/testrun.py file tests/dev/test_admin_data_layer_timing.py`. Expected: PASS, no type or lint error.

- [ ] **Step 6: Look at it in the browser**

On a local instance, both themes:
`node frontend/scripts/layout-audit.mjs --only /insights/analytics --widths 390,640,768,1023,1024,1440 --open detail,fullscreen --theme <theme>`.
Expected: exit 0. Look at 390, 768 and 1440: at 390 Earned most stands above Cost most on the same scale and a long
strategy name has two lines; at 1024 the two rankings are one row; no trade count is cut; switching to % changes the
note and not the bars.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/workspaces/analytics frontend/src/app/ui/async-coverage.spec.ts frontend/src/app/ui/hit-area.spec.ts scripts/dev/admin_data_layer_timing.py tests/dev/test_admin_data_layer_timing.py
git commit -m "feat(analytics): overview names what cost and what earned (v283)"
```

### Task V283-44: Remove what only the old Overview read

**Model:** sonnet — a small deletion on both sides of the API; the searches decide, and a reader outside the old page stops it.

**Files:**
- Modify: `swingbot/core/analytics/page_bodies.py` (`performance_body`), `swingbot/core/analytics/metrics.py` (`rolling_expectancy_r`, only if Step 1 finds it dead)
- Modify: `frontend/src/app/api/models.ts`, `frontend/src/app/stores/analytics.store.ts`, `analytics.store.spec.ts`
- Delete: `frontend/src/app/stores/analytics.bars.spec.ts`, `tests/analytics/test_metrics_rolling.py` (with their only subjects)
- Modify, tests: `tests/admin/test_api_analytics.py`, `tests/admin/test_api_v1_analytics.py`, the Overview fixtures the type check names
- Re-recorded: `tests/admin_perf/golden/analytics_performance.json`, `analytics_performance_30d.json`; edited by removal only: `tests/admin_snapshots/golden/performance_main.json`

**Interfaces:**
- Consumes: V283-42 and V283-43 (nothing on the page reads `calendar`, `rolling_wr` or `rolling_exp_r` of the performance body); V283-28 and V283-29 (neither do Edge's views).
- Produces: `GET /analytics/performance` without those three keys; nothing later reads them. `metrics.calendar_returns` and `metrics.rolling_win_rate` stay: `overview_body` and `snapshots.py` call them.

These tests reach Postgres: run `/replicate-prod-db` first unless a sibling task already did in this session.

- [ ] **Step 1: Prove that nothing reads them: page, reports, Discord, snapshots, scripts**

```bash
git grep -nE "rolling_wr|rolling_exp_r|monthBars|\.calendar\b" -- frontend/src ':!*.spec.ts'
git grep -nE "rolling_wr|rolling_exp_r|rolling_expectancy_r" -- '*.py' ':!tests'
git grep -nE "calendar_returns|rolling_win_rate\b" -- '*.py' ':!tests'
git grep -nE "performance_body|analytics/performance|analytics\.performance" -- '*.py' '*.mjs' '*.sh' '*.ps1' ':!tests'
```

Expected, and nothing else:

| Search | Readers |
|---|---|
| 1 | `models.ts`: the two series in the performance type, and `rolling_wr: unknown[]` of the snapshot type, which stays; `analytics.store.ts`: `monthBars`, function and computed; `trade-detail.store.ts`, `trades/trade-detail.ts`, `plans/plan-detail.ts` with `calendar` of a **trade**, which is another body |
| 2 | `page_bodies.py`; `snapshots.py` with its own `rolling_wr` from `metrics.rolling_win_rate(closed)`; `metrics.py`, the definition and its doc comment |
| 3 | `page_bodies.py`, `overview_body.py`, `snapshots.py`, `metrics.py`, `analytics/__init__.py`, and a comment in `pnl_calendar.py` |
| 4 | the route, `prebuilt_views.py`, `admin_snapshots.py`, `page_bodies.py`, `fingerprints.py` (comments), the timing scripts, which fetch the URL and read no key |

Open every file search 4 names outside this list and read which keys it takes. A report under `scripts/reports/`, a
Discord command, an embed or a snapshot builder that reads one of the three keys stops the task: `BLOCKED:` with the line.
For `calendar` alone, the key then stays and the other two go.

- [ ] **Step 2: Write the failing tests**

`tests/admin/test_api_analytics.py`: the three keys leave the shape in 'distributions and series…'.
`test_calendar_and_by_strategy_carry_the_seeded_shape` becomes:

```python
def test_by_strategy_and_the_overview_months_carry_the_seeded_book(seed, logged_in):
    seed(trades=_year())
    assert set(_perf(logged_in)["cumulative_by_strategy"]) == {"RSI", "MACD"}
    months = logged_in.get("/api/v1/analytics/overview").get_json()["months"]
    assert [m["month"] for m in months] == ["2024-01", "2024-04", "2024-07", "2025-01"]


def test_performance_no_longer_ships_what_only_the_old_overview_drew(seed, logged_in):
    """v283: the months and the 100-trade line come from /analytics/overview."""
    seed(trades=_year())
    assert not {"calendar", "rolling_wr", "rolling_exp_r"} & set(_perf(logged_in))
```

If `_perf` passes a query string that the other URL needs for the same scope, pass it there too.
`tests/admin/test_api_v1_analytics.py`: the three keys leave the shape of `test_performance_top_level_shape`; the line
with `body["rolling_wr"] == []` goes.

`analytics.store.spec.ts`: delete the `monthBars` test, and add:

```ts
it('holds no month bars any more: the timeline reads overview (v283)', () => expect('monthBars' in store).toBe(false));
```

- [ ] **Step 3: Run them to see them fail**

Run: `python scripts/dev/testrun.py file tests/admin/test_api_analytics.py` and the same for
`tests/admin/test_api_v1_analytics.py`, then the Angular spec command for `stores/analytics.store`.
Expected: FAIL: unexpected keys in both shapes, and `monthBars` is still there.

- [ ] **Step 4: Remove the server side and its goldens**

- `performance_body`: the three entries and nothing else. Its complexity does not grow.
- `metrics.rolling_expectancy_r` and `tests/analytics/test_metrics_rolling.py`: both go if search 2 named no reader but `page_bodies.py`. `trend_body.rolling_by_day` has its own tests (V283-8).
- `tests/admin_snapshots/golden/performance_main.json` is frozen and its recorder writes only a full new set, so the three keys are cut out of the file:

```bash
python - <<'PY'
import json
from pathlib import Path
path = Path("tests/admin_snapshots/golden/performance_main.json")
body = json.loads(path.read_text(encoding="utf-8"))
for key in ("calendar", "rolling_wr", "rolling_exp_r"):
    del body[key]
path.write_text(json.dumps(body, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
PY
rm tests/admin_perf/golden/analytics_performance.json tests/admin_perf/golden/analytics_performance_30d.json
ADMIN_PERF_RECORD=1 python -m pytest "tests/admin_perf/test_analytics_goldens.py::test_route_matches_its_characterization_golden[analytics_performance]" "tests/admin_perf/test_analytics_goldens.py::test_route_matches_its_characterization_golden[analytics_performance_30d]" -q -n 0
git diff --numstat -- tests/admin_perf/golden tests/admin_snapshots/golden
```

Expected: 2 passed; three files, each with **0 or 1 added line** (a comma that moves) and only deletions otherwise. Any
other added line is a changed figure: stop and find out why. `analytics_overview.json` and `analytics_snapshot.json` do not change.

- [ ] **Step 5: Remove the client side**

- `models.ts`: `calendar`, `rolling_wr`, `rolling_exp_r` of the performance type. `AnalyticsSnapshot`'s `rolling_wr` stays.
- `analytics.store.ts`: the function `monthBars`, its computed and the comment that names it; `analytics.bars.spec.ts` is deleted.
- Fixtures: run the type check; every spec it names loses the removed keys and nothing else.
- `git grep -ln "<sb-share-bar\|<sb-bar-list" -- frontend/src ':!*.spec.ts'`: each must still have a caller beside `gallery.ts`. One without a caller is named in the report, **not** deleted here.

- [ ] **Step 6: Run to see it pass**

```bash
for f in tests/admin/test_api_analytics.py tests/admin/test_api_v1_analytics.py \
         tests/admin_perf/test_analytics_goldens.py tests/admin_perf/test_prebuilt_read.py \
         tests/admin_snapshots/test_golden_today.py tests/admin_snapshots/test_build_analytics.py \
         tests/admin_snapshots/test_analytics_calendar_routes.py tests/admin_snapshots/test_open_trade_fields.py \
         tests/admin_snapshots/test_fingerprint_coverage.py tests/admin_snapshots/test_file_producer_parity.py \
         tests/analytics/test_snapshots.py tests/analytics/test_metrics_ratios.py; do
  python scripts/dev/testrun.py file "$f" || break
done
python scripts/dev/complexity_gate.py
git grep -nE "rolling_exp_r|rolling_expectancy_r|monthBars" -- swingbot scripts frontend/src
```

Expected: every file passes, the gate reports nothing new; the last search finds only the new store test.
Then the Angular spec command for `stores/analytics.store`, `workspaces/analytics/tabs/overview`, `tabs/overview-label-basis` and
`workspaces/analytics/analytics.memory`; the type check; `npm --prefix frontend run lint`. Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/analytics tests/admin tests/admin_perf/golden tests/admin_snapshots/golden tests/analytics frontend/src/app
git commit -m "refactor(analytics): performance drops the months and 50-trade lines nobody reads (v283)"
```

### Task V283-45: Release 3 check

**Model:** sonnet — runs the last release gate and judges each finding against the task that owns it; one documentation rule is the only change.

**Files:**
- Modify: `docs/claude/ui-design.md` (one rule and one clause, Step 6); `AGENTS.md` only where it mirrors them
- Modify: `frontend/scripts/layout-audit.allow.json` only for a browser-native part, with reason and date
- Output, git-ignored: `logs/v283-release3/`, `logs/v252-shots/v283-release3/`; the verdict in the task report and in `.superpowers/sdd/progress.md` of the main checkout

**Interfaces:**
- Consumes: **V283-23 (part 5)** and **V283-38 (part 8)**, whose commands, instance recipe and rules apply here unless a step says otherwise; the index's **Release checks** and **Where each old panel goes**.
- Produces: the release 3 verdict and the input for `/close-out`. Steps 1 to 6 are the implementer's. **Step 7 is the controller's.**

A finding on a page is never fixed or allow-listed here. Stop `BLOCKED:` with route, width, theme, check, selector and owner:

| Where | Owner |
|---|---|
| rankings chart / timeline chart | V283-40 / V283-41 |
| large figure, caveat, sentence, figures, fullscreen, links | V283-42 |
| panels below the lead, All figures | V283-43 |
| a figure of the overview body / its freshness | V283-12 / V283-39 |
| a missing key of the performance body | V283-44 |
| anything releases 1 and 2 already shipped | the tables in V283-23 and V283-38 |

- [ ] **Step 1: Gate (B9), on the branch rebased on `main`**

```bash
git grep -n "PRIMARY_TOP_BUDGET\|export function primaryTopProblem\|export const THEMES" frontend/scripts/layout-audit-lib.mjs
git log main..HEAD --oneline | grep "v283"
git cat-file -e main:frontend/src/app/workspaces/analytics/tabs/edge-pays.ts && echo "release 2 is on main"
git grep -nE "OVERVIEW_PHONE_FIGURES|title=\"(Equity|Outcome|By month)\"|outcomeSegments" -- frontend/src/app/workspaces/analytics ':!*.spec.ts'
```

Expected: all three names; commits for each of V283-39 to V283-44; `release 2 is on main` (else `BLOCKED:`); the last prints nothing.

- [ ] **Step 2: The narrow tests of this release, by file**

Step 2 of V283-23 as it stands. Expected as there. Also:

```bash
git diff --name-status main...HEAD -- tests/admin_perf/golden tests/admin_snapshots/golden
```

Expected exactly: `A` `analytics_overview.json`; `M` `analytics_performance.json`, `analytics_performance_30d.json` and `performance_main.json`.

- [ ] **Step 3: Layout audit**

Step 3 of V283-23, same three runs, one at a time. Expected: exit 0 three times, eleven Analytics routes for the admin,
ten for the viewer, no `STALE` line for an Analytics route. The fullscreen and day probes now wait for the timeline and
the heatmap: a run that skips one of them is a finding for V283-42.

- [ ] **Step 4: Overview in the browser: keyboard, finger, units, fullscreen**

Copy `logs/v283-release2/check.mjs` to `logs/v283-release3/check.mjs` (if it is gone, build it from V283-23 Step 4 and V283-38
Step 4). Keep `LINKS`, so every old link is opened once more. Replace `CHARTS`:

```js
const CHARTS = [
  [A, 'sb-result-timeline', 'ArrowLeft'],
  [A, 'sb-back-to-back', 'ArrowDown'],
  [A, 'sb-line-chart', 'ArrowLeft'],
  [A, 'sb-histogram', 'ArrowRight'],
];
```

After that loop, for the admin login only:

```js
  if (role === 'admin') {
    const hero = () => page.locator('sb-overview-lead sb-stat-tile.hero .value').textContent();
    const sentence = () => page.locator('sb-overview-lead p.sentence').textContent();
    await page.goto(BASE + A, { waitUntil: 'domcontentloaded' });
    await page.locator('sb-result-timeline svg').waitFor({ timeout: 15_000 });
    const [r, said] = [await hero(), await sentence()];
    await page.locator('.unit-switch button, sb-segmented button').filter({ hasText: /^[$€£]$|money/i }).first().click();
    await page.waitForTimeout(500);
    const cash = await hero();
    check('money changes the large figure and not the sentence', cash !== r && await sentence() === said, `${r} -> ${cash}`);
    await page.getByRole('tab', { name: 'Tickers' }).click();
    await page.locator('sb-tickers-tab').waitFor();
    await page.getByRole('tab', { name: 'Overview' }).click();
    await page.locator('sb-result-timeline svg').waitFor();
    check('money is still selected after a change of tab', await hero() === cash, await hero());
    await page.reload({ waitUntil: 'domcontentloaded' });
    await page.locator('sb-result-timeline svg').waitFor({ timeout: 15_000 });
    check('money is still selected after a reload', await hero() === cash, await hero());
    await page.locator('.lead-bar button.fullscreen').click();
    await page.locator('sb-chart-fullscreen dialog[open] sb-time-series canvas').first().waitFor({ timeout: 10_000 }).catch(() => {});
    check('fullscreen shows two charts', await page.locator('sb-chart-fullscreen dialog[open] sb-time-series').count() === 2);
    await page.goBack();
    check('back closes fullscreen and stays on Overview', await page.locator('sb-chart-fullscreen dialog[open]').count() === 0
      && await page.locator('sb-result-timeline svg').count() === 1, page.url());
    await page.goto(`${BASE}${A}?strategy=NO-SUCH-STRATEGY`, { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(3000);
    check('an empty filter says to widen it and shows no zeros', /Widen the filters/.test(await page.locator('sb-overview-lead').innerText())
      && await page.locator('sb-overview-lead sb-stat-tile').count() === 0);
  }
```

Take the money button's selector from the unit switch V283-16 left. Changing the unit saves a preference on the local
instance: set it back to R at the end. The phone part runs over `CHARTS` as in V283-38; a tap on
`sb-back-to-back` can land between two rows, so one of its two taps is enough.

Run: `node logs/v283-release3/check.mjs`. Expected: only `ok` lines, exit 0.

- [ ] **Step 5: Screenshots after, and the whole table of old panels**

Step 5 of V283-23 with the label `v283-release3` and the routes `insights/analytics`, `insights/analytics?tab=attribution`,
`insights/analytics?tab=edge` and `insights/analytics?tab=tickers`. Look at every Overview image: six widths, both themes. Write down for each:

- the caveat is directly under the large figure; the sentence names its three months, its result and its trades;
- at 390 the sentence and Average per trade, Win rate, Max drawdown and Closed trades stand above the timeline; Profit factor and Longest losing streak are in All figures only;
- line, wash and columns share one axis, and each part names its unit; the lowest point and the last value are labelled, and no two labels touch;
- both rankings use one scale a panel; at 390 Earned most is on top and no long name loses its trade count; every thin row reads "Few trades"; each strategy with a tier shows it;
- the wash can be told from the ground in `navy`; gain and loss are told by sign as well as colour;
- no sentence on the page reads as advice and no group is called proven.

Then tick the release 3 rows of **Where each old panel goes** against `v283-before`: the figure tiles; Equity, Drawdown and
By month; Outcome (every figure but the bar); R distribution, Daily R and variance band; Attribution's By month. Last, go
once through the **whole** table with the three releases' images. Any missing row stops the task `BLOCKED:`.

- [ ] **Step 6: The rule, the guide, and the hand-over**

In `docs/claude/ui-design.md`, after the sentence V283-23 added to the bullet "**Charts draw their axes and name their unit
(v277 §3.3).**", add:

> Two results over the same days share one time axis (`sb-result-timeline`), each part with its own unit in words; two
> ranked ends share one scale (`sb-back-to-back`), and on a phone the second half comes first in the document, not only
> on the screen (v283).

In the audit's `open` paragraph, "the equity fullscreen" becomes "the timeline's fullscreen chart"; the same words in
`AGENTS.md` follow. Run `python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py`. Expected: PASS.

Run: `python scripts/dev/guide_sources.py main..HEAD`
Expected: `guide: no chapter sources touched`. If it names a chapter, stop `BLOCKED:` with its name.

```bash
git add docs/claude/ui-design.md
git status --short        # add AGENTS.md or layout-audit.allow.json only if changed above
git commit -m "docs(ui): one time axis and one scale for paired results (v283)"
```

Append to `.superpowers/sdd/progress.md` in the main checkout, and put the same in the report:

```markdown
## v283 release 3 check (V283-45, <date>)
Audit: desk <exit>, navy <exit>, viewer <exit>. Script: <n> ok. Screenshots: v283-release3, <n> images opened.
Old panels, whole table: all rows found | missing: <rows>. Guide: no chapter. Verdict: READY | BLOCKED: <finding, owner>.
Close-out input: guide: no reader-visible change | <chapters>; ui components without a caller: <names or none>.
```

Stop the local instance that you started. The implementer's work ends here.

- [ ] **Step 7 (controller only): production look, and done**

Merge, push, CI watch and deploy as in V283-23 Step 8, with its two read-only commands just before the deploy and again
about 30 minutes after it in the same market session. In addition, after the deploy:

```bash
bash scripts/ops/ssh-hetzner.sh "docker logs --since 40m swing-refresher 2>&1 | grep -E 'prebuilt view=analytics\.(overview|performance)|abandoned' | tail -20"
```

Expected: refresher and admin each under 80% of their compose limit, the refresher no more than about 50 MB above the
earlier look; a row `analytics.overview`, fresh and not stale, every earlier row still fresh; `outcome=landed` and no
`abandoned` line. A miss is a finding for V283-39. Look once more after the next Berlin midnight: `computed_at` of
`analytics.overview` is from the new day, because its three months depend on the date.

Then check spec §9's "Done means" on `https://bomeo-capital.com` with Playwright: the Tickers tab names the best and the
worst tickers with their trade counts without a menu being opened, and the table of Step 5 has no open row. Write both into
`progress.md`. Nothing on production is changed by this step. The plan is then ready for `/panel` and `/close-out`.

If release 3 is rolled back, the older image does not know `analytics.overview`; its `/market/updates` guard for unknown
keys (V283-5b) is already in release 1, so a sleeping tab needs no reload.
