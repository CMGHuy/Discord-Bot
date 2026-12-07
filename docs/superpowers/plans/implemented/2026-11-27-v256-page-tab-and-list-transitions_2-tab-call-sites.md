# v256 plan, part 2: tab call sites

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-27-v256-page-tab-and-list-transitions-design.md](../../specs/implemented/2026-11-27-v256-page-tab-and-list-transitions-design.md)
**Index:** [2026-11-27-v256-page-tab-and-list-transitions_0-index.md](2026-11-27-v256-page-tab-and-list-transitions_0-index.md) -- Global Constraints, Review Focus, Parallelisation and the Handoff decisions apply to every task here (Handoff 10 and 11 are this part's).

All paths are relative to the plan's worktree root; run every command from there, never `cd` into a sub-folder first. The local browser instance used by every task's width check is the one part 1's header describes (`/replicate-prod-db`, `npm --prefix frontend run build`, copy `frontend/dist/frontend/browser/.` over `swingbot/admin/static/app`, `python admin_ui.py`, `node frontend/scripts/browse.mjs login --base http://localhost:1234`, which loads `.env`'s credentials itself; never print them).

## What every task in this part does

Each task puts V256-3's `TabSlide` directive (`frontend/src/app/ui/motion/tab-slide.ts`, selector `[sbTabSlide]`) on the element that holds one tab strip's **body** -- never the strip -- and feeds it the active key plus the strip's keys in order:

```html
<div page-primary class="tab-body" [sbTabSlide]="activeKey()" [slideOrder]="tabOrder">…</div>
```

The directive adds the class `sb-tab-slide` (global rule in `styles/_motion.scss`: `overflow: clip; overflow-clip-margin: var(--space-10); --slide-dx: 16px`, 12px on phone), sets `data-travel` on the host, and after the new content has rendered puts `slide-right` / `slide-left` on the host's **direct element children** (removed at their own `sb-slide-from-*` `animationend`). So:

