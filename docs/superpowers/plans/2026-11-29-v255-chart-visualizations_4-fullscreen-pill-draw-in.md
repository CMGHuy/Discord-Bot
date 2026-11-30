# v255 — Chart visualizations, plan A, part 4: fullscreen over the detail, live price pill, canvas draw-in

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-26-v255-chart-visualizations-design.md](../specs/2026-11-26-v255-chart-visualizations-design.md) (§4, Tests: Toolbar, Reduced motion)
**Index:** [2026-11-29-v255-chart-visualizations_0-index.md](2026-11-29-v255-chart-visualizations_0-index.md) — Global Constraints, Parallelisation, the task ledger and the Handoff (12 fullscreen and Back, 13 canvas draw-in, 2 flash under reduced motion, 19–20 part-3 interfaces) apply to every task here.

Tasks: V255-12, V255-12b, V255-13, V255-13b, V255-14, in that order (all three edit `plan-chart.ts` or `trade-chart.ts` after the previous one). The tree these tasks start from is the one parts 1–3b leave: `TradeChart` with V255-9's inputs and repaint effect, V255-9b's template (strip → `.plot` → ruler), V255-11's `visibleFor(chartKey)`, and V255-11b's toolbars in `plan-chart.ts` and `ticker-detail.ts` with ⤢ unbound.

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

### Task V255-13: Live price pill: rules and component

**Model:** sonnet — one pure module and one small component; the state, arrow and flash rules are decided below.

**Files:**
- Create: `frontend/src/app/ui/chart/live-pill.ts`
- Create: `frontend/src/app/ui/chart/live-pill.component.scss`
- Create: `frontend/src/app/ui/chart/live-pill.spec.ts`
- Modify (created by V253-11): `frontend/src/app/ui/attention/attention.ts` (export `staleChip` only)

**Interfaces:**
- Consumes: V253-13 `marketClosed(status)`, `staleThresholdS(status, windowS)`, module-private `staleChip(age: number | null): string` (exported here); `Flash` (`ui/flash.ts`, `[sbFlash]`, always on after V253-4); `num` (`ui/format.ts`).
- Produces (V255-13b consumes):
  - `interface LivePillInput { price: number | null; prior: number | null; ageS: number | null; status: MarketStatus | null; windowS: number }`; `interface LivePillState { text: string; arrow: '▲' | '▼' | null; state: 'live' | 'stale' | 'closed'; chip: string | null }`; `livePill(i: LivePillInput): LivePillState | null`.
  - `interface PriceTick { ticker: string | null; price: number | null; prior: number | null }`; `nextTick(source: { ticker: string | null; price: number | null }, previous: PriceTick | undefined): PriceTick`; `quoteAgeS(asOf: string | null, nowMs: number): number | null`.
  - `LivePill` (`sb-live-pill`): inputs `state: LivePillState`, `price: number | null`, `y: number`.

Rules (spec §4, Handoff 2):

- **State.** `marketClosed(status)` → `closed`, chip `CLOSED` (extended hours count as closed, as in v253). Else, in the regular session with age `>= staleThresholdS`, `stale`, chip `STALE 3m`. Else `live`, no chip. Unknown status, or a quote with no `as_of`, is never called stale or closed. No finite price → no pill.
- **Arrow.** Against the previous *different* live price of the same ticker, so it agrees with the flash colour. The first price has no arrow; a repeated price keeps the arrow; a new ticker starts over.
- **Flash.** `[sbFlash]` sits on the inner text span, not on the pill: the flash fades its background to transparent, which would show the chart through an opaque pill. Colour only, so it stays under reduced motion.

- [ ] **Step 1: Write the failing pill spec**

Create `frontend/src/app/ui/chart/live-pill.spec.ts`:

