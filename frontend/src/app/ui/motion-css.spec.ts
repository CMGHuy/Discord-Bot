import { readFileSync } from 'node:fs';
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
  'sb-pulse-dim', 'sb-spin', 'sb-scan-sweep',
  'sb-scan-strip-in', 'sb-flash-up', 'sb-flash-down', 'sb-row-blink', 'sb-tape-slide',
  // new (v168 §3), less the route entrance and the ambient drift (v195 §1.2)
  'sb-fade-in', 'sb-pop-in', 'sb-drawer-in', 'sb-drawer-out', 'sb-sheet-in', 'sb-sheet-out',
  'sb-fade-out', 'sb-ping', 'sb-draw-inset', 'sb-draw-circle', 'sb-halo-blink',
  // v253 §3: the skeleton shimmers again (a background-position sweep), and the top load bar
  'sb-shimmer', 'sb-load-bar',
  // v253 §2: the attention halo, the named box-shadow exception
  'sb-att-halo', 'sb-att-halo-cell',
  // v256 §1: a new route's sb-page sections fade up in order
  'sb-enter-up', 'sb-slide-from-left', 'sb-slide-from-right',
  // v256 §1: list insert and remove
  'sb-row-in', 'sb-row-tint', 'sb-row-out',
  // v256 §1: a later count change glows
  'sb-count-glow-up', 'sb-count-glow-down',
  // new (v255 §4)
  'sb-canvas-reveal',
];
/** Spec v253 §1: the two named exceptions, confined to _motion.scss. */
const GLOW_KEYFRAMES = ['sb-att-halo', 'sb-att-halo-cell'];
/** v256: sb-row-out folds a leaving sb-data-table row (index Handoff 1, 7). */
const COLLAPSE_KEYFRAMES = ['sb-row-out'];
const NEW_KEYFRAMES = KEYFRAMES.slice(KEYFRAMES.indexOf('sb-fade-in')).filter((name) => ![...GLOW_KEYFRAMES, ...COLLAPSE_KEYFRAMES].includes(name));
const COMPOSITOR = new Set(['transform', 'opacity', 'filter', 'clip-path', 'background-position']);
/** The dialog, sheet and chart reveals: the only entrances v195 keeps. */
const ENTRANCES = ['.sb-pop-in', '.sb-drawer-in', '.sb-sheet-in', '.sb-draw-in', '.sb-draw-in-radial', '.sb-draw-in-canvas'];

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
    expect(body['sb-pulse-blink']).toBeUndefined();   // v277 V277-35c: the status-cell dot is static
    expect(body['sb-spin']).toBe('to { transform: rotate(360deg); }');
  });

  it('writes no data-motion rule and reads no --motion-scale (v253 D1)', () => {
    expect(MOTION).not.toContain('data-motion');
    expect(MOTION).not.toContain('--motion-scale');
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
    expect(bodiesFor(MOTION, '.flash-up')).toEqual(['animation: sb-flash-up 1100ms var(--ease-out);']);
    expect(bodiesFor(MOTION, '.flash-down')).toEqual(['animation: sb-flash-down 1100ms var(--ease-out);']);
    expect(body['sb-flash-up']).toBe('from { background: var(--pos-soft); color: var(--flash-up-text); } to { background: transparent; }');
    expect(body['sb-flash-down']).toBe('from { background: var(--neg-soft); color: var(--flash-down-text); } to { background: transparent; }');
  });
});

