import { Component,provideZonelessChangeDetection, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { describe, beforeEach, expect, it } from 'vitest';

import { Viewport } from './breakpoints';
import { splitControls, Toolbar, ToolbarControl } from './toolbar';
import { Field } from './field';
import { TextInput } from './form-controls';
import { Segmented } from './segmented';
import { componentCss } from './testing/component-css';
import { POPOVER_OPEN_ATTR } from '../testing/popover-polyfill';

@Component({
  imports: [Toolbar],
  template: `
    <sb-toolbar [controls]="controls()" [viewportAt]="viewportAt()">
      <button slot="status">Status</button>
      <button slot="ticker">Ticker</button>
      <button slot="badge">Badge</button>
    </sb-toolbar>
  `,
})
class Host {
  readonly viewportAt = signal<Viewport | null>(null);
  readonly controls = signal<ToolbarControl[]>([
    { id: 'status', label: 'Status' },
    { id: 'ticker', label: 'Ticker', inlineFrom: 'md' },
    { id: 'badge', label: 'Badge', inlineFrom: 'md' },
  ]);
}

describe('sb-toolbar', () => {
  let fixture: ComponentFixture<Host>;
  let host: Host;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    fixture = TestBed.createComponent(Host);
    host = fixture.componentInstance;
    host.viewportAt.set('sm');
    fixture.detectChanges();
  });

  const el = () => fixture.nativeElement as HTMLElement;

  it('keeps above-floor controls inline', () => {
    expect(el().querySelector('.toolbar-inline [slot="status"]')).not.toBeNull();
  });

  it('moves below-floor controls into the sheet, not out of the DOM', () => {
    expect(el().querySelector('.toolbar-inline [slot="ticker"]')).toBeNull();
    expect(el().querySelector('.toolbar-sheet [slot="ticker"]')).not.toBeNull();
  });

  it('starts with the sheet closed', () => {
    expect(el().querySelector('.toolbar-sheet-button')!.getAttribute('aria-expanded'))
      .toBe('false');
  });

  it('hides More filters while nothing is hidden', () => {
    host.viewportAt.set('xl');
    fixture.detectChanges();
    expect((el().querySelector('.toolbar-sheet-button') as HTMLButtonElement).hidden).toBe(true);
    expect(toolbarRule('.toolbar-sheet-button[hidden]')).toContain('display: none');
  });

  it('reads "More filters" while no hidden filter is active', () => {
    expect(el().querySelector('.toolbar-sheet-button')!.textContent!.trim()).toBe('More filters');
  });

  it('moves the same element back inline rather than rebuilding it', () => {
    // The node identity is the point: a control destroyed and recreated at a
    // breakpoint loses its focus, its open dropdown and any uncommitted text.
    const demoted = el().querySelector('.toolbar-sheet [slot="ticker"]');
    host.viewportAt.set('xl');
    fixture.detectChanges();
    expect(el().querySelector('.toolbar-inline [slot="ticker"]')).toBe(demoted);
  });
});

describe('sb-toolbar More filters (n) (v277 §2.3, correction 1)', () => {
  let fixture: ComponentFixture<Host>;
  let host: Host;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    fixture = TestBed.createComponent(Host);
    host = fixture.componentInstance;
    host.viewportAt.set('sm');
    fixture.detectChanges();
  });

  const el = () => fixture.nativeElement as HTMLElement;
  const button = () => el().querySelector('.toolbar-sheet-button')!;
  const toolbar = () => fixture.debugElement.query(By.directive(Toolbar)).componentInstance as Toolbar;

  it('names how many controls it holds, and shows no count while none is active', () => {
    expect(button().getAttribute('aria-label')).toBe('More filters, 2 hidden');
    expect(el().querySelector('.toolbar-sheet-button .count, .active-dot')).toBeNull();
    expect(toolbar().hiddenActive()).toBe(0);
  });

  it('counts the active hidden filters in its words', () => {
    host.controls.set([
      { id: 'status', label: 'Status' },
      { id: 'ticker', label: 'Ticker', inlineFrom: 'md', active: true },
      { id: 'badge', label: 'Badge', inlineFrom: 'md', active: true },
    ]);
    fixture.detectChanges();
    expect(button().textContent!.trim()).toBe('More filters (2)');
    expect(button().getAttribute('aria-label')).toBe('More filters (2), 2 hidden');
    expect(toolbar().hiddenActive()).toBe(2);
  });

  it('counts only HIDDEN actives -- an inline active is already visible', () => {
    host.controls.set([
      { id: 'status', label: 'Status', active: true },
      { id: 'ticker', label: 'Ticker', inlineFrom: 'md' },
      { id: 'badge', label: 'Badge', inlineFrom: 'md' },
    ]);
    fixture.detectChanges();
    expect(button().textContent!.trim()).toBe('More filters');
    expect(toolbar().hiddenActive()).toBe(0);
  });
});