```ts
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';

import { MarketStatus } from '../../api/models';
import { staleChip } from '../attention/attention';
import { provideMotion } from '../motion/motion.service';
import { componentCss } from '../testing/component-css';
import { LivePill, LivePillInput, LivePillState, livePill, nextTick, quoteAgeS } from './live-pill';

const status = (session: MarketStatus['session'], stale: number | null = 120): MarketStatus => ({
  session, last_close_at: null, stale_price_s: stale, heartbeat: { beat_at: null, cadence_s: 15, stalled: false },
});
const pill = (o: Partial<LivePillInput> = {}) =>
  livePill({ price: 151.02, prior: 150, ageS: 10, status: status('regular'), windowS: 60, ...o });

describe('livePill (v255 §4)', () => {
  it('points up or down against the previous tick, and nowhere on the first or an equal one', () => {
    expect(pill()).toEqual({ text: '151.02', arrow: '▲', state: 'live', chip: null });
    expect(pill({ prior: 152 })?.arrow).toBe('▼');
    expect(pill({ prior: null })?.arrow).toBeNull();
    expect(pill({ prior: 151.02 })?.arrow).toBeNull();
  });

  it('is no pill without a finite price', () => {
    expect([pill({ price: null }), pill({ price: Number.NaN }), pill({ price: Infinity })]).toEqual([null, null, null]);
  });

  it('goes stale at the server threshold, inclusive, in the regular session only', () => {
    expect(pill({ ageS: 119 })).toMatchObject({ state: 'live', chip: null });
    expect(pill({ ageS: 120 })).toMatchObject({ state: 'stale', chip: 'STALE 2m' });
    expect(pill({ ageS: 185 })).toMatchObject({ state: 'stale', chip: 'STALE 3m' });
    expect(pill({ ageS: 9000, status: null })).toMatchObject({ state: 'live', chip: null });
  });

  it('falls back to twice the page window when the server sends no threshold', () => {
    expect(pill({ ageS: 119, status: status('regular', null) })?.state).toBe('live');
    expect(pill({ ageS: 120, status: status('regular', null) })?.state).toBe('stale');
  });

  it('is never stale without an age', () => {
    expect(pill({ ageS: null })?.state).toBe('live');
  });

  it('says CLOSED out of session, extended hours and an old price included', () => {
    for (const session of ['closed', 'extended'] as const) {
      expect(pill({ ageS: 9000, status: status(session) })).toMatchObject({ state: 'closed', chip: 'CLOSED' });
    }
  });
});

describe('nextTick and quoteAgeS', () => {
  const at = (price: number | null, ticker: string | null = 'AAPL') => ({ ticker, price });

  it('remembers the previous different price of the same ticker', () => {
    const first = nextTick(at(150), undefined);
    const second = nextTick(at(151), first);
    expect([first.prior, second.prior]).toEqual([null, 150]);
    expect(nextTick(at(151), second)).toBe(second);
  });

  it('keeps the last tick through a missing price and starts over for another ticker', () => {
    const tick = nextTick(at(151), nextTick(at(150), undefined));
    expect(nextTick(at(null), tick)).toBe(tick);
    expect(nextTick(at(90, 'MSFT'), tick)).toEqual({ ticker: 'MSFT', price: 90, prior: null });
    expect(nextTick(at(null, null), tick)).toEqual({ ticker: null, price: null, prior: null });
  });

  it('has no arrow memory when the first price arrives after none', () => {
    expect(nextTick(at(150), nextTick(at(null), undefined)).prior).toBeNull();
  });

  it('ages a quote, never below zero, and reads a missing or broken time as no age', () => {
    const now = Date.parse('2026-11-30T15:03:00Z');
    expect(quoteAgeS('2026-11-30T15:00:00Z', now)).toBe(180);
    expect(quoteAgeS('2026-11-30T15:04:00Z', now)).toBe(0);
    expect([quoteAgeS(null, now), quoteAgeS('nonsense', now)]).toEqual([null, null]);
  });
});

describe('staleChip (exported from v253 attention)', () => {
  it('reads seconds, minutes and hours', () => {
    expect([staleChip(null), staleChip(59), staleChip(60), staleChip(3599), staleChip(3600)])
      .toEqual(['STALE', 'STALE 59s', 'STALE 1m', 'STALE 59m', 'STALE 1h']);
  });
});

describe('sb-live-pill', () => {
  const LIVE: LivePillState = { text: '151.02', arrow: '▲', state: 'live', chip: null };

  function mount(state: LivePillState = LIVE, animate = true) {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), provideMotion(animate)] });
    const fixture = TestBed.createComponent(LivePill);
    fixture.componentRef.setInput('state', state);
    fixture.componentRef.setInput('price', 151.02);
    fixture.componentRef.setInput('y', 40);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    const tick = (price: number) => {
      fixture.componentRef.setInput('price', price);
      fixture.detectChanges();
    };
    return { el, tick, value: () => el.querySelector('.value') as HTMLElement };
  }

  it('reads price and arrow, sits at y and names itself', () => {
    const { el, value } = mount();
    expect(value().textContent?.trim()).toBe('151.02 ▲');
    expect(el.style.top).toBe('40px');
    expect(el.querySelector('.chip')).toBeNull();
    expect(el.getAttribute('aria-label')).toBe('Live price 151.02, up');
  });

  it('shows no arrow on a first price, and its chip by state', () => {
    const { el, value } = mount({ text: '151.02', arrow: null, state: 'stale', chip: 'STALE 3m' });
    expect(value().textContent?.trim()).toBe('151.02');
    expect(el.querySelector('.chip')?.textContent).toBe('STALE 3m');
    expect(el.dataset['state']).toBe('stale');
    expect(el.getAttribute('aria-label')).toBe('Live price 151.02, STALE 3m');
  });

  it('names a falling price down and a closed market CLOSED', () => {
    const { el } = mount({ text: '9.50', arrow: '▼', state: 'closed', chip: 'CLOSED' });
    expect(el.getAttribute('aria-label')).toBe('Live price 9.50, down, CLOSED');
  });

  it.each([true, false])('flashes the text, not the pill, on a tick (animate %s: colour stays under reduced motion)', (animate) => {
    const { el, tick, value } = mount(LIVE, animate);
    expect(value().className).not.toContain('flash');
    tick(152);
    expect(value().classList).toContain('flash-up');
    tick(150);
    expect(value().classList).toContain('flash-down');
    expect(el.className).not.toContain('flash');
  });

  it('never takes a pointer, is opaque, and paints stale in the warn colour', () => {
    const css = componentCss('app/ui/chart/live-pill.ts');
    expect(css).toContain('pointer-events: none;');
    expect(css).toContain('background: var(--surface-raised);');
    expect(css).toMatch(/data-state=["']?stale["']?[^{]*\{[^}]*var\(--warn\)/);
  });
});
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/live-pill.spec.ts`
Expected: FAIL — `./live-pill` does not exist; `staleChip` is not exported.

