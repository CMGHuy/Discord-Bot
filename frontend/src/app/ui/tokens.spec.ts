import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import { resolveToken } from './testing/resolve-token';
import { componentCss } from './testing/component-css';
import { reducedMotionBlock } from './testing/style-rules';
import { allSources, allStyleSources, stripComments } from './testing/all-sources';
import { NAVY_SELECTOR, NAVY_TOKENS, navyRepoints, resolveTokenIn } from './testing/theme-tokens';

/**
 * The token file is asserted as TEXT, not through a mounted component.
 *
 * The tokens have to exist whether or not anything consumes them yet — SR2
 * lands the palette before the components that read it — and jsdom does not
 * resolve `var()` chains anyway, so a computed-style assertion here would pass
 * on a stylesheet that defines nothing.
 *
 * **Not `import … from '…_tokens.scss?raw'`.** That was tried first, to avoid a
 * dependency: Vite honours `?raw`, but the Angular compiler claims every
 * `.css` import ahead of it and hands back a processed style object, so the
 * assertions received an object and failed with a type error rather than a
 * useful message. `@types/node` is types-only and vitest already runs in Node,
 * so reading the file directly is both cheaper and more honest.
 *
 * Resolved from `process.cwd()`, not from `import.meta.url`. Under
 * `@angular/build:unit-test` the module's own URL is an `http:` one — the
 * builder serves the bundle rather than loading it off disk — and `readFileSync`
 * rejects it with "The URL must be of scheme file". `ng test` always runs with
 * the frontend project root as its working directory.
 */
const CSS = readFileSync(join(process.cwd(), 'src/styles/_tokens.scss'), 'utf8');
/** Tier 3 is the LAST top-level block of _tokens.scss, under this banner (spec v167 §3). */
const TIER3_BANNER = '/* ===== Tier 3: component tokens (spec v167 §3) ===== */';
/** Everything from the tier-3 banner to the end of the file; '' while the banner is missing. */
const TIER3 = CSS.includes(TIER3_BANNER) ? CSS.slice(CSS.indexOf(TIER3_BANNER)) : '';

const REQUIRED = [
  '--bg',
  '--surface',
  '--surface-raised',
  '--surface-overlay',
  '--border',
  '--border-strong',
  '--control-border',
  '--scrim',
  '--scrim-blur',

  '--text',
  '--text-secondary',
  '--text-muted',
  '--text-faint',

  '--pos',
  '--neg',
  '--warn',
  '--accent',
  '--accent-fill',
  '--accent-fill-hi',
  '--on-accent',
  '--info',

  '--pos-soft',
  '--neg-soft',
  '--warn-soft',
  '--accent-soft',
  '--info-soft',

  '--quality-1',
  '--quality-2',
  '--quality-3',
  '--quality-4',
  '--quality-5',

  '--chart-1',
  '--chart-2',
  '--chart-3',
  '--chart-4',
  '--chart-5',
  '--chart-6',

  '--dur-instant',
  '--dur-base',
  '--dur-slow',
  '--ease-out',

  '--control-h',
  // v246 §A2: the widths of an sb-field in a filter bar
  '--field-s',
  '--field-m',
  '--field-l',
  '--section-gap',
  '--space-12',
  '--space-16',
  '--space-24',
  // v195 §1.4: the tokens row density moves
  '--cell-pad-y',
  '--cell-pad-x',
  '--panel-pad',

  // v167 §3, tier 3
  '--panel-radius',
  '--chip-radius',
  '--pill-radius',
  '--radius-sm',
  '--panel-bg',
  '--panel-border',
  '--panel-shadow',
  '--panel-inner-bg',
  '--panel-inner-radius',
  '--shadow-overlay',
  '--btn-fill',
  '--btn-fill-hover',
  '--scrim-soft',

  // v168 §1, motion (tier 3); v253 §1 deleted --motion-scale; v277 §2.6 deleted --dur-glow with the halo
  '--dur-draw',
  '--dur-flash',
  '--dur-overlay',
  '--dur-hold',
  '--flash-up-text',
  '--flash-down-text',
  // v195 §1.2: the one UI transition duration (tier 2)
  '--dur-ui',
];

