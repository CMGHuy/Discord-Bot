import { Component, input, output, provideZonelessChangeDetection } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Router, RouterLink, provideRouter } from '@angular/router';
import { describe, expect, it, vi } from 'vitest';

import { TapeShock } from '../../api/models';
import { BACKGROUND_REFRESH_INFO } from '../../routing/route-loading.service';
import { RegimeBanner } from '../../stores/regime.store';
import { installDialogPolyfill } from '../../testing/dialog-polyfill';
import { POPOVER_OPEN_ATTR } from '../../testing/popover-polyfill';
import { Viewport, ViewportService } from '../../ui/breakpoints';
import { provideMotion } from '../../ui/motion/motion.service';
import { componentCss, ruleBody } from '../../ui/testing/component-css';
import { viewportStub } from '../../ui/testing/viewport-stub';
import { KillswitchState, StatusEntry, StatusInput, statusEntries, statusSummary } from '../live/live-state';
import { StatusButton, statusAnnouncement, statusTone } from './status-button';
import { StatusMenu } from './status-menu';

/** The menu body has its own spec (V277-60/60c); here it only has to be there and ask for activity. */
@Component({
  selector: 'sb-status-menu',
  imports: [RouterLink],
  template: `
    <a class="status-row" data-row="risk" routerLink="/risk"><span>Risk</span></a>
    <a class="status-row" data-row="awaiting" routerLink="/trades" [queryParams]="{ status: 'PENDING' }">Awaiting</a>
    <button type="button" class="stub-activity" (click)="activityRequested.emit()">Open activity</button>`,
})
class StubMenu {
  readonly entries = input.required<readonly StatusEntry[]>();
  readonly killswitch = input.required<KillswitchState>();
  readonly activityRequested = output<void>();
}

@Component({ template: '' })
class BlankPage {}

const NOW = Date.parse('2026-10-29T13:00:00Z');
const calm: StatusInput = {
  killswitch: 'off', botAlive: true, streamState: 'live', lastSuccess: new Date(NOW - 120_000).toISOString(), now: NOW,
  sessionActive: true, utilisationPct: 50, shock: null, pricesPaused: false, regime: null, intraday: null, phase: 'regular',
};
const REGIME: RegimeBanner = {
  kind: 'reading', label: 'Correction', since: 3, numbers: null, words: null,
};
const SHOCK: TapeShock = {
  label: 'SHOCK', since: null, as_of: null, breadth_pct: null, sectors_down: null, sectors_total: null, spy_atr_move: null,
  qqq_atr_move: null, vix_level: null, vix_chg_pct: null, vix_missing: false,
};
const entriesAt = (change: Partial<StatusInput> = {}) => statusEntries({ ...calm, ...change });

function mount(viewport: Viewport, change: Partial<StatusInput> = {}): ComponentFixture<StatusButton> {
  installDialogPolyfill();
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(), provideMotion(false), provideRouter([{ path: '**', component: BlankPage }]),
      { provide: ViewportService, useValue: viewportStub(viewport) },
    ],
  });
  TestBed.overrideComponent(StatusButton, { remove: { imports: [StatusMenu] }, add: { imports: [StubMenu] } });
  const fixture = TestBed.createComponent(StatusButton);
  fixture.componentRef.setInput('entries', entriesAt(change));
  fixture.componentRef.setInput('killswitch', change.killswitch ?? 'off');
  fixture.detectChanges();
  return fixture;
}
const el = (fixture: ComponentFixture<StatusButton>) => fixture.nativeElement as HTMLElement;
const trigger = (fixture: ComponentFixture<StatusButton>) => el(fixture).querySelector<HTMLButtonElement>('button.status-trigger')!;
const textOf = (fixture: ComponentFixture<StatusButton>, selector: string) => el(fixture).querySelector(selector)?.textContent?.trim() ?? null;
const press = (fixture: ComponentFixture<StatusButton>) => { trigger(fixture).click(); fixture.detectChanges(); };
const popover = (fixture: ComponentFixture<StatusButton>) => el(fixture).querySelector<HTMLElement>('.status-popover')!;
const update = (fixture: ComponentFixture<StatusButton>, change: Partial<StatusInput>) => {
  fixture.componentRef.setInput('entries', entriesAt(change));
  fixture.detectChanges();
  TestBed.tick();
  fixture.detectChanges();
};