- [ ] **Step 2: Implement the pill**

In `frontend/src/app/ui/attention/attention.ts`, `function staleChip(` becomes `export function staleChip(`.

Create `frontend/src/app/ui/chart/live-pill.ts`:

```ts
import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

import { MarketStatus } from '../../api/models';
import { marketClosed, staleChip, staleThresholdS } from '../attention/attention';
import { Flash } from '../flash';
import { num } from '../format';

export interface LivePillInput {
  price: number | null;
  /** The previous different live price; null before the second tick. */
  prior: number | null;
  ageS: number | null;
  status: MarketStatus | null;
  windowS: number;
}

export interface LivePillState {
  text: string;
  arrow: '▲' | '▼' | null;
  state: 'live' | 'stale' | 'closed';
  chip: string | null;
}

/** The last live price of one ticker and the different one before it. */
export interface PriceTick {
  ticker: string | null;
  price: number | null;
  prior: number | null;
}

/** The tick memory: a repeat or a missing price changes nothing, another ticker starts over. */
export function nextTick(
  source: { ticker: string | null; price: number | null }, previous: PriceTick | undefined,
): PriceTick {
  if (!previous || previous.ticker !== source.ticker) return { ...source, prior: null };
  if (source.price === null || source.price === previous.price) return previous;
  return { ...source, prior: previous.price };
}

export function quoteAgeS(asOf: string | null, nowMs: number): number | null {
  const at = asOf === null ? Number.NaN : Date.parse(asOf);
  return Number.isFinite(at) ? Math.max(0, (nowMs - at) / 1000) : null;
}

function arrowFor(price: number, prior: number | null): '▲' | '▼' | null {
  if (prior === null || price === prior) return null;
  return price > prior ? '▲' : '▼';
}

function freshness(i: LivePillInput): Pick<LivePillState, 'state' | 'chip'> {
  if (marketClosed(i.status)) return { state: 'closed', chip: 'CLOSED' };
  const stale = i.status?.session === 'regular' && i.ageS !== null && i.ageS >= staleThresholdS(i.status, i.windowS);
  return stale ? { state: 'stale', chip: staleChip(i.ageS) } : { state: 'live', chip: null };
}

/** v255 §4: what the pill says, by v253's session-aware stale rule; null without a price. */
export function livePill(i: LivePillInput): LivePillState | null {
  if (i.price === null || !Number.isFinite(i.price)) return null;
  return { text: num(i.price), arrow: arrowFor(i.price, i.prior), ...freshness(i) };
}

const WAY = { '▲': 'up', '▼': 'down' } as const;

/**
 * v255 §4 -- the live last-price tag. The flash is on the inner span: it
 * fades its background to transparent, which on the opaque pill would show
 * the candles through it. Not a live region: a price ticks too often to read out.
 */
@Component({
  selector: 'sb-live-pill',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Flash],
  host: {
    role: 'img',
    '[attr.aria-label]': 'name()',
    '[attr.data-state]': 'state().state',
    '[style.top.px]': 'y()',
  },
  template: `
    <span class="value" [sbFlash]="price()">{{ label() }}</span>
    @if (state().chip; as chip) { <span class="chip">{{ chip }}</span> }
  `,
  styleUrl: './live-pill.component.scss',
})
export class LivePill {
  readonly state = input.required<LivePillState>();
  /** The raw price, for the flash. */
  readonly price = input.required<number | null>();
  /** Centre of the pill, px from the top of the plot. */
  readonly y = input.required<number>();

  protected readonly label = computed(() => [this.state().text, this.state().arrow].filter(Boolean).join(' '));
  protected readonly name = computed(() => {
    const { text, arrow, chip } = this.state();
    return [`Live price ${text}`, arrow && WAY[arrow], chip].filter(Boolean).join(', ');
  });
}
```

