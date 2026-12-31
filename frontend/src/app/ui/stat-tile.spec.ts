import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { TestBed } from '@angular/core/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { beforeEach, describe, expect, it } from 'vitest';

import { MIN_SAMPLE_N, PERFORMANCE_CAVEAT, StatTile } from './stat-tile';
import { PreferencesStore } from '../stores/preferences.store';
import { componentCss, ruleBody } from './testing/component-css';

/** v252: the tile's compiled CSS, wherever it lives. */
const SOURCE_CSS = componentCss('app/ui/stat-tile.ts');

let preferenceValues: Record<string, unknown> = {};

function render(inputs: Record<string, unknown>): HTMLElement {
  const f = TestBed.createComponent(StatTile);
  f.componentRef.setInput('label', 'Win rate');
  f.componentRef.setInput('value', '68%');
  for (const [key, val] of Object.entries(inputs)) f.componentRef.setInput(key, val);
  f.detectChanges();
  return (f.nativeElement as HTMLElement).querySelector('.tile')!;
}

describe('StatTile (v85 D23)', () => {
  beforeEach(() => {
    preferenceValues = {};
    TestBed.configureTestingModule({ providers: [
      provideZonelessChangeDetection(),
      { provide: PreferencesStore, useValue: { values: () => preferenceValues } },
    ] });
  });

  it('renders the label and the value', () => {
    const el = render({});
    expect(el.querySelector('.label')!.textContent).toContain('Win rate');
    expect(el.querySelector('.value')!.textContent).toContain('68%');
  });

  it('renders the always-visible secondary amount and compact trend', () => {
    const el = render({ secondary: '+$1,240', trend: [1, 2, 3] });
    expect(el.querySelector('.secondary')!.textContent).toContain('+$1,240');
    expect(el.querySelector('sb-sparkline')).not.toBeNull();
  });

  it('renders a null value as no-value, never as zero', () => {
    const el = render({ value: null });
    expect(el.querySelector('.value')!.textContent!.trim()).toBe('—');
    expect(el.querySelector('.value')!.textContent).not.toContain('0');
  });

  it('shows its text on first render and after a change, tinted neutrally (v277 §2.6, correction 10)', () => {
    const f = TestBed.createComponent(StatTile);
    f.componentRef.setInput('label', 'Win rate');
    f.componentRef.setInput('value', '68%');
    f.detectChanges();
    const shown = (f.nativeElement as HTMLElement).querySelector('.value')!;
    expect(shown.textContent!.trim()).toBe('68%');
    f.componentRef.setInput('value', '71%');
    f.detectChanges();
    expect(shown.textContent!.trim()).toBe('71%');
    expect(shown.classList).toContain('flash-change');
    expect(shown.classList).not.toContain('flash-up');
  });

  // Merged (v268) from "renders the sample size adjacent to the value", "says how many more
  // trades a thin figure needs" and "marks a thin figure for assistive tech, not by colour alone".
  it.each([
    { case: 'the sample size adjacent to the value', sample: 412, expected: 'N=412' },
    { case: 'how many more trades a thin figure needs', sample: 7, expected: `${MIN_SAMPLE_N - 7} more` },
    { case: 'a thin figure for assistive tech, not by colour alone', sample: 7, expected: 'thin sample' },
  ])('shows $case', ({ sample, expected }) => {
    const el = render({ sample });
    expect(el.querySelector('.sample')!.textContent).toContain(expected);
  });

  it('omits the sample line when no sample was supplied', () => {
    expect(render({}).querySelector('.sample')).toBeNull();
  });

  it('de-emphasises a figure below the minimum sample', () => {
    const el = render({ sample: 7 });
    expect(el.classList).toContain('thin');
  });

  it('does not de-emphasise a figure at the minimum', () => {
    expect(render({ sample: MIN_SAMPLE_N }).classList).not.toContain('thin');
  });

  it('carries the tone as a class', () => {
    expect(render({ tone: 'neg' }).classList).toContain('neg');
  });

  it('uses the saved minimum sample when one is configured', () => {
    preferenceValues = { minSampleN: 100 };
    expect(render({ sample: 50 }).classList).toContain('thin');
    expect(render({ sample: 60 }).querySelector('.sample')!.textContent).toContain('40 more');
  });
});

