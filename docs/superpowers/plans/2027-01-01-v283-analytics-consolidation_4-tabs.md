# v283 — Analytics consolidation — part 4: tab contract, store and shell, view switch, old links

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2027-01-01-v283-analytics-consolidation-design.md](../specs/2027-01-01-v283-analytics-consolidation-design.md) (§ 1, § 8, § 9)

Global constraints, shared contracts (S3, S10, S11, S12), the **v278 assumptions** table, parallelisation and the
task ledger live in the index: [2027-01-01-v283-analytics-consolidation_0-index.md](2027-01-01-v283-analytics-consolidation_0-index.md).
Every task runs on the plan's worktree branch, after v278 release 1 is merged. Order: V283-14, V283-15, V283-16,
V283-17. Between V283-15 and V283-16 the second views open only by URL: never merge the branch there.

These tasks edit code that v278 (V278-19, V278-19b, V278-20) leaves behind. That code was not built when this was
written, so every edit is located **by the quoted text**, never by a line number.

Commands used below, from the repository root (never `cd frontend`):

- Angular spec: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/<path>.spec.ts`
- Spec type check: `frontend/node_modules/.bin/tsc -p frontend/tsconfig.spec.json --noEmit` (finds every old call)

# Phase 4 — Seven tabs

### Task V283-14: Tab, view and old-link contract

**Model:** sonnet — small pure functions, but every later task and every old link depends on their exact answers.

**Files:**
- Create: `frontend/src/app/stores/analytics-tabs.ts`
- Create: `frontend/src/app/stores/analytics-tabs.spec.ts`

**Interfaces:**
- Consumes: nothing. `analytics.store.ts` keeps its own ten-tab `AnalyticsTab`, `ANALYTICS_TABS` and `LEGACY_TABS` until V283-15, so the new file must not import from it.
- Produces: shared contract **S11** (index), all eleven exports. V283-15, V283-16 and V283-17 read nothing else about tabs.

- [ ] **Step 1: Write the failing test**

`frontend/src/app/stores/analytics-tabs.spec.ts`:

```ts
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

import {
  ANALYTICS_TABS, AnalyticsTab, AnalyticsView, LEGACY_TABS, MOVED_TABS, TAB_VIEWS,
  UNIT_SCREENS, UNSCOPED_SCREENS, resolveTabView, screenOf, tabViewParams,
} from './analytics-tabs';

describe('Analytics tabs and views (v283 §1)', () => {
  it('has seven tabs in the spec order', () => {
    expect(ANALYTICS_TABS).toEqual(['overview', 'tickers', 'edge', 'execution', 'benchmark', 'pipeline', 'tuning']);
  });

  it('gives views to Edge and Execution only, the first one the default', () => {
    expect(Object.keys(TAB_VIEWS).sort()).toEqual(['edge', 'execution']);
    expect(TAB_VIEWS.edge).toEqual([
      { value: 'pays', label: 'What pays' }, { value: 'still', label: 'Still working?' },
    ]);
    expect(TAB_VIEWS.execution).toEqual([
      { value: 'exits', label: 'Exits' }, { value: 'runner', label: 'Runner' },
      { value: 'cancelled', label: 'Cancelled' }, { value: 'rth', label: '23h vs regular' },
    ]);
  });

  it('keeps the pre-v94 names', () => {
    expect(LEGACY_TABS).toEqual({
      performance: 'overview', strategies: 'edge', calibration: 'edge', plans: 'pipeline', tuning: 'tuning',
    });
  });
});

describe('resolveTabView', () => {
  it.each([
    // the four tabs v283 moved
    ['attribution', null, 'edge', 'pays'],
    ['partials', null, 'execution', 'runner'],
    ['cancels', null, 'execution', 'cancelled'],
    ['rth-cf', null, 'execution', 'rth'],
    // the pre-v94 names
    ['performance', null, 'overview', null],
    ['strategies', null, 'edge', 'pays'],
    ['calibration', null, 'edge', 'pays'],
    ['plans', null, 'pipeline', null],
    // today's names
    [null, null, 'overview', null],
    ['overview', null, 'overview', null],
    ['tickers', null, 'tickers', null],
    ['edge', null, 'edge', 'pays'],
    ['edge', 'still', 'edge', 'still'],
    ['execution', null, 'execution', 'exits'],
    ['execution', 'cancelled', 'execution', 'cancelled'],
    ['execution', 'rth', 'execution', 'rth'],
    ['benchmark', null, 'benchmark', null],
    ['tuning', null, 'tuning', null],
  ] as const)('?tab=%s&view=%s opens %s / %s', (tab, view, wantTab, wantView) => {
    expect(resolveTabView(tab, view)).toEqual({ tab: wantTab, view: wantView });
  });

  it('falls back to the default view for an unknown one, or one of another tab', () => {
    expect(resolveTabView('edge', 'nope')).toEqual({ tab: 'edge', view: 'pays' });
    expect(resolveTabView('edge', 'runner')).toEqual({ tab: 'edge', view: 'pays' });
    expect(resolveTabView('execution', '')).toEqual({ tab: 'execution', view: 'exits' });
    expect(resolveTabView('overview', 'runner')).toEqual({ tab: 'overview', view: null });
  });

  it('ignores a view beside a moved tab: the old link names exactly one place', () => {
    expect(resolveTabView('cancels', 'exits')).toEqual({ tab: 'execution', view: 'cancelled' });
  });

  it('opens Overview for a name it does not know, including one Object.prototype has', () => {
    for (const raw of ['', 'nope', 'constructor', 'toString']) {
      expect(resolveTabView(raw, null)).toEqual({ tab: 'overview', view: null });
    }
  });

  it('moves no current tab', () => {
    for (const tab of ANALYTICS_TABS) expect(Object.hasOwn(MOVED_TABS, tab)).toBe(false);
  });
});

describe('screenOf', () => {
  it('is the view where a tab has views, and the tab where it has none', () => {
    expect(screenOf('edge', 'still')).toBe('still');
    expect(screenOf('execution', 'rth')).toBe('rth');
    expect(screenOf('tickers', null)).toBe('tickers');
  });

  it('answers the default for a missing or foreign view', () => {
    expect(screenOf('execution', null)).toBe('exits');
    expect(screenOf('edge', 'rth')).toBe('pays');
    expect(screenOf('pipeline', 'still')).toBe('pipeline');
  });

  it('hides the filters on Cancelled and 23h vs regular, and shows units on Overview and Tuning', () => {
    expect([...UNSCOPED_SCREENS].sort()).toEqual(['cancelled', 'rth']);
    expect([...UNIT_SCREENS].sort()).toEqual(['overview', 'tuning']);
  });
});

describe('tabViewParams', () => {
  it.each([
    ['overview', null, { tab: null, view: null }],
    ['tickers', null, { tab: 'tickers', view: null }],
    ['edge', 'pays', { tab: 'edge', view: null }],
    ['edge', null, { tab: 'edge', view: null }],
    ['edge', 'still', { tab: 'edge', view: 'still' }],
    ['execution', 'exits', { tab: 'execution', view: null }],
    ['execution', 'runner', { tab: 'execution', view: 'runner' }],
    ['edge', 'runner', { tab: 'edge', view: null }],
  ] as const)('writes %s / %s with the defaults as null', (tab, view, want) => {
    expect(tabViewParams(tab, view)).toEqual(want);
  });

  it('round-trips every screen, so one screen has one URL', () => {
    const pairs = ANALYTICS_TABS.flatMap((tab): [AnalyticsTab, AnalyticsView | null][] =>
      (TAB_VIEWS[tab]?.map((v) => v.value) ?? [null]).map((view) => [tab, view]));
    expect(pairs).toHaveLength(11);
    for (const [tab, view] of pairs) {
      const params = tabViewParams(tab, view);
      expect(resolveTabView(params.tab, params.view)).toEqual({ tab, view });
    }
  });

  it('is pure: the file imports nothing', () => {
    const src = readFileSync(join(process.cwd(), 'src/app/stores/analytics-tabs.ts'), 'utf8');
    expect(src).not.toMatch(/^import /m);
  });
});
```

- [ ] **Step 2: Run it to see it fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/stores/analytics-tabs.spec.ts`
Expected: FAIL, `./analytics-tabs` cannot be resolved.

