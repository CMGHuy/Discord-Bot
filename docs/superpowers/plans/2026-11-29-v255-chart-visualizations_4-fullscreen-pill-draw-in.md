# v255 — Chart visualizations, plan A, part 4: fullscreen over the detail, live price pill, canvas draw-in

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-26-v255-chart-visualizations-design.md](../specs/2026-11-26-v255-chart-visualizations-design.md) (§4, Tests: Toolbar, Reduced motion)
**Index:** [2026-11-29-v255-chart-visualizations_0-index.md](2026-11-29-v255-chart-visualizations_0-index.md) — Global Constraints, Parallelisation, the task ledger and the Handoff (12 fullscreen and Back, 13 canvas draw-in, 2 flash under reduced motion, 19–20 part-3 interfaces) apply to every task here.

Tasks: V255-12, V255-12b, V255-13, V255-14, in that order (all three edit `plan-chart.ts` or `trade-chart.ts` after the previous one). The tree these tasks start from is the one parts 1–3b leave: `TradeChart` with V255-9's inputs and repaint effect, V255-9b's template (strip → `.plot` → ruler), V255-11's `visibleFor(chartKey)`, and V255-11b's toolbars in `plan-chart.ts` and `ticker-detail.ts` with ⤢ unbound.

Part-4 decisions (inside the ledger, filled from the code):

- **The fullscreen content is an `<ng-template>`.** Angular instantiates projected `<ng-content>` eagerly, so a second `TradeChart` projected plainly would exist (zero-sized) from page load. `ChartFullscreen` reads `contentChild(TemplateRef)` and stamps it only while open: the second chart is created on open and destroyed on close (Handoff 12).
- **"Own entry on top" is tracked by `history.length`, not only by `history.state`.** The router's same-URL refresh (`RouteRefreshService` → `navigateByUrl`) calls `replaceState` and drops the state key; the entry is still ours. ✕/Esc call `history.back()` only while the entry we pushed has not been popped and nothing was pushed above it (`history.length` unchanged since the push). `popstate` closes the dialog; a `popstate` landing on our own state (Forward) is ignored.
- **Inside fullscreen** the toolbar shows the overlay toggles under key `'fullscreen'` and no range pills (a range change reloads `ChartStore`, which would refit the page chart behind the dialog); its ⤢ closes the fullscreen.
- **The pill's arrow compares with the previous live tick** (`linkedSignal`, no effect), matching the flash colour; the pill replaces the candle series' own last-value label while shown. `TradeChart` reads `LiveValuesStore` and `CLOCK` lazily, only when `live` is true, so the many hosts and specs that never set `live` need no new providers.
- **Canvas draw-in runs only where no `sb-chart-container` already reveals the chart.** `ChartContainer`'s surface carries v168's inset draw-in for every framed chart; `TradeChart` gives its `.plot` the `'canvas'` shape only when it is not inside one (the fullscreen chart), and `sb-time-series` (never framed: the overview's equity and drawdown) always.

### Task V255-12: Fullscreen overlay and phone sheet stacked over the detail, Back closes only it

**Model:** sonnet — one new dialog component with a fixed history contract; the traps (eager projection, router `replaceState`, never `back()` on destroy) are spelled out and pinned by tests.

Split at 20 KB: this task builds `sb-chart-fullscreen`; V255-12b binds it into the two chart hosts.

**Files:**
- Create: `frontend/src/app/ui/chart/chart-fullscreen.ts`
- Create: `frontend/src/app/ui/chart/chart-fullscreen.component.scss`
- Create: `frontend/src/app/ui/chart/chart-fullscreen.spec.ts`

**Interfaces:**
- Consumes: V254-2 `ViewportService.isPhone`, `viewportStub(viewport, { finePointer })`; v252 `componentCss(tsSrcRelPath)`; `installDialogPolyfill()` (`frontend/src/app/testing/dialog-polyfill.ts`, exists).
- Produces (V255-12b binds it into the hosts; V255-15 audits it; plan v257 reuses it for the overview pair):
  - `export const FULLSCREEN_STATE_KEY = 'sbChartFullscreen'`.
  - `ChartFullscreen` (`sb-chart-fullscreen`): `open = model(false)`, `label = input.required<string>()`; its content is the component's `<ng-template>` child, stamped only while open, inside `.body`, a two-row grid (`auto`, then `minmax(0, 1fr)`: a toolbar, then the chart).

Rules (spec §4, Handoff 12, Review Focus 3 and 4): `showModal()` puts the dialog in the top layer, so it stacks above v254's detail `<dialog>` with no z-index. Opening pushes one history entry (`{ ...history.state, sbChartFullscreen: true }`, same URL). `popstate` closes the dialog (the browser already removed the entry). ✕ and Esc close and call `history.back()` only while the pushed entry is still on top: not yet popped, and `history.length` unchanged since the push (the router's same-URL refresh `replaceState`s our entry and drops the key, but it is still ours). Destroy never calls `back()` (a route change would be undone). The detail under it is never touched, so its scroll and selection stay. Phone: the sheet rises (`sb-sheet-in`); from 640px it pops in (`sb-pop-in`); both already fall back to a fade inside the one reduced-motion block (V253-5).

