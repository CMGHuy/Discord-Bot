# v278 — Trading desk, page layouts — part 6: Analytics More menu, filters, Overview composition, other tabs

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-21-v278-trading-desk-page-layouts-design.md](../specs/2026-12-21-v278-trading-desk-page-layouts-design.md) (§1.2, §1.3, §2.4)

Global constraints, the **v277 assumptions** table (gate commands A1–A17), parallelisation and the
task ledger live in the index: [2026-12-21-v278-trading-desk-page-layouts_0-index.md](2026-12-21-v278-trading-desk-page-layouts_0-index.md).
Every task here runs on the plan's worktree branch after V277-17, after v277 release 3 merges, and
after the part-1/2 tasks it names (V278-4 `sb-page` toolbar and grid classes, V278-5 section tabs in
the toolbar, V278-6 figure-row strip). Wherever a step says "as left by v277 R2/R3", read the file on
the branch first: those releases had no plan when this part was written, so their exact text is not
quoted here.

Narrow runs used in this part (never `cd frontend`):

- Angular spec: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/<path>.spec.ts`
- Three widths: `node frontend/scripts/layout-audit.mjs --only <route path>` (V278-2 adds `--only`; widths 390, 768, 1440 plus the ones a task names)

Facts this part relies on (checked on `main` when written):

- `ui/hint.ts` exports `clampPopover(trigger, pop, viewport, align, margin = 8)` and `supportsPopover()`;
  `sb-hint` shows a `popover="manual"` element in the top layer. `testing/popover-polyfill.ts` is installed
  globally from `src/test-setup.ts` and reflects the open state as the attribute `data-popover-open`
  (`POPOVER_OPEN_ATTR`). The top layer matters here: on a phone V278-4's `.toolbar-left` scrolls and
  carries a mask, which would clip an absolutely positioned menu.
- `OverviewTab.kpiTiles()` is already exactly six tiles (ExpR, Win rate, Total R, Profit factor, Max
  drawdown, Sharpe). There is no seventh figure to move, so the "All figures" panel lists all six with
  their money reading and N: it is where a phone reader finds the two figures the 2×2 row leaves out.
- `app.routes.spec.ts:286` already pins `/cancels` and `/trades/cancels` → `/insights/analytics?tab=cancels`;
  this part tests only what the redirect lands on (the More button labelled Cancels).

# Phase 6 — Analytics

### Task V278-19: `sb-tab-bar` More slot: a menu button as the last tab

**Model:** sonnet — one optional input on an existing component plus a WAI-ARIA menu-button keyboard model and a top-layer popover, both with in-repo precedent (`sb-hint`, `sb-overflow-menu`); existing callers must render unchanged.

**Files:**
- Modify: `frontend/src/app/ui/layout.ts` (`TabBar`: `more` input, More button, menu, keyboard)
- Modify: `frontend/src/app/ui/layout.tab-bar.component.scss` (More button, label sizer, menu) — not in the ledger row: it is `TabBar`'s own stylesheet; name it in the report
- Modify: `frontend/src/app/ui/layout.spec.ts` (new describe block)

**Interfaces:**
- Consumes: `clampPopover`, `supportsPopover` from `ui/hint.ts` (exist); `Icon` name `'down'` (exists); `POPOVER_OPEN_ATTR` from `testing/popover-polyfill.ts` (exists, tests only).
- Produces (V278-19b consumes):
  - `TabBar.more = input<readonly Tab[]>([])`. Empty (every caller today): the bar renders exactly as before.
  - `export const MORE_TAB_LABEL = 'More';` in `ui/layout.ts`.
  - DOM: More is `button.tab.more[role=tab][aria-haspopup=menu]`, the last child of `.tabs` before the indicator, with `aria-expanded`, `aria-controls` = the menu id, `aria-selected` and class `active` when `active()` is one of `more()`; its visible text is that tab's label, else "More". Every tab button carries `data-id`. The menu is `div.more-menu[role=menu][popover=manual]` (outside `.tabs`, inside `.strip`) with rows `button.more-item[role=menuitemradio][data-id][aria-checked]`.

Spec §2.4: "**More** opens a menu … The More button itself is the sixth slot: when one of its tabs is
selected the button reads that tab's name with the selected underline, so the row never grows or
shifts. Menu keyboard per the WAI-ARIA menu button pattern." Being `role="tab"` (ARIA allows
`aria-haspopup` on `tab`) keeps the existing roving tabindex, `reveal()` and the sliding underline
working with no special case: they already follow `[role="tab"][aria-selected="true"]`.

Keyboard, all of it:
- In the strip: ArrowLeft/ArrowRight move over the slots `[...tabs, More]` from the **focused** slot
  (the event target's `data-id`, or More), wrapping. Landing on a tab emits `activeChange` (today's
  automatic activation); landing on More only focuses it.
- On More: Enter, Space or click toggles the menu; ArrowDown opens it on the checked row or the first;
  ArrowUp opens it on the last.
- In the menu: ArrowDown/ArrowUp wrap, Home, End; Enter, Space or click on a row emits `activeChange(id)`,
  closes and focuses More; Escape closes and focuses More; Tab closes and lets focus move on; a
  `pointerdown` outside the host closes; a window resize closes.

Width: the More button's label is an inline grid whose cells all sit in one area: the shown label plus
one hidden `span.sizer` per candidate ("More" and every More tab label), so the button is always as wide
as its widest name and the row never shifts.

- [ ] **Step 1: Write the failing tests** (`frontend/src/app/ui/layout.spec.ts`)

Add `MORE_TAB_LABEL` to the `./layout` import and `import { POPOVER_OPEN_ATTR } from '../testing/popover-polyfill';`. Append:

```ts
@Component({
  imports: [TabBar],
  template: `<button type="button" class="outside">x</button>
    <sb-tab-bar [tabs]="tabs" [more]="more()" [active]="active()" (activeChange)="emitted.push($event); active.set($event)" />`,
})
class MoreHost {
  readonly tabs: Tab[] = [{ id: 'overview', label: 'Overview' }, { id: 'edge', label: 'Edge' }];
  readonly more = signal<Tab[]>([
    { id: 'pipeline', label: 'Pipeline' }, { id: 'cancels', label: 'Cancels' }, { id: 'rth-cf', label: '23h vs RTH' },
  ]);
  readonly active = signal('overview');
  readonly emitted: string[] = [];
}