describe('StatTile: one variant everywhere (v179 §3.3)', () => {
  const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  /** The rule whose selector starts a line, so `.value` is not `.pos .value`. */
  const rule = (selector: string) =>
    SOURCE_CSS.match(new RegExp(`(?:^|\\n)\\s*${esc(selector)}\\s*\\{[^}]*\\}`))?.[0] ?? '';

  beforeEach(() => {
    preferenceValues = {};
    TestBed.configureTestingModule({ providers: [
      provideZonelessChangeDetection(),
      { provide: PreferencesStore, useValue: { values: () => preferenceValues } },
    ] });
  });

  it('fills its grid cell, so tiles in one row share a height', () => {
    for (const declaration of ['display: block', 'height: 100%', 'min-width: 0']) {
      expect(rule(':host')).toContain(declaration);
    }
    expect(rule('.tile')).toContain('height: 100%');
    expect(rule('.tile')).toContain('box-sizing: border-box');
    expect(rule('.tile')).toContain('min-width: 0');
  });

  it('pads and spaces like every KPI cell, following row density (v195 Phase 2)', () => {
    const tile = rule('.tile');
    expect(tile).toContain('gap: var(--space-4);');
    expect(tile).toContain('padding: var(--space-10) var(--panel-pad);');
    expect(tile).not.toContain('var(--space-14)');
  });

  it('stacks its parts left-aligned and has no inline or centred variant', () => {
    expect(rule('.tile')).toContain('flex-direction: column');
    expect(rule('.tile')).toContain('text-align: start');
    expect(SOURCE_CSS).not.toMatch(/justify-content:\s*center|flex-direction:\s*row/);
  });

  it('sets the value in the figure face and the secondary and N= in the numeric face (v186 D4)', () => {
    const value = rule('.value');
    expect(value).toContain('font-family: var(--font-figure);');
    expect(value).toContain('font-weight: var(--figure-weight);');
    expect(value).toContain('letter-spacing: var(--figure-tracking);');
    expect(value).toContain('font-variant-numeric: tabular-nums;');
    expect(value).not.toContain('var(--font-num)');
    expect(ruleBody(SOURCE_CSS, '.sample, .secondary'))
      .toBe('font-family: var(--font-num); font-variant-numeric: tabular-nums;');
    const el = render({ secondary: '+1,240.00 €', sample: 412 });
    expect(el.querySelector('.value')!.classList).not.toContain('num');
    expect(el.querySelector('.secondary')!.classList).toContain('num');
  });

  it('leaves table cells in the numeric face (v186 D4 scope)', () => {
    const table = readFileSync(join(process.cwd(), 'src/app/ui/data-table/data-table.ts'), 'utf8');
    const global = readFileSync(join(process.cwd(), 'src/styles.scss'), 'utf8');
    expect(table).toMatch(/<td \[class\.num\]="col\.numeric"/);
    const numRule = global.match(/\n\.num \{[^}]*\}/)?.[0] ?? '';
    expect(numRule).toContain('font-family: var(--font-num);');
  });

  it('wraps a long label or caption instead of widening its track', () => {
    expect(rule('.label')).toContain('overflow-wrap: anywhere');
    expect(rule('.value')).toContain('overflow-wrap: anywhere');
  });

  it('renders label, value, secondary, N= and hint in that order, captions kept', () => {
    const el = render({ secondary: '+1,240.00 €', sample: 412, hint: 'Pre-tax, paper trades.' });
    expect([...el.children].map((child) => child.className.split(' ')[0]))
      .toEqual(['label-row', 'value', 'secondary', 'sample', 'hint']);
    expect(el.querySelector('.hint')!.textContent).toContain('Pre-tax, paper trades.');
  });
});

