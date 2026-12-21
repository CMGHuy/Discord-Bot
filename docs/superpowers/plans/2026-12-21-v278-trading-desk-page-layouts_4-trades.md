# v278 — Trading desk, page layouts — part 4: Trades state switch and menu, filter bar and summary, the instrument layout

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-21-v278-trading-desk-page-layouts-design.md](../specs/2026-12-21-v278-trading-desk-page-layouts-design.md) (§1.1, §1.3, §1.6, §2.2, §2.3)

Global constraints, the **v277 assumptions** table (gate commands A1–A17), parallelisation and the
task ledger live in the index: [2026-12-21-v278-trading-desk-page-layouts_0-index.md](2026-12-21-v278-trading-desk-page-layouts_0-index.md).
Every task here runs on the plan's worktree branch after V277-17, after v277 release 3 merges, and
after the part-1 tasks it names (V278-3 `sb-overflow-menu`, V278-4 `sb-page` toolbar). Wherever a
step says "as left by v277 R2/R3", read the file on the branch first: those releases had no plan
when this part was written, so their exact text is not quoted here.

Narrow runs used in this part (never `cd frontend`):

- Angular spec: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/<path>.spec.ts`
- Three widths: `node frontend/scripts/layout-audit.mjs --only <route path>` (V278-2 adds `--only`; widths 390, 768, 1440 plus the ones a task names)

# Phase 4 — Trades and the instrument layout

### Task V278-12: Trades state switch and the Outcome / Side filters

**Model:** sonnet — one workspace template and its spec, three URL-writing handlers with old-link tests; no new primitive.

**Files:**
- Modify: `frontend/src/app/workspaces/trades/trades.ts`
- Modify: `frontend/src/app/workspaces/trades/trades.component.scss`
- Modify: `frontend/src/app/workspaces/trades/trades.spec.ts`

**Interfaces:**
- Consumes: `sb-page`'s `[page-toolbar]` slot (`.toolbar > .toolbar-left`) from V278-4; `Segmented` / `SegmentOption` (`ui/segmented.ts`, exists: `value` is a `model`, `.segment.current` marks the lit one); v277 A8 (`sb-filter-chips` deleted).
- Produces (exported from `trades.ts`):
  - `export const TRADE_STATES: readonly SegmentOption[] = [{ value: '', label: 'All' }, { value: 'open', label: 'Open' }, { value: 'PENDING', label: 'Pending' }, { value: 'CLOSED', label: 'Closed' }]`
  - `export const OUTCOME_OPTIONS = [{ value: 'win', label: 'Win' }, { value: 'loss', label: 'Loss' }] as const` and `export const SIDE_OPTIONS = [{ value: 'bullish', label: 'Long' }, { value: 'bearish', label: 'Short' }] as const` (V278-13 moves their fields into More filters)
  - `Trades.onState(value: string | null)`, `onOutcome(value: string | null)`, `onSide(value: string | null)` — each writes only its own parameter (`status`, `outcome`, `direction`) plus the usual `page: null`, through the existing `navigate()`.
  - `TRADES_CONTROLS` without `status`, with `outcome` and `side` (both `inlineFrom: 'md'`) after `ticker`.
  - Deleted: `LaneChip`, `laneChips`, `laneSelected`, `onLaneChip`.

Spec §2.2: the toolbar's left side is the state view switch All / Open / Pending / Closed (the `status`
parameter); Win, Loss, Long and Short become the **Outcome** and **Side** filters, since they combine with
a state rather than replace it. `outcome=win|loss` and `direction=bullish|bearish` keep their meaning,
and choosing a state never clears an outcome or side. Index Handoff 2: All writes `status: null` and
nothing else. `navigate()` is unchanged (`queryParamsHandling: 'merge'`, no `replaceUrl`: filter changes
stay in history, as today). The visible-chip half of the old-link rule lands with the filter bar in V278-13.

- [ ] **Step 1: Gate**

```bash
git grep -n "sb-filter-chips" frontend/src/app                               # A8: empty
git grep -n "toolbar-left" frontend/src/app/ui/page.ts                       # V278-4 landed: non-empty
git grep -n "laneChips\|onLaneChip\|laneSelected" frontend/src/app/workspaces/trades
```

Expected: as commented; the last grep shows what v277 R2 left of the lane (it deleted `sb-filter-chips`,
so the lane may now be an `sb-segmented` of eight options). Whatever it left is replaced below. Read
`trades.ts` and `trades.spec.ts` as left by v277 R2/R3 before editing.

- [ ] **Step 2: Rewrite the lane tests in `trades.spec.ts` (failing)**

Replace the `chip()` helper and the whole `describe('Trades — the promoted status/outcome/direction lane')`
block with the block below; add `OUTCOME_OPTIONS`, `SIDE_OPTIONS`, `TRADE_STATES` to the import from `./trades`.

```ts
const stateSwitch = (f: ComponentFixture<Trades>) =>
  (f.nativeElement as HTMLElement).querySelector<HTMLElement>('sb-page .toolbar-left [page-toolbar] sb-segmented')!;
function stateButton(f: ComponentFixture<Trades>, label: string): HTMLButtonElement {
  const found = [...stateSwitch(f).querySelectorAll<HTMLButtonElement>('.segment')]
    .find((b) => b.textContent!.trim() === label);
  if (!found) throw new Error(`no state labelled "${label}"`);
  return found;
}
const lit = (f: ComponentFixture<Trades>) =>
  [...stateSwitch(f).querySelectorAll('.segment.current')].map((b) => b.textContent!.trim());
function withParams(params: Record<string, string>): ComponentFixture<Trades> {
  const f = render();
  for (const [key, value] of Object.entries(params)) f.componentRef.setInput(key, value);
  f.detectChanges();
  return f;
}
const fieldSelect = (f: ComponentFixture<Trades>, slot: string) =>
  (f.nativeElement as HTMLElement).querySelector(`[slot="${slot}"] select`) as HTMLSelectElement;

