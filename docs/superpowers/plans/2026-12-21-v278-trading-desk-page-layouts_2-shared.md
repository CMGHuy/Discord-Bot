# v278 — Trading desk, page layouts: part 2, shared pieces (V278-5..V278-7)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-21-v278-trading-desk-page-layouts-design.md](../specs/2026-12-21-v278-trading-desk-page-layouts-design.md) (§1.1 Anatomy, §1.2 The figure row, §1.4 Detail and split panes, §1.5 Phones)
**Index:** [2026-12-21-v278-trading-desk-page-layouts_0-index.md](2026-12-21-v278-trading-desk-page-layouts_0-index.md) — Global Constraints, Review Focus, Parallelisation, the v277 assumptions table and the task ledger live there; every task here inherits them.

Scope: section tabs move from the shell into the page toolbar (V278-5), the figure-row mode of `sb-stat-strip` with the `phone` and `hero` flags (V278-6), and the split pane opening from 1280 (V278-7). V278-6 and V278-7 share no file and run in wave 2; V278-5 runs after V278-4 (`ui/page.ts`, `ui/page.spec.ts`).

Narrow run, used by every task below (never `cd frontend`):

```bash
node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include <spec path relative to frontend/>
```

# Phase 1 — Shared frame (continued)

### Task V278-5: Section tabs render in the page toolbar

**Model:** sonnet — moves one shell-rendered component into `sb-page` across two components and three specs, with a router-driven signal; no new algorithm.

