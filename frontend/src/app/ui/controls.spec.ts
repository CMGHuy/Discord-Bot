import { Component, provideZonelessChangeDetection, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { Button } from './button';
import { ARM_MS, ConfirmDialog, HOLD_MS, HOLD_STEPS, armedLabel } from './confirm-dialog';
import { FilterBar, FilterChip, FilterChips } from './filter-bar';
import { Checkbox, Select, TextInput } from './form-controls';
import { installDialogPolyfill } from '../testing/dialog-polyfill';
import { ControlRow, Drawer, Tab, TabBar } from './layout';
import { EXIT_FALLBACK_MS } from './motion/exit';
import { provideMotion } from './motion/motion.service';
import { ViewportService } from './breakpoints';
import { SelectionModel } from './selection';
import { componentCss } from './testing/component-css';
import { compileScssFile } from './testing/compile-scss';
import { viewportStub } from './testing/viewport-stub';

/** v277 §2.2: sb-select's mode is stated, never left to jsdom's missing matchMedia. */
const NATIVE_SELECT = { provide: ViewportService, useValue: viewportStub('md') };

/* NG41 — input and layout.
 *
 * Concentrated on the three things that are behaviour rather than paint: the
 * confirm dialog's insistence on naming a consequence, the tab strip's
 * keyboard handling, and the modal open/close plumbing. Styling is not
 * asserted anywhere.
 */

const CHIPS: FilterChip[] = [
  { value: 'open', label: 'Open', count: 4 },
  { value: 'win', label: 'Win' },
];

const TABS: Tab[] = [
  { id: 'plan', label: 'Plan' },
  { id: 'live', label: 'Live' },
  { id: 'chart', label: 'Chart' },
];

@Component({
  imports: [
    Button,
    ConfirmDialog,
    FilterBar,
    FilterChips,
    Select,
    TextInput,
    Checkbox,
    TabBar,
    Drawer,
    ControlRow,
  ],
  template: `
    <button sb-button [variant]="variant()" [loading]="working()" (click)="onClick()">Go</button>

    <sb-filter-bar [activeCount]="activeCount()" (cleared)="onCleared()">
      <sb-select [(value)]="strategy" [options]="[{ value: 'rsi', label: 'RSI' }]" label="Strategy" />
      <sb-text-input [(value)]="ticker" label="Ticker" />
      <sb-checkbox [(checked)]="noted" label="Has note" />
    </sb-filter-bar>

    <!-- Placed AFTER the filter bar on purpose: the existing checkbox
         assertions use querySelector, which takes the first match in document
         order, so the bare checkbox above stays the one they mean. -->
    <sb-checkbox label="Only changed" topLabel="Filter" [(checked)]="flagged" />

    <sb-filter-chips [chips]="chips" [selected]="status()" (selectedChange)="status.set($event)" />

    <sb-tab-bar [tabs]="tabs" [active]="tab()" (activeChange)="tab.set($event)" />

    <sb-confirm-dialog
      [open]="confirmOpen()"
      title="Delete trade"
      consequence="AAPL, opened 3 Jan. Its notes and history are deleted permanently."
      [requireHold]="holdRequired()"
      (confirmed)="onConfirmed()"
      (cancelled)="onCancelled()"
    />

    <sb-drawer [open]="drawerOpen()" heading="Details" (closed)="drawerOpen.set(false)" />

    <sb-control-row>
      <sb-text-input label="Search" [(value)]="query" />
      <button sb-button>Go</button>
    </sb-control-row>
    <sb-control-row [stacked]="true"><button sb-button>Kill</button></sb-control-row>
  `,
})
class Host {
  readonly variant = signal<'primary' | 'danger'>('primary');
  readonly working = signal(false);
  readonly activeCount = signal(0);
  readonly chips = CHIPS;
  readonly tabs = TABS;
  readonly status = signal<string | null>(null);
  readonly tab = signal('plan');
  readonly confirmOpen = signal(false);
  readonly holdRequired = signal(false);
  readonly drawerOpen = signal(false);

  readonly strategy = signal('');
  readonly ticker = signal('');
  readonly noted = signal(false);
  readonly flagged = signal(false);
  readonly query = signal('');

  clicks = 0;
  cleared = 0;
  confirmed = 0;
  cancelled = 0;

  // Angular template expressions have no `++` and no statement sequences,
  // so the counters are bumped through methods.
  onClick(): void {
    this.clicks += 1;
  }
  onCleared(): void {
    this.cleared += 1;
  }
  onConfirmed(): void {
    this.confirmed += 1;
  }
  onCancelled(): void {
    this.cancelled += 1;
    this.confirmOpen.set(false);
  }
}

describe('input and layout components', () => {
  let fixture: ComponentFixture<Host>;
  let host: Host;

  beforeEach(() => {
    // jsdom has no showModal()/close(); see the polyfill for why `<dialog>`
    // stays anyway.
    installDialogPolyfill();
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), NATIVE_SELECT] });
    fixture = TestBed.createComponent(Host);
    host = fixture.componentInstance;
    fixture.detectChanges();
  });

  const el = (): HTMLElement => fixture.nativeElement;
  const q = <T extends Element>(selector: string) => el().querySelector(selector) as T;

  /* -- button ------------------------------------------------------------ */

  it('paints a real button element rather than wrapping one', () => {
    // The element in the DOM is the button the browser knows how to operate.
    const button = q<HTMLButtonElement>('button[sb-button]');
    expect(button.tagName).toBe('BUTTON');
    expect(button.className).toContain('primary');
  });

  it('locks while a command is in flight so it cannot be sent twice', () => {
    host.working.set(true);
    fixture.detectChanges();

    const button = q<HTMLButtonElement>('button[sb-button]');
    expect(button.disabled).toBe(true);
    expect(button.getAttribute('aria-busy')).toBe('true');

    button.click();
    expect(host.clicks).toBe(0);
  });

  /* -- filters ------------------------------------------------------------ */

  it('says nothing about filters when none are on', () => {
    expect(el().textContent).not.toContain('active');
    expect(el().textContent).not.toContain('Clear all');
  });

  it('states how many filters are on and offers one click to clear them', () => {
    // A filtered table that looks like an empty one is the main way a list
    // tool wastes an afternoon.
    host.activeCount.set(3);
    fixture.detectChanges();

    expect(q('.active').textContent).toContain('3 active');
    [...el().querySelectorAll('button')]
      .find((b) => b.textContent!.includes('Clear all'))!
      .click();
    expect(host.cleared).toBe(1);
  });

  it('always offers a route back to unfiltered', () => {
    host.status.set('open');
    fixture.detectChanges();

    const all = q<HTMLButtonElement>('sb-filter-chips .chip');
    expect(all.textContent!.trim()).toBe('All');
    all.click();
    fixture.detectChanges();

    expect(host.status()).toBeNull();
  });

  it('marks the selected chip as pressed, and only that one', () => {
    host.status.set('open');
    fixture.detectChanges();

    const pressed = [...el().querySelectorAll('sb-filter-chips .chip')].map((c) =>
      c.getAttribute('aria-pressed'),
    );
    expect(pressed).toEqual(['false', 'true', 'false']);
  });

  it('shows a chip count only when the store supplied one', () => {
    const chips = [...el().querySelectorAll('sb-filter-chips .chip')];
    expect(chips[1].textContent).toContain('4');
    expect(chips[2].querySelector('.count')).toBeNull();
  });

  /* -- form controls ------------------------------------------------------ */

  it('binds a select, a text input and a checkbox two ways', () => {
    const select = q<HTMLSelectElement>('sb-select select');
    select.value = 'rsi';
    select.dispatchEvent(new Event('change'));
    expect(host.strategy()).toBe('rsi');

    const input = q<HTMLInputElement>('sb-text-input input');
    input.value = 'AAPL';
    input.dispatchEvent(new Event('input'));
    expect(host.ticker()).toBe('AAPL');

    q<HTMLInputElement>('sb-checkbox input').click();
    expect(host.noted()).toBe(true);
  });

  it('associates every control with a real label element', () => {
    // Clicking the text focuses the control, and the accessibility tree gets
    // the association without an aria attribute to keep in sync.
    expect(q('sb-select label')).not.toBeNull();
    expect(q('sb-text-input label')).not.toBeNull();
    expect(q('sb-checkbox label')).not.toBeNull();
  });

  it('renders a top label above the box when one is given', () => {
    const top = fixture.nativeElement.querySelector('sb-checkbox .top-label');
    expect(top?.textContent?.trim()).toBe('Filter');
  });

  it('keeps the inline caption as the checkbox own name', () => {
    // Scoped to the checkbox that HAS a top label -- the template holds two,
    // and the bare one in the filter bar is first in document order.
    const boxes: Element[] = Array.from(
      fixture.nativeElement.querySelectorAll('sb-checkbox'),
    );
    const stacked = boxes.find((el) => el.querySelector('.top-label'));
    const caption = stacked?.querySelector('.box span');
    expect(caption?.textContent?.trim()).toBe('Only changed');
  });

  /* -- control row -------------------------------------------------------- */

  /* Scoped to the host's OWN rows. sb-filter-bar and sb-confirm-dialog are
     themselves sb-control-row consumers now, and their rows come first in
     document order -- an unscoped querySelector would assert against the
     filter bar instead of the two rows this block declares. */
  const ownRows = (): Element[] =>
    Array.from(fixture.nativeElement.children as HTMLCollection).filter(
      (el) => el.tagName.toLowerCase() === 'sb-control-row',
    );

  it('projects its controls', () => {
    const row = ownRows()[0].querySelector('.row');
    expect(row?.querySelector('sb-text-input')).toBeTruthy();
    expect(row?.querySelector('button[sb-button]')).toBeTruthy();
  });

  it('marks a stacked row so it can collapse at narrow widths', () => {
    const rows = ownRows().map((el) => el.querySelector('.row')!);
    expect(rows[0].classList.contains('stacked')).toBe(false);
    expect(rows[1].classList.contains('stacked')).toBe(true);
  });

  it('omits the top label element entirely when unset', () => {
    const bare = fixture.nativeElement.querySelectorAll('sb-checkbox');
    // The template's other checkbox has no topLabel.
    const without = Array.from(bare).find(
      (el) => !(el as Element).querySelector('.top-label'),
    );
    expect(without).toBeTruthy();
  });

  /* -- tab bar ------------------------------------------------------------ */

  it('exposes the strip as a tablist with one selected tab', () => {
    expect(q('[role=tablist]')).not.toBeNull();
    const selected = [...el().querySelectorAll('[role=tab]')].map((t) =>
      t.getAttribute('aria-selected'),
    );
    expect(selected).toEqual(['true', 'false', 'false']);
  });

  it('keeps exactly one tab in the tab order', () => {
    const indexes = [...el().querySelectorAll('[role=tab]')].map((t) =>
      t.getAttribute('tabindex'),
    );
    expect(indexes).toEqual(['0', '-1', '-1']);
  });

  // Merged (v268) from "moves between tabs with the arrow keys", "wraps around rather than
  // dead-ending at the strip edge" and "ignores keys that are not arrows".
  it.each([
    { case: 'moves between tabs with the arrow keys', key: 'ArrowRight', expected: 'live' },
    { case: 'wraps around rather than dead-ending at the strip edge', key: 'ArrowLeft', expected: 'chart' },
    { case: 'ignores keys that are not arrows', key: 'a', expected: 'plan' },
  ])('the tab strip $case', ({ key, expected }) => {
    q('[role=tablist]').dispatchEvent(new KeyboardEvent('keydown', { key }));
    fixture.detectChanges();
    expect(host.tab()).toBe(expected);
  });

  /* -- confirm dialog ----------------------------------------------------- */

  it('names what is being destroyed instead of asking "are you sure"', () => {
    // The whole reason the component exists. `consequence` is a required
    // input so a call site cannot omit it and get a generic dialog.
    host.confirmOpen.set(true);
    fixture.detectChanges();

    const text = q('sb-confirm-dialog').textContent!;
    expect(text).toContain('AAPL, opened 3 Jan');
    expect(text).toContain('deleted permanently');
    expect(text.toLowerCase()).not.toContain('are you sure');
  });

  it('opens and closes the native dialog from the input', () => {
    const dialog = q<HTMLDialogElement>('sb-confirm-dialog dialog');
    expect(dialog.open).toBe(false);

    host.confirmOpen.set(true);
    fixture.detectChanges();
    expect(dialog.open).toBe(true);

    host.confirmOpen.set(false);
    fixture.detectChanges();
    expect(dialog.open).toBe(false);
  });

  it('defaults the confirm action to danger-quiet, the housekeeping variant (v195 correction 6)', () => {
    host.confirmOpen.set(true);
    fixture.detectChanges();

    const confirm = [...el().querySelectorAll('sb-confirm-dialog button')].at(-1)!;
    expect(confirm.classList).toContain('danger-quiet');
    expect(confirm.classList).not.toContain('danger');
  });

  it('routes cancelling and dismissing down the same path', () => {
    host.confirmOpen.set(true);
    fixture.detectChanges();

    const cancel = q<HTMLButtonElement>('sb-confirm-dialog button');
    cancel.click();
    fixture.detectChanges();

    expect(host.cancelled).toBe(1);
    expect(host.confirmed).toBe(0);
    expect(q<HTMLDialogElement>('sb-confirm-dialog dialog').open).toBe(false);
  });

  /* -- drawer -------------------------------------------------------------- */

  it('opens the drawer as a modal and reports its own dismissal', () => {
    const drawer = q<HTMLDialogElement>('sb-drawer dialog');

    host.drawerOpen.set(true);
    fixture.detectChanges();
    expect(drawer.open).toBe(true);

    q<HTMLButtonElement>('sb-drawer .close').click();
    fixture.detectChanges();

    expect(host.drawerOpen()).toBe(false);
    expect(drawer.open).toBe(false);
  });
});

