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

  it('follows a close the browser made itself and steps back over its entry once', () => {
    const { fixture, sheet, content, set } = mount();
    set(true);
    sheet().close();
    fixture.detectChanges();
    expect(fixture.componentInstance.open()).toBe(false);
    expect(content()).toBeNull();
    expect(back).toHaveBeenCalledTimes(1);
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
