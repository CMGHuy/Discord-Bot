import { Component, WritableSignal, provideZonelessChangeDetection, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { POPOVER_OPEN_ATTR } from '../testing/popover-polyfill';
import { Viewport, ViewportService } from './breakpoints';
import { DateRange } from './date-range';
import { Field } from './field';
import { componentCss, ruleBody } from './testing/component-css';
import { viewportStub } from './testing/viewport-stub';
import { CLOCK } from './clock';

function setup(from: string | null = null, to: string | null = null) {
  const f = TestBed.createComponent(DateRange);
  f.componentRef.setInput('from', from);
  f.componentRef.setInput('to', to);
  f.detectChanges();
  return f;
}

function input(f: ReturnType<typeof setup>, which: 'from' | 'to'): HTMLInputElement {
  return (f.nativeElement as HTMLElement).querySelector(`input.${which}`)!;
}

describe('DateRange (v85 D32)', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), { provide: ViewportService, useValue: viewportStub('sm') }] });
  });

  it('renders both bounds as native date inputs', () => {
    const f = setup();
    expect(input(f, 'from').type).toBe('date');
    expect(input(f, 'to').type).toBe('date');
  });

  it('emits both bounds when one changes', () => {
    const f = setup('2026-04-01', null);
    let emitted: unknown = null;
    f.componentInstance.changed.subscribe((v: unknown) => (emitted = v));
    const el = input(f, 'to');
    el.value = '2026-04-28';
    el.dispatchEvent(new Event('change'));
    expect(emitted).toEqual({ from: '2026-04-01', to: '2026-04-28' });
  });

  it('emits null for a cleared bound rather than an empty string', () => {
    const f = setup('2026-04-01', '2026-04-28');
    let emitted: { from: string | null; to: string | null } | null = null;
    f.componentInstance.changed.subscribe((v: { from: string | null; to: string | null }) => (emitted = v));
    const el = input(f, 'from');
    el.value = '';
    el.dispatchEvent(new Event('change'));
    expect(emitted!.from).toBeNull();
  });

  it('stops the end bound from preceding the start bound', () => {
    const f = setup('2026-04-20', null);
    expect(input(f, 'to').min).toBe('2026-04-20');
  });

  it('labels both inputs', () => {
    const f = setup();
    expect(input(f, 'from').getAttribute('aria-label')).toBe('From date');
    expect(input(f, 'to').getAttribute('aria-label')).toBe('To date');
  });
});

const RANGE_CSS = componentCss('app/ui/date-range.ts');
const RANGE_PHONE = RANGE_CSS.match(/@media \(max-width: 639px\) \{([\s\S]*?)\n\}/)?.[1] ?? '';

@Component({
  imports: [Field, DateRange],
  template: `
    <sb-field [label]="label()" size="auto" [fullRow]="true">
      <sb-date-range [from]="from" [to]="null" (changed)="last = $event" />
    </sb-field>
  `,
})
class RangeInField {
  readonly label = signal('Opened');
  readonly from = '2026-04-01';
  last: unknown = null;
}

describe('DateRange as one field (v246 §A2)', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), { provide: ViewportService, useValue: viewportStub('sm') }] });
  });

  function mount(label = 'Opened') {
    const f = TestBed.createComponent(RangeInField);
    f.componentInstance.label.set(label);
    f.detectChanges();
    const el = f.nativeElement as HTMLElement;
    return { f, from: el.querySelector('input.from') as HTMLInputElement, to: el.querySelector('input.to') as HTMLInputElement };
  }

  it('names both bounds after the field\'s one label', () => {
    const { from, to } = mount();
    expect(from.getAttribute('aria-label')).toBe('Opened from');
    expect(to.getAttribute('aria-label')).toBe('Opened to');
  });

  it('keeps its own bound names in a field with no label', () => {
    const { from, to } = mount('');
    expect(from.getAttribute('aria-label')).toBe('From date');
    expect(to.getAttribute('aria-label')).toBe('To date');
  });

  it('still emits both bounds from inside a field', () => {
    const { f, to } = mount();
    to.value = '2026-04-28';
    to.dispatchEvent(new Event('change'));
    expect(f.componentInstance.last).toEqual({ from: '2026-04-01', to: '2026-04-28' });
  });

  it('draws From and To at M width and the shared control height', () => {
    const rule = RANGE_CSS.match(/\ninput \{[^}]*\}/)?.[0] ?? '';
    expect(rule).not.toBe('');
    expect(rule).toContain('width: var(--field-m)');
    expect(rule).toContain('height: var(--control-h)');
    expect(rule).toContain('min-width: 0');
  });

  it('takes the full row below 640px and splits it 50/50 between From and To', () => {
    expect(RANGE_PHONE).not.toBe('');
    expect(ruleBody(RANGE_PHONE, ':host')).toBe('display: block; width: 100%;');
    expect(ruleBody(RANGE_PHONE, '.field')).toBe('display: flex;');
    expect(ruleBody(RANGE_PHONE, 'input')).toBe('flex: 1 1 0; width: auto;');
  });
});