describe('sb-tab-bar More slot (v278 §2.4)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));
  function mount(active = 'overview') {
    const f = TestBed.createComponent(MoreHost);
    f.componentInstance.active.set(active);
    f.detectChanges(); // TestBed attaches the fixture root to document.body, so focus is real
    const el = f.nativeElement as HTMLElement;
    const more = () => el.querySelector<HTMLButtonElement>('.tabs > button.more')!;
    const menu = () => el.querySelector<HTMLElement>('.more-menu')!;
    const items = () => [...menu().querySelectorAll<HTMLButtonElement>('button.more-item')];
    const key = (target: HTMLElement, k: string) => {
      target.dispatchEvent(new KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true }));
      f.detectChanges();
    };
    return { f, el, more, menu, items, key, isOpen: () => menu().hasAttribute(POPOVER_OPEN_ATTR) };
  }
  it('draws no More slot when `more` is empty, as for every caller before v278', () => {
    const { f, el } = mount();
    f.componentInstance.more.set([]);
    f.detectChanges();
    expect(el.querySelector('button.more')).toBeNull();
    expect(el.querySelector('.more-menu')).toBeNull();
    expect([...el.querySelectorAll('[role="tab"]')].map((t) => t.getAttribute('data-id'))).toEqual(['overview', 'edge']);
  });

  it('makes More the last tab: a closed menu button reading "More"', () => {
    const { el, more } = mount();
    const tabs = [...el.querySelectorAll('.tabs > [role="tab"]')];
    expect(tabs.at(-1)).toBe(more());
    expect(more().textContent).toContain(MORE_TAB_LABEL);
    expect(more().querySelector('.shown')!.textContent!.trim()).toBe('More');
    expect(more().getAttribute('aria-haspopup')).toBe('menu');
    expect(more().getAttribute('aria-expanded')).toBe('false');
    expect(more().getAttribute('aria-selected')).toBe('false');
    expect(more().getAttribute('aria-controls')).toBe(el.querySelector('.more-menu')!.id);
    expect(more().tabIndex).toBe(-1);
  });

  it('reads the selected More tab\'s name, underlined, and takes the tab stop', () => {
    const { el, more } = mount('cancels');
    expect(more().querySelector('.shown')!.textContent!.trim()).toBe('Cancels');
    expect(more().classList).toContain('active');
    expect(more().getAttribute('aria-selected')).toBe('true');
    expect(more().tabIndex).toBe(0);
    for (const tab of el.querySelectorAll<HTMLElement>('.tabs > [role="tab"]:not(.more)')) expect(tab.tabIndex).toBe(-1);
  });

  it('keeps its width: one hidden sizer per candidate name, all in one grid area', () => {
    const { more } = mount();
    const sizers = [...more().querySelectorAll('.sizer')];
    expect(sizers.map((s) => s.textContent!.trim())).toEqual(['More', 'Pipeline', 'Cancels', '23h vs RTH']);
    for (const s of sizers) expect(s.getAttribute('aria-hidden')).toBe('true');
    const css = componentCss('app/ui/layout.ts', 'sb-tab-bar');
    expect(ruleBody(css, '.more-label')).toContain('display: inline-grid');
    expect(ruleBody(css, '.more-label > *')).toContain('grid-area: 1/1');
    expect(ruleBody(css, '.sizer')).toContain('visibility: hidden');
  });

  it('opens on click with the checked row focused, rows in order', () => {
    const { more, menu, items, isOpen, f } = mount('cancels');
    more().click();
    f.detectChanges();
    expect(isOpen()).toBe(true);
    expect(more().getAttribute('aria-expanded')).toBe('true');
    expect(menu().getAttribute('popover')).toBe('manual');
    expect(items().map((i) => i.textContent!.trim())).toEqual(['Pipeline', 'Cancels', '23h vs RTH']);
    expect(items().map((i) => i.getAttribute('aria-checked'))).toEqual(['false', 'true', 'false']);
    expect(document.activeElement).toBe(items()[1]);
  });

  it('opens on ArrowDown at the first row and on ArrowUp at the last', () => {
    const a = mount();
    a.key(a.more(), 'ArrowDown');
    expect(a.isOpen()).toBe(true);
    expect(document.activeElement).toBe(a.items()[0]);
    a.key(a.items()[0], 'Escape');
    a.key(a.more(), 'ArrowUp');
    expect(document.activeElement).toBe(a.items()[2]);
  });

  it('wraps ArrowDown/ArrowUp, honours Home and End, and Escape returns focus to More', () => {
    const { more, items, key, isOpen } = mount();
    key(more(), 'ArrowUp');
    key(items()[2], 'ArrowDown');
    expect(document.activeElement).toBe(items()[0]);
    key(items()[0], 'ArrowUp');
    expect(document.activeElement).toBe(items()[2]);
    key(items()[2], 'Home');
    expect(document.activeElement).toBe(items()[0]);
    key(items()[0], 'End');
    expect(document.activeElement).toBe(items()[2]);
    key(items()[2], 'Escape');
    expect(isOpen()).toBe(false);
    expect(document.activeElement).toBe(more());
  });

  it('picks a row with Enter or a click: emits it, closes, focuses More now labelled with it', () => {
    const { f, more, items, key, isOpen } = mount();
    key(more(), 'ArrowDown');
    items()[2].click();
    f.detectChanges();
    expect(f.componentInstance.emitted).toEqual(['rth-cf']);
    expect(isOpen()).toBe(false);
    expect(document.activeElement).toBe(more());
    expect(more().querySelector('.shown')!.textContent!.trim()).toBe('23h vs RTH');
    key(more(), 'ArrowDown');
    key(items()[0], 'Enter');
    expect(f.componentInstance.emitted).toEqual(['rth-cf', 'pipeline']);
  });

  it('closes on Tab without trapping focus, and on a pointerdown outside', () => {
    const { f, el, more, items, key, isOpen } = mount();
    key(more(), 'ArrowDown');
    const tab = new KeyboardEvent('keydown', { key: 'Tab', bubbles: true, cancelable: true });
    items()[0].dispatchEvent(tab);
    f.detectChanges();
    expect(isOpen()).toBe(false);
    expect(tab.defaultPrevented).toBe(false);
    more().click();
    f.detectChanges();
    el.querySelector('.outside')!.dispatchEvent(new Event('pointerdown', { bubbles: true }));
    f.detectChanges();
    expect(isOpen()).toBe(false);
  });

  it('moves along the strip onto More without activating it, and wraps past it', () => {
    const { f, el, more, key, isOpen } = mount('edge');
    const tab = (id: string) => el.querySelector<HTMLElement>(`[role="tab"][data-id="${id}"]`)!;
    key(tab('edge'), 'ArrowRight');
    expect(document.activeElement).toBe(more());
    expect(f.componentInstance.emitted).toEqual([]);
    expect(isOpen()).toBe(false);
    key(more(), 'ArrowRight');
    expect(f.componentInstance.emitted).toEqual(['overview']);
    key(tab('overview'), 'ArrowLeft');
    expect(document.activeElement).toBe(more());
    key(more(), 'ArrowLeft');
    expect(f.componentInstance.emitted).toEqual(['overview', 'edge']);
  });
});
```

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/layout.spec.ts`
Expected: FAIL — `MORE_TAB_LABEL` is not exported; `more` is not an input of `sb-tab-bar`.

- [ ] **Step 2: Implement the More slot in `TabBar` (`frontend/src/app/ui/layout.ts`)**

Add `import { clampPopover, supportsPopover } from './hint';` beside the existing `./hint` import, and:

```ts
export const MORE_TAB_LABEL = 'More';
/** The More slot's key in the strip's arrow order; never a tab id. */
const MORE_SLOT = '\u0000more';
let moreMenuSeq = 0;
```

`TabBar` members (each method under complexity 15; split helpers as named):

- `readonly more = input<readonly Tab[]>([]);`
- `protected readonly menuId = \`sb-tab-more-${++moreMenuSeq}\`;`
- `protected readonly moreActive = computed(() => this.more().find((t) => t.id === this.active()) ?? null);`
- `protected readonly moreSizers = computed(() => [MORE_TAB_LABEL, ...this.more().map((t) => t.label)]);`
- `protected readonly menuOpen = signal(false);`, `menuTop = signal(0)`, `menuLeft = signal(0)`.
- `viewChild<ElementRef<HTMLButtonElement>>('moreButton')`, `viewChild<ElementRef<HTMLElement>>('moreMenu')`.
- `protected toggleMenu(): void` (open on the checked row or the first, or close), `protected openMenu(at: 'checked' | 'first' | 'last'): void`, `protected closeMenu(focusMore: boolean): void`, `protected pick(id: string): void` (`activeChange.emit(id)`, `closeMenu(true)`), `protected onMoreKeydown(event: KeyboardEvent): void` (ArrowDown → `openMenu('checked')`, ArrowUp → `openMenu('last')`, both `preventDefault`; Enter/Space are left to the native click), `protected onMenuKeydown(event: KeyboardEvent): void` (table-driven: a `Record<string, (index: number, count: number) => number>` for ArrowDown/ArrowUp/Home/End; Enter and Space → `pick(<the target row's data-id>)` with `preventDefault`, handled here rather than left to the native click because a synthetic keydown never clicks in jsdom and `preventDefault` stops a double pick in a browser; Escape → `closeMenu(true)` with `preventDefault`; Tab → `closeMenu(false)` with no `preventDefault`).
- `openMenu` sets `menuOpen(true)`, calls `menu.showPopover()` when `supportsPopover()` and it is not open, then places it with `clampPopover(moreButton.getBoundingClientRect(), { width: menu.offsetWidth, height: menu.offsetHeight }, { width: window.innerWidth, height: window.innerHeight }, 'left')` into `menuTop`/`menuLeft`, and focuses the requested row. `closeMenu` reverses it (`hidePopover()` only when this instance showed it — track a private `shown` flag, as `sb-hint` does, because the polyfill throws on a double hide).
- Host listeners added to the existing `host` object: `'(document:pointerdown)': 'onDocumentPointerDown($event)'` (closes without focusing when the target is outside the host element) and the existing `'(window:resize)'` handler now also calls `closeMenu(false)` when open.
- `onKeydown` (the strip) becomes slot-based: `slots = [...tabs().map((t) => t.id), ...(more().length ? [MORE_SLOT] : [])]`; `from` = the slot of `event.target` (`MORE_SLOT` for the More button, else its `data-id`), falling back to today's `active()` index; the next slot wraps; `MORE_SLOT` → `moreButton.focus()`, anything else → `activeChange.emit(id)`. With `more()` empty this is exactly today's behaviour (the existing keyboard tests stay green unchanged).
- Each tab button gets `[attr.data-id]="tab.id"`, and its `tabindex` stays `tab.id === active() ? 0 : -1` (a More tab being active leaves every primary tab at -1; More takes the 0).

Template, inside `.tabs` after the `@for` and before the indicator `<span>`:

```html
@if (more().length) {
<button #moreButton type="button" role="tab" class="tab more" [class.active]="!!moreActive()"
  aria-haspopup="menu" [attr.aria-expanded]="menuOpen()" [attr.aria-controls]="menuId"
  [attr.aria-selected]="!!moreActive()" [tabindex]="moreActive() ? 0 : -1"
  (click)="toggleMenu()" (keydown)="onMoreKeydown($event)">
  <span class="more-label">
    <span class="shown">{{ moreActive()?.label ?? moreLabel }}</span>
    @for (label of moreSizers(); track $index) { <span class="sizer" aria-hidden="true">{{ label }}</span> }
  </span>
  <sb-icon name="down" />
</button>
}
```

and after the `.tabs` div, still inside `.strip`:

