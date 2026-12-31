import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

import { ATTENTION_KINDS } from './attention/attention';
import { allSources, allStyleSources, stripComments } from './testing/all-sources';
import { compileScssFile } from './testing/compile-scss';
import { DRAW_IN_CANVAS_MS } from './motion/draw-in';
import { reducedMotionBlock, styleRules } from './testing/style-rules';

/**
 * styles/_motion.scss (spec v168 §1-§3), asserted as SOURCE TEXT. jsdom sees
 * flattened tokens and no @media (v167), so a computed-style read would
 * prove nothing; behaviour is asserted elsewhere through classes, attributes
 * and the MotionStarts log. Read with readFileSync from process.cwd(), never
 * `?raw` (tokens.spec.ts records why).
 */
const read = (path: string) => readFileSync(join(process.cwd(), path), 'utf8');
const uncomment = (css: string) => css.replace(/\/\*[\s\S]*?\*\//g, '');
const MOTION = uncomment(read('src/styles/_motion.scss')).replace(/^@use\s[^;]+;\s*$/gm, '');
const STYLES = uncomment(read('src/styles.scss'));
const TOKENS = read('src/styles/_tokens.scss');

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

/** Spec v277 §2.6: the seventeen keyframes left, grouped by the motion they serve (motion-home.spec.ts gates the same set). */
const KEYFRAMES = [
  // a changed price
  'sb-flash-up', 'sb-flash-down',
  // something the user opened: drawer, sheet, popover, dialog, toast
  'sb-fade-in', 'sb-fade-out', 'sb-pop-in', 'sb-drawer-in', 'sb-drawer-out', 'sb-sheet-in', 'sb-sheet-out',
  // a chart draws once
  'sb-draw-inset', 'sb-draw-circle', 'sb-canvas-reveal',
  // work in progress: spinner, route load bar, scan bar
  'sb-spin', 'sb-load-bar', 'sb-scan-sweep', 'sb-scan-strip-in',
  // the Dashboard tape
  'sb-tape-slide',
];
/** Moved as they were (v168 §2): the flash paints background and colour, the scan sweep moves margin-left. */
const PAINTING = ['sb-flash-up', 'sb-flash-down', 'sb-scan-sweep'];
const COMPOSITED_KEYFRAMES = KEYFRAMES.filter((name) => !PAINTING.includes(name));
const COMPOSITOR = new Set(['transform', 'opacity', 'filter', 'clip-path', 'background-position']);
/** The dialog, sheet and chart reveals: the only entrances v195 keeps. */
const ENTRANCES = ['.sb-pop-in', '.sb-drawer-in', '.sb-sheet-in', '.sb-draw-in', '.sb-draw-in-radial', '.sb-draw-in-canvas'];

describe('styles/_motion.scss: the one motion home (v168 §2)', () => {
  it('is used by styles.scss right after _tokens.scss, every partial in tier order', () => {
    const uses = [...STYLES.matchAll(/@use\s+'([^']+)';/g)].map(([, path]) => path);
    expect(uses).toEqual(['styles/fonts', 'styles/palette', 'styles/tokens', 'styles/motion']);
    expect(STYLES).not.toMatch(/@import\b/);
  });

  it('defines exactly the seventeen §2.6 keyframes, each once (v277)', () => {
    const names = keyframeList(MOTION).map(([name]) => name);
    expect(KEYFRAMES).toHaveLength(17);
    expect(new Set(names).size).toBe(names.length);
    expect([...names].sort()).toEqual([...KEYFRAMES].sort());
  });

  it('animates text-shadow in no keyframe at all', () => {
    const offenders = keyframeList(MOTION).filter(([, body]) => body.includes('text-shadow')).map(([name]) => name);
    expect(offenders).toEqual([]);
  });

  it('took the flash out of styles.scss', () => {
    expect(STYLES).not.toMatch(/@keyframes/);
    expect(STYLES).not.toMatch(/\.flash-(up|down)\s*\{/);
  });

  it('keeps no pulse or blink; the spinner keeps its shape (v277 §2.6, correction 7)', () => {
    const body = Object.fromEntries(keyframeList(MOTION));
    for (const name of ['sb-pulse-soft', 'sb-pulse-dim', 'sb-pulse-blink', 'sb-halo-blink', 'sb-row-blink', 'sb-ping']) {
      expect(body[name], name).toBeUndefined();
    }
    expect(body['sb-spin']).toBe('to { transform: rotate(360deg); }');
  });

  it('writes no data-motion rule and reads no --motion-scale (v253 D1)', () => {
    expect(MOTION).not.toContain('data-motion');
    expect(MOTION).not.toContain('--motion-scale');
  });

  it('animates only compositor-friendly properties in every keyframe but the flash and the scan sweep', () => {
    const body = Object.fromEntries(keyframeList(MOTION));
    for (const name of COMPOSITED_KEYFRAMES) {
      const properties = [...body[name].matchAll(/([\w-]+)\s*:/g)].map(([, property]) => property);
      expect(properties.length, name).toBeGreaterThan(0);
      expect(properties.filter((property) => !COMPOSITOR.has(property)), name).toEqual([]);
    }
  });

  it('refines the cell flash: --dur-flash, tint plus the tier-3 text colour (#8, v277 §2.6)', () => {
    const body = Object.fromEntries(keyframeList(MOTION));
    expect(bodiesFor(MOTION, '.flash-up')).toEqual(['--flash-bg: var(--pos-soft); --flash-fg: var(--flash-up-text); animation: sb-flash-up var(--dur-flash) var(--ease-out);']);
    expect(bodiesFor(MOTION, '.flash-down')).toEqual(['animation: sb-flash-down var(--dur-flash) var(--ease-out);']);
    expect(body['sb-flash-up']).toBe('from { background: var(--flash-bg); color: var(--flash-fg); } to { background: transparent; }');
    expect(body['sb-flash-down']).toBe('from { background: var(--neg-soft); color: var(--flash-down-text); } to { background: transparent; }');
  });

  it('tints a changed text neutrally through sb-flash-up: accent tint, body text, no keyframe of its own (v277 §2.6)', () => {
    expect(bodiesFor(MOTION, '.flash-change')).toEqual(['--flash-bg: var(--accent-soft); --flash-fg: var(--text); animation: sb-flash-up var(--dur-flash) var(--ease-out);']);
    expect(keyframeList(MOTION).map(([name]) => name)).not.toContain('sb-flash-change');
  });
});

describe('the motion classes (v168 §3)', () => {
  it('reveals a canvas left to right in the time the directive waits for (v255 §4)', () => {
    const body = Object.fromEntries(keyframeList(MOTION));
    expect(body['sb-canvas-reveal']).toBe('from { clip-path: inset(0 100% 0 0); } to { clip-path: inset(0); }');
    expect(bodiesFor(MOTION, '.sb-draw-in-canvas')[0])
      .toContain('animation: sb-canvas-reveal var(--dur-draw) var(--ease-out) backwards;');
    expect(TOKENS).toContain(`--dur-draw: ${DRAW_IN_CANVAS_MS}ms;`);
  });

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

  it('opens and closes every overlay over --dur-overlay on --ease-out, no spring (v277 §2.6)', () => {
    expect(bodiesFor(MOTION, '.sb-pop-in')).toEqual(['animation: sb-pop-in var(--dur-overlay) var(--ease-out) backwards;']);
    expect(bodiesFor(MOTION, '.sb-drawer-in')[0]).toContain('animation: sb-drawer-in var(--dur-overlay) var(--ease-out) backwards;');
    expect(bodiesFor(MOTION, '.sb-sheet-in')[0]).toContain('animation: sb-sheet-in var(--dur-overlay) var(--ease-out) backwards;');
    expect(bodiesFor(MOTION, '.sb-drawer-out')[0]).toContain('animation: sb-drawer-out var(--dur-overlay) var(--ease-out) forwards;');
    expect(bodiesFor(MOTION, '.sb-fade-out')).toEqual(['animation: sb-fade-out var(--dur-overlay) var(--ease-out) forwards;']);
    expect(MOTION).not.toMatch(/--ease-spring|450ms|1100ms|600ms/);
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

  it('fades the dialog backdrops in and leaves the blur to the pointer rules (#7, v254 §3)', () => {
    for (const host of ['sb-drawer', 'sb-confirm-dialog']) {
      expect(bodiesFor(MOTION, `${host} dialog[open]::backdrop`)).toEqual([
        'animation: sb-fade-in var(--dur-overlay) var(--ease-out) backwards;',
        'backdrop-filter: blur(6px);',
        'backdrop-filter: none;',
      ]);
    }
  });

  it('sets will-change only on classes that come off when their animation ends (§6)', () => {
    const TRANSIENT = new Set(['.sb-drawer-in', '.sb-sheet-in', '.sb-drawer-out', '.sb-draw-in', '.sb-draw-in-radial', '.sb-draw-in-canvas']);
    const holders = rules(MOTION)
      .filter(({ body }) => body.includes('will-change'))
      .flatMap(({ selector }) => splitList(selector));
    expect(holders.length).toBeGreaterThan(0);
    expect(holders.filter((selector) => !TRANSIENT.has(selector))).toEqual([]);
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
    expect(touched.filter((selector) => !/^:root /.test(selector))).toEqual([]);
  });

  it('turns the dialogs and sheets into a plain fade', () => {
    for (const cls of ['.sb-pop-in', '.sb-drawer-in', '.sb-sheet-in']) {
      expect(inBlock(`:root ${cls}`), cls).toContain('animation-name: sb-fade-in; animation-duration: var(--dur-base);');
    }
    expect(inBlock(':root .sb-drawer-out')).toContain('animation-name: sb-fade-out;');
  });

  it('draws no chart in', () => {
    for (const selector of [':root .sb-draw-in', ':root .sb-draw-in-radial', ':root .sb-draw-in-canvas']) {
      expect(inBlock(selector).join(' '), selector).toContain('animation: none;');
    }
  });

  it('stops the movement: tape, scan sweep, sidebar and bar widths', () => {
    expect(BLOCK).not.toContain('button[sb-button]');
    expect(inBlock(':root sb-tape .track')).toEqual(['animation: none !important;']);
    expect(inBlock(':root sb-tape .viewport')).toEqual(['overflow-x: auto !important;']);
    expect(inBlock(':root sb-scan-progress .fill')).toEqual(['transition: none !important;']);
    expect(inBlock(':root sb-scan-progress .fill.sweeping')).toEqual([
      'animation: none !important; width: 100% !important; opacity: .4 !important;',
    ]);
    expect(inBlock(':root sb-shell .shell')).toEqual(['transition: none !important;']);
    expect(inBlock(':root sb-shell .shell.overlay .sidebar')).toEqual(['transition: none !important;']);
    expect(MOTION).not.toContain('sb-status-cell .fill');   // v277 V277-35c: the ladder has no fill and moves nothing
  });

  it('slows every spinner to 2.4s and stops none (a spinner is status)', () => {
    for (const spinner of ['sb-data-table .loading-spinner', 'sb-chart-container .spinner', 'sb-spinner .ring']) {
      expect(inBlock(`:root ${spinner}`), spinner).toEqual(['animation-duration: 2.4s !important;']);
    }
    expect(MOTION).not.toMatch(/(?:spinner|\.ring)[^{}]*\{[^}]*animation:\s*none/);
  });

  it('keeps fades and colour: flash, backdrop, strip fade-in', () => {
    const KEPT = ['.flash-up', '.flash-down', '.flash-change', 'dialog[open]::backdrop', 'sb-scan-progress .strip', 'sb-status-cell .dot'];
    for (const kept of KEPT) expect(touched.filter((selector) => selector.endsWith(kept)), kept).toEqual([]);
  });

  /* v195 §1.2: the ambient layer is gone (V195-4), and so is its drift. */
  it('has no ambient drift', () => {
    expect(rules(MOTION).filter(({ selector }) => selector.includes('.ambient'))).toEqual([]);
    expect(keyframeList(MOTION).map(([name]) => name)).not.toContain('sb-ambient-drift');
  });

  it('sweeps the load bar by transform (v253 §3); the skeleton has no sweep (v277 §2.5)', () => {
    const body = Object.fromEntries(keyframeList(MOTION));
    expect(body['sb-skeleton-pulse']).toBeUndefined();
    expect(body['sb-shimmer']).toBeUndefined();
    expect(body['sb-load-bar']).toBe('from { transform: translateX(-100%); } to { transform: translateX(300%); }');
  });

  it('rests the load bar as a static strip; the static skeleton needs no rule here', () => {
    expect(MOTION).not.toContain('skeleton');
    expect(inBlock(':root sb-load-bar .seg')).toEqual(['animation: none; transform: none; width: 100%; opacity: .4;']);
  });

  it('no source anywhere animates a skeleton with sb-shimmer (v277 §2.5)', () => {
    const offenders = allSources().filter(({ source }) => /sb-shimmer/.test(stripComments(source))).map(({ name }) => name);
    expect(offenders).toEqual([]);
  });
});

/** The kinds a template sets statically on an sbAttention host. */
function templateKinds(source: string): string[] {
  return [...source.matchAll(/<[a-z][^>]*>/gs)]
    .map(([tag]) => tag)
    .filter((tag) => /(?<![\w-])sbAttention(?![\w-])/.test(tag))
    .flatMap((tag) => [...tag.matchAll(/(?<![\w.[-])kind="([\w-]+)"|\[kind\]="'([\w-]+)'"/g)].map((m) => m[1] ?? m[2]));
}

/* Spec v253 §2.3, v277 §2.6: nothing animates box-shadow or grid-template-rows. */
describe('attention cues and the named exceptions (v253 §2.3)', () => {
  const frames = Object.fromEntries(keyframeList(MOTION));
  const animating = (property: string) => Object.keys(frames).filter((name) => frames[name].includes(`${property}:`));
  const attRules = rules(MOTION).filter(({ selector }) => selector.includes('.att'));

  it('animates box-shadow nowhere and grid-template-rows nowhere (v277 §2.6)', () => {
    expect(animating('box-shadow')).toEqual([]);
    expect(animating('grid-template-rows')).toEqual([]);
  });

  it('no other stylesheet transitions box-shadow or grid-template-rows', () => {
    /* Pre-v253 exception: the button's hover shadow (button.component.scss :host) transitions box-shadow. */
    const offenders = allStyleSources()
      .filter(({ name }) => name !== 'styles/_motion.scss' && name !== 'app/ui/button.component.scss')
      .flatMap(({ name, source }) => styleRules(name, source)
        .filter(({ body }) => /transition[\w-]*\s*:[^;]*(?:box-shadow|grid-template-rows)/.test(body))
        .map(({ selector }) => `${name} ${selector}`));
    expect(offenders).toEqual([]);
  });

  it('colours the cue --neg for stop and gap, --warn for near and stale, --accent for the rest (v277 §2.6)', () => {
    const colour = (cls: string) => bodiesFor(MOTION, cls).filter((body) => body.includes('--att-color:')).join(' ');
    expect(['.att-stop', '.att-gap'].map(colour)).toEqual(Array(2).fill('--att-color: var(--neg);'));
    expect(['.att-near', '.att-stale'].map(colour)).toEqual(Array(2).fill('--att-color: var(--warn);'));
    expect(['.att-new', '.att-filled', '.att-tp1', '.att-tp2', '.att-expired'].map(colour)).toEqual(Array(5).fill('--att-color: var(--accent);'));
    expect(attRules.some(({ body }) => body.includes('--glow-accent'))).toBe(false);
  });

  it("draws a 3px inset edge on a row's symbol cell and a card's side, and never glows on hover (v277 §2.6)", () => {
    expect(bodiesFor(MOTION, 'tr.att > td[data-att-chip]')).toEqual(['box-shadow: inset 3px 0 0 var(--att-color);']);
    // A row with no symbol cell keeps the edge on its first cell (V277-53b).
    expect(bodiesFor(MOTION, 'tr.att:not(:has(> td[data-att-chip])) > td:first-child'))
      .toEqual(['box-shadow: inset 3px 0 0 var(--att-color);']);
    expect(bodiesFor(MOTION, 'li.att')).toEqual(['box-shadow: inset 3px 0 0 var(--att-color);']);
    // The card's button fills it and paints a hover background over the li's inset edge, so it draws its own.
    expect(bodiesFor(MOTION, 'li.att > .compact-hit')).toEqual(['box-shadow: inset 3px 0 0 var(--att-color);']);
    expect(MOTION).not.toMatch(/\.att-(?:ring|edge|dot)\b/);
    expect(attRules.filter(({ selector }) => selector.includes(':hover'))).toEqual([]);
  });

  it('never dims or dashes a cue, an old price included (v277 correction 8)', () => {
    for (const { selector, body } of attRules) expect(body, selector).not.toMatch(/opacity|outline|dashed/);
  });

  it('keeps no halo: no rule, keyframe, reduced-motion line or duration (v277 §2.6)', () => {
    expect(MOTION).not.toMatch(/att-halo|--att-(?:left|right)|--dur-glow/);
    expect(reducedMotionBlock(MOTION)).not.toContain('.att');
  });

  it('reads static kinds from a template, and every sbAttention kind is in the vocabulary', () => {
    expect(templateKinds(`<tr sbAttention kind="stop"><li [sbAttention]="c" [kind]="'gap'"><p kind="x"><i sbAttention [kind]="k">`))
      .toEqual(['stop', 'gap']);
    const unknown = allSources().flatMap(({ name, source }) =>
      templateKinds(source).filter((kind) => !(ATTENTION_KINDS as readonly string[]).includes(kind)).map((kind) => `${name}: ${kind}`));
    expect(unknown).toEqual([]);
  });
});

describe('v254 §3 (D6): the backdrop blurs on a fine pointer only', () => {
  const LIST = 'sb-drawer dialog[open]::backdrop, sb-confirm-dialog dialog[open]::backdrop';
  const COMPILED = compileScssFile('styles/_motion.scss').replace(/\s+/g, ' ');
  const FINE = `@media (pointer: fine) { @supports (backdrop-filter: blur(1px)) { ${LIST} { backdrop-filter: blur(6px); } } }`;
  const REDUCED = `@media (prefers-reduced-transparency: reduce) { ${LIST} { backdrop-filter: none; } }`;

  it('blurs 6px under a fine pointer where backdrop-filter is supported', () => {
    expect(COMPILED).toContain(FINE);
  });

  it('drops the blur under prefers-reduced-transparency, after the fine-pointer rule so it wins', () => {
    expect(COMPILED).toContain(REDUCED);
    expect(COMPILED.indexOf(REDUCED)).toBeGreaterThan(COMPILED.indexOf(FINE));
  });

  it('declares no other backdrop-filter: touch and unsupported browsers get no blur', () => {
    expect(COMPILED.match(/\{ backdrop-filter: [^;]+;/g)).toEqual([
      '{ backdrop-filter: blur(6px);',
      '{ backdrop-filter: none;',
    ]);
    expect(COMPILED).not.toContain('blur(2px)');
  });

  it('is the only file under src/ that declares backdrop-filter (tool drawers inherit it)', () => {
    const holders = allStyleSources()
      .filter(({ source }) => /^\s*backdrop-filter\s*:/m.test(stripComments(source)))
      .map(({ name }) => name);
    expect(holders).toEqual(['styles/_motion.scss']);
  });
});

/* v277 §2.6: no staggered entrance. A new route's sections appear at once. */
describe('no page enter (v277 §2.6)', () => {
  it('declares no entrance keyframe, rule or stagger', () => {
    expect(keyframeList(MOTION).map(([name]) => name)).not.toContain('sb-enter-up');
    expect(MOTION).not.toMatch(/data-route-enter|--stagger|--dur-enter/);
  });

  it('leaves no reader of the entrance anywhere', () => {
    const readers = allSources()
      .filter(({ source }) => /data-route-enter|\bentering\(\)|ROUTE_ENTER_MS/.test(stripComments(source)))
      .map(({ name }) => name);
    expect(readers).toEqual([]);
  });
});

/* v277 §2.5, §2.6: the selected tab draws its own underline, and a new tab's content swaps in place. */
describe('no tab indicator, no tab slide (v277 §2.5, §2.6)', () => {
  it('declares no tab or segment indicator: the selected element draws its own state (v277 §2.5)', () => {
    expect(MOTION).not.toContain('sb-indicator');
  });

  it('declares no tab slide: no clipping host, no slide keyframe, no directive, no reader', () => {
    expect(existsSync(join(process.cwd(), 'src/app/ui/motion/tab-slide.ts'))).toBe(false);
    expect(MOTION).not.toMatch(/sb-tab-slide|sb-slide-from-|slide-(?:left|right)/);
    const readers = allSources()
      .filter(({ source }) => /sbTabSlide|\bTabSlide\b|slideOrder|data-travel/.test(stripComments(source)))
      .map(({ name }) => name);
    expect(readers).toEqual([]);
  });
});

/* v277 §2.6: rows appear and leave at once; no slide, tint sweep or fold. */
describe('no row motion (v277 §2.6)', () => {
  it('declares no row keyframe and no row-motion class', () => {
    const names = keyframeList(MOTION).map(([name]) => name);
    expect(names.filter((name) => /^sb-row-(?:in|tint|out)$/.test(name))).toEqual([]);
    expect(MOTION).not.toMatch(/row-(?:enter|leave|fold)/);
  });

  it('leaves no reader of the row motion anywhere', () => {
    const readers = allSources()
      .filter(({ source }) => /rowMotion|row-motion|playRow(?:Enter|Leave)|describeRowMotionContract|row-(?:enter|leave|fold)\b/.test(stripComments(source)))
      .map(({ name }) => name);
    expect(readers).toEqual([]);
  });
});

/* Spec v256 §1: "No will-change is left on an element after its animation
 * ends." v256's fills are backwards or come off at animationend, so it adds
 * no will-change at all (index Global Constraints). */
describe('no will-change from v256 (spec v256 §1)', () => {
  const V256_SELECTOR = /sb-tab-slide|slide-(?:left|right)/;
  const TOUCHED = [
    'src/app/ui/data-table/data-table.ts',
    'src/app/ui/data-table/data-table.component.scss',
    'src/app/ui/layout.tab-bar.component.scss',
    'src/app/ui/segmented.component.scss',
    'src/app/shell/section-tabs.component.scss',
  ];

  it('sets will-change on no v256 rule in the motion home', () => {
    const offenders = rules(MOTION).filter(({ selector, body }) => V256_SELECTOR.test(selector) && body.includes('will-change'));
    expect(offenders).toEqual([]);
  });

  it('leaves will-change out of every component v256 touches', () => {
    expect(TOUCHED.filter((path) => read(path).includes('will-change'))).toEqual([]);
  });
});

/* v277 §2.6, correction 10: count-up is gone. The four figure hosts print their value and tint a change
 * through sbFlash (V277-43); the glow that marked a counted change went with it. */
describe('count-up removed (v277 §2.6)', () => {
  it('leaves no count-up directive, figure parser, glow keyframe or glow rule', () => {
    for (const path of ['src/app/ui/motion/count-up.ts', 'src/app/ui/motion/figure-text.ts']) {
      expect(existsSync(join(process.cwd(), path)), path).toBe(false);
    }
    expect(MOTION).not.toContain('count-glow');
  });

  it('leaves no reader anywhere', () => {
    const readers = allSources()
      .filter(({ source }) => /sbCountUp|\bCountUp\b|count-glow|motion\/figure-text/.test(stripComments(source)))
      .map(({ name }) => name);
    expect(readers).toEqual([]);
  });
});

/* v277 §2.6, correction 7: live dots and labels hold still; colour and words carry the state. */
describe('static dots and labels (v277 §2.6)', () => {
  it.each([
    'src/app/ui/status-indicator.component.scss',
    'src/app/shell/voice-chip.component.scss',
    'src/app/shell/profile-menu.component.scss',
    'src/app/ui/button.component.scss',
  ])('%s animates nothing and scales nothing', (path) => {
    const css = uncomment(read(path));
    expect(css).not.toMatch(/animation(?:-name)?\s*:/);
    expect(css).not.toContain('scale(');
  });

  it('drops the earnings-week row blink from the table', () => {
    const css = uncomment(read('src/app/ui/data-table/data-table.component.scss'));
    expect(css).not.toMatch(/\.blink[\s{:]/);
    expect(css).not.toContain('sb-row-blink');
  });

  it('leaves no source naming a deleted pulse, blink or ping', () => {
    const GONE = /sb-(?:pulse-dim|halo-blink|ping|row-blink)(?![\w-])/;
    const readers = [...allSources(), ...allStyleSources()]
      .filter(({ source }) => GONE.test(stripComments(source)))
      .map(({ name }) => name);
    expect([...new Set(readers)]).toEqual([]);
  });
});
