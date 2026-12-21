# v278 — Trading desk, page layouts — part 7: Watchlist, symbol detail, release-1 docs and check

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-21-v278-trading-desk-page-layouts-design.md](../specs/2026-12-21-v278-trading-desk-page-layouts-design.md) (§1.1, §1.5, §1.6, §2.5, §4, Risks)

Global constraints, the **v277 assumptions** table (gate commands A1–A17), parallelisation and the
task ledger live in the index: [2026-12-21-v278-trading-desk-page-layouts_0-index.md](2026-12-21-v278-trading-desk-page-layouts_0-index.md).
Every task here runs on the plan's worktree branch after V277-17, after v277 release 3 merges, and after
the tasks it names. Wherever a step says "as left by v277 R2/R3", read the file on the branch first:
those releases had no plan when this part was written, so their exact text is not quoted here.

V278-23, V278-23b and V278-24 recompose the last two release-1 pages (V278-23 passed 20 KB and was split). V278-25 writes the release-1 rules into
`docs/claude/ui-design.md` and pins them in `workspace-consistency.spec.ts`. V278-26 is the release gate:
the audit with the budget at every width in both themes, the `v278-after` screenshots and the partner's
review. Release 1 is **V278-1 … V278-26 including V278-8b, V278-12b, V278-17b, V278-19b and V278-23b**: 31 tasks.

Narrow test run (never `cd frontend`):
`node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include <spec path relative to frontend/>`.

# Phase 7 — Watchlist, symbol detail, release 1 closed

### Task V278-23: Watchlist: view switch, Add tickers popover, the add panel deleted

**Model:** sonnet — lifts one existing form into its own component and moves the tabs and one button into the frame's slots; the open risk is v277 R2's popover API, which the gate step reads and records.

**Files:**
- Create: `frontend/src/app/workspaces/watchlist/add-tickers-form.ts`, `frontend/src/app/workspaces/watchlist/add-tickers-form.spec.ts`
- Create: `frontend/src/app/workspaces/watchlist/add-tickers-form.component.scss` (outside the ledger row: the form's rules move with it; report it)
- Modify: `frontend/src/app/workspaces/watchlist/watchlist.ts`, `frontend/src/app/workspaces/watchlist/watchlist.component.scss`, `frontend/src/app/workspaces/watchlist/watchlist.spec.ts`

**Interfaces:**
- Consumes: `OverflowItem`, `OverflowMenu` (`sb-overflow-menu`: `items`, `asOf`, `picked`; DOM `button.trigger`, `button.item[data-id]`; admin-only rows dropped for a viewer) from V278-3; `[page-toolbar]` in `.toolbar-left` and `[page-actions]` in `.toolbar-right .actions` from V278-4; V278-16's visible-button markup (`button.visible-action.sb-hit`, `[attr.aria-label]`, `sb-icon`, `span.action-label` hidden below 640); v277 A14 (no `sbTabSlide`), A15 (R2's popover primitive); `WatchlistStore` (`addTickers`, `adding`, `addResult`, `addError`, `suggest`, `suggestions`, `clearSuggestions`, `symbols`); `Icon` name `'plus'`.
- Produces:
  - `AddTickersForm`, selector `sb-add-tickers-form`, no inputs, injects `WatchlistStore`. DOM moved verbatim from today's add panel: `p.section-help` (Yahoo format text), `sb-control-row.add` > `div.box` > `sb-text-input.input` (`ariaLabel="Ticker symbols to add"`) and `ul.suggestions` (`.hit-symbol`, `.hit-name`, `.hit-have`), the primary `Add` button (`[loading]="store.adding()"`, disabled on a blank entry); `p.result[role=status]`, `p.error[role=alert]`.
  - `export const ADD_TICKERS_LABEL = 'Add tickers'`; `Watchlist.addOpen: WritableSignal<boolean>` (protected); `Watchlist.session` becomes `protected`.
  - `Watchlist.pageMenu` (protected computed, `[]` here; V278-23b fills it) bound to the page `<sb-overflow-menu [asOf]="true">`.

Spec §2.5: the toolbar is Watchlist / Earnings and one visible button, **Add tickers** (admin), which
opens the existing search-and-add form in a popover from 1024 and a sheet below; the secondary "Add
tickers" panel is deleted. §1.6: a viewer gets no Add tickers button and no form. Add tickers shows on
both tabs (a page action). The count "N watched" and the Earnings error stay in `[page-actions]` as
read-outs before the button. The popover stays open after an add, so the per-symbol result is read in
place; its content is drawn only while open (`@if (addOpen())`), which is also what the tests read.
The page `⋯` closes the row and carries the as-of line on a phone (index Handoff 8).

- [ ] **Step 1: Gate and read R2's popover**

```bash
git grep -n "sbTabSlide" frontend/src/app/ui frontend/src/app/workspaces/watchlist   # A14: empty
git grep -ln "popover" frontend/src/app/ui/*.ts                          # A15: names the primitive
git grep -n "selector: 'sb-overflow-menu'" frontend/src/app/ui/overflow-menu.ts     # V278-3: non-empty
git grep -n "page-toolbar" frontend/src/app/ui/page.ts                   # V278-4: non-empty
git grep -n "visible-action" frontend/src/app/workspaces/trades/trade-detail.ts     # V278-16: non-empty
```

Read `watchlist.ts`, `watchlist.spec.ts` and the A15 primitive as left by v277 R2/R3. Write down in the
report the primitive's selector, its open input (or method), its anchor input, its close event and
whether it becomes a sheet below 1024 by itself. Without a sheet mode, use it at every width and say
so; never build a second popover.

- [ ] **Step 2: Write `add-tickers-form.spec.ts` (failing)**

```ts
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
import { describe, expect, it } from 'vitest';

import { authInterceptor, errorInterceptor, loadingInterceptor } from '../../api/interceptors';
import { Ticker, TickerSuggestion } from '../../api/models';
import { LiveValuesStore } from '../../stores/live-values.store';
import { WatchlistStore } from '../../stores/watchlist.store';
import { FakeLiveValues } from '../../testing/fake-live-values';
import { AddTickersForm } from './add-tickers-form';

function mount(): { fixture: ComponentFixture<AddTickersForm>; el: HTMLElement; backend: HttpTestingController } {
  TestBed.resetTestingModule();
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(), provideRouter([]),
      provideHttpClient(withInterceptors([authInterceptor, errorInterceptor, loadingInterceptor])),
      provideHttpClientTesting(),
      { provide: LiveValuesStore, useClass: FakeLiveValues },
      WatchlistStore,
    ],
  });
  const fixture = TestBed.createComponent(AddTickersForm);
  fixture.detectChanges();
  return { fixture, el: fixture.nativeElement as HTMLElement, backend: TestBed.inject(HttpTestingController) };
}
const box = (el: HTMLElement) => el.querySelector<HTMLInputElement>('input[aria-label="Ticker symbols to add"]')!;
const addButton = (el: HTMLElement) =>
  [...el.querySelectorAll<HTMLButtonElement>('button')].find((b) => b.textContent?.trim() === 'Add')!;
const patch = (state: object) => patchState(unprotected(TestBed.inject(WatchlistStore)), state);

describe('AddTickersForm (v278 §2.5)', () => {
  it('keeps the Yahoo format help, the named input and a disabled Add on a blank entry', () => {
    const { el } = mount();
    expect(el.querySelector('p.section-help')!.textContent).toContain('Ticker symbols must match Yahoo Finance format');
    expect(box(el)).toBeTruthy();
    expect(addButton(el).disabled).toBe(true);
  });

  it('posts the typed list and clears the box', () => {
    const { fixture, el, backend } = mount();
    box(el).value = 'aapl, msft';
    box(el).dispatchEvent(new Event('input'));
    fixture.detectChanges();
    backend.match((r) => r.url.includes('/watchlist/suggest')).forEach((r) => r.flush({ results: [] }));
    addButton(el).click();
    fixture.detectChanges();
    const post = backend.expectOne((r) => r.method === 'POST' && r.url.endsWith('/watchlist/tickers'));
    expect(post.request.body).toEqual({ tickers: ['AAPL', 'MSFT'] });
    expect(box(el).value).toBe('');
  });

  it('shows the per-symbol result, and the error on its own line', () => {
    const { fixture, el } = mount();
    patch({ addResult: 'Added AAPL · already watched: MSFT' });
    fixture.detectChanges();
    expect(el.querySelector('p.result[role="status"]')!.textContent).toContain('already watched: MSFT');
    expect(el.querySelector('p.error')).toBeNull();
    patch({ addResult: null, addError: 'The admin is not responding — nothing was added.' });
    fixture.detectChanges();
    expect(el.querySelector('p.error[role="alert"]')!.textContent).toContain('nothing was added');
  });

  it('says a suggestion is already watched before any round trip', () => {
    const { fixture, el } = mount();
    patch({
      tickers: [{ symbol: 'AAPL' } as Ticker],
      suggestions: [{ symbol: 'AAPL', name: 'Apple Inc.' } as TickerSuggestion],
    });
    fixture.detectChanges();
    const hit = el.querySelector('ul.suggestions li')!;
    expect(hit.querySelector('.hit-symbol')!.textContent).toBe('AAPL');
    expect(hit.querySelector('.hit-have')!.textContent).toBe('watched');
  });
});
```

