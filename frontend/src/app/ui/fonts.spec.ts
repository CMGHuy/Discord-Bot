import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

import { stripComments } from './testing/all-sources';
import { resolveToken } from './testing/resolve-token';

/**
 * Spec v277 §1.3: IBM Plex Sans sets words and IBM Plex Mono sets figures,
 * self-hosted, with metric-matched local fallback faces. Read as TEXT from
 * process.cwd() (frontend/), like tokens.spec.ts: an Angular `?raw` import
 * of a .css returns a style object, not the source.
 */
const FONTS = stripComments(readFileSync(join(process.cwd(), 'src/styles/_fonts.scss'), 'utf8'));
const TOKENS = readFileSync(join(process.cwd(), 'src/styles/_tokens.scss'), 'utf8');

/** Every @font-face body, in file order. */
const FACES = [...FONTS.matchAll(/@font-face\s*\{([^}]*)\}/g)].map(([, body]) => body);

/** One declaration's value inside a face body, trimmed; undefined when absent. */
const prop = (body: string, name: string) =>
  body.match(new RegExp(`(?:^|[;\\s])${name}:\\s*([^;]+);`))?.[1].trim();

/** The fontsource latin and latin-ext ranges; V277-8 cut the Plex subsets to exactly these. */
const LATIN =
  'U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD';
const LATIN_EXT =
  'U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,U+1D00-1DBF,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,U+A720-A7FF';

const FAMILIES = { sans: '"IBM Plex Sans"', mono: '"IBM Plex Mono"' } as const;
const WEIGHTS = ['400', '500', '600'] as const;
const SUBSETS = [['latin-ext', LATIN_EXT], ['latin', LATIN]] as const;
const PLEX_CASES = (Object.keys(FAMILIES) as (keyof typeof FAMILIES)[]).flatMap((family) =>
  WEIGHTS.flatMap((weight) => SUBSETS.map(([subset, range]) => ({
    family, weight, range,
    file: `/static/vendor/plex-${family}/ibm-plex-${family}-${subset}-${weight}-normal.woff2`,
  }))));

