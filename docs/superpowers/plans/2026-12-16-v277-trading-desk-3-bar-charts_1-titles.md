# v277 — Trading desk, release 3, part 1: the heading signal and the static subtitles

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-16-v277-trading-desk-design-system-design.md](../specs/2026-12-16-v277-trading-desk-design-system-design.md) (§3.1 and "Brief-time corrections, release 3", items 1, 2 and 19)
**Index:** [2026-12-16-v277-trading-desk-3-bar-charts_0-index.md](2026-12-16-v277-trading-desk-3-bar-charts_0-index.md) — Global Constraints, Parallelisation, the task ledger and the Handoff bind every task here.

Tasks V277-54, V277-55, V277-56, V277-56b. Release 2 (V277-18..V277-53) is merged before V277-54 starts. These four tasks change no `<h1>`: `sb-page` still draws it until V277-58. They give `RouteTitleService` the heading (the record's name when a page sets one, else the route title), make `document.title` follow it, delete every static subtitle, and move every page spec's heading assertion onto the service, so the move of the `<h1>` into the bar (V277-58) breaks no page spec.

Commands run from the worktree root. The narrow frontend run is
`node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include <spec path relative to frontend/>` (several `--include`s allowed). Never `cd frontend`; never the full suite.

# Phase 26: the heading lives in the title service

### Task V277-54: `RouteTitleService.heading`; `document.title` follows it

**Model:** sonnet — one service and its spec, but a root `effect` and the router's title timing must be read right.

**Files:**
- Modify: `frontend/src/app/routing/route-title.service.ts` (`RouteTitleService`, `SubtitleTitleStrategy`)
- Test: `frontend/src/app/routing/route-title.service.spec.ts`

**Interfaces:**
- Consumes: nothing from earlier tasks. `RouteTitleService` today (verified on `main`): `title`, `subtitle`, `detail` signals, `set(title: string, subtitle: string | null, path: string | null = null)`, `setDetail(detail: string | null)`; `SubtitleTitleStrategy.updateTitle` calls `set(...)` then `document.setTitle(title)` when the title is non-empty.
- Produces: `RouteTitleService.heading: Signal<string>` = `detail() ?? title()`. The bar's `h1.bar-title` (V277-58) and `routeHeading()` (V277-56) read it. The title strategy writes the route title through `set(...)`, then writes `heading()` into `document.title`, and an effect keeps `document.title` on `heading()` afterwards (a detail page's `setDetail` runs after the router's update). Format unchanged: the bare string, no suffix; an empty heading leaves the last `document.title`.
- This task keeps the `subtitle` argument and the class name `SubtitleTitleStrategy`; V277-55 deletes the first and renames the second.

**Why the effect and the synchronous write both exist:** the router calls `updateTitle` after it activates the route, then the page's own effect calls `setDetail` (ticker, calendar day, guide, trade and plan detail). The strategy's synchronous write covers navigation; the effect covers the later `setDetail`. The synchronous write must use `heading()`, not the bare title: a query-only navigation (`/trades/812?tab=plan`) keeps the detail, `heading()` does not change, so the effect would not re-run and the tab would be left on "Trade detail".

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/routing/route-title.service.spec.ts`, add the import and append two describes inside `describe('route title service', ...)`, after the existing `describe('the breadcrumb detail segment (v195 Phase 3)', ...)`:

```ts
import { Title } from '@angular/platform-browser';
```

```ts
  describe('the heading (v277 §3.1, correction 1)', () => {
    it('is the route title while no detail is set', async () => {
      await router.navigateByUrl('/trades/812');
      expect(titles.heading()).toBe('Trade detail');
    });

    it('is the detail once a page sets one, and the title again when it clears', async () => {
      await router.navigateByUrl('/trades/812');
      titles.setDetail('NVDA #812');
      expect(titles.heading()).toBe('NVDA #812');
      titles.setDetail('');
      expect(titles.heading()).toBe('Trade detail');
    });

    it('falls back to the route title on a move to another page', async () => {
      await router.navigateByUrl('/trades/812');
      titles.setDetail('NVDA #812');
      await router.navigateByUrl('/dashboard');
      expect(titles.heading()).toBe('Dashboard');
    });
  });

  describe('document.title follows the heading (v277 correction 1)', () => {
    const tabTitle = (): string => TestBed.inject(Title).getTitle();

    it('takes the route title on navigation', async () => {
      await router.navigateByUrl('/dashboard');
      expect(tabTitle()).toBe('Dashboard');
    });

    it('takes the detail a page sets after the router updated the title', async () => {
      await router.navigateByUrl('/trades/812');
      titles.setDetail('NVDA #812');
      TestBed.tick();
      expect(tabTitle()).toBe('NVDA #812');
    });

    it('keeps the detail across a query-only navigation', async () => {
      await router.navigateByUrl('/trades/812');
      titles.setDetail('NVDA #812');
      TestBed.tick();
      await router.navigateByUrl('/trades/812?tab=plan');
      TestBed.tick();
      expect(tabTitle()).toBe('NVDA #812');
    });

    it('goes back to the route title on a move to another record', async () => {
      await router.navigateByUrl('/trades/812');
      titles.setDetail('NVDA #812');
      TestBed.tick();
      await router.navigateByUrl('/trades/813');
      TestBed.tick();
      expect(tabTitle()).toBe('Trade detail');
    });

    it('leaves the last title in place for an empty heading', async () => {
      await router.navigateByUrl('/dashboard');
      titles.set('', null);
      TestBed.tick();
      expect(tabTitle()).toBe('Dashboard');
    });
  });
```

- [ ] **Step 2: Run them to see them fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/routing/route-title.service.spec.ts`
Expected: FAIL — `titles.heading is not a function` in the heading describe; `expected 'Trade detail' to be 'NVDA #812'` in "takes the detail a page sets ..." and "keeps the detail across a query-only navigation". The other tests pass.

- [ ] **Step 3: Implement**

In `frontend/src/app/routing/route-title.service.ts`:

Change the core import to:

```ts
import { Injectable, Signal, computed, effect, inject, signal } from '@angular/core';
```

Add the signal after `readonly detail ...` (line 32 on `main`), and extend the class comment's last paragraph with one line:

```ts
  /** v277 §3.1, correction 1: the page's one heading -- the record a detail
   *  page named through setDetail ('NVDA #812', a long date, a chapter),
   *  else the route title. The bar's h1 and document.title both read it. */
  readonly heading: Signal<string> = computed(() => this._detail() ?? this._title());
```

Replace the strategy's body (keep its name and its doc comment's first sentence; add the second paragraph):

