import { Component, provideZonelessChangeDetection, signal } from '@angular/core'; import { ComponentFixture, TestBed } from '@angular/core/testing'; import { beforeEach, describe, expect, it } from 'vitest';
import { SegmentOption, Segmented } from './segmented';
import { componentCss, ruleBody } from './testing/component-css';
const SOURCE_CSS = componentCss('app/ui/segmented.ts');
const OPTIONS: SegmentOption[] = [{ value: 'open', label: 'Open', count: 4 }, { value: 'partial', label: 'Partial' }, { value: 'closed', label: 'Closed', count: 12 }];
@Component({ imports: [Segmented], template: `<sb-segmented label="Status" [options]="options" [(value)]="value" />` }) class Host { readonly options = OPTIONS; readonly value = signal('open'); }
describe('Segmented (v80 D4)', () => {
  let fixture: ComponentFixture<Host>; let host: Host;
  beforeEach(() => { TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }); fixture = TestBed.createComponent(Host); host = fixture.componentInstance; fixture.detectChanges(); });
  const el = () => fixture.nativeElement as HTMLElement; const group = () => el().querySelector('[role=group]') as HTMLElement; const buttons = () => [...el().querySelectorAll('button')] as HTMLButtonElement[];
  const key = (value: string) => { group().dispatchEvent(new KeyboardEvent('keydown', { key: value, bubbles: true })); fixture.detectChanges(); };
  it('renders named real buttons', () => { expect(group().getAttribute('aria-label')).toBe('Status'); expect(buttons().map((b) => b.textContent!.replace(/\s+/g, ' ').trim())).toEqual(['Open 4', 'Partial', 'Closed 12']); });
  it('marks only selected option pressed', () => expect(buttons().map((b) => b.getAttribute('aria-pressed'))).toEqual(['true', 'false', 'false']));
  it('binds value two ways on click', () => { buttons()[2].click(); fixture.detectChanges(); expect(host.value()).toBe('closed'); });
  it('keeps one selected tab stop or first fallback', () => { expect(buttons().map((b) => b.tabIndex)).toEqual([0, -1, -1]); host.value.set('expired'); fixture.detectChanges(); expect(buttons().map((b) => b.tabIndex)).toEqual([0, -1, -1]); });
  it('moves and wraps with arrows and ends', () => { key('ArrowLeft'); expect(host.value()).toBe('closed'); key('Home'); expect(host.value()).toBe('open'); key('End'); expect(host.value()).toBe('closed'); });
  it('moves focus with selection', () => { buttons()[0].focus(); key('ArrowRight'); expect(document.activeElement).toBe(buttons()[1]); });
  it('has scrolling, nonwrapping touch-sized options', () => { expect(SOURCE_CSS).toMatch(/\.track \{[^}]*overflow-x: auto/); expect(SOURCE_CSS).toMatch(/\.segment \{[^}]*flex: 0 0 auto/); expect(SOURCE_CSS).toMatch(/\.segment \{[^}]*min-height: var\(--control-h\)/); });
});

/* v195 Phase 2: hover is the raised surface, and the accent outline marks the
 * selected segment only, so a hovered option never looks chosen. */
