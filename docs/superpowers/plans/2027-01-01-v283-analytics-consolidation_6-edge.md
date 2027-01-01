# v283 — Analytics consolidation — part 6: prebuilt Edge bodies, result grid, range plot, both Edge views

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2027-01-01-v283-analytics-consolidation-design.md](../specs/2027-01-01-v283-analytics-consolidation-design.md) (§ 4, § 6, § 7, § 8)

Global constraints, shared contracts (S1, S4, S5, S9 to S12, C1, C2, C5, C6), the **v278 assumptions** table,
parallelisation and the task ledger live in the index:
[2027-01-01-v283-analytics-consolidation_0-index.md](2027-01-01-v283-analytics-consolidation_0-index.md).
Release 2 starts here: V283-23 must be merged and deployed first. Order: V283-24 to V283-29, one at a time.
Between V283-27 and V283-29 the Edge tab is half old, half new: never merge the branch there.

Mockup: `docs/superpowers/specs/v283-mockups/1-analytics-tabs.html`. Later definitions in that file replace earlier
ones; the spec text wins over both. The mockup's range formula is not copied: every range comes from the server.

Commands used below, from the repository root (never `cd frontend`):

- Angular spec: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/<path>.spec.ts`
- Spec type check: `frontend/node_modules/.bin/tsc -p frontend/tsconfig.spec.json --noEmit`

`UI/` is `frontend/src/app/ui/`, `TB/` is `frontend/src/app/workspaces/analytics/tabs/`, `WA/` is its parent and
`ST/` is `frontend/src/app/stores/`. Commands always use full paths.

# Phase 6 — Edge

### Task V283-24: Prebuild the default Edge and trend views

**Model:** sonnet — a fixed recipe repeated for two keys over many small files; the pin tests name any file missed.

**Files:**
- Modify: `swingbot/core/analytics/prebuilt_views.py` (`_book_views`, module docstring), `swingbot/core/analytics/admin_snapshots.py` (`SNAPSHOT_ROUTES`), `swingbot/core/marketdata/shared/admin_refresh.py` (`_SNAPSHOT_KEY`), `swingbot/admin/api_v1/prebuilt_read.py` (`_SCOPED_ROUTES`)
- Modify: `docs/superpowers/results/2026-10-29-v204-measure-first.md` (two verdict lines, parsed by a test), `scripts/ops/admin_endpoint_timing.py` (`analytics_endpoints`)
- Modify, tests: `tests/admin_perf/analytics_endpoints.py`, `tests/admin_perf/test_prebuilt_read.py`, `tests/admin_perf/test_prebuilt_etag.py`, `tests/admin_snapshots/test_build_analytics.py`, `tests/admin_snapshots/test_prebuilt_views.py`, `tests/scripts/test_admin_endpoint_timing.py`
- Create: `tests/admin_perf/golden/analytics_edge.json`, `tests/admin_perf/golden/analytics_trend.json` (recorded, not written by hand)

**Interfaces:**
- Consumes: `edge_body.edge_body(scope, *, all_raw=None) -> dict` (V283-7), `trend_body.trend_body(scope, *, all_raw=None) -> dict` (V283-8), and both routes, which already carry `@prebuilt_read.etagged` and `prebuilt_read.serve`. The registration recipe of V283-5 step 4.
- Produces (S9): snapshot keys `analytics.edge` (rank 24) and `analytics.trend` (rank 26), variant `""`, inputs `{"trades"}`, default scope only.

V283-7 and V283-8 already added the routes, `_VIEWER_GET`, `ANALYTICS_GETS` and `PREBUILT_ROUTE_KEYS`. Do not touch
`api_v1/analytics.py` or those three lists. These tests reach Postgres: run `/replicate-prod-db` first unless a
sibling task already did in this session.

- [ ] **Step 1: Move the pins**

| File | Change |
|---|---|
| `tests/admin_perf/analytics_endpoints.py` | `"analytics_edge": "/api/v1/analytics/edge"` and `"analytics_trend": "/api/v1/analytics/trend"` in `ANALYTICS_ENDPOINTS`, after `analytics_tickers` |
| `tests/scripts/test_admin_endpoint_timing.py` | the endpoint count rises by two (24 becomes 26) |
| `tests/admin_perf/test_prebuilt_read.py` | `"/api/v1/analytics/edge": "analytics.edge"` and `"/api/v1/analytics/trend": "analytics.trend"` in `CASES`; both URLs in the parameter list of `test_a_hit_loads_no_trade_plan_or_journal_table` |
| `tests/admin_perf/test_prebuilt_etag.py` | both URLs in `URLS` |
| `tests/admin_snapshots/test_build_analytics.py` | `"analytics.edge"`, `"analytics.trend"` in `ROUTES` |
| `tests/admin_snapshots/test_prebuilt_views.py` | in `_expected_keys`, both keys directly after `"analytics.tickers"`, edge first; the new test below |

```python
@pytest.mark.parametrize("key, rank", [("analytics.edge", 24), ("analytics.trend", 26)])
def test_edge_and_trend_are_prebuilt_for_the_default_scope_only(key, rank):
    """v283 S9: both read in R, so trades are their only input; FX or the date would rebuild them for nothing."""
    spec = pv.view_for(key, scope=BookScope())
    assert (spec.key, spec.variant, spec.cost_rank) == (key, "", rank)
    assert spec.inputs == {"trades"}
    for other in (BookScope(ledger="both"), BookScope(strategy="RSI"), BookScope(direction="bearish")):
        assert pv.view_for(key, scope=other) is None
```

- [ ] **Step 2: Run two files to see them fail**

Run: `python scripts/dev/testrun.py file tests/admin_snapshots/test_prebuilt_views.py`
Expected: FAIL, `view_for` returns None and the key list differs.
Run: `python scripts/dev/testrun.py file tests/admin_snapshots/test_build_analytics.py`
Expected: FAIL, `no verdict line for analytics.edge`.

- [ ] **Step 3: Register both views**

1. `prebuilt_read._SCOPED_ROUTES`: add `"analytics.edge"`, `"analytics.trend"`.
2. `admin_refresh._SNAPSHOT_KEY`: add `edge|trend` to the group that V283-5 extended with `tickers`.
3. `admin_snapshots.SNAPSHOT_ROUTES`: add both keys.
4. `prebuilt_views._book_views`, directly after the tickers view, so the list stays cheapest first (import both modules from `swingbot.core.analytics`):

```python
    out.append(_spec("analytics.edge", "", {"trades"},
                     functools.partial(edge_body.edge_body, book), 24, book))
    out.append(_spec("analytics.trend", "", {"trades"},
                     functools.partial(trend_body.trend_body, book), 26, book))
```

   and one line in the module docstring's list: the Edge grid and ranges, and the 100-trade trend, over the whole main book, reading trades.
5. `docs/superpowers/results/2026-10-29-v204-measure-first.md`, at the end of the `## v250 prebuilt views` list:

```markdown
- `analytics.edge`: **snapshot** (v283, `2027-01-01-v283-analytics-consolidation`, V283-24)
- `analytics.trend`: **snapshot** (v283, `2027-01-01-v283-analytics-consolidation`, V283-24)
```

6. `scripts/ops/admin_endpoint_timing.py::analytics_endpoints`: the two names and URLs of step 1, after `analytics_tickers`.

If `tests/admin_snapshots/test_fingerprint_coverage.py` reports an input beyond `trades`, the body reads something S4
or S5 does not allow: fix the body (never `scoped_closed`), do not widen `inputs`.

- [ ] **Step 4: Record the two goldens, once**

```bash
ADMIN_PERF_RECORD=1 python -m pytest "tests/admin_perf/test_analytics_goldens.py::test_route_matches_its_characterization_golden[analytics_edge]" "tests/admin_perf/test_analytics_goldens.py::test_route_matches_its_characterization_golden[analytics_trend]" -q -n 0
git status --short tests/admin_perf/golden
```

Expected: 2 passed; the status shows exactly `?? …/analytics_edge.json` and `?? …/analytics_trend.json`. Then check
that the recorded counts reconcile:

```bash
python - <<'PY'
import json
from pathlib import Path
golden = Path("tests/admin_perf/golden")
edge = json.loads((golden / "analytics_edge.json").read_text(encoding="utf-8"))
trend = json.loads((golden / "analytics_trend.json").read_text(encoding="utf-8"))
grid = edge["grid"]
assert sum(c["n"] for c in grid["all"]["cells"]) + sum(grid["outside"].values()) == edge["n"] == grid["all"]["n"]
assert sum(r["n"] for r in grid["rows"]) + (grid["others"] or {"n": 0})["n"] == edge["n"]
assert trend["n"] == edge["n"] and len(trend["strategies"]) <= 6
print("ok", edge["n"])
PY
```

Expected: `ok` and a count above 0. A wrong figure means the body is fixed and the uncommitted golden deleted and
recorded again (`write_golden` never overwrites). No other golden may change; `analytics_by_dimension_*.json` never.

- [ ] **Step 5: Run the touched files**

```bash
for f in tests/admin_perf/test_analytics_goldens.py tests/admin_perf/test_analytics_loads.py \
         tests/admin_perf/test_prebuilt_read.py tests/admin_perf/test_prebuilt_etag.py \
         tests/admin_perf/test_conditional_routes.py tests/admin_snapshots/test_build_analytics.py \
         tests/admin_snapshots/test_prebuilt_views.py tests/admin_snapshots/test_fingerprint_coverage.py \
         tests/scripts/test_admin_endpoint_timing.py; do
  python scripts/dev/testrun.py file "$f" || break
done
```