describe('Trades — the state switch and the Outcome / Side filters (v278 §2.2)', () => {
  it('draws All, Open, Pending, Closed in the page toolbar, in that order', () => {
    const labels = [...stateSwitch(render()).querySelectorAll('.segment')].map((b) => b.textContent!.trim());
    expect(labels).toEqual(['All', 'Open', 'Pending', 'Closed']);
    expect(TRADE_STATES.map((s) => s.value)).toEqual(['', 'open', 'PENDING', 'CLOSED']);
    expect(stateSwitch(render()).querySelector('[aria-label="Trade state"]')).not.toBeNull();
  });

  it('lights All when no state is chosen', () => {
    expect(lit(render())).toEqual(['All']);
  });

  it.each([
    ['open', 'Open'], ['OPEN', 'Open'], ['PENDING', 'Pending'], ['pending', 'Pending'], ['CLOSED', 'Closed'],
  ])('opens an old ?status=%s link with %s lit and the query narrowed', (status, label) => {
    const f = withParams({ status });
    expect(lit(f)).toEqual([label]);
    expect(TestBed.inject(TradesStore).query().status).toBe(status);
  });

  it('lights nothing for a status the switch does not offer, and still sends it', () => {
    const f = withParams({ status: 'ACTIVE' });
    expect(lit(f)).toEqual([]);
    expect(TestBed.inject(TradesStore).query().status).toBe('ACTIVE');
  });

  it.each([
    ['outcome', 'win', 'outcome'], ['outcome', 'loss', 'outcome'],
    ['direction', 'bullish', 'side'], ['direction', 'bearish', 'side'],
  ])('opens an old ?%s=%s link with that filter applied and the state at All', (key, value, slot) => {
    const f = withParams({ [key]: value });
    expect(TestBed.inject(TradesStore).query()[key as 'outcome' | 'direction']).toBe(value);
    expect(lit(f)).toEqual(['All']);
    expect(fieldSelect(f, slot).value).toBe(value);
  });

  it('shows an upper-case ?outcome=WIN as Win in its field', () => {
    expect(fieldSelect(withParams({ outcome: 'WIN' }), 'outcome').value).toBe('win');
  });

  it('writes only status when a state is chosen, leaving outcome and side alone', () => {
    const f = withParams({ outcome: 'win', direction: 'bearish' });
    const navigateSpy = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    stateButton(f, 'Closed').click();
    expect(navigateSpy).toHaveBeenCalledWith([], {
      queryParams: { status: 'CLOSED', page: null },
      queryParamsHandling: 'merge',
    });
  });

  it('writes status: null for All and nothing else', () => {
    const f = withParams({ status: 'open' });
    const navigateSpy = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    stateButton(f, 'All').click();
    expect(navigateSpy.mock.calls[0]![1]!.queryParams).toEqual({ status: null, page: null });
  });

  it.each([
    ['outcome', 'loss', { outcome: 'loss', page: null }],
    ['side', 'bullish', { direction: 'bullish', page: null }],
    ['outcome', '', { outcome: null, page: null }],
  ])('writes only its own parameter from the %s filter (%s)', (slot, value, expected) => {
    const f = withParams({ status: 'CLOSED' });
    const navigateSpy = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    const select = fieldSelect(f, slot);
    select.value = value;
    select.dispatchEvent(new Event('change'));
    expect(navigateSpy.mock.calls[0]![1]!.queryParams).toEqual(expected);
  });

  it('offers Win / Loss and Long / Short as the two filters', () => {
    expect(OUTCOME_OPTIONS.map((o) => o.label)).toEqual(['Win', 'Loss']);
    expect(SIDE_OPTIONS.map((o) => [o.value, o.label])).toEqual([['bullish', 'Long'], ['bearish', 'Short']]);
  });

  it('counts the Outcome and Side filters as active in the sheet (Guard 1)', () => {
    const f = withParams({ outcome: 'win' });
    const controls = (f.componentInstance as unknown as { toolbarControls: () => ToolbarControl[] }).toolbarControls();
    expect(controls.find((c) => c.id === 'outcome')!.active).toBe(true);
    expect(controls.find((c) => c.id === 'side')!.active).toBe(false);
  });
});
```

If v277 R2's `sb-select` needs its mode set explicitly in specs (v277 §2.2: "tests set it"), set native
mode in `render()` the way R2's own `form-controls` spec does; the assertions stay.

Update the neighbours that pin the old lane: in `describe('Trades toolbar priorities')`, "keeps the status
filter and the column picker inline on a phone" becomes "keeps the column picker inline on a phone"
(`expect(inlineAtXs).toContain('columns')` and `not.toContain('status')`), and "demotes the eight field
filters and the date range below md" adds `'outcome', 'side'`. In `describe('Trades on sb-page …')`,
"keeps the scope bar to filters and scope" expects `scope.querySelector('sb-toolbar [slot="status"]')`
to be null and the `outcome` and `side` slots present; "drops the two clear controls from the toolbar
priorities" expects `['columns', 'density', 'export', 'dates', 'ticker', 'outcome', 'side', 'origin', 'strategy', 'horizon', 'confidence', 'tier', 'badge', 'note']`.

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/trades/trades.spec.ts`
Expected: FAIL — no `[page-toolbar]` switch, `TRADE_STATES` not exported.

- [ ] **Step 3: Implement in `trades.ts`**

- Exports from **Interfaces**; delete `LaneChip`, `laneChips`, `laneSelected`, `onLaneChip` and whatever
  lane import R2 left (`FilterChips`, if any).
- `protected readonly states = TRADE_STATES`, `outcomeOptions = OUTCOME_OPTIONS`, `sideOptions = SIDE_OPTIONS`.
- `protected readonly stateValue = computed(() => { const s = this.status() ?? ''; return TRADE_STATES.find((o) => o.value.toLowerCase() === s.toLowerCase())?.value ?? s; })`
  — a status the switch does not offer stays raw, so no segment lights and the query still carries it.
- `outcomeValue` / `sideValue`: the same case-insensitive match over `OUTCOME_OPTIONS` (from `outcome()`)
  and `SIDE_OPTIONS` (from `direction()`), raw when unknown, `''` when absent.
- `onState(v) { this.navigate({ status: v || null }); }`, `onOutcome(v) { this.navigate({ outcome: v || null }); }`,
  `onSide(v) { this.navigate({ direction: v || null }); }`.
- `TRADES_CONTROLS`: remove `status`; insert `{ id: 'outcome', label: 'Outcome', inlineFrom: 'md' }, { id: 'side', label: 'Side', inlineFrom: 'md' }` after `ticker`.
  `isFilterEngaged`: drop `'status'`; `'outcome'` → `!!this.outcome()`, `'side'` → `!!this.direction()`.
- Template: first child of `<sb-page>` is
  `<div page-toolbar class="state-switch"><sb-segmented label="Trade state" [options]="states" [value]="stateValue()" (valueChange)="onState($event)" /></div>`.
  In `sb-toolbar`, delete the `status` slot and add after the `ticker` field:

```html
<sb-field slot="outcome" label="Outcome" size="s">
  <sb-select placeholder="Any" [value]="outcomeValue()" [options]="outcomeOptions" (valueChange)="onOutcome($event)" />
</sb-field>
<sb-field slot="side" label="Side" size="s">
  <sb-select placeholder="Any" [value]="sideValue()" [options]="sideOptions" (valueChange)="onSide($event)" />
</sb-field>
```

- Rewrite the `TRADES_CONTROLS` doc comment: the state is the page toolbar's view switch (spec v278
  §2.2), so no lane sits in this bar; the Outcome and Side filters demote like every field filter.

- [ ] **Step 4: SCSS**

Add to `trades.component.scss`: `.state-switch { display: flex; flex: 0 0 auto; }` — no scroll, fade or
mask of its own: below 640 V278-4's `.toolbar-left` strip scrolls and carries the one fade (index
Handoff, controller 2026-12-21).

- [ ] **Step 5: Run the spec**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/trades/trades.spec.ts`
Expected: PASS, `0 failed`. Then the same command with `--include src/app/workspaces/workspace-consistency.spec.ts`: PASS.

- [ ] **Step 6: Three widths**

Run: `node frontend/scripts/layout-audit.mjs --only trades` (390, 768, 1440).
Expected: exit 0. At 390 the four states sit on the toolbar's row 2 and scroll inside it; no sideways page scroll.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/workspaces/trades/trades.ts frontend/src/app/workspaces/trades/trades.component.scss frontend/src/app/workspaces/trades/trades.spec.ts
git commit -m "feat(v278): Trades state switch in the page toolbar, Outcome and Side filters"
```

### Task V278-12b: Trades page `⋯`: Refresh prices and the two clears, results as toasts

**Model:** sonnet — moves three page actions into the shared menu and rewires their messages; the confirms, the force-reset path and the viewer rule are pinned by existing tests that this task rewrites.

**Files:**
- Modify: `frontend/src/app/workspaces/trades/trades.ts`
- Modify: `frontend/src/app/workspaces/trades/trades.component.scss`
- Modify: `frontend/src/app/workspaces/trades/trades.spec.ts`