Create `frontend/src/app/ui/chart/live-pill.component.scss`:

```scss
@use 'sb' as *;

/* v255 §4: over the canvas, centred on its price; `right` is the chart's. */
:host {
  position: absolute;
  z-index: 2;
  right: 0;
  display: inline-flex;
  align-items: center;
  gap: var(--space-4);
  padding: 0 var(--space-6);
  transform: translateY(-50%);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--surface-raised);
  color: var(--text);
  font: 600 var(--text-chip)/1.5 var(--font-num);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  pointer-events: none;
}

.value {
  border-radius: var(--radius-sm);
}

.chip {
  color: var(--text-muted);
}

:host([data-state='stale']) {
  border-color: var(--warn);
}

:host([data-state='stale']) .chip {
  color: var(--warn);
}
```

- [ ] **Step 3: Run the task's specs**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/live-pill.spec.ts --include src/app/ui/attention/attention.spec.ts --include src/app/ui/spacing.spec.ts --include src/app/ui/radius.spec.ts --include src/app/ui/primitives.spec.ts`
Expected: PASS, 0 failed.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/app/ui/attention/attention.ts frontend/src/app/ui/chart/live-pill.ts \
  frontend/src/app/ui/chart/live-pill.component.scss frontend/src/app/ui/chart/live-pill.spec.ts