Use the suggest response and hit type names `api/models.ts` declares (`TickerSuggestions` and its
item); the flush body and the cast follow them.

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/watchlist/add-tickers-form.spec.ts`
Expected: FAIL — `./add-tickers-form` does not exist.

- [ ] **Step 3: Create `AddTickersForm`**

`add-tickers-form.ts`: `@Component({ selector: 'sb-add-tickers-form', changeDetection: OnPush, imports: [Button, ControlRow, TextInput], styleUrl: './add-tickers-form.component.scss' })`.
Move from `watchlist.ts`, unchanged: the add panel's body (help paragraph with its SR62 comment, the
`sb-control-row.add` block with its `(focusout)` and `(mousedown)` comments, the result and error lines)
and the members `entry`, `onEntry`, `pick`, `closeSuggestions`, `add`, with
`protected readonly store = inject(WatchlistStore)`. Doc comment: the one add form, single and bulk
(the "one add box" paragraph of the `Watchlist` class comment moves here), opened from Add tickers in a
popover or sheet since v278 §2.5. Move `.box`, `.input`, `.suggestions`, `.suggestions button`,
`.hit-symbol`, `.hit-name`, `.hit-have` and `.result` from `watchlist.component.scss` into
`add-tickers-form.component.scss`, plus `:host { display: grid; gap: var(--register-pad); min-width: min(420px, 100%); }`.

Run the Step 2 command. Expected: PASS.

- [ ] **Step 4: Rewrite the Watchlist page tests (failing)**

In `watchlist.spec.ts`, import `ADD_TICKERS_LABEL` from `./watchlist`; under the imports, the R2 name
from Step 1 (placeholder; only this line changes):

```ts
const POPOVER = 'sb-popover';   // v277 R2's popover primitive (A15)
```

In `describe('Watchlist on sb-page (v195 Phase 4, §5.2)')`, rename `mountPage`'s body to
`function mountFixture(tab?: string): ComponentFixture<Watchlist>` (returning the fixture) and keep
`const mountPage = (tab?: string): HTMLElement => mountFixture(tab).nativeElement as HTMLElement;`. Replace the cases "puts the count at the
header right…", "keeps tabs and filters in the scope bar…", "puts Add tickers in the secondary grid…"
and "shows the earnings calendar … Add tickers hidden in place" with:

```ts
it('puts the Watchlist / Earnings switch in the toolbar', () => {
  const left = mountPage().querySelector('sb-page .toolbar-left [page-toolbar]')!;
  expect([...left.querySelectorAll('[role="tab"]')].map((t) => t.textContent!.trim())).toEqual(['Watchlist', 'Earnings']);
});

it('keeps the count, then one visible button, Add tickers, then the page menu', () => {
  const actions = mountPage().querySelector('sb-page .toolbar-right [page-actions]')!;
  expect(actions.querySelector('.count')!.textContent!.trim()).toBe('2 watched');
  const buttons = [...actions.querySelectorAll<HTMLButtonElement>('button:not(sb-overflow-menu button)')]
    .filter((b) => !b.closest(POPOVER));
  expect(buttons).toHaveLength(1);
  expect(buttons[0].getAttribute('aria-label')).toBe(ADD_TICKERS_LABEL);
  expect(buttons[0].querySelector('.action-label')!.textContent!.trim()).toBe('Add tickers');
  expect(buttons[0].getAttribute('aria-haspopup')).toBe('dialog');
  expect(actions.lastElementChild!.tagName.toLowerCase()).toBe('sb-overflow-menu');
});

it('opens the add form in the popover and closes it again', () => {
  const fixture = mountFixture();
  const el = fixture.nativeElement as HTMLElement;
  const button = el.querySelector<HTMLButtonElement>('[page-actions] button.visible-action')!;
  expect(el.querySelector('sb-add-tickers-form')).toBeNull();
  button.click();
  fixture.detectChanges();
  expect(button.getAttribute('aria-expanded')).toBe('true');
  expect(el.querySelector(`${POPOVER} sb-add-tickers-form`)).not.toBeNull();
  button.click();
  fixture.detectChanges();
  expect(el.querySelector('sb-add-tickers-form')).toBeNull();
});

it('deletes the Add tickers panel: the secondary slot is empty, nothing to add outside the popover', () => {
  const el = mountPage();
  expect(el.querySelector('sb-page [page-secondary], sb-panel.add-panel')).toBeNull();
  expect(el.querySelector('sb-page div.secondary.slot')!.children).toHaveLength(0);
  expect(el.querySelector('[aria-label="Ticker symbols to add"]')).toBeNull();
});

it('keeps Add tickers on the Earnings tab, with the calendar as the primary panel', () => {
  const el = mountPage('earnings');
  expect(el.querySelector('sb-page [page-primary] sb-panel[heading="Earnings"] sb-earnings-calendar')).toBeTruthy();
  expect(el.querySelector('[page-actions] button.visible-action')).not.toBeNull();
});