describe('splitControls (v277 §2.3, correction 1)', () => {
  const c = (id: string, inlineFrom?: Viewport): ToolbarControl => ({ id, label: id, inlineFrom });
  const ids = (controls: ToolbarControl[]) => controls.map((control) => control.id);
  const LADDER = [c('a'), c('b', 'sm'), c('c', 'md'), c('d', 'lg')];

  it('keeps every control inline once every floor is met', () => {
    expect(ids(splitControls(LADDER, 'xl').inline)).toEqual(['a', 'b', 'c', 'd']);
    expect(splitControls(LADDER, 'xl').hidden).toEqual([]);
  });

  it.each([
    ['lg', []], ['md', ['d']], ['sm', ['c', 'd']], ['xs', ['b', 'c', 'd']],
  ] as [Viewport, string[]][])('hides the last controls first as the bar narrows (%s)', (viewport, hidden) => {
    expect(ids(splitControls(LADDER, viewport).hidden)).toEqual(hidden);
  });

  it('treats an undeclared floor as always inline', () => {
    expect(ids(splitControls([c('a'), c('b')], 'xs').inline)).toEqual(['a', 'b']);
  });

  it('hides an xs control declared after an md one: the row is a prefix (index Handoff item 4)', () => {
    const split = splitControls([c('a', 'md'), c('b', 'xs')], 'sm');
    expect(ids(split.inline)).toEqual([]);
    expect(ids(split.hidden)).toEqual(['a', 'b']);
  });

  it('splits an empty list into two empty lists', () => {
    expect(splitControls([], 'md')).toEqual({ inline: [], hidden: [] });
  });
});

/** v252: the toolbar's compiled CSS, wherever it lives. */
const TOOLBAR_CSS = componentCss('app/ui/toolbar.ts');
const toolbarRule = (selector: string) =>
  TOOLBAR_CSS.match(new RegExp(`${selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\s*\\{[^}]*\\}`))?.[0] ?? '';

describe('sb-toolbar one row pattern (v179 §3.3)', () => {
  let fixture: ComponentFixture<Host>;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    fixture = TestBed.createComponent(Host);
    fixture.componentInstance.viewportAt.set('sm');
    fixture.detectChanges();
  });

  it('styles More filters as a normal control button, not the browser-default grey block', () => {
    const rule = toolbarRule('.toolbar-sheet-button');
    expect(rule).toContain('min-height: var(--control-h)');
    expect(rule).toContain('background: var(--surface-raised)');
    expect(rule).toContain('border: 1px solid var(--border)');
    expect(rule).toContain('font: inherit');
  });

  it('says its count in words: no badge, no dot (v277 §2.3)', () => {
    expect((fixture.nativeElement as HTMLElement).querySelector('.toolbar-sheet-button .count')).toBeNull();
    expect(toolbarRule('.count')).toBe('');
    expect(TOOLBAR_CSS).not.toContain('.active-dot');
  });

  it('edges the Filters button in the accent while its sheet is open, its one state (v195 Phase 2)', () => {
    const button = (fixture.nativeElement as HTMLElement).querySelector<HTMLButtonElement>('.toolbar-sheet-button')!;
    button.click();
    fixture.detectChanges();
    expect(button.getAttribute('aria-expanded')).toBe('true');
    expect(toolbarRule('.toolbar-sheet-button[aria-expanded=true]')).toContain('border-color: var(--accent)');
  });

  it('lays the open sheet out in equal columns, two on a phone-width bar', () => {
    expect(TOOLBAR_CSS).toMatch(/:host \{[^}]*container: toolbar\/inline-size;/);
    expect(toolbarRule('.toolbar-sheet.open')).toContain('display: grid');
    expect(TOOLBAR_CSS).toMatch(
      /@container toolbar \(max-width: 639px\) \{\s*\.toolbar-sheet\.open \{\s*grid-template-columns: repeat\(2, minmax\(0, 1fr\)\);\s*\}/,
    );
  });
});