Expected: every file passes, none skipped. `test_analytics_loads.py` proves that each body loads the book once.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/analytics/prebuilt_views.py swingbot/core/analytics/admin_snapshots.py swingbot/core/marketdata/shared/admin_refresh.py swingbot/admin/api_v1/prebuilt_read.py scripts/ops/admin_endpoint_timing.py docs/superpowers/results/2026-10-29-v204-measure-first.md tests/admin_perf tests/admin_snapshots tests/scripts/test_admin_endpoint_timing.py
git commit -m "feat(v283): edge and trend prebuilt for the default scope"
```

### Task V283-25: `sb-result-grid`

**Model:** sonnet — one new table component; the rules for what a cell may show are pinned by the tests.

**Files:**
- Create: `frontend/src/app/ui/result-grid.ts`, `frontend/src/app/ui/result-grid.component.scss`, `frontend/src/app/ui/result-grid.spec.ts`
- Modify: `frontend/src/app/workspaces/gallery/gallery.ts` (demo after the heat grid's)

**Interfaces:**
- Consumes: `stepMark(current, count, key)`, `flipWidth(width)` from `ui/chart/marks.ts` (V283-18); `ChartTooltip`, `HoverState`, `hoverPosition` from `ui/chart-tooltip.ts`; `ViewportService.isPhone` from `ui/breakpoints.ts`; `ABSENT`, `signed` from `ui/format.ts`; `viewportStub` from `ui/testing/viewport-stub.ts`; `componentCss`, `ruleBody` from `ui/testing/component-css.ts`.
- Produces (C5, used by V283-28):

```ts
export interface ResultGridCell { n: number; value: number | null }
export interface ResultGridRow {
  key: string; label: string; tag: string | null; cells: readonly ResultGridCell[];
  total: number | null; n: number; kind: 'row' | 'rest' | 'all';
}
export interface ResultGridCol { id: string; label: string; short: string }
// <sb-result-grid [cols] [rows] [floor] unit totalLabel label [format]>   class ResultGrid
readonly cols = input.required<readonly ResultGridCol[]>();
readonly rows = input.required<readonly ResultGridRow[]>();
readonly floor = input(20);
readonly unit = input.required<string>();         // what a coloured cell holds, in words: "Average R"
readonly totalLabel = input.required<string>();   // "Total R"
readonly label = input.required<string>();        // the table's accessible name
readonly format = input<(v: number) => string>((v) => signed(v, 2));
```

Look: mockup `1-analytics-tabs.html`, `grid2()` at lines 195 to 197 (its CSS classes `.g2 .gc .gt`). Three changes the
spec makes: a withheld cell shows its count, a cell without trades is a dash, and every coloured cell shows its trade
count under the average.

The component never computes a total: a row's `total` and `n` come in and are shown as they are, because they include
trades no cell shows.

- [ ] **Step 1: Write the failing tests (`result-grid.spec.ts`)**

```ts
const COLS: ResultGridCol[] = [
  { id: 'w2_4', label: '2 to 4 weeks', short: '2–4w' }, { id: 'm2_3', label: '2 to 3 months', short: '2–3m' },
];
const ROWS: ResultGridRow[] = [
  { key: 'RSI', label: 'RSI', tag: 'WEAK', kind: 'row', n: 62, total: 12, cells: [{ n: 50, value: 0.4 }, { n: 12, value: null }] },
  { key: 'MACD', label: 'MACD with a very long strategy name', tag: null, kind: 'row', n: 41, total: -6, cells: [{ n: 41, value: -0.15 }, { n: 0, value: null }] },
  { key: 'others', label: 'All other strategies', tag: null, kind: 'rest', n: 9, total: null, cells: [{ n: 5, value: null }, { n: 2, value: null }] },
  { key: 'all', label: 'All strategies', tag: null, kind: 'all', n: 112, total: 6, cells: [{ n: 96, value: 0.02 }, { n: 14, value: null }] },
];
/** Every text node, trimmed and joined by one space: Angular drops the whitespace between two elements. */
const clean = (e: Element | null | undefined): string => {
  const out: string[] = [];
  const walker = e ? document.createTreeWalker(e, NodeFilter.SHOW_TEXT) : null;
  while (walker?.nextNode()) out.push(walker.currentNode.textContent!.trim());
  return out.filter(Boolean).join(' ');
};

function render(over: Record<string, unknown> = {}, phone = false) {
  TestBed.configureTestingModule({ providers: [
    provideZonelessChangeDetection(), { provide: ViewportService, useValue: viewportStub(phone ? 'xs' : 'lg') },
  ] });
  const fixture = TestBed.createComponent(ResultGrid);
  for (const [key, value] of Object.entries({
    cols: COLS, rows: ROWS, unit: 'Average R', totalLabel: 'Total R', label: 'Average R by strategy and horizon', ...over,
  })) fixture.componentRef.setInput(key, value);
  fixture.detectChanges();
  const el = fixture.nativeElement as HTMLElement;
  const row = (i: number) => el.querySelectorAll('tbody tr')[i];
  const cell = (r: number, c: number) => row(r).querySelectorAll<HTMLElement>('td.cell')[c];
  const send = (target: Element, event: Event) => { target.dispatchEvent(event); fixture.detectChanges(); };
  const tip = () => clean(el.querySelector('.tooltip'));
  return { fixture, el, row, cell, send, tip };
}

describe('ResultGrid (v283 §4)', () => {
  beforeEach(() => TestBed.resetTestingModule());

  it('shows an average with its trade count, only the count under the floor, and a dash for no trades', () => {
    const { cell } = render();
    expect(clean(cell(0, 0))).toBe('+0.40 50');
    expect(clean(cell(0, 1))).toBe('n=12');
    expect(clean(cell(1, 1))).toBe('—');
    expect(cell(0, 1).classList).toContain('withheld');
    expect(cell(1, 1).classList).toContain('none');
  });

  it('colours around zero by sign and size, and never colours a withheld or an empty cell', () => {
    const { cell } = render();
    const step = (r: number, c: number) => cell(r, c).getAttribute('data-step');
    expect([step(0, 0), step(1, 0), step(3, 0)]).toEqual(['p2', 'n1', 'z']);
    expect([step(0, 1), step(1, 1), step(2, 0)]).toEqual([null, null, null]);
  });

  it('never colours a value the caller should have withheld', () => {
    const { cell } = render({ rows: [{ ...ROWS[0], cells: [{ n: 19, value: 3 }, { n: 20, value: 0.5 }] }] });
    expect(clean(cell(0, 0))).toBe('n=19');
    expect(cell(0, 1).getAttribute('data-step')).toBe('p2');
  });

  it('shows the totals it is given, as figure and bar, and a dash where none is known', () => {
    const { row } = render();
    const total = (i: number) => row(i).querySelector('td.total')!;
    expect([0, 1, 2, 3].map((i) => clean(total(i)))).toEqual(['+12.00', '−6.00', '—', '+6.00']);
    const bar = (i: number) => total(i).querySelector<HTMLElement>('.bar');
    expect(bar(0)!.classList).toContain('pos');
    expect(bar(1)!.classList).toContain('neg');
    expect(parseFloat(bar(0)!.style.width) / parseFloat(bar(1)!.style.width)).toBeCloseTo(2);
    expect(parseFloat(bar(1)!.style.left) + parseFloat(bar(1)!.style.width)).toBeCloseTo(parseFloat(bar(0)!.style.left));
    expect(bar(2)).toBeNull();
    expect(bar(3)).toBeNull();                       // the whole book is not on the strategies' scale
  });

  it('puts the tier beside the strategy and marks the two closing rows', () => {
    const { row, el } = render();
    expect(clean(row(0).querySelector('th .tag'))).toBe('WEAK');
    expect(row(1).querySelector('th .tag')).toBeNull();
    expect([...el.querySelectorAll('tbody tr')].map((r) => r.getAttribute('data-kind'))).toEqual(['row', 'row', 'rest', 'all']);
  });

  it('on a phone shortens the headers and moves the total under the name', () => {
    const wide = render();
    expect([...wide.el.querySelectorAll('thead th')].map(clean)).toEqual(['', '2 to 4 weeks', '2 to 3 months', 'Total R']);
    TestBed.resetTestingModule();
    const { el, row } = render({}, true);
    expect([...el.querySelectorAll('thead th')].map(clean)).toEqual(['', '2–4w', '2–3m']);
    expect(el.querySelector('td.total')).toBeNull();
    expect(clean(row(0).querySelector('th .total-line'))).toBe('Total R +12.00');
    expect(clean(row(2).querySelector('th .total-line'))).toBe('Total R —');
  });

  it('explains every kind of cell in the tooltip, with the full names', () => {
    const { cell, send, tip } = render({}, true);
    send(cell(1, 0), new FocusEvent('focus'));
    expect(tip()).toContain('MACD with a very long strategy name · 2 to 4 weeks');
    expect(tip()).toContain('−0.15 Average R');
    expect(tip()).toContain('41 trades');
    send(cell(0, 1), new FocusEvent('focus'));
    expect(tip()).toContain('not shown under 20 trades');
    expect(tip()).toContain('12 trades');
    send(cell(1, 1), new FocusEvent('focus'));
    expect(tip()).toContain('no trades');
    send(cell(1, 1), new FocusEvent('blur'));
    expect(tip()).toBe('');
  });

  it('is one tab stop, walked in two directions', () => {
    const { el, cell, send } = render();
    const stops = () => [...el.querySelectorAll('[tabindex="0"]')];
    const press = (target: Element, key: string) => {
      const event = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true });
      send(target, event);
      return event.defaultPrevented;
    };
    expect(stops()).toEqual([cell(0, 0)]);
    expect(press(cell(0, 0), 'ArrowDown')).toBe(true);
    expect(stops()).toEqual([cell(1, 0)]);
    press(cell(1, 0), 'ArrowRight');
    expect(stops()).toEqual([cell(1, 1)]);
    press(cell(1, 1), 'End');                        // End is the total of the row
    expect(stops()).toEqual([cell(1, 1).parentElement!.querySelector('td.total')]);
    expect(press(stops()[0], 'Tab')).toBe(false);
  });

  it('says what the two marks mean, with the floor it was given', () => {
    expect(clean(render({ floor: 30 }).el.querySelector('.key')))
      .toBe('Each cell: average R, then trades. n= marks fewer than 30 trades, too few to show an average. A dash: no trades.');
  });

  it('keeps the tab stop inside the grid when the rows shrink', () => {
    const { fixture, el, cell, send } = render();
    send(cell(1, 0), new KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true }));
    fixture.componentRef.setInput('rows', [ROWS[0]]);
    fixture.detectChanges();
    expect(el.querySelectorAll('[tabindex="0"]')).toHaveLength(1);
  });
});