describe('StatusButton: label, +n and tone (v277 §3.2)', () => {
  it('labels the button with the worst state and +n from 1024px, every label in its name', () => {
    const fixture = mount('md',{ killswitch: 'engaged', botAlive: false, regime: REGIME });
    expect([textOf(fixture, '.status-label'), textOf(fixture, '.status-more')]).toEqual(['Killswitch engaged', '+2']);
    expect(trigger(fixture).getAttribute('aria-label')).toBe('Status: Killswitch engaged, Bot down, Correction, Market open');
    expect([trigger(fixture).getAttribute('aria-haspopup'), trigger(fixture).getAttribute('aria-expanded')]).toEqual(['dialog', 'false']);
    expect(trigger(fixture).classList).toContain('sb-hit');
  });

  it.each<Viewport>(['xs', 'sm'])('uses the short words below 1024px and keeps the full name (%s)', (viewport) => {
    const fixture = mount(viewport, { streamState: 'dead', utilisationPct: 130 });
    expect([textOf(fixture, '.status-label'), textOf(fixture, '.status-more')]).toEqual(['Offline', '+1']);
    expect(trigger(fixture).getAttribute('aria-label')).toBe('Status: Disconnected, Over cap, Market open');
  });

  it('reads the market phase with no count on a calm book', () => {
    const fixture = mount('lg');
    expect(textOf(fixture, '.status-label')).toBe('Market open');
    expect(el(fixture).querySelector('.status-more')).toBeNull();
  });

  it('toggles aria-expanded from the trigger', () => {
    const fixture = mount('md');
    press(fixture);
    expect(trigger(fixture).getAttribute('aria-expanded')).toBe('true');
    press(fixture);
    expect(trigger(fixture).getAttribute('aria-expanded')).toBe('false');
  });

  it.each<[Partial<StatusInput>, 'tone-neg' | 'tone-warn' | 'tone-neutral']>([
    [{ killswitch: 'unknown' }, 'tone-neg'], [{ botAlive: false }, 'tone-neg'], [{ streamState: 'dead' }, 'tone-neg'],
    [{ shock: SHOCK }, 'tone-warn'], [{ pricesPaused: true }, 'tone-warn'], [{ streamState: 'degraded' }, 'tone-warn'],
    [{ utilisationPct: 85 }, 'tone-warn'], [{ regime: REGIME }, 'tone-neutral'], [{}, 'tone-neutral'],
  ])('%o reads %s, with the risk glyph only for a warning', (change, tone) => {
    const fixture = mount('md', change);
    const host = el(fixture);
    expect(['tone-neg', 'tone-warn', 'tone-neutral'].filter((name) => host.classList.contains(name))).toEqual([tone]);
    expect(trigger(fixture).querySelector('sb-icon.glyph[name="risk"]') !== null).toBe(tone === 'tone-warn');
  });

  it.each<[number, string]>([[1, 'neg'], [3, 'neg'], [4, 'warn'], [7, 'warn'], [8, 'neutral'], [9, 'neutral']])(
    'statusTone(%s) is %s', (rank, tone) => expect(statusTone(rank as StatusEntry['rank'])).toBe(tone));
});