**Interfaces:**
- Consumes: `OverflowItem`, `OverflowMenu` (`sb-overflow-menu`: `items`, `asOf`, `picked`; DOM `button.trigger`, `button.item[data-id]`, `.item.destructive`, `aria-disabled` on a disabled row) from V278-3; `[page-actions]` at `.toolbar-right > .actions` from V278-4; `ToastService.show(message: string, kind: ToastKind)` and `toasts()` (`shell/toast.service.ts`, root-provided); `LiveValuesStore.requestRefresh(symbols, snapshots)`; `TradesStore.clearResult / clearNotice / clearError / clearRefusal` (each reset to `null` when a clear starts).
- Produces (exported from `trades.ts`):
  - `export const TRADES_PAGE_MENU: readonly OverflowItem[] = [{ id: 'refresh', label: 'Refresh prices', adminOnly: true }, { id: 'clear-open', label: 'Clear open…', destructive: true, adminOnly: true }, { id: 'clear-history', label: 'Clear history…', destructive: true, adminOnly: true }]`
  - `Trades.onPageMenu(id: string): void`.
  - Deleted: `sb-market-refresh` on this page, the inline `p.cleared` / `p.clear-notice` / `p.command-error` lines and both clear buttons in `[page-actions]`.

Spec §2.2 toolbar right: as-of mark; `⋯` holds Market refresh, then Clear open and Clear history (admin,
confirm and hold-to-confirm), whose result and refusal messages render as a toast and, for a refusal with
"Reset anyway…", as the existing inline notice under the toolbar. §1.1: no visible button here (Trades
names none); destructive rows last. §1.6: a viewer gets no row, so no trigger (V278-3 draws one on a
phone only for the as-of line). Kept in `[page-actions]` before the `⋯` (read-outs, not buttons):
`sb-market-chip`, the attention count, and `.prices-meta` with `sb-market-value` and `sb-incomplete-note`.
The bulk and force-reset dialogs, their copy and `requireHold` do not change.

- [ ] **Step 1: Gate**

```bash
git grep -n "export interface OverflowItem" frontend/src/app/ui/overflow-menu.ts   # V278-3: non-empty
git grep -n "TRADE_STATES" frontend/src/app/workspaces/trades/trades.ts            # V278-12: non-empty
```

- [ ] **Step 2: Rewrite the page-actions, Refresh and viewer tests (failing)**

Add `TRADES_PAGE_MENU` to the import from `./trades`, `ApplicationRef` to the `@angular/core` import and
`import { ToastService } from '../../shell/toast.service';`. In `describe('Trades on sb-page …')`, replace
"puts Clear open and Clear history in the header actions…", "confirms a bulk clear from the header…" and
"reports a clear result and a clear error beside…" with:

```ts
function pick(fixture: ComponentFixture<Trades>, id: string): void {
  const root = fixture.nativeElement as HTMLElement;
  root.querySelector<HTMLButtonElement>('sb-page [page-actions] sb-overflow-menu button.trigger')!.click();
  fixture.detectChanges();
  root.querySelector<HTMLButtonElement>(`sb-overflow-menu button.item[data-id="${id}"]`)!.click();
  fixture.detectChanges();
}

it('puts Refresh prices, Clear open and Clear history in the page ⋯, clears last, no button beside it', () => {
  const fixture = mountPage();
  const actions = el(fixture).querySelector('sb-page .toolbar-right [page-actions]')!;
  expect(actions.querySelectorAll('button:not(sb-overflow-menu button)')).toHaveLength(0);
  expect(actions.querySelector('sb-market-refresh')).toBeNull();
  actions.querySelector<HTMLButtonElement>('sb-overflow-menu button.trigger')!.click();
  fixture.detectChanges();
  const rows = [...actions.querySelectorAll<HTMLButtonElement>('button.item')];
  expect(rows.map((r) => r.dataset['id'])).toEqual(['refresh', 'clear-open', 'clear-history']);
  expect(rows.filter((r) => r.classList.contains('destructive')).map((r) => r.dataset['id']))
    .toEqual(['clear-open', 'clear-history']);
  expect(TRADES_PAGE_MENU.every((item) => item.adminOnly)).toBe(true);
});

it.each([
  ['clear-history', 'Reset trade history', 'full reset'],
  ['clear-open', 'Clear open positions', 'whole book'],
])('confirms %s from the menu, with hold, before anything is deleted', (id, title, words) => {
  const fixture = mountPage();
  pick(fixture, id);
  const dialog = [...el(fixture).querySelectorAll('sb-page sb-confirm-dialog')]
    .find((d) => d.textContent!.includes(title))!;
  expect(dialog.textContent).toContain(words);
  expect(TestBed.inject(TradesStore).clearing()).toBeNull();
  expect(holdValues(fixture)).toEqual([true, true, true]);
});

it('reports a clear result and notice as info toasts and an error as an error toast', () => {
  const fixture = mountPage();
  patchState(unprotected(TestBed.inject(TradesStore)), {
    clearResult: 'Cleared 3 open positions.', clearNotice: 'Plan X ended.', clearError: 'Clear failed: unavailable',
  });
  fixture.detectChanges();
  const toasts = TestBed.inject(ToastService).toasts().map((t) => [t.kind, t.message]);
  expect(toasts).toEqual(expect.arrayContaining([
    ['info', 'Cleared 3 open positions.'], ['info', 'Plan X ended.'], ['error', 'Clear failed: unavailable'],
  ]));
  expect(el(fixture).querySelector('sb-page [page-actions] p')).toBeNull();
});

it('shows a refusal as a warning toast and as the inline notice first in the Filters row', () => {
  const fixture = mountPage();
  patchState(unprotected(TestBed.inject(TradesStore)), { clearRefusal: 'Kill switch tripped.' });
  fixture.detectChanges();
  const scope = el(fixture).querySelector('sb-page [page-scope]')!;
  expect(scope.firstElementChild!.matches('.clear-refusal[role="alert"]')).toBe(true);
  expect(scope.querySelector('.clear-refusal button')!.textContent!.trim()).toBe('Reset anyway…');
  expect(TestBed.inject(ToastService).toasts().map((t) => [t.kind, t.message]))
    .toContainEqual(['warn', 'Kill switch tripped.']);
});

it('toasts nothing while no clear has answered', () => {
  mountPage();
  expect(TestBed.inject(ToastService).toasts()).toEqual([]);
});
```

If the force-reset test (`data-dialog="force-reset"`, v189) reads the refusal from `[page-actions]`, point
it at `[page-scope] .clear-refusal`; its expectations do not change.

