import { Component, provideZonelessChangeDetection, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { installDialogPolyfill } from '../testing/dialog-polyfill';
import { Viewport, ViewportService } from './breakpoints';
import { provideMotion } from './motion/motion.service';
import { SelectionModel } from './selection';
import { SplitDetail, SplitHeader, SplitHost, listFits, liveFoldGain, splitMode } from './split-host';
import { SplitLayoutService } from './split-layout.service';
import { viewportStub } from './testing/viewport-stub';

@Component({
  imports: [SplitHost, SplitDetail, SplitHeader],
  template: `
    <sb-split-host [selection]="sel" heading="Detail" pageKey="test" [drawerClass]="drawerClass()" (closed)="onClosed()">
      <div split-list><button type="button" class="opener">list</button></div>
      <ng-template sbSplitDetail let-id><p class="detail">{{ id }}</p></ng-template>
      <ng-template sbSplitHeader let-id><span class="mark">{{ id }} mark</span></ng-template>
    </sb-split-host>
  `,
})
class Host {
  readonly ids = signal<readonly string[]>(['a', 'b', 'c']);
  readonly sel = new SelectionModel(this.ids);
  readonly drawerClass = signal('');
  closes = 0;
  onClosed(): void { this.closes += 1; }
}

const live = (width: number) => {
  document.querySelector('aside.live-column')?.remove();
  const aside = document.createElement('aside');
  aside.className = 'live-column';
  aside.getBoundingClientRect = () => ({ width }) as DOMRect;
  document.body.append(aside);
};

describe('sb-split-host (spec v254 §1.1, §1.2, §1.4)', () => {
  let fixture: ComponentFixture<Host>;
  let observed: ResizeObserverCallback | undefined;
  const el = () => fixture.nativeElement as HTMLElement;
  const q = <T extends Element>(selector: string) => el().querySelector<T>(selector);
  const layout = () => TestBed.inject(SplitLayoutService);
  function mount(viewport: Viewport): Host {
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), provideMotion(false), { provide: ViewportService, useValue: viewportStub(viewport) }],
    });
    fixture = TestBed.createComponent(Host);
    fixture.detectChanges();
    return fixture.componentInstance;
  }
  function resize(width: number, liveWidth: number | null = null): void {
    if (liveWidth === null) document.querySelector('aside.live-column')?.remove();
    else live(liveWidth);
    observed!([{ contentRect: { width } } as ResizeObserverEntry], {} as ResizeObserver);
    fixture.detectChanges();
  }
  function open(id: string): void {
    fixture.componentInstance.sel.select(id);
    fixture.detectChanges();
  }

  beforeEach(() => {
    installDialogPolyfill();
    vi.stubGlobal('ResizeObserver', class {
      constructor(callback: ResizeObserverCallback) { observed = callback; }
      observe(): void {}
      disconnect(): void {}
    });
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    document.querySelector('aside.live-column')?.remove();
  });

  it('decides split by viewport and the 720px list floor', () => {
    expect(listFits(1200, 60)).toBe(true);
    expect(listFits(1199, 60)).toBe(false);
    expect((['xs', 'sm', 'md'] as const).map((v) => splitMode(v, 4000, 60))).toEqual(['drawer', 'drawer', 'drawer']);
    expect([splitMode('lg', 1200, 60), splitMode('lg', 1199, 60), splitMode('xl', 1500, 60)]).toEqual(['split', 'drawer', 'split']);
  });

  it('counts the width a folded live column frees', () => {
    expect(liveFoldGain(document)).toBe(0);
    live(320);
    expect(liveFoldGain(document)).toBe(264);
    live(40);
    expect(liveFoldGain(document)).toBe(-16);
  });

  it('opens the detail in a drawer below 1440, header template in the header slot', () => {
    mount('md').drawerClass.set('row-drawer');
    resize(1000);
    open('b');
    expect(q<HTMLDialogElement>('sb-drawer.row-drawer dialog')!.open).toBe(true);
    expect(q('sb-drawer .body .detail')!.textContent).toBe('b');
    expect(q('sb-drawer header .mark')!.textContent).toBe('b mark');
    expect(q('sb-drawer .step-next')).not.toBeNull();
    expect(q('section.pane')).toBeNull();
  });

  it('splits at 1440 as a non-modal region and folds the live column', () => {
    mount('lg');
    resize(1016, 320);
    open('b');
    const pane = q('section.pane')!;
    expect(pane.getAttribute('role')).toBe('region');
    expect(pane.getAttribute('aria-labelledby')).toBe(pane.querySelector('h2')!.id);
    expect(pane.querySelector('h2')!.textContent!.trim()).toBe('Detail');
    expect(pane.querySelector('.detail')!.textContent).toBe('b');
    expect(pane.querySelector('.mark')!.textContent).toBe('b mark');
    expect(q('sb-split-host dialog')).toBeNull();
    expect(q('sb-split-host [sbFocusTrap]')).toBeNull();
    expect(q('sb-split-host')!.classList).toContain('split');
    expect(layout().foldLive()).toBe(true);
  });

  it('falls back to the drawer when the list would go under 720px', () => {
    mount('lg');
    resize(1000);
    open('b');
    expect(q('section.pane')).toBeNull();
    expect(q<HTMLDialogElement>('sb-drawer dialog')!.open).toBe(true);
    expect(layout().foldLive()).toBe(false);
  });

  it('splits beside the live column at 1920 without folding it', () => {
    mount('xl');
    resize(1500, 320);
    open('a');
    expect(q('section.pane')).not.toBeNull();
    expect(layout().foldLive()).toBe(false);
  });

  it('hands a split detail over to the drawer on resize and releases the fold', () => {
    const host = mount('lg');
    resize(1280);
    open('b');
    expect(layout().foldLive()).toBe(true);
    resize(1000);
    expect(q('section.pane')).toBeNull();
    expect(q<HTMLDialogElement>('sb-drawer dialog')!.open).toBe(true);
    expect(host.sel.selected()).toBe('b');
    expect(layout().foldLive()).toBe(false);
    resize(1300);
    expect(q('section.pane .detail')!.textContent).toBe('b');
    expect(layout().foldLive()).toBe(true);
  });

  it('steps with ‹ › in the pane and ignores ←/→ there', () => {
    const host = mount('xl');
    resize(1500);
    open('a');
    expect(q<HTMLButtonElement>('.pane .step-prev')!.disabled).toBe(true);
    q<HTMLButtonElement>('.pane .step-next')!.click();
    fixture.detectChanges();
    expect(q('.pane .detail')!.textContent).toBe('b');
    q('.pane .detail')!.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true }));
    fixture.detectChanges();
    expect(host.sel.selected()).toBe('b');
  });

  it.each([
    ['step-next', 'step-prev'],
    ['step-prev', 'step-next'],
  ])('moves pane focus off %s when it reaches its end, onto %s', (used, other) => {
    mount('xl');
    resize(1500);
    open('b');
    const button = q<HTMLButtonElement>(`.pane .${used}`)!;
    button.focus();
    button.click();
    fixture.detectChanges();
    expect(button.disabled).toBe(true);
    expect(document.activeElement).toBe(q(`.pane .${other}`));
  });

  it('falls back to the pane Close when both steps run out under the focused one', () => {
    const host = mount('xl');
    resize(1500);
    open('b');
    q<HTMLButtonElement>('.pane .step-next')!.focus();
    host.ids.set(['b']);
    fixture.detectChanges();
    expect(document.activeElement).toBe(q('.pane button.close'));
  });

  it('shows the vanished copy and closes from it', () => {
    const host = mount('xl');
    resize(1500);
    open('b');
    host.ids.set(['a', 'c']);
    fixture.detectChanges();
    expect(q('.pane .vanished')!.textContent).toContain('This item is no longer in the list');
    expect(q('.pane .detail')).toBeNull();
    q<HTMLButtonElement>('.pane button.vanished-close')!.click();
    fixture.detectChanges();
    expect(host.sel.selected()).toBeNull();
    expect(host.closes).toBe(1);
  });

  it('closes from the ✕ in both modes, once', () => {
    const host = mount('md');
    resize(1000);
    open('a');
    q<HTMLButtonElement>('sb-drawer .close')!.click();
    fixture.detectChanges();
    expect([host.sel.selected(), host.closes]).toEqual([null, 1]);
    TestBed.resetTestingModule();
    const split = mount('xl');
    resize(1500);
    open('a');
    q<HTMLButtonElement>('.pane .close')!.click();
    fixture.detectChanges();
    expect([split.sel.selected(), split.closes]).toEqual([null, 1]);
  });

  it('does not report a close the page made itself', () => {
    const host = mount('md');
    resize(1000);
    open('a');
    host.sel.clear();
    fixture.detectChanges();
    expect(host.closes).toBe(0);
  });

  it('releases the fold when destroyed with a detail open', () => {
    mount('lg');
    resize(1280);
    open('a');
    fixture.destroy();
    expect(layout().foldLive()).toBe(false);
  });
});