describe('StatusButton: announcements (v277 §3.2)', () => {
  it('announces nothing on first render', () => {
    const fixture = mount('md', { botAlive: false });
    expect([textOf(fixture, '.status-polite'), textOf(fixture, '.status-assertive')]).toEqual(['', '']);
    expect(el(fixture).querySelector('.status-polite')!.getAttribute('aria-live')).toBe('polite');
    expect(el(fixture).querySelector('.status-assertive')!.getAttribute('aria-live')).toBe('assertive');
  });

  it('announces a label change politely and the killswitch assertively', () => {
    const fixture = mount('md');
    update(fixture, { botAlive: false });
    expect(textOf(fixture, '.status-polite')).toBe('Status: Bot down');
    update(fixture, { botAlive: false, killswitch: 'engaged' });
    expect(textOf(fixture, '.status-assertive')).toBe('Killswitch engaged');
    expect(textOf(fixture, '.status-polite')).toBe('');
  });

  it('announces a second killswitch engagement, the assertive region emptied in between', () => {
    const fixture = mount('md');
    update(fixture, { killswitch: 'engaged' });
    update(fixture, {});
    expect([textOf(fixture, '.status-assertive'), textOf(fixture, '.status-polite')]).toEqual(['', 'Status: Market open']);
    update(fixture, { killswitch: 'engaged' });
    expect([textOf(fixture, '.status-assertive'), textOf(fixture, '.status-polite')]).toEqual(['Killswitch engaged', '']);
  });

  it('announces a repeated polite text after an assertive change', () => {
    const fixture = mount('md');
    update(fixture, { botAlive: false });
    update(fixture, { botAlive: false, killswitch: 'engaged' });
    expect(textOf(fixture, '.status-polite')).toBe('');
    update(fixture, { botAlive: false });
    expect([textOf(fixture, '.status-polite'), textOf(fixture, '.status-assertive')]).toEqual(['Status: Bot down', '']);
  });

  it('words each change once, and stays quiet while the label holds', () => {
    const at = (change: Partial<StatusInput>) => statusSummary(entriesAt(change));
    expect(statusAnnouncement(null, at({}))).toBeNull();
    expect(statusAnnouncement(at({}), at({}))).toBeNull();
    expect(statusAnnouncement(at({}), at({ streamState: 'dead' }))).toEqual({ assertive: false, text: 'Status: Disconnected' });
    expect(statusAnnouncement(at({}), at({ killswitch: 'unknown' }))).toEqual({ assertive: true, text: 'Killswitch unknown' });
    expect(statusAnnouncement(at({ killswitch: 'engaged' }), at({ killswitch: 'engaged', botAlive: false })))
      .toEqual({ assertive: false, text: 'Status: Killswitch engaged +1' });
  });
});

describe('StatusButton styles', () => {
  const css = componentCss('app/shell/status/status-button.ts');
  it('is a control-height target, never shouting', () => {
    expect(ruleBody(css, '.status-trigger')).toContain('min-height: var(--control-h)');
    expect(ruleBody(css, '.status-trigger')).toContain('min-width: var(--hit-min)');
    expect(css).not.toMatch(/text-transform:\s*uppercase/);
  });
  it('colours ranks 1-3 in --neg and 4-7 in --warn', () => {
    expect(ruleBody(css, ':host(.tone-neg) .status-trigger')).toContain('color: var(--neg)');
    expect(ruleBody(css, ':host(.tone-warn) .status-trigger')).toContain('color: var(--warn)');
  });
  it('hides the live regions visually, never from a screen reader', () => {
    expect(ruleBody(css, '.status-live')).toContain('clip-path: inset(50%)');
    expect(ruleBody(css, '.status-live')).not.toContain('display: none');
  });
});

