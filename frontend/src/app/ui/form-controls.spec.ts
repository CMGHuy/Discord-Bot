import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Component, WritableSignal, provideZonelessChangeDetection, signal } from '@angular/core';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { POPOVER_OPEN_ATTR } from '../testing/popover-polyfill';
import { ViewportService } from './breakpoints';
import { Checkbox, Select, TYPEAHEAD_MS, TextArea, TextInput } from './form-controls';
import { Field } from './field';
import { componentCss, ruleBody } from './testing/component-css';
import { viewportStub } from './testing/viewport-stub';

const SOURCE = readFileSync(join(process.cwd(), 'src/app/ui/form-controls.ts'), 'utf8');
/** v252: the three form controls' compiled CSS, wherever it lives. */
const SOURCE_CSS = ['sb-select', 'sb-text-input', 'sb-checkbox']
  .map((selector) => componentCss('app/ui/form-controls.ts', selector))
  .join('\n');

function render(type: 'text' | 'search' | 'number' | 'password' | 'date') {
  const f = TestBed.createComponent(TextInput);
  f.componentRef.setInput('type', type);
  f.componentRef.setInput('ariaLabel', 'field');
  f.detectChanges();
  return (f.nativeElement as HTMLElement).querySelector('input')!;
}

describe('TextInput', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  it('renders a native date picker for type=date', () => {
    expect(render('date').getAttribute('type')).toBe('date');
  });

  it('still renders the pre-existing types', () => {
    for (const t of ['text', 'search', 'number', 'password'] as const) {
      expect(render(t).getAttribute('type')).toBe(t);
    }
  });
});

describe('v80 D4: form controls', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  it('labels all three controls with the one shared label style', () => {
    const select = TestBed.createComponent(Select);
    select.componentRef.setInput('options', []);
    select.componentRef.setInput('label', 'Strategy');
    select.detectChanges();
    expect((select.nativeElement as HTMLElement).querySelector('.sb-label')!.textContent!.trim())
      .toBe('Strategy');

    const input = TestBed.createComponent(TextInput);
    input.componentRef.setInput('label', 'Ticker');
    input.detectChanges();
    expect((input.nativeElement as HTMLElement).querySelector('.sb-label')!.textContent!.trim())
      .toBe('Ticker');

    const box = TestBed.createComponent(Checkbox);
    box.componentRef.setInput('label', 'Has note');
    box.componentRef.setInput('topLabel', 'Filter');
    box.detectChanges();
    expect((box.nativeElement as HTMLElement).querySelector('.top-label')!.classList)
      .toContain('sb-label');
  });

  it('declares no label typography of its own', () => {
    expect(SOURCE_CSS).not.toMatch(/text-transform:\s*uppercase/);
    expect(SOURCE_CSS).not.toMatch(/letter-spacing:\s*0\.1em/);
  });

  it('sizes field text with --text-control, which is 16px on touch', () => {
    expect(SOURCE_CSS.match(/font-size: var\(--text-control\)/g)?.length ?? 0).toBeGreaterThanOrEqual(2);
  });

  it('never prints readable text in the divider-only grey', () => {
    expect(`${SOURCE}\n${SOURCE_CSS}`).not.toContain('--text-faint');
  });

  it('lets a text input shrink to a narrow grid cell instead of keeping the native 20-character width (v179 layout audit)', () => {
    // At 390 the filter bar's two-column grid gave the host 141px while the input's intrinsic width kept
    // the label 233px wide, so the field's label was cut by the panel.
    const styles = componentCss('app/ui/form-controls.ts', 'sb-text-input');
    expect(ruleBody(styles, ':host')).toBe('min-width: 0;');
    expect(styles).toMatch(/\.field \{[^}]*max-width: 100%/);
    expect(styles).toMatch(/\ninput \{[^}]*min-width: 0;/);
  });
});

/* v195 Phase 2: since V195-3 a panel is the flat --surface, so a field on
 * --surface had no fill step left against it. Fields sit one step down, on
 * the --bg well, behind the control border (v240: --control-border, 3:1 in
 * Navy); the accent is the focus ring and the checkbox tick only. */