- [ ] **Step 1: Write the failing component spec**

Create `frontend/src/app/ui/chart/chart-fullscreen.spec.ts`:

```ts
import { Component, provideZonelessChangeDetection, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { installDialogPolyfill } from '../../testing/dialog-polyfill';
import { Viewport, ViewportService } from '../breakpoints';
import { componentCss } from '../testing/component-css';
import { viewportStub } from '../testing/viewport-stub';
import { ChartFullscreen, FULLSCREEN_STATE_KEY } from './chart-fullscreen';

installDialogPolyfill();

/** A detail sheet (v254's drawer is a modal <dialog> too) with the fullscreen beside it. */
@Component({
  imports: [ChartFullscreen],
  template: `
    <dialog class="detail"><p class="row">selected row</p></dialog>
    <sb-chart-fullscreen [(open)]="open" label="AAPL — daily">
      <ng-template><p class="content">second chart</p></ng-template>
    </sb-chart-fullscreen>
  `,
})
class Host {
  readonly open = signal(false);
}

function mount(viewport: Viewport = 'lg') {
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(),
      { provide: ViewportService, useValue: viewportStub(viewport, { finePointer: viewport !== 'xs' }) },
    ],
  });
  const fixture = TestBed.createComponent(Host);
  fixture.detectChanges();
  const el = fixture.nativeElement as HTMLElement;
  const sheet = () => el.querySelector('sb-chart-fullscreen dialog') as HTMLDialogElement;
  const content = () => el.querySelector('.content');
  const set = (open: boolean) => {
    fixture.componentInstance.open.set(open);
    fixture.detectChanges();
  };
  const clickClose = () => {
    el.querySelector<HTMLButtonElement>('sb-chart-fullscreen .close')!.click();
    fixture.detectChanges();
  };
  const pop = (state: unknown) => {
    window.dispatchEvent(new PopStateEvent('popstate', { state }));
    fixture.detectChanges();
  };
  return { fixture, el, sheet, content, set, clickClose, pop };
}

describe('ChartFullscreen (v255 §4, Handoff 12)', () => {
  let back: ReturnType<typeof vi.spyOn>;

  beforeEach(() => {
    history.replaceState(null, '');
    back = vi.spyOn(window.history, 'back').mockImplementation(() => undefined);
  });
  afterEach(() => back.mockRestore());

  it('stamps nothing while closed', () => {
    const { sheet, content } = mount();
    expect(sheet().open).toBe(false);
    expect(content()).toBeNull();
  });

  it('opens as a modal dialog, stamps its content and pushes one history entry on the same URL', () => {
    const { sheet, content, set } = mount();
    const before = history.length;
    const url = location.href;
    set(true);
    expect(sheet().open).toBe(true);
    expect(content()?.textContent).toBe('second chart');
    expect(history.length).toBe(before + 1);
    expect(history.state).toMatchObject({ [FULLSCREEN_STATE_KEY]: true });
    expect(location.href).toBe(url);
  });

  it('✕ closes it, destroys the content and steps back over its own entry', () => {
    const { fixture, sheet, content, set, clickClose } = mount();
    set(true);
    clickClose();
    expect([sheet().open, content(), fixture.componentInstance.open()]).toEqual([false, null, false]);
    expect(back).toHaveBeenCalledTimes(1);
  });

  it('routes Esc through the same close', () => {
    const { fixture, sheet, set } = mount();
    set(true);
    const cancel = new Event('cancel', { cancelable: true });
    sheet().dispatchEvent(cancel);
    fixture.detectChanges();
    expect(cancel.defaultPrevented).toBe(true);
    expect(sheet().open).toBe(false);
    expect(back).toHaveBeenCalledTimes(1);
  });

  it('Back closes only the fullscreen: the detail sheet under it stays open with its row (Review Focus 4)', () => {
    const { fixture, el, sheet, set, pop } = mount('xs');
    const detail = el.querySelector('dialog.detail') as HTMLDialogElement;
    detail.showModal();
    const row = detail.querySelector('.row');
    set(true);
    pop(null);
    expect(sheet().open).toBe(false);
    expect(fixture.componentInstance.open()).toBe(false);
    expect(back).not.toHaveBeenCalled();
    expect(detail.open).toBe(true);
    expect(detail.querySelector('.row')).toBe(row);
  });

  it('ignores popstate while closed, and a Forward step onto its own entry', () => {
    const { fixture, sheet, set, pop } = mount();
    pop(null);
    expect(fixture.componentInstance.open()).toBe(false);
    set(true);
    pop({ [FULLSCREEN_STATE_KEY]: true });
    expect(sheet().open).toBe(true);
  });

  it('does not step back when another entry was pushed above its own', () => {
    const { set, clickClose } = mount();
    set(true);
    history.pushState({ other: true }, '');
    clickClose();
    expect(back).not.toHaveBeenCalled();
  });

  it('still steps back after a same-URL refresh replaced its entry (router replaceState)', () => {
    const { set, clickClose } = mount();
    set(true);
    history.replaceState({ navigationId: 7 }, '');
    clickClose();
    expect(back).toHaveBeenCalledTimes(1);
  });

  it('never steps back when destroyed while open (a route change must not be undone)', () => {
    const { fixture, set } = mount();
    set(true);
    fixture.destroy();
    expect(back).not.toHaveBeenCalled();
  });

  it('rises as a sheet on a phone and pops in from 640px', () => {
    expect(mount('xs').sheet().classList).toContain('sb-sheet-in');
    TestBed.resetTestingModule();
    const wide = mount('lg').sheet().classList;
    expect([wide.contains('sb-pop-in'), wide.contains('sb-sheet-in')]).toEqual([true, false]);
  });

  it('names the dialog, gives ✕ a 44px target and covers the viewport', () => {
    const { sheet, el } = mount();
    expect(sheet().getAttribute('aria-label')).toBe('AAPL — daily');
    expect(el.querySelector('.close')?.getAttribute('aria-label')).toBe('Close fullscreen');
    const css = componentCss('app/ui/chart/chart-fullscreen.ts');
    expect(css).toMatch(/\.close[^{]*\{[^}]*min-width:\s*44px;[^}]*min-height:\s*44px;/);
    expect(css).toMatch(/\.sheet[^{]*\{[^}]*width:\s*100%;[^}]*height:\s*100%;/);
    expect(css).toMatch(/\.body[^{]*\{[^}]*grid-template-rows:\s*auto minmax\(0,\s*1fr\);/);
  });
});
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/chart-fullscreen.spec.ts`
Expected: FAIL — `./chart-fullscreen` does not exist.

