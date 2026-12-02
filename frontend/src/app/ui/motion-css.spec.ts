import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

import { compileScssFile } from './testing/compile-scss';
import { reducedMotionBlock } from './testing/style-rules';

/**
 * styles/_motion.scss (spec v168 §1-§3), asserted as SOURCE TEXT. jsdom sees
 * flattened tokens and no @media (v167), so a computed-style read would
 * prove nothing; behaviour is asserted elsewhere through classes, attributes
 * and the MotionStarts log. Read with readFileSync from process.cwd(), never
 * `?raw` (tokens.spec.ts records why).
 */
const read = (path: string) => readFileSync(join(process.cwd(), path), 'utf8');
const uncomment = (css: string) => css.replace(/\/\*[\s\S]*?\*\//g, '');
const MOTION = uncomment(read('src/styles/_motion.scss'));
const STYLES = uncomment(read('src/styles.scss'));

/** The body of the block whose `{` is the first one at or after `from`, braces matched. */
function bodyAt(css: string, from: number): string {
  const open = css.indexOf('{', from);
  let depth = 0;
  for (let i = open; i < css.length; i++) {
    if (css[i] === '{') depth++;
    if (css[i] === '}' && --depth === 0) return css.slice(open + 1, i);
  }
  return css.slice(open + 1);
}

/** The bodies of every block opened by `header` (e.g. one media query), joined. */
function blocksOf(css: string, header: string): string {
  const found: string[] = [];
  for (let at = css.indexOf(header); at !== -1; at = css.indexOf(header, at + header.length)) {
    found.push(bodyAt(css, at));
  }
  return found.join('\n');
}

/** Every innermost rule, selector and body whitespace-collapsed. */
function rules(css: string): { selector: string; body: string }[] {
  return [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map(([, selector, body]) => ({
    selector: selector.replace(/\s+/g, ' ').trim(),
    body: body.replace(/\s+/g, ' ').trim(),
  }));
}

/** A selector list split on its top-level commas, not those inside `:is(…)`. */
function splitList(list: string): string[] {
  const parts: string[] = [];
  let depth = 0;
  let start = 0;
  for (let i = 0; i < list.length; i++) {
    if (list[i] === '(') depth++;
    if (list[i] === ')') depth--;
    if (list[i] === ',' && depth === 0) {
      parts.push(list.slice(start, i).trim());
      start = i + 1;
    }
  }
  parts.push(list.slice(start).trim());
  return parts;
}

/** The bodies of the rules whose selector list contains `selector` verbatim. */
function bodiesFor(css: string, selector: string): string[] {
  return rules(css)
    .filter(({ selector: list }) => splitList(list).includes(selector))
    .map(({ body }) => body);
}

/** Every `@keyframes name { … }`, in source order. */
function keyframeList(css: string): [string, string][] {
  return [...css.matchAll(/@keyframes\s+([\w-]+)\s*\{/g)].map((match) => [
    match[1],
    bodyAt(css, match.index!).replace(/\s+/g, ' ').trim(),
  ]);
}

const KEYFRAMES = [
  // moved (v168 §2, amendment 7)
  'sb-pulse-dim', 'sb-pulse-blink', 'sb-spin', 'sb-route-spin', 'sb-scan-sweep',
  'sb-scan-strip-in', 'sb-flash-up', 'sb-flash-down', 'sb-row-blink', 'sb-tape-slide',
  // new (v168 §3), less the route entrance and the ambient drift (v195 §1.2)
  'sb-fade-in', 'sb-pop-in', 'sb-drawer-in', 'sb-drawer-out', 'sb-sheet-in', 'sb-sheet-out',
  'sb-fade-out', 'sb-ping', 'sb-draw-inset', 'sb-draw-circle', 'sb-halo-blink',
  // new (v186 D5): the skeleton's quiet pulse replaced sb-shimmer
  'sb-skeleton-pulse',
];
const NEW_KEYFRAMES = KEYFRAMES.slice(KEYFRAMES.indexOf('sb-fade-in'));
const COMPOSITOR = new Set(['transform', 'opacity', 'filter', 'clip-path', 'background-position']);
/** The dialog, sheet and chart reveals: the only entrances v195 keeps. */
const ENTRANCES = ['.sb-pop-in', '.sb-drawer-in', '.sb-sheet-in', '.sb-draw-in', '.sb-draw-in-radial'];
const NEW_CLASSES = [...ENTRANCES, '.sb-drawer-out', '.sb-fade-out'];

describe('styles/_motion.scss: the one motion home (v168 §2)', () => {
  it('is used by styles.scss right after _tokens.scss, every partial in tier order', () => {
    const uses = [...STYLES.matchAll(/@use\s+'([^']+)';/g)].map(([, path]) => path);
    expect(uses).toEqual(['styles/fonts', 'styles/palette', 'styles/tokens', 'styles/motion']);
    expect(STYLES).not.toMatch(/@import\b/);
  });

  it('defines every keyframe exactly once, and no others', () => {
    const names = keyframeList(MOTION).map(([name]) => name);
    expect([...names].sort()).toEqual([...KEYFRAMES].sort());
  });

  it('took the flash out of styles.scss', () => {
    expect(STYLES).not.toMatch(/@keyframes/);
    expect(STYLES).not.toMatch(/\.flash-(up|down)\s*\{/);
  });

  it('merges the pulse copies by shape, each shape unchanged (amendment 7)', () => {
    /* Four copies in three shapes before v168. The skeleton's soft pulse
     * (.45) became the shimmer in MO9, so two shapes remain. */
    const body = Object.fromEntries(keyframeList(MOTION));
    expect(body['sb-pulse-soft']).toBeUndefined();
    expect(body['sb-pulse-dim']).toBe('50% { opacity: 0.35; }');
    expect(body['sb-pulse-blink']).toBe('0%, 100% { opacity: 1; } 50% { opacity: 0.25; }');
    expect(body['sb-spin']).toBe('to { transform: rotate(360deg); }');
  });

  it('zeroes the scale only under Off', () => {
    const scaled = rules(MOTION).filter(({ body }) => body.includes('--motion-scale:'));
    expect(scaled).toEqual([{ selector: '[data-motion=off]', body: '--motion-scale: 0;' }]);
  });

  it('animates only compositor-friendly properties in the new keyframes', () => {
    const body = Object.fromEntries(keyframeList(MOTION));
    for (const name of NEW_KEYFRAMES) {
      const properties = [...body[name].matchAll(/([\w-]+)\s*:/g)].map(([, property]) => property);
      expect(properties.length, name).toBeGreaterThan(0);
      expect(properties.filter((property) => !COMPOSITOR.has(property)), name).toEqual([]);
    }
  });

  it('refines the cell flash: 1.1s, tint plus the tier-3 text colour (#8)', () => {
    const body = Object.fromEntries(keyframeList(MOTION));
    expect(bodiesFor(MOTION, '.flash-up')).toEqual(['animation: sb-flash-up calc(1100ms * var(--motion-scale)) var(--ease-out);']);
    expect(bodiesFor(MOTION, '.flash-down')).toEqual(['animation: sb-flash-down calc(1100ms * var(--motion-scale)) var(--ease-out);']);
    expect(body['sb-flash-up']).toBe('from { background: var(--pos-soft); color: var(--flash-up-text); } to { background: transparent; }');
    expect(body['sb-flash-down']).toBe('from { background: var(--neg-soft); color: var(--flash-down-text); } to { background: transparent; }');
  });
});

describe('the motion classes (v168 §3)', () => {
  it('holds every entrance at its first frame with fill-mode backwards', () => {
    for (const cls of ENTRANCES) {
      const animations = bodiesFor(MOTION, cls).filter((body) => body.includes('animation:'));
      expect(animations.length, cls).toBeGreaterThan(0);
      for (const body of animations) expect(body, cls).toMatch(/animation: [^;]*\bbackwards;/);
    }
  });

  it('holds every exit at its last frame', () => {
    expect(bodiesFor(MOTION, '.sb-drawer-out')[0]).toMatch(/animation: sb-drawer-out [^;]*\bforwards;/);
    expect(bodiesFor(MOTION, '.sb-fade-out')[0]).toMatch(/animation: sb-fade-out [^;]*\bforwards;/);
  });

  /* v195 §1.2: the route entrance and the panel stagger are retired. */
  it('has no route entrance and no stagger', () => {
    expect(MOTION).not.toMatch(/\.sb-enter(ing)?\b/);
    expect(MOTION).not.toContain(':nth-child');
    expect(keyframeList(MOTION).map(([name]) => name)).not.toContain('sb-enter');
  });

  /* v195 §1.2: no hover lift, no panel press tint, no button glow. Hover
   * feedback is each control's own colour transition (var(--transition)). */
  it('lifts nothing and glows nothing', () => {
    expect(MOTION).not.toContain('sb-lift');
    expect(MOTION).not.toContain('translateY(-2px)');
    expect(MOTION).not.toContain('--panel-shadow-lift');
    expect(MOTION).not.toContain('--glow-accent');
    expect(MOTION).not.toContain('@media (hover: hover)');
    expect(MOTION).not.toContain('@media (hover: none)');
  });

  it('turns the drawer into a rising sheet below 640px (#7)', () => {
    const phone = blocksOf(MOTION, '@media (max-width: 639px)');
    expect(bodiesFor(phone, 'sb-drawer dialog.sb-drawer-in')).toEqual(['animation-name: sb-sheet-in;']);
    expect(bodiesFor(phone, 'sb-drawer dialog.sb-drawer-out')).toEqual(['animation-name: sb-sheet-out;']);
  });

  it('fades and blurs the dialog backdrops in (#7)', () => {
    for (const host of ['sb-drawer', 'sb-confirm-dialog']) {
      expect(bodiesFor(MOTION, `${host} dialog[open]::backdrop`)).toEqual([
        'backdrop-filter: blur(2px); animation: sb-fade-in calc(200ms * var(--motion-scale)) var(--ease-out) backwards;',
      ]);
    }
  });

  it('sets will-change only on classes that come off when their animation ends (§6)', () => {
    const TRANSIENT = new Set(['.sb-drawer-in', '.sb-sheet-in', '.sb-drawer-out', '.sb-draw-in', '.sb-draw-in-radial']);
    const holders = rules(MOTION)
      .filter(({ body }) => body.includes('will-change'))
      .flatMap(({ selector }) => splitList(selector));
    expect(holders.length).toBeGreaterThan(0);
    expect(holders.filter((selector) => !TRANSIENT.has(selector))).toEqual([]);
  });
});

describe('the mode rules for the new classes (v168 §1)', () => {
  it('stops every new animation under Off and while preferences load', () => {
    for (const mode of ['off', 'pending']) {
      for (const cls of NEW_CLASSES) {
        expect(bodiesFor(MOTION, `[data-motion=${mode}] ${cls}`), `${mode} ${cls}`).toContain('animation: none;');
      }
      for (const host of ['sb-drawer', 'sb-confirm-dialog']) {
        expect(bodiesFor(MOTION, `[data-motion=${mode}] ${host} dialog[open]::backdrop`)).toContain('animation: none;');
      }
    }
  });

  it('turns the dialogs and sheets into a plain fade under Reduced', () => {
    for (const cls of ['.sb-pop-in', '.sb-drawer-in', '.sb-sheet-in']) {
      expect(bodiesFor(MOTION, `[data-motion=reduced] ${cls}`), cls).toContain(
        'animation-name: sb-fade-in; animation-duration: var(--dur-base);',
      );
    }
    expect(bodiesFor(MOTION, '[data-motion=reduced] .sb-drawer-out')).toContain('animation-name: sb-fade-out;');
  });

  it('draws no chart in under Reduced (#9)', () => {
    for (const cls of ['.sb-draw-in', '.sb-draw-in-radial']) {
      expect(bodiesFor(MOTION, `[data-motion=reduced] ${cls}`), cls).toContain('animation: none;');
    }
  });

  /* v195 §1.2: the ambient layer is gone (V195-4), and so is its drift. */
  it('has no ambient drift', () => {
    expect(rules(MOTION).filter(({ selector }) => selector.includes('.ambient'))).toEqual([]);
    expect(keyframeList(MOTION).map(([name]) => name)).not.toContain('sb-ambient-drift');
  });

  it('stills the bot-status halo outside On (#10)', () => {
    for (const mode of ['reduced', 'off', 'pending']) {
      expect(new Set(bodiesFor(MOTION, `[data-motion=${mode}] sb-profile-menu .halo`)), mode).toContain('animation: none;');
    }
  });

  it('stills the skeleton bars under Reduced and Off (#4, v186 D5)', () => {
    for (const mode of ['reduced', 'off']) {
      expect(bodiesFor(MOTION, `[data-motion=${mode}] sb-async .skeleton-cell::before`), mode).toContain('animation: none;');
      expect(bodiesFor(MOTION, `[data-motion=${mode}] sb-async .skeleton-bar`), mode).toContain('animation: none;');
      // The cell box paints nothing any more, so the old target is gone.
      expect(bodiesFor(MOTION, `[data-motion=${mode}] sb-async .skeleton-cell`), mode).toEqual([]);
    }
  });

  it('pulses the skeleton bars gently, opacity 0.5 to 0.9 and back (v186 D5)', () => {
    const body = Object.fromEntries(keyframeList(MOTION));
    expect(body['sb-shimmer']).toBeUndefined();
    expect(body['sb-skeleton-pulse']).toBe('0%, 100% { opacity: 0.5; } 50% { opacity: 0.9; }');
  });
});

describe('Off keeps every fallback (spec v168 §1)', () => {
  /* Whitespace-flattened, so a rule is asserted by its text whatever the line
   * breaks. Read from disk, never `?raw` (see tokens.spec.ts's header). */
  const fallbackCss = readFileSync(join(process.cwd(), 'src/styles/_motion.scss'), 'utf8')
    .replace(/\s+/g, ' ');
  const readSource = (path: string) => readFileSync(join(process.cwd(), 'src', path), 'utf8');
  const frozen = ':is([data-motion=off], [data-motion=reduced], [data-motion=pending])';

  const fallbackSites: { site: string; file: string; rules: string[] }[] = [
    {
      site: '_tokens.scss global block',
      file: 'styles/_tokens.scss',
      rules: ['[data-motion=off] { --motion-scale: 0; }'],
    },
    {
      site: 'profile-menu bot-status halo',
      file: 'app/shell/profile-menu.component.scss',
      rules: ['[data-motion=off] sb-profile-menu .halo { animation: none !important; }'],
    },
    {
      site: 'scan-progress strip and sweep',
      file: 'app/shell/scan-progress.component.scss',
      rules: [
        '[data-motion=off] sb-scan-progress .strip { animation: none !important; }',
        '[data-motion=off] sb-scan-progress .fill { transition: none !important; }',
        '[data-motion=off] sb-scan-progress .fill.sweeping { animation: none !important; width: 100% !important; opacity: .4 !important; }',
      ],
    },
    {
      site: 'shell sidebar width and route spinner',
      file: 'app/shell/shell.component.scss',
      rules: [
        '[data-motion=off] sb-shell .shell, [data-motion=off] sb-shell .shell.overlay .sidebar { transition: none !important; }',
        '[data-motion=off] sb-shell .route-loading-mark { animation-duration: 2.4s !important; }',
      ],
    },
    {
      site: 'tape track',
      file: 'app/shell/tape/tape.component.scss',
      rules: [
        `${frozen} sb-tape .track { animation: none !important; }`,
        `${frozen} sb-tape .viewport { overflow-x: auto !important; }`,
      ],
    },
    {
      site: 'data-table spinner and blinking row',
      file: 'app/ui/data-table/data-table.component.scss',
      rules: [
        '[data-motion=off] sb-data-table .loading-spinner { animation-duration: 2.4s !important; }',
        '[data-motion=off] sb-data-table .blink { animation: none !important; background: color-mix(in srgb, var(--warn) 10%, transparent) !important; }',
      ],
    },
    {
      site: 'chart-container spinner',
      file: 'app/ui/chart-container.component.scss',
      rules: ['[data-motion=off] sb-chart-container .spinner { animation-duration: 2.4s !important; }'],
    },
    {
      site: 'status-indicator open dot',
      file: 'app/ui/status-indicator.component.scss',
      rules: ['[data-motion=off] sb-status-indicator .open { animation: none !important; }'],
    },
    {
      site: 'status-cell dot and fill',
      file: 'app/ui/status-cell.component.scss',
      rules: [
        '[data-motion=off] sb-status-cell .dot { animation: none !important; }',
        '[data-motion=off] sb-status-cell .fill { transition: none !important; }',
      ],
    },
  ];

  for (const { site, file, rules } of fallbackSites) {
    it(`${site}: carries its [data-motion] fallback and no OS media block`, () => {
      for (const rule of rules) expect(fallbackCss).toContain(rule);
      expect(readSource(file)).not.toContain('prefers-reduced-motion');
    });
  }

  it('never stops a spinner: loading spinners only slow down', () => {
    const stops = /(?:spinner|route-loading-mark)[^{}]*\{[^}]*animation:\s*none/;
    /* Comments stripped: prose naming a spinner must not pair with the next rule. */
    expect(fallbackCss.replace(/\/\*.*?\*\//g, '')).not.toMatch(stops);
  });
});

/* Spec v253 §1, D1: the OS setting is the only switch. One block, every
 * selector at :root so it weighs what the retired attribute weighed. */
describe('the one reduced-motion block (v253 §1)', () => {
  const BLOCK = reducedMotionBlock(MOTION);
  const inBlock = (selector: string) => bodiesFor(BLOCK, selector);
  const touched = rules(BLOCK).flatMap(({ selector }) => splitList(selector));

  it('compiles: the Sass output still carries exactly one', () => {
    expect(() => reducedMotionBlock(compileScssFile('styles/_motion.scss'))).not.toThrow();
  });

  it('starts every selector at :root', () => {
    expect(touched.length).toBeGreaterThan(0);
    expect(touched.filter((selector) => !selector.startsWith(':root '))).toEqual([]);
  });

  it('turns the dialogs and sheets into a plain fade', () => {
    for (const cls of ['.sb-pop-in', '.sb-drawer-in', '.sb-sheet-in']) {
      expect(inBlock(`:root ${cls}`), cls).toContain('animation-name: sb-fade-in; animation-duration: var(--dur-base);');
    }
    expect(inBlock(':root .sb-drawer-out')).toContain('animation-name: sb-fade-out;');
  });

  it('draws no chart in and stills the skeleton bars', () => {
    for (const selector of [':root .sb-draw-in', ':root .sb-draw-in-radial', ':root sb-async .skeleton-cell::before', ':root sb-async .skeleton-bar']) {
      expect(inBlock(selector).join(' '), selector).toContain('animation: none;');
    }
  });

  it('stops the movement: press scale, tape, scan sweep, sidebar and bar widths', () => {
    expect(inBlock(':root button[sb-button]:not([disabled]):active')).toEqual(['transform: none;']);
    expect(inBlock(':root sb-tape .track')).toEqual(['animation: none !important;']);
    expect(inBlock(':root sb-tape .viewport')).toEqual(['overflow-x: auto !important;']);
    expect(inBlock(':root sb-scan-progress .fill')).toEqual(['transition: none !important;']);
    expect(inBlock(':root sb-scan-progress .fill.sweeping')).toEqual([
      'animation: none !important; width: 100% !important; opacity: .4 !important;',
    ]);
    expect(inBlock(':root sb-shell .shell')).toEqual(['transition: none !important;']);
    expect(inBlock(':root sb-shell .shell.overlay .sidebar')).toEqual(['transition: none !important;']);
    expect(inBlock(':root sb-status-cell .fill')).toEqual(['transition: none !important;']);
  });

  it('slows every spinner to 2.4s and stops none (a spinner is status)', () => {
    for (const spinner of ['sb-shell .route-loading-mark', 'sb-data-table .loading-spinner', 'sb-chart-container .spinner', 'sb-spinner .ring']) {
      expect(inBlock(`:root ${spinner}`), spinner).toEqual(['animation-duration: 2.4s !important;']);
    }
    expect(MOTION).not.toMatch(/(?:spinner|route-loading-mark|\.ring)[^{}]*\{[^}]*animation:\s*none/);
  });

  it('keeps fades and colour: flash, backdrop, strip fade-in, halo blink, pulses, row blink', () => {
    const KEPT = ['.flash-up', '.flash-down', 'dialog[open]::backdrop', 'sb-scan-progress .strip', 'sb-profile-menu .halo', 'sb-data-table .blink', 'sb-status-indicator .open', 'sb-status-cell .dot'];
    for (const kept of KEPT) expect(touched.filter((selector) => selector.endsWith(kept)), kept).toEqual([]);
  });
});
