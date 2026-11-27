# v254 Part 5 — The live column fold strip, and the data table's row detail

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-26-v254-modals-drawers-and-toasts-design.md](../specs/2026-11-26-v254-modals-drawers-and-toasts-design.md) (§1.2, §1.3, §1.4)
**Index:** [2026-11-26-v254-modals-drawers-and-toasts_0-index.md](2026-11-26-v254-modals-drawers-and-toasts_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and the `## Handoff` decisions (8, 11, 12, 13, 14 above all) bind every task below.

Tasks V254-14 and V254-15. Run strictly in id order, after V254-13 (part 4b:
`sb-split-host` with its divider, Esc and focus return) and before V254-16
(Dashboard passes a `selection` to its positions table). The ledger is at
its 20-row cap: neither task may be split.

Every frontend path is the **post-v252/v253** form: component styles live in
sibling `<base>.component.scss` files via `styleUrl` (`shell/shell.css` is
`shell/shell.component.scss`; `ui/data-table/data-table.ts` reads
`data-table.component.scss`); specs read compiled CSS through
`componentCss('app/<path>.ts')` from `ui/testing/component-css.ts` (path
relative to `frontend/src/`); breakpoints and transitions only through the
`sb` mixins. Run one spec file at a time with
`node frontend/scripts/ng-test.mjs frontend --include <spec>`; never the
whole frontend run.

# Phase 5 — Shell fold and tables

### Task V254-14: Shell: fold the live column to a 56px strip while a split detail is open

**Model:** sonnet — one computed and one signal on an existing root service, a small presentational strip, and a template branch in the shell; every value is fixed by spec §1.2 and index Handoff 8, 11.

**Files:**
- Modify: `frontend/src/app/shell/live/dock-state.ts`, `frontend/src/app/shell/live/dock-state.spec.ts`
- Create: `frontend/src/app/shell/live/live-fold-strip.ts`, `frontend/src/app/shell/live/live-fold-strip.component.scss`, `frontend/src/app/shell/live/live-fold-strip.spec.ts`
- Modify: `frontend/src/app/shell/shell.html`, `frontend/src/app/shell/shell.ts`, `frontend/src/app/shell/shell.component.scss`, `frontend/src/app/shell/shell.spec.ts`

**Interfaces:**
- Consumes: V254-11 `SplitLayoutService` (`ui/split-layout.service.ts`: `foldLive: Signal<boolean>`, `claim(owner)`, `release(owner)`); V254-12 `FOLDED_LIVE_PX = 56` (`ui/split-host.ts`); existing `liveSummaryLabel` (`shell/live/live-edge-tab.ts`), `LiveWarning` (`shell/live/live-state.ts`), `Icon` (`ui/icon.ts`, names `info`, `risk`, `pending`), `LiveSheet` (`sb-live-sheet`).
- Produces:
  - `DockState.folded: Signal<boolean>` — `docked() && split.foldLive() && viewport.viewport() === 'lg'`, in that order (stubs without `viewport` never reach it).
  - `DockState.foldSheetOpen: WritableSignal<boolean>` — the folded column's sheet; `false` once `folded()` ends; `closeSheet()` clears it, `reveal()` sets it while folded.
  - `LiveFoldStrip` (`sb-live-fold-strip`): inputs `warnings = input<readonly LiveWarning[]>([])`, `heatText = input.required<string>()`, `awaitingCount = input<number | null>(null)` (as `sb-live-edge-tab`); output `expand = output<void>()`; one `button.fold-strip.sb-hit` (class `warn` with warnings), `aria-label` = `liveSummaryLabel(...)`.
  - Shell DOM: `aside.live-column.folded` (still `aside.live-column` for the audit's `dock` check) inside `.workspace-row.dock-folded` with `--dock-width: 56px`.

Rules (spec §1.2; Handoff 8, 11): fold only at `lg`; the strip replaces dock
or edge tab without writing the open preference; its tap and the alarm chip
(`reveal()`) open `sb-live-sheet` from the right; the split host's release
ends the fold, closes the sheet and restores the column.

- [ ] **Step 1: Write the failing `DockState` tests**

In `frontend/src/app/shell/live/dock-state.spec.ts`: import `Viewport` beside
`ViewportService` from `'../../ui/breakpoints'` and add
`import { SplitLayoutService } from '../../ui/split-layout.service';`; declare
`const vp = signal<Viewport>('lg');` beside `narrow`; add `vp.set('lg');` to
the `beforeEach`; change the stub to
`{ provide: ViewportService, useValue: { isNarrow: narrow, isPhone: signal(false), viewport: vp } }`.
Every existing case stays unchanged. Append, inside the outer `describe`:

```ts
  describe('the fold (spec v254 §1.2)', () => {
    const owner = {};
    const split = () => TestBed.inject(SplitLayoutService);

    it.each<[string, boolean, boolean, Viewport, boolean]>([
      ['docked, claimed, 1440', false, true, 'lg', true],
      ['not claimed', false, false, 'lg', false],
      ['1920: side by side, nothing folds', false, true, 'xl', false],
      ['below 1024: never docked', true, true, 'lg', false],
    ])('folds only while docked, claimed and at lg: %s', (_name, isNarrow, claimed, viewport, folded) => {
      narrow.set(isNarrow);
      vp.set(viewport);
      if (claimed) split().claim(owner);
      expect(dock.folded()).toBe(folded);
      split().release(owner);
    });

    it('closes the fold sheet when the detail releases the fold', () => {
      split().claim(owner);
      dock.foldSheetOpen.set(true);
      TestBed.tick();
      expect(dock.foldSheetOpen()).toBe(true);
      split().release(owner);
      TestBed.tick();
      expect(dock.foldSheetOpen()).toBe(false);
    });

    it('reveals the folded column as its sheet, without writing the dock preference', async () => {
      await go('/trades');
      split().claim(owner);
      dock.reveal();
      expect(dock.foldSheetOpen()).toBe(true);
      expect(prefs.update).not.toHaveBeenCalled();
      dock.closeSheet();
      expect(dock.foldSheetOpen()).toBe(false);
      split().release(owner);
    });
  });
```

- [ ] **Step 2: Write the failing strip spec**

`frontend/src/app/shell/live/live-fold-strip.spec.ts`:

```ts
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { FOLDED_LIVE_PX } from '../../ui/split-host';
import { componentCss } from '../../ui/testing/component-css';
import { liveSummaryLabel } from './live-edge-tab';
import { LiveFoldStrip } from './live-fold-strip';
import { LiveWarning } from './live-state';

const HEAT = 'Heat 2,010 € · 4.2% / 6%';

describe('LiveFoldStrip (spec v254 §1.2)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));

  function mount(warnings: LiveWarning[], awaitingCount: number | null = 3) {
    const fixture = TestBed.createComponent(LiveFoldStrip);
    fixture.componentRef.setInput('warnings', warnings);
    fixture.componentRef.setInput('heatText', HEAT);
    fixture.componentRef.setInput('awaitingCount', awaitingCount);
    fixture.detectChanges();
    const button = (fixture.nativeElement as HTMLElement).querySelector<HTMLButtonElement>('button.fold-strip')!;
    return { fixture, button };
  }

  it('shows the status dot, the heat and the awaiting count, each with an icon', () => {
    const { button } = mount([]);
    expect(button.querySelector('.dot')).not.toBeNull();
    expect(button.querySelector('.heat sb-icon')).not.toBeNull();
    expect(button.querySelector('.heat .figure')!.textContent!.trim()).toBe(HEAT);
    expect(button.querySelector('.awaiting sb-icon')).not.toBeNull();
    expect(button.querySelector('.awaiting .count')!.textContent!.trim()).toBe('3');
    expect(button.querySelector('.warnings')).toBeNull();
    expect(button.classList).not.toContain('warn');
  });

  it('tones itself and counts the warnings, naming each in its label', () => {
    const { button } = mount(['heat-near-cap', 'bot-down']);
    expect(button.classList).toContain('warn');
    expect(button.querySelector('.warnings .count')!.textContent!.trim()).toBe('2');
    expect(button.getAttribute('aria-label')).toBe(liveSummaryLabel(['heat-near-cap', 'bot-down'], HEAT, 3));
  });

  it('drops the awaiting item when the count is unknown', () => {
    const { button } = mount([], null);
    expect(button.querySelector('.awaiting')).toBeNull();
    expect(button.getAttribute('aria-label')).toBe(`Open the live dock. ${HEAT}`);
  });

  it('asks to expand on a tap', () => {
    const { fixture, button } = mount([]);
    let expanded = 0;
    fixture.componentInstance.expand.subscribe(() => (expanded += 1));
    button.click();
    expect(expanded).toBe(1);
  });

  it('is exactly the folded width, full height', () => {
    const css = componentCss('app/shell/live/live-fold-strip.ts');
    expect(css).toMatch(new RegExp(`\\.fold-strip\\s*\\{[^}]*width:\\s*${FOLDED_LIVE_PX}px`));
    expect(css).toMatch(/\.fold-strip\s*\{[^}]*height:\s*100%/);
  });
});
```

- [ ] **Step 3: Write the failing shell tests**

In `frontend/src/app/shell/shell.spec.ts` import `Viewport`,
`SplitLayoutService` (`../ui/split-layout.service`), `FOLDED_LIVE_PX`
(`../ui/split-host`) and, where missing, `componentCss`
(`../ui/testing/component-css`), `ComponentFixture`, `afterEach`,
`PreferencesStore`. In `describe('shell live dock (v203)')`
declare `const viewport = signal<Viewport>('lg');` beside `narrow`, add
`viewport.set('lg');` to its `beforeEach`, and change its override to
`{ useValue: { isPhone: phone, isNarrow: narrow, viewport } }`. Append inside
that `describe`, after its last case:

```ts
  describe('folded while a split detail is open (spec v254 §1.2)', () => {
    const owner = {};
    afterEach(() => TestBed.inject(SplitLayoutService).release(owner));

    async function fold(fixture: ComponentFixture<Shell>, claimed = true): Promise<void> {
      const split = TestBed.inject(SplitLayoutService);
      if (claimed) split.claim(owner); else split.release(owner);
      await settle(fixture);
    }

    it('folds the column to the strip at 1440 and restores it when the detail closes', async () => {
      const { fixture, el } = await mount('/dashboard');
      await fold(fixture);
      const row = el.querySelector('.workspace-row')!;
      expect(row.classList).toContain('dock-folded');
      expect(row.classList).not.toContain('dock-open');
      expect(row.querySelector(':scope > main.workspace + aside.live-column.folded[aria-label="Live"] > sb-live-fold-strip button.fold-strip')).not.toBeNull();
      expect(el.querySelector('aside.live-column sb-live-dock')).toBeNull();
      await fold(fixture, false);
      expect(row.classList).toContain('dock-open');
      expect(el.querySelector('aside.live-column.folded')).toBeNull();
      expect(el.querySelector('aside.live-column > sb-live-dock')).not.toBeNull();
      expect(TestBed.inject(PreferencesStore).values()['shell.dock']).toBeUndefined();
    });

    it('opens the folded column as a sheet from the right; closing the detail closes it', async () => {
      const { fixture, el } = await mount('/trades');
      await fold(fixture);
      el.querySelector<HTMLButtonElement>('button.fold-strip')!.click();
      await settle(fixture);
      const sheet = el.querySelector('sb-live-sheet [role=dialog]')!;
      expect(sheet.classList).toContain('right');
      expect(sheet.querySelector('sb-live-dock')).not.toBeNull();
      await fold(fixture, false);
      expect(el.querySelector('sb-live-sheet [role=dialog]')).toBeNull();
      expect(el.querySelector('aside.live-column > sb-live-edge-tab')).not.toBeNull();
    });

    it('never folds at 1920: list, detail and live column side by side', async () => {
      viewport.set('xl');
      const { fixture, el } = await mount('/dashboard');
      await fold(fixture);
      expect(el.querySelector('.workspace-row')!.classList).not.toContain('dock-folded');
      expect(el.querySelector('aside.live-column > sb-live-dock')).not.toBeNull();
    });

    it('opens the sheet from the alarm chip while folded', async () => {
      const { fixture, el, backend } = await mount('/trades');
      for (const request of backend.match((r) => r.url.endsWith('/system/scan'))) request.flush(scan(false));
      await fold(fixture);
      el.querySelector<HTMLButtonElement>('sb-alarm-chip button.alarm-chip')!.click();
      await settle(fixture);
      expect(el.querySelector('sb-live-sheet [role=dialog] sb-live-dock')).not.toBeNull();
    });

    it('sizes the folded column from the same token, at the split host width', () => {
      const css = componentCss('app/shell/shell.ts');
      expect(css).toMatch(new RegExp(`\\.dock-folded\\s*\\{[^}]*--dock-width:\\s*${FOLDED_LIVE_PX}px`));
    });
  });
```

- [ ] **Step 4: Run the three specs to see them fail**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/shell/live/dock-state.spec.ts \
  --include src/app/shell/live/live-fold-strip.spec.ts --include src/app/shell/shell.spec.ts
```
Expected: FAIL — `./live-fold-strip` missing; `dock.folded` and
`dock.foldSheetOpen` undefined; no `.dock-folded` rule.

- [ ] **Step 5: Add the fold to `DockState`**

`frontend/src/app/shell/live/dock-state.ts`: add
`import { SplitLayoutService } from '../../ui/split-layout.service';`. In the
class, after `private readonly sheet = signal(false);`:

```ts
  private readonly split = inject(SplitLayoutService);
```

After `readonly sheetOpen = this.sheet.asReadonly();`:

```ts
  /**
   * v254 §1.2: at 1440–1919 an open split detail folds the docked column to
   * its 56px strip. Read in this order: the short-circuit leaves the
   * viewport unread until a detail claims the fold. Never touches the
   * per-page open preference.
   */
  readonly folded = computed(() => this.docked() && this.split.foldLive() && this.viewport.viewport() === 'lg');
  /** The folded column opened as an overlay sheet from the right (the strip's tap). */
  readonly foldSheetOpen = signal(false);
```

In the constructor, after the existing `effect`:

```ts
    // Closing the detail restores the column (§1.2), so its sheet goes too.
    effect(() => {
      if (!this.folded()) untracked(() => this.foldSheetOpen.set(false));
    });
```

Replace `reveal()` and `closeSheet()`:

```ts
  /** What an alarm or a strip tap asks for: the docked dock open, the
   *  folded column's sheet, or the narrow sheet. */
  reveal(): void {
    if (!this.docked()) {
      this.openSheet();
      return;
    }
    if (this.folded()) {
      this.foldSheetOpen.set(true);
      return;
    }
    if (!this.open()) this.toggle();
  }

  closeSheet(): void {
    this.sheet.set(false);
    this.foldSheetOpen.set(false);
  }
```

- [ ] **Step 6: Create the strip**

`frontend/src/app/shell/live/live-fold-strip.ts`:

```ts
import { ChangeDetectionStrategy, Component, computed, input, output } from '@angular/core';

import { Icon } from '../../ui/icon';
import { liveSummaryLabel } from './live-edge-tab';
import { LiveWarning } from './live-state';

/** The live column folded beside a split detail (v254 §1.2): a 56px strip
 *  of icons and counts; its label names every warning; a tap opens the sheet. */
@Component({
  selector: 'sb-live-fold-strip',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Icon],
  styleUrl: './live-fold-strip.component.scss',
  template: `
    <button type="button" class="fold-strip sb-hit" [class.warn]="warn()" [attr.aria-label]="label()" (click)="expand.emit()">
      <span class="dot" aria-hidden="true"></span>
      @if (warn()) {
        <span class="item warnings" aria-hidden="true"><sb-icon name="info" title="" /><span class="count">{{ warnings().length }}</span></span>
      }
      <span class="item heat" aria-hidden="true"><sb-icon name="risk" title="" /><span class="figure">{{ heatText() }}</span></span>
      @if (awaitingCount() !== null) {
        <span class="item awaiting" aria-hidden="true"><sb-icon name="pending" title="" /><span class="count">{{ awaitingCount() }}</span></span>
      }
    </button>
  `,
})
export class LiveFoldStrip {
  readonly warnings = input<readonly LiveWarning[]>([]);
  readonly heatText = input.required<string>();
  readonly awaitingCount = input<number | null>(null);
  readonly expand = output<void>();

  protected readonly warn = computed(() => this.warnings().length > 0);
  protected readonly label = computed(() => liveSummaryLabel(this.warnings(), this.heatText(), this.awaitingCount()));
}
```

`frontend/src/app/shell/live/live-fold-strip.component.scss` (the edge tab's
look, widened to the fold; `56px` is `FOLDED_LIVE_PX`, pinned by the spec):

```scss
@use 'sb' as *;

:host { display: block; height: 100%; }

.fold-strip {
  display: flex; flex-direction: column; align-items: center; gap: var(--space-14);
  width: 56px; height: 100%; padding: var(--space-14) 0;
  border: 0; background: transparent; color: var(--text-secondary);
  font: inherit; font-size: var(--text-micro); cursor: pointer;
  @include transition(background, color);
}
.fold-strip:hover { background: var(--surface-raised); color: var(--text); }
.fold-strip:focus-visible { outline: 1px solid var(--accent); outline-offset: -2px; }

.dot { flex: none; width: 8px; height: 8px; border-radius: 50%; background: var(--pos); }
.item { display: flex; flex-direction: column; align-items: center; gap: var(--space-4); }
.figure { writing-mode: vertical-rl; transform: rotate(180deg); white-space: nowrap; font-variant-numeric: tabular-nums; }
.count { min-width: 20px; padding: 2px 4px; border-radius: var(--radius-sm); background: var(--surface-raised); color: var(--text); text-align: center; font-variant-numeric: tabular-nums; }

.warn { background: var(--warn-soft); color: var(--warn); }
.warn .dot { background: var(--warn); }
```

Token names as in `live-edge-tab.component.scss` if v252 renamed any.

- [ ] **Step 7: Wire the shell**

`frontend/src/app/shell/shell.ts`: add
`import { LiveFoldStrip } from './live/live-fold-strip';` and add
`LiveFoldStrip` to the `imports` array beside `LiveEdgeTab`.

`frontend/src/app/shell/shell.html`: replace the `workspace-row` opening tag
with

```html
    <div class="workspace-row" [class.dock-open]="dock.docked() && dock.open() && !dock.folded()"
         [class.dock-collapsed]="dock.docked() && !dock.open() && !dock.folded()"
         [class.dock-folded]="dock.folded()">
```

and the `@if (dock.docked()) { <aside class="live-column" …> … }` block with

```html
      @if (dock.docked()) {
        <!-- v254 §1.2: at 1440-1919 an open split detail folds the column
             to a 56px strip; still aside.live-column (index Handoff 8). -->
        <aside class="live-column" [class.folded]="dock.folded()" aria-label="Live">
          @if (dock.folded()) {
            <sb-live-fold-strip [warnings]="dockWarnings()" [heatText]="heatText()" [awaitingCount]="awaitingCount()"
                                (expand)="dock.foldSheetOpen.set(true)" />
          } @else if (dock.open()) {
            <sb-live-dock variant="docked" (close)="dock.toggle()" />
          } @else {
            <sb-live-edge-tab [warnings]="dockWarnings()" [heatText]="heatText()" [awaitingCount]="awaitingCount()"
                              (expand)="dock.toggle()" />
          }
        </aside>
      }
```

Replace the `sb-live-sheet` element (keep its comment and add the line
"v254: and, while folded, the column's sheet from the right"):

```html
  <sb-live-sheet [open]="(dock.sheetOpen() && !dock.docked()) || (dock.folded() && dock.foldSheetOpen())"
                 [side]="isPhone() ? 'bottom' : 'right'" (closed)="dock.closeSheet()" />
```

`frontend/src/app/shell/shell.component.scss`: after the `.dock-collapsed`
rule add

```scss
/* v254 §1.2: folded beside a split detail (FOLDED_LIVE_PX in ui/split-host.ts). */
.dock-folded { --dock-width: 56px; }
.live-column.folded { overflow-y: hidden; }
```

- [ ] **Step 8: Run the specs to see them pass, and the style gates**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/shell/live/dock-state.spec.ts \
  --include src/app/shell/live/live-fold-strip.spec.ts --include src/app/shell/shell.spec.ts \
  --include src/app/shell/live/live-edge-tab.spec.ts --include src/app/ui/style-rules.spec.ts \
  --include src/app/ui/scss-foundation.spec.ts
```
Expected: PASS, every existing case unchanged (style gate renamed by v252?
`git grep -ln rawMediaPx frontend/src`). V254-18's audit measures the fold.

- [ ] **Step 9: Commit**

```bash
git add frontend/src/app/shell/live/dock-state.ts frontend/src/app/shell/live/dock-state.spec.ts \
  frontend/src/app/shell/live/live-fold-strip.ts frontend/src/app/shell/live/live-fold-strip.component.scss \
  frontend/src/app/shell/live/live-fold-strip.spec.ts
git commit -m "feat(shell): DockState.folded and the 56px live fold strip (V254-14)"
git add frontend/src/app/shell/shell.html frontend/src/app/shell/shell.ts \
  frontend/src/app/shell/shell.component.scss frontend/src/app/shell/shell.spec.ts
git commit -m "feat(shell): fold the live column beside a split detail at 1440-1919 (V254-14)"
```

### Task V254-15: Data table: `rowDetail` at every width, `selection`, grid keyboard

**Model:** sonnet — new inputs on the load-bearing table with a fixed contract (index Handoff 12, 13, 14); the risk is regressing today's phone drawer, which the existing specs pin.

**Files:**
- Modify: `frontend/src/app/ui/data-table/data-table.ts`, `frontend/src/app/ui/data-table/data-table.component.scss`, `frontend/src/app/ui/data-table/data-table.spec.ts`
- `testing/reachability.ts` untouched: its selectors still match.

**Interfaces:**
- Consumes: V254-11 `SelectionModel` (`ui/selection.ts`: `ids`, `selected`, `vanished`, `select`, `next`, `prev`, `clear`); V254-12/13 `SplitHost` (`sb-split-host`: `selection`, `heading`, `pageKey`, `drawerClass`; `[split-list]`; Esc closes in split view and refocuses what was focused at open), `SplitDetail` (`ng-template[sbSplitDetail]`, context `{ $implicit: string }`); V254-2 `viewportStub`.
- Produces (V254-16 passes `selection` from Dashboard's positions table):
  - `DataTable.rowDetail = input<TemplateRef<{ $implicit: T }> | null>(null)`
  - `DataTable.selection = input<SelectionModel | null>(null)`
  - with a selection in play (page-given, or the table's own under `rowDetail`): `<table role="grid" tabindex="0" aria-activedescendant="row-<key>">`, rows `id="row-<rowKey>"`, `aria-selected`, class `selected`; the scroller loses its own `tabindex` (the grid is the tab stop). Without one, the DOM is today's.

Behaviour (spec §1.2–§1.4; index Handoff 12, 13, 14):

- `rowDetail`: the table sits in `sb-split-host` (`drawerClass="row-drawer"`); a row click or compact tap selects. Phone: template, then today's column dump; 640–1439: template only; `phoneTap='emit'` only emits. Its own selection clears on `NavigationStart` and page change; a vanished row gets split-host's message, not v207's close.
- `selection` alone: the page owns the detail (V254-16); the table highlights and steps it.
- Grid keys act only when the table itself has focus, not `isStepKeyTarget` (it would claim every key inside a sideways-scrolling `.scroller`). A row click focuses the table first, so V254-13's Esc returns there.
- Neither input: v207 and the phone-only drawer exactly as today.

- [ ] **Step 1: Write the failing specs**

In `frontend/src/app/ui/data-table/data-table.spec.ts` add imports:
`import { ViewportService } from '../breakpoints';` (beside `Viewport`),
`import { provideMotion } from '../motion/motion.service';`,
`import { SelectionModel } from '../selection';`,
`import { viewportStub } from '../testing/viewport-stub';`, and `PhoneTap`
if the types import lacks it. Append at the end of the file:

```ts
@Component({
  imports: [DataTable],
  template: `
    <ng-template #actionCell><button type="button" class="action">Close</button></ng-template>
    <ng-template #detail let-row><p class="detail-text">{{ row.ticker }} detail</p></ng-template>
    <sb-data-table [rows]="rows()" [columns]="columns()" [visible]="visible" [rowKey]="rowKey"
      [rowDetail]="withDetail() ? detail : null" [selection]="selection()" [phoneTap]="phoneTap()"
      (rowActivate)="activated.push($event.id)" />
  `,
})
class DetailHost {
  readonly rows = signal<Row[]>(ROWS);
  readonly withDetail = signal(true);
  readonly selection = signal<SelectionModel | null>(null);
  readonly phoneTap = signal<PhoneTap>('drawer');
  readonly activated: string[] = [];
  readonly visible = ['ticker', 'pnl', 'held', 'action'];
  readonly rowKey = (row: Row) => row.id;
  private readonly actionCell = viewChild.required<TemplateRef<RowContext<Row>>>('actionCell');
  readonly columns = computed<ColumnDef<Row>[]>(() => [
    { key: 'ticker', header: 'Ticker', value: (row) => row.ticker, compact: { line: 1, order: 1 } },
    { key: 'pnl', header: 'P&L %', value: (row) => row.pnl, numeric: true, compact: { line: 1, order: 2 } },
    { key: 'held', header: 'Held', value: (row) => row.held },
    { key: 'action', header: '', cell: this.actionCell() },
  ]);
}

describe('DataTable row detail at every width (spec v254 §1.2-§1.4)', () => {
  let fixture: ComponentFixture<DetailHost>;
  const observers: ResizeObserverCallback[] = [];
  const el = () => fixture.nativeElement as HTMLElement;
  const q = <E extends Element>(selector: string) => el().querySelector<E>(selector);
  const rowEl = (index: number) => el().querySelectorAll<HTMLTableRowElement>('tbody tr.row')[index];
  const grid = () => q<HTMLTableElement>('table')!;
  const drawerOpen = () => q<HTMLDialogElement>('sb-drawer.row-drawer dialog')?.open ?? false;
  const detect = () => fixture.detectChanges();
  function key(name: string, target: Element = grid()): void {
    target.dispatchEvent(new KeyboardEvent('keydown', { key: name, bubbles: true, cancelable: true }));
    detect();
  }
  function mount(viewport: Viewport, width = 1000): DetailHost {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(), provideMotion(false), provideRouter([{ path: 'away', children: [] }]),
        { provide: ViewportService, useValue: viewportStub(viewport, { finePointer: true }) },
      ],
    });
    fixture = TestBed.createComponent(DetailHost);
    detect();
    for (const callback of observers) callback([{ contentRect: { width } } as ResizeObserverEntry], {} as ResizeObserver);
    detect();
    return fixture.componentInstance;
  }
  function pageSelection(host: DetailHost): SelectionModel {
    const selection = new SelectionModel(signal(['a', 'b', 'c']));
    host.withDetail.set(false);
    host.selection.set(selection);
    detect();
    return selection;
  }

  beforeEach(() => {
    installDialogPolyfill();
    observers.length = 0;
    vi.stubGlobal('ResizeObserver', class {
      constructor(callback: ResizeObserverCallback) { observers.push(callback); }
      observe(): void {}
      disconnect(): void {}
    });
  });
  afterEach(() => { vi.unstubAllGlobals(); localStorage.clear(); });

  it('opens the detail in the row drawer at desktop width, template only, and still emits', () => {
    const host = mount('md');
    rowEl(1).click();
    detect();
    expect(drawerOpen()).toBe(true);
    expect(q('sb-drawer.row-drawer h2')!.textContent!.trim()).toBe('MSFT');
    expect(q('sb-drawer.row-drawer .detail-text')!.textContent).toBe('MSFT detail');
    expect(q('sb-drawer.row-drawer dl.drawer-fields')).toBeNull();
    expect(host.activated).toEqual(['b']);
  });

  it('shows the detail beside the list from 1440, follows ↑/↓, and Esc returns to the grid', () => {
    mount('xl', 1500);
    rowEl(0).click();
    detect();
    expect(q('sb-split-host .list table')).not.toBeNull();
    expect(q('section.pane[role=region] .detail-text')!.textContent).toBe('AAPL detail');
    expect(q('sb-drawer')).toBeNull();
    expect(document.activeElement).toBe(grid());
    key('ArrowDown');
    expect(q('section.pane .detail-text')!.textContent).toBe('MSFT detail');
    expect(grid().getAttribute('aria-activedescendant')).toBe('row-b');
    key('Escape');
    expect(q('section.pane')).toBeNull();
    expect(document.activeElement).toBe(grid());
  });

  it('keeps the column dump after the detail on a phone, so reachability finds every column', () => {
    const host = mount('xs');
    openRowDrawer(el(), 0);
    detect();
    expect(drawerOpen()).toBe(true);
    expect(q('sb-drawer.row-drawer .detail-text')!.textContent).toBe('AAPL detail');
    expect([...compactKeys(el()), ...drawerKeys(el())]).toEqual(expect.arrayContaining(['ticker', 'pnl', 'held']));
    expect(host.activated).toEqual([]);
  });

  it("only emits under phoneTap 'emit'", () => {
    const host = mount('xs');
    host.phoneTap.set('emit');
    detect();
    openRowDrawer(el(), 1);
    detect();
    expect(host.activated).toEqual(['b']);
    expect(drawerOpen()).toBe(false);
  });

  it('shows the vanished message when the open row leaves, and the detail when it returns', () => {
    const host = mount('md');
    rowEl(1).click();
    detect();
    host.rows.set(ROWS.filter((row) => row.id !== 'b'));
    detect();
    expect(drawerOpen()).toBe(true);
    expect(q('sb-drawer.row-drawer .vanished')!.textContent).toContain('This item is no longer in the list');
    host.rows.set(ROWS);
    detect();
    expect(q('sb-drawer.row-drawer .detail-text')!.textContent).toBe('MSFT detail');
  });

  it('closes its own detail on navigation', async () => {
    mount('md');
    rowEl(0).click();
    detect();
    await TestBed.inject(Router).navigateByUrl('/away');
    detect();
    expect(drawerOpen()).toBe(false);
  });

  it('is a keyboard grid over a page-owned selection; the page owns the detail', () => {
    const selection = pageSelection(mount('md'));
    expect([grid().getAttribute('role'), grid().getAttribute('tabindex')]).toEqual(['grid', '0']);
    expect(q('.scroller')!.hasAttribute('tabindex')).toBe(false);
    key('ArrowDown');
    expect(selection.selected()).toBe('a');
    key('ArrowDown');
    expect([selection.selected(), grid().getAttribute('aria-activedescendant'), rowEl(1).id]).toEqual(['b', 'row-b', 'row-b']);
    expect([rowEl(0), rowEl(1)].map((row) => row.getAttribute('aria-selected'))).toEqual(['false', 'true']);
    expect(rowEl(1).classList).toContain('selected');
    key('ArrowUp');
    expect(selection.selected()).toBe('a');
    expect(q('sb-drawer')).toBeNull();
    expect(q('sb-split-host')).toBeNull();
  });

  it('starts from the last row on ↑ and ignores arrows from a control inside a row', () => {
    const selection = pageSelection(mount('md'));
    key('ArrowDown', rowEl(0).querySelector('button.action')!);
    expect(selection.selected()).toBeNull();
    key('ArrowUp');
    expect(selection.selected()).toBe('c');
  });

  it('keeps today\'s behaviour with neither input: no grid, no ids, no detail at desktop width', () => {
    const host = mount('md');
    host.withDetail.set(false);
    detect();
    rowEl(0).click();
    detect();
    expect([grid().hasAttribute('role'), grid().hasAttribute('tabindex'), rowEl(0).hasAttribute('id')]).toEqual([false, false, false]);
    expect(q('.scroller')!.getAttribute('tabindex')).toBe('0');
    expect(q('sb-drawer')).toBeNull();
    expect(host.activated).toEqual(['a']);
  });
});
```

If `ComponentFixture`, `afterEach` or `vi` are not imported yet, add them to
the existing `@angular/core/testing` and `vitest` imports.

- [ ] **Step 2: Run it to see it fail**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/data-table/data-table.spec.ts
```
Expected: FAIL — `rowDetail` and `selection` are not inputs of `sb-data-table`.

- [ ] **Step 3: Implement**

`frontend/src/app/ui/data-table/data-table.ts`. Imports: add
`import { SelectionModel } from '../selection';` and
`import { SplitDetail, SplitHost } from '../split-host';`; add `SplitDetail`
and `SplitHost` to the component's `imports`. Below `PIN_KEYS`:

```ts
/** ↑/↓ on a grid table (spec v254 §1.2); ←/→ stay the row's own. */
const GRID_STEP: Readonly<Record<string, 1 | -1>> = { ArrowDown: 1, ArrowUp: -1 };
```

Template, four edits:

1. Wrap the whole `<div class="wrap" …> … </div>` (through the pager's
   closing `</div>`) in `<ng-template #listTpl> … </ng-template>` and put in
   front of it:

```html
    <!-- v254 §1.3: a rowDetail table opens its detail at every width. -->
    @if (rowDetail(); as detailTpl) {
      <sb-split-host [selection]="detailSelection()" [heading]="detailHeading()" [pageKey]="detailKey()" drawerClass="row-drawer">
        <div split-list><ng-container [ngTemplateOutlet]="listTpl" /></div>
        <ng-template sbSplitDetail let-id>
          @if (rowFor(id); as row) {
            <div class="detail-body"><ng-container [ngTemplateOutlet]="detailTpl" [ngTemplateOutletContext]="{ $implicit: row }" /></div>
            @if (compact()) { <ng-container [ngTemplateOutlet]="rowDump" [ngTemplateOutletContext]="{ $implicit: row }" /> }
          }
        </ng-template>
      </sb-split-host>
    } @else {
      <ng-container [ngTemplateOutlet]="listTpl" />
    }
```

2. In the list: `<div class="scroller" tabindex="0">` becomes
   `<div class="scroller" [attr.tabindex]="gridSelection() ? null : 0">`;
   `<table>` becomes

```html
      <table [attr.role]="gridSelection() ? 'grid' : null" [attr.tabindex]="gridSelection() ? 0 : null"
             [attr.aria-activedescendant]="activeRowId()" (keydown)="onGridKeydown($event)">
```

   and the body row gains three bindings:

```html
            <tr class="row" [class]="rowClass()(row)" [class.selected]="isSelected(row)"
                [attr.id]="gridSelection() ? 'row-' + rowKey()(row) : null"
                [attr.aria-selected]="gridSelection() ? isSelected(row) : null" (click)="activate(row, $event)">
```

3. The legacy drawer: its condition becomes
   `@if (rowDetail() === null && phoneTap() === 'drawer' && (compact() || drawerRow() !== null))`
   and its body `@if (drawerRow(); as row) { <ng-container [ngTemplateOutlet]="rowDump" [ngTemplateOutletContext]="{ $implicit: row }" /> }`.

4. Move the old body (the `dl.drawer-fields`, `.drawer-expansion` and link)
   unchanged into a new template beside `#footerTemplate`, the link now per row:

```html
    <!-- The phone column dump (v179 §6a.4): the row drawer's body, and a
         rowDetail table's phone detail after its template (v254 Handoff 14). -->
    <ng-template #rowDump let-row>
      <dl class="drawer-fields">
        @for (col of drawerFields(); track col.key) {
          <div class="drawer-field" [attr.data-col]="col.key">
            <dt class="sb-label">{{ col.header || 'Actions' }}</dt>
            <dd [class.num]="col.numeric">
              <ng-container [ngTemplateOutlet]="cellTemplate" [ngTemplateOutletContext]="{ $implicit: col, row: row }" />
            </dd>
          </div>
        }
      </dl>
      @if (expansion(); as expansionTemplate) {
        <div class="drawer-expansion">
          <ng-container [ngTemplateOutlet]="expansionTemplate" [ngTemplateOutletContext]="{ $implicit: row }" />
        </div>
      }
      @if (linkFor(row); as link) {
        <a class="drawer-detail-link" [routerLink]="link.commands" (click)="closeRowViews()">{{ link.label }}</a>
      }
    </ng-template>
```

Class: delete the `drawerLink` computed (template-only reader). After
`drawerHeading` add:

```ts
  /** v254 §1.3: the row's detail, opened at every width through sb-split-host.
   *  Null keeps the phone-only row drawer above, unchanged. */
  readonly rowDetail = input<TemplateRef<{ $implicit: T }> | null>(null);
  /** A page-owned selection (v254 §1.2): the table highlights it and steps it
   *  with ↑/↓; a rowDetail table without one uses its own. */
  readonly selection = input<SelectionModel | null>(null);

  private readonly rowIds = computed(() => this.shownRows().map((row) => this.rowKey()(row)));
  private readonly ownSelection = new SelectionModel(this.rowIds);
  protected readonly detailSelection = computed(() => this.selection() ?? this.ownSelection);
  /** The selection the grid drives, or null for a plain table. */
  protected readonly gridSelection = computed(() => (this.rowDetail() ? this.detailSelection() : this.selection()));
  protected readonly activeRowId = computed(() => {
    const selection = this.gridSelection();
    const id = selection?.selected() ?? null;
    return id === null || selection!.vanished() ? null : `row-${id}`;
  });
  protected readonly detailHeading = computed(() => {
    const row = this.rowFor(this.detailSelection().selected());
    return row === null ? '' : this.rowLabel(row);
  });
  /** Names the remembered divider position (V254-13). */
  protected readonly detailKey = computed(() => `table.${this.clientPaging() ?? 'rows'}`);

  protected rowFor(id: string | null): T | null {
    return id === null ? null : (this.rows().find((row) => this.rowKey()(row) === id) ?? null);
  }

  protected isSelected(row: T): boolean {
    return this.gridSelection()?.selected() === this.rowKey()(row);
  }

  protected linkFor(row: T): DetailLink | null {
    const link = this.detailLink();
    return link === null ? null : link(row);
  }

  /** Closes the table's own row views: the phone drawer and its own detail. */
  protected closeRowViews(): void {
    this.drawerRow.set(null);
    this.ownSelection.clear();
  }

  /** ↑/↓ on the focused grid; keys from a control inside it stay the control's. */
  protected onGridKeydown(event: KeyboardEvent): void {
    const selection = this.gridSelection();
    const step = GRID_STEP[event.key];
    if (selection === null || step === undefined || event.target !== event.currentTarget) return;
    event.preventDefault();
    if (selection.selected() === null) {
      const ids = selection.ids();
      const first = step > 0 ? ids[0] : ids[ids.length - 1];
      if (first !== undefined) selection.select(first);
    } else if (step > 0) {
      selection.next();
    } else {
      selection.prev();
    }
  }
```

`onCompactTap`: between the `'emit'` branch and `this.drawerRow.set(row);`
insert

```ts
    if (this.rowDetail() !== null) {
      this.detailSelection().select(this.rowKey()(row));
      return;
    }
```

`activate`: replace its last line `this.rowActivate.emit(row);` with

```ts
    const selection = this.gridSelection();
    if (selection !== null) {
      // Focus first: Esc in split view hands focus back here (V254-13).
      (event.currentTarget as HTMLElement | null)?.closest<HTMLElement>('table')?.focus({ preventScroll: true });
      selection.select(this.rowKey()(row));
    }
    this.rowActivate.emit(row);
```

and in its doc comment replace "Activation is mouse-only by design." with
"Activation is mouse-only unless the table has a selection, which makes it
a keyboard grid (v254)." In `onPage` replace `this.drawerRow.set(null);`, and
in the `NavigationStart` subscription `this.drawerRow.set(null)`, with
`this.closeRowViews()`. Any `rowAttention`/`markSeen` line V253-14 put in
`activate` or `onCompactTap` stays first in its method.

`frontend/src/app/ui/data-table/data-table.component.scss`, at the end (the
`anyComponentStyle` budget is never raised; these are two short rules):

```scss
/* v254 §1.2: a table with a selection is a grid; its selected row shows it. */
table[role='grid']:focus-visible { outline: 1px solid var(--accent); outline-offset: -1px; }
tbody tr.row.selected > td { background: var(--accent-soft); }
```

- [ ] **Step 4: Run the specs to see them pass, and the neighbours**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/data-table/data-table.spec.ts \
  --include src/app/ui/data-table/data-table.client-paging.spec.ts --include src/app/ui/data-table/compact.spec.ts \
  --include src/app/ui/style-rules.spec.ts
```
Expected: PASS, every existing case unchanged. Also `--include` three
workspace specs from `git grep -ln openRowDrawer frontend/src/app/workspaces`;
a failure means today's DOM changed for a plain table: fix the table, never
those specs.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/ui/data-table/data-table.ts frontend/src/app/ui/data-table/data-table.component.scss \
  frontend/src/app/ui/data-table/data-table.spec.ts
git commit -m "feat(ui): data-table rowDetail at every width, selection and grid keys (V254-15)"
```