In `describe('Trades - price age and Refresh (v201)')`, "the header shows prices as-of, the incomplete
note and Refresh" drops its `sb-market-refresh button` line, and "Refresh asks for the live tickers only"
becomes the two tests below (`renderPriced` returns the element only, so the change detection is the
application's):

```ts
function openMenu(el: HTMLElement): void {
  el.querySelector<HTMLButtonElement>('sb-page [page-actions] sb-overflow-menu button.trigger')!.click();
  TestBed.inject(ApplicationRef).tick();
}

it('Refresh prices in the ⋯ asks for the live tickers only', () => {
  const el = renderPriced([priced('a', 'MSFT', 'ACTIVE'), priced('b', 'AAPL', 'CLOSED')]);
  openMenu(el);
  el.querySelector<HTMLButtonElement>('button.item[data-id="refresh"]')!.click();
  const live = TestBed.inject(LiveValuesStore) as unknown as FakeLiveValues;
  expect(live.requestRefresh).toHaveBeenCalledWith(['MSFT'], []);
});

it('disables Refresh prices when no row is live', () => {
  const el = renderPriced([priced('b', 'AAPL', 'CLOSED')]);
  openMenu(el);
  expect(el.querySelector('button.item[data-id="refresh"]')!.getAttribute('aria-disabled')).toBe('true');
});
```

In `describe('Trades for a viewer (v207)')`:

```ts
const header = (f: ComponentFixture<Trades>) =>
  (f.nativeElement as HTMLElement).querySelector('sb-page .toolbar-right [page-actions]')!;
const trigger = (f: ComponentFixture<Trades>) => header(f).querySelector<HTMLButtonElement>('sb-overflow-menu button.trigger');

it('gives the admin the page ⋯ with Refresh and both clears, and the row-actions column (unchanged)', () => {
  const f = render();
  trigger(f)!.click();
  f.detectChanges();
  expect([...header(f).querySelectorAll<HTMLElement>('button.item')].map((r) => r.dataset['id']))
    .toEqual(['refresh', 'clear-open', 'clear-history']);
  expect(columnKeys(f)).toContain('actions');
});

it('gives a viewer no ⋯ and no button, and keeps the price age', () => {
  role = 'viewer';
  const f = render();
  expect(trigger(f)).toBeNull();
  expect(header(f).querySelectorAll('button')).toHaveLength(0);
  expect(header(f).querySelector('.prices-meta sb-market-value')).not.toBeNull();
});
```

and "follows a role change without a remount" expects `trigger(f)` to be null after `signInAs('viewer')`
(plus its unchanged `columnKeys` line). The viewport in these specs is not a phone, so no as-of trigger.

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/trades/trades.spec.ts`
Expected: FAIL — no `sb-overflow-menu`, `TRADES_PAGE_MENU` not exported.

- [ ] **Step 3: Implement in `trades.ts`**

- Export `TRADES_PAGE_MENU`; add `OverflowMenu` to `imports`, remove `MarketRefresh`.
- `private readonly live = inject(LiveValuesStore)`, `private readonly toasts = inject(ToastService)`.
- `protected readonly pageMenu = computed<OverflowItem[]>(() => TRADES_PAGE_MENU.map((item) => item.id === 'refresh' ? { ...item, disabled: this.liveSymbols().length === 0 } : item))`
  (the same condition `sb-market-refresh` disabled its button on, minus snapshots, which this page never sent).
- `onPageMenu(id)`: `'refresh'` → `this.live.requestRefresh(this.liveSymbols(), [])`; `'clear-open'` →
  `this.bulk.set('open')`; `'clear-history'` → `this.bulk.set('history')`; anything else is ignored.
- Toasts, one field per signal so each stays a one-line effect:
  `private readonly toastClear = (read: () => string | null, kind: ToastKind) => effect(() => { const message = read(); if (message) untracked(() => this.toasts.show(message, kind)); });`
  called four times in field initialisers: `clearResult` → `'info'`, `clearNotice` → `'info'`, `clearError` →
  `'error'`, `clearRefusal` → `'warn'`.
- Template `[page-actions]`: keep `<sb-market-chip />`, the attention count and `.prices-meta` (value and
  incomplete note only), then `<sb-overflow-menu [asOf]="true" [items]="pageMenu()" (picked)="onPageMenu($event)" />`
  as its last child; delete the four `@if` message blocks and both clear buttons. Move the
  `@if (store.clearRefusal(); as refusal) { <div class="clear-refusal" …> … }` block verbatim (its
  `*sbIfAdmin` "Reset anyway…" kept) to be the first child of `[page-scope]`.
- Rewrite the class doc comment's last paragraph and the `page-actions` template comment: since v278 the
  clears are rows of the page `⋯` (spec §1.1, §2.2), each behind its unchanged hold-to-confirm; results
  and errors are toasts; a refusal is also the notice under the toolbar.

- [ ] **Step 4: SCSS**

In `trades.component.scss` delete `.cleared`, `.command-error`, `.page-actions .clear-notice` and
`.page-actions p`; re-scope `.page-actions .clear-refusal` and `.page-actions .clear-refusal p` to
`.scope > .clear-refusal` and `.scope > .clear-refusal p` with the same declarations; `.clear-refusal button`
and its touch rule stay.

- [ ] **Step 5: Run the specs**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/trades/trades.spec.ts`
Expected: PASS, `0 failed`. Then the same with `--include src/app/ui/async-coverage.spec.ts` and
`--include src/app/workspaces/workspace-consistency.spec.ts`: PASS.

- [ ] **Step 6: Three widths, admin and viewer**

Run: `node frontend/scripts/layout-audit.mjs --only trades` (390, 768, 1440), then again with the viewer
session V278-2's tool offers (`--session viewer` as named in `SESSIONS`).
Expected: exit 0 both times. At 390 row 1 holds the price read-outs and `⋯` (44px), the as-of mark is
the menu's first line; no sideways page scroll.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/workspaces/trades/trades.ts frontend/src/app/workspaces/trades/trades.component.scss frontend/src/app/workspaces/trades/trades.spec.ts
git commit -m "feat(v278): Trades page menu holds Refresh prices and both clears, results as toasts"
```

### Task V278-13: Trades filter bar and summary line

**Model:** sonnet — re-places existing filter fields on v277's filter bar and adds a count line with a link built by a small pure function; the risk is reading v277 R2's filter-bar API correctly, which the gate step pins.

**Files:**
- Create: `frontend/src/app/workspaces/trades/analytics-link.ts`
- Create: `frontend/src/app/workspaces/trades/analytics-link.spec.ts`
- Modify: `frontend/src/app/workspaces/trades/trades.ts` (`TRADES_CONTROLS`, template, `clearFilters`, `countText` deleted)
- Modify: `frontend/src/app/workspaces/trades/trades.component.scss`
- Modify: `frontend/src/app/workspaces/trades/trades.spec.ts`

**Interfaces:**
- Consumes: v277 A6 (`sb-filter-bar`: one row of the caller's primary filters, then "More filters (n)", a removable active-chip line), A7 (`sb-date-range` presets input, off by default), A16 (`DENSITY_OPTIONS` in `shell/profile-menu.ts`); `OUTCOME_OPTIONS`, `SIDE_OPTIONS`, `onOutcome`, `onSide`, `isFilterEngaged` cases `outcome` / `side` (V278-12); `Collection.total` via `TradesStore.pagination()`; `ROW_COUNT_NOTE`, `EXPORT_HINT` (exist).
- Produces:
  - `analytics-link.ts`: `export function analyticsLinkFor(params: { strategy?: string | null; horizon?: string | null; direction?: string | null }): { path: '/analytics'; queryParams: Record<string, string> }` and `export function summaryText(total: number): string`; `export const ANALYTICS_LINK_LABEL = 'Analytics for this filter ›'`.
  - `trades.ts`: `export type TradesControlPlace = 'primary' | 'more' | 'end'`; `export interface TradesControl { id: string; label: string; place: TradesControlPlace }`; `TRADES_CONTROLS: readonly TradesControl[]`, in this order: primary `ticker` (Ticker), `dates` (Opened), `strategy` (Strategy); more `outcome`, `side`, `origin`, `horizon`, `confidence`, `tier`, `badge`, `note`; end `export` (Export CSV), `columns` (Columns), `density` (Density).
  - `Trades.filterCount: Signal<number>` (`store.activeFilterCount()` minus one while `status()` is set: the state is the view switch, not a filter).

Spec §2.2: primary Ticker, Opened range (v277 date range with presets on), Strategy; More filters holds
Outcome, Side, Origin, Horizon, Confidence, Tier, Badge, Note; Export CSV and the column picker at the
row's end. Summary line: the filtered count from the collection's `total` ("214 trades"), **no net R or
win rate**, and a link to Analytics with the same Strategy, Horizon and Direction scope. Phone: the
filter bar is v277's sheet and the summary wraps under the filters. Index Handoff 4: `total` counts rows,
so the summary keeps `ROW_COUNT_NOTE` reachable as an `sb-hint` beside the count and replaces `p.count`
under the table, so the count appears once.

Three author's calls, reported in the task report: (a) the **Compact / Full** toggle stays at the row's
end: it is the per-table *column set* (`readTableDensity` → `baselineColumns`), a stored preference, not
the row density the profile menu already owns (`DensityService`), so §2.2's "density moves to the profile
menu" is already true and this control is not that one (Global Constraints: no stored-preference change).
(b) Export CSV and the column picker keep their text triggers: `ui/icon.ts` has no download or columns
icon and the picker is outside this ledger; v277 R2 may have changed either — keep what R2 left.
(c) "Clear all" no longer clears `status`, and the filter bar's count leaves it out: the state is the
toolbar's view, not a filter.

- [ ] **Step 1: Gate and read R2's filter bar**

```bash
git grep -n "More filters" frontend/src/app/ui/filter-bar.ts        # A6: non-empty
git grep -n "presets" frontend/src/app/ui/date-range.ts             # A7: non-empty
git grep -n "DENSITY_OPTIONS" frontend/src/app/shell/profile-menu.ts   # A16: non-empty
git grep -n "TRADE_STATES\|TRADES_PAGE_MENU" frontend/src/app/workspaces/trades/trades.ts   # V278-12/12b: non-empty
```

Then read `ui/filter-bar.ts` and its spec as left by v277 R2 and write down, in the task report: how a
caller marks a control primary or hidden (input field, projection selector or slot attribute), how it
reports a hidden control as active, the selector of the "More filters (n)" button, of an active chip, of
a chip's remove button and of "Clear all", and the date range's presets input name. Everything below
maps onto those; if R2 offers no way to put controls at the row's end, they go last among the primary
controls and the report says so.

- [ ] **Step 2: Write `analytics-link.spec.ts` (failing)**

```ts
import { describe, expect, it } from 'vitest';
import { ANALYTICS_LINK_LABEL, analyticsLinkFor, summaryText } from './analytics-link';

describe('analyticsLinkFor', () => {
  it('links the bare Analytics page when no shared parameter is set', () => {
    expect(analyticsLinkFor({})).toEqual({ path: '/analytics', queryParams: {} });
    expect(analyticsLinkFor({ strategy: null, horizon: '', direction: undefined }).queryParams).toEqual({});
  });

  it('carries strategy, horizon and direction, in that order', () => {
    const link = analyticsLinkFor({ direction: 'bullish', horizon: '4w', strategy: 'RSI' });
    expect(Object.entries(link.queryParams)).toEqual([['strategy', 'RSI'], ['horizon', '4w'], ['direction', 'bullish']]);
  });

  it('lower-cases a direction and drops one Analytics does not read', () => {
    expect(analyticsLinkFor({ direction: 'BEARISH' }).queryParams).toEqual({ direction: 'bearish' });
    expect(analyticsLinkFor({ direction: 'sideways' }).queryParams).toEqual({});
  });

  it('trims a strategy and drops a blank one', () => {
    expect(analyticsLinkFor({ strategy: '  RSI ' }).queryParams).toEqual({ strategy: 'RSI' });
    expect(analyticsLinkFor({ strategy: '   ' }).queryParams).toEqual({});
  });

  it('names the link', () => {
    expect(ANALYTICS_LINK_LABEL).toBe('Analytics for this filter ›');
  });
});

describe('summaryText', () => {
  it.each([[0, '0 trades'], [1, '1 trade'], [214, '214 trades'], [1234, '1,234 trades']])(
    'reads %i as "%s"', (total, text) => expect(summaryText(total)).toBe(text));
});
```

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/trades/analytics-link.spec.ts`
Expected: FAIL — module not found.

- [ ] **Step 3: Implement `analytics-link.ts`**

`analyticsLinkFor` builds `queryParams` in the order strategy, horizon, direction, adding a key only for a
non-blank trimmed value; `direction` is lower-cased and kept only if it is `bullish` or `bearish` (the two
`scopeFromParams` in `analytics/scope-url.ts` accepts). `summaryText(total)` is
`` `${total.toLocaleString('en-US')} ${total === 1 ? 'trade' : 'trades'}` ``. A file doc comment says why
there is no net R or win rate on the line (spec §2.2: server-paged list, no such totals in the response;
Analytics owns those figures) and that `/analytics` is the relative redirect to `insights/analytics`
(`app.routes.ts`), which keeps the query string.

Run the Step 2 command. Expected: PASS.

- [ ] **Step 4: Rewrite the Trades filter tests (failing)**

At the top of `trades.spec.ts`, after the imports, add the selectors from Step 1 (the values shown are
placeholders for R2's DOM; only these five lines change if R2 named them differently):

```ts
const MORE = 'sb-filter-bar button.more';              // "More filters (n)"
const CHIP = 'sb-filter-bar .chips .chip';             // one active hidden filter
const CHIP_REMOVE = 'button';                          // inside CHIP
const CLEAR_ALL = 'sb-filter-bar button.clear';        // "Clear all"
const PRIMARY = 'sb-filter-bar';                       // the row holding the primary filters
```

Replace `describe('Trades toolbar priorities')` with:

```ts
describe('Trades filter bar (v278 §2.2)', () => {
  const place = (p: string) => TRADES_CONTROLS.filter((c) => c.place === p).map((c) => c.id);

  it('puts Ticker, Opened and Strategy first, eight filters behind More, and export, columns, density last', () => {
    expect(place('primary')).toEqual(['ticker', 'dates', 'strategy']);
    expect(place('more')).toEqual(['outcome', 'side', 'origin', 'horizon', 'confidence', 'tier', 'badge', 'note']);
    expect(place('end')).toEqual(['export', 'columns', 'density']);
    expect(TRADES_CONTROLS.map((c) => c.id)).toEqual([...place('primary'), ...place('more'), ...place('end')]);
  });

  it('turns the date range presets on', () => {
    const range = render().debugElement.query(By.directive(DateRange)).componentInstance as DateRange;
    expect(range.presets()).toBeTruthy();
  });

  it('counts the active hidden filters on More filters', () => {
    const f = withParams({ outcome: 'win', direction: 'bearish', ticker: 'AAPL' });
    expect((f.nativeElement as HTMLElement).querySelector(MORE)!.textContent).toContain('(2)');
  });

  it.each([
    ['outcome', 'win', 'Win'], ['outcome', 'loss', 'Loss'],
    ['direction', 'bullish', 'Long'], ['direction', 'bearish', 'Short'],
  ])('shows an old ?%s=%s link as a removable %s chip', (key, value, label) => {
    const f = withParams({ [key]: value });
    const chips = [...(f.nativeElement as HTMLElement).querySelectorAll(CHIP)];
    expect(chips.map((c) => c.textContent!)).toEqual([expect.stringContaining(label)]);
    const navigateSpy = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    chips[0].querySelector<HTMLButtonElement>(CHIP_REMOVE)!.click();
    expect(navigateSpy.mock.calls[0]![1]!.queryParams).toEqual({ [key]: null, page: null });
  });

  it('keeps the state when Clear all runs, and leaves it out of the count', () => {
    const f = withParams({ status: 'CLOSED', ticker: 'AAPL' });
    expect((f.componentInstance as unknown as { filterCount: () => number }).filterCount()).toBe(1);
    const navigateSpy = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    (f.nativeElement as HTMLElement).querySelector<HTMLButtonElement>(CLEAR_ALL)!.click();
    const params = navigateSpy.mock.calls[0]![1]!.queryParams as Record<string, unknown>;
    expect('status' in params).toBe(false);
    expect(params['ticker']).toBeNull();
  });

  it('renders Ticker, Opened and Strategy in the bar row', () => {
    const bar = (render().nativeElement as HTMLElement).querySelector(PRIMARY)!;
    const labels = [...bar.querySelectorAll('sb-field')].map((f) => f.getAttribute('label') ?? f.textContent!.trim());
    expect(labels.slice(0, 3)).toEqual([expect.stringContaining('Ticker'), expect.stringContaining('Opened'), expect.stringContaining('Strategy')]);
  });
});
```

(`withParams` is V278-12's helper; `DateRange` from `../../ui/date-range`; use R2's presets input name if
it differs.) The V278-12 test "counts the Outcome and Side filters as active in the sheet" stays, reading
`toolbarControls()`.

Replace `describe('Trades — the count footer')` and the first test of `describe('Trades — the total counts
rows, not plans (v194 B3)')` with:

```ts
describe('Trades summary line (v278 §2.2)', () => {
  const summary = (el: HTMLElement) => el.querySelector('sb-page [page-scope] p.trades-summary');

  it('reads the filtered total, keeps the row-count hint, and prints the count once', () => {
    const el = render({ total: 214, page: 1, perPage: 50 }).nativeElement as HTMLElement;
    expect(summary(el)!.querySelector('.total')!.textContent!.trim()).toBe('214 trades');
    expect(summary(el)!.querySelector('sb-hint [role="tooltip"]')!.textContent!.trim()).toBe(ROW_COUNT_NOTE);
    expect(el.querySelector('p.count')).toBeNull();
    expect(el.querySelectorAll('.bar .range')).toHaveLength(1);
  });

  it('carries no net R and no win rate', () => {
    const text = summary(render({ total: 214, page: 1, perPage: 50 }).nativeElement)!.textContent!;
    expect(text).not.toMatch(/\bR\b|win rate|%/i);
  });

  it('links Analytics with strategy, horizon and direction only', () => {
    const f = render({ total: 3, page: 1, perPage: 50 });
    for (const [key, value] of Object.entries({ strategy: 'RSI', horizon: '4w', direction: 'bearish', ticker: 'AAPL' })) {
      f.componentRef.setInput(key, value);
    }
    f.detectChanges();
    const link = summary(f.nativeElement)!.querySelector<HTMLAnchorElement>('a.analytics-link')!;
    expect(link.textContent!.trim()).toBe('Analytics for this filter ›');
    expect(link.getAttribute('href')).toBe('/analytics?strategy=RSI&horizon=4w&direction=bearish');
  });

  it('draws no summary before the first answer', () => {
    expect(summary(render().nativeElement)).toBeNull();
  });

  it.each([
    { activeFilterCount: 2, title: 'No trades match this filter' },
    { activeFilterCount: 0, title: 'No trades yet' },
  ])('reads "0 trades" and leaves "$title" to the empty state', ({ activeFilterCount, title }) => {
    const f = render({ total: 0, page: 1, perPage: 12, activeFilterCount });
    expect(summary(f.nativeElement)!.querySelector('.total')!.textContent!.trim()).toBe('0 trades');
    expect((f.debugElement.query(By.directive(Async)).componentInstance as Async).emptyTitle()).toBe(title);
  });
});
```

(`Async` from `../../ui/async`.) In `describe('Trades on sb-page …')`, "makes the trade table, with its
count footer, the primary panel" becomes "makes the trade table the primary panel" (drop the `p.count`
line); "keeps the scope bar to filters and scope" expects `sb-filter-bar` and `p.trades-summary` in
`[page-scope]` and no `.danger, .danger-quiet` (the refusal notice is absent in that test). Any test still
pinning `inlineFrom` floors on `TRADES_CONTROLS` is deleted with them (the places above replace it).

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/trades/trades.spec.ts`
Expected: FAIL — `place` missing on `TRADES_CONTROLS`, no `p.trades-summary`.

- [ ] **Step 5: Implement in `trades.ts`**

- `TRADES_CONTROLS` and its two types from **Interfaces**; its doc comment states the three places and
  author's call (a). `toolbarControls` keeps its name and maps each control to `{ ...control, active: this.isFilterEngaged(control.id) }`.
- Wire the fields onto R2's `sb-filter-bar` the way Step 1 recorded: the existing field elements, their
  labels, `[value]` bindings and handlers move unchanged (`sb-date-range` gains the presets input set to
  on); `export`, `columns` and `density` go to the row's end. `[activeCount]="filterCount()"`,
  `(cleared)="clearFilters()"`. If R2 retired `sb-toolbar` for Trades, remove it from `imports`.
- `protected readonly filterCount = computed(() => this.store.activeFilterCount() - (this.status() ? 1 : 0))`.
- A chip's removal, however R2 reports it, calls `navigate()` with the control's parameters set to `null`:
  the parameter is the control id, except `side` → `direction`, `note` → `has_note` and `dates` →
  `opened_from` and `opened_to`. Where R2 asks the caller for a chip's text, it is `<control label>: <option label>`
  (`Outcome: Win`, `Side: Short`, `Note: Has a note`), free-text fields `<label>: <value>`.
- `clearFilters()`: drop `status: null` from the patch; its comment says the state is the view switch.
- Delete `countText` and the `@if (countText(); …) <p class="count">` block with its comment.
- `protected readonly summary = computed(() => { const page = this.store.pagination(); return page ? summaryText(page.total) : null; })`
  and `protected readonly analyticsLink = computed(() => analyticsLinkFor({ strategy: this.strategy(), horizon: this.horizon(), direction: this.direction() }))`.
- Last child of `[page-scope]` (after the filter bar and the close-window note):

```html
@if (summary(); as text) {
  <p class="trades-summary">
    <span class="total num">{{ text }}</span>
    <sb-hint [text]="rowCountNote" label="What the count counts" align="left" />
    <span aria-hidden="true">·</span>
    <a class="analytics-link" [routerLink]="analyticsLink().path" [queryParams]="analyticsLink().queryParams">{{ analyticsLinkLabel }}</a>
  </p>
}
```

  (`rowCountNote = ROW_COUNT_NOTE`, `analyticsLinkLabel = ANALYTICS_LINK_LABEL`; add `RouterLink` to `imports`.)

- [ ] **Step 6: SCSS**

`trades.component.scss`: delete `.count`; add
`.trades-summary { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-8); margin: 0; color: var(--text-secondary); font-size: var(--text-table); }`
and `.trades-summary .total { color: var(--text-primary); }`. Below 640 the line wraps under the filter
bar's sheet button by itself (one column; no media rule needed).

- [ ] **Step 7: Run the specs**

Run the Step 4 command, then `--include src/app/workspaces/trades/analytics-link.spec.ts`,
`--include src/app/ui/async-coverage.spec.ts` and `--include src/app/workspaces/workspace-consistency.spec.ts`.
Expected: PASS, `0 failed` each.

- [ ] **Step 8: Three widths**

Run: `node frontend/scripts/layout-audit.mjs --only trades` (390, 768, 1440; also 1023 and 1024 where the
popover and the sheet change over).
Expected: exit 0. At 1440 one filter row (Ticker, Opened, Strategy, More filters, then the end controls),
a chip line only while a hidden filter is on, then the summary; at 390 the sheet button and the summary
wrapped under it.

- [ ] **Step 9: Commit**

```bash
git add frontend/src/app/workspaces/trades/analytics-link.ts frontend/src/app/workspaces/trades/analytics-link.spec.ts frontend/src/app/workspaces/trades/trades.ts frontend/src/app/workspaces/trades/trades.component.scss frontend/src/app/workspaces/trades/trades.spec.ts
git commit -m "feat(v278): Trades filters on the v277 filter bar, summary line with the Analytics link"
```

### Task V278-14: `sb-instrument-layout` — identity, ladder, chart 8 + facts 4, tabs

**Model:** sonnet — one new presentational layout component (content projection and CSS grid) with a compiled-CSS spec; no data, no state beyond the viewport signal.

**Files:**
- Create: `frontend/src/app/ui/instrument-layout.ts`
- Create: `frontend/src/app/ui/instrument-layout.component.scss`
- Create: `frontend/src/app/ui/instrument-layout.spec.ts`

**Interfaces:**
- Consumes: `ViewportService.isPhone` (`ui/breakpoints.ts:55`); breakpoint mixins `phone` (≤ 639), `tablet-only` (640–1023), `desktop-up` (≥ 1024) from `styles/_breakpoints.scss`; tokens `--section-gap` (V277-13), `--space-12`, `--bg`; `--topbar-h` (set by the shell host, `shell/shell.component.scss`, as left by v277 R3); `componentCss` (`ui/testing/component-css.ts`).
- Produces (consumed by V278-17 trade detail, V278-18 plan detail, V278-24 symbol detail):
  - `InstrumentLayout`, selector `sb-instrument-layout`, no inputs; `readonly phone: Signal<boolean>` (the viewport's `isPhone`), mirrored as host class `phone`, so a consumer can switch its Position / Outcome cards to one-line disclosures (spec §2.3 phone).
  - Content slots, each one element carrying its attribute (the `sb-page` slot rule): `[instrument-identity]`, `[instrument-ladder]`, `[instrument-lead]` (the card shown before the chart on a phone: Plan on trade detail, Levels on plan detail), `[instrument-chart]`, `[instrument-facts]` (the rest of the facts column, cards as direct children), `[instrument-tabs]` (the tab bar as its first child, then the tab content).
  - DOM: `div.layout` > `div.identity.slot`, `div.ladder.slot`, `div.chart.slot`, `div.side` > (`div.lead.slot`, `div.facts.slot`), `div.tabs.slot`, in that order.
  - CSS custom property `--instrument-chart-h`: `clamp(320px, 52vh, 640px)`; `300px` below 640. `.chart` takes that height and its projected child fills it.

Spec §2.3 (layout), §1.3 (grid): from 1024 a 12-column grid, gutter `--section-gap`: identity and ladder
span 12; the chart spans 8 and is always visible; the facts column spans 4 beside it, the lead card on top
then the rest stacked; the tabs span 12 under the chart. 640–1023: one column, the facts cards under the
chart in three columns. Below 640 the order is identity, ladder, **lead card**, chart (300px), the other
facts cards, then the tabs, whose bar sticks under the app bar while its content scrolls. The identity row
is not a heading (the bar's `<h1>` names the page), so the layout draws no heading element. An empty slot
is not drawn (`.slot:empty`); with an empty side column the chart spans 12. The phone reorder is visual
(`order`); the DOM keeps the desktop reading order, identity → ladder → chart → facts → tabs, which the
doc comment states.

- [ ] **Step 1: Gate**

```bash
git grep -n -- "--section-gap" frontend/src/styles/_tokens.scss   # V277-13: non-empty
git grep -n -- "--topbar-h" frontend/src/app/shell                # the app bar height the sticky tabs sit under
git grep -n "instrument-layout" frontend/src/app                  # new: empty
```

If v277 R3 renamed `--topbar-h`, use its name in Step 3 and in the test, and say so in the report.

- [ ] **Step 2: Write `instrument-layout.spec.ts` (failing)**

```ts
import { Component, provideZonelessChangeDetection, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { beforeEach, describe, expect, it } from 'vitest';

import { ViewportService } from './breakpoints';
import { InstrumentLayout } from './instrument-layout';
import { componentCss } from './testing/component-css';

const phone = signal(false);

@Component({
  imports: [InstrumentLayout],
  template: `<sb-instrument-layout>
    <div instrument-identity class="p-identity">NVDA</div>
    <div instrument-ladder class="p-ladder">ladder</div>
    <div instrument-lead class="p-lead">plan</div>
    <div instrument-chart class="p-chart">chart</div>
    <div instrument-facts class="p-facts"><section>position</section><section>outcome</section></div>
    <div instrument-tabs class="p-tabs">tabs</div>
  </sb-instrument-layout>`,
})
class EverySlot {}

@Component({
  imports: [InstrumentLayout],
  template: `<sb-instrument-layout>
    <div instrument-identity>NVDA</div>
    <div instrument-chart>chart</div>
  </sb-instrument-layout>`,
})
class ChartOnly {}

function mount<T>(type: new () => T): HTMLElement {
  const fixture = TestBed.createComponent(type);
  fixture.detectChanges();
  return fixture.nativeElement as HTMLElement;
}

/** Every `@media <query> { … }` block of compiled CSS, joined, whitespace collapsed. */
function media(css: string, query: string): string {
  return [...css.matchAll(/@media ([^{]+)\{([\s\S]*?)\n\}/g)]
    .filter((m) => m[1].trim() === query)
    .map((m) => m[2])
    .join(' ')
    .replace(/\s+/g, ' ');
}
const flat = (css: string) => css.replace(/\s+/g, ' ');

describe('sb-instrument-layout (v278 §2.3)', () => {
  beforeEach(() => {
    phone.set(false);
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), { provide: ViewportService, useValue: { isPhone: phone } }],
    });
  });

  it('draws identity, ladder, chart, the side column (lead, facts) and tabs, in that DOM order', () => {
    const layout = mount(EverySlot).querySelector('sb-instrument-layout > .layout')!;
    expect([...layout.children].map((c) => c.classList[0])).toEqual(['identity', 'ladder', 'chart', 'side', 'tabs']);
    expect([...layout.querySelector('.side')!.children].map((c) => c.classList[0])).toEqual(['lead', 'facts']);
  });

  it('projects each slot into its own region', () => {
    const el = mount(EverySlot);
    for (const [region, probe] of [
      ['identity', 'p-identity'], ['ladder', 'p-ladder'], ['chart', 'p-chart'],
      ['side > .lead', 'p-lead'], ['side > .facts', 'p-facts'], ['tabs', 'p-tabs'],
    ]) {
      expect(el.querySelector(`.layout > .${region} > .${probe}`), region).not.toBeNull();
    }
  });

  it('leaves an unfilled slot empty, so .slot:empty hides it', () => {
    const el = mount(ChartOnly);
    for (const region of ['ladder', 'tabs']) expect(el.querySelector(`.layout > .${region}`)!.children).toHaveLength(0);
    expect(el.querySelector('.side > .lead')!.children).toHaveLength(0);
    expect(ruleOf(componentCss('app/ui/instrument-layout.ts'), '.slot:empty')).toContain('display: none');
  });

  it('draws no heading of its own: the bar h1 names the page', () => {
    expect(mount(EverySlot).querySelector('sb-instrument-layout h1, sb-instrument-layout h2, sb-instrument-layout [role="heading"]')).toBeNull();
  });

  it('follows the viewport into phone and the host class', () => {
    const fixture = TestBed.createComponent(EverySlot);
    fixture.detectChanges();
    const host = (fixture.nativeElement as HTMLElement).querySelector('sb-instrument-layout')!;
    expect(host.classList).not.toContain('phone');
    phone.set(true);
    fixture.detectChanges();
    expect(host.classList).toContain('phone');
  });

  describe('compiled CSS', () => {
    const css = componentCss('app/ui/instrument-layout.ts');

    it('sets the chart height: clamp(320px, 52vh, 640px), 300px on a phone, and the chart fills it', () => {
      expect(flat(css)).toMatch(/:host \{[^}]*--instrument-chart-h: clamp\(320px, 52vh, 640px\)/);
      expect(media(css, '(max-width: 639px)')).toMatch(/:host \{ --instrument-chart-h: 300px; \}/);
      expect(flat(css)).toMatch(/\.chart \{[^}]*height: var\(--instrument-chart-h\)/);
      expect(flat(css)).toMatch(/:host ::ng-deep \.chart > \* \{[^}]*height: 100%/);
    });

    it('from 1024: twelve columns, chart 8, side 4, the rest 12, gutter --section-gap', () => {
      const desk = media(css, '(min-width: 1024px)');
      expect(desk).toMatch(/\.layout \{[^}]*grid-template-columns: repeat\(12, minmax\(0, 1fr\)\)/);
      expect(desk).toMatch(/\.chart \{[^}]*grid-column: 1 \/ span 8/);
      expect(desk).toMatch(/\.side \{[^}]*grid-column: 9 \/ span 4/);
      expect(desk).toMatch(/\.identity, \.ladder, \.tabs \{[^}]*grid-column: 1 \/ -1/);
      expect(flat(css)).toMatch(/\.layout \{[^}]*gap: var\(--section-gap\)/);
    });

    it('spans the chart 12 when the side column is empty', () => {
      expect(media(css, '(min-width: 1024px)')).toMatch(/\.layout:not\(:has\(\.side > \.slot:not\(:empty\)\)\) \.chart \{[^}]*grid-column: 1 \/ -1/);
    });

    it('640-1023: the facts cards under the chart, three columns', () => {
      const tablet = media(css, '(min-width: 640px) and (max-width: 1023px)');
      expect(tablet).toMatch(/\.side \{[^}]*grid-template-columns: repeat\(3, minmax\(0, 1fr\)\)/);
      expect(tablet).toMatch(/:host ::ng-deep \.facts > \[instrument-facts\] \{[^}]*display: contents/);
    });

    it('below 640: identity, ladder, lead, chart, facts, tabs, with the tab bar sticky under the app bar', () => {
      const ph = media(css, '(max-width: 639px)');
      expect(ph).toMatch(/\.side \{[^}]*display: contents/);
      const order = Object.fromEntries(['identity', 'ladder', 'lead', 'chart', 'facts', 'tabs']
        .map((r) => [r, Number(new RegExp(`\\.${r} \\{[^}]*order: (\\d+)`).exec(ph)?.[1])]));
      expect(order).toEqual({ identity: 1, ladder: 2, lead: 3, chart: 4, facts: 5, tabs: 6 });
      expect(ph).toMatch(/:host ::ng-deep \.tabs > \[instrument-tabs\] > :first-child \{[^}]*position: sticky;[^}]*top: var\(--topbar-h, 0px\)/);
    });
  });

  it('never carries the literal skeleton class (async-coverage G1)', () => {
    const src = readFileSync(join(process.cwd(), 'src/app/ui/instrument-layout.ts'), 'utf8');
    expect(src).not.toContain('skeleton');
  });
});