describe('design tokens', () => {
  for (const name of REQUIRED) {
    it(`defines ${name}`, () => {
      expect(CSS).toMatch(new RegExp(`^\\s*${name}:`, 'm'));
    });
  }

  it('sizes controls with a single height token', () => {
    expect(CSS).toMatch(/^\s*--control-h:\s*32px;/m);
  });

  it('sizes bar fields S < M < L in px, and the touch block leaves widths alone (v246 §A2)', () => {
    const px = (name: string) => Number(CSS.match(new RegExp(`^\\s*${name}:\\s*(\\d+)px;`, 'm'))?.[1]);
    expect(px('--field-s')).toBe(136);
    expect(px('--field-m')).toBe(176);
    expect(px('--field-l')).toBe(240);
    const at = CSS.indexOf('@media (pointer: coarse), (max-width: 1023px)');
    const touch = CSS.slice(at, CSS.indexOf('\n}\n', at));
    expect(touch).toContain('--control-h: 44px');
    expect(touch).not.toContain('--field-');
  });

  /* Inverted again by v253 (spec D1): the OS setting is honoured, but only by
   * the one block in _motion.scss; the token file names it nowhere. */
  it('leaves reduced motion to the one block in _motion.scss', () => {
    expect(CSS).not.toContain('prefers-reduced-motion');
    expect(CSS).not.toContain('data-motion');
    const motion = readFileSync(join(process.cwd(), 'src/styles/_motion.scss'), 'utf8');
    expect(() => reducedMotionBlock(motion)).not.toThrow();
  });

  it('has dropped --space-28', () => {
    expect(CSS).not.toMatch(/^\s*--space-28:/m);
  });

  it('has dropped the old greyscale quality tokens', () => {
    for (const dead of ['--quality-high', '--quality-mid', '--quality-low']) {
      expect(CSS).not.toMatch(new RegExp(`^\\s*${dead}:`, 'm'));
    }
  });

  it('has dropped --chart-7 and --chart-8 (v80 D2: six series)', () => {
    expect(CSS).not.toMatch(/^\s*--chart-7:/m);
    expect(CSS).not.toMatch(/^\s*--chart-8:/m);
  });

  it('keeps the complete six-colour categorical chart palette', () => {
    const chartTokens = [...CSS.matchAll(/^\s*--chart-(\d):\s*#[0-9a-f]{6};/gim)]
      .map((match) => Number(match[1]));
    expect(chartTokens).toEqual([1, 2, 3, 4, 5, 6]);
  });

  it('keeps --transition as an alias so existing call sites still compile', () => {
    expect(CSS).toMatch(/^\s*--transition:/m);
  });

  /* v167 §3 supersedes v54 D2's one-shadow law: two levels, both in tier 3. */
  it('defines the two elevation shadows', () => {
    expect(TIER3).toMatch(/^\s*--panel-shadow:\s*none;/m);
    expect(TIER3).toMatch(/^\s*--shadow-overlay:\s*0 16px 40px rgba\(0, 0, 0, \.55\), 0 2px 8px rgba\(0, 0, 0, \.4\);/m);
    // declared once, in tier 3 -- not left behind in tier 2 as well
    expect([...CSS.matchAll(/^\s*--shadow-overlay:/gm)]).toHaveLength(1);
  });
});

const UI = join(process.cwd(), 'src/app/ui');

describe('control height', () => {
  const formControls = () => ['sb-select', 'sb-text-input', 'sb-checkbox']
    .map((selector) => componentCss('app/ui/form-controls.ts', selector))
    .join('\n');
  const SHEETS: [string, () => string][] = [
    ['form-controls.ts', formControls],
    ['button.ts', () => componentCss('app/ui/button.ts')],
  ];
  for (const [file, css] of SHEETS) {
    it(`${file} sizes its controls from --control-h`, () => {
      expect(css()).toContain('var(--control-h)');
    });
  }

  it('no control hardcodes a vertical padding any more', () => {
    expect(formControls()).not.toMatch(/padding:\s*var\(--space-4\)\s+var\(--space-8\)/);
  });
});

const WORKSPACES = join(process.cwd(), 'src/app/workspaces');

function workspaceSources(): { name: string; source: string }[] {
  const out: { name: string; source: string }[] = [];
  // withFileTypes + isDirectory: v85's workspace-consistency.spec.ts lives
  // directly under workspaces/, not inside a per-workspace subdirectory --
  // a bare readdirSync(dir) here throws ENOTDIR on it.
  for (const dir of readdirSync(WORKSPACES, { withFileTypes: true })) {
    if (!dir.isDirectory()) continue;
    for (const file of readdirSync(join(WORKSPACES, dir.name))) {
      if (!file.endsWith('.ts') || file.endsWith('.spec.ts')) continue;
      const base = file.slice(0, -'.ts'.length);
      // v252: and the .component.scss files the move wrote beside it, so the
      // control-row check still reads the styles once they leave the .ts.
      const own = readdirSync(join(WORKSPACES, dir.name))
        .filter((f) => f.startsWith(`${base}.`) && f.endsWith('.component.scss'))
        .map((f) => readFileSync(join(WORKSPACES, dir.name, f), 'utf8'));
      out.push({
        name: `${dir.name}/${file}`,
        source: [readFileSync(join(WORKSPACES, dir.name, file), 'utf8'), ...own].join('\n'),
      });
    }
  }
  return out;
}

const CONTROLS = /sb-button|sb-select|sb-text-input|sb-checkbox|sb-filter-bar/;

/**
 * Rows that align by hand and are RIGHT to.
 *
 * Exact names, not prefixes: a prefix list would exempt `head-actions` under
 * `head`, and `head-actions` is a genuine control row (it is converted).
 * Every entry below is a row that is not a row of controls, or one whose
 * layout would regress if it were bottom-aligned. Adding a name here is a
 * claim about the row, so it needs a reason on the line.
 */
const NOT_CONTROL_ROWS = new Set([
  // Text and figures. Baseline or centre on running text is correct.
  'head', 'meta', 'cell', 'count', 'figures', 'tags',
  'jobhead', // a chip beside a timestamp
  'split-demo', // v254: the gallery's split-divider specimen -- two text spans around a divider, not a control row
  'icon-set', // v241: the gallery's icon specimens in a wrapping row -- drawings, not controls
  'leg', // v194 B3: a "Leg N of M" label beside its info glyph -- text, not controls
  'guide-bar', // v236: the Guide's phone picker / tablet Contents button -- one control alone in its row, nothing to bottom-align
  'toc-heading', // v236: a text link row in the Guide's contents list, not a control row
  'guide-result', // v236: a two-line text result (title over snippet) in the Guide's search list, not a control row
  // The calendar's month stepper: two buttons with the month LABEL
  // between them. The row sits inside an sb-control-row already; its
  // middle child is running text, and bottom-aligning that text
  // against two buttons is the regression, not the fix.
  'months',
  // v275: the logged-out Credit page's header bar -- the wordmark at the start and one Sign in
  // button at the end, like the shell's top bar. A page header, not a row of controls to align.
  'public-bar',
  // Versions' release-lane row: a component-name label beside a bar-chart
  // strip of absolutely-positioned timeline blocks. It reads as data
  // visualisation, not a row of controls to bottom-align.
  'lane',
  // The Dashboard's two remaining data-card rows (five metric cards, the
  // lifecycle strip) -- rows of DISPLAYED figures, not controls, so
  // sb-control-row's bottom-alignment answer does not apply. Flex here is
  // what lets a card size to its own content (a long label) while still
  // filling the row, and align-items: stretch is what makes every card in
  // the row match its tallest sibling -- both are the point, not a stand-in
  // for sb-control-row. The third, the metric-chip row, is sb-chip-row now
  // (v54 Task 8) -- a component, not a hand-rolled class this gate can see.
  'primary', 'lifecycle',
  // The plan-lifecycle diagram + its legend, centred as one figure beside
  // the paragraph it illustrates -- not a row of controls either.
  'lifecycle-figure',
  'scan', // the scan-duration figures beside their sparkline
  // Risk's heat gauge beside its cap/used/remaining readout (v85 D36) --
  // same category as 'scan' above: a figure and the numbers explaining it,
  // not a row of controls to bottom-align.
  'gauge-budget',
  // Trade Detail's ticker/status title is a semantic heading, not a control
  // lane. It is the one flex row whose children are data and status only.
  'trade-title',
  // v166: the Trade Detail identity row (title, tags, id) is data and status
  // chips, and the Back link is a navigation anchor, not a control lane.
  'identity', 'back',
  // Analytics' win/loss donut beside its avg-win/avg-loss captions (v85
  // D39) -- same category again: a figure and the numbers explaining it.
  'winloss',
  'command-error', // <p role="alert">: message text with a dismiss affordance
  'close-window', // v257: the trades list's "Closed 20 Nov" note with its Remove button -- text beside one dismiss, like command-error
  'triage', // groups the two <label> rows below; owns neither control
  // <label> elements. Converting one to a component host would break the
  // implicit association that makes clicking the text focus the control.
  'level', 'import-file',
  // The killswitch row: a multi-paragraph block beside one button, held by
  // align-items: flex-start and justify-content: space-between, collapsing at
  // 720px rather than the primitive's 640. Bottom-aligning the button against
  // a variable-height paragraph is a regression, not the fix.
  'kill',
  // Users tab: the action group inside a table cell (Reset password, Delete); it wraps on a
  // phone and stays on one line from 640px, which is not a control lane (v207).
  'row-actions',
  // Settings -> Voice notifications (v227). `kind`: a switch beside its ▶ preview, centred so the
  // label and glyph share a line; `voice-controls`: select, slider and Test button top-aligned by
  // label with the button pinned to the bottom; `rate-row`: slider beside its value readout. The
  // layout audit (v227 results) measured these as baseline-clean; bottom-aligning a switch with a
  // hint line is the regression sb-control-row would introduce.
  'kind', 'voice-controls', 'rate-row',
  // Versions timeline legend: a colour swatch beside its wording, no control in it.
  'legend-item',
]);

describe('no workspace hand-rolls a control row', () => {
  it('reads the styles of the workspace files that carry controls', () => {
    const styled = workspaceSources().filter(({ source }) => CONTROLS.test(source) && /display:\s*flex/.test(source));
    expect(styled.length).toBeGreaterThan(15);
  });

  for (const { name, source } of workspaceSources()) {
    if (!CONTROLS.test(source)) continue;

    it(`${name} routes its control rows through sb-control-row`, () => {
      // Every flex rule that also declares an alignment is a row that took a
      // position on the question sb-control-row exists to answer.
      const offenders = [...source.matchAll(/\.([\w-]+)\s*\{[^}]*display:\s*flex[^}]*\}/g)]
        .filter(([rule]) => /align-items:\s*(center|flex-start|stretch)/.test(rule))
        .map(([, className]) => className)
        .filter((className) => !NOT_CONTROL_ROWS.has(className));

      expect(offenders).toEqual([]);
    });
  }
});