- [ ] **Step 3: Implement `frontend/src/app/stores/analytics-tabs.ts`**

The types, names and signatures are those of S11, verbatim. What S11 leaves open:

- `resolveTabView` decides in this order: a `MOVED_TABS` name gives its pair and ignores `view`; else a name in
  `ANALYTICS_TABS`; else a `LEGACY_TABS` name; else `overview`. Look names up with `Object.hasOwn`, not by
  indexing. Then the view: the given one if that tab has it, else the tab's first view, else null.
- `screenOf` and `tabViewParams` go through the same view rule (one private helper,
  `viewOf(tab: AnalyticsTab, view: string | null): AnalyticsView | null`).
- `tabViewParams` writes `tab: null` for Overview and `view: null` for the default view.
- File comment, two sentences: the one place that knows which tab and view a URL opens (spec v283 §1), and that
  the default view writes no parameter.

- [ ] **Step 4: Run it to see it pass**

Run the Step 2 command. Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/stores/analytics-tabs.ts frontend/src/app/stores/analytics-tabs.spec.ts
git commit -m "feat(analytics): tab, view and old-link contract for seven tabs (v283)"
```

### Task V283-15: Store, URL and shell on seven tabs; old panels mounted unchanged

**Model:** sonnet — a wide but mechanical move from ten tab ids to tab plus view; the type checker finds every missed call.

**Files:**
- Modify: `frontend/src/app/stores/analytics.store.ts`, `analytics.store.spec.ts`, `analytics.partials.spec.ts`
- Modify (call sites only): `frontend/src/app/stores/analytics.override-fidelity.spec.ts`, `analytics.variance-band.spec.ts`, `analytics.page-memory.spec.ts`, `analytics.snapshot.spec.ts`
- Modify: `frontend/src/app/workspaces/analytics/scope-url.ts`, `scope-url.spec.ts`, `analytics.routes.ts`, `analytics.ts`, `analytics.spec.ts`
- Modify (call sites only): `frontend/src/app/workspaces/analytics/analytics.loading.spec.ts`, `analytics.memory.spec.ts`, `analytics.swap.spec.ts`
- Create: `frontend/src/app/workspaces/analytics/tabs/tickers.ts`, `tickers.component.scss`, `tickers.spec.ts`

**Interfaces:**
- Consumes: S11 (V283-14); `ApiClient.analyticsTickers/analyticsEdge/analyticsTrend/analyticsOverview(scope?)` and the S10 types (V283-13); v278 B3 (`TabBar.more`, `button.more-item[data-id]`) and B4 (`ANALYTICS_PRIMARY_TABS`, `primaryAnalyticsTabs()`, `moreAnalyticsTabs(isAdmin)`, `ANALYTICS_TAB_LIST`).
- Produces: S12 on `AnalyticsStore`; `scopeFromParams` / `scopePatchFromParams` returning `view` beside `tab`; `scopeToQueryParams(tab, view, scope, unit)`; `<sb-tickers-tab>` (class `TickersTab`) with an interim body that V283-21 replaces; the shell switching on `store.screen()`.

- [ ] **Step 1: Gate (B3, B4)**

```bash
git grep -n "MORE_TAB_LABEL\|more = input" frontend/src/app/ui/layout.ts
git grep -n "ANALYTICS_PRIMARY_TABS\|moreAnalyticsTabs\|page-toolbar" frontend/src/app/workspaces/analytics/analytics.ts
```

Expected: both names, then all three names. Otherwise stop `BLOCKED:` with the output.

- [ ] **Step 2: Write the failing store tests**

In `analytics.store.spec.ts`, inside the outermost `describe` (its `tick`, `respondOverview`, `backend` and
`store` helpers are in scope):

```ts
describe('tabs, views and screens (v283)', () => {
  const urls = () => backend.match(() => true).map((r) => r.request.url.replace('/api/v1/analytics/', '')).sort();
  beforeEach(() => { tick(); respondOverview(); backend.match(() => true); });

  it('starts on Overview with no view', () => {
    expect([store.tab(), store.view(), store.screen()]).toEqual(['overview', null, 'overview']);
  });

  it.each([
    ['tickers', null, 'tickers', ['tickers']],
    ['edge', 'pays', 'pays', ['by-dimension', 'heat-grid', 'performance', 'strategies']],
    ['edge', 'still', 'still', ['calibration', 'performance', 'strategies']],
    ['execution', 'exits', 'exits', ['exit-quality', 'journal', 'override-fidelity', 'performance']],
    ['execution', 'runner', 'runner', ['partials']],
    ['execution', 'rth', 'rth', ['rth-cf']],
    ['pipeline', null, 'pipeline', ['plans']],
  ] as const)('%s / %s is the screen %s and fetches only %j', (tab, view, screen, wants) => {
    store.setTab(tab, view);
    expect(store.screen()).toBe(screen);
    expect(urls()).toEqual([...wants]);
    store.resolveTab(tab, view).subscribe();
    expect(urls()).toEqual([...wants]);
  });

  it('opens the default view when none, or a foreign one, is given', () => {
    store.setTab('execution', null, false);
    expect([store.view(), store.screen()]).toEqual(['exits', 'exits']);
    store.setTab('edge', 'runner', false);
    expect([store.view(), store.screen()]).toEqual(['pays', 'pays']);
    store.setTab('tickers', 'still', false);
    expect([store.view(), store.screen()]).toEqual([null, 'tickers']);
  });

  it('refetches the open view, not its tab default, when the scope changes', () => {
    store.setTab('execution', 'runner', false);
    store.setScope({ strategy: 'RSI' });
    expect(backend.match((r) => r.url.startsWith('/api/v1/analytics/')).map((r) => r.request.url))
      .toEqual(['/api/v1/analytics/partials']);
  });

  it('reads tickers against the scope, keeps the old body on a failure, and retries only itself', () => {
    const isTickers = (r: { url: string }) => r.url === '/api/v1/analytics/tickers';
    const body = { rows: [], summary: { ahead: 0, tickers: 0, best5_r: null, worst5_r: null }, luck: null, scope: SCOPE, n: 7 };
    store.hydrate({ strategy: 'RSI' });
    store.setTab('tickers', null);
    const first = backend.expectOne(isTickers);
    expect(first.request.params.get('strategy')).toBe('RSI');
    first.flush(body);
    expect(store.tickers()).toEqual(body);
    store.reload('tickers');
    backend.expectOne(isTickers).flush({}, { status: 503, statusText: 'unavailable' });
    expect(store.tickersError()).toBe('The admin is not responding.');
    expect(store.tickers()).toEqual(body);
    store.reload('tickers');
    backend.expectOne(isTickers).flush(body);
    expect(store.tickersError()).toBeNull();
    backend.expectNone(() => true);
  });

  it("counts Tickers' own body, never a figure another tab left behind", () => {
    expect(store.scopeN()).not.toBeNull();                 // Overview's performance body
    store.setTab('tickers', null, false);
    expect(store.scopeN()).toBeNull();
    expect(store.asOf()).toBeNull();
  });

  it.each([['edge', '/api/v1/analytics/edge'], ['trend', '/api/v1/analytics/trend'],
           ['overview', '/api/v1/analytics/overview']] as const)('can retry the %s body alone', (key, url) => {
    store.reload(key);
    backend.expectOne((r) => r.url === url).flush({}, { status: 503, statusText: 'unavailable' });
    expect(store[`${key}Error` as const]()).toBe('The admin is not responding.');
    expect(store[key]()).toBeNull();
  });
});
```

Delete two old pins that no longer mean anything: in 'is the last tab, routes from ?tab=benchmark…' the
`ANALYTICS_TABS.at(-1)` line (rename the test to start at 'routes from'), and the whole test 'sits right before
Benchmark, which stays last, and routes from ?tab=rth-cf'. In `analytics.partials.spec.ts` replace 'routes both
Partials and Cancels' with:

```ts
it('routes the old Partials and Cancels links to their Execution views (v283)', () => {
  expect(scopeFromParams(convertToParamMap({ tab: 'partials' }))).toMatchObject({ tab: 'execution', view: 'runner' });
  expect(scopeFromParams(convertToParamMap({ tab: 'cancels' }))).toMatchObject({ tab: 'execution', view: 'cancelled' });
});
```

- [ ] **Step 3: Move every old call**

In all Analytics specs listed under Files, rewrite `setTab(old)`, `setTab(old, false)` and `resolveTab(old)`:

| Old id | `setTab` / `resolveTab` arguments |
|---|---|
| `attribution` | `'edge', 'pays'` |
| `edge` | `'edge', 'still'` |
| `execution` | `'execution', 'exits'` |
| `partials` | `'execution', 'runner'` |
| `cancels` | `'execution', 'cancelled'` |
| `rth-cf` | `'execution', 'rth'` |
| `overview`, `benchmark`, `pipeline`, `tuning` | same id, `null` |

A trailing `false` stays the third argument. The `reports.*` and `system.*` specs have their own stores: leave them.

- `analytics.page-memory.spec.ts`: `openTab(tab, view, query = '')`; its loop runs over `[['edge', 'pays'], ['execution', 'exits'], ['edge', 'still']]`; the three keys stay distinct (`?tab=${tab}&view=${view}${query}`).
- `analytics.loading.spec.ts`: `PANELS` becomes rows `{ tab, view, el, panels }`: `overview`/null/`sb-overview-tab`, `edge`/`pays`/`sb-attribution-tab`, `execution`/`exits`/`sb-execution-tab`, `edge`/`still`/`sb-edge-tab`. Keep each panel count the merged file has (v278 may have changed them).

- [ ] **Step 4: URL tests (`scope-url.spec.ts`)**

Update the literals: `scopeToQueryParams('overview', null, …)` and `scopeToQueryParams('edge', 'pays', …)`, each
expected object gaining `view: null`; 'maps legacy tabs and rejects nonsense' expects
`{ tab: 'overview', view: null, scope: DEFAULT_SCOPE, unit: 'r' }`. Add:

```ts
it('reads the view beside the tab, and resolves an old link to both (v283)', () => {
  const at = (params: Record<string, string>) => {
    const { tab, view } = scopePatchFromParams(convertToParamMap(params));
    return [tab, view];
  };
  expect(at({ tab: 'edge', view: 'still' })).toEqual(['edge', 'still']);
  expect(at({ tab: 'edge', view: 'nope' })).toEqual(['edge', 'pays']);
  expect(at({ tab: 'attribution' })).toEqual(['edge', 'pays']);
  expect(at({ tab: 'rth-cf', view: 'exits' })).toEqual(['execution', 'rth']);
});