function ruleOf(css: string, selector: string): string {
  const at = flat(css).indexOf(`${selector} {`);
  return at < 0 ? '' : flat(css).slice(at, flat(css).indexOf('}', at));
}
```

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/instrument-layout.spec.ts`
Expected: FAIL — `./instrument-layout` not found.

- [ ] **Step 3: Implement `instrument-layout.ts` and its SCSS**

`instrument-layout.ts`: `@Component({ selector: 'sb-instrument-layout', changeDetection: OnPush, host: { '[class.phone]': 'phone()' }, styleUrl: './instrument-layout.component.scss', template })`
with the DOM from **Interfaces** (each region `<div class="<name> slot"><ng-content select="[instrument-<name>]" /></div>`,
lead and facts inside `<div class="side">`), and `readonly phone = inject(ViewportService).isPhone;`. A doc
comment names the six slots, the one-element-per-slot rule (a conditional lives inside the element), the
three width rules above, the visual-only phone reorder, and that consumers own which cards exist (a card
with nothing to say is not projected) and the phone disclosures (spec §2.3).

`instrument-layout.component.scss` (`@use '../../styles/breakpoints' as *;`), the rules the spec asserts:

- `:host { display: block; --instrument-chart-h: clamp(320px, 52vh, 640px); }`
- `.layout { display: flex; flex-direction: column; gap: var(--section-gap); min-width: 0; }`
- `.slot:empty { display: none; }`
- `.chart { height: var(--instrument-chart-h); min-width: 0; }` and `:host ::ng-deep .chart > * { height: 100%; }`
- `.side { display: flex; flex-direction: column; gap: var(--space-12); min-width: 0; }`
- `@include desktop-up`: `.layout { display: grid; grid-template-columns: repeat(12, minmax(0, 1fr)); align-items: start; }`,
  `.identity, .ladder, .tabs { grid-column: 1 / -1; }`, `.chart { grid-column: 1 / span 8; }`,
  `.side { grid-column: 9 / span 4; }`, `.layout:not(:has(.side > .slot:not(:empty))) .chart { grid-column: 1 / -1; }`