describe('StatTile in and out of a strip (v186 D3)', () => {
  const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  /** The rule whose selector starts a line, so `.value` is not `.pos .value`. */
  const rule = (selector: string) =>
    SOURCE_CSS.match(new RegExp(`(?:^|\\n)\\s*${esc(selector)}\\s*\\{[^}]*\\}`))?.[0] ?? '';

  beforeEach(() => {
    preferenceValues = {};
    TestBed.configureTestingModule({ providers: [
      provideZonelessChangeDetection(),
      { provide: PreferencesStore, useValue: { values: () => preferenceValues } },
    ] });
  });

  it('draws the strip hairline on its host, start edges only, inside its cell', () => {
    const host = rule(':host');
    expect(host).toContain('box-sizing: border-box;');
    expect(host).toContain('border-left: var(--figure-rule, 0px) solid var(--border);');
    expect(host).toContain('border-top: var(--figure-rule, 0px) solid var(--border);');
    expect(SOURCE_CSS).not.toMatch(/border-(right|bottom):\s*var\(--figure-rule/);
  });

  it("reads its surface, frame and corner from a strip, defaulting to today's", () => {
    const tile = rule('.tile');
    expect(tile).toContain('background: var(--tile-bg, var(--surface));');
    expect(tile).toContain('border: var(--tile-border, 1px solid var(--border));');
    expect(tile).toContain('border-radius: var(--tile-radius, var(--panel-radius));');
  });

  it('labels in the shared field-label style, with no typography of its own', () => {
    expect(render({}).querySelector('.label')!.classList).toContain('sb-label');
    const label = rule('.label');
    for (const property of ['font-size:', 'text-transform:', 'letter-spacing:', 'color:']) {
      expect(label, property).not.toContain(property);
    }
    expect(label).toContain('overflow-wrap: anywhere');
  });

  it('sets N= and the hint in a readable colour, never the rule colour', () => {
    const captions = SOURCE_CSS.match(/\.sample,\s*\.secondary,\s*\.hint\s*\{[^}]*\}/)![0];
    expect(captions).toContain('color: var(--text-muted);');
    expect(SOURCE_CSS).not.toMatch(/color:\s*var\(--text-faint\)/);
  });

  it('keeps both thin-sample cues: the dimmed value and the words', () => {
    expect(ruleBody(SOURCE_CSS, '.thin .value')).toBe('opacity: 0.62;');
    const el = render({ sample: 7 });
    expect(el.classList).toContain('thin');
    expect(el.querySelector('.flag')!.textContent).toContain('thin sample');
  });

  it('renders an about hint beside the label, named for the tile (v194 B8)', () => {
    const el = render({ about: 'Mean R over every closed trade.' });
    const hint = el.querySelector('.label-row sb-hint');
    expect(hint).not.toBeNull();
    expect(hint!.querySelector('button')!.getAttribute('aria-label')).toBe('About Win rate');
    expect(hint!.querySelector('[role="tooltip"]')!.textContent).toContain('Mean R over every closed trade.');
  });

  it('keeps the label text to the label alone when an about hint is present', () => {
    const el = render({ about: 'Definition.' });
    expect(el.querySelector('.label')!.textContent!.trim()).toBe('Win rate');
  });

  it('renders no hint trigger without an about text', () => {
    expect(render({}).querySelector('sb-hint')).toBeNull();
    expect(render({ about: '' }).querySelector('sb-hint')).toBeNull();
  });

  it('keeps the plain hint line as plain text, separate from the about hint', () => {
    const el = render({ hint: '3 trades left out.', about: 'Definition.' });
    expect(el.querySelector('div.hint')!.textContent).toContain('3 trades left out.');
    expect(el.querySelector('div.hint sb-hint')).toBeNull();
  });

  it('states the performance caveat as paper, gross and pre-tax', () => {
    expect(PERFORMANCE_CAVEAT).toBe(
      'Paper trades (simulated fills), gross of commissions and slippage, pre-tax.');
  });

  it('says inline how many more trades a thin sample needs, with no native title (v194 A3)', () => {
    const el = render({ label: 'Win rate', value: '50%', sample: 12 });
    expect(el.querySelector('.sample')!.hasAttribute('title')).toBe(false);
    expect(el.querySelector('.flag')!.textContent).toContain(`thin sample, ${MIN_SAMPLE_N - 12} more needed`);
  });

  it('prints no shortfall once the sample is large enough', () => {
    const el = render({ label: 'Win rate', value: '50%', sample: MIN_SAMPLE_N });
    expect(el.querySelector('.flag')).toBeNull();
  });
});