```ts
/** Reads `title` the way Angular already does, and `data.subtitle` from the
 *  deepest activated route that defines one. Still sets `document.title`:
 *  this replaces the default strategy rather than sitting beside it.
 *
 *  v277 correction 1: `document.title` is the heading, not the bare route
 *  title. The router updates the title after it activates the route, and a
 *  detail page names its record later (setDetail, from its own effect), so
 *  an effect keeps the tab on the heading from then on. */
@Injectable({ providedIn: 'root' })
export class SubtitleTitleStrategy extends TitleStrategy {
  private readonly document = inject(Title);
  private readonly titles = inject(RouteTitleService);

  constructor() {
    super();
    effect(() => {
      const heading = this.titles.heading();
      if (heading) this.document.setTitle(heading);
    });
  }

  override updateTitle(snapshot: RouterStateSnapshot): void {
    const title = this.buildTitle(snapshot) ?? '';
    this.titles.set(title, subtitleOf(snapshot.root), pathOf(snapshot.url));
    // heading(), not title: a query-only navigation keeps the detail, the
    // heading does not change, and the effect would not run again.
    const heading = this.titles.heading();
    if (heading) this.document.setTitle(heading);
  }
}
```

- [ ] **Step 4: Run the spec, and the specs that provide the strategy**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/routing/route-title.service.spec.ts --include src/app/shell/breadcrumb.spec.ts --include src/app/app.routes.spec.ts`
Expected: PASS, 0 failed.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/routing/route-title.service.ts frontend/src/app/routing/route-title.service.spec.ts
git commit -m "feat(v277): RouteTitleService.heading, and document.title follows it (V277-54)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V277-55: Static subtitles deleted

**Model:** sonnet — many files, each edit small, but a missed `set()` caller compiles and silently passes its subtitle as a path.

**Files:**
- Modify: `frontend/src/app/routing/route-title.service.ts`, `frontend/src/app/routing/route-title.service.spec.ts`
- Modify: `frontend/src/app/app.config.ts`, `frontend/src/app/app.routes.ts` (16 `data: { subtitle: ... }` lines), `frontend/src/app/app.routes.spec.ts`
- Modify: `frontend/src/app/ui/page.ts`, `frontend/src/app/ui/page.component.scss`, `frontend/src/app/ui/page.spec.ts`
- Modify: `frontend/src/app/workspaces/calendar/day/calendar-day.ts`, `.../calendar-day.component.scss`, `.../calendar-day.spec.ts`
- Modify: `frontend/src/app/workspaces/credit/credit.ts`, `frontend/src/app/workspaces/credit/credit.spec.ts`
- Modify (callers of the old `set(title, subtitle[, path])`): `frontend/src/testing/route-crumb.contract.ts`, `frontend/src/app/shell/breadcrumb.spec.ts` (imports the strategy), and the 14 workspace specs in the table of Step 3e
- Unchanged, checked: `frontend/src/app/ui/title-usage.spec.ts` — its `subtitle="a"` (line 70) is a regex fixture for "names that only end in title", not a route subtitle

**Interfaces:**
- Consumes: `RouteTitleService.heading` and the strategy's effect (V277-54).
- Produces: `RouteTitleService.set(title: string, path: string | null = null): void`; no `subtitle` signal, no `subtitleOf`; `HeadingTitleStrategy` (renamed from `SubtitleTitleStrategy`, same body minus the subtitle); `Page` without `description` input, `descriptionText` or `p.description` (its `heading` input and `<h1>` stay until V277-58); `CREDIT_DESCRIPTION` deleted; calendar day's `p.day-caption` (`PAPER_CAPTION`) is the first child of its `[page-kpis]` element.

- [ ] **Step 1: Write the failing tests**

(a) `frontend/src/app/app.routes.spec.ts` — add after the `it.each(...)('declares %s with ...')` test of the "v202 section routes and redirects" describe:

```ts
  it('declares no static subtitle on any route (v277 correction 19)', () => {
    expect(routes.filter((route) => route.data?.['subtitle'] !== undefined).map((route) => route.path)).toEqual([]);
    expect(readFileSync(join(process.cwd(), 'src/app/app.routes.ts'), 'utf8')).not.toContain('subtitle');
  });
```

(b) `frontend/src/app/routing/route-title.service.spec.ts` — replace the three subtitle tests ('publishes the active route title and subtitle', 'updates both on navigation', 'clears the subtitle on a route that has none, rather than keeping the last') with:

```ts
  it('publishes the active route title', async () => {
    await router.navigateByUrl('/dashboard');
    expect(titles.title()).toBe('Dashboard');
  });

  it('updates it on navigation', async () => {
    await router.navigateByUrl('/dashboard');
    await router.navigateByUrl('/system/versions');
    expect(titles.title()).toBe('Versions');
  });

  it('carries no subtitle: the static page subtitles are gone (v277 correction 19)', () => {
    expect('subtitle' in titles).toBe(false);
  });