1. **The strip stays outside the host.** Where the strip and the body share a parent (Trade detail, positions table, market movers, calendar day) the task adds a wrapper `div` around the body only.
2. **No direct child may be `display: inline`** (part 1's binding note: a transform does nothing on an inline box, and a component host with no `:host { display }` is inline). Each task names why its children are safe: either the host is a `display: grid` container (grid items are blockified, so even a bare custom element becomes a block box), or the child is a `div`/`ul`, or the child is `sb-async`, whose `:host { display: block; position: relative; }` lives in `ui/async.ts`. Each task pins that fact in a test, so a later edit that breaks it fails a spec.
3. **No CSS is added to any component.** The wrapper `div`s are plain blocks; the clip, the travel and the slide all come from `_motion.scss`. So no `anyComponentStyle` budget moves and no `npm run build` is needed for the budget (the width check still builds).
4. **`slideOrder` is a stable array**, built once from the strip's own `Tab[]` (`tabs.map((tab) => tab.id)`), or a `computed` where the strip itself is computed (Analytics, positions table). Building it inline in the template (`[slideOrder]="tabs.map(…)"`) is not allowed: a new array every pass is a new input value every pass.

Spec helpers (v252): the CSS pins read the component's compiled style through `componentCss(tsSrcRelPath, selector?)`. Before writing the import, find the module that exports it: `git grep -n "export function componentCss" -- frontend/src/app/ui/testing`. Part 1 imports it as `./testing/component-css` from `ui/`; from `workspaces/<x>/` that is `../../ui/testing/component-css`, from `workspaces/dashboard/panels/` and `workspaces/calendar/day/` `../../../ui/testing/component-css`. If the module has another name, use the real one in every import below; do not invent a helper. Check the path form it takes (`'app/ui/layout.ts'` in part 1) against an existing caller: `git grep -n "componentCss('" -- frontend/src | head -3`.

Test timing: every call-site spec drives a tab switch, then calls `settleSlide(fixture)` (`fixture.detectChanges(); TestBed.tick();`). `TestBed.tick()` (Angular 20+, already used in `shell/regime-banner.spec.ts`) runs the application tick, which is where the directive's `afterRenderEffect` adds the slide class. Do **not** use `await fixture.whenStable()` in a spec that leaves HTTP requests pending (Analytics, System, Trade detail): pending `HttpClient` requests hold the app unstable and the await never returns.

# Phase 2: Tab bodies slide

### Task V256-6: Analytics and Reports tab bodies slide

**Model:** sonnet -- two template bindings and their specs against a fixed directive contract; the only judgement is where the clip host sits.

**Files:**
- Modify: `frontend/src/app/workspaces/analytics/analytics.ts` (import `TabSlide`, `tabOrder`, bind on `div[page-primary].tab-body`)
- Modify: `frontend/src/app/workspaces/analytics/analytics.spec.ts` (new `describe` at the end)
- Modify: `frontend/src/app/workspaces/reports/reports.ts` (import `TabSlide`, `tabOrder`, bind on `div[page-primary].report-body`)
- Modify: `frontend/src/app/workspaces/reports/reports.spec.ts` (new `describe` at the end)

**Interfaces:**
- Consumes: V256-3 `TabSlide` (`frontend/src/app/ui/motion/tab-slide.ts`): selector `[sbTabSlide]`, `sbTabSlide = input.required<string>()`, `slideOrder = input.required<readonly string[]>()`, host class `sb-tab-slide`, host attribute `data-travel` (`'left' | 'right'`, absent before the first slide), class `slide-left` / `slide-right` on the host's direct element children after render. v252 `componentCss`.
- Produces: none (ledger).

Where the host goes (Handoff 10):
- **Analytics** already has the right element: `<div page-primary class="tab-body">` holds only the `@switch (store.tab())`. The strip and the scope bar sit in `[page-scope]`, outside it. `.tab-body` is `display: grid` (`.scope, .tab-body { display: grid; grid-template-columns: minmax(0, 1fr); … }`), so each tab's custom-element host is a blockified grid item and transforms apply. The slide order is the **visible** strip (`tabs()`, Tuning dropped for a viewer), so it is a `computed`.
- **Reports**: `<div page-primary class="report-body">` holds the `sb-async` (whose content is the `@switch`) and the `p.disclaimer` footer; the strip is `[page-scope]`, outside. The host goes on `.report-body`, so the disclaimer slides with the report it qualifies; that is wanted (it belongs to the body, and the v195 test "keeps the report and the footer in one primary element" stays true). `.report-body` is `display: grid`, so both children are blockified. `sb-async` persists across a tab switch (it re-renders its content), which is exactly the "child that survives the switch" V256-3 restarts with a reflow.

- [ ] **Step 1: Write the failing Analytics tests**

Append to `frontend/src/app/workspaces/analytics/analytics.spec.ts` (add `componentCss` to the imports, from the module found in this part's header note):

```ts
import { componentCss } from '../../ui/testing/component-css';
```

```ts
/* -- v256 §1 -- the open tab slides in from the side of travel ------------ */

describe('Analytics tab body slides (v256 §1)', () => {
  /** detectChanges runs the directive's effect; TestBed.tick runs the
   *  after-render hook that puts the slide class on the new tab. */
  function settleSlide(fixture: ComponentFixture<Analytics>): void {
    fixture.detectChanges();
    TestBed.tick();
  }
  const body = (fixture: ComponentFixture<Analytics>) =>
    (fixture.nativeElement as HTMLElement).querySelector('sb-page [page-primary]') as HTMLElement;

  it('makes the tab body the clipping slide host, with the strip and scope bar outside it', () => {
    const { fixture } = create();
    settleSlide(fixture);
    expect(body(fixture).classList).toContain('tab-body');
    expect(body(fixture).classList).toContain('sb-tab-slide');
    expect(body(fixture).querySelector('sb-tab-bar, sb-scope-bar')).toBeNull();
    expect(body(fixture).hasAttribute('data-travel')).toBe(false);
    expect(body(fixture).querySelector(':scope > sb-overview-tab')!.className).not.toMatch(/slide-/);
  });

  it('slides a tab to the right in from the right, and back in from the left', () => {
    const { fixture } = create();
    settleSlide(fixture);
    const store = TestBed.inject(AnalyticsStore);
    store.setTab('pipeline', false);
    settleSlide(fixture);
    expect(body(fixture).getAttribute('data-travel')).toBe('right');
    expect(body(fixture).querySelector(':scope > sb-pipeline-tab')!.classList).toContain('slide-right');
    store.setTab('attribution', false);
    settleSlide(fixture);
    expect(body(fixture).getAttribute('data-travel')).toBe('left');
    expect(body(fixture).querySelector(':scope > sb-attribution-tab')!.classList).toContain('slide-left');
  });

  it('reads the travel from the strip the reader sees: Tuning slides for the admin only', () => {
    const admin = create();
    settleSlide(admin.fixture);
    TestBed.inject(AnalyticsStore).setTab('tuning', false);
    settleSlide(admin.fixture);
    expect(body(admin.fixture).getAttribute('data-travel')).toBe('right');

    role = 'viewer';
    const viewer = create();
    settleSlide(viewer.fixture);
    TestBed.inject(AnalyticsStore).setTab('tuning', false);
    settleSlide(viewer.fixture);
    expect(body(viewer.fixture).hasAttribute('data-travel')).toBe(false); // not in the viewer's strip
  });

  it('keeps every sliding child a block box: the tab body is a grid', () => {
    expect(componentCss('app/workspaces/analytics/analytics.ts')).toMatch(/\.tab-body[^{]*\{[^}]*display:\s*grid/);
  });
});
```

- [ ] **Step 2: Write the failing Reports tests**

Append to `frontend/src/app/workspaces/reports/reports.spec.ts` (same `componentCss` import, `'../../ui/testing/component-css'`):

```ts
/* -- v256 §1 -- the report body slides in from the side of travel -------- */

describe('Reports tab body slides (v256 §1)', () => {
  function settleSlide(fixture: ComponentFixture<Reports>): void {
    fixture.detectChanges();
    TestBed.tick();
  }
  const body = (fixture: ComponentFixture<Reports>) =>
    host(fixture).querySelector('sb-page [page-primary]') as HTMLElement;

  it('slides the gate report in from the right inside the clipping report body', () => {
    const { fixture, store, http } = create();
    store.resolveTab('attribution').subscribe();
    http.expectOne(URLS.attribution).flush(ok(ATTRIBUTION));
    settleSlide(fixture);
    expect(body(fixture).classList).toContain('report-body');
    expect(body(fixture).classList).toContain('sb-tab-slide');
    expect(body(fixture).querySelector('sb-tab-bar')).toBeNull();
    expect(body(fixture).hasAttribute('data-travel')).toBe(false);

    store.resolveTab('gates').subscribe();
    http.expectOne(URLS.gates).flush(ok(GATES));
    settleSlide(fixture);
    expect(body(fixture).getAttribute('data-travel')).toBe('right');
    expect(body(fixture).querySelector(':scope > sb-async')!.classList).toContain('slide-right');
    expect(body(fixture).lastElementChild!.classList).toContain('disclaimer');
  });

  it('slides back in from the left', () => {
    const { fixture, store, http } = create();
    store.resolveTab('gates').subscribe();
    http.expectOne(URLS.gates).flush(ok(GATES));
    settleSlide(fixture);
    store.resolveTab('attribution').subscribe();
    http.expectOne(URLS.attribution).flush(ok(ATTRIBUTION));
    settleSlide(fixture);
    expect(body(fixture).getAttribute('data-travel')).toBe('left');
    expect(body(fixture).querySelector(':scope > sb-async')!.classList).toContain('slide-left');
  });

  it('keeps every sliding child a block box: the report body is a grid', () => {
    expect(componentCss('app/workspaces/reports/reports.ts')).toMatch(/\.report-body[^{]*\{[^}]*display:\s*grid/);
  });
});
```

Both specs already import `ComponentFixture` and `TestBed` from `@angular/core/testing`.

- [ ] **Step 3: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/analytics/analytics.spec.ts --include src/app/workspaces/reports/reports.spec.ts`
Expected: FAIL -- `expected [...] to contain 'sb-tab-slide'` in the host tests and `null` for `data-travel` in the travel tests. The two `display: grid` pins already pass (they guard the rule, they do not drive the change).

- [ ] **Step 4: Bind the directive in Analytics**

In `frontend/src/app/workspaces/analytics/analytics.ts`:

1. Add the import next to the other `../../ui/` imports:

```ts
import { TabSlide } from '../../ui/motion/tab-slide';
```

2. Add `TabSlide` to the component's `imports` array (after `TabBar`).

3. Below `protected readonly tabs = computed(...)`:

```ts
  /** The visible strip's keys in order: the tab body slides from the side
   *  the reader moved towards (spec v256 §1). */
  protected readonly tabOrder = computed(() => this.tabs().map((tab) => tab.id));
```

4. In the template, replace

```html
      <div page-primary class="tab-body">
```

with

```html
      <!-- v256 §1: only the body slides; the strip and the scope bar stay put. -->
      <div page-primary class="tab-body" [sbTabSlide]="store.tab()" [slideOrder]="tabOrder()">
```

- [ ] **Step 5: Bind the directive in Reports**

In `frontend/src/app/workspaces/reports/reports.ts`:

1. `import { TabSlide } from '../../ui/motion/tab-slide';` and add `TabSlide` to `imports` (keep the array alphabetical: `…, Page, TabBar, TabSlide]`).

2. Directly after the `protected readonly tabs: Tab[] = [ … ];` field (it must come after, field initialisers run in order):

```ts
  /** The strip's keys in order, for the body's slide direction (spec v256 §1). */
  protected readonly tabOrder = this.tabs.map((tab) => tab.id);
```

3. In the template, replace

```html
      <div page-primary class="report-body">
```

with

```html
      <!-- v256 §1: the report and its footer slide; the strip stays put. -->
      <div page-primary class="report-body" [sbTabSlide]="store.tab()" [slideOrder]="tabOrder">
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/analytics/analytics.spec.ts --include src/app/workspaces/reports/reports.spec.ts --include src/app/ui/motion/tab-slide.spec.ts`
Expected: PASS, 0 failed, every existing Analytics and Reports case included.

If a travel test sees `data-travel` but no `slide-*` class, the after-render hook did not run: confirm `settleSlide` calls `TestBed.tick()` after `detectChanges()`, never `whenStable()` (Analytics leaves its tab's requests pending).

Then: `grep -cP "\x08" frontend/src/app/workspaces/analytics/analytics.ts frontend/src/app/workspaces/analytics/analytics.spec.ts frontend/src/app/workspaces/reports/reports.ts frontend/src/app/workspaces/reports/reports.spec.ts` -- every count 0.

- [ ] **Step 7: Check both pages at five widths, frozen and mid-slide**

Build and refresh the local instance (part header), then:

```bash
node frontend/scripts/browse.mjs shots --base http://localhost:1234 --out logs/v256/v256-6 \
  --path "/insights/analytics" --path "/insights/reports" --widths 390,820,1023,1024,1440
node frontend/scripts/browse.mjs shots --base http://localhost:1234 --out logs/v256/v256-6-moved \
  --path "/insights/analytics" --path "/insights/reports" --widths 390,820,1023,1024,1440 \
  --click "sb-tab-bar [role=tab]:nth-of-type(2)"
grep -h "page-scroll-x" logs/v256/v256-6/*.txt logs/v256/v256-6-moved/*.txt
```

Expected: every `page-scroll-x: 0`. Read the `-moved` PNGs at 390: the second tab's body in place, no horizontal scrollbar on the page, the scope bar unmoved above it, focus rings and the v253 halo at the body's left and right edges not cut off (the 10px clip margin). The paused half-way frame is V256-17's audit case `tab-slide`; here, if a shot at 390 shows the page wider than the viewport, stop and return `BLOCKED: tab slide widens the page` with the shot path.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/app/workspaces/analytics/analytics.ts frontend/src/app/workspaces/analytics/analytics.spec.ts \
  frontend/src/app/workspaces/reports/reports.ts frontend/src/app/workspaces/reports/reports.spec.ts
git commit -m "feat(ui): Analytics and Reports tab bodies slide from the side of travel (V256-6)"
```

### Task V256-7: System and Watchlist tab bodies slide

**Model:** sonnet -- two template bindings and their specs against a fixed directive contract; Watchlist's body holds two `@if` branches, so its children change shape per tab.

**Files:**
- Modify: `frontend/src/app/workspaces/system/system.ts` (import `TabSlide`, `tabOrder`, bind on `div[page-primary].tab-body`)
- Modify: `frontend/src/app/workspaces/system/system.spec.ts` (new `describe` at the end)
- Modify: `frontend/src/app/workspaces/watchlist/watchlist.ts` (import `TabSlide`, `tabOrder`, bind on `div[page-primary].tab-body`)
- Modify: `frontend/src/app/workspaces/watchlist/watchlist.spec.ts` (new `describe` at the end)

**Interfaces:**
- Consumes: V256-3 `TabSlide` (`frontend/src/app/ui/motion/tab-slide.ts`): selector `[sbTabSlide]`, `sbTabSlide = input.required<string>()`, `slideOrder = input.required<readonly string[]>()`, host class `sb-tab-slide`, host attribute `data-travel`, class `slide-left` / `slide-right` on the host's direct element children after render. v252 `componentCss`.
- Produces: none (ledger).

Where the host goes (Handoff 10):
- **System**: `<div page-primary class="tab-body">` holds only the `@switch (activeTab())` of five tab components; the strip is a sibling `sb-tab-bar page-scope`, outside. `.tab-body { display: grid; grid-template-columns: minmax(0, 1fr); }`, so each tab host is a blockified grid item. The header actions (`.page-actions`) and the three `sb-confirm-dialog`s sit outside the body and never slide. Strip order is the module constant `TABS` (`scan, providers, settings, logs, users`); Settings is the landing tab, so the first move from it can go either way.
- **Watchlist**: `<div page-primary class="tab-body">` holds the Watchlist branch (`p.error` when a remove failed, then `sb-async` with the table) or the Earnings branch (`sb-async` with the calendar). The strip, the toolbar and the `+ Tag` form are in `[page-scope]`, outside; `sb-panel page-secondary` (Add tickers) is outside too and keeps its `[style.display]` toggle. `.scope, .tab-body { display: grid; … }`, so every child is a blockified grid item. Strip order is the module constant `TABS` (`watchlist`, `earnings`).
- V256-14 later adds `[rowMotion]="true"` to Watchlist's `sb-data-table`; that is a different line of the same template and does not interact with this host.

- [ ] **Step 1: Write the failing System tests**

Append to `frontend/src/app/workspaces/system/system.spec.ts` (add `import { componentCss } from '../../ui/testing/component-css';`, module per this part's header note):

```ts
/* -- v256 §1 -- the open tab slides in from the side of travel ------------ */

describe('System tab body slides (v256 §1)', () => {
  function settleSlide(fixture: ComponentFixture<System>): void {
    fixture.detectChanges();
    TestBed.tick();
  }
  const body = (el: HTMLElement) => el.querySelector('sb-page [page-primary]') as HTMLElement;

  it('makes the tab body the clipping slide host; the strip, actions and dialogs stay outside', async () => {
    const { el } = await mount();
    expect(body(el).classList).toContain('tab-body');
    expect(body(el).classList).toContain('sb-tab-slide');
    expect(body(el).querySelector('sb-tab-bar, sb-confirm-dialog, [data-action]')).toBeNull();
    expect(body(el).hasAttribute('data-travel')).toBe(false);
    expect(body(el).querySelector(':scope > sb-settings-tab')!.className).not.toMatch(/slide-/);
  });

  it('slides Logs in from the right of Settings, and Scan in from the left', async () => {
    const { fixture, el } = await mount();
    fixture.componentRef.setInput('tab', 'logs');
    settleSlide(fixture);
    expect(body(el).getAttribute('data-travel')).toBe('right');
    expect(body(el).querySelector(':scope > sb-logs-tab')!.classList).toContain('slide-right');
    fixture.componentRef.setInput('tab', 'scan');
    settleSlide(fixture);
    expect(body(el).getAttribute('data-travel')).toBe('left');
    expect(body(el).querySelector(':scope > sb-scan-tab')!.classList).toContain('slide-left');
  });

  it('slides nothing for an unknown ?tab=, which lands on Settings again', async () => {
    const { fixture, el } = await mount();
    fixture.componentRef.setInput('tab', 'nonsense');
    settleSlide(fixture);
    expect(body(el).hasAttribute('data-travel')).toBe(false);
    expect(body(el).querySelector(':scope > sb-settings-tab')!.className).not.toMatch(/slide-/);
  });

  it('keeps every sliding child a block box: the tab body is a grid', () => {
    expect(componentCss('app/workspaces/system/system.ts')).toMatch(/\.tab-body[^{]*\{[^}]*display:\s*grid/);
  });
});
```

The unknown-tab case holds because `activeTab()` maps `nonsense` back to `settings`, so the directive sees the same key again (a repeat slides nothing, V256-3).

- [ ] **Step 2: Write the failing Watchlist tests**

Append to `frontend/src/app/workspaces/watchlist/watchlist.spec.ts` (add the same `componentCss` import, `'../../ui/testing/component-css'`). `signInAs`, `role`, `ticker`, `FakeLiveValues`, `RouteTitleService`, `installDialogPolyfill`, the interceptors, `patchState` and `unprotected` are already module-level imports or helpers of this spec:

```ts
/* -- v256 §1 -- the tab body slides in from the side of travel ----------- */

describe('Watchlist tab body slides (v256 §1)', () => {
  function mountTabs(): ComponentFixture<Watchlist> {
    installDialogPolyfill();
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideRouter([]),
        provideHttpClient(withInterceptors([authInterceptor, errorInterceptor, loadingInterceptor])),
        provideHttpClientTesting(),
        { provide: LiveValuesStore, useClass: FakeLiveValues },
        WatchlistStore,
      ],
    });
    signInAs(role);
    const fixture = TestBed.createComponent(Watchlist);
    TestBed.inject(RouteTitleService).set('Watchlist', 'The symbols being scanned');
    patchState(unprotected(TestBed.inject(WatchlistStore)), {
      tickers: [ticker({ symbol: 'NVDA' }), ticker({ symbol: 'AAPL', next_earnings_date: '2026-11-02' })],
      loaded: true,
    });
    settleSlide(fixture);
    return fixture;
  }
  function settleSlide(fixture: ComponentFixture<Watchlist>): void {
    fixture.detectChanges();
    TestBed.tick();
  }
  const body = (fixture: ComponentFixture<Watchlist>) =>
    (fixture.nativeElement as HTMLElement).querySelector('sb-page [page-primary]') as HTMLElement;

  it('makes the tab body the clipping slide host; strip, toolbar and Add tickers stay outside', () => {
    const fixture = mountTabs();
    expect(body(fixture).classList).toContain('tab-body');
    expect(body(fixture).classList).toContain('sb-tab-slide');
    expect(body(fixture).querySelector('sb-tab-bar, sb-toolbar, .add-panel')).toBeNull();
    expect(body(fixture).hasAttribute('data-travel')).toBe(false);
  });

  it('slides Earnings in from the right and the table back in from the left', () => {
    const fixture = mountTabs();
    fixture.componentRef.setInput('tab', 'earnings');
    settleSlide(fixture);
    expect(body(fixture).getAttribute('data-travel')).toBe('right');
    const earnings = body(fixture).querySelector(':scope > sb-async')!;
    expect(earnings.querySelector('sb-earnings-calendar')).toBeTruthy();
    expect(earnings.classList).toContain('slide-right');

    fixture.componentRef.setInput('tab', 'watchlist');
    settleSlide(fixture);
    expect(body(fixture).getAttribute('data-travel')).toBe('left');
    const table = body(fixture).querySelector(':scope > sb-async')!;
    expect(table.querySelector('sb-data-table')).toBeTruthy();
    expect(table.classList).toContain('slide-left');
  });

  it('keeps every sliding child a block box: the tab body is a grid', () => {
    expect(componentCss('app/workspaces/watchlist/watchlist.ts')).toMatch(/\.tab-body[^{]*\{[^}]*display:\s*grid/);
  });
});
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/system/system.spec.ts --include src/app/workspaces/watchlist/watchlist.spec.ts`
Expected: FAIL -- the host tests miss `sb-tab-slide` and the travel tests read `null` for `data-travel`. The `display: grid` pins and the unknown-tab case already pass.

- [ ] **Step 4: Bind the directive in System**

In `frontend/src/app/workspaces/system/system.ts`:

1. `import { TabSlide } from '../../ui/motion/tab-slide';` beside the other `../../ui/` imports, and add `TabSlide` to the component's `imports` array after `TabBar`.

2. Below `protected readonly tabs = TABS;`:

```ts
  /** The strip's keys in order, for the body's slide direction (spec v256 §1). */
  protected readonly tabOrder = TABS.map((tab) => tab.id);