git commit -m "feat(ui): sb-live-pill -- price, arrow, STALE/CLOSED by the session rule (V255-13)"
```

### Task V255-13b: Live price pill on the trade, plan and ticker charts

**Model:** sonnet — fixed wiring of a finished component; the traps (lazy providers, placement on every repaint, per-host `live`) are decided below.

Split from V255-13 at 20 KB.

**Files:**
- Modify: `frontend/src/app/ui/chart/trade-chart.ts`
- Modify: `frontend/src/app/ui/chart/trade-chart.spec.ts`
- Modify: `frontend/src/app/workspaces/trades/why/plan-chart.ts`
- Modify: `frontend/src/app/workspaces/trades/why/plan-chart.spec.ts`
- Modify: `frontend/src/app/workspaces/watchlist/ticker-detail.ts`
- Modify: `frontend/src/app/workspaces/watchlist/ticker-detail.spec.ts`

**Interfaces:**
- Consumes: V255-13 `LivePill`, `PriceTick`, `livePill`, `nextTick`, `quoteAgeS`; `LiveValuesStore.quote(symbol): Signal<QuoteUpdate | null>`, `.status(): MarketStatus | null`; `CLOCK` (`ui/clock.ts`, advances every 30 s); `PAGE_PRICE_WINDOW_S` (`ui/age-hint.ts`, 60); V255-9b template `.plot`, `viewport`; V255-10 `PlanChart.trade`/`compact`; V255-12b the fullscreen `<sb-trade-chart>` on both hosts.
- Produces: `TradeChart.live = input(false)` (anything that sets it true needs `LiveValuesStore`: root in the app, `FakeLiveValues` in a spec); protected `tick`, `pill`, `pillAt`; `PlanChart` protected `liveChart: Signal<boolean>`.

Rules (spec §4, Handoff 20):

- **Placement.** Inside `.plot`, at `priceToCoordinate(price)`, clamped into the price pane; recomputed by a primitive's `updateAllViews`, which lightweight-charts calls on every pan, zoom and rescale (there is no price-scale event). While shown, the candle series' own last-value label is off. On a phone the pill sits left of the price axis, so plan price tags win (D5); from 640px it sits on the axis.
- **Lazy providers.** `TradeChart` reads `LiveValuesStore` and `CLOCK` through its `Injector` only once `live` is true: hosts and specs that never set it need no new provider.
- **Tick memory** is a `linkedSignal` over `nextTick`, no effect.
- **Where `live` is true, per host:**

| Host | `live` | Why |
|---|---|---|
| `PlanChart` page chart (trade and plan pages) | row status `PENDING`, `ACTIVE` or `PARTIAL` | a live chart of a live plan |
| `PlanChart`, closed/cancelled/expired/unknown status or no row yet | false | a finished trade; a live quote would read as its outcome |
| `PlanChart` compact (detail drawer) | false, whatever the status | §1.6 lists its content exhaustively; the drawer's own fields carry the live price and age |
| `PlanChart` fullscreen copy | same as its page chart | same chart |
| `TickerDetail` page chart and fullscreen copy | true | the symbol's own chart; a symbol with no quote shows no pill |
| `gallery.ts` | false (default) | fixture data |

- [ ] **Step 1: Write the failing chart and host tests**

In `frontend/src/app/ui/chart/trade-chart.spec.ts`, add `signal` to the `@angular/core` import, `import { LiveValuesStore } from '../../stores/live-values.store';`, `import { FakeLiveValues } from '../../testing/fake-live-values';`, `import { CLOCK } from '../clock';`, and append:

```ts
describe('TradeChart live price pill (v255 §4)', () => {
  const NOW = Date.parse('2026-11-30T15:00:00Z');
  const STATUS = { session: 'regular', last_close_at: null, stale_price_s: 120,
    heartbeat: { beat_at: null, cadence_s: 15, stalled: false } } as const;

  function mount(live: boolean, viewport: Viewport = 'lg') {
    const fake = new FakeLiveValues();
    const made = vi.fn(() => fake);
    const clock = signal(NOW);
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        { provide: THEME_STORAGE, useValue: { get: () => 'graphite', set: () => {} } },
        { provide: ViewportService, useValue: viewportStub(viewport, { finePointer: viewport !== 'xs' }) },
        { provide: CHART_PREFS_STORE, useValue: new Map<string, string>() },
        { provide: LiveValuesStore, useFactory: made },
        { provide: CLOCK, useValue: clock },
      ],
    });
    const fixture = TestBed.createComponent(TradeChart);
    fixture.componentRef.setInput('data', PAYLOAD);
    fixture.componentRef.setInput('live', live);
    fixture.detectChanges();
    const cmp = fixture.componentInstance as unknown as Record<string, any>;
    const y = vi.spyOn(cmp['candles'], 'priceToCoordinate').mockReturnValue(60);
    vi.spyOn(cmp as never, 'paneHeight' as never).mockReturnValue(200 as never);
    vi.spyOn(cmp as never, 'axisWidth' as never).mockReturnValue(58 as never);
    const settle = () => { fixture.detectChanges(); fixture.detectChanges(); };
    const quote = (price: number | null, asOf = '2026-11-30T14:59:50Z') => {
      fake.set('AAPL', { price, as_of: asOf });
      settle();
    };
    const el = () => (fixture.nativeElement as HTMLElement).querySelector<HTMLElement>('.plot > sb-live-pill');
    const text = () => el()?.querySelector('.value')?.textContent?.trim();
    const ownLabel = () => cmp['candles'].options().lastValueVisible as boolean;
    return { fixture, cmp, fake, made, clock, y, settle, quote, el, text, ownLabel };
  }
  afterEach(() => vi.restoreAllMocks());

  it('never asks for the live store unless live', () => {
    const { made, el, ownLabel } = mount(false);
    expect(made).not.toHaveBeenCalled();
    expect([el(), ownLabel()]).toEqual([null, true]);
  });

  it('draws the pill inside the plot and takes over the series label', () => {
    const { quote, el, text, ownLabel } = mount(true);
    expect([el(), ownLabel()]).toEqual([null, true]);
    quote(151.02);
    expect([text(), el()?.style.top, el()?.style.right]).toEqual(['151.02', '60px', '0px']);
    expect(ownLabel()).toBe(false);
  });

  it('shows no pill for a quote without a price', () => {
    const { quote, el, ownLabel } = mount(true);
    quote(null);
    expect([el(), ownLabel()]).toEqual([null, true]);
  });

  it('points and flashes the same way on the next tick; an error mark changes nothing', () => {
    const { quote, el, text, fake, settle } = mount(true);
    quote(151.02);
    quote(150.5);
    expect(text()).toBe('150.50 ▼');
    expect(el()?.querySelector('.value')?.classList).toContain('flash-down');
    fake.set('AAPL', { price: 150.5, as_of: '2026-11-30T14:59:50Z', error: 'timeout' });
    settle();
    expect(text()).toBe('150.50 ▼');
  });

  it('turns stale as the clock moves, and CLOSED with the session', () => {
    const { quote, el, fake, clock, settle } = mount(true);
    fake.status.set(STATUS);
    quote(151.02, '2026-11-30T15:00:00Z');
    expect(el()?.dataset['state']).toBe('live');
    clock.set(NOW + 180_000);
    settle();
    expect(el()?.querySelector('.chip')?.textContent).toBe('STALE 3m');
    fake.status.set({ ...STATUS, session: 'closed' });
    settle();
    expect(el()?.querySelector('.chip')?.textContent).toBe('CLOSED');
  });

  it('follows a pan or rescale, clamped into the price pane, and hides with no coordinate', () => {
    const { quote, el, cmp, y, settle } = mount(true);
    quote(151.02);
    for (const [coordinate, top] of [[90, '90px'], [-50, '10px'], [900, '190px']] as const) {
      y.mockReturnValue(coordinate);
      cmp['placePill']();
      settle();
      expect(el()?.style.top).toBe(top);
    }
    y.mockReturnValue(null);
    cmp['placePill']();
    settle();
    expect(el()).toBeNull();
  });

  it('sits left of the axis on a phone, so plan price tags stay readable (D5)', () => {
    const { quote, el } = mount(true, 'xs');
    quote(151.02);
    expect(el()?.style.right).toBe('58px');
  });

  it('has no pill for a frame with no bars, and starts over for another ticker', () => {
    const { fixture, quote, el, text, settle, fake } = mount(true);
    quote(151.02);
    quote(152);
    fixture.componentRef.setInput('data', { ...(PAYLOAD as object), ohlcv: [] });
    settle();
    expect(el()).toBeNull();
    fake.set('MSFT', { price: 90, as_of: '2026-11-30T14:59:50Z' });
    fixture.componentRef.setInput('data', { ...(PAYLOAD as object), ticker: 'MSFT' });
    settle();
    expect(text()).toBe('90.00');
  });

  it('gives the series label back when live ends', () => {
    const { fixture, quote, el, settle, ownLabel } = mount(true);
    quote(151.02);
    fixture.componentRef.setInput('live', false);
    settle();
    expect([el(), ownLabel()]).toEqual([null, true]);
  });
});
```

In `frontend/src/app/workspaces/trades/why/plan-chart.spec.ts`, add `import { LiveValuesStore } from '../../../stores/live-values.store';`, `import { FakeLiveValues } from '../../../testing/fake-live-values';`, `import { CLOCK } from '../../../ui/clock';`, add `{ provide: LiveValuesStore, useClass: FakeLiveValues }, { provide: CLOCK, useValue: signal(0) },` to the `beforeEach` providers, and append inside `describe('PlanChart', …)`:

```ts
  describe('live price pill (v255 §4)', () => {
    const lives = (fixture: { debugElement: DebugElement }) =>
      fixture.debugElement.queryAll(By.directive(TradeChart)).map((d) => (d.componentInstance as TradeChart).live());
    const withRow = (status: string | null, compact = false) => {
      const fixture = mount('AAPL', ID);
      fixture.componentRef.setInput('trade', status === null ? null : ({ ...ROW, status } as TradeRow));
      fixture.componentRef.setInput('compact', compact);
      fixture.detectChanges();
      return fixture;
    };

    it.each([['PENDING', true], ['ACTIVE', true], ['PARTIAL', true], ['CLOSED', false], ['CANCELLED', false],
      ['EXPIRED', false], ['SOMETHING_NEW', false], [null, false]] as const)('a %s row is live: %s', (status, live) => {
      expect(lives(withRow(status))).toEqual([live]);
    });

    it.each(['ACTIVE', 'CLOSED'])('is never live in compact (%s)', (status) => {
      expect(lives(withRow(status, true))).toEqual([false]);
    });

    it.each([['ACTIVE', true], ['CLOSED', false]] as const)('the fullscreen copy of a %s chart is live: %s', (status, live) => {
      installDialogPolyfill();
      const fixture = withRow(status);
      chartRequest().flush(RESPONSE);
      fixture.detectChanges();
      (fixture.debugElement.query(By.directive(ChartToolbar)).componentInstance as ChartToolbar).fullscreen.emit();
      fixture.detectChanges();
      expect(lives(fixture)).toEqual([live, live]);
    });
  });