@Component({
  imports: [Field, DateRange],
  template: `
    <sb-field label="Opened" size="auto">
      <sb-date-range [from]="from()" [to]="to()" [presets]="presets()" (changed)="onChanged($event)" />
    </sb-field>
    <button type="button" class="after">After</button>
  `,
})
class PanelHost {
  readonly from = signal<string | null>(null);
  readonly to = signal<string | null>(null);
  readonly presets = signal(true);
  readonly emitted: { from: string | null; to: string | null }[] = [];
  onChanged(range: { from: string | null; to: string | null }): void {
    this.emitted.push(range);
    this.from.set(range.from);
    this.to.set(range.to);
  }
}

describe('DateRange panel (v277 §2.2, correction 3)', () => {
  let fixture: ComponentFixture<PanelHost>;
  const el = () => fixture.nativeElement as HTMLElement;
  const trigger = () => el().querySelector('button.date-trigger') as HTMLButtonElement;
  const panel = () => el().querySelector('.date-panel') as HTMLElement;
  const presetButtons = () => [...el().querySelectorAll<HTMLButtonElement>('.date-panel button.date-preset')];
  const isOpen = () => panel().hasAttribute(POPOVER_OPEN_ATTR);
  const settle = async () => {
    fixture.detectChanges();
    await fixture.whenStable();
  };
  const mount = (presets = true) => {
    fixture = TestBed.createComponent(PanelHost);
    fixture.componentInstance.presets.set(presets);
    fixture.detectChanges();
  };
  const openPanel = async () => {
    trigger().click();
    await settle();
  };

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), { provide: ViewportService, useValue: viewportStub('md') }] });
  });
  afterEach(() => vi.useRealTimers());

  it('draws one trigger naming the field and the range, wired to a closed dialog panel', () => {
    mount(false);
    const t = trigger();
    expect(t.textContent!.trim()).toBe('Any date');
    expect([t.type, t.getAttribute('aria-haspopup'), t.getAttribute('aria-expanded'), t.getAttribute('aria-label')])
      .toEqual(['button', 'dialog', 'false', 'Opened: Any date']);
    expect(t.getAttribute('aria-controls')).toBe(panel().id);
    expect([panel().getAttribute('role'), panel().getAttribute('aria-label'), panel().getAttribute('popover')])
      .toEqual(['dialog', 'Opened', 'manual']);
    expect(panel().classList).toContain('elev-overlay');
    expect(isOpen()).toBe(false);
    expect(presetButtons()).toHaveLength(0);
  });

  it('words the bounds on the trigger', () => {
    mount(false);
    fixture.componentInstance.from.set('2026-04-01');
    fixture.componentInstance.to.set('2026-04-28');
    fixture.detectChanges();
    expect(trigger().textContent!.trim()).toBe('2026-04-01 – 2026-04-28');
    fixture.componentInstance.to.set(null);
    fixture.detectChanges();
    expect(trigger().textContent!.trim()).toBe('From 2026-04-01');
  });

  it('opens on click and puts focus on the first preset', async () => {
    mount();
    await openPanel();
    expect(isOpen()).toBe(true);
    expect(trigger().getAttribute('aria-expanded')).toBe('true');
    expect(document.activeElement).toBe(presetButtons()[0]);
  });

  it('orders the panel: presets, then From, then To', () => {
    mount();
    const stops = [...panel().querySelectorAll<HTMLElement>('button, input')]
      .map((node) => node.getAttribute('aria-label') ?? node.textContent!.trim());
    expect(stops).toEqual(['Today', 'This week', 'This month', 'All', 'Opened from', 'Opened to']);
  });

  it('puts focus on From when the preset list is off', async () => {
    mount(false);
    await openPanel();
    expect(document.activeElement).toBe(panel().querySelector('input.from'));
  });

  it('closes on Escape and gives focus back to the trigger', async () => {
    mount();
    await openPanel();
    presetButtons()[1].dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    await settle();
    expect(isOpen()).toBe(false);
    expect(document.activeElement).toBe(trigger());
  });

  it('closes on a press outside without taking focus back', async () => {
    mount();
    await openPanel();
    document.body.dispatchEvent(new Event('pointerdown', { bubbles: true }));
    await settle();
    expect(isOpen()).toBe(false);
    expect(document.activeElement).not.toBe(trigger());
  });

  it('closes when Tab leaves To for the next control on the page', async () => {
    mount();
    await openPanel();
    const after = el().querySelector('button.after') as HTMLButtonElement;
    panel().querySelector('input.to')!.dispatchEvent(new FocusEvent('focusout', { bubbles: true, relatedTarget: after }));
    await settle();
    expect(isOpen()).toBe(false);
  });

  const escapeOnTrigger = () => {
    const event = new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true });
    const reachedPage = vi.fn();
    el().addEventListener('keydown', reachedPage);
    trigger().dispatchEvent(event);
    el().removeEventListener('keydown', reachedPage);
    return { event, reachedPage };
  };

  it('closes on Escape pressed on the trigger, keeping the key from a surrounding drawer', async () => {
    mount();
    await openPanel();
    trigger().focus();
    const { event, reachedPage } = escapeOnTrigger();
    await settle();
    expect(isOpen()).toBe(false);
    expect(document.activeElement).toBe(trigger());
    expect(event.defaultPrevented).toBe(true);
    expect(reachedPage).not.toHaveBeenCalled();
  });

  it('leaves Escape on the trigger alone while closed', () => {
    mount();
    const { event, reachedPage } = escapeOnTrigger();
    expect(event.defaultPrevented).toBe(false);
    expect(reachedPage).toHaveBeenCalledOnce();
  });

  it('closes when focus leaves the trigger for another control', async () => {
    mount();
    await openPanel();
    const after = el().querySelector('button.after') as HTMLButtonElement;
    trigger().dispatchEvent(new FocusEvent('focusout', { bubbles: true, relatedTarget: after }));
    await settle();
    expect(isOpen()).toBe(false);
  });

  it('stays open while focus moves within the control or to nowhere', async () => {
    mount();
    await openPanel();
    const from = panel().querySelector('input.from') as HTMLInputElement;
    const to = panel().querySelector('input.to') as HTMLInputElement;
    const moves: [Element, EventTarget | null][] = [[to, from], [from, trigger()], [to, null], [trigger(), from], [trigger(), null]];
    for (const [source, next] of moves) {
      source.dispatchEvent(new FocusEvent('focusout', { bubbles: true, relatedTarget: next }));
      await settle();
      expect(isOpen()).toBe(true);
    }
  });

  it('closes an open panel on a press of the trigger', async () => {
    mount();
    await openPanel();
    trigger().dispatchEvent(new Event('pointerdown', { bubbles: true }));
    await settle();
    expect(isOpen()).toBe(true);
    trigger().click();
    await settle();
    expect(isOpen()).toBe(false);
    expect(trigger().getAttribute('aria-expanded')).toBe('false');
  });

  it('applies a preset in local dates, closes, refocuses the trigger and shows the preset pressed', async () => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(new Date(2026, 11, 17, 10, 0));
    mount();
    await openPanel();
    presetButtons()[2].click();
    await settle();
    expect(fixture.componentInstance.emitted).toEqual([{ from: '2026-12-01', to: null }]);
    expect(isOpen()).toBe(false);
    expect(document.activeElement).toBe(trigger());
    expect(trigger().textContent!.trim()).toBe('This month');
    expect(presetButtons().map((b) => b.getAttribute('aria-pressed'))).toEqual(['false', 'false', 'true', 'false']);
  });

  it('stops saying Today once the clock passes midnight over yesterday\'s bounds', () => {
    const now = signal(new Date(2026, 11, 31, 23, 59).getTime());
    TestBed.overrideProvider(CLOCK, { useValue: now });
    mount();
    fixture.componentInstance.from.set('2026-12-31');
    fixture.componentInstance.to.set('2026-12-31');
    fixture.detectChanges();
    expect(trigger().textContent!.trim()).toBe('Today');
    now.set(new Date(2027, 0, 1, 0, 0, 30).getTime());
    fixture.detectChanges();
    expect(trigger().textContent!.trim()).toBe('2026-12-31 – 2026-12-31');
  });

  it('keeps the preset list off by default and names itself outside a field', () => {
    const bare = TestBed.createComponent(DateRange);
    bare.detectChanges();
    const root = bare.nativeElement as HTMLElement;
    expect(root.querySelector('.date-preset')).toBeNull();
    expect(root.querySelector('button.date-trigger')!.getAttribute('aria-label')).toBe('Date range: Any date');
  });

  it('draws the trigger as the select trigger: control height, control border, control text', () => {
    const rule = ruleBody(RANGE_CSS, '.date-trigger');
    for (const declaration of ['height: var(--control-h)', 'border: 1px solid var(--control-border)',
      'border-radius: var(--panel-inner-radius)', 'font-size: var(--text-control)', 'min-width: var(--field-m)']) {
      expect(rule).toContain(declaration);
    }
    expect(RANGE_CSS).toMatch(/\.date-trigger\[aria-expanded=(?:'true'|true)\]\s*\{[^}]*border-color: var\(--accent\)/);
    // Surface, border and shadow are .elev-overlay's (sbPopoverPanel), never restated.
    expect(ruleBody(RANGE_CSS, '.date-panel-body')).not.toMatch(/background|box-shadow|border:/);
  });
});