```

3. In the template, replace

```html
      <div page-primary class="tab-body">
```

with

```html
      <!-- v256 §1: only the body slides; the strip and the header commands stay put. -->
      <div page-primary class="tab-body" [sbTabSlide]="activeTab()" [slideOrder]="tabOrder">
```

- [ ] **Step 5: Bind the directive in Watchlist**

In `frontend/src/app/workspaces/watchlist/watchlist.ts`:

1. `import { TabSlide } from '../../ui/motion/tab-slide';` beside the other `../../ui/` imports, and add `TabSlide` to the component's `imports` array.

2. Below `protected readonly tabs = TABS;`:

```ts
  /** The strip's keys in order, for the body's slide direction (spec v256 §1). */
  protected readonly tabOrder = TABS.map((tab) => tab.id);
```

3. In the template, the `page-primary` element is introduced by the comment "v195 §5.2: the page's main table (or, on Earnings, its calendar) is the primary panel. One element; the tab switch is inside it." Replace the line under it

```html
      <div page-primary class="tab-body">
```

with

```html
      <div page-primary class="tab-body" [sbTabSlide]="activeTab()" [slideOrder]="tabOrder">
```

and add one sentence to the end of that comment: `v256 §1: the tab switch slides this element's children in from the side of travel.`

- [ ] **Step 6: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/system/system.spec.ts --include src/app/workspaces/watchlist/watchlist.spec.ts --include src/app/ui/motion/tab-slide.spec.ts`
Expected: PASS, 0 failed, every existing System and Watchlist case included (the v195 "shows the earnings calendar as the primary panel" and "Add tickers hidden in place" cases read the same elements and are unaffected).

Then: `grep -cP "\x08" frontend/src/app/workspaces/system/system.ts frontend/src/app/workspaces/system/system.spec.ts frontend/src/app/workspaces/watchlist/watchlist.ts frontend/src/app/workspaces/watchlist/watchlist.spec.ts` -- every count 0.

- [ ] **Step 7: Check both pages at five widths**

Build and refresh the local instance (part header), then:

```bash
node frontend/scripts/browse.mjs shots --base http://localhost:1234 --out logs/v256/v256-7 \
  --path "/system" --path "/watchlist" --widths 390,820,1023,1024,1440
