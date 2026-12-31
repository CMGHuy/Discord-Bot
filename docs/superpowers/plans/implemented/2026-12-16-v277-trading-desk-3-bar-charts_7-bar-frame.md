# v277 — Trading desk, release 3, part 7: the bar's frame, indices, wordmark and viewer lock

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-16-v277-trading-desk-design-system-design.md](../specs/2026-12-16-v277-trading-desk-design-system-design.md) (§3.1 "One bar", §3.2 "Where each current element goes", and "Brief-time corrections, release 3", items 2, 11, 16, 17 and 18)
**Index:** [2026-12-16-v277-trading-desk-3-bar-charts_0-index.md](2026-12-16-v277-trading-desk-3-bar-charts_0-index.md) — Global Constraints, Parallelisation, the task ledger and the Handoff bind every task here.

Tasks V277-64, V277-64b, V277-65, V277-65b, run in that order. Parts 1–6 are merged first, so the bar already holds `sb-parent-link` (from 640), `h1.bar-title`, and `div.status-cluster` with the viewer badge, the voice chip while it waits for its tap, and `sb-status-button`; the chips, trend strip, pills and dock are gone and `div.workspace-row` holds only `main.workspace`. This part gives the bar its final frame: heights, one shrinking item, the search field or icon, progress on the bottom edge, no wordmark and no theme button (V277-64). Then the index figures join it and the tape becomes the Dashboard's (V277-64b), the wordmark moves to the More sheet and the sign-in page (V277-65), and the phone viewer gets a lock on the profile button while the bot halo goes (V277-65b).

**Width budget (correction 17: declared, never measured at run time).** Two reductions below 1440px keep every item but the title whole at 1024, where the bar has 960px beside the rail: the search field reads "Search" without its key hint (V277-64), and an index shows its label and change, its price left to screen readers (V277-64b). The viewer badge shows the account name from 1920px only (V277-65b). V277-66b's stressed-bar probe measures the result in a real browser; no task here opens one.

Commands run from the worktree root. The narrow frontend run is
`node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include <spec path relative to frontend/>` (several `--include`s allowed). Never `cd frontend`; never the full suite. Releases 1 and 2 and parts 1–6 edited several of the files below: find code by selector, symbol or test name, never by a line number, and keep every edit those tasks made that this task does not name.

# Phase 36: the bar's frame

### Task V277-64: Bar frame: heights, §3.1 order, one shrinking item, progress on the bottom edge

**Model:** sonnet — a template and stylesheet rewrite of the one bar every page shares, with old order, theme and wordmark tests rewritten across nine describes.

Spec §3.1 and corrections 16 and 17. The bar is 48px from 1024px and 56px below. From 1024 it shows the search field, below it the search icon. Only the title shrinks: every other item keeps its width. The wordmark (V277-65 gives it its new homes) and the theme button leave; the theme stays in the profile menu's Theme row at every width and in the palette's "Switch theme". The route load bar moves from the bar's top edge to its bottom edge, the scan strip keeps hanging directly under it, so both can show at once without covering each other.

`div.status-cluster` stays as the wrapper, in the order parts 5 left it (viewer badge, voice chip, status button): the status button then keeps its place beside search when the voice chip goes.