describe('StatusButton: the menu opens as a popover from 1024px, a drawer below (v277 §3.2)', () => {
  it.each<Viewport>(['md', 'sm'])('renders no menu while closed (%s)', (viewport) => {
    expect(el(mount(viewport)).querySelector('sb-status-menu')).toBeNull();
  });

  it('opens a top-layer dialog named Status from 1024px', () => {
    const fixture = mount('md');
    press(fixture);
    const panel = popover(fixture);
    expect(panel.hasAttribute(POPOVER_OPEN_ATTR)).toBe(true);
    expect([panel.getAttribute('role'), panel.getAttribute('aria-label'), panel.getAttribute('popover')]).toEqual(['dialog', 'Status', 'manual']);
    expect(panel.classList).toContain('elev-overlay');
    expect(panel.querySelector('sb-status-menu')).not.toBeNull();
    expect(el(fixture).querySelector('sb-drawer')).toBeNull();
  });

  it('closes on Escape inside it and hands focus back to the button', () => {
    const fixture = mount('lg');
    press(fixture);
    popover(fixture).querySelector('.stub-activity')!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    fixture.detectChanges();
    expect(popover(fixture).hasAttribute(POPOVER_OPEN_ATTR)).toBe(false);
    expect(trigger(fixture).getAttribute('aria-expanded')).toBe('false');
    expect(document.activeElement).toBe(trigger(fixture));
  });

  it('keeps the menu inside a short window: it is capped to the viewport and scrolls', () => {
    const fixture = mount('lg');
    press(fixture);
    expect(popover(fixture).style.overflowY).toBe('auto');
    expect(popover(fixture).style.maxHeight).toMatch(/px$/);
  });

  it('closes on a press outside it, and toggles shut from the button', () => {
    const fixture = mount('md');
    press(fixture);
    document.body.dispatchEvent(new Event('pointerdown', { bubbles: true }));
    fixture.detectChanges();
    expect(popover(fixture).hasAttribute(POPOVER_OPEN_ATTR)).toBe(false);
    press(fixture);
    press(fixture);
    expect(popover(fixture).hasAttribute(POPOVER_OPEN_ATTR)).toBe(false);
  });

  it('opens an sb-drawer headed Status below 1024px, never the popover', () => {
    const fixture = mount('sm');
    press(fixture);
    const dialog = el(fixture).querySelector<HTMLDialogElement>('sb-drawer.status-drawer dialog')!;
    expect(dialog.open).toBe(true);
    expect(dialog.querySelector('header h2')!.textContent!.trim()).toBe('Status');
    expect(dialog.querySelector('sb-status-menu')).not.toBeNull();
    expect(popover(fixture).hasAttribute(POPOVER_OPEN_ATTR)).toBe(false);
  });

  it('closes the drawer from its close button', () => {
    const fixture = mount('xs');
    press(fixture);
    el(fixture).querySelector<HTMLButtonElement>('sb-drawer header button.close')!.click();
    fixture.detectChanges();
    expect(trigger(fixture).getAttribute('aria-expanded')).toBe('false');
  });

  it.each<Viewport>(['md', 'sm'])('closes the menu, then asks for activity (%s)', (viewport) => {
    const fixture = mount(viewport);
    const asked = vi.fn();
    fixture.componentInstance.activityRequested.subscribe(asked);
    press(fixture);
    el(fixture).querySelector<HTMLButtonElement>('.stub-activity')!.click();
    fixture.detectChanges();
    expect(asked).toHaveBeenCalledTimes(1);
    expect(trigger(fixture).getAttribute('aria-expanded')).toBe('false');
  });

  it('sizes the popover body without restating the overlay surface', () => {
    const body = ruleBody(componentCss('app/shell/status/status-button.ts'), '.status-popover');
    expect(body).toContain('padding: var(--space-12)');
    expect(body).not.toMatch(/background|box-shadow|border:/);
  });
});