describe('input and layout components with the listbox select (v277 §2.2)', () => {
  it('binds the listbox select two ways and keeps its label element', () => {
    installDialogPolyfill();
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        { provide: ViewportService, useValue: viewportStub('md', { finePointer: true, listboxSelect: true }) },
      ],
    });
    const fixture = TestBed.createComponent(Host);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('sb-select select')).toBeNull();
    expect(el.querySelector('sb-select label')).not.toBeNull();
    (el.querySelector('sb-select button.select-trigger') as HTMLButtonElement).click();
    fixture.detectChanges();
    (el.querySelector('sb-select li.select-option') as HTMLElement).click();
    fixture.detectChanges();
    expect(fixture.componentInstance.strategy()).toBe('rsi');
  });
});

/* -- v168 §3a: dialogs play their exit before closing ---------------------
 *
 * The global test default is Motion = Off (src/test-setup.ts), under which
 * every close is immediate and the cases above hold unchanged. These opt in.
 * jsdom never fires animationend, so each case dispatches it on the dialog
 * (or lets EXIT_FALLBACK_MS run out). */
describe('dialog exits under Motion = On (v168 §3a)', () => {
  let fixture: ComponentFixture<Host>;
  let host: Host;

  beforeEach(() => {
    installDialogPolyfill();
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), provideMotion(true)] });
    fixture = TestBed.createComponent(Host);
    host = fixture.componentInstance;
    fixture.detectChanges();
  });

  afterEach(() => vi.useRealTimers());

  const el = (): HTMLElement => fixture.nativeElement;
  const q = <T extends Element>(selector: string) => el().querySelector(selector) as T;
  const end = (target: Element) => target.dispatchEvent(new Event('animationend'));
  const escape = (target: Element) => {
    const event = new Event('cancel', { cancelable: true });
    target.dispatchEvent(event);
    return event;
  };

  function openDrawer(): HTMLDialogElement {
    host.drawerOpen.set(true);
    fixture.detectChanges();
    return q<HTMLDialogElement>('sb-drawer dialog');
  }

  function openConfirm(): HTMLDialogElement {
    host.confirmOpen.set(true);
    fixture.detectChanges();
    return q<HTMLDialogElement>('sb-confirm-dialog dialog');
  }

  it('slides the drawer in while it is open', () => {
    expect(openDrawer().classList).toContain('sb-drawer-in');
  });

  it('plays the drawer exit, keeping the body mounted, then closes on animationend', () => {
    const drawer = openDrawer();
    q<HTMLButtonElement>('sb-drawer .close').click();
    fixture.detectChanges();
    expect(drawer.open).toBe(true);
    expect(drawer.classList).toContain('sb-drawer-out');
    expect(drawer.classList).not.toContain('sb-drawer-in');
    expect(q('sb-drawer .drawer-content')).not.toBeNull();
    expect(host.drawerOpen()).toBe(true);

    end(drawer);
    fixture.detectChanges();
    expect(drawer.open).toBe(false);
    expect(host.drawerOpen()).toBe(false);
    expect(drawer.classList).not.toContain('sb-drawer-out');
  });

  it('sends Escape down the same path instead of the native close', () => {
    const drawer = openDrawer();
    const event = escape(drawer);
    fixture.detectChanges();
    expect(event.defaultPrevented).toBe(true);
    expect(drawer.open).toBe(true);
    expect(drawer.classList).toContain('sb-drawer-out');
    end(drawer);
    fixture.detectChanges();
    expect(host.drawerOpen()).toBe(false);
  });

  it('sends a backdrop click down the same path', () => {
    const drawer = openDrawer();
    // jsdom's rect is all zeros, so any point with a positive x is outside it.
    drawer.dispatchEvent(new MouseEvent('click', { bubbles: true, clientX: 600, clientY: 300 }));
    fixture.detectChanges();
    expect(drawer.classList).toContain('sb-drawer-out');
    end(drawer);
    fixture.detectChanges();
    expect(drawer.open).toBe(false);
  });

  it('closes on the fallback timer if animationend never arrives', () => {
    const drawer = openDrawer();
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    q<HTMLButtonElement>('sb-drawer .close').click();
    vi.advanceTimersByTime(EXIT_FALLBACK_MS);
    fixture.detectChanges();
    expect(drawer.open).toBe(false);
    expect(host.drawerOpen()).toBe(false);
  });

  it('pops the confirm dialog in and fades it out before cancelling, once', () => {
    const dialog = openConfirm();
    expect(dialog.classList).toContain('sb-pop-in');
    const cancel = q<HTMLButtonElement>('sb-confirm-dialog button');
    cancel.click();
    cancel.click();
    fixture.detectChanges();
    expect(dialog.classList).toContain('sb-fade-out');
    expect(dialog.open).toBe(true);
    expect(host.cancelled).toBe(0);

    end(dialog);
    fixture.detectChanges();
    expect(host.cancelled).toBe(1);
    expect(host.confirmed).toBe(0);
    expect(dialog.open).toBe(false);
  });

  it('sends Escape on the confirm dialog down the same path', () => {
    const dialog = openConfirm();
    const event = escape(dialog);
    fixture.detectChanges();
    expect(event.defaultPrevented).toBe(true);
    expect(dialog.classList).toContain('sb-fade-out');
    end(dialog);
    fixture.detectChanges();
    expect(host.cancelled).toBe(1);
  });

  it('plays the in-animation again when reopened after an exit', () => {
    const drawer = openDrawer();
    q<HTMLButtonElement>('sb-drawer .close').click();
    end(drawer);
    fixture.detectChanges();
    openDrawer();
    expect(drawer.classList).toContain('sb-drawer-in');
    expect(drawer.classList).not.toContain('sb-drawer-out');
  });
});

