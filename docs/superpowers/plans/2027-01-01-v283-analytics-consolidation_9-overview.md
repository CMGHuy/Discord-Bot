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

