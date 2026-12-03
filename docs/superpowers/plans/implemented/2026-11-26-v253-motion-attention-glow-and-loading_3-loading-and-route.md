# v253 Part 3 — `shape` required at every call site, refresh in place with the price-time chip, the route bar and view transitions

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-26-v253-motion-attention-glow-and-loading-design.md](../../specs/implemented/2026-11-26-v253-motion-attention-glow-and-loading-design.md)
**Index:** [2026-11-26-v253-motion-attention-glow-and-loading_0-index.md](2026-11-26-v253-motion-attention-glow-and-loading_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and the `## Handoff` decisions all live there and bind every task below.

Tasks V253-8..V253-10. Run strictly in id order, after Part 2 (V253-7 merged:
`sb-load-bar`, `SkeletonSize`, `skeletonSize()`, `Async.size`, the shimmer).
Every path below is the **post-v252** form: `frontend/src/styles/_motion.scss`,
component styles in sibling `<base>.component.scss` (`shell.css` is
`shell/shell.component.scss`), component style text read in specs through
`componentCss('app/…/x.ts')` and `ruleBody(css, selector)`
(`ui/testing/component-css.ts`, compiled by Sass), partials read as raw text
with `readFileSync(join(process.cwd(), 'src/styles/…'))`. A component that
uses a breakpoint mixin starts with `@use 'sb' as *;` (`phone` is
`@media (max-width: 639px)`). Pre-v252 line numbers quoted below are hints:
re-find them with `git grep -n`. Frontend specs run with
`node frontend/scripts/ng-test.mjs frontend --include <spec>` (the
`--include` path is relative to `frontend/`). No task runs the full suite or
the whole frontend run; CI does.

Browser checks reuse the persistent Playwright profile that
`node frontend/scripts/browse.mjs login --base <local>` signs into (Part 2,
V253-5b); `<local>` is a local instance built from `.env`. No script holds,
prints or passes a credential.

# Phase 5 — Loading at every call site

### Task V253-8: `shape` required at all 23 call sites; `skeletonRows`/`skeletonCols` replaced by `size`; coverage gate

**Model:** sonnet — a mechanical sweep driven by a given script plus one quote-aware gate; no design judgement left.

**Files:**
- Modify: `frontend/src/app/ui/async.ts` (`shape` required, `skeletonRows`/`skeletonCols` deleted, `sized`, class docstring)
- Modify: `frontend/src/app/ui/async.spec.ts`, `frontend/src/app/ui/async-coverage.spec.ts`
- Modify (call sites, 15 of the 17 files; `workspaces/analytics/tabs/cancels.ts` and `workspaces/guide/guide.ts` already pass `shape="panel"` and need no edit): `frontend/src/app/workspaces/calendar/calendar.ts`, `dashboard/dashboard.ts`, `dashboard/panels/equity-candles.ts`, `dashboard/positions-table.ts`, `gallery/gallery.ts`, `plans/plan-detail.ts`, `reports/reports.ts`, `research/research.ts`, `risk/risk.ts`, `system/logs-tab.ts`, `system/settings-tab.ts`, `trades/trade-detail.ts`, `trades/trades.ts`, `versions/versions.ts`, `watchlist/watchlist.ts` (all under `frontend/src/app/workspaces/`)
- Create (untracked, not committed): `logs/v253/shape-sites.py`

**Interfaces:**
- Consumes: V253-7 — `SkeletonSize`, `skeletonSize(shape, size)`, `Async.size = input<SkeletonSize>({})`, the `sized` computed that still falls back to `skeletonRows()`/`skeletonCols()`.
- Produces: `Async.shape = input.required<SkeletonShape>()`; `skeletonRows`/`skeletonCols` deleted; `sized = computed(() => skeletonSize(this.shape(), this.size()))`; local helper `asyncTags(source: string): string[]` in `async-coverage.spec.ts` (quote-aware, so a `>` inside an attribute value does not end the tag). V253-9 edits the same 15 files and tags.

The brief measured **23** `<sb-async` tags in **17** non-spec files (spec
§3's "26" was wrong, brief C1); 2 already set `shape="panel"`. Each of the
other 21 gets the shape of what its content renders (spec §3, D4) — `tiles`
with `n` for KPI and stat strips, `figure` for charts, `table` (today's
rows/cols) for tables and grids, `panel` otherwise — per **the V253-8 shape
map in the index Handoff**, which the Step 4 script encodes. A required
signal input missing from a template is an AOT compile error, so the build
is the first gate; the source-scan gate below is the second and names the
file. The old G2 pattern `/<sb-async\b[^>]*>/` stops at the `>` in
`trades.ts`'s `[emptyTitle]="store.activeFilterCount() > 0 ? …"`; the new
helper reads quoted values whole, and `(?=[\s/>])` instead of `\b` keeps a
future `<sb-async-foo>` out.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/ui/async-coverage.spec.ts`, below the `ANALYTICS_PANELS`
constant, add:

```ts
/**
 * Every `<sb-async …>` opening tag in a source (v253 §3). Quote-aware: a `>`
 * inside an attribute value (`[emptyTitle]="n > 0 ? … : …"`) does not end the
 * tag, which the old `[^>]*>` pattern got wrong on trades.ts. The lookahead,
 * not `\b`, keeps `<sb-async-anything>` out.
 */
function asyncTags(source: string): string[] {
  return [...source.matchAll(/<sb-async(?=[\s/>])(?:[^>"']|"[^"]*"|'[^']*')*>/g)].map(([tag]) => tag);
}

/** `shape="…"` or `[shape]="…"` as an attribute, not as text in a value. */
const hasShape = (tag: string): boolean => /\s(?:shape|\[shape\])="/.test(tag);
```

Replace the G2 describe's first line inside the loop,
`const uses = [...source.matchAll(/<sb-async\b[^>]*>/gs)].map(([tag]) => tag);`,
with `const uses = asyncTags(source);`, and append at the end of the file:

```ts
describe('asyncTags reads whole opening tags (v253 §3)', () => {
  it('does not stop at a > inside an attribute value', () => {
    const src = `<sb-async [emptyTitle]="n > 0 ? 'a' : 'b'" shape="table"><p>x</p></sb-async>`;
    expect(asyncTags(src)).toEqual([`<sb-async [emptyTitle]="n > 0 ? 'a' : 'b'" shape="table">`]);
  });

  it('finds multi-line and self-closing tags', () => {
    expect(asyncTags('<sb-async\n  shape="panel"\n  [loading]="x()"\n/>')).toHaveLength(1);
    expect(asyncTags('<sb-async shape="figure"></sb-async><sb-async shape="tiles">')).toHaveLength(2);
  });

  it('finds nothing in an empty source or in a longer element name', () => {
    expect(asyncTags('')).toEqual([]);
    expect(asyncTags('<sb-async-demo shape="table"></sb-async-demo>')).toEqual([]);
  });

  it('tells a tag that passes shape from one that does not', () => {
    expect(hasShape('<sb-async shape="tiles">')).toBe(true);
    expect(hasShape('<sb-async\n  [shape]="shape()">')).toBe(true);
    expect(hasShape('<sb-async emptyTitle="Pick a shape">')).toBe(false);
    expect(hasShape('<sb-async [skeletonShape]="x">')).toBe(false);
  });
});

describe('G3: every sb-async names its shape (v253 §3)', () => {
  const all = callSites().flatMap(({ name, source }) => asyncTags(source).map((tag) => ({ name, tag })));

  it('still sees every call site (23 tags in 17 files on 2026-11-27)', () => {
    expect(all.length).toBeGreaterThanOrEqual(23);
    expect(new Set(all.map(({ name }) => name)).size).toBeGreaterThanOrEqual(17);
  });

  it('passes shape on every tag', () => {
    expect(all.filter(({ tag }) => !hasShape(tag)).map(({ name }) => name)).toEqual([]);
  });

  it('sizes the skeleton through size, never the deleted rows and cols inputs', () => {
    expect(all.filter(({ tag }) => /skeleton(?:Rows|Cols)/.test(tag)).map(({ name }) => name)).toEqual([]);
  });
});
```

In `frontend/src/app/ui/async.spec.ts`:

1. In `Host`'s template delete the two lines `[skeletonRows]="3"` and
`[skeletonCols]="cols"`, and V253-7's `[size]="size"` becomes
`[size]="size ?? { rows: 3, cols: cols }"`. In the class, V253-7's
`size: SkeletonSize = {};` becomes `size: SkeletonSize | null = null;`
(keep `cols = 2`, so every older case that patches `cols` still draws
3 × `cols`).

2. In `describe('Async skeleton shapes (v168 #4)')` rename
`it('defaults to the table shape it always had'` to
`it('draws the table shape as rows of cells'` (there is no default any more;
the body is unchanged).

3. In V253-7's `describe('Async first load: top bar and size (v253 §3)')`:
rename `it('sizes a table skeleton from size, over the legacy inputs'` to
`it('sizes a table skeleton from size'`, and replace the whole case
`it('keeps the legacy rows and cols when size leaves them unset', …)` with:

```ts
  it('draws the 6 x 4 default when size names nothing', () => {
    const { el } = render({ loading: true, size: {} });
    const rows = el.querySelectorAll('.skeleton-row');
    expect(rows.length).toBe(6);
    expect(rows[0].querySelectorAll('.skeleton-cell').length).toBe(4);
  });

  it('sizes tiles from size.n alone, whatever rows and cols say', () => {
    const { el } = render({ loading: true, shape: 'tiles', size: { rows: 9, cols: 2, n: 3 } });
    const grid = el.querySelector('.sb-strip-grid') as HTMLElement;
    expect(grid.querySelectorAll('.skeleton-tile').length).toBe(3);
    expect(grid.style.getPropertyValue('--strip-cols')).toBe('3');
  });

  it('requires shape and has no rows or cols input any more (source text)', () => {
    const src = readFileSync(join(process.cwd(), 'src/app/ui/async.ts'), 'utf8');
    expect(src).toContain('readonly shape = input.required<SkeletonShape>();');
    expect(src).not.toMatch(/skeleton(?:Rows|Cols)/);
  });
```

(`readFileSync` and `join` are already imported at the top of the file.)

- [ ] **Step 2: Run the tests to verify they fail**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/async.spec.ts --include src/app/ui/async-coverage.spec.ts
```

Expected: FAIL — G3 `passes shape on every tag` lists the 21 tags without
`shape`, `sizes the skeleton through size` lists the 19 that pass
`[skeletonRows]`/`[skeletonCols]`, and the source-text case finds
`input<SkeletonShape>('table')` and `skeletonRows`. (The 6 x 4 default case
may already pass: with the Host no longer binding the legacy inputs, their
own defaults are 6 and 4.)

- [ ] **Step 3: Implement — `sb-async`**

In `frontend/src/app/ui/async.ts`, class `Async`:

1. Delete `readonly skeletonRows = input(6);` and `readonly skeletonCols = input(4);`.

2. Replace

```ts
  /** The placeholder's outline while loading (v168 §3 #4). */
  readonly shape = input<SkeletonShape>('table');
```

with

```ts
  /** The placeholder's outline while loading (v168 §3 #4). Required since
   *  v253 §3: a call site says what it is loading, so no page inherits a
   *  table skeleton over a chart. */
  readonly shape = input.required<SkeletonShape>();
```

3. Replace V253-7's `size` doc comment and `sized` computed with:

```ts
  /** The skeleton's size (v253 §3): rows and cols for a table, n for tiles.
   *  A key left unset takes the default (6 rows of 4 cells, 4 tiles). */
  readonly size = input<SkeletonSize>({});

  protected readonly sized = computed(() => skeletonSize(this.shape(), this.size()));
```

4. In the class docstring, replace the sentence that begins
`` `shape` picks the outline (a table by default, a panel, a single figure, or a row of stat tiles)``
up to its full stop with:
`` `shape` (required, v253 §3) picks the outline — a table, a panel, a
single figure or a row of stat tiles — and `size` its rows and cols or its
tile count.``

Then `git grep -n "skeletonRows\|skeletonCols" -- frontend/src ':!*.spec.ts'`
prints only the 19 call-site lines Step 4 rewrites.

- [ ] **Step 4: Implement — the call sites**

Create the untracked `logs/v253/shape-sites.py`. It replaces each adjacent
`[skeletonRows]`/`[skeletonCols]` pair, in file order, with that site's
entry from the shape map, refuses a file whose pair count differs from the
map, keeps line endings, and also adds `shape` to the two tags that never
load:

```python
# logs/v253/shape-sites.py -- untracked; run from the repo root
import pathlib
import re

ROOT = pathlib.Path('frontend/src/app/workspaces')
PAIR = re.compile(r'\[skeletonRows\]="\d+"\s+\[skeletonCols\]="\d+"')
T = lambda r, c: f'shape="table" [size]="{{ rows: {r}, cols: {c} }}"'
P = lambda r: f'shape="panel" [size]="{{ rows: {r} }}"'
N = lambda n: f'shape="tiles" [size]="{{ n: {n} }}"'
MAP = {  # file -> one entry per pair, in file order (the V253-8 shape map)
    'calendar/calendar.ts': [T(6, 7)],
    'dashboard/dashboard.ts': [N(6), T(4, 3), T(4, 2)],
    'dashboard/panels/equity-candles.ts': ['shape="figure"'],
    'dashboard/positions-table.ts': [T(3, 5)],
    'gallery/gallery.ts': [P(3)],
    'plans/plan-detail.ts': [P(3)],
    'reports/reports.ts': [P(8)],
    'research/research.ts': [T(10, 6)],
    'risk/risk.ts': [P(6), N(5)],
    'system/logs-tab.ts': [P(15)],
    'system/settings-tab.ts': [P(10)],
    'trades/trade-detail.ts': [P(3)],
    'trades/trades.ts': [T(12, 8)],
    'versions/versions.ts': [P(8)],
    'watchlist/watchlist.ts': [T(10, 4), T(5, 7)],
}
NEVER_LOADS = {  # file -> (anchor attribute, shape line added after it)
    'gallery/gallery.ts': ('emptyTitle="unused"', 'shape="panel"'),
    'research/research.ts': ('emptyTitle="No strategy has a registry entry"', 'shape="table"'),
}
for name, entries in MAP.items():
    path = ROOT / name
    text = path.read_bytes().decode('utf-8')
    found = len(PAIR.findall(text))
    assert found == len(entries), f'{name}: {found} pairs, map has {len(entries)}'
    queue = iter(entries)
    text = PAIR.sub(lambda m: next(queue), text)
    if name in NEVER_LOADS:
        anchor, shape = NEVER_LOADS[name]
        line = next(l for l in text.splitlines(keepends=True) if anchor in l)
        indent = line[: len(line) - len(line.lstrip())]
        eol = '\r\n' if line.endswith('\r\n') else '\n'
        text = text.replace(line, line + indent + shape + eol, 1)
    path.write_bytes(text.encode('utf-8'))
    print(f'{name}: {found}')
```

```bash
python logs/v253/shape-sites.py
grep -rlP "\x08" frontend/src/app logs/v253 || echo "no 0x08"
```

Expected: the 15 files print with their counts (19 pairs), no assertion
fires, and `no 0x08`. Review `git diff -- frontend/src/app/workspaces`
against the shape map. `git grep -n "skeletonRows\|skeletonCols" -- frontend/src` now prints
nothing.

- [ ] **Step 5: Run the tests to verify they pass**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/async.spec.ts --include src/app/ui/async-coverage.spec.ts --include src/app/ui/load-bar.spec.ts --include src/app/workspaces/workspace-consistency.spec.ts
node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/calendar/calendar.spec.ts --include src/app/workspaces/dashboard/dashboard.spec.ts --include src/app/workspaces/dashboard/panels/equity-candles.spec.ts --include src/app/workspaces/dashboard/positions-table.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts --include src/app/workspaces/plans/plan-detail.spec.ts --include src/app/workspaces/reports/reports.spec.ts --include src/app/workspaces/research/research.spec.ts
node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/risk/risk.spec.ts --include src/app/workspaces/system/logs-tab.spec.ts --include src/app/workspaces/system/settings-tab.spec.ts --include src/app/workspaces/trades/trade-detail.spec.ts --include src/app/workspaces/trades/trades.spec.ts --include src/app/workspaces/versions/versions.spec.ts --include src/app/workspaces/watchlist/watchlist.spec.ts --include src/app/workspaces/analytics/tabs/cancels.spec.ts --include src/app/workspaces/guide/guide.spec.ts
npm --prefix frontend run build
```

Expected: PASS, and the AOT build succeeds (it type-checks every template,
so a tag left without `shape` fails it with "Required input 'shape' from
component Async must be specified"; budgets unchanged — this task adds no
CSS).

- [ ] **Step 6: Check the skeletons at three widths**

A cold load of a page shows its skeleton for a moment only; hold it by
delaying the API. Create the untracked `logs/v253/skeleton-probe.mjs`:

```js
// logs/v253/skeleton-probe.mjs -- untracked. Run from the repo root:
//   node logs/v253/skeleton-probe.mjs <base> <out dir> <path>...
import { mkdirSync } from 'node:fs';
import { createRequire } from 'node:module';
import { homedir } from 'node:os';
import { join } from 'node:path';

const { chromium } = createRequire(join(process.cwd(), 'frontend/package.json'))('playwright');
const [base, out, ...paths] = process.argv.slice(2);
mkdirSync(out, { recursive: true });
const PROFILE = join(process.env.LOCALAPPDATA ?? join(homedir(), '.cache'), 'swingbot-playwright', 'profile');
const context = await chromium.launchPersistentContext(PROFILE, { headless: true });
const page = context.pages()[0] ?? (await context.newPage());
await page.route('**/api/v1/**', async (route) => { await new Promise((r) => setTimeout(r, 4000)); await route.continue(); });
for (const width of [390, 820, 1440]) {
  await page.setViewportSize({ width, height: 900 });
  for (const path of paths) {
    await page.goto(`${base}${path}`, { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(1200);
    const shapes = await page.evaluate(() => [...document.querySelectorAll('sb-async .skeleton')].map((s) => s.className));
    const sideways = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
    const name = path.replace(/\W+/g, '_');
    await page.screenshot({ path: join(out, `${name}-${width}.png`) });
    console.log(`${path} @${width} sideways=${sideways} skeletons=${JSON.stringify(shapes)}`);
  }
}
await context.close();
```

```bash
node logs/v253/skeleton-probe.mjs <local> logs/v253/shots-8 /app/dashboard /app/trades /app/risk /app/calendar /app/watchlist > logs/v253/skeleton-8.txt
```

Expected in `logs/v253/skeleton-8.txt`: every line `sideways=false`, each
page's skeleton classes match the shape map (dashboard `shape-tiles` and
`shape-table`, risk `shape-panel` and `shape-tiles`, …), and the screenshots show the 3px top bar over each skeleton with the map's size and roughly the
outline of the content that replaces it. A route that redirects to the login page
means the profile's session expired: sign in again with `browse.mjs login`.

- [ ] **Step 7: Commit**

Call sites first: they compile against V253-7's `Async` (where `shape` is
still optional and `size` exists), so each commit is green on its own.

```bash
git add frontend/src/app/workspaces/calendar/calendar.ts frontend/src/app/workspaces/dashboard/dashboard.ts frontend/src/app/workspaces/dashboard/panels/equity-candles.ts frontend/src/app/workspaces/dashboard/positions-table.ts frontend/src/app/workspaces/gallery/gallery.ts frontend/src/app/workspaces/plans/plan-detail.ts frontend/src/app/workspaces/reports/reports.ts frontend/src/app/workspaces/research/research.ts frontend/src/app/workspaces/risk/risk.ts frontend/src/app/workspaces/system/logs-tab.ts frontend/src/app/workspaces/system/settings-tab.ts frontend/src/app/workspaces/trades/trade-detail.ts frontend/src/app/workspaces/trades/trades.ts frontend/src/app/workspaces/versions/versions.ts frontend/src/app/workspaces/watchlist/watchlist.ts
git commit -m "refactor(ui): every sb-async call site names its shape and size (V253-8)"
git add frontend/src/app/ui/async.ts frontend/src/app/ui/async.spec.ts frontend/src/app/ui/async-coverage.spec.ts
git commit -m "feat(ui): sb-async shape is required; size replaces skeletonRows/Cols; G3 gate (V253-8)"
```

### Task V253-9: Refresh in place and error after data — `refreshing`, `stale`, the price-time `asOf` chip, the Retry bar

**Model:** sonnet — given code for one component and its pure mapper, then a scripted sweep.

**Files:**
- Modify: `frontend/src/app/ui/async.ts`, `frontend/src/app/ui/async.component.scss`, `frontend/src/app/ui/async.spec.ts`, `frontend/src/app/ui/async-coverage.spec.ts` (G4)
- Modify: the 15 workspace files binding `staleAsOf` (Step 4)
- Modify: `frontend/src/app/workspaces/gallery/gallery.ts` (two demo states) + `gallery.spec.ts`, `frontend/src/app/workspaces/dashboard/positions-table.spec.ts`, `frontend/src/app/workspaces/workspace-consistency.spec.ts` (freshness-marker regex)

**Interfaces:**
- Consumes: V253-7 `LoadBar`; V253-8 required `shape` and `asyncTags()` (`async-coverage.spec.ts`).
- Produces: the ledger's `AsyncInputs`, `asyncInputs(source, { isEmpty, priceTime? })`, `priceClock`, `Async.refreshing`/`stale`/`asOf` (code in Step 3); `.refresh-chip`, `.retry-bar`. V253-14 reads `async().stale`.

Design: spec §3, Handoffs 1, 17, 19 and the V253-9 note.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/ui/async.spec.ts`:

1. Import `priceClock` from `./async` alongside the existing names.
2. In `Host`'s template replace `[staleAsOf]="staleAsOf"` with
`[refreshing]="refreshing" [stale]="stale" [asOf]="asOf"`; in the class
replace `staleAsOf: string | null = null;` with
`refreshing = false;`, `stale = false;`, `asOf: string | null = null;`.
3. Delete the case `it('dims the content and names the time when the data is stale', …)`.
4. Replace from `const at = () => new Date('2026-08-23T15:42:00');` through
the case `reports empty only once data has actually arrived` with:

```ts
describe('asyncInputs', () => {
  const src = (data: unknown, loading: boolean, error: string | null) =>
    ({ data: () => data as never, loading: () => loading, error: () => error });
  const opts = { isEmpty: (d: unknown[]) => d.length === 0 };
  const pricedAt = new Date(2026, 7, 23, 9, 5, 7).toISOString();
  const priced = { ...opts, priceTime: () => pricedAt };
  const none = { loading: false, error: null, empty: false, refreshing: false, stale: false, asOf: null };

  it('reports a first-load failure as an error, a refetch failure as stale', () => {
    expect(asyncInputs(src(null, false, 'boom'), opts)).toEqual({ ...none, error: 'boom' });
    expect(asyncInputs(src([1], false, 'boom'), opts)).toEqual({ ...none, stale: true });
  });

  it('reports loading while nothing is shown, refreshing once something is', () => {
    expect(asyncInputs(src(null, true, null), opts)).toEqual({ ...none, loading: true });
    // A background refresh must not blank a screen the reader is reading.
    expect(asyncInputs(src([1], true, null), opts)).toEqual({ ...none, refreshing: true });
    expect(asyncInputs(src([1], true, 'boom'), opts)).toEqual({ ...none, refreshing: true, stale: true });
  });

  it('reports empty only once data has actually arrived', () => {
    expect(asyncInputs(src(null, false, null), opts).empty).toBe(false);
    expect(asyncInputs(src([], false, null), opts).empty).toBe(true);
  });

  it('names the payload price time; none without priceTime, a null one or data', () => {
    expect(asyncInputs(src([1], true, null), priced).asOf).toBe('09:05:07');
    expect(asyncInputs(src([1], false, 'boom'), priced).asOf).toBe('09:05:07');
    expect(asyncInputs(src([1], true, null), opts).asOf).toBeNull();
    expect(asyncInputs(src([1], true, null), { ...opts, priceTime: () => null }).asOf).toBeNull();
    let asked = false;
    asyncInputs(src(null, true, null), { ...opts, priceTime: () => { asked = true; return pricedAt; } });
    expect(asked).toBe(false);
  });
});

describe('priceClock (v253 §3)', () => {
  it('reads an ISO instant as local zero-padded HH:MM:SS; null for null, empty, junk', () => {
    expect(priceClock(new Date(2026, 0, 2, 3, 4, 5).toISOString())).toBe('03:04:05');
    expect(priceClock(new Date(2026, 10, 27, 23, 59, 59).toISOString())).toBe('23:59:59');
    for (const bad of [null, '', 'not a time']) expect(priceClock(bad)).toBeNull();
  });
});

describe('Async refresh in place (v253 §3)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));
  const chip = (el: HTMLElement) => el.querySelector('.refresh-chip');
  const text = (el: HTMLElement) => el.querySelector('.refresh-chip .refresh-text')?.textContent?.trim();
  const spin = (el: HTMLElement) => el.querySelector('.refresh-chip sb-spinner');

  it('keeps the data and shows a hidden 12px spinner with the price time while refreshing', () => {
    const { el } = render({ refreshing: true, asOf: '14:32:05' });
    expect(el.querySelector('.content')).not.toBeNull();
    expect(el.querySelector('.skeleton, sb-load-bar, .retry-bar')).toBeNull();
    expect(text(el)).toBe('as of 14:32:05');
    expect(chip(el)!.classList.contains('stale')).toBe(false);
    expect(spin(el)!.getAttribute('aria-hidden')).toBe('true');
    expect(el.querySelector('sb-async')!.getAttribute('aria-busy')).toBe('true');
  });

  it('reads "updating" / "not updated" with no price time; no chip once settled', () => {
    expect(text(render({ refreshing: true }).el)).toBe('updating');
    expect(text(render({ stale: true }).el)).toBe('not updated');
    const settled = render({ asOf: '14:32:05' }).el;
    expect(chip(settled)).toBeNull();
    expect(settled.querySelector('sb-async')!.getAttribute('aria-busy')).toBeNull();
  });

  it('keeps the data dimmed after a failed refresh, turns the chip amber and offers Retry', () => {
    const { f, el } = render({ stale: true, asOf: '14:32:05' });
    expect(el.querySelector('.content.stale')).not.toBeNull();
    expect(chip(el)!.classList.contains('stale')).toBe(true);
    expect(text(el)).toBe('as of 14:32:05');
    expect(spin(el)).toBeNull();
    const bar = el.querySelector('.retry-bar')!;
    expect(bar.getAttribute('role')).toBe('alert');
    expect(bar.textContent).toContain('Refresh failed');
    bar.querySelector<HTMLButtonElement>('.retry')!.click();
    expect(f.componentInstance.retried).toBe(1);
    expect(spin(render({ stale: true, refreshing: true }).el)).not.toBeNull();
  });

  it('leaves the first load, the empty state and the error state alone', () => {
    expect(chip(render({ loading: true, refreshing: true }).el)).toBeNull();
    expect(chip(render({ empty: true, refreshing: true }).el)).toBeNull();
    const failed = render({ error: 'boom', stale: true }).el;
    expect(failed.querySelector('.failed')).not.toBeNull();
    expect(failed.querySelector('.retry-bar, .content')).toBeNull();
  });

  it('places the chip top-right from 640px and on its own line on phone (source text)', () => {
    const css = componentCss('app/ui/async.ts');
    expect(ruleBody(css, '.refresh-chip')).toMatch(/position: absolute;[\s\S]*right: 0;[\s\S]*--spinner-size: 12px;/);
    expect(css.slice(css.indexOf('@media (max-width: 639px)'))).toMatch(/\.refresh-chip\s*\{[^}]*position: static;/);
    expect(ruleBody(css, '.refresh-chip.stale')).toContain('color: var(--warn);');
    expect(ruleBody(css, '.retry-bar .retry')).toContain('min-height: max(var(--control-h), var(--hit-min));');
    expect(css).not.toMatch(/stale-badge|color-mix\(/);
  });
});
```

Import `componentCss, ruleBody` from `./testing/component-css` if not yet
imported. (`--hit-min` is 44px under `_tokens.scss`'s touch block.)

5. In `frontend/src/app/ui/async-coverage.spec.ts`, append:

```ts
describe('G4: refresh in place is bound whole (v253 §3)', () => {
  const all = callSites().flatMap(({ name, source }) => asyncTags(source).map((tag) => ({ name, tag })));

  it('binds no staleAsOf, and refreshing only with stale and asOf', () => {
    expect(all.filter(({ tag }) => tag.includes('staleAsOf')).map(({ name }) => name)).toEqual([]);
    const partial = all.filter(({ tag }) => tag.includes('[refreshing]=') && !(tag.includes('[stale]=') && tag.includes('[asOf]=')));
    expect(partial.map(({ name }) => name)).toEqual([]);
  });

  it('binds stale on every tag that bound staleAsOf (16 on 2026-11-27)', () => {
    expect(all.filter(({ tag }) => tag.includes('[stale]=')).length).toBeGreaterThanOrEqual(16);
  });
});
```

6. `frontend/src/app/workspaces/dashboard/positions-table.spec.ts`, in `describe('positions table')`:

```ts
  it('keeps the rows on a refresh and names the price time, not the fetch time (v253 §3)', () => {
    const f = mount();
    const store = f.debugElement.injector.get(TradesStore) as unknown as Parameters<typeof patchState>[0];
    const pricedAt = new Date(2026, 7, 23, 14, 32, 5).toISOString();
    patchState(store, {
      data: { items: [], total: 0, page: 1, per_page: 10, prices_as_of: pricedAt } as never,
      dataQuery: { status: 'ACTIVE', page: 1, per_page: 10 },
      loading: true,
    });
    f.detectChanges();
    const el = f.nativeElement as HTMLElement;
    expect(el.querySelector('sb-data-table')).not.toBeNull();
    expect(el.querySelector('.refresh-chip .refresh-text')?.textContent?.trim()).toBe('as of 14:32:05');
  });
```

7. `frontend/src/app/workspaces/workspace-consistency.spec.ts`, case
`declares a freshness marker … (D30)`: `/sb-freshness|\[staleAsOf\]/` becomes
`/sb-freshness|\[stale\]=/` ("per-panel stale timestamp" in its comment
becomes "per-panel refresh/stale chip, v253").

8. `frontend/src/app/workspaces/gallery/gallery.spec.ts` (reads its `GALLERY` source constant):

```ts
it('demos the two in-place states of sb-async (v253 §3)', () => {
  expect(GALLERY).toContain(`[refreshing]="asyncDemo() === 'refreshing'"`);
  expect(GALLERY).toContain(`[stale]="asyncDemo() === 'stale'"`);
  expect(GALLERY).toContain(`(click)="asyncDemo.set('stale')"`);
});
```

- [ ] **Step 2: Run the tests to verify they fail**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/async.spec.ts --include src/app/ui/async-coverage.spec.ts
```

Expected: FAIL — no `priceClock`, no `refreshing`/`stale`/`asOf` inputs; G4 lists 16 tags.

- [ ] **Step 3: Implement — `sb-async`**

In `frontend/src/app/ui/async.ts`:

1. `import { Spinner } from './spinner';` and `imports: [EmptyStateComponent, LoadBar, Spinner]`.
2. Host: `'[attr.aria-busy]': 'loading() || refreshing() ? "true" : null'`.
3. In the template, the content branch (from `} @else {` after the empty
branch to its closing `}`) becomes:

```html
    } @else {
      @if (refreshing() || stale()) {
        <p class="refresh-chip" [class.stale]="stale()">
          @if (refreshing()) {
            <sb-spinner aria-hidden="true" label="Updating" />
          }
          <span class="refresh-text">{{ chipText() }}</span>
        </p>
      }
      @if (stale()) {
        <div class="retry-bar" role="alert">
          <p class="retry-text">Refresh failed. Showing the last data.</p>
          <button class="retry" type="button" (click)="onRetry()">Retry</button>
        </div>
      }
      <div class="content" [class.stale]="stale()">
        <ng-content />
      </div>
    }
```

4. In the class, replace `/** 'HH:MM', or null when the data is fresh. */`
and `readonly staleAsOf = input<string | null>(null);` with:

```ts
  /** v253 §3: refresh in place — asyncInputs().refreshing / .stale / .asOf (price time). */
  readonly refreshing = input(false);
  readonly stale = input(false);
  readonly asOf = input<string | null>(null);

  protected readonly chipText = computed(() => {
    const at = this.asOf();
    if (at) return `as of ${at}`;
    return this.refreshing() ? 'updating' : 'not updated';
  });
```

5. Replace `AsyncInputs` and `asyncInputs` (and the mapping table in its
docstring) with:

```ts
export interface AsyncInputs {
  loading: boolean;
  error: string | null;
  empty: boolean;
  refreshing: boolean; // a load in flight over data on screen
  stale: boolean; // the last load failed over data on screen
  asOf: string | null; // the payload's price time, local HH:MM:SS
}

/** An ISO instant as local `HH:MM:SS`, or null when absent or unparseable (v253 §3). */
export function priceClock(iso: string | null): string | null {
  if (!iso) return null;
  const at = new Date(iso);
  if (Number.isNaN(at.getTime())) return null;
  const two = (n: number) => String(n).padStart(2, '0');
  return `${two(at.getHours())}:${two(at.getMinutes())}:${two(at.getSeconds())}`;
}
```

and, keeping the docstring's v13 paragraph, its table becomes:

```ts
 *   nothing on screen + error   -> error      ("there is nothing to show, and why")
 *   data on screen    + error   -> stale      ("these numbers stopped updating": data stays, Retry bar)
 *   nothing on screen + loading -> loading    (skeleton under the top bar)
 *   data on screen    + loading -> refreshing (data stays; a 12px spinner and the chip)
 * asOf is the payload's PRICE time (opts.priceTime), never the fetch time.
 */
export function asyncInputs<T>(
  source: AsyncSource<T>,
  opts: { isEmpty: (data: T) => boolean; priceTime?: (data: T) => string | null },
): AsyncInputs {
  const data = source.data();
  const error = source.error();
  const loading = source.loading();
  if (data === null) {
    return { loading, error: loading ? null : error, empty: false, refreshing: false, stale: false, asOf: null };
  }
  return {
    loading: false,
    error: null,
    empty: opts.isEmpty(data),
    refreshing: loading,
    stale: error !== null,
    asOf: priceClock(opts.priceTime?.(data) ?? null),
  };
}
```

In `frontend/src/app/ui/async.component.scss`: if its first line is not
`@use 'sb' as *;`, add it. Delete the `.stale-badge { … }` rule and add,
after `.content.stale { … }`:

```scss
/* v253 §3: price time; top-right from 640px, own line on phone. */
.refresh-chip {
  position: absolute; top: 0; right: 0; z-index: 1;
  display: inline-flex; align-items: center; gap: var(--space-4);
  margin: 0; padding: var(--space-4) var(--space-6); border-radius: var(--chip-radius);
  background: var(--surface-raised); color: var(--text-secondary);
  font-family: var(--font-mono); font-variant-numeric: tabular-nums; font-size: var(--text-micro);
  --spinner-size: 12px;
}
.refresh-chip.stale { background: var(--warn-soft); color: var(--warn); }
.retry-bar {
  display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
  gap: var(--space-8); margin-bottom: var(--space-8); padding: var(--space-6) var(--space-10);
  border-left: 2px solid var(--warn); border-radius: var(--radius-sm);
  background: var(--warn-soft); color: var(--text); font-size: var(--text-table);
}
.retry-text { margin: 0; }
.retry-bar .retry { min-height: max(var(--control-h), var(--hit-min)); }
```

and, in the file's one `@include phone { … }` block (create it at the end
if there is none):

```scss
@include phone {
  .refresh-chip { position: static; display: flex; width: fit-content; margin-bottom: var(--space-6); }
}
```

Budget (Handoff 24):

```bash
node frontend/node_modules/sass/sass.js --no-source-map --load-path=frontend/src/styles frontend/src/app/ui/async.component.scss | wc -c
```

Expected: < 8192 (note it in the commit body).

- [ ] **Step 4: Implement — the call sites**

The bindings, by one GNU `sed` pass:

```bash
git grep -l staleAsOf -- frontend/src/app/workspaces ':!*.spec.ts' | xargs sed -i -E \
  -e 's/\[staleAsOf\]="(\w+)\(\)\.staleAsOf"/[refreshing]="\1().refreshing" [stale]="\1().stale" [asOf]="\1().asOf"/' \
  -e 's/\[staleAsOf\]="null"/[stale]="false"/'
git diff --stat -- frontend/src/app/workspaces
grep -rlP "\x08" frontend/src/app || echo "no 0x08"
```

Expected: 15 files changed, 16 bindings (2 of them `[stale]="false"`: guide
and research's registry); `git grep -n staleAsOf -- frontend/src ':!*.spec.ts'`
is empty; the grep prints `no 0x08`.

Then the price time, by hand, where the payload carries one (Handoff 19):

- `dashboard/dashboard.ts` (the `open_trades` `async`), `risk/risk.ts`, `calendar/calendar.ts`: `priceTime: (data) => data.market_meta?.as_of ?? null`
- `trades/trades.ts`: `priceTime: (data) => data.prices_as_of ?? null`
- `dashboard/positions-table.ts`: `priceTime: () => this.trades.pricesAsOf()`
- `trades/trade-detail.ts`, `plans/plan-detail.ts`: `priceTime: (data) => data.market_meta?.as_of ?? data.price_as_of ?? null`

each added to that file's `async` computed's options object, e.g.
`{ isEmpty: (data) => data.open_trades === 0, priceTime: (data) => data.market_meta?.as_of ?? null }`.
The rest carry no price time; their chip reads `updating` / `not updated`.

In `frontend/src/app/workspaces/gallery/gallery.ts`: the `asyncDemo` union
gains `| 'refreshing' | 'stale'`; after the `content` chip button add two
buttons cut from it, `refreshing` and `stale` (same markup, the state name
in `[class.on]`, `asyncDemo.set(…)` and the label); the demo `<sb-async`
(`emptyTitle="No rows"`) gains `[refreshing]="asyncDemo() === 'refreshing'"`,
`[stale]="asyncDemo() === 'stale'"` and `asOf="14:32:05"`.

- [ ] **Step 5: Run the tests to verify they pass**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/async.spec.ts --include src/app/ui/async-coverage.spec.ts --include src/app/workspaces/workspace-consistency.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts --include src/app/workspaces/dashboard/positions-table.spec.ts
node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/analytics/tabs/cancels.spec.ts --include src/app/workspaces/calendar/calendar.spec.ts --include src/app/workspaces/dashboard/dashboard.spec.ts --include src/app/workspaces/guide/guide.spec.ts --include src/app/workspaces/plans/plan-detail.spec.ts --include src/app/workspaces/reports/reports.spec.ts --include src/app/workspaces/research/research.spec.ts --include src/app/workspaces/risk/risk.spec.ts
node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/system/logs-tab.spec.ts --include src/app/workspaces/system/settings-tab.spec.ts --include src/app/workspaces/trades/trade-detail.spec.ts --include src/app/workspaces/trades/trades.spec.ts --include src/app/workspaces/versions/versions.spec.ts --include src/app/workspaces/watchlist/watchlist.spec.ts
npm --prefix frontend run build
```

Expected: PASS; the build type-checks every template within budget.

- [ ] **Step 6: Check refresh and error-after-data at three widths**

The gallery demo holds each state on click:

```bash
for st in refreshing stale; do node frontend/scripts/browse.mjs shots --base <local> --out logs/v253/shots-9-$st --path /ui --widths 1440,820,390 --click "button:text-is(\"$st\")"; done
```

Expected at each width: data on screen; chip `as of 14:32:05` (spinner in
`refreshing`, amber in `stale`), top-right at 820/1440, its own line under
the panel title at 390; `stale` adds the Retry bar; no sideways scroll;
Retry 44px tall in device mode at 390.

v249 (Handoff 1): if `frontend/src/app/ui/as-of-mark.ts` exists, check at
390 on `/app/dashboard` that `sb-as-of-mark` and a `.refresh-chip` do not
overlap (and strip `.refresh-chip` in V249-15's goldens if one captures a
refresh); else write "v249 not built" in the commit body.

- [ ] **Step 7: Commit**


```bash
git add frontend/src/app/ui/async.ts frontend/src/app/ui/async.component.scss frontend/src/app/ui/async.spec.ts frontend/src/app/ui/async-coverage.spec.ts frontend/src/app/workspaces/workspace-consistency.spec.ts
git add $(git diff --name-only -- frontend/src/app/workspaces ':!*.spec.ts' ':!*gallery*')
git commit -m "feat(ui): sb-async refreshes in place with a price-time chip and a Retry bar (V253-9)"
git add frontend/src/app/workspaces/gallery/gallery.ts frontend/src/app/workspaces/gallery/gallery.spec.ts frontend/src/app/workspaces/dashboard/positions-table.spec.ts
git commit -m "test(ui): gallery demos refreshing and stale; positions table names the price time (V253-9)"
```

# Phase 6 — Route bar and view transitions

### Task V253-10: Route top bar and view transitions

**Model:** sonnet — one small pure module, two signals on an existing service and a markup swap, all with given code.

**Files:**
- Create: `frontend/src/app/routing/view-transitions.ts` + `view-transitions.spec.ts`
- Modify: `frontend/src/app/routing/route-loading.service.ts` + `route-loading.service.spec.ts`, `frontend/src/app/app.config.ts`
- Modify: `frontend/src/app/shell/shell.ts`, `shell.html`, `shell.component.scss`, `shell.spec.ts`
- Modify (v252 creates it): `frontend/src/styles/_motion.scss`, `frontend/src/app/ui/motion-css.spec.ts`

**Interfaces:**
- Consumes: V253-7 `LoadBar` (`sb-load-bar`, `label`, host `role="progressbar"`); V253-5 `reducedMotionBlock` and the `:root`-prefixed block (`touched`, `inBlock` in `motion-css.spec.ts`).
- Produces: `export function isBackgroundRefresh(info: unknown): boolean`, `export const ROUTE_ENTER_MS = 750`, `RouteLoadingService.entering: Signal<boolean>` (true for `ROUTE_ENTER_MS` after a `NavigationEnd` that is neither a background refresh nor a same-path navigation); `routePath(root)`, `skipsTransition(fromPath, toPath, info)`, `onViewTransitionCreated(info: ViewTransitionInfo): void` (`view-transitions.ts`); shell `.route-bar`, `.route-status`. v256 keys on `entering`.

Design: spec §3 "Route change", §4 "Page enter", D5, Handoffs 5, 20 and
the V253-10 note.

- [ ] **Step 1: Write the failing tests**

Create `frontend/src/app/routing/view-transitions.spec.ts`:

```ts
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { TestBed } from '@angular/core/testing';
import { Router, type ActivatedRouteSnapshot, type ViewTransitionInfo } from '@angular/router';
import { describe, expect, it, vi } from 'vitest';

import { BACKGROUND_REFRESH_INFO } from './route-loading.service';
import { onViewTransitionCreated, routePath, skipsTransition } from './view-transitions';

/** A root snapshot whose primary chain renders `levels` ('' = the root's empty url). */
const tree = (...levels: string[]) => levels.reduceRight<unknown>(
  (child, path) => ({ url: path ? path.split('/').map((p) => ({ path: p })) : [], firstChild: child }), null,
) as ActivatedRouteSnapshot;

function fire(from: ActivatedRouteSnapshot, to: ActivatedRouteSnapshot, info?: unknown) {
  TestBed.resetTestingModule();
  const skipTransition = vi.fn();
  const currentNavigation = () => (info === undefined ? null : { extras: { info } });
  TestBed.configureTestingModule({ providers: [{ provide: Router, useValue: { currentNavigation } }] });
  TestBed.runInInjectionContext(() =>
    onViewTransitionCreated({ transition: { skipTransition }, from, to } as unknown as ViewTransitionInfo));
  return skipTransition;
}

describe('view transitions (v253 §4, D5)', () => {
  it('reads the primary chain as one path; "/" for the bare root and null', () => {
    expect(routePath(tree('', 'trades', 'T-1'))).toBe('/trades/T-1');
    expect(routePath(tree('', 'analytics/overview'))).toBe('/analytics/overview');
    expect(routePath(tree(''))).toBe('/');
    expect(routePath(null)).toBe('/');
  });

  it('skips a background refresh and a same-path navigation, never a route change', () => {
    expect(skipsTransition('/risk', '/trades', BACKGROUND_REFRESH_INFO)).toBe(true);
    expect(skipsTransition('/trades', '/trades', undefined)).toBe(true);
    expect(skipsTransition('/dashboard', '/trades', undefined)).toBe(false);
    expect(skipsTransition('/dashboard', '/trades', { backgroundRefresh: 'true' })).toBe(false);
  });

  it('calls skipTransition only when the hook should skip', () => {
    expect(fire(tree('', 'dashboard'), tree('', 'trades'))).not.toHaveBeenCalled();
    expect(fire(tree('', 'trades'), tree('', 'trades'))).toHaveBeenCalledTimes(1);
    expect(fire(tree('', 'risk'), tree('', 'trades'), BACKGROUND_REFRESH_INFO)).toHaveBeenCalledTimes(1);
  });

  it('is wired into the router, first paint left alone (source text)', () => {
    const config = readFileSync(join(process.cwd(), 'src/app/app.config.ts'), 'utf8');
    expect(config).toContain('withViewTransitions({ skipInitialTransition: true, onViewTransitionCreated })');
    expect(config).toContain("withRouterConfig({ onSameUrlNavigation: 'reload' })");
  });
});
```

In `frontend/src/app/routing/route-loading.service.spec.ts`: import
`NavigationEnd`, `NavigationStart` (router) and `isBackgroundRefresh`,
`ROUTE_ENTER_MS` (`./route-loading.service`); add inside
`describe('RouteLoadingService')`:

```ts
  describe('entering (v253 §4)', () => {
    function setup(info?: unknown) {
      vi.useFakeTimers();
      const events = new Subject<unknown>();
      const currentNavigation = () => (info === undefined ? null : { extras: { info } });
      TestBed.configureTestingModule({ providers: [{ provide: Router, useValue: { events, currentNavigation } }] });
      const go = (id: number, url: string) => {
        events.next(new NavigationStart(id, url));
        events.next(new NavigationEnd(id, url, url));
      };
      return { go, service: TestBed.inject(RouteLoadingService) };
    }

    it('is 750ms: the 450ms entrance plus five 60ms stagger steps', () => {
      expect(ROUTE_ENTER_MS).toBe(450 + 5 * 60);
    });

    it('is true for exactly ROUTE_ENTER_MS after a navigation to a new path', () => {
      const { go, service } = setup();
      expect(service.entering()).toBe(false);
      go(1, '/trades');
      expect(service.entering()).toBe(true);
      vi.advanceTimersByTime(ROUTE_ENTER_MS - 1);
      expect(service.entering()).toBe(true);
      vi.advanceTimersByTime(1);
      expect(service.entering()).toBe(false);
    });

    it('stays false for a query-only change, a same-URL reload and a background refresh', () => {
      const { go, service } = setup();
      go(1, '/trades');
      vi.advanceTimersByTime(ROUTE_ENTER_MS);
      go(2, '/trades?page=2');
      go(3, '/trades?page=2');
      expect(service.entering()).toBe(false);
      TestBed.resetTestingModule();
      const bg = setup(BACKGROUND_REFRESH_INFO);
      bg.go(1, '/risk');
      expect(bg.service.entering()).toBe(false);
    });

    it('restarts its window when a second route lands mid-entrance', () => {
      const { go, service } = setup();
      go(1, '/trades');
      vi.advanceTimersByTime(500);
      go(2, '/risk');
      vi.advanceTimersByTime(ROUTE_ENTER_MS - 1);
      expect(service.entering()).toBe(true);
      vi.advanceTimersByTime(1);
      expect(service.entering()).toBe(false);
    });
  });

  it('exports the background-refresh predicate, strict on its one shape', () => {
    expect(isBackgroundRefresh(BACKGROUND_REFRESH_INFO)).toBe(true);
    for (const other of [null, undefined, {}, 'backgroundRefresh', { backgroundRefresh: 'true' }, { backgroundRefresh: 1 }]) {
      expect(isBackgroundRefresh(other), JSON.stringify(other)).toBe(false);
    }
  });
```

In `frontend/src/app/shell/shell.spec.ts`: import `componentCss, ruleBody`
from `../ui/testing/component-css` and replace the case
`shows an accessible, non-interactive overlay inside the pending workspace` with:

```ts
  it('draws the route bar on the top bar while a route is pending, and dims the workspace (v253 §3)', () => {
    const routeLoading = { visible: signal(false), label: signal('Loading Trades') };
    TestBed.overrideProvider(RouteLoadingService, { useValue: routeLoading });
    const f = createShell();
    f.detectChanges();
    const root = f.nativeElement as HTMLElement;
    const status = () => root.querySelector('.workspace .route-status')!;
    expect(root.querySelector('sb-load-bar.route-bar')).toBeNull();
    expect(status().textContent!.trim()).toBe('');
    routeLoading.visible.set(true);
    f.detectChanges();
    const bar = root.querySelector('.topbar > sb-load-bar.route-bar')!;
    expect(bar.getAttribute('role')).toBe('progressbar');
    expect(bar.getAttribute('aria-label')).toBe('Loading Trades');
    expect(root.querySelector('.workspace')!.classList.contains('route-pending')).toBe(true);
    expect(root.querySelector('.workspace-content')!.hasAttribute('inert')).toBe(true);
    expect(status().getAttribute('role')).toBe('status');
    expect(status().textContent!.trim()).toBe('Loading Trades');
    expect(root.querySelector('.route-loading-overlay, .route-loading-mark')).toBeNull();
  });

  it('names the route bar for view transitions, on the edge opposite the scan strip (source text)', () => {
    const css = componentCss('app/shell/shell.ts');
    expect(ruleBody(css, '.topbar > .route-bar')).toMatch(/inset: 0 0 auto;[\s\S]*view-transition-name: route-bar;/);
    expect(ruleBody(css, '.topbar > sb-scan-progress')).toContain('inset: 100% 0 auto 0;');
    expect(css).not.toMatch(/route-loading-(?:overlay|mark)|sb-route-spin/);
  });
```

In `frontend/src/app/ui/motion-css.spec.ts`:

1. In `KEYFRAMES`, delete `'sb-route-spin', `.
2. In V253-5's block describe: `starts every selector at :root` filters with
`!/^:root(?: |::view-transition-)/.test(selector)`; in `slows every spinner
to 2.4s and stops none`, delete `'sb-shell .route-loading-mark', ` from the
list and `|route-loading-mark` from the closing regex.
3. Append:

```ts
/* Spec v253 §4, D5: routes cross-fade; the route bar keeps moving through it. */
describe('route view transitions (v253 §4)', () => {
  const inBlock = (selector: string) => bodiesFor(reducedMotionBlock(MOTION), selector);

  it('cross-fades the root over --dur-slow and never freezes the route bar', () => {
    for (const side of ['old', 'new']) {
      expect(bodiesFor(MOTION, `::view-transition-${side}(root)`), side)
        .toEqual(['animation-duration: var(--dur-slow); animation-timing-function: var(--ease-out);']);
    }
    expect(bodiesFor(MOTION, '::view-transition-group(route-bar)')).toEqual(['animation: none; z-index: 2;']);
    expect(bodiesFor(MOTION, '::view-transition-old(route-bar)')).toEqual(['display: none;']);
    expect(bodiesFor(MOTION, '::view-transition-new(route-bar)')).toEqual(['animation: none;']);
  });

  it('drops the cross-fade under OS reduced motion (spec §1) and spins no route mark', () => {
    for (const part of ['group', 'old', 'new']) {
      expect(inBlock(`:root::view-transition-${part}(*)`), part).toEqual(['animation: none !important;']);
    }
    expect(keyframeList(MOTION).map(([name]) => name)).not.toContain('sb-route-spin');
  });
});
```

- [ ] **Step 2: Run the tests to verify they fail**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/routing/view-transitions.spec.ts --include src/app/routing/route-loading.service.spec.ts --include src/app/ui/motion-css.spec.ts --include src/app/shell/shell.spec.ts
```

Expected: FAIL — the module, the exports, `.route-bar` and the rules are missing.

- [ ] **Step 3: Implement — the service and the hook**

In `frontend/src/app/routing/route-loading.service.ts`: the router import
gains `NavigationStart`; replace the private
`const isBackgroundRefresh = (info: unknown): boolean => …;` with:

```ts
/** True only for BACKGROUND_REFRESH_INFO's shape; the view-transition hook reads it too (v253 §4). */
export function isBackgroundRefresh(info: unknown): boolean {
  return typeof info === 'object' && info !== null
    && (info as { backgroundRefresh?: unknown }).backgroundRefresh === true;
}

/** How long a new route counts as entering: --dur-enter 450ms + 5 x --stagger 60ms (v253 §4). */
export const ROUTE_ENTER_MS = 450 + 5 * 60;
```

In the class, below `readonly label = …`:

```ts
  private readonly _entering = signal(false);
  /** True for ROUTE_ENTER_MS after a navigation to a new path that is not a
   *  background refresh; v256 fades the new route's panels up on it. */
  readonly entering = this._entering.asReadonly();
  private enterTimer: ReturnType<typeof setTimeout> | null = null;
  private background = false;
  private lastPath: string | null = null;
```

and the constructor and two new methods:

```ts
  constructor() {
    this.router.events.subscribe((event) => this.onEvent(event));
  }

  private onEvent(event: unknown): void {
    if (event instanceof NavigationStart) this.background = isBackgroundRefresh(this.router.currentNavigation?.()?.extras.info);
    if (event instanceof ResolveStart) this.start(event.state.root);
    if (event instanceof ResolveEnd || event instanceof NavigationEnd || event instanceof NavigationCancel || event instanceof NavigationError) this.finish();
    if (event instanceof NavigationEnd) this.enter(event.urlAfterRedirects);
  }

  /** Starts the entrance window unless this is a background refresh or the
   *  path did not change (a reload, a query-only change). */
  private enter(url: string): void {
    const path = url.split(/[?#]/)[0];
    const moved = path !== this.lastPath;
    this.lastPath = path;
    if (this.background || !moved) return;
    if (this.enterTimer !== null) clearTimeout(this.enterTimer);
    this._entering.set(true);
    this.enterTimer = setTimeout(() => { this.enterTimer = null; this._entering.set(false); }, ROUTE_ENTER_MS);
  }
```

(complexity: `onEvent` 9, `enter` 4.) In the `BACKGROUND_REFRESH_INFO`
docstring, "shows the overlay" becomes "shows the route bar (v253 §3)".

Create `frontend/src/app/routing/view-transitions.ts`:

```ts
import { inject } from '@angular/core';
import { Router, type ActivatedRouteSnapshot, type ViewTransitionInfo } from '@angular/router';

import { isBackgroundRefresh } from './route-loading.service';

/** The path a root snapshot renders along its primary chain, without query or fragment. */
export function routePath(root: ActivatedRouteSnapshot | null): string {
  const parts: string[] = [];
  for (let snap = root; snap; snap = snap.firstChild) parts.push(...snap.url.map((segment) => segment.path));
  return `/${parts.join('/')}`;
}

/** Spec v253 §4, D5: no cross-fade for a background refresh, nor when the path
 *  stays (a same-URL reload, a filter or pager that only rewrites the query). */
export function skipsTransition(fromPath: string, toPath: string, info: unknown): boolean {
  return isBackgroundRefresh(info) || fromPath === toPath;
}

/** withViewTransitions' hook; Angular runs it in an injection context. */
export function onViewTransitionCreated(info: ViewTransitionInfo): void {
  const extras = inject(Router).currentNavigation?.()?.extras.info;
  if (skipsTransition(routePath(info.from), routePath(info.to), extras)) info.transition.skipTransition();
}
```

In `frontend/src/app/app.config.ts`: the router import list gains
`withViewTransitions`, add `import { onViewTransitionCreated } from './routing/view-transitions';`,
and the `provideRouter(...)` line becomes:

```ts
    // v253 §4 (D5): routes cross-fade (routing/view-transitions.ts).
    provideRouter(
      routes,
      withComponentInputBinding(),
      withRouterConfig({ onSameUrlNavigation: 'reload' }),
      withViewTransitions({ skipInitialTransition: true, onViewTransitionCreated }),
    ),
```

- [ ] **Step 4: Implement — the shell and the motion rules**

`frontend/src/app/shell/shell.ts`: `import { LoadBar } from '../ui/load-bar';`
and `LoadBar` joins the `imports` array after `ScanProgressStrip`.

`frontend/src/app/shell/shell.html`: directly above `<sb-scan-progress`
inside `<header class="topbar">` add

```html
      @if (routeLoading.visible()) {
        <sb-load-bar class="route-bar" [label]="routeLoading.label()" />
      }
```

and replace the whole `@if (routeLoading.visible()) { <div class="route-loading-overlay" …>…</div> }`
block in `<main class="workspace">` with the permanent polite region:

```html
        <span class="route-status" role="status" aria-live="polite">{{ routeLoading.visible() ? routeLoading.label() : '' }}</span>
```

`frontend/src/app/shell/shell.component.scss`: delete the
`.route-loading-overlay` and `.route-loading-mark` rules; add in their place
(the `.route-pending .workspace-content` dim stays):

```scss
/* v253 §3: on the bar's top edge (the scan strip hangs from its bottom); named so a cross-fade never freezes it. */
.topbar > .route-bar { position: absolute; inset: 0 0 auto; z-index: 2; view-transition-name: route-bar; }
/* Screen-reader label; always in the DOM so it is announced. */
.route-status { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
```

Budget (Handoff 24; the file shrinks):
`node frontend/node_modules/sass/sass.js --no-source-map --load-path=frontend/src/styles frontend/src/app/shell/shell.component.scss | wc -c`
— expected < 8192.

`frontend/src/styles/_motion.scss`: delete `@keyframes sb-route-spin { … }`
(with its comment) and the block's
`:root sb-shell .route-loading-mark { animation-duration: 2.4s !important; }`;
below the keyframes add

```css
/* Route cross-fade (v253 §4). The route bar: no old image, a live new one. */
::view-transition-old(root),
::view-transition-new(root) { animation-duration: var(--dur-slow); animation-timing-function: var(--ease-out); }
::view-transition-group(route-bar) { animation: none; z-index: 2; }
::view-transition-old(route-bar) { display: none; }
::view-transition-new(route-bar) { animation: none; }
```

and in the reduced-motion block (its comment gains
`  route cross-fade         none, the page swaps at once`):

```css
  :root::view-transition-group(*),
  :root::view-transition-old(*),
  :root::view-transition-new(*) { animation: none !important; }
```

- [ ] **Step 5: Run the tests to verify they pass**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/routing/view-transitions.spec.ts --include src/app/routing/route-loading.service.spec.ts --include src/app/routing/route-resolver.spec.ts --include src/app/routing/route-refresh.service.spec.ts --include src/app/shell/shell.spec.ts
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/motion-css.spec.ts --include src/app/ui/motion-home.spec.ts --include src/app/ui/scss-rules.spec.ts --include src/app/ui/breakpoint-guard.spec.ts --include src/app/ui/load-bar.spec.ts
npm --prefix frontend run build
```

Expected: PASS, build within budget;
`git grep -n "route-loading-overlay\|route-loading-mark\|sb-route-spin" -- frontend/src` is empty.

- [ ] **Step 6: Check the route bar and the cross-fade at three widths**

The route bar shows only after a resolver waits 1s, which v201 resolvers
rarely do, so force it on a dev build (`ng serve`): in the console,
`ng.getComponent(document.querySelector('sb-shell')).routeLoading._visible.set(true)`,
then screenshot at 390, 820 and 1440. Expected: the 3px accent bar on the
top bar's top edge, the scan strip (if a scan runs) still at its bottom
edge, the workspace dimmed, no sideways scroll. Then, in Chromium at each
width, click from Dashboard to Trades (a visible cross-fade of about
260ms), change the Trades pager (no fade: query-only), and repeat with
DevTools "Emulate CSS prefers-reduced-motion: reduce" (no fade at all).
V253-19's `--mid-transition` layout audit measures overflow during the
page enter at all five widths.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/routing/route-loading.service.ts frontend/src/app/routing/route-loading.service.spec.ts frontend/src/app/routing/view-transitions.ts frontend/src/app/routing/view-transitions.spec.ts frontend/src/app/app.config.ts
git commit -m "feat(ui): route view transitions, skipped for background refreshes and same-path navigations; entering signal (V253-10)"
git add frontend/src/app/shell/shell.ts frontend/src/app/shell/shell.html frontend/src/app/shell/shell.component.scss frontend/src/app/shell/shell.spec.ts frontend/src/styles/_motion.scss frontend/src/app/ui/motion-css.spec.ts
git commit -m "feat(ui): the route change is the 3px top bar with its own view-transition-name (V253-10)"
```
