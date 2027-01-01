import { TestBed } from '@angular/core/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { beforeEach, describe, expect, it } from 'vitest';

import { Chip, ChipTone, QualityChip } from './chip';
import { componentCss, ruleBody } from './testing/component-css';

const SOURCE_CSS = componentCss('app/ui/chip.ts');

function render(tone: ChipTone): HTMLElement {
  const f = TestBed.createComponent(Chip);
  f.componentRef.setInput('label', 'Swing');
  f.componentRef.setInput('tone', tone);
  f.detectChanges();
  return (f.nativeElement as HTMLElement).querySelector('.chip')!;
}

describe('Chip (v80 D4)', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  for (const tone of [
    'neutral', 'good', 'warn', 'info', 'bad', 'muted', 'q1', 'q2', 'q3', 'q4', 'q5',
  ] as ChipTone[]) {
    it(`renders the ${tone} tone as a class`, () => {
      expect(render(tone).classList).toContain(tone);
    });
  }

  it('v277: a warn chip leads its words with the warning glyph; no other tone draws one', () => {
    expect(render('warn').querySelector('sb-icon.glyph')).not.toBeNull();
    expect(render('warn').textContent!.trim()).toBe('Swing');
    for (const tone of ['neutral', 'good', 'info', 'bad', 'muted', 'q2'] as ChipTone[]) {
      expect(render(tone).querySelector('sb-icon')).toBeNull();
    }
  });

  it('shows its label as typed: no case or tracking rule, no case class (v277 §1.3)', () => {
    const chip = render('neutral');
    expect(chip.textContent!.trim()).toBe('Swing');
    expect(chip.className).toBe('chip neutral');
    expect(SOURCE_CSS).not.toMatch(/text-transform|letter-spacing/);
  });

  it('keeps a quality chip mixed case, so Lv4 still reads Lv4', () => {
    const f = TestBed.createComponent(QualityChip);
    f.componentRef.setInput('value', 4);
    f.componentRef.setInput('label', 'Lv4');
    f.detectChanges();
    const chip = (f.nativeElement as HTMLElement).querySelector('.chip')!;
    expect(chip.classList).toContain('q4');
    expect(chip.textContent!.trim()).toBe('Lv4');
  });

  it('v277 §2.5: a state tone colours its words on the hairline and tints nothing', () => {
    for (const [tone, token] of [['good', '--pos'], ['warn', '--warn'], ['info', '--info'], ['bad', '--neg']] as const) {
      expect(ruleBody(SOURCE_CSS, `.${tone}`), tone).toBe(`color: var(${token});`);
    }
    expect(SOURCE_CSS).not.toMatch(/background|-soft\)|border-color:\s*transparent/);
    // v86 still holds: muted stays dimmer than neutral.
    expect(ruleBody(SOURCE_CSS, '.muted')).toBe('color: var(--text-muted);');
  });

  it('v277 §2.5: with no tone it is the neutral status tag', () => {
    const f = TestBed.createComponent(Chip);
    f.componentRef.setInput('label', 'Swing');
    f.detectChanges();
    const chip = (f.nativeElement as HTMLElement).querySelector('.chip')!;
    expect(chip.className).toBe('chip neutral');
    expect(chip.querySelector('sb-icon')).toBeNull();
    expect(ruleBody(SOURCE_CSS, '.neutral')).toBe('color: var(--text-secondary);');
  });

  it('v95: takes its touch floor from --control-h rather than restoring 28px', () => {
    // The 28px restoration existed only to undo button.ts's `min-height: 0`
    // on the old chip button variant. With that opt-out gone (v95 A3), a chip inside a
    // button gets the 44px token floor, and a chip that is only a label has
    // no business claiming a tap target's height.
    expect(SOURCE_CSS).not.toContain('min-height: 28px');
  });

  it('no longer borrows --info for the level-4 band', () => {
    expect(SOURCE_CSS).not.toMatch(/\.q4 \{[^}]*--info/);
  });
});

/* v195 Phase 2: a chip is flat. v277 §2.5: it is a tag with --radius-sm
 * corners on one hairline; a band or tone is told by its text colour and
 * its label, never by a tint or a border mixed from a valence hue. */
describe('Chip is flat (v195 Phase 2)', () => {
  it('mixes no colour and gives each quality band its text colour only', () => {
    expect(SOURCE_CSS).not.toContain('color-mix(');
    for (const band of [1, 2, 3, 4, 5]) {
      expect(ruleBody(SOURCE_CSS, `.q${band}`), `q${band}`).toBe(`color: var(--quality-${band});`);
    }
  });

  it('draws every chip on one hairline frame with the small radius (v277 §2.5)', () => {
    const chip = SOURCE_CSS.match(/\.chip \{[^}]*\}/)![0];
    expect(chip).toContain('border: 1px solid var(--border-strong);');
    expect(chip).toContain('border-radius: var(--radius-sm);');
    expect(SOURCE_CSS).not.toContain('--chip-radius');
  });

  /* A flex box takes its baseline from its first child unless one asks for baseline alignment:
     a warn chip's first child is the glyph, so the chip sat 3px above the tags beside it. */
  it('gives its row the words\' baseline, with the warning glyph centred beside them', () => {
    expect(ruleBody(SOURCE_CSS, '.chip')).toContain('align-items: baseline;');
    expect(ruleBody(SOURCE_CSS, '.chip .glyph')).toBe('align-self: center;');
  });
});