describe('StatusButton: the menu gives way to the page it opens (v277 §3.2)', () => {
  const expanded = (fixture: ComponentFixture<StatusButton>) => trigger(fixture).getAttribute('aria-expanded');
  const go = async (fixture: ComponentFixture<StatusButton>, url: string, info?: unknown) => {
    await TestBed.inject(Router).navigateByUrl(url, { info });
    fixture.detectChanges();
  };

  it.each<[Viewport, string, string]>([
    ['xs', '/dashboard', 'risk'], ['sm', '/dashboard', 'awaiting'], ['sm', '/risk', 'risk'], ['xs', '/trades', 'awaiting'],
    ['md', '/trades', 'awaiting'], ['md', '/risk', 'risk'],
  ])('shuts when a row is followed (%s, from %s, %s row)', async (viewport, from, row) => {
    const fixture = mount(viewport);
    await go(fixture, from);
    press(fixture);
    const link = el(fixture).querySelector<HTMLElement>(`a[data-row="${row}"]`)!;
    (link.firstElementChild as HTMLElement | null ?? link).click();
    await fixture.whenStable();
    fixture.detectChanges();
    expect(expanded(fixture)).toBe('false');
    expect(el(fixture).querySelector('sb-status-menu')).toBeNull();
    expect(el(fixture).querySelector<HTMLDialogElement>('sb-drawer dialog')?.open ?? false).toBe(false);
    expect(TestBed.inject(Router).url.startsWith(row === 'risk' ? '/risk' : '/trades?status=PENDING')).toBe(true);
  });

  it.each<[Viewport, string, string]>([
    ['md', '/risk', 'risk'], ['lg', '/trades', 'awaiting'], ['sm', '/risk', 'risk'], ['xs', '/trades', 'awaiting'],
  ])('keeps focus on the button when a row leads to the page already open (%s, %s)', async (viewport, from, row) => {
    const fixture = mount(viewport);
    await go(fixture, from);
    press(fixture);
    const link = el(fixture).querySelector<HTMLElement>(`a[data-row="${row}"]`)!;
    link.focus();
    link.click();
    fixture.detectChanges();
    await fixture.whenStable();
    expect(document.activeElement).toBe(trigger(fixture));
  });

  it.each<Viewport>(['xs', 'sm', 'md', 'lg'])('focuses the button before asking for activity (%s)', (viewport) => {
    const fixture = mount(viewport);
    let focused: Element | null = null;
    fixture.componentInstance.activityRequested.subscribe(() => (focused = document.activeElement));
    press(fixture);
    const activity = el(fixture).querySelector<HTMLButtonElement>('.stub-activity')!;
    activity.focus();
    activity.click();
    expect(focused).toBe(trigger(fixture));
  });

  it('closes on Escape on the button itself and keeps the key from anything around it (v277 §3.2)', () => {
    const fixture = mount('md');
    press(fixture);
    trigger(fixture).focus();
    const key = new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true });
    const outer = vi.fn();
    el(fixture).addEventListener('keydown', outer);
    trigger(fixture).dispatchEvent(key);
    fixture.detectChanges();
    expect(expanded(fixture)).toBe('false');
    expect(popover(fixture).hasAttribute(POPOVER_OPEN_ATTR)).toBe(false);
    expect([key.defaultPrevented, outer.mock.calls.length]).toEqual([true, 0]);
    expect(document.activeElement).toBe(trigger(fixture));
  });

  it('leaves Escape on a closed button to whatever is around it', () => {
    const fixture = mount('md');
    const key = new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true });
    trigger(fixture).dispatchEvent(key);
    expect(key.defaultPrevented).toBe(false);
  });

  it.each<Viewport>(['xs', 'sm'])('shuts the drawer when the route path changes (%s)', async (viewport) => {
    const fixture = mount(viewport);
    await go(fixture, '/dashboard');
    press(fixture);
    await go(fixture, '/system');
    expect(expanded(fixture)).toBe('false');
    expect(el(fixture).querySelector<HTMLDialogElement>('sb-drawer dialog')!.open).toBe(false);
  });

  it('keeps the drawer open over a query refresh of the same path', async () => {
    const fixture = mount('sm');
    await go(fixture, '/trades');
    press(fixture);
    await go(fixture, '/trades?page=2');
    await go(fixture, '/trades?page=2&at=1', BACKGROUND_REFRESH_INFO);
    expect(expanded(fixture)).toBe('true');
    expect(el(fixture).querySelector<HTMLDialogElement>('sb-drawer dialog')!.open).toBe(true);
  });
});