describe('sb-toolbar phone flex ownership (v179 review)', () => {
  it('grows into the width allocated by a panel action slot', () => {
    const host = toolbarRule(':host');
    expect(host).toContain('flex: 1 1 auto');
    expect(host).toContain('min-width: 0');
  });

  it('puts projected controls and Filters in one flex context below the chip line', () => {
    // A full-width chips host inside a boxed inline row consumes the whole
    // outer line, leaving Filters below Columns instead of beside it.
    const phone = TOOLBAR_CSS.match(/@media \(max-width: 639px\) \{([\s\S]*?)\n\}/)?.[1] ?? '';
    expect(phone).toMatch(/\.toolbar-inline \{[^}]*display: contents;/);
  });
});

/* v195 Phase 2: buttons, chips, segmented, form controls, filter chips,
 * control bar and toolbar are flat, 4px, and spend the accent only on a
 * keyboard focus ring and on selected or engaged state. button.ts is gated
 * by its own spec (V195-8); these are the other six. Compiled CSS: jsdom
 * computes no component style. */
const FAMILY = ['chip.ts', 'segmented.ts', 'form-controls.ts', 'filter-bar.ts', 'control-bar.ts', 'toolbar.ts'];
/** The files that style several components, by selector; the rest style one. */
const STYLED: Record<string, string[]> = {
  'form-controls.ts': ['sb-select', 'sb-text-input', 'sb-checkbox'],
  'filter-bar.ts': ['sb-filter-chips'],
};
const stylesOf = (file: string) =>
  (STYLED[file] ?? [undefined])
    .map((selector) => componentCss(`app/ui/${file}`, selector))
    .join('\n')
    .replace(/\/\*[\s\S]*?\*\//g, '');
const rulesOf = (css: string) =>
  [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map(([, selector, body]) => ({ selector: selector.trim(), body }));
/** Where the accent may appear: a focus ring, a selected option, an open or engaged filter.
 *  `aria-selected` is the chosen option of the sb-select listbox (v277 V277-23b): a selection, never a rest colour.
 *  Sass drops the quotes of an attribute value, so both spellings of "true" match. */
const ACCENT_STATE = /:focus-visible|\.current\b|\.active\b|\[aria-expanded=(?:'true'|true)\]|\[aria-pressed=(?:'true'|true)\]|\[aria-selected=(?:'true'|true)\]/;

describe('the control family is flat (v195 Phase 2)', () => {
  it.each(FAMILY)('%s casts no shadow, paints no gradient, mixes no colour and moves nothing', (file) => {
    const css = stylesOf(file);
    expect(css.length).toBeGreaterThan(0);
    expect(css).not.toMatch(/box-shadow\s*:/);
    expect(css).not.toContain('gradient(');
    expect(css).not.toContain('color-mix(');
    expect(css).not.toMatch(/(?<![-\w])transform\s*:/);
  });

  // v277 §2.5: sb-chip is a status tag with --radius-sm corners.
  it.each(FAMILY)('%s rounds every corner with the inner, chip or small radius', (file) => {
    const radii = [...stylesOf(file).matchAll(/border(?:-[a-z]+)*-radius:\s*([^;}]+)/g)].map(([, value]) => value.trim());
    for (const value of radii) {
      expect(['var(--panel-inner-radius)', 'var(--chip-radius)', 'var(--radius-sm)'], `${file}: ${value}`).toContain(value);
    }
  });

  it.each(FAMILY)('%s spends the accent only on focus, selected or engaged state', (file) => {
    for (const { selector, body } of rulesOf(stylesOf(file))) {
      for (const declaration of body.split(';').filter((d) => d.includes('var(--accent'))) {
        const allowed = ACCENT_STATE.test(selector) || declaration.trim().startsWith('accent-color:');
        expect(allowed, `${file}: ${selector} { ${declaration.trim()} }`).toBe(true);
      }
    }
  });
});

@Component({
  imports: [Toolbar, Field, TextInput],
  template: `
    <sb-toolbar [controls]="controls" [viewportAt]="viewportAt()">
      <sb-field slot="ticker" label="Ticker" size="l"><sb-text-input id="ticker" placeholder="AAPL" /></sb-field>
    </sb-toolbar>
  `,
})
class FieldToolbarHost {
  readonly viewportAt = signal<Viewport | null>('md');
  readonly controls: ToolbarControl[] = [{ id: 'ticker', label: 'Ticker', inlineFrom: 'md' }];
}

describe('sb-toolbar aligns fields on the bottom edge (v246 §A2)', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });
  it('aligns the host row and the inline row along the bottom edge, never their centres', () => {
    for (const selector of [':host', '.toolbar-inline']) {
      expect(toolbarRule(selector), selector).toContain('align-items: flex-end');
      expect(toolbarRule(selector), selector).not.toContain('align-items: center');
    }
  });
  it('puts the inline row on the last text baseline, so a link and a button label line up (v253 audit)', () => {
    expect(toolbarRule('.toolbar-inline')).toMatch(/align-items: flex-end;\s*align-items: last baseline/);
    expect(toolbarRule(':host')).not.toContain('last baseline');
  });
  it('sizes the sheet columns so the widest field (L) fits one cell', () => {
    expect(toolbarRule('.toolbar-sheet.open')).toContain('grid-template-columns: repeat(auto-fill, minmax(var(--field-l), 1fr))');
    expect(toolbarRule('.toolbar-sheet.open')).toContain('align-items: end');
  });
  it('moves a slotted sb-field between the row and the sheet as one element, control and all', () => {
    const f = TestBed.createComponent(FieldToolbarHost);
    f.detectChanges();
    const el = f.nativeElement as HTMLElement;
    const field = el.querySelector('.toolbar-inline > sb-field[slot="ticker"]');
    expect(field).not.toBeNull();
    expect(field!.querySelector('#ticker input')).not.toBeNull();
    f.componentInstance.viewportAt.set('sm');
    f.detectChanges();
    expect(el.querySelector('.toolbar-inline > sb-field')).toBeNull();
    expect(el.querySelector('.toolbar-sheet > sb-field[slot="ticker"]')).toBe(field);
  });
});