describe('Segmented is flat (v195 Phase 2)', () => {
  const rule = (selector: string) =>
    SOURCE_CSS.match(new RegExp(`${selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')} \\{[^}]*\\}`))?.[0] ?? '';

  it('raises an unselected segment on hover and keeps the accent for the selected one', () => {
    const hover = rule('.segment:not(.current):hover');
    expect(hover).toContain('color: var(--text);');
    expect(hover).toContain('background: var(--surface-raised);');
    expect(hover).not.toContain('accent');
    expect(ruleBody(componentCss('app/ui/segmented.ts'), '.segment.current')).toBe('color: var(--accent); border-color: var(--accent);');
    expect(SOURCE_CSS).not.toMatch(/\.segment:hover \{/);
  });
});

/* v246 §A2 "Phone": a group of three or more options takes the full row
 * below 640px, split into equal segments that never wrap. Two options keep
 * their natural width. jsdom resolves no media query, so the phone rule is
 * read from source (the pattern of control-bar.spec.ts). */
const TWO: SegmentOption[] = [{ value: 'compact', label: 'Compact' }, { value: 'full', label: 'Full' }];
@Component({ imports: [Segmented], template: `<sb-segmented label="Density" [options]="options()" [(value)]="value" />` })
class SizedHost { readonly options = signal<SegmentOption[]>(TWO); readonly value = signal('compact'); }

describe('Segmented on a phone (v246 §A2)', () => {
  beforeEach(() => { TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }); });

  const PHONE = SOURCE_CSS.match(/@media \(max-width: 639px\) \{([\s\S]*?)\n\}/)?.[1] ?? '';
  const phoneRule = (selector: string) =>
    PHONE.match(new RegExp(`${selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')} \\{[^}]*\\}`))?.[0] ?? '';

  function mount(options: SegmentOption[]) {
    const f = TestBed.createComponent(SizedHost);
    f.componentInstance.options.set(options);
    f.detectChanges();
    const debug = f.debugElement.query((d) => d.name === 'sb-segmented');
    return { f, host: debug.nativeElement as HTMLElement, segmented: debug.componentInstance as Segmented };
  }

  it('marks a group of three or more options as many', () => {
    const { host, segmented } = mount(OPTIONS);
    expect(segmented.many()).toBe(true);
    expect(host.classList).toContain('many');
  });

  it('leaves a two-option group at its natural width', () => {
    const { host, segmented } = mount(TWO);
    expect(segmented.many()).toBe(false);
    expect(host.classList).not.toContain('many');
  });

  it('follows the options: a group that grows to three becomes many', () => {
    const { f, host } = mount(TWO);
    f.componentInstance.options.set([...TWO, { value: 'roomy', label: 'Roomy' }]);
    f.detectChanges();
    expect(host.classList).toContain('many');
  });

  it('stretches a many group across its row below 640px, and only there', () => {
    expect(phoneRule(':host(.many)')).toContain('width: 100%');
    expect(phoneRule(':host(.many) .track')).toContain('display: flex');
    expect(phoneRule(':host(.many) .track')).toContain('width: 100%');
    // Outside the phone block the track stays inline-flex at its natural width.
    expect(SOURCE_CSS).toMatch(/(?:^|\n)\.track \{\s*display: inline-flex;/);
  });

  it('splits the row into equal segments that keep the touch target', () => {
    const segment = phoneRule(':host(.many) .segment');
    expect(segment).toContain('flex: 1 1 0');
    expect(segment).toContain('min-width: var(--hit-min)');
    expect(SOURCE_CSS).toMatch(/\.segment \{[^}]*min-height: var\(--control-h\)/);
  });

  it('never wraps: a row too narrow for every option scrolls instead', () => {
    expect(SOURCE_CSS).not.toMatch(/flex-wrap:\s*wrap/);
    expect(SOURCE_CSS).toMatch(/\.track \{[^}]*overflow-x: auto/);
    expect(SOURCE_CSS).toMatch(/\.segment \{[^}]*white-space: nowrap/);
  });

  it('declares the phone block at 639px, not one pixel into tablet', () => {
    expect(SOURCE_CSS).toContain('@media (max-width: 639px)');
    expect(SOURCE_CSS).not.toContain('max-width: 640px');
  });
});

/* v277 §2.5: segmented controls are outlined. The selected segment carries the
 * accent as its text and its 1px border, with no fill, and no element moves
 * between segments. */