node frontend/scripts/browse.mjs shots --base http://localhost:1234 --out logs/v256/v256-7-moved \
  --path "/system" --path "/watchlist" --widths 390,820,1023,1024,1440 \
  --click "sb-tab-bar [role=tab]:nth-of-type(2)"
grep -h "page-scroll-x" logs/v256/v256-7/*.txt logs/v256/v256-7-moved/*.txt
```

Expected: every `page-scroll-x: 0`. Read the `-moved` PNGs: System's Providers tab and Watchlist's Earnings calendar in place, the Watchlist table's sticky header still pinned when scrolled (`overflow: clip` is not a scroll container), the Earnings calendar's own horizontal scroller (if any at 390) scrolling inside the body rather than widening the page. A page wider than the viewport at any width: stop and return `BLOCKED: tab slide widens the page` with the shot path.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/app/workspaces/system/system.ts frontend/src/app/workspaces/system/system.spec.ts \
  frontend/src/app/workspaces/watchlist/watchlist.ts frontend/src/app/workspaces/watchlist/watchlist.spec.ts
git commit -m "feat(ui): System and Watchlist tab bodies slide from the side of travel (V256-7)"
```

### Task V256-8: Trade detail tab body slides (strip stays put)

**Model:** sonnet -- one wrapper element in a large template whose strip and body share a parent; the spec fixture needs the trade fetched first.

**Files:**
- Modify: `frontend/src/app/workspaces/trades/trade-detail.ts` (import `TabSlide`, `tabOrder`, wrap the `sb-async` in `div.tab-pane[sbTabSlide]`)
- Modify: `frontend/src/app/workspaces/trades/trade-detail.spec.ts` (new `describe` at the end)

**Interfaces:**
- Consumes: V256-3 `TabSlide` (`frontend/src/app/ui/motion/tab-slide.ts`): selector `[sbTabSlide]`, `sbTabSlide = input.required<string>()`, `slideOrder = input.required<readonly string[]>()`, host class `sb-tab-slide`, host attribute `data-travel`, class `slide-left` / `slide-right` on the host's direct element children after render. v252 `componentCss`.
- Produces: none (ledger). The new wrapper class `tab-pane` is local to this template.

Where the host goes (Handoff 10): in Trade detail the strip is **inside** the primary element -- `<div page-primary class="tab-body">` holds `<sb-tab-bar>` and then `<sb-async>` (whose content is the `@switch (activeTab())` over `overview`, `why`, `chart`, `journal`). Putting the directive on `.tab-body` would slide the strip with its content, which the index forbids. So the task wraps only the `sb-async`:

```html
<div page-primary class="tab-body">
  <sb-tab-bar … />
  <div class="tab-pane" [sbTabSlide]="activeTab()" [slideOrder]="tabOrder">
    <sb-async …> @switch (activeTab()) { … } </sb-async>
  </div>
</div>
```

Why this needs no CSS:
- `.tab-pane` is a `div`, so it is a block box and, as a child of the `display: grid` `.tab-body` (`grid-template-columns: minmax(0, 1fr)`), a grid item stretched to the column exactly as `sb-async` was. The track's minimum is `0`, so the item's content cannot force the column wider, and the gap between strip and body (`gap: var(--section-gap)`) is unchanged because there are still two grid items.
- The sliding child is `sb-async`, whose own style is `:host { display: block; position: relative; }` (`ui/async.ts`), so the transform applies. It survives a tab switch (only its projected content changes), which is V256-3's reflow-restart path.
- Before editing, confirm nothing targets the `sb-async` as a direct child of `.tab-body` or `[page-primary]` (it would no longer match): `git grep -n "tab-body >\|page-primary\] >" -- frontend/src/app/workspaces/trades`. Expected: no output. A hit: move that selector to `.tab-pane >` in the same change and add the file to this task's commit.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/workspaces/trades/trade-detail.spec.ts`, change `import { TestBed } from '@angular/core/testing';` to `import { ComponentFixture, TestBed } from '@angular/core/testing';`, add `import { componentCss } from '../../ui/testing/component-css';` (module per this part's header note), and append:

```ts
/* -- v256 §1 -- the tab body slides; the strip above it stays put ---------- */

