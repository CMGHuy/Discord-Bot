import { Component,provideZonelessChangeDetection, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { describe, beforeEach, expect, it } from 'vitest';

import { Viewport } from './breakpoints';
import { Toolbar, ToolbarControl } from './toolbar';
import { Field } from './field';
import { TextInput } from './form-controls';
import { componentCss } from './testing/component-css';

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

  it('offers no sheet button when nothing is demoted', () => {
    host.viewportAt.set('xl');
    fixture.detectChanges();
    expect(el().querySelector('.toolbar-sheet-button')).toBeNull();
  });

  it('names how many demoted controls it holds', () => {
    expect(el().querySelector('.toolbar-sheet-button')!.textContent).toContain('2');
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

describe('sb-toolbar active badge', () => {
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

  it('shows no active marker when every demoted control is at its default', () => {
    expect(el().querySelector('.active-dot')).toBeNull();
    expect(button().getAttribute('aria-label')).toBe('Filters — 2 hidden');
  });

  it('marks the sheet when a demoted control is engaged', () => {
    host.controls.set([
      { id: 'status', label: 'Status' },
      { id: 'ticker', label: 'Ticker', inlineFrom: 'md', active: true },
      { id: 'badge', label: 'Badge', inlineFrom: 'md' },
    ]);
    fixture.detectChanges();
    expect(el().querySelector('.active-dot')).not.toBeNull();
    expect(button().getAttribute('aria-label')).toBe('Filters — 2 hidden, 1 active');
  });

  it('counts only DEMOTED actives — an inline active is already visible', () => {
    host.controls.set([
      { id: 'status', label: 'Status', active: true },
      { id: 'ticker', label: 'Ticker', inlineFrom: 'md' },
      { id: 'badge', label: 'Badge', inlineFrom: 'md' },
    ]);
    fixture.detectChanges();
    expect(el().querySelector('.active-dot')).toBeNull();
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

  it('styles Filters as a normal control button, not the browser-default grey block', () => {
    const rule = toolbarRule('.toolbar-sheet-button');
    expect(rule).toContain('min-height: var(--control-h)');
    expect(rule).toContain('background: var(--surface-raised)');
    expect(rule).toContain('border: 1px solid var(--border)');
    expect(rule).toContain('font: inherit');
  });

  it('shows the demoted count as a numeric badge', () => {
    const badge = (fixture.nativeElement as HTMLElement).querySelector('.toolbar-sheet-button .count')!;
    expect(badge.classList).toContain('num');
    expect(badge.textContent!.trim()).toBe('2');
    expect(toolbarRule('.count')).toContain('border-radius: var(--chip-radius)');
    // v195 Phase 2: a count is not a state, so it takes no accent.
    expect(toolbarRule('.count')).toContain('border: 1px solid var(--border-strong)');
    expect(toolbarRule('.count')).toContain('color: var(--text-secondary)');
    expect(toolbarRule('.count')).not.toContain('accent');
    expect(toolbarRule('.count')).not.toContain('background');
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

/* v195 Phase 2: buttons, chips, segmented, form controls, filter bar,
 * control bar and toolbar are flat, 4px, and spend the accent only on a
 * keyboard focus ring and on selected or engaged state. button.ts is gated
 * by its own spec (V195-8); these are the other six. Compiled CSS: jsdom
 * computes no component style. */
const FAMILY = ['chip.ts', 'segmented.ts', 'form-controls.ts', 'filter-bar.ts', 'control-bar.ts', 'toolbar.ts'];
/** The files that style several components, by selector; the rest style one. */
const STYLED: Record<string, string[]> = {
  'form-controls.ts': ['sb-select', 'sb-text-input', 'sb-checkbox'],
  'filter-bar.ts': ['sb-filter-bar', 'sb-filter-chips'],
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
const ACCENT_STATE = /:focus-visible|\.current\b|\.segment-indicator\b|\.active\b|\[aria-expanded=(?:'true'|true)\]|\[aria-pressed=(?:'true'|true)\]|\[aria-selected=(?:'true'|true)\]/;

describe('the control family is flat (v195 Phase 2)', () => {
  it.each(FAMILY)('%s casts no shadow, paints no gradient, mixes no colour and moves nothing', (file) => {
    const css = stylesOf(file);
    expect(css.length).toBeGreaterThan(0);
    expect(css).not.toMatch(/box-shadow\s*:/);
    expect(css).not.toContain('gradient(');
    expect(css).not.toContain('color-mix(');
    expect(css).not.toMatch(/(?<![-\w])transform\s*:/);
  });

  it.each(FAMILY)('%s rounds every corner with the inner or chip radius', (file) => {
    const radii = [...stylesOf(file).matchAll(/border(?:-[a-z]+)*-radius:\s*([^;}]+)/g)].map(([, value]) => value.trim());
    for (const value of radii) expect(['var(--panel-inner-radius)', 'var(--chip-radius)'], `${file}: ${value}`).toContain(value);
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