```

In `frontend/src/app/workspaces/watchlist/ticker-detail.spec.ts`, add `readonly live = input(false);` to `ChartStub` and append inside `describe('TickerDetail on sb-page …', …)`:

```ts
  it('is a live chart on the page and in fullscreen (v255 §4)', () => {
    installDialogPolyfill();
    const fixture = mountDetail();
    el(fixture).querySelector<HTMLButtonElement>('sb-chart-toolbar[page-primary] .fullscreen')!.click();
    fixture.detectChanges();
    expect(fixture.debugElement.queryAll(By.directive(ChartStub)).map((d) => (d.componentInstance as ChartStub).live()))
      .toEqual([true, true]);
  });
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/trade-chart.spec.ts --include src/app/workspaces/trades/why/plan-chart.spec.ts --include src/app/workspaces/watchlist/ticker-detail.spec.ts`
Expected: FAIL — `live` is not an input of `TradeChart`; no host binds it.

- [ ] **Step 2: Wire the pill into the chart**

In `frontend/src/app/ui/chart/trade-chart.ts`:

1. Imports: add `Injector` and `linkedSignal` to `@angular/core`, and

```ts
import { LiveValuesStore } from '../../stores/live-values.store';
import { PAGE_PRICE_WINDOW_S } from '../age-hint';
import { CLOCK } from '../clock';
import { LivePill, PriceTick, livePill, nextTick, quoteAgeS } from './live-pill';
```

2. Below `LABEL_PX` add:

```ts
/** Half the live pill, px: its centre stays this far inside the price pane. */
const PILL_HALF_PX = 10;
```

3. Add `LivePill` to the component's `imports`, and in the template, inside `.plot` after the `@if (showCard())` block:

```html
      @if (pill(); as p) {
        @if (pillAt(); as at) {
          <sb-live-pill [state]="p" [price]="tick().price" [y]="at.y" [style.right.px]="at.right" />
        }
      }