describe('dialog exits under Motion = Off (v168 §3a)', () => {
  let fixture: ComponentFixture<Host>;
  let host: Host;

  beforeEach(() => {
    installDialogPolyfill();
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), provideMotion(false)] });
    fixture = TestBed.createComponent(Host);
    host = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('closes at once on Escape and on a backdrop click, adding no exit class', () => {
    host.drawerOpen.set(true);
    fixture.detectChanges();
    const drawer = (fixture.nativeElement as HTMLElement).querySelector<HTMLDialogElement>('sb-drawer dialog')!;
    const event = new Event('cancel', { cancelable: true });
    drawer.dispatchEvent(event);
    fixture.detectChanges();
    expect(event.defaultPrevented).toBe(true);
    expect(drawer.open).toBe(false);
    expect(drawer.classList).not.toContain('sb-drawer-out');

    host.drawerOpen.set(true);
    fixture.detectChanges();
    drawer.dispatchEvent(new MouseEvent('click', { bubbles: true, clientX: 600, clientY: 300 }));
    fixture.detectChanges();
    expect(drawer.open).toBe(false);
    expect(host.drawerOpen()).toBe(false);
  });
});

@Component({
  imports: [ConfirmDialog],
  template: `
    <sb-confirm-dialog
      [open]="true"
      title="Engage the killswitch"
      consequence="No new trade opens until it is released."
      [destructive]="destructive()"
      [dangerVariant]="variant()"
      [requireHold]="false"
    />
  `,
})
class DangerHost {
  readonly destructive = signal(true);
  readonly variant = signal<'danger' | 'danger-quiet'>('danger');
}