it('hides the label below 640, leaving the icon button its name', () => {
  const css = componentCss('app/workspaces/watchlist/watchlist.ts');
  expect(css).toMatch(/@media \(max-width: 639px\) \{[^@]*\.action-label \{\s*display: none;/);
  expect(css).toMatch(/\.visible-action \{[^}]*display: inline-flex;/);
});
```

Also:
- `describe('Watchlist for a viewer (v207)')`: the admin case asserts
  `[page-actions] button.visible-action` and the `actions` column instead of the add panel; the viewer
  case becomes "leaves a viewer no Add tickers and no form": `button.visible-action` null,
  `sb-add-tickers-form` null, `input[aria-label="Ticker symbols to add"]` null, `.count` reads
  `1 watched`.
- `describe('Watchlist states')`, "keeps the add-ticker control usable while the watchlist is empty":
  click `button.visible-action`, `await fixture.whenStable()`, `fixture.detectChanges()`, then the
  existing input and `Add` assertions.
- Delete `describe('Watchlist tab body slides (v256 §1)')` if v277 R3 has not (A14).

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/watchlist/watchlist.spec.ts`
Expected: FAIL — no `[page-toolbar]`, no visible button, `ADD_TICKERS_LABEL` not exported.

- [ ] **Step 5: Recompose `watchlist.ts`**

- Export `ADD_TICKERS_LABEL`. `imports`: add `OverflowMenu`, `AddTickersForm`, R2's popover; remove
  `TabSlide` if still there and whatever only the add panel used. `session` becomes `protected`.
- Members: `protected readonly addLabel = ADD_TICKERS_LABEL`, `protected readonly addOpen = signal(false)`,
  `protected readonly pageMenu = computed<readonly OverflowItem[]>(() => [])` (V278-23b fills it).
  Delete `entry`, `onEntry`, `pick`, `closeSuggestions`, `add` (moved).
- Template, in this order inside `<sb-page>`:
  1. `<div page-toolbar class="view-switch"><sb-tab-bar [tabs]="tabs" [active]="activeTab()" (activeChange)="goToTab($event)" /></div>`; the tab bar leaves `[page-scope]`.
  2. `<div page-actions class="head-status">`: the count and the Earnings `.stale` line unchanged, then
     `@if (session.isAdmin()) {`
     `<button #addTrigger sb-button variant="primary" type="button" class="visible-action sb-hit" [attr.aria-label]="addLabel" aria-haspopup="dialog" [attr.aria-expanded]="addOpen()" (click)="addOpen.set(!addOpen())"><sb-icon name="plus" /><span class="action-label">{{ addLabel }}</span></button>`
     and R2's popover anchored to `addTrigger`, open while `addOpen()`, its close event setting it
     false, labelled `addLabel`, holding `@if (addOpen()) { <sb-add-tickers-form /> }` `}`; last
     `<sb-overflow-menu [asOf]="true" [items]="pageMenu()" />`.
  3. `page-scope` keeps the toolbar and the tag form (V278-23b reworks them); `page-primary` unchanged
     without `[sbTabSlide]`/`[slideOrder]`; the `page-secondary` add panel and its comment are deleted.
- Rewrite the `Watchlist` class doc comment's "On sb-page since v195" paragraph: since v278 §2.5 the
  tabs are the toolbar's view switch and Add tickers its one visible button (a popover from 1024, a
  sheet below); the table is full width; a viewer sees no button.
- `watchlist.component.scss`: delete the moved rules; add
  `.visible-action { display: inline-flex; align-items: center; gap: var(--space-6); }` and
  `@include phone { .action-label { display: none; } }` (add the `@use` of `styles/breakpoints` with
  the relative path `trades.component.scss` uses, if the file has none).

Run the Step 4 command, then the same with `--include src/app/workspaces/watchlist/watchlist.memory.spec.ts`.
Expected: PASS both; a memory-spec pin on the add panel is rewritten to the button here.

- [ ] **Step 6: Three widths**

```bash
node frontend/scripts/layout-audit.mjs --only /watchlist --widths 390,768,1024,1440 --measure primary-top
```

Expected: exit 0. Open Add tickers by hand at 1440 and 390 (`node frontend/scripts/browse.mjs shots
--path /watchlist --widths 390,1440 --clip "sb-page .toolbar"` after a click, at most 4 image reads):
at 1440 a popover under the button, at 390 a sheet, both inside the viewport; at 390 the button is a
44px icon on row 1 with the `⋯`.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/workspaces/watchlist/
git commit -m "feat(watchlist): tabs in the toolbar, Add tickers opens the add form in a popover (v278 §2.5)"
```

### Task V278-23b: Watchlist filters on the filter bar, Add tag in the page menu, freshness to the as-of mark

**Model:** sonnet — re-places two existing filters on v277's filter bar and turns a bar button into a menu row; the risk is reading R2's filter-bar API correctly, which the gate pins.

**Files:**
- Modify: `frontend/src/app/workspaces/watchlist/watchlist.ts`, `frontend/src/app/workspaces/watchlist/watchlist.component.scss`, `frontend/src/app/workspaces/watchlist/watchlist.spec.ts`

**Interfaces:**
- Consumes: V278-23 (`Watchlist.pageMenu`, the page `<sb-overflow-menu [asOf]="true">`, `session` protected); `OverflowItem` (V278-3); v277 A6 (`sb-filter-bar`: the caller's primary filters in one row, "More filters (n)", the active-chip line), A8 (the tag filter control R2 left in place of `sb-filter-chips`); `readWatchlistTags` / `writeWatchlistTags` (`ui/watchlist-prefs.ts`, unchanged).
- Produces:
  - `export const WATCHLIST_PAGE_MENU: readonly OverflowItem[] = [{ id: 'add-tag', label: 'Add tag…', adminOnly: true }]`.
  - `Watchlist.onPageMenu(id: string): void` — `'add-tag'` opens the tag form for an admin; any other id, or a viewer, does nothing.
  - `WATCHLIST_CONTROLS` = `[{ id: 'tag', … }, { id: 'search', … }]` (`add-tag` and `freshness` deleted).

Spec §2.5: filters are the symbol search and the tag chips; add-tag moves into `⋯` (admin); freshness is
the as-of mark (the frame's `sb-as-of-mark`, and the page `⋯`'s first line on a phone). Both filters
are primary: nothing sits behind More filters, so the bar draws no More button if R2 hides it at zero
hidden controls (if R2 always draws it, keep it and report). The filters show on the Watchlist tab
only, as today. §1.6: tag editing is admin-only, so the row and the form are not rendered for a
viewer; the tag chips themselves (a view filter) stay for everyone. The tag form gains a "Done" ghost
button, since the bar button that toggled it is gone. `maxAsOf` stays: the lagging-row tint reads it.

- [ ] **Step 1: Gate and read R2's filter bar**

```bash
git grep -n "More filters" frontend/src/app/ui/filter-bar.ts             # A6: non-empty
git grep -n "sb-filter-chips" frontend/src/app                           # A8: empty
git grep -n "ADD_TICKERS_LABEL" frontend/src/app/workspaces/watchlist/watchlist.ts   # V278-23: non-empty
```

Read `ui/filter-bar.ts` and its spec and the Watchlist's tag control as left by v277 R2. Write down in
the report: how a caller marks a control primary, the selector of the tag control's DOM in the bar,
the More-filters button's selector and whether it hides at zero hidden controls.

- [ ] **Step 2: Rewrite the filter and add-tag tests (failing)**

In `watchlist.spec.ts`, import `WATCHLIST_CONTROLS` and `WATCHLIST_PAGE_MENU` from `./watchlist`, and
under the imports add (placeholders for R2's DOM; only these lines change):

```ts
const TAG_FILTER = 'sb-filter-bar [data-filter="tag"]';   // v277 R2's tag control inside the bar
const TAG_OPTION = 'button';                              // one tag option inside TAG_FILTER
const MORE = 'sb-filter-bar button.more';                 // "More filters (n)"
```

Point `chip()` and `chipLabels()` at `` `${TAG_FILTER} ${TAG_OPTION}` ``. In
`describe('Watchlist tag chips, search and freshness')` replace "offers a way to add a tag to a symbol"
and "shows one freshness marker for the table…" with:

```ts
function openAddTag(fixture: ComponentFixture<Watchlist>): HTMLElement {
  const el = fixture.nativeElement as HTMLElement;
  el.querySelector<HTMLButtonElement>('sb-page [page-actions] sb-overflow-menu button.trigger')!.click();
  fixture.detectChanges();
  el.querySelector<HTMLButtonElement>('sb-overflow-menu button.item[data-id="add-tag"]')!.click();
  fixture.detectChanges();
  return el;
}

it('keeps two primary filters, tag and search, and nothing behind More filters', () => {
  expect(WATCHLIST_CONTROLS.map((control) => control.id)).toEqual(['tag', 'search']);
  const el = render({ tags: { AAPL: ['Tech'] } }).nativeElement as HTMLElement;
  expect(el.querySelector(`sb-page [page-scope] ${TAG_FILTER}`)).not.toBeNull();
  expect(el.querySelector('sb-page [page-scope] sb-filter-bar input[aria-label="Filter the watchlist by symbol"]')).not.toBeNull();
  expect(el.querySelector(MORE)).toBeNull();
});

it('opens the tag form from the Add tag row of the page menu, and Done closes it', () => {
  expect(WATCHLIST_PAGE_MENU).toEqual([{ id: 'add-tag', label: 'Add tag…', adminOnly: true }]);
  const fixture = render();
  const el = openAddTag(fixture);
  expect(el.querySelector('.add-tag')).toBeNull();
  expect(el.querySelector('sb-page [page-scope] .tag-form')).not.toBeNull();
  el.querySelector<HTMLButtonElement>('.tag-form button.tag-form-close')!.click();
  fixture.detectChanges();
  expect(el.querySelector('.tag-form')).toBeNull();
});

it('leaves freshness to the as-of mark: no sb-freshness on the page', () => {
  expect((render().nativeElement as HTMLElement).querySelector('sb-freshness')).toBeNull();
});

it('offers no Add tag row on the Earnings tab', () => {
  const fixture = render();
  fixture.componentRef.setInput('tab', 'earnings');
  fixture.detectChanges();
  expect((fixture.componentInstance as unknown as { pageMenu: () => unknown[] }).pageMenu()).toEqual([]);
});
```

In `describe('Watchlist for a viewer (v207)')` add:

```ts
it('gives a viewer the tag filter but no Add tag row and no tag form', () => {
  role = 'viewer';
  const f = mountList([{ symbol: 'AAPL' }]);
  const el = f.nativeElement as HTMLElement;
  el.querySelector<HTMLButtonElement>('sb-overflow-menu button.trigger')?.click();
  f.detectChanges();
  expect(el.querySelector('sb-overflow-menu button.item[data-id="add-tag"]')).toBeNull();
  (f.componentInstance as unknown as { onPageMenu: (id: string) => void }).onPageMenu('add-tag');
  f.detectChanges();
  expect(el.querySelector('.tag-form')).toBeNull();
  expect(el.querySelector(`sb-page [page-scope] ${TAG_FILTER}`)).not.toBeNull();
});
```

In `describe('Watchlist toolbar field (v246 §A2)')`: the search-field cases read the field inside
`sb-filter-bar` (if R2 retired `sb-toolbar` here, drop the `[slot="search"]` attribute assertions and
keep the `sb-field size="l"` caption and the input's own longer name, WCAG 2.5.3); the "+ Tag form"
case opens the form with `openAddTag`. In the v195 page describe, the Earnings case asserts
`sb-page [page-scope] sb-filter-bar` is null there.

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/watchlist/watchlist.spec.ts`
Expected: FAIL — `WATCHLIST_PAGE_MENU` not exported, `.add-tag` and `sb-freshness` still drawn.

- [ ] **Step 3: Implement in `watchlist.ts`**

- `WATCHLIST_CONTROLS` keeps `tag` and `search` (`inlineFrom: 'xs'`), in the shape R2's bar takes; its
  doc comment: the two primary filters of the bar (v278 §2.5); add-tag is a `⋯` row and freshness the
  as-of mark. `toolbarControls` keeps its name and `active` rule if R2's bar still reads it.
- Export `WATCHLIST_PAGE_MENU`. `pageMenu` becomes
  `computed<readonly OverflowItem[]>(() => (this.activeTab() === 'watchlist' ? WATCHLIST_PAGE_MENU : []))`;
  the page menu binds `(picked)="onPageMenu($event)"`.
- `onPageMenu(id: string): void { if (id === 'add-tag' && this.session.isAdmin()) this.addingTag.set(true); }`.
- Template `page-scope`: on the Watchlist tab, R2's `sb-filter-bar` holding the tag control and the
  `sb-field` search as primary filters (labels, bindings, handlers unchanged); the `+ Tag` button and
  `sb-freshness` are deleted. The tag form renders under `@if (addingTag() && session.isAdmin())`,
  unchanged, plus last in its row
  `<button sb-button variant="ghost" type="button" class="tag-form-close" (click)="addingTag.set(false)">Done</button>`.
- `imports`: drop `Freshness`, and `Toolbar` if R2 retired it here.
- Template comments: the scope comment says the filter bar holds the two filters (v278 §2.5) and the
  tag form opens from the page `⋯`.

Run the Step 2 command. Expected: PASS.

- [ ] **Step 4: Neighbours**

```bash
for s in workspaces/watchlist/watchlist.memory workspaces/watchlist/add-tickers-form workspaces/workspace-consistency ui/async-coverage ui/scss-rules; do
  node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include "src/app/$s.spec.ts" || break
done
```

Expected: PASS each. `workspace-consistency` D30 (a freshness marker on every page that fetches) is met
by the table's `sb-async` `[stale]=` binding; if it flags `watchlist.ts`, keep that binding and say so.
`FIELD_GATE_CONSUMERS` lists `watchlist/watchlist.ts`: its bar must still hold one wrapped control.

- [ ] **Step 5: Three widths**

```bash
node frontend/scripts/layout-audit.mjs --only /watchlist --widths 390,768,1024,1440 --measure primary-top
```

Expected: exit 0. At 390 the filter bar is one row (tags then search, wrapping inside the bar, never a
sideways page scroll); open the `⋯` at 390: its first line is the as-of mark, then Add tag….

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/workspaces/watchlist/
git commit -m "feat(watchlist): tag and search on the filter bar, Add tag in the page menu (v278 §2.5)"
```

### Task V278-24: Symbol detail on the instrument layout

**Model:** sonnet — the third consumer of the instrument layout, without the ladder; it adds two small pure functions and one route provider, and rewrites the page's position tests.

**Files:**
- Modify: `frontend/src/app/workspaces/watchlist/ticker-detail.ts`, `frontend/src/app/workspaces/watchlist/ticker-detail.component.scss`, `frontend/src/app/workspaces/watchlist/ticker-detail.spec.ts`
- Modify: `frontend/src/app/workspaces/watchlist/ticker-detail.routes.ts`, `frontend/src/app/workspaces/watchlist/ticker-detail.memory.spec.ts` (outside the ledger row: the identity row needs the symbol's `Ticker`, which only `WatchlistStore` serves; report it)

**Interfaces:**
- Consumes: `sb-instrument-layout` slots `[instrument-identity]`, `[instrument-chart]`, `[instrument-facts]` (V278-14; `[instrument-ladder]`, `[instrument-lead]`, `[instrument-tabs]` left unfilled, so `.slot:empty` hides them and the layout draws no tabs row); `[page-back]` and the back-link markup (V278-16); `OverflowMenu` (V278-3); `[page-secondary]` child attribute `wide` (V278-4); `WatchlistStore` (`rows`, `empty`, `load`), `Ticker`, `TickerSignal` (`api/models.ts`); `HELD_STATUSES` (`ui/position-format.ts`); `MarketValue` (`ui/market-value.ts`); `num`, `pct`, `date`, `dateTime`, `ABSENT` (`ui/format.ts`); `TradesStore.pagination()` (`PageSpec.total`); v277 A12 (`sb-chart-toolbar` at this call site).
- Produces (local to the page):
  - `export interface SymbolFacts { open: number; closed: number; plans: number; lastPlanAt: string | null }`
  - `export function symbolFacts(rows: readonly TradeRow[]): SymbolFacts` — distinct trade ids per bucket (a scaled-out position arrives as one row per leg); `open` = `ACTIVE`/`PARTIAL` (`HELD_STATUSES`) or a legacy `open`; `plans` = `PENDING`; `closed` = `CLOSED`, case-insensitive; `CANCELLED` and any other status count nowhere; `lastPlanAt` = the newest non-null `created_at` over all rows (an alert always creates a plan), else `null`.
  - `export function signalText(signal: TickerSignal): string` — `active`: `In position` then ` · <strategy>` when set; `pending`: `Setup <score>` then ` · <horizon>`, ` · <strategy>` when set (score `—` when null); `none`: `No setup`.
  - `export const NOT_WATCHED = 'Not on the watchlist'`.
  - `ticker-detail.routes.ts` provides `WatchlistStore` and calls its `load()` from the route resolver without awaiting it.

Spec §2.5: identity row (symbol, company, price with age, 1D/1W/1M, next earnings, signals), then the
chart (8) beside a facts column (4) with the symbol's open and closed trade counts, its open plans and
its last alert, then "Trades on <symbol>" (wide); the same instrument layout as §2.3 without the ladder.
Index Handoff 6: no API field carries open plans or the last alert, so the facts count `PENDING` rows
among the trades already loaded and print the newest `created_at` as **Last plan**. The counts come from
at most `TICKER_TRADES_CAP` rows: when `total` exceeds it, the facts column says so
(`Counted from the latest 25 of N trades.`), which keeps the cap honest; "Open in Trades →" stays the
way to all of them. Today's `openCount` (status `open`) and `closedCount` (everything else, `PENDING`
included) disagree with the API's statuses; `symbolFacts` replaces both, and the report says so. The
page is read-only: the back link to Watchlist, the page `⋯` with no row (drawn on a phone only, for the
as-of line), no visible button. A symbol not on the watchlist (removed, but with trades) shows its symbol
and `Not on the watchlist` once the watchlist has loaded; nothing else in the row. Phone order comes
from the layout: identity, chart (300px), facts, then the trades panel.

- [ ] **Step 1: Gate**

```bash
git grep -n "selector: 'sb-instrument-layout'" frontend/src/app/ui/instrument-layout.ts    # V278-14: non-empty
git grep -n "page-back" frontend/src/app/ui/page.ts                                       # V278-16: non-empty
git grep -ln "sb-chart-toolbar" frontend/src/app/workspaces/watchlist/ticker-detail.ts     # A12: the file
git grep -n "export const HELD_STATUSES" frontend/src/app/ui/position-format.ts           # exists
```

Read `ticker-detail.ts`, its spec and memory spec as left by v277 R3 (the title assertions may have
moved to the bar's `<h1>`, A1; keep R3's form for those).

- [ ] **Step 2: Rewrite `ticker-detail.spec.ts` (failing)**

Imports: add `Ticker`, `TickerSignal` to the models import, `WatchlistStore`, `LiveValuesStore`,
`FakeLiveValues` (as `watchlist.spec.ts` imports them), `dateTime` from `../../ui/format`, and
`NOT_WATCHED`, `signalText`, `symbolFacts` from `./ticker-detail`. Every `TestBed` provider list in the
file gains `WatchlistStore` and `{ provide: LiveValuesStore, useClass: FakeLiveValues }`.
`mountDetail(symbol = 'NVDA', quote: Partial<Ticker> | null = {}, total = 2)` patches the
`WatchlistStore` before the first `detectChanges` with `loaded: true` and `tickers` = `quote === null ? [] : [quoteFor(symbol, quote)]`,
and passes `total` into the trades collection. Add:

```ts
function quoteFor(symbol: string, over: Partial<Ticker>): Ticker {
  return {
    symbol, company_name: 'NVIDIA Corp', open_trades: 1, closed_trades: 1,
    next_earnings_date: '2026-11-19', next_earnings_datetime: null,
    price: 120.5, as_of: '2026-12-18', change_1d_pct: 1.2, change_1w_pct: -0.8, change_1m_pct: 4.1, spark: [],
    signal: { state: 'pending', score: 78, horizon: '6w', strategy: 'RSI' },
    ...over,
  } as Ticker;
}

describe('symbolFacts (v278 §2.5)', () => {
  it('counts distinct trades per state and finds the newest plan', () => {
    const rows = [
      row({ id: 'a', status: 'ACTIVE', created_at: '2026-12-01T14:00:00Z' }),
      row({ id: 'b', status: 'PARTIAL', leg_index: 0, leg_total: 2 }),
      row({ id: 'b', status: 'PARTIAL', leg_index: 1, leg_total: 2 }),
      row({ id: 'c', status: 'PENDING', created_at: '2026-12-19T15:30:00Z' }),
      row({ id: 'd', status: 'CLOSED', created_at: '2026-11-03T15:00:00Z' }),
      row({ id: 'e', status: 'CANCELLED' }),
      row({ id: 'f', status: 'open' }),
    ];
    expect(symbolFacts(rows)).toEqual({ open: 3, closed: 1, plans: 1, lastPlanAt: '2026-12-19T15:30:00Z' });
  });

  it('is all zero with no last plan for no rows', () => {
    expect(symbolFacts([])).toEqual({ open: 0, closed: 0, plans: 0, lastPlanAt: null });
  });
});

describe('signalText (v278 §2.5)', () => {
  it.each<[TickerSignal, string]>([
    [{ state: 'active', score: 78, horizon: '6w', strategy: 'RSI' }, 'In position · RSI'],
    [{ state: 'pending', score: 78, horizon: '6w', strategy: 'RSI' }, 'Setup 78 · 6w · RSI'],
    [{ state: 'pending', score: null, horizon: null, strategy: null }, 'Setup —'],
    [{ state: 'none', score: null, horizon: null, strategy: null }, 'No setup'],
  ])('%j reads %s', (signal, text) => {
    expect(signalText(signal)).toBe(text);
  });
});
```

In `describe('TickerDetail on sb-page …')` replace "has no scope bar and no in-page back link…" and
"puts the counts at the header right, the chart primary and the trades panel secondary" with:

```ts
const layout = (page: HTMLElement) => page.querySelector('sb-page [page-primary] sb-instrument-layout')!;

it('reads the identity row: symbol, company, price with age, 1D/1W/1M, earnings, signal (§2.5)', () => {
  const identity = layout(el(mountDetail())).querySelector('[instrument-identity]')!;
  expect(identity.querySelector('.ticker')!.textContent!.trim()).toBe('NVDA');
  expect(identity.querySelector('.company')!.textContent!.trim()).toBe('NVIDIA Corp');
  expect(identity.querySelector('sb-market-value .num')!.textContent!.trim()).toBe('120.50');
  const text = identity.textContent!.replace(/\s+/g, ' ');
  for (const part of ['1D', '1W', '1M', 'Next earnings', 'Setup 78 · 6w · RSI']) expect(text).toContain(part);
  expect(identity.querySelector('[role="heading"], h1, h2')).toBeNull();
});

it('draws no ladder, no lead card and no tabs: chart and facts only', () => {
  const root = layout(el(mountDetail()));
  expect(root.querySelector('[instrument-ladder], [instrument-lead], [instrument-tabs]')).toBeNull();
  expect([...root.querySelector('[instrument-chart]')!.children].map((n) => n.tagName.toLowerCase()))
    .toEqual(['sb-chart-toolbar', 'sb-chart-container']);
});

it('lists open, closed, open plans and the last plan in the facts column', () => {
  const facts = layout(el(mountDetail())).querySelector('[instrument-facts]')!;
  expect([...facts.querySelectorAll('dt')].map((d) => d.textContent!.trim())).toEqual(['Open', 'Closed', 'Open plans', 'Last plan']);
  expect([...facts.querySelectorAll('dd')].map((d) => d.textContent!.trim()).slice(0, 3)).toEqual(['1', '1', '0']);
  expect(facts.querySelector('p.facts-foot')).toBeNull();
});

it('says the counts come from the latest 25 when the symbol has more', () => {
  const facts = layout(el(mountDetail('NVDA', {}, 40))).querySelector('[instrument-facts]')!;
  expect(facts.querySelector('p.facts-foot')!.textContent!.trim()).toBe('Counted from the latest 25 of 40 trades.');
});

it('names a symbol that is no longer watched, once the watchlist has loaded', () => {
  const identity = layout(el(mountDetail('NVDA', null))).querySelector('[instrument-identity]')!;
  expect(identity.querySelector('.ticker')!.textContent!.trim()).toBe('NVDA');
  expect(identity.querySelector('.identity-note')!.textContent!.trim()).toBe(NOT_WATCHED);
  expect(identity.querySelector('sb-market-value')).toBeNull();
});

it('goes back to the Watchlist and keeps a read-only toolbar', () => {
  const page = el(mountDetail());
  const back = page.querySelector<HTMLAnchorElement>('sb-page .back [page-back]')!;
  expect(back.getAttribute('href')).toBe('/watchlist');
  expect(back.getAttribute('aria-label')).toBe('Back to Watchlist');
  const actions = page.querySelector('sb-page [page-actions]')!;
  expect(actions.querySelectorAll('button:not(sb-overflow-menu button)')).toHaveLength(0);
  expect(actions.querySelector('sb-overflow-menu')).not.toBeNull();
  expect(actions.textContent).not.toContain('open ·');
});

it('puts "Trades on NVDA" in the secondary row, full width', () => {
  const secondary = el(mountDetail()).querySelectorAll('sb-page [page-secondary]');
  expect(secondary).toHaveLength(1);
  expect(secondary[0].hasAttribute('wide')).toBe(true);
  expect(secondary[0].getAttribute('heading')).toBe('Trades on NVDA');
  expect(secondary[0].querySelector('a.all-link')!.getAttribute('href')).toBe('/trades?ticker=NVDA');
});

it('fills the chart slot: toolbar on top, the frame takes the rest', () => {
  const css = componentCss('app/workspaces/watchlist/ticker-detail.ts');
  expect(css).toMatch(/\.chart-fill \{[^}]*display: flex;[^}]*flex-direction: column;[^}]*height: 100%;/);
  expect(css).toMatch(/\.chart-fill ::ng-deep sb-chart-container > \.frame \{[^}]*flex: 1 1 0;[^}]*min-height: 0;/);
});
```

In the chart cases, `[page-primary] > sb-chart-toolbar` becomes `[instrument-chart] > sb-chart-toolbar`,
and the two-element `[page-primary]` order check becomes the `[instrument-chart]` one above. The
`.trades-panel { grid-column: 1 / -1 }` pin, if any, goes with the rule (Step 3). Keep the 14px body
step case and the phone and row-motion describes.

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/watchlist/ticker-detail.spec.ts`
Expected: FAIL — `symbolFacts`, `signalText`, `NOT_WATCHED` not exported; no `sb-instrument-layout`.