it('writes tab, view, filters and unit together, so no old id survives (v283)', () => {
  expect(scopeToQueryParams('execution', 'runner', { ...DEFAULT_SCOPE, strategy: 'MACD' }, 'money'))
    .toEqual({ tab: 'execution', view: 'runner', from: null, to: null, ledger: null, strategy: 'MACD',
               horizon: null, direction: null, unit: 'money' });
  expect(scopeToQueryParams('execution', 'exits', DEFAULT_SCOPE, 'r')).toMatchObject({ tab: 'execution', view: null });
});
```

- [ ] **Step 5: Shell tests (`analytics.spec.ts`)**

Keep `create`, `tabLabels`, `moreButton`, `moreShown`, `moreRows` (V278-19b). Replace by text:

```ts
// replaces 'shows five tabs, then More holding the other five, in the spec order'
it('shows five tabs, then More holding Pipeline and Tuning (v283)', () => {
  const { fixture } = create();
  fixture.detectChanges();
  const el = fixture.nativeElement as HTMLElement;
  expect(tabLabels(el)).toEqual(['Overview', 'Tickers', 'Edge', 'Execution', 'Benchmark']);
  expect(moreShown(el)).toBe('More');
  expect(moreRows(fixture)).toEqual(['Pipeline', 'Tuning']);
  expect(ANALYTICS_TAB_LIST.map((t) => t.id)).toEqual([...ANALYTICS_TABS]);
});

// replaces 'mounts the Partials tab from the store', 'mounts Cancels from More…', 'mounts 23h vs RTH from More…'
it.each([
  ['overview', null, 'sb-overview-tab', true], ['tickers', null, 'sb-tickers-tab', true],
  ['edge', 'pays', 'sb-attribution-tab', true], ['edge', 'still', 'sb-edge-tab', true],
  ['execution', 'exits', 'sb-execution-tab', true], ['execution', 'runner', 'sb-partials-tab', true],
  ['execution', 'cancelled', 'sb-cancels-tab', false], ['execution', 'rth', 'sb-rth-cf-tab', false],
  ['benchmark', null, 'sb-benchmark-tab', true], ['pipeline', null, 'sb-pipeline-tab', true],
  ['tuning', null, 'sb-tuning-tab', true],
] as const)('%s / %s mounts only %s; filters shown: %s', (tab, view, tag, filters) => {
  const { fixture } = create();
  TestBed.inject(AnalyticsStore).setTab(tab, view, false);
  fixture.detectChanges();
  const el = fixture.nativeElement as HTMLElement;
  expect([...el.querySelector('.tab-body')!.children].map((c) => c.tagName.toLowerCase())).toEqual([tag]);
  expect(el.querySelector('sb-scope-bar') !== null).toBe(filters);
});

// replaces the whole describe 'Analytics old links land on a labelled More (v278 §2.4)'
it('labels More with its open tab, and selects Execution for a view that sat in More before', () => {
  const { fixture } = create();
  const el = fixture.nativeElement as HTMLElement;
  TestBed.inject(AnalyticsStore).setTab('pipeline', null, false);
  fixture.detectChanges();
  expect(moreShown(el)).toBe('Pipeline');
  TestBed.inject(AnalyticsStore).setTab('execution', 'cancelled', false);
  fixture.detectChanges();
  expect(moreShown(el)).toBe('More');
  expect(el.querySelector('sb-tab-bar [role="tab"][aria-selected="true"]')!.getAttribute('data-id')).toBe('execution');
});

it('a tab click writes the tab and drops the view', () => {
  const { fixture, router } = create();
  const navigate = vi.spyOn(router, 'navigate').mockResolvedValue(true);
  TestBed.inject(AnalyticsStore).setTab('edge', 'still', false);
  fixture.detectChanges();
  const click = (id: string) => (fixture.nativeElement as HTMLElement)
    .querySelector<HTMLButtonElement>(`sb-tab-bar [role="tab"][data-id="${id}"]`)!.click();
  click('tickers');
  expect(navigate).toHaveBeenLastCalledWith([], { queryParams: { tab: 'tickers', view: null }, queryParamsHandling: 'merge', replaceUrl: true });
  click('overview');
  expect(navigate).toHaveBeenLastCalledWith([], { queryParams: { tab: null, view: null }, queryParamsHandling: 'merge', replaceUrl: true });
});
```

In 'Analytics for a viewer (v207)': `moreAnalyticsTabs(true)` is `['pipeline', 'tuning']`, `(false)` is
`['pipeline']`; the viewer's list is `['overview', 'tickers', 'edge', 'execution', 'benchmark', 'pipeline']`; the
viewer's strip equals the admin's and `moreRows(asViewer)` is `['Pipeline']`; the `analyticsTabFor` loop runs over
`ANALYTICS_TABS` without `tuning`; the tuning rewrite expects `queryParams: { tab: null, view: null }`. Delete the
tests whose old tab no longer exists; nothing is skipped.

- [ ] **Step 6: Tickers tab test (`tabs/tickers.spec.ts`)**

Stub pattern of `tabs/edge.spec.ts`. `T = (ticker: string) => ({ ticker })`; the body needs only `rows` and `n` here.

```ts
const stub = (over: Record<string, unknown> = {}) => ({
  tickers: signal(null), tickersError: signal(null), activeFilterCount: signal(0), reload: vi.fn(), ...over,
});

