import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

/**
 * v252 §2.1: option C, "airy frame, dense data", per density and pointer
 * context. jsdom applies no media query and the resolvers read only bare
 * :root, so this spec evaluates _tokens.scss's own cascade: every top-level
 * block, each @media matched against a described context, the higher
 * specificity first and then the later block, var() chains followed to px.
 */
const CSS = readFileSync(join(process.cwd(), 'src/styles/_tokens.scss'), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');

type Context = { width: number; coarse: boolean; comfortable: boolean };
type Block = { media: string | null; selector: string; decls: Map<string, string>; order: number };

/** Every query _tokens.scss writes. An unknown one throws: a new block must be described here first. */
const MEDIA: Record<string, (c: Context) => boolean> = {
  '(max-width: 639px)': (c) => c.width <= 639,
  '(max-width: 1023px)': (c) => c.width <= 1023,
  '(pointer: coarse), (max-width: 1023px)': (c) => c.coarse || c.width <= 1023,
  '(min-width: 1024px) and (pointer: fine)': (c) => c.width >= 1024 && !c.coarse,
};

/** Selector -> [specificity rank, applies]. Navy is a theme, not a spacing context. */
const SELECTORS: Record<string, [number, (c: Context) => boolean]> = {
  ':root': [10, () => true],
  'html[data-density=comfortable]': [11, (c) => c.comfortable],
  ':root[data-theme="navy"]': [20, () => false],
};

function closing(text: string, open: number): number {
  let depth = 0;
  for (let i = open; i < text.length; i++) {
    if (text[i] === '{') depth++;
    else if (text[i] === '}' && --depth === 0) return i;
  }
  throw new Error(`unbalanced brace at ${open}`);
}

function declarations(body: string): Map<string, string> {
  const out = new Map<string, string>();
  for (const m of body.matchAll(/(--[a-z0-9-]+)\s*:\s*([^;]+);/g)) out.set(m[1], m[2].trim());
  return out;
}

function blocks(css: string): Block[] {
  const out: Block[] = [];
  let i = 0;
  for (let open = css.indexOf('{'); open >= 0; open = css.indexOf('{', i)) {
    const head = css.slice(i, open).trim().replace(/\s+/g, ' ');
    const end = closing(css, open);
    const inner = css.slice(open + 1, end);
    if (head.startsWith('@media')) {
      const media = head.slice('@media'.length).trim();
      for (const m of inner.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
        out.push({ media, selector: m[1].trim(), decls: declarations(m[2]), order: out.length });
      }
    } else {
      out.push({ media: null, selector: head, decls: declarations(inner), order: out.length });
    }
    i = end + 1;
  }
  return out;
}

const BLOCKS = blocks(CSS);

function applies(block: Block, c: Context): boolean {
  const selector = SELECTORS[block.selector];
  if (!selector) throw new Error(`unknown selector in _tokens.scss: ${block.selector}`);
  if (block.media === null) return selector[1](c);
  const media = MEDIA[block.media];
  if (!media) throw new Error(`unknown @media in _tokens.scss: ${block.media}`);
  return media(c) && selector[1](c);
}

function tokensIn(c: Context): Map<string, string> {
  const winners = new Map<string, { rank: number; order: number; value: string }>();
  for (const block of BLOCKS.filter((b) => applies(b, c))) {
    const rank = SELECTORS[block.selector][0];
    for (const [name, value] of block.decls) {
      const seen = winners.get(name);
      if (!seen || rank > seen.rank || (rank === seen.rank && block.order > seen.order)) {
        winners.set(name, { rank, order: block.order, value });
      }
    }
  }
  return new Map([...winners].map(([name, w]) => [name, w.value]));
}

function value(tokens: Map<string, string>, name: string, depth = 0): string {
  const raw = tokens.get(name);
  if (raw === undefined || depth > 8) throw new Error(`${name} does not resolve`);
  const ref = /^var\((--[a-z0-9-]+)\)$/.exec(raw);
  return ref ? value(tokens, ref[1], depth + 1) : raw;
}

const ROW = (y: string, x: string, row: string, pad: string, gap: string, radius: string) => ({
  '--cell-pad-y': y, '--cell-pad-x': x, '--row-h': row, '--panel-pad': pad, '--section-gap': gap, '--panel-radius': radius,
});

const CASES: Array<[string, Context, Record<string, string>]> = [
  ['dense, fine pointer, 1440', { width: 1440, coarse: false, comfortable: false }, ROW('6px', '10px', '28px', '16px', '24px', '14px')],
  ['dense, fine pointer, 1024', { width: 1024, coarse: false, comfortable: false }, ROW('6px', '10px', '28px', '16px', '24px', '14px')],
  ['comfortable, fine pointer, 1440', { width: 1440, coarse: false, comfortable: true }, ROW('12px', '16px', '44px', '20px', '24px', '14px')],
  ['touch: coarse pointer at 1440, comfortable chosen', { width: 1440, coarse: true, comfortable: true }, ROW('10px', '10px', '44px', '14px', '20px', '14px')],
  ['touch: fine pointer at 1023', { width: 1023, coarse: false, comfortable: false }, ROW('10px', '10px', '44px', '14px', '20px', '12px')],
  ['touch: tablet 820, comfortable chosen', { width: 820, coarse: false, comfortable: true }, ROW('10px', '10px', '44px', '14px', '20px', '12px')],
  ['phone 639', { width: 639, coarse: true, comfortable: false }, ROW('10px', '10px', '44px', '12px', '16px', '12px')],
  ['phone 390, comfortable chosen', { width: 390, coarse: true, comfortable: true }, ROW('10px', '10px', '44px', '12px', '16px', '12px')],
];

describe('v252 §2.1: spacing and corners per density and pointer context', () => {
  it('reads every block of _tokens.scss (never passes on an empty parse)', () => {
    expect(BLOCKS.length).toBeGreaterThanOrEqual(7);
    expect(BLOCKS.filter((b) => b.media !== null).map((b) => b.media)).toEqual(expect.arrayContaining(Object.keys(MEDIA)));
  });

  for (const [label, context, expected] of CASES) {
    it(`${label}: ${Object.values(expected).join(' / ')}`, () => {
      const tokens = tokensIn(context);
      for (const [name, px] of Object.entries(expected)) expect(value(tokens, name), name).toBe(px);
      expect(value(tokens, '--panel-inner-radius')).toBe('8px');
    });
  }

  it('keeps 44px rows and a 44px hit area wherever the touch block applies', () => {
    for (const [, context] of CASES.filter(([, c]) => c.coarse || c.width <= 1023)) {
      const tokens = tokensIn(context);
      expect(value(tokens, '--hit-min')).toBe('44px');
      expect(value(tokens, '--control-h')).toBe('44px');
    }
  });

  it('leaves a dense 28px row 16px for its 13px table text, so a dense table shows as many rows', () => {
    const dense = tokensIn(CASES[0][1]);
    expect(parseFloat(value(dense, '--row-h')) - 2 * parseFloat(value(dense, '--cell-pad-y'))).toBe(16);
  });

  it('keeps comfortable clearly roomier than dense', () => {
    const dense = tokensIn(CASES[0][1]);
    const comfortable = tokensIn(CASES[2][1]);
    for (const name of ['--cell-pad-y', '--cell-pad-x', '--panel-pad']) {
      expect(parseFloat(value(comfortable, name)), name).toBeGreaterThan(parseFloat(value(dense, name)));
    }
  });

  it('closes the spacing scale at 4, 6, 8, 10, 12, 14, 16, 20 and 24', () => {
    const scale = [...tokensIn(CASES[0][1]).keys()].filter((n) => /^--space-\d+$/.test(n)).map((n) => Number(n.slice(8)));
    expect(scale.sort((a, b) => a - b)).toEqual([4, 6, 8, 10, 12, 14, 16, 20, 24]);
  });

  it('puts the phone block after the touch block, so a phone wins over touch', () => {
    const touch = CSS.indexOf('@media (pointer: coarse), (max-width: 1023px)');
    expect(touch).toBeGreaterThan(-1);
    expect(CSS.indexOf('@media (max-width: 639px)')).toBeGreaterThan(touch);
  });
});
