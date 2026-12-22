import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

import { allSources, allStyleSources, stripComments } from './testing/all-sources';
import { StyleRule, styleRules } from './testing/style-rules';

/**
 * Spec v240 §2 and §11, two source gates over every style rule in src/
 * (allSources(): every .component.scss and styles.scss, compiled; specs and styles/
 * are out):
 *
 * - tabular: a rule that reads --font-num or --font-mono, or styles a .num
 *   cell, sets `font-variant-numeric: tabular-nums` (index Decision 4:
 *   everywhere, no exemptions; it changes only digits). IBM Plex's digits
 *   already share one advance (v277), so today it changes nothing; it
 *   stays so a later face swap cannot misalign a column.
 * - faint: --text-faint is a divider colour (the corrected spec §1), so no
 *   rule's `color` reads it; captions and hints use --text-muted (index
 *   Decision 3). border-color, background and fill stay legal.
 *
 * Both gates started (V240-9) with a pending set of the offenders they
 * found; part 3's sweeps emptied it area by area and V240-16 deleted it.
 * They now run over every source with no exemptions: fix the rule, never
 * add one back.
 */


/* A numeric face, with or without a var() fallback:
 * `var(--font-mono, monospace)` (calendar.ts .trade-id) counts too. */
const NUM_FACE = /var\(--font-(?:num|mono)\s*(?:,[^)]*)?\)/;
const NUM_CELL = /\.num(?![\w-])/;
const TABULAR = /font-variant-numeric:[^;]*tabular-nums/;
const FAINT_TEXT = /(?:^|[\s;{])color\s*:[^;]*var\(--text-faint\)/;

type Gate = {
  id: string;
  rule: string;
  offends: (rule: StyleRule) => boolean;
};

const GATES: Gate[] = [
  {
    id: 'tabular',
    rule: 'sets tabular-nums on every --font-num, --font-mono and .num rule',
    offends: (rule) => (NUM_FACE.test(rule.body) || NUM_CELL.test(rule.selector)) && !TABULAR.test(rule.body),
  },
  {
    id: 'faint',
    rule: 'paints no text in --text-faint',
    offends: (rule) => FAINT_TEXT.test(rule.body),
  },
];

/** Every source's style rules, with shared chart tokens resolved. */
const SOURCES = allSources().map(({ name, source }) => ({
  name,
  source,
  rules: styleRules(name, source),
}));

const offenders = (gate: Gate, rules: StyleRule[]) => rules.filter(gate.offends).map((rule) => rule.selector);

describe('v240 type gates: the predicates', () => {
  const [tabular, faint] = GATES;
  const rules = (css: string) => styleRules('a.css', css);

  it('tabular flags a numeric face or a .num cell without tabular-nums', () => {
    expect(offenders(tabular, rules('.a { font-family: var(--font-num); }'))).toEqual(['.a']);
    expect(offenders(tabular, rules('.b { font-family: var(--font-mono); }'))).toEqual(['.b']);
    expect(offenders(tabular, rules('td.num { text-align: right; }'))).toEqual(['td.num']);
  });

  it('tabular sees a numeric face behind a var() fallback', () => {
    expect(offenders(tabular, rules('.d { font-family: var(--font-mono, monospace); }'))).toEqual(['.d']);
    expect(offenders(tabular, rules('.e { font-family: var(--font-num , ui-monospace, monospace); }'))).toEqual(['.e']);
    expect(offenders(tabular, rules('.f { font-family: var(--font-mono, monospace); font-variant-numeric: tabular-nums; }'))).toEqual([]);
    expect(offenders(tabular, rules('.g { font-family: var(--font-numeric, monospace); }'))).toEqual([]);
  });

  it('tabular passes the same rules with tabular-nums, and ignores .number and .num-x', () => {
    expect(offenders(tabular, rules('.a { font-family: var(--font-num); font-variant-numeric: tabular-nums; }'))).toEqual([]);
    expect(offenders(tabular, rules('.number { gap: 0; } .num-x { gap: 0; } .c { font-family: var(--font-sans); }'))).toEqual([]);
  });

  it('faint flags color but not border-color, background or fill', () => {
    expect(offenders(faint, rules('.a { color: var(--text-faint); }'))).toEqual(['.a']);
    expect(offenders(faint, rules('.b{gap:0;color:var(--text-faint)}'))).toEqual(['.b']);
    const legal = '.c { border-color: var(--text-faint); background: var(--text-faint); fill: var(--text-faint); }';
    expect(offenders(faint, rules(legal))).toEqual([]);
  });
});

for (const gate of GATES) {
  describe(`v240 type gate: ${gate.id}`, () => {
    for (const { name, rules } of SOURCES) {
      it(`${name} ${gate.rule}`, () => {
        expect(offenders(gate, rules)).toEqual([]);
      });
    }
  });
}

describe('v240 type gates: they still have something to check', () => {
  it('finds the numeric rules (78 at 146b4600), so an empty parse cannot pass', () => {
    const numeric = SOURCES.flatMap(({ rules }) => rules)
      .filter((rule) => NUM_FACE.test(rule.body) || NUM_CELL.test(rule.selector));
    expect(numeric.length).toBeGreaterThanOrEqual(70);
  });
});

describe('v240 type gates: nothing hides from them', () => {
  /* v252 V252-8 moved the last interpolating component; none is left. */
  const INTERPOLATED: string[] = [];
  const holdsExpr = (rules: StyleRule[]) => rules.some((rule) => `${rule.selector} ${rule.body}`.includes('__expr__'));

  it('pins that no style rule interpolates, read raw', () => {
    const raw = SOURCES.filter(({ name, source }) => holdsExpr(styleRules(name, source))).map(({ name }) => name);
    expect(raw).toEqual(INTERPOLATED);
  });

  it('leaves no interpolation in any rule once shared chart tokens are substituted', () => {
    expect(SOURCES.filter(({ rules }) => holdsExpr(rules)).map(({ name }) => name)).toEqual([]);
  });

  const INLINE_FAINT = /(?:^|[\s;{"'])color\s*:\s*var\(--text-faint\)/g;
  const BOUND_FAINT = /\[style\.color\]\s*=\s*"[^"]*--text-faint/;
  const count = (text: string) => (text.match(INLINE_FAINT) ?? []).length;

  for (const { name, source, rules } of SOURCES) {
    it(`${name} paints no template or inline text in --text-faint`, () => {
      const code = stripComments(source);
      const inRules = rules.reduce((n, rule) => n + count(` ${rule.body}`), 0);
      expect(count(code)).toBe(inRules);
      expect(code).not.toMatch(BOUND_FAINT);
    });
  }
});

/**
 * Spec v277 §1.3: no text token below 12.5px at any text scale. The shell's
 * Text control steps --text-scale through ZOOM_CHOICES (shell.ts), and every
 * --text-* size declared anywhere in _tokens.scss (the bare :root, the touch
 * block, the comfortable density) stays at or above the floor at every step.
 * Micro, chip and table carry the floor inside the token as max(12.5px, ...);
 * the others clear it by size. A size in any other shape fails loudly.
 */
const TEXT_SCALES = [0.9, 1, 1.1, 1.25] as const;
const TEXT_FLOOR_PX = 12.5;

/** Every --text-* declaration whose value holds a px size, in any block, comments removed. */
function textSizeDeclarations(css: string): { name: string; value: string }[] {
  return [...stripComments(css).matchAll(/(--text-[a-z-]+):\s*([^;]+);/g)]
    .map(([, name, value]) => ({ name, value: value.trim() }))
    .filter(({ value }) => /\dpx/.test(value));
}

/** Pixels at `scale` for `calc(Npx * var(--text-scale))` or a bare `Npx`, either optionally inside `max(Fpx, ...)`. */
function textPx(value: string, scale: number): number {
  const floored = value.match(/^max\(\s*(\d+(?:\.\d+)?)px\s*,\s*(.+)\)$/);
  if (floored) return Math.max(Number(floored[1]), textPx(floored[2].trim(), scale));
  const scaled = value.match(/^calc\(\s*(\d+(?:\.\d+)?)px\s*\*\s*var\(--text-scale\)\s*\)$/);
  if (scaled) return Number(scaled[1]) * scale;
  const fixed = value.match(/^(\d+(?:\.\d+)?)px$/);
  if (fixed) return Number(fixed[1]);
  throw new Error(`unreadable text size: ${value}`);
}

/** `name=px at scale` for every declaration under the floor at any step. */
const belowFloor = (css: string) =>
  textSizeDeclarations(css).flatMap(({ name, value }) =>
    TEXT_SCALES.filter((scale) => textPx(value, scale) < TEXT_FLOOR_PX)
      .map((scale) => `${name}=${Number(textPx(value, scale).toFixed(2))}px at ${scale}`));

describe('v277 §1.3: the 12.5px text floor', () => {
  const TOKENS_SCSS = readFileSync(join(process.cwd(), 'src/styles/_tokens.scss'), 'utf8');
  const SHELL_TS = readFileSync(join(process.cwd(), 'src/app/shell/shell.ts'), 'utf8');

  it('steps through the same scales as the shell Text control', () => {
    const choices = SHELL_TS.match(/const ZOOM_CHOICES = \[([^\]]*)\] as const;/)?.[1] ?? '';
    expect(choices.split(',').map((step) => Number(step) / 100)).toEqual([...TEXT_SCALES]);
  });

  it('reads a floored, a scaled and a fixed size, and refuses any other shape', () => {
    expect(textPx('max(12.5px, calc(13.5px * var(--text-scale)))', 0.9)).toBe(12.5);
    expect(textPx('max(12.5px, calc(13.5px * var(--text-scale)))', 1.25)).toBeCloseTo(16.875);
    expect(textPx('calc(14px * var(--text-scale))', 0.9)).toBeCloseTo(12.6);
    expect(textPx('16px', 0.9)).toBe(16);
    expect(() => textPx('1rem', 1)).toThrow(/unreadable text size/);
  });

  it('flags a token that drops under the floor at any step', () => {
    const css = ':root { --text-x: calc(13px * var(--text-scale)); --text-y: max(12.5px, calc(13px * var(--text-scale))); --text-muted: var(--desk-400); }';
    expect(belowFloor(css)).toEqual(['--text-x=11.7px at 0.9']);
  });

  it('finds every size token, the touch and comfortable overrides included', () => {
    const names = textSizeDeclarations(TOKENS_SCSS).map(({ name }) => name);
    expect([...new Set(names)].sort()).toEqual([
      '--text-body', '--text-chip', '--text-control', '--text-hero', '--text-metric',
      '--text-micro', '--text-subhead', '--text-table', '--text-title',
    ]);
    expect(names.filter((name) => name === '--text-control')).toHaveLength(2);
    expect(names.filter((name) => name === '--text-table')).toHaveLength(2);
  });

  it('no text token below 12.5px at any text scale', () => {
    expect(belowFloor(TOKENS_SCSS)).toEqual([]);
  });
});

/**
 * Spec v277 §1.3: normal case everywhere, and weights 400, 500 and 600 only.
 * Three more rule gates over every source:
 * - caps: no rule sets text-transform: uppercase (an acronym is typed in capitals);
 * - tracking: no rule sets a positive letter-spacing (negative heading
 *   tracking, 0 and `normal` stay legal);
 * - weight: every font-weight, every --*-weight custom property and every
 *   `font:` shorthand weight is 400, 500, 600, normal, inherit or a var().
 * A raw scan adds templates, inline styles and the styles/ partials.
 * They started (V277-11) with PENDING_V277_12, the workspace files and
 * styles.scss that still offended; V277-12 cleaned them and deleted the list.
 */
const PENDING_V277_12: readonly string[] = [
  'app/workspaces/analytics/scope-bar.component.scss',
  'app/workspaces/analytics/tabs/benchmark.component.scss',
  'app/workspaces/analytics/tabs/execution.component.scss',
  'app/workspaces/analytics/tabs/override-fidelity-panel.component.scss',
  'app/workspaces/analytics/tabs/overview.component.scss',
  'app/workspaces/analytics/tabs/pipeline.component.scss',
  'app/workspaces/analytics/tabs/runner-endings.component.scss',
  'app/workspaces/analytics/tabs/tuning.component.scss',
  'app/workspaces/calendar/calendar.component.scss',
  'app/workspaces/credit/public-credit.component.scss',
  'app/workspaces/dashboard/panels/intraday-flips.component.scss',
  'app/workspaces/dashboard/panels/watchlist-panel.component.scss',
  'app/workspaces/dashboard/trade-drawer.trade-drawer-header.component.scss',
  'app/workspaces/reports/attribution-tab.component.scss',
  'app/workspaces/reports/gates-tab.component.scss',
  'app/workspaces/risk/risk.component.scss',
  'app/workspaces/system/providers-tab.component.scss',
  'app/workspaces/system/scan-tab.component.scss',
  'app/workspaces/system/settings-tab.component.scss',
  'app/workspaces/trades/trades.component.scss',
  'app/workspaces/versions/versions.component.scss',
  'app/workspaces/watchlist/earnings-calendar.component.scss',
  'app/workspaces/watchlist/watchlist.component.scss',
  'styles.scss',
];

const UPPERCASE = /text-transform\s*:\s*uppercase/;
const TRACKING = /letter-spacing\s*:\s*\+?(\d*\.?\d+)(?:em|px|rem)\b/g;
const WEIGHT_DECL = /(?:^|[\s;{])(?:font-weight|--[\w-]*weight)\s*:\s*([^;]+)/g;
const SHORTHAND_WEIGHT = /(?:^|[\s;{])font\s*:\s*(\d+)\s/g;
const WEIGHTS = new Set(['400', '500', '600', 'normal', 'inherit']);

/** Every positive letter-spacing in `text`, as written ('0.08em'). */
const positiveTracking = (text: string) =>
  [...text.matchAll(TRACKING)].filter(([, n]) => Number(n) > 0).map(([match]) => match.replace(/^letter-spacing\s*:\s*/, ''));

/** Every weight in `text` outside 400, 500, 600, normal, inherit and a var(). */
const badWeights = (text: string) => [
  ...[...text.matchAll(WEIGHT_DECL)].map(([, value]) => value.trim()).filter((value) => !/^var\(--[\w-]+\)$/.test(value)),
  ...[...text.matchAll(SHORTHAND_WEIGHT)].map(([, value]) => value),
].filter((value) => !WEIGHTS.has(value));

const V277_GATES: Gate[] = [
  { id: 'caps', rule: 'sets no text in uppercase', offends: (rule) => UPPERCASE.test(rule.body) },
  { id: 'tracking', rule: 'sets no positive letter-spacing', offends: (rule) => positiveTracking(rule.body).length > 0 },
  { id: 'weight', rule: 'sets weights 400, 500 and 600 only', offends: (rule) => badWeights(rule.body).length > 0 },
];

describe('v277 type gates: the predicates', () => {
  const [caps, tracking, weight] = V277_GATES;
  const rules = (css: string) => styleRules('a.css', css);

  it('caps flags uppercase and passes none and lowercase', () => {
    expect(offenders(caps, rules('.a { text-transform: uppercase; }'))).toEqual(['.a']);
    expect(offenders(caps, rules('.b { text-transform: none; } .c { text-transform: lowercase; }'))).toEqual([]);
  });

  it('tracking flags positive em, px and rem, and passes negative, zero, normal and a var()', () => {
    expect(offenders(tracking, rules('.a { letter-spacing: 0.08em; } .b { letter-spacing: .5px; } .c { letter-spacing: 0.1rem; }')))
      .toEqual(['.a', '.b', '.c']);
    const legal = '.d { letter-spacing: -0.02em; } .e { letter-spacing: 0em; } .f { letter-spacing: normal; } .g { letter-spacing: var(--figure-tracking); }';
    expect(offenders(tracking, rules(legal))).toEqual([]);
  });

  it('weight flags 650, 700, bold, a heavy weight property and a heavy shorthand', () => {
    expect(offenders(weight, rules('.a { font-weight: 650; } .b { font-weight: 700; } .c { font-weight: bold; }'))).toEqual(['.a', '.b', '.c']);
    expect(offenders(weight, rules('.d { --figure-weight: 700; } .e { font: 700 var(--text-chip)/1.5 var(--font-sans); }'))).toEqual(['.d', '.e']);
  });

  it('weight passes 400, 500, 600, normal, inherit, a var() and a 600 shorthand', () => {
    const legal = '.a { font-weight: 400; } .b { font-weight: 500; } .c { font-weight: 600; } .d { font-weight: normal; } '
      + '.e { font-weight: inherit; } .f { font-weight: var(--figure-weight); } .g { --figure-weight: 600; } '
      + '.h { font: 600 var(--text-chip)/1.5 var(--font-num); } .i { font: inherit; }';
    expect(offenders(weight, rules(legal))).toEqual([]);
  });
});

const CHECKED = SOURCES.filter(({ name }) => !PENDING_V277_12.includes(name));

for (const gate of V277_GATES) {
  describe(`v277 type gate: ${gate.id}`, () => {
    for (const { name, rules } of CHECKED) {
      it(`${name} ${gate.rule}`, () => {
        expect(offenders(gate, rules)).toEqual([]);
      });
    }
  });
}

describe('v277 type gates: nothing hides from them', () => {
  const PARTIALS = allStyleSources().filter(({ name }) => name.startsWith('styles/'));
  const RAW = [...allSources(), ...PARTIALS].filter(({ name }) => !PENDING_V277_12.includes(name));

  for (const { name, source } of RAW) {
    it(`${name} writes no uppercase and no positive tracking anywhere, templates and partials included`, () => {
      const code = stripComments(source);
      expect(code).not.toMatch(UPPERCASE);
      expect(positiveTracking(code)).toEqual([]);
    });
  }

  it('reads the styles/ partials, so the raw scan reaches the token files', () => {
    expect(PARTIALS.map(({ name }) => name)).toContain('styles/_tokens.scss');
  });

  it('pends only workspace files and styles.scss', () => {
    expect(PENDING_V277_12.filter((name) => name !== 'styles.scss' && !name.startsWith('app/workspaces/'))).toEqual([]);
  });

  it('pends no file that is missing or already clean, so the list only shrinks', () => {
    const found = PENDING_V277_12.map((name) => SOURCES.find((source) => source.name === name));
    expect(PENDING_V277_12.filter((_, i) => found[i] === undefined)).toEqual([]);
    const clean = PENDING_V277_12.filter((_, i) => V277_GATES.every((gate) => offenders(gate, found[i]?.rules ?? []).length === 0));
    expect(clean).toEqual([]);
  });
});