@Component({
  imports: [Toolbar],
  template: `
    <sb-toolbar [controls]="controls" [viewportAt]="viewportAt()">
      <button slot="a">a</button>
      <button slot="b">b</button>
      <button slot="c">c</button>
      <button slot="d">d</button>
    </sb-toolbar>
  `,
})
class LadderHost {
  readonly viewportAt = signal<Viewport | null>('xl');
  readonly controls: ToolbarControl[] = [
    { id: 'a', label: 'a' },
    { id: 'b', label: 'b', inlineFrom: 'sm' },
    { id: 'c', label: 'c', inlineFrom: 'md' },
    { id: 'd', label: 'd', inlineFrom: 'lg' },
  ];
}

describe('sb-toolbar across several breakpoints (v277 V277-28)', () => {
  let fixture: ComponentFixture<LadderHost>;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    fixture = TestBed.createComponent(LadderHost);
    fixture.detectChanges();
  });

  const el = () => fixture.nativeElement as HTMLElement;
  const slots = (container: string) =>
    [...el().querySelectorAll(`${container} > [slot]`)].map((node) => node.getAttribute('slot'));
  const at = (viewport: Viewport) => {
    fixture.componentInstance.viewportAt.set(viewport);
    fixture.detectChanges();
  };

  it('keeps the sheet in declaration order while the bar narrows step by step', () => {
    for (const viewport of ['lg', 'md', 'sm', 'xs'] as const) at(viewport);
    expect(slots('.toolbar-inline')).toEqual(['a']);
    expect(slots('.toolbar-sheet')).toEqual(['b', 'c', 'd']);
  });

  it.each(['md', 'lg', 'xl'] as const)('keeps the row in declaration order after narrowing step by step, then widening to %s', (wide) => {
    for (const viewport of ['lg', 'md', 'sm', 'xs', wide] as const) at(viewport);
    const row = slots('.toolbar-inline');
    expect([...row, ...slots('.toolbar-popover-body'), ...slots('.toolbar-sheet')]).toEqual(['a', 'b', 'c', 'd']);
  });

  it('closes the sheet once nothing is hidden, and does not reopen it on the next narrowing', () => {
    at('sm');
    const button = el().querySelector<HTMLButtonElement>('.toolbar-sheet-button')!;
    button.click();
    fixture.detectChanges();
    expect(button.getAttribute('aria-expanded')).toBe('true');
    at('xl');
    at('sm');
    expect(button.getAttribute('aria-expanded')).toBe('false');
    expect(el().querySelector('.toolbar-sheet.open')).toBeNull();
  });
});

