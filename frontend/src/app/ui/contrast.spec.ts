import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

import { TOAST_META } from '../shell/toast-host';
import { TOKEN_THEMES, resolveTokenIn } from './testing/theme-tokens';
import { deltaE } from './testing/colour-distance';
import { stripComments } from './testing/all-sources';
import { componentCss } from './testing/component-css';

/**
 * The _tokens.scss source, read only for the `--text-faint` documentation check
 * below. Colour values come from `resolveTokenIn()` (spec v167 § 1): tier 2 is
 * `var(--palette-name)`, which a private hex regexp would not find.
 */
const CSS = readFileSync(join(process.cwd(), 'src/styles/_tokens.scss'), 'utf8');

/** WCAG 2.1 relative luminance. */
function luminance(hex: string): number {
  const ch = (i: number) => {
    const c = parseInt(hex.slice(1 + i * 2, 3 + i * 2), 16) / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * ch(0) + 0.7152 * ch(1) + 0.0722 * ch(2);
}

function ratio(fg: string, bg: string): number {
  const [a, b] = [luminance(fg), luminance(bg)].sort((x, y) => y - x);
  return (a + 0.05) / (b + 0.05);
}

const SURFACES = ['--bg', '--surface', '--surface-raised', '--surface-overlay'];

/**
 * Tokens that are NOT text and are exempt.
 *
 * `--text-faint` measures ~3.7:1 on --surface (v195 Graphite). It is a RULE AND DIVIDER
 * colour, never text that must be read — that is decision D6's binding rule
 * (`no-text-uses-text-faint`). The scoped source scan at the end of this
 * file enforces it for the primitives v186 touched.
 */
const NON_TEXT = new Set(['--text-faint']);

/** A soft tint is an rgba laid over a surface; the figure is read against
 *  the blend, so the gate measures the blend. */
function over(rgba: string, bg: string): string {
  const [r, g, b, a] = rgba.match(/[\d.]+/g)!.map(Number);
  const mix = (fg: number, i: number) =>
    Math.round(a * fg + (1 - a) * parseInt(bg.slice(1 + i * 2, 3 + i * 2), 16));
  return `#${[r, g, b].map((v, i) => mix(v, i).toString(16).padStart(2, '0')).join('')}`;
}

describe('--text-faint is documented as non-text', () => {
  for (const name of NON_TEXT) {
    it(`${name} is documented as non-text`, () => {
      expect(CSS).toMatch(new RegExp(`${name}[\\s\\S]{0,400}?rule and divider`, 'i'));
    });
  }
});

/** v277 §1.2: the five meaning hues, which charts and cues draw side by side. */
const VALENCE = ['--accent', '--warn', '--pos', '--neg', '--info'];

for (const theme of TOKEN_THEMES) {
  const tok = (name: string) => resolveTokenIn(theme, name);

  describe(`WCAG AA on every text/surface pair (${theme})`, () => {
    for (const fg of ['--text', '--text-secondary', '--text-muted']) {
      for (const bg of SURFACES) {
        it(`${fg} on ${bg} clears 4.5:1`, () => {
          expect(ratio(tok(fg), tok(bg))).toBeGreaterThanOrEqual(4.5);
        });
      }
    }
  });

  /**
   * v80 D1. The accent is two tokens: --accent is interactive TEXT and state
   * (links, active tab, sort arrow) and must read on every surface;
   * --accent-fill is what a filled button paints, carrying --on-accent.
   */
  describe(`accent legibility (v80 D1) (${theme})`, () => {
    for (const bg of SURFACES) {
      it(`--accent as text on ${bg} clears 4.5:1`, () => {
        expect(ratio(tok('--accent'), tok(bg))).toBeGreaterThanOrEqual(4.5);
      });
    }

    /* Merged (v268) from "--on-accent on --accent-fill clears 4.5:1" and "--on-accent on
     * --accent-fill-hi clears 4.5:1". v167 §2 / v195 §1.1: --accent-fill-hi is the hover fill of
     * the primary button, so white ink sits on it too. Under Graphite it measures 5.00:1
     * against --accent-fill's 5.74:1; the thinner margin is why it is checked by name rather
     * than assumed from --accent-fill. */
    it.each(['--accent-fill', '--accent-fill-hi'])('--on-accent on %s clears 4.5:1', (fill) => {
      expect(ratio(tok('--on-accent'), tok(fill))).toBeGreaterThanOrEqual(4.5);
    });
  });

  /** v181 §5: every P&L figure is coloured, so the valence tokens are text. */
  describe(`v181: profit/loss figures read on every surface and on their own tint (${theme})`, () => {
    for (const fg of ['--pos', '--neg', '--warn']) {
      for (const bg of SURFACES) {
        it(`${fg} on ${bg} clears 4.5:1`, () => {
          expect(ratio(tok(fg), tok(bg))).toBeGreaterThanOrEqual(4.5);
        });
      }
    }

    // Red on its tint over --surface-overlay falls below 4.5:1 in both themes; red text there is drawn without the tint (v277 §1.2).
    for (const [fg, soft] of [['--pos', '--pos-soft'], ['--neg', '--neg-soft'], ['--warn', '--warn-soft']]) {
      for (const bg of ['--surface', '--surface-raised']) {
        it(`${fg} on ${soft} over ${bg} clears 4.5:1`, () => {
          const ground = over(tok(soft), tok(bg));
          expect(ratio(tok(fg), ground)).toBeGreaterThanOrEqual(4.5);
        });
      }
    }
  });
  /**
   * v240 §1: --text-faint stays a rule and divider colour (never text), held
   * to the non-text threshold of WCAG 1.4.11 on every surface. Doctena's
   * #4B748A was lifted to #6E94A8 so dividers read on all four in Navy.
   */
  describe(`--text-faint reads as a divider on every surface (${theme})`, () => {
    for (const bg of SURFACES) {
      it(`--text-faint on ${bg} clears 3:1`, () => {
        expect(ratio(tok('--text-faint'), tok(bg))).toBeGreaterThanOrEqual(3);
      });
    }
  });

  /** v240 §1, v277 §1.2: control outlines are non-text UI (WCAG 1.4.11), on
   *  every ground in both themes (desk 3.03:1 and navy 3.07:1 at worst, on the overlay). */
  describe(`--control-border clears 3:1 (${theme})`, () => {
    for (const bg of SURFACES) {
      it(`--control-border on ${bg} clears 3:1`, () => {
        expect(ratio(tok('--control-border'), tok(bg))).toBeGreaterThanOrEqual(3);
      });
    }
  });

  /** v277 §1.2: the meaning hues never blur into each other, in either theme. */
  describe(`valence hues sit OKLab dE 10 or more apart (${theme})`, () => {
    VALENCE.forEach((a, i) => {
      for (const b of VALENCE.slice(i + 1)) {
        it(`${a} vs ${b}`, () => {
          expect(deltaE(tok(a), tok(b))).toBeGreaterThanOrEqual(10);
        });
      }
    });
  });
}

/**
 * v186 (D2, D3, D4): no text in the primitives v186 touched is painted in
 * --text-faint, the rule and divider colour above. A SOURCE scan, because
 * jsdom does not resolve a component's var() chain. Scoped to these files on
 * purpose (spec v186 § Testing). Since v240 the faint gate in
 * type-gates.spec.ts covers all text: every style rule, template and inline
 * style in src/, with no pending list. This list stays as v186's own pin.
 */
/** [file under src/, selector] (v252: the compiled CSS, wherever it lives). */
const V186_FILES: [file: string, selector?: string][] = [
  ['app/ui/stat-tile.ts'],
  ['app/ui/metric-card.ts'],
  ['app/ui/layout.ts', 'sb-panel'],
  ['app/ui/layout.ts', 'sb-tab-bar'],
  ['app/ui/layout.ts', 'sb-control-row'],
  ['app/ui/layout.ts', 'sb-drawer'],
  ['app/ui/panel-header.ts'],
  ['app/ui/figure.ts', 'sb-figure'],
  ['app/ui/figure.ts', 'sb-figure-strip'],
  ['app/workspaces/dashboard/panels/portfolio-value.ts'],
];

/** `color:` as the whole property name, so `border-color:` is not text. */
const FAINT_TEXT = /(?<![-\w])color:\s*var\(--text-faint\)/;

describe('no faint text in the v186 primitives (source scan)', () => {
  it('flags a faint text colour and leaves a faint rule alone', () => {
    expect(FAINT_TEXT.test('.x { color: var(--text-faint); }')).toBe(true);
    expect(FAINT_TEXT.test('.n,.all-time{font-size:var(--text-micro);color:var(--text-faint);}')).toBe(true);
    expect(FAINT_TEXT.test('.x { border-color: var(--text-faint); }')).toBe(false);
    expect(FAINT_TEXT.test('.x { border-bottom: 1px solid var(--text-faint); }')).toBe(false);
    expect(FAINT_TEXT.test('.x { color: var(--text-muted); }')).toBe(false);
  });

  for (const [file, selector] of V186_FILES) {
    it(`${file}${selector ? ` ${selector}` : ''} paints no text in --text-faint`, () => {
      const source = stripComments(componentCss(file, selector));
      const hits = source.split('\n').filter((line) => FAINT_TEXT.test(line)).map((line) => line.trim());
      expect(hits, file).toEqual([]);
    });
  }
});

/** v254 §4: a toast's edge is its type's colour cue; it must read at 3:1 on the overlay. */
for (const theme of TOKEN_THEMES) {
  describe(`v254: toast edges on --surface-overlay (${theme})`, () => {
    for (const [kind, meta] of Object.entries(TOAST_META)) {
      it(`${kind} (${meta.edge}) clears 3:1`, () => {
        expect(ratio(resolveTokenIn(theme, meta.edge), resolveTokenIn(theme, '--surface-overlay'))).toBeGreaterThanOrEqual(3);
      });
    }
  });
}