it('shows the caveat in every state', () => {
  for (const over of [{}, { tickersError: signal('down') }, { tickers: signal({ rows: [], n: 0 }) }]) {
    TestBed.resetTestingModule();
    expect(render(stub(over)).el.textContent).toContain(PERFORMANCE_CAVEAT);
  }
});
it('shows a skeleton while loading, and no count', () => {
  const { el } = render(stub());
  expect(el.querySelector('.skeleton')).not.toBeNull();
  expect(el.textContent).not.toMatch(/closed trades? in/);
});
it('offers Retry when the first load fails, and retries only Tickers', () => {
  const store = stub({ tickersError: signal('The admin is not responding.') });
  const { el } = render(store);
  expect(el.textContent).toContain('The admin is not responding.');
  el.querySelector<HTMLButtonElement>('button.retry')!.click();
  expect(store.reload).toHaveBeenCalledExactlyOnceWith('tickers');
});
it('keeps the last body on screen when a refetch fails', () => {
  const { el } = render(stub({ tickers: signal({ rows: [T('AAPL')], n: 1 }), tickersError: signal('down') }));
  expect(el.textContent).toContain('1 closed trade in 1 ticker.');
  expect(el.querySelector('button.retry')).not.toBeNull();
});
it('tells an empty book from filters that match nothing', () => {
  const empty = { tickers: signal({ rows: [], n: 0 }) };
  expect(render(stub(empty)).el.textContent).toContain('No closed trades yet');
  TestBed.resetTestingModule();
  const text = render(stub({ ...empty, activeFilterCount: signal(2) })).el.textContent!;
  expect(text).toContain('No closed trades match these filters');
  expect(text).toContain('Widen the filters');
  expect(text).not.toMatch(/0 closed trades/);
});
it('says plainly that the ranking is not there yet (interim, V283-21 replaces it)', () => {
  const { el } = render(stub({ tickers: signal({ rows: [T('AAPL'), T('MSFT')], n: 31 }) }));
  expect(el.textContent).toContain('31 closed trades in 2 tickers.');
  expect(el.textContent).toContain(INTERIM_NOTE);
});
```

- [ ] **Step 7: Run them to see them fail**

Run the Angular spec command for `stores/analytics.store`, `workspaces/analytics/scope-url`,
`workspaces/analytics/analytics` and `workspaces/analytics/tabs/tickers`. Expected: FAIL (two-argument `setTab`,
no `screen`, no `tickers` file).

- [ ] **Step 8: Implement**

**`analytics.store.ts`**
- Delete the local `AnalyticsTab`, `ANALYTICS_TABS` and `LEGACY_TABS` (and their comments). Import from `./analytics-tabs` and re-export: `export { ANALYTICS_TABS, LEGACY_TABS }; export type { AnalyticsTab, AnalyticsView }`.
- State: `view: AnalyticsView | null` (initially null), and `tickers`, `edge`, `trend`, `overview`, each with its `<key>Error` (all null); types from S10. `PanelKey` and the `reload` map gain the four keys, each one scoped request.
- Computed `screen = screenOf(tab(), view())`. `allTimePanelCount` reads the screen: `still` 3, `pipeline` 4, else 0. `scopeN` and `asOf`: on `tickers`, `tickers()?.n ?? null` and null; otherwise the chain they have today.
- `RESOLVERS` and `LOADERS` are `Record<AnalyticsScreen, …>` with the same functions under new keys: `pays` attribution, `still` edge, `exits` execution, `runner` partials, `cancelled` cancels, `rth` rth-cf. New: `tickers`, one scoped request (`fetchPanel` / `resolveOne`). Nothing loads `edge`, `trend` or `overview` in this release.
- `setTab(tab, view, loadNow = true)` and `resolveTab(tab, view)` patch `resolveTabView(tab, view)`, then run the entry for `store.screen()`.

**`scope-url.ts`**: tab and view come from `resolveTabView(params.get('tab'), params.get('view'))`; both readers
return `view`; the writer spreads `tabViewParams(tab, view)`.

**`analytics.routes.ts`**: pass `view` on; when `analyticsTabFor` changes the tab, pass null instead.

**`analytics.ts`**
- `ANALYTICS_TAB_LIST`: Overview, Tickers, Edge, Execution, Benchmark, Pipeline, Tuning (ids of `ANALYTICS_TABS`); `ANALYTICS_PRIMARY_TABS = ['overview', 'tickers', 'edge', 'execution', 'benchmark']`. `primaryAnalyticsTabs` and `moreAnalyticsTabs` keep their code.
- `@switch (store.screen())` with the eleven cases of the Step 5 table; `tuning` keeps `*sbIfAdmin`. `unscoped` reads `UNSCOPED_SCREENS.has(store.screen())`; delete `UNSCOPED_TABS`.
- `goToTab(tab: string)` navigates with `tabViewParams(tab as AnalyticsTab, null)`; `onScope` passes `store.view()`. Update the class comment to seven tabs and two with views.

**`tabs/tickers.ts`** (`sb-tickers-tab`, `OnPush`): a `p.caveat` with `PERFORMANCE_CAVEAT` outside one `sb-async`
(`shape="panel"`), so it shows in every state. Feed the `sb-async` with
`asyncInputs({ data: store.tickers, error: store.tickersError, loading: () => store.tickers() === null && store.tickersError() === null }, { isEmpty: (b) => b.rows.length === 0 })`,
so a failed refetch keeps the last body. `emptyReason` is `measured-zero` with filters on and `no-data-yet`
without; `emptyWhen` is "A ticker appears here once its first trade closes."; hint with filters on: "Widen the
filters to see more trades.". Content: `N closed trades in M tickers.` (singular at 1) and
`export const INTERIM_NOTE = 'The ticker ranking is not built yet.';`. SCSS: `:host { display: block; min-width: 0; }`
and `.caveat` in the muted text token at `--text-table`.

`INTERIM_NOTE` exists only on the unreleased branch: V283-21 deletes it with its test.

- [ ] **Step 9: Type check, then every touched spec**

Run: `frontend/node_modules/.bin/tsc -p frontend/tsconfig.spec.json --noEmit`
Expected: no output. An error names an old call that Step 3 missed.

Run the Angular spec command for each spec file listed under Files, and for
`src/app/ui/async-coverage.spec.ts`, `src/app/ui/type-gates.spec.ts` and `src/app/workspaces/analytics/tabs/tab-grid.spec.ts`.
Expected: PASS.

- [ ] **Step 10: Commit**

```bash
git add frontend/src/app/stores frontend/src/app/workspaces/analytics
git status --short        # only the files listed above
git commit -m "feat(analytics): seven tabs with views in the store, the URL and the shell (v283)"
```

### Task V283-16: View switch, hidden filters, units on Overview only

**Model:** sonnet — three optional additions on existing components and one shell row; the risk is URL state, which the tests pin.

**Files:**
- Modify: `frontend/src/app/workspaces/analytics/analytics.ts`, `analytics.component.scss`, `analytics.spec.ts`
- Modify: `frontend/src/app/workspaces/analytics/scope-bar.ts`, `scope-bar.spec.ts` (`showUnits`)
- Modify: `frontend/src/app/ui/segmented.ts`, `segmented.component.scss`, `segmented.spec.ts` (`wrapPhone`)
- Modify: `frontend/src/app/workspaces/gallery/gallery.ts` (one demo line)

**Interfaces:**
- Consumes: S11 (`TAB_VIEWS`, `UNIT_SCREENS`, `UNSCOPED_SCREENS`, `tabViewParams`), S12 (`store.view()`, `store.screen()`); v278 B1, B3, B4, B5, B6.
- Produces: `ScopeBar.showUnits = input(true)`; `Segmented.wrapPhone = input(false)` (host class `wrap-phone`); `.view-switch-row`, the first child of `[page-scope]` (V283-17 budgets for it).

Two decisions the tests pin:

- **Browser history.** A tab or view click keeps `replaceUrl: true`, the deliberate rule of Analytics, System and trade detail: switching does not fill the history, and Back returns to the page the reader came from. Coming back to Analytics restores tab, view and filters, because all three are in the URL.
- **Clear must reach the URL.** Today `(cleared)` clears the store only, so the next tab click merges into a URL that still carries `strategy=…` and the cleared filter comes back. With two more ways to switch, that is fixed here.

- [ ] **Step 1: Gate (B1, B3, B4, B5, B6)**

```bash
git grep -n "page-toolbar" frontend/src/app/ui/page.ts
git grep -n "MORE_TAB_LABEL\|more = input" frontend/src/app/ui/layout.ts
git grep -n "ANALYTICS_PRIMARY_TABS\|moreAnalyticsTabs\|page-toolbar" frontend/src/app/workspaces/analytics/analytics.ts
git grep -n "scopeChange = output\|unitChange = output\|tuning = input\|benchmark = input" frontend/src/app/workspaces/analytics/scope-bar.ts
git grep -n "selector: 'sb-toolbar'" frontend/src/app/ui/toolbar.ts
```

Expected: non-empty; both; all three; four lines; one line. Otherwise stop `BLOCKED:` with the output. Then read
`scope-bar.ts` and its spec: note how V278-20 leaves the Units control out in benchmark mode, and the names of its
spec helpers (`create`, `captions`, and the selectors for the "More filters" button and the hidden controls).

- [ ] **Step 2: Write the failing `Segmented` tests**

Append to `segmented.spec.ts` (`SOURCE_CSS`, `OPTIONS`, `SegmentOption` are in scope):

```ts
@Component({ imports: [Segmented], template: `<sb-segmented label="View" [options]="options" [wrapPhone]="wrap()" />` })
class WrapHost { readonly options = [...OPTIONS, { value: 'rth', label: '23h vs regular' }]; readonly wrap = signal(false); }