/* v195 Phase 2, correction 6: the killswitch confirms on the solid danger,
 * everything else on danger-quiet; a non-destructive confirm stays primary. */
describe('ConfirmDialog dangerVariant', () => {
  let fixture: ComponentFixture<DangerHost>;

  beforeEach(() => {
    installDialogPolyfill();
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    fixture = TestBed.createComponent(DangerHost);
    fixture.detectChanges();
  });

  const confirm = (): HTMLButtonElement =>
    [...(fixture.nativeElement as HTMLElement).querySelectorAll<HTMLButtonElement>('sb-confirm-dialog button')].at(-1)!;

  it('paints the confirm action solid danger when the caller asks for it', () => {
    expect(confirm().classList).toContain('danger');
    expect(confirm().classList).not.toContain('danger-quiet');
  });

  it('paints it danger-quiet when asked', () => {
    fixture.componentInstance.variant.set('danger-quiet');
    fixture.detectChanges();
    expect(confirm().classList).toContain('danger-quiet');
  });

  it('stays primary for a non-destructive confirm, whatever the danger variant', () => {
    fixture.componentInstance.destructive.set(false);
    fixture.detectChanges();
    expect(confirm().classList).toContain('primary');
    expect(confirm().className).not.toContain('danger');
  });
});

@Component({
  imports: [ConfirmDialog],
  template: `
    @if (shown()) {
      <sb-confirm-dialog
        [open]="open()"
        title="Restart the bot"
        consequence="Open trades keep their stops; the scan pauses for about a minute."
        confirmLabel="Restart"
        [requireHold]="hold()"
        [working]="working()"
        (confirmed)="onConfirmed()"
        (cancelled)="onCancelled()"
      />
    }
  `,
})
class HoldHost {
  readonly shown = signal(true);
  readonly open = signal(true);
  readonly hold = signal(true);
  readonly working = signal(false);
  confirmed = 0;
  cancelled = 0;
  onConfirmed(): void { this.confirmed += 1; }
  onCancelled(): void { this.cancelled += 1; }
}

