import { readFileSync } from 'node:fs';
import { join, posix } from 'node:path';

import { compileScss, compileScssFile } from './compile-scss';
import { compileOwnScss, styleRules, stylesLiterals } from './style-rules';

/**
 * v252 §1.4: a spec reads one component's compiled CSS through this, never
 * its .ts text, so it passes the same before and after the component moves
 * to a .component.scss. Inline literals are un-escaped and compiled; a
 * styleUrl (.css or .scss) is compiled from its file. Either way a spec
 * sees Sass's expanded output.
 */
const SRC = join(process.cwd(), 'src');
const SELECTOR_RE = /selector:\s*'([^']+)'/;
const STYLE_URL_RE = /styleUrl:\s*'([^']+)'/;
const TEMPLATE_ESCAPE_RE = /\\([\\`$])/g;

function components(source: string): string[] {
  const starts = [...source.matchAll(/@Component\(\s*\{/g)].map((match) => match.index!);
  return starts.map((start, i) => source.slice(start, starts[i + 1] ?? source.length));
}

const styled = (region: string) => STYLE_URL_RE.test(region) || stylesLiterals(region).length > 0;

/** `tsSrcRelPath` is relative to src/ ('app/ui/button.ts'). */
export function componentCss(tsSrcRelPath: string, selector?: string): string {
  return componentCssOf(tsSrcRelPath, readFileSync(join(SRC, tsSrcRelPath), 'utf8'), selector);
}

export function componentCssOf(tsSrcRelPath: string, source: string, selector?: string): string {
  const found = components(source)
    .filter(styled)
    .filter((region) => selector === undefined || SELECTOR_RE.exec(region)?.[1] === selector);
  if (found.length !== 1) {
    throw new Error(`${tsSrcRelPath}: ${found.length} styled components${selector ? ` named ${selector}` : ''}; pass the selector`);
  }
  const url = STYLE_URL_RE.exec(found[0])?.[1];
  if (url) return compileScssFile(posix.join(posix.dirname(tsSrcRelPath), url));
  const text = stylesLiterals(found[0]).join('\n');
  if (text.includes('${')) throw new Error(`${tsSrcRelPath}: its styles interpolate TS constants; V252-8 moves them by hand`);
  return compileScss(text.replace(TEMPLATE_ESCAPE_RE, '$1'));
}

/** styles.scss's own rules, compiled (the partials it @uses left out). */
export function globalCss(): string {
  return compileOwnScss(readFileSync(join(SRC, 'styles.scss'), 'utf8'));
}

const plain = (text: string) => text.replace(/"/g, "'").replace(/\s+/g, ' ').trim();
const bare = (selector: string) => plain(selector).replace(/'/g, '');

/** Every rule of `selector` in compiled CSS, bodies joined; '' when none. */
export function ruleBody(css: string, selector: string): string {
  const want = bare(selector);
  return styleRules('compiled.css', css)
    .filter((rule) => bare(rule.selector) === want)
    .map((rule) => plain(rule.body))
    .join(' ');
}