describe('Segmented wraps two by two on a phone when asked (v283)', () => {
  const PHONE = SOURCE_CSS.match(/@media \(max-width: 639px\) \{([\s\S]*?)\n\}/)?.[1] ?? '';
  const mount = (wrap: boolean) => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    const f = TestBed.createComponent(WrapHost);
    f.componentInstance.wrap.set(wrap);
    f.detectChanges();
    return (f.nativeElement as HTMLElement).querySelector('sb-segmented')!;
  };

  it('is off by default: same classes as before', () => {
    expect([...mount(false).classList]).toEqual(['many']);
  });

  it('marks the host, and only the phone block gives the class a two-column grid', () => {
    expect(mount(true).classList).toContain('wrap-phone');
    expect(PHONE).toMatch(/:host\(\.wrap-phone\) \.track \{[^}]*display: grid;[^}]*grid-template-columns: repeat\(2, minmax\(0, 1fr\)\);/);
    expect(SOURCE_CSS.replace(PHONE, '')).not.toContain('wrap-phone');
  });

  it('keeps every label whole', () => {
    expect([...mount(true).querySelectorAll('button')].map((b) => b.textContent!.replace(/\s+/g, ' ').trim()))
      .toEqual(['Open 4', 'Partial', 'Closed 12', '23h vs regular']);
    expect(SOURCE_CSS).not.toContain('text-overflow');
  });
});
```

- [ ] **Step 3: Write the failing `ScopeBar` tests**

Append to `scope-bar.spec.ts`, using V278-20's helpers by the names noted in Step 1 (`MORE`, `HIDDEN` below):

```ts
describe('ScopeBar without the unit switch (v283)', () => {
  const openMore = (fixture: { detectChanges(): void }, el: HTMLElement) => {
    el.querySelector<HTMLButtonElement>(MORE)!.click();
    fixture.detectChanges();
  };

  it('shows the switch by default', () => {
    const { fixture, el } = create();
    openMore(fixture, el);
    expect(captions(el)).toContain('Units');
  });

  it('draws no switch, no chip and no money symbol when off, and keeps Ledger', () => {
    const { fixture, el } = create({ unit: 'money', showUnits: false });
    openMore(fixture, el);
    expect(captions(el)).not.toContain('Units');
    expect(captions(el.querySelector(HIDDEN))).toEqual(['Ledger']);
    expect(el.textContent).not.toContain('€');
  });

  it('brings it back in the same bar when the screen changes', () => {
    const { fixture, el } = create({ showUnits: false });
    fixture.componentRef.setInput('showUnits', true);
    fixture.detectChanges();
    openMore(fixture, el);
    expect(captions(el.querySelector(HIDDEN))).toEqual(['Ledger', 'Units']);
  });
});
```

- [ ] **Step 4: Write the failing shell tests**

Append to `analytics.spec.ts` (import `By`, `DEFAULT_SCOPE`, `ScopeBar`):

```ts
describe('Analytics view switch (v283 §1)', () => {
  beforeEach(() => TestBed.resetTestingModule());
  const at = (tab: AnalyticsTab, view: AnalyticsView | null) => {
    const made = create();
    const store = TestBed.inject(AnalyticsStore);
    const navigate = vi.spyOn(made.router, 'navigate').mockResolvedValue(true);
    store.setTab(tab, view, false);
    made.fixture.detectChanges();
    const el = made.fixture.nativeElement as HTMLElement;
    const segments = () => [...el.querySelectorAll<HTMLButtonElement>('.view-switch-row .segment')];
    return { ...made, store, navigate, el, segments };
  };
  const label = (b: Element) => b.textContent!.trim();
  const go = (queryParams: object) => [[], { queryParams, queryParamsHandling: 'merge', replaceUrl: true }];

  it.each([
    ['edge', 'pays', ['What pays', 'Still working?'], 'What pays'],
    ['edge', 'still', ['What pays', 'Still working?'], 'Still working?'],
    ['execution', 'rth', ['Exits', 'Runner', 'Cancelled', '23h vs regular'], '23h vs regular'],
  ] as const)('%s / %s offers its views and marks the open one', (tab, view, labels, open) => {
    const { segments, el } = at(tab, view);
    expect(segments().map(label)).toEqual([...labels]);
    expect(segments().filter((b) => b.getAttribute('aria-pressed') === 'true').map(label)).toEqual([open]);
    expect(el.querySelector('.view-switch-row sb-segmented')!.classList).toContain('wrap-phone');
  });

  it('draws no switch on a tab without views', () => {
    for (const tab of ['overview', 'tickers', 'benchmark', 'pipeline', 'tuning'] as const) {
      TestBed.resetTestingModule();
      expect(at(tab, null).el.querySelector('.view-switch-row')).toBeNull();
    }
  });

  it('sits above the filters, so it stays put when they hide', () => {
    const children = (el: HTMLElement) => [...el.querySelector('sb-page [page-scope]')!.children]
      .map((c) => c.classList.contains('view-switch-row') ? 'switch' : c.tagName.toLowerCase());
    const { el, store, fixture } = at('execution', 'exits');
    expect(children(el)).toEqual(['switch', 'sb-scope-bar']);
    store.setTab('execution', 'cancelled', false);
    fixture.detectChanges();
    expect(children(el)).toEqual(['switch']);
  });

  it('leaves no old id behind: ?tab=cancels, then Exits', () => {
    const old = resolveTabView('cancels', null);
    const { segments, navigate } = at(old.tab, old.view);
    segments().find((b) => label(b) === 'Exits')!.click();
    expect(navigate).toHaveBeenLastCalledWith(...go({ tab: 'execution', view: null }));
  });

  it('writes only tab and view, so filters and unit stay in the URL', () => {
    const { segments, navigate } = at('edge', 'pays');
    segments()[1]!.click();
    expect(navigate).toHaveBeenLastCalledWith(...go({ tab: 'edge', view: 'still' }));
  });

  it('a filter change on a view keeps the view', () => {
    const { fixture, navigate } = at('execution', 'runner');
    const bar = fixture.debugElement.query(By.directive(ScopeBar)).componentInstance as ScopeBar;
    bar.scopeChange.emit({ strategy: 'RSI' });
    expect(navigate).toHaveBeenLastCalledWith(
      ...go({ ...scopeToQueryParams('execution', 'runner', { ...DEFAULT_SCOPE, strategy: 'RSI' }, 'r') }));
  });

  it('Clear clears the URL too, so the next tab does not bring the filter back', () => {
    const { fixture, store, navigate } = at('edge', 'still');
    store.hydrate({ strategy: 'RSI', from: '2026-08-01' });
    (fixture.debugElement.query(By.directive(ScopeBar)).componentInstance as ScopeBar).cleared.emit();
    expect(store.scope()).toEqual(DEFAULT_SCOPE);
    expect(navigate).toHaveBeenLastCalledWith(...go({ ...scopeToQueryParams('edge', 'still', DEFAULT_SCOPE, 'r') }));
  });

  it('keeps Money for Overview and shows no money label on the R screens', () => {
    const { fixture, store, el } = at('overview', null);
    store.hydrate({}, 'money');
    fixture.detectChanges();
    const bar = () => el.querySelector('sb-scope-bar')!.textContent!;
    expect(bar()).toContain('$');
    for (const [tab, view] of [['tickers', null], ['edge', 'pays'], ['edge', 'still'], ['execution', 'exits'],
                               ['execution', 'runner'], ['pipeline', null]] as const) {
      store.setTab(tab, view, false);
      fixture.detectChanges();
      expect(bar(), `${tab}/${view}`).not.toContain('$');
    }
    store.setTab('overview', null, false);
    fixture.detectChanges();
    expect(store.unit()).toBe('money');
    expect(bar()).toContain('$');
  });

  it('opens an R screen in R after a reload with ?unit=money', () => {
    const { store, el, fixture } = at('edge', 'pays');
    store.hydrate({}, 'money');                       // what the route resolver does on a reload
    fixture.detectChanges();
    expect(el.querySelector('sb-scope-bar')!.textContent).not.toContain('$');
  });
});
```

In V278-19b's 'puts the view switch in the page toolbar and leaves the scope slot to the scope bar' nothing changes:
it runs on Overview, which has no view switch.

- [ ] **Step 5: Run them to see them fail**

Run the Angular spec command for `ui/segmented`, `workspaces/analytics/scope-bar` and
`workspaces/analytics/analytics`. Expected: FAIL (no `wrapPhone`, no `showUnits`, no `.view-switch-row`; the Clear
test sees no navigation).

- [ ] **Step 6: Implement**

- **`segmented.ts` / SCSS:** `readonly wrapPhone = input(false);` with host binding `'[class.wrap-phone]': 'wrapPhone()'`. Inside the existing `@include phone` block, after the `.many` rules: host `width: 100%`; `.track` `display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); width: 100%;`; an odd segment gets `border-left-color: transparent`, and every segment from the third on gets `border-top-color: var(--border)`, both with `:not(.current)` so the accent outline stays whole. Never `flex-wrap`: an existing test forbids it.
- **`scope-bar.ts`:** `readonly showUnits = input(true);`. Extend V278-20's condition that leaves Units out in benchmark mode to `benchmark() || !showUnits()`, in the toolbar's control list and in the template, so button, chip and field go together. `ui/toolbar.ts` moves projected nodes: follow the mechanism V278-20 chose, and let the third test of Step 3 prove the field returns.
- **`analytics.ts`:**
  - `protected readonly views = computed(() => TAB_VIEWS[this.store.tab()] ?? []);`
  - First child of the `[page-scope]` element: `@if (views().length) { <div class="view-switch-row"><sb-segmented label="View" [wrapPhone]="true" [options]="…" [value]="store.view() ?? ''" (valueChange)="goToView($event)" /></div> }`. `SegmentOption[]` is mutable and `TAB_VIEWS` is not: spread it in the computed.
  - `goToView(view: string)` navigates with `tabViewParams(this.store.tab(), view as AnalyticsView)`.
  - `[showUnits]="UNIT_SCREENS.has(store.screen())"` through a computed; `(cleared)="onClear()"`, which calls `store.clearScope()` and then navigates with the same `scopeToQueryParams(tab, view, scope, unit)` call as `onScope` (share one private method).
- **`analytics.component.scss`:** V278-19b dropped `.scope` from the grid rule; put it back (`display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--space-14)`), because the slot holds two elements again. `.view-switch-row { min-width: 0; }`. `.view-switch` is the tab bar's class: do not reuse it.
- **`gallery.ts`:** next to the existing `sb-segmented` demo, one with four options and `[wrapPhone]="true"`.

- [ ] **Step 7: Run the specs and the type check**

Run the Step 5 commands, plus `workspaces/gallery/gallery`, `ui/layout`, `workspaces/workspace-consistency`, then
`frontend/node_modules/.bin/tsc -p frontend/tsconfig.spec.json --noEmit`.
Expected: PASS and no output. The browser check of both switches at six widths is in V283-17, which adds their routes.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/app/ui/segmented.ts frontend/src/app/ui/segmented.component.scss frontend/src/app/ui/segmented.spec.ts frontend/src/app/workspaces/analytics frontend/src/app/workspaces/gallery/gallery.ts
git commit -m "feat(analytics): view switch on Edge and Execution, units on Overview only (v283)"
```