describe('Segmented outlined selection (v277 §2.5)', () => {
  let fixture: ComponentFixture<Host>;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    fixture = TestBed.createComponent(Host);
    fixture.detectChanges();
  });

  const el = () => fixture.nativeElement as HTMLElement;
  const current = () => [...el().querySelectorAll('.segment.current')].map((b) => b.textContent!.replace(/\s+/g, ' ').trim());

  it('draws no indicator element: the track holds only its segments', () => {
    expect(el().querySelector('.sb-indicator, .segment-indicator')).toBeNull();
    expect([...el().querySelector('.track')!.children].every((child) => child.classList.contains('segment'))).toBe(true);
  });

  it('moves the current class with the value, and nothing else', () => {
    (el().querySelectorAll('button')[2] as HTMLButtonElement).click();
    fixture.detectChanges();
    expect(current()).toEqual(['Closed 12']);
  });

  it('outlines the selected segment in the accent with no fill; the others keep their separators', () => {
    const css = componentCss('app/ui/segmented.ts');
    expect(ruleBody(css, '.segment.current')).toBe('color: var(--accent); border-color: var(--accent);');
    expect(ruleBody(css, '.segment')).toContain('border: 1px solid transparent;');
    expect(ruleBody(css, '.segment')).toContain('border-left-color: var(--border);');
    expect(ruleBody(css, '.segment:first-child')).toBe('border-left-color: transparent;');
    expect(css).not.toMatch(/accent-soft|isolation|z-index|indicator/);
  });
});

/* v261: the Events tab's range is one-of-three, so it opts into radio-group
 * semantics. The default stays the toggle-button group every other call site
 * and test relies on. */
const RANGES: SegmentOption[] = [{ value: '1', label: '1d' }, { value: '5', label: '5d' }, { value: '10', label: '10d' }];
@Component({ imports: [Segmented], template: `<sb-segmented semantics="radiogroup" label="Event range" [options]="options" [(value)]="value" />` })
class RadioHost { readonly options = RANGES; readonly value = signal('1'); }

describe('Segmented radiogroup semantics (v261)', () => {
  let fixture: ComponentFixture<RadioHost>;
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    fixture = TestBed.createComponent(RadioHost);
    fixture.detectChanges();
  });
  const el = () => fixture.nativeElement as HTMLElement;
  const radios = () => [...el().querySelectorAll('button')] as HTMLButtonElement[];
  const track = () => el().querySelector('.track') as HTMLElement;
  const key = (value: string) => { track().dispatchEvent(new KeyboardEvent('keydown', { key: value, bubbles: true })); fixture.detectChanges(); };

  it('names a radiogroup of radios', () => {
    expect(track().getAttribute('role')).toBe('radiogroup');
    expect(track().getAttribute('aria-label')).toBe('Event range');
    expect(radios().map((b) => b.getAttribute('role'))).toEqual(['radio', 'radio', 'radio']);
  });

  it('marks the chosen radio checked and drops aria-pressed', () => {
    expect(radios().map((b) => b.getAttribute('aria-checked'))).toEqual(['true', 'false', 'false']);
    expect(radios().every((b) => !b.hasAttribute('aria-pressed'))).toBe(true);
  });

  it('moves the check, the value and the focus with the arrow keys', () => {
    radios()[0].focus();
    key('ArrowRight');
    expect(fixture.componentInstance.value()).toBe('5');
    expect(radios().map((b) => b.getAttribute('aria-checked'))).toEqual(['false', 'true', 'false']);
    expect(document.activeElement).toBe(radios()[1]);
    key('ArrowLeft');
    key('ArrowLeft');
    expect(fixture.componentInstance.value()).toBe('10');
  });

  it('keeps a single tab stop on the checked radio', () => {
    expect(radios().map((b) => b.tabIndex)).toEqual([0, -1, -1]);
  });
});

describe('Segmented default semantics stay a toggle group (v261)', () => {
  it('keeps role=group and aria-pressed, with no radio roles, when semantics is not set', () => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    const f = TestBed.createComponent(Host);
    f.detectChanges();
    const root = f.nativeElement as HTMLElement;
    expect(root.querySelector('.track')!.getAttribute('role')).toBe('group');
    const buttons = [...root.querySelectorAll('button')];
    expect(buttons.every((b) => b.hasAttribute('aria-pressed'))).toBe(true);
    expect(buttons.some((b) => b.hasAttribute('role') || b.hasAttribute('aria-checked'))).toBe(false);
  });
});