@Component({
  imports: [Toolbar],
  template: `
    <sb-toolbar [controls]="controls()" [viewportAt]="viewportAt()">
      <button slot="status">Status</button>
      <button slot="ticker">Ticker</button>
    </sb-toolbar>
    <button type="button" class="outside">Outside</button>
  `,
})
class WideHost {
  readonly viewportAt = signal<Viewport | null>('md');
  readonly controls = signal<ToolbarControl[]>([
    { id: 'status', label: 'Status' },
    { id: 'ticker', label: 'Ticker', inlineFrom: 'lg', active: true },
  ]);
}

describe('sb-toolbar More filters popover from 1024px (v277 §2.3)', () => {
  let fixture: ComponentFixture<WideHost>;
  const el = () => fixture.nativeElement as HTMLElement;
  const button = () => el().querySelector('.toolbar-sheet-button') as HTMLButtonElement;
  const popover = () => el().querySelector('.toolbar-popover') as HTMLElement;
  const isOpen = () => popover().hasAttribute(POPOVER_OPEN_ATTR);
  const fire = (target: EventTarget, event: Event) => {
    target.dispatchEvent(event);
    fixture.detectChanges();
  };
  const click = () => fire(button(), new MouseEvent('click', { bubbles: true }));

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    fixture = TestBed.createComponent(WideHost);
    fixture.detectChanges();
  });

  it('holds a hidden control in a closed popover, never in the sheet', () => {
    expect(el().querySelector('.toolbar-popover-body > [slot="ticker"]')).not.toBeNull();
    expect(el().querySelector('.toolbar-sheet [slot="ticker"]')).toBeNull();
    expect([popover().getAttribute('role'), popover().getAttribute('aria-label'), popover().getAttribute('popover')])
      .toEqual(['group', 'More filters', 'manual']);
    expect(popover().classList).toContain('elev-overlay');
    expect(isOpen()).toBe(false);
    expect(button().getAttribute('aria-controls')).toBe(popover().id);
    expect(button().textContent!.trim()).toBe('More filters (1)');
  });

  it('opens the popover on click, and not the sheet', () => {
    click();
    expect(button().getAttribute('aria-expanded')).toBe('true');
    expect(isOpen()).toBe(true);
    expect(el().querySelector('.toolbar-sheet.open')).toBeNull();
  });

  it('closes on Escape inside it and hands focus back to More filters', () => {
    click();
    fire(el().querySelector('[slot="ticker"]')!, new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    expect(isOpen()).toBe(false);
    expect(button().getAttribute('aria-expanded')).toBe('false');
    expect(document.activeElement).toBe(button());
  });

  it('closes on a press outside it and its button, and toggles shut from the button', () => {
    click();
    fire(el().querySelector('.outside')!, new Event('pointerdown', { bubbles: true }));
    expect(isOpen()).toBe(false);
    click();
    fire(button(), new Event('pointerdown', { bubbles: true }));
    expect(isOpen()).toBe(true);
    click();
    expect(isOpen()).toBe(false);
  });

  it('moves the same element into the sheet below 1024px, and the button follows', () => {
    const ticker = el().querySelector('[slot="ticker"]');
    fixture.componentInstance.viewportAt.set('sm');
    fixture.detectChanges();
    expect(el().querySelector('.toolbar-sheet > [slot="ticker"]')).toBe(ticker);
    expect(button().getAttribute('aria-controls')).toBe(el().querySelector('.toolbar-sheet')!.id);
    click();
    expect(el().querySelector('.toolbar-sheet.open')).not.toBeNull();
    expect(isOpen()).toBe(false);
  });

  it('closes on Escape on More filters itself, and keeps the key from a surrounding drawer', () => {
    let reached = 0;
    el().addEventListener('keydown', () => reached++);
    const escape = () => new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true });
    click();
    const whileOpen = escape();
    fire(button(), whileOpen);
    expect(isOpen()).toBe(false);
    expect(button().getAttribute('aria-expanded')).toBe('false');
    expect([whileOpen.defaultPrevented, reached]).toEqual([true, 0]);
    const whileShut = escape();
    fire(button(), whileShut);
    expect([whileShut.defaultPrevented, reached]).toEqual([false, 1]);
  });

  it('leaves Escape on More filters alone while the sheet is open below 1024px', () => {
    fixture.componentInstance.viewportAt.set('sm');
    fixture.detectChanges();
    click();
    const event = new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true });
    fire(button(), event);
    expect(event.defaultPrevented).toBe(false);
    expect(el().querySelector('.toolbar-sheet.open')).not.toBeNull();
  });

  it('stays open across 1024px, swapping popover and sheet around the same element', () => {
    const ticker = el().querySelector('[slot="ticker"]');
    const at = (viewport: Viewport) => {
      fixture.componentInstance.viewportAt.set(viewport);
      fixture.detectChanges();
    };
    click();
    at('sm');
    expect(el().querySelector('.toolbar-sheet.open > [slot="ticker"]')).toBe(ticker);
    expect(isOpen()).toBe(false);
    expect(button().getAttribute('aria-expanded')).toBe('true');
    at('md');
    expect(el().querySelector('.toolbar-popover-body > [slot="ticker"]')).toBe(ticker);
    expect(isOpen()).toBe(true);
    expect(el().querySelector('.toolbar-sheet.open')).toBeNull();
    expect(button().getAttribute('aria-expanded')).toBe('true');
  });

  it('brings it inline once its floor is met, and hides the button', () => {
    const ticker = el().querySelector('[slot="ticker"]');
    fixture.componentInstance.viewportAt.set('lg');
    fixture.detectChanges();
    expect(el().querySelector('.toolbar-inline > [slot="ticker"]')).toBe(ticker);
    expect(button().hidden).toBe(true);
  });

  it('keeps the popover inside a short window: it is capped to the viewport and scrolls', () => {
    click();
    expect(popover().style.overflowY).toBe('auto');
    expect(popover().style.maxHeight).toMatch(/px$/);
  });

  const settle = async () => {
    fixture.detectChanges();
    await fixture.whenStable();
  };
  const ticker = () => el().querySelector('[slot="ticker"]') as HTMLButtonElement;
  const leave = (from: Element, to: Element | null) =>
    fire(from, new FocusEvent('focusout', { bubbles: true, relatedTarget: to }));

  it('moves focus into the popover on open, so Tab does not walk past it to the row', async () => {
    click();
    await settle();
    expect(document.activeElement).toBe(ticker());
  });

  it.each(['popover', 'button'])('closes when focus leaves it from the %s, without pulling focus back', async (from) => {
    click();
    await settle();
    const outside = el().querySelector('.outside') as HTMLButtonElement;
    outside.focus();
    leave(from === 'popover' ? ticker() : button(), outside);
    expect([isOpen(), button().getAttribute('aria-expanded'), document.activeElement]).toEqual([false, 'false', outside]);
  });

  it('stays open while focus moves within it, back to More filters, or nowhere', async () => {
    click();
    await settle();
    leave(ticker(), button());
    leave(button(), ticker());
    leave(ticker(), null);
    expect(isOpen()).toBe(true);
  });

  it('lays the popover out without restating the overlay surface', () => {
    const body = toolbarRule('.toolbar-popover-body');
    expect(body).toContain('flex-wrap: wrap');
    expect(body).toContain('padding: var(--space-12)');
    expect(body).not.toMatch(/background|box-shadow|border:/);
  });
});

