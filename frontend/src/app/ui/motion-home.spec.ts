import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { join, relative, sep } from 'node:path';
import { describe, expect, it } from 'vitest';

/**
 * Spec v168 §2: every @keyframes in the app lives in styles/_motion.scss, and
 * every animation names one of them.
 *
 * Before v168, `pulse` was declared four times in three different shapes
 * and `spin` twice; a fifth copy would have been one more silent variant.
 * Keyframe names are global, so a component references _motion.scss's names
 * directly.
 *
 * The walk covers every .ts and .css under src/ (styles/ included, which
 * v167's allSources() skips), names relative to src/ with `/`. Spec files
 * are excluded, this one included: they quote CSS on purpose. Sources are
 * read with readFileSync from process.cwd(), never `?raw` (tokens.spec.ts
 * records why).
 */
const SRC = join(process.cwd(), 'src');
const KEYFRAME_HOME = 'styles/_motion.scss';

/** 80% of the 357 files walked on 2026-12-01. */
const MIN_FILES = 285;

function sourceFiles(): { name: string; source: string }[] {
  const found: { name: string; source: string }[] = [];
  const walk = (dir: string): void => {
    for (const entry of readdirSync(dir, { withFileTypes: true })) {
      const path = join(dir, entry.name);
      if (entry.isDirectory()) {
        walk(path);
        continue;
      }
      if (!/\.(ts|css|scss)$/.test(entry.name) || entry.name.endsWith('.spec.ts')) continue;
      found.push({ name: relative(SRC, path).split(sep).join('/'), source: readFileSync(path, 'utf8') });
    }
  };
  walk(SRC);
  return found.sort((a, b) => a.name.localeCompare(b.name));
}