describe('the motion classes (v168 §3)', () => {
  it('reveals a canvas left to right in the time the directive waits for (v255 §4)', () => {
    const body = Object.fromEntries(keyframeList(MOTION));
    expect(body['sb-canvas-reveal']).toBe('from { clip-path: inset(0 100% 0 0); } to { clip-path: inset(0); }');
    expect(bodiesFor(MOTION, '.sb-draw-in-canvas')[0])
      .toContain(`animation: sb-canvas-reveal ${DRAW_IN_CANVAS_MS}ms var(--ease-out) backwards;`);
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
        'animation: sb-fade-in 200ms var(--ease-out) backwards;',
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
    expect(touched.filter((selector) => !/^:root(?: |::view-transition-)/.test(selector))).toEqual([]);
  });

  it('turns the dialogs and sheets into a plain fade', () => {
    for (const cls of ['.sb-pop-in', '.sb-drawer-in', '.sb-sheet-in']) {
      expect(inBlock(`:root ${cls}`), cls).toContain('animation-name: sb-fade-in; animation-duration: var(--dur-base);');
    }
    expect(inBlock(':root .sb-drawer-out')).toContain('animation-name: sb-fade-out;');
  });

  it('draws no chart in and stills the skeleton bars', () => {
    for (const selector of [':root .sb-draw-in', ':root .sb-draw-in-radial', ':root .sb-draw-in-canvas', ':root sb-async .skeleton-cell::before', ':root sb-async .skeleton-bar']) {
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
    expect(MOTION).not.toContain('sb-status-cell .fill');   // v277 V277-35c: the ladder has no fill and moves nothing
  });

  it('slows every spinner to 2.4s and stops none (a spinner is status)', () => {
    for (const spinner of ['sb-data-table .loading-spinner', 'sb-chart-container .spinner', 'sb-spinner .ring']) {
      expect(inBlock(`:root ${spinner}`), spinner).toEqual(['animation-duration: 2.4s !important;']);
    }
    expect(MOTION).not.toMatch(/(?:spinner|\.ring)[^{}]*\{[^}]*animation:\s*none/);
  });

  it('keeps fades and colour: flash, backdrop, strip fade-in, halo blink, pulses, row blink', () => {
    const KEPT = ['.flash-up', '.flash-down', 'dialog[open]::backdrop', 'sb-scan-progress .strip', 'sb-profile-menu .halo', 'sb-data-table .blink', 'sb-status-indicator .open', 'sb-status-cell .dot'];
    for (const kept of KEPT) expect(touched.filter((selector) => selector.endsWith(kept)), kept).toEqual([]);
  });

  /* v195 §1.2: the ambient layer is gone (V195-4), and so is its drift. */
  it('has no ambient drift', () => {
    expect(rules(MOTION).filter(({ selector }) => selector.includes('.ambient'))).toEqual([]);
    expect(keyframeList(MOTION).map(([name]) => name)).not.toContain('sb-ambient-drift');
  });

  it('sweeps the skeleton by background-position and the load bar by transform (v253 §3)', () => {
    const body = Object.fromEntries(keyframeList(MOTION));
    expect(body['sb-skeleton-pulse']).toBeUndefined();
    expect(body['sb-shimmer']).toBe('from { background-position: 100% 0; } to { background-position: 0 0; }');
    expect(body['sb-load-bar']).toBe('from { transform: translateX(-100%); } to { transform: translateX(300%); }');
  });

  it('rests the skeleton as a static tint and the load bar as a static strip', () => {
    expect(inBlock(':root sb-async .skeleton-bar')).toEqual(['animation: none; background-image: none;']);
    expect(inBlock(':root sb-async .skeleton-cell::before')).toEqual(['animation: none; background-image: none;']);
    expect(inBlock(':root sb-load-bar .seg')).toEqual(['animation: none; transform: none; width: 100%; opacity: .4;']);
  });
});

/* Spec v253 §4, D5: routes cross-fade; the route bar keeps moving through it. */
describe('route view transitions (v253 §4)', () => {
  const inBlock = (selector: string) => bodiesFor(reducedMotionBlock(MOTION), selector);

  it('cross-fades the root over --dur-slow and never freezes the route bar', () => {
    for (const side of ['old', 'new']) {
      expect(bodiesFor(MOTION, `::view-transition-${side}(root)`), side)
        .toEqual(['animation-duration: var(--dur-slow); animation-timing-function: var(--ease-out);']);
    }
    expect(bodiesFor(MOTION, '::view-transition-group(route-bar)')).toEqual(['animation: none; z-index: 2;']);
    expect(bodiesFor(MOTION, '::view-transition-old(route-bar)')).toEqual(['display: none;']);
    expect(bodiesFor(MOTION, '::view-transition-new(route-bar)')).toEqual(['animation: none;']);
  });

  it('drops the cross-fade under OS reduced motion (spec §1) and spins no route mark', () => {
    for (const part of ['group', 'old', 'new']) {
      expect(inBlock(`:root::view-transition-${part}(*)`), part).toEqual(['animation: none !important;']);
    }
    expect(keyframeList(MOTION).map(([name]) => name)).not.toContain('sb-route-spin');
  });
});

/** The kinds a template sets statically on an sbAttention host. */
function templateKinds(source: string): string[] {
  return [...source.matchAll(/<[a-z][^>]*>/gs)]
    .map(([tag]) => tag)
    .filter((tag) => /(?<![\w-])sbAttention(?![\w-])/.test(tag))
    .flatMap((tag) => [...tag.matchAll(/(?<![\w.[-])kind="([\w-]+)"|\[kind\]="'([\w-]+)'"/g)].map((m) => m[1] ?? m[2]));
}

/* Spec v253 §2.3: glow and collapse stay in _motion.scss; only the vocabulary glows. */
describe('attention cues and the named exceptions (v253 §2.3)', () => {
  const frames = Object.fromEntries(keyframeList(MOTION));
  const animating = (property: string) => Object.keys(frames).filter((name) => frames[name].includes(`${property}:`));
  const attRules = rules(MOTION).filter(({ selector }) => selector.includes('.att'));

  it('animates box-shadow only in the halo keyframes and grid-template-rows only in the collapse ones', () => {
    expect(animating('box-shadow').sort()).toEqual(GLOW_KEYFRAMES);
    expect(animating('grid-template-rows').sort()).toEqual(COLLAPSE_KEYFRAMES);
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

  it('colours the rings with the four existing tokens, never --glow-accent', () => {
    const colour = (cls: string) => bodiesFor(MOTION, cls).filter((body) => body.includes('--att-color:')).map((body) => body.split(' opacity')[0]).join(' ');
    expect(['.att-new', '.att-filled'].map(colour)).toEqual(Array(2).fill('--att-color: var(--accent);'));
    expect(['.att-tp1', '.att-tp2'].map(colour)).toEqual(Array(2).fill('--att-color: var(--pos);'));
    expect(['.att-stop', '.att-gap', '.att-near'].map(colour)).toEqual(Array(3).fill('--att-color: var(--neg);'));
    expect(['.att-expired', '.att-stale'].map(colour)).toEqual(Array(2).fill('--att-color: var(--warn);'));
    expect(attRules.some(({ body }) => body.includes('--glow-accent'))).toBe(false);
  });

  it('draws steady rings 2px and inset, and never glows on hover', () => {
    const shadows = attRules.flatMap(({ body }) => [...body.matchAll(/box-shadow:\s*([^;]+);/g)].map((m) => m[1]));
    expect(shadows.length).toBeGreaterThan(0);
    for (const value of shadows) expect(value.split(/,\s*(?=inset)/).every((layer) => /^inset .*(2px|var\(--att-(left|right), 0\))/.test(layer)), value).toBe(true);
    expect(attRules.filter(({ selector }) => selector.includes(':hover'))).toEqual([]);
  });

  it('runs the halo three times over --dur-glow, a static 2px ring under reduced motion', () => {
    expect(bodiesFor(MOTION, '.att-halo:not(tr)')).toEqual(['animation: sb-att-halo var(--dur-glow) var(--ease-out) 3;']);
    expect(bodiesFor(MOTION, 'tr.att-halo > td')).toEqual(['animation: sb-att-halo-cell var(--dur-glow) var(--ease-out) 3;']);
    const block = reducedMotionBlock(MOTION);
    expect(bodiesFor(block, ':root .att-halo:not(tr)')).toEqual(['animation: none; box-shadow: inset 0 0 0 2px var(--att-color);']);
    const [row] = bodiesFor(block, ':root tr.att-halo > td');
    expect(row).toContain('animation: none; box-shadow: inset var(--att-left, 0) 0 0 var(--att-color)');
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

/* Spec v256 §1 "Page enter": a new route's sb-page sections fade up 8px in
 * DOM order, --stagger apart, capped at STAGGER_STEPS steps. The attribute
 * the shell sets while RouteLoadingService.entering() is the only trigger:
 * without [data-route-enter] nothing animates, so a background refresh, a
 * same-URL reload or a tab switch (a query-param navigation) stays still. */
const STAGGER_STEPS = 5;
const PAGE_SECTIONS = ['.bar', '.scope', '.kpis', '.primary', '.secondary'];
const ENTER_TARGET = `[data-route-enter] sb-page > :is(${PAGE_SECTIONS.join(', ')})`;

describe('page enter (v256 §1)', () => {
  const enterRules = rules(MOTION).filter(({ selector }) => selector.startsWith('[data-route-enter]'));
  const delayOf = (section: string) => bodiesFor(MOTION, `[data-route-enter] sb-page > ${section}`).join(' ');

  it('runs on the five sb-page sections, held at its start through the delay', () => {
    expect(bodiesFor(MOTION, ENTER_TARGET)).toEqual(['animation: sb-enter-up var(--dur-enter) var(--ease-out) backwards;']);
  });

  it('staggers the sections in DOM order, one --stagger apart', () => {
    expect(PAGE_SECTIONS.map(delayOf)).toEqual(PAGE_SECTIONS.map((_, i) => `animation-delay: calc(var(--stagger) * ${i});`));
  });

  it(`caps the stagger below ${STAGGER_STEPS} steps, so no delay reaches 300ms`, () => {
    const steps = enterRules.flatMap(({ body }) => [...body.matchAll(/calc\(var\(--stagger\) \* (\d+)\)/g)].map((m) => Number(m[1])));
    expect(steps).toHaveLength(PAGE_SECTIONS.length);
    expect(Math.max(...steps)).toBeLessThan(STAGGER_STEPS);
  });

  it('targets sb-page sections only: never the section tabs or a nested panel', () => {
    const targets = enterRules.flatMap(({ selector }) => splitList(selector));
    expect(targets.length).toBeGreaterThan(0);
    expect(targets.filter((selector) => !selector.startsWith('[data-route-enter] sb-page > '))).toEqual([]);
    expect(MOTION).not.toMatch(/data-route-enter[^{]*sb-section-tabs/);
  });

  it('turns the fade-up off under reduced motion: the sections appear at once', () => {
    expect(bodiesFor(reducedMotionBlock(MOTION), `:root ${ENTER_TARGET}`)).toEqual(['animation: none;']);
  });
});

/* Spec v256 §1 "Tab and segment switch": one indicator element moved by a
 * transform transition that only `.ready` carries (no slide in from 0 on
 * mount), and a clipping tab body whose children slide --slide-dx (16px,
 * 12px on a phone) from the side of travel. */
describe('tab indicator and tab slide (v256 §1)', () => {
  const frames = Object.fromEntries(keyframeList(MOTION));
  const COMPILED = uncomment(compileScssFile('styles/_motion.scss'));

  it('positions one 1px indicator that scales from its left edge', () => {
    expect(bodiesFor(MOTION, '.sb-indicator')).toEqual(['position: absolute; left: 0; width: 1px; transform-origin: 0 0; pointer-events: none;']);
  });

  it('slides the indicator only once it is ready, on transform alone', () => {
    expect(bodiesFor(MOTION, '.sb-indicator.ready')).toEqual(['transition: transform var(--dur-slow) var(--ease-out);']);
  });

  it('clips the tab body so a slide never widens the page, keeping halos and focus rings visible', () => {
    // Second body: the phone override (raw source; the compiled check below proves it sits in the phone query).
    expect(bodiesFor(MOTION, '.sb-tab-slide')).toEqual([
      '--slide-dx: 16px; overflow: clip; overflow-clip-margin: var(--space-10);',
      '--slide-dx: 12px;',
    ]);
  });

  it('slides 12px on a phone', () => {
    expect(bodiesFor(blocksOf(COMPILED, '@media (max-width: 639px)'), '.sb-tab-slide')).toEqual(['--slide-dx: 12px;']);
  });

  it('slides in from the side of travel by --slide-dx, on transform and opacity only', () => {
    expect(frames['sb-slide-from-right']).toBe('from { opacity: 0; transform: translateX(var(--slide-dx)); } to { opacity: 1; transform: none; }');
    expect(frames['sb-slide-from-left']).toBe('from { opacity: 0; transform: translateX(calc(-1 * var(--slide-dx))); } to { opacity: 1; transform: none; }');
    expect(bodiesFor(MOTION, '.sb-tab-slide > .slide-right')).toEqual(['animation: sb-slide-from-right var(--dur-slow) var(--ease-out);']);
    expect(bodiesFor(MOTION, '.sb-tab-slide > .slide-left')).toEqual(['animation: sb-slide-from-left var(--dur-slow) var(--ease-out);']);
  });

  it('under reduced motion swaps the content and makes the indicator jump', () => {
    const block = reducedMotionBlock(MOTION);
    expect(bodiesFor(block, ':root .sb-tab-slide > .slide-right')).toEqual(['animation: none;']);
    expect(bodiesFor(block, ':root .sb-tab-slide > .slide-left')).toEqual(['animation: none;']);
    expect(bodiesFor(block, ':root .sb-indicator.ready')).toEqual(['transition: none;']);
  });
});

/* Spec v256 §1 "List insert" and "List remove", §2; index Handoff 1 and 7.
 * A new row slides down 6px under a mint tint that a background-position
 * sweep removes; a leaving row fades while a grid wrapper in each cell
 * closes its height. Nothing animates a td, so v253's cell halo survives. */
const ROW_IN = 'sb-row-in var(--dur-slow) var(--ease-out)';
const ROW_TINT = 'sb-row-tint 600ms var(--ease-out)';
const ROW_OUT = 'sb-row-out var(--dur-slow) var(--ease-out) forwards';

describe('row motion (v256 §1)', () => {
  const frames = Object.fromEntries(keyframeList(MOTION));

  // Merged (v268) from "fades up 8px from transparent, on transform and opacity only" (page
  // enter), "slides a new row down 6px out of transparent, on transform and opacity only",
  // "sweeps the mint tint away with background-position alone" and "collapses a leaving row
  // with grid-template-rows and fades it".
  it.each([
    { case: 'sb-enter-up fades up 8px from transparent, on transform and opacity only', name: 'sb-enter-up', body: 'from { opacity: 0; transform: translateY(8px); } to { opacity: 1; transform: none; }' },
    { case: 'sb-row-in slides a new row down 6px out of transparent, on transform and opacity only', name: 'sb-row-in', body: 'from { opacity: 0; transform: translateY(-6px); } to { opacity: 1; transform: none; }' },
    { case: 'sb-row-tint sweeps the mint tint away with background-position alone', name: 'sb-row-tint', body: 'from { background-position: 0 0; } to { background-position: 0 100%; }' },
    { case: 'sb-row-out collapses a leaving row with grid-template-rows and fades it', name: 'sb-row-out', body: 'from { opacity: 1; grid-template-rows: 1fr; } to { opacity: 0; grid-template-rows: 0fr; }' },
  ])('keyframes: $case', ({ name, body }) => {
    expect(frames[name]).toBe(body);
  });

  it('paints the tint on the row itself and rests on the transparent half', () => {
    expect(bodiesFor(MOTION, '.row-enter')).toEqual([
      `animation: ${ROW_IN}, ${ROW_TINT}; `
      + 'background-image: linear-gradient(to bottom, color-mix(in srgb, var(--pos) 18%, transparent) 50%, transparent 50%); '
      + 'background-size: 100% 200%; background-repeat: no-repeat; background-position: 0 100%;',
    ]);
  });

  it("keeps a new compact card's attention halo running beside the slide and the tint", () => {
    const halo = /animation: ([^;]+);/.exec(bodiesFor(MOTION, '.att-halo:not(tr)')[0])?.[1];
    expect(halo).toMatch(/^sb-att-halo /);
    expect(bodiesFor(MOTION, 'li.row-enter.att-halo')).toEqual([`animation: ${ROW_IN}, ${ROW_TINT}, ${halo};`]);
  });

  it('fades a leaving compact card even while its attention halo runs', () => {
    expect(bodiesFor(MOTION, 'li.row-leave.att-halo')).toEqual([`animation: ${ROW_OUT};`]);
  });

  it('keeps the slide, tint and fade on an earnings-week (.blink) row beside its pulse', () => {
    const pulse = 'sb-row-blink 1.6s ease-in-out infinite';
    expect(bodiesFor(MOTION, ':root .row-enter.blink')[0]).toBe(`animation: ${ROW_IN}, ${ROW_TINT}, ${pulse};`);
    expect(bodiesFor(MOTION, ':root .row-leave.blink')).toEqual([`animation: ${ROW_OUT};`]);
    expect(bodiesFor(reducedMotionBlock(MOTION), ':root .row-enter.blink')).toEqual([`animation: ${ROW_TINT}, ${pulse};`]);
  });

  it('pulses a blink row by colour only, so the tint image survives', () => {
    expect(Object.fromEntries(keyframeList(MOTION))['sb-row-blink']).toBe(
      '0%, 100% { background-color: transparent; } 50% { background-color: color-mix(in srgb, var(--warn) 16%, transparent); }');
  });

  it('folds a leaving row: no pointer, unpadded cells, content in a collapsing grid', () => {
    expect(bodiesFor(MOTION, '.row-leave')).toEqual([`animation: ${ROW_OUT}; pointer-events: none;`]);
    expect(bodiesFor(MOTION, ':root sb-data-table tr.row-leave > td')).toEqual(['padding: 0 !important; height: auto !important;']);
    expect(bodiesFor(MOTION, ':root sb-data-table li.row-leave')).toEqual(['padding: 0 !important; height: auto !important;']);
    expect(bodiesFor(MOTION, '.row-fold')).toEqual(['display: grid; grid-template-rows: 1fr;']);
    expect(bodiesFor(MOTION, '.row-leave .row-fold')).toEqual([`animation: ${ROW_OUT};`]);
    expect(bodiesFor(MOTION, '.row-fold-inner')).toEqual(['min-height: 0; overflow: hidden;']);
    expect(bodiesFor(MOTION, '.row-fold-pad')).toEqual(['box-sizing: border-box;']);
  });

  it("keeps a compact card's chip margin while it folds", () => {
    const margin = /margin: [^;]+;/.exec(bodiesFor(MOTION, 'li.att > .att-chip')[0])?.[0];
    expect(margin).toBeTruthy();
    expect(bodiesFor(MOTION, 'li.att .row-fold-pad > .att-chip')).toEqual([margin]);
  });

  it("sets no animation on any td, so v253's tr.att-halo > td keeps running", () => {
    const cellAnimations = rules(MOTION).filter(
      ({ selector, body }) => /row-(?:enter|leave|fold)/.test(selector) && /\btd\b/.test(selector) && body.includes('animation'),
    );
    expect(cellAnimations).toEqual([]);
  });

  it('under reduced motion drops the slide and keeps the tint, halo card included', () => {
    const block = reducedMotionBlock(MOTION);
    expect(bodiesFor(block, ':root .row-enter')).toEqual([`animation: ${ROW_TINT};`]);
    expect(bodiesFor(block, ':root li.row-enter.att-halo')).toEqual([`animation: ${ROW_TINT};`]);
    expect(block).not.toContain('sb-row-in');
    expect(block).not.toContain('row-leave');
  });
});

/* Spec v256 §1: "No will-change is left on an element after its animation
 * ends." v256's fills are backwards or come off at animationend, so it adds
 * no will-change at all (index Global Constraints). */
describe('no will-change from v256 (spec v256 §1)', () => {
  const V256_SELECTOR = /data-route-enter|sb-indicator|sb-tab-slide|slide-(?:left|right)|row-(?:enter|leave|fold)|count-glow/;
  const TOUCHED = [
    'src/app/ui/data-table/data-table.ts',
    'src/app/ui/data-table/data-table.component.scss',
    'src/app/ui/motion/indicator.ts',
    'src/app/ui/motion/tab-slide.ts',
    'src/app/ui/motion/count-up.ts',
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

/* Spec v256 §1 "Value change" and §2; index Handoff 1 and 9. A later value
 * change glows mint (up) or coral (down) for the count's own --dur-count.
 * The glow animates filter: drop-shadow, never text-shadow, so v253's
 * compositor gate holds; it is colour only, so reduced motion keeps it. */
describe('count-change glow (v256 §1)', () => {
  const frames = Object.fromEntries(keyframeList(MOTION));

  it('glows mint up and coral down through filter: drop-shadow, fading to nothing', () => {
    expect(frames['sb-count-glow-up']).toBe('from { filter: drop-shadow(0 0 6px var(--pos)); } to { filter: drop-shadow(0 0 0 transparent); }');
    expect(frames['sb-count-glow-down']).toBe('from { filter: drop-shadow(0 0 6px var(--neg)); } to { filter: drop-shadow(0 0 0 transparent); }');
  });

  it('animates text-shadow in no keyframe at all', () => {
    const offenders = Object.entries(frames).filter(([, body]) => body.includes('text-shadow')).map(([name]) => name);
    expect(offenders).toEqual([]);
  });

  it("runs each glow once for --dur-count, the count-up's 900ms, with no fill", () => {
    expect(bodiesFor(MOTION, '.count-glow-up')).toEqual(['animation: sb-count-glow-up var(--dur-count) var(--ease-out);']);
    expect(bodiesFor(MOTION, '.count-glow-down')).toEqual(['animation: sb-count-glow-down var(--dur-count) var(--ease-out);']);
  });

  it('keeps the glow under reduced motion: the block never names it', () => {
    expect(reducedMotionBlock(MOTION)).not.toContain('count-glow');
  });
});
