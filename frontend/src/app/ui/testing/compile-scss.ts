import { createRequire } from 'node:module';
import { join } from 'node:path';
import type * as Sass from 'sass';

/**
 * v252 D7: gates compile SCSS with the builder's own Sass, then parse flat CSS.
 *
 * Required at run time, never `import * as sass from 'sass'`: the unit-test
 * builder bundles specs, and sass's `exports` map hands a bundler
 * `sass.default.js`, which cannot read files. `createRequire` from
 * frontend/package.json loads `sass.node.js`, the 1.97.3 that @angular/build
 * compiles with (pinned in package.json; scss-foundation.spec.ts checks it).
 * `process.cwd()` is frontend/ under ng test.
 */
const STYLES = join(process.cwd(), 'src/styles');
let loaded: typeof Sass | undefined;

function sass(): typeof Sass {
  loaded ??= createRequire(join(process.cwd(), 'package.json'))('sass') as typeof Sass;
  return loaded;
}

/** `source` compiled as SCSS with src/styles on the load path; expanded CSS. */
export function compileScss(source: string): string {
  return sass().compileString(source, { loadPaths: [STYLES], style: 'expanded' }).css;
}

/** A file under frontend/src/ (e.g. `'styles.scss'`) compiled the same way. */
export function compileScssFile(srcRelPath: string): string {
  return sass().compile(join(process.cwd(), 'src', srcRelPath), { loadPaths: [STYLES], style: 'expanded' }).css;
}