- [ ] **Step 2: Implement the component**

Create `frontend/src/app/ui/chart/chart-fullscreen.ts`:

```ts
import { NgTemplateOutlet } from '@angular/common';
import {
  ChangeDetectionStrategy,
  Component,
  DOCUMENT,
  DestroyRef,
  ElementRef,
  TemplateRef,
  contentChild,
  effect,
  inject,
  input,
  model,
  untracked,
  viewChild,
} from '@angular/core';

import { ViewportService } from '../breakpoints';

/** The key this component adds to the history entry it pushes. */
export const FULLSCREEN_STATE_KEY = 'sbChartFullscreen';

function isOurs(state: unknown): boolean {
  return typeof state === 'object' && state !== null
    && (state as Record<string, unknown>)[FULLSCREEN_STATE_KEY] === true;
}

/**
 * v255 §4, Handoff 12 -- a chart at full size, above everything.
 *
 * A modal `<dialog>`: `showModal()` puts it in the top layer, so it stacks
 * above v254's detail `<dialog>` with no z-index, and the browser owns focus,
 * Esc and the inert background. Content is the `<ng-template>` child, stamped
 * only while open: plain `<ng-content>` is created eagerly, which would build
 * a zero-sized second chart at page load.
 *
 * Back: opening pushes one same-URL history entry; `popstate` closes the
 * dialog. ✕ and Esc close and step back over that entry only while it is
 * still on top (not popped, nothing pushed above it -- `history.length`
 * unchanged; the router's same-URL refresh may `replaceState` it, which drops
 * our key but leaves the entry ours). Destroy never steps back: a route
 * change would be undone.
 */
@Component({
  selector: 'sb-chart-fullscreen',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [NgTemplateOutlet],
  template: `
    <dialog #dialog class="sheet elev-overlay" [class.sb-sheet-in]="phone()" [class.sb-pop-in]="!phone()"
            [attr.aria-label]="label()" (cancel)="onCancel($event)" (close)="onClosed()">
      <div class="head">
        <h2 class="title">{{ label() }}</h2>
        <button type="button" class="close" aria-label="Close fullscreen" (click)="dismiss()">✕</button>
      </div>
      <div class="body">
        @if (open() && content(); as tpl) { <ng-container [ngTemplateOutlet]="tpl" /> }
      </div>
    </dialog>
  `,
  styleUrl: './chart-fullscreen.component.scss',
})
export class ChartFullscreen {
  readonly open = model(false);
  readonly label = input.required<string>();

  protected readonly content = contentChild(TemplateRef);
  protected readonly phone = inject(ViewportService).isPhone;
  private readonly dialog = viewChild<ElementRef<HTMLDialogElement>>('dialog');
  private readonly win = inject(DOCUMENT).defaultView;
  /** `history.length` right after our push; null when no entry of ours is on the stack. */
  private pushedAt: number | null = null;

  private readonly onPop = (event: PopStateEvent): void => {
    if (this.pushedAt === null || isOurs(event.state)) return;
    this.pushedAt = null; // the browser already took our entry off
    this.open.set(false);
  };

  constructor() {
    effect(() => {
      const open = this.open();
      const element = this.dialog()?.nativeElement;
      if (element) untracked(() => this.sync(element, open));
    });
    this.win?.addEventListener('popstate', this.onPop);
    inject(DestroyRef).onDestroy(() => {
      this.win?.removeEventListener('popstate', this.onPop);
      this.pushedAt = null;
    });
  }

  protected dismiss(): void {
    this.open.set(false);
  }

  /** Esc: prevented and routed through the same close as ✕. */
  protected onCancel(event: Event): void {
    event.preventDefault();
    this.dismiss();
  }

  /** The browser closed the dialog itself (a repeated Esc it would not let us cancel). */
  protected onClosed(): void {
    if (!this.open()) return;
    this.open.set(false);
    this.popOwn();
  }

  private sync(element: HTMLDialogElement, open: boolean): void {
    if (open && !element.open) {
      element.showModal();
      this.push();
    } else if (!open && element.open) {
      element.close();
      this.popOwn();
    }
  }

  private push(): void {
    const history = this.win?.history;
    if (!history) return;
    const state = typeof history.state === 'object' && history.state !== null ? history.state : {};
    history.pushState({ ...state, [FULLSCREEN_STATE_KEY]: true }, '');
    this.pushedAt = history.length;
  }

  private popOwn(): void {
    const history = this.win?.history;
    const onTop = this.pushedAt !== null && history?.length === this.pushedAt;
    this.pushedAt = null;
    if (onTop) history?.back();
  }
}
```

