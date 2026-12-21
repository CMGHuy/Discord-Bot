# v277 — Trading desk, release 3, part 2: the parent link and the bar's one heading

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-16-v277-trading-desk-design-system-design.md](../specs/2026-12-16-v277-trading-desk-design-system-design.md) (§3.1 and "Brief-time corrections, release 3", items 1, 2 and 18)
**Index:** [2026-12-16-v277-trading-desk-3-bar-charts_0-index.md](2026-12-16-v277-trading-desk-3-bar-charts_0-index.md) — Global Constraints, Parallelisation, the task ledger and the Handoff bind every task here.

Tasks V277-57, V277-58, V277-58b. Part 1 (V277-54..V277-56b) is merged first: `RouteTitleService.heading`, `set(title, path)`, `HeadingTitleStrategy`, `Page` without `description`, and every page spec reading its heading through `routeHeading()`. This part replaces the breadcrumb with a parent link ("‹ Trades"), moves the page's one `<h1>` from `sb-page` into the top bar (`header.topbar h1.bar-title`, text and hint from `heading()`), and re-points the v249 as-of-mark check at the mark that stays in `sb-page header.bar .heading`. The bar's frame (heights, order, wordmark, theme button) is V277-64's; this part only swaps the lead items.

Commands run from the worktree root. The narrow frontend run is
`node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include <spec path relative to frontend/>` (several `--include`s allowed). Never `cd frontend`; never the full suite. Release 1 and 2 edited several of the files below: find code by selector or symbol, never by a line number quoted here.

# Phase 27: the parent link replaces the breadcrumb

### Task V277-57: Parent link replaces the breadcrumb

**Model:** sonnet — a small new component whose pure rule must read the nav model exactly as the breadcrumb did.

This task builds `sb-parent-link` and its rule, tested on their own; V277-57b puts it in the bar and deletes the breadcrumb (split from one ledger row at the 20 KB cap).

**Files:**
- Create: `frontend/src/app/shell/parent-link.ts`, `frontend/src/app/shell/parent-link.component.scss`, `frontend/src/app/shell/parent-link.spec.ts`

**Interfaces:**
- Consumes: `RouteTitleService.title`, `.detail` (unchanged), `HeadingTitleStrategy` (V277-55, renamed from `SubtitleTitleStrategy`); `navEntryFor`, `isSectionUrl` in `shell/nav.ts` (unchanged).
- Produces (ledger contract): `interface ParentTarget { label: string; link: string }`; `parentTargetFor(url: string, detail: string | null, title: string): ParentTarget | null` — non-null only on a detail route (a path segment past the page or its section) that has a title or a detail, and on the nav; `label` is the list's nav title (the section's when the list is a section, else the destination's), `link` its path. `ParentLink` (`sb-parent-link`): `a.parent-link.sb-hit` reading "‹ <label>", `aria-label` "Back to <label>", nothing at all when the target is null. V277-57b renders it in the bar.

- [ ] **Step 1: Write the failing tests**

Create `frontend/src/app/shell/parent-link.spec.ts`:

```ts
import { provideZonelessChangeDetection } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Router, TitleStrategy, provideRouter } from '@angular/router';
import { beforeEach, describe, expect, it } from 'vitest';

import { HeadingTitleStrategy, RouteTitleService } from '../routing/route-title.service';
import { componentCss, ruleBody } from '../ui/testing/component-css';
import { ParentLink, parentTargetFor } from './parent-link';

const CSS = componentCss('app/shell/parent-link.ts');

class Blank {}

describe('parentTargetFor (v277 §3.1, correction 1)', () => {
  it.each([
    ['/trades/812', 'NVDA #812', 'Trade detail', { label: 'Trades', link: '/trades' }],
    ['/trades/812?tab=plan', 'NVDA #812', 'Trade detail', { label: 'Trades', link: '/trades' }],
    ['/plans/5', null, 'Plan detail', { label: 'Trades', link: '/trades' }],
    ['/watchlist/NVDA', 'NVDA', 'Ticker detail', { label: 'Watchlist', link: '/watchlist' }],
    ['/calendar/2026-10-01', null, 'Calendar', { label: 'Calendar', link: '/calendar' }],
    ['/guide/glossary', 'Glossary', 'Guide', { label: 'Guide', link: '/guide' }],
  ])('names the list %s belongs to', (url, detail, title, expected) => {
    expect(parentTargetFor(url, detail, title)).toEqual(expected);
  });

  it.each([
    ['/trades', 'Trades'],
    ['/calendar?month=2026-11', 'Calendar'],
    ['/guide', 'Guide'],
    ['/insights/research', 'Research'],
    ['/system/versions', 'Versions'],
    ['/system?tab=logs', 'System'],
    ['/ui', 'UI gallery'],
  ])('is null on %s: a list page, a section, or off the nav', (url, title) => {
    expect(parentTargetFor(url, null, title)).toBeNull();
  });

  it('is null before any route has a title', () => {
    expect(parentTargetFor('/trades/812', null, '')).toBeNull();
  });
});

describe('ParentLink (sb-parent-link)', () => {
  let fixture: ComponentFixture<ParentLink>;
  let router: Router;
  let titles: RouteTitleService;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideRouter([
          { path: 'trades', component: Blank, title: 'Trades' },
          { path: 'trades/:id', component: Blank, title: 'Trade detail' },
        ]),
        { provide: TitleStrategy, useClass: HeadingTitleStrategy },
      ],
    });
    router = TestBed.inject(Router);
    titles = TestBed.inject(RouteTitleService);
    fixture = TestBed.createComponent(ParentLink);
    fixture.detectChanges();
  });

  const el = () => fixture.nativeElement as HTMLElement;
  const go = async (url: string) => {
    await router.navigateByUrl(url);
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
  };

  it('draws nothing on a list page', async () => {
    await go('/trades');
    expect(el().querySelector('a')).toBeNull();
    expect(el().textContent!.trim()).toBe('');
  });

  it('links a detail page back to its list as "‹ Trades", named "Back to Trades"', async () => {
    await go('/trades/812');
    const link = el().querySelector<HTMLAnchorElement>('a.parent-link')!;
    expect(link.textContent!.trim()).toBe('‹ Trades');
    expect(link.getAttribute('aria-label')).toBe('Back to Trades');
    expect(link.getAttribute('href')).toBe('/trades');
    expect(link.classList).toContain('sb-hit');
  });

  it('keeps the list name once the record names itself', async () => {
    await go('/trades/812');
    titles.setDetail('NVDA #812');
    fixture.detectChanges();
    expect(el().querySelector('a.parent-link')!.textContent!.trim()).toBe('‹ Trades');
  });

  it('is one link, never a heading or a list', async () => {
    await go('/trades/812');
    expect(el().querySelectorAll('a')).toHaveLength(1);
    expect(el().querySelector('h1, h2, h3, h4, h5, h6, ol, ul, nav')).toBeNull();
  });

  it('never shrinks: only the bar title gives way (v277 §3.1)', () => {
    expect(ruleBody(CSS, ':host')).toContain('flex: none;');
    expect(ruleBody(CSS, '.parent-link')).toContain('white-space: nowrap;');
  });

  it('reads muted, turns to the text colour on hover and rings in the accent (v240: --text-faint is never text)', () => {
    expect(ruleBody(CSS, '.parent-link')).toContain('color: var(--text-muted);');
    expect(ruleBody(CSS, '.parent-link:hover')).toContain('color: var(--text);');
    expect(ruleBody(CSS, '.parent-link:focus-visible')).toContain('outline: 1px solid var(--accent);');
    expect(CSS).not.toContain('--text-faint');
  });
});
```

- [ ] **Step 2: Run it to see it fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/parent-link.spec.ts`
Expected: FAIL — `Failed to resolve import "./parent-link"`.

- [ ] **Step 3: Implement**

Create `frontend/src/app/shell/parent-link.ts`:

```ts
import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { NavigationEnd, Router, RouterLink } from '@angular/router';
import { filter, map } from 'rxjs';

import { RouteTitleService } from '../routing/route-title.service';
import { isSectionUrl, navEntryFor } from './nav';

/** Where a detail page's back link goes: its list's nav title and path. */
export interface ParentTarget {
  label: string;
  link: string;
}

/** Path segments past the page itself: 0 on '/trades', '/calendar',
 *  '/insights/research', '/guide' and '/system'; 1 on '/trades/812',
 *  '/calendar/2026-10-01' and '/guide/glossary'. Reads the router's URL,
 *  which is past every redirect by NavigationEnd. */