- [ ] **Step 3: Implement**

`ticker-detail.routes.ts`: `providers: [TradesStore, ChartStore, WatchlistStore]`; in the resolver,
before `return store.resolve();`, `inject(WatchlistStore).load();` with a one-line comment: the
identity row's quote, not awaited, so the page never waits on the watchlist.

`ticker-detail.ts`:
- Export `SymbolFacts`, `symbolFacts`, `signalText`, `NOT_WATCHED` (Interfaces). `symbolFacts` builds one
  `Set<string>` of ids per bucket from a `Record<string, keyof bucket>` status table (keeps it under
  complexity 15) and reduces `created_at` by string comparison (ISO-8601 UTC sorts as text).
- Inject `protected readonly watchlist = inject(WatchlistStore)`;
  `protected readonly quote = computed(() => this.watchlist.rows().find((t) => t.symbol === this.symbol()) ?? null)`;
  `protected readonly facts = computed(() => symbolFacts(this.trades.rows()))`;
  `protected readonly capNote = computed(() => { const total = this.trades.pagination()?.total ?? 0; return total > TICKER_TRADES_CAP ? `Counted from the latest ${TICKER_TRADES_CAP} of ${total} trades.` : null; })`;
  `protected readonly noRows: readonly OverflowItem[] = []`. Delete `openCount` and `closedCount`.
  Bind what the template calls as fields, the file's `fmtPct = pct` pattern: `absent = ABSENT`,
  `notWatched = NOT_WATCHED`, `num`, `pct`, `date`, `dateTime`, `signalText`.