```

(c) `frontend/src/app/ui/page.spec.ts` — replace the first test ("renders the page's one h1 from the route title, and the route subtitle as its description") and delete 'renders no description element when there is none' (this one covers it):

```ts
  it("renders the page's one h1 from the route title, and no description line (v277 correction 19)", async () => {
    TestBed.inject(RouteTitleService).set('Risk');
    const { el } = await render(RouteTitled);
    expect(el.querySelectorAll('h1')).toHaveLength(1);
    expect(el.querySelector('header.bar .heading h1.title')!.textContent!.trim()).toBe('Risk');
    expect(el.querySelector('header.bar .heading p')).toBeNull();
    expect(pageCss).not.toContain('.description');
  });
```

(d) `frontend/src/app/workspaces/calendar/day/calendar-day.spec.ts` — add inside `describe('CalendarDayPage on sb-page (v195 Phase 4, §5.2)', ...)`, after 'names the day as the breadcrumb detail segment':

```ts
  it('opens its content with the paper caption, and draws no description line (v277 correction 19)', async () => {
    const root = el(await open('2026-08-05'));
    const kpis = root.querySelector('sb-page [page-kpis]')!;
    expect(kpis.firstElementChild!.matches('p.day-caption')).toBe(true);
    expect(kpis.firstElementChild!.textContent!.trim()).toBe(PAPER_CAPTION);
    expect(root.querySelector('sb-page header.bar .heading p')).toBeNull();
  });
```

- [ ] **Step 2: Run them to see them fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/app.routes.spec.ts --include src/app/routing/route-title.service.spec.ts --include src/app/ui/page.spec.ts --include src/app/workspaces/calendar/day/calendar-day.spec.ts`
Expected: FAIL — the routes test lists 16 paths; `'subtitle' in titles` is true; page.spec finds `p.description`; the calendar-day test finds no `p.day-caption`.

- [ ] **Step 3: Implement**

(a) `frontend/src/app/routing/route-title.service.ts`:
- Delete `private readonly _subtitle = ...`, `readonly subtitle: ...` and the whole `subtitleOf` function with its comment. Drop `ActivatedRouteSnapshot` from the router import.
- `set` becomes:

```ts
  set(title: string, path: string | null = null): void {
    this._title.set(title);
    if (path === null || path !== this.path) this._detail.set(null);
    this.path = path;
  }
```

- The class comment's first line becomes `The active route's title, its detail and the heading made of them, as signals -- v85 D4, v277 §3.1.` (keep the rest).
- Rename the strategy and drop the subtitle from its call and comment:

```ts
/** Reads `title` the way Angular already does and hands it to
 *  RouteTitleService. Still sets `document.title`: this replaces the
 *  default strategy rather than sitting beside it.
 *
 *  v277 correction 1: `document.title` is the heading, not the bare route
 *  title. The router updates the title after it activates the route, and a
 *  detail page names its record later (setDetail, from its own effect), so
 *  an effect keeps the tab on the heading from then on. */