function detailDepth(url: string): number {
  const depth = url.split(/[?#]/)[0].split('/').filter((part) => part !== '').length;
  return depth - (isSectionUrl(url) ? 2 : 1);
}

/**
 * The bar's way back from a detail page -- v277 §3.1, corrections 1 and 18.
 * Null on a list page, a section, off the nav (the /ui gallery) and before
 * any route has a title or detail. The label is the list's nav title
 * ('Trades' for '/trades/812' and '/plans/5'), never the record's name:
 * the bar's h1 carries that. Pure, so the spec holds every case without a
 * router.
 */
export function parentTargetFor(url: string, detail: string | null, title: string): ParentTarget | null {
  if (!(detail || title) || detailDepth(url) <= 0) return null;
  const found = navEntryFor(url);
  if (!found) return null;
  const list = found.section ?? found.entry;
  return { label: list.label, link: list.path };
}

/**
 * "‹ Trades" at the head of the top bar on a detail page (v277 §3.1). One
 * link, named "Back to Trades", and nothing at all elsewhere. The shell
 * shows it from 640px; below that v278's in-page back slot is the one back
 * link (correction 18).
 */
@Component({
  selector: 'sb-parent-link',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink],
  template: `
    @if (target(); as t) {
      <a class="parent-link sb-hit" [routerLink]="t.link" [attr.aria-label]="'Back to ' + t.label">‹ {{ t.label }}</a>
    }
  `,
  styleUrl: './parent-link.component.scss',
})
export class ParentLink {
  private readonly router = inject(Router);
  private readonly titles = inject(RouteTitleService);

  private readonly url = toSignal(
    this.router.events.pipe(
      filter((event) => event instanceof NavigationEnd),
      map(() => this.router.url),
    ),
    { initialValue: this.router.url },
  );

  protected readonly target = computed(() => parentTargetFor(this.url(), this.titles.detail(), this.titles.title()));
}
```

Create `frontend/src/app/shell/parent-link.component.scss` (the colours and ring the breadcrumb's link used):

```scss
/* v277 §3.1: the bar's back link. It keeps its width; only the title
   beside it ellipsises. */
:host {
  display: flex;
  align-items: center;
  flex: none;
  min-width: 0;
}
.parent-link {
  display: inline-flex;
  align-items: center;
  color: var(--text-muted);
  font-size: var(--text-table);
  text-decoration: none;
  white-space: nowrap;
  border-radius: var(--radius-sm);
}
.parent-link:hover {
  color: var(--text);
}
.parent-link:focus-visible {
  outline: 1px solid var(--accent);
  outline-offset: 2px;
}
```

If release 1 renamed `--text-table` or `--radius-sm`, use the token the deleted breadcrumb's `ol`/`a` rules read on `main` at this point (`git show HEAD:frontend/src/app/shell/breadcrumb.component.scss`).

- [ ] **Step 4: Run the spec and the style gates it reaches**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/parent-link.spec.ts --include src/app/ui/type-gates.spec.ts --include src/app/ui/money-colour.spec.ts --include src/app/ui/radius.spec.ts`
Expected: PASS, 0 failed. (Drop `radius.spec.ts` from the line if `git ls-files frontend/src/app/ui/radius.spec.ts` prints nothing.)

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/shell/parent-link.ts frontend/src/app/shell/parent-link.component.scss frontend/src/app/shell/parent-link.spec.ts
git commit -m "feat(v277): sb-parent-link and parentTargetFor (V277-57)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V277-57b: The bar shows the parent link; the breadcrumb is deleted

**Model:** sonnet — a deletion that reaches the shell, two gate specs, the audit allow-list and the audit-keep file.

**Files:**
- Delete: `frontend/src/app/shell/breadcrumb.ts`, `frontend/src/app/shell/breadcrumb.component.scss`, `frontend/src/app/shell/breadcrumb.spec.ts`
- Modify: `frontend/src/app/shell/shell.html`, `frontend/src/app/shell/shell.ts`, `frontend/src/app/shell/shell.component.scss`, `frontend/src/app/shell/shell.spec.ts`
- Modify: `frontend/src/app/shell/nav.ts`, `frontend/src/app/shell/nav.spec.ts` (`breadcrumbFor` loses its last reader)
- Modify: `frontend/src/app/ui/money-colour.spec.ts`, `frontend/src/app/ui/hit-area.spec.ts`, `frontend/src/app/workspaces/credit/public-credit.spec.ts`, `frontend/scripts/layout-audit.allow.json` (each names the breadcrumb; found by search)
- Modify: `tests/.audit-keep.toml` (one `[keep]` key names a deleted breadcrumb test)

**Interfaces:**
- Consumes: `ParentLink` (`sb-parent-link`), `parentTargetFor` (V277-57).
- Produces: the shell renders `<sb-parent-link />` where `sb-breadcrumb` was, from 640px (`!isPhone()`): one back link per width (correction 18). V277-58 puts `h1.bar-title` right after it. Deleted: `Breadcrumb`, `Crumb`, `crumbsFor`, `breadcrumbFor`, the `.topbar-lead` rule. `public-credit.spec.ts` `LIVE_PARTS` lists `'sb-parent-link'` instead of `'sb-breadcrumb'`.

Between this task and V277-58 the bar shows no page title on a list page (the breadcrumb's current crumb was it). That is expected: V277-58 adds the bar's `<h1>` in the next wave.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/shell/shell.spec.ts`:

(a) In `describe('shell navigation', ...)`, replace the test 'lets the palette trigger give way before the breadcrumb: the crumb was ellipsised 10px at 1024 (v253 audit)' with:

```ts
  it('lets the palette trigger give way while the parent link keeps its width (v277 §3.1)', () => {
    const css = componentCss('app/shell/shell.ts');
    expect(ruleBody(css, '.palette-trigger')).toMatch(/flex: 0 20 260px/);
    expect(css).not.toContain('.topbar-lead');
    expect(ruleBody(componentCss('app/shell/parent-link.ts'), ':host')).toContain('flex: none;');
  });
```

(b) In `describe('shell top bar (v195 Phase 3, correction 9)', ...)`: give its `beforeEach` route table a detail route, `shellProviders([{ path: 'trades', component: Blank }, { path: 'trades/:id', component: Blank }])`, and replace the test 'leads the bar with the wordmark, the divider and the breadcrumb, and renders no heading of its own' with:

```ts
  async function barAt(url: string): Promise<HTMLElement> {
    const fixture = createShell();
    fixture.detectChanges();
    await TestBed.inject(Router).navigateByUrl(url);
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  it('leads the bar with the wordmark, the divider and the parent link, empty on a list page (v277 §3.1)', async () => {
    const el = await barAt('/trades');
    const bar = el.querySelector('header.topbar')!;
    ['a.brand', 'span.topbar-divider', 'sb-parent-link'].forEach((selector, index) =>
      expect(bar.children[index].matches(selector), selector).toBe(true));
    expect(bar.querySelector('sb-parent-link a')).toBeNull();
    expect(el.querySelector('sb-breadcrumb, nav[aria-label="Breadcrumb"]')).toBeNull();
    expect(el.querySelector('.page-title, .page-subtitle')).toBeNull();
  });

  it('links a detail page back to its list from the bar (v277 correction 18)', async () => {
    const fixture = createShell();
    fixture.detectChanges();
    await TestBed.inject(Router).navigateByUrl('/trades/812');
    TestBed.inject(RouteTitleService).setDetail('NVDA #812');
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
    const back = (fixture.nativeElement as HTMLElement).querySelector('header.topbar sb-parent-link a.parent-link')!;
    expect(back.textContent!.trim()).toBe('‹ Trades');
    expect(back.getAttribute('href')).toBe('/trades');
  });
```

If release 2 removed the divider, drop `'span.topbar-divider'` from the order list. Add `import { RouteTitleService } from '../routing/route-title.service';` to the spec's imports if it is not there.

(c) In `describe('shell on a phone (v195 Phase 3)', ...)`, the phone-bar order test: `bar.querySelector('sb-breadcrumb, span.topbar-divider, button.palette-trigger')` becomes `bar.querySelector('sb-parent-link, span.topbar-divider, button.palette-trigger')` (the bar's back link starts at 640, correction 18).

(d) In `describe('shell top bar (v203, spec v202 §3)', ...)`, the order test 'orders the bar: wordmark, divider, breadcrumb, cluster, …': in its `order` array replace `'sb-breadcrumb.topbar-lead'` with `'sb-parent-link'`, and in its name replace `breadcrumb` with `parent link`. Keep every other entry as release 2 left it.

(e) The doc comment above `shellProviders`: "with a route table the breadcrumb can read" → "with a route table the parent link can read".

In `frontend/src/app/shell/nav.spec.ts`: delete the whole `describe('breadcrumbFor (Destination / Section)', ...)` block and `breadcrumbFor` from the import list. Add, after the `isSectionUrl` describe:

```ts
describe('the breadcrumb is gone (v277 §3.1)', () => {
  it('exports no breadcrumbFor: the parent link reads navEntryFor', () => {
    expect('breadcrumbFor' in navModule).toBe(false);
  });
});
```

In `frontend/src/app/ui/money-colour.spec.ts`: in `NAV_FILES` replace `'app/shell/breadcrumb.component.scss'` with `'app/shell/parent-link.component.scss'`; in the fixture test 'flags every --pos/--neg rule in a nav file, …' replace `moneyOffenders('app/shell/breadcrumb.component.scss', '.sep { color: var(--neg); }')).toEqual(['.sep'])` with `moneyOffenders('app/shell/parent-link.component.scss', '.parent-link { color: var(--neg); }')).toEqual(['.parent-link'])`.

In `frontend/src/app/ui/hit-area.spec.ts`, in the padded-controls list (beside `['src/app/shell/shell.html', /<a class="brand sb-hit" …/]`), add:

```ts
    // v277 §3.1: the bar's parent link keeps its size and pads with .sb-hit.
    ['src/app/shell/parent-link.ts', /<a class="parent-link sb-hit"/],
```

In `frontend/src/app/workspaces/credit/public-credit.spec.ts`, `LIVE_PARTS`: replace `'sb-breadcrumb'` with `'sb-parent-link'`.

- [ ] **Step 2: Run them to see them fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/shell.spec.ts --include src/app/shell/nav.spec.ts`
Expected: FAIL — the shell tests find `sb-breadcrumb` where `sb-parent-link` is expected and `.topbar-lead` in the CSS; `'breadcrumbFor' in navModule` is true.

- [ ] **Step 3: Implement**

Delete `frontend/src/app/shell/breadcrumb.ts`, `breadcrumb.component.scss` and `breadcrumb.spec.ts` (`git rm`).

`frontend/src/app/shell/nav.ts`: delete `breadcrumbFor` and its doc comment. In the `NAV_ENTRIES` doc comment, "the section tabs and the breadcrumb" → "the section tabs and the bar's parent link". In `detailCrumb`'s doc comment, "both missing is '' (breadcrumbFor treats it as no detail)" → "both missing is '' (setDetail stores it as none)".

`frontend/src/app/shell/shell.ts`: `import { Breadcrumb } from './breadcrumb';` → `import { ParentLink } from './parent-link';`; in `imports: [...]` replace `Breadcrumb` with `ParentLink`. In the class doc comment, the paragraph "**No heading.** The top bar leads with `sb-breadcrumb`, a labelled list; the page's one `<h1>` is `sb-page`'s (correction 9)." becomes "**The parent link.** On a detail page the bar leads with `sb-parent-link` ("‹ Trades"), from 640px (v277 §3.1, correction 18)." The comment on `railWork` ("… palette and breadcrumb read") → "… palette and parent link read".

`frontend/src/app/shell/shell.html`: replace the line `<sb-breadcrumb class="topbar-lead" />` (inside `@if (!isPhone()) { ... }`, after the divider) with:

```html
        <!-- v277 §3.1, correction 18: the way back from a detail page, from
             640px; empty on a list page. -->
        <sb-parent-link />
```

In the wordmark comment above it, "the page's one <h1> belongs to sb-page (correction 9)" → "never a heading".

`frontend/src/app/shell/shell.component.scss`: delete the `.topbar-lead { ... }` rule. In `.palette-trigger`, the comment "Shrinks 20x faster than the breadcrumb, so the crumb is never ellipsised for the search field (v253 audit)." → "Shrinks 20x faster than the bar's title (v253 audit; v277 §3.1)." "A hairline between the wordmark and the breadcrumb." → "A hairline between the wordmark and the parent link." Any other "breadcrumb"/"crumb" in this file's comments → "parent link" or "title", whichever the sentence means.

`frontend/scripts/layout-audit.allow.json`: delete the `/calendar/:date` entry whose selector is `"sb-breadcrumb > span.crumb"` (the element is gone; the audit would print it as STALE). Keep the JSON valid (no trailing comma).

`tests/.audit-keep.toml`: delete the line whose key is `"frontend/src/app/shell/breadcrumb.spec.ts::Breadcrumb (sb-breadcrumb) > keeps only the current crumb below 1024px (v203: moved from 640px)"`.

- [ ] **Step 4: Run the specs, the gate specs they reach, and the leftovers grep**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/parent-link.spec.ts --include src/app/shell/shell.spec.ts --include src/app/shell/nav.spec.ts --include src/app/shell/palette/palette-items.spec.ts --include src/app/ui/money-colour.spec.ts --include src/app/ui/hit-area.spec.ts --include src/app/ui/type-gates.spec.ts --include src/app/ui/warn-readers.spec.ts --include src/app/ui/layout.spec.ts --include src/app/workspaces/credit/public-credit.spec.ts --include src/app/workspaces/trades/trade-detail.spec.ts --include src/app/workspaces/plans/plan-detail.spec.ts`
Expected: PASS, 0 failed.

Run: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: PASS (the allow-list still parses).

Run: `node -e "JSON.parse(require('fs').readFileSync('frontend/scripts/layout-audit.allow.json','utf8'))"`
Expected: no output, exit 0.

Run: `git grep -nE "sb-breadcrumb|Breadcrumb\b|crumbsFor|breadcrumbFor|topbar-lead|breadcrumb\.component" -- frontend tests/.audit-keep.toml`
Expected: no output.

Run: `git grep -nP "\x08" -- frontend/src frontend/scripts`
Expected: no output.

- [ ] **Step 5: Commit**

```bash
git rm frontend/src/app/shell/breadcrumb.ts frontend/src/app/shell/breadcrumb.component.scss frontend/src/app/shell/breadcrumb.spec.ts
git add frontend/src/app/shell/nav.ts frontend/src/app/shell/nav.spec.ts frontend/src/app/shell/shell.html frontend/src/app/shell/shell.ts frontend/src/app/shell/shell.component.scss frontend/src/app/shell/shell.spec.ts frontend/src/app/ui/money-colour.spec.ts frontend/src/app/ui/hit-area.spec.ts frontend/src/app/workspaces/credit/public-credit.spec.ts frontend/scripts/layout-audit.allow.json tests/.audit-keep.toml
git commit -m "feat(v277): the bar shows the parent link; the breadcrumb is deleted (V277-57b)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

# Phase 28: the one h1 is the bar's

### Task V277-58: The one `<h1>` is the bar's

**Model:** sonnet — many files, each edit local, but the one-`<h1>` rule must be proven against the real route table and the public page.

Split at the 20 KB cap: this task moves the heading into the bar; V277-58c makes `sb-section-head` draw `h2` only and moves the two focus targets (route focus, the as-of mark's Retry) onto the bar's `h1`. Between the two, route focus finds no `.workspace h1` and does nothing (a no-op, not an error), and no in-tree caller uses section-head level 1.

**Files:**
- Modify: `frontend/src/app/shell/shell.html`, `frontend/src/app/shell/shell.ts`, `frontend/src/app/shell/shell.component.scss`, `frontend/src/app/shell/shell.spec.ts`
- Modify: `frontend/src/app/ui/page.ts`, `frontend/src/app/ui/page.component.scss`, `frontend/src/app/ui/page.spec.ts`
- Modify: `frontend/src/app/ui/headings.spec.ts`, `frontend/src/app/workspaces/workspace-consistency.spec.ts`
- Modify: `frontend/src/app/workspaces/calendar/day/calendar-day.ts`, `frontend/src/app/workspaces/guide/guide.ts`, `frontend/src/app/workspaces/watchlist/ticker-detail.ts`, `frontend/src/app/workspaces/credit/credit.ts` (the four `sb-page [heading]` bindings; guide and ticker detail are not in the ledger row but bind the deleted input)
- Modify: `frontend/src/app/workspaces/credit/public-credit.ts`, `frontend/src/app/workspaces/credit/public-credit.component.scss`, `frontend/src/app/workspaces/credit/public-credit.spec.ts`
- Modify: `tests/.audit-keep.toml` (one renamed `workspace-consistency` test)

**Interfaces:**
- Consumes: `RouteTitleService.heading` (V277-54); `HeadingTitleStrategy`, `set(title, path)` (V277-55); `routeHeading()` page specs (V277-56/56b, so no page spec selects an `h1`); `sb-parent-link` in the bar (V277-57b); `viewportStub` (V277-21).
- Produces: `header.topbar > h1.bar-title`, right after `sb-parent-link` from 640px and after the wordmark below it, text and `title` attribute = `heading()` (`Shell.heading`); CSS `.bar-title` ellipsises, the one bar item that shrinks. `Page` without `heading` input, `RouteTitleService` or any `<h1>`: `header.bar > .heading` holds only `sb-as-of-mark` (v278 gate A1: `git grep -n "<h1" frontend/src/app/ui/page.ts` empty). `PublicCredit` draws `main.public-main > h1.credit-title` ("Credit"). Shell test "draws exactly one h1 on <url>" over every titled route of `app.routes.ts` plus a calendar day and a guide chapter, each rendering a real `sb-page`.

- [ ] **Step 1: Write the failing tests**

**Shell** (`frontend/src/app/shell/shell.spec.ts`). Add the imports (merge into the existing ones): `Route`, `TitleStrategy` from `@angular/router`; `import { routes as appRoutes } from '../app.routes';`; `HeadingTitleStrategy`, `RouteTitleService` from `'../routing/route-title.service'`; `import { Page } from '../ui/page';`; `import { viewportStub } from '../ui/testing/viewport-stub';`. After `class Blank {}` add:

```ts
@Component({ imports: [Page], template: '<sb-page><div page-primary>Body</div></sb-page>' })
class PageHost {}

/** v277 §3.1: every titled route of the real table, plus a calendar day and a guide
 *  chapter (children of lazy routes), each rendering a real sb-page. */
const SAMPLE: Readonly<Record<string, string>> = { ':id': '812', ':symbol': 'NVDA', ':date': '2026-10-01', ':slug': 'glossary' };
const sampleUrl = (path: string): string => `/${path.split('/').map((part) => SAMPLE[part] ?? part).join('/')}`;
const HEADED_ROUTES: Routes = [
  ...appRoutes
    .filter((route): route is Route & { path: string; title: string } =>
      typeof route.path === 'string' && typeof route.title === 'string')
    .map(({ path, title }) => ({ path, title, component: PageHost })),
  { path: 'calendar/:date', title: 'Calendar', component: PageHost },
  { path: 'guide/:slug', title: 'Guide', component: PageHost },
];
```

Append a describe:

```ts
describe("the one h1 is the bar's (v277 §3.1, correction 1)", () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [...shellProviders(HEADED_ROUTES), { provide: TitleStrategy, useClass: HeadingTitleStrategy }],
    });
    TestBed.overrideProvider(ViewportService, { useValue: viewportStub('lg') });
  });

  async function at(url: string) {
    const fixture = createShell();
    fixture.detectChanges();
    await TestBed.inject(Router).navigateByUrl(url);
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
    return { fixture, el: fixture.nativeElement as HTMLElement };
  }

  it.each(HEADED_ROUTES.map((route) => [sampleUrl(route.path!), route.title as string]))(
    "draws exactly one h1 on %s, the bar's, reading %s",
    async (url, title) => {
      const { el } = await at(url);
      const headings = el.querySelectorAll('h1');
      expect(headings).toHaveLength(1);
      expect(headings[0].matches('header.topbar > h1.bar-title')).toBe(true);
      expect(headings[0].textContent!.trim()).toBe(title);
      expect(headings[0].getAttribute('title')).toBe(title);
      expect(el.querySelector('main.workspace sb-page header.bar .heading > sb-as-of-mark')).not.toBeNull();
    },
  );

  it('names the record a detail page sets, in its words and its hint, and the route again on leaving', async () => {
    const { fixture, el } = await at('/trades/812');
    TestBed.inject(RouteTitleService).setDetail('NVDA #812');
    fixture.detectChanges();
    const h1 = el.querySelector('header.topbar h1.bar-title')!;
    expect(h1.textContent!.trim()).toBe('NVDA #812');
    expect(h1.getAttribute('title')).toBe('NVDA #812');
    expect(h1.previousElementSibling!.matches('sb-parent-link')).toBe(true);
    await TestBed.inject(Router).navigateByUrl('/trades');
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
    expect(h1.textContent!.trim()).toBe('Trades');
  });

  it('ellipsises the title, the one bar item that shrinks (v277 §3.1)', () => {
    const body = ruleBody(SHELL_CSS, '.bar-title');
    for (const declaration of ['flex: 1 1 auto;', 'min-width: 0;', 'margin: 0;', 'overflow: hidden;',
      'text-overflow: ellipsis;', 'white-space: nowrap;', 'font-weight: 600;', 'letter-spacing: -0.02em;']) {
      expect(body).toContain(declaration);
    }
  });
});
```

In the bar order tests: in `describe('shell top bar (v203, spec v202 §3)', ...)` insert `'h1.bar-title'` into `order` right after `'sb-parent-link'` (and "title" into the test's name after "parent link"); in `describe('shell on a phone (v195 Phase 3)', ...)` insert `'h1.bar-title'` right after `'a.brand'` in the phone order list. In 'drops the tape on a phone before it lets the bar overflow', the comment "(v195: the breadcrumb leads, sb-page carries the title)" → "(v277: the bar's h1 carries the title)".

**Page** (`frontend/src/app/ui/page.spec.ts`, as V277-55 left it):
- Templates: `PrimaryOnly` and `WithDestructive` open with a bare `<sb-page>` (no `heading`). Delete the hosts `InWorkspace` and `TwoPages` and these tests: 'lets the heading input win over the route', 'follows the route title when it changes', 'is the heading route focus lands on inside the workspace', "moves focus to its own page's title before the as-of mark's Retry runs (v269)", "focuses the mark's own page title, never another page's during a transition (v269)" and the `failMark` helper (V277-58c re-adds the Retry case against the bar). Drop the imports nothing reads any more (`focusWorkspaceHeading`, `PageLoader`, `vi`).
- Replace "renders the page's one h1 from the route title, and no description line (v277 correction 19)" with:

```ts
  it('draws no h1: the bar heads the page (v277 §3.1)', async () => {
    TestBed.inject(RouteTitleService).set('Risk');
    const { el } = await render(RouteTitled);
    expect(el.querySelector('h1, .title, p.description')).toBeNull();
    expect(el.textContent).not.toContain('Risk');
  });

  it('takes no heading input and reads no title service; its source writes no h1 (v278 gate A1)', () => {
    const source = readFileSync(join(process.cwd(), 'src/app/ui/page.ts'), 'utf8');
    expect(source).not.toContain('<h1');
    expect(source).not.toMatch(/heading = input|RouteTitleService/);
    expect(pageCss).not.toMatch(/(^|\s)\.title\s*\{/);
  });
```

- 'aligns the h1 and the actions on one baseline, not their top edges' → name 'aligns the as-of line and the actions on one baseline, not their top edges' (body unchanged). In 'keeps the baseline header when there are no actions' and 'shows the mark of a page served from memory in the heading (v249)' delete the `set(...)` line; in the latter also delete the `h1` expectation.
- Replace 'reserves the "as of" line directly under the h1, inside the heading (v249)' with:

```ts
  it('reserves the "as of" line inside the heading, its only child (v249, v277 §3.1)', async () => {
    const { el } = await render(RouteTitled);
    const heading = el.querySelector('header.bar .heading')!;
    expect([...heading.children].map((child) => child.tagName.toLowerCase())).toEqual(['sb-as-of-mark']);
    expect(heading.querySelector('sb-as-of-mark .as-of .as-of-live')!.getAttribute('aria-live')).toBe('polite');
    expect(el.querySelectorAll('sb-as-of-mark')).toHaveLength(1);
  });
```

**Gates.** `frontend/src/app/ui/headings.spec.ts`, `HEADINGS`: delete `['app/ui/page.component.scss', '.title']`; add `['app/shell/shell.component.scss', '.bar-title']` and `['app/workspaces/credit/public-credit.component.scss', '.credit-title']` (keep the list sorted by file). `frontend/src/app/workspaces/workspace-consistency.spec.ts`: rename 'writes no h1 of its own — sb-page renders the one heading (D4, v195)' to "writes no h1 of its own — the bar draws the one heading (v277 §3.1)" and 'leaves sb-section-head to the gallery: sb-page heads every page' to 'leaves sb-section-head to the gallery: the bar heads every page' (bodies unchanged); in `tests/.audit-keep.toml` change the key `"frontend/src/app/workspaces/workspace-consistency.spec.ts::workspace consistency (v85) > writes no h1 of its own — sb-page renders the one heading (D4, v195)"` to the new name, value unchanged.

**Public Credit** (`frontend/src/app/workspaces/credit/public-credit.spec.ts`): add `'h1.bar-title'` to `LIVE_PARTS`; replace the first test's last two lines (`const headings …`, `expect(headings…`) with:

```ts
    // v277 correction 2: no shell, so the public page draws its own h1.
    const headings = [...el().querySelectorAll('h1')];
    expect(headings.map((h) => h.textContent!.trim())).toEqual([CREDIT_TITLE]);
    expect(headings[0].matches('main.public-main > h1.credit-title')).toBe(true);
    expect(el().querySelector('sb-credit-page h1')).toBeNull();
```

and rename it to 'draws the wordmark and Sign in above the page, and its own one heading (v277 correction 2)'.

- [ ] **Step 2: Run them to see them fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/shell.spec.ts --include src/app/ui/page.spec.ts --include src/app/ui/headings.spec.ts --include src/app/workspaces/credit/public-credit.spec.ts`
Expected: FAIL — no `h1.bar-title` in the bar (and two `h1`s per page route: none in the bar is the first failure); `sb-page` still draws `h1.title`; headings.spec finds no `.bar-title`/`.credit-title` rule; the public page's `h1` sits inside `sb-credit-page`.

- [ ] **Step 3: Implement**

`frontend/src/app/shell/shell.ts`: add `import { RouteTitleService } from '../routing/route-title.service';` (if absent) and, beside `navHere`:

```ts
  /** v277 §3.1: the page's one h1, in the bar -- the route title, or the
   *  record a detail page names (RouteTitleService.heading). */
  protected readonly heading = inject(RouteTitleService).heading;
```

Class doc comment: after the "**The parent link.**" paragraph add "**The one heading.** The bar's `h1.bar-title` is the page's only `<h1>`: `sb-page` draws none (v277 §3.1)."

`frontend/src/app/shell/shell.html`: directly after the `@if (!isPhone()) { … <sb-parent-link /> }` block, at every width:

```html
      <!-- v277 §3.1: the page's one h1. Only it shrinks: it ellipsises, its
           full words in the hint and in document.title. -->
      <h1 class="bar-title" [attr.title]="heading()">{{ heading() }}</h1>
```

`frontend/src/app/shell/shell.component.scss`, after the `.topbar-divider` rule:

```scss
/* v277 §3.1: the page's one h1. The only bar item that shrinks. */
.bar-title {
  flex: 1 1 auto;
  min-width: 0;
  margin: 0;
  overflow: hidden;
  color: var(--text);
  font-family: var(--font-sans);
  font-size: var(--text-title);
  font-weight: 600;
  letter-spacing: -0.02em;
  line-height: 1.25;
  text-overflow: ellipsis;
  white-space: nowrap;
}
```

`frontend/src/app/ui/page.ts` — the whole file becomes (keep release 2's other members if it added any):

```ts
import { ChangeDetectionStrategy, Component, input } from '@angular/core';

import { AsOfMark } from './as-of-mark';

/**
 * The page template every workspace route renders -- v195 Phase 4.
 *
 * Five slots, in this order, each optional:
 *
 * 1. Header: the reserved "as of" line of a page served from page memory
 *    (`sb-as-of-mark`, v249) on the left, `[page-actions]` on the right.
 *    The actions slot is the only home for a destructive control
 *    (killswitch, restart, stop, clear, discard, delete), and each opens
 *    `sb-confirm-dialog`: the killswitch as `danger`, everything else as
 *    `danger-quiet`.
 * 2. `[page-scope]`: filters and scope only (horizon, side, dates, tabs).
 * 3. `[page-kpis]`: the headline figures, one KPI strip.
 * 4. `[page-primary]`: the main table or chart, full width.
 * 5. `[page-secondary]`: the rest, two columns from lg (1440px), one below.
 *
 * Anything without a slot attribute (a confirm dialog, a drawer) is
 * projected last. An empty slot is `:empty` and hidden, so it takes no space
 * and adds no gap. Give a slot one element carrying its attribute; put a
 * conditional inside that element rather than the attribute inside an
 * `@if`.
 *
 * No heading here (v277 §3.1): the page's one h1 is the top bar's
 * `h1.bar-title`, which reads `RouteTitleService.heading` -- the route
 * title, or the record a detail page names through `setDetail`.
 *
 * No surface of its own: panels inside it carry the surface and border.
 */
@Component({
  selector: 'sb-page',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [AsOfMark],
  host: { '[class.secondary-tablet]': 'secondaryFromTablet()' },
  template: `
    <header class="bar">
      <div class="heading">
        <sb-as-of-mark />
      </div>
      <div class="actions slot"><ng-content select="[page-actions]" /></div>
    </header>
    <div class="scope slot"><ng-content select="[page-scope]" /></div>
    <div class="kpis slot"><ng-content select="[page-kpis]" /></div>
    <div class="primary slot"><ng-content select="[page-primary]" /></div>
    <div class="secondary slot"><ng-content select="[page-secondary]" /></div>
    <ng-content />
  `,
  styleUrl: './page.component.scss',
})
export class Page {
  /** True: the secondary slot is two columns from tablet width, not only from lg. */
  readonly secondaryFromTablet = input(false);
}
```

`frontend/src/app/ui/page.component.scss`: delete the `.title { … }` rule; the comment above `.bar` becomes "baseline: the as-of line and the first line of the actions (buttons, counts, chips) share one baseline when they sit on one line (ui-design.md, mixed sizes align on the baseline)."

Workspaces — the four `sb-page [heading]` bindings go; each page already names its record through `setDetail`:
- `calendar/day/calendar-day.ts`: `<sb-page [heading]="title()">` → `<sb-page>`; in the comment above, "the long date is the page's one h1" → "the long date is the bar's heading (setDetail)".
- `guide/guide.ts`: `<sb-page [heading]="chapter()?.title ?? null">` → `<sb-page>` (a chapter URL sets the detail; bare `/guide` heads "Guide", the Handoff's call).
- `watchlist/ticker-detail.ts`: `<sb-page [heading]="symbol()">` → `<sb-page>`; the comment above becomes "v277 §3.1: the symbol heads the page from the bar (setDetail), and the bar's '‹ Watchlist' is the way back, so no in-page back link and no scope bar (spec §5.2)."
- `credit/credit.ts`: `<sb-page [heading]="title">` → `<sb-page>`; delete `protected readonly title = CREDIT_TITLE;` (keep the `CREDIT_TITLE` export).

`frontend/src/app/workspaces/credit/public-credit.ts`: import `CREDIT_TITLE` beside `CreditPage`; the template's main becomes

```html
      <main class="public-main">
        <h1 class="credit-title">{{ title }}</h1>
        <sb-credit-page mode="public" />
      </main>
```

add `protected readonly title = CREDIT_TITLE;`, and end the doc comment with "The wordmark is a paragraph; the page's one heading is `h1.credit-title`, drawn here because there is no shell bar (v277 correction 2)." In `public-credit.component.scss`, after `.public-main`:

```scss
/* v277 correction 2: the public page's one h1; the shell's bar is absent. */
.credit-title {
  margin: 0 0 var(--space-14);
  color: var(--text);
  font-size: var(--text-title);
  font-weight: 600;
  letter-spacing: -0.02em;
  line-height: 1.25;
}
```

- [ ] **Step 4: Run the specs, the gates and the collision checks**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/shell.spec.ts --include src/app/ui/page.spec.ts --include src/app/ui/headings.spec.ts --include src/app/ui/type-gates.spec.ts --include src/app/ui/layout.spec.ts --include src/app/ui/title-usage.spec.ts --include src/app/workspaces/workspace-consistency.spec.ts --include src/app/workspaces/calendar/day/calendar-day.spec.ts --include src/app/workspaces/guide/guide.spec.ts --include src/app/workspaces/watchlist/ticker-detail.spec.ts --include src/app/workspaces/credit/credit.spec.ts --include src/app/workspaces/credit/public-credit.spec.ts --include src/app/workspaces/dashboard/dashboard.spec.ts`
Expected: PASS, 0 failed.

Run: `git grep -n "<h1" frontend/src/app/ui/page.ts; git grep -nE "\[heading\]=|heading=\"" -- frontend/src/app/workspaces | grep "<sb-page"`
Expected: no output (v278 gate A1; no page binds the deleted input).

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/shell/shell.html frontend/src/app/shell/shell.ts frontend/src/app/shell/shell.component.scss frontend/src/app/shell/shell.spec.ts frontend/src/app/ui/page.ts frontend/src/app/ui/page.component.scss frontend/src/app/ui/page.spec.ts frontend/src/app/ui/headings.spec.ts frontend/src/app/workspaces/workspace-consistency.spec.ts frontend/src/app/workspaces/calendar/day/calendar-day.ts frontend/src/app/workspaces/guide/guide.ts frontend/src/app/workspaces/watchlist/ticker-detail.ts frontend/src/app/workspaces/credit tests/.audit-keep.toml
git commit -m "feat(v277): the one h1 is the bar's; sb-page draws none (V277-58)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V277-58b: The as-of mark check re-pointed

**Model:** haiku — one browser check and its pure helpers: swap a selector, drop three title rules, add two mark rules, with the tests given.

**Files:**
- Modify: `frontend/scripts/v249-as-of-mark-check.mjs`, `frontend/scripts/v249-as-of-mark-check-lib.mjs`
- Test: `frontend/scripts/v249-as-of-mark-check-lib.test.mjs`

**Interfaces:**
- Consumes: `header.topbar h1.bar-title` and `sb-page header.bar .heading > sb-as-of-mark` (V277-58). The heading block now holds the mark alone.
- Produces: `BAR_TITLE = 'header.topbar h1.bar-title'` (lib export); `markProblems(m, state)` judges the mark against the page's heading block, never a title: inside it, on one line (`m.mark.height < 2 * m.lineHeight`), inside the viewport, unclipped, plus the unchanged copy and Retry rules. `measureHeading` returns `{ viewport, heading, mark, lineHeight, title, text, hit, failed }` (no `h1`); `title` is read from the bar for the log line only. The check is re-pointed, not deleted (v278 collision map).
- Not here: `checkDegraded` (it opens `aside.live-column` / `sb-live-strip`, which V277-63 deletes) is left as it is.

- [ ] **Step 1: Write the failing tests**

In `frontend/scripts/v249-as-of-mark-check-lib.test.mjs`, add `BAR_TITLE` to the import list, and replace the `box` and `measured` helpers:

```js
const box = (over = {}) => ({ right: 300, top: 20, bottom: 40, height: 20, scrollWidth: 284, clientWidth: 284, ...over });
const ok = { glyph: true, retryVisible: true };
/** v277: the heading block holds the mark alone; no title box any more. */
const measured = (over = {}) => ({
  viewport: 390, heading: box({ top: 10, bottom: 50, height: 40 }), mark: box(), lineHeight: 19,
  text: 'as of 14:05 · updating', hit: { w: 44, h: 44 }, failed: ok, ...over,
});
```

Replace the test 'markProblems: title whole and inside, mark on its own line, unclipped and inside' with:

```js
test('BAR_TITLE: the page heading lives in the top bar (v277 §3.1)', () => {
  assert.equal(BAR_TITLE, 'header.topbar h1.bar-title');
});

test('markProblems: the mark inside the heading, on one line, unclipped and inside the viewport', () => {
  assert.deepEqual(markProblems(measured({ mark: box({ top: 5 }) }), 'updating'), ['mark is not inside the page heading']);
  assert.deepEqual(markProblems(measured({ mark: box({ bottom: 60 }) }), 'updating'), ['mark is not inside the page heading']);
  assert.deepEqual(markProblems(measured({ mark: box({ height: 38 }) }), 'updating'), ['mark wraps onto a second line']);
  assert.deepEqual(markProblems(measured({ mark: box({ right: 420 }) }), 'updating'), ['mark runs past the viewport (420 > 390)']);
  assert.deepEqual(markProblems(measured({ mark: box({ scrollWidth: 300 }) }), 'updating'), ['mark text is clipped']);
});

test('markProblems has no title rule: a title box, even a truncated one, changes nothing (v277)', () => {
  assert.deepEqual(markProblems(measured({ h1: box({ scrollWidth: 999, right: 999 }) }), 'updating'), []);
});
```

In 'markProblems (failed): glyph and visible Retry always, a 44 px hit area on touch widths only', the 1440 case drops its title box: `markProblems(failed({ viewport: 1440, hit: { w: 40, h: 24 } }), 'failed')` → `[]`.

- [ ] **Step 2: Run them to see them fail**

Run: `node --test frontend/scripts/v249-as-of-mark-check-lib.test.mjs`
Expected: FAIL — `BAR_TITLE` is undefined; `markProblems` reads `m.h1.scrollWidth` of undefined (TypeError) in every case built by the new `measured`.

- [ ] **Step 3: Implement**

`frontend/scripts/v249-as-of-mark-check-lib.mjs`:

- The `LONGEST_DAY` neighbourhood comment "Calendar day: its heading (the long date) is the longest a workspace shows." → "Calendar day: its heading (the long date, in the bar since v277) is the longest one; the mark sits in the page under it."
- Add after `DEGRADED_WORDS`:

```js
/** v277 §3.1: the page's one h1 is the top bar's; sb-page keeps only the as-of line. */
export const BAR_TITLE = 'header.topbar h1.bar-title';
```

- Replace `markProblems` and its doc comment:

```js
/**
 * `m` from measureHeading: { viewport, heading, mark (boxes), lineHeight, text, hit, failed }. Empty = pass.
 * v277: the h1 moved to the bar, so the mark is judged against the heading block it is the only
 * child of -- inside it, on one line, inside the viewport, unclipped -- never against a title.
 */
export function markProblems(m, state) {
  const problems = [];
  const words = state === 'failed' ? 'refresh failed' : 'updating';
  const shown = (m.text ?? '').trim();
  if (MARK.exec(shown)?.[1] !== words) problems.push(`mark reads "${shown}", expected "as of HH:MM · ${words}"`);
  if (m.mark.top < m.heading.top - 1 || m.mark.bottom > m.heading.bottom + 1) problems.push('mark is not inside the page heading');
  if (m.mark.height >= 2 * m.lineHeight) problems.push('mark wraps onto a second line');
  if (m.mark.right > m.viewport + 0.5) problems.push(`mark runs past the viewport (${Math.round(m.mark.right)} > ${m.viewport})`);
  if (m.mark.scrollWidth > m.mark.clientWidth + 1) problems.push('mark text is clipped');
  return state === 'failed' ? [...problems, ...retryProblems(m)] : problems;
}
```

`frontend/scripts/v249-as-of-mark-check.mjs`:

- Header comment: after the first line add ` * v277 V277-58b: the page title moved to the top bar (h1.bar-title); the mark stays in sb-page's heading and is checked there.`
- Import `BAR_TITLE` from the lib (add it to the import list).
- Replace `measureHeading`:

```js
/** Runs in the page: the heading block and mark boxes, the mark's line height and words, the Retry hit area. */
function measureHeading({ heading: selector, barTitle }) {
  const heading = document.querySelector(selector);
  const mark = heading?.querySelector('sb-as-of-mark .as-of');
  if (!heading || !mark) return null;
  const box = (el) => {
    const r = el.getBoundingClientRect();
    return { right: r.right, top: r.top, bottom: r.bottom, height: r.height, scrollWidth: el.scrollWidth, clientWidth: el.clientWidth };
  };
  const style = getComputedStyle(mark);
  const lineHeight = parseFloat(style.lineHeight) || parseFloat(style.fontSize) * 1.2;
  const retry = mark.querySelector('button.retry');
  const r = retry?.getBoundingClientRect();
  // .sb-hit's ::after is max(100%, --hit-min) on each side.
  const hitMin = retry ? parseFloat(getComputedStyle(retry).getPropertyValue('--hit-min')) || 0 : 0;
  return {
    viewport: window.innerWidth, heading: box(heading), mark: box(mark), lineHeight,
    title: (document.querySelector(barTitle)?.textContent ?? '').trim(),
    text: (mark.querySelector('.as-of-text')?.textContent ?? '').trim(),
    hit: r ? { w: Math.max(r.width, hitMin), h: Math.max(r.height, hitMin) } : { w: 0, h: 0 },
    failed: { glyph: (mark.querySelector('.glyph')?.textContent ?? '').trim() !== '', retryVisible: Boolean(r && r.width > 0) },
  };
}
```

- Replace `settled`:

```js
async function settled(page, title = null) {
  await page.locator(BAR_TITLE).first().waitFor({ state: 'visible', timeout: 90000 });
  await page.locator(`${HEADING} sb-as-of-mark`).first().waitFor({ state: 'attached', timeout: 90000 });
  if (title) {
    await page.waitForFunction(([sel, t]) => document.querySelector(sel)?.textContent?.trim() === t,
      [BAR_TITLE, title], { timeout: 30000 });
  }
  await page.waitForFunction(() => !document.querySelector('main [aria-busy="true"]'), null, { timeout: 90000 });
}
```

- Every `page.evaluate(measureHeading, HEADING)` (four in `checkMark`) becomes `page.evaluate(measureHeading, { heading: HEADING, barTitle: BAR_TITLE })`. The `heading-${at}` failure text "no sb-page heading with an sb-as-of-mark" stays.

- [ ] **Step 4: Run the tests and a syntax check**

Run: `node --test frontend/scripts/v249-as-of-mark-check-lib.test.mjs`
Expected: PASS, 0 failed.

Run: `node --check frontend/scripts/v249-as-of-mark-check.mjs`
Expected: no output, exit 0.

Run: `git grep -nE "sb-page h1|m\.h1|h1: box" -- frontend/scripts/v249-as-of-mark-check*.mjs; git grep -nP "\x08" -- frontend/src frontend/scripts`
Expected: no output.

The browser run itself needs the local admin and is V277-74's (release check); this task does not start it.

- [ ] **Step 5: Commit**

```bash
git add frontend/scripts/v249-as-of-mark-check.mjs frontend/scripts/v249-as-of-mark-check-lib.mjs frontend/scripts/v249-as-of-mark-check-lib.test.mjs
git commit -m "test(v277): the as-of mark check reads the mark in sb-page and the title in the bar (V277-58b)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V277-58c: Section heads draw h2 only; route focus and Retry land on the bar's h1

**Model:** sonnet — focus timing and the ui/shell import rule must both hold; the section-head and gallery edits are mechanical.

Split from V277-58 at the 20 KB cap (the ledger's `58b` is the as-of check, so this half is `58c`). It finishes the ledger row's contract: `SectionHead` always `h2`, and `BAR_HEADING_SELECTOR = 'header.topbar h1'` importable from `route-focus.ts`.

**Files:**
- Modify: `frontend/src/app/ui/section-head.ts`, `frontend/src/app/ui/section-head.component.scss`, `frontend/src/app/ui/section-head.spec.ts`
- Modify: `frontend/src/app/workspaces/gallery/gallery.ts`, `frontend/src/app/workspaces/gallery/gallery.component.scss`
- Modify: `frontend/src/app/ui/headings.spec.ts`, `frontend/src/app/ui/primitives.spec.ts`
- Modify: `frontend/src/app/ui/focus-heading.ts`, `frontend/src/app/ui/focus-heading.spec.ts`
- Modify: `frontend/src/app/shell/route-focus.ts`, `frontend/src/app/shell/route-focus.spec.ts`
- Modify: `frontend/src/app/ui/as-of-mark.ts`, `frontend/src/app/ui/as-of-mark.spec.ts`, `frontend/src/app/ui/page.spec.ts`

**Interfaces:**
- Consumes: `header.topbar > h1.bar-title` (V277-58); `focusHeading` (unchanged).
- Produces: `BAR_HEADING_SELECTOR = 'header.topbar h1'`, defined in `ui/focus-heading.ts` (nothing in `ui/` imports from `shell/`) and re-exported by `shell/route-focus.ts`. `focusWorkspaceHeading(doc)` focuses it (name kept); `AsOfMark`'s Retry focuses it before it retries. `SectionHead` has no `level` input and draws `h2` only. v278 gates A1 (`<h1` absent from `ui/page.ts`) and A2 (`workspace h1` absent from `shell/route-focus.ts`, code and comments) hold after this task.

- [ ] **Step 1: Write the failing tests**

**Section head** (`frontend/src/app/ui/section-head.spec.ts`): add `import { readFileSync } from 'node:fs';` and `import { join } from 'node:path';`. `Host`'s template becomes `<sb-section-head [heading]="'Trades'"><button actions type="button">Export</button></sb-section-head>` with an empty class body; `SlotHost` drops `[level]="1"`; `render()` takes no argument (delete its `level` lines). Replace 'renders the heading at the requested level' with:

```ts
  it('draws its heading as an h2, never an h1: the bar owns the one h1 (v277 §3.1)', () => {
    const el = render();
    expect(el.querySelector('h2')!.textContent).toContain('Trades');
    expect(el.querySelector('h1')).toBeNull();
    const source = readFileSync(join(process.cwd(), 'src/app/ui/section-head.ts'), 'utf8');
    expect(source).not.toMatch(/level = input|<h1/);
  });
```

In 'SectionHead slots (v80 D4)', the two `'h1'` selectors become `'h2'`; 'lets long title wrap' becomes `{ expect(SOURCE_CSS).toMatch(/h2 \{[^}]*overflow-wrap: anywhere/); expect(SOURCE_CSS).not.toMatch(/(^|\s)h1 \{/); }`. 'sets both heading levels in the UI face at 600, sentence case as given' becomes 'sets the h2 in the UI face at 600, sentence case as given', checking only the `h2` rule: `font-family: var(--font-sans)`, `font-weight: 600`, no `text-transform`, `letter-spacing: normal`, `font-size: var(--text-subhead)`. The keyed tests 'projects actions beside the heading' and 'emits exactly one heading element' keep their names.

`frontend/src/app/ui/headings.spec.ts`, `HEADINGS`: delete `['app/ui/section-head.component.scss', 'h1']` and `['app/workspaces/gallery/gallery.component.scss', 'h1']`.

**Focus** — `frontend/src/app/shell/route-focus.spec.ts`, the whole file:

```ts
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { BAR_HEADING_SELECTOR, createHeadingFocuser, focusWorkspaceHeading } from './route-focus';

/** v277 §3.1: the page's one h1 is the top bar's. */
const bar = (title: string): string => `<header class="topbar"><h1 class="bar-title">${title}</h1></header>`;

describe('createHeadingFocuser', () => {
  it('leaves focus alone when the page opens, then focuses the heading on later route changes', () => {
    document.body.innerHTML = `${bar('Dashboard')}<main class="workspace"></main>`;
    const focus = createHeadingFocuser(document);
    focus();
    expect(document.activeElement?.tagName).toBe('BODY');
    focus();
    expect(document.activeElement?.textContent).toBe('Dashboard');
  });
});

describe("focusWorkspaceHeading (v277 §3.1: the bar's h1)", () => {
  it('reads the bar heading selector, re-exported from ui/focus-heading', () => {
    expect(BAR_HEADING_SELECTOR).toBe('header.topbar h1');
  });

  it("moves focus to the bar's h1", () => {
    document.body.innerHTML = `${bar('Trades')}<main class="workspace"></main>`;
    focusWorkspaceHeading(document);
    expect(document.activeElement?.tagName).toBe('H1');
  });

  it('makes the heading programmatically focusable without adding a tab stop', () => {
    document.body.innerHTML = `${bar('Trades')}<main class="workspace"></main>`;
    focusWorkspaceHeading(document);
    expect(document.querySelector('h1')!.getAttribute('tabindex')).toBe('-1');
  });

  it('does nothing when the bar has no heading yet', () => {
    document.body.innerHTML = '<header class="topbar"></header><main class="workspace"></main>';
    expect(() => focusWorkspaceHeading(document)).not.toThrow();
  });

  it("focuses the bar's h1, never a heading inside the workspace", () => {
    document.body.innerHTML = `${bar('Trades')}<main class="workspace"><h1>Stray</h1></main>`;
    focusWorkspaceHeading(document);
    expect(document.activeElement?.textContent).toBe('Trades');
  });

  it('names no workspace heading selector in its source (v278 gate A2)', () => {
    const source = readFileSync(join(process.cwd(), 'src/app/shell/route-focus.ts'), 'utf8');
    expect(source).not.toContain('workspace h1');
  });
});
```

`frontend/src/app/ui/focus-heading.spec.ts`: import `BAR_HEADING_SELECTOR` beside `focusHeading`, and append:

```ts
describe('BAR_HEADING_SELECTOR (v277 §3.1)', () => {
  it("is the top bar's h1, the page's only one", () => {
    expect(BAR_HEADING_SELECTOR).toBe('header.topbar h1');
    document.body.innerHTML = '<header class="topbar"><h1 class="bar-title">Risk</h1></header><main><h2>Panel</h2></main>';
    expect(document.querySelector(BAR_HEADING_SELECTOR)!.textContent).toBe('Risk');
  });
});
```

`frontend/src/app/ui/as-of-mark.spec.ts`: rename 'handles Retry outside any sb-page without throwing and leaves focus where it was (v269)' to 'handles Retry with no bar heading on screen without throwing, and leaves focus where it was (v269, v277)' (body unchanged), and append inside `describe('sb-as-of-mark (v249)', ...)`:

```ts
  it("hands focus to the bar's h1 before Retry runs (v277 §3.1)", async () => {
    const top = document.createElement('header');
    top.className = 'topbar';
    top.innerHTML = '<h1 class="bar-title">Trades</h1>';
    document.body.appendChild(top);
    let focusedAtRetry: Element | null = null;
    retry.mockImplementation(() => { focusedAtRetry = document.activeElement; });
    memory.showServed('/trades', T);
    memory.settleServed('/trades', false);
    await settle();
    el.querySelector<HTMLButtonElement>('button.retry')!.click();
    const h1 = top.querySelector('h1')!;
    expect(focusedAtRetry).toBe(h1);
    expect(h1.getAttribute('tabindex')).toBe('-1');
    expect(retry).toHaveBeenCalledTimes(1);
    top.remove();
  });
```

`frontend/src/app/ui/page.spec.ts` (V277-58 deleted its Retry tests): re-import `vi` from `vitest`, `PageLoader` from `'../routing/page-loader.service'` and `focusWorkspaceHeading` from `'../shell/route-focus'`; add the host

```ts
@Component({
  imports: [Page],
  template: `<header class="topbar"><h1 class="bar-title">Trades</h1></header>
    <main class="workspace"><sb-page><div page-primary>Table</div></sb-page></main>`,
})
class UnderTheBar {}
```

and, in `describe('sb-page (v195 Phase 4)', ...)`:

```ts
  it("leaves route focus to the bar's h1: the page has none (v277 §3.1)", async () => {
    const { el } = await render(UnderTheBar);
    focusWorkspaceHeading(document);
    expect(document.activeElement).toBe(el.querySelector('header.topbar h1'));
  });

  it("moves focus to the bar's h1 before the as-of mark's Retry runs (v269, v277 §3.1)", async () => {
    let focusedAtRetry: Element | null = null;
    const retry = vi.fn(() => { focusedAtRetry = document.activeElement; });
    TestBed.overrideProvider(PageLoader, { useValue: { retry } });
    const { el, fixture } = await render(UnderTheBar);
    const memory = TestBed.inject(PageMemoryService);
    memory.showServed('/trades', Date.parse('2026-11-26T14:07:00Z'));
    memory.settleServed('/trades', false);
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
    el.querySelector<HTMLButtonElement>('sb-as-of-mark button.retry')!.click();
    const h1 = el.querySelector<HTMLElement>('header.topbar h1')!;
    expect(h1.matches(':focus')).toBe(true);
    expect(focusedAtRetry).toBe(h1);
    expect(retry).toHaveBeenCalledTimes(1);
  });
```

- [ ] **Step 2: Run them to see them fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/section-head.spec.ts --include src/app/shell/route-focus.spec.ts --include src/app/ui/focus-heading.spec.ts --include src/app/ui/as-of-mark.spec.ts --include src/app/ui/page.spec.ts --include src/app/ui/headings.spec.ts`
Expected: FAIL — `BAR_HEADING_SELECTOR` is not exported; route focus and Retry do not reach the bar's `h1`; section head draws `h1` and binds `level`; headings.spec flags the unlisted `h1` rules of section head and gallery.

- [ ] **Step 3: Implement**

`frontend/src/app/ui/focus-heading.ts`, after the imports (none today) and before `focusHeading`:

```ts
/** v277 §3.1: the page's one h1, in the top bar. Route focus and the as-of
 *  mark's Retry both land on it. Defined here because nothing in ui/
 *  imports from shell/; shell/route-focus.ts re-exports it. */
export const BAR_HEADING_SELECTOR = 'header.topbar h1';
```

`frontend/src/app/shell/route-focus.ts`: `import { focusHeading } from '../ui/focus-heading';` becomes

```ts
import { BAR_HEADING_SELECTOR, focusHeading } from '../ui/focus-heading';

export { BAR_HEADING_SELECTOR } from '../ui/focus-heading';
```

and `focusWorkspaceHeading` with its comment becomes:

```ts
/**
 * Move focus to the page's heading after a route change: the top bar's h1
 * (v277 §3.1), which names the new page.
 *
 * In an SPA nothing moves focus on navigation: it stays on the nav link that
 * was just activated, so a screen-reader user is told nothing about the page
 * that replaced the one they were on, and a keyboard user's next Tab
 * continues through the rail rather than into the content.
 *
 * The focus step (`tabindex="-1"`, not a tab stop) lives in `focusHeading`.
 */
export function focusWorkspaceHeading(doc: Document): void {
  focusHeading(doc.querySelector<HTMLElement>(BAR_HEADING_SELECTOR));
}
```

`frontend/src/app/ui/as-of-mark.ts`: `import { focusHeading } from './focus-heading';` → `import { BAR_HEADING_SELECTOR, focusHeading } from './focus-heading';`; in the class comment "Retry hands focus to the page's own `<h1>`." → "Retry hands focus to the page's heading, the top bar's h1 (v277 §3.1)."; `retryFromTitle` becomes:

```ts
  /** Focus moves first: the button is destroyed when the state leaves `failed`. */
  protected retryFromTitle(): void {
    focusHeading(this.host.nativeElement.ownerDocument.querySelector<HTMLElement>(BAR_HEADING_SELECTOR));
    this.loader.retry();
  }
```

`frontend/src/app/ui/section-head.ts`: the template line `@if (level() === 1) { <h1>{{ h }}</h1> } @else { <h2>{{ h }}</h2> }` → `<h2>{{ h }}</h2>`; delete `readonly level = input<1 | 2>(1);`. In the doc comment replace the paragraph "The level is an input rather than inferred, … would silently produce two h1s on one page." with "It always draws an h2 (v277 §3.1): the page's one h1 is the top bar's." `section-head.component.scss`: delete the `h1 { … }` rule; the comment above it becomes "v195 §1.3: sentence case as given, in the UI face. The h2 marks a section above several panels, a step above their 13px titles."

`frontend/src/app/workspaces/gallery/gallery.ts`: run `sed -i -E '/<sb-section-head/s/ \[level\]="2"//' frontend/src/app/workspaces/gallery/gallery.ts` (section-head lines only; `sb-confidence-cell [level]` stays). Then the panel heading "sb-section-head, level 2 (level 1 is the page h1 sb-page renders), back and status slots" → "sb-section-head: an h2 under the bar's h1, back and status slots"; the demo `heading="Level 2 heading"` → `heading="Section heading"`; the comment "the route title is the h1, as on every page" → "the bar's h1 carries the route title, as on every page". `gallery.component.scss`: delete the `h1 { … }` rule.

`frontend/src/app/ui/primitives.spec.ts`, `PROMOTED_ALLOWLIST`: the comment "Trade detail's <h1> is a ticker span plus a live sb-status-indicator --" → "Trade detail's heading row (role=heading, level 2) is a ticker span plus a live sb-status-indicator --".

- [ ] **Step 4: Run the specs, the gates and the v278 checks**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/section-head.spec.ts --include src/app/shell/route-focus.spec.ts --include src/app/ui/focus-heading.spec.ts --include src/app/ui/as-of-mark.spec.ts --include src/app/ui/page.spec.ts --include src/app/ui/headings.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/ui/type-gates.spec.ts --include src/app/ui/title-usage.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts --include src/app/workspaces/workspace-consistency.spec.ts --include src/app/shell/shell.spec.ts`
Expected: PASS, 0 failed.

Run: `git grep -n "workspace h1" frontend/src/app/shell/route-focus.ts; git grep -n "<h1" frontend/src/app/ui/page.ts; git grep -n "level" -- frontend/src/app/ui/section-head.ts; git grep -n "from '\.\./shell\|from '\.\./\.\./shell" -- frontend/src/app/ui/focus-heading.ts frontend/src/app/ui/as-of-mark.ts`
Expected: no output (v278 A2 and A1; no level input; ui/ reads nothing from shell/).

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/ui/section-head.ts frontend/src/app/ui/section-head.component.scss frontend/src/app/ui/section-head.spec.ts frontend/src/app/workspaces/gallery/gallery.ts frontend/src/app/workspaces/gallery/gallery.component.scss frontend/src/app/ui/headings.spec.ts frontend/src/app/ui/primitives.spec.ts frontend/src/app/ui/focus-heading.ts frontend/src/app/ui/focus-heading.spec.ts frontend/src/app/shell/route-focus.ts frontend/src/app/shell/route-focus.spec.ts frontend/src/app/ui/as-of-mark.ts frontend/src/app/ui/as-of-mark.spec.ts frontend/src/app/ui/page.spec.ts
git commit -m "feat(v277): section heads draw h2; route focus and Retry land on the bar's h1 (V277-58c)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