describe('ConfirmDialog requireHold: focus and two-step (v254 §2)', () => {
  let fixture: ComponentFixture<HoldHost>;
  const root = () => fixture.nativeElement as HTMLElement;
  const confirm = () => root().querySelector<HTMLButtonElement>('sb-confirm-dialog button.confirm')!;
  const cancel = () => root().querySelector<HTMLButtonElement>('sb-confirm-dialog button.cancel')!;
  const status = () => root().querySelector<HTMLElement>('sb-confirm-dialog .arm-status')!;
  const press = (detail: number) => {
    confirm().dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, detail }));
    fixture.detectChanges();
  };

  beforeEach(() => {
    installDialogPolyfill();
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    fixture = TestBed.createComponent(HoldHost);
    fixture.detectChanges();
  });
  afterEach(() => vi.useRealTimers());

  it('formats the armed label from the confirm label', () => {
    expect(armedLabel('Restart')).toBe('Confirm restart — press again');
    expect(armedLabel('Force reset')).toBe('Confirm force reset — press again');
    expect(armedLabel('Confirm')).toBe('Confirm — press again');
    expect(armedLabel('  ')).toBe('Confirm — press again');
  });

  it('puts focus on Cancel when it opens', async () => {
    vi.useRealTimers();
    await fixture.whenStable();
    expect(document.activeElement).toBe(cancel());
  });

  it('focuses Cancel itself, not only through the focus trap', () => {
    // Swallow the trap's own focus call, so only the dialog's rule is left.
    const focus = vi.spyOn(HTMLElement.prototype, 'focus').mockImplementationOnce(() => undefined);
    const fresh = TestBed.createComponent(HoldHost);
    fresh.detectChanges();
    TestBed.tick();
    focus.mockRestore();
    expect(document.activeElement).toBe((fresh.nativeElement as HTMLElement).querySelector('button.cancel'));
  });

  it('keeps Cancel first and Confirm last, the live text outside both', () => {
    const buttons = [...root().querySelectorAll('sb-confirm-dialog button')];
    expect(buttons.at(0)).toBe(cancel());
    expect(buttons.at(-1)).toBe(confirm());
    expect(status().closest('button')).toBeNull();
    expect(status().getAttribute('aria-live')).toBe('polite');
    expect(confirm().textContent!.trim()).toBe('Restart');
  });

  it('confirms on any click when no hold is required', () => {
    fixture.componentInstance.hold.set(false);
    fixture.detectChanges();
    press(1);
    press(0);
    expect(fixture.componentInstance.confirmed).toBe(2);
  });

  it('arms on a keyboard press and says so, without confirming', () => {
    press(0);
    const text = 'Confirm restart — press again';
    expect(confirm().textContent!.trim()).toBe(text);
    expect(confirm().classList).toContain('armed');
    expect(status().textContent!.trim()).toBe(text);
    expect(fixture.componentInstance.confirmed).toBe(0);
  });

  it('confirms on a second keyboard press inside ARM_MS', () => {
    press(0);
    vi.advanceTimersByTime(ARM_MS - 1);
    press(0);
    expect(fixture.componentInstance.confirmed).toBe(1);
    expect(confirm().classList).not.toContain('armed');
  });

  it('disarms after ARM_MS, so the next press arms again', () => {
    press(0);
    vi.advanceTimersByTime(ARM_MS);
    fixture.detectChanges();
    expect(confirm().textContent!.trim()).toBe('Restart');
    expect(status().textContent!.trim()).toBe('');
    press(0);
    expect(fixture.componentInstance.confirmed).toBe(0);
  });

  // jsdom does not turn Enter into a click; a browser does, once per keydown
  // (auto-repeats included) unless the keydown is default-prevented.
  const enter = (repeat: boolean) => {
    const key = new KeyboardEvent('keydown', { key: 'Enter', repeat, bubbles: true, cancelable: true });
    confirm().dispatchEvent(key);
    if (!key.defaultPrevented) press(0);
  };

  it('does not confirm from a held Enter: auto-repeat only arms', () => {
    enter(false);
    enter(true);
    enter(true);
    expect(fixture.componentInstance.confirmed).toBe(0);
    expect(confirm().classList).toContain('armed');
  });

  it('confirms on two separate Enter presses', () => {
    enter(false);
    enter(false);
    expect(fixture.componentInstance.confirmed).toBe(1);
  });

  it('leaves a repeated Tab alone, so focus can still move off Confirm', () => {
    const key = new KeyboardEvent('keydown', { key: 'Tab', repeat: true, bubbles: true, cancelable: true });
    confirm().dispatchEvent(key);
    expect(key.defaultPrevented).toBe(false);
  });

  it('never confirms once destroyed', () => {
    fixture.componentInstance.hold.set(false);
    fixture.detectChanges();
    const dialog = fixture.debugElement.query(By.directive(ConfirmDialog)).componentInstance as ConfirmDialog;
    const emit = vi.spyOn(dialog.confirmed, 'emit');
    fixture.componentInstance.shown.set(false);
    fixture.detectChanges();
    // No DOM path reaches a destroyed dialog; a late timer would call this.
    (dialog as unknown as { emitConfirmed(): void }).emitConfirmed();
    expect(emit).not.toHaveBeenCalled();
  });

  it('ignores a pointer click on a hold dialog', () => {
    press(1);
    press(1);
    expect(fixture.componentInstance.confirmed).toBe(0);
    expect(confirm().classList).not.toContain('armed');
  });

  it('drops the arm when the dialog closes, and does not carry it into the next open', () => {
    press(0);
    fixture.componentInstance.open.set(false);
    fixture.detectChanges();
    // Flushes the zoneless scheduler's own 0ms timer; an arm timer would survive it.
    vi.advanceTimersByTime(1);
    expect(vi.getTimerCount()).toBe(0);
    fixture.componentInstance.open.set(true);
    fixture.detectChanges();
    press(0);
    expect(fixture.componentInstance.confirmed).toBe(0);
    expect(confirm().classList).toContain('armed');
  });

  it('never confirms once the native dialog has closed', () => {
    press(0);
    cancel().click();
    fixture.detectChanges();
    press(0);
    press(0);
    expect(fixture.componentInstance.confirmed).toBe(0);
    expect(fixture.componentInstance.cancelled).toBe(1);
  });

  it('never confirms while working', () => {
    fixture.componentInstance.working.set(true);
    fixture.detectChanges();
    press(0);
    press(0);
    expect(fixture.componentInstance.confirmed).toBe(0);
  });

  it('leaves no timer behind when destroyed while armed', () => {
    press(0);
    fixture.componentInstance.shown.set(false);
    fixture.detectChanges();
    // Flushes the zoneless scheduler's own 0ms timer; an arm timer would survive it.
    vi.advanceTimersByTime(1);
    expect(vi.getTimerCount()).toBe(0);
  });

  it('gives both buttons the touch hit width', () => {
    const css = componentCss('app/ui/confirm-dialog.ts').replace(/\s+/g, ' ');
    expect(css).toMatch(/\.actions button \{ min-width: var\(--hit-min\); \}/);
  });
});