describe('v195 Phase 2: flat fields', () => {
  const field = (tag: 'select' | 'input') => SOURCE_CSS.match(new RegExp(`\\n${tag} \\{[^}]*\\}`))?.[0] ?? '';

  it('fills the select and the text input with the --bg well behind the control border', () => {
    for (const tag of ['select', 'input'] as const) {
      const rule = field(tag);
      expect(rule, tag).not.toBe('');
      expect(rule, tag).toContain('background: var(--bg);');
      expect(rule, tag).toContain('border: 1px solid var(--control-border);');
      expect(rule, tag).toContain('border-radius: var(--panel-inner-radius);');
      expect(rule, tag).toContain('transition: border-color var(--transition);');
    }
    expect(SOURCE_CSS).not.toContain('background: var(--surface);');
  });

  it('keeps the accent to the focus ring and the checkbox tick', () => {
    expect(ruleBody(SOURCE_CSS, 'select:focus-visible')).toBe('outline: 1px solid var(--accent); outline-offset: 1px;');
    expect(ruleBody(SOURCE_CSS, 'input:focus-visible')).toBe('outline: 1px solid var(--accent); outline-offset: 1px;');
    expect(ruleBody(componentCss('app/ui/form-controls.ts', 'sb-checkbox'), 'input'))
      .toBe('accent-color: var(--accent);');
  });
});

const OPTIONS = [{ value: 'rsi', label: 'RSI' }];

@Component({
  imports: [Field, Select, TextInput],
  template: `
    <sb-field id="f-strategy" label="Strategy" size="m">
      <sb-select id="strategy" label="Strategy" [options]="options" />
    </sb-field>
    <sb-field id="f-ticker" label="Ticker" size="l">
      <sb-text-input id="ticker" placeholder="AAPL" />
    </sb-field>
    <sb-field id="f-bare" size="s">
      <sb-select id="bare" [options]="options" ariaLabel="Horizon filter" />
    </sb-field>
    <sb-field id="f-origin" label="Origin" size="s">
      <sb-select id="origin" [options]="options" ariaLabel="Plan origin" />
    </sb-field>
    <sb-field id="f-empty" size="s">
      <sb-select id="empty" [options]="options" />
    </sb-field>
    <sb-select id="standalone" label="Strategy" [options]="options" />
  `,
})
class InField {
  readonly options = OPTIONS;
}

describe('v246 §A2: controls inside sb-field', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  function mount(): HTMLElement {
    const f = TestBed.createComponent(InField);
    f.detectChanges();
    return f.nativeElement as HTMLElement;
  }

  const control = (el: HTMLElement, id: string) =>
    el.querySelector(`#${id} select, #${id} input`) as HTMLElement;

  it('draws one label per field: the field\'s, never the control\'s own', () => {
    const el = mount();
    for (const id of ['f-strategy', 'f-ticker', 'f-origin']) {
      expect(el.querySelectorAll(`#${id} .sb-label`)).toHaveLength(1);
      expect(el.querySelector(`#${id} .sb-label`)!.classList).toContain('field-label');
    }
  });

  it('names the control by its own label, then its ariaLabel, then the field\'s label', () => {
    const el = mount();
    expect(control(el, 'strategy').getAttribute('aria-label')).toBe('Strategy');
    expect(control(el, 'ticker').getAttribute('aria-label')).toBe('Ticker');
    expect(control(el, 'bare').getAttribute('aria-label')).toBe('Horizon filter');
    expect(control(el, 'origin').getAttribute('aria-label')).toBe('Plan origin');
  });

  it('drops the aria-label attribute rather than printing an empty one when nothing names the control', () => {
    expect(control(mount(), 'empty').hasAttribute('aria-label')).toBe(false);
  });

  it('marks a control inside a field, and only there', () => {
    const el = mount();
    expect(el.querySelector('#strategy')!.classList).toContain('in-field');
    expect(el.querySelector('#ticker')!.classList).toContain('in-field');
    expect(el.querySelector('#standalone')!.classList).not.toContain('in-field');
  });

  it('leaves a standalone control exactly as before: its own visible label, no aria-label', () => {
    const el = mount();
    expect(el.querySelector('#standalone .sb-label')!.textContent!.trim()).toBe('Strategy');
    expect(control(el, 'standalone').hasAttribute('aria-label')).toBe(false);
  });

  it('sizes the select and the input from the field\'s width, native width standalone', () => {
    const block = (tag: string, component: string) =>
      componentCss('app/ui/form-controls.ts', component)
        .match(new RegExp(`\\n${tag} \\{[^}]*\\}`))?.[0] ?? '';
    expect(block('select', 'sb-select')).toContain('width: var(--sb-control-w, auto)');
    expect(block('input', 'sb-text-input')).toContain('width: var(--sb-control-w, auto)');
    expect(SOURCE_CSS.match(/:host\(\.in-field\) \{\s*display: block;/g)?.length ?? 0).toBe(2);
    expect(SOURCE_CSS.match(/:host\(\.in-field\) \.field \{\s*display: flex;\s*\}/g)?.length ?? 0).toBe(2);
  });
});

