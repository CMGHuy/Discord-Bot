import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { Component, provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';

import { BREAKPOINTS } from './breakpoints';
import { allStyleSources, stripComments } from './testing/all-sources';
import { compileScss, compileScssFile } from './testing/compile-scss';

/** v252 §1.1 and §1.3: the Sass build, the partials and every mixin's CSS output, pinned. */
const read = (path: string) => readFileSync(join(process.cwd(), path), 'utf8');
const flat = (css: string) => css.replace(/\s+/g, ' ').trim();
const withSb = (body: string) => flat(compileScss(`@use 'sb' as *;\n${body}`));

describe('v252 §1.1: the builder and the gates share one Sass', () => {
  it('pins sass exactly to the version @angular/build depends on', () => {
    const pkg = JSON.parse(read('package.json'));
    const lock = JSON.parse(read('package-lock.json'));
    expect(pkg.devDependencies.sass).toBe('1.97.3');
    expect(lock.packages['node_modules/@angular/build'].dependencies.sass).toBe(pkg.devDependencies.sass);
  });

  it('compiles inline styles as SCSS with src/styles on the load path', () => {
    const options = JSON.parse(read('angular.json')).projects.frontend.architect.build.options;
    expect(options.inlineStyleLanguage).toBe('scss');
    expect(options.stylePreprocessorOptions.includePaths).toEqual(['src/styles']);
  });
});

@Component({
  selector: 'sb-scss-probe',
  template: '<p>probe</p>',
  styles: [`@use 'sb' as *; p { @include focus-ring; @include phone { color: red; } }`],
})
class ScssProbe {}

describe('v252 §1.1: the unit-test builder compiles component SCSS', () => {
  it('resolves @use sb and expands its mixins in a component', () => {
    TestBed.configureTestingModule({ imports: [ScssProbe], providers: [provideZonelessChangeDetection()] });
    TestBed.createComponent(ScssProbe).detectChanges();
    const css = [...document.head.querySelectorAll('style')].map((s) => s.textContent ?? '').join('\n');
    expect(css).toMatch(/outline-offset:\s*1px/);
    expect(css).toMatch(/@media \(max-width:\s*639px\)/);
  });
});

describe('v252 §1.3: _breakpoints.scss mirrors BREAKPOINTS', () => {
  it('declares $sm $md $lg $xl as the BREAKPOINTS values', () => {
    const css = flat(compileScss("@use 'breakpoints' as bp; a { sm: bp.$sm; md: bp.$md; lg: bp.$lg; xl: bp.$xl; }"));
    const { sm, md, lg, xl } = BREAKPOINTS;
    expect(css).toBe(`a { sm: ${sm}px; md: ${md}px; lg: ${lg}px; xl: ${xl}px; }`);
  });

  const QUERIES: [string, string][] = [
    ['phone', '(max-width: 639px)'],
    ['tablet-up', '(min-width: 640px)'],
    ['tablet-down', '(max-width: 1023px)'],
    ['desktop-up', '(min-width: 1024px)'],
    ['touch', '(pointer: coarse), (max-width: 1023px)'],
    ['fine-desktop', '(min-width: 1024px) and (pointer: fine)'],
    ['below-wide', '(max-width: 1439px)'],
    ['wide', '(min-width: 1440px)'],
    ['below-xl', '(max-width: 1919px)'],
    ['xl', '(min-width: 1920px)'],
    ['no-hover', '(hover: none)'],
    ['tablet-only', '(min-width: 640px) and (max-width: 1023px)'],
    ['tablet-landscape', '(min-width: 640px) and (orientation: landscape)'],
    ['earnings-narrow', '(max-width: 720px)'],
    ['tape-narrow', '(max-width: 640px)'],
    ['fine-pointer', '(pointer: fine)'],
    ['coarse-pointer', '(pointer: coarse)'],
    ['reduced-transparency', '(prefers-reduced-transparency: reduce)'],
  ];
  it.each(QUERIES)('@include %s is @media %s', (mixin, query) => {
    expect(withSb(`a { @include ${mixin} { color: red; } }`)).toBe(`@media ${query} { a { color: red; } }`);
  });
});

describe('v252 §1.3: _mixins.scss output, pinned', () => {
  const PANEL = 'background: var(--panel-bg); border: var(--panel-border); border-radius: var(--panel-radius); box-shadow: var(--panel-shadow);';
  const OUTPUT: [string, string][] = [
    ['transition(opacity)', 'transition: opacity var(--transition);'],
    ['transition(color, background)', 'transition: color var(--transition), background var(--transition);'],
    ['transition-list(width var(--dur-base) var(--ease-out))', 'transition: width var(--dur-base) var(--ease-out);'],
    ['transition-list(width var(--transition) linear, transform var(--dur-instant) var(--ease-out))',
      'transition: width var(--transition) linear, transform var(--dur-instant) var(--ease-out);'],
    ['no-transition', 'transition: none;'],
    ['focus-ring', 'outline: 2px solid var(--accent); outline-offset: 1px;'],
    ['elevation(overlay)', 'box-shadow: var(--shadow-overlay);'],
    ['elevation(panel)', 'box-shadow: var(--panel-shadow);'],
    ['panel', PANEL],
    ['panel($pad: true)', `${PANEL} padding: var(--panel-pad);`],
  ];
  it.each(OUTPUT)('@include %s', (include, declarations) => {
    expect(withSb(`a { @include ${include}; }`)).toBe(`a { ${declarations} }`);
  });

  it('refuses an unknown elevation and an empty transition', () => {
    expect(() => withSb('a { @include elevation(lift); }')).toThrow(/elevation/);
    expect(() => withSb('a { @include transition(); }')).toThrow(/transition/);
  });
});

describe('v252 D1/D2: the partials stay token-free and colour-function-free', () => {
  const partials = readdirSync(join(process.cwd(), 'src/styles')).filter((f) => f.endsWith('.scss'));

  it('finds the new partials', () => {
    expect(partials).toEqual(expect.arrayContaining(['_breakpoints.scss', '_mixins.scss', '_sb.scss']));
  });

  it('_sb.scss forwards breakpoints and mixins only', () => {
    const forwards = [...read('src/styles/_sb.scss').matchAll(/^@forward\s+'([^']+)'/gm)].map(([, m]) => m);
    expect(forwards).toEqual(['breakpoints', 'mixins']);
  });

  it.each(partials)('%s declares no top-level $ variable but $sm $md $lg $xl', (file) => {
    const names = [...read(`src/styles/${file}`).matchAll(/^\$([\w-]+)\s*:/gm)].map(([, n]) => n);
    expect(names.filter((n) => !['sm', 'md', 'lg', 'xl'].includes(n))).toEqual([]);
  });

  it.each(partials)('%s calls no Sass colour function', (file) => {
    const fn = /(?<![\w-])(lighten|darken|mix|saturate|desaturate|adjust-hue|transparentize|opacify|fade-in|fade-out|color\.\w+)\(/;
    expect(read(`src/styles/${file}`)).not.toMatch(fn);
  });

  it('compileScssFile compiles a file under src/', () => {
    expect(flat(compileScssFile('styles/_mixins.scss'))).toBe('');
  });
});

describe('v254 §3: the overlay queries are named once', () => {
  // Merged (v268) from "@include supports-backdrop-blur is @supports (backdrop-filter:
  // blur(1px))" and "nests: a fine pointer that supports the blur".
  it.each([
    { case: '@include supports-backdrop-blur is @supports (backdrop-filter: blur(1px))', scss: 'a { @include supports-backdrop-blur { color: red; } }', expected: '@supports (backdrop-filter: blur(1px)) { a { color: red; } }' },
    { case: 'nests: a fine pointer that supports the blur', scss: 'a { @include fine-pointer { @include supports-backdrop-blur { color: red; } } }', expected: '@media (pointer: fine) { @supports (backdrop-filter: blur(1px)) { a { color: red; } } }' },
  ])('compiles $case', ({ scss, expected }) => {
    expect(withSb(scss)).toBe(expected);
  });

  it('writes a bare pointer query, the transparency query and the backdrop-filter test only in the two partials', () => {
    const RAW = /@media\s*\(pointer:\s*(?:fine|coarse)\)\s*\{|prefers-reduced-transparency|@supports\s*\(\s*backdrop-filter/;
    const HOMES = ['styles/_breakpoints.scss', 'styles/_mixins.scss'];
    const offenders = allStyleSources()
      .filter(({ name, source }) => !HOMES.includes(name) && RAW.test(stripComments(source)))
      .map(({ name }) => name);
    expect(offenders).toEqual([]);
  });
});