```

4. In the class, below `showCard`, add:

```ts
  /** v255 §4: the last price is a live pill. Each host decides. */
  readonly live = input(false);
  private readonly injector = inject(Injector);
  /** Read only once live: a chart that never is needs neither provider. */
  private readonly feed = computed(() => {
    if (!this.live()) return null;
    return untracked(() => ({ store: this.injector.get(LiveValuesStore), clock: this.injector.get(CLOCK) }));
  });
  private readonly liveTicker = computed(() => {
    const data = this.data();
    return data && data.ohlcv.length > 0 ? data.ticker : null;
  });
  private readonly liveQuote = computed(() => {
    const feed = this.feed();
    const ticker = this.liveTicker();
    return feed && ticker ? feed.store.quote(ticker)() : null;
  });
  /** The current tick and the one before it: the arrow and the flash agree. */
  protected readonly tick = linkedSignal<{ ticker: string | null; price: number | null }, PriceTick>({
    source: () => ({ ticker: this.live() ? this.liveTicker() : null, price: this.liveQuote()?.price ?? null }),
    computation: (source, previous) => nextTick(source, previous?.value),
  });
  protected readonly pill = computed(() => {
    const feed = this.feed();
    if (!feed) return null;
    const { price, prior } = this.tick();
    const ageS = quoteAgeS(this.liveQuote()?.as_of ?? null, feed.clock());
    return livePill({ price, prior, ageS, status: feed.store.status(), windowS: PAGE_PRICE_WINDOW_S });
  });
  /** Where the pill sits; null while the price has no coordinate. */
  protected readonly pillAt = signal<{ y: number; right: number } | null>(null, {
    equal: (a, b) => a?.y === b?.y && a?.right === b?.right,
  });