describe('TradeDetail tab body slides (v256 §1)', () => {
  let backend: HttpTestingController;
  beforeEach(() => {
    installDialogPolyfill();
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideRouter([]),
        provideHttpClient(withInterceptors([loadingInterceptor, errorInterceptor, authInterceptor])),
        provideHttpClientTesting(),
        { provide: LiveValuesStore, useClass: FakeLiveValues },
        TradeDetailStore,
        ChartStore,
        { provide: EventStream, useValue: new FakeEventStream() },
      ],
    });
    signInAs(role);
    backend = TestBed.inject(HttpTestingController);
  });

  function settleSlide(fixture: ComponentFixture<TradeDetail>): void {
    fixture.detectChanges();
    TestBed.tick();
  }
  function mountLoaded(): ComponentFixture<TradeDetail> {
    const fixture = TestBed.createComponent(TradeDetail);
    fixture.componentRef.setInput('id', ID);
    fixture.componentRef.setInput('tab', 'overview');
    fixture.detectChanges();
    backend.expectOne(`/api/v1/trades/${ID}`).flush(tradeResponse(DETAIL));
    settleSlide(fixture);
    return fixture;
  }
  const primary = (fixture: ComponentFixture<TradeDetail>) =>
    (fixture.nativeElement as HTMLElement).querySelector('sb-page [page-primary]') as HTMLElement;
  const pane = (fixture: ComponentFixture<TradeDetail>) =>
    primary(fixture).querySelector(':scope > .tab-pane') as HTMLElement;

  it('wraps only the body in the clipping slide host; the strip stays a sibling above it', () => {
    const fixture = mountLoaded();
    expect([...primary(fixture).children].map((c) => c.tagName.toLowerCase())).toEqual(['sb-tab-bar', 'div']);
    expect(primary(fixture).classList).not.toContain('sb-tab-slide');
    expect(pane(fixture).classList).toContain('sb-tab-slide');
    expect(pane(fixture).querySelector('sb-tab-bar')).toBeNull();
    expect([...pane(fixture).children].map((c) => c.tagName.toLowerCase())).toEqual(['sb-async']);
    expect(pane(fixture).hasAttribute('data-travel')).toBe(false);
  });

  it('slides Journal in from the right and Why back in from the left', () => {
    const fixture = mountLoaded();
    fixture.componentRef.setInput('tab', 'journal');
    settleSlide(fixture);
    expect(pane(fixture).getAttribute('data-travel')).toBe('right');
    expect(pane(fixture).querySelector(':scope > sb-async')!.classList).toContain('slide-right');

    fixture.componentRef.setInput('tab', 'why');
    settleSlide(fixture);
    expect(pane(fixture).getAttribute('data-travel')).toBe('left');
    const body = pane(fixture).querySelector(':scope > sb-async')!;
    expect(body.classList).toContain('slide-left');
    expect(body.classList).not.toContain('slide-right');
  });

  it('slides nothing when a legacy ?tab= lands on the tab already open', () => {
    const fixture = mountLoaded();
    fixture.componentRef.setInput('tab', 'plan'); // LEGACY_TABS: plan -> overview
    settleSlide(fixture);
    expect(pane(fixture).hasAttribute('data-travel')).toBe(false);
  });

  it('slides a block box: sb-async is display block', () => {
    expect(componentCss('app/ui/async.ts')).toMatch(/:host\s*\{[^}]*display:\s*block/);
  });
});
```

Notes for the implementer: the `why` tab requests `/api/v1/analytics/strategies` on first arrival, and the `chart`/`journal` bodies may request their own data; the tests leave those requests pending on purpose (no `whenStable`, no `verify()` in this file). The legacy case relies on the router redirect effect only navigating (`provideRouter([])` has no route to land on), so `activeTab()` stays `overview` and the directive sees a repeat.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/trades/trade-detail.spec.ts`
Expected: FAIL -- the wrapper test sees the children `['sb-tab-bar', 'sb-async']` and `pane()` is `null` in the travel tests. The `display: block` pin already passes.

- [ ] **Step 3: Wrap the body**

In `frontend/src/app/workspaces/trades/trade-detail.ts`:

1. `import { TabSlide } from '../../ui/motion/tab-slide';` beside the other `../../ui/` imports, and add `TabSlide` to the component's `imports` array.

2. Below `protected readonly tabs = TABS;`:

```ts
  /** The strip's keys in order, for the body's slide direction (spec v256 §1). */
  protected readonly tabOrder = TABS.map((tab) => tab.id);
```

3. In the template, after the `<sb-tab-bar [tabs]="tabs" [active]="activeTab()" (activeChange)="goToTab($event)" />` line and the long comment that follows it ("Not in the plan's own file list for this wave …"), open the wrapper directly before `<sb-async`:

```html
        <!-- v256 §1: only the body slides, never the strip above it, so the
             clip host wraps the sb-async rather than sitting on .tab-body. -->
        <div class="tab-pane" [sbTabSlide]="activeTab()" [slideOrder]="tabOrder">
        <sb-async
```

and close it directly after the matching `</sb-async>` (the one that ends the `@switch (activeTab())` block, immediately before the `</div>` that closes `.tab-body`):

```html
        </sb-async>
        </div>
      </div>
```