describe('ConfirmDialog requireHold: during the fade-out (v254 §2)', () => {
  beforeEach(() => {
    installDialogPolyfill();
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), provideMotion(true)] });
  });
  afterEach(() => vi.useRealTimers());

  it('never confirms after Cancel, while the dialog is still fading out', () => {
    const fixture = TestBed.createComponent(HoldHost);
    fixture.detectChanges();
    const root = fixture.nativeElement as HTMLElement;
    const confirm = () => root.querySelector<HTMLButtonElement>('sb-confirm-dialog button.confirm')!;
    const press = () => {
      confirm().dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, detail: 0 }));
      fixture.detectChanges();
    };

    root.querySelector<HTMLButtonElement>('sb-confirm-dialog button.cancel')!.click();
    fixture.detectChanges();
    press();
    press();

    expect(root.querySelector('sb-confirm-dialog dialog')!.hasAttribute('open')).toBe(true);
    expect(fixture.componentInstance.confirmed).toBe(0);

    vi.advanceTimersByTime(EXIT_FALLBACK_MS);
    expect(fixture.componentInstance.cancelled).toBe(1);
    expect(fixture.componentInstance.confirmed).toBe(0);
  });
});

describe('ConfirmDialog requireHold: pointer hold (v254 §2)', () => {
  let fixture: ComponentFixture<HoldHost>;
  const root = () => fixture.nativeElement as HTMLElement;
  const confirm = () => root().querySelector<HTMLButtonElement>('sb-confirm-dialog button.confirm')!;
  const dialog = () =>
    fixture.debugElement.query(By.directive(ConfirmDialog)).componentInstance as ConfirmDialog;
  const pointer = (type: string, button = 0) => {
    confirm().dispatchEvent(new MouseEvent(type, { bubbles: true, cancelable: true, button }));
    fixture.detectChanges();
  };
  const after = (ms: number) => {
    vi.advanceTimersByTime(ms);
    fixture.detectChanges();
  };
  function mount(animate: boolean): void {
    installDialogPolyfill();
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), provideMotion(animate)],
    });
    fixture = TestBed.createComponent(HoldHost);
    fixture.detectChanges();
  }
  afterEach(() => vi.useRealTimers());

  it('confirms a hold only once HOLD_MS has passed', () => {
    mount(true);
    pointer('pointerdown');
    expect(confirm().classList).toContain('holding');
    after(HOLD_MS - 1);
    expect(fixture.componentInstance.confirmed).toBe(0);
    after(1);
    expect(fixture.componentInstance.confirmed).toBe(1);
  });

  it.each(['pointerup', 'pointercancel', 'pointerleave'])('cancels and empties on %s', (type) => {
    mount(true);
    pointer('pointerdown');
    after(HOLD_MS / 2);
    pointer(type);
    expect(dialog().holdProgress()).toBe(0);
    expect(confirm().classList).not.toContain('holding');
    after(HOLD_MS);
    expect(fixture.componentInstance.confirmed).toBe(0);
  });

  it('ignores a secondary button, a no-hold dialog and a working one', () => {
    mount(true);
    pointer('pointerdown', 2);
    expect(confirm().classList).not.toContain('holding');
    fixture.componentInstance.working.set(true);
    fixture.detectChanges();
    pointer('pointerdown');
    expect(confirm().classList).not.toContain('holding');
    fixture.componentInstance.working.set(false);
    fixture.componentInstance.hold.set(false);
    fixture.detectChanges();
    pointer('pointerdown');
    after(HOLD_MS);
    expect(fixture.componentInstance.confirmed).toBe(0);
  });

  it('does not count the click that ends a completed hold', () => {
    mount(true);
    pointer('pointerdown');
    after(HOLD_MS);
    confirm().dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 1 }));
    expect(fixture.componentInstance.confirmed).toBe(1);
  });

  it('fills a bar under full motion, with no stepped label', () => {
    mount(true);
    const fill = confirm().querySelector<HTMLElement>('span.hold-fill')!;
    expect(fill.getAttribute('aria-hidden')).toBe('true');
    expect(fill.style.getPropertyValue('--hold')).toBe('0');
    pointer('pointerdown');
    expect(dialog().holdProgress()).toBe(1);
    expect(fill.style.getPropertyValue('--hold')).toBe('1');
    expect(confirm().querySelector('span.hold-step')).toBeNull();
    expect(confirm().textContent!.trim()).toBe('Restart');
  });

  it('steps the label 33%, 66%, done under reduced motion, then confirms', () => {
    mount(false);
    expect(confirm().querySelector('span.hold-fill')).toBeNull();
    pointer('pointerdown');
    const step = () => confirm().querySelector<HTMLElement>('span.hold-step');
    after(HOLD_MS / 3);
    expect(step()!.textContent!.trim()).toBe(HOLD_STEPS[0]);
    expect(step()!.getAttribute('aria-hidden')).toBe('true');
    expect(dialog().holdProgress()).toBeCloseTo(1 / 3);
    after(HOLD_MS / 3);
    expect(step()!.textContent!.trim()).toBe('66%');
    expect(fixture.componentInstance.confirmed).toBe(0);
    after(HOLD_MS / 3);
    expect(fixture.componentInstance.confirmed).toBe(1);
    expect(step()!.textContent!.trim()).toBe(HOLD_STEPS[2]);
    expect(confirm().classList).not.toContain('holding');
    after(HOLD_MS);
    expect(step()!.textContent!.trim()).toBe(HOLD_STEPS[2]);
    expect(fixture.componentInstance.confirmed).toBe(1);
    pointer('pointerup');
    expect(step()).toBeNull();
  });

  it('keeps done until the dialog closes when no release arrives', () => {
    mount(false);
    pointer('pointerdown');
    after(HOLD_MS);
    expect(confirm().querySelector('span.hold-step')).not.toBeNull();
    fixture.componentInstance.open.set(false);
    fixture.detectChanges();
    fixture.componentInstance.open.set(true);
    fixture.detectChanges();
    expect(confirm().querySelector('span.hold-step')).toBeNull();
  });

  it('shows no done when the finished hold could not confirm', () => {
    mount(false);
    pointer('pointerdown');
    after(HOLD_MS / 2);
    fixture.componentInstance.working.set(true);
    fixture.detectChanges();
    after(HOLD_MS);
    expect(fixture.componentInstance.confirmed).toBe(0);
    expect(confirm().querySelector('span.hold-step')).toBeNull();
  });

  it('cancels when a captured pointer slides off the button', () => {
    mount(true);
    vi.spyOn(confirm(), 'getBoundingClientRect').mockReturnValue(
      { left: 10, right: 110, top: 10, bottom: 54 } as DOMRect,
    );
    const move = (clientX: number, clientY: number) => {
      confirm().dispatchEvent(new MouseEvent('pointermove', { bubbles: true, clientX, clientY }));
      fixture.detectChanges();
    };
    for (const [x, y] of [[9, 30], [111, 30], [50, 9], [50, 55]]) {
      pointer('pointerdown');
      move(60, 30);
      expect(confirm().classList).toContain('holding');
      move(x, y);
      expect(confirm().classList).not.toContain('holding');
      expect(dialog().holdProgress()).toBe(0);
      after(HOLD_MS);
    }
    expect(fixture.componentInstance.confirmed).toBe(0);
  });

  it('drops the first timer when pressed again mid-hold', () => {
    mount(true);
    pointer('pointerdown');
    after(HOLD_MS / 2);
    pointer('pointerdown');
    pointer('pointerup');
    after(HOLD_MS);
    expect(fixture.componentInstance.confirmed).toBe(0);
  });

  it('starts no hold while the dialog is fading out', () => {
    mount(true);
    root().querySelector<HTMLButtonElement>('sb-confirm-dialog button.cancel')!.click();
    fixture.detectChanges();
    pointer('pointerdown');
    expect(confirm().classList).not.toContain('holding');
    after(HOLD_MS);
    expect(fixture.componentInstance.confirmed).toBe(0);
  });

  it('never emits after the dialog closes mid-hold', () => {
    mount(true);
    pointer('pointerdown');
    after(HOLD_MS / 2);
    fixture.componentInstance.open.set(false);
    fixture.detectChanges();
    vi.advanceTimersByTime(1);
    expect(vi.getTimerCount()).toBe(0);
    after(HOLD_MS);
    expect(fixture.componentInstance.confirmed).toBe(0);
  });

  it('emits nothing when destroyed mid-hold or while armed', () => {
    mount(false);
    pointer('pointerdown');
    after(HOLD_MS / 3);
    fixture.componentInstance.shown.set(false);
    fixture.detectChanges();
    vi.advanceTimersByTime(1);
    expect(vi.getTimerCount()).toBe(0);
    after(HOLD_MS);
    expect(fixture.componentInstance.confirmed).toBe(0);

    fixture.componentInstance.shown.set(true);
    fixture.detectChanges();
    confirm().dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 0 }));
    fixture.detectChanges();
    fixture.componentInstance.shown.set(false);
    fixture.detectChanges();
    vi.advanceTimersByTime(1);
    expect(vi.getTimerCount()).toBe(0);
    expect(fixture.componentInstance.confirmed).toBe(0);
  });

  it('blocks the long-press menu on a hold button only', () => {
    mount(true);
    const menu = new MouseEvent('contextmenu', { bubbles: true, cancelable: true });
    confirm().dispatchEvent(menu);
    expect(menu.defaultPrevented).toBe(true);
    fixture.componentInstance.hold.set(false);
    fixture.detectChanges();
    const plain = new MouseEvent('contextmenu', { bubbles: true, cancelable: true });
    confirm().dispatchEvent(plain);
    expect(plain.defaultPrevented).toBe(false);
  });

  it('runs the fill over --dur-draw, which is HOLD_MS, and adds no reduced-motion block', () => {
    const css = componentCss('app/ui/confirm-dialog.ts').replace(/\s+/g, ' ');
    expect(HOLD_MS).toBe(1200);
    expect(compileScssFile('styles/_tokens.scss')).toMatch(/--dur-draw: 1200ms/);
    expect(css).toMatch(/\.hold-fill[^{]*\{[^}]*transform: scaleX\(var\(--hold, 0\)\)/);
    expect(css).toMatch(/\.holding[^{]*\.hold-fill[^{]*\{[^}]*transition: transform var\(--dur-draw\) linear/);
    expect(css).not.toContain('prefers-reduced-motion');
  });
});

@Component({
  imports: [Drawer],
  template: `
    <sb-drawer [open]="sel.selected() !== null" [heading]="sel.selected() ?? ''" [stepper]="sel.stepper()"
      (prev)="sel.prev()" (next)="sel.next()" (closed)="sel.clear()">
      <p class="content">{{ sel.selected() }}</p>
    </sb-drawer>
  `,
})
class SteppedHost {
  readonly ids = signal<readonly string[]>(['AAPL', 'MSFT', 'NVDA']);
  readonly sel = new SelectionModel(this.ids);
}

describe('a SelectionModel drives a stepped drawer (spec v254 §1.1)', () => {
  it('walks the list with ‹ › and ←/→ and closes back to no selection', () => {
    installDialogPolyfill();
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), provideMotion(false)] });
    const fixture = TestBed.createComponent(SteppedHost);
    const el = fixture.nativeElement as HTMLElement;
    const heading = () => el.querySelector('sb-drawer h2')!.textContent!.trim();
    fixture.componentInstance.sel.select('AAPL');
    fixture.detectChanges();
    expect(el.querySelector<HTMLButtonElement>('.step-prev')!.disabled).toBe(true);
    el.querySelector<HTMLButtonElement>('.step-next')!.click();
    fixture.detectChanges();
    expect(heading()).toBe('MSFT');
    el.querySelector('.content')!.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true }));
    fixture.detectChanges();
    expect(heading()).toBe('NVDA');
    expect(el.querySelector<HTMLButtonElement>('.step-next')!.disabled).toBe(true);
    el.querySelector<HTMLButtonElement>('sb-drawer .close')!.click();
    fixture.detectChanges();
    expect(fixture.componentInstance.sel.selected()).toBeNull();
  });
});