```

5. In the constructor, after V255-9's repaint effect, add:

```ts
    // v255 §4: the pill replaces the series' own last-value label while it
    // shows. Options only: no setData, no viewport change.
    effect(() => {
      const shown = this.pill() !== null;
      this.tick();
      this.viewport.isPhone();
      untracked(() => {
        this.candles?.applyOptions({ lastValueVisible: !shown });
        this.placePill();
      });
    });
```

6. In `create()`, after `this.candles.attachPrimitive(this.legend);` add:

```ts
    // The library calls this on every pan, zoom and rescale; the price scale
    // has no change event of its own.
    this.candles.attachPrimitive({ updateAllViews: () => this.placePill() });
```

7. After `clearCrosshair`, add:

```ts
  private placePill(): void {
    untracked(() => {
      const price = this.pill() ? this.tick().price : null;
      this.pillAt.set(price === null ? null : this.pillSpot(price));
    });
  }

  /** Clamped into the price pane: a live price outside the loaded bars' scale
   *  still shows at the edge. On a phone left of the axis, so plan tags win (D5). */
  private pillSpot(price: number): { y: number; right: number } | null {
    const y = this.candles?.priceToCoordinate(price) ?? null;
    const height = this.paneHeight();
    if (y === null || height <= 0) return null;
    const right = this.viewport.isPhone() ? this.axisWidth() : 0;
    return { y: Math.max(PILL_HALF_PX, Math.min(y, height - PILL_HALF_PX)), right };
  }

  private paneHeight(): number {
    return this.chart?.panes()[PANE_PRICE]?.getHeight() ?? 0;
  }

  private axisWidth(): number {
    return this.chart?.priceScale('right').width() ?? 0;
  }
```

- [ ] **Step 3: Bind `live` in the hosts**

In `frontend/src/app/workspaces/trades/why/plan-chart.ts`: above `@Component` add

```ts
/** A plan that can still trade. Any other status is a finished trade, whose
 *  chart must not show a live quote as if it were the outcome. */
const LIVE_STATUSES: ReadonlySet<string> = new Set(['PENDING', 'ACTIVE', 'PARTIAL']);
```

below `compact` in the class add

```ts
  /** v255 §4: the pill. Never in compact (§1.6: price pane, strip, ruler only). */
  protected readonly liveChart = computed(() => !this.compact() && LIVE_STATUSES.has(this.trade()?.status ?? ''));
```

and add `[live]="liveChart()"` to both `<sb-trade-chart>` elements (page and fullscreen).

In `frontend/src/app/workspaces/watchlist/ticker-detail.ts`: add `[live]="true"` to both `<sb-trade-chart>` elements.

- [ ] **Step 4: Run the task's specs**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/trade-chart.spec.ts --include src/app/workspaces/trades/why/plan-chart.spec.ts --include src/app/workspaces/watchlist/ticker-detail.spec.ts --include src/app/workspaces/trades/trade-detail.spec.ts --include src/app/workspaces/plans/plan-detail.spec.ts --include src/app/workspaces/dashboard/trade-drawer.spec.ts`
Expected: PASS, 0 failed. The two detail specs already provide `FakeLiveValues`; the drawer chart is compact and asks for nothing.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/ui/chart/trade-chart.ts frontend/src/app/ui/chart/trade-chart.spec.ts \
  frontend/src/app/workspaces/trades/why/plan-chart.ts frontend/src/app/workspaces/trades/why/plan-chart.spec.ts \
  frontend/src/app/workspaces/watchlist/ticker-detail.ts frontend/src/app/workspaces/watchlist/ticker-detail.spec.ts
git commit -m "feat(ui): live price pill on open plan charts and the ticker chart (V255-13b)"
```