/* v275 (spec v274 B3): the server's per-field error shown inline, tied to
 * its input by aria-describedby; and a multi-line control for the bio. */
describe('v275: inline field errors', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  function mountInput(error: string | null) {
    const f = TestBed.createComponent(TextInput);
    f.componentRef.setInput('label', 'Email');
    f.componentRef.setInput('error', error);
    f.detectChanges();
    const host = f.nativeElement as HTMLElement;
    return { f, host, input: host.querySelector('input')! };
  }

  it('renders no message and no error attributes while there is no error', () => {
    const { host, input } = mountInput(null);
    expect(host.querySelector('.field-error')).toBeNull();
    expect(input.hasAttribute('aria-describedby')).toBe(false);
    expect(input.hasAttribute('aria-invalid')).toBe(false);
  });

  it('ties the message to the input by id, and marks the input invalid', () => {
    const { host, input } = mountInput('Enter an address like name@example.com');
    const message = host.querySelector<HTMLElement>('.field-error')!;
    expect(message.textContent!.trim()).toBe('Enter an address like name@example.com');
    expect(input.id).toMatch(/^sb-text-input-\d+$/);
    expect(message.id).toBe(`${input.id}-error`);
    expect(input.getAttribute('aria-describedby')).toBe(message.id);
    expect(input.getAttribute('aria-invalid')).toBe('true');
  });

  it('keeps the message out of the accessible name: it sits after the label, not in it', () => {
    const { host } = mountInput('Too long');
    expect(host.querySelector('label .field-error')).toBeNull();
    expect(host.querySelector('label + .field-error')).not.toBeNull();
  });

  it('drops the message and both attributes when the error clears', () => {
    const { f, host, input } = mountInput('Too long');
    f.componentRef.setInput('error', null);
    f.detectChanges();
    expect(host.querySelector('.field-error')).toBeNull();
    expect(input.hasAttribute('aria-describedby')).toBe(false);
    expect(input.hasAttribute('aria-invalid')).toBe(false);
  });

  it('gives every control its own id', () => {
    const a = mountInput(null).input.id;
    const b = mountInput(null).input.id;
    expect(a).not.toBe(b);
  });

  it('focus() moves focus to the native input', () => {
    const { f, host, input } = mountInput(null);
    document.body.appendChild(host);
    f.componentInstance.focus();
    expect(document.activeElement).toBe(input);
    host.remove();
  });

  it('draws the message in the loss colour at control size, never the faint grey', () => {
    const css = componentCss('app/ui/form-controls.ts', 'sb-text-input');
    const rule = ruleBody(css, '.field-error');
    expect(rule).toContain('color: var(--neg);');
    expect(rule).toContain('font-size: var(--text-control);');
    expect(rule).toContain('overflow-wrap: anywhere;');
    expect(css).not.toContain('--text-faint');
  });
});