- `imports`: add `InstrumentLayout`, `OverflowMenu`, `MarketValue`, `Icon`.
- Template inside `<sb-page>` (the heading binding as R3 left it):
  - `<a page-back class="back-link sb-hit" routerLink="/watchlist" aria-label="Back to Watchlist"><sb-icon name="collapse" /><span class="back-label">Watchlist</span></a>`
  - `<div page-actions class="page-actions"><sb-overflow-menu [asOf]="true" [items]="noRows" /></div>`
  - `<div page-primary><sb-instrument-layout>`:
    `<div instrument-identity class="identity">`: `<span class="ticker">{{ symbol() }}</span>`, then
    `@if (quote(); as t) {` company (`span.company`, only when set); the price as
    `<sb-market-value [asOf]="t.price_as_of ?? null" [refreshing]="t.price_refreshing ?? false" [error]="t.price_error ?? null"><span class="num">{{ num(t.price) }}</span></sb-market-value>`;
    `<span class="changes">1D {{ pct(t.change_1d_pct) }} · 1W {{ pct(t.change_1w_pct) }} · 1M {{ pct(t.change_1m_pct) }}</span>`;
    `<span class="earnings">Next earnings {{ t.next_earnings_date ? date(t.next_earnings_date) : absent }}</span>`;
    `<span class="signal">{{ signalText(t.signal) }}</span>`
    `} @else if (!watchlist.empty()) { <span class="identity-note">{{ notWatched }}</span> }` `</div>`;
    `<div instrument-chart class="chart-fill">` the existing `sb-chart-toolbar` and `sb-chart-container`
    (drop `[height]="380"`: the slot sizes it) `</div>`;
    `<div instrument-facts class="facts"><dl class="symbol-facts">` dt/dd pairs Open, Closed, Open
    plans (`facts().open`, `.closed`, `.plans`), Last plan (`facts().lastPlanAt ? dateTime(facts().lastPlanAt) : absent`)
    `</dl>@if (capNote(); as note) { <p class="facts-foot">{{ note }}</p> }</div>`
    `</sb-instrument-layout></div>`.
  - `sb-chart-fullscreen` unchanged; the trades `sb-panel` gains the `wide` attribute, otherwise unchanged.
