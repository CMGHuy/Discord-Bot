import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { Component, provideZonelessChangeDetection, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { installDialogPolyfill } from '../testing/dialog-polyfill';
import { Viewport, ViewportService } from './breakpoints';
import { Hint } from './hint';
import { provideMotion } from './motion/motion.service';
import { SelectionModel } from './selection';
import { SplitDetail, SplitHeader, SplitHost, listFits, splitMode } from './split-host';
import { componentCss } from './testing/component-css';
import { viewportStub } from './testing/viewport-stub';

@Component({
  imports: [SplitHost, SplitDetail, SplitHeader, Hint],
  template: `
    <sb-split-host [selection]="sel" heading="Detail" pageKey="test" [drawerClass]="drawerClass()" (closed)="onClosed()">
      <div split-list><button type="button" class="opener">list</button></div>
      <ng-template sbSplitDetail let-id>
        <p class="detail">{{ id }}</p>
        <sb-hint label="About">tip</sb-hint>
      </ng-template>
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

describe('sb-split-host (spec v254 §1.1, §1.2, §1.4)', () => {
  let fixture: ComponentFixture<Host>;
  let observed: ResizeObserverCallback | undefined;
  const el = () => fixture.nativeElement as HTMLElement;
  const q = <T extends Element>(selector: string) => el().querySelector<T>(selector);
  function mount(viewport: Viewport, finePointer = false): Host {
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), provideMotion(false), { provide: ViewportService, useValue: viewportStub(viewport, { finePointer }) }],
    });
    fixture = TestBed.createComponent(Host);
    fixture.detectChanges();
    return fixture.componentInstance;
  }
  function resize(width: number): void {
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
    localStorage.clear();
  });

  it('decides split by viewport and the 720px list floor', () => {
    expect(listFits(1200, 60)).toBe(true);
    expect(listFits(1199, 60)).toBe(false);
    expect((['xs', 'sm', 'md'] as const).map((v) => splitMode(v, 4000, 60))).toEqual(['drawer', 'drawer', 'drawer']);
    expect([splitMode('lg', 1200, 60), splitMode('lg', 1199, 60), splitMode('xl', 1500, 60)]).toEqual(['split', 'drawer', 'split']);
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

  it('splits at 1440 as a non-modal region', () => {
    mount('lg');
    resize(1280);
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
  });

  it('falls back to the drawer when the list would go under 720px', () => {
    mount('lg');
    resize(1000);
    open('b');
    expect(q('section.pane')).toBeNull();
    expect(q<HTMLDialogElement>('sb-drawer dialog')!.open).toBe(true);
  });

  it('hands a split detail over to the drawer on resize, and back', () => {
    const host = mount('lg');
    resize(1280);
    open('b');
    resize(1000);
    expect(q('section.pane')).toBeNull();
    expect(q<HTMLDialogElement>('sb-drawer dialog')!.open).toBe(true);
    expect(host.sel.selected()).toBe('b');
    resize(1300);
    expect(q('section.pane .detail')!.textContent).toBe('b');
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

  it('remembers the split per page on a fine pointer; no divider and a fixed 60 on a coarse one', () => {
    localStorage.setItem('sb.split.test', '65');
    mount('xl', true);
    resize(1500);
    open('a');
    const divider = q<HTMLElement>('sb-split-divider')!;
    expect(divider.getAttribute('aria-valuenow')).toBe('65');
    expect(q<HTMLElement>('sb-split-host')!.style.getPropertyValue('--split-list')).toBe('65');
    divider.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true }));
    fixture.detectChanges();
    expect(localStorage.getItem('sb.split.test')).toBe('70');
    TestBed.resetTestingModule();
    mount('xl');
    resize(1500);
    open('a');
    expect(q<HTMLElement>('sb-split-host')!.style.getPropertyValue('--split-list')).toBe('60');
    expect(q('sb-split-divider')).toBeNull();
  });

  it('floors the divider at the 720px list minimum', () => {
    mount('xl', true);
    resize(1500);
    open('a');
    expect(q('sb-split-divider')!.getAttribute('aria-valuemin')).toBe('48');
  });

  it('lifts a saved share under the 720px floor to the floor, without overwriting it', () => {
    localStorage.setItem('sb.split.test', '40');
    mount('xl', true);
    resize(1500);
    open('a');
    const share = () => q<HTMLElement>('sb-split-host')!.style.getPropertyValue('--split-list');
    expect(q('section.pane')).not.toBeNull();
    expect([share(), q('sb-split-divider')!.getAttribute('aria-valuenow')]).toEqual(['48', '48']);
    q('sb-split-divider')!.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft', bubbles: true }));
    fixture.detectChanges();
    expect(localStorage.getItem('sb.split.test')).toBe('40');
    resize(2000);
    expect(share()).toBe('40');
  });

  it.each([null, '40'])('takes the drawer at 1199 and splits at 60 from 1200 (saved share: %s)', (saved) => {
    if (saved !== null) localStorage.setItem('sb.split.test', saved);
    mount('xl', true);
    resize(1199);
    open('a');
    expect(q('section.pane')).toBeNull();
    expect(q<HTMLDialogElement>('sb-drawer dialog')!.open).toBe(true);
    resize(1200);
    const divider = q('sb-split-divider')!;
    expect([divider.getAttribute('aria-valuenow'), divider.getAttribute('aria-valuemin')]).toEqual(['60', '60']);
    expect(localStorage.getItem('sb.split.test')).toBe(saved);
  });

  it('leaves a share saved above the default alone, down to where it stops fitting', () => {
    localStorage.setItem('sb.split.test', '70');
    mount('xl', true);
    resize(1029);
    open('a');
    const divider = q('sb-split-divider')!;
    expect([divider.getAttribute('aria-valuenow'), divider.getAttribute('aria-valuemin')]).toEqual(['70', '70']);
    resize(1028);
    expect(q('section.pane')).toBeNull();
  });

  it('decides split or drawer by its own width alone: nothing beside it lends width (v277)', () => {
    mount('lg');
    resize(1016);
    open('a');
    expect(q('section.pane')).toBeNull();
    expect(q<HTMLDialogElement>('sb-drawer dialog')!.open).toBe(true);
    resize(1200);
    expect(q('section.pane .detail')!.textContent).toBe('a');
  });

  it('reads no live column and claims no fold: the docked column is gone (v277 §3.2)', () => {
    const source = readFileSync(join(process.cwd(), 'src/app/ui/split-host.ts'), 'utf8');
    expect(source).not.toMatch(/live-column|liveFoldGain|FOLDED_LIVE_PX|SplitLayoutService|\.claim\(|\.release\(/);
    expect(existsSync(join(process.cwd(), 'src/app/ui/split-layout.service.ts'))).toBe(false);
  });

  it('closes on Esc in split mode and returns focus to where it was', () => {
    const host = mount('lg');
    resize(1280);
    const opener = q<HTMLButtonElement>('.opener')!;
    opener.focus();
    open('b');
    const inPane = q<HTMLButtonElement>('.pane .close')!;
    inPane.focus();
    expect(document.activeElement).toBe(inPane);
    inPane.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
    fixture.detectChanges();
    expect([host.sel.selected(), host.closes]).toEqual([null, 1]);
    expect(document.activeElement).toBe(opener);
  });

  it('leaves Escape to the dialog in drawer mode', () => {
    const host = mount('md');
    resize(1000);
    open('b');
    q('sb-drawer .detail')!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
    fixture.detectChanges();
    expect([host.sel.selected(), host.closes]).toEqual(['b', 0]);
  });

  it('lays the split out list-then-pane with the list share from --split-list', () => {
    const css = componentCss('app/ui/split-host.ts').replace(/\s+/g, ' ');
    expect(css).toMatch(/:host\(\.split\.open\) \{[^}]*display: flex/);
    expect(css).toMatch(/:host\(\.split\.open\) \.list \{[^}]*flex: 0 0 calc\(var\(--split-list\) \* 1%\)/);
    expect(css).toMatch(/\.pane \{[^}]*position: sticky;[^}]*min-width: 0/);
    expect(css).toMatch(/\.step, \.close \{[^}]*min-height: var\(--control-h\)/);
  });

  const escape = (selector: string): KeyboardEvent => {
    const event = new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true });
    q(selector)!.dispatchEvent(event);
    fixture.detectChanges();
    return event;
  };

  it('spends the first Esc on an open hint inside the pane, the next on the pane', () => {
    const host = mount('xl');
    resize(1500);
    open('b');
    q<HTMLButtonElement>('.pane sb-hint .trigger')!.focus();
    fixture.detectChanges();
    expect(q('.pane sb-hint .trigger')!.getAttribute('aria-expanded')).toBe('true');
    escape('.pane sb-hint .trigger');
    expect(q('.pane sb-hint .trigger')!.getAttribute('aria-expanded')).toBe('false');
    expect([host.sel.selected(), host.closes]).toEqual(['b', 0]);
    escape('.pane sb-hint .trigger');
    expect([host.sel.selected(), host.closes]).toEqual([null, 1]);
  });

  it('leaves Esc to a dialog opened inside the pane, unprevented so it can cancel', () => {
    const host = mount('xl');
    resize(1500);
    open('b');
    const dialog = document.createElement('dialog');
    dialog.className = 'inner';
    dialog.append(document.createElement('button'));
    q('.pane .pane-body')!.append(dialog);
    dialog.showModal();
    const event = escape('.pane dialog.inner button');
    expect([host.sel.selected(), host.closes, event.defaultPrevented]).toEqual(['b', 0, false]);
  });
});