@Injectable({ providedIn: 'root' })
export class HeadingTitleStrategy extends TitleStrategy {
```

and in `updateTitle`: `this.titles.set(title, pathOf(snapshot.url));`.

(b) `frontend/src/app/routing/route-title.service.spec.ts`: import and provide `HeadingTitleStrategy`; drop the `data: { subtitle: ... }` of the three test routes (`dashboard`, `system/versions`, `trades/:id`); `titles.set('Somewhere', null)` → `titles.set('Somewhere')`; V277-54's `titles.set('', null)` → `titles.set('')`.

(c) `frontend/src/app/app.config.ts`: `import { HeadingTitleStrategy } from './routing/route-title.service';`, `{ provide: TitleStrategy, useClass: HeadingTitleStrategy },`, and the comment above it becomes:

```ts
    // v85 D4, v277 §3.1: publishes the active route's title and heading as
    // signals for the shell's top bar, and keeps document.title on the heading.
```

`frontend/src/app/shell/breadcrumb.spec.ts` lines 9 and 93: `SubtitleTitleStrategy` → `HeadingTitleStrategy`.

(d) `frontend/src/app/app.routes.ts`: delete all 16 lines of the form `data: { subtitle: '...' },` (the `dashboard`, `trades`, `calendar`, `trades/:id`, `plans/:id`, `watchlist`, `watchlist/:symbol`, `risk`, `system/versions`, `system`, `insights/analytics`, `insights/research`, `insights/reports`, `guide`, `credit` and `ui` entries; every one is a single-key `data`). Delete nothing else.

(e) `frontend/src/app/app.routes.spec.ts`:
- Import line 18: `import { CREDIT_TITLE, CreditPage } from './workspaces/credit/credit';`
- 'serves the plan page behind the auth guard (v151)': delete `expect(route?.data?.['subtitle']).toBe('Why this plan, and how it is going');`.
- 'serves Research and Reports as real pages, with no placeholder left': delete `expect(String(route?.data?.['subtitle'])).not.toMatch(/planned/i);` (the `planned` check on the children stays).
- The `it.each` drops its third column and its subtitle line:

```ts
  it.each([
    ['calendar', 'Calendar'],
    ['insights/analytics', 'Analytics'],
    ['insights/research', 'Research'],
    ['insights/reports', 'Reports'],
    ['guide', 'Guide'],
    ['system/versions', 'Versions'],
  ])('declares %s with its section title', (path, title) => {
    const route = routes.find((r) => r.path === path);
    expect(route?.title).toBe(title);
    // v207: the System routes are admin-only; every other section is authGuard alone.
    expect(route?.canMatch).toEqual(path.startsWith('system') ? [authGuard, adminGuard] : [authGuard]);
  });
```

- The credit test becomes:

```ts
  it('titles the page with CREDIT_TITLE, and loads CreditPage', async () => {
    expect(credit()?.title).toBe(CREDIT_TITLE);
    expect(await credit()!.loadComponent!()).toBe(CreditPage);
  });
```

(f) `frontend/src/app/ui/page.ts`:
- Template: the `.heading` div holds only `<h1 class="title">{{ headingText() }}</h1>` and `<sb-as-of-mark />`; delete the `@if (descriptionText(); as text) { <p class="description">...</p> }` block.
- Delete the `description` input and `descriptionText`.
- Doc comment: item 1 becomes `1. Header: the page's one \`<h1>\` and the reserved "as of" line of a page served from page memory (\`sb-as-of-mark\`, v249) on the left, \`[page-actions]\` on the right.` (keep the destructive-control sentences); the paragraph on the words becomes `Its words default to the route's \`title\`, the string the breadcrumb and \`document.title\` already use; \`heading\` overrides it. Static subtitles are gone (v277 correction 19).`

`frontend/src/app/ui/page.component.scss`: delete the `.description { ... }` rule.

`frontend/src/app/ui/page.spec.ts` (besides Step 1c):
- `PrimaryOnly`'s template: `<sb-page heading="Risk">`.
- 'lets the heading and description inputs win over the route' becomes:

```ts
  it('lets the heading input win over the route', async () => {
    TestBed.inject(RouteTitleService).set('Something else');
    const { el } = await render(PrimaryOnly);
    expect(el.querySelector('h1')!.textContent!.trim()).toBe('Risk');
  });
```

- 'reserves the "as of" line directly under the h1, inside the heading (v249)': `set('Risk')`, and the children are `['h1', 'sb-as-of-mark']`.
- Every remaining `set('<title>', null)` or `set('<title>', '<text>')` → `set('<title>')` (lines 121, 143, 145, 209, 232, 255 on `main`).

(g) Calendar day. Before deleting page.component.scss's `.description`, copy its declarations (as release 1 left them; on `main` today: `max-width: min(65ch, 100%); color: var(--text-muted); font-size: var(--text-body);`, with `margin: var(--space-4) 0 0`). In `frontend/src/app/workspaces/calendar/day/calendar-day.ts`:
- The comment above `<sb-page>` becomes: `v195 Phase 4, §5.2: the long date is the page's one h1. v277 correction 19: the paper caption carries data, so it stays, first in the content, on a day with no trades too. The breadcrumb's detail segment is the long date; its Calendar crumb links back. No scope bar on a detail route.`
- `<sb-page [heading]="title()" [description]="caption">` → `<sb-page [heading]="title()">`.
- The KPI element opens with the caption, outside the `@if`:

```html
      <div page-kpis class="summary">
        <p class="day-caption">{{ caption }}</p>
        @if (store.day(); as day) {
```

In `calendar-day.component.scss`, after the `.summary, .day-body` rule:

```scss
/* v277 correction 19: the paper caption opens the content, where sb-page's
   description line used to sit under the title. */
.day-caption {
  margin: 0;
  max-width: min(65ch, 100%);
  color: var(--text-muted);
  font-size: var(--text-body);
}
```

(use the copied tokens if release 1 renamed any). In `calendar-day.spec.ts`, the two `'sb-page p.description'` selectors ('shows the paper caption, the long date and the seven tiles, R explained'; 'shows a 404 day as the empty state, with working prev/next and the caption') become `'sb-page [page-kpis] > p.day-caption'`. Its h1 lines are V277-56's.

(h) Credit. `frontend/src/app/workspaces/credit/credit.ts`: delete the `CREDIT_DESCRIPTION` export and `protected readonly description = CREDIT_DESCRIPTION;`; `<sb-page [heading]="title" [description]="description">` → `<sb-page [heading]="title">`. `credit.spec.ts`: drop `CREDIT_DESCRIPTION` from the line-19 import; in 'titles itself without a route, and shows a skeleton while the profile loads' replace `expect(el().textContent).toContain(CREDIT_DESCRIPTION);` with `expect(q('sb-page header.bar .heading p')).toBeNull();`.

(i) `frontend/src/testing/route-crumb.contract.ts`: `titles.set(title, null, '/somewhere-else');` → `titles.set(title, '/somewhere-else');`.

(j) The workspace specs that call `set(title, subtitle)`: drop the second argument, keep the title.

| File | Line(s) on `main` | Becomes |
|---|---|---|
| `workspaces/analytics/analytics.spec.ts` | 113 | `.set('Analytics')` |
| `workspaces/calendar/calendar.spec.ts` | 1146 | `.set('Calendar')` |
| `workspaces/dashboard/dashboard.spec.ts` | 246 | `.set('Dashboard')` |
| `workspaces/gallery/gallery.spec.ts` | 298 | `.set('UI gallery')` |
| `workspaces/plans/plan-detail.spec.ts` | 420 | `.set('Plan detail')` |
| `workspaces/reports/reports.spec.ts` | 145 | `.set('Reports')` |
| `workspaces/research/research.spec.ts` | 214 | `.set('Research')` |
| `workspaces/risk/risk.spec.ts` | 479, 968 | `.set('Risk')` |
| `workspaces/system/system.spec.ts` | 38 | `.set('System')` |
| `workspaces/trades/trade-detail.spec.ts` | 1251 | `.set('Trade detail')` |
| `workspaces/trades/trades.spec.ts` | 917 | `.set('Trades')` |
| `workspaces/versions/versions.spec.ts` | 317 | `.set('Versions')` |
| `workspaces/watchlist/ticker-detail.spec.ts` | 130; 159 | `.set('Ticker detail')`; `titles.set('Ticker detail', '/somewhere-else')` |
| `workspaces/watchlist/watchlist.spec.ts` | 718, 914 | `.set('Watchlist')` |

In `ticker-detail.spec.ts` also delete line 148, `expect(page.querySelector('sb-page .description')!...toBe('One symbol, in depth');`.

- [ ] **Step 4: Prove no caller is left on the old signature**

Run: `git grep -nE "(RouteTitleService\)|titles)\.set\(" -- frontend/src`
Expected: every hit has one argument, or a second argument starting with `'/` (ticker-detail.spec, route-crumb.contract). Then:
`git grep -nE "subtitle|SubtitleTitleStrategy|CREDIT_DESCRIPTION|descriptionText" -- frontend/src/app/routing frontend/src/app/app.routes.ts frontend/src/app/app.config.ts frontend/src/app/ui/page.ts frontend/src/app/workspaces frontend/src/testing frontend/src/app/shell/breadcrumb.spec.ts`
Expected: no output.

- [ ] **Step 5: Run the narrow set**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/app.routes.spec.ts --include src/app/routing/route-title.service.spec.ts --include src/app/ui/page.spec.ts --include src/app/workspaces/calendar/day/calendar-day.spec.ts --include src/app/workspaces/credit/credit.spec.ts --include src/app/shell/breadcrumb.spec.ts --include src/app/workspaces/analytics/analytics.spec.ts --include src/app/workspaces/calendar/calendar.spec.ts --include src/app/workspaces/dashboard/dashboard.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts --include src/app/workspaces/plans/plan-detail.spec.ts --include src/app/workspaces/reports/reports.spec.ts --include src/app/workspaces/research/research.spec.ts --include src/app/workspaces/risk/risk.spec.ts --include src/app/workspaces/system/system.spec.ts --include src/app/workspaces/trades/trade-detail.spec.ts --include src/app/workspaces/trades/trades.spec.ts --include src/app/workspaces/versions/versions.spec.ts --include src/app/workspaces/watchlist/ticker-detail.spec.ts --include src/app/workspaces/watchlist/watchlist.spec.ts --include src/app/workspaces/credit/public-credit.spec.ts --include src/app/ui/title-usage.spec.ts --include src/app/ui/headings.spec.ts --include src/app/ui/type-gates.spec.ts --include src/app/ui/scss-foundation.spec.ts`
Expected: PASS, 0 failed.

- [ ] **Step 6: Commit (two scoped commits)**

```bash
git add frontend/src/app/routing/route-title.service.ts frontend/src/app/routing/route-title.service.spec.ts frontend/src/app/app.config.ts frontend/src/app/app.routes.ts frontend/src/app/app.routes.spec.ts frontend/src/app/shell/breadcrumb.spec.ts frontend/src/testing/route-crumb.contract.ts frontend/src/app/workspaces/*/*.spec.ts
git commit -m "refactor(v277): route subtitles deleted; set(title, path), HeadingTitleStrategy (V277-55)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
git add frontend/src/app/ui/page.ts frontend/src/app/ui/page.component.scss frontend/src/app/ui/page.spec.ts frontend/src/app/workspaces/calendar/day frontend/src/app/workspaces/credit/credit.ts frontend/src/app/workspaces/credit/credit.spec.ts
git commit -m "refactor(v277): sb-page draws no description; calendar day's caption opens its content (V277-55)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

If the first commit's glob picks up `credit.spec.ts` or `calendar-day.spec.ts` early, that is fine; check `git status` is clean after the second.

### Task V277-56: Page specs read the heading from the service (part A)

**Model:** sonnet — nine large specs, each edit local, but the detail pages' timing (heading before and after the record loads) must be asserted, not assumed.

**Files:**
- Create: `frontend/src/app/testing/route-heading.ts`
- Modify: `frontend/src/app/workspaces/dashboard/dashboard.spec.ts`, `frontend/src/app/workspaces/risk/risk.spec.ts`, `frontend/src/app/workspaces/trades/trade-detail.spec.ts`, `frontend/src/app/workspaces/plans/plan-detail.spec.ts`, `frontend/src/app/workspaces/trades/trades.spec.ts`, `frontend/src/app/workspaces/calendar/calendar.spec.ts`, `frontend/src/app/workspaces/calendar/day/calendar-day.spec.ts`, `frontend/src/app/workspaces/watchlist/ticker-detail.spec.ts`, `frontend/src/app/workspaces/watchlist/watchlist.spec.ts`
- Modify: `tests/.audit-keep.toml` (six `[keep]` keys name the renamed tests)

**Interfaces:**
- Consumes: `RouteTitleService.heading` (V277-54); `set(title, path = null)` (V277-55); the detail pages' existing `setDetail` effects (trade detail `tradeCrumb`, plan detail, ticker detail `detailCrumb`, calendar day's long date — unchanged here).
- Produces: `routeHeading(): string` in `frontend/src/app/testing/route-heading.ts` (reads `TestBed.inject(RouteTitleService).heading()`); V277-56b imports it. After this task none of the nine specs selects an `h1` or counts `h1`s: every assertion holds before and after V277-58 moves the `<h1>` into the bar, and the "exactly one `<h1>`" rule becomes one shell test there.

**The rule for every rewrite:** a page that shows its route's title asserts `routeHeading()` equals the title the spec handed `set(...)` — which proves the page set no detail over it. A detail page asserts the record's name (and, where the record loads later, the route title before it). Keep each test's other assertions (`sb-section-head` absent, and so on).

- [ ] **Step 1: Rewrite the heading tests**

Each file gains `import { routeHeading } from '<relative>/testing/route-heading';` (`'../../testing/route-heading'` from `workspaces/<area>/`, `'../../../testing/route-heading'` from `workspaces/calendar/day/`).

`dashboard.spec.ts`, describe 'Dashboard states', the test 'renders the route title as the one h1, from sb-page' becomes:

```ts
  it('heads the page with the route title, through RouteTitleService', () => {
    const { fixture } = seed();
    TestBed.inject(RouteTitleService).set('Dashboard');
    fixture.detectChanges();
    expect(routeHeading()).toBe('Dashboard');
  });
```

and in 'opens the close-all menu from the header and closes it on an outside click', the outside click no longer lands on the `<h1>`:

```ts
    // An outside click: the heading block stays in sb-page when the h1 moves to the bar (V277-58).
    el.querySelector<HTMLElement>('sb-page header.bar .heading')!.click();
```

`risk.spec.ts`, 'renders the route title as the one h1, from sb-page, and no section head' becomes:

```ts
  it('heads the page with the route title, and draws no section head', async () => {
    const fixture = await render();
    TestBed.inject(RouteTitleService).set('Risk');
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect(routeHeading()).toBe('Risk');
    expect(el.querySelector('sb-section-head')).toBeNull();
  });
```

`trade-detail.spec.ts`, 'renders the route title as the one h1, from sb-page' becomes:

```ts
  it('heads the page with the route title, then the trade once it loads', () => {
    const { fixture } = mount('ACTIVE', false);
    expect(routeHeading()).toBe('Trade detail');
    backend.expectOne(`/api/v1/trades/${ID}`).flush(tradeResponse(DETAIL, 'ACTIVE'));
    fixture.detectChanges();
    expect(routeHeading()).toBe('AAPL #ffffff');
  });
```

`plan-detail.spec.ts`, 'renders the route title as the one h1, from sb-page' becomes:

```ts
  it('heads the page with the plan, by the short id the Trades list shows', () => {
    mount();
    expect(routeHeading()).toBe('AAPL #444444');
  });
```

`trades.spec.ts`, 'renders the route title as the one h1, from sb-page' becomes:

```ts
  it('heads the page with the route title, through RouteTitleService', () => {
    mountPage();
    expect(routeHeading()).toBe('Trades');
  });
```

`calendar.spec.ts`, 'renders the route title as the one h1, from sb-page' becomes:

```ts
  it('heads the page with the route title, and draws no section head', async () => {
    const fixture = seed();
    TestBed.inject(RouteTitleService).set('Calendar');
    await fixture.whenStable();
    fixture.detectChanges();
    expect(routeHeading()).toBe('Calendar');
    expect(el(fixture).querySelector('sb-section-head')).toBeNull();
  });
```

`calendar-day.spec.ts`:
- In 'shows the paper caption, the long date and the seven tiles, R explained', `expect(text(el(fixture), 'sb-page h1.title')).toBe('Wednesday, August 5, 2026');` → `expect(routeHeading()).toBe('Wednesday, August 5, 2026');`.
- In the two router-harness tests (the one that reads the filter params from the URL, and 'asks for the new day when the date in the URL changes'), `expect(text(harness.routeNativeElement!, 'sb-page h1.title')).toBe(<date>);` → `expect(routeHeading()).toBe(<date>);` with the same date (`'Wednesday, August 5, 2026'`, `'Monday, August 10, 2026'`).
- 'renders the long date as the one h1' becomes:

```ts
  it('heads the page with the long date, and draws no date heading of its own', async () => {
    const root = el(await open('2026-08-05'));
    expect(routeHeading()).toBe('Wednesday, August 5, 2026');
    expect(root.querySelector('h2.long-date')).toBeNull();
    expect(root.querySelector('p.caption')).toBeNull();
  });
```

`ticker-detail.spec.ts`:
- 'titles the page with the symbol, as its one h1' becomes:

```ts
  it('heads the page with the symbol', () => {
    mountDetail();
    expect(routeHeading()).toBe('NVDA');
  });
```

- In 'follows the symbol when the route reuses the page for another ticker', `expect(el(fixture).querySelector('sb-page h1.title')!.textContent!.trim()).toBe('MSFT');` → `expect(routeHeading()).toBe('MSFT');`.

`watchlist.spec.ts`, 'renders the route title as the one h1, from sb-page' becomes:

```ts
  it('heads the page with the route title, and draws no section head', () => {
    const el = mountPage();
    expect(routeHeading()).toBe('Watchlist');
    expect(el.querySelector('sb-section-head')).toBeNull();
  });
```

If a local helper (`el`, `page`) becomes unused in a file, delete it; the build fails on nothing, but leave no dead helper.

- [ ] **Step 2: Run them to see them fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/dashboard/dashboard.spec.ts --include src/app/workspaces/trades/trade-detail.spec.ts`
Expected: FAIL — the import `../../testing/route-heading` does not resolve.

- [ ] **Step 3: Create the helper**

`frontend/src/app/testing/route-heading.ts`:

```ts
import { TestBed } from '@angular/core/testing';

import { RouteTitleService } from '../routing/route-title.service';

/**
 * The page's heading as the shell's bar draws it (v277 §3.1, correction 1):
 * the detail a page named through setDetail, else the route title.
 *
 * Page specs assert this rather than an `<h1>`: the one `<h1>` moves from
 * sb-page into the bar (V277-58), and a single shell test owns "exactly one
 * h1 per route". The assertion holds on either side of that move.
 */
export function routeHeading(): string {
  return TestBed.inject(RouteTitleService).heading();
}
```

- [ ] **Step 4: Rename the audit-keep keys of the renamed tests**

In `tests/.audit-keep.toml` (`[keep]`), change only the key, keep each value:

| Old key (after `::`) | New key (after `::`) |
|---|---|
| `Calendar on sb-page (v195 Phase 4, §5.2) > renders the route title as the one h1, from sb-page` | `Calendar on sb-page (v195 Phase 4, §5.2) > heads the page with the route title, and draws no section head` |
| `Dashboard states > renders the route title as the one h1, from sb-page` | `Dashboard states > heads the page with the route title, through RouteTitleService` |
| `Trades on sb-page (v195 Phase 4, §5.2) > renders the route title as the one h1, from sb-page` | `Trades on sb-page (v195 Phase 4, §5.2) > heads the page with the route title, through RouteTitleService` |
| `Watchlist on sb-page (v195 Phase 4, §5.2) > renders the route title as the one h1, from sb-page` | `Watchlist on sb-page (v195 Phase 4, §5.2) > heads the page with the route title, and draws no section head` |
| `PlanDetail on sb-page (v195 Phase 4, §5.2, §1.4) > renders the route title as the one h1, from sb-page` | `PlanDetail on sb-page (v195 Phase 4, §5.2, §1.4) > heads the page with the plan, by the short id the Trades list shows` |
| `TradeDetail on sb-page (v195 Phase 4, §5.2, §1.4) > renders the route title as the one h1, from sb-page` | `TradeDetail on sb-page (v195 Phase 4, §5.2, §1.4) > heads the page with the route title, then the trade once it loads` |

The path before `::` is the spec's path (`frontend/src/app/workspaces/calendar/calendar.spec.ts`, `.../dashboard/dashboard.spec.ts`, `.../trades/trades.spec.ts`, `.../watchlist/watchlist.spec.ts`, `.../plans/plan-detail.spec.ts`, `.../trades/trade-detail.spec.ts`). If a describe name differs from the table, copy the one in the spec file.

- [ ] **Step 5: Prove no heading assertion is left on an `<h1>`**

Run: `git grep -nE "querySelector(All)?\([^)]*h1|h1\.title|'h1'|one h1" -- frontend/src/app/workspaces/dashboard/dashboard.spec.ts frontend/src/app/workspaces/risk/risk.spec.ts frontend/src/app/workspaces/trades/trade-detail.spec.ts frontend/src/app/workspaces/plans/plan-detail.spec.ts frontend/src/app/workspaces/trades/trades.spec.ts frontend/src/app/workspaces/calendar/calendar.spec.ts frontend/src/app/workspaces/calendar/day/calendar-day.spec.ts frontend/src/app/workspaces/watchlist/ticker-detail.spec.ts frontend/src/app/workspaces/watchlist/watchlist.spec.ts`
Expected: no output. Then `git grep -n "renders the route title as the one h1" -- tests/.audit-keep.toml` prints only the analytics, research, reports and versions keys (V277-56b's).

- [ ] **Step 6: Run the nine specs and the keep-list check**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/dashboard/dashboard.spec.ts --include src/app/workspaces/risk/risk.spec.ts --include src/app/workspaces/trades/trade-detail.spec.ts --include src/app/workspaces/plans/plan-detail.spec.ts --include src/app/workspaces/trades/trades.spec.ts --include src/app/workspaces/calendar/calendar.spec.ts --include src/app/workspaces/calendar/day/calendar-day.spec.ts --include src/app/workspaces/watchlist/ticker-detail.spec.ts --include src/app/workspaces/watchlist/watchlist.spec.ts`
Expected: PASS, 0 failed.

Run: `python scripts/dev/testrun.py file tests/dev/test_audit_protect.py`
Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/testing/route-heading.ts frontend/src/app/workspaces/dashboard/dashboard.spec.ts frontend/src/app/workspaces/risk/risk.spec.ts frontend/src/app/workspaces/trades/trade-detail.spec.ts frontend/src/app/workspaces/plans/plan-detail.spec.ts frontend/src/app/workspaces/trades/trades.spec.ts frontend/src/app/workspaces/calendar/calendar.spec.ts frontend/src/app/workspaces/calendar/day/calendar-day.spec.ts frontend/src/app/workspaces/watchlist/ticker-detail.spec.ts frontend/src/app/workspaces/watchlist/watchlist.spec.ts tests/.audit-keep.toml
git commit -m "test(v277): page specs read the heading from RouteTitleService, part A (V277-56)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V277-56b: Page specs read the heading from the service (part B)

**Model:** haiku — mechanical rewrites of eight spec tests to a helper that already exists, each given verbatim below.

**Files:**
- Modify: `frontend/src/app/workspaces/versions/versions.spec.ts`, `frontend/src/app/workspaces/system/system.spec.ts`, `frontend/src/app/workspaces/research/research.spec.ts`, `frontend/src/app/workspaces/reports/reports.spec.ts`, `frontend/src/app/workspaces/analytics/analytics.spec.ts`, `frontend/src/app/workspaces/guide/guide.spec.ts`, `frontend/src/app/workspaces/gallery/gallery.spec.ts`, `frontend/src/app/workspaces/credit/credit.spec.ts`
- Modify: `tests/.audit-keep.toml` (four `[keep]` keys name the renamed tests)

**Interfaces:**
- Consumes: `routeHeading(): string` from `frontend/src/app/testing/route-heading.ts` (V277-56); `RouteTitleService.set(title, path = null)` (V277-55).
- Produces: nothing new. After this task no workspace spec selects an `h1` (the gallery keeps its source check that it writes none).

**Two pages without a record of their own:**
- **Guide on a bare `/guide`** opens the first chapter but sets no detail (`guide.ts` sets one only when the URL names a slug), so its heading is the route's own. The test pins that; V277-58 decides whether the bar should show the chapter instead and rewrites the test if so.
- **Credit** hands nothing to the service: in the shell the route title (`CREDIT_TITLE`, pinned by `app.routes.spec.ts`) heads it, and the anonymous page draws its own `<h1>` (`PublicCredit`, V277-58).

- [ ] **Step 1: Rewrite the heading tests**

Each file gains `import { routeHeading } from '../../testing/route-heading';`. `guide.spec.ts` and `credit.spec.ts` also need `RouteTitleService` (`import { RouteTitleService } from '../../routing/route-title.service';` — guide.spec already has it).

`versions.spec.ts`, 'renders the route title as the one h1, from sb-page' becomes:

```ts
  it('heads the page with the route title, and draws no section head', async () => {
    const fixture = seed(SIX);
    TestBed.inject(RouteTitleService).set('Versions');
    fixture.detectChanges();
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;
    expect(routeHeading()).toBe('Versions');
    expect(el.querySelector('sb-section-head')).toBeNull();
  });
```

`system.spec.ts`, 'renders the page title as the one h1, the tab bar in the scope bar and the tab as primary' becomes:

```ts
  it('heads the page with the route title, the tab bar in the scope bar and the tab as primary', async () => {
    const { el } = await mount();
    expect(routeHeading()).toBe('System');
    expect(el.querySelector('sb-page .scope sb-tab-bar')).toBeTruthy();
    expect(el.querySelector('sb-page .primary sb-settings-tab')).toBeTruthy();
    expect(el.querySelector('sb-section-head')).toBeNull();
  });
```

`research.spec.ts`, 'renders the route title as the one h1, from sb-page' becomes:

```ts
  it('heads the page with the route title, through RouteTitleService', () => {
    const { fixture } = create();
    TestBed.inject(RouteTitleService).set('Research');
    fixture.detectChanges();
    expect(routeHeading()).toBe('Research');
  });
```

`reports.spec.ts`, 'renders the route title as the one h1, from sb-page' becomes:

```ts
  it('heads the page with the route title, and draws no section head', () => {
    const { fixture } = loaded();
    expect(routeHeading()).toBe('Reports');
    expect(host(fixture).querySelector('sb-section-head')).toBeNull();
  });
```

`analytics.spec.ts` (describe 'Analytics shell'), 'renders the route title as the one h1, from sb-page' becomes:

```ts
  it('heads the page with the route title, through RouteTitleService', () => {
    const { fixture } = create();
    TestBed.inject(RouteTitleService).set('Analytics');
    fixture.detectChanges();
    expect(routeHeading()).toBe('Analytics');
  });
```

`guide.spec.ts`, describe 'Guide page: one chapter':
- In 'heads the page with the chapter, stamps its review and ends with the notice', `expect(el.querySelector('h1')!.textContent!.trim()).toBe('What the bot is (and isn’t)');` → `expect(routeHeading()).toBe('What the bot is (and isn’t)');` (keep the apostrophe as the file has it, U+2019).
- 'opens the first chapter when the URL names none' becomes:

```ts
  it('opens the first chapter when the URL names none', async () => {
    // openGuide asserts the request for /api/v1/guide/what-it-is. A bare /guide
    // names no record, so the heading stays the route's own (V277-58 decides).
    const { el } = await openGuide(undefined);
    expect(TestBed.inject(RouteTitleService).detail()).toBeNull();
    expect(el.querySelector('.guide-stamp')!.textContent!.trim()).toBe('Reviewed for bot v2.19.2');
  });
```

`gallery.spec.ts`, 'renders the route title as its one h1, and writes none itself' becomes:

```ts
  it('heads the page with the route title, and writes no h1 itself', () => {
    mount();
    expect(routeHeading()).toBe('UI gallery');
    expect(GALLERY).not.toMatch(/<h1[\s>]/);
  });
```

`credit.spec.ts`, 'titles itself without a route, and shows a skeleton while the profile loads' (V277-55 already swapped its description line) becomes:

```ts
  it('leaves its heading to the route, and shows a skeleton while the profile loads', async () => {
    const req = start();
    await settle();
    // In the shell the route's title (CREDIT_TITLE, app.routes.spec) heads the
    // page; the anonymous page draws its own h1 (PublicCredit, V277-58).
    expect(TestBed.inject(RouteTitleService).detail()).toBeNull();
    expect(q('sb-page header.bar .heading p')).toBeNull();
    expect(q('sb-async')!.getAttribute('aria-busy')).toBe('true');
    expect(q('[data-testid="credit-identity"]')).toBeNull();
    req.flush(FILLED);
    await settle();
    expect(q('[data-testid="credit-identity"]')).not.toBeNull();
  });
```

- [ ] **Step 2: Run them**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/versions/versions.spec.ts --include src/app/workspaces/system/system.spec.ts --include src/app/workspaces/research/research.spec.ts --include src/app/workspaces/reports/reports.spec.ts --include src/app/workspaces/analytics/analytics.spec.ts --include src/app/workspaces/guide/guide.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts --include src/app/workspaces/credit/credit.spec.ts`
Expected: PASS, 0 failed. (The helper and the heading exist already, so these pass on first run; a failure means a rewrite above was mistyped — fix it and run the file alone.)

- [ ] **Step 3: Rename the audit-keep keys of the renamed tests**

In `tests/.audit-keep.toml` (`[keep]`), change only the key, keep each value:

| Spec | Old test name (after `>`) | New test name |
|---|---|---|
| `frontend/src/app/workspaces/analytics/analytics.spec.ts::Analytics shell` | `renders the route title as the one h1, from sb-page` | `heads the page with the route title, through RouteTitleService` |
| `frontend/src/app/workspaces/research/research.spec.ts::Research on sb-page (v195 Phase 4)` | `renders the route title as the one h1, from sb-page` | `heads the page with the route title, through RouteTitleService` |
| `frontend/src/app/workspaces/reports/reports.spec.ts::Reports on sb-page (v195 Phase 4)` | `renders the route title as the one h1, from sb-page` | `heads the page with the route title, and draws no section head` |
| `frontend/src/app/workspaces/versions/versions.spec.ts::Versions on sb-page (v195 Phase 4)` | `renders the route title as the one h1, from sb-page` | `heads the page with the route title, and draws no section head` |

- [ ] **Step 4: Prove no workspace spec selects an `<h1>` any more**

Run: `git grep -nE "querySelector(All)?\([^)]*h1|h1\.title|'h1'|one h1" -- frontend/src/app/workspaces ':!frontend/src/app/workspaces/workspace-consistency.spec.ts' ':!frontend/src/app/workspaces/credit/public-credit.spec.ts'`
Expected: no output (`workspace-consistency.spec.ts` and `public-credit.spec.ts` are V277-58's).
Run: `git grep -n "renders the route title as the one h1" -- tests/.audit-keep.toml`
Expected: no output.

Run: `python scripts/dev/testrun.py file tests/dev/test_audit_protect.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/workspaces/versions/versions.spec.ts frontend/src/app/workspaces/system/system.spec.ts frontend/src/app/workspaces/research/research.spec.ts frontend/src/app/workspaces/reports/reports.spec.ts frontend/src/app/workspaces/analytics/analytics.spec.ts frontend/src/app/workspaces/guide/guide.spec.ts frontend/src/app/workspaces/gallery/gallery.spec.ts frontend/src/app/workspaces/credit/credit.spec.ts tests/.audit-keep.toml
git commit -m "test(v277): page specs read the heading from RouteTitleService, part B (V277-56b)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