- Rewrite the class doc comment's "On sb-page since v195" paragraph: since v278 §2.5 the page is the
  instrument layout without a ladder (identity, chart 8 beside facts 4) with the trades panel wide
  under it; the counts come from the capped rows, and the identity row from the watchlist row.

`ticker-detail.component.scss`: delete `.trades-panel` and `.counts`; add
`.identity { display: flex; flex-wrap: wrap; align-items: baseline; gap: var(--space-6) var(--space-12); }`,
`.ticker { font-family: var(--font-mono); font-weight: 600; }`, `.company, .earnings, .identity-note { color: var(--text-secondary); }`,
`.chart-fill { display: flex; flex-direction: column; height: 100%; min-height: 0; }`,
`.chart-fill sb-chart-container { display: flex; flex-direction: column; flex: 1 1 0; min-height: 0; }`,
`.chart-fill ::ng-deep sb-chart-container > .frame { flex: 1 1 0; min-height: 0; }`,
`.symbol-facts { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: var(--space-4) var(--space-12); }`,
`.symbol-facts dd { margin: 0; font-variant-numeric: tabular-nums; }`, and the `.facts-foot` rule copied
from `trades/trade-detail.component.scss` (V278-17).

`ticker-detail.memory.spec.ts`: add `WatchlistStore` to the route providers it replays and flush the
`/api/v1/watchlist/tickers` request with `{ tickers: [] }` where it flushes the trades.

Run the Step 2 command, then `--include src/app/workspaces/watchlist/ticker-detail.memory.spec.ts`.
Expected: PASS both.

- [ ] **Step 4: Neighbours and three widths**

```bash
for s in ui/instrument-layout ui/headings ui/async-coverage workspaces/workspace-consistency; do
  node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include "src/app/$s.spec.ts" || break
done
node frontend/scripts/layout-audit.mjs --only /watchlist/:symbol --widths 390,768,1024,1440 --measure primary-top --open fullscreen
```

Expected: PASS each; the audit exits 0 (the fullscreen probe on `/watchlist/:symbol` still finds
`sb-chart-toolbar button.fullscreen`). At 1440 the chart spans 8 columns beside the facts; at 768 one
column with the facts under the chart; at 390 identity, a 300px chart, facts, then the trades.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/workspaces/watchlist/
git commit -m "feat(watchlist): symbol detail on the instrument layout with identity row and facts (v278 §2.5)"
```

### Task V278-25: Release-1 docs: ui-design frame, budget, one-button rule; AGENTS.md; guide chapters

**Model:** haiku — writes decided text into two docs and adds two static template checks to an existing spec file, with every value given here or read from a named constant.

**Files:**
- Modify: `docs/claude/ui-design.md`, `AGENTS.md`
- Modify: `frontend/src/app/workspaces/workspace-consistency.spec.ts`
- Modify: the guide chapters `python scripts/dev/guide_sources.py` names, if any (none expected: no chapter lists a frontend page among its `sources:`)

**Interfaces:**
- Consumes: `PRIMARY_TOP_BUDGET`, `PHONE_PRIMARY_TOP_FRACTION`, `FULL_WIDTHS` (`frontend/scripts/layout-audit-lib.mjs`, V278-2); the `.superpowers/sdd/progress.md` section `v278 release-1 spec inventory` (V278-1); the helpers `templateOf`, `tags`, `hasAttr`, `actionRanges`, `slotCount`, `routeSource`, `PAGE_ROUTES` already in `workspace-consistency.spec.ts`.
- Produces: `docs/claude/ui-design.md` § `Page frame (v278)`; in `workspace-consistency.spec.ts`: `const ONE_BUTTON_PAGES` (the seven release-1 routes) and `function visibleButtons(source: string): number`. V278-34 extends `ONE_BUTTON_PAGES` to every route.

Spec §4: `docs/claude/ui-design.md` gains §1's frame, the budget and the one-visible-button rule in
release 1; guide chapters that describe a page's layout are updated in the release that changes it.
CLAUDE.md: a change to `docs/claude/` ships its condensed `AGENTS.md` mirror in the same commit. This
task also closes the release-1 inventory: every spec V278-1 listed as pinning an old position was
rewritten or deleted by the task that owns it (V278-4 … V278-24, the `b` tasks included).

- [ ] **Step 1: Gate — every release-1 page task is on the branch**

```bash
git grep -n "export const PRIMARY_TOP_BUDGET" frontend/scripts/layout-audit-lib.mjs            # V278-2
git ls-files frontend/src/app/workspaces/dashboard/panels/trading-performance.ts               # V278-11: empty
git grep -n "export function summaryText" frontend/src/app/workspaces/trades/analytics-link.ts  # V278-13
git ls-files frontend/src/app/workspaces/trades/outcome-strip.ts                               # V278-17b: empty
git grep -n "PLAN_TABS" frontend/src/app/workspaces/plans/plan-detail.ts                       # V278-18
git grep -n "ANALYTICS_PRIMARY_TABS" frontend/src/app/workspaces/analytics/analytics.ts         # V278-19b
git grep -n "WATCHLIST_PAGE_MENU" frontend/src/app/workspaces/watchlist/watchlist.ts            # V278-23b
git grep -n "export function symbolFacts" frontend/src/app/workspaces/watchlist/ticker-detail.ts # V278-24
```

Any result other than the comment says stops the task `BLOCKED:` with the output. Then read the budget
values: `git grep -n -A 3 "export const PRIMARY_TOP_BUDGET" frontend/scripts/layout-audit-lib.mjs`.

- [ ] **Step 2: Close the release-1 inventory**

```bash
grep -n "v278 release-1 spec inventory" -A 40 .superpowers/sdd/progress.md
git diff --name-only "$(git merge-base main HEAD)"..HEAD -- 'frontend/src/**/*.spec.ts'
```

Every spec file in the inventory must appear in the diff (modified or deleted). One that does not stops
the task `BLOCKED:` naming it and the task whose page it pins. When all are covered, append under the
inventory heading: `- closed by V278-25 on <date>: every entry rewritten or deleted.`

- [ ] **Step 3: Pin the frame in `workspace-consistency.spec.ts` (failing first)**

In `describe('every route is an sb-page …')`, the slot loop of "fills each slot with one element…"
becomes `for (const slot of ['page-toolbar', 'page-back', 'page-actions', 'page-scope', 'page-kpis'])`.
Rename `describe('destructive actions live in the header (v195 Phase 4, §5.2)')` to
`describe('destructive actions live in the page toolbar (v195, v278 §1.1)')`; its cases are unchanged.
After it add:

```ts
/** v278 §1.1: the release-1 pages hold at most one button of their own in
 *  [page-actions]; every other page action is a row of the page ⋯
 *  (sb-overflow-menu, whose buttons live in its own template). V278-34
 *  extends the list to every route; Risk keeps its killswitch exception. */