describe('DateRange below 1024px (v277 §2.2)', () => {
  let stub: Partial<ViewportService>;

  function mount(viewport: Viewport, presets = false) {
    stub = viewportStub(viewport);
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), { provide: ViewportService, useValue: stub }],
    });
    const f = TestBed.createComponent(DateRange);
    f.componentRef.setInput('presets', presets);
    f.detectChanges();
    return f;
  }
  const root = (f: ReturnType<typeof mount>) => f.nativeElement as HTMLElement;

  it.each(['xs', 'sm'] as Viewport[])('renders the two date inputs inline at %s: no trigger, no panel', (viewport) => {
    const el = root(mount(viewport));
    expect(el.querySelector('.date-trigger')).toBeNull();
    expect(el.querySelector('.date-panel, [role="dialog"], [popover]')).toBeNull();
    expect(el.querySelector('.date-inline > .field > input.from')).not.toBeNull();
    expect(el.querySelector('.date-inline > .field > input.to')).not.toBeNull();
  });

  it('puts the presets inline above the fields and emits from them', () => {
    const f = mount('sm', true);
    let emitted: unknown = null;
    f.componentInstance.changed.subscribe((v: unknown) => (emitted = v));
    const presets = [...root(f).querySelectorAll<HTMLButtonElement>('.date-inline > .date-presets button.date-preset')];
    expect(presets.map((b) => b.textContent!.trim())).toEqual(['Today', 'This week', 'This month', 'All']);
    presets[3].click();
    expect(emitted).toEqual({ from: null, to: null });
  });

  it('becomes the trigger at 1024px and back, never reopening a panel left open', () => {
    const f = mount('md');
    (root(f).querySelector('button.date-trigger') as HTMLButtonElement).click();
    f.detectChanges();
    expect(root(f).querySelector('.date-trigger')!.getAttribute('aria-expanded')).toBe('true');
    (stub.viewport as WritableSignal<Viewport>).set('sm');
    f.detectChanges();
    expect(root(f).querySelector('.date-trigger')).toBeNull();
    expect(root(f).querySelector('.date-inline input.to')).not.toBeNull();
    (stub.viewport as WritableSignal<Viewport>).set('lg');
    f.detectChanges();
    expect(root(f).querySelector('.date-trigger')!.getAttribute('aria-expanded')).toBe('false');
  });
});