/**
 * v277 §1.2: the Trading desk palette (supersedes v195 §1.1's Graphite). Tier 2
 * holds no colour, it references a tier-1 palette entry in styles/_palette.scss.
 * Two assertions per token -- the reference as written (the tier contract) and
 * the value it resolves to (the spec's table) -- so a palette edit that keeps
 * the names but drifts a value fails here as well as in contrast.spec.ts.
 */
describe('v277 §1.2: the Trading desk palette', () => {
  const EXPECTED: [token: string, palette: string, value: string][] = [
    ['--bg', '--desk-950', '#0b0c0e'],
    ['--surface', '--desk-900', '#121417'],
    ['--surface-raised', '--desk-850', '#1a1d21'],
    ['--surface-overlay', '--desk-800', '#1f2328'],
    ['--overlay-dim', '--desk-950-a72', 'rgba(11, 12, 14, 0.72)'],
    ['--scrim-blur', '--desk-950-a45', 'rgba(11, 12, 14, 0.45)'],
    ['--border', '--desk-800', '#1f2328'],
    ['--border-strong', '--desk-700', '#31363e'],
    ['--control-border', '--desk-500', '#656d7a'],
    ['--text', '--desk-100', '#e7e9ec'],
    ['--text-secondary', '--desk-300', '#b4bac3'],
    ['--text-muted', '--desk-400', '#8b939e'],
    ['--text-faint', '--desk-510', '#666e79'],
    ['--accent', '--desk-amber-400', '#eabf3a'],
    ['--accent-fill', '--desk-100', '#e7e9ec'],
    ['--accent-fill-hi', '--white', '#ffffff'],
    ['--on-accent', '--desk-950', '#0b0c0e'],
    ['--pos', '--desk-green-500', '#37b982'],
    ['--neg', '--desk-red-400', '#ee5d5d'],
    ['--warn', '--desk-orange-500', '#fd8706'],
    ['--info', '--violet-400', '#c193ed'],
    ['--pos-soft', '--desk-green-500-a14', 'rgba(55, 185, 130, 0.14)'],
    ['--neg-soft', '--desk-red-400-a10', 'rgba(238, 93, 93, 0.10)'],
    ['--warn-soft', '--desk-orange-500-a14', 'rgba(253, 135, 6, 0.14)'],
    ['--accent-soft', '--desk-amber-400-a14', 'rgba(234, 191, 58, 0.14)'],
    ['--info-soft', '--violet-400-a14', 'rgba(193, 147, 237, 0.14)'],
  ];

  for (const [name, palette, value] of EXPECTED) {
    it(`${name} references ${palette}`, () => {
      expect(CSS).toMatch(new RegExp(`^\\s*${name}:\\s*var\\(${palette}\\);`, 'm'));
    });

    it(`${name} resolves to ${value}`, () => {
      expect(resolveToken(name)).toBe(value);
    });
  }

  it('leaves --quality-4 and the six chart series literal (spec §1 exception)', () => {
    expect(CSS).toMatch(/^\s*--quality-4:\s*#9acd32;/m);
    for (let i = 1; i <= 6; i++) {
      expect(CSS).toMatch(new RegExp(`^\\s*--chart-${i}:\\s*#[0-9a-f]{6};`, 'mi'));
    }
  });

  /* #c97a22 sat OKLab dE 8.0 from the new --warn, and the Discord price pane
   * draws current price (warn) beside the strategy target line (chart-2). */
  it('keeps --chart-2 re-derived off the v195 amber warn', () => {
    expect(resolveToken('--chart-2')).toBe('#bd6c18');
  });

  it('keeps no Arctic Navy palette name in either token file', () => {
    const PALETTE = readFileSync(join(process.cwd(), 'src/styles/_palette.scss'), 'utf8');
    for (const source of [CSS, PALETTE]) {
      expect(source).not.toMatch(/--(?:navy|slate|sky|teal)-\d/);
    }
  });

  it('deletes the Graphite, grey, steel and v195 valence entries: nothing reads them', () => {
    const PALETTE = readFileSync(join(process.cwd(), 'src/styles/_palette.scss'), 'utf8');
    const OLD = /--(?:graphite|grey|steel)-\d|--(?:green|red|amber)-500\b/;
    for (const source of [stripComments(CSS), stripComments(PALETTE)]) expect(source).not.toMatch(OLD);
    for (const { name, source } of allSources()) expect(stripComments(source), name).not.toMatch(OLD);
  });
});

/**
 * v225, v240, v277: Dark blue (Navy) beside Trading desk. One tier-2 block,
 * `:root[data-theme="navy"]`, re-points exactly NAVY_TOKENS -- the ground,
 * ink, accent, control border and P&L tokens -- to the doctena-* palette
 * (spec v240 §1). A warning takes each theme's own orange (v277 §1.2); every
 * other colour is shared, so an info chip or a chart series reads the same in
 * both themes.
 */
describe('v240: the Navy block (doctena night)', () => {
  const NAVY: [token: string, palette: string, value: string][] = [
    ['--bg', '--doctena-950', '#00131f'],
    ['--surface', '--doctena-900', '#001e30'],
    ['--surface-raised', '--doctena-850', '#032a42'],
    ['--surface-overlay', '--doctena-800', '#073652'],
    ['--overlay-dim', '--doctena-950-a72', 'rgba(0, 19, 31, 0.72)'],
    ['--scrim-blur', '--doctena-950-a45', 'rgba(0, 19, 31, 0.45)'],
    ['--border', '--doctena-750', '#0d3d59'],
    ['--border-strong', '--doctena-700', '#1d5373'],
    ['--text', '--doctena-50', '#fafdff'],
    ['--text-secondary', '--doctena-200', '#c8e1ef'],
    ['--text-muted', '--doctena-300', '#8fb3c8'],
    ['--text-faint', '--doctena-500', '#6e94a8'],
    ['--accent', '--doctena-sky-400', '#5aa9d6'],
    ['--accent-fill', '--doctena-blue-600', '#0072b0'],
    ['--accent-fill-hi', '--doctena-blue-700', '#005b8c'],
    ['--accent-soft', '--doctena-blue-500-a24', 'rgba(50, 142, 192, 0.24)'],
    ['--on-accent', '--white', '#ffffff'],
    ['--control-border', '--doctena-blue-550', '#2283c2'],
    ['--pos', '--doctena-mint-400', '#53ceb5'],
    ['--neg', '--doctena-coral-400', '#f07a7a'],
    ['--pos-soft', '--doctena-mint-400-a14', 'rgba(83, 206, 181, 0.14)'],
    ['--neg-soft', '--doctena-coral-400-a14', 'rgba(240, 122, 122, 0.14)'],
    ['--warn', '--doctena-orange-400', '#fe9d4a'],
    ['--warn-soft', '--doctena-orange-400-a14', 'rgba(254, 157, 74, 0.14)'],
  ];
  /* Shared by both themes. --quality-3 is absent on purpose: it is
   * var(--text-secondary), so it follows the ink. */
  const SHARED = [
    '--info', '--info-soft', '--quality-4',
    '--chart-1', '--chart-2', '--chart-3', '--chart-4', '--chart-5', '--chart-6',
    '--scrim-soft', '--shadow-overlay',
  ];
  /* var() of a re-pointed token, so they follow it into Navy untouched. */
  const FOLLOWERS: [token: string, source: string][] = [
    ['--quality-2', '--warn'],
    ['--quality-1', '--neg'], ['--quality-5', '--pos'],
    ['--flash-up-text', '--pos'], ['--flash-down-text', '--neg'],
    ['--btn-fill', '--accent-fill'], ['--btn-fill-hover', '--accent-fill-hi'],
    ['--scrim', '--overlay-dim'],
  ];
  const NAVY_OPEN = /^:root\[data-theme="navy"\] \{/m;
  const block = CSS.slice(CSS.search(NAVY_OPEN)).match(/\{([^}]*)\}/)?.[1] ?? '';
  const PALETTE = readFileSync(join(process.cwd(), 'src/styles/_palette.scss'), 'utf8');

  it('declares one Navy block, after the tier-2 ground and before the tier-3 banner', () => {
    expect(NAVY_SELECTOR).toBe(':root[data-theme="navy"]');
    expect(stripComments(CSS).match(/:root\[data-theme="navy"\]/g)).toHaveLength(1);
    const at = CSS.search(NAVY_OPEN);
    expect(at).toBeGreaterThan(CSS.search(/^\s*--text-faint:\s*var\(--desk-510\);/m));
    expect(at).toBeLessThan(CSS.indexOf(TIER3_BANNER));
  });

  it('re-points exactly NAVY_TOKENS, in that order, and every one of them', () => {
    expect([...NAVY_TOKENS]).toEqual(NAVY.map(([name]) => name));
    expect(Object.keys(navyRepoints())).toEqual([...NAVY_TOKENS]);
  });

  for (const [name, palette, value] of NAVY) {
    it(`${name} re-points to ${palette}, which is ${value}`, () => {
      expect(navyRepoints()[name]).toBe(`var(${palette})`);
      expect(resolveToken(palette)).toBe(value);
      expect(resolveTokenIn('navy', name)).toBe(value);
    });

    it(`${name} stays Trading desk outside the Navy block`, () => {
      expect(resolveTokenIn('desk', name)).toBe(resolveToken(name));
      expect(resolveToken(name)).not.toBe(value);
    });
  }

  it('holds var() references only, never a literal', () => {
    expect(block).not.toBe('');
    expect(stripComments(block)).not.toMatch(/#[0-9a-f]{3,8}\b|\b(?:rgba?|hsla?)\(/i);
  });

  it.each(SHARED)('%s resolves the same in both themes', (name) => {
    expect(resolveTokenIn('navy', name)).toBe(resolveToken(name));
  });

  it.each(FOLLOWERS)('%s follows %s into Navy', (name, source) => {
    expect(resolveTokenIn('navy', name)).toBe(resolveTokenIn('navy', source));
  });

  it('gives Trading desk a control border of its own, not the hairline (v277 §1.2)', () => {
    expect(CSS).toMatch(/^\s*--control-border:\s*var\(--desk-500\);/m);
    expect(resolveToken('--control-border')).not.toBe(resolveToken('--border-strong'));
  });

  it('carries tier-3 tokens built on the ground over to Navy', () => {
    expect(resolveTokenIn('navy', '--panel-bg')).toBe('#001e30');
  });

  it('deletes the v225 midnight and frost ramps: nothing reads them', () => {
    expect(PALETTE).toMatch(/^\s*--doctena-950:\s*#00131f;/m);
    for (const source of [stripComments(CSS), stripComments(PALETTE)]) {
      expect(source).not.toMatch(/--(?:midnight|frost)-\d/);
    }
    for (const { name, source } of allSources()) {
      expect(stripComments(source), name).not.toMatch(/--(?:midnight|frost)-\d/);
    }
  });

  it('keeps the Arctic Navy guard clean of the new palette names', () => {
    for (const source of [CSS, PALETTE, block]) {
      expect(source).not.toMatch(/--(?:navy|slate|sky|teal)-\d/);
    }
  });

  it('states the Navy rule in the _tokens.scss header', () => {
    const header = CSS.slice(0, CSS.indexOf(':root {'));
    expect(header).toMatch(/ground and ink/i);
    expect(header).toContain('data-theme');
    expect(header).toContain('v225');
    expect(header).toContain('v240');
    expect(header).toContain('data-theme="desk"');
    expect(header).toMatch(/v277 makes Trading desk the default look/);
    expect(header).not.toMatch(/"graphite"|Navy the default/);
    expect(header).toContain('--control-border');
    expect(header).toMatch(/twenty-four tokens/i);
    expect(header).toContain('--scrim-blur');
    expect(header).toMatch(/no light theme/i);
  });
});

describe('v80 D3: type, shape and touch', () => {
  it('sets the headline figure to 22px', () => {
    expect(CSS).toMatch(/^\s*--text-metric:\s*calc\(22px \* var\(--text-scale\)\);/m);
  });

  it('offers a hero size above the primary metric size', () => {
    const style = getComputedStyle(document.documentElement);
    expect(style.getPropertyValue('--text-hero').trim()).not.toBe('');
    // Same calc(px * var(--text-scale)) shape as every other size token, so
    // the zoom control reaches it too. Asserted on the source: the jsdom
    // document carries flattened literals (spec v167, Amendment 1), where
    // var(--text-scale) has already been replaced by its value.
    expect(CSS).toMatch(/^\s*--text-hero:\s*calc\(38px \* var\(--text-scale\)\);/m);
  });

  /* v167 §3 supersedes v80 D3's single 2px: four targets, all in tier 3,
   * and the two old tokens are gone so no unclassified corner survives.
   * v277 §1.4 flattens them: 3px panels, nested panels, controls and chips,
   * 2px cells; --pill-radius stays for switches, bars and status dots. */
  it('defines the four radius targets', () => {
    expect(TIER3).toMatch(/^\s*--panel-radius:\s*3px;/m);
    expect(TIER3).toMatch(/^\s*--panel-inner-radius:\s*3px;/m);
    expect(TIER3).toMatch(/^\s*--pill-radius:\s*999px;/m);
    expect(TIER3).toMatch(/^\s*--chip-radius:\s*3px;/m);
    expect(TIER3).toMatch(/^\s*--radius-sm:\s*2px;/m);
    expect(CSS).not.toMatch(/^\s*--radius(?:-chip)?:/m);
  });

  it('resolves a chip, a panel and a nested panel to 3px, a cell to 2px, and keeps the pill (v277 §1.4)', () => {
    expect(resolveToken('--chip-radius')).toBe('3px');
    expect(resolveToken('--panel-radius')).toBe('3px');
    expect(resolveToken('--panel-inner-radius')).toBe('3px');
    expect(resolveToken('--radius-sm')).toBe('2px');
    expect(resolveToken('--pill-radius')).toBe('999px');
  });

  it('has retired --control-radius (v252 §2.1)', () => {
    expect(CSS.replace(/\/\*[\s\S]*?\*\//g, '')).not.toMatch(/--control-radius/);
    expect(() => resolveToken('--control-radius')).toThrow();
  });

  /* v277 §1.4: the one row height is the dense 34px on desktop; the touch block and the comfortable density raise it to 44px. */
  it('defines one row height and one form-control text size', () => {
    expect(CSS).toMatch(/^\s*--row-h:\s*34px;/m);
    expect(CSS).toMatch(/^\s*--text-control:\s*calc\(14px \* var\(--text-scale\)\);/m);
  });

  it('grows controls, rows, control text and the hit area on phone and tablet (v179 §3.4)', () => {
    const block = CSS.match(/@media \(pointer: coarse\), \(max-width: 1023px\)\s*\{([\s\S]*?)\n\}/);
    expect(block).not.toBeNull();
    expect(block![1]).toMatch(/--control-h:\s*44px;/);
    expect(block![1]).toMatch(/--row-h:\s*44px;/);
    expect(block![1]).toMatch(/--text-control:\s*calc\(16px \* var\(--text-scale\)\);/);
    expect(block![1]).toMatch(/--hit-min:\s*44px;/);
  });
});

/**
 * v167 §3: the component tokens. Values are asserted as DECLARED (whitespace
 * collapsed), because tier 3 is the contract components read; one resolved
 * case proves the gradient reaches the Trading desk fill through tier 2.
 */
describe('v167 §3: the tier-3 component tokens', () => {
  const declared = (name: string) =>
    TIER3.match(new RegExp(`^\\s*${name}:\\s*([^;]+);`, 'm'))?.[1].replace(/\s+/g, ' ').trim();

  const VALUES: Record<string, string> = {
    '--panel-radius': '3px',
    '--pill-radius': '999px',
    '--chip-radius': '3px',
    '--radius-sm': '2px',
    '--panel-bg': 'var(--surface)',
    '--panel-border': '1px solid var(--border)',
    '--panel-shadow': 'none',
    '--panel-inner-bg': 'var(--surface-raised)',
    '--panel-inner-radius': '3px',
    '--shadow-overlay': '0 16px 40px rgba(0, 0, 0, .55), 0 2px 8px rgba(0, 0, 0, .4)',
    '--btn-fill': 'var(--accent-fill)',
    '--btn-fill-hover': 'var(--accent-fill-hi)',
    '--scrim-soft': 'rgb(0 0 0 / 0.5)',
  };

  it('sits in one :root block after every other block, under its banner, with nothing after it', () => {
    expect(TIER3).not.toBe('');
    const code = TIER3.replace(/\/\*[\s\S]*?\*\//g, '');
    expect(code).not.toMatch(/@media/);
    expect(code.match(/:root\s*\{/g)).toHaveLength(1);
    expect(code).toMatch(/\n\}\s*$/);
  });

  it('rounds a panel 3px at every width: one --panel-radius, no width override (v277 §1.4)', () => {
    expect(CSS.match(/^\s*--panel-radius:/gm)).toHaveLength(1);
    expect(resolveToken('--panel-radius')).toBe('3px');
  });

  for (const [name, value] of Object.entries(VALUES)) {
    it(`${name} is ${value}`, () => {
      expect(declared(name)).toBe(value);
    });
  }

  /* v277 §1.2: the primary button is one flat light fill under dark ink. */
  it('resolves the flat button fill to the Trading desk light fill and its white hover', () => {
    expect(resolveToken('--btn-fill')).toBe('#e7e9ec');
    expect(resolveToken('--btn-fill-hover')).toBe('#ffffff');
  });

  /* A gradient is an image: as background-color it is invalid and the
   * declaration is dropped silently, leaving the element transparent. */
  it('never paints a gradient token as background-color (styles.scss and ui/)', () => {
    const GRADIENT_AS_COLOUR = /background-color:\s*var\(--(?:panel-bg|btn-fill|btn-fill-hover)\)/;
    const files = [
      join(process.cwd(), 'src/styles.scss'),
      ...readdirSync(UI)
        .filter((file) => /\.(ts|scss)$/.test(file) && !file.endsWith('.spec.ts'))
        .map((file) => join(UI, file)),
    ];
    expect(files.length).toBeGreaterThan(72); // 80% of 90 on 2026-12-01
    const offenders = files.filter((file) => GRADIENT_AS_COLOUR.test(readFileSync(file, 'utf8')));
    expect(offenders).toEqual([]);
  });
});

/**
 * v168 §1, v253 §1: the duration tokens. v168 multiplied every one by
 * --motion-scale so the in-app Off mode could zero them; v253 removed the
 * mode (the OS setting is honoured by one block in _motion.scss, which
 * changes what animates, not how long), so every duration is a plain value
 * and --motion-scale is gone. --dur-draw stays in tier 3
 * (amendment 9: dump_tokens.py reads every top-level :root).
 */
describe('v168 §1, v253 §1: motion tokens', () => {
  const declared = (source: string, name: string) =>
    source.match(new RegExp(`^\\s*${name}:\\s*([^;]+);`, 'm'))?.[1].replace(/\s+/g, ' ').trim();

  const DURATIONS: Record<string, string> = {
    '--dur-instant': '90ms',
    '--dur-ui': '120ms',
    '--dur-base': '160ms',
    '--dur-slow': '260ms',
    '--dur-draw': '700ms',
    '--dur-flash': '900ms',
    '--dur-overlay': '200ms',
    '--dur-hold': '1200ms',
  };

  it('declares every duration once, as a plain value', () => {
    for (const [name, ms] of Object.entries(DURATIONS)) {
      expect(declared(CSS, name), name).toBe(ms);
      expect([...CSS.matchAll(new RegExp(`^\\s*${name}:`, 'gm'))], name).toHaveLength(1);
    }
  });

  it('deletes --motion-scale: declared nowhere, read nowhere', () => {
    expect(CSS).not.toMatch(/^\s*--motion-scale:/m);
    const readers = [...allSources(), ...allStyleSources()]
      .filter(({ source }) => stripComments(source).includes('--motion-scale'))
      .map(({ name }) => name);
    expect([...new Set(readers)]).toEqual([]);
  });

  it('deletes --dur-count with count-up: declared nowhere, read nowhere (v277 §2.6)', () => {
    expect(CSS).not.toMatch(/^\s*--dur-count:/m);
    const readers = [...allSources(), ...allStyleSources()]
      .filter(({ source }) => stripComments(source).includes('--dur-count'))
      .map(({ name }) => name);
    expect([...new Set(readers)]).toEqual([]);
  });

  it.each(['--dur-enter', '--stagger'])('deletes %s with the page enter: declared nowhere, read nowhere (v277 §2.6)', (name) => {
    expect(CSS).not.toMatch(new RegExp(`^\\s*${name}:`, 'm'));
    const readers = [...allSources(), ...allStyleSources()]
      .filter(({ source }) => stripComments(source).includes(name))
      .map(({ name: file }) => file);
    expect([...new Set(readers)]).toEqual([]);
  });

  it('reaches jsdom as plain values, and the scale not at all', () => {
    expect(resolveToken('--dur-base')).toBe('160ms');
    expect(() => resolveToken('--motion-scale')).toThrow(/not a token/);
  });

  it('has no --dur-glow: the halo it timed is gone (v277 §2.6)', () => {
    expect(() => resolveToken('--dur-glow')).toThrow(/not a token/);
    expect(readFileSync(join(process.cwd(), 'src/styles/_tokens.scss'), 'utf8')).not.toContain('--dur-glow');
  });

  it('puts every new v168 token inside the tier-3 block', () => {
    const NEW = ['--dur-draw', '--flash-up-text', '--flash-down-text'];
    for (const name of NEW) {
      expect(TIER3, name).toMatch(new RegExp(`^\\s*${name}:`, 'm'));
      expect([...CSS.matchAll(new RegExp(`^\\s*${name}:`, 'gm'))], name).toHaveLength(1);
    }
  });

  it('keeps --ease-out and deletes --ease-spring: declared nowhere, read nowhere (v277 §2.6)', () => {
    expect(declared(CSS, '--ease-out')).toBe('cubic-bezier(0.2, 0.8, 0.3, 1)');
    expect(CSS).not.toMatch(/^\s*--ease-spring:/m);
    const readers = [...allSources(), ...allStyleSources()]
      .filter(({ source }) => stripComments(source).includes('--ease-spring'))
      .map(({ name }) => name);
    expect([...new Set(readers)]).toEqual([]);
  });

  it('times §2.6 in tier 3: flash 900ms, overlays 200ms, chart draw 700ms, hold 1200ms (v277, correction 7)', () => {
    const SECTION_2_6: Record<string, string> = {
      '--dur-flash': '900ms', '--dur-overlay': '200ms', '--dur-draw': '700ms', '--dur-hold': '1200ms',
    };
    for (const [name, ms] of Object.entries(SECTION_2_6)) expect(declared(TIER3, name), name).toBe(ms);
  });

  it('gives the flash text its spec values', () => {
    expect(declared(TIER3, '--flash-up-text')).toBe('var(--pos)');
    expect(declared(TIER3, '--flash-down-text')).toBe('var(--neg)');
  });
});

/**
 * v277 §1.3 (after v179 §6b.6 and v195 §1.3): the scale at 100% is micro and
 * chip 12.5, table 13.5, body and control 14, subhead 15, title 20, metric 22
 * and hero 38. Micro, chip and table carry a 12.5px floor inside the token,
 * so the 90% step (shell.ts ZOOM_CHOICES) cannot push them below it;
 * type-gates.spec.ts holds every size token, in every block, at every step.
 */
describe('v277 §1.3: the type scale', () => {
  const SCALE: [name: string, value: string, resolved: string][] = [
    ['--text-micro', 'max(12.5px, calc(12.5px * var(--text-scale)))', 'max(12.5px, calc(12.5px * 1))'],
    ['--text-chip', 'max(12.5px, calc(12.5px * var(--text-scale)))', 'max(12.5px, calc(12.5px * 1))'],
    ['--text-table', 'max(12.5px, calc(13.5px * var(--text-scale)))', 'max(12.5px, calc(13.5px * 1))'],
    ['--text-body', 'calc(14px * var(--text-scale))', 'calc(14px * 1)'],
    ['--text-control', 'calc(14px * var(--text-scale))', 'calc(14px * 1)'],
    ['--text-subhead', 'calc(15px * var(--text-scale))', 'calc(15px * 1)'],
    ['--text-title', 'calc(20px * var(--text-scale))', 'calc(20px * 1)'],
    ['--text-metric', 'calc(22px * var(--text-scale))', 'calc(22px * 1)'],
    ['--text-hero', 'calc(38px * var(--text-scale))', 'calc(38px * 1)'],
  ];
  /** The first declaration of `name`: the bare :root comes before every override block. */
  const first = (name: string) => CSS.match(new RegExp(`^\\s*${name}:\\s*([^;]+);`, 'm'))?.[1].trim();

  it.each(SCALE)('declares %s as %s in the bare :root', (name, value) => {
    expect(first(name)).toBe(value);
  });

  it.each(SCALE)('reaches jsdom through the regenerated fixture: %s', (name, _value, resolved) => {
    expect(resolveToken(name)).toBe(resolved);
  });

  it('floors micro, chip and table only, in :root and in the comfortable override', () => {
    const floored = [...CSS.matchAll(/^\s*(--text-[a-z]+):\s*max\(12\.5px,/gm)].map((m) => m[1]);
    expect(floored).toEqual(['--text-micro', '--text-chip', '--text-table', '--text-table']);
  });

  it('keeps 14px table text in the comfortable density, floored like the rest', () => {
    expect(CSS).toMatch(/html\[data-density=comfortable\]\s*\{[^}]*--text-table:\s*max\(12\.5px, calc\(14px \* var\(--text-scale\)\)\);/);
  });
});

/** v179 §3.3: every numeric value uses one face, named once. v277 §1.3: that
 *  face is SB Desk Mono, through --font-mono; words are set in SB Desk Sans. */
describe('v179: one numeric face', () => {
  it('declares --font-num through --font-mono, which is SB Desk Mono, not the words face', () => {
    expect(CSS).toMatch(/^\s*--font-num:\s*var\(--font-mono\);/m);
    expect(resolveToken('--font-num')).toBe(resolveToken('--font-mono'));
    expect(resolveToken('--font-mono')).toMatch(/^"SB Desk Mono", /);
    expect(resolveToken('--font-mono')).not.toBe(resolveToken('--font-sans'));
  });
});

/**
 * v186 D4: one face for DISPLAY figures, named by role beside --font-num.
 * Tier 2 (a system role), so it sits in the first :root block, before the
 * tier-3 banner. --font-num stays mono: columns still align.
 */
describe('v186: the display-figure tokens', () => {
  const TIER2 = TIER3 ? CSS.slice(0, CSS.indexOf(TIER3_BANNER)) : CSS;
  const FIGURE: Record<string, string> = {
    '--font-figure': 'var(--font-mono)',
    '--figure-weight': '600',
    '--figure-tracking': '-0.02em',
  };
  const declaredIn = (source: string, name: string) =>
    source.match(new RegExp(`^\\s*${name}:\\s*([^;]+);`, 'm'))?.[1].trim();
  const at = (name: string) => CSS.search(new RegExp(`^\\s*${name}:`, 'm'));

  it('declares the figure face, weight and tracking in tier 2', () => {
    for (const [name, value] of Object.entries(FIGURE)) {
      expect(declaredIn(TIER2, name), name).toBe(value);
    }
  });

  it('declares each exactly once, never in tier 3', () => {
    for (const name of Object.keys(FIGURE)) {
      expect([...CSS.matchAll(new RegExp(`^\\s*${name}:`, 'gm'))], name).toHaveLength(1);
      expect(declaredIn(TIER3, name), name).toBeUndefined();
    }
  });

  it('places them straight after --font-num, in order', () => {
    expect(at('--font-num')).toBeGreaterThan(-1);
    expect(at('--font-num')).toBeLessThan(at('--font-figure'));
    expect(at('--font-figure')).toBeLessThan(at('--figure-weight'));
    expect(at('--figure-weight')).toBeLessThan(at('--figure-tracking'));
  });

  it('leaves --font-num on the mono family', () => {
    expect(CSS).toMatch(/^\s*--font-num:\s*var\(--font-mono\);/m);
  });

  it('reaches jsdom through the regenerated fixture', () => {
    expect(resolveToken('--font-figure')).toBe(resolveToken('--font-mono'));
    expect(resolveToken('--figure-weight')).toBe('600');
    expect(resolveToken('--figure-tracking')).toBe('-0.02em');
  });
});

/**
 * v195 §1.2: decoration removed. The four tokens only decoration read are
 * gone from _tokens.scss and from every reader (components, styles.scss,
 * _motion.scss), and a UI transition is one 120ms step, read through the
 * --transition alias every existing call site already uses.
 */
describe('v195 §1.2: decoration tokens deleted, 120ms transitions', () => {
  const MOTION_CSS = readFileSync(join(process.cwd(), 'src/styles/_motion.scss'), 'utf8');
  const DELETED = ['--glow-ambient', '--glow-accent', '--panel-shadow-lift'];

  it.each(DELETED)('declares no %s', (name) => {
    expect(CSS).not.toMatch(new RegExp(`^\\s*${name}:`, 'm'));
  });

  it.each(DELETED)('leaves no reader or setter of %s', (name) => {
    const holders = [
      ...allSources(),
      { name: 'styles/_motion.scss', source: MOTION_CSS },
      { name: 'styles/_tokens.scss', source: CSS },
    ]
      .filter(({ source }) => stripComments(source).includes(name))
      .map(({ name: file }) => file);
    expect(holders).toEqual([]);
  });

  it('times every UI transition at 120ms through --transition', () => {
    expect(CSS).toMatch(/^\s*--dur-ui:\s*120ms;/m);
    expect(CSS).toMatch(/^\s*--transition:\s*var\(--dur-ui\) var\(--ease-out\);/m);
    expect(resolveToken('--dur-ui')).toBe('120ms');
  });
});

/**
 * v195 §1.4 (corrections 11, 15), v277 §1.4: row density. Dense is the :root default,
 * so the fixture and a cold load are dense. Comfortable lives in one block,
 * gated to a desktop-width window with a fine pointer, outside every :root
 * (the resolver reads only top-level :root) and before tier 3 (no @media
 * there). The touch block wins below 1024px and under a coarse pointer at
 * any width. The body step never moves, so order figures stay >= 14px.
 */
describe('v195 §1.4: row density', () => {
  const declared = (source: string, name: string) =>
    source.match(new RegExp(`^\\s*${name}:\\s*([^;]+);`, 'm'))?.[1].replace(/\s+/g, ' ').trim();
  const DENSITY_MEDIA = '@media (min-width: 1024px) and (pointer: fine)';
  const comfortable = () =>
    CSS.match(/@media \(min-width: 1024px\) and \(pointer: fine\)\s*\{\s*html\[data-density=comfortable\]\s*\{([^}]*)\}\s*\}/)?.[1] ?? '';
  const touch = () => CSS.match(/@media \(pointer: coarse\), \(max-width: 1023px\)\s*\{([\s\S]*?)\n\}/)?.[1] ?? '';

  it('defaults to dense in :root: 34px rows, 6x8px cells, 14px panel padding, 12px section gap (v277 §1.4)', () => {
    expect(declared(CSS, '--row-h')).toBe('34px');
    expect(declared(CSS, '--cell-pad-y')).toBe('var(--space-6)');
    expect(declared(CSS, '--cell-pad-x')).toBe('var(--space-8)');
    expect(declared(CSS, '--panel-pad')).toBe('var(--space-14)');
    expect(declared(CSS, '--section-gap')).toBe('var(--space-12)');
    expect(resolveToken('--row-h')).toBe('34px');
    expect(resolveToken('--cell-pad-y')).toBe('6px');
    expect(resolveToken('--cell-pad-x')).toBe('8px');
    expect(resolveToken('--panel-pad')).toBe('14px');
    expect(resolveToken('--section-gap')).toBe('12px');
  });

  it('switches to comfortable only on a desktop-width window with a fine pointer', () => {
    const body = comfortable();
    expect(body).not.toBe('');
    const EXPECTED: Record<string, string> = {
      '--row-h': '44px',
      '--cell-pad-y': 'var(--space-12)',
      '--cell-pad-x': 'var(--space-16)',
      '--panel-pad': 'var(--space-20)',
      '--text-table': 'max(12.5px, calc(14px * var(--text-scale)))',
    };
    for (const [name, value] of Object.entries(EXPECTED)) expect(declared(body, name), name).toBe(value);
  });

  it('names data-density in that one block only', () => {
    const code = CSS.replace(/\/\*[\s\S]*?\*\//g, '');
    expect(code.match(/data-density/g)).toHaveLength(1);
    expect(code.split(DENSITY_MEDIA)).toHaveLength(2);
  });

  it('keeps the override outside every :root and before tier 3, so the fixture holds dense', () => {
    const at = CSS.indexOf(DENSITY_MEDIA);
    expect(at).toBeGreaterThan(-1);
    expect(at).toBeLessThan(CSS.indexOf(TIER3_BANNER));
    expect(comfortable()).not.toContain(':root');
  });

  it('lets the touch block win below 1024px and under a coarse pointer at any width', () => {
    const body = touch();
    expect(declared(body, '--row-h')).toBe('44px');
    expect(declared(body, '--control-h')).toBe('44px');
    expect(declared(body, '--hit-min')).toBe('44px');
    expect(declared(body, '--cell-pad-y')).toBe('var(--space-10)');
    expect(declared(body, '--cell-pad-x')).toBe('var(--space-10)');
    expect(declared(body, '--panel-pad')).toBeUndefined();
    expect(declared(body, '--section-gap')).toBeUndefined();
  });

  it('declares --section-gap once: 12px at every width, and phone moves only the panel padding (v277 §1.4)', () => {
    expect(CSS.match(/^\s*--section-gap:/gm)).toHaveLength(1);
    const phone = CSS.match(/@media \(max-width: 639px\)\s*\{\s*:root\s*\{([^}]*)\}/)?.[1] ?? '';
    expect(declared(phone, '--panel-pad')).toBe('var(--space-12)');
    expect([...phone.matchAll(/^\s*(--[a-z-]+):/gm)].map((m) => m[1])).toEqual(['--panel-pad']);
  });

  it('never moves the body step, so order figures stay at 14px or larger in both densities', () => {
    expect(declared(CSS, '--text-body')).toBe('calc(14px * var(--text-scale))');
    expect(comfortable()).not.toContain('--text-body');
    expect(touch()).not.toContain('--text-body');
    expect(declared(CSS, '--text-table')).toBe('max(12.5px, calc(13.5px * var(--text-scale)))');
  });
});
