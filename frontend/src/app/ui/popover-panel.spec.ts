import { Component, provideZonelessChangeDetection, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { NavigationEnd, NavigationStart, Router } from '@angular/router';
import { Subject } from 'rxjs';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import { BACKGROUND_REFRESH_INFO } from '../routing/route-loading.service';
import { POPOVER_OPEN_ATTR } from '../testing/popover-polyfill';
import { PopoverDismiss, PopoverPanel, closePopovers, placeBelow } from './popover-panel';

const VIEWPORT = { width: 1440, height: 900 };
const PANEL = { width: 200, height: 300 };
const anchorAt = (left: number, top: number, width = 160, height = 32) => ({ left, top, bottom: top + height, width });

describe('placeBelow (v277 §2.2)', () => {
  it('opens 4px under the anchor with the left edges aligned', () => {
    expect(placeBelow(anchorAt(100, 100), PANEL, VIEWPORT)).toEqual({ top: 136, left: 100 });
  });

  it('takes the gap it is given', () => {
    expect(placeBelow(anchorAt(100, 100), PANEL, VIEWPORT, 0)).toEqual({ top: 132, left: 100 });
  });

  it('flips above when it would cross the bottom margin and fits above', () => {
    expect(placeBelow(anchorAt(100, 700), PANEL, VIEWPORT)).toEqual({ top: 396, left: 100 });
  });

  it('stays below, clamped, when neither side fits and there is more room below', () => {
    expect(placeBelow(anchorAt(100, 200), { width: 200, height: 800 }, VIEWPORT).top).toBe(900 - 8 - 800);
  });

  it('stays 8px inside the left and right edges', () => {
    expect(placeBelow(anchorAt(1400, 100), PANEL, VIEWPORT).left).toBe(1440 - 8 - 200);
    expect(placeBelow(anchorAt(2, 100), PANEL, VIEWPORT).left).toBe(8);
  });

  it('pins a panel taller than the viewport to the top margin', () => {
    expect(placeBelow(anchorAt(100, 400), { width: 200, height: 1000 }, VIEWPORT).top).toBe(8);
  });
});

@Component({
  imports: [PopoverPanel],
  template: `
    <button #trigger type="button" class="trigger">Open</button>
    <div class="panel" [sbPopoverPanel]="trigger" [open]="open()" [fit]="fit()" (dismissed)="note($event)">
      <button type="button" class="inside">Inside</button>
    </div>
    <p class="elsewhere">Elsewhere</p>
  `,
})
class Host {
  readonly open = signal(false);
  readonly fit = signal(false);
  readonly reasons: PopoverDismiss[] = [];
  note(reason: PopoverDismiss): void {
    this.reasons.push(reason);
  }
}

describe('PopoverPanel (v277 §2.2)', () => {
  let fixture: ComponentFixture<Host>;
  let events: Subject<unknown>;
  let router: { events: Subject<unknown>; url: string; currentNavigation: () => { extras: { info?: unknown } } | null };
  const el = () => fixture.nativeElement as HTMLElement;
  const panel = () => el().querySelector('.panel') as HTMLElement;
  const trigger = () => el().querySelector('.trigger') as HTMLButtonElement;
  const setOpen = (open: boolean) => {
    fixture.componentInstance.open.set(open);
    fixture.detectChanges();
  };
  const fire = (target: EventTarget, event: Event) => {
    target.dispatchEvent(event);
    fixture.detectChanges();
  };

  beforeEach(() => {
    events = new Subject<unknown>();
    router = { events, url: '/here', currentNavigation: () => null };
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), { provide: Router, useValue: router }],
    });
    fixture = TestBed.createComponent(Host);
    fixture.detectChanges();
  });

  afterEach(() => {
    const root = document.documentElement as unknown as Record<string, unknown>;
    delete root['clientWidth'];
    delete root['clientHeight'];
  });

  it('is a manual popover on the overlay surface, closed at rest', () => {
    expect(panel().getAttribute('popover')).toBe('manual');
    expect(panel().classList).toContain('elev-overlay');
    expect(panel().hasAttribute(POPOVER_OPEN_ATTR)).toBe(false);
  });

  it('opens like the dialog: sb-pop-in, a §2.6 keyframe over --dur-overlay (v277 §2.6)', () => {
    expect(panel().classList).toContain('sb-pop-in');
    expect(panel().classList).toContain('elev-overlay');
  });

  it('shows the panel while open is true and hides it when it turns false', () => {
    setOpen(true);
    expect(panel().hasAttribute(POPOVER_OPEN_ATTR)).toBe(true);
    setOpen(false);
    expect(panel().hasAttribute(POPOVER_OPEN_ATTR)).toBe(false);
  });

  it('caps a fit panel to the viewport and lets it scroll, so a short window still reaches its foot', () => {
    Object.defineProperty(document.documentElement, 'clientHeight', { configurable: true, value: 600 });
    fixture.componentInstance.fit.set(true);
    setOpen(true);
    expect([panel().style.maxHeight, panel().style.overflowY]).toEqual(['584px', 'auto']);
  });

  it('leaves the height of a panel that did not ask to its own stylesheet', () => {
    setOpen(true);
    expect([panel().style.maxHeight, panel().style.overflowY]).toEqual(['', '']);
  });

  it('places the panel from the anchor rect on open, and again on resize and on scroll', () => {
    const rect = { left: 100, top: 100, bottom: 132, right: 260, width: 160, height: 32 };
    trigger().getBoundingClientRect = () => ({ ...rect, x: rect.left, y: rect.top, toJSON: () => rect }) as DOMRect;
    Object.defineProperty(panel(), 'offsetWidth', { configurable: true, value: 200 });
    Object.defineProperty(panel(), 'offsetHeight', { configurable: true, value: 300 });
    Object.defineProperty(document.documentElement, 'clientWidth', { configurable: true, value: 1440 });
    Object.defineProperty(document.documentElement, 'clientHeight', { configurable: true, value: 900 });

    setOpen(true);
    expect([panel().style.position, panel().style.top, panel().style.left, panel().style.minWidth])
      .toEqual(['fixed', '136px', '100px', '160px']);

    Object.assign(rect, { top: 700, bottom: 732 });
    fire(window, new Event('resize'));
    expect(panel().style.top).toBe('396px');

    Object.assign(rect, { left: 300, right: 460 });
    fire(document.body, new Event('scroll'));
    expect(panel().style.left).toBe('300px');
  });

  it('emits route on a NavigationStart while open, and nothing while closed', () => {
    events.next(new NavigationStart(1, '/elsewhere'));
    expect(fixture.componentInstance.reasons).toEqual([]);
    setOpen(true);
    events.next(new NavigationEnd(1, '/here', '/here'));
    events.next(new NavigationStart(2, '/elsewhere'));
    expect(fixture.componentInstance.reasons).toEqual(['route']);
  });

  it('keeps the panel open through a background reload of the route', () => {
    setOpen(true);
    router.currentNavigation = () => ({ extras: { info: BACKGROUND_REFRESH_INFO } });
    events.next(new NavigationStart(1, '/elsewhere'));
    expect(fixture.componentInstance.reasons).toEqual([]);
  });

  it('keeps the panel open when only the query or fragment changes', () => {
    router.url = '/trades?status=open#top';
    setOpen(true);
    events.next(new NavigationStart(1, '/trades?status=closed'));
    events.next(new NavigationStart(2, '/trades#row-3'));
    events.next(new NavigationStart(3, '/trades'));
    expect(fixture.componentInstance.reasons).toEqual([]);
    events.next(new NavigationStart(4, '/risk?status=open'));
    expect(fixture.componentInstance.reasons).toEqual(['route']);
  });

  it('emits outside on a pointer-down outside both the panel and its anchor', () => {
    setOpen(true);
    fire(trigger(), new Event('pointerdown', { bubbles: true }));
    fire(el().querySelector('.inside')!, new Event('pointerdown', { bubbles: true }));
    expect(fixture.componentInstance.reasons).toEqual([]);
    fire(el().querySelector('.elsewhere')!, new Event('pointerdown', { bubbles: true }));
    expect(fixture.componentInstance.reasons).toEqual(['outside']);
    setOpen(false);
    fire(el().querySelector('.elsewhere')!, new Event('pointerdown', { bubbles: true }));
    expect(fixture.componentInstance.reasons).toEqual(['outside']);
  });

  it('emits escape on Escape inside the panel and keeps the key from reaching a drawer', () => {
    setOpen(true);
    const reached: string[] = [];
    el().addEventListener('keydown', (event) => reached.push((event as KeyboardEvent).key));
    const other = new KeyboardEvent('keydown', { key: 'a', bubbles: true, cancelable: true });
    fire(el().querySelector('.inside')!, other);
    expect(fixture.componentInstance.reasons).toEqual([]);
    const escape = new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true });
    fire(el().querySelector('.inside')!, escape);
    expect(fixture.componentInstance.reasons).toEqual(['escape']);
    expect(escape.defaultPrevented).toBe(true);
    expect(reached).toEqual(['a']);
  });

  it('asks to close when another overlay opens, handing focus to the anchor first', () => {
    closePopovers();
    expect(fixture.componentInstance.reasons).toEqual([]);
    setOpen(true);
    el().querySelector<HTMLButtonElement>('.inside')!.focus();
    closePopovers();
    expect(fixture.componentInstance.reasons).toEqual(['outside']);
    expect(document.activeElement).toBe(trigger());
    setOpen(false);
    closePopovers();
    expect(fixture.componentInstance.reasons).toEqual(['outside']);
  });

  it('leaves focus where it is when another overlay opens and focus is not inside the panel', () => {
    setOpen(true);
    (document.activeElement as HTMLElement | null)?.blur();
    closePopovers();
    expect(document.activeElement).toBe(document.body);
  });

  it('never closes itself: the owner decides', () => {
    setOpen(true);
    fire(el().querySelector('.elsewhere')!, new Event('pointerdown', { bubbles: true }));
    expect(panel().hasAttribute(POPOVER_OPEN_ATTR)).toBe(true);
  });

  it('is destroyed while open without throwing', () => {
    setOpen(true);
    expect(() => fixture.destroy()).not.toThrow();
  });
});

describe('PopoverPanel without the Popover API (fallback)', () => {
  const NAMES = ['showPopover', 'hidePopover', 'togglePopover'] as const;
  const proto = HTMLElement.prototype as unknown as Record<string, unknown>;
  const saved: Record<string, unknown> = {};
  let fixture: ComponentFixture<Host>;

  beforeEach(() => {
    for (const name of NAMES) {
      saved[name] = proto[name];
      delete proto[name];
    }
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), { provide: Router, useValue: { events: new Subject() } }],
    });
    fixture = TestBed.createComponent(Host);
    fixture.detectChanges();
  });

  afterEach(() => {
    for (const name of NAMES) proto[name] = saved[name];
  });

  it('keeps a fixed box with no popover attribute, hidden until open', () => {
    const panel = (fixture.nativeElement as HTMLElement).querySelector('.panel') as HTMLElement;
    expect(panel.hasAttribute('popover')).toBe(false);
    expect([panel.style.position, panel.style.display]).toEqual(['fixed', 'none']);
    fixture.componentInstance.open.set(true);
    fixture.detectChanges();
    expect(panel.style.display).toBe('');
  });
});
