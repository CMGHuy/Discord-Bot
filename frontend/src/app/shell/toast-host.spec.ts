import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ICON_NAMES } from '../ui/icon';
import { provideMotion } from '../ui/motion/motion.service';
import { OverlayStateService } from '../ui/overlay-state';
import { componentCss } from '../ui/testing/component-css';
import { TOAST_META, ToastHost, toastTargetLink } from './toast-host';
import { ToastService } from './toast.service';

describe('ToastHost (spec v254 §4)', () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  function mount(motion = false) {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), provideRouter([]), provideMotion(motion)] });
    const fixture = TestBed.createComponent(ToastHost);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    const shown = () => [...el.querySelectorAll<HTMLElement>('.toast')];
    const text = (sel: string) => shown().map((t) => t.querySelector(sel)!.textContent!.trim());
    /** Leave animations are skipped in TestBed; whenStable lets the removal land (old spec's pattern). */
    const render = async () => {
      fixture.detectChanges();
      await fixture.whenStable();
      fixture.detectChanges();
    };
    return { fixture, el, shown, text, toasts: TestBed.inject(ToastService), render };
  }

  it('names every kind with a distinct existing icon, a label and an edge token', () => {
    const icons = Object.values(TOAST_META).map((m) => m.icon);
    expect(new Set(icons).size).toBe(9);
    for (const icon of icons) expect(ICON_NAMES).toContain(icon);
    expect(Object.fromEntries(Object.entries(TOAST_META).map(([k, m]) => [k, [m.label, m.edge]]))).toEqual({
      info: ['Info', '--text-muted'], warn: ['Warning', '--warn'], error: ['Error', '--neg'],
      alert: ['New alert', '--accent'], fill: ['Filled', '--pos'], target: ['Target hit', '--pos'],
      stop: ['Stop hit', '--neg'], gap: ['Gap', '--neg'], expired: ['Expired', '--text-muted'],
    });
  });

  it('renders icon, label, message and a ✕ per toast, newest first', async () => {
    const { shown, text, toasts, render } = mount();
    toasts.show('Scan triggered');
    toasts.show('Could not close trade', 'error');
    await render();
    expect(text('.toast-message')).toEqual(['Could not close trade', 'Scan triggered']);
    expect(text('.toast-label')).toEqual(['Error', 'Info']);
    expect(shown()[0].classList).toContain('elev-overlay');
    expect(shown()[0].classList).toContain('error');
    expect(shown()[0].querySelector('sb-icon')!.getAttribute('title')).toBe('Error');
    expect(shown()[0].querySelector('button.toast-dismiss')!.getAttribute('aria-label')).toBe('Dismiss');
  });

  it('gives command toasts a role, attention kinds none, and the host no live region', async () => {
    const { el, shown, toasts, render } = mount();
    toasts.show('i');
    toasts.show('w', 'warn');
    toasts.show('e', 'error');
    toasts.show('NVDA stop hit, −1.0R', 'stop');
    await render();
    expect(shown().map((t) => t.getAttribute('role'))).toEqual([null, 'alert', 'status', 'status']);
    expect(el.querySelectorAll('[aria-live]').length).toBe(0);
    expect(el.querySelector('.host')!.hasAttribute('role')).toBe(false);
  });

  it('opens the target from the body and dismisses; without a target the body only dismisses', async () => {
    const { shown, text, toasts, render } = mount();
    const navigate = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    expect(toastTargetLink({ kind: 'trade', id: 'p1' })).toEqual({ commands: ['/dashboard'], queryParams: { trade: 'p1' } });
    toasts.show('Saved');
    toasts.show('AAPL stop hit', 'stop', undefined, { kind: 'trade', id: 'p1' });
    await render();
    shown()[0].querySelector<HTMLButtonElement>('button.toast-body')!.click();
    await render();
    expect(navigate).toHaveBeenCalledWith(['/dashboard'], { queryParams: { trade: 'p1' } });
    expect(text('.toast-message')).toEqual(['Saved']);
    shown()[0].querySelector<HTMLButtonElement>('button.toast-body')!.click();
    await render();
    expect(navigate).toHaveBeenCalledTimes(1);
    expect(shown()).toEqual([]);
  });

  it('dismisses from the ✕ without opening the target', async () => {
    const { shown, toasts, render } = mount();
    const navigate = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    toasts.show('AAPL stop hit', 'stop', undefined, { kind: 'trade', id: 'p1' });
    await render();
    shown()[0].querySelector<HTMLButtonElement>('button.toast-dismiss')!.click();
    await render();
    expect(shown()).toEqual([]);
    expect(navigate).not.toHaveBeenCalled();
  });

  it('keeps an error on screen until its ✕ is pressed', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'Date'] });
    const { shown, text, toasts, render } = mount();
    toasts.show('Saved', 'info', 4000);
    toasts.show('Could not close trade', 'error');
    vi.advanceTimersByTime(60_000);
    vi.useRealTimers();
    await render();
    expect(text('.toast-message')).toEqual(['Could not close trade']);
    shown()[0].querySelector<HTMLButtonElement>('button.toast-dismiss')!.click();
    await render();
    expect(shown()).toEqual([]);
  });

  it('stacks a burst of ten as four plus +6 more', async () => {
    const { el, shown, text, toasts, render } = mount();
    for (let i = 1; i <= 10; i++) toasts.show(`t${i}`, 'stop');
    await render();
    const more = () => el.querySelector<HTMLButtonElement>('button.toast-more');
    expect(text('.toast-message')).toEqual(['t10', 't9', 't8', 't7']);
    expect(more()!.textContent!.trim()).toBe('+6 more');
    expect(more()!.tabIndex).toBe(0);
    shown()[0].querySelector<HTMLButtonElement>('button.toast-dismiss')!.click();
    await render();
    expect(text('.toast-message')).toEqual(['t9', 't8', 't7', 't6']);
    expect(more()!.textContent!.trim()).toBe('+5 more');
    more()!.click();
    await render();
    expect(shown().length).toBe(9);
    expect(more()).toBeNull();
  });

  it('hides the stack while a bottom sheet is dragged', async () => {
    const { el, toasts, render } = mount();
    toasts.show('Saved');
    await render();
    TestBed.inject(OverlayStateService).sheetDragging.set(true);
    await render();
    expect(el.querySelector('.host')!.classList).toContain('dragging');
  });

  it('rings every toast button inside its own box, where no clipping parent can cut it', () => {
    const css = componentCss('app/shell/toast-host.ts').replace(/\s+/g, ' ');
    expect(css).toMatch(
      /\.toast-body:focus-visible, \.toast-dismiss:focus-visible, \.toast-more:focus-visible \{[^}]*outline-offset: -2px; \}/,
    );
  });

  it('scrolls the stack only when expanded, so the collapsed one never clips a shadow', async () => {
    const { el, toasts, render } = mount();
    for (let i = 1; i <= 6; i++) toasts.show(`t${i}`, 'stop');
    await render();
    const host = el.querySelector('.host')!;
    expect(host.classList).not.toContain('expanded');
    el.querySelector<HTMLButtonElement>('button.toast-more')!.click();
    await render();
    expect(host.classList).toContain('expanded');

    const css = componentCss('app/shell/toast-host.ts').replace(/\s+/g, ' ');
    expect(css).not.toMatch(/\.host \{[^}]*(overflow|max-height)/);
    expect(css).toMatch(/\.host\.expanded \{[^}]*max-height: calc\(100dvh - 2 \* var\(--space-20\)\);[^}]*overflow-y: auto/);
    const phone = css.slice(css.indexOf('@media (max-width: 639px)'));
    expect(phone).toMatch(
      /\.host\.expanded \{[^}]*max-height: calc\(100dvh - env\(safe-area-inset-top\) - 2 \* var\(--space-12\)\)/,
    );
  });

  it('wraps a long unbroken token instead of pushing the dismiss button out', () => {
    const css = componentCss('app/shell/toast-host.ts').replace(/\s+/g, ' ');
    expect(css).toMatch(/\.toast-body \{[^}]*min-width: 0;/);
    expect(css).toMatch(/\.toast-message \{[^}]*overflow-wrap: anywhere;/);
  });

  it('sits bottom-right from 640, at the top under the safe area on a phone, hidden while a sheet drags', () => {
    const css = componentCss('app/shell/toast-host.ts').replace(/\s+/g, ' ');
    expect(css).toMatch(/\.host \{[^}]*right: var\(--space-20\);[^}]*bottom: var\(--space-20\)/);
    const phone = css.slice(css.indexOf('@media (max-width: 639px)'));
    expect(phone).toMatch(/\.host \{[^}]*top: calc\(env\(safe-area-inset-top\) \+ var\(--space-12\)\)/);
    expect(phone).toMatch(/\.host \{[^}]*left: var\(--space-12\);[^}]*right: var\(--space-12\);[^}]*bottom: auto/);
    expect(css).toMatch(/\.host\.dragging \{[^}]*visibility: hidden/);
    expect(css).toMatch(/\.toast-dismiss \{[^}]*min-width: var\(--control-h\);[^}]*min-height: var\(--control-h\)/);
    for (const [kind, meta] of Object.entries(TOAST_META)) {
      expect(css, kind).toMatch(new RegExp(`\\.toast\\.${kind} \\{[^}]*border-left-color: var\\(${meta.edge}\\)`));
    }
  });
});

describe('ToastHost motion (v168 §3a)', () => {
  /* v168 §3a: the item pops in and fades out. Source text, because TestBed
   * disables animations and jsdom has no getAnimations(), so neither class
   * is ever observable on a rendered node here. */
  it('enters with sb-pop-in and leaves with sb-fade-out, both defined in _motion.scss', () => {
    const source = readFileSync(join(process.cwd(), 'src/app/shell/toast-host.ts'), 'utf8');
    const item = source.match(/<div class="toast elev-overlay"[^>]*>/)![0];
    expect(item).toContain('animate.enter="sb-pop-in"');
    expect(item).toContain('animate.leave="sb-fade-out"');
    const motion = readFileSync(join(process.cwd(), 'src/styles/_motion.scss'), 'utf8');
    expect(motion).toMatch(/^\.sb-pop-in \{/m);
    expect(motion).toMatch(/^\.sb-fade-out \{/m);
  });
});