describe('v275: sb-textarea', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  function mountArea(inputs: Record<string, unknown> = {}) {
    const f = TestBed.createComponent(TextArea);
    f.componentRef.setInput('label', 'Bio');
    for (const [key, value] of Object.entries(inputs)) f.componentRef.setInput(key, value);
    f.detectChanges();
    const host = f.nativeElement as HTMLElement;
    return { f, host, area: host.querySelector('textarea')! };
  }

  it('renders a labelled native textarea with four rows by default', () => {
    const { host, area } = mountArea();
    expect(host.querySelector('label .sb-label')!.textContent!.trim()).toBe('Bio');
    expect(host.querySelector('label textarea')).toBe(area);
    expect(area.getAttribute('rows')).toBe('4');
    expect(area.hasAttribute('maxlength')).toBe(false);
    expect(area.id).toMatch(/^sb-textarea-\d+$/);
  });

  it('passes rows, maxlength and name through', () => {
    const { area } = mountArea({ rows: 8, maxlength: 2000, name: 'bio' });
    expect(area.getAttribute('rows')).toBe('8');
    expect(area.getAttribute('maxlength')).toBe('2000');
    expect(area.getAttribute('name')).toBe('bio');
  });

  it('binds its value both ways, keeping line breaks', () => {
    const { f, area } = mountArea({ value: 'one' });
    expect(area.value).toBe('one');
    area.value = 'line one\nline two';
    area.dispatchEvent(new Event('input'));
    expect(f.componentInstance.value()).toBe('line one\nline two');
  });

  it('wires an error exactly like sb-text-input', () => {
    const { f, host, area } = mountArea({ error: 'At most 2000 characters' });
    const message = host.querySelector<HTMLElement>('label + .field-error')!;
    expect(message.textContent!.trim()).toBe('At most 2000 characters');
    expect(area.getAttribute('aria-describedby')).toBe(`${area.id}-error`);
    expect(area.getAttribute('aria-invalid')).toBe('true');
    f.componentRef.setInput('error', null);
    f.detectChanges();
    expect(host.querySelector('.field-error')).toBeNull();
    expect(area.hasAttribute('aria-describedby')).toBe(false);
  });

  it('focus() moves focus to the native textarea', () => {
    const { f, host, area } = mountArea();
    document.body.appendChild(host);
    f.componentInstance.focus();
    expect(document.activeElement).toBe(area);
    host.remove();
  });

  it('is styled as the same flat field: --bg well, control border, accent focus ring, control text size', () => {
    const css = componentCss('app/ui/form-controls.ts', 'sb-textarea');
    const area = ruleBody(css, 'textarea');
    expect(area).toContain('background: var(--bg);');
    expect(area).toContain('border: 1px solid var(--control-border);');
    expect(area).toContain('border-radius: var(--panel-inner-radius);');
    expect(area).toContain('font-size: var(--text-control);');
    expect(area).toContain('width: 100%;');
    expect(area).toContain('resize: vertical;');
    expect(ruleBody(css, 'textarea:focus-visible')).toBe('outline: 1px solid var(--accent); outline-offset: 1px;');
    expect(ruleBody(css, '.field-error')).toContain('color: var(--neg);');
    expect(css).not.toContain('--text-faint');
  });
});

/* -- v277 §2.2: the listbox mode -------------------------------------------- */

const LIST_OPTIONS = [
  { value: 'rsi', label: 'RSI' },
  { value: 'macd', label: 'MACD' },
  { value: 'bb', label: 'Bollinger bands' },
  { value: 'mfi', label: 'MFI' },
];

@Component({
  imports: [Field, Select],
  template: `
    <sb-select id="strategy" label="Strategy" placeholder="Any strategy"
      [options]="options" [(value)]="value" [disabled]="off()" />
    <sb-field id="f-horizon" label="Horizon" size="s">
      <sb-select id="horizon" [options]="options" />
    </sb-field>
    <p class="elsewhere">Elsewhere</p>
  `,
})
class ListHost {
  readonly options = LIST_OPTIONS;
  readonly value = signal('');
  readonly off = signal(false);
}