describe('result-grid.ts styles (v283 §8)', () => {
  const css = componentCss('app/ui/result-grid.ts');
  it('is one table row tall at least: --row-h is 44px on phone and tablet', () => {
    expect(ruleBody(css, 'td')).toContain('height: var(--row-h)');
  });
  it('keeps its width: fixed columns, and names that wrap', () => {
    expect(ruleBody(css, 'table')).toContain('table-layout: fixed');
    expect(ruleBody(css, 'th .name')).toContain('overflow-wrap: anywhere');
  });
});
```

- [ ] **Step 2: Run it to see it fail**

Run the Angular spec command for `ui/result-grid`. Expected: a build error, `Could not resolve "./result-grid"`.

- [ ] **Step 3: Implement `result-grid.ts` and its stylesheet**

- A real `<table [attr.aria-label]="label()">`: `thead th scope="col"`, first one empty; `tbody tr[data-kind]` with a `th scope="row"` (`.name`, optional `.tag`, on a phone `.total-line`), one `td.cell` per column, and `td.total` when `!viewport.isPhone()`. The table itself is the screen reader's equivalent: no second table.
- A cell has a value only when `value !== null && n >= floor()`. Otherwise `n=<n>` (`.withheld`) or `ABSENT` with `n` 0 (`.none`).
- `data-step`, for cells with a value only: `t = value / max(0.01, largest |value| drawn)`; `t <= -0.5` n2, `t < -0.1` n1, `t <= 0.1` z, `t < 0.5` p1, else p2: the rule and the five backgrounds of `heat-grid.component.scss`, whose text contrast is settled. Text in a coloured cell is `var(--text)` for both lines.
- Total bar: the scale runs from `min(0, totals)` to `max(0, totals)` over the rows of kind `row` and `rest`; `left` and `width` in percent of the track, a `--border-strong` hairline at zero. Kind `all` and a null total draw no bar.
- Roving tab stop: a signal `{ r, c }`, `c` up to the total column (not on a phone), clamped when rows or columns change. Left, Right, Home and End go through `stepMark(c, count, key)`; Up and Down through `stepMark(r, rows, key)`. Handled keys call `preventDefault()` and move the focus to the new cell.
- Tooltip on `pointermove`, `pointerdown` and `focus`, closed on `pointerleave` (not for `pointerType` `touch`) and `blur`. Title `<row label> · <col.label>` (the total column: `<row label> · <totalLabel>`). Rows: the value with label `unit()` (or `not shown under <floor> trades`), and `<n>` with label `trades`; an empty cell has the one row `no trades`.
- `.key` under the table, the sentence of the test; its "average R" is `unit()` with a lower-case first letter.
- SCSS: `table-layout: fixed; width: 100%`; the first column 34% on a phone and 24% above; `td` and `th` `font-size: var(--text-table)`, counts and tags `--text-micro`; `.num` faces use `tabular-nums`; rows of kind `all` have a `--border-strong` top border and weight 600. No horizontal scroll box: four columns fit 326px.

- [ ] **Step 4: Gallery**

In `gallery.ts`, after the heat grid panel: `<sb-panel heading="Result grid -- average R with totals">` with the fixture of
Step 1 as fields, and a second grid at `max-width: 326px` so that the 390px layout's narrowest case is looked at.

- [ ] **Step 5: Run them to see them pass**

Run the Angular spec command for `ui/result-grid`, `ui/type-gates`, `ui/hit-area`, `ui/title-usage`, `ui/scss-rules` and
`workspaces/gallery/gallery`. Expected: PASS. Then
`frontend/node_modules/.bin/tsc -p frontend/tsconfig.spec.json --noEmit`; expected: no output.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/ui/result-grid.ts frontend/src/app/ui/result-grid.component.scss frontend/src/app/ui/result-grid.spec.ts frontend/src/app/workspaces/gallery/gallery.ts
git commit -m "feat(ui): result grid with counts, tiers and totals (v283)"
```

### Task V283-26: `sb-range-plot`

**Model:** sonnet — one new SVG component on the shared chart kit; what may be drawn for a thin group is pinned by the tests.