### Task V283-17: Old links everywhere: redirects, palette, audit routes, budget kind

**Model:** sonnet — many small edits in known lists, plus one router-level test that proves every old link and Back.

**Files:**
- Modify: `frontend/src/app/app.routes.ts` (`toCancelsTab`), `app.routes.spec.ts`
- Modify: `frontend/src/app/shell/palette/palette-items.ts`, `palette-items.spec.ts`
- Create: `frontend/src/app/workspaces/analytics/analytics.links.spec.ts`
- Modify: `frontend/scripts/layout-audit-lib.mjs`, `layout-audit-lib.test.mjs`, `layout-audit.mjs` (fixture on one visit)
- Modify: `scripts/dev/ui_screenshot_plan.json`, `tests/dev/test_ui_screenshot_diff.py`
- Modify: `scripts/dev/admin_data_layer_timing.py`, `tests/dev/test_admin_data_layer_timing.py`

The spec file, `layout-audit.mjs` and the timing script are not in the ledger row: the timing script clicks tab
labels (Attribution, Partials, Cancels) that no longer exist. Name them in the report.

**Interfaces:**
- Consumes: S11; the shell of V283-15 and V283-16; `L` from V283-1's report (40 if v278 landed as planned); v278 B9 (`PRIMARY_TOP_BUDGET`, `SPEC_PRIMARY_TOP_BUDGET`, `deriveBudget`, `primaryTopProblem`, `--only`, `--measure`) and B10.
- Produces: `ROUTES` with `L + 1` entries, eleven of them Analytics; `PRIMARY_TOP_BUDGET.views` (`plain` + 48); `analyticsFixture('tickers')` in the S3 shape; `VISIT_FIXTURE_ROUTES`. V283-23 runs all of it.

- [ ] **Step 1: Gate (B9, B10)**

```bash
git grep -n "PRIMARY_TOP_BUDGET\|export function primaryTopProblem\|export const THEMES" frontend/scripts/layout-audit-lib.mjs
node -e "import('./frontend/scripts/layout-audit-lib.mjs').then(m=>console.log(m.ROUTES.length, m.ROUTES.filter(r=>typeof r==='string'&&r.startsWith('/insights/analytics')).length))"
```

Expected: all three names; `L 10` with the `L` of V283-1's report. Otherwise stop `BLOCKED:` with the output.

- [ ] **Step 2: Write the failing link tests**

`frontend/src/app/workspaces/analytics/analytics.links.spec.ts` drives the real redirects, resolver, store and shell:

```ts
// imports: provideLocationMocks from '@angular/common/testing', Location, HttpTestingController & friends,
// RouterTestingHarness, patchState, unprotected, vi, `routes` from '../../app.routes', analyticsRoutes, the stores.
@Component({ template: '' }) class Blank {}

async function start(role: Role = 'admin') {
  TestBed.configureTestingModule({ providers: [
    provideZonelessChangeDetection(), provideLocationMocks(),
    provideRouter([
      { path: 'elsewhere', component: Blank },
      ...routes.filter((r) => r.path === 'cancels' || r.path === 'trades/cancels'),
      { path: 'insights/analytics', children: analyticsRoutes },
    ]),
    provideHttpClient(withInterceptors([authInterceptor, errorInterceptor, loadingInterceptor])), provideHttpClientTesting(),
    { provide: ConnectionStore, useValue: { currency: signal('$') } },
  ] });
  patchState(unprotected(TestBed.inject(SessionStore)), { status: 'authenticated', username: 'u', role });
  const harness = await RouterTestingHarness.create('/elsewhere');
  const router = TestBed.inject(Router);
  const store = () => harness.routeDebugElement!.injector.get(AnalyticsStore);
  /** startRoute waits for the preferences once; answer them so the tab resolves. */
  const settle = () => {
    TestBed.inject(HttpTestingController).match((r) => r.url.endsWith('/preferences'))
      .filter((r) => !r.cancelled).forEach((r) => r.flush({ preferences: {} }));
    harness.detectChanges();
  };
  const visit = async (url: string) => { await harness.navigateByUrl(url); settle(); };
  return { harness, router, store, visit, settle };
}

describe('Analytics links (v283 §1)', () => {
  beforeEach(() => TestBed.resetTestingModule());

  it.each([
    ['/insights/analytics', 'overview', null],
    ['/insights/analytics?tab=attribution', 'edge', 'pays'],
    ['/insights/analytics?tab=partials', 'execution', 'runner'],
    ['/insights/analytics?tab=cancels', 'execution', 'cancelled'],
    ['/insights/analytics?tab=rth-cf', 'execution', 'rth'],
    ['/cancels', 'execution', 'cancelled'],
    ['/trades/cancels', 'execution', 'cancelled'],
    ['/insights/analytics?tab=performance', 'overview', null],
    ['/insights/analytics?tab=strategies', 'edge', 'pays'],
    ['/insights/analytics?tab=calibration', 'edge', 'pays'],
    ['/insights/analytics?tab=plans', 'pipeline', null],
    ['/insights/analytics?tab=tickers', 'tickers', null],
    ['/insights/analytics?tab=edge&view=still', 'edge', 'still'],
    ['/insights/analytics?tab=execution&view=nope', 'execution', 'exits'],
    ['/insights/analytics?tab=tuning', 'tuning', null],
  ] as const)('%s opens %s / %s with one tab body', async (url, tab, view) => {
    const { harness, store, visit } = await start();
    await visit(url);
    expect([store().tab(), store().view()]).toEqual([tab, view]);
    expect(harness.routeNativeElement!.querySelector('.tab-body')!.children).toHaveLength(1);
  });

  it('sends a viewer asking for Tuning to Overview, with a clean URL and no tuning request', async () => {
    const { router, store, visit, settle } = await start('viewer');
    await visit('/insights/analytics?tab=tuning');
    await vi.waitFor(() => expect(router.url).toBe('/insights/analytics'));
    settle();                                                   // the rewrite restarted the load
    expect(store().tab()).toBe('overview');
    TestBed.inject(HttpTestingController).expectNone((r) => r.url.includes('/jobs') || r.url.includes('/tuning'));
  });

  it('switching a view rewrites the old link; Back leaves the page and returns to the same view and filters', async () => {
    const { harness, router, store, visit } = await start();
    const location = TestBed.inject(Location);
    const runner = '/insights/analytics?tab=execution&strategy=RSI&view=runner';
    const same = (url: string) => expect(new Set(router.url.split(/[?&]/))).toEqual(new Set(url.split(/[?&]/)));
    await visit('/insights/analytics?tab=cancels&strategy=RSI');
    harness.routeNativeElement!.querySelectorAll<HTMLButtonElement>('.view-switch-row .segment')[1]!.click();
    await vi.waitFor(() => same(runner));                       // no `cancels` left
    await harness.navigateByUrl('/elsewhere');
    location.back();
    await vi.waitFor(() => same(runner));
    await vi.waitFor(() => expect([store().tab(), store().view(), store().scope().strategy]).toEqual(['execution', 'runner', 'RSI']));
    location.back();                                            // one press: the view switch added no entry
    await vi.waitFor(() => expect(router.url).toBe('/elsewhere'));
  });
});
```

`app.routes.spec.ts`: the test `sends %s to the Analytics Cancels tab` expects
`/insights/analytics?tab=execution&view=cancelled`; rename it "sends %s to Execution, Cancelled".

`palette-items.spec.ts`: build each expected URL from all `queryParams` (`new URLSearchParams(item.queryParams).toString()`);
the Analytics part of the list, in order:

```ts
'/insights/analytics?tab=tickers', '/insights/analytics?tab=edge', '/insights/analytics?tab=edge&view=still',
'/insights/analytics?tab=execution', '/insights/analytics?tab=execution&view=runner',
'/insights/analytics?tab=execution&view=cancelled', '/insights/analytics?tab=execution&view=rth',
'/insights/analytics?tab=benchmark', '/insights/analytics?tab=pipeline', '/insights/analytics?tab=tuning',
```