@Component({
  imports: [Toolbar],
  template: `
    <sb-toolbar
      [controls]="controls()"
      [viewportAt]="viewportAt()"
      [activeTotal]="activeTotal()"
      (removed)="onRemoved($event)"
      (clearedAll)="onCleared()"
    >
      <button slot="status">Status</button>
      <button slot="ticker">Ticker</button>
      <button slot="badge">Badge</button>
    </sb-toolbar>
  `,
})
class ChipHost {
  readonly viewportAt = signal<Viewport | null>('sm');
  readonly activeTotal = signal(0);
  readonly controls = signal<ToolbarControl[]>([
    { id: 'status', label: 'Status' },
    { id: 'ticker', label: 'Ticker', inlineFrom: 'md' },
    { id: 'badge', label: 'Badge', inlineFrom: 'md' },
  ]);
  readonly removed: string[] = [];
  cleared = 0;
  onRemoved(id: string): void {
    this.removed.push(id);
  }
  onCleared(): void {
    this.cleared += 1;
  }
}

describe('sb-toolbar chip line and row-end summary (v277 §2.3, correction 1)', () => {
  let fixture: ComponentFixture<ChipHost>;
  let host: ChipHost;
  const el = () => fixture.nativeElement as HTMLElement;
  const chips = () => [...el().querySelectorAll<HTMLButtonElement>('.toolbar-chips .filter-chip')];
  const summary = () => el().querySelector('sb-toolbar > .toolbar-summary');
  const set = (controls: ToolbarControl[], activeTotal: number, viewport: Viewport = 'sm') => {
    host.controls.set(controls);
    host.activeTotal.set(activeTotal);
    host.viewportAt.set(viewport);
    fixture.detectChanges();
  };

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    fixture = TestBed.createComponent(ChipHost);
    host = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('draws no chip line and no summary while no filter is on', () => {
    expect(el().querySelector('.toolbar-chips')).toBeNull();
    expect(summary()).toBeNull();
  });

  it('lists each hidden active filter as a removable chip in its own words, and only those', () => {
    set([
      { id: 'status', label: 'Status', active: true, chip: 'Status: Open' },
      { id: 'ticker', label: 'Ticker', inlineFrom: 'md', active: true, chip: 'Ticker: AAPL' },
      { id: 'badge', label: 'Badge', inlineFrom: 'md', active: true },
    ], 3);
    const line = el().querySelector('.toolbar-chips')!;
    expect([line.getAttribute('role'), line.getAttribute('aria-label')]).toEqual(['group', 'Hidden filters in use']);
    expect(chips().map((chip) => chip.querySelector('.filter-chip-text')!.textContent!.trim()))
      .toEqual(['Ticker: AAPL', 'Badge']);
    expect(chips().map((chip) => chip.getAttribute('aria-label'))).toEqual(['Remove Ticker: AAPL', 'Remove Badge']);
    expect(chips().every((chip) => chip.type === 'button' && chip.querySelector('sb-icon') !== null)).toBe(true);
  });

  it('keeps the chip line in popover mode too: it is about what is hidden, not where', () => {
    set([
      { id: 'status', label: 'Status' },
      { id: 'ticker', label: 'Ticker', inlineFrom: 'lg', active: true, chip: 'Ticker: AAPL' },
      { id: 'badge', label: 'Badge', inlineFrom: 'lg' },
    ], 1, 'md');
    expect(chips().map((chip) => chip.textContent!.trim())).toEqual(['Ticker: AAPL']);
  });

  it('emits the control id when a chip is removed, and hands focus to More filters', () => {
    set([
      { id: 'status', label: 'Status' },
      { id: 'ticker', label: 'Ticker', inlineFrom: 'md', active: true, chip: 'Ticker: AAPL' },
      { id: 'badge', label: 'Badge', inlineFrom: 'md' },
    ], 1);
    chips()[0].click();
    expect(host.removed).toEqual(['ticker']);
    expect(document.activeElement).toBe(el().querySelector('.toolbar-sheet-button'));
  });

  it('drops the chip line when only an inline filter is on, and keeps the summary', () => {
    set([
      { id: 'status', label: 'Status', active: true, chip: 'Status: Open' },
      { id: 'ticker', label: 'Ticker', inlineFrom: 'md' },
      { id: 'badge', label: 'Badge', inlineFrom: 'md' },
    ], 1);
    expect(el().querySelector('.toolbar-chips')).toBeNull();
    expect(summary()).not.toBeNull();
  });

  it('ends the row with "N active" and Clear all even when every control is inline', () => {
    set([
      { id: 'status', label: 'Status', active: true },
      { id: 'ticker', label: 'Ticker', inlineFrom: 'md', active: true },
      { id: 'badge', label: 'Badge', inlineFrom: 'md' },
    ], 2, 'xl');
    expect((el().querySelector('.toolbar-sheet-button') as HTMLButtonElement).hidden).toBe(true);
    expect(el().querySelector('.toolbar-chips')).toBeNull();
    expect(summary()!.querySelector('.toolbar-active')!.textContent!.trim()).toBe('2 active');
    const clear = summary()!.querySelector<HTMLButtonElement>('button.toolbar-clear')!;
    expect(clear.textContent!.trim()).toBe('Clear all');
    expect(clear.classList).toContain('ghost');
    // In the row, after More filters: the summary is the toolbar's own child.
    expect(el().querySelector('.toolbar-sheet-button')!.nextElementSibling).toBe(summary());
  });

  it('clears every filter in one click', () => {
    set([{ id: 'status', label: 'Status', active: true }], 1);
    summary()!.querySelector<HTMLButtonElement>('.toolbar-clear')!.click();
    expect(host.cleared).toBe(1);
  });

  it('pushes the summary to the row end and gives the chips their own wrapping line', () => {
    expect(toolbarRule('.toolbar-summary')).toContain('margin-left: auto');
    const line = toolbarRule('.toolbar-chips');
    expect(line).toContain('flex: 1 1 100%');
    expect(line).toContain('flex-wrap: wrap');
    const chip = toolbarRule('.filter-chip');
    expect(chip).toContain('min-height: var(--control-h)');
    expect(chip).toContain('border: 1px solid var(--border-strong)');
    expect(chip).toContain('border-radius: var(--chip-radius)');
    expect(chip).not.toContain('accent');
    expect(toolbarRule('.filter-chip:focus-visible')).toContain('outline: 1px solid var(--accent)');
    expect(toolbarRule('.filter-chip-text')).toContain('text-overflow: ellipsis');
  });
});

@Component({
  imports: [Toolbar, Segmented],
  template: `
    <sb-toolbar [controls]="controls" viewportAt="md">
      <sb-segmented slot="range" label="Range" [options]="options" value="b" />
    </sb-toolbar>
  `,
})
class SegmentedHost {
  readonly controls: ToolbarControl[] = [{ id: 'range', label: 'Range', inlineFrom: 'lg' }];
  readonly options = [{ value: 'a', label: 'A' }, { value: 'b', label: 'B' }];
}

describe('sb-toolbar popover focus on a roving-tabindex control', () => {
  it('focuses the selected segment, not the first, which is out of the tab order', async () => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    const fixture = TestBed.createComponent(SegmentedHost);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    (el.querySelector('.toolbar-sheet-button') as HTMLButtonElement).click();
    fixture.detectChanges();
    await fixture.whenStable();
    expect(document.activeElement).toBe(el.querySelector('.segment.current'));
  });
});
