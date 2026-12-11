import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { TestBed } from '@angular/core/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { beforeEach, describe, expect, it } from 'vitest';

import { ConfidenceCell } from './confidence-cell';
import { componentCss, ruleBody } from './testing/component-css';

const SOURCE = readFileSync(join(process.cwd(), 'src/app/ui/confidence-cell.ts'), 'utf8');
const SOURCE_CSS = componentCss('app/ui/confidence-cell.ts');

function render(level: number | null, score: number | null, direction: string | null = null) {
  const f = TestBed.createComponent(ConfidenceCell);
  f.componentRef.setInput('level', level);
  f.componentRef.setInput('score', score);
  f.componentRef.setInput('direction', direction);
  f.detectChanges();
  return f.nativeElement as HTMLElement;
}

const text = (el: HTMLElement) => el.textContent!.replace(/\s+/g, ' ').trim();

describe('ConfidenceCell', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  // Merged (v268) from "reads level and score together", "drops the separator entirely when
  // there is no score" and "is an em dash when there is no level". Not 'Lv4 · —' without a
  // score: a dangling separator reads as a rendering fault rather than as an absent value.
  it.each([
    { case: 'level and score together', level: 4, score: 78, expected: 'Lv4 · 78' },
    { case: 'the level alone, dropping the separator entirely, when there is no score', level: 4, score: null, expected: 'Lv4' },
    { case: 'an em dash when there is no level', level: null, score: 78, expected: '—' },
  ])('reads $case', ({ level, score, expected }) => {
    expect(text(render(level, score))).toBe(expected);
  });

  it('bands the badge by level', () => {
    expect(render(4, 78).querySelector('.q4')).not.toBeNull();
    expect(render(1, 12).querySelector('.q1')).not.toBeNull();
  });

  it('falls back to a mid band for a level outside 1-5', () => {
    // Interpolating the level straight into a token name would produce
    // var(--quality-9), which resolves to nothing and renders invisible.
    const el = render(9, 50);
    expect(el.querySelector('.q3')).not.toBeNull();
    expect(el.querySelector('.q9')).toBeNull();
  });

  it('renders no direction arrow when direction is not given', () => {
    expect(render(4, 78).querySelector('sb-direction-arrow')).toBeNull();
  });

  it('renders the direction arrow to the left of the level when given', () => {
    // The Dashboard's four lifecycle tables fold Direction into this column
    // to save width; every other call site leaves `direction` unset and
    // gets exactly the old markup (the test above).
    const el = render(4, 78, 'bullish');
    const arrow = el.querySelector('sb-direction-arrow')!;
    expect(arrow).not.toBeNull();
    // The arrow is an icon now (v240 §4): it adds no text, and it leads.
    expect(el.querySelector('.conf')!.firstElementChild).toBe(arrow);
    expect(arrow.querySelector('svg')).not.toBeNull();
    expect(arrow.querySelector('[aria-label]')!.getAttribute('aria-label')).toBe('Long (bullish)');
    expect(text(el)).toBe('Lv4 · 78');
  });

  it('still shows the direction arrow when there is no confidence level yet', () => {
    // A PENDING plan has a direction from the moment it is built, well
    // before it has a linked trade to score for confidence -- gating the
    // arrow on level() too would silently lose the only direction info the
    // row has left, now that there is no separate Direction column.
    const el = render(null, null, 'bearish');
    const arrow = el.querySelector('sb-direction-arrow')!;
    expect(arrow).not.toBeNull();
    expect(arrow.querySelector('[aria-label]')!.getAttribute('aria-label')).toBe('Short (bearish)');
    expect(text(el)).toBe('—');
  });

  // Merged (v268) from "bands level 4 on the monotonic ramp, not on info blue" and "keeps info
  // off the quality ramp (v195: violet, not blue)".
  it.each([
    { case: 'bands level 4 on the monotonic ramp, not on info blue', token: '--quality-4', expected: '#9acd32' },
    { case: 'keeps info off the quality ramp (v195: violet, not blue)', token: '--info', expected: '#c193ed' },
  ])('colour tokens: $case', ({ token, expected }) => {
    const root = getComputedStyle(document.documentElement);
    expect(root.getPropertyValue(token).trim().toLowerCase()).toBe(expected);
  });
});

describe('ConfidenceCell cell contract (v80 D4)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));
  it('is text, never a meter', () => { const el = render(4, 78); expect(el.querySelector('meter, progress, .bar, .meter')).toBeNull(); expect(text(el)).toBe('Lv4 · 78'); });
  // Merged (v268) from "sets the level in a self-hosted mono weight" and "is its own
  // inline-flex box, so it is as tall as its text and sits on the baseline of the cells beside
  // it (v253 audit)".
  it.each([
    { case: 'sets the level in a self-hosted mono weight', selector: '.badge', expected: 'font-weight: 500;' },
    { case: 'is its own inline-flex box, so it is as tall as its text and sits on the baseline of the cells beside it (v253 audit)', selector: ':host', expected: 'display: inline-flex;' },
  ])('cell rule: $case', ({ selector, expected }) => expect(ruleBody(SOURCE_CSS, selector)).toBe(expected));
  it('prints separator and dash in readable grey', () => { expect(`${SOURCE}\n${SOURCE_CSS}`).not.toContain('--text-faint'); expect(ruleBody(SOURCE_CSS, '.score')).toBe('color: var(--text-secondary);'); });
});