describe('sb-select listbox mode (v277 §2.2)', () => {
  let fixture: ComponentFixture<ListHost>;
  let stub: Partial<ViewportService>;
  const el = () => fixture.nativeElement as HTMLElement;
  const trigger = (id = 'strategy') => el().querySelector(`#${id} button.select-trigger`) as HTMLButtonElement;
  const list = (id = 'strategy') => el().querySelector(`#${id} ul.select-list`) as HTMLElement;
  const options = (id = 'strategy') => [...list(id).querySelectorAll<HTMLElement>('li.select-option')];
  const fire = (target: EventTarget, event: Event) => {
    target.dispatchEvent(event);
    fixture.detectChanges();
  };
  const click = () => new MouseEvent('click', { bubbles: true });

  function mount(listboxSelect: boolean): void {
    stub = viewportStub('md', { finePointer: listboxSelect, listboxSelect });
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), { provide: ViewportService, useValue: stub }],
    });
    fixture = TestBed.createComponent(ListHost);
    fixture.detectChanges();
  }

  it('keeps the native select, unchanged, when the mode is native', () => {
    mount(false);
    expect(el().querySelector('#strategy .select-trigger')).toBeNull();
    expect([...el().querySelectorAll('#strategy select option')].map((o) => o.textContent!.trim()))
      .toEqual(['Any strategy', 'RSI', 'MACD', 'Bollinger bands', 'MFI']);
  });

  it('draws a combobox trigger and a listbox in place of the select', () => {
    mount(true);
    expect(el().querySelector('#strategy select')).toBeNull();
    const t = trigger();
    expect([t.type, t.getAttribute('role'), t.getAttribute('aria-haspopup'), t.getAttribute('aria-expanded')])
      .toEqual(['button', 'combobox', 'listbox', 'false']);
    expect(t.getAttribute('aria-controls')).toBe(list().id);
    expect(t.hasAttribute('aria-activedescendant')).toBe(false);
    expect([list().getAttribute('role'), list().getAttribute('popover')]).toEqual(['listbox', 'manual']);
    expect(list().classList).toContain('elev-overlay');
    expect(list().closest('label')).toBeNull();
    expect(options().map((o) => [o.getAttribute('role'), o.textContent!.trim()])).toEqual([
      ['option', 'Any strategy'], ['option', 'RSI'], ['option', 'MACD'], ['option', 'Bollinger bands'], ['option', 'MFI'],
    ]);
    expect(new Set(options().map((o) => o.id)).size).toBe(5);
    expect(t.textContent!.trim()).toBe('Any strategy');
  });

  it('keeps the visible label and the names sb-field gives, on the trigger and the list', () => {
    mount(true);
    expect(el().querySelector('#strategy label .sb-label')!.textContent!.trim()).toBe('Strategy');
    // The <label> names the trigger, as it names the native select.
    expect(trigger().hasAttribute('aria-label')).toBe(false);
    expect(list().getAttribute('aria-label')).toBe('Strategy');
    expect(trigger('horizon').getAttribute('aria-label')).toBe('Horizon');
    expect(list('horizon').getAttribute('aria-label')).toBe('Horizon');
    expect(el().querySelector('#horizon')!.classList).toContain('in-field');
  });

  it('ties each visible label to its own trigger by for and id', () => {
    mount(true);
    const label = el().querySelector<HTMLLabelElement>('#strategy label')!;
    expect(trigger().id).not.toBe('');
    expect(label.htmlFor).toBe(trigger().id);
    expect(trigger('horizon').id).not.toBe(trigger().id);
  });

  it('opens on a click with the selected option active and marked selected', () => {
    mount(true);
    fixture.componentInstance.value.set('macd');
    fixture.detectChanges();
    expect(trigger().textContent!.trim()).toBe('MACD');
    fire(trigger(), click());
    expect(trigger().getAttribute('aria-expanded')).toBe('true');
    expect(list().hasAttribute(POPOVER_OPEN_ATTR)).toBe(true);
    expect(trigger().getAttribute('aria-activedescendant')).toBe(options()[2].id);
    expect(options().map((o) => o.getAttribute('aria-selected'))).toEqual(['false', 'false', 'true', 'false', 'false']);
    expect(options()[2].classList).toContain('active');
  });

  it('chooses an option on click, closes, and gives focus back to the trigger', () => {
    mount(true);
    fire(trigger(), click());
    fire(options()[4], click());
    expect(fixture.componentInstance.value()).toBe('mfi');
    expect(trigger().getAttribute('aria-expanded')).toBe('false');
    expect(trigger().hasAttribute('aria-activedescendant')).toBe(false);
    expect(list().hasAttribute(POPOVER_OPEN_ATTR)).toBe(false);
    expect(document.activeElement).toBe(trigger());
    expect(trigger().textContent!.trim()).toBe('MFI');
  });

  it('keeps focus on the trigger while an option is pressed, and follows the pointer', () => {
    mount(true);
    fire(trigger(), click());
    const press = new Event('pointerdown', { bubbles: true, cancelable: true });
    fire(options()[1], press);
    expect(press.defaultPrevented).toBe(true);
    fire(options()[3], new Event('pointermove', { bubbles: true }));
    expect(trigger().getAttribute('aria-activedescendant')).toBe(options()[3].id);
  });

  it('closes on a second click of the trigger, or a press outside, without choosing', () => {
    mount(true);
    fire(trigger(), click());
    fire(trigger(), click());
    expect(trigger().getAttribute('aria-expanded')).toBe('false');
    fire(trigger(), click());
    fire(el().querySelector('.elsewhere')!, new Event('pointerdown', { bubbles: true }));
    expect(trigger().getAttribute('aria-expanded')).toBe('false');
    expect(fixture.componentInstance.value()).toBe('');
  });

  it('disables the trigger and closes an open list when disabled', () => {
    mount(true);
    fire(trigger(), click());
    fixture.componentInstance.off.set(true);
    fixture.detectChanges();
    expect(list().querySelector('.active')).toBeNull();
    expect(trigger().disabled).toBe(true);
    expect(trigger().getAttribute('aria-expanded')).toBe('false');
  });

  it('swaps to the native select when the mode changes, and comes back closed', () => {
    mount(true);
    fire(trigger(), click());
    const mode = stub.listboxSelect as WritableSignal<boolean>;
    mode.set(false);
    fixture.detectChanges();
    expect(el().querySelector('#strategy select')).not.toBeNull();
    mode.set(true);
    fixture.detectChanges();
    expect(trigger().getAttribute('aria-expanded')).toBe('false');
  });

  it('draws the trigger as the select\'s twin and the list from tokens', () => {
    const css = componentCss('app/ui/form-controls.ts', 'sb-select');
    const twin = ruleBody(css, '.select-trigger');
    for (const declaration of [
      'height: var(--control-h)', 'width: var(--sb-control-w, auto)', 'max-width: 100%', 'background: var(--bg)',
      'border: 1px solid var(--control-border)', 'border-radius: var(--panel-inner-radius)',
      'color: var(--text)', 'font-size: var(--text-control)',
    ]) expect(twin, declaration).toContain(declaration);
    expect(ruleBody(css, '.select-trigger:hover:not(:disabled)')).toBe(ruleBody(css, 'select:hover:not(:disabled)'));
    expect(ruleBody(css, '.select-trigger:focus-visible')).toBe(ruleBody(css, 'select:focus-visible'));
    expect(ruleBody(css, '.select-trigger:disabled')).toContain('opacity: 0.45');
    expect(ruleBody(css, '.select-value')).toContain('text-overflow: ellipsis');
  });

  it('lets the list scroll inside the overlay surface, with the active and selected options marked', () => {
    const css = componentCss('app/ui/form-controls.ts', 'sb-select');
    const list = ruleBody(css, '.select-list');
    for (const declaration of ['list-style: none', 'overflow-y: auto', 'max-height: calc(var(--control-h) * 8)']) {
      expect(list, declaration).toContain(declaration);
    }
    // The surface, border and shadow are .elev-overlay's, never restated here.
    expect(list).not.toMatch(/background|border|box-shadow/);
    expect(ruleBody(css, '.select-option.active')).toBe('background: var(--surface-raised);');
    expect(ruleBody(css, ".select-option[aria-selected='true']")).toBe('color: var(--accent);');
  });

  /* -- keyboard (V277-24) -- */
  const key = (name: string, init: KeyboardEventInit = {}) =>
    new KeyboardEvent('keydown', { key: name, bubbles: true, cancelable: true, ...init });
  const press = (name: string, init?: KeyboardEventInit): KeyboardEvent => {
    const event = key(name, init);
    fire(trigger(), event);
    return event;
  };
  const expanded = () => trigger().getAttribute('aria-expanded');
  const activeLabel = () =>
    document.getElementById(trigger().getAttribute('aria-activedescendant') ?? '')?.textContent?.trim() ?? null;

  afterEach(() => vi.useRealTimers());

  it.each(['ArrowDown', 'ArrowUp', 'Enter', ' '])('opens on %j with the selected option active', (name) => {
    mount(true);
    fixture.componentInstance.value.set('bb');
    fixture.detectChanges();
    const event = press(name);
    expect(expanded()).toBe('true');
    expect(event.defaultPrevented).toBe(true);
    expect(activeLabel()).toBe('Bollinger bands');
  });

  it('opens on Home at the first option and on End at the last', () => {
    mount(true);
    press('End');
    expect(activeLabel()).toBe('MFI');
    press('Escape');
    press('Home');
    expect(activeLabel()).toBe('Any strategy');
  });

  it('moves the active option with the arrows, Home and End, without wrapping or choosing', () => {
    mount(true);
    press('ArrowDown');
    expect(activeLabel()).toBe('Any strategy');
    press('ArrowDown');
    expect(activeLabel()).toBe('RSI');
    for (let i = 0; i < 6; i++) press('ArrowDown');
    expect(activeLabel()).toBe('MFI');
    press('ArrowUp');
    expect(activeLabel()).toBe('Bollinger bands');
    press('Home');
    press('ArrowUp');
    expect(activeLabel()).toBe('Any strategy');
    press('End');
    expect(activeLabel()).toBe('MFI');
    expect(fixture.componentInstance.value()).toBe('');
    expect(expanded()).toBe('true');
  });

  it('chooses the active option on Enter or Space and keeps focus on the trigger', () => {
    mount(true);
    trigger().focus();
    press('ArrowDown');
    press('ArrowDown');
    press('ArrowDown');
    const enter = press('Enter');
    expect([fixture.componentInstance.value(), expanded(), enter.defaultPrevented]).toEqual(['macd', 'false', true]);
    expect(document.activeElement).toBe(trigger());
    press('ArrowDown');
    press('ArrowDown');
    press(' ');
    expect([fixture.componentInstance.value(), expanded()]).toEqual(['bb', 'false']);
  });

  it('closes on Escape without choosing, and keeps the key from a drawer around it', () => {
    mount(true);
    trigger().focus();
    let reached = 0;
    const onKey = () => (reached += 1);
    document.addEventListener('keydown', onKey);
    try {
      press('ArrowDown');
      press('ArrowDown');
      const escape = press('Escape');
      expect([expanded(), fixture.componentInstance.value(), escape.defaultPrevented]).toEqual(['false', '', true]);
      expect(document.activeElement).toBe(trigger());
      // ArrowDown twice reached the document; the open-list Escape did not.
      expect(reached).toBe(2);
      // Closed, Escape is not the select's: it keeps its default for a drawer.
      expect(press('Escape').defaultPrevented).toBe(false);
    } finally {
      document.removeEventListener('keydown', onKey);
    }
  });

  it('chooses the active option on Tab and lets focus move on', () => {
    mount(true);
    press('ArrowDown');
    press('ArrowDown');
    press('ArrowDown');
    const tab = press('Tab');
    expect([fixture.componentInstance.value(), expanded(), tab.defaultPrevented]).toEqual(['macd', 'false', false]);
  });

  it('opens on a typed letter and finds options by prefix, one search per pause', () => {
    mount(true);
    vi.useFakeTimers();
    press('b');
    expect([expanded(), activeLabel()]).toEqual(['true', 'Bollinger bands']);
    press('m');
    expect(activeLabel()).toBe('Bollinger bands');
    vi.advanceTimersByTime(TYPEAHEAD_MS);
    press('M');
    expect(activeLabel()).toBe('MFI');
    press('m');
    expect(activeLabel()).toBe('MACD');
    vi.advanceTimersByTime(TYPEAHEAD_MS);
    press('a');
    press('n');
    press('y');
    expect(activeLabel()).toBe('Any strategy');
    expect(fixture.componentInstance.value()).toBe('');
  });

  it('cancels the Space keyup, so the button\'s own click cannot close what keydown opened', () => {
    mount(true);
    press(' ');
    const up = new KeyboardEvent('keyup', { key: ' ', bubbles: true, cancelable: true });
    fire(trigger(), up);
    expect([up.defaultPrevented, expanded()]).toEqual([true, 'true']);
  });

  it('does not treat a shortcut chord as typing', () => {
    mount(true);
    const chord = press('b', { ctrlKey: true });
    expect([expanded(), chord.defaultPrevented]).toEqual(['false', false]);
  });

  it('builds the type-ahead window from one exported constant', () => {
    expect(TYPEAHEAD_MS).toBe(500);
  });

  it('scrolls the active option into view as it moves', () => {
    const scroll = vi.fn();
    const proto = Element.prototype as unknown as { scrollIntoView?: unknown };
    const saved = proto.scrollIntoView;
    proto.scrollIntoView = scroll;
    try {
      mount(true);
      press('End');
      expect(scroll).toHaveBeenLastCalledWith({ block: 'nearest' });
    } finally {
      proto.scrollIntoView = saved;
    }
  });

  it('leaves the list closed when the visible caption is pressed', () => {
    mount(true);
    const caption = el().querySelector('#strategy .sb-label')!;
    const pressCaption = () => {
      fire(caption, new Event('pointerdown', { bubbles: true }));
      fire(caption, new MouseEvent('click', { bubbles: true, cancelable: true }));
    };
    fire(trigger(), click());
    pressCaption();
    expect(expanded()).toBe('false');
    // Closed already, the caption only focuses, as a native select's label does.
    pressCaption();
    expect(expanded()).toBe('false');
    expect(document.activeElement).toBe(trigger());
  });

  it('scrolls only once the list is shown, so a selected option below the fold comes into view', () => {
    const shown: boolean[] = [];
    const proto = Element.prototype as unknown as { scrollIntoView?: unknown };
    const saved = proto.scrollIntoView;
    proto.scrollIntoView = function scrollSpy(this: Element) {
      shown.push(this.parentElement!.hasAttribute(POPOVER_OPEN_ATTR));
    };
    try {
      mount(true);
      fixture.componentInstance.value.set('mfi');
      fixture.detectChanges();
      press('ArrowDown');
      expect(shown.at(-1)).toBe(true);
    } finally {
      proto.scrollIntoView = saved;
    }
  });

  it('forgets the search when the list closes, so reopening starts a new one', () => {
    mount(true);
    vi.useFakeTimers();
    press('b');
    press('Escape');
    press('m');
    expect(activeLabel()).toBe('MACD');
  });

  it('keeps one search, spaces included, while the keys stay within the window of each other', () => {
    mount(true);
    vi.useFakeTimers();
    for (const char of 'bollinger ') {
      press(char);
      vi.advanceTimersByTime(TYPEAHEAD_MS - 100);
    }
    expect([expanded(), activeLabel(), fixture.componentInstance.value()]).toEqual(['true', 'Bollinger bands', '']);
  });

  it.each([
    ['Alt+Home', 'Home', { altKey: true }],
    ['Ctrl+ArrowDown', 'ArrowDown', { ctrlKey: true }],
    ['Meta+Enter', 'Enter', { metaKey: true }],
    ['Alt+Escape', 'Escape', { altKey: true }],
    ['Ctrl+Tab', 'Tab', { ctrlKey: true }],
    ['Ctrl+Alt+ArrowUp', 'ArrowUp', { ctrlKey: true, altKey: true }],
  ])('leaves %s to the browser, open or closed', (_, name, init) => {
    mount(true);
    expect([press(name, init).defaultPrevented, expanded()]).toEqual([false, 'false']);
    press('ArrowDown');
    press('ArrowDown');
    expect([press(name, init).defaultPrevented, expanded(), activeLabel()]).toEqual([false, 'true', 'RSI']);
    expect(fixture.componentInstance.value()).toBe('');
  });

  it('opens on Alt+ArrowDown and chooses the active option on Alt+ArrowUp', () => {
    mount(true);
    // Closed, Alt+ArrowUp is not the select's.
    expect([press('ArrowUp', { altKey: true }).defaultPrevented, expanded()]).toEqual([false, 'false']);
    const down = press('ArrowDown', { altKey: true });
    expect([down.defaultPrevented, expanded()]).toEqual([true, 'true']);
    press('ArrowDown');
    const up = press('ArrowUp', { altKey: true });
    expect([up.defaultPrevented, expanded(), fixture.componentInstance.value()]).toEqual([true, 'false', 'rsi']);
  });

  it('scrolls for opening and keys only, never to follow the pointer', () => {
    const scroll = vi.fn();
    const proto = Element.prototype as unknown as { scrollIntoView?: unknown };
    const saved = proto.scrollIntoView;
    proto.scrollIntoView = scroll;
    const hover = (index: number) => fire(options()[index], new Event('pointermove', { bubbles: true }));
    try {
      mount(true);
      press('End');
      scroll.mockClear();
      hover(1);
      expect(activeLabel()).toBe('RSI');
      expect(scroll).not.toHaveBeenCalled();
      // The same option the keys last reached still scrolls back into view.
      press('End');
      expect(scroll).toHaveBeenCalledTimes(1);
    } finally {
      proto.scrollIntoView = saved;
    }
  });
});