**Files:**
- Create: `frontend/src/app/ui/range-plot.ts`, `frontend/src/app/ui/range-plot.component.scss`, `frontend/src/app/ui/range-plot.spec.ts`
- Modify: `frontend/src/app/ui/svg-colour.spec.ts` (`SVG_PRIMITIVES` gains `'range-plot'` and `'result-grid'`)
- Modify: `frontend/src/app/workspaces/gallery/gallery.ts` (demo after the result grid's)

**Interfaces:**
- Consumes: `nearestMark`, `stepMark`, `fitLabels`, `flipWidth` (V283-18); `chartWidth(host, fallback)`; `lineChartTicks(min, max, count)`, `tickLabels(ticks)`, `axisGutter(labels)` from `ui/chart/svg-axis.ts`; `ChartTooltip`, `HoverState`; `DrawIn`; `signed`, `ABSENT`, `num` from `ui/format.ts`.
- Produces (C6, used by V283-28):

```ts
export interface RangePlotRow {
  /** The group's full name, unique: the tooltip's title and the table's row head ("40 to 49"). */
  key: string;
  /** The axis text, short ("40–49", "Mon"). */
  label: string;
  n: number;
  value: number | null; lo: number | null; hi: number | null;
  quality: 'ok' | 'rough' | 'none';
  /** Why there is no range, or what it leaves out; '' when there is nothing to say. One or two short sentences. */
  note: string;
}
// <sb-range-plot [rows] unit label [format]>   class RangePlot
readonly rows = input.required<readonly RangePlotRow[]>();
readonly unit = input.required<string>();        // "Average R"
readonly label = input.required<string>();       // the chart's accessible name
readonly format = input<(v: number) => string>((v) => signed(v, 2));
```

Look: mockup `1-analytics-tabs.html`, `lolli(rows, w, h, o)` at lines 198 and 199: groups from left to right, one dot
on one upright bar each. The mockup's range formula and its two-letter phone labels are not copied.

- [ ] **Step 1: Write the failing tests (`range-plot.spec.ts`)**

Use the `clean` helper of `ui/result-grid.spec.ts` (text nodes joined by a space), and the `point`, `press` and
`focus` helpers of `ui/skyline.spec.ts` against `.plot`.

```ts
const ok = (key: string, value: number, half = 0.2, n = 300): RangePlotRow =>
  ({ key, label: key, n, value, lo: value - half, hi: value + half, quality: 'ok', note: '' });
const ROUGH: RangePlotRow = { ...ok('B', -0.1), quality: 'rough', note: 'Entries from only 12 different weeks.' };
const NO_RANGE: RangePlotRow = { key: 'C', label: 'C', n: 25, value: 0.3, lo: null, hi: null, quality: 'none', note: 'Entries from only 5 weeks; 8 are needed.' };
const THIN: RangePlotRow = { key: 'D', label: 'D', n: 12, value: null, lo: null, hi: null, quality: 'none', note: '12 usable trades; 20 are needed.' };
const ROWS = [ok('A', 0.4), ROUGH, NO_RANGE, THIN];

// render(rows) mounts RangePlot with unit "Average R", label "Average R by score", and returns
// { fixture, el, plot, tip, point, press, focus, num(element, attribute) }

describe('RangePlot (v283 §4, §6)', () => {
  beforeEach(() => TestBed.resetTestingModule());

  it('draws the average as a dot inside its range, tinted by side and placed by the zero line', () => {
    const { el, num } = render(ROWS);
    const dots = [...el.querySelectorAll('circle.dot')];
    const zero = num(el.querySelector('line.zero')!, 'y1');
    expect(dots.map((d) => [d.classList.contains('pos'), d.classList.contains('neg'), num(d, 'cy') < zero]))
      .toEqual([[true, false, true], [false, true, false], [true, false, true]]);
    const bar = el.querySelectorAll('line.range')[0];
    expect(num(bar, 'y2')).toBeLessThan(num(dots[0], 'cy'));
    expect(num(bar, 'y1')).toBeGreaterThan(num(dots[0], 'cy'));
  });

  it('draws a rough range lighter, no bar without a range, and neither for a group under the floor', () => {
    const { el } = render(ROWS);
    expect([...el.querySelectorAll('line.range')].map((l) => l.classList.contains('rough'))).toEqual([false, true]);
    expect(el.querySelectorAll('circle.dot')).toHaveLength(3);
    expect([...el.querySelectorAll('text.count')].map(clean)).toEqual(['300', '300', '25', 'n=12']);
  });

  it('keeps zero and every range end inside the plot', () => {
    for (const rows of [[ok('A', 0.9, 0.1)], [ok('A', -0.9, 0.1)], [ok('A', 0, 0)], [THIN]]) {
      TestBed.resetTestingModule();
      const { el, num } = render(rows);
      const height = Number(el.querySelector('svg')!.getAttribute('viewBox')!.split(' ')[3]);
      expect(el.innerHTML).not.toContain('NaN');
      expect(el.querySelector('line.zero')).not.toBeNull();
      for (const line of el.querySelectorAll('line.range, line.zero')) {
        for (const end of ['y1', 'y2']) {
          expect(num(line, end)).toBeGreaterThanOrEqual(0);
          expect(num(line, end)).toBeLessThanOrEqual(height);
        }
      }
    }
  });

  it('names its unit, and labels round ticks', () => {
    const { el } = render(ROWS);
    expect(clean(el.querySelector('text.unit'))).toBe('Average R');
    expect([...el.querySelectorAll('text.tick')].map(clean)).toEqual(['−0.2', '0.0', '0.2', '0.4', '0.6']);
  });

  it('drops labels evenly when ten groups do not fit, never lets two touch, and keeps them all in the table', () => {
    const ten = Array.from({ length: 10 }, (_, i) => ok(`${i}0 to ${i}9`, i / 10)).map((r, i) => ({ ...r, label: `${i}0–${i}9` }));
    const wide = render(ten).el;
    expect(wide.querySelectorAll('text.name')).toHaveLength(10);
    TestBed.resetTestingModule();
    const { fixture, el } = render(ten);
    fixture.componentInstance['w'] = signal(326);          // the panel's width on a 390px phone
    fixture.componentRef.setInput('rows', [...ten]);
    fixture.detectChanges();
    const names = [...el.querySelectorAll('text.name')].map(clean);
    expect(names.length).toBeLessThan(10);
    expect(names).toEqual(ten.map((r) => r.label).filter((_, i) => i % 2 === 0).slice(0, names.length));
    expect(el.querySelectorAll('table.sr-only tbody tr')).toHaveLength(10);
  });

  it('reads the nearest group with its average, its range, its trades and its note', () => {
    const { el, point, tip, num } = render(ROWS);
    const centre = (i: number) => num(el.querySelectorAll('circle.dot')[i], 'cx');
    point('pointermove', centre(0) + 4);
    expect(tip()).toContain('A +0.40 Average R +0.20 to +0.60 likely range 300 trades');
    point('pointermove', centre(1));
    expect(tip()).toContain('−0.30 to +0.10 rough range');
    expect(tip()).toContain('Entries from only 12 different weeks.');
    point('pointermove', centre(2));
    expect(tip()).toContain('not drawn range');
    point('pointermove', 9999);
    expect(tip()).toContain('D — Average R');
    expect(tip()).toContain('12 usable trades; 20 are needed.');
  });

  it('is one tab stop, walked with the arrow keys', () => {
    const { el, focus, press, tip } = render(ROWS);
    expect(el.querySelectorAll('[tabindex="0"]')).toHaveLength(1);
    focus('focus');
    expect(tip()).toMatch(/^A /);
    press('ArrowRight');
    expect(tip()).toMatch(/^B /);
    press('End');
    expect(tip()).toMatch(/^D /);
    expect(press('Tab')).toBe(false);
    focus('blur');
    expect(tip()).toBe('');
  });

  it('gives screen readers every group as a table row', () => {
    const { el } = render(ROWS);
    expect([...el.querySelectorAll('table.sr-only thead th')].map(clean)).toEqual(['Group', 'Average R', 'Range', 'Trades', 'Note']);
    expect([...el.querySelectorAll('table.sr-only tbody tr')].map(clean)).toEqual([
      'A +0.40 +0.20 to +0.60 300', 'B −0.10 −0.30 to +0.10, rough 300 Entries from only 12 different weeks.',
      'C +0.30 — 25 Entries from only 5 weeks; 8 are needed.', 'D — — 12 12 usable trades; 20 are needed.',
    ]);
  });

  it('draws nothing without rows', () => expect(render([]).el.querySelector('svg, table')).toBeNull());
});
```

`w` is the component's `chartWidth` signal, as in `waterfall.ts`; jsdom has no layout, so the phone width is set by
hand. If the field is `readonly` in the type, assign through `(fixture.componentInstance as unknown as { w: Signal<number> }).w`.

- [ ] **Step 2: Run it to see it fail**

Run the Angular spec command for `ui/range-plot`. Expected: a build error, `Could not resolve "./range-plot"`.

- [ ] **Step 3: Implement**

Geometry, 1 unit = 1px, `chartWidth` with fallback 640:

| Piece | Rule |
|---|---|
| height | 240; 24 free on top (unit text), 44 below (group label, then its count under it) |
| value axis | from `min(0, every value, lo)` to `max(0, every value, hi)`, widened by 5% of the span on each side that is not zero; both ends zero becomes −0.1 to 0.1; `lineChartTicks(lo, hi, 5)`, labels by `tickLabels`; gutter `axisGutter(labels)`; tick lines `--border`, the zero line `--border-strong` |
| groups | equal steps over the rest of the width, mark in the middle of its step |
| range | `line.range`, 6 wide, round caps, `color-mix(in oklab, var(--text) 32%, transparent)`; `.rough` 14%. Only when `lo`, `hi` and `value` are all known and `quality` is not `none` |
| dot | radius 6, `--pos` from 0 up, `--neg` below, a 2px `--surface` outline; only with a value |
| labels | two rows through `fitLabels`, each row on its own: names with priority `index % 2 === 0 ? 1 : 0`, so that they drop evenly; counts with priority 2 for a group without a value, else 1. The count is `num(n, 0)`, or `n=12` without a value. Widths from `axisGutter([text])` |

Interaction, the single `.plot` tab stop, `picked`, the `.sr-only` table and `[sbDrawIn]="'range-plot:' + label()"`
work exactly as Step 3 of V283-19 describes for `sb-skyline`. The tooltip: title `key`; rows `format(value)` or `ABSENT`
with label `unit()`, `<lo> to <hi>` with label `likely range` or `rough range` (without one: `not drawn`, label `range`),
`<n>` with label `trades`, and the note, when it is not empty, as the `value` of a last row with an empty label: the
shared tooltip wraps a value and cuts a label. Every row needs its own label (`chart-tooltip` tracks by it).

- [ ] **Step 4: Gallery**

After the result grid panel: `<sb-panel heading="Range plot -- an average with its likely range">` with the four `ROWS` of
Step 1.

- [ ] **Step 5: Run to see it pass**

Run the Angular spec command for `ui/range-plot`, `ui/svg-colour`, `ui/type-gates`, `ui/motion-home`, `ui/title-usage` and
`workspaces/gallery/gallery`. Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/ui/range-plot.ts frontend/src/app/ui/range-plot.component.scss frontend/src/app/ui/range-plot.spec.ts frontend/src/app/ui/svg-colour.spec.ts frontend/src/app/workspaces/gallery/gallery.ts
git commit -m "feat(ui): range plot, an average with its likely range (v283)"
```

### Task V283-27: Full breakdown as its own panel; horizon list from the edge body

**Model:** sonnet — a move with two behaviour decisions (what the measure switch does, where the horizon list comes from).

**Files:**
- Create: `frontend/src/app/workspaces/analytics/tabs/full-breakdown.ts`, `full-breakdown.component.scss`, `full-breakdown.spec.ts`
- Modify: `frontend/src/app/workspaces/analytics/tabs/attribution.ts`, `attribution.component.scss`, `attribution.spec.ts`
- Modify: `frontend/src/app/workspaces/analytics/analytics.ts`, `analytics.spec.ts`, `analytics.loading.spec.ts` (only if its Attribution count moves)
- Modify: `frontend/src/app/stores/analytics.store.ts`, `analytics.store.spec.ts`

**Interfaces:**
- Consumes: `store.edge()` / `edgeError()` and `reload('edge')` (V283-15 put the state there; nothing loads it on a tab yet); `ApiClient.analyticsEdge(scope?)` and `AnalyticsEdge.horizons: string[]` (V283-13); `BREAKDOWN_DIMENSIONS` (thirteen entries), `dimensionColumns(label, unit, currency, floor)`.
- Produces:

```ts
// tabs/full-breakdown.ts — <sb-full-breakdown>, no inputs, reads AnalyticsStore and ConnectionStore
export const TAKEN_CAPTION = 'Paper results, R units, pre-tax. Followed records the plan as followed, not your fill.';
export const rLabel: (v: number) => string;      // 0.25R, −0.25R
export const rateLabel: (v: number) => string;   // 55.0%, −1.3%
export const FULL_BREAKDOWN_TITLE = 'Full breakdown';
```

  `store.edge()` is loaded by the screen `pays`, in `setTab` and in `resolveTab`.

Two decisions:

- **The measure switch picks the table's leading figure.** Today it drives the dot plot and the bar lists, which
  V283-28 removes; in the table it would change nothing. The chosen measure becomes the first column after Trades, so
  on a phone it is the figure a reader sees without opening a row. The rest follow as ExpR, Win rate, Total R: average R
  before win rate. The row order stays the server's.
- **Followed vs paper keeps its fixed order and shows no switch.** v152 requires expectancy to lead there, so a
  switch would either break that or do nothing.

- [ ] **Step 1: Gate (B2, B8)**

```bash
git grep -n "sb-span-12\|sb-prose" frontend/src/styles.scss
git grep -ln "gridSpans\|GRID_TABS" frontend/src/app
```

Expected: both classes; `ui/testing/grid-spans.ts` and `tabs/tab-grid.spec.ts` among the files. Otherwise stop
`BLOCKED:` with the output.

- [ ] **Step 2: Write the failing panel tests (`full-breakdown.spec.ts`)**

Stub pattern of `tabs/edge.spec.ts`, with `ConnectionStore` as `{ currency: signal('$') }`. Move the `sb-hint` helper
`hintText` over from `attribution.spec.ts`.

```ts
const ROW = { key: 'RSI', n: 40, exp_r: 0.3, win_rate: 55, total_r: 12, total_pnl: 500, wins: 22, losses: 18, avg_win_r: 0.9, avg_loss_r: -0.5 };
const body = (rows: object[], n = 40) => ({ rows, as_of: null, min_cell_n: 20, scope: {}, n });
const stub = (over: Record<string, unknown> = {}) => ({
  measure: signal('exp_r'), breakdown: signal('strategy'), breakdownLabel: signal('Strategy'), unit: signal('r'),
  activeFilterCount: signal(0), byDimension: signal(body([ROW])), byDimensionError: signal(null),
  setMeasure: vi.fn(), setBreakdown: vi.fn(), reload: vi.fn(), ...over,
});
const heads = (el: HTMLElement) => [...el.querySelectorAll('thead th')].map((th) => th.textContent!.trim());

describe('FullBreakdown (v283 §4)', () => {
  it('offers all thirteen groupings and changes the grouping through the store', () => {
    const store = stub();
    const { el } = render(store);
    const select = el.querySelector<HTMLSelectElement>('sb-select select')!;
    expect(select.options).toHaveLength(13);
    select.value = 'ticker';
    select.dispatchEvent(new Event('change'));
    expect(store.setBreakdown).toHaveBeenCalledExactlyOnceWith('ticker');
  });

  it.each([
    ['exp_r', ['Strategy', 'Trades', 'ExpR', 'Win rate', 'Total R']],
    ['win_rate', ['Strategy', 'Trades', 'Win rate', 'ExpR', 'Total R']],
    ['total_r', ['Strategy', 'Trades', 'Total R', 'ExpR', 'Win rate']],
  ])('measure %s leads the figures', (measure, want) => {
    expect(heads(render(stub({ measure: signal(measure) })).el).slice(0, 5)).toEqual(want);
  });

  it('keeps expectancy first for followed vs paper, without a switch that would do nothing', () => {
    const { el } = render(stub({ breakdown: signal('taken'), breakdownLabel: signal('Followed vs paper'), measure: signal('win_rate') }));
    expect(heads(el).slice(0, 4)).toEqual(['Followed vs paper', 'Trades', 'ExpR', 'Win rate']);
    expect(el.querySelector('sb-segmented')).toBeNull();
    expect(TAKEN_CAPTION).toBe('Paper results, R units, pre-tax. Followed records the plan as followed, not your fill.');
    expect(el.textContent).toContain(TAKEN_CAPTION);
    TestBed.resetTestingModule();
    expect(render(stub()).el.textContent).not.toContain(TAKEN_CAPTION);
  });

  it('withholds a rate under the floor and keeps the total', () => {
    const { el } = render(stub({ byDimension: signal(body([{ ...ROW, n: 9, exp_r: null, win_rate: null, total_r: 1.2 }], 9)) }));
    expect(el.textContent).not.toMatch(/\b\d+\.\d%/);
    expect(el.textContent).toContain('1.20R');
  });

  it('shows Badge and Soak only when a row carries one', () => {
    expect(heads(render(stub()).el)).not.toContain('Badge');
    TestBed.resetTestingModule();
    expect(heads(render(stub({ byDimension: signal(body([{ ...ROW, badge: 'VALIDATED' }])) })).el)).toContain('Badge');
  });

  it('keeps its own loading, failure and empty state', () => {
    expect(render(stub({ byDimension: signal(null) })).el.querySelectorAll('.skeleton')).toHaveLength(1);
    TestBed.resetTestingModule();
    const store = stub({ byDimension: signal(null), byDimensionError: signal('The admin is not responding.') });
    const { el } = render(store);
    el.querySelector<HTMLButtonElement>('button.retry')!.click();
    expect(store.reload).toHaveBeenCalledExactlyOnceWith('byDimension');
    TestBed.resetTestingModule();
    const empty = render(stub({ byDimension: signal(body([], 0)), activeFilterCount: signal(1) })).el.textContent!;
    expect(empty).toContain('No closed trades match these filters');
    expect(empty).toContain('Widen the filters');
  });

  it('states the paper basis in its hint', () =>
    expect(hintText(render(stub()).fixture, 'Full breakdown definition')).toContain(PERFORMANCE_CAVEAT));

  it('labels R and rates with a true minus on a loss and no sign on a gain (v240 §1)', () => {
    expect([rLabel(-0.25), rLabel(0.25), rLabel(-0.001)]).toEqual(['−0.25R', '0.25R', '0.00R']);
    expect([rateLabel(-1.25), rateLabel(55)]).toEqual(['−1.3%', '55.0%']);
  });
});
```

If `sb-select` no longer draws a native `select` in jsdom after v278, drive it as `ui/form-controls.spec.ts` does then.

- [ ] **Step 3: Write the failing store and shell tests**

- `analytics.store.spec.ts`, the `it.each` table of 'tabs, views and screens (v283)': the `pays` row becomes
  `['by-dimension', 'edge', 'heat-grid', 'performance', 'strategies']`. Every older Attribution test that ends in
  `backend.verify()` also flushes `/api/v1/analytics/edge`: add `respondEdgeBody()` beside `respondStrategies()`, which
  expects that one request and flushes an empty S4 body with `horizons: ['2w', '4w']`.
- New, in the same describe block:

```ts
it('loads the edge body with the filters, and a scope change asks again', () => {
  store.setTab('edge', 'pays');
  backend.match(() => true);
  store.setScope({ direction: 'bearish' });
  const edge = backend.match((r) => r.url === '/api/v1/analytics/edge');
  expect(edge.map((r) => r.request.params.get('direction'))).toEqual(['bearish']);
});
```

- `analytics.spec.ts`:

```ts
it('takes the horizon list from the edge body, and the fixed list until it is there (v283)', () => {
  const { fixture } = create();
  const store = TestBed.inject(AnalyticsStore);
  store.setTab('edge', 'pays', false);
  fixture.detectChanges();
  const horizons = () => (fixture.debugElement.query(By.directive(ScopeBar)).componentInstance as ScopeBar).horizons();
  expect(horizons()).toEqual(['2w', '4w', '2m', '3m', '4m', '5m', '6m', '7m', '8m', '9m']);
  patchState(unprotected(store), { edge: { horizons: ['2w', '1y'] } as never });
  fixture.detectChanges();
  expect(horizons()).toEqual(['2w', '1y']);
});
```

- [ ] **Step 4: Run them to see them fail**

Run the Angular spec command for `workspaces/analytics/tabs/full-breakdown`, `stores/analytics.store` and
`workspaces/analytics/analytics`. Expected: FAIL (no `./full-breakdown`; no edge request; the horizon list never
changes).

- [ ] **Step 5: Implement**

- **`full-breakdown.ts`** (`sb-full-breakdown`, `OnPush`): an `sb-panel` with `sb-panel-header` (title `FULL_BREAKDOWN_TITLE`, `[n]="store.byDimension()?.n ?? null"`, hint "Every closed trade in the filters, by one grouping at a time. Rates are left out under 20 trades; totals are not." followed by `PERFORMANCE_CAVEAT`), a `.breakdown-controls` row with the Group by `sb-select` and, except for `taken`, the Measure `sb-segmented` (same three options as today), the caption for `taken`, then one `sb-async` (`shape="table"`) around the `sb-data-table`.
- The `sb-async` is fed by `asyncInputs` over `store.byDimension` / `byDimensionError`, `loading` while both are null, as `tabs/tickers.ts` does, so a failed refetch keeps the last table. Empty copy: title "No closed trades match these filters" and hint "Widen the filters to see more trades." with filters on, else "No closed trades yet".
- Column order: `['key', 'n', ...lead, 'total_pnl', 'avg_win_r', 'avg_loss_r']` plus `badge` / `soak` as today, where `lead` is the chosen measure followed by the other two of `exp_r, win_rate, total_r`; for `taken` always that order as it stands. `clientPaging` keeps its key `analytics-attribution`: it names a saved page size.
- Move `dimensionRows`, `dimensionCols`, `dimensionVisible`, `dimensionRowKey`, `breakdownOptions`, `measureOptions`, `TAKEN_CAPTION` (with its comment), `rLabel` and `rateLabel` out of `attribution.ts`, and their tests out of `attribution.spec.ts`. SCSS: `.breakdown-controls` (`display: flex; flex-wrap: wrap; align-items: end; gap: var(--space-10)`) and `.caption` move too.
- **`attribution.ts`** for the time being: imports `rLabel` and `rateLabel` from `./full-breakdown`, drops its own Measure control and breakdown panel, and ends with `<sb-full-breakdown />`. 'one measure toggle drives every panel' still finds exactly one `sb-segmented`.
- **`analytics.store.ts`**: the `pays` loader and resolver gain `fetchPanel(api.analyticsEdge(s()), 'edge', 'edgeError')` beside the heat grid. Heat grid and performance stay until V283-28.
- **`analytics.ts`**: `horizons` reads `this.store.edge()?.horizons ?? FALLBACK_HORIZONS`; the two comments that name the heat grid now name the edge body.

- [ ] **Step 6: Run the touched specs and the type check**

Run the Step 4 commands plus `workspaces/analytics/tabs/attribution`, `workspaces/analytics/tabs/tab-grid`,
`workspaces/analytics/analytics.loading`, `stores/analytics.page-memory`, `ui/async-coverage` and `ui/title-usage`, then
`frontend/node_modules/.bin/tsc -p frontend/tsconfig.spec.json --noEmit`.
Expected: PASS and no output. `git grep -n "heatGrid()" -- frontend/src/app/workspaces` names `tabs/attribution.ts` only.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/workspaces/analytics frontend/src/app/stores/analytics.store.ts frontend/src/app/stores/analytics.store.spec.ts
git commit -m "feat(analytics): full breakdown as its own panel, horizon list from the edge body (v283)"
```

### Task V283-28: Edge, What pays

**Model:** sonnet — composition of finished components; the care is in the words, the counts and removing what the old tab loaded.

**Files:**
- Create: `frontend/src/app/workspaces/analytics/tabs/edge-pays.ts`, `edge-pays.component.scss`, `edge-pays.spec.ts`
- Delete: `frontend/src/app/workspaces/analytics/tabs/attribution.ts`, `attribution.component.scss`, `attribution.spec.ts`
- Delete: `frontend/src/app/stores/analytics-breakdowns.ts`, `analytics-breakdowns.spec.ts` (only the three fixed bar lists needed the joined request)
- Modify: `frontend/src/app/stores/analytics.store.ts`, `analytics.store.spec.ts`, `analytics.page-memory.spec.ts`
- Modify: `frontend/src/app/workspaces/analytics/analytics.ts`, `analytics.spec.ts`, `analytics.loading.spec.ts`, `tabs/tab-grid.spec.ts`, `frontend/src/app/ui/async-coverage.spec.ts`
- Modify: `scripts/dev/admin_data_layer_timing.py`, `tests/dev/test_admin_data_layer_timing.py`

**Interfaces:**
- Consumes: `sb-result-grid`, `ResultGridRow` (V283-25); `sb-range-plot`, `RangePlotRow` (V283-26); `sb-full-breakdown` (V283-27); `sb-caveat-line` (V283-18); `AnalyticsEdge`, `RangeGroup`, `LikelyRange`, and `GridRow as ResultRow` from `api/models.ts` (V283-13); `store.edge()`, `edgeError()`, `reload('edge')`, `activeFilterCount()`; `gridSpans(root)`.
- Produces: `<sb-edge-pays-tab>` (class `EdgePaysTab`), and in the same file, exported and pure:

```ts
export type GroupKind = 'score' | 'confluence' | 'dow' | 'direction';
export type GroupLabels = (key: string) => { axis: string; full: string };
export const GROUP_LABELS: Record<GroupKind, GroupLabels>;
export function gridRows(grid: AnalyticsEdge['grid']): ResultGridRow[];
export function gridSubline(grid: AnalyticsEdge['grid']): string;
export function rangeNote(range: LikelyRange): string;
export function rangeRows(group: RangeGroup, labels: GroupLabels): RangePlotRow[];
export function missingLine(kind: GroupKind, group: RangeGroup): string | null;
export function rangeMarkNote(body: Pick<AnalyticsEdge, 'groups' | 'ranges_shown'>): string;
```

Look: mockup `1-analytics-tabs.html`, `edgeTab` at lines 200 to 206, view `pays`; `grid2()` 195 to 197; `lolli()` 198 to 199.

- [ ] **Step 1: Gate (B2, B8)**

Run the two commands of V283-27 Step 1; same expected result.

- [ ] **Step 2: Write the failing tests of the pure functions (`edge-pays.spec.ts`)**

```ts
const RANGE: LikelyRange = { lo: 0.02, hi: 0.31, n: 300, excluded: 0, weeks: 21, quality: 'ok' };
const NONE: LikelyRange = { ...RANGE, lo: null, hi: null, quality: 'none' };
const group = (rows: [string, number, number | null, LikelyRange][], missing = 0): RangeGroup =>
  ({ rows: rows.map(([key, n, avg_r, range]) => ({ key, n, avg_r, range })), missing });
const cells = (...n: number[]) => n.map((v) => ({ n: v, avg_r: v >= 20 ? 0.1 : null }));
const GRID: AnalyticsEdge['grid'] = {
  bands: [{ id: 'w2_4', label: '2 to 4 weeks', short: '2–4w' }, { id: 'm2_3', label: '2 to 3 months', short: '2–3m' },
          { id: 'm4_6', label: '4 to 6 months', short: '4–6m' }, { id: 'm7_9', label: '7 to 9 months', short: '7–9m' }],
  rows: [{ strategy: 'RSI', tier: 'WEAK', n: 55, total_r: 4.2, cells: cells(40, 12, 0, 0) }],
  others: { strategy: null, tier: null, n: 30, total_r: -8, cells: cells(22, 5, 1, 0) },
  all: { strategy: null, tier: null, n: 85, total_r: -3.8, cells: cells(62, 17, 1, 0) },
  others_strategies: 21, outside: { short: 3, none: 2 },
};

describe('grid rows (v283 §4)', () => {
  it('closes with the two whole-book rows and passes every total through', () => {
    expect(gridRows(GRID).map((r) => [r.key, r.label, r.tag, r.kind, r.n, r.total])).toEqual([
      ['s:RSI', 'RSI', 'WEAK', 'row', 55, 4.2], ['others', 'All other strategies', null, 'rest', 30, -8],
      ['all', 'All strategies', null, 'all', 85, -3.8]]);
    expect(gridRows(GRID)[0].cells[1]).toEqual({ n: 12, value: null });
    expect(gridRows({ ...GRID, others: null }).map((r) => r.kind)).toEqual(['row', 'all']);
  });

  it('keeps a strategy named like a closing row apart from it', () =>
    expect(new Set(gridRows({ ...GRID, rows: [{ ...GRID.rows[0], strategy: 'all' }] }).map((r) => r.key)).size).toBe(3));

  it('reconciles the counts in words', () => {
    expect(gridSubline(GRID)).toBe('The 1 most traded of 22 strategies. 5 trades fit none of these horizons (3 planned for one week, 2 with no listed horizon): they count in the totals only.');
    expect(gridSubline({ ...GRID, others: null, others_strategies: 0, outside: { short: 0, none: 1 } }))
      .toBe('1 strategy. 1 trade fits none of these horizons (1 with no listed horizon): it counts in the totals only.');
    expect(gridSubline({ ...GRID, others: null, others_strategies: 0, outside: { short: 0, none: 0 } })).toBe('1 strategy.');
  });
});

describe('range rows (v283 §4, §6)', () => {
  it('names each group short for the axis and in full for the tooltip', () => {
    const names = (kind: GroupKind, key: string) => Object.values(GROUP_LABELS[kind](key));
    expect(names('score', '40-49')).toEqual(['40–49', 'Score 40 to 49']);
    expect([names('confluence', '1'), names('confluence', '3')]).toEqual([['1', '1 method'], ['3', '3 methods']]);
    expect(names('dow', 'Wednesday')).toEqual(['Wed', 'Wednesday']);
    expect([names('direction', 'bullish'), names('direction', 'bearish')]).toEqual([['Long', 'Long trades'], ['Short', 'Short trades']]);
  });

  it('says why a range is rough, missing or incomplete', () => {
    expect(rangeNote(RANGE)).toBe('');
    expect(rangeNote({ ...RANGE, excluded: 2 })).toBe('2 trades left out: no entry date or no R.');
    expect(rangeNote({ ...RANGE, weeks: 12, quality: 'rough' })).toBe('Entries from only 12 different weeks.');
    expect(rangeNote({ ...RANGE, weeks: 12, quality: 'rough', excluded: 1 }))
      .toBe('Entries from only 12 different weeks. 1 trade left out: no entry date or no R.');
    expect(rangeNote({ ...NONE, n: 25, weeks: 5 })).toBe('Entries from only 5 weeks; 8 are needed.');
    expect(rangeNote({ ...NONE, n: 12, weeks: 12 })).toBe('12 usable trades; 20 are needed.');
  });

  it('keeps the order and the nulls of the server', () => {
    const rows = rangeRows(group([['30-39', 300, 0.16, RANGE], ['40-49', 12, null, { ...NONE, n: 12 }]]), GROUP_LABELS.score);
    expect(rows.map((r) => [r.key, r.label, r.n, r.value, r.lo, r.quality]))
      .toEqual([['Score 30 to 39', '30–39', 300, 0.16, 0.02, 'ok'], ['Score 40 to 49', '40–49', 12, null, null, 'none']]);
  });

  it('counts what a grouping leaves out, and names the empty side of a one-sided result', () => {
    expect(missingLine('score', group([], 17))).toBe('17 trades have no score and are not shown.');
    expect(missingLine('confluence', group([], 1))).toBe('1 trade has no target methods saved and is not shown.');
    expect(missingLine('dow', group([['Monday', 5, null, NONE]]))).toBeNull();
    expect(missingLine('direction', group([['bullish', 5, null, NONE]]))).toBe('No short trades in this result.');
    expect(missingLine('direction', group([['bearish', 5, null, NONE]]))).toBe('No long trades in this result.');
  });

  it('explains the mark once, with the number of ranges shown', () => {
    const body = (range: LikelyRange, shown: number) => ({
      ranges_shown: shown,
      groups: { score: group([['40-49', 300, 0.1, range]]), confluence: group([]), dow: group([]), direction: group([]) },
    });
    expect(rangeMarkNote(body(RANGE, 24))).toBe(
      'Dot: the average. Bar: its likely range. A bar that crosses zero shows no clear gain or loss; bars that overlap '
      + 'show no clear difference between groups. 24 ranges are shown, and about one in twenty misses by chance alone.');
    expect(rangeMarkNote(body({ ...RANGE, quality: 'rough' }, 1))).toContain('1 range is shown, and about one in twenty');
    expect(rangeMarkNote(body({ ...RANGE, quality: 'rough' }, 1))).toContain('A lighter bar is a rough range, from 8 to 19 weeks of entries.');
    expect(rangeMarkNote(body(NONE, 0))).toBe('Dot: the average. No group has enough trades and weeks for a likely range yet.');
  });
});
```

- [ ] **Step 3: Write the failing tab tests (same file)**

`EDGE` is a full S4 body from `GRID`, four groups with one row each, `ranges_shown` 4, `n` 85. The stub holds
`edge`, `edgeError`, `activeFilterCount`, `reload` and what `sb-full-breakdown` reads (V283-27's stub).

```ts
it('leads with the grid on the page ground, the caveat under it, then four pairs, the note and the breakdown', () => {
  const { el } = render(stub());
  expect(gridSpans(el)).toEqual(['sb-span-12', 'sb-span-12', 'sb-span-6', 'sb-span-6', 'sb-span-6', 'sb-span-6', 'sb-span-12', 'sb-span-12']);
  const children = [...el.querySelector('.panels')!.children];
  expect(children[0].querySelector('sb-result-grid')).not.toBeNull();
  expect(children[0].matches('sb-panel') || children[0].querySelector('sb-panel') !== null).toBe(false);
  expect(children[1].textContent!.trim()).toBe(PERFORMANCE_CAVEAT);
  expect(children[7].matches('sb-full-breakdown')).toBe(true);
  expect([...el.querySelectorAll('sb-panel-header h2')].map((h) => h.textContent!.trim())).toEqual([
    'Where the result came from', 'Did a higher score mean a better trade?', 'Did more methods agreeing on the target help?',
    'Day closed', 'Long and short', 'Full breakdown']);
});

it('says what the score is not, and puts the paper basis in every hint', () => {
  const { el, fixture } = render(stub());
  expect(el.textContent).toContain('The score runs from 0 to 100 and is not a predicted win rate.');
  const hints = fixture.debugElement.queryAll(By.directive(Hint)).map((d) => (d.componentInstance as Hint).text());
  expect(hints).toHaveLength(6);
  expect(hints.filter((t) => !t.includes(PERFORMANCE_CAVEAT))).toEqual([]);
});

it('gives no advice and proves nothing', () => {
  const text = render(stub()).el.textContent!;
  expect(text).not.toMatch(/proven|should|avoid|drop |favou?r|works best/i);
});

it('waits with one skeleton a panel, and retries the edge body only', () => {
  expect(render(stub({ edge: signal(null) })).el.querySelectorAll('.skeleton')).toHaveLength(5);
  TestBed.resetTestingModule();
  const store = stub({ edge: signal(null), edgeError: signal('The admin is not responding.') });
  const { el } = render(store);
  expect(el.querySelectorAll('button.retry')).toHaveLength(5);
  el.querySelector<HTMLButtonElement>('button.retry')!.click();
  expect(store.reload).toHaveBeenCalledExactlyOnceWith('edge');
});

it('keeps the old charts while a refetch has failed', () => {
  const { el } = render(stub({ edgeError: signal('down') }));
  expect(el.querySelectorAll('sb-result-grid, sb-range-plot')).toHaveLength(5);
});

it('an empty result says to widen the filters and draws no zeros', () => {
  const { el } = render(stub({ edge: signal({ ...EDGE, n: 0 }), activeFilterCount: signal(1) }));
  expect(el.querySelector('sb-result-grid, sb-range-plot')).toBeNull();
  expect(el.textContent).toContain('Widen the filters to see more trades.');
});

it('a young book reads as young: counts stay, no range is claimed', () => {
  const thin = { rows: [{ key: '40-49', n: 9, avg_r: null, range: { ...NONE, n: 7, excluded: 2, weeks: 2 } }], missing: 4 };
  const { el } = render(stub({ edge: signal({ ...EDGE, n: 13, ranges_shown: 0, groups: { score: thin, confluence: thin, dow: thin, direction: thin } }) }));
  expect(el.querySelectorAll('sb-range-plot line.range, sb-range-plot circle.dot')).toHaveLength(0);
  expect(el.textContent).toContain('No group has enough trades and weeks for a likely range yet.');
  expect(el.textContent).toContain('4 trades have no score and are not shown.');
});
```

- [ ] **Step 4: Move the pins**

| File | Change |
|---|---|
| `analytics.store.spec.ts` | the `pays` row of the screens table becomes `['by-dimension', 'edge', 'strategies']`; Attribution's tests of the joined request, the heat grid and the three bar lists are deleted or rewritten to the three requests; new: on `pays` `scopeN()` is `edge()?.n` and null before it, never Overview's figure; the breakdown change test keeps its one `dim=` request |
| `analytics.page-memory.spec.ts` | `pays` leaves the loop of 'inside 60 s cost one performance request' (it reads none) |
| `analytics.spec.ts` | element of `edge / pays` is `sb-edge-pays-tab` |
| `analytics.loading.spec.ts` | the `pays` row: `sb-edge-pays-tab`, 6 panels; count `sb-async .skeleton` in place of `sb-async.pending .skeleton` for every row; drop `byHorizonError`, `byDirectionError`, `byDowError`, add `edgeError` to `ERRORS` |
| `tabs/tab-grid.spec.ts` | `GRID_TABS` and the `:host` gap list: `edge-pays` for `attribution`; the first-panel row for `attribution` goes (the lead is not a panel; Step 3 pins it) |
| `ui/async-coverage.spec.ts` | nothing, unless it lists `attribution.ts` after v278: then `tabs/edge-pays.ts` in `FETCHING` |
| `test_admin_data_layer_timing.py` | `TAB_ELEMENTS["pays"] = "edge-pays"`; the test on the waterfall's ever-present total bar becomes the one below |

```python
def test_what_pays_is_ready_only_with_its_grid_and_a_range_plot():
    """Both are drawn from the edge body alone; the tab's headers and the caveat stand before any data."""
    assert t.READY["analytics-pays"] == "sb-edge-pays-tab:has(sb-range-plot svg) sb-result-grid tbody tr"
```

- [ ] **Step 5: Run them to see them fail**

Run the Angular spec command for `workspaces/analytics/tabs/edge-pays`, `stores/analytics.store` and
`workspaces/analytics/analytics`, and `python scripts/dev/testrun.py file tests/dev/test_admin_data_layer_timing.py`.
Expected: FAIL (no `./edge-pays`; `pays` still asks for five bodies; the old selector).

- [ ] **Step 6: Implement**

- **`edge-pays.ts`:** `<div class="panels sb-grid-12">` with the eight children of Step 3: `<section class="lead sb-span-12">`, `<sb-caveat-line class="sb-span-12">`, four `<sb-panel class="sb-span-6">`, `<p class="note sb-prose sb-span-12">` with `rangeMarkNote`, `<sb-full-breakdown class="sb-span-12">`. The four range panels are one `@for` over a table of `{ kind, title, sub, unitLabel, hint }`; unit `Average R`.
- Panel texts: titles as in Step 3. Sub-lines: grid `Average R by strategy and planned time horizon.` followed by `gridSubline`; score `Average R by quality score. The score runs from 0 to 100 and is not a predicted win rate.`; target methods `Average R by how many methods placed the target.`; day `Average R by the weekday the trade closed.`; direction `Average R by direction.` Under each plot, `missingLine` when there is one (what is missing, by kind: `score`, `target methods saved`, `closing day`, `direction`).
- One computed `edgeAsync` from `asyncInputs` over `store.edge` / `edgeError` feeds the five `sb-async` (`shape="panel"`), empty when `n` is 0, with the same empty copy as `tabs/tickers.ts`. The note is drawn only with a body of `n` above 0.
- Hints: what the panel groups, that averages and ranges need 20 usable trades, that the range is a 95% range which keeps trades of one entry week together, then `PERFORMANCE_CAVEAT`. The direction panel keeps both sides' order; a missing side is said, never drawn as zero.
- `gridRows` keys: `s:<strategy>` for a strategy, `others` and `all` for the closing rows, so `track` stays unique whatever a strategy is called.
- **`analytics.store.ts`:** `pays` loads `edge` first (its resolver waits on it: `resolveOne(api.analyticsEdge(s()), 'edge', 'edgeError', rest)`), then `byDimension` by `api.analyticsByDimension(store.breakdown(), s())` and `strategies`. `strategies` stays on purpose: the filter bar's strategy list reads it. Remove `byHorizon`, `byDirection`, `byDow` with their errors and `PanelKey` entries, and the imports of `analytics-breakdowns`. `heatGrid` stays in the state, unread and never loaded, until V283-36. `scopeN` and `asOf` on `pays`: `edge()?.n ?? null` and `byDimension()?.as_of ?? null`.
- **`analytics.ts`:** `<sb-edge-pays-tab />` for the screen `pays`; the import follows. **`admin_data_layer_timing.py`:** the `READY` selector of Step 4.
- SCSS: `:host { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--section-gap); }`; `.lead { min-width: 0; }` without background, border or padding; `.sub` and `.note` in `var(--text-muted)` at `var(--text-table)`.

- [ ] **Step 7: Run the touched specs, the type check and the proof**

Run the Step 5 commands plus `stores/analytics.page-memory`, `workspaces/analytics/analytics.loading`,
`workspaces/analytics/analytics.memory`, `workspaces/analytics/analytics.swap`, `workspaces/analytics/tabs/tab-grid`,
`ui/async-coverage`, `ui/headings`, `ui/title-usage`, then
`frontend/node_modules/.bin/tsc -p frontend/tsconfig.spec.json --noEmit`. Expected: PASS and no output.
`git grep -nE "analytics-breakdowns|AttributionTab|sb-attribution-tab|byHorizon\b.*Error|byDowError" -- frontend/src scripts tests` prints nothing from Analytics (Reports has its own `attribution-tab`).

- [ ] **Step 8: Look at it in the browser**

With the local instance of V283-1 rebuilt (`npm --prefix frontend run build`, `python admin_ui.py`), for `desk` and `navy`:
`node frontend/scripts/layout-audit.mjs --only /insights/analytics --widths 390,640,768,1023,1024,1440 --theme <theme>`.
Expected: exit 0. Look at `?tab=edge` at 390: short band headers, total R under each name, no sideways scroll, every
second score label at most; at 1440: the grid without a box, two pairs side by side.

- [ ] **Step 9: Commit**

```bash
git add -A frontend/src/app/workspaces/analytics frontend/src/app/stores frontend/src/app/ui/async-coverage.spec.ts
git add scripts/dev/admin_data_layer_timing.py tests/dev/test_admin_data_layer_timing.py
git commit -m "feat(analytics): Edge, What pays: result grid and likely ranges replace Attribution (v283)"
```

### Task V283-29: Edge, Still working?

**Model:** sonnet — two opt-in inputs on a shared chart and one composed tab; the two all-time tables move over unchanged.

**Files:**
- Create: `frontend/src/app/workspaces/analytics/tabs/edge-still.ts`, `edge-still.component.scss`, `edge-still.spec.ts`
- Create: `frontend/src/app/workspaces/analytics/tabs/rolling-text.ts`, `rolling-text.spec.ts`
- Modify: `frontend/src/app/ui/line-chart.ts`, `line-chart.component.scss`, `line-chart.spec.ts` (`wash`, `focusable`; not in the ledger row, name it in the report)
- Modify: `frontend/src/app/ui/small-multiples.ts`, `small-multiples.component.scss`, `small-multiples.spec.ts` (`tag`, `total`, `focusable`)
- Delete: `frontend/src/app/workspaces/analytics/tabs/edge.ts`, `edge.component.scss`, `edge.spec.ts`
- Modify: `frontend/src/app/stores/analytics.store.ts`, `analytics.store.spec.ts`, `analytics.page-memory.spec.ts`
- Modify: `frontend/src/app/workspaces/analytics/analytics.ts`, `analytics.spec.ts`, `analytics.loading.spec.ts`, `tabs/tab-grid.spec.ts`
- Modify: `scripts/dev/admin_data_layer_timing.py`, `tests/dev/test_admin_data_layer_timing.py`

**Interfaces:**
- Consumes: `AnalyticsTrend`, `RollingSeries`, `StrategyTrend` (V283-13); `store.trend()`, `trendError()`, `reload('trend')` (V283-15); `stepMark` (V283-18), `sb-caveat-line`; `rLabel`, `rateLabel` from `./full-breakdown` (V283-27); `store.liveLossWatch()`, `liveLossCounts()`, `drift()`, which read `calibration`.
- Produces:

```ts
// tabs/rolling-text.ts, pure; V283-43 reuses both
export function rollingSubline(series: RollingSeries): string;
export function latestLine(series: RollingSeries, format: (v: number) => string): string | null;
// ui/line-chart.ts, both false by default: today's DOM does not change
readonly wash = input(false);        // one series: --pos area above zero, --neg below, ink line, zero always on the axis
readonly focusable = input(false);   // one tab stop; arrow keys, Home and End walk the dates
export function washAreas(points: readonly { x: number; y: number }[], zeroY: number): { above: string; below: string };
// ui/small-multiples.ts
export interface MultiplePane { title: string; series: LineChartSeries[]; n?: number; tag?: string | null; total?: string }
readonly focusable = input(false);   // passed on to every pane
// <sb-edge-still-tab>, class EdgeStillTab
```

`sb-line-chart` and not `sb-time-series` carries the wash: it already draws its unit in words, round ticks, both end
dates and a readout, and its SVG can be tested. `sb-time-series` is a canvas with none of these. V283-43 uses the same
inputs on Overview.

Look: mockup `1-analytics-tabs.html`, `edgeTab` at lines 200 to 206, view `still`, and `wash()` at lines 160 to 164.

- [ ] **Step 1: Gate (B2, B8)**

Run the two commands of V283-27 Step 1; same expected result.

- [ ] **Step 2: Write the failing text tests (`rolling-text.spec.ts`)**

```ts
const series = (needed: number, points: RollingSeries['points'] = []): RollingSeries => ({ window: 100, needed, points });

it('says how many more trades the line needs, and nothing about a trend before it exists', () => {
  expect(rollingSubline(series(37))).toBe('37 more trades are needed: the line starts at trade 100.');
  expect(rollingSubline(series(1))).toBe('1 more trade is needed: the line starts at trade 100.');
  expect(latestLine(series(37), rLabel)).toBeNull();
});

it('warns that chance alone moves the line, and reads out the last point', () => {
  const drawn = series(0, [{ date: '2026-12-29', value: 0.1 }, { date: '2026-12-30', value: -0.12 }]);
  expect(rollingSubline(drawn)).toBe('Swings of this size also happen by chance.');
  expect(latestLine(drawn, rLabel)).toBe(`Last point: −0.12R on ${date('2026-12-30')}.`);
});
```

- [ ] **Step 3: Write the failing chart tests**

`line-chart.spec.ts`:

```ts
describe('washAreas (v283 §2, §4)', () => {
  it('cuts the area where the line crosses zero', () => {
    const want = { above: 'M 0 20 L 0 10 L 5 20 Z', below: 'M 5 20 L 10 30 L 10 20 Z' };
    expect(washAreas([{ x: 0, y: 10 }, { x: 10, y: 30 }], 20)).toEqual(want);
    expect(washAreas([{ x: 0, y: 10 }, { x: 5, y: 20 }, { x: 10, y: 30 }], 20)).toEqual(want);
  });
  it('leaves the other side empty, and draws nothing from one point', () => {
    expect(washAreas([{ x: 0, y: 10 }, { x: 10, y: 5 }], 20)).toEqual({ above: 'M 0 20 L 0 10 L 10 5 L 10 20 Z', below: '' });
    expect(washAreas([{ x: 0, y: 10 }], 20)).toEqual({ above: '', below: '' });
  });
});

describe('LineChart wash and focus (v283)', () => {
  const ONE = [{ name: 'Average R', points: [{ date: '2026-10-01', value: 0.3 }, { date: '2026-10-02', value: 0.2 }] }];
  const mount = (over: Record<string, unknown> = {}) => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    const f = TestBed.createComponent(LineChart);
    for (const [k, v] of Object.entries({ series: ONE, unit: 'Average R', ...over })) f.componentRef.setInput(k, v);
    f.detectChanges();
    const svg = (f.nativeElement as HTMLElement).querySelector('svg')!;
    const send = (event: Event) => { svg.dispatchEvent(event); f.detectChanges(); };
    return { el: f.nativeElement as HTMLElement, svg, send };
  };

  it('is off by default: no area, no tab stop', () => {
    const { el, svg } = mount();
    expect(el.querySelector('path.wash')).toBeNull();
    expect(svg.hasAttribute('tabindex')).toBe(false);
  });

  it('keeps zero on the axis even when every value is above it', () => {
    const { el } = mount({ wash: true });
    expect(el.querySelector('line.zero')).not.toBeNull();
    expect([...el.querySelectorAll('path.wash')].map((p) => p.getAttribute('data-side'))).toEqual(['above']);
    expect([...el.querySelectorAll('text.tick.y')].map((t) => t.textContent!.trim())[0]).toBe('0.00');
  });

  it('reads every date out with the keyboard', () => {
    const { el, svg, send } = mount({ focusable: true });
    const tip = () => el.querySelector('[role="status"]')?.textContent ?? '';
    expect(svg.getAttribute('tabindex')).toBe('0');
    send(new FocusEvent('focus'));
    expect(tip()).toContain('Average R: 0.20');           // the newest point first
    send(new KeyboardEvent('keydown', { key: 'ArrowLeft', bubbles: true }));
    expect(tip()).toContain('Average R: 0.30');
    send(new FocusEvent('blur'));
    expect(tip()).toBe('');
  });
});
```

`small-multiples.spec.ts`: one pane `{ title: 'RSI', tag: 'WEAK', total: '+4.20R', n: 12, series }` shows `WEAK`, `+4.20R`
and `N=12` in its `figcaption`; a pane without the two new fields has the same `figcaption` children as today (title
and N only); `focusable` gives each pane's SVG `tabindex="0"`, and by default none has it.

- [ ] **Step 4: Write the failing tab tests (`edge-still.spec.ts`)**

Move the two table tests, the empty-state test, `LOSS_ROW` and `DRIFT_ROW` from `edge.spec.ts` unchanged except for the
component and the count line; delete the decile, rolling and breakpoint tests with the file.

```ts
const points = (...v: number[]) => v.map((value, i) => ({ date: `2026-10-0${i + 1}`, value }));
const TREND: AnalyticsTrend = {
  rolling_exp: { window: 100, needed: 0, points: points(0.1, -0.05) },
  rolling_wr: { window: 100, needed: 0, points: points(52, 54) },
  strategies: [{ strategy: 'RSI', tier: 'WEAK', n: 210, total_r: 4.2, cum: [['2026-07-06', -0.8], ['2026-07-09', 4.2]] },
               { strategy: 'MACD', tier: null, n: 150, total_r: -3, cum: [['2026-07-06', -3]] }],
  scope: {} as never, n: 400,
};

it('reads average R before win rate, each title with its own window, then the caveat, the strategies and the two tables', () => {
  const { el } = render(stub());
  expect([...el.querySelectorAll('sb-panel-header h2')].map((h) => h.textContent!.trim())).toEqual([
    'Average R over the last 100 closed trades', 'Win rate over the last 100 trades that won or lost',
    'The six most traded strategies', 'Live loss watch', 'Win-rate drift']);
  expect(gridSpans(el)).toEqual(['sb-span-6', 'sb-span-6', 'sb-span-12', 'sb-span-12', 'sb-span-12', 'sb-span-12']);
  expect(el.querySelector('.panels')!.children[2].textContent!.trim()).toBe(PERFORMANCE_CAVEAT);
});

it('washes the average around zero, and gives the win rate no green or red', () => {
  const { el } = render(stub());
  const [avg, rate] = [...el.querySelectorAll('.panels > sb-panel sb-line-chart')];
  expect(avg.querySelectorAll('path.wash')).toHaveLength(2);
  expect(rate.querySelector('path.wash')).toBeNull();
  expect([...el.querySelectorAll('sb-line-chart text.unit')].map((t) => t.textContent!.trim()))
    .toEqual(['Average R', 'Trades won (%)', 'Running total (R)', 'Running total (R)']);
  expect(el.textContent).toContain('Swings of this size also happen by chance.');
  expect(el.textContent).toContain('Last point: −0.05R');
  expect(el.textContent).toContain('Last point: 54.0%');
});

it('draws no line before the 100th trade, and says how many are missing for each series', () => {
  const { el } = render(stub({ trend: signal({ ...TREND, n: 90,
    rolling_exp: { window: 100, needed: 10, points: [] }, rolling_wr: { window: 100, needed: 23, points: [] } }) }));
  expect(el.querySelectorAll('.panels > sb-panel sb-line-chart')).toHaveLength(2);      // the two strategy panes only
  expect(el.textContent).toContain('10 more trades are needed: the line starts at trade 100.');
  expect(el.textContent).toContain('23 more trades are needed: the line starts at trade 100.');
  expect(el.textContent).not.toContain('No data to chart');
  expect(el.textContent).not.toContain('Swings of this size');
});

it('shows each strategy with its tier, its total and its trades on one scale', () => {
  const { el } = render(stub());
  const heads = [...el.querySelectorAll('sb-small-multiples figcaption')].map((f) => f.textContent!);
  expect(heads[0]).toMatch(/RSI.*WEAK.*\+4\.20R.*N=210/);
  expect(heads[1]).toMatch(/MACD.*−3\.00R.*N=150/);
  expect(el.textContent).toContain('One shared scale, so the lines compare by height.');
});

it('fails and retries the trend alone; the all-time tables stay', () => {
  const store = stub({ trend: signal(null), trendError: signal('The admin is not responding.') });
  const { el } = render(store);
  expect(el.querySelectorAll('button.retry')).toHaveLength(3);
  el.querySelector<HTMLButtonElement>('button.retry')!.click();
  expect(store.reload).toHaveBeenCalledExactlyOnceWith('trend');
  expect(el.querySelectorAll('sb-data-table')).toHaveLength(2);
});

it('tells filters that match nothing from a short history', () => {
  const { el } = render(stub({ trend: signal({ ...TREND, n: 0, strategies: [] }), activeFilterCount: signal(1) }));
  expect(el.textContent).toContain('Widen the filters to see more trades.');
  expect(el.textContent).not.toContain('more trades are needed');
});
```

- [ ] **Step 5: Move the pins**

| File | Change |
|---|---|
| `analytics.store.spec.ts` | the `still` row becomes `['calibration', 'strategies', 'trend']`; `allTimePanelCount()` on `edge / still` is 2, pipeline 4, every other screen 0 (check `pays` too); `scopeN()` on `still` is `trend()?.n`, null before it |
| `analytics.page-memory.spec.ts` | `still` reads no performance any more: the loop keeps `['execution', 'exits']`, and the two tests that open `still` to force a read open `exits` |
| `analytics.spec.ts` | element of `edge / still` is `sb-edge-still-tab` |
| `analytics.loading.spec.ts` | the `still` row: `sb-edge-still-tab`, 3 panels; `trendError` in `ERRORS` |
| `tabs/tab-grid.spec.ts` | `edge-still` for `edge` in `GRID_TABS`; the first-panel row is `['edge-still', 'Average R over the last 100 closed trades']`; 'Edge opens on a line chart' reads `edge-still` |
| `test_admin_data_layer_timing.py` | `TAB_ELEMENTS["still"] = "edge-still"`, and `READY["analytics-still"]` is `"sb-edge-still-tab:has(sb-small-multiples figure) sb-data-table"` |

The ready selector does not wait for a rolling line: a book under 100 trades never draws one.

- [ ] **Step 6: Run them to see them fail**

Run the Angular spec command for `workspaces/analytics/tabs/rolling-text`, `workspaces/analytics/tabs/edge-still`,
`ui/line-chart`, `ui/small-multiples` and `stores/analytics.store`, and
`python scripts/dev/testrun.py file tests/dev/test_admin_data_layer_timing.py`.
Expected: FAIL (missing files, unknown inputs, the old requests and selector).

- [ ] **Step 7: Implement**

- **`line-chart.ts`:** with `wash`, the auto domain includes 0, the zero line is drawn, and the first series gets two `<path class="wash" [attr.data-side]>` under its line (left out when empty), points without a value skipped; fills `color-mix(in oklab, var(--pos) 24%, transparent)` and the same with `--neg`; a lone series without a colour is `themedToken('--text')`. `washAreas` rounds to two decimals and interpolates x at each crossing. With `focusable`: `tabindex="0"`, `focus` picks the newest date unless one is picked, `keydown` goes through `stepMark` over the sorted dates (`preventDefault()` only when handled), `blur` clears, and the readout has `role="status"`.
- **`small-multiples.ts`:** the `figcaption` gains `.tag` after the title and `.total.num` before N, each only when set; `flex-wrap: wrap` and a gap so that a long name wraps instead of pushing N out.
- **`rolling-text.ts`:** the two functions of Step 2; `latestLine` uses `date` from `ui/format.ts`.
- **`edge-still.ts`** (`sb-edge-still-tab`): `<div class="panels sb-grid-12">` with the children of Step 4. The first three panels read one `asyncInputs` over `store.trend` / `trendError`, each in its own `sb-async`, empty when `n` is 0 with the copy of `tabs/tickers.ts`; no chart without points, only the sub-line. Average R: `wash`, `focusable`, format `rLabel`. Win rate: `focusable`, format `rateLabel`, series colour `--text`, no reference line. Strategies: sub-line "Running total in R by closing day. One shared scale, so the lines compare by height.", `focusable`, `unit="Running total (R)"`, total by `` `${signed(total_r, 2)}R` `` (left out when null). Hints end with `PERFORMANCE_CAVEAT`; the win rate's says that a win rate alone does not show whether trades paid.
- Live loss watch and Win-rate drift: move both panels, their notes, hints, columns and empty states from `edge.ts` character for character.
- **`analytics.store.ts`:** `still` resolves on `trend` and loads `calibration` (both tables) and `strategies` (the filter bar's list) beside it; performance goes. `allTimePanelCount`: `still` 2. `asOf` on `still` is null.
- **`analytics.ts`:** the element for `still`. **`admin_data_layer_timing.py`:** the selector of Step 5.

- [ ] **Step 8: Run the touched specs, the type check and the proof**

Run the Step 6 commands plus every spec named in Step 5, `workspaces/analytics/tabs/benchmark`,
`workspaces/analytics/tabs/partials` (both draw `sb-line-chart`), `workspaces/gallery/gallery`, `ui/svg-colour`, `ui/type-gates`
and `ui/title-usage`, then `frontend/node_modules/.bin/tsc -p frontend/tsconfig.spec.json --noEmit`.
Expected: PASS and no output.
`git grep -nE "EdgeTab|sb-edge-tab|\.deciles|cumulative" -- frontend/src/app/workspaces scripts` prints no reader of the deciles or the per-trade running totals (V283-36 and V283-37 remove them).

- [ ] **Step 9: Look at it in the browser**

As V283-28 Step 8, on `?tab=edge&view=still`, both themes. Expected: exit 0; at 390 average R comes before win rate and
each strategy pane keeps its tier and total on screen; at 1440 the pair shares a row.

- [ ] **Step 10: Commit**

```bash
git add frontend/src/app/ui/line-chart.ts frontend/src/app/ui/line-chart.component.scss frontend/src/app/ui/line-chart.spec.ts frontend/src/app/ui/small-multiples.ts frontend/src/app/ui/small-multiples.component.scss frontend/src/app/ui/small-multiples.spec.ts
git commit -m "feat(ui): line chart wash around zero and keyboard reading, tiers on small multiples (v283)"
git add -A frontend/src/app/workspaces/analytics frontend/src/app/stores scripts/dev/admin_data_layer_timing.py tests/dev/test_admin_data_layer_timing.py
git commit -m "feat(analytics): Edge, Still working?: 100-trade series and six running totals (v283)"
```