const uncomment = (source: string) => source.replace(/\/\*[\s\S]*?\*\//g, '');
const KEYFRAME_DECL = /@keyframes\s+([\w-]+)\s*\{/g;
/** The whole value of an `animation:` / `animation-name:` declaration, up to where it ends. */
const ANIMATION_DECL = /\banimation(?:-name)?:\s*([^;{}"'`]+)/g;
/** Functions whose arguments never name a keyframe, and the `var(--x` head (its fallback can name one). */
const NAMELESS = /(?:cubic-bezier|steps|linear|calc)\((?:[^()]|\([^()]*\))*\)|var\(\s*--[\w-]+/g;
const IDENTIFIER = /^[a-z_][\w-]*$/i;
const NOT_A_NAME = new Set([
  'none', 'inherit', 'initial', 'unset', 'revert', 'revert-layer', 'auto',
  'infinite', 'linear', 'ease', 'ease-in', 'ease-out', 'ease-in-out', 'step-start', 'step-end',
  'normal', 'reverse', 'alternate', 'alternate-reverse', 'forwards', 'backwards', 'both', 'running', 'paused',
]);
const HTML_COMMENT = /<!--[\s\S]*?-->/g;
/** Every keyframe name a source runs: each bare word of each value that is no keyword and no number. A value with
 * `|` is a TypeScript union (`animation: Animation | null`), not CSS. */
const animationRefs = (source: string): string[] =>
  [...uncomment(source).replace(HTML_COMMENT, '').matchAll(ANIMATION_DECL)]
    .filter(([, value]) => !value.includes('|'))
    .flatMap(([, value]) =>
      value
        .replace(NAMELESS, ' ')
        .split(/[\s,()]+/)
        .filter((word) => IDENTIFIER.test(word) && !NOT_A_NAME.has(word)),
    );

describe('one keyframe home (v168 §2)', () => {
  const files = sourceFiles();

  it('walks the sources it is meant to', () => {
    const names = files.map(({ name }) => name);
    expect(names.length).toBeGreaterThan(MIN_FILES);
    expect(names).toContain(KEYFRAME_HOME);
    expect(names).toContain('styles.scss');
    expect(names).toContain('app/ui/async.ts');
    expect(names).toContain('app/shell/scan-progress.component.scss');
    expect(names.filter((name) => name.endsWith('.spec.ts'))).toEqual([]);
  });

  it('declares @keyframes only in styles/_motion.scss', () => {
    const offenders = files
      .filter(({ name, source }) => name !== KEYFRAME_HOME && /@keyframes\s+[\w-]+\s*\{/.test(uncomment(source)))
      .map(({ name }) => name);
    expect(offenders).toEqual([]);
  });

  it('names only keyframes that _motion.scss defines', () => {
    const home = files.find(({ name }) => name === KEYFRAME_HOME)!;
    const defined = new Set([...uncomment(home.source).matchAll(KEYFRAME_DECL)].map(([, name]) => name));
    const unknown = files.flatMap(({ name, source }) =>
      animationRefs(source)
        .filter((ref) => !defined.has(ref))
        .map((ref) => `${name}: ${ref}`),
    );
    expect(unknown).toEqual([]);
  });
});

/* Spec v253 D1 (inverts v168 D2): the OS setting is honoured, in CSS by one
 * block in the keyframe home, in TypeScript only by MotionService. */
describe('the OS reduced-motion setting (spec v253 D1)', () => {
  const MEDIA = /@media[^{;]*\(\s*prefers-reduced-motion\b/g;
  const QUERY = /\(\s*prefers-reduced-motion\b/;

  it('has exactly one @media block, in styles/_motion.scss', () => {
    const blocks = sourceFiles().flatMap(({ name, source }) => [...uncomment(source).matchAll(MEDIA)].map(() => name));
    expect(blocks).toEqual([KEYFRAME_HOME]);
  });

  it('is read in TypeScript only by MotionService', () => {
    const readers = sourceFiles()
      .filter(({ name, source }) => name.endsWith('.ts') && QUERY.test(uncomment(source)))
      .map(({ name }) => name);
    expect(readers).toEqual(['app/ui/motion/motion.service.ts']);
  });

  it('leaves no data-motion anywhere, comments and index.html included', () => {
    expect(sourceFiles().filter(({ source }) => source.includes('data-motion')).map(({ name }) => name)).toEqual([]);
    expect(readFileSync(join(SRC, 'index.html'), 'utf8')).not.toContain('data-motion');
  });
});

/* v277 §2.6: no route cross-fade. A new page paints at once; the route bar alone marks a slow load. */
describe('no route cross-fade (v277 §2.6)', () => {
  const CROSS_FADE = /::view-transition|view-transition-name|withViewTransitions|startViewTransition/;

  it('leaves no view transition, rule or hook anywhere in the app', () => {
    const offenders = sourceFiles()
      .filter(({ source }) => CROSS_FADE.test(uncomment(source)))
      .map(({ name }) => name);
    expect(offenders).toEqual([]);
    expect(existsSync(join(SRC, 'app/routing/view-transitions.ts'))).toBe(false);
  });

  it('keeps the router reloading the same URL, which the live refresh needs', () => {
    const config = readFileSync(join(SRC, 'app/app.config.ts'), 'utf8');
    expect(config).toContain("withRouterConfig({ onSameUrlNavigation: 'reload' })");
  });
});

/* Spec v277 §2.6 (corrections 6, 7, 10): the seventeen motions that carry information. A keyframe outside this list
 * needs the spec changed first, then this set and motion-css.spec.ts's KEYFRAMES. */
const SECTION_2_6 = new Set([
  'sb-flash-up', 'sb-flash-down',
  'sb-fade-in', 'sb-fade-out', 'sb-pop-in', 'sb-drawer-in', 'sb-drawer-out', 'sb-sheet-in', 'sb-sheet-out',
  'sb-draw-inset', 'sb-draw-circle', 'sb-canvas-reveal',
  'sb-spin', 'sb-load-bar', 'sb-scan-sweep', 'sb-scan-strip-in',
  'sb-tape-slide',
]);
/** Angular's `animate.enter="…"` / `animate.leave="…"` name a class that runs the keyframe of the same name. */
const ANIMATE_CLASS = /animate\.(?:enter|leave)="([^"]*)"/g;

describe('no keyframe outside the §2.6 list (v277)', () => {
  const files = sourceFiles();

  it('declares exactly the seventeen, each once', () => {
    const home = files.find(({ name }) => name === KEYFRAME_HOME)!;
    const declared = [...uncomment(home.source).matchAll(KEYFRAME_DECL)].map(([, name]) => name);
    expect(SECTION_2_6.size).toBe(17);
    expect(declared).toHaveLength(17);
    expect([...declared].sort()).toEqual([...SECTION_2_6].sort());
  });

  it('runs no animation outside the list, in any stylesheet or template', () => {
    const outside = files.flatMap(({ name, source }) =>
      animationRefs(source)
        .filter((ref) => !SECTION_2_6.has(ref))
        .map((ref) => `${name}: ${ref}`),
    );
    expect(outside).toEqual([]);
  });

  it('enters and leaves with §2.6 keyframes only', () => {
    const used = files.flatMap(({ name, source }) =>
      [...source.matchAll(ANIMATE_CLASS)].flatMap(([, value]) =>
        value.split(/\s+/).filter(Boolean).map((cls) => `${name}: ${cls}`),
      ),
    );
    expect(used.length).toBeGreaterThan(0);
    expect(used.filter((entry) => !SECTION_2_6.has(entry.split(': ')[1]))).toEqual([]);
  });
});