Keep the existing indentation of the `sb-async` block as it is (do not re-indent ~170 lines; the diff stays reviewable). Confirm the nesting with: `node -e "const s=require('fs').readFileSync('frontend/src/app/workspaces/trades/trade-detail.ts','utf8');const a=s.indexOf('class=\"tab-pane\"'),b=s.indexOf('</sb-async>',a);console.log(a>0&&s.slice(b,b+40).replace(/\s+/g,' '))"` -- prints `</sb-async> </div> </div>` followed by the next template text.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/trades/trade-detail.spec.ts --include src/app/ui/motion/tab-slide.spec.ts`
Expected: PASS, 0 failed, every existing Trade detail case included (they query by descendant selectors such as `sb-page [page-primary] sb-trade-plan-card` and `[data-area="breakdown"]`, which still match through the wrapper).

Then: `grep -cP "\x08" frontend/src/app/workspaces/trades/trade-detail.ts frontend/src/app/workspaces/trades/trade-detail.spec.ts` -- both 0.

- [ ] **Step 5: Check the page at five widths**

Build and refresh the local instance (part header). Pick a trade id from the local replica's Trades page (any row's link `/trades/<id>`; a closed trade shows every tab's content), then:

```bash
node frontend/scripts/browse.mjs shots --base http://localhost:1234 --out logs/v256/v256-8 \
  --path "/trades/<id>" --widths 390,820,1023,1024,1440
node frontend/scripts/browse.mjs shots --base http://localhost:1234 --out logs/v256/v256-8-moved \
  --path "/trades/<id>" --widths 390,820,1023,1024,1440 --click "sb-tab-bar [role=tab]:nth-of-type(3)"
grep -h "page-scroll-x" logs/v256/v256-8/*.txt logs/v256/v256-8-moved/*.txt
```

Expected: every `page-scroll-x: 0`. Read the PNGs: the strip in the same place in both runs, the Chart tab's body under it in `-moved`, the overview card grid at 390 and 1440 laid out exactly as before the change (the wrapper adds no gap and no width), the outcome strip above the strip untouched. A page wider than the viewport at any width: stop and return `BLOCKED: tab slide widens the page` with the shot path.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/workspaces/trades/trade-detail.ts frontend/src/app/workspaces/trades/trade-detail.spec.ts
git commit -m "feat(ui): Trade detail tab body slides under a fixed strip (V256-8)"
```

### Task V256-9: Dashboard: positions-table lifecycle tabs and market movers slide

**Model:** sonnet -- two wrapper elements on dashboard panels whose strip and body share a parent; the positions table's body survives the switch, so the restart path is the one under test.

**Files:**
- Modify: `frontend/src/app/workspaces/dashboard/positions-table.ts` (import `TabSlide`, `tabOrder`, wrap the `sb-async` in `div.positions-pane[sbTabSlide]`)
- Modify: `frontend/src/app/workspaces/dashboard/positions-table.spec.ts` (new `it`s at the end of `describe('positions table')`)
- Modify: `frontend/src/app/workspaces/dashboard/panels/market-movers.ts` (import `TabSlide`, `tabOrder`, wrap `ul.movers` in `div.movers-pane[sbTabSlide]`)
- Modify: `frontend/src/app/workspaces/dashboard/panels/market-movers.spec.ts` (new `describe` at the end)

**Interfaces:**
- Consumes: V256-3 `TabSlide` (`frontend/src/app/ui/motion/tab-slide.ts`): selector `[sbTabSlide]`, `sbTabSlide = input.required<string>()`, `slideOrder = input.required<readonly string[]>()`, host class `sb-tab-slide`, host attribute `data-travel`, class `slide-left` / `slide-right` on the host's direct element children after render. v252 `componentCss`.
- Produces: none (ledger). V256-14 later adds `[rowMotion]="true"` to the positions table's `sb-data-table` (same file, Parallelisation edge V256-9 -> V256-14); this task does not touch that element's bindings, so V256-14 applies on top without conflict.

Where the hosts go (Handoff 10):
- **Positions table** (`sb-positions-table`): its template is `<sb-tab-bar>` then `<sb-async>` (holding `.table-head` and the `sb-data-table`), both direct children of the `:host { display: block; }`. A tab switch changes `rows()` and the query, not a template branch, so "the content" is the `sb-async`, which **survives** the switch: V256-3 restarts the slide on it with one reflow. The task wraps the `sb-async` in `div.positions-pane`. The sliding child `sb-async` is `:host { display: block; position: relative; }` (`ui/async.ts`), so the transform applies. The order is `POSITION_TABS` (lifecycle order `PENDING, ACTIVE, PARTIAL, CLOSED, CANCELLED`, never re-sorted by count), so it is a module-level constant, not derived from the `tabs()` computed whose labels change with every count.
- **Market movers** (`sb-market-movers`): inside `sb-panel [divided]`, `<sb-tab-bar>` then `ul.movers` (`display: grid` list, `margin: var(--space-8) 0 0`). The task wraps `ul.movers` in `div.movers-pane`; the `ul` is a block box and survives the switch (its `@for` rows change), the same restart path. The `ul`'s top margin still collapses through the wrapper (`overflow: clip` does not start a block formatting context, and the wrapper has no border or padding), so the spacing under the strip does not move.
- Both rows sets keep their own animations off: the slide is on the wrapper's child, never on `tr`/`li` (row motion is V256-11 … V256-14).

- [ ] **Step 1: Write the failing positions-table tests**

In `frontend/src/app/workspaces/dashboard/positions-table.spec.ts`, add `import { componentCss } from '../../ui/testing/component-css';` (module per this part's header note) and append inside `describe('positions table', () => { … })`, after its last `it`:

```ts
  /* v256 §1: the table body slides from the side of travel; the strip stays put. */
  const pane = (f: ReturnType<typeof mount>) =>
    (f.nativeElement as HTMLElement).querySelector(':scope > .positions-pane') as HTMLElement;

  it('wraps only the table body in the clipping slide host', () => {
    const f = mount();
    TestBed.tick();
    const host = f.nativeElement as HTMLElement;
    expect([...host.children].map((c) => c.tagName.toLowerCase())).toEqual(['sb-tab-bar', 'div']);
    expect(pane(f).classList).toContain('sb-tab-slide');
    expect([...pane(f).children].map((c) => c.tagName.toLowerCase())).toEqual(['sb-async']);
    expect(pane(f).hasAttribute('data-travel')).toBe(false);
  });

  it('slides the same body in from the right for Closed and from the left for Pending', () => {
    const f = mount();
    TestBed.tick();
    const body = pane(f).querySelector(':scope > sb-async')!;
    clickTab(f, 'CLOSED');
    TestBed.tick();
    expect(pane(f).getAttribute('data-travel')).toBe('right');
    expect(pane(f).querySelector(':scope > sb-async')).toBe(body); // survives the switch
    expect(body.classList).toContain('slide-right');
    clickTab(f, 'PENDING');
    TestBed.tick();
    expect(pane(f).getAttribute('data-travel')).toBe('left');
    expect([...body.classList].filter((c) => c.startsWith('slide-'))).toEqual(['slide-left']);
  });

  it('slides nothing when the open tab is clicked again', () => {
    const f = mount();
    TestBed.tick();
    clickTab(f, 'ACTIVE');
    TestBed.tick();
    expect(pane(f).hasAttribute('data-travel')).toBe(false);
  });

  it('slides a block box: sb-async is display block', () => {
    expect(componentCss('app/ui/async.ts')).toMatch(/:host\s*\{[^}]*display:\s*block/);
  });
```

(`clickTab` already calls `f.detectChanges()`; `TestBed.tick()` after it runs the after-render hook. `ACTIVE` is the opening tab, and `choose()` returns early on it, so the key never changes.)

- [ ] **Step 2: Write the failing market-movers tests**

Append to `frontend/src/app/workspaces/dashboard/panels/market-movers.spec.ts` (`ComponentFixture`, `TestBed`, `beforeEach` and `provideZonelessChangeDetection` are already imported there):

```ts
/* -- v256 §1 -- the list slides from the side of travel; the strip stays put -- */