Create `frontend/src/app/ui/chart/chart-fullscreen.component.scss`:

```scss
@use 'sb' as *;

/* v255 §4: a modal <dialog> in the top layer covering the viewport at every
   width; on a phone it is the full-height sheet above the detail sheet. */
:host {
  display: contents;
}

.sheet {
  box-sizing: border-box;
  inset: 0;
  width: 100%;
  max-width: 100%;
  height: 100%;
  max-height: 100%;
  margin: 0;
  padding: 0;
  border: 0;
  background: var(--surface);
  color: var(--text);
}

.sheet[open] {
  display: flex;
  flex-direction: column;
}

.sheet::backdrop {
  background: var(--scrim);
}

.head {
  display: flex;
  align-items: center;
  gap: var(--space-8);
  padding: var(--space-4) var(--space-8) var(--space-4) var(--space-14);
  border-bottom: 1px solid var(--border);
}

.title {
  flex: 1 1 auto;
  min-width: 0;
  margin: 0;
  overflow: hidden;
  font-size: var(--text-body);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.close {
  min-width: 44px;
  min-height: 44px;
  border: 0;
  background: transparent;
  color: var(--text-secondary);
  font-size: var(--text-title);
  cursor: pointer;
}

.close:hover {
  color: var(--text);
}

/* The toolbar row, then the chart in what is left. */
.body {
  flex: 1 1 auto;
  min-height: 0;
  display: grid;
  grid-template-rows: auto minmax(0, 1fr);
  gap: var(--space-8);
  padding: var(--space-8) var(--space-14) var(--space-14);
}

@include phone {
  .head {
    padding-left: var(--space-8);
  }

  .body {
    padding: var(--space-4) var(--space-4) var(--space-8);
  }
}
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/chart-fullscreen.spec.ts`
Expected: PASS, 11 tests.