**Files:**
- Modify: `frontend/src/app/ui/page.ts` (imports, the URL signal, `.toolbar-left` template)
- Modify: `frontend/src/app/ui/page.spec.ts` (router provider, new section-tab tests)
- Modify: `frontend/src/app/shell/shell.html:186-190` (the `sb-section-tabs` element and its comment go)
- Modify: `frontend/src/app/shell/shell.ts` (drop `SectionTabs` from `imports`, rewrite the `navHere` comment; `navHere` stays, the rail's `activePath` reads it)
- Modify: `frontend/src/app/shell/section-tabs.ts` (doc comment, phone fade)
- Modify: `frontend/src/app/shell/section-tabs.component.scss` (no bottom margin in the toolbar, phone fade)
- Modify: `frontend/src/app/shell/section-tabs.spec.ts`
- Modify: `frontend/src/app/shell/shell.spec.ts:345-346` and the section-tabs describe block (~1525-1590)

`shell.ts` and `section-tabs.component.scss` are not in the ledger row; they are the two files the move cannot avoid (an unused standalone import, and the component's own stylesheet). Name them in the task report.

**Interfaces:**
- Consumes (V278-4): `sb-page` children `['toolbar', 'scope', 'kpis', 'primary', 'secondary']`; `.toolbar > .toolbar-left` holds `<ng-content select="[page-toolbar]" />`; V278-4's empty-toolbar rule (a toolbar whose left and right are empty is not drawn) and its phone two-row toolbar.
- Consumes (existing): `navEntryFor(url: string): { entry: NavEntry; section: NavSection | null } | null` (`shell/nav.ts:223`); `SectionTabs` inputs `entry: NavEntry | null`, `active: NavSection | null`.
- Consumes (v277 assumption A1): `sb-page` draws no `<h1>`.
- Produces: `sb-page` renders `sb-section-tabs` as the first child of `.toolbar-left` when the URL's nav entry has sections; the shell renders none. `export function fadeEdges(scrollLeft: number, clientWidth: number, scrollWidth: number): { start: boolean; end: boolean }` in `shell/section-tabs.ts` (local to this task).

- [ ] **Step 1: Start gate**

```bash
git grep -n "<h1" frontend/src/app/ui/page.ts              # A1: expect empty
git grep -n "toolbar-left" frontend/src/app/ui/page.ts     # V278-4 merged: expect non-empty
git grep -n "sb-section-tabs" frontend/src/app/shell/shell.html   # expect line ~190 (still shell-rendered)
```

A non-empty first result, or an empty second, stops the task `BLOCKED:` with the output. If the third is empty, v277 R3 already moved the tabs: read where they are now and stop `BLOCKED:` (the plan assumed they were still shell-rendered).

- [ ] **Step 2: Write the failing page tests** (`frontend/src/app/ui/page.spec.ts`)

Add `provideRouter([{ path: '**', component: Blank }])` to the describe's `beforeEach` providers (with `@Component({ template: '' }) class Blank {}` at the top of the file; `Router`, `provideRouter` from `@angular/router`). At `/` no nav entry matches, so every existing test renders no tabs. Add a host with a toolbar probe, a navigation helper and a new describe:

```ts
@Component({
  imports: [Page],
  template: `
    <sb-page>
      <div page-toolbar class="probe-toolbar">View</div>
      <div page-primary class="probe-primary">Primary</div>
    </sb-page>
  `,
})
class WithToolbar {}

describe('sb-page section tabs (v278 §1.1)', () => {
  beforeAll(() => installDialogPolyfill());
  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), provideRouter([{ path: '**', component: Blank }])],
    });
  });

  async function renderAt<T>(url: string, host: Type<T>) {
    await TestBed.inject(Router).navigateByUrl(url);
    const fixture = TestBed.createComponent(host);
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
    return { fixture, el: fixture.nativeElement as HTMLElement };
  }
  const left = (el: HTMLElement) => el.querySelector('sb-page > .toolbar > .toolbar-left')!;
  const labels = (el: HTMLElement) => [...el.querySelectorAll('sb-section-tabs a')].map((a) => a.textContent!.trim());
  const current = (el: HTMLElement) =>
    [...el.querySelectorAll('sb-section-tabs a[aria-current="page"]')].map((a) => a.textContent!.trim());

  it("draws the destination's section tabs first in the toolbar's left side, before the page's own", async () => {
    const { el } = await renderAt('/insights/research', WithToolbar);
    const children = [...left(el).children];
    expect(children[0].tagName.toLowerCase()).toBe('sb-section-tabs');
    expect(children[1].classList).toContain('probe-toolbar');
    expect(labels(el)).toEqual(['Analytics', 'Research', 'Reports']);
    expect(current(el)).toEqual(['Research']);
  });

  it('lights the first section on the destination root', async () => {
    const { el } = await renderAt('/system', PrimaryOnly);
    expect(labels(el)).toEqual(['Health', 'Versions']);
    expect(current(el)).toEqual(['Health']);
  });

  it.each(['/risk', '/trades', '/trades/812', '/calendar', '/'])(
    "draws no tabs on %s and leaves the toolbar's left side empty", async (url) => {
      const { el } = await renderAt(url, PrimaryOnly);
      expect(el.querySelector('sb-section-tabs')).toBeNull();
      expect(left(el).matches(':empty')).toBe(true);
    });

  it('moves the current tab when the URL moves to another section', async () => {
    const { fixture, el } = await renderAt('/insights/analytics', PrimaryOnly);
    expect(current(el)).toEqual(['Analytics']);
    await TestBed.inject(Router).navigateByUrl('/insights/reports');
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
    expect(current(el)).toEqual(['Reports']);
  });

  it('draws one tab row: one sb-section-tabs per page, inside the toolbar', async () => {
    const { el } = await renderAt('/insights/research', WithToolbar);
    expect(el.querySelectorAll('sb-section-tabs')).toHaveLength(1);
    expect(el.querySelector('sb-page > sb-section-tabs, sb-page > .primary sb-section-tabs')).toBeNull();
  });
});
```

If V278-4 already declared a `Blank` or a router provider in this file, reuse it rather than declaring a second one.

- [ ] **Step 3: Rewrite the shell and section-tabs specs to the new owner**

`frontend/src/app/shell/shell.spec.ts`:
- Lines 345-346: replace the stagger-target assertion with `expect(content().querySelector('sb-section-tabs')).toBeNull();` and the comment `// v278 §1.1: the section tabs belong to sb-page now, not the shell.`
- The section-tabs describe block (the one with `at(url)`, `go(fixture, url)` and `current(el)`, ~1525-1590): delete its four tests (top-of-workspace order, Trades and trade detail, single page, moving current tab); the page spec above now holds each rule. Keep the block with one test:

```ts
it('renders no section tabs itself: sb-page draws them (v278 §1.1)', async () => {
  for (const url of ['/insights/research', '/insights/analytics', '/trades/812', '/risk']) {
    expect((await at(url)).querySelectorAll('sb-section-tabs')).toHaveLength(0);
  }
});
```

`frontend/src/app/shell/section-tabs.spec.ts`:
- Replace `'is drawn by the shell alone: no workspace renders it'` with:

```ts
it('is drawn by sb-page alone: no workspace and not the shell renders it (v278 §1.1)', () => {
  const drawers = allSources()
    .filter((file) => file.source.includes('<sb-section-tabs'))
    .map((file) => file.name);
  expect(drawers).toEqual(['app/ui/page.ts']);
});
```

- Add the margin and phone-fade tests:

```ts
it('adds no margin of its own inside the toolbar row', () => {
  expect(ruleBody(SOURCE_CSS, '.track')).not.toMatch(/margin/);
});

it('fades the cut edge on a phone, with keywords only, never a literal colour', () => {
  expect(SOURCE_CSS).toMatch(/@media \(max-width: 639px\) \{[^@]*\.track\.fade-end \{\s*mask-image: linear-gradient\(to right, black calc\(100% - var\(--space-24\)\), transparent\);/);
  expect(SOURCE_CSS).toMatch(/\.track\.fade-start \{\s*mask-image: linear-gradient\(to left, black calc\(100% - var\(--space-24\)\), transparent\);/);
  expect(SOURCE_CSS).toMatch(/\.track\.fade-start\.fade-end \{\s*mask-image: linear-gradient\(to right, transparent, black var\(--space-24\), black calc\(100% - var\(--space-24\)\), transparent\);/);
});

it.each([
  [0, 300, 300, { start: false, end: false }],
  [0, 300, 500, { start: false, end: true }],
  [100, 300, 500, { start: true, end: true }],
  [200, 300, 500, { start: true, end: false }],
  [199.5, 300, 500, { start: true, end: false }],
])('fadeEdges(%s, %s, %s) is %o', (left, client, scroll, expected) => {
  expect(fadeEdges(left, client, scroll)).toEqual(expected);
});

it('marks the cut edges on the track from its scroll box', async () => {
  const spies = [
    vi.spyOn(Element.prototype, 'clientWidth', 'get').mockReturnValue(300),
    vi.spyOn(Element.prototype, 'scrollWidth', 'get').mockReturnValue(500),
  ];
  render(entry('/insights'), section('/insights/analytics'));
  await fixture.whenStable();
  fixture.detectChanges();
  const track = el().querySelector('nav.track')!;
  expect(track.classList).toContain('fade-end');
  expect(track.classList).not.toContain('fade-start');
  spies.forEach((spy) => spy.mockRestore());
});
```

(`fadeEdges` imported from `./section-tabs`; `vi` from `vitest`. The pill describe already spies `offsetWidth`/`offsetLeft`; these spies are separate and restored in the test.)

- [ ] **Step 4: Run the four specs to verify they fail**

```bash
for s in src/app/ui/page.spec.ts src/app/shell/section-tabs.spec.ts src/app/shell/shell.spec.ts; do
  node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include "$s"; done
```

Expected: FAIL — the page renders no `sb-section-tabs`; `fadeEdges` is not exported; the shell still renders the tabs; the `.track` rule still has `margin`.

- [ ] **Step 5: Render the tabs from `sb-page`** (`frontend/src/app/ui/page.ts`)

Add to `Page`:

```ts
private readonly router = inject(Router);
/** The URL after each navigation; a page constructed mid-navigation catches up on its NavigationEnd. */
private readonly url = toSignal(
  this.router.events.pipe(filter((event) => event instanceof NavigationEnd), map(() => this.router.url)),
  { initialValue: this.router.url },
);
/** The destination and section this page belongs to (v202 §1, drawn here since v278 §1.1). */
protected readonly nav = computed(() => navEntryFor(this.url()));
protected readonly hasSections = computed(() => (this.nav()?.entry.sections?.length ?? 0) > 0);
```

Imports: `Router`, `NavigationEnd` from `@angular/router`; `toSignal` from `@angular/core/rxjs-interop`; `filter`, `map` from `rxjs`; `navEntryFor` from `../shell/nav`; `SectionTabs` from `../shell/section-tabs` (add to the component's `imports`). This is the shell's own pattern (`shell.ts:134-145`).

In the template, inside V278-4's `.toolbar-left`, before its `[page-toolbar]` projection, with no whitespace between them (the slot must stay `:empty` when nothing renders):

```html
<div class="toolbar-left">@if (hasSections()) {<sb-section-tabs [entry]="nav()!.entry" [active]="nav()!.section" />}<ng-content select="[page-toolbar]" /></div>
```

Rewrite the doc comment's toolbar paragraph to say: the toolbar's left side holds the destination's section tabs (from the nav model, first) and then `[page-toolbar]` (a page's own view switch); a page never draws a second tab row; on a phone both sit in the toolbar's second row (V278-4's phone rule), the section tabs scrolling inside their own track with a fade at the cut edge.

- [ ] **Step 6: Stop the shell drawing them** (`shell.html`, `shell.ts`)

Delete `shell.html:186-187` (the v202 §1 comment) and line 190 (`<sb-section-tabs ... />`); `<router-outlet />` becomes the first child of `.workspace-content`. In `shell.ts`, remove `SectionTabs` from the `imports` array and its import line (`shell.ts:52`), and rewrite the `navHere` comment to: `The destination and section the current URL belongs to: the rail (V203-1) lights its entry from it. The section tabs read the same model inside sb-page (v278 §1.1).`

- [ ] **Step 7: Fit the tabs to the toolbar and fade the cut edge on a phone** (`section-tabs.ts`, `section-tabs.component.scss`)

In `section-tabs.ts`:
- Rewrite the doc comment's first paragraph: `sb-page draws it first in its toolbar's left side (v278 §1.1), from the nav model; no workspace and not the shell does (section-tabs.spec holds that).` Keep the rest.
- Export the pure edge rule (1px tolerance for sub-pixel scroll positions):

```ts
/** Which edges of a sideways-scrolling track are cut (v278 §1.5): a fade marks each. */
export function fadeEdges(scrollLeft: number, clientWidth: number, scrollWidth: number): { start: boolean; end: boolean } {
  return { start: scrollLeft > 1, end: scrollLeft + clientWidth < scrollWidth - 1 };
}
```

- Add `protected readonly fade = signal({ start: false, end: false }, { equal: (a, b) => a.start === b.start && a.end === b.end });`, a protected `measureFade(track: HTMLElement | null): void` that sets it from `fadeEdges(track.scrollLeft, track.clientWidth, track.scrollWidth)` (both false for a null track), called from `placeIndicator`'s two call sites (first render and each resize) and from `(scroll)="measureFade(track)"` on the `nav` (template ref `#track` already exists). Bind `[class.fade-start]="fade().start"` and `[class.fade-end]="fade().end"` on the `nav`.

In `section-tabs.component.scss`:
- `:host` becomes `display: block; flex: 0 1 auto; min-width: 0; max-width: 100%;` (a flex item in the toolbar that may shrink, so the track scrolls instead of the page).
- Delete `margin: 0 0 var(--space-14);` from `.track` (the toolbar row sets the spacing).
- Add, after `.segment-indicator`:

```scss
/* v278 §1.5: on a phone the tabs scroll inside their own row; a fade marks each cut edge. */
@include phone {
  .track.fade-end { mask-image: linear-gradient(to right, black calc(100% - var(--space-24)), transparent); }
  .track.fade-start { mask-image: linear-gradient(to left, black calc(100% - var(--space-24)), transparent); }
  .track.fade-start.fade-end { mask-image: linear-gradient(to right, transparent, black var(--space-24), black calc(100% - var(--space-24)), transparent); }
}
```

`black` and `transparent` are keywords, so the existing "no literal colour" test still holds.

- [ ] **Step 8: Run the specs to verify they pass, plus the page's neighbours**

```bash
for s in src/app/ui/page.spec.ts src/app/shell/section-tabs.spec.ts src/app/shell/shell.spec.ts src/app/ui/headings.spec.ts src/app/workspaces/system/system.spec.ts src/app/workspaces/research/research.spec.ts; do
  node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include "$s"; done
```

Expected: PASS, `0 failed`. A workspace spec that mounts its page outside a router now sees `router.url === '/'` and no tabs; one that asserted the shell's tabs is rewritten to assert them inside `sb-page > .toolbar > .toolbar-left`, never skipped.

- [ ] **Step 9: Check three widths**

```bash
node frontend/scripts/layout-audit.mjs --only /insights/research
node frontend/scripts/layout-audit.mjs --only /system/versions
node frontend/scripts/layout-audit.mjs --only /risk
```

Expected: exit 0 at 390, 768 and 1440 (and the widths V278-2 added). At 390 the Insights tabs sit in the toolbar's second row and scroll inside it with no page-wide sideways scroll; at 1440 they sit at the toolbar's left with the as-of mark on its right. On `/risk` no toolbar is drawn when the page has no toolbar content and no action.

- [ ] **Step 10: Commit**

```bash
git add frontend/src/app/ui/page.ts frontend/src/app/ui/page.spec.ts frontend/src/app/shell/shell.html frontend/src/app/shell/shell.ts frontend/src/app/shell/section-tabs.ts frontend/src/app/shell/section-tabs.component.scss frontend/src/app/shell/section-tabs.spec.ts frontend/src/app/shell/shell.spec.ts
git commit -m "feat(ui): section tabs render in the sb-page toolbar, not the shell (V278-5)"
```

### Task V278-6: Figure-row mode of `sb-stat-strip`; `phone` and `hero` figure flags

**Model:** sonnet — inputs, host classes and global grid CSS on three existing components, asserted as compiled style text; one small test helper.

**Files:**
- Modify: `frontend/src/app/ui/stat-strip.ts` (input `figures`, host class, grid class, the two budget constants, doc comment)
- Modify: `frontend/src/app/ui/stat-strip.spec.ts`
- Modify: `frontend/src/styles.scss` (figure-row grid rules, after the `.sb-strip-grid.sb-strip-fixed` media blocks, ~line 327-333)
- Modify: `frontend/src/app/ui/stat-tile.ts`, `frontend/src/app/ui/stat-tile.component.scss`, `frontend/src/app/ui/stat-tile.spec.ts`
- Modify: `frontend/src/app/ui/metric-card.ts`, `frontend/src/app/ui/metric-card.component.scss`, `frontend/src/app/ui/metric-card.spec.ts`
- Create: `frontend/src/app/ui/testing/figure-row.ts`

`stat-strip.component.scss` needs no change: the strip's scoped styles cannot reach projected figures, so the figure-row grid and the phone hide are global rules, like `.sb-strip-grid` today (`styles.scss:311-333`).

**Interfaces:**
- Consumes: nothing from earlier tasks (wave 2).
- Produces (consumed by V278-8, V278-21, V278-28, V278-29, V278-30):
  - `StatStrip.figures = input(false)`; when true the host carries class `figure-row` and the grid div class `sb-figure-row`; `cols`, `colsMd` and `fillLast` are ignored by the figure-row rules.
  - `export const FIGURE_ROW_MAX = 6;` and `export const FIGURE_ROW_PHONE_MAX = 4;` in `ui/stat-strip.ts`.
  - `StatTile.phone = input(true)`, `MetricCard.phone = input(true)`: host class `no-phone` when false. Any other direct child of a figure row (a link wrapper, `sb-portfolio-value`) opts out on a phone by carrying class `no-phone` itself.
  - `StatTile.hero = input(false)`, `MetricCard.hero = input(false)`: host class `hero`; the value is set at `--text-hero`.
  - A figure that links is an `<a>` that is the direct child of the figure row and wraps the tile; the global rule gives it a block box and a `--hit-min` height.
  - `ui/testing/figure-row.ts`: `export function figureCounts(root: ParentNode): { desktop: number; phone: number }` — the direct children of every `sb-stat-strip.figure-row` grid under `root`; `phone` leaves out those with class `no-phone`. Page tasks assert `desktop <= FIGURE_ROW_MAX` and `phone <= FIGURE_ROW_PHONE_MAX` with it.

The spec's rule (§1.2): at most six figures from 1024 in one row; 640–1023 two rows of three; below 640 at most four as a 2×2 grid, chosen by the per-figure `phone` flag and a CSS class, so a page lists its figures once. The hero is v277's hero size (38 after V277-10, the `--text-hero` token), the others metric size (`--text-metric`, 22 after V277-10): this task names tokens only, never pixel values.

- [ ] **Step 1: Write the failing strip tests** (`frontend/src/app/ui/stat-strip.spec.ts`)

Add a host and tests (imports: `FIGURE_ROW_MAX`, `FIGURE_ROW_PHONE_MAX` from `./stat-strip`; `figureCounts` from `./testing/figure-row`):

```ts
@Component({
  imports: [StatStrip, StatTile, MetricCard],
  template: `
    <sb-stat-strip [figures]="true">
      <sb-metric-card label="Portfolio" [value]="48210" [hero]="true" />
      <sb-stat-tile label="Open P&L" value="+1.2%" />
      <sb-stat-tile label="Book heat" value="5.1%" />
      <a class="no-phone" href="/insights/analytics"><sb-stat-tile label="Realised" value="+3.4R" /></a>
      <sb-stat-tile label="Expectancy" value="0.21R" [phone]="false" />
      <sb-stat-tile label="Win rate" value="54%" />
    </sb-stat-strip>
    <sb-stat-strip [cols]="4"><sb-stat-tile label="Elsewhere" value="1" /></sb-stat-strip>
  `,
})
class FigureRowHost {}

describe('the figure row (v278 §1.2)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [
    provideZonelessChangeDetection(),
    { provide: PreferencesStore, useValue: { values: () => ({}) } },
  ] }));
  const mountRow = () => {
    const f = TestBed.createComponent(FigureRowHost);
    f.detectChanges();
    return f.nativeElement as HTMLElement;
  };

  it('budgets six figures from 1024 and four on a phone', () => {
    expect([FIGURE_ROW_MAX, FIGURE_ROW_PHONE_MAX]).toEqual([6, 4]);
  });

  it('marks a figure row on its host and its grid, and only when asked', () => {
    const [row, plain] = [...mountRow().querySelectorAll('sb-stat-strip')];
    expect(row.classList).toContain('figure-row');
    expect(row.querySelector('.sb-strip-grid')!.classList).toContain('sb-figure-row');
    expect(plain.classList).not.toContain('figure-row');
    expect(plain.querySelector('.sb-strip-grid')!.classList).not.toContain('sb-figure-row');
  });

  it('counts figures once: every direct child for desktop, the ones without no-phone for a phone', () => {
    const el = mountRow();
    expect(figureCounts(el)).toEqual({ desktop: 6, phone: 4 });
    expect(figureCounts(el.querySelectorAll('sb-stat-strip')[1])).toEqual({ desktop: 0, phone: 0 });
  });

  it('counts a linked figure as one figure, not its link and its tile', () => {
    const el = mountRow();
    const link = el.querySelector('sb-stat-strip.figure-row .sb-strip-grid > a')!;
    expect(link.querySelector('sb-stat-tile')).not.toBeNull();
    expect(figureCounts(el).desktop).toBe(6);
  });
});

describe('the figure-row grid (styles.scss, v278 §1.2)', () => {
  it('lays a figure row out 2x2 below 640, three per row from 640 and one row from 1024', () => {
    const compiled = globalCss();
    expect(GLOBAL).toMatch(/(?:^|\n)\.sb-strip-grid\.sb-figure-row\s*\{\s*grid-template-columns: repeat\(2, minmax\(0, 1fr\)\);\s*\}/);
    expect(compiled).toMatch(/@media \(min-width: 640px\) \{\s*\.sb-strip-grid\.sb-figure-row \{\s*grid-template-columns: repeat\(3, minmax\(0, 1fr\)\);\s*\}\s*\}/);
    expect(compiled).toMatch(/@media \(min-width: 1024px\) \{\s*\.sb-strip-grid\.sb-figure-row \{\s*grid-template-columns: none;\s*grid-auto-flow: column;\s*grid-auto-columns: minmax\(0, 1fr\);\s*\}\s*\}/);
  });

  it('hides a figure flagged off the phone below 640 by a class, not a second template', () => {
    expect(globalCss()).toMatch(/@media \(max-width: 639px\) \{\s*\.sb-strip-grid\.sb-figure-row > \.no-phone \{\s*display: none;\s*\}\s*\}/);
  });

  it('comes after the fixed-column rules, so a figure row wins over cols and colsMd', () => {
    const compiled = globalCss();
    expect(compiled.lastIndexOf('.sb-strip-grid.sb-figure-row')).toBeGreaterThan(compiled.lastIndexOf('.sb-strip-grid.sb-strip-fixed'));
  });

  it('makes a linked figure one block-level link with a touch-size target', () => {
    const rule = GLOBAL.match(/\.sb-strip-grid\.sb-figure-row > a\s*\{[^}]*\}/)?.[0] ?? '';
    expect(rule).toContain('display: block;');
    expect(rule).toContain('min-height: var(--hit-min);');
    expect(rule).toContain('color: inherit;');
    expect(rule).toContain('text-decoration: none;');
  });
});
```

- [ ] **Step 2: Write the failing tile and card tests**

`frontend/src/app/ui/stat-tile.spec.ts`, in the `StatTile (v85 D23)` describe (its local fixture helper sets inputs with `fixture.componentRef.setInput`):

```ts
it('shows on a phone by default and carries no-phone only when told (v278 §1.2)', () => {
  // render with label 'Win rate', value '54%'
  expect(host().classList).not.toContain('no-phone');
  fixture.componentRef.setInput('phone', false);
  fixture.detectChanges();
  expect(host().classList).toContain('no-phone');
});

it('is a metric-size figure unless it is the hero (v278 §1.2)', () => {
  expect(host().classList).not.toContain('hero');
  fixture.componentRef.setInput('hero', true);
  fixture.detectChanges();
  expect(host().classList).toContain('hero');
  expect(ruleBody(componentCss('app/ui/stat-tile.ts'), ':host(.hero) .value')).toBe('font-size: var(--text-hero);');
});
```

`frontend/src/app/ui/metric-card.spec.ts`, the same two tests against `sb-metric-card` (value `1.2`), asserting `ruleBody(componentCss('app/ui/metric-card.ts'), ':host(.hero) .value')` is `'font-size: var(--text-hero);'`.

`host()` is `fixture.nativeElement as HTMLElement` (the component's host element); use the spec's own helper if it has one under another name.

- [ ] **Step 3: Run the three specs to verify they fail**

```bash
for s in src/app/ui/stat-strip.spec.ts src/app/ui/stat-tile.spec.ts src/app/ui/metric-card.spec.ts; do
  node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include "$s"; done
```

Expected: FAIL — `figures`, `phone`, `hero` are unknown inputs; `FIGURE_ROW_MAX` and `figureCounts` do not exist; no `.sb-figure-row` rule.

- [ ] **Step 4: Add the figure-row mode** (`frontend/src/app/ui/stat-strip.ts`)

- Exports above the component: `/** v278 §1.2: figures in one row from 1024px. */ export const FIGURE_ROW_MAX = 6;` and `/** v278 §1.2: figures a phone shows, as a 2x2 grid. */ export const FIGURE_ROW_PHONE_MAX = 4;`
- Input: `/** The page's figure row (v278 §1.2): six in one row from 1024, three per row from 640, a 2x2 grid below; cols, colsMd and fillLast do not apply. */ readonly figures = input(false);`
- Host: add `'[class.figure-row]': 'figures()'`.
- Template: the grid div gains `[class.sb-figure-row]="figures()"`.
- Doc comment: add a paragraph naming the figure-row mode, the `phone` flag (`no-phone` class on any direct child), the hero, and that a linked figure is an `<a>` child wrapping its tile.

- [ ] **Step 5: Add the global figure-row grid** (`frontend/src/styles.scss`)

After the `@include desktop-up { .sb-strip-grid.sb-strip-fixed ... }` block and before the v195 Phase 2 KPI-strip look block:

```scss
/* v278 §1.2 -- the page's figure row (sb-stat-strip [figures]): a 2x2 grid
 * on a phone, three per row from 640 (six as two rows of three), one row
 * from 1024. A figure whose phone flag is off carries .no-phone and is
 * hidden below 640 by this rule, so a page lists its figures once. A
 * figure that links is an <a> wrapping its tile: one block, a touch-size
 * target. After the fixed-column rules, so it wins over cols / colsMd. */
.sb-strip-grid.sb-figure-row {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

.sb-strip-grid.sb-figure-row > a {
  display: block;
  min-height: var(--hit-min);
  color: inherit;
  text-decoration: none;
}

@include phone {
  .sb-strip-grid.sb-figure-row > .no-phone { display: none; }
}

@include tablet-up {
  .sb-strip-grid.sb-figure-row { grid-template-columns: repeat(3, minmax(0, 1fr)); }
}

@include desktop-up {
  .sb-strip-grid.sb-figure-row {
    grid-template-columns: none;
    grid-auto-flow: column;
    grid-auto-columns: minmax(0, 1fr);
  }
}
```

If `workspace-consistency.spec.ts` or `ui/scss-rules.spec.ts` flags the literal `repeat(3` or `repeat(2` in `styles.scss`, read the rule it applies: the existing `.sb-strip-grid.sb-strip-fixed { repeat(2, ...) }` sits in the same file, so a global rule is the sanctioned home (the comment at `styles.scss:305-310` says so); do not move it into a workspace file.

- [ ] **Step 6: Add the `phone` and `hero` flags to the tile and the card**

`frontend/src/app/ui/stat-tile.ts`: `readonly phone = input(true);` with doc `/** Shown on a phone in a figure row (v278 §1.2); false adds .no-phone, hidden below 640. */`, `readonly hero = input(false);` with doc `/** The page's hero figure (v278 §1.2): the value at --text-hero. */`, and host bindings `'[class.no-phone]': '!phone()'`, `'[class.hero]': 'hero()'` (add a `host` block to the decorator; it has none today).

`frontend/src/app/ui/stat-tile.component.scss`, after the `.value` rule:

```scss
/* v278 §1.2: the hero figure of a figure row. */
:host(.hero) .value { font-size: var(--text-hero); }
```

`frontend/src/app/ui/metric-card.ts`: the same two inputs and two host bindings, added to the existing `host` block. `frontend/src/app/ui/metric-card.component.scss`, after its `.value` rule (`font-size: var(--register-figure, var(--text-metric))`): the same `:host(.hero) .value` rule.

- [ ] **Step 7: Write the count helper** (`frontend/src/app/ui/testing/figure-row.ts`)

```ts
/**
 * v278 §1.2: how many figures a page's figure row shows, per width class.
 * A figure is a direct child of the row's grid (a tile, a card, a link
 * wrapping one, the Dashboard's hero); `phone` leaves out the ones whose
 * class is no-phone, which styles.scss hides below 640. Page specs assert
 * desktop <= FIGURE_ROW_MAX and phone <= FIGURE_ROW_PHONE_MAX with it.
 */
export function figureCounts(root: ParentNode): { desktop: number; phone: number } {
  const figures = [...root.querySelectorAll('sb-stat-strip.figure-row > .sb-strip-grid > *')];
  return { desktop: figures.length, phone: figures.filter((figure) => !figure.classList.contains('no-phone')).length };
}
```

- [ ] **Step 8: Run the specs to verify they pass, plus the style guards**

```bash
for s in src/app/ui/stat-strip.spec.ts src/app/ui/stat-tile.spec.ts src/app/ui/metric-card.spec.ts src/app/ui/scss-rules.spec.ts src/app/ui/spacing-contexts.spec.ts src/app/workspaces/workspace-consistency.spec.ts; do
  node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include "$s"; done
```

Expected: PASS, `0 failed`. No page uses `[figures]` yet, so no route changes and the layout audit has nothing new to see; the page tasks (V278-8 onward) run it.

- [ ] **Step 9: Commit**

```bash
git add frontend/src/app/ui/stat-strip.ts frontend/src/app/ui/stat-strip.spec.ts frontend/src/styles.scss frontend/src/app/ui/stat-tile.ts frontend/src/app/ui/stat-tile.component.scss frontend/src/app/ui/stat-tile.spec.ts frontend/src/app/ui/metric-card.ts frontend/src/app/ui/metric-card.component.scss frontend/src/app/ui/metric-card.spec.ts frontend/src/app/ui/testing/figure-row.ts
git commit -m "feat(ui): figure-row mode of sb-stat-strip with phone and hero flags (V278-6)"
```

### Task V278-7: Split pane from 1280 at 480px

**Model:** sonnet — a threshold moves from a viewport class to a pixel width, which needs one new viewport signal and a stub change; the dead live-column fold goes with it; contained to the split host and its tests.

**Files:**
- Modify: `frontend/src/app/ui/split-host.ts` (constants, `splitMode`, `mode`, the fold arithmetic, doc comments)
- Modify: `frontend/src/app/ui/split-host.component.scss` (comment only: "from 1440" becomes "from 1280")
- Modify: `frontend/src/app/ui/split-host.spec.ts`
- Modify: `frontend/src/app/ui/breakpoints.ts` (`WIDTH_STOPS_PX`, `ViewportService.widthPx`)
- Modify: `frontend/src/app/ui/breakpoints.spec.ts` (the listener test pins the stops)
- Modify: `frontend/src/app/ui/testing/viewport-stub.ts`, `frontend/src/app/ui/testing/viewport-stub.spec.ts` (`widthPx` on the stub)
- Delete, only per Step 1's gate: `frontend/src/app/ui/split-layout.service.ts`, `frontend/src/app/ui/split-layout.service.spec.ts`

The ledger row names `split-host.ts`, its spec and `breakpoints.ts`. `breakpoints.spec.ts` pins the listener list this task extends, and every spec that mounts a split host provides `viewportStub`, which must carry the new signal: name both, and the service deletion if it happens, in the task report.

**Interfaces:**
- Consumes (v277 assumption A3): the Live strip, docked Live column, edge tab and fold strip are deleted.
- Produces (consumed by V278-28, V278-32):
  - `export const SPLIT_FROM_PX = 1280;` in `ui/split-host.ts` — the side pane opens from this viewport width.
  - `export const SPLIT_PANE_PX = 480;` in `ui/split-host.ts` — the pane's width at the narrowest split: the default share leaves the list `LIST_MIN_PX` (720) of a 1200px host and the pane its 40%, 480px.
  - `export function splitMode(viewportWidth: number, hostWidth: number, listPct: number): SplitMode` — `'split'` when `viewportWidth >= SPLIT_FROM_PX` and `listFits(hostWidth, listPct)`, else `'drawer'`.
  - `ViewportService.widthPx: Signal<number>` — `window.innerWidth`, re-read at each of `WIDTH_STOPS_PX`.
  - `export const WIDTH_STOPS_PX: readonly number[] = [640, 1024, 1280, 1440, 1920];` in `ui/breakpoints.ts` (the four floors plus the split pane's 1280).
  - `viewportStub(viewport, { finePointer?, widthPx? })` returns `widthPx` too: by default 390 / 768 / 1024 / 1440 / 1920 for `xs` / `sm` / `md` / `lg` / `xl`.
  - Deleted: `liveFoldGain`, `FOLDED_LIVE_PX`, `LIVE_COLUMN_SELECTOR` (whichever v277 R3 left).

**The 480px.** `sb-split-host` keeps its contract (spec §1.4): the list's share (`--split-list`, default `SPLIT_DEFAULT` 60, remembered per page on a fine pointer, the divider floored at the 720px list) is unchanged. The spec's 480px pane is what that rule already gives at the narrowest split (a 1200px host at 60/40); `SPLIT_PANE_PX` names it and a test pins the arithmetic, so a change to `SPLIT_DEFAULT` or `LIST_MIN_PX` that breaks it fails. No new pane width rule, no CSS width. Below 1280 the detail is the drawer, which is already a bottom sheet below 640 (`sb-drawer`); at 1280 a host narrower than 1200 (rail and padding included) takes the drawer by the existing floor rule, which the spec accepts.

- [ ] **Step 1: Start gate**

```bash
git grep -n "live-column" frontend/src/app/shell/shell.html        # A3: expect empty
git grep -n "liveFoldGain\|FOLDED_LIVE_PX\|LIVE_COLUMN_SELECTOR" frontend/src/app   # what R3 left
git grep -ln "SplitLayoutService" frontend/src/app -- ':!frontend/src/app/ui/split-host*' ':!frontend/src/app/ui/split-layout.service*'
```

A non-empty first result stops the task `BLOCKED:` with the output. The second lists what this task deletes; matches outside `ui/split-host*` and `shell/live/` mean another reader exists: stop `BLOCKED:` with the list. The third decides the fold claim: **empty** (the dock that read `SplitLayoutService.foldLive()` is gone) means delete the claim from `split-host.ts` (the `layout` field, the fold `effect`, the `release` calls) and delete `split-layout.service.ts` and its spec in this task (a feature with no reader goes with its tests, never left dead); **non-empty** means leave the claim and the service exactly as they are and name the reader in the report.

- [ ] **Step 2: Write the failing tests**

`frontend/src/app/ui/split-host.spec.ts`:
- Imports: add `SPLIT_FROM_PX`, `SPLIT_PANE_PX`, `LIST_MIN_PX` from `./split-host`, `SPLIT_DEFAULT` from `./split-divider`, `WIDTH_STOPS_PX` from `./breakpoints`, `readFileSync`/`join` from node; drop `liveFoldGain`.
- `mount(viewport: Viewport, finePointer = false, widthPx?: number)` passes `viewportStub(viewport, { finePointer, widthPx })`.
- Delete the `live(width)` helper, the `liveWidth` parameter of `resize`, and the `aside.live-column` cleanup in `afterEach`.
- Replace `'decides split by viewport and the 720px list floor'` with:

```ts
it('decides split by viewport width from 1280 and the 720px list floor (v278 §1.4)', () => {
  expect(listFits(1200, 60)).toBe(true);
  expect(listFits(1199, 60)).toBe(false);
  expect([639, 1024, 1279].map((width) => splitMode(width, 4000, 60))).toEqual(['drawer', 'drawer', 'drawer']);
  expect([splitMode(1280, 1200, 60), splitMode(1280, 1199, 60), splitMode(1440, 1200, 60), splitMode(1920, 1500, 60)])
    .toEqual(['split', 'drawer', 'split', 'split']);
});

it('opens the pane from 1280 at 480px: the default share of the narrowest host that keeps the list at 720', () => {
  expect([SPLIT_FROM_PX, SPLIT_PANE_PX]).toEqual([1280, 480]);
  const narrowestHost = (LIST_MIN_PX * 100) / SPLIT_DEFAULT;
  expect(narrowestHost).toBe(1200);
  expect((narrowestHost * (100 - SPLIT_DEFAULT)) / 100).toBe(SPLIT_PANE_PX);
  expect(WIDTH_STOPS_PX).toContain(SPLIT_FROM_PX);
});

it('keeps no live-column arithmetic: the dock is gone (v277 §3.2)', () => {
  const source = readFileSync(join(process.cwd(), 'src/app/ui/split-host.ts'), 'utf8');
  expect(source).not.toMatch(/liveFoldGain|FOLDED_LIVE_PX|LIVE_COLUMN_SELECTOR|live-column/);
});
```

- Delete `'counts the width a folded live column frees'`, `'splits beside the live column at 1920 without folding it'` and `'holds the mode and the lifted share across the live column fold'` (their feature is gone).
- `'opens the detail in a drawer below 1440, ...'` becomes `'opens the detail in a drawer below 1280, ...'`: `mount('md', false, 1279)`, `resize(1250)` (a host that would fit, so the width rule alone decides), the same assertions.
- `'splits at 1440 as a non-modal region and folds the live column'` becomes `'splits from 1280 as a non-modal region'`: `mount('md', false, 1280)`, `resize(1200)`, the same region assertions; the `foldLive()` assertion goes if Step 1 deleted the claim.
- `'falls back to the drawer when the list would go under 720px'`: `mount('lg')`, `resize(1000)`, unchanged apart from the `foldLive()` line (same rule).
- `'hands a split detail over to the drawer on resize and releases the fold'` becomes `'hands a split detail over to the drawer on resize and back'`: drop the `foldLive()` lines; keep the 1280 → 1000 → 1300 host resizes at `mount('lg')`.
- `'releases the fold when destroyed with a detail open'`: delete it if Step 1 deleted the claim, else keep it.
- Every other test keeps its `mount('lg' | 'xl', ...)`: the stub's default `widthPx` (1440 / 1920) is at or past 1280, so their mode does not change.

`frontend/src/app/ui/breakpoints.spec.ts`, the listener test becomes:

```ts
it('re-reads the width at each stop, 1280 included, and adds exactly one pointer listener (v278 §1.4)', () => {
  fakeMatchMedia(true);
  service();
  expect(WIDTH_STOPS_PX).toEqual([640, 1024, 1280, 1440, 1920]);
  expect([...listeners.keys()]).toEqual([
    ...WIDTH_STOPS_PX.map((value) => `(min-width: ${value}px)`),
    FINE_POINTER_QUERY,
  ]);
});

it('publishes the width in pixels, updated when a stop is crossed', () => {
  fakeMatchMedia(true);
  vi.spyOn(window, 'innerWidth', 'get').mockReturnValue(1280);
  const viewport = service();
  expect(viewport.widthPx()).toBe(1280);
  vi.spyOn(window, 'innerWidth', 'get').mockReturnValue(1279);
  listeners.get('(min-width: 1280px)')!({ matches: false });
  expect(viewport.widthPx()).toBe(1279);
  expect(viewport.viewport()).toBe('md');
});
```

(`vi` from `vitest`; restore with `vi.restoreAllMocks()` in that describe's `afterEach`.)

`frontend/src/app/ui/testing/viewport-stub.spec.ts`:

```ts
it.each<[Viewport, number]>([['xs', 390], ['sm', 768], ['md', 1024], ['lg', 1440], ['xl', 1920]])(
  '%s defaults widthPx to %s, a width inside that class', (viewport, width) => {
    expect(viewportStub(viewport).widthPx!()).toBe(width);
    expect(viewportFor(width)).toBe(viewport);
  });

it('takes an explicit width', () => {
  expect(viewportStub('md', { widthPx: 1280 }).widthPx!()).toBe(1280);
});
```

(`viewportFor` from `../breakpoints`.)

- [ ] **Step 3: Run the specs to verify they fail**

```bash
for s in src/app/ui/split-host.spec.ts src/app/ui/breakpoints.spec.ts src/app/ui/testing/viewport-stub.spec.ts; do
  node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include "$s"; done
```

Expected: FAIL — `SPLIT_FROM_PX`, `WIDTH_STOPS_PX`, `widthPx` do not exist; `splitMode` still takes a viewport class.

- [ ] **Step 4: Publish the width** (`frontend/src/app/ui/breakpoints.ts`)

- After `BREAKPOINTS`: `/** Widths the service re-reads at: the four floors, plus 1280, where the split pane opens (split-host SPLIT_FROM_PX, v278 §1.4). Ascending. */ export const WIDTH_STOPS_PX: readonly number[] = [BREAKPOINTS.sm, BREAKPOINTS.md, 1280, BREAKPOINTS.lg, BREAKPOINTS.xl];` (the literal stays here, not imported from `split-host.ts`, which imports this file; the split-host spec pins that the two agree).
- In `ViewportService`: `/** window.innerWidth, re-read only when a stop in WIDTH_STOPS_PX is crossed. */ readonly widthPx = this.width.asReadonly();` and the constructor loops over `WIDTH_STOPS_PX` instead of `Object.values(BREAKPOINTS)`. Update the class comment's "four" wording accordingly.

`frontend/src/app/ui/testing/viewport-stub.ts`: a `const STUB_WIDTH: Readonly<Record<Viewport, number>> = { xs: 390, sm: 768, md: 1024, lg: 1440, xl: 1920 };` (the audit's widths), `opts: { finePointer?: boolean; widthPx?: number } = {}`, and `widthPx: signal(opts.widthPx ?? STUB_WIDTH[viewport])` in the returned object; the doc comment names the new option.

- [ ] **Step 5: Move the threshold and drop the fold** (`frontend/src/app/ui/split-host.ts`)

- Delete `FOLDED_LIVE_PX`, `LIVE_COLUMN_SELECTOR` and `liveFoldGain` (whichever exist), the `gain` signal and its `set` in `observeWidth`; `totalWidth` goes and its readers (`dividerMin`, `mode`) read `this.width()`.
- Add after `LIST_MIN_PX`:

```ts
/** The side pane opens from this viewport width; below it the detail is a drawer (spec v278 §1.4, was 1440). */
export const SPLIT_FROM_PX = 1280;
/** The pane at the narrowest split: the default share's 40% of the 1200px host that keeps the list at LIST_MIN_PX. */
export const SPLIT_PANE_PX = 480;
```

- `splitMode(viewportWidth: number, hostWidth: number, listPct: number): SplitMode` returns `viewportWidth >= SPLIT_FROM_PX && listFits(hostWidth, listPct) ? 'split' : 'drawer'`; its comment: `Split from 1280 when the list keeps its floor; the drawer otherwise (v278 §1.4).`
- `mode` reads `splitMode(this.viewport.widthPx(), this.width(), this.share())`.
- Per Step 1: either delete the fold claim (the `SplitLayoutService` import and field, the fold `effect`, `this.layout.release(this)` in `close()` and in the `onDestroy`) and the service files, or leave it untouched.
- Drop the `Viewport` type import if nothing else uses it.
- Doc comments: the component's `below 1440` becomes `below 1280`; the class comment names `SPLIT_FROM_PX`.

`frontend/src/app/ui/split-host.component.scss`: the comment `v254 §1.2: from 1440 the detail sits beside the list` becomes `v278 §1.4: from 1280 the detail sits beside the list`. No rule changes.

- [ ] **Step 6: Find any other ViewportService stand-in a split host sees**

```bash
git grep -ln "sb-split-host" frontend/src/app -- '*.ts' ':!*.spec.ts'
git grep -n "provide: ViewportService, useValue: {" frontend/src/app -- '*.spec.ts'
```

For each spec of a page in the first list that provides a hand-written `ViewportService` object (the second list) rather than `viewportStub`, switch it to `viewportStub(<class>)` or add `widthPx: signal(<width>)`, so the split host reads a number. Specs using `viewportStub` need nothing.

- [ ] **Step 7: Run the specs to verify they pass, plus every split-host page**

```bash
for s in src/app/ui/split-host.spec.ts src/app/ui/breakpoints.spec.ts src/app/ui/testing/viewport-stub.spec.ts src/app/workspaces/watchlist/watchlist.spec.ts src/app/workspaces/versions/versions.spec.ts src/app/workspaces/research/research.spec.ts; do
  node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include "$s"; done
```

Expected: PASS, `0 failed`. Add to this loop every spec of a file in Step 6's first list not already named. If Step 1 deleted the service, also run `git grep -n "split-layout.service" frontend/src` and expect it empty.

- [ ] **Step 8: Check the widths around the threshold**

```bash
node frontend/scripts/layout-audit.mjs --only /watchlist
node frontend/scripts/layout-audit.mjs --only /system/versions
```

Expected: exit 0 at 390, 768, 1279 or 1023/1024 (whichever V278-2 added), 1280 and 1440. With a row selected, 1280 and 1440 show the side pane where the host keeps 1200px, the drawer otherwise; 1023 and 768 show the drawer; 390 the bottom sheet. Note in the report which of 1280's routes took the pane and which the drawer (the host width at 1280 decides).

- [ ] **Step 9: Commit**

```bash
git add frontend/src/app/ui/split-host.ts frontend/src/app/ui/split-host.component.scss frontend/src/app/ui/split-host.spec.ts frontend/src/app/ui/breakpoints.ts frontend/src/app/ui/breakpoints.spec.ts frontend/src/app/ui/testing/viewport-stub.ts frontend/src/app/ui/testing/viewport-stub.spec.ts
git add -A frontend/src/app/ui/split-layout.service.ts frontend/src/app/ui/split-layout.service.spec.ts 2>/dev/null || true
git commit -m "feat(ui): split pane opens from 1280, live-column fold removed (V278-7)"
```

Add any spec changed in Step 6 to the first `git add`.