describe('market movers list slides (v256 §1)', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });
  const pane = (f: ComponentFixture<MarketMovers>) =>
    (f.nativeElement as HTMLElement).querySelector('.movers-pane') as HTMLElement;
  const rows = [tape({ symbol: 'A', change_pct: 2.69 }), tape({ symbol: 'D', change_pct: -3.4 })];

  it('wraps only the list in the clipping slide host, the strip outside it', () => {
    const f = mount({ rows });
    TestBed.tick();
    expect(pane(f).classList).toContain('sb-tab-slide');
    expect(pane(f).querySelector('sb-tab-bar')).toBeNull();
    expect([...pane(f).children].map((c) => `${c.tagName.toLowerCase()}.${c.classList[0]}`)).toEqual(['ul.movers']);
    expect(pane(f).previousElementSibling!.tagName.toLowerCase()).toBe('sb-tab-bar');
    expect(pane(f).hasAttribute('data-travel')).toBe(false);
  });

  it('slides losers in from the right and gainers back from the left, on the same list', () => {
    const f = mount({ rows });
    TestBed.tick();
    const list = pane(f).querySelector(':scope > ul.movers')!;
    click(f, 'losers');
    TestBed.tick();
    expect(pane(f).getAttribute('data-travel')).toBe('right');
    expect(list.classList).toContain('slide-right');
    expect(symbols(f)).toEqual(['D']);
    click(f, 'gainers');
    TestBed.tick();
    expect(pane(f).getAttribute('data-travel')).toBe('left');
    expect(pane(f).querySelector(':scope > ul.movers')).toBe(list);
    expect([...list.classList].filter((c) => c.startsWith('slide-'))).toEqual(['slide-left']);
  });
});
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/dashboard/positions-table.spec.ts --include src/app/workspaces/dashboard/panels/market-movers.spec.ts`
Expected: FAIL -- `pane()` is `null` (no wrapper yet), so the host and travel tests throw on `classList`. The `display: block` pin already passes.

- [ ] **Step 4: Wrap the positions-table body**

In `frontend/src/app/workspaces/dashboard/positions-table.ts`:

1. `import { TabSlide } from '../../ui/motion/tab-slide';` beside the other `../../ui/` imports, and change the component's `imports` to `[Async, TabBar, TabSlide, DataTable, RouterLink]`.

2. Directly after the `POSITION_TABS` constant:

```ts
/** The strip's keys in lifecycle order, for the body's slide direction
 *  (spec v256 §1). Ids only: the labels carry live counts. */
const POSITION_TAB_ORDER: readonly string[] = POSITION_TABS.map((tab) => tab.id);
```

3. In the class, below `protected readonly active = signal<string>('ACTIVE');`:

```ts
  protected readonly tabOrder = POSITION_TAB_ORDER;
```

4. In the template, wrap the `<sb-async …> … </sb-async>` block:

```html
    <sb-tab-bar [tabs]="tabs()" [active]="active()" (activeChange)="choose($event)" />

    <!-- v256 §1: the table body slides from the side of travel; the strip stays put. -->
    <div class="positions-pane" [sbTabSlide]="active()" [slideOrder]="tabOrder">
    <sb-async [loading]="async().loading" [error]="async().error" [empty]="false"
```

and after the closing `</sb-async>`:

```html
    </sb-async>
    </div>
```

Leave the `sb-async` block's own indentation as it is.

- [ ] **Step 5: Wrap the market-movers list**

In `frontend/src/app/workspaces/dashboard/panels/market-movers.ts`:

1. `import { TabSlide } from '../../../ui/motion/tab-slide';` and change `imports: [Panel, TabBar]` to `imports: [Panel, TabBar, TabSlide]`.

2. In the class, below `protected readonly tabs = [ … ];`:

```ts
  /** The strip's keys in order, for the list's slide direction (spec v256 §1). */
  protected readonly tabOrder = this.tabs.map((tab) => tab.id);
```

3. In the template, wrap the list:

```html
      <sb-tab-bar [tabs]="tabs" [active]="active()" (activeChange)="active.set($any($event))" />
      <!-- v256 §1: the list slides from the side of travel; the strip stays put. -->
      <div class="movers-pane" [sbTabSlide]="active()" [slideOrder]="tabOrder">
        <ul class="movers">
          …the existing @for / @empty block, unchanged…
        </ul>
      </div>
```

Indent the `ul` block one level (it is 12 lines).

- [ ] **Step 6: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/dashboard/positions-table.spec.ts --include src/app/workspaces/dashboard/panels/market-movers.spec.ts --include src/app/workspaces/dashboard/dashboard.spec.ts --include src/app/ui/motion/tab-slide.spec.ts`
Expected: PASS, 0 failed (the dashboard spec mounts both panels; its descendant selectors still match through the wrappers).

Then: `grep -cP "\x08" frontend/src/app/workspaces/dashboard/positions-table.ts frontend/src/app/workspaces/dashboard/positions-table.spec.ts frontend/src/app/workspaces/dashboard/panels/market-movers.ts frontend/src/app/workspaces/dashboard/panels/market-movers.spec.ts` -- every count 0.

- [ ] **Step 7: Check the dashboard at five widths**

Build and refresh the local instance (part header), then:

```bash
node frontend/scripts/browse.mjs shots --base http://localhost:1234 --out logs/v256/v256-9 \
  --path "/dashboard" --widths 390,820,1023,1024,1440
node frontend/scripts/browse.mjs shots --base http://localhost:1234 --out logs/v256/v256-9-moved \
  --path "/dashboard" --widths 390,820,1023,1024,1440 --click "sb-positions-table sb-tab-bar [role=tab]:nth-of-type(4)"
node frontend/scripts/browse.mjs shots --base http://localhost:1234 --out logs/v256/v256-9-movers \
  --path "/dashboard" --widths 390,820,1023,1024,1440 --clip "sb-market-movers" \
  --click "sb-market-movers sb-tab-bar [role=tab]:nth-of-type(2)"
grep -h "page-scroll-x" logs/v256/v256-9/*.txt logs/v256/v256-9-moved/*.txt logs/v256/v256-9-movers/*.txt
```

Expected: every `page-scroll-x: 0`. Read the PNGs: the positions table's phone icon-only strip at 390 unmoved above the Closed tab's body, the table's pinned first column and sticky header intact, and the movers panel's gap under its strip the same in both runs. A page wider than the viewport at any width: stop and return `BLOCKED: tab slide widens the page` with the shot path.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/app/workspaces/dashboard/positions-table.ts frontend/src/app/workspaces/dashboard/positions-table.spec.ts \
  frontend/src/app/workspaces/dashboard/panels/market-movers.ts frontend/src/app/workspaces/dashboard/panels/market-movers.spec.ts