- [ ] **Step 3: Run the v252 style gates over the new stylesheet**

Run: `node frontend/scripts/ng-test.mjs frontend $(git ls-files 'frontend/src/app/ui/*guard*.spec.ts' 'frontend/src/app/ui/primitives.spec.ts' 'frontend/src/app/ui/radius.spec.ts' | sed 's#^frontend/#--include #')`
Expected: PASS, 0 failed. A gate that flags a raw value in `chart-fullscreen.component.scss` is fixed with the token or mixin the gate names (the 44px target stays 44px).

- [ ] **Step 4: Commit**

```bash
git add frontend/src/app/ui/chart/chart-fullscreen.ts frontend/src/app/ui/chart/chart-fullscreen.component.scss   frontend/src/app/ui/chart/chart-fullscreen.spec.ts
git commit -m "feat(ui): sb-chart-fullscreen -- a top-layer dialog whose Back closes only it (V255-12)"
```

### Task V255-12b: Fullscreen in the trade/plan chart and the ticker chart

**Model:** sonnet — binding a finished component into two hosts with fixed markup; the one trap (a range change in fullscreen refits the page chart) is decided below.

Split from V255-12 at 20 KB.

**Files:**
- Modify: `frontend/src/app/workspaces/trades/why/plan-chart.ts`
- Modify: `frontend/src/app/workspaces/trades/why/plan-chart.spec.ts`
- Modify: `frontend/src/app/workspaces/watchlist/ticker-detail.ts`
- Modify: `frontend/src/app/workspaces/watchlist/ticker-detail.spec.ts`

