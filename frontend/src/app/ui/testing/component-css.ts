import { readFileSync } from 'node:fs';
import { join, posix } from 'node:path';

import { compileScssFile } from './compile-scss';
import { inlineStyles } from './scss-rules';
import { compileOwnScss, styleRules } from './style-rules';

/**
 * v252 §1.4: a spec reads one component's compiled CSS through this, never
 * its .ts text, so it passes the same before and after the component moves
 * to a .component.scss. Since V252-14 it reads only the component's `styleUrl`
 * and refuses an inline `styles:` (rule 4). A spec sees Sass's expanded output.
 */
const SRC = join(process.cwd(), 'src');
const SELECTOR_RE = /selector:\s*'([^']+)'/;
const STYLE_URL_RE = /styleUrl:\s*'([^']+)'/;

function components(source: string): string[] {
  const starts = [...source.matchAll(/@Component\(\s*\{/g)].map((match) => match.index!);
  return starts.map((start, i) => source.slice(start, starts[i + 1] ?? source.length));
}

const inline = (region: string) => inlineStyles('region.ts', region).length > 0;
const styled = (region: string) => STYLE_URL_RE.test(region) || inline(region);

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
  if (!url || inline(found[0])) {
    throw new Error(`${tsSrcRelPath}: declares inline styles:, which rule 4 forbids; move them to a .component.scss`);
  }
  return compileScssFile(posix.join(posix.dirname(tsSrcRelPath), url));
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