```html
@if (more().length) {
<div #moreMenu class="more-menu" role="menu" popover="manual" aria-label="More views" [id]="menuId"
  [class.open]="menuOpen()" [style.top.px]="menuTop()" [style.left.px]="menuLeft()" (keydown)="onMenuKeydown($event)">
  @for (tab of more(); track tab.id) {
  <button type="button" role="menuitemradio" class="more-item" tabindex="-1" [attr.data-id]="tab.id"
    [attr.aria-checked]="tab.id === active()" (click)="pick(tab.id)">{{ tab.label }}</button>
  }
</div>
}
```

(`moreLabel = MORE_TAB_LABEL` as a protected field.) Update `TabBar`'s doc comment: "Trade detail's tabs and Analytics' five plus More"; More is a menu button in the last slot, top layer so a scrolling, masked toolbar strip cannot clip it.

- [ ] **Step 3: Style it (`frontend/src/app/ui/layout.tab-bar.component.scss`)**

```scss
.more { gap: var(--space-4); }
.more-label { display: inline-grid; }
.more-label > * { grid-area: 1/1; }
.sizer { visibility: hidden; }
.more-menu {
  position: fixed;
  inset: auto;
  margin: 0;
  min-width: 10rem;
  padding: var(--space-4) 0;
  background: var(--panel-bg);
  border: 1px solid var(--border);
  border-radius: var(--panel-radius);
  z-index: 30;
}
/* No Popover API: the open class shows it in place (supportsPopover() false). */
.more-menu:not(.open) { display: none; }
.more-item {
  display: block;
  width: 100%;
  min-height: var(--hit-min);
  padding: var(--space-8) var(--space-14);
  background: none;
  border: 0;
  color: var(--text);
  font: inherit;
  font-size: var(--text-table);
  text-align: left;
  cursor: pointer;
}
.more-item[aria-checked='true'] { color: var(--accent); font-weight: 600; }
.more-item:hover, .more-item:focus-visible { background: var(--accent-soft); outline: none; }
```

Tokens only, no literal colour (`contrast.spec.ts`, `text-styles.spec.ts` and `scss-rules.spec.ts` scan this file). If a token named here was renamed by v277 R1 (V277-11..17), use its successor and say so in the report.

- [ ] **Step 4: Run the tests**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/layout.spec.ts`
Expected: PASS, including every pre-existing `sb-tab-bar` describe block unchanged.
Then the other callers and style scanners: same command with `--include src/app/ui/contrast.spec.ts`, `src/app/ui/text-styles.spec.ts`, `src/app/ui/scss-rules.spec.ts`, `src/app/workspaces/dashboard/positions-table.spec.ts`, `src/app/workspaces/calendar/day/calendar-day.spec.ts`. Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/ui/layout.ts frontend/src/app/ui/layout.tab-bar.component.scss frontend/src/app/ui/layout.spec.ts
git commit -m "feat(ui): sb-tab-bar More slot, a menu button in the last tab position (v278 §2.4)"
```

### Task V278-19b: Analytics view switch in the page toolbar: five tabs and More

**Model:** sonnet — re-places one tab strip into the page toolbar and splits a tab list in two; the risk is the old-URL and viewer cases, which the tests pin.

**Files:**
- Modify: `frontend/src/app/workspaces/analytics/analytics.ts`
- Modify: `frontend/src/app/workspaces/analytics/analytics.component.scss` (one rule; not in the ledger row, name it in the report)
- Modify: `frontend/src/app/workspaces/analytics/analytics.spec.ts`

**Interfaces:**
- Consumes: `TabBar.more` and the DOM contract of V278-19 (`button.more`, `.shown`, `.more-menu`, `button.more-item[data-id]`); `sb-page`'s `[page-toolbar]` slot (`.toolbar > .toolbar-left`, V278-4); v277 A14 (`sbTabSlide` gone).
- Produces (exported from `analytics.ts`; V278-20/22 read nothing else from here):
  - `export const ANALYTICS_PRIMARY_TABS: readonly string[] = ['overview', 'edge', 'attribution', 'execution', 'benchmark'];`
  - `export function primaryAnalyticsTabs(): readonly Tab[]` — `ANALYTICS_TAB_LIST` entries in `ANALYTICS_PRIMARY_TABS` order.
  - `export function moreAnalyticsTabs(isAdmin: boolean): readonly Tab[]` — Pipeline, Partials, Cancels, 23h vs RTH, then Tuning for the admin only.
  - `ANALYTICS_TAB_LIST` reordered to the spec's reading order: overview, edge, attribution, execution, benchmark, pipeline, partials, cancels, rth-cf, tuning. `visibleAnalyticsTabs(isAdmin)` keeps its contract (the list, Tuning dropped for a viewer).