const ONE_BUTTON_PAGES = [
  'dashboard/dashboard.ts', 'trades/trades.ts', 'trades/trade-detail.ts', 'plans/plan-detail.ts',
  'analytics/analytics.ts', 'watchlist/watchlist.ts', 'watchlist/ticker-detail.ts',
] as const;

/** Opening <button> tags inside the source's [page-actions] elements. */
function visibleButtons(source: string): number {
  const list = tags(templateOf(source));
  const ranges = actionRanges(list);
  return list
    .filter((tag) => !tag.close && tag.name === 'button')
    .filter((tag) => ranges.some(([open, close]) => tag.index > open && tag.index < close))
    .length;
}

describe('one visible button per page (v278 §1.1)', () => {
  it.each(ONE_BUTTON_PAGES)('%s holds at most one button in [page-actions]', (path) => {
    expect(visibleButtons(routeSource(path))).toBeLessThanOrEqual(1);
  });

  it('lists only real routes', () => {
    for (const path of ONE_BUTTON_PAGES) expect(PAGE_ROUTES as readonly string[]).toContain(path);
  });

  it('counts buttons inside the actions element only', () => {
    const two = 'template: `<div page-actions><button sb-button>a</button><span><button sb-button>b</button></span></div>`';
    const one = 'template: `<div page-actions><button sb-button>a</button><sb-overflow-menu [items]="m" /></div><button sb-button>c</button>`';
    expect(visibleButtons(two)).toBe(2);
    expect(visibleButtons(one)).toBe(1);
  });
});
```

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/workspace-consistency.spec.ts`
Expected: PASS when every release-1 page already follows the rule (the helper is new, so the first run
proves the pages, not the helper). A page that fails is not edited here: stop `BLOCKED:` naming it, its
button count and the task that recomposed it.

- [ ] **Step 4: Write § Page frame (v278) into `docs/claude/ui-design.md`**

Insert before `## UI tasks (v199)`, with `<plain>`, `<figures>`, `<dashboard>` the values read in Step 1:

```markdown
## Page frame (v278)

Every route is an `sb-page` (`ui/page.ts`) in five rows, top to bottom, each
drawn only when filled (`.slot:empty`). No page reorders them for a phone.

| Row | Slot | Holds |
|---|---|---|
| Toolbar (40px) | `[page-back]`, `[page-toolbar]`, `[page-actions]` | back link; section tabs, then the page's view switch; read-outs, the one visible button, the page `⋯` |
| Filters (40px) | `[page-scope]` | `sb-filter-bar`: primary filters, "More filters (n)", the active-chip line |
| Figures (72px) | `[page-kpis]` | `sb-stat-strip` in `figures` mode: at most 6 from 1024, two rows of three on a tablet, at most 4 (2×2) below 640 by each figure's `phone` flag; the first may be the `hero` |
| Primary | `[page-primary]` | the page's main block, 12 columns |
| Secondary | `[page-secondary]` | panels 6 + 6 from 1024; `wide` spans 12 |

- **One visible button.** The toolbar shows the page's most frequent action;
  every other action is a row of the page `⋯` (`sb-overflow-menu`). A
  destructive action is never the visible one (the Risk killswitch is the one
  exception); bulk close and clear are menu rows only, never swipe, long-press
  or hover. Confirms and hold-to-confirm stay as they are.
- **The `⋯`.** 44px on touch; named "More actions for <owner>" (a panel) or
  "More page actions"; the WAI-ARIA menu button keys (arrows, Home, End,
  Escape back to the trigger). Not drawn without a row, except the page menu
  on a phone, whose first line is the as-of mark.
- **Budget.** At 1440×900 the top of `[page-primary]`'s first child is at most
  <plain>px without a figure row, <figures>px with one and <dashboard>px on the
  Dashboard (`PRIMARY_TOP_BUDGET`, derived from the measured bar and tape); at
  390×844 within the first 60% of the viewport.
  `node frontend/scripts/layout-audit.mjs --measure primary-top` judges every
  route; one over budget fails the audit and is fixed, never allow-listed.
- **Grid.** From 1024 twelve columns, gutter `--section-gap` (`.sb-grid-12`,
  `.sb-span-4|6|8|12`); from 1920 the grid grows, prose (`.sb-prose`, 72ch)
  does not; 640–1023 one column except figure rows and named pairs.
- **Split pane** from 1280, 480px wide; a drawer below, a bottom sheet below
  640; the list keeps its 720px floor.
- **Phones.** The toolbar takes two rows rather than a sideways scroll: row 1
  the back link, the visible button as an icon button named by its label, the
  `⋯`; row 2 the tabs or view switch, scrolling inside their row with an edge
  fade.
- **Detail pages** use `sb-instrument-layout`: identity, ladder, chart 8 beside
  facts 4, tabs under the chart; symbol detail has no ladder.
- **Viewers.** A control a viewer cannot use is not rendered (`*sbIfAdmin`, or
  `@if (session.isAdmin())` when there is an else); read-only views stay; the
  server stays the guard.
- **URLs.** Query parameters stay the source of truth; an old `?tab=`,
  `status`, `outcome` or `direction` value keeps its meaning.

Pinned by `ui/page.spec.ts`, `ui/overflow-menu.spec.ts`, `ui/stat-strip.spec.ts`,
`ui/instrument-layout.spec.ts`, `ui/split-host.spec.ts` and
`workspaces/workspace-consistency.spec.ts` (one element per slot, one visible
button).
```

In the checklist's audit bullet, after the sentence ending "…on routed fixtures; run it at 390, 768,
1023, 1024, 1440 and 1920 for a change to any of these.", add: "`--only <route path>` audits one route
and its tabs; `--measure primary-top,chrome` adds the v278 budget and prints the measured bar and tape."

- [ ] **Step 5: Mirror into `AGENTS.md`**

In the `ui-design.md` bullet (around `AGENTS.md:217`), after "phone tables `compact`." insert:
"Pages follow the v278 frame: toolbar, filters, figures (≤ 6, ≤ 4 on a phone), primary, secondary; one
visible button, the rest in the page `⋯`; the primary block starts within the budget
(`layout-audit.mjs --measure primary-top`)."

```bash
python scripts/dev/sync_codex.py
python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py
```

Expected: the sync reports no change to skills or agents (none quotes the changed text); the mirror
test passes, `0 failed`.

- [ ] **Step 6: Guide chapters**

```bash
python scripts/dev/guide_sources.py "$(git merge-base main HEAD)"..HEAD
```

Expected: exit 0. For each chapter named, update the sentence that describes the page's layout and bump
its `reviewed_for`; with none named, record `guide: no reader-visible change` in the task report and as
one line under the inventory in `.superpowers/sdd/progress.md`, for the release-1 close-out commit.

- [ ] **Step 7: Commit**

```bash
git add docs/claude/ui-design.md AGENTS.md frontend/src/app/workspaces/workspace-consistency.spec.ts
git add docs/guide/ 2>/dev/null || true
git commit -m "docs(v278): ui-design page frame, budget and one-button rule; consistency pins (release 1)"
```

`.superpowers/sdd/progress.md` is not committed (the SDD ledger lives outside the commit).

### Task V278-26: Release-1 check: audit with budget, after screenshots, partner review

**Model:** sonnet — runs the release gate across every route, width, theme and session and judges each finding against the owning task; the only code change is one audit route and its test.

**Files:**
- Modify: `frontend/scripts/layout-audit-lib.mjs` (`ROUTES` gains `/plans/:plan?tab=path`; index Handoff, controller part 5), `frontend/scripts/layout-audit-lib.test.mjs` (the route count and list)
- Modify: `frontend/scripts/layout-audit.allow.json` only for a canvas, third-party chart or browser-native finding, with reason and date
- Output (git-ignored): `logs/v252-shots/v278-after/`, `logs/v252-shots/compare-v278-before-v278-after.md`, `logs/v252-shots/review/index.html`; results in the task report and `.superpowers/sdd/progress.md`