and add (the viewer test's `?tab=partials` line becomes `?tab=tickers`):

```ts
it('names every Analytics screen but Overview once, and each link opens it (v283)', () => {
  const items = TAB_PAGES.filter((i) => i.route === '/insights/analytics');
  expect(items.map((i) => i.label)).toEqual(['Tickers', 'Edge: What pays', 'Edge: Still working?', 'Execution: Exits',
    'Execution: Runner', 'Execution: Cancelled', 'Execution: 23h vs regular', 'Benchmark', 'Pipeline', 'Tuning']);
  expect(new Set(TAB_PAGES.map((i) => i.key)).size).toBe(TAB_PAGES.length);
  for (const { queryParams: q } of items) {
    const at = resolveTabView(q!['tab']!, q!['view'] ?? null);
    expect(tabViewParams(at.tab, at.view)).toEqual({ tab: q!['tab'], view: q!['view'] ?? null });
  }
});
```

- [ ] **Step 3: Write the failing audit tests (`layout-audit-lib.test.mjs`)**

- In the `ROUTES visits every destination…` test: the count (name and `assert.equal`) becomes `L + 1`; the `for (const tab of [...])` loop becomes:

```js
  assert.deepEqual(ROUTES.map(routeOf).filter((route) => route.startsWith('/insights/analytics')), [
    '/insights/analytics', '/insights/analytics?tab=tickers',
    '/insights/analytics?tab=edge', '/insights/analytics?tab=edge&view=still',
    '/insights/analytics?tab=execution', '/insights/analytics?tab=execution&view=runner',
    '/insights/analytics?tab=execution&view=cancelled', '/insights/analytics?tab=execution&view=rth',
    '/insights/analytics?tab=benchmark', '/insights/analytics?tab=pipeline', '/insights/analytics?tab=tuning',
  ]);
```

- The allow-list examples (`finding`, `entry` and the two expected strings) use `/insights/analytics?tab=attribution`, which `validateAllow` now rejects as unknown: change them to `/insights/analytics?tab=edge`.
- `deriveBudget` and `SPEC_PRIMARY_TOP_BUDGET` expectations gain `views`: 224 beside `plain` 176, 233 beside 185, 214 beside 166.
- The `ANALYTICS_API` test: `tickers` joins the matching names.
- New:

```js
test('primaryTopProblem: a route with a view switch has its own budget (v283)', () => {
  const at = (route, top, hasFigures = false) => primaryTopProblem({ route, width: BUDGET_WIDTH, height: 900, top, hasFigures });
  const { plain, views } = PRIMARY_TOP_BUDGET;
  assert.equal(views, plain + 48);
  for (const route of ['/insights/analytics?tab=edge', '/insights/analytics?tab=edge&view=still',
    '/insights/analytics?tab=execution', '/insights/analytics?tab=execution&view=rth']) {
    assert.equal(at(route, views), null, route);
    assert.match(at(route, views + 1), /\(views\)/, route);
  }
  for (const route of ['/insights/analytics?tab=tickers', '/insights/analytics?tab=benchmark', '/trades']) {
    assert.match(at(route, plain + 1), /\(plain\)/, route);
  }
});

test('the tickers fixture holds the hard cases, and its sums agree (v283)', () => {
  const body = analyticsFixture('tickers');
  assert.equal(body.rows.length, 30);
  assert.deepEqual(body.rows.map((r) => r.total_r), [...body.rows.map((r) => r.total_r)].sort((a, b) => b - a));
  assert.deepEqual(new Set(body.rows.map((r) => r.evidence)), new Set(['very_few', 'few', 'enough']));
  assert.equal(body.n, body.rows.reduce((sum, r) => sum + r.n, 0));
  assert.deepEqual(body.summary, { ahead: 15, tickers: 30, best5_r: 62.5, worst5_r: -62.5 });
  assert.ok(body.rows.every((r) => r.cum.length === 8 && r.cum.at(-1)[1] === r.total_r && r.wins + r.losses === r.n));
  assert.deepEqual(body.luck.band.map((b) => b.n), [1, 3, 12, 24, 41]);
  assert.equal(body.luck.outside_n, body.rows.filter((r) => r.outside).length);
  assert.deepEqual(analyticsFixture('tickers'), body);
});

test('the audit serves the fixture on the tickers visit only', () => {
  assert.deepEqual([...VISIT_FIXTURE_ROUTES], ['/insights/analytics?tab=tickers']);
  assert.match(readFileSync(join(HERE, 'layout-audit.mjs'), 'utf8'), /VISIT_FIXTURE_ROUTES\.includes\(route\)/);
});
```

- [ ] **Step 4: Write the failing Python tests**

`tests/dev/test_ui_screenshot_diff.py`:

```python
def test_the_plan_also_shoots_the_new_analytics_screens():
    """v283: the old `?tab=` routes stay, so `v283-before` has a partner; each new screen is added."""
    routes = set(sh.load_plan()["routes"])
    assert routes >= ANALYTICS_ROUTES | {
        "insights/analytics?tab=tickers", "insights/analytics?tab=edge&view=still",
        "insights/analytics?tab=execution&view=runner", "insights/analytics?tab=execution&view=cancelled",
        "insights/analytics?tab=execution&view=rth"}
```

`tests/dev/test_admin_data_layer_timing.py`: step names change as follows, everywhere they appear:
`attribution` to `pays`, `edge` to `still`, `execution` to `exits`, `partials` to `runner`, `cancels` to
`cancelled`; `tickers` is new and first after `analytics-overview` (so `analytics-return-overview` alone now pulls
in `analytics-tickers`). `TAB_STEPS` holds a query, not a label:

```python
def test_a_tab_step_marks_the_old_content_before_it_pushes_its_url():
    page = _Page("http://h/insights/analytics")
    assert t._act(page, "http://h", "analytics-cancelled") == "http://h/insights/analytics"
    assert page.log == [("mark", [t.CONTENT, t.SEEN]), ("push", "/insights/analytics?tab=execution&view=cancelled")]


TAB_ELEMENTS = {"tickers": "tickers", "pays": "attribution", "still": "edge", "exits": "execution", "runner": "partials"}


def test_every_analytics_step_but_cancelled_waits_for_its_own_screens_data():
    analytics = {"analytics-overview", *t.TAB_STEPS}
    assert set(t.READY) == analytics - {"analytics-cancelled"}
    for step, selector in t.READY.items():
        name = step.removeprefix("analytics-").removeprefix("return-")
        assert selector.startswith(f"sb-{TAB_ELEMENTS.get(name, name)}-tab"), step
    assert t.TAB_STEPS["analytics-return-overview"] == ""
```

The first replaces `test_a_tab_step_marks_the_old_content_before_it_clicks`, the second
`test_every_analytics_step_but_cancels_waits_for_its_own_tabs_data`.

- [ ] **Step 5: Run everything to see it fail**

```bash
node --test frontend/scripts/layout-audit-lib.test.mjs
python scripts/dev/testrun.py file tests/dev/test_ui_screenshot_diff.py
python scripts/dev/testrun.py file tests/dev/test_admin_data_layer_timing.py
```

and the Angular spec command for `app.routes`, `shell/palette/palette-items` and
`workspaces/analytics/analytics.links`. Expected: FAIL for the changed names and routes. In the links spec the
resolver rows already pass since V283-15; the two redirects pass too, through the old `?tab=cancels` URL.

- [ ] **Step 6: Implement**

- **`app.routes.ts`:** `toCancelsTab` parses `/insights/analytics?tab=execution&view=cancelled`; update the comment above the `trades/cancels` route.
- **`palette-items.ts`:** `tab(route, page, id, label, view?: string)`; with a view, `queryParams` is `{ tab: id, view }` and the key ends in `&${view}`. The ten entries of Step 2; Benchmark was missing from the list although its comment says "every". `isAdminOnlyPage` is unchanged.
- **`layout-audit-lib.mjs`:**
  - `ROUTES`: the Analytics lines become the eleven of Step 3; the count in the doc comment follows.
  - `SPEC_PRIMARY_TOP_BUDGET` gains `views: 224`, `deriveBudget` returns `views: spec.views + b`; `primaryTopProblem` picks the kind in the order dashboard, `views` (`/^\/insights\/analytics\?tab=(edge|execution)\b/`), figures, plain. Comment: the view switch adds one 48px row above the filters (v283 §1).
  - `ANALYTICS_API` accepts `tickers`; `export const VISIT_FIXTURE_ROUTES = Object.freeze(['/insights/analytics?tab=tickers']);`.
  - `FIXTURE_BODIES.tickers`, S3 shape, 30 rows `FX00` to `FX29`: `total_r = 14.5 - i`; `n` cycles through 3, 12, 24, 41, 1; `n_r = n`; `wins = Math.ceil(n / 2)`; `total_pnl = total_r * 100`; `avg_r` by `round4`; `long_r = total_r`, `short_r` null; `outside` is `above` on the first row, `below` on the last, else null; `cum` is eight weekly points ending 2026-11-20 on `total_r`; band limits `∓1.5 / Math.sqrt(n)`; `chance_n` 1.5. `analyticsFixture` must let a body's own `n` win: spread the body last (the other three set none).
- **`layout-audit.mjs`, `auditFrozen`:** when `VISIT_FIXTURE_ROUTES.includes(route)`, call `routeFixtures(page, { analytics: true }, null)` before `page.goto` and `unrouteFixtures(page)` before returning. The layout is then judged on thirty tickers whatever the replica holds.
- **`ui_screenshot_plan.json`:** add the five new routes after the existing Analytics ones; remove none.
- **`admin_data_layer_timing.py`:** `TAB_STEPS` maps a step to its query (`"analytics-pays": "?tab=edge"`, `"analytics-runner": "?tab=execution&view=runner"`, …, `"analytics-return-overview": ""`), in the order tickers, pays, still, exits, runner, cancelled, benchmark, pipeline, tuning. `_act` pushes `f"/insights/analytics{TAB_STEPS[step]}"` with the same script as a route step; the `get_by_role` click goes. Rename the `READY` keys, keep their selectors, add `"analytics-tickers": "sb-tickers-tab sb-async .content"`. V283-28 and V283-29 replace two of those elements and must follow here.

- [ ] **Step 7: Run everything to see it pass**

Run the Step 5 commands, the Angular spec command for `shell/nav`, `routing/old-paths` and
`shell/palette/command-palette`, and `frontend/node_modules/.bin/tsc -p frontend/tsconfig.spec.json --noEmit`.
Expected: PASS and no output. Then
`git grep -nE "tab=(attribution|partials|cancels|rth-cf)" -- frontend/src/app ':!*.spec.ts'` prints nothing.

- [ ] **Step 8: Measure the switch in the browser**

With the local instance of V283-1 rebuilt (`npm --prefix frontend run build`, `python admin_ui.py`):

```bash
for theme in desk navy; do
  node frontend/scripts/layout-audit.mjs --only /insights/analytics --widths 390,640,768,1023,1024,1440 \
    --theme $theme --measure primary-top || break
done
```

Expected: exit 0 twice. Look at the 390 screenshots of Execution: four views, two by two, full labels; at 1440 the
switch is on the row above the filters and does not move between Exits and Cancelled. If the row is taller than 48px,
fix the row; never raise the budget or add an allow-list entry.

- [ ] **Step 9: Commit**

```bash
git add frontend/src/app/app.routes.ts frontend/src/app/app.routes.spec.ts frontend/src/app/shell/palette frontend/src/app/workspaces/analytics/analytics.links.spec.ts
git commit -m "feat(analytics): old links, redirects and the palette open the new tabs and views (v283)"
git add frontend/scripts/layout-audit-lib.mjs frontend/scripts/layout-audit-lib.test.mjs frontend/scripts/layout-audit.mjs scripts/dev/ui_screenshot_plan.json tests/dev/test_ui_screenshot_diff.py scripts/dev/admin_data_layer_timing.py tests/dev/test_admin_data_layer_timing.py
git commit -m "test(analytics): audit, screenshots and timing follow the seven tabs (v283)"
```