Spec §2.4: "Overview, Edge, Attribution, Execution, Benchmark visible; **More** opens a menu with
Pipeline, Partials, Cancels, 23h vs RTH and Tuning (admin, hidden from viewers as today) … A deep link
to a More tab (`?tab=cancels`, and `/trades/cancels`'s redirect) opens with the button labelled. Tab ids
and `?tab=` URLs do not change." `ANALYTICS_TABS` and `LEGACY_TABS` in `stores/analytics.store.ts` are
not touched: the store's tab type, URL parsing and legacy map stay exactly as they are, so
`?tab=plans` still lands on Pipeline and `?tab=strategies` on Edge.

The strip leaves `[page-scope]` (where it sat with the scope bar since v195) for `[page-toolbar]`; it is
that slot's one element (`sb-tab-bar` carries the attribute itself). On a phone V278-4 makes
`.toolbar-left` row 2, one sideways-scrolling strip with one fade, shared with V278-5's section tabs;
so the bar must not scroll on its own there: `.view-switch { flex: 0 0 auto; }` sizes it to its
content and its internal `.tabs` never overflows.

- [ ] **Step 1: Gate**

```bash
git grep -n "sbTabSlide" frontend/src/app/ui                                   # A14: empty
git grep -n "sbTabSlide\|TabSlide" frontend/src/app/workspaces/analytics/analytics.ts   # expect empty after v277 R3
git grep -n "toolbar-left" frontend/src/app/ui/page.ts                         # V278-4: non-empty
git grep -n "MORE_TAB_LABEL" frontend/src/app/ui/layout.ts                     # V278-19: non-empty
```

Expected: as commented. If `analytics.ts` still imports `TabSlide` after A14 holds, v277 R3 left it in:
stop `BLOCKED:` with the output (v278 does not remove a v277 motion piece). Read `analytics.ts` and
`analytics.spec.ts` as left by v277 R2/R3 before editing; the slide describe block should already be
gone with A14.

- [ ] **Step 2: Rewrite the strip tests in `analytics.spec.ts` (failing)**

Replace `tabLabels` with the helpers below, import `ANALYTICS_PRIMARY_TABS`, `moreAnalyticsTabs`,
`primaryAnalyticsTabs` from `./analytics`, and replace the tests named in the comments.

```ts
/** The strip's visible tabs, More excluded. */
function tabLabels(el: HTMLElement): string[] {
  return [...el.querySelectorAll('sb-tab-bar .tabs > [role="tab"]:not(.more)')].map((b) => b.textContent!.trim());
}
const moreButton = (el: HTMLElement) => el.querySelector<HTMLButtonElement>('sb-tab-bar button.more')!;
const moreShown = (el: HTMLElement) => moreButton(el).querySelector('.shown')!.textContent!.trim();
function moreRows(fixture: ComponentFixture<Analytics>): string[] {
  moreButton(fixture.nativeElement).click();
  fixture.detectChanges();
  return [...(fixture.nativeElement as HTMLElement).querySelectorAll('sb-tab-bar .more-menu button.more-item')]
    .map((b) => b.textContent!.trim());
}

// replaces 'renders the ten tabs and puts the scope in the URL'
it('shows five tabs, then More holding the other five, in the spec order', () => {
  const { fixture } = create();
  fixture.detectChanges();
  const el = fixture.nativeElement as HTMLElement;
  expect(tabLabels(el)).toEqual(['Overview', 'Edge', 'Attribution', 'Execution', 'Benchmark']);
  expect(moreShown(el)).toBe('More');
  expect(moreRows(fixture)).toEqual(['Pipeline', 'Partials', 'Cancels', '23h vs RTH', 'Tuning']);
  expect(ANALYTICS_PRIMARY_TABS).toEqual(['overview', 'edge', 'attribution', 'execution', 'benchmark']);
  expect(primaryAnalyticsTabs().map((t) => t.id)).toEqual([...ANALYTICS_PRIMARY_TABS]);
});

// replaces 'mounts the Cancels tab after Partials and hides the scope bar, which does not scope it'
it('mounts Cancels from More, labels More with it, and hides the scope bar', () => {
  const { fixture } = create();
  const el = fixture.nativeElement as HTMLElement;
  fixture.detectChanges();
  expect(el.querySelector('sb-scope-bar')).not.toBeNull();
  TestBed.inject(AnalyticsStore).setTab('cancels', false);
  fixture.detectChanges();
  expect(el.querySelector('sb-cancels-tab')).not.toBeNull();
  expect(el.querySelector('sb-scope-bar')).toBeNull();
  expect(moreShown(el)).toBe('Cancels');
  expect(moreButton(el).getAttribute('aria-selected')).toBe('true');
});

// replaces 'mounts 23h vs RTH between Cancels and Benchmark, with no scope bar (v267)'
it('mounts 23h vs RTH from More with no scope bar (v267)', () => {
  const { fixture } = create();
  TestBed.inject(AnalyticsStore).setTab('rth-cf', false);
  fixture.detectChanges();
  const el = fixture.nativeElement as HTMLElement;
  expect(el.querySelector('sb-rth-cf-tab')).not.toBeNull();
  expect(el.querySelector('sb-scope-bar')).toBeNull();
  expect(moreShown(el)).toBe('23h vs RTH');
});

describe('Analytics old links land on a labelled More (v278 §2.4)', () => {
  beforeEach(() => TestBed.resetTestingModule());
  // ?tab=cancels, /trades/cancels (app.routes.spec.ts:286 pins its redirect to ?tab=cancels),
  // and the legacy ?tab=plans (LEGACY_TABS -> pipeline) all resolve to a store tab before render.
  it.each([
    ['cancels', 'Cancels'], ['pipeline', 'Pipeline'], ['partials', 'Partials'], ['rth-cf', '23h vs RTH'],
  ] as const)('?tab=%s opens with More reading "%s" and no primary tab selected', (tab, label) => {
    const { fixture } = create();
    TestBed.inject(AnalyticsStore).setTab(tab, false);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect(moreShown(el)).toBe(label);
    expect(el.querySelectorAll('sb-tab-bar .tabs > [role="tab"][aria-selected="true"]')).toHaveLength(1);
  });

  it('picking a More row writes its own ?tab= id, and Overview clears it', () => {
    const { fixture, router } = create();
    const navigate = vi.spyOn(router, 'navigate').mockResolvedValue(true);
    fixture.detectChanges();
    moreRows(fixture);
    (fixture.nativeElement as HTMLElement).querySelector<HTMLButtonElement>('.more-menu button.more-item[data-id="cancels"]')!.click();
    expect(navigate).toHaveBeenLastCalledWith([], { queryParams: { tab: 'cancels' }, queryParamsHandling: 'merge', replaceUrl: true });
    (fixture.nativeElement as HTMLElement).querySelector<HTMLButtonElement>('sb-tab-bar [role="tab"][data-id="overview"]')!.click();
    expect(navigate).toHaveBeenLastCalledWith([], { queryParams: { tab: null }, queryParamsHandling: 'merge', replaceUrl: true });
  });
});
```

In `describe('Analytics on sb-page (v195 Phase 4)')` replace the first test:

```ts
it('puts the view switch in the page toolbar and leaves the scope slot to the scope bar', () => {
  const { fixture } = create();
  fixture.detectChanges();
  const el = fixture.nativeElement as HTMLElement;
  const bar = el.querySelector('sb-page .toolbar > .toolbar-left > sb-tab-bar[page-toolbar]')!;
  expect(bar).not.toBeNull();
  expect(bar.classList).toContain('view-switch');
  const scope = el.querySelector('sb-page [page-scope]')!;
  expect([...scope.children].map((c) => c.tagName.toLowerCase())).toEqual(['sb-scope-bar']);
  expect(scope.querySelector('sb-tab-bar')).toBeNull();
  expect(componentCss('app/workspaces/analytics/analytics.ts')).toMatch(/\.view-switch\s*\{\s*flex: 0 0 auto;/);
});
```

In `describe('Analytics for a viewer (v207)')` replace the first two tests:

```ts
it('offers Tuning in More for the admin only, last; the visible list keeps its contract', () => {
  expect(moreAnalyticsTabs(true).map((t) => t.id)).toEqual(['pipeline', 'partials', 'cancels', 'rth-cf', 'tuning']);
  expect(moreAnalyticsTabs(false).map((t) => t.id)).toEqual(['pipeline', 'partials', 'cancels', 'rth-cf']);
  expect(visibleAnalyticsTabs(true).map((t) => t.id)).toEqual(ANALYTICS_TAB_LIST.map((t) => t.id));
  expect(visibleAnalyticsTabs(false).map((t) => t.id)).toEqual(
    ['overview', 'edge', 'attribution', 'execution', 'benchmark', 'pipeline', 'partials', 'cancels', 'rth-cf']);
});

it('shows the same five tabs to both roles and leaves Tuning out of a viewer\'s More', () => {
  const asAdmin = create().fixture;
  asAdmin.detectChanges();
  expect(moreRows(asAdmin)).toContain('Tuning');
  role = 'viewer';
  const asViewer = create().fixture;
  asViewer.detectChanges();
  expect(tabLabels(asViewer.nativeElement as HTMLElement)).toEqual(['Overview', 'Edge', 'Attribution', 'Execution', 'Benchmark']);
  expect(moreRows(asViewer)).toEqual(['Pipeline', 'Partials', 'Cancels', '23h vs RTH']);
});
```

The remaining tests in the file ('mounts the Benchmark tab…', 'shows one scope bar…', 'mounts the
Partials tab…', 'mounts the tab the store says is open', the tuning-redirect test) stay as they are.
If v277 R3 rewrote 'renders the route title as the one h1, from sb-page' (A1: `sb-page` draws no `<h1>`),
keep R3's version.

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/analytics/analytics.spec.ts`
Expected: FAIL — `ANALYTICS_PRIMARY_TABS` and the two functions are not exported; the strip is in `[page-scope]`.

- [ ] **Step 3: Implement (`analytics.ts`, `analytics.component.scss`)**

- Reorder `ANALYTICS_TAB_LIST` as listed in Interfaces; add `ANALYTICS_PRIMARY_TABS`, `primaryAnalyticsTabs()` (map each id to its `ANALYTICS_TAB_LIST` entry) and `moreAnalyticsTabs(isAdmin)` (`visibleAnalyticsTabs(isAdmin)` minus the primary ids, list order). Doc comment on the three: spec v278 §2.4; More ids keep their `?tab=` values.
- Component: replace `tabs` and `tabOrder` with `protected readonly primaryTabs = primaryAnalyticsTabs();` and `protected readonly moreTabs = computed(() => moreAnalyticsTabs(this.session.isAdmin()));`.
- Template: first child of `<sb-page>` becomes
  `<sb-tab-bar page-toolbar class="view-switch" [tabs]="primaryTabs" [more]="moreTabs()" [active]="store.tab()" (activeChange)="goToTab($event)" />`;
  `[page-scope]` keeps only the `@if (!unscoped()) { <sb-scope-bar … /> }` (an unscoped tab leaves the slot `:empty`, so it is not drawn). Update the template comment and the class doc comment ("five tabs and More in the page toolbar, v278 §2.4").
- `analytics.component.scss`: add `.view-switch { flex: 0 0 auto; }` and drop `.scope` from the grid rule (the slot now holds one element), leaving `.tab-body` as it is.

Run the Step 2 command. Expected: PASS.

- [ ] **Step 4: Neighbouring specs**

Run the same command with `--include src/app/workspaces/analytics/analytics.memory.spec.ts`,
`src/app/workspaces/analytics/analytics.swap.spec.ts`, `src/app/workspaces/analytics/analytics.loading.spec.ts`
and `src/app/app.routes.spec.ts`. Expected: PASS. A failure that reads the old strip position
(`[page-scope] sb-tab-bar`) is rewritten to the toolbar selector in this task and named in the report.

- [ ] **Step 5: Three widths**

Run: `node frontend/scripts/layout-audit.mjs --only /insights/analytics` (V278-2's `--only` takes the
path without its query and visits every `?tab=` entry `ROUTES` lists for it: all ten tabs). Expected: exit 0 at 390, 768 and 1440; at 390 the section
tabs and the five tabs plus More share row 2 and scroll as one strip with one fade; the open More menu
is not clipped (open it by hand in the screenshot run, or note in the report that the audit has no
menu step).

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/workspaces/analytics/analytics.ts frontend/src/app/workspaces/analytics/analytics.component.scss frontend/src/app/workspaces/analytics/analytics.spec.ts
git commit -m "feat(analytics): five tabs and a More menu in the page toolbar (v278 §2.4)"
```

### Task V278-20: Analytics filters on the filter bar

**Model:** sonnet — re-places the scope bar's existing fields onto v277's filter bar (primary row and More filters); no new state, no new output; the risk is reading R2's filter-bar API, which the gate step pins.

**Files:**
- Modify: `frontend/src/app/workspaces/analytics/scope-bar.ts`
- Modify: `frontend/src/app/workspaces/analytics/scope-bar.component.scss`
- Modify: `frontend/src/app/workspaces/analytics/scope-bar.spec.ts`
- Modify: `frontend/src/app/workspaces/analytics/analytics.ts` (only if Step 1 finds R2's bar needs a page-level input; otherwise untouched and the report says so)

**Interfaces:**
- Consumes: v277 A6 (`sb-filter-bar`: one row of the caller's primary filters, then "More filters (n)" — a popover from 1024, a sheet below — and a removable active-chip line); V278-19b (the strip is no longer in `[page-scope]`, so the scope bar is that slot's one element).
- Produces: nothing new. `ScopeBar`'s inputs and outputs (`scope`, `unit`, `n`, `allTimePanels`, `strategies`, `horizons`, `asOf`, `tuning`, `benchmark`, `fxMissing`; `scopeChange`, `unitChange`, `cleared`) and `ACCOUNT_WIDE_NOTE`, `fxMissingText`, `fxMissingOf` keep their names and meaning.

Spec §2.4: "primary Range, Strategy, Horizon, Direction; More filters holds Ledger and the R/% unit."
The unit control keeps all three options (R, %, the account currency): "R/%" names the control, and
Global Constraints forbid changing a stored preference's values. What stays where it is: the custom
dates field appears right after Range when Range reads Custom (it belongs to Range, so it is primary);
the scope line (population `N=… closed` / "no closed trades", freshness, "n panels all-time", the FX
caveat) stays on the bar as its summary, below the active-chip line; Clear keeps counting every
non-default filter (`activeCount`, ledger included).

Two modes keep their v94/v208 meaning:
- **Benchmark:** the date range alone is primary (captioned Range), plus the account-wide note; no
  More filters button (nothing hidden applies to equity — Ledger and the unit are not offered there
  today either).
- **Tuning (admin):** nothing is scoped, so no filter is drawn; the Units field is the bar's one
  control and stays **primary** — hiding the only control behind "More filters (1)" would make the
  bar a button that opens one switch. Author's call; name it in the report.

- [ ] **Step 1: Gate and read R2's filter bar**

```bash
git grep -n "More filters" frontend/src/app/ui/filter-bar.ts          # A6: non-empty
git grep -n "sb-control-bar\|sb-filter-bar" frontend/src/app/workspaces/analytics/scope-bar.ts
git grep -n "view-switch" frontend/src/app/workspaces/analytics/analytics.ts   # V278-19b: non-empty
```

Then read `ui/filter-bar.ts`, its spec, and `scope-bar.ts` as left by v277 R2 (R2 may already have
moved this bar onto `sb-filter-bar`; then only the placement below changes). Write down in the task
report the same five facts V278-13 recorded for Trades (how a caller marks a control primary or
hidden; how a hidden active control becomes a chip; the selectors of "More filters (n)", of a chip and
its remove button, and of "Clear all"), and where the bar puts caller content that is not a filter
(the scope line). If R2 has no slot for non-filter content, the scope line renders right after
`sb-filter-bar` inside `sb-scope-bar`, and the report says so.

- [ ] **Step 2: Rewrite the field tests in `scope-bar.spec.ts` (failing)**

At the top, after the imports, the selectors from Step 1 (the values shown are placeholders for R2's
DOM; only these lines change if R2 named them differently):

```ts
const PRIMARY = 'sb-filter-bar .primary';             // the always-visible row
const MORE = 'sb-filter-bar button.more';             // "More filters (n)"
const HIDDEN = 'sb-filter-bar .more-filters';         // the popover / sheet body holding hidden controls
const CHIP = 'sb-filter-bar .chips .chip';            // one active hidden filter
const CLEAR_ALL = 'sb-filter-bar button.clear';       // "Clear all"
/** sb-field draws its caption as `.field-label` (an uncaptioned field reads ''). */
const captions = (root: Element | null) =>
  root ? [...root.querySelectorAll('sb-field')].map((f) => f.querySelector('.field-label')?.textContent?.trim() ?? '') : [];
```

In `describe('ScopeBar fields (v246 §A2)')` the local helper `filterFields` (today
`'sb-control-bar .filters > sb-field'`) becomes `` [...el.querySelectorAll<HTMLElement>(`${PRIMARY} sb-field`)] ``;
'draws one caption per field and names every select from it' then expects the primary four
(`['Range', 'Strategy', 'Horizon', 'Direction']` as `aria-label`s), and 'adds the custom dates as an
uncaptioned field right after Range…' expects `toHaveLength(5)` with the dates at index 1.

Replace `describe('ScopeBar fields (v246 §A2)')`'s 'puts Range, Ledger, Strategy, Horizon and
Direction each in one sb-field, in reading order' and 'puts the unit switch in a Units field on the
scope line, a whole row on a phone' with:

```ts
it('puts Range, Strategy, Horizon and Direction in the primary row, in that order (v278 §2.4)', () => {
  const { el } = create();
  expect(captions(el.querySelector(PRIMARY))).toEqual(['Range', 'Strategy', 'Horizon', 'Direction']);
});

it('keeps Ledger and Units behind More filters', () => {
  const { fixture, el } = create();
  el.querySelector<HTMLButtonElement>(MORE)!.click();
  fixture.detectChanges();
  expect(captions(el.querySelector(HIDDEN))).toEqual(['Ledger', 'Units']);
  const units = el.querySelector(`${HIDDEN} sb-segmented`)!;
  expect([...units.querySelectorAll('.segment')].map((b) => b.textContent!.trim())).toEqual(['R', '%', '€']);
});

it('shows a non-default ledger and unit as removable chips, and counts the ledger in Clear', () => {
  const { el } = create({ scope: { ...DEFAULT_SCOPE, ledger: 'both' }, unit: 'pct' });
  const chips = [...el.querySelectorAll(CHIP)].map((c) => c.textContent!.trim());
  expect(chips.some((c) => c.includes('Both ledgers'))).toBe(true);
  expect(el.querySelector(CLEAR_ALL)!.textContent).toContain('1');
});

it('keeps the scope line as the bar\'s summary: population, freshness, all-time, FX', () => {
  const { el } = create({ allTimePanels: 3, asOf: '2026-10-29T14:00:00Z', fxMissing: 2 });
  const line = el.querySelector('.scope-line')!;
  expect(line.querySelector('.population')!.textContent!.trim()).toBe('N=312 closed');
  expect(line.querySelector('sb-freshness')).not.toBeNull();
  expect(line.textContent).toContain('3 panels all-time');
  expect(line.querySelector('.fx-caveat')).not.toBeNull();
  expect(line.querySelector('sb-segmented')).toBeNull(); // Units moved behind More filters
});
```

Rewrite the two mode tests at the top of `describe('ScopeBar')`:

```ts
it('collapses to the date range plus the account-wide note in benchmark mode', () => {
  const { fixture, el } = create({ benchmark: true,
    scope: { ...DEFAULT_SCOPE, from: '2026-09-01', ledger: 'weak', strategy: 'MACD' } });
  expect(captions(el.querySelector(PRIMARY))).toEqual(['Range']);
  expect(el.querySelector(PRIMARY)!.querySelector('sb-date-range')).not.toBeNull();
  expect(el.querySelector('sb-select')).toBeNull();
  expect(el.querySelector('sb-segmented')).toBeNull();
  expect(el.querySelector(MORE)).toBeNull();
  expect(el.textContent).not.toContain('N=312');
  expect(el.querySelector('[role="note"].account-wide')!.textContent!.trim()).toBe(ACCOUNT_WIDE_NOTE);
  expect((fixture.componentInstance as unknown as { activeCount(): number }).activeCount()).toBe(1);
});

it('collapses to the Units field, primary, on Tuning', () => {
  const { el } = create({ tuning: true });
  expect(el.querySelector('sb-date-range')).toBeNull();
  expect(el.querySelector('sb-select')).toBeNull();
  expect(el.querySelector(MORE)).toBeNull();
  expect(captions(el.querySelector(PRIMARY))).toEqual(['Units']);
  expect(el.textContent).not.toContain('N=');
});
```

Delete 'spans the phone grid with the date range and the phone row with the scope line' only if R2's
bar owns the phone layout (a sheet below 1024): the `.range-field { grid-column: 1 / -1; }` and
`.scope-line` phone rules are then dead and go with it; otherwise keep the test. 'counts every
non-default filter so Clear says how much it clears' switches `.clear` to `CLEAR_ALL`. The other tests
in the file stay.

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/analytics/scope-bar.spec.ts`
Expected: FAIL — Ledger is in the primary row and Units on the scope line.

- [ ] **Step 3: Implement (`scope-bar.ts`, `scope-bar.component.scss`)**

Swap `ControlBar` for R2's `FilterBar` (import from `../../ui/filter-bar`) and map, per Step 1's
facts: primary = Range (preset select, `size="m"`), the custom-dates field when `preset() === 'custom'`,
Strategy, Horizon, Direction; hidden = Ledger (`size="m"`), Units (`sb-field label="Units"`, the
existing `sb-segmented`). Benchmark: the captioned date range only, no hidden controls. Tuning: Units
as the one primary control. Pass `activeCount()` and `cleared` through as today. Each control keeps
its exact bindings (`valueChange` emitters, placeholders, `presetOptions`, `ledgerOptions`,
`directionOptions`, `unitOptions()`); the projection keeps one `ng-container` per slot (the NG8011
comment stays true). Active-chip labels for the hidden pair are R2's mechanism; if R2 asks the caller
for chip text, use the option's label ("Both ledgers", "WEAK ledger", "%", the currency) — a unit of R
and a Main ledger are defaults and draw no chip. Doc comment: spec v278 §2.4 primary/hidden split, and
why Units stays primary on Tuning.

SCSS: keep `.scope-line`, `.account-wide`, `.population`, `.fx-caveat`, `.all-time`; keep
`.range-field` and the phone `.scope-line` rule unless Step 2 deleted their test.

Run the Step 2 command. Expected: PASS.

- [ ] **Step 4: Page spec and three widths**

Run the narrow command with `--include src/app/workspaces/analytics/analytics.spec.ts` (the benchmark
mode test reads `ACCOUNT_WIDE_NOTE` through the page). Expected: PASS.

Run: `node frontend/scripts/layout-audit.mjs --only /insights/analytics` (every `?tab=` entry, Benchmark
and Tuning included). Expected: exit 0 at 390, 768 and 1440; at 1440 the four
primary filters and "More filters" sit on one row under the toolbar; at 390 R2's sheet holds the hidden
pair and the summary line wraps under the filters.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/workspaces/analytics/scope-bar.ts frontend/src/app/workspaces/analytics/scope-bar.component.scss frontend/src/app/workspaces/analytics/scope-bar.spec.ts
git commit -m "feat(analytics): primary filters and More filters on the filter bar (v278 §2.4)"
```

(Add `analytics.ts` to the `git add` only if Step 1 required a change there.)

### Task V278-21: Analytics Overview: figure row, "All figures" panel, 12-column grid

**Model:** sonnet — one tab template and stylesheet re-laid on shared primitives (figure row, grid classes) plus one table panel built from data the tab already computes.

**Files:**
- Modify: `frontend/src/app/workspaces/analytics/tabs/overview.ts`
- Modify: `frontend/src/app/workspaces/analytics/tabs/overview.component.scss`
- Modify: `frontend/src/app/workspaces/analytics/tabs/overview.spec.ts`

**Interfaces:**
- Consumes: `StatStrip.figures`, `StatTile.phone`, `FIGURE_ROW_MAX`, `FIGURE_ROW_PHONE_MAX` (`ui/stat-strip.ts`), `figureCounts(root)` (`ui/testing/figure-row.ts`) — V278-6; global `.sb-grid-12`, `.sb-span-4|6|8|12` (from 1024; one column below) — V278-4.
- Produces (exported from `overview.ts`, read by this task's tests only):
  - `export const OVERVIEW_PHONE_FIGURES: readonly string[] = ['ExpR', 'Win rate', 'Total R', ANALYTICS_DRAWDOWN_LABEL];`
  - `export const ALL_FIGURES_TITLE = 'All figures';`
  - `KpiTile` gains `phone: boolean` (true for the labels in `OVERVIEW_PHONE_FIGURES`).

Spec §2.4: "figures (6) from the existing stat strip, the rest move to an 'All figures' table panel at
the end of the tab. Then Equity (8) beside Outcome (4); R distribution (6) beside By month (6); Daily
R heatmap (wide); variance band (wide). Phone: one column in that order." Index Handoff 11: the figure
row is the first six `kpiTiles()` in their v195 §5.2 order (expectancy leads, win rate second). The
strip already holds exactly six, so nothing is cut from the row; "All figures" lists **all** of
`kpiTiles()` (figure, value in the selected unit, money, N) so a phone reader, who sees four (§1.2:
2×2), still reaches Profit factor and Sharpe. The figure row takes `kpiTiles().slice(0, FIGURE_ROW_MAX)`,
so a seventh tile added later lands in the table, not in a seventh slot.

The phone four are the ones a trader acts on first: ExpR, Win rate, Total R and Max drawdown; Profit
factor and Sharpe carry `phone: false`. No hero: the Dashboard owns the page hero (§2.1); Analytics
figures stay metric size. Tablet (640–1023) is one column (§1.3 names no Overview pair there); the
figure row's own two-rows-of-three rule comes from V278-6.

- [ ] **Step 1: Gate**

```bash
git grep -n "FIGURE_ROW_MAX\|readonly phone" frontend/src/app/ui/stat-strip.ts frontend/src/app/ui/stat-tile.ts   # V278-6: non-empty
git grep -n "sb-span-8" frontend/src/styles.scss                                                                  # V278-4: non-empty
```

Expected: both non-empty. Read `overview.ts` as left by v277 R2/R3 (R3's chart toolbar, A12, may
have touched the Equity panel's `sb-chart-toolbar`; keep whatever it left inside the panel).

- [ ] **Step 2: Write the failing tests (`overview.spec.ts`)**

Imports: `FIGURE_ROW_MAX`, `FIGURE_ROW_PHONE_MAX` from `../../../ui/stat-strip`; `figureCounts` from
`../../../ui/testing/figure-row`; `ALL_FIGURES_TITLE`, `OVERVIEW_PHONE_FIGURES` from `./overview`.

```ts
describe('OverviewTab layout (v278 §2.4)', () => {
  beforeEach(() => TestBed.resetTestingModule());
  const title = (panel: Element) =>
    panel.querySelector('sb-panel-header')?.getAttribute('title') ?? panel.tagName.toLowerCase();
  const gridChildren = (el: HTMLElement) => [...el.querySelectorAll(':scope .panels.sb-grid-12 > *')];

  it('draws the six figures as one figure row, four of them on a phone', () => {
    const { el } = render();
    const strip = el.querySelector('sb-stat-strip.kpis')!;
    expect(strip.classList).toContain('figure-row');
    expect(figureCounts(el)).toEqual({ desktop: 6, phone: 4 });
    expect(FIGURE_ROW_MAX).toBe(6);
    expect(FIGURE_ROW_PHONE_MAX).toBe(4);
    const onPhone = [...strip.querySelectorAll('sb-stat-tile:not(.no-phone) .label')].map((n) => n.textContent!.trim());
    expect(onPhone).toEqual([...OVERVIEW_PHONE_FIGURES]);
    expect(strip.querySelector('sb-stat-tile.hero')).toBeNull();
  });

  it('lays the panels out Equity 8 + Outcome 4, R distribution 6 + By month 6, then three wide', () => {
    const { el } = render();
    const kids = gridChildren(el);
    expect(kids.map(title)).toEqual([
      'Equity', 'Outcome', 'R distribution', 'By month', 'Daily R', 'sb-variance-band-panel', ALL_FIGURES_TITLE,
    ]);
    const span = (k: Element) => [...k.classList].find((c) => c.startsWith('sb-span-'));
    expect(kids.map(span)).toEqual(['sb-span-8', 'sb-span-4', 'sb-span-6', 'sb-span-6', 'sb-span-12', 'sb-span-12', 'sb-span-12']);
  });

  it('declares no grid of its own: the global 12-column grid and its one-column fallback rule', () => {
    const css = componentCss('app/workspaces/analytics/tabs/overview.ts');
    expect(css).not.toMatch(/\.panels\s*\{[^}]*grid-template-columns/);
    expect(css).not.toMatch(/\.wide\s*\{/);
    expect(ruleBody(css, ':host')).toBe('display: grid; gap: var(--section-gap);');
  });

  it('ends on "All figures": every figure with its unit value, money and N', () => {
    const { el } = render();
    const panel = gridChildren(el).at(-1)!;
    expect(title(panel)).toBe(ALL_FIGURES_TITLE);
    const head = [...panel.querySelectorAll('thead th')].map((th) => th.textContent!.trim());
    expect(head).toEqual(['Figure', 'Value', 'Money', 'N']);
    const firstCells = [...panel.querySelectorAll('tbody tr')].map((tr) => tr.querySelector('td, th')!.textContent!.trim());
    expect(firstCells).toEqual(['ExpR', 'Win rate', 'Total R', 'Profit factor', ANALYTICS_DRAWDOWN_LABEL, ANALYTICS_SHARPE_LABEL]);
  });

  it('keeps the All figures panel\'s loading and error states', () => {
    const loading = render({ performance: signal(null) }).el;
    const allLoading = [...loading.querySelectorAll('sb-panel')].find((p) => title(p) === ALL_FIGURES_TITLE)!;
    expect(allLoading.querySelector('sb-async')).not.toBeNull();
    TestBed.resetTestingModule();
    const failed = render({ performance: signal(null), performanceError: signal('boom') }).el;
    const allFailed = [...failed.querySelectorAll('sb-panel')].find((p) => title(p) === ALL_FIGURES_TITLE)!;
    expect(allFailed.querySelector('sb-panel-error')).not.toBeNull();
  });

  it('keeps one column on a phone in the spec order: the DOM order is the phone order', () => {
    const { el } = render();
    const order = gridChildren(el).map(title);
    expect(order.indexOf('Equity')).toBeLessThan(order.indexOf('Outcome'));
    expect(order.indexOf('By month')).toBeLessThan(order.indexOf('Daily R'));
    expect(order.at(-1)).toBe(ALL_FIGURES_TITLE);
  });
});
```

Rewrite the two old-position pins:
- `describe('overview.ts breakpoints')` › 'uses only declared breakpoint values in width queries':
  delete `expect(widths.length).toBeGreaterThan(0);` (the tab declares no width query of its own now;
  the allowed-set check stays and still passes on an empty list).
- `describe('OverviewTab performance strip (v195 §5.2)')` › 'rules the tiles as one auto-fit stat strip
  and declares no grid of its own' becomes 'rules the tiles as one figure row and declares no grid of its
  own': keep the six-tile count and the `.kpis` negative; replace the `sb-strip-fixed` assertion with
  `expect(strip.classList).toContain('figure-row');`.

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/analytics/tabs/overview.spec.ts`
Expected: FAIL — `ALL_FIGURES_TITLE` is not exported; no figure row, no `sb-grid-12`.

- [ ] **Step 3: Implement (`overview.ts`)**

- Constants: `OVERVIEW_PHONE_FIGURES` and `ALL_FIGURES_TITLE` as in Interfaces; `KpiTile.phone`, set in
  `kpiTiles()` by a final `.map((t) => ({ ...t, phone: OVERVIEW_PHONE_FIGURES.includes(t.label) }))`
  (the tile builders stay as they are).
- `protected readonly figureTiles = computed(() => this.kpiTiles().slice(0, FIGURE_ROW_MAX));`
- The strip: `<sb-stat-strip class="kpis" [figures]="true">` over `figureTiles()`, each
  `sb-stat-tile` gaining `[phone]="tile.phone"`; the loading `sb-async` above it is unchanged.
- `.panels` becomes `class="panels sb-grid-12"`; the Equity panel `class="equity-panel sb-span-8"`,
  Outcome `class="sb-span-4"`, R distribution `class="r-panel sb-span-6"`, By month `class="sb-span-6"`,
  Daily R `class="daily-panel sb-span-12"` (was `wide daily-panel`), `<sb-variance-band-panel class="sb-span-12" />`
  (was `wide`).
- Last child of `.panels`, the new panel:

```html
<sb-panel class="sb-span-12 all-figures">
  <sb-panel-header [title]="allFiguresTitle" [n]="store.scopeN()" [hint]="allFiguresHint" />
  @if (store.performanceError(); as error) {
    <sb-panel-error [message]="error" (retry)="store.reload('performance')" />
  } @else if (store.performance() === null) {
    <sb-async class="pending" [loading]="true" shape="panel" emptyReason="no-data-yet" emptyTitle="Loading" />
  } @else {
    <sb-data-table [rows]="kpiTiles()" [columns]="allFiguresColumns" [visible]="allFiguresVisible"
      [rowKey]="allFiguresRowKey" clientPaging="analytics-all-figures" />
  }
</sb-panel>
```

  with `allFiguresTitle = ALL_FIGURES_TITLE`;
  `allFiguresHint = 'Every figure of the selected range and filters, the ones the figure row shows and the ones it leaves out on a phone. ' + PERFORMANCE_CAVEAT;`
  `allFiguresColumns: ColumnDef<KpiTile>[]` = `figure` "Figure" (`label`), `value` "Value" (numeric, `value ?? ABSENT`),
  `money` "Money" (numeric, `money ?? ABSENT`), `n` "N" (numeric, `sample ?? ABSENT`);
  `allFiguresVisible = ['figure', 'value', 'money', 'n']`; `allFiguresRowKey = (row: KpiTile) => row.label`.
  Error before loading, as the Equity panel orders them; the error branch is reached only when
  `performance()` is null after a failure, so the test's `performanceError` stub hits it.
- Doc comment on the component: v278 §2.4 composition and why All figures lists all six.

- [ ] **Step 4: Stylesheet (`overview.component.scss`)**

- `:host { display: grid; gap: var(--section-gap); }`
- Delete the `.panels { display: grid; … }` rule, the `.wide` rule and its comment, and the
  `@include phone { .panels { … } }` block: the global `.sb-grid-12` gives one column below 1024 and
  12 from 1024 with the `--section-gap` gutter.
- Everything else (`.as-of`, `.pairs`, `.equity-*`, chart captions, `.sr-only`) stays.

Run the Step 2 command. Expected: PASS, including every pre-existing describe block (as-of labels,
R distribution, equity and drawdown, fullscreen, daily R).
Also run `--include src/app/workspaces/analytics/tabs/overview-label-basis.spec.ts` and
`--include src/app/ui/async-coverage.spec.ts` (this file uses `sb-async`: no literal `skeleton`).
Expected: PASS.

- [ ] **Step 5: Three widths and the budget**

Run: `node frontend/scripts/layout-audit.mjs --only /insights/analytics --measure primary-top` (390, 768,
1440; Overview is the bare path) and the same with `--widths 1023,1024`.
Expected: exit 0; at 1440 Equity and Outcome share a row (8 + 4) and R distribution and By month
(6 + 6); at 1023 and 768 one column; at 390 a 2×2 figure row and one column of panels; the first
panel's top within V278-2's `PRIMARY_TOP_BUDGET.figures` at 1440×900.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/workspaces/analytics/tabs/overview.ts frontend/src/app/workspaces/analytics/tabs/overview.component.scss frontend/src/app/workspaces/analytics/tabs/overview.spec.ts
git commit -m "feat(analytics): Overview figure row, All figures panel and the 12-column grid (v278 §2.4)"
```

### Task V278-22: Other Analytics tabs: first panel and the 12-column grid

**Model:** sonnet — mechanical re-classing of eight tab templates and stylesheets onto the global grid, with one table-driven source spec and three rewritten CSS pins; no behaviour change.

**Files:**
- Create: `frontend/src/app/ui/testing/grid-spans.ts`
- Create: `frontend/src/app/workspaces/analytics/tabs/tab-grid.spec.ts`
- Modify (template classes, `.component.scss`): `tabs/edge.ts`, `tabs/attribution.ts`, `tabs/execution.ts`, `tabs/pipeline.ts`, `tabs/partials.ts`, `tabs/rth-cf.ts`, `tabs/benchmark.ts`, `tabs/tuning.ts`, `tabs/cancels.component.scss` (all under `frontend/src/app/workspaces/analytics/`)
- Modify (old pins): `tabs/attribution.spec.ts`, `tabs/partials.spec.ts`, `tabs/rth-cf.spec.ts`; one spanned-grid test each in `tabs/edge.spec.ts`, `tabs/execution.spec.ts`, `tabs/pipeline.spec.ts`

**Interfaces:**
- Consumes: global `.sb-grid-12`, `.sb-span-6`, `.sb-span-12`, `.sb-prose` (V278-4); the Overview pattern of V278-21 (`class="panels sb-grid-12"`, spans on every grid child, no local grid rule).
- Produces: `ui/testing/grid-spans.ts`: `export function gridSpans(root: ParentNode): (string | null)[]` — for every direct child of every `.sb-grid-12` under `root`, in document order, its `sb-span-N` class or `null`.

Spec §2.4: "Other tabs keep their panel stacks and take the frame and grid of §1. Each tab's first
panel is the one its name promises (for example Edge opens on the edge lines, not a table)." §1.3:
from 1024 a 12-column grid with gutter `--section-gap`, pairs `6 + 6`, `wide` = 12; 640–1023 one
column; prose capped at 72ch. Checked on `main`: every tab already opens on the panel its name
promises (table below), so no panel moves except one: **partner decision 2026-12-21, Edge opens on Rolling ExpR** (expectancy first, win rate second): in `tabs/edge.ts` swap the Rolling win rate and Rolling ExpR `<sb-panel>` lines (today `edge.ts:32-33`) so Rolling ExpR is the first grid child, both still `sb-span-6`; nothing else in either panel changes. This task pins the order and re-lays the grid. Each tab's
local `.panels` two-column grid (from 640, or by `@container` on 23h vs RTH) and `.wide` rule go: the
global grid gives one column below 1024, so tablets lose the two-across pairs (§1.3 names none here).

| Tab | First panel (pinned) | Grid children, in order |
|---|---|---|
| Edge | Rolling ExpR (a line chart; swapped ahead of Rolling win rate, partner 2026-12-21) | 6, 6, 6, 6, 12 (Live loss watch), 12 (Win-rate drift) |
| Attribution | Contribution | 6 × 7 (Contribution … By month); Measure control above, Breakdown panel below, both outside the grid |
| Execution | Execution verdict | verdict and Overrides vs engine full width above; grid 6 × 4 (Exit reasons, Hold time, Exit efficiency, Journal) |
| Benchmark | Cumulative return | no pair grid: the stack stays; `.paper` and `footer.footnote` take `sb-prose` |
| Pipeline | Plan funnel | 6 × 4 |
| Partials | Funnel | 6, 6, 12, 6, 6, 12, 12, 12 (`wide` → `sb-span-12`) |
| Cancels | Cancelled plans | no grid: summary then the one panel |
| 23h vs RTH | (data-driven titles) | 6 per comparison and session table; `.verdict` takes `sb-prose` |
| Tuning | Run a TRAIN grid | no grid: the stack stays; `.section-help` paragraphs take `sb-prose` |

Every stacking host (`:host` of attribution, benchmark, partials, rth-cf, tuning; `sb-async` in
cancels; a new `:host` on execution) uses `gap: var(--section-gap)`, keeping its other declarations.

- [ ] **Step 1: Gate**

```bash
git grep -n "sb-span-6" frontend/src/styles.scss                                  # V278-4: non-empty
git grep -n "panels sb-grid-12" frontend/src/app/workspaces/analytics/tabs/overview.ts   # V278-21: non-empty
```

Expected: both non-empty. Read each tab as left by v277 R2/R3 (tables and the chart toolbar may have
changed inside panels; this task touches only panel classes, wrappers and stylesheets).

- [ ] **Step 2: Write `ui/testing/grid-spans.ts` and the failing source spec**

`gridSpans(root)`: `[...root.querySelectorAll('.sb-grid-12')].flatMap((g) => [...g.children].map((c) => [...c.classList].find((k) => /^sb-span-\d+$/.test(k)) ?? null))`.

`frontend/src/app/workspaces/analytics/tabs/tab-grid.spec.ts`:

```ts
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

import { componentCss, ruleBody } from '../../../ui/testing/component-css';

const src = (tab: string) => readFileSync(join(process.cwd(), `src/app/workspaces/analytics/tabs/${tab}.ts`), 'utf8');
const css = (tab: string) => componentCss(`app/workspaces/analytics/tabs/${tab}.ts`);
/** The first sb-panel's heading or header title in the template, in source order
 *  (`<sb-panel[\s>]` skips sb-panel-header and sb-panel-error). */
function firstPanel(tab: string): string | null {
  const s = src(tab);
  const at = s.search(/<sb-panel[\s>]/);
  if (at < 0) return null;
  const rest = s.slice(at);
  return rest.match(/^<sb-panel\b[^>]*\bheading="([^"]+)"/)?.[1]
    ?? rest.match(/^<sb-panel\b[^>]*>\s*<sb-panel-header\b[^>]*?\btitle="([^"]+)"/)?.[1] ?? null;
}

describe('Analytics tabs open on the panel their name promises (v278 §2.4)', () => {
  it.each([
    ['edge', 'Rolling ExpR'], ['attribution', 'Contribution'], ['execution', 'Execution verdict'],
    ['benchmark', 'Cumulative return'], ['pipeline', 'Plan funnel'], ['partials', 'Funnel'],
    ['cancels', 'Cancelled plans'], ['tuning', 'Run a TRAIN grid'],
  ])('%s opens on %s', (tab, title) => expect(firstPanel(tab)).toBe(title));

  it('Edge opens on a line chart, not a table', () => {
    const first = src('edge').match(/<sb-panel[\s>][\s\S]*?<\/sb-panel>/)![0];
    expect(first).toContain('<sb-line-chart');
    expect(first).not.toContain('<sb-data-table');
  });
});

describe('Analytics tabs take the 12-column grid (v278 §1.3)', () => {
  const GRID_TABS = ['edge', 'attribution', 'execution', 'pipeline', 'partials', 'rth-cf'];

  it.each(GRID_TABS)('%s draws its pairs in .panels.sb-grid-12 and declares no grid of its own', (tab) => {
    expect(src(tab)).toContain('class="panels sb-grid-12"');
    expect(css(tab)).not.toMatch(/\.panels\s*\{[^}]*grid-template-columns/);
    expect(css(tab)).not.toMatch(/\.wide\s*\{/);
    expect(css(tab)).not.toMatch(/@container/);
    expect(src(tab)).not.toMatch(/class="[^"]*\bwide\b/);
  });

  it.each(['attribution', 'benchmark', 'partials', 'rth-cf', 'tuning', 'execution'])(
    '%s stacks with the section gap', (tab) => {
      expect(ruleBody(css(tab), ':host')).toContain('gap: var(--section-gap)');
    });

  it('cancels stacks its summary and panel with the section gap', () => {
    expect(ruleBody(css('cancels'), 'sb-async')).toContain('gap: var(--section-gap)');
  });

  it.each([
    ['benchmark', 'class="paper sb-prose"'], ['benchmark', 'class="footnote sb-prose"'],
    ['rth-cf', 'sb-prose'], ['tuning', 'section-help sb-prose'],
  ])('%s caps its sentences at 72ch (%s)', (tab, marker) => expect(src(tab)).toContain(marker));
});
```

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/analytics/tabs/tab-grid.spec.ts`
Expected: FAIL on the grid and gap cases; the first-panel cases already PASS (they pin today's order).

- [ ] **Step 3: Rewrite the old pins and add the rendered span checks (failing)**

- `attribution.spec.ts`, `describe('attribution.ts never widens the page (v179 §2.1)')`: the `:host` test
  expects `'display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--section-gap);'`; 'keeps the
  phone panel track shrinkable' becomes 'lays its seven panels on the global grid, six columns each':
  `const { el } = render(); expect(gridSpans(el)).toEqual(Array(7).fill('sb-span-6'));`
- `partials.spec.ts`: the `:host` test expects the `--section-gap` body as above; 'keeps the phone panel
  track shrinkable' is deleted (the rule it pinned is gone; `tab-grid.spec.ts` covers its replacement);
  in 'keeps every half panel paired…' replace the `wide` lines with
  `expect(gridSpans(el)).toEqual(['sb-span-6', 'sb-span-6', 'sb-span-12', 'sb-span-6', 'sb-span-6', 'sb-span-12', 'sb-span-12', 'sb-span-12']);`
  (the selector `.panels > sb-panel` and the three content checks stay).
- `rth-cf.spec.ts`: 'stacks the panels by the width of the tab…' and 'sets the panels two across…' become
  one test 'pairs every table on the global grid and scrolls a wide table inside its panel':
  `const { el } = render(RTH_CF_FIXTURE); const spans = gridSpans(el); expect(spans.length).toBeGreaterThan(0); expect(new Set(spans)).toEqual(new Set(['sb-span-6'])); expect(ruleBody(componentCss('app/workspaces/analytics/tabs/rth-cf.ts'), '.table-scroll')).toContain('overflow-x: auto');`
- `edge.spec.ts` (`render(stub())`), `execution.spec.ts` (`render()`) and `pipeline.spec.ts` (inside its
  existing test, after `fixture.detectChanges()`): one assertion each,
  edge `['sb-span-6', 'sb-span-6', 'sb-span-6', 'sb-span-6', 'sb-span-12', 'sb-span-12']`, execution and
  pipeline `Array(4).fill('sb-span-6')`. Execution's 'mounts Overrides vs engine full width…' stays true
  (the panel stays outside `.panels`).

Each file imports `gridSpans` from `'../../../ui/testing/grid-spans'`.

Run the narrow command once per changed spec (`--include` accepts one path; repeat it):
`src/app/workspaces/analytics/tabs/{attribution,partials,rth-cf,edge,execution,pipeline}.spec.ts`.
Expected: FAIL on the new span and gap assertions.

- [ ] **Step 4: Re-class the templates and trim the stylesheets**

Per the table: each grid tab's pair wrapper becomes `<div class="panels sb-grid-12">` and every direct
child carries its `sb-span-6` / `sb-span-12` (`class="wide"` → `class="sb-span-12"`; an existing class
such as `t.key`'s `data-table` attribute or partials' content stays). Benchmark's `<p class="paper">`
and `<footer class="footnote">`, rth-cf's `<p class="verdict …">` and tuning's `.section-help`
paragraphs add `sb-prose`.

Stylesheets: delete every `.panels { … grid-template-columns … }` rule, `.wide { grid-column: 1/-1; }`
and the `@include phone { .panels { … } }` blocks in edge, attribution, execution, pipeline and
partials; in rth-cf also `container-type: inline-size` on `:host` and the `@container (max-width:
1023px)` block with its comment. Execution: `.verdict, .panels { display: grid; gap: … }` becomes
`.verdict { display: grid; gap: var(--space-14); }` and a new `:host { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--section-gap); }`.
Set `gap: var(--section-gap)` on the stacking hosts listed above (cancels: its `sb-async` rule).
Keep every other rule (tables, tiles, notes, partials' `.kpis` and `.tile.hero`: Partials keeps its own
figure strip, §2.4 "keep their panel stacks").

Run Step 2's and Step 3's commands again. Expected: PASS.

- [ ] **Step 5: Neighbours, then three widths**

Run the narrow command with `--include` for each of `tabs/benchmark.spec.ts`, `tabs/tuning.spec.ts`,
`tabs/cancels.spec.ts`, `src/app/workspaces/workspace-consistency.spec.ts`, `src/app/ui/scss-rules.spec.ts`
and `src/app/ui/spacing-contexts.spec.ts`. Expected: PASS. A pin on a deleted rule found here is rewritten
to the grid rule in this task and named in the report; none is skipped.

Run `node frontend/scripts/layout-audit.mjs --only /insights/analytics` (V278-2's `--only` visits every
`?tab=` entry `ROUTES` lists for the path: all ten tabs). Expected: exit 0 at 390, 768 and 1440 for each tab; at 1440 the pairs sit two across; at 768 one column;
23h vs RTH's session tables scroll inside their panel, never the page.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/ui/testing/grid-spans.ts frontend/src/app/workspaces/analytics/tabs/
git commit -m "feat(analytics): other tabs on the 12-column grid, first panels pinned (v278 §2.4)"
```