git commit -m "feat(ui): dashboard positions tabs and market movers slide from the side of travel (V256-9)"
```

### Task V256-10: Calendar day breakdown slides

**Model:** haiku -- one wrapper element and one constant in a single file, the pattern already shown in V256-8 and V256-9, tests in an existing fixture.

**Files:**
- Modify: `frontend/src/app/workspaces/calendar/day/calendar-day.ts` (import `TabSlide`, `tabOrder`, wrap `.table-wrap` in `div.breakdown-slide[sbTabSlide]`)
- Modify: `frontend/src/app/workspaces/calendar/day/calendar-day.spec.ts` (new `describe` at the end)

**Interfaces:**
- Consumes: V256-3 `TabSlide` (`frontend/src/app/ui/motion/tab-slide.ts`): selector `[sbTabSlide]`, `sbTabSlide = input.required<string>()`, `slideOrder = input.required<readonly string[]>()`, host class `sb-tab-slide`, host attribute `data-travel`, class `slide-left` / `slide-right` on the host's direct element children after render.
- Produces: none (ledger).

Where the host goes (Handoff 10): the "What drove it" panel (`sb-panel page-secondary … class="drove-panel" [divided]="true"`) holds `<sb-tab-bar [tabs]="tabs" [active]="dimension()" …>` (Strategy, Horizon, Direction, Exit), then `<div class="table-wrap"><table class="breakdown">…</table></div>`, then `<p class="win-note">`. The tab picks the breakdown dimension (`dimension = signal<DayBreakdownDimension>('strategy')`), so the table's rows change while `.table-wrap` survives.

The host must **wrap** `.table-wrap`, not sit on it: `.table-wrap { overflow-x: auto; }` is the table's horizontal scroller and its own rule beats the global `.sb-tab-slide { overflow: clip }` (higher specificity), so a host on `.table-wrap` would not clip, and translating its child table 16px would grow the scroller's `scrollWidth` mid-slide (a scrollbar flashing on a phone). With the wrapper, the whole scroller moves as one block inside a clipping parent, and its own scroll width never changes. The child `.table-wrap` is a `div`, so the transform applies. The win-rate note below stays outside and does not slide (it does not change with the dimension).

- [ ] **Step 1: Write the failing tests**

Append to `frontend/src/app/workspaces/calendar/day/calendar-day.spec.ts` (`open`, `el`, `click`, `ComponentFixture` and `TestBed` are already defined or imported in this file):

```ts
/* -- v256 §1 -- the breakdown slides from the side of travel; the strip stays put -- */

describe('CalendarDayPage breakdown slides (v256 §1)', () => {
  const slide = (fixture: ComponentFixture<CalendarDayPage>) =>
    el(fixture).querySelector('.drove-panel .breakdown-slide') as HTMLElement;
  async function pick(fixture: ComponentFixture<CalendarDayPage>, label: string): Promise<void> {
    await click(fixture, 'sb-tab-bar button', label);
    TestBed.tick();
  }

  it('wraps the table scroller in the clipping slide host; strip and note stay outside', async () => {
    const fixture = await open('2026-08-05');
    TestBed.tick();
    expect(slide(fixture).classList).toContain('sb-tab-slide');
    expect([...slide(fixture).children].map((c) => c.className)).toEqual(['table-wrap']);
    expect(el(fixture).querySelector('.table-wrap')!.classList).not.toContain('sb-tab-slide');
    expect(slide(fixture).querySelector('sb-tab-bar, .win-note')).toBeNull();
    expect(slide(fixture).previousElementSibling!.tagName.toLowerCase()).toBe('sb-tab-bar');
    expect(slide(fixture).hasAttribute('data-travel')).toBe(false);
  });

  it('slides Horizon in from the right and Strategy back from the left, on the same scroller', async () => {
    const fixture = await open('2026-08-05');
    TestBed.tick();
    const wrap = slide(fixture).querySelector(':scope > .table-wrap')!;
    await pick(fixture, 'Horizon');
    expect(slide(fixture).getAttribute('data-travel')).toBe('right');
    expect(wrap.classList).toContain('slide-right');
    expect([...el(fixture).querySelectorAll('.breakdown-row .key')].map((k) => k.textContent?.trim())).toEqual(['4w']);
    await pick(fixture, 'Strategy');
    expect(slide(fixture).getAttribute('data-travel')).toBe('left');
    expect(slide(fixture).querySelector(':scope > .table-wrap')).toBe(wrap);
    expect([...wrap.classList].filter((c) => c.startsWith('slide-'))).toEqual(['slide-left']);
  });

  it('slides nothing when the open dimension is picked again', async () => {
    const fixture = await open('2026-08-05');
    TestBed.tick();
    await pick(fixture, 'Strategy');
    expect(slide(fixture).hasAttribute('data-travel')).toBe(false);
    expect(slide(fixture).querySelector(':scope > .table-wrap')!.className).toBe('table-wrap');
  });
});
```

The `['4w']` row set is the one the existing "What drove it" test already expects for Horizon on `2026-08-05`; it proves the slide wraps the same table the dimension feeds.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/calendar/day/calendar-day.spec.ts`
Expected: FAIL -- `slide()` is `null`, so each test throws reading `classList`.

- [ ] **Step 3: Wrap the scroller**

In `frontend/src/app/workspaces/calendar/day/calendar-day.ts`:

1. `import { TabSlide } from '../../../ui/motion/tab-slide';` beside the other `../../../ui/` imports, and add `TabSlide` to the component's `imports` array.

2. Below `protected readonly tabs = TABS;`:

```ts
  /** The strip's keys in order, for the breakdown's slide direction (spec v256 §1). */
  protected readonly tabOrder = TABS.map((tab) => tab.id);
```

3. In the template, the breakdown opens on one line: `<div class="table-wrap"><table class="breakdown">` and closes with `</table></div>`. Change the opening line to

```html
        <!-- v256 §1: wrap the scroller, never sit on it: .table-wrap scrolls
             sideways, so the clip and the slide belong to its parent. -->
        <div class="breakdown-slide" [sbTabSlide]="dimension()" [slideOrder]="tabOrder"><div class="table-wrap"><table class="breakdown">
```

and the closing line to

```html
        </table></div></div>
```

Before saving, confirm that nothing else selects `.table-wrap` by position: `git grep -n "> .table-wrap\|drove-panel .table-wrap" -- frontend/src/app/workspaces/calendar` -- expected no output.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/calendar/day/calendar-day.spec.ts --include src/app/ui/motion/tab-slide.spec.ts`
Expected: PASS, 0 failed, every existing calendar-day case included (they select `.breakdown thead th`, `.breakdown-row .key` and `.win-note` by descendant, which still match).

Then: `grep -cP "\x08" frontend/src/app/workspaces/calendar/day/calendar-day.ts frontend/src/app/workspaces/calendar/day/calendar-day.spec.ts` -- both 0.

- [ ] **Step 5: Check the page at five widths**

Build and refresh the local instance (part header). Pick a day with closed trades from the local replica's Calendar page (`/calendar`, any day cell with a P&L links to `/calendar/<YYYY-MM-DD>`), then:

```bash
node frontend/scripts/browse.mjs shots --base http://localhost:1234 --out logs/v256/v256-10 \
  --path "/calendar/<date>" --widths 390,820,1023,1024,1440 --clip ".drove-panel"
node frontend/scripts/browse.mjs shots --base http://localhost:1234 --out logs/v256/v256-10-moved \
  --path "/calendar/<date>" --widths 390,820,1023,1024,1440 --clip ".drove-panel" \
  --click ".drove-panel sb-tab-bar [role=tab]:nth-of-type(4)"
grep -h "page-scroll-x" logs/v256/v256-10/*.txt logs/v256/v256-10-moved/*.txt
```

Expected: every `page-scroll-x: 0`. Read the clipped PNGs: the Exit breakdown under an unmoved strip in `-moved`, the table's own sideways scroll at 390 still inside the panel, the win-rate note in the same place. A page wider than the viewport at any width: stop and return `BLOCKED: tab slide widens the page` with the shot path.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/workspaces/calendar/day/calendar-day.ts frontend/src/app/workspaces/calendar/day/calendar-day.spec.ts
git commit -m "feat(ui): calendar day breakdown slides from the side of travel (V256-10)"
```