**Interfaces:**
- Consumes: V278-1 (`v278-before` shots, HAR files, the screenshot plan's detail routes); V278-2 (`FULL_WIDTHS` default, `--only`, `--measure primary-top,chrome`, `PRIMARY_TOP_BUDGET`, `PRUNE_WIDTHS`); V278-25 (the inventory closed, § Page frame); v277 A5 (bar and tape, measured by `--measure chrome`) and A17 (`--theme` takes the v277 theme names); `ui_screenshot_diff.py` `capture --label … --replay-har|--record-har [--only ROUTE]`, `compare` and `review --before … --after …`.
- Produces: `ROUTES` with 40 entries; the release-1 verdict (audit exit codes per theme and session, the `chrome` line, the compare table, the review page path) for the controller, who asks the partner before release 1 merges.

Spec §4: release 1 merges only when the audit exits 0 at 390, 768, 1023, 1024, 1280, 1440 and 1920 in
both themes with `--open detail,dialog,fullscreen` and measures §1.1's budget per route (a route over
budget fails), `ui_screenshot_diff.py` captures every route before and after, and the partner sees
Dashboard, Trades, trade detail and Analytics before deploy. `ui-design.md`: an audit finding is fixed,
not allowed; only canvas or third-party chart internals and browser-native parts go in the allow-list.
So this task fixes nothing in page code: a finding on a page goes back to the task that owns it.

Owners, for the report:

| Route | Owning tasks |
|---|---|
| `/dashboard` | V278-8, V278-8b, V278-9, V278-10, V278-11 |
| `/trades` | V278-12, V278-12b, V278-13 |
| `/trades/:id` and its tabs | V278-15, V278-16, V278-17, V278-17b |
| `/plans/:plan` and `?tab=path` | V278-18 |
| `/insights/analytics` and its tabs | V278-19, V278-19b, V278-20, V278-21, V278-22 |
| `/watchlist` | V278-23, V278-23b |
| `/watchlist/:symbol` | V278-24 |
| any route, toolbar / figures / grid / split pane | V278-4, V278-5, V278-6, V278-7 (menu: V278-3) |
| a release-2 route (Calendar, Risk, System, Versions, Research, Reports, Guide, Credit, `/ui`) | none in release 1: a question for the controller |

- [ ] **Step 1: Gate — release 1 is complete**

```bash
git grep -n "## Page frame (v278)" docs/claude/ui-design.md                     # V278-25: non-empty
grep -n "closed by V278-25" .superpowers/sdd/progress.md                         # V278-25: non-empty
git grep -n "export const FULL_WIDTHS" frontend/scripts/layout-audit-lib.mjs     # V278-2: seven widths
git grep -n "export const THEMES" frontend/scripts/layout-audit-lib.mjs          # A17: the v277 theme names
for id in 1 2 3 4 5 6 7 8 8b 9 10 11 12 12b 13 14 15 16 17 17b 18 19 19b 20 21 22 23 23b 24 25; do
  grep -qw "V278-$id" .superpowers/sdd/progress.md || echo "missing V278-$id"
done
```

Expected: the four greps print a line each and the loop prints nothing. A `missing` line stops the task
`BLOCKED:` with the list. Use the two theme names `THEMES` holds wherever this task says `<theme>`.

- [ ] **Step 2: Add `/plans/:plan?tab=path` to the audit (test first)**

In `layout-audit-lib.test.mjs`, the test `'ROUTES visits every destination, section and tab once, on the
v202 paths only (39)'` becomes `(40)` with `assert.equal(ROUTES.length, 40);`, and its second route list
gains `'/plans/:plan?tab=path'` after `'/plans/:plan'`. Add:

```js
test('ROUTES visits plan detail on both tabs (v278 §2.3)', () => {
  const plans = ROUTES.map(routeOf).filter((route) => route.startsWith('/plans/'));
  assert.deepEqual(plans, ['/plans/:plan', '/plans/:plan?tab=path']);
  assert.equal(resolveRoute('/plans/:plan?tab=path', { plan: 'p1' }), '/plans/p1?tab=path');
});
```

Run: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: FAIL — 39 routes, no `?tab=path` entry.

In `layout-audit-lib.mjs` `ROUTES`, change `'/plans/:plan',` to `'/plans/:plan', '/plans/:plan?tab=path',`.
If `resolveRoute` takes the ids under another key shape, follow the existing `/plans/:plan` case in the
same file and adjust the new assertion to it.

Run: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: PASS, 0 failed.

- [ ] **Step 3: The audit, both themes, every width, with the budget**

Local instance up and signed in as in V278-1 Step 5 (`.env` credentials, never printed). Each run is
long (40 routes × 7 widths); run them one at a time, in the background if needed, and keep each
`audit.json`:

```bash
for theme in <theme 1> <theme 2>; do
  node frontend/scripts/layout-audit.mjs --base http://localhost:1234 --theme "$theme" \
    --open detail,dialog,fullscreen --measure primary-top,chrome || echo "exit $? ($theme)"
done
node frontend/scripts/layout-audit.mjs --base http://localhost:1234 --theme "<theme 1>" --session viewer --measure primary-top
node frontend/scripts/layout-audit.mjs --base http://localhost:1234 --theme "<theme 1>" --session anonymous
```

Expected: every run exits 0. The first run prints the `chrome @1440: bar …px, tape …px -> budget …, in
force …` line: if the derived budget differs from `PRIMARY_TOP_BUDGET`, v277's chrome moved after
V278-2; stop `BLOCKED:` with that line (re-deriving it is V278-2's step, not this task's).

For each finding, decide in this order and record it in the report:
1. On a release-1 route (table above): **not fixed here.** Stop `BLOCKED:` with route, width, theme,
   check, selector and the owning task, so the controller re-opens that task.
2. `primary-top` on a release-2 route: not allow-listed (the rule above). Stop `BLOCKED:` with route,
   width, measured top and budget, asking whether to pull that page's release-2 task (V278-28 … V278-33)
   into release 1 or to ship release 1 with the route over budget until release 2.
3. Inside a canvas, a third-party chart or a browser-native part: one allow-list entry, `route`,
   `width`, `check`, `selector` exactly as printed, `reason`, `date` (today), then re-run that route
   with `--only`.
4. Any other finding on a release-2 route: `BLOCKED:` as in 2.

Entries the run prints as `STALE` are removed with one more run at the prune widths:
`node frontend/scripts/layout-audit.mjs --base http://localhost:1234 --theme "<theme 1>" --widths 390,768,1440 --prune`
(every route, no `--only`).

- [ ] **Step 4: `v278-after` screenshots and the review page**

```bash
python scripts/dev/ui_screenshot_diff.py capture --label v278-after --replay-har
python scripts/dev/ui_screenshot_diff.py compare --before v278-before --after v278-after
python scripts/dev/ui_screenshot_diff.py review --before v278-before --after v278-after
```

Expected: capture ends on a `100% …` line and exits 0. A route whose new page asks the API for
something the HAR lacks (symbol detail now also fetches `/api/v1/watchlist/tickers`) aborts `not_found`:
record that route with `capture --label v278-after --record-har --only "<route>"` and re-run the replay
(finished shots are skipped). `compare` exits 1 (the layouts changed on purpose) and writes
`compare-v278-before-v278-after.md`; `review` prints `wrote …/review/index.html`.

Open no more than 4 images yourself. In the report, list the review page's absolute path and, for
Dashboard, Trades, trade detail and Analytics at 390 and 1440, the region names from the compare table.

- [ ] **Step 5: Hand the review to the controller**

Do not ask the partner and do not merge. The report ends with: the audit exit codes per theme and
session, the `chrome` line, allow-list entries added (with reasons), STALE entries pruned, the review
page path, and the release-2 routes over budget if the controller chose to ship with them. Append the
same summary to `.superpowers/sdd/progress.md` under `## v278 release-1 check (<date>)`. The controller
shows the partner the review page (Dashboard, Trades, trade detail, Analytics; spec §4, Risks) and
merges release 1 only on the partner's answer.

- [ ] **Step 6: Commit**

```bash
git add frontend/scripts/layout-audit-lib.mjs frontend/scripts/layout-audit-lib.test.mjs
git add frontend/scripts/layout-audit.allow.json
git commit -m "test(v278): audit visits plan detail's Path tab; release-1 check run"
```

(`git add` of an unchanged allow-list adds nothing.)