**Interfaces:**
- Consumes: V255-12 `ChartFullscreen` (`open` model, `label`, `<ng-template>` content); V255-11 `ChartToolbar` (`chartKey`, `layers`, `ranges`, `range` inputs; `fullscreen` output), `ChartRange`; V255-11b `PlanChart`/`TickerDetail` `layers()`, `setRange` and the toolbar above the chart; V255-9 `TradeChart.chartKey`; `installDialogPolyfill()`.
- Produces (V255-13 adds `[live]` to both fullscreen charts; V255-15 audits it): `PlanChart` / `TickerDetail` protected `fullscreen = signal(false)`, protected `noRanges: readonly ChartRange[] = []`; the page toolbar binds `(fullscreen)="fullscreen.set(true)"`; the fullscreen holds a toolbar (`chartKey 'fullscreen'`, the page's `layers()`, no ranges, its ⤢ closes) and a second `<sb-trade-chart [chartKey]="'fullscreen'">` on the same `chart.data()` (Handoff 20).

Rules (spec §4, Handoff 12, Review Focus 3): opening never refetches and never touches the page chart (same `TradeChart` instance, same canvas). The fullscreen toolbar has no range pills: a range reloads `ChartStore`, which would refit the page chart behind the dialog. `PlanChart` in compact (the detail drawer) has no toolbar and therefore no fullscreen.

- [ ] **Step 1: Write the failing host tests**

In `frontend/src/app/workspaces/trades/why/plan-chart.spec.ts`: add `vi` to the `vitest` import, `DebugElement` to the `@angular/core` import, `import { By } from '@angular/platform-browser';`, `import { installDialogPolyfill } from '../../../testing/dialog-polyfill';`, `import { TradeChart } from '../../../ui/chart/trade-chart';` (and `ChartToolbar` from `../../../ui/chart/chart-toolbar` if V255-11b's import is not there), and append inside `describe('PlanChart', …)`:

```ts
  describe('fullscreen (v255 §4, Handoff 12)', () => {
    const charts = (fixture: { debugElement: DebugElement }) =>
      fixture.debugElement.queryAll(By.directive(TradeChart)).map((d) => d.componentInstance as TradeChart);
    const toolbars = (fixture: { debugElement: DebugElement }) =>
      fixture.debugElement.queryAll(By.directive(ChartToolbar)).map((d) => d.componentInstance as ChartToolbar);

    it('opens a second chart, keeps the page chart instance, and Back closes only the fullscreen (Review Focus 3)', () => {
      installDialogPolyfill();
      const back = vi.spyOn(window.history, 'back').mockImplementation(() => undefined);
      const fixture = mount('AAPL', ID);
      chartRequest().flush(RESPONSE);
      fixture.detectChanges();
      const page = charts(fixture)[0];
      const canvas = (page as unknown as { chart: unknown }).chart;

      toolbars(fixture)[0].fullscreen.emit();
      fixture.detectChanges();
      const dialog = (fixture.nativeElement as HTMLElement).querySelector('sb-chart-fullscreen dialog') as HTMLDialogElement;
      expect(dialog.open).toBe(true);
      expect(charts(fixture)).toHaveLength(2);
      expect(charts(fixture)[0]).toBe(page);
      expect((page as unknown as { chart: unknown }).chart).toBe(canvas);
      expect(charts(fixture)[1].chartKey()).toBe('fullscreen');
      backend.expectNone((req) => req.url.startsWith('/api/v1/market/chart/'));

      window.dispatchEvent(new PopStateEvent('popstate', { state: null }));
      fixture.detectChanges();
      expect(dialog.open).toBe(false);
      expect(charts(fixture)).toEqual([page]);
      expect(back).not.toHaveBeenCalled();
      back.mockRestore();
    });

    it('gives the fullscreen its own toggles and no range pills; its ⤢ closes it', () => {
      installDialogPolyfill();
      const back = vi.spyOn(window.history, 'back').mockImplementation(() => undefined);
      const fixture = mount('AAPL', ID);
      chartRequest().flush(RESPONSE);
      fixture.detectChanges();
      toolbars(fixture)[0].fullscreen.emit();
      fixture.detectChanges();
      const inner = toolbars(fixture)[1];
      expect([inner.chartKey(), inner.layers(), inner.ranges()])
        .toEqual(['fullscreen', toolbars(fixture)[0].layers(), []]);
      inner.fullscreen.emit();
      fixture.detectChanges();
      expect(charts(fixture)).toHaveLength(1);
      back.mockRestore();
    });

    it('has no fullscreen in compact', () => {
      const fixture = mount('AAPL', ID);
      fixture.componentRef.setInput('compact', true);
      fixture.detectChanges();
      expect((fixture.nativeElement as HTMLElement).querySelector('sb-chart-fullscreen')).toBeNull();
    });
  });
```

In `frontend/src/app/workspaces/watchlist/ticker-detail.spec.ts`: add `vi` to the `vitest` import and `import { By } from '@angular/platform-browser';`, and append inside `describe('TickerDetail on sb-page …', …)`:

```ts
  it('opens the chart fullscreen with a second chart keyed fullscreen; Back closes only it (v255 §4)', () => {
    installDialogPolyfill();
    const back = vi.spyOn(window.history, 'back').mockImplementation(() => undefined);
    const fixture = mountDetail();
    el(fixture).querySelector<HTMLButtonElement>('sb-chart-toolbar[page-primary] .fullscreen')!.click();
    fixture.detectChanges();
    const dialog = el(fixture).querySelector('sb-chart-fullscreen dialog') as HTMLDialogElement;
    expect(dialog.open).toBe(true);
    const keys = () => fixture.debugElement.queryAll(By.directive(ChartStub))
      .map((d) => (d.componentInstance as ChartStub).chartKey());
    expect(keys()).toEqual(['ticker', 'fullscreen']);
    window.dispatchEvent(new PopStateEvent('popstate', { state: null }));
    fixture.detectChanges();
    expect(dialog.open).toBe(false);
    expect(keys()).toEqual(['ticker']);
    expect(back).not.toHaveBeenCalled();
    back.mockRestore();
  });
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/trades/why/plan-chart.spec.ts --include src/app/workspaces/watchlist/ticker-detail.spec.ts`
Expected: FAIL — no `sb-chart-fullscreen` on either host.

- [ ] **Step 2: Bind the fullscreen in the two hosts**

In `frontend/src/app/workspaces/trades/why/plan-chart.ts`:

1. Add `signal` to the `@angular/core` import, `ChartRange` to the `../../../ui/chart/chart-toolbar` import, `import { ChartFullscreen } from '../../../ui/chart/chart-fullscreen';`, and `ChartFullscreen` to the component's `imports`.
2. On the page toolbar (the `<sb-chart-toolbar [chartKey]="'trade'" …>` V255-11b added) add `(fullscreen)="fullscreen.set(true)"`.
3. Directly after the closing `</sb-chart-container>`, add:

```html
    @if (!compact()) {
      <sb-chart-fullscreen [(open)]="fullscreen" [label]="caption() ?? 'Chart'">
        <ng-template>
          <sb-chart-toolbar [chartKey]="'fullscreen'" [layers]="layers()" [ranges]="noRanges" [range]="null"
                            (fullscreen)="fullscreen.set(false)" />
          <sb-trade-chart [data]="chart.data()" [trade]="trade()" [journal]="journal()"
                          [partialAt]="partialAt()" [chartKey]="'fullscreen'" />
        </ng-template>
      </sb-chart-fullscreen>
    }
```

4. In the class, below `setRange`, add:

```ts
  /** v255 §4: the fullscreen copy of this chart; a second TradeChart, so the
   *  page chart keeps its pan and zoom (Handoff 12). */
  protected readonly fullscreen = signal(false);
  /** No range pills in fullscreen: a range reloads ChartStore and would refit
   *  the page chart behind the dialog. */
  protected readonly noRanges: readonly ChartRange[] = [];
```

In `frontend/src/app/workspaces/watchlist/ticker-detail.ts`:

1. Add `ChartRange` to the `../../ui/chart/chart-toolbar` import, `import { ChartFullscreen } from '../../ui/chart/chart-fullscreen';`, and `ChartFullscreen` to `imports` (`signal` is already imported).
2. On `<sb-chart-toolbar page-primary [chartKey]="'ticker'" …>` add `(fullscreen)="fullscreen.set(true)"`.
3. Directly after the closing `</sb-chart-container>` of the price chart, add (no `page-*` attribute: it projects into `sb-page`'s default slot and takes no grid cell while closed):

```html
      <sb-chart-fullscreen [(open)]="fullscreen" [label]="symbol() + ' — daily'">
        <ng-template>
          <sb-chart-toolbar [chartKey]="'fullscreen'" [layers]="layers()" [ranges]="noRanges" [range]="null"
                            (fullscreen)="fullscreen.set(false)" />
          <sb-trade-chart [data]="chart.data()" [chartKey]="'fullscreen'" />
        </ng-template>
      </sb-chart-fullscreen>
```

4. In the class, below `setRange`, add the same two members as `PlanChart` (`fullscreen`, `noRanges`, with their comments).

- [ ] **Step 3: Run the task's specs**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/trades/why/plan-chart.spec.ts --include src/app/workspaces/watchlist/ticker-detail.spec.ts --include src/app/workspaces/trades/trade-detail.spec.ts --include src/app/workspaces/plans/plan-detail.spec.ts`
Expected: PASS, 0 failed.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/app/workspaces/trades/why/plan-chart.ts frontend/src/app/workspaces/trades/why/plan-chart.spec.ts \
  frontend/src/app/workspaces/watchlist/ticker-detail.ts frontend/src/app/workspaces/watchlist/ticker-detail.spec.ts
git commit -m "feat(ui): fullscreen on the trade, plan and ticker charts (V255-12b)"
```

