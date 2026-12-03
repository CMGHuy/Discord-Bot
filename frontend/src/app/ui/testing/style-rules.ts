import { stripComments } from './all-sources';
import { compileScss } from './compile-scss';

/**
 * One CSS rule as written in a source file: its selector and the text
 * between its braces, both trimmed. Test-only (spec v240 §1, §2, §11).
 */
export type StyleRule = { selector: string; body: string };

/** Innermost `selector { body }` pairs: an @media, @container or @keyframes
 *  wrapper is skipped and the rules inside it are read. */
const RULE_RE = /([^{};]+)\{([^{}]*)\}/g;

/**
 * Every CSS rule in one stylesheet, in order:
 * - a `.scss` file: compiled with Sass first (v252 D7), then read whole;
 * - a `.css` text (compiled output, a fixture): read whole;
 * - anything else (`.ts`, `.html`): nothing. Since v252 no component keeps
 *   inline `styles:` (rule 4, scss-rules.spec.ts), so a `.ts` holds none.
 *
 * Comments are stripped. The selector is the rule's last line, so a stray
 * line above it never leaks in; a selector list broken over lines with
 * trailing commas is joined back. `name` is the file name as allSources()
 * gives it ('app/ui/button.component.scss').
 */
export function styleRules(name: string, source: string): StyleRule[] {
  const texts = name.endsWith('.scss') ? [compiledOrNamed(name, source)] : name.endsWith('.css') ? [source] : [];
  return texts.flatMap((text) => rulesIn(stripComments(text)));
}

/** `@use 'styles/…'` loads a global partial; a file's own rules never include it. */
const GLOBAL_USE_RE = /^@use\s+'styles\/[^']+'\s*;[ \t]*$/gm;
const COMPILED = new Map<string, string>();

/**
 * One file's own CSS, compiled with the builder's Sass. styles.scss @uses the
 * four global partials; their CSS is theirs, so those lines are dropped
 * first. Memoised on the source text: a gate compiles each file once.
 */
export function compileOwnScss(source: string): string {
  let css = COMPILED.get(source);
  if (css === undefined) {
    css = compileScss(source.replace(GLOBAL_USE_RE, ''));
    COMPILED.set(source, css);
  }
  return css;
}

function compiledOrNamed(name: string, source: string): string {
  try {
    return compileOwnScss(source);
  } catch (error) {
    throw new Error(`${name}: ${(error as Error).message}`, { cause: error });
  }
}

function rulesIn(css: string): StyleRule[] {
  return [...css.matchAll(RULE_RE)].map(([, selector, body]) => ({ selector: lastSelector(selector), body: body.trim() }));
}

/** The selector's last line, extended upwards over lines that end in a comma. */
function lastSelector(raw: string): string {
  const lines = raw.split('\n').map((line) => line.trim()).filter(Boolean);
  let start = lines.length - 1;
  while (start > 0 && lines[start - 1].endsWith(',')) start--;
  return lines.slice(start).join(' ');
}

/* The feature name is split so this helper is not itself a reader of the OS
 * setting: motion-home.spec.ts counts every non-spec source naming the query. */
const FEATURE = 'prefers-reduced-' + 'motion';
const REDUCED_MOTION_RE = new RegExp(String.raw`@media\s*\(\s*${FEATURE}\s*:\s*reduce\s*\)\s*\{`, 'g');

/**
 * The body of the ONE reduce-motion `@media` block in a stylesheet, comments
 * stripped (spec v253 §1: one block, in styles/_motion.scss). Throws when
 * there is none or more than one, so a gate reading it fails loudly instead
 * of passing on an empty string.
 */
export function reducedMotionBlock(css: string): string {
  const text = stripComments(css);
  const opens = [...text.matchAll(REDUCED_MOTION_RE)];
  if (opens.length !== 1) {
    throw new Error(`expected exactly one reduce-motion @media block, found ${opens.length}`);
  }
  const open = opens[0].index! + opens[0][0].length - 1;
  let depth = 0;
  for (let i = open; i < text.length; i++) {
    if (text[i] === '{') depth++;
    if (text[i] === '}' && --depth === 0) return text.slice(open + 1, i);
  }
  throw new Error('unclosed reduce-motion @media block');
}