- `@include tablet-only`: `.side { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--space-12); }`,
  `:host ::ng-deep .facts > [instrument-facts] { display: contents; }`, `.facts { display: contents; }`
- `@include phone`: `:host { --instrument-chart-h: 300px; }`, `.side { display: contents; }`, `.identity { order: 1; }`,
  `.ladder { order: 2; }`, `.lead { order: 3; }`, `.chart { order: 4; }`, `.facts { order: 5; }`, `.tabs { order: 6; }`,
  `:host ::ng-deep .tabs > [instrument-tabs] > :first-child { position: sticky; top: var(--topbar-h, 0px); z-index: 1; background: var(--bg); }`

Write each selector list exactly as the test reads it (Sass keeps `.identity, .ladder, .tabs` on one line in
expanded output). No literal colours (`ui/scss-rules.spec.ts`).

- [ ] **Step 4: Run the specs**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/instrument-layout.spec.ts`
Expected: PASS, `0 failed`. Then the same with `--include src/app/ui/scss-rules.spec.ts` and
`--include src/app/ui/async-coverage.spec.ts`: PASS.

No route renders the layout yet (V278-17, V278-18 and V278-24 adopt it), so no layout audit runs in this
task; V278-17's audit covers it at 390, 768, 1023, 1024 and 1440.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/ui/instrument-layout.ts frontend/src/app/ui/instrument-layout.component.scss frontend/src/app/ui/instrument-layout.spec.ts
git commit -m "feat(v278): sb-instrument-layout, the shared identity, ladder, chart and facts layout"
```