**Files:**
- Modify: `frontend/src/app/shell/shell.html`, `frontend/src/app/shell/shell.ts`, `frontend/src/app/shell/shell.component.scss`, `frontend/src/app/shell/shell.spec.ts`
- Modify: `frontend/src/app/ui/hit-area.spec.ts` (its `PADDED` list names the bar's wordmark link)
- Modify: `frontend/src/app/ui/layout.spec.ts` (only if V277-63 left the pin, Step 1)
- No change, though the ledger lists them: `frontend/scripts/v246-bar-alignment-check*.mjs` measure the `sb-field` rows of five pages and never select the top bar; `tests/.audit-keep.toml` keys no test this task renames or deletes (Step 4 proves it)

**Interfaces:**
- Consumes: `sb-parent-link` with `:host { flex: none; }` (V277-57); `h1.bar-title` with `flex: 1 1 auto; min-width: 0` (V277-58); `div.status-cluster`, `Shell.voiceInBar` (V277-62, V277-62c); `sb-drawer.activity-drawer` outside the bar (V277-63); `viewportStub(viewport)` (V277-21); `ViewportService.isNarrow` (true below 1024).
- Produces (ledger contract): `--topbar-h` 48px, 56px below 1024; `header.topbar` children in order `sb-parent-link` (from 640), `h1.bar-title`, `div.status-cluster`, `button.palette-trigger` (from 1024) or `button.search-trigger` (below), `sb-profile-menu`, `sb-load-bar.route-bar` (while a route loads), `sb-scan-progress`; the rule `.topbar > :not(.bar-title) { flex: none; }`; `Shell.searchField: Signal<boolean>`; no `a.brand`, `.topbar-divider`, `button.theme-toggle`. V277-64b inserts `sb-bar-indices` after `h1.bar-title`.

- [ ] **Step 1: Write the failing tests**

**`shell.spec.ts`.**

(a) Append a describe:

```ts
describe('the bar frame (v277 §3.1)', () => {
  const css = SHELL_CSS.replace(/\/\*[\s\S]*?\*\//g, '').replace(/\s+/g, ' ');

  function render(viewport: Viewport): HTMLElement {
    TestBed.configureTestingModule({ providers: shellProviders() });
    TestBed.overrideProvider(ViewportService, { useValue: viewportStub(viewport) });
    const fixture = createShell();
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  const FIELD = ['sb-parent-link', 'h1.bar-title', 'div.status-cluster', 'button.palette-trigger', 'sb-profile-menu', 'sb-scan-progress'];
  const ICON = ['sb-parent-link', 'h1.bar-title', 'div.status-cluster', 'button.search-trigger', 'sb-profile-menu', 'sb-scan-progress'];
  it.each<[Viewport, string[]]>([['xs', ICON.slice(1)], ['sm', ICON], ['md', FIELD], ['lg', FIELD], ['xl', FIELD]])(
    'orders the bar at %s', (viewport, order) => {
      const bar = render(viewport).querySelector('header.topbar')!;
      expect(bar.children).toHaveLength(order.length);
      order.forEach((selector, index) => expect(bar.children[index].matches(selector), selector).toBe(true));
    });

  it.each<Viewport>(['xs', 'sm', 'lg'])('holds no wordmark, divider or theme button at %s', (viewport) => {
    const el = render(viewport);
    expect(el.querySelector('header.topbar')!.querySelector('a.brand, .word, .topbar-divider, button.theme-toggle')).toBeNull();
    expect(el.querySelector('nav.rail > a.rail-brand')).not.toBeNull();   // CSS hides the rail on a phone
  });

  it('names the icon that replaces the search field below 1024', () => {
    const search = render('sm').querySelector('button.search-trigger')!;
    expect(search.getAttribute('aria-label')).toBe('Search or jump to a page');
    expect(search.querySelector('sb-icon')!.getAttribute('title')).toBe('Search');
  });

  it('is 48px from 1024px and 56px below, whatever the pointer', () => {
    expect(ruleBody(SHELL_CSS, '.shell')).toContain('--topbar-h: 48px;');
    expect(css).toMatch(/@media \(max-width: 1023px\) \{ \.shell \{ --topbar-h: 56px; \} \}/);
    expect(css.match(/--topbar-h:/g)).toHaveLength(2);
  });

  it('shrinks the title and nothing else', () => {
    expect(ruleBody(SHELL_CSS, '.topbar > :not(.bar-title)')).toBe('flex: none;');
    expect(ruleBody(SHELL_CSS, '.palette-trigger')).not.toMatch(/(?:^| )flex:/);
    expect(ruleBody(SHELL_CSS, '.status-cluster')).not.toMatch(/min-width|margin-left/);
  });

  it('shortens the search field to its icon and one word below 1440', () => {
    expect(ruleBody(SHELL_CSS, '.palette-trigger')).toContain('width: 260px;');
    expect(css).toMatch(/@media \(max-width: 1439px\) \{[^@]*\.palette-trigger \{ width: auto; \}/);
    expect(css).toMatch(/@media \(max-width: 1439px\) \{[^@]*\.palette-trigger \.trigger-more, \.palette-trigger \.shortcut \{ display: none; \}/);
  });
});
```

(b) `describe('shell navigation', …)`:
- replace release 2's 'puts the route bar on the edge opposite the scan strip, named for no transition (v277 §2.6, source text)' with:

```ts
  it('puts the route bar on the bottom edge with the scan strip under it, named for no transition (v277 correction 16)', () => {
    const css = componentCss('app/shell/shell.ts');
    expect(ruleBody(css, '.topbar > .route-bar')).toContain('inset: auto 0 0;');
    expect(ruleBody(css, '.topbar > sb-scan-progress')).toContain('inset: 100% 0 auto 0;');
    expect(css).not.toContain('view-transition-name');
    expect(css).not.toMatch(/route-loading-(?:overlay|mark)|sb-route-spin/);
  });
```

- delete 'lets the palette trigger give way while the parent link keeps its width (v277 §3.1)' (V277-57b's; the frame describe states the new rule, `parent-link.spec.ts` keeps the link's `flex: none`).

(c) Delete `describe('shell phone bar worst case (v210)', …)`: the cluster no longer shrinks.

(d) `describe('shell top bar (v195 Phase 3, correction 9)', …)`: in 'leads the bar with the wordmark, the divider and the parent link, empty on a list page (v277 §3.1)' drop "the wordmark, the divider and" from the name, and the selector list becomes `['sb-parent-link', 'h1.bar-title']`. In 'sizes the rail and the bar from two shell tokens, with no animated width', `'--topbar-h: 40px;'` → `'--topbar-h: 48px;'` and the last two lines (the touch-rule comment and its `toMatch`) go.

(e) `describe('shell top-bar cluster (v195 Phase 3)', …)`: delete `themeButton` and the four tests that read it or its rule: 'toggles Dark blue from the bar: …', the `it.each` 'starts $case', 'is a 44px-hit icon button with the theme glyph …', 'shows the pressed state as the accent glyph on the accent tint'.

(f) `describe('v225: one theme across the bar button and the profile menu', …)` becomes `describe('the theme lives in the profile menu (v225, v277 §3.2)', …)`. Delete `barButton` and its three tests; keep the helpers. In their place:

```ts
  it.each<Viewport>(['xs', 'sm', 'lg'])('switches from the menu row, the only control in the frame, at %s', async (viewport) => {
    TestBed.overrideProvider(ViewportService, { useValue: viewportStub(viewport) });
    const { fixture, el } = await mount();
    expect(html.dataset['theme']).toBe('desk');
    expect(el.querySelector('button.theme-toggle')).toBeNull();
    await openMenu(fixture, el);
    segment(el, 'Dark blue').click();
    await settle(fixture);
    expect([html.dataset['theme'], stored.get('ui.theme'), pressedSegment(el)]).toEqual(['navy', 'navy', 'Dark blue']);
    segment(el, 'Trading desk').click();
    await settle(fixture);
    expect([html.dataset['theme'], stored.get('ui.theme')]).toEqual(['desk', 'desk']);
  });

  it.each([
    { stored: 'navy', applied: 'navy', label: 'Dark blue' },
    { stored: 'desk', applied: 'desk', label: 'Trading desk' },
    { stored: 'graphite', applied: 'desk', label: 'Trading desk' },   // the retired Black, left as stored
  ])('starts on $applied when this browser stored $stored', async (row) => {
    stored.set('ui.theme', row.stored);
    const { fixture, el } = await mount();
    await openMenu(fixture, el);
    expect([html.dataset['theme'], pressedSegment(el), stored.get('ui.theme')]).toEqual([row.applied, row.label, row.stored]);
  });
```

(g) `describe('shell on a phone (v195 Phase 3)', …)`: delete the bar order test ('leads the phone bar with the diamond and the wordmark, …', as V277-57b, 58 and 62 left it): the frame describe covers its order, icon name and absences.

(h) `describe('shell command palette (v195 §3.1)', …)`: in the `beforeEach` fake, `isNarrow: signal(false)` → `isNarrow: phone`. In 'puts the trigger after the cluster, before the avatar, and opens the palette from it', the `nextElementSibling` line becomes `expect(trigger.nextElementSibling!.matches('sb-profile-menu')).toBe(true);`.

(i) Delete `describe('shell top bar (v203, spec v202 §3)', …)` whole (order and the two wordmark tests; V277-65's `wordmark.spec.ts` takes over the wordmark's colours, weights and real space).

**`hit-area.spec.ts`.** In `PADDED` delete the row `['src/app/shell/shell.html', /<a class="brand sb-hit" routerLink="\/dashboard"/]` and its v203 comment. The `rail-brand` and `parent-link` rows stay.

**`layout.spec.ts`.** `git grep -n "app/shell/shell top=var(--topbar-h)" -- frontend/src/app/ui/layout.spec.ts`: the pin's only rule was `.live-column`, deleted in V277-63. If the line is still there, delete it; `app/shell/shell top=0` and `app/ui/split-host top=var(--topbar-h)` stay.

- [ ] **Step 2: Run them to see them fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/shell.spec.ts`
Expected: FAIL — the bar still starts with `a.brand`, holds `button.theme-toggle`, draws the field at `sm`, is 40px, and the route bar sits at `inset: 0 0 auto`.

- [ ] **Step 3: Implement**

**`shell.html`**, inside `<header class="topbar">`:
1. Delete the wordmark comment, the `<a class="brand sb-hit" …>` element and `<span class="topbar-divider" …>`. The `@if (!isPhone()) { … }` block keeps only V277-57b's comment and `<sb-parent-link />`.
2. Replace the search block (comment, `@if (!isPhone())` … `@else` …) with:

```html
      <!-- v195 §3.1, v277 §3.1: the command palette's trigger (Ctrl K): a field from
           1024px, an icon below. Below 1440px the field says "Search" alone. -->
      @if (searchField()) {
        <button sb-button variant="ghost" type="button" class="palette-trigger"
                aria-haspopup="dialog" [attr.aria-expanded]="paletteOpen()"
                aria-keyshortcuts="Control+K Meta+K /" (click)="openPalette()">
          <span class="glyph" aria-hidden="true"><sb-icon name="search" /></span>
          <span class="trigger-text">Search<span class="trigger-more"> or jump…</span></span>
          <kbd class="shortcut" aria-hidden="true">{{ paletteShortcut }}</kbd>
        </button>
      } @else {
        <button sb-button variant="icon" type="button" class="search-trigger"
                aria-label="Search or jump to a page" (click)="onSearchRequested()">
          <sb-icon name="search" />
        </button>
      }
```

3. Delete the theme comment and its whole `@if (!isPhone()) { <button … class="theme-toggle sb-hit" …> … <sb-hint …/> }` block.
4. The comment above the route bar becomes `<!-- v277 correction 16: both progress cues sit on the bar's bottom edge, the route bar inside it and the scan strip hanging under it, never in the flow. In the sticky bar they show on every route. -->`.

**`shell.ts`.**
1. Replace `protected readonly isPhone = inject(ViewportService).isPhone;` with:

```ts
  private readonly viewport = inject(ViewportService);
  protected readonly isPhone = this.viewport.isPhone;
  /** The search field from 1024px, its icon below (v277 §3.1). */
  protected readonly searchField = computed(() => !this.viewport.isNarrow());
```

2. Delete `themeToggleRef` with its comment, and `viewChild` and `ElementRef` from the `@angular/core` import. `theme` stays (the profile menu reads it); its comment becomes "Trading desk or Dark blue for this browser (specs v225, v277): the profile menu's Theme row writes through ThemeService, which owns `ui.theme`, `data-theme` and the theme-color meta."

**`shell.component.scss`.**
1. `.shell`: `--topbar-h: 40px;` → `--topbar-h: 48px;`; its comment becomes `/* v247, v277 §3.1: a 64px icon rail and a 48px bar (56px below 1024). One state, so nothing here animates. */`.
2. After the `.topbar:has(> sb-profile-menu.menu-open)` rule add:

```scss
/* v277 §3.1: only the title shrinks; every other item keeps its width. */
.topbar > :not(.bar-title) {
  flex: none;
}
```

3. Delete `.brand`, `.brand sb-icon`, `.brand .word`, `.brand .word span:last-child`, `.topbar-divider`, `.theme-toggle` and `.theme-toggle[aria-pressed='true'] …`, each with its comment.
4. `.palette-trigger`: replace the v253 comment, `flex: 0 20 260px;` and `min-width: 0;` with `width: 260px;`. Its lead comment becomes `/* v195 §3.1: the palette trigger, a field-shaped quiet button, from 1024px. */`. Its `.glyph`, `.trigger-text` and `.shortcut` rules stay.
5. `.topbar > .route-bar`: `inset: 0 0 auto;` → `inset: auto 0 0;`; its comment becomes `/* v253 §3, v277 correction 16: on the bar's bottom edge; the scan strip hangs just under it. */`.
6. `.status-cluster`: delete `margin-left: auto;` (the growing title pushes it right); in its comment "pushed to the bar's right edge and tighter" → "tighter".
7. In `@include touch { … }` delete the `.shell { --topbar-h: 48px; }` rule and its "so the bar grows to hold them" clause; keep `.palette-trigger .shortcut { display: none; }`. Replace the whole `@include tablet-down { .palette-trigger … }` block and its comment with:

```scss
/* v277 §3.1: 56px where the controls are 44px tall; the field gives way to the icon there. */
@include tablet-down {
  .shell {
    --topbar-h: 56px;
  }
}
```

8. The `@include below-wide { .topbar { gap … } }` block keeps its gap and gains two rules; its comment becomes `/* Between 1024 and 1439 the bar has no slack: tighter gaps and a one-word search field keep every item but the title whole (v253 audit, v277 §3.1). */`:

```scss
  .palette-trigger {
    width: auto;
  }
  .palette-trigger .trigger-more,
  .palette-trigger .shortcut {
    display: none;
  }
```

9. In `@include phone`: delete `.status-cluster { min-width: 0; }` with its v210 comment. Keep `sb-voice-chip { flex: none; }`; its comment becomes `/* v227: the voice chip is the tap target; it never shrinks. */`. The comment above the block becomes `/* Everything here is a removal: the bar never wraps to a second row, and the rail gives way to the bottom tab bar. */`.

- [ ] **Step 4: Run the specs, the gates and the greps**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/shell.spec.ts --include src/app/shell/parent-link.spec.ts --include src/app/shell/toast-host.spec.ts --include src/app/shell/palette/palette-items.spec.ts --include src/app/ui/hit-area.spec.ts --include src/app/ui/layout.spec.ts --include src/app/ui/split-host.spec.ts --include src/app/ui/headings.spec.ts --include src/app/ui/money-colour.spec.ts --include src/app/ui/type-gates.spec.ts --include src/app/ui/scss-rules.spec.ts --include src/app/ui/motion-home.spec.ts --include src/app/ui/primitives.spec.ts`
Expected: PASS, 0 failed.

Run: `git grep -nE "a\.brand|class=\"brand|\.brand |topbar-divider|theme-toggle|themeToggle" -- frontend tests/.audit-keep.toml`
Expected: only the absence checks in `frontend/src/app/shell/shell.spec.ts`.

Run: `python -m pytest tests/dev/test_audit_protect.py -q`
Expected: PASS (no keep key names a deleted test).

Run: `git grep -nP "\x08" -- frontend/src frontend/scripts`
Expected: no output.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/shell/shell.html frontend/src/app/shell/shell.ts frontend/src/app/shell/shell.component.scss frontend/src/app/shell/shell.spec.ts frontend/src/app/ui/hit-area.spec.ts frontend/src/app/ui/layout.spec.ts
git commit -m "feat(v277): the bar is 48/56px, only its title shrinks, progress on its bottom edge; wordmark and theme button out (V277-64)"
```

### Task V277-64b: Indices in the bar; the tape on the Dashboard only

**Model:** sonnet — a new store-fed component with per-width floors and a proxy rule, plus a route condition that moves the tape and two older layout tests.

Spec §3.1 and correction 17: S&P 500 shows in the bar from 640px, Nasdaq 100 and VIX from 1024px, none on a phone, where the status menu carries them. The Dashboard's tape repeats them by design. `sb-tape` renders on the Dashboard only, from 640px, under the bar, at its height of today (v278 assumption A5). A proxy row never shows its price (v171 D7: an ETF price must not read as an index level); the bar says "proxy" beside its change. The change takes its colour from its printed sign, so a move that rounds to zero is neutral.

**Files:**
- Create: `frontend/src/app/shell/bar-indices.ts`, `frontend/src/app/shell/bar-indices.component.scss`, `frontend/src/app/shell/bar-indices.spec.ts`
- Modify: `frontend/src/app/shell/shell.html`, `frontend/src/app/shell/shell.ts`, `frontend/src/app/shell/shell.component.scss`, `frontend/src/app/shell/shell.spec.ts`
- Modify: `frontend/src/app/shell/tape/tape.ts` (doc comment only), `frontend/src/app/workspaces/credit/public-credit.spec.ts` (`LIVE_PARTS` lists the new shell part)
- No change, though the ledger lists it: `frontend/src/app/shell/tape/tape.spec.ts` (where the tape shows is the shell's choice, tested there)

**Interfaces:**
- Consumes: `INDEX_LABELS` (exported from `shell/tape/tape.ts` by V277-60); `MarketIndexStore.rows: Signal<TapeRow[]>` (the shell loads it on construction); `isInline(inlineFrom, viewport)` (`ui/priority.ts`, inclusive floor); `num`, `pct`, `ABSENT` (`ui/format.ts`); the global `.num` class; V277-64's bar order and `Shell.isPhone`, `Shell.activePath`.
- Produces (ledger contract): `BAR_INDEX_FLOOR: Readonly<Record<'^GSPC' | '^NDX' | '^VIX', Viewport>>`; `BarIndices` (`sb-bar-indices`, `role="group"`, `aria-label="Market indices"`): `span.bar-index[data-symbol]` holding `.bar-index-label`, `.bar-index-price` (hidden visually below 1440), `.bar-index-change` and, on a proxy, `.bar-index-proxy`; it sits right after `h1.bar-title` from 640px. `Shell.onDashboard: Signal<boolean>`; `.tape-strip` is in the DOM only on the Dashboard from 640px.

- [ ] **Step 1: Write the failing tests**

Create `frontend/src/app/shell/bar-indices.spec.ts`:

```ts
import { provideZonelessChangeDetection, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';

import { TapeRow } from '../api/models';
import { MarketIndexStore } from '../stores/market-index.store';
import { Viewport, ViewportService } from '../ui/breakpoints';
import { num, pct } from '../ui/format';
import { componentCss, ruleBody } from '../ui/testing/component-css';
import { viewportStub } from '../ui/testing/viewport-stub';
import { BAR_INDEX_FLOOR, BarIndices } from './bar-indices';

const row = (symbol: string, price: number | null, change_pct: number | null, extra: Partial<TapeRow> = {}) =>
  ({ symbol, price, change_pct, context_kind: null, context_label: null, sort_rank: 2, ...extra }) as TapeRow;
const ROWS = [row('^GSPC', 5812.4, 0.42), row('^NDX', 20511.3, -0.31), row('^DJI', 42010.5, 0.1), row('^VIX', 18.24, 3.1)];

function mount(viewport: Viewport, rows: TapeRow[] = ROWS) {
  const source = signal(rows);
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(),
      { provide: MarketIndexStore, useValue: { rows: source } },
      { provide: ViewportService, useValue: viewportStub(viewport) },
    ],
  });
  const fixture = TestBed.createComponent(BarIndices);
  fixture.detectChanges();
  return { fixture, source, el: fixture.nativeElement as HTMLElement };
}
const texts = (el: HTMLElement, selector: string) => [...el.querySelectorAll(selector)].map((node) => node.textContent!.trim());

describe('sb-bar-indices (v277 §3.1, correction 17)', () => {
  it('declares each index and the width it joins at', () => {
    expect(BAR_INDEX_FLOOR).toEqual({ '^GSPC': 'sm', '^NDX': 'md', '^VIX': 'md' });
  });

  it.each<[Viewport, string[]]>([
    ['xs', []], ['sm', ['S&P 500']], ['md', ['S&P 500', 'Nasdaq 100', 'VIX']],
    ['lg', ['S&P 500', 'Nasdaq 100', 'VIX']], ['xl', ['S&P 500', 'Nasdaq 100', 'VIX']],
  ])('shows at %s: %j, and never the Dow', (viewport, labels) => {
    expect(texts(mount(viewport).el, '.bar-index-label')).toEqual(labels);
  });

  it('reads label, price and signed change, coloured by the printed sign', () => {
    const { el } = mount('lg', [row('^GSPC', 5812.4, 0.42), row('^NDX', 20511.3, -0.31), row('^VIX', 18.24, 0.001)]);
    expect(texts(el, '.bar-index-price')).toEqual([num(5812.4), num(20511.3), num(18.24)]);
    const changes = [...el.querySelectorAll('.bar-index-change')];
    expect(changes.map((node) => node.textContent!.trim())).toEqual([pct(0.42), pct(-0.31), '0.00%']);
    expect(changes.map((node) => [node.classList.contains('up'), node.classList.contains('down')]))
      .toEqual([[true, false], [false, true], [false, false]]);
    for (const node of el.querySelectorAll('.bar-index-price, .bar-index-change')) expect(node.classList).toContain('num');
  });

  it('shows a proxy by its change and the word, never a price, even if the feed sends one (v171 D7)', () => {
    const { el } = mount('lg', [row('^NDX', 480.2, 0.5, { is_proxy: true, proxy_symbol: 'QQQ' })]);
    expect(el.querySelector('.bar-index-price')).toBeNull();
    expect([texts(el, '.bar-index-change'), texts(el, '.bar-index-proxy')]).toEqual([[pct(0.5)], ['proxy']]);
  });

  it('shows a dash for an index with no value, skips one the feed lacks, and draws nothing on an empty feed', () => {
    const { fixture, source, el } = mount('lg', [row('^GSPC', null, null)]);
    expect([texts(el, '.bar-index-label'), texts(el, '.bar-index-change')]).toEqual([['S&P 500'], ['—']]);
    expect(el.querySelector('.bar-index-price, .up, .down')).toBeNull();
    source.set([]);
    fixture.detectChanges();
    expect(el.querySelector('.bar-index')).toBeNull();
  });

  it('is one named group of text: no link, button or tab stop', () => {
    const { el } = mount('lg');
    expect([el.getAttribute('role'), el.getAttribute('aria-label')]).toEqual(['group', 'Market indices']);
    expect(el.querySelector('a, button, [tabindex]')).toBeNull();
  });

  it('keeps the price for a screen reader below 1440 and never wraps', () => {
    const css = componentCss('app/shell/bar-indices.ts');
    const flat = css.replace(/\s+/g, ' ');
    expect(flat).toMatch(/@media \(max-width: 1439px\) \{ \.bar-index-price \{[^}]*clip-path: inset\(50%\);/);
    expect(flat).not.toContain('display: none');
    expect(ruleBody(css, '.bar-index')).toContain('white-space: nowrap;');
  });
});
```

**`shell.spec.ts`.**

(a) `describe('the bar frame (v277 §3.1)', …)`: insert `'sb-bar-indices'` after `'h1.bar-title'` in `FIELD` and `ICON`; the `xs` row's `ICON.slice(1)` becomes `ICON.filter((selector) => !['sb-parent-link', 'sb-bar-indices'].includes(selector))`.

(b) `describe('shell navigation', …)`:
- 'runs the tape as a strip under the top bar, not inside it (v195 Phase 3)': make it `async`, and as its first lines add

```ts
    TestBed.inject(Router).resetConfig([{ path: 'dashboard', component: Blank }]);
    await TestBed.inject(Router).navigateByUrl('/dashboard');
```

  Its children list stays as V277-62b left it: the default jsdom width (1024) is above a phone.
- 'renders the killswitch as a full-width strip below the bar, only when engaged' runs off the Dashboard, so V277-62b's comment and two sibling lines become `expect(strip.previousElementSibling?.tagName.toLowerCase()).toBe('sb-status-banners');`.
- Delete 'drops the tape on a phone before it lets the bar overflow': the describe below replaces it.

(c) Append:

```ts
describe("the tape is the Dashboard's alone (v277 §3.1)", () => {
  async function mount(viewport: Viewport, url: string) {
    TestBed.configureTestingModule({ providers: shellProviders(['dashboard', 'trades', 'trades/:id'].map((path) => ({ path, component: Blank }))) });
    TestBed.overrideProvider(ViewportService, { useValue: viewportStub(viewport) });
    await TestBed.inject(Router).navigateByUrl(url);
    const fixture = createShell();
    fixture.detectChanges();
    return { fixture, el: fixture.nativeElement as HTMLElement };
  }

  it.each<[Viewport, string, boolean]>([
    ['sm', '/dashboard', true], ['md', '/dashboard', true], ['lg', '/dashboard?range=1M', true],
    ['xs', '/dashboard', false], ['sm', '/trades', false], ['lg', '/trades/812', false],
  ])('at %s on %s: tape %s', async (viewport, url, shown) => {
    const { fixture, el } = await mount(viewport, url);
    expect(el.querySelector('.tape-strip') !== null).toBe(shown);
    expect(el.querySelectorAll('sb-tape')).toHaveLength(shown ? 1 : 0);
    expect(fixture.componentInstance.onDashboard()).toBe(url.startsWith('/dashboard'));
  });

  it('takes the tape away on leaving the Dashboard and brings it back', async () => {
    const { fixture, el } = await mount('lg', '/dashboard');
    for (const [url, count] of [['/trades', 0], ['/dashboard', 1]] as const) {
      await TestBed.inject(Router).navigateByUrl(url);
      fixture.detectChanges();
      expect(el.querySelectorAll('.main > .tape-strip > sb-tape')).toHaveLength(count);
    }
  });
});
```

**`public-credit.spec.ts`.** Add `'sb-bar-indices'` to `LIVE_PARTS`, beside `'sb-tape'`.

- [ ] **Step 2: Run them to see them fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/bar-indices.spec.ts --include src/app/shell/shell.spec.ts`
Expected: FAIL — `./bar-indices` does not exist; `onDashboard` is not a member of `Shell`.

- [ ] **Step 3: Implement**

Create `frontend/src/app/shell/bar-indices.ts`:

```ts
import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';

import { TapeRow } from '../api/models';
import { MarketIndexStore } from '../stores/market-index.store';
import { Viewport, ViewportService } from '../ui/breakpoints';
import { num, pct } from '../ui/format';
import { isInline } from '../ui/priority';
import { INDEX_LABELS } from './tape/tape';

type BarIndexSymbol = '^GSPC' | '^NDX' | '^VIX';

/** v277 §3.1, correction 17: the narrowest width each index joins the bar at.
 *  Declared, never measured; below its floor an index is in the status menu. */
export const BAR_INDEX_FLOOR: Readonly<Record<BarIndexSymbol, Viewport>> = { '^GSPC': 'sm', '^NDX': 'md', '^VIX': 'md' };

interface BarIndexLine { symbol: string; label: string; price: string | null; change: string; proxy: boolean }

function lineOf(row: TapeRow): BarIndexLine {
  const proxy = row.is_proxy ?? false;
  return {
    symbol: row.symbol,
    label: INDEX_LABELS[row.symbol] ?? row.symbol,
    // v171 D7: an ETF price must never be read as an index level.
    price: proxy || row.price === null ? null : num(row.price),
    change: pct(row.change_pct),
    proxy,
  };
}

/**
 * The bar's index figures -- v277 §3.1. Text only: the Dashboard's tape and the
 * status menu carry the ages. MarketIndexStore keeps the display order; the
 * change's colour follows its printed sign, so a rounded-away move is neutral.
 */
@Component({
  selector: 'sb-bar-indices',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { role: 'group', 'aria-label': 'Market indices' },
  template: `
    @for (line of lines(); track line.symbol) {
      <span class="bar-index" [attr.data-symbol]="line.symbol">
        <span class="bar-index-label">{{ line.label }}</span>
        @if (line.price) { <span class="bar-index-price num">{{ line.price }}</span> }
        <span class="bar-index-change num" [class.up]="line.change.startsWith('+')"
              [class.down]="line.change.startsWith('−')">{{ line.change }}</span>
        @if (line.proxy) { <span class="bar-index-proxy">proxy</span> }
      </span>
    }
  `,
  styleUrl: './bar-indices.component.scss',
})
export class BarIndices {
  private readonly viewport = inject(ViewportService).viewport;
  private readonly rows = inject(MarketIndexStore).rows;

  protected readonly lines = computed(() => this.rows()
    .filter((row) => row.symbol in BAR_INDEX_FLOOR
      && isInline(BAR_INDEX_FLOOR[row.symbol as BarIndexSymbol], this.viewport()))
    .map(lineOf));
}
```

The minus in `startsWith('−')` is `ui/format.ts`'s true minus (U+2212), not a hyphen.

Create `frontend/src/app/shell/bar-indices.component.scss`:

```scss
@use 'sb' as *;

/* v277 §3.1: the bar's index figures, between the title and the status. */
:host {
  display: inline-flex;
  align-items: center;
  gap: var(--space-14);
}
.bar-index {
  position: relative; /* holds the visually hidden price below 1440 */
  display: inline-flex;
  align-items: baseline;
  gap: var(--space-4);
  font-size: var(--text-chip);
  white-space: nowrap;
}
.bar-index-label,
.bar-index-proxy {
  color: var(--text-muted);
}
.bar-index-price {
  color: var(--text);
}
.bar-index-change {
  color: var(--text-secondary);
}
.bar-index-change.up {
  color: var(--pos);
}
.bar-index-change.down {
  color: var(--neg);
}

/* Below 1440 the change alone fits beside the status and search; the price stays for a screen reader. */
@include below-wide {
  .bar-index-price {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
    white-space: nowrap;
  }
}
```

**`shell.ts`.** Add `import { BarIndices } from './bar-indices';` and `BarIndices` to `imports: [...]`. Directly after `activePath` add:

```ts
  /** The tape is the Dashboard's alone (v277 §3.1). */
  readonly onDashboard = computed(() => this.activePath() === '/dashboard');
```

**`shell.html`.** Directly after `<h1 class="bar-title" …>` add:

```html
      <!-- v277 §3.1: S&P 500 from 640px, Nasdaq 100 and VIX from 1024px; a phone reads them in the status menu. -->
      @if (!isPhone()) {
        <sb-bar-indices />
      }
```

Replace the tape strip and its comment with:

```html
    <!-- v277 §3.1: the ticker tape, a strip under the bar on the Dashboard only, from 640px; what it shows is still tape-prefs' call. -->
    @if (onDashboard() && !isPhone()) {
      <div class="tape-strip">
        <sb-tape />
      </div>
    }
```

`sb-tape` coming and going never refetches: the shell loads `TapeStore` and `MarketIndexStore` once and both are root stores.

**`shell.component.scss`.** In `@include phone` delete `.tape-strip { display: none; }` (the template decides now). The `.tape-strip` comment's first sentence becomes "The ticker tape, a strip under the bar on the Dashboard (v195 Phase 3, v277 §3.1).".

**`tape/tape.ts`.** In the class doc comment, "The shell's one topbar tape — combines" → "The Dashboard's tape, under the top bar from 640px (v277 §3.1) — combines".

- [ ] **Step 4: Run the specs and the gates**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/bar-indices.spec.ts --include src/app/shell/shell.spec.ts --include src/app/shell/tape/tape.spec.ts --include src/app/shell/status/status-menu.spec.ts --include src/app/workspaces/credit/public-credit.spec.ts --include src/app/ui/money-colour.spec.ts --include src/app/ui/type-gates.spec.ts --include src/app/ui/scss-rules.spec.ts --include src/app/ui/spacing.spec.ts --include src/app/ui/breakpoint-guard.spec.ts --include src/app/ui/layout.spec.ts`
Expected: PASS, 0 failed.

Run: `git grep -n "<sb-tape" -- frontend/src/app` — Expected: one line, `shell.html`, inside `@if (onDashboard() && !isPhone())` (v278 A5).

Run: `git grep -nP "\x08" -- frontend/src frontend/scripts` — Expected: no output.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/shell/bar-indices.ts frontend/src/app/shell/bar-indices.component.scss frontend/src/app/shell/bar-indices.spec.ts frontend/src/app/shell/shell.html frontend/src/app/shell/shell.ts frontend/src/app/shell/shell.component.scss frontend/src/app/shell/shell.spec.ts frontend/src/app/shell/tape/tape.ts frontend/src/app/workspaces/credit/public-credit.spec.ts
git commit -m "feat(v277): S&P 500, Nasdaq 100 and VIX in the bar; the tape on the Dashboard only (V277-64b)"
```

# Phase 37: the wordmark and the viewer lock

### Task V277-65: Wordmark to the More sheet and the sign-in page

**Model:** sonnet — one small component placed on two surfaces whose focus order, single `<h1>` and accessible name must survive.

Spec §3.1: the wordmark shows on the sign-in page, in the rail's logo hint (already there) and at the head of the phone's More sheet. Correction 2: the sign-in page's one `<h1>` shows the wordmark and keeps the accessible name "swingbot". The wordmark is text, not a link: a phone reaches the Dashboard from the Home tab or the sheet's list. The public Credit page keeps its own `p.public-brand` (v279 owns the public entry); only its stale comment changes.

**Files:**
- Create: `frontend/src/app/shell/wordmark.ts`, `frontend/src/app/shell/wordmark.component.scss`, `frontend/src/app/shell/wordmark.spec.ts`
- Modify: `frontend/src/app/shell/more-sheet.ts`, `frontend/src/app/shell/more-sheet.component.scss`, `frontend/src/app/shell/more-sheet.spec.ts`
- Modify: `frontend/src/app/shell/login/login.ts`, `frontend/src/app/shell/login/login.html`, `frontend/src/app/shell/login/login.component.scss`, `frontend/src/app/shell/login/login.spec.ts`
- Modify: `frontend/src/app/workspaces/credit/public-credit.component.scss` (one comment)
- No change, though the ledger lists it: `frontend/src/app/ui/headings.spec.ts` (`.mark` stays a tracked title-size rule, so its row holds)

**Interfaces:**
- Consumes: V277-64 (the bar and its stylesheet hold no wordmark); `.mark` in `headings.spec.ts` `HEADINGS`.
- Produces (ledger contract): `Wordmark` (`sb-wordmark`, no inputs): `span.word` "Bomeo", a real space, `span.accent` "Capital"; it takes its font size from its holder. More sheet: `p.sheet-head > sb-wordmark` is the dialog's first child. Login: `h1.mark[aria-label="swingbot"] > sb-wordmark`.

- [ ] **Step 1: Write the failing tests**

Create `frontend/src/app/shell/wordmark.spec.ts`:

```ts
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';

import { componentCss, ruleBody } from '../ui/testing/component-css';
import { Wordmark } from './wordmark';

const CSS = componentCss('app/shell/wordmark.ts');

describe('sb-wordmark (v247 D8, v277 §3.1)', () => {
  it('reads Bomeo Capital in two spans with an ordinary space between them, and is no control', () => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    const fixture = TestBed.createComponent(Wordmark);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect([...el.children].map((node) => [node.className, node.textContent])).toEqual([['word', 'Bomeo'], ['accent', 'Capital']]);
    expect(el.textContent!.trim()).toBe('Bomeo Capital');   // U+0020, not a no-break space and not nothing
    expect(el.querySelector('a, button, [tabindex]')).toBeNull();
  });

  it('draws the sans face, Bomeo at 600 and Capital in the accent at 500, never a money colour', () => {
    const host = ruleBody(CSS, ':host');
    for (const declaration of ['font-family: var(--font-sans);', 'font-weight: 600;', 'letter-spacing: -0.02em;',
      'white-space: nowrap;', 'color: var(--text);']) {
      expect(host, declaration).toContain(declaration);
    }
    const accent = ruleBody(CSS, '.accent');
    expect(accent).toContain('color: var(--accent);');
    expect(accent).toContain('font-weight: 500;');
    expect(CSS).not.toMatch(/--pos|--neg|--font-mono|tabular-nums|font-size/);
  });
});
```

In `more-sheet.spec.ts`, `describe('MoreSheet (v195 Phase 3)', …)`, add:

```ts
  it('leads with the wordmark, and still opens with focus on the search field (v277 §3.1)', () => {
    open();
    const head = dialog()!.firstElementChild!;
    expect(head.matches('p.sheet-head')).toBe(true);
    expect(head.querySelector('sb-wordmark')!.textContent!.trim()).toBe('Bomeo Capital');
    expect(head.nextElementSibling!.matches('button.search')).toBe(true);
    expect(document.activeElement).toBe(el.querySelector('button.search'));
    expect(dialog()!.getAttribute('aria-label')).toBe('More');
  });
```

In `login.spec.ts`, before `describe('Login styles (v275)', …)`, add:

```ts
describe('Login: the wordmark heads the page (v277 correction 2)', () => {
  it('draws one h1 showing the wordmark, named swingbot', () => {
    const headings = el().querySelectorAll('h1');
    expect(headings).toHaveLength(1);
    expect(headings[0].matches('form.panel > h1.mark')).toBe(true);
    expect(headings[0].getAttribute('aria-label')).toBe('swingbot');
    expect(headings[0].querySelector('sb-wordmark')!.textContent!.trim()).toBe('Bomeo Capital');
  });

  it('sets the mark at title size in the sans face: a wordmark holds no figures', () => {
    const body = ruleBody(componentCss('app/shell/login/login.ts'), '.mark');
    expect(body).toContain('font-size: var(--text-title);');
    expect(body).toContain('letter-spacing: -0.02em;');
    expect(body).not.toMatch(/--font-mono|tabular-nums/);
  });
});
```

- [ ] **Step 2: Run them to see them fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/wordmark.spec.ts --include src/app/shell/more-sheet.spec.ts --include src/app/shell/login/login.spec.ts`
Expected: FAIL — `./wordmark` does not exist; the sheet starts with `button.search`; `h1.mark` reads "swingbot" with no `aria-label`.

- [ ] **Step 3: Implement**

Create `frontend/src/app/shell/wordmark.ts`:

```ts
import { ChangeDetectionStrategy, Component } from '@angular/core';

/**
 * The two-tone "Bomeo Capital" wordmark -- v247 (spec v240 D8). Since v277 §3.1
 * it left the top bar: it heads the phone's More sheet and the sign-in page.
 * Text, never a link or a heading of its own; the holder sets the size.
 * &ngsp; is the ordinary space Angular keeps between the two spans.
 */
@Component({
  selector: 'sb-wordmark',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `<span class="word">Bomeo</span>&ngsp;<span class="accent">Capital</span>`,
  styleUrl: './wordmark.component.scss',
})
export class Wordmark {}
```

Create `frontend/src/app/shell/wordmark.component.scss`:

```scss
/* v247 Decision 10: sans, not mono, since a wordmark holds no figures. Accent,
   never mint, which means "gain" (spec v240 §1). */
:host {
  color: var(--text);
  font-family: var(--font-sans);
  font-weight: 600;
  letter-spacing: -0.02em;
  white-space: nowrap;
}
.accent {
  color: var(--accent);
  font-weight: 500;
}
```

**`more-sheet.ts`.** Import `Wordmark` from `'./wordmark'` and add it to `imports: [...]`. As the first child of the `role="dialog"` div add `<p class="sheet-head"><sb-wordmark /></p>`. In the class doc comment, "The search field is first, so it takes focus" → "The wordmark heads the sheet (v277 §3.1); the search field is the first control, so it takes focus".

**`more-sheet.component.scss`**, before the `.search` comment:

```scss
/* v277 §3.1: the wordmark heads the sheet; the phone's bar has no room for it. */
.sheet-head {
  margin: 0;
  font-size: var(--text-subhead);
}
```

**`login/login.html`.** `<h1 class="mark">swingbot</h1>` → `<h1 class="mark" aria-label="swingbot"><sb-wordmark /></h1>`. **`login/login.ts`.** Import `Wordmark` from `'../wordmark'` and add it to `imports: [...]`. **`login/login.component.scss`.** In `.mark` delete `font-family: var(--font-mono);` and `font-variant-numeric: tabular-nums;`; the other declarations stay.

**`public-credit.component.scss`.** `/* The shell's two-tone wordmark (shell.component.scss .brand .word). */` → `/* The two-tone wordmark (shell/wordmark.component.scss), as a paragraph of this page's own. */`.

- [ ] **Step 4: Run the specs and the gates**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/wordmark.spec.ts --include src/app/shell/more-sheet.spec.ts --include src/app/shell/login/login.spec.ts --include src/app/shell/shell.spec.ts --include src/app/workspaces/credit/public-credit.spec.ts --include src/app/ui/headings.spec.ts --include src/app/ui/money-colour.spec.ts --include src/app/ui/type-gates.spec.ts --include src/app/ui/spacing.spec.ts --include src/app/ui/scss-rules.spec.ts --include src/app/ui/primitives.spec.ts`
Expected: PASS, 0 failed.

Run: `git grep -n "<sb-wordmark" -- frontend/src/app`
Expected: `shell/login/login.html` and `shell/more-sheet.ts`, one line each (plus nothing in `shell.html`).

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/shell/wordmark.ts frontend/src/app/shell/wordmark.component.scss frontend/src/app/shell/wordmark.spec.ts frontend/src/app/shell/more-sheet.ts frontend/src/app/shell/more-sheet.component.scss frontend/src/app/shell/more-sheet.spec.ts frontend/src/app/shell/login/login.ts frontend/src/app/shell/login/login.html frontend/src/app/shell/login/login.component.scss frontend/src/app/shell/login/login.spec.ts frontend/src/app/workspaces/credit/public-credit.component.scss
git commit -m "feat(v277): the wordmark heads the More sheet and the sign-in page (V277-65)"
```

### Task V277-65b: Viewer badge in words from 640, a lock below; the avatar halo deleted

**Model:** sonnet — a role cue that changes form at a breakpoint and a deleted status surface, across the profile menu, the shell and four gate files.

Spec §3.1 and correction 11. From 640px a viewer reads "Read-only" in the bar; on a phone the profile button carries a lock named "Read-only" and its menu's first line says "Read-only". The account name joins the badge only from 1920px: a viewer at 1440 with voice waiting and a two-state status has no room for it (part header, width budget); the badge's hint and its screen-reader text keep the name at every width. The avatar's bot halo and its title go: status rank 2 says "Bot down" in words and a banner, so colour behind a photo adds nothing.

**Files:**
- Modify: `frontend/src/app/ui/icon.ts`, `frontend/src/app/ui/icon.spec.ts`
- Modify: `frontend/src/app/shell/profile-menu.ts`, `frontend/src/app/shell/profile-menu.component.scss`, `frontend/src/app/shell/profile-menu.spec.ts`
- Modify: `frontend/src/app/shell/read-only-badge.ts`, `frontend/src/app/shell/read-only-badge.spec.ts`
- Modify: `frontend/src/app/shell/shell.html`, `frontend/src/app/shell/shell.ts`, `frontend/src/app/shell/shell.spec.ts`
- Modify (outside the ledger row; it lists the halo's title): `frontend/src/app/ui/title-usage.allow.ts`
- Modify only if Step 4's grep finds a key: `tests/.audit-keep.toml`

**Interfaces:**
- Consumes: V277-64's `Shell.viewport` (private `ViewportService`) and bar order; V277-49's still halo (`.halo`, `.halo.up`, `.halo.down`) and its renamed specs; `SessionStore.isViewer`, `.displayName`; `viewportStub`.
- Produces (ledger contract): `'lock'` in `ICON_NAMES` (the 38th, label "Locked"); `ProfileMenu.readOnly = input(false)`: when true the avatar holds `sb-icon.lock[name=lock][title="Read-only"]`, its accessible name ends in ", read-only", and `p.menu-read-only` "Read-only" is the open menu's first line. The component does not read the width: the shell passes `session.isViewer() && isPhone()`. Deleted: `ProfileMenu.halo`, `.haloTitle`, `.state`, `.botAlive`, `.marketActive`. `sb-read-only-badge` renders from 640px only, `[compact]` below 1920.

- [ ] **Step 1: Write the failing tests**

**`icon.spec.ts`.** In 'appends the Guide book after them, the 37th name (v274 A1)' delete the `toHaveLength(37)` line; after it add:

```ts
  it('appends the padlock after it, the 38th name (v277 correction 11)', () => {
    expect(ICON_NAMES).toHaveLength(38);
    expect(ICON_NAMES[37]).toBe('lock');
    const el = render('lock');
    expect(el.getAttribute('title')).toBe('Locked');
    expect(el.querySelector('svg path')!.getAttribute('d'))
      .toBe('M6 10.5h12V20H6z M8.5 10.5v-3a3.5 3.5 0 0 1 7 0v3 M12 14v2.5');
  });
```

**`profile-menu.spec.ts`.** Delete `describe('ProfileMenu bot-status halo, still (v277 §2.6)', …)` whole. Append:

```ts
describe('ProfileMenu for a phone viewer (v277 §3.1, correction 11)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));

  function render(readOnly: boolean) {
    const fixture = TestBed.createComponent(ProfileMenu);
    fixture.componentRef.setInput('readOnly', readOnly);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    const avatar = el.querySelector<HTMLButtonElement>('button.avatar')!;
    const toggle = () => {
      avatar.click();
      fixture.detectChanges();
    };
    return { el, avatar, toggle };
  }

  it('puts a lock on the avatar and says read-only in its name and on the menu\'s first line', () => {
    const { el, avatar, toggle } = render(true);
    const lock = avatar.querySelector('.photo > sb-icon.lock')!;
    expect(lock.getAttribute('title')).toBe('Read-only');
    expect(lock.querySelector('svg')).not.toBeNull();
    expect(avatar.getAttribute('aria-label')).toBe('Account menu, read-only');
    toggle();
    expect(avatar.getAttribute('aria-label')).toBe('Close account menu, read-only');
    const first = el.querySelector('[role=menu]')!.firstElementChild!;
    expect([first.matches('p.menu-read-only'), first.textContent!.trim()]).toEqual([true, 'Read-only']);
  });

  it('shows neither by default', () => {
    const { el, avatar, toggle } = render(false);
    toggle();
    expect(el.querySelector('.lock, .menu-read-only')).toBeNull();
    expect(avatar.getAttribute('aria-label')).toBe('Close account menu');
  });

  it('carries no bot halo: the status button says it (rank 2)', () => {
    const { el, avatar } = render(false);
    expect(el.querySelector('.halo')).toBeNull();
    expect(avatar.hasAttribute('title')).toBe(false);
    expect(componentCss('app/shell/profile-menu.ts')).not.toMatch(/\.halo|--pos|--neg/);
    for (const input of ['halo', 'haloTitle', 'state', 'botAlive', 'marketActive']) {
      expect(input in TestBed.createComponent(ProfileMenu).componentInstance, input).toBe(false);
    }
  });
});
```

**`read-only-badge.spec.ts`.** Names only, the bodies stay: 'reads "Read-only · <name>" on a tablet or desktop' → 'reads "Read-only · <name>" where the bar has room (from 1920px)'; 'drops the name from the visible text on a phone, never from the spoken one' → 'drops the name from the visible text when compact, never from the spoken one'.

**`shell.spec.ts`.**

(a) `describe('live cues (v168 §3 #10)', …)`: delete 'draws a still halo behind the avatar, green when the bot is live and red when offline (v277 §2.6)'.

(b) `describe('shell icon rail (v247, spec v240 §5)', …)`: in 'shows the read-only badge first in the status cluster for a viewer only (v207)' the text assertion becomes

```ts
    // jsdom is 1024px wide: words without the name; the hidden sentence names the account.
    expect(cluster.querySelector('sb-read-only-badge [aria-hidden="true"]')!.textContent!.trim()).toBe('Read-only');
    expect(cluster.querySelector('sb-read-only-badge .sr-only')!.textContent).toContain('signed in as viewer1');
```

(c) Append:

```ts
describe('the viewer in the bar (v277 §3.1)', () => {
  function render(viewport: Viewport, role: 'admin' | 'viewer') {
    TestBed.configureTestingModule({ providers: shellProviders() });
    TestBed.overrideProvider(ViewportService, { useValue: viewportStub(viewport) });
    patchState(unprotected(TestBed.inject(SessionStore)), { status: 'authenticated', username: 'viewer1', role });
    const fixture = createShell();
    fixture.detectChanges();
    return (fixture.nativeElement as HTMLElement).querySelector('header.topbar')!;
  }
  const words = (bar: Element) => bar.querySelector('sb-read-only-badge [aria-hidden="true"]')?.textContent!.trim() ?? null;
  const lock = (bar: Element) => bar.querySelector('sb-profile-menu .avatar .lock');

  it.each<[Viewport, string]>([['sm', 'Read-only'], ['md', 'Read-only'], ['lg', 'Read-only'], ['xl', 'Read-only · viewer1']])(
    'reads the badge in words at %s, with no lock', (viewport, text) => {
      const bar = render(viewport, 'viewer');
      expect([words(bar), lock(bar)]).toEqual([text, null]);
    });

  it('swaps the badge for the lock on a phone', () => {
    const bar = render('xs', 'viewer');
    expect(bar.querySelector('sb-read-only-badge')).toBeNull();
    expect(lock(bar)!.getAttribute('title')).toBe('Read-only');
  });

  it.each<Viewport>(['xs', 'sm', 'xl'])('shows the admin neither at %s', (viewport) => {
    const bar = render(viewport, 'admin');
    expect([words(bar), lock(bar)]).toEqual([null, null]);
  });
});
```

**`title-usage.allow.ts`.** Delete the entry for `shell/profile-menu.ts` with binding `[attr.title]="haloTitle()"` (the lock's `title` is an `sb-icon` input, which the gate skips).

- [ ] **Step 2: Run them to see them fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/icon.spec.ts --include src/app/shell/profile-menu.spec.ts --include src/app/shell/shell.spec.ts`
Expected: FAIL — `lock` is not in `ICON_NAMES`; `readOnly` is not an input of `ProfileMenu`; the halo is still drawn; the phone bar still shows the badge.

- [ ] **Step 3: Implement**

**`ui/icon.ts`.** Append to `ICON_NAMES`, after `'guide'`: `// v277 correction 11: the phone viewer's badge, appended so every existing name keeps its place.` and `'lock',`. In `PATHS`:

```ts
  // A closed padlock with its keyhole: a read-only account.
  lock: 'M6 10.5h12V20H6z M8.5 10.5v-3a3.5 3.5 0 0 1 7 0v3 M12 14v2.5',
```

In `LABELS`, after `guide: 'Guide',`: `lock: 'Locked',`. The comment on `theme`'s path, "A crescent moon: the theme toggle (both themes are dark)." → "A crescent moon: the theme (both themes are dark).".

**`profile-menu.ts`.**
1. In the button delete `[attr.title]="haloTitle()"` and the `span.halo`; wrap the image:

```html
      <span class="photo">
        <img
          src="bot-profile.png"
          srcset="bot-profile.png 1x, bot-profile@2x.png 2x"
          alt=""
          width="24"
          height="24"
        />
        @if (readOnly()) {
          <sb-icon class="lock" name="lock" title="Read-only" />
        }
      </span>
```

2. As the first child of the menu div, above `span.who`: `@if (readOnly()) { <p class="menu-read-only">Read-only</p> }`.
3. In the class delete `state`, `botAlive`, `marketActive`, `halo` and `haloTitle` with their comments, and the `ConnectionState` import. In their place:

```ts
  /** v277 §3.1: a viewer on a phone, where the bar has no room for the badge.
   *  The lock says it on the avatar, the first menu line says it in words. */
  readonly readOnly = input(false);
```

4. `label` becomes:

```ts
  protected readonly label = computed(() =>
    `${this.open() ? 'Close account menu' : 'Account menu'}${this.readOnly() ? ', read-only' : ''}`,
  );
```

5. In the class doc comment, "on a phone it is the only switch, because the bar button is tablet and desktop only." → "it is the only switch in the frame (v277 §3.2); the palette has one too."

**`profile-menu.component.scss`.** Delete the halo comment and the `.halo`, `.halo.up` and `.halo.down` rules. The second `.avatar { position: relative; }` rule goes, and `.avatar img` loses `position: relative;`. In their place:

```scss
/* Holds the lock to the 24px photo, not to the 44px touch box around it. */
.photo {
  position: relative;
  display: inline-flex;
}
/* v277 correction 11: the phone viewer's read-only cue, on its own disc so it reads over any photo. */
.lock {
  position: absolute;
  right: calc(var(--space-6) * -1);
  bottom: calc(var(--space-6) * -1);
  border-radius: 50%;
  background: var(--surface-overlay);
  color: var(--text);
}
```

and after `.who`:

```scss
.menu-read-only {
  margin: 0;
  padding: 0 var(--space-4);
  color: var(--text);
  font-size: var(--text-chip);
  font-weight: 500;
}
```

**`read-only-badge.ts`.** The doc comment's second paragraph becomes: "`compact` shortens the visible text to "Read-only": the shell sets it below 1920px, where the bar has no room for a name (v277 §3.1); from there the name shows, truncated past 16rem. A phone shows a lock on the profile button instead. The full sentence stays in `title` and in a visually hidden span." No code change.

**`shell.ts`.** Below `searchField` add:

```ts
  /** The viewer badge adds the account name only where the bar has room for it (v277 §3.1). */
  protected readonly badgeCompact = computed(() => this.viewport.viewport() !== 'xl');
```

**`shell.html`.** The badge's comment and block become:

```html
        <!-- v207, v277 §3.1: a viewer's read-only label, in words from 640px and with the name
             from 1920px. A phone shows a lock on the profile button instead. -->
        @if (session.isViewer() && !isPhone()) {
          <sb-read-only-badge [username]="session.displayName()" [compact]="badgeCompact()" />
        }
```

`<sb-profile-menu …>` loses `[state]`, `[botAlive]` and `[marketActive]` and gains `[readOnly]="session.isViewer() && isPhone()"`; every other binding stays.

- [ ] **Step 4: Run the specs, the gates and the greps**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/icon.spec.ts --include src/app/shell/profile-menu.spec.ts --include src/app/shell/read-only-badge.spec.ts --include src/app/shell/shell.spec.ts --include src/app/ui/title-usage.spec.ts --include src/app/ui/radius.spec.ts --include src/app/ui/motion-css.spec.ts --include src/app/ui/hit-area.spec.ts --include src/app/ui/type-gates.spec.ts --include src/app/ui/scss-rules.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts`
Expected: PASS, 0 failed.

Run: `git grep -nE "haloTitle|\.halo\b|class=\"halo\"|bot-status halo|halo behind the avatar" -- frontend/src/app/shell frontend/src/app/ui/title-usage.allow.ts tests/.audit-keep.toml`
Expected: only the absence check in `frontend/src/app/shell/profile-menu.spec.ts`. If `tests/.audit-keep.toml` prints a key, delete that line and add the file to the commit.

Run: `python -m pytest tests/dev/test_audit_protect.py -q`
Expected: PASS (every frontend keep key names a test that exists; the `Theme control` and `truncates a long name` keys still do).

Run: `git grep -nP "\x08" -- frontend/src frontend/scripts`
Expected: no output.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/ui/icon.ts frontend/src/app/ui/icon.spec.ts frontend/src/app/ui/title-usage.allow.ts frontend/src/app/shell/profile-menu.ts frontend/src/app/shell/profile-menu.component.scss frontend/src/app/shell/profile-menu.spec.ts frontend/src/app/shell/read-only-badge.ts frontend/src/app/shell/read-only-badge.spec.ts frontend/src/app/shell/shell.html frontend/src/app/shell/shell.ts frontend/src/app/shell/shell.spec.ts
git commit -m "feat(v277): viewer badge in words from 640, a lock on the phone's profile button; the avatar halo deleted (V277-65b)"
```