describe('v277 §1.3: IBM Plex Sans and Mono are the two faces', () => {
  const families: string[] = Object.values(FAMILIES);
  const plex = FACES.filter((body) => families.includes(prop(body, 'font-family') ?? ''));

  it('declares seventeen faces: twelve Plex subsets and five fallbacks', () => {
    expect(FACES).toHaveLength(17);
    expect(plex).toHaveLength(12);
  });

  it.each(PLEX_CASES)('declares $file at weight $weight, swap, with its unicode-range', ({ family, weight, range, file }) => {
    const face = plex.find((body) => body.includes(`"${file}"`)) ?? '';
    expect(prop(face, 'font-family')).toBe(FAMILIES[family]);
    expect(prop(face, 'src')).toBe(`url("${file}") format("woff2")`);
    expect(prop(face, 'font-style')).toBe('normal');
    expect(prop(face, 'font-weight')).toBe(weight);
    expect(prop(face, 'font-display')).toBe('swap');
    expect(prop(face, 'unicode-range')).toBe(range);
  });

  it('declares latin-ext before latin at each weight, so latin wins the code points both list', () => {
    for (let i = 0; i < PLEX_CASES.length; i += 2) {
      expect(FONTS.indexOf(PLEX_CASES[i].file)).toBeLessThan(FONTS.indexOf(PLEX_CASES[i + 1].file));
    }
  });

  it('declares only the weights 400, 500 and 600', () => {
    for (const body of FACES) {
      for (const weight of (prop(body, 'font-weight') ?? '').split(' ')) {
        expect(WEIGHTS as readonly string[], body).toContain(weight);
      }
    }
  });

  it('declares no Jost, Inter or JetBrains Mono face', () => {
    expect(FONTS).not.toMatch(/Jost|Inter|JetBrains/);
  });

  it('points every url() at a vendored file Flask serves from swingbot/admin/static', () => {
    const urls = [...FONTS.matchAll(/url\("([^"]+)"\)/g)].map(([, url]) => url);
    expect(urls).toHaveLength(12);
    for (const url of urls) {
      expect(/^\/static\/vendor\/plex-(sans|mono)\//.test(url), url).toBe(true);
      expect(existsSync(join(process.cwd(), '..', 'swingbot/admin', url)), url).toBe(true);
    }
  });
});

/** Spec v277 §1.3: from `python scripts/dev/font_fallback_metrics.py <latin file> <fallback>`;
 *  tests/dev/test_vendored_fonts.py recomputes every value from the vendored files. */
describe('v277 §1.3: the metric-matched fallback faces', () => {
  const FALLBACKS: [family: string, weight: string, src: string, size: string, ascent: string, descent: string][] = [
    ['"IBM Plex Sans Fallback"', '400 500', 'local("Arial"), local("ArialMT")', '101.23%', '101.26%', '27.17%'],
    ['"IBM Plex Sans Fallback"', '600', 'local("Arial Bold"), local("Arial-BoldMT")', '96.91%', '105.77%', '28.38%'],
    ['"IBM Plex Sans Fallback Android"', '400 500', 'local("Roboto"), local("Roboto Regular"), local("Roboto-Regular")', '100.92%', '101.57%', '27.25%'],
    ['"IBM Plex Sans Fallback Android"', '600', 'local("Roboto Bold"), local("Roboto-Bold")', '103.02%', '99.49%', '26.69%'],
    ['"IBM Plex Mono Fallback"', '400 600', 'local("Courier New"), local("CourierNewPSMT")', '99.98%', '102.52%', '27.50%'],
  ];

  for (const [family, weight, src, size, ascent, descent] of FALLBACKS) {
    it(`${family} ${weight} matches Plex's metrics`, () => {
      const face = FACES.find((body) => prop(body, 'font-family') === family && prop(body, 'font-weight') === weight) ?? '';
      expect(face, `${family} ${weight}`).not.toBe('');
      expect(prop(face, 'src')).toBe(src);
      expect(prop(face, 'font-style')).toBe('normal');
      expect(prop(face, 'size-adjust')).toBe(size);
      expect(prop(face, 'ascent-override')).toBe(ascent);
      expect(prop(face, 'descent-override')).toBe(descent);
      expect(prop(face, 'line-gap-override')).toBe('0.00%');
    });
  }
});

describe('v277 §1.3: the font tokens', () => {
  const SANS = '"IBM Plex Sans", "IBM Plex Sans Fallback", "IBM Plex Sans Fallback Android", system-ui, sans-serif';
  const MONO = '"IBM Plex Mono", "IBM Plex Mono Fallback", ui-monospace, monospace';

  it.each([
    { token: '--font-sans', declaration: /^\s*--font-sans: "IBM Plex Sans", "IBM Plex Sans Fallback", "IBM Plex Sans Fallback Android", system-ui, sans-serif;/m, resolved: SANS },
    { token: '--font-mono', declaration: /^\s*--font-mono: "IBM Plex Mono", "IBM Plex Mono Fallback", ui-monospace, monospace;/m, resolved: MONO },
    { token: '--font-num', declaration: /^\s*--font-num: var\(--font-mono\);/m, resolved: MONO },
    { token: '--font-figure', declaration: /^\s*--font-figure: var\(--font-mono\);/m, resolved: MONO },
  ])('declares $token and resolves it to its Plex family', ({ token, declaration, resolved }) => {
    expect(TOKENS).toMatch(declaration);
    expect(resolveToken(token)).toBe(resolved);
  });

  it('names only families that _fonts.scss declares, and every one of them', () => {
    const declared = new Set(FACES.map((body) => prop(body, 'font-family')));
    const named = `${SANS}, ${MONO}`.split(', ').filter((family) => family.startsWith('"'));
    expect(new Set(named)).toEqual(declared);
  });
});
